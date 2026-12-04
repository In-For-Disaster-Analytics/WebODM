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

    def test_project_viewer_cannot_write_draft(self):
        assign_perm('view_project', self.other, self.project)
        state = self.call(api_views.StateView, 'get', user=self.other)
        self.assertEqual(state.status_code, 200)
        denied = self.call(api_views.DraftView, 'put', self.draft(), self.other)
        self.assertEqual(denied.status_code, 404)

    def test_height_samples_dsm_but_reports_unknown_vertical_reference(self):
        import numpy as np
        import rasterio
        from rasterio.transform import from_origin

        path = self.task.assets_path('odm_dem', 'dsm.tif')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with rasterio.open(path, 'w', driver='GTiff', width=4, height=4,
                           count=1, dtype='float32', crs='EPSG:4326',
                           transform=from_origin(-97.01, 30.01, 0.005, 0.005)) as dataset:
            dataset.write(np.full((4, 4), 123.5, dtype='float32'), 1)
        response = self.call(api_views.HeightView, 'post', {
            'point': {'x': -97.0025, 'y': 30.0025, 'crs': 'EPSG:4326'},
        }, self.owner)
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        self.assertEqual(response.data['z'], 123.5)
        self.assertEqual(response.data['datum'], 'unknown')
        self.assertEqual(response.data['units'], 'unknown')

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

