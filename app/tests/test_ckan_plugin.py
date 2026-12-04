import json
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APIClient

from app.models import Project, Task
from app.tests.classes import BootTestCase
from nodeodm import status_codes

from coreplugins.ckan import publisher


# ── Pure unit tests (no DB needed, but BootTestCase is fine) ─────────────────

class TestInferFormat(BootTestCase):
    def test_known_extensions(self):
        self.assertEqual(publisher._infer_format('orthophoto.tif'), 'GTiff')
        self.assertEqual(publisher._infer_format('georeferenced_model.laz'), 'LAZ')
        self.assertEqual(publisher._infer_format('georeferenced_model.las'), 'LAS')
        self.assertEqual(publisher._infer_format('georeferenced_model.ply'), 'PLY')
        self.assertEqual(publisher._infer_format('report.pdf'), 'PDF')
        self.assertEqual(publisher._infer_format('cameras.json'), 'JSON')
        self.assertEqual(publisher._infer_format('all.zip'), 'ZIP')

    def test_unknown_extension(self):
        self.assertEqual(publisher._infer_format('file.xyz'), 'XYZ')

    def test_no_extension(self):
        self.assertEqual(publisher._infer_format('noextension'), 'OTHER')


class TestBuildRemoteResources(BootTestCase):
    def _make_task(self, assets):
        task = MagicMock()
        task.id = 42
        task.project_id = 7
        task.available_assets = assets
        return task

    def _make_request(self, base='https://webodm.example.com'):
        req = MagicMock()
        req.build_absolute_uri.return_value = base + '/'
        return req

    def test_includes_publishable_assets(self):
        task = self._make_task(['orthophoto.tif', 'report.pdf'])
        req = self._make_request()
        resources = publisher.build_remote_resources(task, req)
        urls = [r['url'] for r in resources]
        self.assertIn('https://webodm.example.com/api/projects/7/tasks/42/download/orthophoto.tif', urls)
        self.assertIn('https://webodm.example.com/api/projects/7/tasks/42/download/report.pdf', urls)

    def test_excludes_non_publishable_assets(self):
        task = self._make_task(['cameras.json', 'shots.geojson', 'orthophoto.tif'])
        req = self._make_request()
        resources = publisher.build_remote_resources(task, req)
        names = [r['name'] for r in resources]
        self.assertNotIn('Camera Parameters (JSON)', names)
        self.assertIn('Orthophoto (GeoTIFF)', names)

    def test_always_includes_viewer_links(self):
        task = self._make_task([])
        req = self._make_request()
        resources = publisher.build_remote_resources(task, req)
        formats = [r['format'] for r in resources]
        self.assertIn('HTML', formats)
        urls = [r['url'] for r in resources]
        self.assertTrue(any('/map/' in u for u in urls))
        self.assertTrue(any('/3d/' in u for u in urls))

    def test_correct_format_labels(self):
        task = self._make_task(['orthophoto.tif', 'georeferenced_model.laz'])
        req = self._make_request()
        resources = publisher.build_remote_resources(task, req)
        by_name = {r['name']: r['format'] for r in resources}
        self.assertEqual(by_name['Orthophoto (GeoTIFF)'], 'GTiff')
        self.assertEqual(by_name['Point Cloud (LAZ)'], 'LAZ')


class TestBuildTags(BootTestCase):
    def _make_task(self, assets, stats=None):
        task = MagicMock()
        task.available_assets = assets
        task.assets_path = MagicMock(return_value='/nonexistent/cameras.json')
        task.get_statistics = MagicMock(return_value=stats or {})
        return task

    def test_base_tags_always_present(self):
        task = self._make_task([])
        tags = publisher.build_tags(task)
        for base in ('drone', 'uas', 'sfm', 'webodm'):
            self.assertIn(base, tags)

    def test_orthophoto_tag(self):
        task = self._make_task(['orthophoto.tif'])
        self.assertIn('orthophoto', publisher.build_tags(task))

    def test_point_cloud_tag(self):
        task = self._make_task(['georeferenced_model.laz'])
        self.assertIn('point-cloud', publisher.build_tags(task))

    def test_elevation_tags(self):
        task = self._make_task(['dsm.tif', 'dtm.tif'])
        tags = publisher.build_tags(task)
        self.assertIn('dsm', tags)
        self.assertIn('dtm', tags)
        self.assertIn('elevation', tags)

    def test_gcp_tag(self):
        task = self._make_task([], stats={'spatial_refs': ['gcp']})
        self.assertIn('gcp-controlled', publisher.build_tags(task))

    def test_tags_sorted(self):
        task = self._make_task(['orthophoto.tif', 'dsm.tif'])
        tags = publisher.build_tags(task)
        self.assertEqual(tags, sorted(tags))


