"""
Staff clear of a held task (UX-34, UX-36).
Spec: docs/design/2026-12-04-task-lifecycle.md, section C ("Staff cleared"), D9, D11, Q4, Q10.
"""
from datetime import timedelta
from unittest import mock

from django.contrib.admin.models import LogEntry, CHANGE
from django.contrib.auth.models import User
from django.test import override_settings
from django.utils import timezone
from guardian.shortcuts import assign_perm
from rest_framework import status
from rest_framework.test import APIClient

from app import pending_actions
from app.models import Task
from app.services import node_requests, tapis_jobs
from app.tests.test_task_lifecycle_api import ApiCase
from nodeodm import status_codes
from nodeodm.models import ProcessingNode

LONG_AGO = timedelta(hours=1)


class StaffClearCase(ApiCase):
    def setUp(self):
        super().setUp()
        self.staff = User.objects.create_user(username='staff', password='x', is_staff=True)

    def held_cancel(self, **kwargs):
        """A running task whose cancel was not confirmed within the bound."""
        defaults = dict(processing_node=self.node, uuid='node-task-1', tapis_job_id='job-9',
                        cancel_requested_at=timezone.now() - LONG_AGO)
        defaults.update(kwargs)
        return self.make_task(**defaults)

    def unconfirmed(self, **kwargs):
        defaults = dict(processing_node=self.node, uuid='', status=None, create_attempts=2,
                        create_unconfirmed_at=timezone.now())
        defaults.update(kwargs)
        return self.make_task(**defaults)

    def clear(self, task, user=None, confirm='true'):
        data = {'confirm': confirm} if confirm is not None else {}
        return self.post(task, 'staff_clear', user=user or self.staff, **data)[0]

    def log_entries(self, task):
        return LogEntry.objects.filter(object_id=str(task.pk))


