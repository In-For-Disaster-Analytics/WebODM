"""Format, validation, and candidate tests for the Guided GCP service."""

import io
import math
import os
import tempfile
import unittest
from unittest import mock

from coreplugins.guidedgcp import gcp_service as service


class FakeTask:
    def __init__(self, root):
        self.root = root
        self.epsg = None

    def task_path(self, *parts):
        return os.path.join(self.root, *parts)

    def assets_path(self, *parts):
        return os.path.join(self.root, 'assets', *parts)


INVENTORY = [
    {'filename': 'DJI 001.JPG', 'width': 1000, 'height': 800,
     'gps': {'lon': -97.0, 'lat': 30.0, 'alt': 100.0}},
    {'filename': 'DJI 002.JPG', 'width': 1000, 'height': 800,
     'gps': {'lon': -97.01, 'lat': 30.01, 'alt': 100.0}},
]


class SurveyPreviewTests(unittest.TestCase):
    def test_csv_preview_and_checkpoint(self):
        csv_file = io.BytesIO(b'id,lon,lat,elevation,role\nA,-97,30,150,control\nB,-97.1,30.1,,checkpoint\n')
        result = service.preview_csv(csv_file, 'EPSG:4326')
        self.assertEqual(result['errors'], [])
        self.assertEqual([row['id'] for row in result['rows']], ['A', 'B'])
        self.assertEqual(result['rows'][1]['role'], 'checkpoint')
        self.assertIsNone(result['rows'][1]['z'])

    def test_conflicting_duplicate_is_row_error(self):
        result = service.preview_csv(
            io.BytesIO(b'id,x,y\nA,1,2\nA,2,3\n'), 'EPSG:4326')
        self.assertEqual(len(result['rows']), 1)
        self.assertIn('conflicting', result['errors'][0]['error'])

    def test_rejects_nonfinite_and_oversize(self):
        result = service.preview_csv(io.BytesIO(b'id,x,y\nA,nan,2\n'), 'EPSG:4326')
        self.assertEqual(result['rows'], [])
        self.assertEqual(result['errors'][0]['row'], 2)
        with self.assertRaisesRegex(ValueError, '1 MB'):
            service.preview_csv(io.BytesIO(b'x' * (service.MAX_CSV_BYTES + 1)), 'EPSG:4326')


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.task = FakeTask('/unused')
        self.patch = mock.patch.object(service, 'image_inventory', return_value=INVENTORY)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def draft(self, **changes):
        point = {
            'id': 'A', 'x': -97.0, 'y': 30.0, 'z': None,
            'source': 'survey', 'source_detail': 'Survey sheet', 'role': 'checkpoint',
            'observations': [{'filename': 'DJI 001.JPG', 'x': 500, 'y': 400}],
        }
        point.update(changes)
        return {'crs': 'EPSG:4326', 'points': [point]}

    def test_render_matches_odx_file_rules(self):
        text = service.render_gcp(self.task, self.draft())
        lines = text.splitlines()
        self.assertEqual(lines[0], 'EPSG:4326')
        self.assertEqual(lines[1].split(),
                         ['-97', '30', 'nan', '500', '400', 'DJI%20001.JPG', 'CHK-A'])
        self.assertTrue(math.isnan(float(lines[1].split()[2])))

    def test_approximate_point_cannot_be_checkpoint(self):
        with self.assertRaisesRegex(ValueError, 'surveyed'):
            service.validate_draft(self.task, self.draft(source='map'))

    def test_height_requires_declared_datum_and_units(self):
        with self.assertRaisesRegex(ValueError, 'height units'):
            service.validate_draft(self.task, self.draft(z=100))
        height_draft = self.draft(z=100)
        height_draft.update({'vertical_datum': 'orthometric', 'z_units': 'ft'})
        result = service.render_gcp(self.task, height_draft)
        self.assertEqual(result.splitlines()[1].split()[2], '30.48')
        self.assertEqual(service.validate_draft(self.task, height_draft)['z_units'], 'ft')

    def test_observation_must_reference_image_and_be_in_bounds(self):
        with self.assertRaisesRegex(ValueError, 'outside'):
            service.validate_draft(self.task, self.draft(observations=[
                {'filename': 'DJI 001.JPG', 'x': 1000, 'y': 0}]))
        with self.assertRaisesRegex(ValueError, 'Unknown'):
            service.validate_draft(self.task, self.draft(observations=[
                {'filename': '../DJI 001.JPG', 'x': 0, 'y': 0}]))

    def test_observation_source_is_kept_and_checked(self):
        draft = service.validate_draft(self.task, self.draft(observations=[
            {'filename': 'DJI 001.JPG', 'x': 10, 'y': 10, 'source': 'accepted'},
            {'filename': 'DJI 002.JPG', 'x': 20, 'y': 20}]))
        sources = [obs['source'] for obs in draft['points'][0]['observations']]
        self.assertEqual(sources, ['accepted', 'manual'])
        with self.assertRaisesRegex(ValueError, 'source'):
            service.validate_draft(self.task, self.draft(observations=[
                {'filename': 'DJI 001.JPG', 'x': 10, 'y': 10, 'source': 'auto'}]))

    def test_removed_proposals_are_kept_but_never_exported(self):
        draft = self.draft(observations=[{'filename': 'DJI 001.JPG', 'x': 10, 'y': 10}])
        draft['points'][0]['rejected'] = ['DJI 002.JPG', 'DJI 002.JPG', 'DJI 001.JPG']
        clean = service.validate_draft(self.task, draft)
        # Duplicates and images that carry a mark are dropped.
        self.assertEqual(clean['points'][0]['rejected'], ['DJI 002.JPG'])
        self.assertNotIn('DJI 002.JPG', service.render_gcp(self.task, clean))
        self.assertEqual(service.validate_draft(self.task, self.draft())['points'][0]['rejected'], [])
        draft['points'][0]['rejected'] = ['../DJI 002.JPG']
        with self.assertRaisesRegex(ValueError, 'Unknown removed image'):
            service.validate_draft(self.task, draft)
        draft['points'][0]['rejected'] = 'DJI 002.JPG'
        with self.assertRaisesRegex(ValueError, 'removed images'):
            service.validate_draft(self.task, draft)

    def test_rejects_id_injection(self):
        with self.assertRaisesRegex(ValueError, 'point ID'):
            service.validate_draft(self.task, self.draft(id='A\n0 0 0 0 0 bad'))

    def test_rejects_ambiguous_encoded_filename(self):
        self.assertFalse(service._image_name('DJI%20001.JPG'))

    def test_fresh_candidates_rank_gps_and_need_confirmation(self):
        result = service.candidates(self.task, {'x': -97.0, 'y': 30.0})
        self.assertEqual(result['candidates'][0]['filename'], 'DJI 001.JPG')
        self.assertEqual(result['candidates'][0]['mode'], 'gps')
        self.assertIsNone(result['candidates'][0]['x'])

    def test_projection_is_off_by_default(self):
        with mock.patch.object(service, '_projected_candidates', side_effect=AssertionError('projection called')):
            service.candidates(self.task, {'x': -97.0, 'y': 30.0})


