import json
import os
import shutil
import struct
import tempfile
from unittest import mock

import numpy as np
from django.contrib.auth.models import User
from django.test import SimpleTestCase, override_settings
from guardian.shortcuts import assign_perm
from rest_framework import status
from rest_framework.test import APIClient

from app import terrain
from app.models import Project, Task
from .classes import BootTestCase


TERRAIN_SETTINGS = dict(
    STAC_API_URL="https://stac.example/api/v1",
    TERRAIN_COLLECTIONS="auto",
    TERRAIN_MAX_GRID=512,
    TERRAIN_BUFFER=0.25,
    TERRAIN_MAX_AREA_KM2=100.0,
    TERRAIN_ERROR_TTL=300,
    TERRAIN_BUILD_TIME_LIMIT=600,
    TERRAIN_GEOID_DIR="/nonexistent/geoid",
    TERRAIN_GEOID_SHIFT=None,
)


class FakeTask:
    """Enough of a Task for the pure build steps: an assets directory and the row fields."""
    def __init__(self, root, epsg=32614, wkt="", extent=None, stats=None):
        self.id = "fake-task"
        self.root = root
        self.epsg = epsg
        self.wkt = wkt
        self._extent = extent
        self._stats = stats or {}

    def assets_path(self, *args):
        return os.path.join(self.root, *args)

    def get_extent(self):
        return self._extent

    def get_statistics(self):
        return self._stats


