"""Focused API and task-handoff tests for the Guided GCP plugin.

The plugin ships disabled, so these tests call its DRF views directly. They
exercise the same authorization and file operations without enabling a plugin
or submitting work to a processing node.
"""

import os
import stat
import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.test import Client, override_settings
from guardian.shortcuts import assign_perm
from rest_framework.test import APIRequestFactory, force_authenticate

from app.models import Plugin, Project, Task
from app.tests.classes import BootTestCase
from nodeodm import status_codes

from . import api_views


class GuidedGCPApiTests(BootTestCase):
    def setUp(self):
        super().setUp()
        self.root = tempfile.TemporaryDirectory(prefix='guidedgcp-api-test-')
        self.addCleanup(self.root.cleanup)
        media_override = override_settings(MEDIA_ROOT=self.root.name)
        media_override.enable()
        self.addCleanup(media_override.disable)

        self.owner = User.objects.get(username='testuser')
        self.other = User.objects.get(username='testuser2')
        self.project = Project.objects.create(owner=self.owner, name='GCP API test')
        assign_perm('view_project', self.owner, self.project)
        assign_perm('change_project', self.owner, self.project)
        self.task = Task.objects.create(project=self.project, name='Flight', partial=True)
        os.makedirs(self.task.task_path(), exist_ok=True)
        for name in ('one.jpg', 'two.jpg'):
            with open(self.task.task_path(name), 'wb') as stream:
                stream.write(b'source image bytes')

        self.inventory = [
            {'filename': 'one.jpg', 'width': 1000, 'height': 800, 'gps': None},
            {'filename': 'two.jpg', 'width': 1000, 'height': 800, 'gps': None},
        ]
        inventory_patch = mock.patch.object(api_views.gcp_service, 'image_inventory', return_value=self.inventory)
        inventory_patch.start()
        self.addCleanup(inventory_patch.stop)
        draft_patch = mock.patch.object(
            api_views, '_draft_path',
            side_effect=lambda task: os.path.join(self.root.name, 'private-drafts', '{}.json'.format(task.id)),
        )
        draft_patch.start()
        self.addCleanup(draft_patch.stop)
        self.factory = APIRequestFactory()

    def call(self, view_class, method, data=None, user=None, task=None):
        task = task or self.task
        path = '/api/plugins/guidedgcp/task/{}/{}'.format(task.id, view_class.__name__.lower())
        request = getattr(self.factory, method.lower())(path, data=data, format='json')
        if user is not None:
            force_authenticate(request, user=user)
        return view_class.as_view()(request, pk=str(task.id))

    def draft(self):
        return {
            'revision': None,
            'crs': 'EPSG:4326',
            'vertical_datum': 'unknown',
            'z_units': 'unknown',
            'points': [{
                'id': 'G1', 'x': -97.0, 'y': 30.0, 'z': None,
                'source': 'survey', 'source_detail': 'Surveyed control', 'role': 'gcp',
                'observations': [
                    {'filename': 'one.jpg', 'x': 500, 'y': 400},
                    {'filename': 'two.jpg', 'x': 450, 'y': 390},
                ],
            }],
        }

    def save(self):
        response = self.call(api_views.DraftView, 'put', self.draft(), self.owner)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['revision']

    def test_public_task_does_not_expose_editor_to_anonymous_or_stranger(self):
        self.task.public = True
        self.task.save(update_fields=['public'])
        anonymous = self.call(api_views.StateView, 'get')
        self.assertIn(anonymous.status_code, (401, 403))
        stranger = self.call(api_views.StateView, 'get', user=self.other)
        self.assertEqual(stranger.status_code, 404)

    def test_plugin_workspace_mount_renders_for_project_viewer(self):
        Plugin.objects.filter(name='guidedgcp').update(enabled=True)
        client = Client()
        client.force_login(self.owner)
        response = client.get('/plugins/guidedgcp/task/{}/'.format(self.task.id))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-task-id="{}"'.format(self.task.id))

    def test_workspace_hands_basemaps_and_translations_to_the_script(self):
        Plugin.objects.filter(name='guidedgcp').update(enabled=True)
        client = Client()
        client.force_login(self.owner)
        url = '/plugins/guidedgcp/task/{}/'.format(self.task.id)
        response = client.get(url)
        self.assertContains(response, 'id="gcp-config"')
        self.assertContains(response, '<option value="esri">Esri Satellite</option>')
        self.assertEqual([item['id'] for item in response.context['gcp_config']['basemaps']], ['esri', 'osm'])
        custom = [{'id': 'local', 'name': 'Campus tiles', 'tile_url': 'https://tiles.example.org/{z}/{x}/{y}.png'}]
        with override_settings(WO_GUIDED_GCP_BASEMAPS=custom):
            response = client.get(url)
        self.assertContains(response, '<option value="local">Campus tiles</option>')
        self.assertNotContains(response, 'arcgisonline.com')

    def test_entry_button_script_is_served(self):
        Plugin.objects.filter(name='guidedgcp').update(enabled=True)
        client = Client()
        client.force_login(self.owner)
        response = client.get('/plugins/guidedgcp/load_buttons.js')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Guided GCPs')
        self.assertContains(response, "indexOf('change')")

    def test_plugin_workspace_is_a_404_not_a_500_without_access(self):
        # Fork (UX-28, nav-4)
        Plugin.objects.filter(name='guidedgcp').update(enabled=True)
        client = Client()
        client.force_login(self.other)
        response = client.get('/plugins/guidedgcp/task/{}/'.format(self.task.id))
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, 'ask the owner to share', status_code=404)
        anonymous = Client().get('/plugins/guidedgcp/task/{}/'.format(self.task.id))
        self.assertEqual(anonymous.status_code, 302)

    def test_project_viewer_cannot_write_draft(self):
        assign_perm('view_project', self.other, self.project)
        state = self.call(api_views.StateView, 'get', user=self.other)
        self.assertEqual(state.status_code, 200)
        denied = self.call(api_views.DraftView, 'put', self.draft(), self.other)
        self.assertEqual(denied.status_code, 404)

    def write_raster(self, path, values, crs='EPSG:4326', origin=(-97.01, 30.01), cell=0.005):
        import numpy as np
        import rasterio
        from rasterio.transform import from_origin
        os.makedirs(os.path.dirname(path), exist_ok=True)
        values = np.asarray(values, dtype='float32')
        with rasterio.open(path, 'w', driver='GTiff', width=values.shape[1], height=values.shape[0],
                           count=1, dtype='float32', crs=crs, nodata=-9999,
                           transform=from_origin(origin[0], origin[1], cell, cell)) as dataset:
            dataset.write(values, 1)

    def height(self, x=-97.0025, y=30.0025, source=None):
        body = {'point': {'x': x, 'y': y, 'crs': 'EPSG:4326'}}
        if source:
            body['source'] = source
        return self.call(api_views.HeightView, 'post', body, self.owner)

    @override_settings(STAC_API_URL='')
    def test_height_falls_back_to_task_dsm_without_terrain(self):
        self.write_raster(self.task.assets_path('odm_dem', 'dsm.tif'), [[123.5] * 4] * 4)
        response = self.height()
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        self.assertEqual(response.data['z'], 123.5)
        self.assertEqual(response.data['source'], 'dsm')
        self.assertEqual((response.data['datum'], response.data['units']), ('ellipsoidal', 'm'))
        self.assertFalse(response.data['edge'])
        self.assertIn('not configured', response.data['fallback_reason'])

    @override_settings(STAC_API_URL='')
    def test_height_without_any_source_explains_why(self):
        response = self.height()
        self.assertEqual(response.status_code, 400)
        self.assertIn('no DSM', str(response.data))

    @override_settings(STAC_API_URL='http://stac.test')
    def test_height_prefers_terrain_and_converts_navd88_to_ellipsoidal(self):
        import numpy as np
        self.write_raster(self.task.assets_path('odm_dem', 'dsm.tif'), [[123.5] * 4] * 4)
        # 1 m cells in UTM 14N around (-97.0025, 30.0025); a 6 m roof step east of the point.
        from pyproj import Transformer
        ex, ny = Transformer.from_crs('EPSG:4326', 'EPSG:32614', always_xy=True).transform(-97.0025, 30.0025)
        grid = np.full((20, 20), 200.0)
        grid[:, 11:] = 206.0
        dtm = os.path.join(self.root.name, 'travis_dtm_1m.tif')
        self.write_raster(dtm, grid, crs='EPSG:32614', origin=(ex - 10, ny + 10), cell=1.0)
        item = {'id': 'travis', 'collection': 'texas-terrain-1m', 'href': dtm,
                'vertical_datum': 'NAVD88', 'surface': 'buildings-in', 'title': 'Travis County'}
        with mock.patch('app.terrain.discover_items', return_value=(['texas-terrain-1m'], [item])), \
                mock.patch('app.terrain.geoid_separation', return_value=(np.array([-25.5]), {'applied': True})):
            response = self.height()
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        data = response.data
        self.assertEqual(data['source'], 'terrain')
        self.assertAlmostEqual(data['z'], 200.0 - 25.5, places=3)
        self.assertTrue(data['edge'])
        self.assertAlmostEqual(data['low'], 174.5, places=3)
        self.assertAlmostEqual(data['high'], 180.5, places=3)
        self.assertIn('Travis County', data['source_detail'])
        self.assertIn('-25.50', data['source_detail'])

    @override_settings(STAC_API_URL='http://stac.test')
    def test_height_falls_back_when_terrain_search_fails(self):
        self.write_raster(self.task.assets_path('odm_dem', 'dsm.tif'), [[123.5] * 4] * 4)
        with mock.patch('app.terrain.discover_items', side_effect=OSError('catalogue down')):
            response = self.height()
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        self.assertEqual(response.data['source'], 'dsm')
        self.assertIn('could not be searched', response.data['fallback_reason'])

    @override_settings(STAC_API_URL='')
    def test_height_rejects_unknown_source(self):
        self.assertEqual(self.height(source='orthophoto').status_code, 400)

    def test_height_source_is_kept_only_with_a_height(self):
        draft = self.draft()
        draft['vertical_datum'], draft['z_units'] = 'ellipsoidal', 'm'
        draft['points'][0].update({'z': 174.5, 'height_source': 'Texas Terrain 1 m lidar: Travis'})
        self.assertEqual(self.call(api_views.DraftView, 'put', draft, self.owner).status_code, 200)
        saved = api_views._read_record(self.task)['draft']['points'][0]
        self.assertEqual(saved['height_source'], 'Texas Terrain 1 m lidar: Travis')
        draft = self.draft()
        draft['revision'] = api_views._read_record(self.task)['revision']
        draft['points'][0]['height_source'] = 'stale'
        self.assertEqual(self.call(api_views.DraftView, 'put', draft, self.owner).status_code, 200)
        self.assertNotIn('height_source', api_views._read_record(self.task)['draft']['points'][0])

    def test_stale_draft_revision_conflicts_without_overwriting(self):
        revision = self.save()
        stale = self.draft()
        stale['revision'] = 'old-revision'
        stale['points'][0]['id'] = 'G2'
        response = self.call(api_views.DraftView, 'put', stale, self.owner)
        self.assertEqual(response.status_code, 409)
        record = api_views._read_record(self.task)
        self.assertEqual(record['revision'], revision)
        self.assertEqual(record['draft']['points'][0]['id'], 'G1')

    def test_export_is_attachment_and_does_not_change_task_inputs(self):
        revision = self.save()
        before = sorted(os.listdir(self.task.task_path()))
        response = self.call(api_views.ExportView, 'post', {'revision': revision}, self.owner)
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertTrue(response.content.startswith(b'EPSG:4326\n'))
        self.assertEqual(sorted(os.listdir(self.task.task_path())), before)
        self.assertFalse(os.path.exists(self.task.task_path('gcp_list.txt')))

    def test_apply_fresh_keeps_partial_task_and_is_idempotent(self):
        revision = self.save()
        response = self.call(api_views.ApplyView, 'post', {'revision': revision}, self.owner)
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        self.assertEqual(response.data['task_id'], str(self.task.id))
        with open(self.task.task_path('gcp_list.txt'), encoding='utf-8') as stream:
            self.assertIn('one.jpg', stream.read())
        self.task.refresh_from_db()
        self.assertTrue(self.task.partial)
        self.assertIsNone(self.task.status)
        again = self.call(api_views.ApplyView, 'post', {'revision': revision}, self.owner)
        self.assertEqual(again.status_code, 200)
        self.assertTrue(again.data['already_applied'])
        self.assertEqual(Task.objects.filter(project=self.project).count(), 1)

    def test_approximate_apply_requires_explicit_acknowledgement(self):
        draft = self.draft()
        draft['points'][0]['source'] = 'map'
        draft['points'][0]['source_detail'] = 'ESRI Satellite'
        response = self.call(api_views.DraftView, 'put', draft, self.owner)
        self.assertEqual(response.status_code, 200, response.data)
        revision = response.data['revision']
        denied = self.call(api_views.ApplyView, 'post', {'revision': revision}, self.owner)
        self.assertEqual(denied.status_code, 400)
        self.assertFalse(os.path.exists(self.task.task_path('gcp_list.txt')))
        accepted = self.call(api_views.ApplyView, 'post',
                             {'revision': revision, 'acknowledge_approximate': True}, self.owner)
        self.assertEqual(accepted.status_code, 200)

    def test_completed_apply_creates_input_only_private_partial_task(self):
        self.task.partial = False
        self.task.status = status_codes.COMPLETED
        self.task.public = True
        self.task.uuid = 'old-node-uuid'
        self.task.submitted_by = self.owner
        self.task.available_assets = ['orthophoto.tif']
        self.task.options = [{'name': 'rerun-from', 'value': 'dataset'},
                             {'name': 'feature-quality', 'value': 'high'}]
        self.task.save()
        with open(self.task.task_path('gcp_list.txt'), 'w', encoding='utf-8') as stream:
            stream.write('old control file\n')
        os.makedirs(self.task.assets_path(), exist_ok=True)
        with open(self.task.assets_path('cameras.json'), 'w', encoding='utf-8') as stream:
            stream.write('{}')
        os.chmod(self.task.task_path(), 0o2771)
        revision = self.save()
        response = self.call(api_views.ApplyView, 'post', {'revision': revision}, self.owner)
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        target = Task.objects.get(pk=response.data['task_id'])
        self.assertNotEqual(target.id, self.task.id)
        # Processing runs as another user via group access; a private 0700 folder fails with EACCES.
        self.assertEqual(stat.S_IMODE(os.stat(target.task_path()).st_mode), 0o2771)
        self.assertTrue(target.partial)
        self.assertFalse(target.public)
        self.assertFalse(target.public_edit)
        self.assertEqual(target.uuid, '')
        self.assertIsNone(target.status)
        self.assertIsNone(target.submitted_by)
        self.assertEqual(target.available_assets, [])
        self.assertEqual(target.resize_to, -1)
        self.assertEqual(target.options, [{'name': 'feature-quality', 'value': 'high'}])
        self.assertEqual(sorted(os.listdir(target.task_path())),
                         ['gcp_list.txt', 'one.jpg', 'two.jpg'])
        with open(self.task.task_path('gcp_list.txt'), encoding='utf-8') as stream:
            self.assertEqual(stream.read(), 'old control file\n')
        again = self.call(api_views.ApplyView, 'post', {'revision': revision}, self.owner)
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.data['task_id'], str(target.id))
        self.assertTrue(again.data['already_applied'])

    def complete_source(self):
        self.task.partial = False
        self.task.status = status_codes.COMPLETED
        self.task.save(update_fields=['partial', 'status'])

    def test_copy_links_back_to_its_source_and_the_source_reports_the_copy(self):
        self.complete_source()
        revision = self.save()
        applied = self.call(api_views.ApplyView, 'post', {'revision': revision}, self.owner)
        target = Task.objects.get(pk=applied.data['task_id'])
        copy_state = self.call(api_views.StateView, 'get', user=self.owner, task=target)
        self.assertEqual(copy_state.status_code, 200)
        self.assertEqual(copy_state.data['source_task']['id'], str(self.task.id))
        self.assertIsNone(copy_state.data['applied_task'])
        source_state = self.call(api_views.StateView, 'get', user=self.owner)
        self.assertIsNone(source_state.data['source_task'])
        self.assertEqual(source_state.data['applied_task']['id'], str(target.id))
        self.assertIsNone(source_state.data['applied_task']['status'])
        target.status = status_codes.FAILED
        target.save(update_fields=['status'])
        source_state = self.call(api_views.StateView, 'get', user=self.owner)
        self.assertEqual(source_state.data['applied_task']['status'], status_codes.FAILED)

    def test_copy_reports_whether_it_ever_reached_the_processing_node(self):
        self.complete_source()
        revision = self.save()
        target = Task.objects.get(pk=self.call(api_views.ApplyView, 'post', {'revision': revision}, self.owner).data['task_id'])
        target.status = status_codes.FAILED
        target.save(update_fields=['status'])
        summary = self.call(api_views.StateView, 'get', user=self.owner).data['applied_task']
        self.assertFalse(summary['ran_on_node'])  # failed before the node accepted it: no uuid
        target.uuid = 'node-uuid-1'
        target.save(update_fields=['uuid'])
        summary = self.call(api_views.StateView, 'get', user=self.owner).data['applied_task']
        self.assertTrue(summary['ran_on_node'])

    def test_an_unrelated_task_has_no_source(self):
        self.complete_source()
        self.save()
        other = Task.objects.create(project=self.project, name='Other flight', partial=True)
        state = self.call(api_views.StateView, 'get', user=self.owner, task=other)
        self.assertIsNone(state.data['source_task'])

    def test_failed_copy_can_be_replaced_by_applying_again(self):
        self.complete_source()
        revision = self.save()
        first = self.call(api_views.ApplyView, 'post', {'revision': revision}, self.owner).data['task_id']
        target = Task.objects.get(pk=first)
        target.status = status_codes.FAILED
        target.save(update_fields=['status'])
        # Without the explicit request the saved copy is still returned; "false" is not a request
        plain = self.call(api_views.ApplyView, 'post', {'revision': revision}, self.owner)
        self.assertEqual(plain.data['task_id'], first)
        for refused in ('false', '0', False, ''):
            declined = self.call(api_views.ApplyView, 'post', {'revision': revision, 'reapply': refused}, self.owner)
            self.assertEqual(declined.data['task_id'], first, refused)
        again = self.call(api_views.ApplyView, 'post', {'revision': revision, 'reapply': True}, self.owner)
        self.assertEqual(again.status_code, 200, getattr(again, 'data', None))
        self.assertNotEqual(again.data['task_id'], first)
        self.assertFalse(again.data['already_applied'])
        self.assertTrue(again.data['submittable'])

    def test_reapply_does_not_replace_a_copy_that_is_still_running_or_done(self):
        self.complete_source()
        revision = self.save()
        first = self.call(api_views.ApplyView, 'post', {'revision': revision}, self.owner).data['task_id']
        target = Task.objects.get(pk=first)
        for code in (status_codes.RUNNING, status_codes.COMPLETED, None):
            target.status = code
            target.save(update_fields=['status'])
            response = self.call(api_views.ApplyView, 'post', {'revision': revision, 'reapply': True}, self.owner)
            self.assertEqual(response.data['task_id'], first)
            self.assertTrue(response.data['already_applied'])

    def test_apply_record_failure_rolls_back_new_task_files(self):
        self.task.partial = False
        self.task.status = status_codes.COMPLETED
        self.task.save(update_fields=['partial', 'status'])
        revision = self.save()
        with mock.patch.object(api_views, '_write_record', side_effect=OSError('draft store unavailable')):
            with self.assertRaises(OSError):
                self.call(api_views.ApplyView, 'post', {'revision': revision}, self.owner)
        self.assertEqual(Task.objects.filter(project=self.project).count(), 1)
        task_parent = os.path.dirname(os.path.normpath(self.task.task_path()))
        self.assertEqual(sorted(os.listdir(task_parent)), [str(self.task.id)])

    def test_apply_record_failure_restores_fresh_task_inputs(self):
        revision = self.save()
        with mock.patch.object(api_views, '_write_record', side_effect=OSError('draft store unavailable')):
            with self.assertRaises(OSError):
                self.call(api_views.ApplyView, 'post', {'revision': revision}, self.owner)
        self.assertEqual(sorted(os.listdir(self.task.task_path())), ['one.jpg', 'two.jpg'])
        self.task.refresh_from_db()
        self.assertTrue(self.task.partial)