class ImagePathTests(unittest.TestCase):
    def test_skips_symlink_and_nonimage_file(self):
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, 'photo.jpg'), 'wb') as fd:
                fd.write(b'x')
            with open(os.path.join(root, 'draft.json'), 'wb') as fd:
                fd.write(b'{}')
            os.symlink(os.path.join(root, 'photo.jpg'), os.path.join(root, 'link.jpg'))
            self.assertEqual(service._image_paths(FakeTask(root)),
                             [('photo.jpg', os.path.join(root, 'photo.jpg'))])

    @unittest.skipUnless(__import__('importlib').util.find_spec('PIL'), 'Pillow not installed')
    def test_crop_returns_raw_pixel_offsets(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'photo.jpg')
            Image.new('RGB', (100, 80), 'red').save(path)
            jpeg, left, top, width, height = service.crop_jpeg(
                FakeTask(root), 'photo.jpg', 90, 70, 32)
            self.assertEqual((left, top, width, height), (68, 48, 32, 32))
            self.assertEqual(Image.open(io.BytesIO(jpeg)).size, (32, 32))


# One shot of LS6 task d08a54b5 (project 1, EPSG:32604) and a point of its own point cloud.
# The expected pixels were produced by the independently validated reference projection in
# validation/validate_projection.py (2026-12-03); they lock the frame/rotation/distortion
# conventions, not an eyeballed mark.
REAL_CAMERA = {
    "projection_type": "brown", "width": 2048, "height": 1534,
    "focal_x": 0.6981808214549845, "focal_y": 0.6981808214549845,
    "c_x": -0.0012102415934889797, "c_y": -0.0038404731251807313,
    "k1": -0.08923232737626431, "k2": -0.028646301422613252,
    "p1": -0.00290998430459099, "p2": -0.0003529379974111576, "k3": -2.0216010000775884e-05,
}
REAL_SHOTS = {
    'DJI_20260409040218_0008_D.JPG': {
        'translation': [348694.7936961517, 6742930.480722766, 31.225976672145848],
        'rotation': [2.179733962585201, -0.20423536308452075, 0.10671611036637726]},
    'DJI_20260409040213_0007_D.JPG': {
        'translation': [348690.3039323353, 6742931.531084495, 31.22021989483048],
        'rotation': [2.1803905975554683, -0.20068854259380134, 0.10842830678783182]},
    'DJI_20260409040225_0009_D.JPG': {
        'translation': [348698.8179925973, 6742929.638307529, 31.203739642895314],
        'rotation': [2.1775854385436086, -0.21058630915249538, 0.10614841070397744]},
}
REAL_WORLD = (348696.187, 6742937.559, 26.127)
REAL_EXPECTED = {
    'DJI_20260409040218_0008_D.JPG': (1028.6236537766551, 756.9386539874153),
    'DJI_20260409040213_0007_D.JPG': (1766.3236742318245, 775.7075628711834),
    'DJI_20260409040225_0009_D.JPG': (376.42727135631617, 750.9541415373332),
}


