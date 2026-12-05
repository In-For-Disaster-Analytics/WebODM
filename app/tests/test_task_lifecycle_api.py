"""
REMOVE guard, resume gate and cancel state of the task API (UX-34, UX-36).
Spec: docs/design/2026-12-04-task-lifecycle.md, sections C (REMOVE guard, cancel table) and F.
"""
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from guardian.shortcuts import assign_perm
from rest_framework import status
from rest_framework.test import APIClient

from app import pending_actions
from app.models import Project, Task
from app.services import node_requests
from app.tests.classes import BootTestCase
from nodeodm import status_codes
from nodeodm.models import ProcessingNode

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'task-lifecycle-api'}}
NODE_UUID = '9ef37fe9-807c-45da-9276-63dc6ee96ab1'
TAPIS_OPTIONS = [{'name': 'tapis-allocation'}, {'name': 'rerun-from'}]
DELAY = 'app.api.tasks.worker_tasks.process_task.delay'


@override_settings(CACHES=LOCMEM)
class ApiCase(BootTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.owner = User.objects.get(username='testuser')
        self.editor = User.objects.get(username='testuser2')
        self.viewer = User.objects.create_user(username='viewer', password='x')
        self.project = Project.objects.create(owner=self.owner, name='lifecycle')
        assign_perm('view_project', self.editor, self.project)
        assign_perm('change_project', self.editor, self.project)
        assign_perm('view_project', self.viewer, self.project)
        self.node = ProcessingNode.objects.create(hostname='node', port=3000, available_options=TAPIS_OPTIONS)

    def tearDown(self):
        cache.clear()
        super().tearDown()

    def make_task(self, **kwargs):
        kwargs.setdefault('status', status_codes.RUNNING)
        return Task.objects.create(project=self.project, name='Mapping', **kwargs)

    def client_for(self, user):
        client = APIClient()
        client.force_login(user)
        return client

    def url(self, task, action=''):
        return '/api/projects/{}/tasks/{}/{}'.format(self.project.id, task.id, action + '/' if action else '')

    def post(self, task, action, user=None, **data):
        with patch(DELAY) as delay:
            res = self.client_for(user or self.owner).post(self.url(task, action), data, format='json')
        return res, delay

    def fresh(self, task):
        return Task.objects.get(pk=task.pk)


class RemoveGuardTests(ApiCase):
    """UX-34: a pending REMOVE is not replaced; the guard does not depend on the flag."""

    def test_remove_wins_over_cancel(self):
        task = self.make_task(pending_action=pending_actions.REMOVE)
        res, delay = self.post(task, 'cancel')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertIn('error', res.data)
        delay.assert_not_called()
        self.assertEqual(self.fresh(task).pending_action, pending_actions.REMOVE)

    def test_every_other_action_is_refused_while_remove_is_pending(self):
        for action in ('cancel', 'restart', 'compact'):
            task = self.make_task(pending_action=pending_actions.REMOVE)
            res, delay = self.post(task, action)
            self.assertEqual(res.status_code, status.HTTP_409_CONFLICT, action)
            delay.assert_not_called()
            self.assertEqual(self.fresh(task).pending_action, pending_actions.REMOVE, action)

    def test_resume_is_refused_while_remove_is_pending(self):
        task = self.make_task(pending_action=pending_actions.REMOVE, uuid=NODE_UUID, processing_node=self.node)
        res, delay = self.post(task, 'resume', rerun_from='odm_dem')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        delay.assert_not_called()
        self.assertEqual(self.fresh(task).pending_action, pending_actions.REMOVE)

    def test_remove_still_sets_remove_over_a_pending_cancel(self):
        task = self.make_task(pending_action=pending_actions.CANCEL)
        res, delay = self.post(task, 'remove')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        delay.assert_called_once()
        self.assertEqual(self.fresh(task).pending_action, pending_actions.REMOVE)

    def test_remove_again_is_accepted(self):
        task = self.make_task(pending_action=pending_actions.REMOVE)
        res, _ = self.post(task, 'remove')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_actions_without_remove_pending_work_as_before(self):
        task = self.make_task()
        res, delay = self.post(task, 'cancel')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data, {'success': True})
        delay.assert_called_once()
        self.assertEqual(self.fresh(task).pending_action, pending_actions.CANCEL)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_the_guard_holds_with_the_flag_on(self):
        task = self.make_task(pending_action=pending_actions.REMOVE)
        res, _ = self.post(task, 'cancel')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)

    def test_permissions_are_still_checked_first(self):
        task = self.make_task(pending_action=pending_actions.REMOVE)
        res, _ = self.post(task, 'cancel', user=self.viewer)
        self.assertIn(res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

    def test_race_g2_the_row_is_read_under_a_lock(self):
        """
        G2 variant: a REMOVE committed after the API's first look at the task must still win.
        The API reads the row with SELECT ... FOR UPDATE inside a transaction, so the read
        waits for a concurrent writer and sees its REMOVE; the write is limited to its own columns.
        """
        task = self.make_task()
        with CaptureQueriesContext(connection) as queries:
            res, _ = self.post(task, 'cancel')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        selects = [q['sql'] for q in queries if q['sql'].startswith('SELECT') and 'app_task' in q['sql']]
        self.assertTrue(any('FOR UPDATE' in sql for sql in selects), selects)
        updates = [q['sql'] for q in queries if q['sql'].startswith('UPDATE "app_task"')]
        self.assertEqual(len(updates), 1)
        self.assertNotIn('"status"', updates[0])
        self.assertNotIn('"options"', updates[0])

    def test_race_g2_a_remove_written_before_the_read_is_seen(self):
        """The row the API acts on is the stored one, not a copy loaded earlier."""
        task = self.make_task()
        stale = Task.objects.get(pk=task.pk)  # a reader that looked before the REMOVE
        Task.objects.filter(pk=task.pk).update(pending_action=pending_actions.REMOVE)
        self.assertIsNone(stale.pending_action)
        res, _ = self.post(task, 'cancel')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(self.fresh(task).pending_action, pending_actions.REMOVE)


class ResumeGateTests(ApiCase):
    """UX-34: POST /resume/ asks the node first when the flag is on."""

    def setUp(self):
        super().setUp()
        self.task = self.make_task(uuid=NODE_UUID, processing_node=self.node, status=status_codes.FAILED)

    def lookup(self, **kwargs):
        return patch.object(ProcessingNode, 'get_task_resume_info', **kwargs)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_not_resumable_answers_409_with_the_reason_and_sets_no_action(self):
        with self.lookup(return_value={'resumable': False, 'reason': 'expired'}):
            res, delay = self.post(self.task, 'resume', rerun_from='odm_dem')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(res.data['reason'], 'expired')
        delay.assert_not_called()
        task = self.fresh(self.task)
        self.assertIsNone(task.pending_action)
        self.assertFalse(task.options)  # nothing was changed

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_resumable_goes_through(self):
        with self.lookup(return_value={'resumable': True}):
            res, delay = self.post(self.task, 'resume', rerun_from='odm_dem')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        delay.assert_called_once()
        self.assertEqual(self.fresh(self.task).pending_action, pending_actions.RESTART)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_get_and_post_share_one_check_and_one_cache(self):
        with self.lookup(return_value={'resumable': True}) as lookup:
            self.client_for(self.owner).get(self.url(self.task, 'resume'))
            self.post(self.task, 'resume', rerun_from='odm_dem')
        self.assertEqual(lookup.call_count, 1)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_a_check_that_cannot_be_answered_does_not_refuse(self):
        with self.lookup(return_value=None):
            res, _ = self.post(self.task, 'resume', rerun_from='odm_dem')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_a_node_that_is_not_tapis_is_not_gated(self):
        plain = ProcessingNode.objects.create(hostname='plain', port=3001, available_options=[{'name': 'dsm'}])
        task = self.make_task(uuid=NODE_UUID, processing_node=plain, status=status_codes.FAILED)
        with self.lookup() as lookup:
            res, _ = self.post(task, 'resume', rerun_from='odm_dem')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        lookup.assert_not_called()

    def test_flag_off_posts_without_asking_the_node(self):
        with self.lookup(return_value={'resumable': False, 'reason': 'expired'}) as lookup:
            res, delay = self.post(self.task, 'resume', rerun_from='odm_dem')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        delay.assert_called_once()
        lookup.assert_not_called()
        self.assertEqual(self.fresh(self.task).pending_action, pending_actions.RESTART)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_get_says_when_the_server_would_refuse_only_with_the_flag_on(self):
        with self.lookup(return_value={'resumable': False, 'reason': 'expired'}):
            on = self.client_for(self.owner).get(self.url(self.task, 'resume')).data
        self.assertIs(on['gated'], True)
        with self.lookup(return_value={'resumable': True}):
            cache.clear()
            self.assertIs(self.client_for(self.owner).get(self.url(self.task, 'resume')).data['gated'], False)
        with self.lookup(return_value=None):
            cache.clear()
            self.assertIs(self.client_for(self.owner).get(self.url(self.task, 'resume')).data['gated'], False)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_a_refused_sign_in_asks_to_sign_in_and_does_not_gate(self):
        """§F: after token rotation the check can refuse a valid owner; that is not 'not resumable'."""
        refused = {'resumable': False, 'reason': 'signin_required'}
        with self.lookup(return_value=refused) as lookup:
            data = self.client_for(self.owner).get(self.url(self.task, 'resume')).data
            self.assertEqual((data['reason'], data['gated'], data['signin_self']), ('signin_required', False, True))
            # The check used the owner's session, so another editor is told it is not theirs
            self.assertIs(self.client_for(self.editor).get(self.url(self.task, 'resume')).data['signin_self'], False)
            lookup.reset_mock()
            # Not cached: the next check (after signing in again) asks the node
            self.client_for(self.owner).get(self.url(self.task, 'resume'))
            self.client_for(self.owner).get(self.url(self.task, 'resume'))
            self.assertEqual(lookup.call_count, 2)
            res, delay = self.post(self.task, 'resume', rerun_from='odm_dem')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        delay.assert_called_once()
        with self.lookup(return_value={'resumable': True}):
            data = self.client_for(self.owner).get(self.url(self.task, 'resume')).data
        self.assertIs(data['resumable'], True)
        self.assertNotIn('signin_self', data)

    def test_a_refused_sign_in_reads_as_before_with_the_flag_off(self):
        with self.lookup(return_value={'resumable': False, 'reason': 'signin_required'}):
            data = self.client_for(self.owner).get(self.url(self.task, 'resume')).data
        self.assertEqual(data, {'resumable': False, 'reason': 'unavailable'})

    def test_get_has_no_new_key_with_the_flag_off(self):
        with self.lookup(return_value={'resumable': False, 'reason': 'expired'}):
            data = self.client_for(self.owner).get(self.url(self.task, 'resume')).data
        self.assertNotIn('gated', data)


class CancelStateFieldTests(ApiCase):
    """UX-36: cancel_state and cancel_reason on the task JSON."""

    def setUp(self):
        super().setUp()
        self.task = self.make_task(cancel_requested_at=timezone.now(), uuid=NODE_UUID)

    def data_for(self, user, task=None):
        res = self.client_for(user).get(self.url(task or self.task))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        return res.data

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_requested_for_every_viewer(self):
        for user in (self.owner, self.editor, self.viewer):
            data = self.data_for(user)
            self.assertEqual(data['cancel_state'], 'requested')
            self.assertIsNone(data['cancel_reason'])

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_declined_and_failed(self):
        node_requests._set_outcome(self.task, node_requests.CANCEL_DECLINED)
        self.assertEqual(self.data_for(self.owner)['cancel_state'], 'declined')
        node_requests._set_outcome(self.task, node_requests.CANCEL_FAILED, 'Tapis refused the cancel')
        data = self.data_for(self.owner)
        self.assertEqual((data['cancel_state'], data['cancel_reason']), ('failed', 'Tapis refused the cancel'))

    @override_settings(WO_TASK_LIFECYCLE_V2=True, WO_TASK_CANCEL_BOUND_MINUTES=15)
    def test_not_confirmed_past_the_bound(self):
        Task.objects.filter(pk=self.task.pk).update(cancel_requested_at=timezone.now() - timezone.timedelta(minutes=16))
        self.assertEqual(self.data_for(self.owner)['cancel_state'], 'not_confirmed')

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_reason_is_stripped_of_node_ids_for_users_who_cannot_see_them(self):
        node_requests._set_outcome(self.task, node_requests.CANCEL_FAILED, 'job {} refused'.format(NODE_UUID))
        self.assertIn(NODE_UUID, self.data_for(self.owner)['cancel_reason'])
        self.assertIn(NODE_UUID, self.data_for(self.editor)['cancel_reason'])
        seen = self.data_for(self.viewer)
        self.assertEqual(seen['cancel_state'], 'failed')
        self.assertNotIn(NODE_UUID, seen['cancel_reason'])
        Task.objects.filter(pk=self.task.pk).update(public=True)
        anonymous = APIClient().get(self.url(self.task)).data
        self.assertNotIn(NODE_UUID, anonymous['cancel_reason'])

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_absent_when_no_cancel_is_pending(self):
        plain = self.make_task()
        done = self.make_task(cancel_requested_at=timezone.now(), status=status_codes.CANCELED)
        for task in (plain, done):
            for user in (self.owner, self.viewer):
                data = self.data_for(user, task)
                self.assertNotIn('cancel_state', data)
                self.assertNotIn('cancel_reason', data)

    def test_absent_with_the_flag_off(self):
        for user in (self.owner, self.viewer):
            data = self.data_for(user)
            self.assertNotIn('cancel_state', data)
            self.assertNotIn('cancel_reason', data)

    @override_settings(WO_TASK_LIFECYCLE_V2=True)
    def test_read_only(self):
        res = self.client_for(self.owner).patch(self.url(self.task), {'cancel_state': 'declined', 'cancel_reason': 'x'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['cancel_state'], 'requested')
        self.assertIsNone(res.data['cancel_reason'])


class PatchWritesTests(ApiCase):
    """UX-34: a PATCH writes only the columns it sets, not the copy it read at the start."""

    def test_a_patch_keeps_columns_written_meanwhile(self):
        from app.api.tasks import TaskSerializer
        task = self.make_task(processing_node=self.node, uuid='', status=None)
        stale = self.fresh(task)  # the copy the request read
        now = timezone.now()
        # meanwhile the worker holds the submission, and a cancel arrives
        Task.objects.filter(pk=task.pk).update(create_unconfirmed_at=now, create_attempts=2, tapis_job_id='job-1',
                                               cancel_requested_at=now, pending_action=pending_actions.CANCEL,
                                               status=status_codes.QUEUED, last_error='held')
        serializer = TaskSerializer(stale, data={'name': 'Renamed', 'tags': ['a', 'b']}, partial=True,
                                    context={'request': None})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        task = self.fresh(task)
        self.assertEqual((task.name, task.tags), ('Renamed', 'a b'))
        self.assertEqual((task.create_unconfirmed_at, task.create_attempts, task.tapis_job_id), (now, 2, 'job-1'))
        self.assertEqual((task.cancel_requested_at, task.pending_action, task.status, task.last_error),
                         (now, pending_actions.CANCEL, status_codes.QUEUED, 'held'))

    def test_a_patch_through_the_api_writes_what_it_sends(self):
        task = self.make_task(processing_node=self.node, uuid='node-1', tapis_job_id='job-1')
        with patch(DELAY):
            res = self.client_for(self.owner).patch(self.url(task), {'name': 'Renamed',
                                                                    'options': [{'name': 'dsm', 'value': True}]},
                                                    format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        task = self.fresh(task)
        self.assertEqual(task.name, 'Renamed')
        self.assertEqual(task.options, [{'name': 'dsm', 'value': True}])
        self.assertEqual((task.uuid, task.tapis_job_id, task.status), ('node-1', 'job-1', status_codes.RUNNING))

    def test_an_empty_patch_writes_nothing(self):
        task = self.make_task(processing_node=self.node)
        stale = self.fresh(task)
        Task.objects.filter(pk=task.pk).update(status=status_codes.QUEUED)
        from app.api.tasks import TaskSerializer
        serializer = TaskSerializer(stale, data={}, partial=True, context={'request': None})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        self.assertEqual(self.fresh(task).status, status_codes.QUEUED)

    def test_a_patch_can_still_move_the_task_to_another_project(self):
        task = self.make_task(processing_node=self.node)
        other = Project.objects.create(owner=self.owner, name='other')
        with patch(DELAY):
            res = self.client_for(self.owner).patch(self.url(task), {'project': other.id}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(self.fresh(task).project_id, other.id)
