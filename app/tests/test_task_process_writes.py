"""
Write discipline of Task.process(): the tick loads a task, works for a while (node calls,
uploads), then writes back. It writes only the columns it changed, so a cancel or remove set
through the API meanwhile (and any other column another writer changed) is neither lost nor
overwritten.
"""
import os
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.utils import timezone
from pyodx.types import TaskStatus

from app import pending_actions
from app.models import Project, Task
from app.services import node_requests
from app.tests.classes import BootTestCase
from nodeodm import status_codes
from nodeodm.models import ProcessingNode


def _info(status=TaskStatus.RUNNING):
    return SimpleNamespace(processing_time=1000, status=status, output=[], progress=10, last_error='')


def api_sets(task_id, action, **extra):
    """The write the API makes (TaskViewSet.set_pending_action): only these columns."""
    other = Task.objects.get(pk=task_id)
    other.pending_action = action
    other.partial = False
    other.last_error = None
    other.save(update_fields=['pending_action', 'partial', 'last_error'])
    if extra:
        Task.objects.filter(pk=task_id).update(**extra)


class ProcessWriteTests(BootTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        user = User.objects.get(username="testuser")
        self.project = Project.objects.create(owner=user, name="writes")
        self.node = ProcessingNode.objects.create(hostname="plain-node.test", port=3001,
                                                  available_options=[{"name": "dsm"}],
                                                  last_refreshed=timezone.now())

    def make_task(self, **kwargs):
        defaults = dict(project=self.project, processing_node=self.node, auto_processing_node=False,
                        partial=False, uuid="node-task-1", status=status_codes.RUNNING)
        defaults.update(kwargs)
        task = Task.objects.create(**defaults)
        os.makedirs(task.task_path(), exist_ok=True)
        return task

    def fresh(self, task):
        return Task.objects.get(pk=task.pk)

    # -- status poll ---------------------------------------------------------------------

    def poll(self, task, during, status=TaskStatus.RUNNING):
        def get_info(*args, **kwargs):
            during()
            return _info(status)
        with mock.patch.object(ProcessingNode, 'get_task_info', side_effect=get_info):
            task.process()
        return self.fresh(task)

    def test_poll_keeps_a_cancel_set_meanwhile_and_writes_its_own_state(self):
        task = self.make_task()
        task = self.poll(task, lambda: api_sets(task.pk, pending_actions.CANCEL))
        self.assertEqual(task.pending_action, pending_actions.CANCEL)
        self.assertEqual(task.processing_time, 1000)
        self.assertEqual(task.status, status_codes.RUNNING)
        self.assertAlmostEqual(task.running_progress, 0.1 * Task.TASK_PROGRESS_LAST_VALUE)

    def test_poll_keeps_a_remove_set_meanwhile(self):
        task = self.make_task()
        task = self.poll(task, lambda: api_sets(task.pk, pending_actions.REMOVE))
        self.assertEqual(task.pending_action, pending_actions.REMOVE)

    def test_failed_poll_result_keeps_a_remove_set_meanwhile(self):
        task = self.make_task()
        task = self.poll(task, lambda: api_sets(task.pk, pending_actions.REMOVE), status=TaskStatus.FAILED)
        self.assertEqual(task.pending_action, pending_actions.REMOVE)
        self.assertEqual(task.status, status_codes.FAILED)

    def test_poll_does_not_overwrite_columns_it_did_not_change(self):
        task = self.make_task()
        cancel_time = timezone.now()
        task = self.poll(task, lambda: Task.objects.filter(pk=task.pk).update(
            name="renamed", needs_tapis_login=True, cancel_requested_at=cancel_time))
        self.assertEqual(task.name, "renamed")
        self.assertTrue(task.needs_tapis_login)
        self.assertEqual(task.cancel_requested_at, cancel_time)
        self.assertEqual(task.processing_time, 1000)

    def test_poll_does_not_bring_back_a_task_removed_meanwhile(self):
        task = self.make_task()
        def delete_row():
            Task.objects.filter(pk=task.pk).delete()
        with mock.patch.object(ProcessingNode, 'get_task_info', side_effect=lambda *a, **k: (delete_row(), _info())[1]):
            task.process()
        self.assertFalse(Task.objects.filter(pk=task.pk).exists())

    # -- pending actions -----------------------------------------------------------------

    def test_cancel_keeps_a_remove_set_meanwhile(self):
        task = self.make_task(pending_action=pending_actions.CANCEL)
        def cancel_task(*args, **kwargs):
            api_sets(task.pk, pending_actions.REMOVE)
            return {'success': True}
        with mock.patch.object(ProcessingNode, 'cancel_task', side_effect=cancel_task), \
                mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info()):
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.CANCELED)
        self.assertEqual(task.pending_action, pending_actions.REMOVE)

    def test_cancel_clears_its_own_action(self):
        task = self.make_task(pending_action=pending_actions.CANCEL)
        with mock.patch.object(ProcessingNode, 'cancel_task', return_value={'success': True}), \
                mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info()):
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.CANCELED)
        self.assertIsNone(task.pending_action)

    def test_cancel_of_a_task_that_finished_first_keeps_the_results(self):
        # A cancel set while the results were downloaded is kept by the completion write; the
        # next tick must not mark the finished task canceled (the job finished first).
        task = self.make_task(status=status_codes.COMPLETED, pending_action=pending_actions.CANCEL)
        with mock.patch.object(ProcessingNode, 'cancel_task') as cancel_task, \
                mock.patch.object(node_requests, 'send_cancel') as send_cancel:
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.COMPLETED)
        self.assertIsNone(task.pending_action)
        cancel_task.assert_not_called()
        send_cancel.assert_not_called()

    def test_cancel_of_a_finished_task_keeps_a_remove_set_meanwhile(self):
        task = self.make_task(status=status_codes.COMPLETED, pending_action=pending_actions.CANCEL)
        real_save_fields = node_requests.save_fields
        def save_fields(*args, **kwargs):
            api_sets(task.pk, pending_actions.REMOVE)
            return real_save_fields(*args, **kwargs)
        with mock.patch.object(node_requests, 'save_fields', side_effect=save_fields):
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.COMPLETED)
        self.assertEqual(task.pending_action, pending_actions.REMOVE)

    def test_cancel_without_a_node_task_keeps_a_remove_set_meanwhile(self):
        task = self.make_task(pending_action=pending_actions.CANCEL, uuid='')
        real = node_requests.is_tapis_task
        fired = []
        def is_tapis_task(t):
            if not fired:
                fired.append(1)
                api_sets(task.pk, pending_actions.REMOVE)
            return real(t)
        with mock.patch.object(node_requests, 'is_tapis_task', side_effect=is_tapis_task):
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.CANCELED)
        self.assertEqual(task.pending_action, pending_actions.REMOVE)

    def test_restart_keeps_a_cancel_set_meanwhile(self):
        task = self.make_task(pending_action=pending_actions.RESTART, status=status_codes.FAILED, last_error="x")
        def restart_task(*args, **kwargs):
            api_sets(task.pk, pending_actions.CANCEL)
        with mock.patch.object(ProcessingNode, 'restart_task', side_effect=restart_task), \
                mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info()):
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.pending_action, pending_actions.CANCEL)
        self.assertEqual(task.uuid, "node-task-1")
        self.assertIsNone(task.last_error)

    def test_restart_clears_its_own_action_and_resets_the_run(self):
        task = self.make_task(pending_action=pending_actions.RESTART, status=status_codes.FAILED,
                              last_error="x", running_progress=0.5)
        with mock.patch.object(ProcessingNode, 'restart_task'), \
                mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info()):
            task.process()
        task = self.fresh(task)
        self.assertIsNone(task.pending_action)
        self.assertIsNone(task.last_error)

    def test_restart_that_starts_a_new_run_clears_the_node_task(self):
        task = self.make_task(pending_action=pending_actions.RESTART, status=status_codes.FAILED, upload_progress=1.0)
        with mock.patch.object(ProcessingNode, 'restart_task', side_effect=Exception("purged")):
            # the next step of the same tick would submit again: keep it out of this test
            with mock.patch.object(ProcessingNode, 'process_new_task', side_effect=RuntimeError("stop")):
                try:
                    task.process()
                except RuntimeError:
                    pass
        task = self.fresh(task)
        self.assertIsNone(task.pending_action)
        self.assertEqual(task.uuid, '')
        self.assertEqual(task.upload_progress, 0)

    def test_resume_keeps_a_remove_set_meanwhile(self):
        task = self.make_task(pending_action=pending_actions.RESUME, status=status_codes.CANCELED,
                              parent_task_uuid="parent-1")
        def resume_task(*args, **kwargs):
            api_sets(task.pk, pending_actions.REMOVE)
            return {'uuid': 'new-uuid'}
        with mock.patch.object(ProcessingNode, 'resume_task', side_effect=resume_task), \
                mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info(TaskStatus.QUEUED)):
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.pending_action, pending_actions.REMOVE)
        self.assertEqual(task.uuid, 'new-uuid')

    def test_compact_keeps_a_remove_set_meanwhile(self):
        task = self.make_task(pending_action=pending_actions.COMPACT, status=status_codes.COMPLETED)
        real_compact = Task.compact
        def compact(self_):
            api_sets(task.pk, pending_actions.REMOVE)
            real_compact(self_)
        with mock.patch('app.models.task.time.sleep'), mock.patch.object(Task, 'compact', autospec=True, side_effect=compact):
            task.process()
        task = self.fresh(task)
        self.assertTrue(task.compacted)
        self.assertEqual(task.pending_action, pending_actions.REMOVE)

    # -- submit --------------------------------------------------------------------------

    def test_submit_keeps_the_result_and_an_action_set_after_the_refresh(self):
        task = self.make_task(uuid='', status=None)
        real_refresh = Task.refresh_from_db
        def refresh(self_, *args, **kwargs):
            real_refresh(self_, *args, **kwargs)
            api_sets(task.pk, pending_actions.REMOVE)
        with mock.patch.object(ProcessingNode, 'process_new_task', return_value="new-uuid"), \
                mock.patch.object(Task, 'refresh_from_db', autospec=True, side_effect=refresh), \
                mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info(TaskStatus.QUEUED)), \
                mock.patch.object(Task, 'scan_images', return_value=[]):
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.uuid, "new-uuid")
        self.assertEqual(task.upload_progress, 1.0)
        self.assertEqual(task.pending_action, pending_actions.REMOVE)

    # -- failure and completion ----------------------------------------------------------

    def test_failure_keeps_an_action_set_meanwhile(self):
        task = self.make_task(pending_action=pending_actions.RESTART)
        api_sets(task.pk, pending_actions.REMOVE)
        task.set_failure("boom")
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.FAILED)
        self.assertEqual(task.last_error, "boom")
        self.assertEqual(task.pending_action, pending_actions.REMOVE)

    def test_failure_clears_the_action_it_was_working_on(self):
        task = self.make_task(pending_action=pending_actions.RESTART)
        task.set_failure("boom")
        self.assertIsNone(self.fresh(task).pending_action)
        self.assertIsNone(task.pending_action)

    def test_failure_of_a_removed_task_does_not_bring_it_back(self):
        task = self.make_task()
        Task.objects.filter(pk=task.pk).delete()
        task.set_failure("boom")
        self.assertFalse(Task.objects.filter(pk=task.pk).exists())

    def test_completion_does_not_write_the_request_columns(self):
        task = self.make_task()
        fields = task.completion_fields()
        for name in ('pending_action', 'cancel_requested_at', 'needs_tapis_login', 'partial', 'submitted_by'):
            self.assertNotIn(name, fields)
        for name in ('status', 'running_progress', 'size', 'orthophoto_extent', 'available_assets', 'last_error'):
            self.assertIn(name, fields)
        self.assertNotIn('id', fields)

        api_sets(task.pk, pending_actions.CANCEL)
        task.status = status_codes.COMPLETED
        task.save(update_fields=fields)
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.COMPLETED)
        self.assertEqual(task.pending_action, pending_actions.CANCEL)