# ── View integration tests ────────────────────────────────────────────────────

AGENT_URL = 'https://agent.example.com'


def _make_completed_task(user, **fields):
    project = Project.objects.get(owner=user)
    task = Task.objects.create(
        project=project,
        name='Test Task',
        status=status_codes.COMPLETED,
        images_count=10,
        **fields
    )
    return task


def _store():
    from app.plugins.data_store import GlobalDataStore
    return GlobalDataStore('ckan')


def _start_conversation(task, user, thread_id='thread-abc'):
    """Record a conversation as ChatStartView does."""
    _store().set_json(f'task_{task.id}_ckan_publish', {
        'status': 'idle', 'thread_id': thread_id, 'started_by': user.id,
        'owner_org': 'my-org',
    })


class TestChatStartView(BootTestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.get(username='testuser')
        self.client.force_authenticate(user=self.user)

    def test_503_when_agent_not_configured(self):
        task = _make_completed_task(self.user)
        with override_settings(WO_DSO_AGENT_URL=''):
            res = self.client.post(f'/api/plugins/ckan/task/{task.id}/chat/start')
        self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    def test_400_when_task_not_completed(self):
        project = Project.objects.get(owner=self.user)
        task = Task.objects.create(project=project, name='Pending Task',
                                   status=status_codes.RUNNING, images_count=1)
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL):
            with patch('coreplugins.ckan.api_views.publisher.get_user_tapis_jwt',
                       return_value='fake-jwt'):
                res = self.client.post(f'/api/plugins/ckan/task/{task.id}/chat/start')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_403_when_no_tapis_token(self):
        task = _make_completed_task(self.user)
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL):
            with patch('coreplugins.ckan.api_views.publisher.get_user_tapis_jwt',
                       side_effect=RuntimeError('No Tapis token')):
                res = self.client.post(f'/api/plugins/ckan/task/{task.id}/chat/start')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_201_on_success(self):
        task = _make_completed_task(self.user)
        fake_agent_response = {
            'thread_id': 'thread-abc',
            'status': 'completed',
            'result': {'review_markdown': 'Here is the proposed metadata.'},
        }
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL):
            with patch('coreplugins.ckan.api_views.publisher.get_user_tapis_jwt',
                       return_value='fake-jwt'), \
                 patch('coreplugins.ckan.api_views.publisher.build_remote_resources',
                       return_value=[]), \
                 patch('coreplugins.ckan.api_views.publisher.build_dataset',
                       return_value={'title': 'Test'}), \
                 patch('coreplugins.ckan.api_views.requests.post') as mock_post:
                mock_post.return_value.status_code = 200
                mock_post.return_value.json.return_value = fake_agent_response
                mock_post.return_value.raise_for_status = MagicMock()
                res = self.client.post(f'/api/plugins/ckan/task/{task.id}/chat/start')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.json()
        self.assertEqual(data['thread_id'], 'thread-abc')
        self.assertIn('message', data)

    def test_response_includes_timestamp_in_store(self):
        task = _make_completed_task(self.user)
        from app.plugins.data_store import GlobalDataStore
        ds = GlobalDataStore('ckan')

        fake_agent_response = {
            'thread_id': 'thread-ts',
            'status': 'completed',
            'result': {'review_markdown': 'Metadata.'},
        }
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL):
            with patch('coreplugins.ckan.api_views.publisher.get_user_tapis_jwt',
                       return_value='fake-jwt'), \
                 patch('coreplugins.ckan.api_views.publisher.build_remote_resources',
                       return_value=[]), \
                 patch('coreplugins.ckan.api_views.publisher.build_dataset',
                       return_value={'title': 'Test'}), \
                 patch('coreplugins.ckan.api_views.requests.post') as mock_post:
                mock_post.return_value.json.return_value = fake_agent_response
                mock_post.return_value.raise_for_status = MagicMock()
                self.client.post(f'/api/plugins/ckan/task/{task.id}/chat/start')

        record = ds.get_json(f'task_{task.id}_ckan_publish', {})
        self.assertIn('timestamp', record)
        self.assertRegex(record['timestamp'], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')


class TestChatConfirmView(BootTestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.get(username='testuser')
        self.client.force_authenticate(user=self.user)

    def test_400_when_no_thread_id(self):
        task = _make_completed_task(self.user)
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL):
            res = self.client.post(f'/api/plugins/ckan/task/{task.id}/chat/confirm',
                                   data={}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def _confirm(self, task, **data):
        from django.core.cache import cache
        self.addCleanup(cache.delete, publisher.publish_lock_key(task.id))
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL):
            with patch('coreplugins.ckan.api_views.run_function_async') as mock_async:
                res = self.client.post(
                    f'/api/plugins/ckan/task/{task.id}/chat/confirm',
                    data=data, format='json',
                )
        return res, mock_async

    def test_202_queues_celery_task(self):
        task = _make_completed_task(self.user)
        _start_conversation(task, self.user)
        res, mock_async = self._confirm(task, thread_id='thread-abc', make_public=True)
        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        mock_async.assert_called_once()

    def test_confirm_sets_timestamp_in_store(self):
        task = _make_completed_task(self.user)
        _start_conversation(task, self.user)
        self._confirm(task, thread_id='thread-abc', make_public=True)

        record = _store().get_json(f'task_{task.id}_ckan_publish', {})
        self.assertIn('timestamp', record)
        # The conversation owner and organisation survive the confirm.
        self.assertEqual(record['started_by'], self.user.id)
        self.assertEqual(record['owner_org'], 'my-org')

    def test_private_task_needs_explicit_consent(self):
        task = _make_completed_task(self.user)
        _start_conversation(task, self.user)
        res, mock_async = self._confirm(task, thread_id='thread-abc')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        mock_async.assert_not_called()
        self.assertFalse(Task.objects.get(id=task.id).public)

    def test_public_task_needs_no_consent(self):
        task = _make_completed_task(self.user, public=True)
        _start_conversation(task, self.user)
        res, _ = self._confirm(task, thread_id='thread-abc')
        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)

    def test_403_for_another_users_conversation(self):
        task = _make_completed_task(self.user)
        other = User.objects.get(username='testsuperuser')
        _start_conversation(task, other)
        res, mock_async = self._confirm(task, thread_id='thread-abc', make_public=True)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        mock_async.assert_not_called()

    def test_403_for_a_stale_thread(self):
        task = _make_completed_task(self.user)
        _start_conversation(task, self.user, thread_id='thread-new')
        res, mock_async = self._confirm(task, thread_id='thread-old', make_public=True)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        mock_async.assert_not_called()