def _real_shot(filename):
    props = {'filename': filename, 'camera': 'v2 dji m3m 2048 1534 brown 0.6666',
             'focal': REAL_CAMERA['focal_x'], 'width': 2048, 'height': 1534}
    props.update(REAL_SHOTS[filename])
    return props


@unittest.skipUnless(__import__('importlib').util.find_spec('numpy'), 'numpy not installed')
class ProjectionTests(unittest.TestCase):
    def test_real_ls6_brown_camera_matches_reference_projection(self):
        for filename, expected in REAL_EXPECTED.items():
            px, py, depth = service.project_world_point(_real_shot(filename), REAL_CAMERA, REAL_WORLD)
            self.assertAlmostEqual(px, expected[0], places=6, msg=filename)
            self.assertAlmostEqual(py, expected[1], places=6, msg=filename)
            self.assertGreater(depth, 0)

    def test_distortion_and_principal_point_are_applied(self):
        shot = _real_shot('DJI_20260409040218_0008_D.JPG')
        pinhole = dict(REAL_CAMERA, k1=0, k2=0, k3=0, p1=0, p2=0, c_x=0, c_y=0)
        px, py, _ = service.project_world_point(shot, REAL_CAMERA, REAL_WORLD)
        qx, qy, _ = service.project_world_point(shot, pinhole, REAL_WORLD)
        self.assertGreater(abs(px - qx) + abs(py - qy), 1.0)

    def test_perspective_model_uses_single_focal_and_radial_terms(self):
        camera = {'projection_type': 'perspective', 'width': 2592, 'height': 1944,
                  'focal': 0.8, 'k1': -0.0006, 'k2': -0.0334}
        shot = {'width': 2592, 'height': 1944, 'translation': [0.0, 0.0, 100.0],
                'rotation': [math.pi, 0.0, 0.0]}  # looking straight down, image x = world x
        px, py, depth = service.project_world_point(shot, camera, (10.0, 0.0, 0.0))
        x = 0.1
        expected = 0.8 * (1 + camera['k1'] * x * x + camera['k2'] * x ** 4) * x * 2592 + (2592 - 1) / 2.0
        self.assertAlmostEqual(px, expected, places=6)
        self.assertAlmostEqual(py, (1944 - 1) / 2.0, places=6)
        self.assertAlmostEqual(depth, 100.0)

    def test_points_behind_camera_or_far_outside_the_view_are_rejected(self):
        shot = _real_shot('DJI_20260409040218_0008_D.JPG')
        above = (REAL_WORLD[0], REAL_WORLD[1], 500.0)
        self.assertIsNone(service.project_world_point(shot, REAL_CAMERA, above))
        far = (REAL_WORLD[0] + 200.0, REAL_WORLD[1], REAL_WORLD[2])
        self.assertIsNone(service.project_world_point(shot, REAL_CAMERA, far))

    def test_camera_lookup_accepts_v2_prefix_and_rejects_unsupported_models(self):
        cameras = {'dji m3m 2048 1534 brown 0.6666': REAL_CAMERA,
                   'fish': {'projection_type': 'fisheye', 'focal': 0.5}}
        self.assertIs(service._camera_model(cameras, 'v2 dji m3m 2048 1534 brown 0.6666'), REAL_CAMERA)
        self.assertIs(service._camera_model(cameras, 'dji m3m 2048 1534 brown 0.6666'), REAL_CAMERA)
        self.assertIsNone(service._camera_model(cameras, 'v2 fish'))
        self.assertIsNone(service._camera_model(cameras, None))

    @unittest.skipUnless(__import__('importlib').util.find_spec('rasterio'), 'rasterio not installed')
    def test_candidates_project_into_real_shots_when_enabled(self):
        import json
        with tempfile.TemporaryDirectory() as root:
            task = FakeTask(root)
            task.epsg = 32604
            os.makedirs(os.path.join(root, 'assets', 'odm_report'))
            features = [{'type': 'Feature', 'properties': _real_shot(name)} for name in REAL_SHOTS]
            features.append({'type': 'Feature', 'properties': dict(_real_shot('DJI_20260409040218_0008_D.JPG'),
                                                                   filename='resized.JPG', width=1024, height=767)})
            with open(os.path.join(root, 'assets', 'odm_report', 'shots.geojson'), 'w') as fd:
                json.dump({'type': 'FeatureCollection', 'features': features}, fd)
            with open(os.path.join(root, 'assets', 'cameras.json'), 'w') as fd:
                json.dump({'dji m3m 2048 1534 brown 0.6666': REAL_CAMERA}, fd)
            inventory = [{'filename': name, 'width': 2048, 'height': 1534, 'gps': None} for name in REAL_SHOTS]
            inventory.append({'filename': 'resized.JPG', 'width': 2048, 'height': 1534, 'gps': None})
            point = {'crs': 'EPSG:32604', 'x': REAL_WORLD[0], 'y': REAL_WORLD[1], 'z': REAL_WORLD[2]}
            with mock.patch.object(service, 'image_inventory', return_value=inventory):
                result = service.candidates(task, point, enable_projection=True)
                self.assertEqual(service.candidates(task, point)['candidates'][0]['mode'], 'manual')
        by_name = {row['filename']: row for row in result['candidates']}
        self.assertEqual(set(by_name), set(REAL_SHOTS))  # the size-mismatched shot is skipped
        self.assertEqual(result['candidates'][0]['filename'], 'DJI_20260409040218_0008_D.JPG')  # most central first
        for name, expected in REAL_EXPECTED.items():
            self.assertEqual(by_name[name]['mode'], 'projection')
            self.assertAlmostEqual(by_name[name]['x'], expected[0], places=4)
            self.assertAlmostEqual(by_name[name]['y'], expected[1], places=4)


