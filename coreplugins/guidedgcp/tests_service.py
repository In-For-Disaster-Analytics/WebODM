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


if __name__ == '__main__':
    unittest.main()