class TestChatMessageView(BootTestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.get(username='testuser')
        self.client.force_authenticate(user=self.user)

    def test_403_for_another_users_conversation(self):
        task = _make_completed_task(self.user)
        _start_conversation(task, User.objects.get(username='testsuperuser'))
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL):
            with patch('coreplugins.ckan.api_views.requests.post') as mock_post:
                res = self.client.post(
                    f'/api/plugins/ckan/task/{task.id}/chat/message',
                    data={'thread_id': 'thread-abc', 'message': 'hi'}, format='json',
                )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        mock_post.assert_not_called()


class TestPublishNeedsEditRights(BootTestCase):
    """Publishing changes the task, so viewing it is not enough (Will, 2026-12-04)."""

    def setUp(self):
        from guardian.shortcuts import assign_perm
        self.owner = User.objects.get(username='testuser')
        self.viewer = User.objects.get(username='testuser2')
        self.task = _make_completed_task(self.owner, public=True)
        assign_perm('view_project', self.viewer, self.task.project)

    def _post(self, client, route, data=None):
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL):
            with patch('coreplugins.ckan.api_views.requests.post') as mock_post, \
                 patch('coreplugins.ckan.api_views.run_function_async') as mock_async:
                res = client.post(f'/api/plugins/ckan/task/{self.task.id}/{route}',
                                  data=data or {}, format='json')
        mock_post.assert_not_called()
        mock_async.assert_not_called()
        return res

    def test_viewer_and_anonymous_get_404(self):
        _start_conversation(self.task, self.viewer)
        viewer = APIClient()
        viewer.force_authenticate(user=self.viewer)
        for client in (viewer, APIClient()):
            for route in ('chat/start', 'chat/message', 'chat/confirm'):
                res = self._post(client, route, {'thread_id': 'thread-abc', 'message': 'x'})
                self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND, route)

    def test_viewer_can_still_read_the_status(self):
        viewer = APIClient()
        viewer.force_authenticate(user=self.viewer)
        res = viewer.get(f'/api/plugins/ckan/task/{self.task.id}/publish-status')
        self.assertEqual(res.status_code, status.HTTP_200_OK)