@unittest.skipUnless(__import__('importlib').util.find_spec('rasterio'), 'rasterio not installed')
class TransferTests(unittest.TestCase):
    """Predicting a point in other images from the marks a user has confirmed."""

    def setUp(self):
        import json
        self.dir = tempfile.TemporaryDirectory()
        root = self.dir.name
        self.task = FakeTask(root)
        self.task.epsg = 32604
        os.makedirs(os.path.join(root, 'assets', 'odm_report'))
        os.makedirs(os.path.join(root, 'assets', 'entwine_pointcloud'))
        features = [{'type': 'Feature', 'properties': _real_shot(name)} for name in REAL_SHOTS]
        with open(os.path.join(root, 'assets', 'odm_report', 'shots.geojson'), 'w') as fd:
            json.dump({'type': 'FeatureCollection', 'features': features}, fd)
        with open(os.path.join(root, 'assets', 'cameras.json'), 'w') as fd:
            json.dump({'dji m3m 2048 1534 brown 0.6666': REAL_CAMERA}, fd)
        with open(os.path.join(root, 'assets', 'entwine_pointcloud', 'ept.json'), 'w') as fd:
            json.dump({'boundsConforming': [348684.0, 6742926.0, 12.0, 348722.0, 6742962.0, 34.0]}, fd)
        self.inventory = [{'filename': name, 'width': 2048, 'height': 1534, 'gps': None} for name in REAL_SHOTS]
        patcher = mock.patch.object(service, 'image_inventory', return_value=self.inventory)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.dir.cleanup)

    def point(self, observations, offset=(0.0, 0.0)):
        # The point's own coordinates are deliberately off: marks must not depend on them.
        return {'crs': 'EPSG:32604', 'x': REAL_WORLD[0] + offset[0], 'y': REAL_WORLD[1] + offset[1], 'z': None,
                'observations': [{'filename': name, 'x': REAL_EXPECTED[name][0], 'y': REAL_EXPECTED[name][1]}
                                 for name in observations]}

    def test_two_marks_triangulate_and_predict_the_third_image(self):
        marked = ['DJI_20260409040213_0007_D.JPG', 'DJI_20260409040225_0009_D.JPG']
        result = service.candidates(self.task, self.point(marked, offset=(3.0, -2.0)), enable_projection=True)
        self.assertEqual(result['estimate']['method'], 'triangulated')
        self.assertLess(result['estimate']['residual_px'], 0.01)
        for got, want in zip(result['estimate']['world'], REAL_WORLD):
            self.assertAlmostEqual(got, want, delta=0.01)
        third = {row['filename']: row for row in result['candidates']}['DJI_20260409040218_0008_D.JPG']
        self.assertAlmostEqual(third['x'], REAL_EXPECTED['DJI_20260409040218_0008_D.JPG'][0], delta=0.5)
        self.assertAlmostEqual(third['y'], REAL_EXPECTED['DJI_20260409040218_0008_D.JPG'][1], delta=0.5)
        self.assertNotIn('segment', third)

    def test_one_mark_gives_a_line_through_the_true_position(self):
        result = service.candidates(self.task, self.point(['DJI_20260409040213_0007_D.JPG'], offset=(3.0, -2.0)),
                                    enable_projection=True)
        self.assertEqual(result['estimate']['method'], 'one_mark')
        rows = {row['filename']: row for row in result['candidates']}
        for name in ('DJI_20260409040218_0008_D.JPG', 'DJI_20260409040225_0009_D.JPG'):
            segment = rows[name]['segment']
            want = REAL_EXPECTED[name]
            distance = min(_point_segment_distance(want, a, b) for a, b in zip(segment, segment[1:]))
            self.assertLess(distance, 2.0, name)

    def test_accepted_proposals_do_not_feed_the_estimate(self):
        point = self.point(['DJI_20260409040213_0007_D.JPG'], offset=(3.0, -2.0))
        # A wildly wrong accepted proposal must not change the hand-placed estimate.
        point['observations'].append({'filename': 'DJI_20260409040225_0009_D.JPG', 'x': 5.0, 'y': 5.0, 'source': 'accepted'})
        result = service.candidates(self.task, point, enable_projection=True)
        self.assertEqual(result['estimate']['method'], 'one_mark')
        self.assertEqual(result['estimate']['marks'], 1)

    def test_marks_on_unknown_or_mismatched_images_are_ignored(self):
        point = self.point(['DJI_20260409040213_0007_D.JPG'])
        point['observations'].append({'filename': 'missing.JPG', 'x': 10, 'y': 10})
        point['observations'].append({'filename': '../escape.JPG', 'x': 10, 'y': 10})
        result = service.candidates(self.task, point, enable_projection=True)
        self.assertEqual(result['estimate']['marks'], 1)

    def unposed_marks(self, count):
        """Marks on photos that exist in the task but have no pose in the reconstruction."""
        names = ['unposed_{}.JPG'.format(i) for i in range(count)]
        self.inventory.extend({'filename': name, 'width': 2048, 'height': 1534, 'gps': None} for name in names)
        return [{'filename': name, 'x': 100 + i, 'y': 200} for i, name in enumerate(names)]

    def test_marks_on_unposed_photos_are_counted_and_explained(self):
        # Production case (gcp-2): 29 marks, but only one was on a photo the model positioned,
        # so the point was estimated from "one mark" with no hint that 28 were set aside.
        point = self.point(['DJI_20260409040213_0007_D.JPG'], offset=(3.0, -2.0))
        point['observations'].extend(self.unposed_marks(28))
        result = service.candidates(self.task, point, enable_projection=True)
        estimate = result['estimate']
        self.assertEqual(estimate['method'], 'one_mark')
        self.assertEqual((estimate['marks'], estimate['marks_total']), (1, 29))
        self.assertEqual(estimate['dropped'], {'no_pose': 28})
        self.assertIn('Used 1 of your 29 marks.', result['reason'])
        self.assertIn('28 in photos the reconstruction did not position', result['reason'])

    def test_every_mark_unposed_still_explains_the_empty_prediction(self):
        point = self.point([])
        point['observations'].extend(self.unposed_marks(2))
        result = service.candidates(self.task, point, enable_projection=True)
        self.assertNotIn('estimate', result)
        self.assertTrue(result['reason'].startswith('Used 0 of your 2 marks.'), result['reason'])

    def test_fully_used_marks_add_no_note(self):
        marked = ['DJI_20260409040213_0007_D.JPG', 'DJI_20260409040225_0009_D.JPG']
        result = service.candidates(self.task, self.point(marked), enable_projection=True)
        self.assertEqual((result['estimate']['marks'], result['estimate']['marks_total']), (2, 2))
        self.assertNotIn('Used', result['reason'])

    def test_marks_that_cannot_be_combined_say_why(self):
        marked = ['DJI_20260409040213_0007_D.JPG', 'DJI_20260409040225_0009_D.JPG']
        with mock.patch.object(service, '_triangulate_checked', return_value=(None, 'near_parallel')):
            result = service.candidates(self.task, self.point(marked, offset=(3.0, -2.0)), enable_projection=True)
        self.assertEqual(result['estimate']['method'], 'one_mark')
        self.assertIn('The 2 usable marks were not combined because the marks look at the point from almost the same direction',
                      result['reason'])

    def test_triangulation_names_its_failure(self):
        import numpy as np
        parallel = [(np.array([0.0, 0.0, 10.0]), np.array([0.0, 0.0, -1.0])),
                    (np.array([5.0, 0.0, 10.0]), np.array([0.0, 0.0, -1.0]))]
        self.assertEqual(service._triangulate_checked(parallel), (None, 'near_parallel'))
        facing = [(np.array([0.0, 0.0, 0.0]), np.array([1.0, 0.0, 0.0])),
                  (np.array([4.0, 1.0, 0.0]), np.array([1.0, 0.0, 0.0])),
                  (np.array([0.0, 0.0, 4.0]), np.array([0.0, 0.0, 1.0]))]
        point, failure = service._triangulate_checked(facing)
        self.assertIsNone(point)
        self.assertEqual(failure, 'behind_camera')

    def test_rays_that_diverge_do_not_triangulate(self):
        import numpy as np
        rays = [(np.array([0.0, 0.0, 10.0]), np.array([0.0, 0.0, -1.0])),
                (np.array([5.0, 0.0, 10.0]), np.array([0.0, 0.0, -1.0]))]
        self.assertIsNone(service._triangulate(rays))

    def test_footprints_cover_the_points_each_camera_sees(self):
        result = service.footprints(self.task)
        self.assertEqual(result['source'], 'cameras')
        self.assertEqual(result['ground'], [12.0, 34.0])
        from rasterio.warp import transform
        lon, lat = transform('EPSG:32604', 'EPSG:4326', [REAL_WORLD[0]], [REAL_WORLD[1]])
        for row in result['footprints']:
            self.assertGreaterEqual(len(row['polygon']), 3)
            self.assertTrue(_inside_polygon((lon[0], lat[0]), row['polygon']), row['filename'])

    def test_footprints_fall_back_to_gps_without_camera_poses(self):
        os.remove(self.task.assets_path('cameras.json'))
        self.inventory[0]['gps'] = {'lon': -161.78, 'lat': 60.79, 'alt': 30.0}
        result = service.footprints(self.task)
        self.assertEqual(result['source'], 'gps')
        self.assertEqual(result['footprints'][0]['center'], [-161.78, 60.79])
        self.assertIsNone(result['footprints'][0]['polygon'])