def write_json(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(doc, f)


def write_coords(root, line2="622452 3362648"):
    os.makedirs(os.path.join(root, "odm_georeferencing"), exist_ok=True)
    with open(os.path.join(root, "odm_georeferencing", "coords.txt"), "w") as f:
        f.write("WGS84 UTM 14N\n%s\n" % line2)


# Absolute UTM 14N bounds of the spike task (C P Boner Road, Austin) and its offset.
BONER_BOUNDS = [622262.0, 3362487.0, 156.0, 622593.0, 3362840.0, 239.0]


class TestFrame(SimpleTestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_ept_frame_takes_crs_and_bounds_from_ept_json(self):
        write_json(os.path.join(self.root, "entwine_pointcloud", "ept.json"),
                   {"srs": {"authority": "EPSG", "horizontal": "32614"}, "bounds": BONER_BOUNDS})
        write_coords(self.root)
        frame = terrain.read_frame(FakeTask(self.root, epsg=None))
        self.assertEqual(frame["crs"], "EPSG:32614")
        self.assertEqual(frame["bounds"], BONER_BOUNDS)
        self.assertEqual(frame["frame_source"], "ept")
        self.assertEqual(frame["rtc_offset"], [622452.0, 3362648.0])
        self.assertEqual(frame["offset_source"], "coords.txt")

    def test_legacy_cloud_js_takes_the_crs_from_the_task_row(self):
        write_json(os.path.join(self.root, "potree_pointcloud", "cloud.js"),
                   {"projection": "", "tightBoundingBox": dict(zip(("lx", "ly", "lz", "ux", "uy", "uz"), BONER_BOUNDS))})
        write_coords(self.root)
        frame = terrain.read_frame(FakeTask(self.root, epsg=32614))
        self.assertEqual(frame["crs"], "EPSG:32614")
        self.assertEqual(frame["frame_source"], "potree+task")

    def test_no_point_cloud_is_a_clear_error(self):
        write_coords(self.root)
        with self.assertRaisesRegex(terrain.TerrainError, "no point cloud"):
            terrain.read_frame(FakeTask(self.root))

    def test_missing_offset_is_an_error_not_zero(self):
        write_json(os.path.join(self.root, "entwine_pointcloud", "ept.json"),
                   {"srs": {"authority": "EPSG", "horizontal": "32614"}, "bounds": BONER_BOUNDS})
        with self.assertRaisesRegex(terrain.TerrainError, "coords.txt"):
            terrain.read_frame(FakeTask(self.root))

    def test_offset_far_from_the_cloud_means_the_frame_is_not_trusted(self):
        write_json(os.path.join(self.root, "entwine_pointcloud", "ept.json"),
                   {"srs": {"authority": "EPSG", "horizontal": "32614"}, "bounds": BONER_BOUNDS})
        write_coords(self.root, "100000 1000000")
        with self.assertRaisesRegex(terrain.TerrainError, "does not match"):
            terrain.read_frame(FakeTask(self.root))

    def test_cloud_outside_the_task_extent_is_refused(self):
        write_json(os.path.join(self.root, "entwine_pointcloud", "ept.json"),
                   {"srs": {"authority": "EPSG", "horizontal": "32614"}, "bounds": BONER_BOUNDS})
        write_coords(self.root)
        # Austin cloud, but the task's orthophoto says Houston
        with self.assertRaisesRegex(terrain.TerrainError, "map extents"):
            terrain.read_frame(FakeTask(self.root, extent=(-95.4, 29.7, -95.3, 29.8)))
        # ...and passes when the extents agree
        frame = terrain.read_frame(FakeTask(self.root, extent=(-97.72, 30.39, -97.71, 30.40)))
        self.assertEqual(frame["frame_source"], "ept")

    def test_datum_default_follows_ground_control(self):
        self.assertEqual(terrain.default_datum(None), "ellipsoidal")
        self.assertEqual(terrain.default_datum({"gps"}), "ellipsoidal")
        self.assertEqual(terrain.default_datum({"gps", "gcp"}), "orthometric")
        self.assertIsNone(terrain.spatial_refs(FakeTask(self.root)))
        self.assertEqual(terrain.spatial_refs(FakeTask(self.root, stats={"spatial_refs": ["gps", "gcp"]})), {"gps", "gcp"})


class TestFootprintAndGrid(SimpleTestCase):
    frame = {"crs": "EPSG:32614", "bounds": BONER_BOUNDS}

    def test_footprint_is_buffered_by_a_fraction_of_the_longer_side(self):
        minx, miny, maxx, maxy, clipped = terrain.footprint_bounds(self.frame, 0.25, 100)
        b = 0.25 * 353.0
        self.assertAlmostEqual(minx, 622262.0 - b)
        self.assertAlmostEqual(maxy, 3362840.0 + b)
        self.assertFalse(clipped)

    def test_footprint_is_clipped_around_the_centre_at_the_area_cap(self):
        big = {"crs": "EPSG:32614", "bounds": [600000.0, 3300000.0, 0, 640000.0, 3340000.0, 0]}
        minx, miny, maxx, maxy, clipped = terrain.footprint_bounds(big, 0.0, 100)
        self.assertTrue(clipped)
        self.assertAlmostEqual((maxx - minx) * (maxy - miny) / 1e6, 100.0, places=6)
        self.assertAlmostEqual((minx + maxx) / 2, 620000.0)

    def test_bbox_4326_lands_in_austin(self):
        w, s, e, n = terrain.footprint_bbox_4326(self.frame, 0.25)
        self.assertTrue(-97.73 < w < e < -97.70, (w, e))
        self.assertTrue(30.38 < s < n < 30.41, (s, n))

    def test_grid_is_capped_on_the_longer_side_and_never_finer_than_the_source(self):
        transform, width, height, cell = terrain.target_grid((0, 0, 1000, 500), 1.0, 512)
        self.assertEqual((width, height), (512, 256))
        self.assertAlmostEqual(cell, 1000 / 512)
        transform, width, height, cell = terrain.target_grid((0, 0, 100, 50), 1.0, 512)
        self.assertEqual((width, height, cell), (100, 50, 1.0))
        self.assertEqual((transform.c, transform.f), (0, 50))  # north-west origin

    def test_params_hash_changes_with_items_and_settings(self):
        items = [{"collection": "c", "id": "travis", "updated": "2025-01-01"}]
        h1 = terrain.params_hash({"datum": "ellipsoidal"}, items)
        self.assertEqual(h1, terrain.params_hash({"datum": "ellipsoidal"}, list(items)))
        self.assertNotEqual(h1, terrain.params_hash({"datum": "orthometric"}, items))
        self.assertNotEqual(h1, terrain.params_hash({"datum": "ellipsoidal"}, [dict(items[0], updated="2026-01-01")]))


@override_settings(**TERRAIN_SETTINGS)
class TestDiscovery(SimpleTestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def test_collections_come_from_the_keyword_unless_configured(self):
        with mock.patch("app.terrain._stac_get", return_value={"collections": [
                {"id": "texas-terrain-1m", "keywords": ["dem", terrain.TERRAIN_KEYWORD]},
                {"id": "landsat", "keywords": ["imagery"]}]}) as get:
            self.assertEqual(terrain.terrain_collections(), ["texas-terrain-1m"])
            self.assertEqual(terrain.terrain_collections(), ["texas-terrain-1m"])  # cached
            self.assertEqual(get.call_count, 1)
        with override_settings(TERRAIN_COLLECTIONS="a, b"):
            self.assertEqual(terrain.terrain_collections(), ["a", "b"])

    def test_search_keeps_items_with_a_dtm_asset_and_follows_next_links(self):
        pages = [
            {"features": [{"id": "travis", "collection": "texas-terrain-1m",
                           "properties": {"updated": "2025-09-01T00:00:00Z", "terrain:vertical_datum": "NAVD88", "gsd": 1.0},
                           "assets": {"dtm": {"href": "https://corral/travis.tif"}}},
                          {"id": "broken", "collection": "texas-terrain-1m", "properties": {}, "assets": {}}],
             "links": [{"rel": "next", "href": "https://stac.example/api/v1/search", "body": {"token": "next:travis"}}]},
            {"features": [{"id": "hays", "collection": "texas-terrain-1m",
                           "properties": {"gsd": 1.0}, "assets": {"dtm": {"href": "https://corral/hays.tif"}}}],
             "links": []},
        ]
        responses = [mock.Mock(json=mock.Mock(return_value=p), raise_for_status=mock.Mock()) for p in pages]
        with mock.patch("app.terrain.terrain_collections", return_value=["texas-terrain-1m"]), \
             mock.patch("app.terrain.requests.post", side_effect=responses) as post:
            collections, items = terrain.discover_items([-97.73, 30.38, -97.70, 30.41])
        self.assertEqual([i["id"] for i in items], ["hays", "travis"])
        self.assertEqual(items[1]["vertical_datum"], "NAVD88")
        self.assertEqual(post.call_count, 2)
        self.assertEqual(post.call_args_list[0].kwargs["json"]["collections"], ["texas-terrain-1m"])
        self.assertEqual(post.call_args_list[1].kwargs["json"], {"token": "next:travis"})


@override_settings(**TERRAIN_SETTINGS)
class TestGeoid(SimpleTestCase):
    def test_without_the_grid_the_build_fails_closed(self):
        n, info = terrain.geoid_separation([-97.72], [30.39])
        if n is not None:
            # the test host happens to have the grid: then the value must be the real N
            self.assertTrue(-27 < n[0] < -20, n)
            return
        self.assertFalse(info["applied"])
        self.assertIn("geoid grid", info["reason"])

    def test_constant_shift_is_used_and_reported_when_the_grid_is_missing(self):
        with mock.patch("app.terrain.geoid_transformer", return_value=(None, "geoid grid not available on the worker")), \
             override_settings(TERRAIN_GEOID_SHIFT="-25.8"):
            n, info = terrain.geoid_separation([-97.72, -97.71], [30.39, 30.40])
        self.assertEqual(list(n), [-25.8, -25.8])
        self.assertTrue(info["applied"])
        self.assertEqual(info["source"], "constant")
        self.assertIn("WO_TERRAIN_GEOID_SHIFT", info["reason"])

    def test_cell_centres_are_in_lon_lat(self):
        from rasterio.transform import from_origin
        lons, lats = terrain.cell_centres_4326("EPSG:32614", from_origin(622262.0, 3362840.0, 100.0, 100.0), 2, 2)
        self.assertEqual(len(lons), 4)
        self.assertTrue(all(-97.73 < v < -97.70 for v in lons))
        self.assertTrue(all(30.38 < v < 30.41 for v in lats))


@override_settings(**TERRAIN_SETTINGS)
class TestBuild(SimpleTestCase):
    """The whole build with the remote DTM read replaced by a synthetic surface."""
    def setUp(self):
        self.root = tempfile.mkdtemp()
        write_json(os.path.join(self.root, "entwine_pointcloud", "ept.json"),
                   {"srs": {"authority": "EPSG", "horizontal": "32614"}, "bounds": BONER_BOUNDS})
        write_coords(self.root)
        self.items = [{"id": "travis", "collection": "texas-terrain-1m", "updated": "2025-09-01T00:00:00Z",
                       "href": "https://corral/travis.tif", "vertical_datum": "NAVD88", "surface": "ground",
                       "title": "Travis County", "gsd": 1.0}]

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def fake_read(self, items, crs, transform, width, height):
        out = np.full((height, width), 250.0, dtype=np.float32)
        out[0, 0] = np.nan  # one nodata corner
        return out, 1.0

    def test_build_writes_heights_in_scene_coordinates_on_the_ellipsoid(self):
        task = FakeTask(self.root)
        with mock.patch("app.terrain.discover_items", return_value=(["texas-terrain-1m"], self.items)), \
             mock.patch("app.terrain.read_terrain", side_effect=self.fake_read), \
             mock.patch("app.terrain.geoid_transformer", return_value=(None, "no grid")), \
             override_settings(TERRAIN_GEOID_SHIFT="-25.82"):
            doc = terrain.build(task)
        self.assertEqual(doc["status"], "ready", doc)
        self.assertEqual(doc["crs"], "EPSG:32614")
        self.assertEqual(doc["vertical"]["target"], "ellipsoidal")
        self.assertTrue(doc["vertical"]["applied"])
        self.assertAlmostEqual(doc["vertical"]["geoid_n_m"], -25.82)
        self.assertAlmostEqual(doc["z_range"][0], 250.0 - 25.82, places=3)
        # origin is the NW corner minus the RTC offset: west of and north of the cloud centre
        self.assertLess(doc["origin"][0], 622262.0 - 622452.0)
        self.assertGreater(doc["origin"][1], 3362840.0 - 3362648.0)
        self.assertEqual(doc["row_order"], "north-first")
        self.assertEqual(doc["items"][0]["id"], "travis")
        self.assertEqual(doc["heights_url"], "terrain/heights.bin")
        with open(os.path.join(self.root, "terrain", "heights.bin"), "rb") as f:
            raw = f.read()
        self.assertEqual(len(raw), 4 * doc["width"] * doc["height"])
        first = struct.unpack("<f", raw[:4])[0]
        self.assertTrue(first != first)  # NaN survives the round trip
        cached = terrain.read_cached(task)
        self.assertEqual(cached["params_hash"], doc["params_hash"])

    def test_orthometric_keeps_the_heights_and_says_why(self):
        task = FakeTask(self.root, stats={"spatial_refs": ["gps", "gcp"]})
        with mock.patch("app.terrain.discover_items", return_value=(["texas-terrain-1m"], self.items)), \
             mock.patch("app.terrain.read_terrain", side_effect=self.fake_read):
            doc = terrain.build(task)
        self.assertEqual(doc["vertical"]["target"], "orthometric")
        self.assertEqual(doc["spatial_refs"], ["gcp", "gps"])
        self.assertAlmostEqual(doc["z_range"][0], 250.0, places=3)

    def test_missing_geoid_grid_is_reported_as_not_applied(self):
        task = FakeTask(self.root)
        with mock.patch("app.terrain.discover_items", return_value=(["texas-terrain-1m"], self.items)), \
             mock.patch("app.terrain.read_terrain", side_effect=self.fake_read), \
             mock.patch("app.terrain.geoid_transformer", return_value=(None, "geoid grid not available on the worker")):
            doc = terrain.build(task)
        # no shift configured: the heights stay orthometric and the document says the datum was not applied
        self.assertEqual(doc["status"], "ready")
        self.assertFalse(doc["vertical"]["applied"])
        self.assertIn("geoid grid", doc["vertical"]["reason"])

    def test_no_terrain_for_the_area_is_a_cached_error(self):
        task = FakeTask(self.root)
        with mock.patch("app.terrain.discover_items", return_value=(["texas-terrain-1m"], [])):
            doc = terrain.build(task)
        self.assertEqual(doc["status"], "error")
        self.assertIn("No terrain is registered", doc["detail"])
        self.assertFalse(terrain.error_expired(doc))
        self.assertTrue(terrain.error_expired(dict(doc, generated_at="2020-01-01T00:00:00Z")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "terrain", "heights.bin")))

    def test_stale_when_settings_or_items_changed(self):
        task = FakeTask(self.root)
        with mock.patch("app.terrain.discover_items", return_value=(["texas-terrain-1m"], self.items)), \
             mock.patch("app.terrain.read_terrain", side_effect=self.fake_read), \
             mock.patch("app.terrain.geoid_transformer", return_value=(None, "no grid")), \
             override_settings(TERRAIN_GEOID_SHIFT="-25.82"):
            doc = terrain.build(task)
            self.assertFalse(terrain.is_stale(task, doc))
            with override_settings(TERRAIN_BUFFER=0.5):
                self.assertTrue(terrain.is_stale(task, doc))
        newer = [dict(self.items[0], updated="2026-01-01T00:00:00Z")]
        with mock.patch("app.terrain.discover_items", return_value=(["texas-terrain-1m"], newer)), \
             mock.patch("app.terrain.geoid_transformer", return_value=(None, "no grid")), \
             override_settings(TERRAIN_GEOID_SHIFT="-25.82"):
            self.assertTrue(terrain.is_stale(task, doc))


@override_settings(**TERRAIN_SETTINGS)
class TestTerrainApi(BootTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username="testuser")
        self.project = Project.objects.create(owner=self.user, name="terrain")
        self.task = Task.objects.create(project=self.project)
        self.url = "/api/projects/%s/tasks/%s/terrain" % (self.project.id, self.task.id)
        self.api = APIClient()
        self.api.force_authenticate(user=self.user)
        self.delay = mock.patch("worker.tasks.build_terrain.delay")
        self.delay_mock = self.delay.start()
        self.markers = mock.patch("app.terrain.mark_building", return_value=True)
        self.markers.start()
        mock.patch("app.terrain.release_building").start()

    def tearDown(self):
        self.delay.stop()
        mock.patch.stopall()
        shutil.rmtree(self.task.assets_path(), ignore_errors=True)
        super().tearDown()

    def test_disabled_without_a_stac_api(self):
        with override_settings(STAC_API_URL=""):
            self.assertEqual(self.api.get(self.url).status_code, status.HTTP_404_NOT_FOUND)

    def test_first_get_enqueues_a_build_and_answers_202(self):
        res = self.api.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(res.data["status"], "building")
        self.delay_mock.assert_called_once_with(str(self.task.id), None)

    def test_ready_cache_is_served(self):
        doc = {"status": "ready", "params": {}, "params_hash": "x", "width": 1, "height": 1}
        write_json(self.task.assets_path("terrain", "terrain.json"), doc)
        with mock.patch("app.terrain.is_stale", return_value=False):
            res = self.api.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["status"], "ready")
        self.delay_mock.assert_not_called()

    def test_stale_cache_is_rebuilt_for_editors_and_flagged_for_readers(self):
        doc = {"status": "ready", "params": {}, "params_hash": "x"}
        write_json(self.task.assets_path("terrain", "terrain.json"), doc)
        with mock.patch("app.terrain.is_stale", return_value=True):
            res = self.api.get(self.url)
            self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
            self.assertEqual(res.data["previous"]["status"], "ready")
            self.delay_mock.assert_called_once()

            reader = User.objects.create_user("reader", password="pw")
            assign_perm("view_project", reader, self.project)
            api = APIClient()
            api.force_authenticate(user=reader)
            res = api.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data["stale"])
        self.delay_mock.assert_called_once()  # readers do not trigger builds

    def test_cached_error_is_served_until_it_expires(self):
        write_json(self.task.assets_path("terrain", "terrain.json"),
                   {"status": "error", "detail": "No terrain is registered for this area", "generated_at": terrain._now_iso()})
        res = self.api.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["status"], "error")
        self.delay_mock.assert_not_called()
        write_json(self.task.assets_path("terrain", "terrain.json"),
                   {"status": "error", "detail": "old", "generated_at": "2020-01-01T00:00:00Z"})
        res = self.api.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        self.delay_mock.assert_called_once()

    def test_post_forces_a_rebuild_with_a_datum_and_needs_change_permission(self):
        res = self.api.post(self.url, {"datum": "orthometric"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        self.delay_mock.assert_called_once_with(str(self.task.id), "orthometric")

        res = self.api.post(self.url, {"datum": "sideways"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        reader = User.objects.create_user("reader2", password="pw")
        assign_perm("view_project", reader, self.project)
        api = APIClient()
        api.force_authenticate(user=reader)
        # the fork hides what the caller may not change: 404, as for the splat endpoints
        self.assertEqual(api.post(self.url, {}, format="json").status_code, status.HTTP_404_NOT_FOUND)

    def test_model_display_params_say_whether_terrain_is_offered(self):
        from webodm import settings as wo_settings
        with mock.patch.object(wo_settings, "STAC_API_URL", ""):
            self.assertFalse(self.task.get_model_display_params()["terrain_enabled"])
        with mock.patch.object(wo_settings, "STAC_API_URL", "https://stac.example/api/v1"):
            self.assertTrue(self.task.get_model_display_params()["terrain_enabled"])

    def test_other_users_cannot_see_the_terrain(self):
        other = User.objects.create_user("other", password="pw")
        api = APIClient()
        api.force_authenticate(user=other)
        self.assertEqual(api.get(self.url).status_code, status.HTTP_404_NOT_FOUND)