class TestApplyCkanPublish(BootTestCase):
    """The Celery job makes the task public only after CKAN has the dataset."""

    def setUp(self):
        self.user = User.objects.get(username='testuser')

    def _apply(self, task, agent_result=None, agent_error=None):
        from app.models.oauth2 import TapisOAuth2Client, TapisOAuth2Token
        _start_conversation(task, self.user)
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch.object(TapisOAuth2Client, 'objects'), \
             patch.object(TapisOAuth2Token, 'objects') as tokens, \
             patch('requests.post') as mock_post:
            tokens.get.return_value.get_valid_access_token.return_value = 'fake-jwt'
            if agent_error:
                mock_post.side_effect = agent_error
            else:
                mock_post.return_value.json.return_value = agent_result
            publisher.apply_ckan_publish(str(task.id), 'thread-abc', self.user.id)
        task.refresh_from_db()
        return _store().get_json(f'task_{task.id}_ckan_publish', {})

    def test_success_makes_a_private_task_public(self):
        task = _make_completed_task(self.user)
        record = self._apply(task, {'status': 'completed', 'result': {
            'dataset_url': 'https://ckan.example.com/dataset/x', 'owner_org': 'my-org',
            'resource_created': 2, 'resource_count': 2}})
        self.assertTrue(task.public)
        self.assertEqual(task.ckan_url, 'https://ckan.example.com/dataset/x')
        self.assertEqual(record['status'], 'success')
        self.assertFalse(record['was_public'])
        self.assertTrue(record['made_public'])
        self.assertEqual(record['started_by'], self.user.id)

    def test_success_on_a_public_task_changes_nothing(self):
        task = _make_completed_task(self.user, public=True)
        record = self._apply(task, {'status': 'completed', 'result': {
            'dataset_url': 'https://ckan.example.com/dataset/x'}})
        self.assertTrue(task.public)
        self.assertTrue(record['was_public'])
        self.assertFalse(record['made_public'])

    def test_failure_leaves_the_task_private(self):
        import requests
        task = _make_completed_task(self.user)
        record = self._apply(task, agent_error=requests.exceptions.ConnectionError('down'))
        self.assertFalse(task.public)
        self.assertEqual(task.ckan_url, None)
        self.assertEqual(record['status'], 'error')
        self.assertEqual(record['started_by'], self.user.id)

    def test_no_dataset_url_leaves_the_task_private(self):
        task = _make_completed_task(self.user)
        record = self._apply(task, {'status': 'failed', 'result': {'error': 'CKAN said no'}})
        self.assertFalse(task.public)
        self.assertEqual(record['status'], 'error')
        self.assertIn('CKAN said no', record['error'])


class TestPublishStatusView(BootTestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.get(username='testuser')
        self.client.force_authenticate(user=self.user)

    def test_returns_idle_when_no_store_record(self):
        task = _make_completed_task(self.user)
        res = self.client.get(f'/api/plugins/ckan/task/{task.id}/publish-status')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertIn('status', data)

    def test_returns_ckan_url_from_task_field(self):
        project = Project.objects.get(owner=self.user)
        task = Task.objects.create(
            project=project,
            name='Published Task',
            status=status_codes.COMPLETED,
            images_count=1,
            ckan_url='https://ckan.tacc.utexas.edu/dataset/test-dataset',
        )
        res = self.client.get(f'/api/plugins/ckan/task/{task.id}/publish-status')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.json()['ckan_url'],
                         'https://ckan.tacc.utexas.edu/dataset/test-dataset')