def _point_segment_distance(p, a, b):
    ax, ay = b[0] - a[0], b[1] - a[1]
    length = ax * ax + ay * ay
    t = 0.0 if length == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / length))
    return math.hypot(a[0] + t * ax - p[0], a[1] + t * ay - p[1])


def _inside_polygon(p, polygon):
    inside = False
    j = len(polygon) - 1
    for i in range(len(polygon)):
        a, b = polygon[i], polygon[j]
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]:
            inside = not inside
        j = i
    return inside


class SimilarViewTests(unittest.TestCase):
    """Near-identical views are grouped so distinct viewpoints are reviewed first."""

    @staticmethod
    def view(name, score, degrees):
        angle = math.radians(degrees)
        return ({'filename': name, 'score': score}, [math.sin(angle), 0.0, math.cos(angle)])

    def test_views_within_the_angle_follow_their_representative(self):
        rows = service._group_similar_views([
            self.view('a', 0.10, 0.0), self.view('a2', 0.12, 3.0), self.view('a3', 0.30, 6.0),
            self.view('b', 0.20, 25.0), self.view('b2', 0.15, 28.0), self.view('c', 0.40, -30.0)])
        self.assertEqual([row['filename'] for row in rows], ['a', 'b2', 'c', 'a2', 'b', 'a3'])
        by_name = {row['filename']: row for row in rows}
        self.assertEqual(by_name['a']['similar'], 2)
        self.assertEqual(by_name['b2']['similar'], 1)
        self.assertEqual(by_name['c']['similar'], 0)
        self.assertEqual(by_name['a3']['similar_to'], 'a')
        self.assertEqual(by_name['b']['similar_to'], 'b2')
        self.assertNotIn('similar_to', by_name['c'])

    def test_similar_views_join_the_nearest_representative(self):
        rows = service._group_similar_views([
            self.view('a', 0.1, 0.0), self.view('b', 0.2, 12.0), self.view('m', 0.3, 8.0)])
        self.assertEqual({row['filename']: row.get('similar_to') for row in rows}['m'], 'b')

    def test_returned_list_is_capped_with_representatives_first(self):
        views = [self.view('r%d' % i, i / 1000.0, i * 11.0 % 360) for i in range(30)]
        views += [self.view('s%d' % i, 0.5 + i / 1000.0, 0.5) for i in range(200)]
        rows = service._group_similar_views(views)
        self.assertEqual(len(rows), service.MAX_CANDIDATES)
        self.assertTrue(all('similar_to' not in row for row in rows[:30]))
        self.assertEqual(sum(1 for row in rows if 'similar_to' in row), service.MAX_CANDIDATES - 30)
        returned = {row['filename'] for row in rows}
        self.assertTrue(all(row['similar_to'] in returned for row in rows if 'similar_to' in row))