class StaffClearEndpointTests(StaffClearCase):
    def test_only_staff_may_clear(self):
        task = self.held_cancel()
        for user in (self.owner, self.editor, self.viewer):
            self.assertEqual(self.clear(task, user=user).status_code, status.HTTP_403_FORBIDDEN, user.username)
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)
        self.assertFalse(self.log_entries(task).exists())

    def test_anonymous_is_refused(self):
        task = self.held_cancel()
        res = APIClient().post(self.url(task, 'staff_clear'), {'confirm': 'true'}, format='json')
        self.assertIn(res.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)

    def test_the_confirmation_is_required(self):
        task = self.held_cancel()
        for confirm in (None, 'false', ''):
            self.assertEqual(self.clear(task, confirm=confirm).status_code, status.HTTP_400_BAD_REQUEST, confirm)
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)
        self.assertFalse(self.log_entries(task).exists())

    def test_a_cancel_past_the_bound_is_canceled_and_logged(self):
        task = self.held_cancel(pending_action=pending_actions.CANCEL)
        tapis_jobs.record_status(task.id, {'tapisStatus': 'RUNNING'})
        res = self.clear(task)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data, {'success': True})
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.CANCELED)
        self.assertEqual(task.last_error, 'Canceled by staff. Check job job-9 in Tapis.')
        self.assertIsNotNone(task.cancel_requested_at)  # kept for the record
        self.assertIsNone(task.pending_action)
        self.assertEqual((task.uuid, task.tapis_job_id), ('node-task-1', 'job-9'))
        self.assertIsNone(tapis_jobs.get_status(task.id))  # no "running" next to "Canceled by staff"

        entry = self.log_entries(task).get()
        self.assertEqual((entry.user_id, entry.action_flag), (self.staff.pk, CHANGE))
        self.assertEqual(entry.content_type.model_class(), Task)
        self.assertIn('cancel_not_confirmed', entry.change_message)
        self.assertIn('job-9', entry.change_message)

    def test_staff_need_no_project_permission(self):
        task = self.held_cancel()
        self.assertFalse(self.staff.has_perm('view_project', self.project))
        self.assertEqual(self.clear(task).status_code, status.HTTP_200_OK)

    def test_a_cancel_within_the_bound_is_not_cleared(self):
        task = self.held_cancel(cancel_requested_at=timezone.now())
        res = self.clear(task)
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertIn('nothing to clear', res.data['error'])
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)
        self.assertFalse(self.log_entries(task).exists())

    def test_an_unconfirmed_submission_is_released(self):
        task = self.unconfirmed()
        self.assertEqual(self.clear(task).status_code, status.HTTP_200_OK)
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.CANCELED)
        self.assertEqual(task.last_error, 'Canceled by staff.')
        self.assertIsNone(task.create_unconfirmed_at)
        self.assertIsNone(task.create_attempts)
        self.assertFalse(node_requests.create_unconfirmed(task))
        self.assertIn('submission_unconfirmed', self.log_entries(task).get().change_message)

    def test_an_unconfirmed_submission_with_a_held_cancel(self):
        task = self.unconfirmed(cancel_requested_at=timezone.now())
        self.assertEqual(self.clear(task).status_code, status.HTTP_200_OK)
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)

    def test_a_task_whose_node_stopped_answering(self):
        task = self.make_task(processing_node=self.node, uuid='node-task-1', status=status_codes.QUEUED)
        self.assertEqual(self.clear(task).status_code, status.HTTP_409_CONFLICT)
        node_requests.note_unreachable(task)
        self.assertEqual(self.clear(task).status_code, status.HTTP_200_OK)
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)
        self.assertIsNone(node_requests.unreachable_since(task))

    def test_nothing_to_clear(self):
        plain = ProcessingNode.objects.create(hostname='plain', port=3001, available_options=[{'name': 'dsm'}])
        cases = [
            self.held_cancel(status=status_codes.COMPLETED),
            self.held_cancel(status=status_codes.CANCELED),
            self.held_cancel(status=status_codes.FAILED),
            self.held_cancel(pending_action=pending_actions.REMOVE),
            self.held_cancel(processing_node=plain),
            self.make_task(processing_node=self.node, uuid='node-task-2'),
        ]
        for task in cases:
            before = self.fresh(task)
            self.assertEqual(self.clear(task).status_code, status.HTTP_409_CONFLICT, task.id)
            after = self.fresh(task)
            self.assertEqual((after.status, after.last_error, after.pending_action),
                             (before.status, before.last_error, before.pending_action), task.id)
        self.assertFalse(LogEntry.objects.exists())

    def test_unknown_task_is_not_found(self):
        task = self.held_cancel()
        with mock.patch('app.api.tasks.worker_tasks.process_task.delay'):
            res = self.client_for(self.staff).post(
                '/api/projects/{}/tasks/{}/staff_clear/'.format(self.project.id + 1000, task.id),
                {'confirm': 'true'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_refused_while_a_worker_processes_the_task(self):
        import time
        from worker.tasks import redis_client
        task = self.held_cancel()
        key = node_requests.WORKER_LOCK_KEY.format(task.id)
        redis_client.set(key, time.time())
        self.addCleanup(redis_client.delete, key)
        res = self.clear(task)
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertIn('being processed', res.data['error'])
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)
        self.assertIsNotNone(redis_client.get(key))  # the worker's lock is left in place
        self.assertFalse(self.log_entries(task).exists())

    def test_an_expired_worker_lock_does_not_stop_the_clear(self):
        import time
        from worker.tasks import redis_client
        task = self.held_cancel()
        key = node_requests.WORKER_LOCK_KEY.format(task.id)
        redis_client.set(key, time.time() - 120)
        self.addCleanup(redis_client.delete, key)
        self.assertEqual(self.clear(task).status_code, status.HTTP_200_OK)
        self.assertIsNone(redis_client.get(key))

    def test_the_clear_holds_the_worker_lock_and_releases_it(self):
        from worker.tasks import redis_client
        task = self.held_cancel()
        key = node_requests.WORKER_LOCK_KEY.format(task.id)
        seen = []
        original = node_requests._staff_clear

        def during(*args):
            seen.append(redis_client.get(key))
            return original(*args)

        with mock.patch.object(node_requests, '_staff_clear', side_effect=during):
            self.assertEqual(self.clear(task).status_code, status.HTTP_200_OK)
        self.assertIsNotNone(seen[0])
        self.assertIsNone(redis_client.get(key))

    def test_works_with_the_flag_off(self):
        """A task held before the flag was turned off can still be released."""
        task = self.unconfirmed()
        with override_settings(WO_TASK_LIFECYCLE_V2=False):
            self.assertEqual(self.clear(task).status_code, status.HTTP_200_OK)
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)

    def test_a_cleared_task_can_be_restarted(self):
        task = self.unconfirmed()
        self.clear(task)
        res, delay = self.post(task, 'restart', user=self.owner)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        task = self.fresh(task)
        self.assertEqual(task.pending_action, pending_actions.RESTART)
        self.assertIsNone(task.last_error)


@override_settings(WO_TASK_LIFECYCLE_V2=True)
class StaffClearFieldTests(StaffClearCase):
    """`staff_clear` in the task JSON: staff only, flag on only."""

    def get(self, task, user):
        return self.client_for(user).get(self.url(task)).data

    def test_staff_get_the_reason(self):
        assign_perm('view_project', self.staff, self.project)
        self.assertEqual(self.get(self.held_cancel(), self.staff)['staff_clear'], 'cancel_not_confirmed')
        self.assertEqual(self.get(self.unconfirmed(), self.staff)['staff_clear'], 'submission_unconfirmed')
        self.assertIsNone(self.get(self.make_task(processing_node=self.node, uuid='u'), self.staff)['staff_clear'])

    def test_other_users_never_get_the_key(self):
        task = self.held_cancel()
        for user in (self.owner, self.editor, self.viewer):
            self.assertNotIn('staff_clear', self.get(task, user), user.username)

    def test_not_sent_with_the_flag_off(self):
        assign_perm('view_project', self.staff, self.project)
        with override_settings(WO_TASK_LIFECYCLE_V2=False):
            self.assertNotIn('staff_clear', self.get(self.held_cancel(), self.staff))

    def test_the_job_id_in_the_message_is_hidden_from_viewers(self):
        task = self.held_cancel()
        self.clear(task)
        self.assertIn('job-9', self.get(task, self.owner)['last_error'])
        self.assertNotIn('job-9', self.get(task, self.viewer)['last_error'])
