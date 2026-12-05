import json

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from guardian.shortcuts import assign_perm
from rest_framework import status
from rest_framework.test import APIClient

from app.api.task_node_ids import TAPIS_FIELDS, TAPIS_STATUS_FIELDS
from app.models import Project, Task
from app.services import node_requests, tapis_jobs
from nodeodm.models import ProcessingNode
from app.tests.classes import BootTestCase
from nodeodm import status_codes

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'task-tapis-fields'}}
JOB = '5a1c6f2e-7d4b-4f0a-9d6e-3b8c1a2f4e5d-007'
NODE_ANSWER = {'tapisStatus': 'QUEUED', 'queue': 'vm-small', 'tapisStatusAt': '2026-12-04T10:00:00Z',
               'submittedAt': '2026-12-04T09:59:00Z'}


@override_settings(CACHES=LOCMEM)
class TestTaskTapisFields(BootTestCase):
    """The Lonestar6 job and its cached status on the task API (UX-36)."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.owner = User.objects.get(username="testuser")
        self.editor = User.objects.get(username="testuser2")
        self.viewer = User.objects.create_user(username="viewer", password="x")
        self.other_user = User.objects.create_user(username="otheruser", password="x")
        self.project = Project.objects.create(owner=self.owner, name="shared")
        assign_perm('view_project', self.editor, self.project)
        assign_perm('change_project', self.editor, self.project)
        assign_perm('view_project', self.viewer, self.project)
        self.task = Task.objects.create(project=self.project, status=status_codes.RUNNING, tapis_job_id=JOB)

    def tearDown(self):
        cache.clear()
        super().tearDown()

    def url(self):
        return "/api/projects/{}/tasks/{}/".format(self.project.id, self.task.id)

    def list_url(self):
        return "/api/projects/{}/tasks/".format(self.project.id)

    def client_for(self, user):
        client = APIClient()
        if user is not None:
            client.force_login(user)
        return client

    def record(self, answer=None):
        return tapis_jobs.record_status(self.task.pk, answer or NODE_ANSWER)

    def make_public(self):
        Task.objects.filter(pk=self.task.pk).update(public=True)

    def forms(self, user):
        """The task as the detail, the list and the public JSON page return it."""
        client = self.client_for(user)
        out = [client.get(self.url()).data]
        if user in (self.owner, self.editor, self.viewer):  # others cannot list the project
            out.append(client.get(self.list_url()).data[0])
        return out

    def assert_shown(self, data):
        self.assertEqual(data['tapis_job_id'], JOB)
        self.assertEqual(data['tapis_status'], 'QUEUED')
        self.assertEqual(data['tapis_queue'], 'vm-small')
        self.assertEqual(data['tapis_state'], 'queued')
        self.assertIs(data['tapis_stale'], False)
        for name in TAPIS_FIELDS:
            self.assertIn(name, data)

    def assert_hidden(self, data):
        for name in TAPIS_FIELDS:
            self.assertNotIn(name, data)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_role_matrix_flag_on(self):
        self.record()
        self.make_public()
        for user in (self.owner, self.editor):
            for data in self.forms(user):
                self.assert_shown(data)
        for user in (self.viewer, self.other_user, None):
            for data in self.forms(user):
                self.assert_hidden(data)
        res = self.client_for(None).get("/public/task/{}/json/".format(self.task.id))
        self.assert_hidden(res.json())

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_viewer_list_hides_fields(self):
        self.record()
        self.assert_hidden(self.client_for(self.viewer).get(self.list_url()).data[0])

    @override_settings(WO_TASK_LIFECYCLE_V2=False)
    def test_flag_off_adds_nothing_even_with_a_stored_job(self):
        self.record()
        self.make_public()
        for user in (self.owner, self.editor, self.viewer, self.other_user, None):
            for data in self.forms(user):
                for name in TAPIS_FIELDS + ('create_attempts',):
                    self.assertNotIn(name, data)

    @override_settings(WO_TASK_LIFECYCLE_V2=False)
    def test_flag_off_json_is_unchanged_without_a_job(self):
        """No stored job and flag off: no key is added, and a cached status changes nothing."""
        Task.objects.filter(pk=self.task.pk).update(tapis_job_id=None)
        before = json.dumps(self.client_for(self.owner).get(self.url()).data, sort_keys=True, default=str)
        self.record()
        after = json.dumps(self.client_for(self.owner).get(self.url()).data, sort_keys=True, default=str)
        self.assertEqual(before, after)
        self.assertEqual(set(json.loads(after)) & set(TAPIS_FIELDS + ('create_attempts',)), set())

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_no_cache_entry_means_absent_status_keys(self):
        data = self.client_for(self.owner).get(self.url()).data
        self.assertEqual(data['tapis_job_id'], JOB)
        for name in TAPIS_STATUS_FIELDS:
            self.assertNotIn(name, data)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_node_without_status_means_absent_status_keys(self):
        self.assertIsNone(self.record({'status': {'code': 20}}))
        data = self.client_for(self.owner).get(self.url()).data
        for name in TAPIS_STATUS_FIELDS:
            self.assertNotIn(name, data)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_no_job_stored_means_no_job_key(self):
        Task.objects.filter(pk=self.task.pk).update(tapis_job_id=None)
        data = self.client_for(self.owner).get(self.url()).data
        self.assertNotIn('tapis_job_id', data)
        self.assertNotIn('create_attempts', data)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_stale_entry_is_flagged(self):
        self.record()
        tapis_jobs.record_poll_failure(self.task.pk)
        data = self.client_for(self.owner).get(self.url()).data
        self.assertIs(data['tapis_stale'], True)
        self.assertEqual(data['tapis_status'], 'QUEUED')

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_patch_cannot_write_the_fields(self):
        self.record()
        client = self.client_for(self.owner)
        body = {'name': 'renamed', 'tapis_job_id': 'other-job', 'tapis_status': 'FINISHED',
                'tapis_state': 'finished', 'tapis_stale': True, 'tapis_queue': 'x'}
        res = client.patch(self.url(), body, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.task.refresh_from_db()
        self.assertEqual(self.task.name, 'renamed')
        self.assertEqual(self.task.tapis_job_id, JOB)
        data = client.get(self.url()).data
        self.assertEqual(data['tapis_status'], 'QUEUED')
        self.assertIs(data['tapis_stale'], False)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_job_id_is_removed_from_error_text_of_other_users(self):
        Task.objects.filter(pk=self.task.pk).update(last_error="job {} failed".format(JOB))
        self.assertIn(JOB, self.client_for(self.owner).get(self.url()).data['last_error'])
        self.assertNotIn(JOB, self.client_for(self.viewer).get(self.url()).data['last_error'])


@override_settings(CACHES=LOCMEM)
class TestNodeSilentSince(BootTestCase):
    """Since when the node has not reported on a task, for the task's editors (UX-51)."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.owner = User.objects.get(username="testuser")
        self.editor = User.objects.get(username="testuser2")
        self.viewer = User.objects.create_user(username="viewer", password="x")
        self.project = Project.objects.create(owner=self.owner, name="shared")
        assign_perm('view_project', self.editor, self.project)
        assign_perm('change_project', self.editor, self.project)
        assign_perm('view_project', self.viewer, self.project)
        node = ProcessingNode.objects.create(hostname="odx-node.test", port=3000,
                                             available_options=[{"name": "tapis-allocation"}],
                                             last_refreshed=timezone.now())
        self.task = Task.objects.create(project=self.project, processing_node=node, uuid="node-task-1",
                                        status=status_codes.RUNNING, tapis_job_id=JOB)

    def tearDown(self):
        cache.clear()
        super().tearDown()

    def silent_for(self, minutes):
        since = (timezone.now() - timezone.timedelta(minutes=minutes)).isoformat()
        cache.set(node_requests._unreachable_key(self.task), since, 3600)
        return since

    def get(self, user):
        client = APIClient()
        if user is not None:
            client.force_login(user)
        return client.get("/api/projects/{}/tasks/{}/".format(self.project.id, self.task.id)).data

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_editors_see_since_when_and_viewers_do_not(self):
        since = self.silent_for(11)
        for user in (self.owner, self.editor):
            self.assertEqual(self.get(user)['node_silent_since'], since)
        self.assertNotIn('node_silent_since', self.get(self.viewer))

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_the_list_shows_it_to_editors_only(self):
        since = self.silent_for(11)
        url = "/api/projects/{}/tasks/".format(self.project.id)
        for user, shown in ((self.owner, True), (self.editor, True), (self.viewer, False)):
            client = APIClient()
            client.force_login(user)
            data = client.get(url).data[0]
            if shown:
                self.assertEqual(data['node_silent_since'], since)
            else:
                self.assertNotIn('node_silent_since', data)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_a_short_silence_or_an_ended_task_shows_nothing(self):
        self.silent_for(2)
        self.assertNotIn('node_silent_since', self.get(self.owner))
        self.silent_for(11)
        Task.objects.filter(pk=self.task.pk).update(status=status_codes.FAILED)
        self.assertNotIn('node_silent_since', self.get(self.owner))

    @override_settings(WO_TASK_LIFECYCLE_V2=False)
    def test_flag_off_shows_nothing(self):
        self.silent_for(11)
        self.assertNotIn('node_silent_since', self.get(self.owner))