class InventoryCacheTests(unittest.TestCase):
    @unittest.skipUnless(__import__('importlib').util.find_spec('PIL'), 'Pillow not installed')
    def test_headers_are_read_once_and_again_only_when_a_file_changes(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as cache_dir:
            for name in ('a.jpg', 'b.jpg'):
                Image.new('RGB', (40, 30), 'red').save(os.path.join(root, name))
            cache = os.path.join(cache_dir, 'inventory', 'task.json')
            task = FakeTask(root)
            reads = []
            real = service._read_image_entry

            def counting(filename, path):
                reads.append(filename)
                return real(filename, path)
            with mock.patch.object(service, '_inventory_cache_path', return_value=cache), \
                    mock.patch.object(service, '_read_image_entry', side_effect=counting):
                first = service.image_inventory(task)
                second = service.image_inventory(task)
                self.assertEqual(first, second)
                self.assertEqual(sorted(reads), ['a.jpg', 'b.jpg'])
                Image.new('RGB', (80, 60), 'red').save(os.path.join(root, 'b.jpg'))
                os.utime(os.path.join(root, 'b.jpg'), ns=(1, 1))
                third = service.image_inventory(task)
            self.assertEqual(reads[2:], ['b.jpg'])
            self.assertEqual({i['filename']: i['width'] for i in third}, {'a.jpg': 40, 'b.jpg': 80})


class CropRegionTests(unittest.TestCase):
    @unittest.skipUnless(__import__('importlib').util.find_spec('numpy'), 'numpy not installed')
    def test_sixteen_bit_band_is_stretched_not_clipped_white(self):
        import numpy as np
        from PIL import Image
        with tempfile.TemporaryDirectory() as root:
            ramp = (np.tile(np.linspace(4000, 60000, 200), (100, 1))).astype(np.uint16)
            Image.fromarray(ramp, mode='I;16').save(os.path.join(root, 'band.tif'))
            jpeg, *_ = service.crop_jpeg(FakeTask(root), 'band.tif', None, None, 200, 200, 100)
            out = np.asarray(Image.open(io.BytesIO(jpeg)).convert('L'), dtype=float)
            self.assertLess(out[:, :20].mean(), 30)     # dark end of the ramp
            self.assertGreater(out[:, -20:].mean(), 225)  # bright end
            self.assertLess((out >= 254).mean(), 0.2)     # not a white image

    @unittest.skipUnless(__import__('importlib').util.find_spec('PIL'), 'Pillow not installed')
    def test_region_is_downsampled_and_reported_in_source_pixels(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as root:
            Image.new('RGB', (400, 300), 'blue').save(os.path.join(root, 'photo.jpg'))
            jpeg, left, top, width, height = service.crop_jpeg(
                FakeTask(root), 'photo.jpg', 200, 150, 100, region_w=400, region_h=300)
            self.assertEqual((left, top, width, height), (0, 0, 400, 300))
            self.assertEqual(Image.open(io.BytesIO(jpeg)).size, (100, 75))
            jpeg, left, top, width, height = service.crop_jpeg(
                FakeTask(root), 'photo.jpg', 390, 10, 64, region_w=64, region_h=40)
            self.assertEqual((left, top, width, height), (336, 0, 64, 40))
            self.assertEqual(Image.open(io.BytesIO(jpeg)).size, (64, 40))

    @unittest.skipUnless(__import__('importlib').util.find_spec('PIL'), 'Pillow not installed')
    def test_region_limits_are_enforced(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as root:
            Image.new('RGB', (100, 80), 'blue').save(os.path.join(root, 'photo.jpg'))
            with self.assertRaises(ValueError):
                service.crop_jpeg(FakeTask(root), 'photo.jpg', 50, 40, 4096)
            with self.assertRaises(ValueError):
                service.crop_jpeg(FakeTask(root), 'photo.jpg', 50, 40, 64, region_w=2, region_h=40)


if __name__ == '__main__':
    unittest.main()