class TestCkanUrlReadOnly(BootTestCase):
    """ckan_url must not be writable via the task PATCH endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.get(username='testuser')
        self.client.force_authenticate(user=self.user)

    def test_ckan_url_ignored_on_patch(self):
        project = Project.objects.get(owner=self.user)
        task = Task.objects.create(
            project=project,
            name='Patch Test Task',
            status=status_codes.COMPLETED,
            images_count=1,
        )
        res = self.client.patch(
            f'/api/projects/{project.id}/tasks/{task.id}/',
            data={'ckan_url': 'https://attacker.com/fake'},
            format='json',
        )
        task.refresh_from_db()
        self.assertNotEqual(task.ckan_url, 'https://attacker.com/fake')


class TestOnePublishAtATime(BootTestCase):
    """Confirm takes a lock that the apply job releases, so a double click or a
    second editor cannot publish twice or replace the running conversation."""

    def setUp(self):
        from django.core.cache import cache
        self.cache = cache
        self.client = APIClient()
        self.user = User.objects.get(username='testuser')
        self.client.force_authenticate(user=self.user)
        self.task = _make_completed_task(self.user, public=True)
        self.lock = publisher.publish_lock_key(self.task.id)
        self.addCleanup(cache.delete, self.lock)
        _start_conversation(self.task, self.user)

    def _post(self, route, **data):
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch('coreplugins.ckan.api_views.requests.post') as mock_post, \
             patch('coreplugins.ckan.api_views.publisher.get_user_tapis_jwt', return_value='fake-jwt'), \
             patch('coreplugins.ckan.api_views.run_function_async') as mock_async:
            res = self.client.post(f'/api/plugins/ckan/task/{self.task.id}/{route}',
                                   data=data, format='json')
        return res, mock_post, mock_async

    def test_a_second_confirm_is_refused_while_publishing(self):
        res, _, mock_async = self._post('chat/confirm', thread_id='thread-abc')
        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(mock_async.call_args[0][-1], self.lock)

        res, _, mock_async = self._post('chat/confirm', thread_id='thread-abc')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        mock_async.assert_not_called()

    def test_start_and_message_are_refused_while_publishing(self):
        self.cache.add(self.lock, self.user.id, timeout=60)
        for route in ('chat/start', 'chat/message'):
            res, mock_post, _ = self._post(route, thread_id='thread-abc', message='x')
            self.assertEqual(res.status_code, status.HTTP_409_CONFLICT, route)
            mock_post.assert_not_called()
        record = _store().get_json(f'task_{self.task.id}_ckan_publish', {})
        self.assertEqual(record['thread_id'], 'thread-abc')

    def test_confirm_works_again_once_the_job_released_the_lock(self):
        self._post('chat/confirm', thread_id='thread-abc')
        self.cache.delete(self.lock)
        res, _, _ = self._post('chat/confirm', thread_id='thread-abc')
        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)

    def test_agent_errors_do_not_reveal_its_address(self):
        import requests
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch('coreplugins.ckan.api_views.requests.post',
                   side_effect=requests.exceptions.ConnectionError(f'{AGENT_URL}/v1 refused')), \
             patch('coreplugins.ckan.api_views.publisher.get_user_tapis_jwt', return_value='fake-jwt'):
            res = self.client.post(f'/api/plugins/ckan/task/{self.task.id}/chat/start')
        self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertNotIn('agent.example.com', res.json()['error'])


class TestApplyReleasesTheLock(BootTestCase):
    def setUp(self):
        from django.core.cache import cache
        self.cache = cache
        self.user = User.objects.get(username='testuser')

    def _apply(self, task, **post):
        from app.models.oauth2 import TapisOAuth2Client, TapisOAuth2Token
        _start_conversation(task, self.user)
        lock = publisher.publish_lock_key(task.id)
        self.cache.add(lock, self.user.id, timeout=60)
        self.addCleanup(self.cache.delete, lock)
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch.object(TapisOAuth2Client, 'objects'), \
             patch.object(TapisOAuth2Token, 'objects') as tokens, \
             patch('requests.post', **post):
            tokens.get.return_value.get_valid_access_token.return_value = 'fake-jwt'
            publisher.apply_ckan_publish(str(task.id), 'thread-abc', self.user.id, lock)
        return self.cache.get(lock), _store().get_json(f'task_{task.id}_ckan_publish', {})

    def test_released_after_success(self):
        result = MagicMock()
        result.json.return_value = {'status': 'completed', 'result': {'dataset_url': 'https://ckan.example.com/dataset/x'}}
        lock, record = self._apply(_make_completed_task(self.user, public=True), return_value=result)
        self.assertIsNone(lock)
        self.assertEqual(record['status'], 'success')

    def test_released_after_failure_and_the_error_hides_the_agent_address(self):
        import requests
        lock, record = self._apply(_make_completed_task(self.user), side_effect=requests.exceptions.ConnectionError(
            f'{AGENT_URL}/v1/ckan-registration/runs refused'))
        self.assertIsNone(lock)
        self.assertEqual(record['status'], 'error')
        self.assertNotIn('agent.example.com', record['error'])


class TestPublishStatusPrivacy(BootTestCase):
    """Anyone who can view a public task may read its publish status."""

    def setUp(self):
        self.owner = User.objects.get(username='testuser')
        self.task = _make_completed_task(self.owner, public=True)
        _store().set_json(f'task_{self.task.id}_ckan_publish', {
            'status': 'error', 'phase': 'failed', 'message': '', 'ckan_url': '',
            'thread_id': 'thread-abc', 'started_by': self.owner.id, 'owner_org': 'my-org',
            'error': 'No Tapis token found for user testuser.', 'has_pending_interrupt': False,
            'was_public': True, 'made_public': False, 'timestamp': '2026-12-04T00:00:00Z',
        })
        self.url = f'/api/plugins/ckan/task/{self.task.id}/publish-status'

    def test_signed_out_visitors_see_the_state_only(self):
        data = APIClient().get(self.url).json()
        self.assertEqual(data['status'], 'error')
        self.assertEqual(data['error'], 'Publishing failed.')
        for hidden in ('thread_id', 'started_by', 'owner_org', 'has_pending_interrupt', 'made_public'):
            self.assertNotIn(hidden, data)

    def test_editors_see_the_error_but_not_the_conversation(self):
        client = APIClient()
        client.force_authenticate(user=self.owner)
        data = client.get(self.url).json()
        self.assertIn('No Tapis token', data['error'])
        self.assertEqual(data['owner_org'], 'my-org')
        self.assertTrue(data['was_public'])
        self.assertNotIn('thread_id', data)
        self.assertNotIn('started_by', data)


class TestPublishFailuresAndStaleness(BootTestCase):
    """Security re-review follow-ups: what a failed or stopped publish leaves behind."""

    def setUp(self):
        from django.core.cache import cache
        self.cache = cache
        self.owner = User.objects.get(username='testuser')
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def _apply(self, task, **post):
        from app.models.oauth2 import TapisOAuth2Client, TapisOAuth2Token
        _start_conversation(task, self.owner)
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch.object(TapisOAuth2Client, 'objects'), \
             patch.object(TapisOAuth2Token, 'objects') as tokens, \
             patch('requests.post', **post):
            tokens.get.return_value.get_valid_access_token.return_value = 'fake-jwt'
            publisher.apply_ckan_publish(str(task.id), 'thread-abc', self.owner.id)
        task.refresh_from_db()

    def test_a_public_task_stays_public_when_publishing_fails(self):
        import requests
        task = _make_completed_task(self.owner, public=True)
        self._apply(task, side_effect=requests.exceptions.ConnectionError('down'))
        self.assertTrue(task.public)

    def test_resource_failures_are_for_editors_only(self):
        result = MagicMock()
        result.json.return_value = {'status': 'completed', 'result': {
            'dataset_url': 'https://ckan.example.com/dataset/x', 'resource_created': 1, 'resource_count': 2,
            'resource_errors': ['http://internal.example:5000 refused']}}
        task = _make_completed_task(self.owner, public=True)
        self._apply(task, return_value=result)
        url = f'/api/plugins/ckan/task/{task.id}/publish-status'

        public = APIClient().get(url).json()
        self.assertEqual(public['message'], 'Registered 1 of 2 resources.')
        self.assertNotIn('resource_failures', public)
        editor = self.client.get(url).json()
        self.assertIn('internal.example', editor['message'])

    def _record(self, task, **fields):
        _store().set_json(f'task_{task.id}_ckan_publish', dict(
            {'status': 'publishing', 'phase': 'queued', 'thread_id': 'thread-abc', 'started_by': self.owner.id}, **fields))

    def test_a_publish_whose_job_stopped_reads_as_failed(self):
        task = _make_completed_task(self.owner)
        self._record(task, timestamp='2026-01-01T00:00:00Z')
        data = self.client.get(f'/api/plugins/ckan/task/{task.id}/publish-status').json()
        self.assertEqual(data['status'], 'error')

    def test_a_running_publish_is_not_stale(self):
        from coreplugins.ckan.api_views import _now
        task = _make_completed_task(self.owner)
        lock = publisher.publish_lock_key(task.id)
        self.addCleanup(self.cache.delete, lock)
        self._record(task, timestamp='2026-01-01T00:00:00Z')
        self.cache.add(lock, self.owner.id, timeout=60)
        self.assertEqual(self.client.get(f'/api/plugins/ckan/task/{task.id}/publish-status').json()['status'], 'publishing')
        self.cache.delete(lock)
        self._record(task, timestamp=_now())
        self.assertEqual(self.client.get(f'/api/plugins/ckan/task/{task.id}/publish-status').json()['status'], 'publishing')

    def test_a_job_that_cannot_be_queued_records_an_error_and_frees_the_task(self):
        task = _make_completed_task(self.owner, public=True)
        _start_conversation(task, self.owner)
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch('coreplugins.ckan.api_views.run_function_async', side_effect=RuntimeError('broker down')):
            res = self.client.post(f'/api/plugins/ckan/task/{task.id}/chat/confirm',
                                   data={'thread_id': 'thread-abc'}, format='json')
        self.assertEqual(res.status_code, 503)
        self.assertIsNone(self.cache.get(publisher.publish_lock_key(task.id)))
        record = _store().get_json(f'task_{task.id}_ckan_publish', {})
        self.assertEqual(record['status'], 'error')
        self.assertEqual(record['started_by'], self.owner.id)

    def test_start_keeps_a_publish_confirmed_during_the_agent_call(self):
        task = _make_completed_task(self.owner, public=True)
        _start_conversation(task, self.owner)
        lock = publisher.publish_lock_key(task.id)
        self.addCleanup(self.cache.delete, lock)

        def agent_call(*args, **kwargs):
            self.cache.add(lock, self.owner.id, timeout=60)  # a confirm lands meanwhile
            response = MagicMock()
            response.json.return_value = {'thread_id': 'thread-new', 'status': 'completed'}
            return response

        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch('coreplugins.ckan.api_views.requests.post', side_effect=agent_call), \
             patch('coreplugins.ckan.api_views.publisher.get_user_tapis_jwt', return_value='fake-jwt'):
            res = self.client.post(f'/api/plugins/ckan/task/{task.id}/chat/start')
        self.assertEqual(res.status_code, 409)
        self.assertEqual(_store().get_json(f'task_{task.id}_ckan_publish', {})['thread_id'], 'thread-abc')


class TestChatCannotPublish(BootTestCase):
    """Publishing goes through Confirm & Publish only: the chat forwards no message
    the agent would take as approval."""

    APPROVAL_PAUSE = {'type': 'ckan_apply_approval_required',
                      'message': 'Review the dry-run output and resume with approval exactly equal to REGISTER.',
                      'required_approval': 'REGISTER'}

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.get(username='testuser')
        self.client.force_authenticate(user=self.user)
        self.task = _make_completed_task(self.user, public=True)
        _start_conversation(self.task, self.user)

    def _message(self, message, agent_reply=None):
        reply = MagicMock()
        reply.json.return_value = agent_reply or {'status': 'proposed', 'result': {'review_markdown': 'ok'}}
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch('coreplugins.ckan.api_views.requests.post', return_value=reply) as mock_post, \
             patch('coreplugins.ckan.api_views.publisher.get_user_tapis_jwt', return_value='fake-jwt'):
            res = self.client.post(f'/api/plugins/ckan/task/{self.task.id}/chat/message',
                                   data={'thread_id': 'thread-abc', 'message': message}, format='json')
        return res, mock_post

    def test_the_approval_word_is_not_forwarded(self):
        for word in ('REGISTER', ' register ', 'Register'):
            res, mock_post = self._message(word)
            self.assertEqual(res.status_code, status.HTTP_409_CONFLICT, word)
            self.assertIn('Confirm & Publish', res.json()['error'])
            mock_post.assert_not_called()

    def test_other_messages_are_forwarded(self):
        res, mock_post = self._message('Please register the orthophoto too')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(mock_post.call_args[1]['json']['message'], 'Please register the orthophoto too')
        self.assertNotIn('approval', mock_post.call_args[1]['json'])

    def test_no_reply_is_forwarded_while_the_agent_waits_for_approval(self):
        res, _ = self._message('looks good', agent_reply={'status': 'interrupted',
                                                          'requires_action': self.APPROVAL_PAUSE})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        # The agent's "resume with REGISTER" text is replaced by the Confirm instruction.
        self.assertNotIn('REGISTER', res.json()['message'])
        self.assertIn('Confirm & Publish', res.json()['message'])

        for reply in ('no, cancel', 'yes'):
            res, mock_post = self._message(reply)
            self.assertEqual(res.status_code, status.HTTP_409_CONFLICT, reply)
            mock_post.assert_not_called()

    def test_confirm_still_publishes_while_the_agent_waits(self):
        from django.core.cache import cache
        self._message('looks good', agent_reply={'status': 'interrupted', 'requires_action': self.APPROVAL_PAUSE})
        self.addCleanup(cache.delete, publisher.publish_lock_key(self.task.id))
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch('coreplugins.ckan.api_views.run_function_async') as mock_async:
            res = self.client.post(f'/api/plugins/ckan/task/{self.task.id}/chat/confirm',
                                   data={'thread_id': 'thread-abc'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        mock_async.assert_called_once()

    def test_a_new_conversation_clears_the_wait(self):
        self._message('looks good', agent_reply={'status': 'interrupted', 'requires_action': self.APPROVAL_PAUSE})
        reply = MagicMock()
        reply.json.return_value = {'thread_id': 'thread-new', 'status': 'proposed', 'result': {'review_markdown': 'ok'}}
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch('coreplugins.ckan.api_views.requests.post', return_value=reply), \
             patch('coreplugins.ckan.api_views.publisher.get_user_tapis_jwt', return_value='fake-jwt'):
            res = self.client.post(f'/api/plugins/ckan/task/{self.task.id}/chat/start')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertFalse(_store().get_json(f'task_{self.task.id}_ckan_publish', {}).get('approval_pause'))

    def test_one_message_at_a_time(self):
        from django.core.cache import cache
        from coreplugins.ckan.api_views import _chat_lock_key
        cache.add(_chat_lock_key(self.task.id), self.user.id, timeout=60)
        self.addCleanup(cache.delete, _chat_lock_key(self.task.id))
        res, mock_post = self._message('add a tag')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        mock_post.assert_not_called()

    def test_the_lock_is_released_after_each_message(self):
        from django.core.cache import cache
        from coreplugins.ckan.api_views import _chat_lock_key
        self._message('add a tag')
        self.assertIsNone(cache.get(_chat_lock_key(self.task.id)))
        res, _ = self._message('and another')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_a_reply_lost_after_reaching_the_agent_blocks_the_chat(self):
        import requests
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch('coreplugins.ckan.api_views.requests.post', side_effect=requests.exceptions.ReadTimeout('slow')), \
             patch('coreplugins.ckan.api_views.publisher.get_user_tapis_jwt', return_value='fake-jwt'):
            res = self.client.post(f'/api/plugins/ckan/task/{self.task.id}/chat/message',
                                   data={'thread_id': 'thread-abc', 'message': 'looks good'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        res, mock_post = self._message('no, cancel')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        mock_post.assert_not_called()

    def test_an_agent_that_cannot_be_reached_does_not_block_the_chat(self):
        import requests
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch('coreplugins.ckan.api_views.requests.post', side_effect=requests.exceptions.ConnectionError('refused')), \
             patch('coreplugins.ckan.api_views.publisher.get_user_tapis_jwt', return_value='fake-jwt'):
            self.client.post(f'/api/plugins/ckan/task/{self.task.id}/chat/message',
                             data={'thread_id': 'thread-abc', 'message': 'add a tag'}, format='json')
        res, _ = self._message('add a tag')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_messages_must_be_text(self):
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL):
            res = self.client.post(f'/api/plugins/ckan/task/{self.task.id}/chat/message',
                                   data={'thread_id': 'thread-abc', 'message': ['REGISTER']}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_the_wait_survives_a_publish(self):
        from django.core.cache import cache
        self._message('looks good', agent_reply={'status': 'interrupted', 'requires_action': self.APPROVAL_PAUSE})
        self.addCleanup(cache.delete, publisher.publish_lock_key(self.task.id))
        with override_settings(WO_DSO_AGENT_URL=AGENT_URL), \
             patch('coreplugins.ckan.api_views.run_function_async'):
            self.client.post(f'/api/plugins/ckan/task/{self.task.id}/chat/confirm',
                             data={'thread_id': 'thread-abc'}, format='json')
        self.assertTrue(_store().get_json(f'task_{self.task.id}_ckan_publish', {}).get('approval_pause'))
