"""
Create attempts, node outage and refused restarts (task lifecycle, flag WO_TASK_LIFECYCLE_V2).
Spec: docs/design/2026-12-04-task-lifecycle.md, sections E (create), F (restart), G (outage).
All node answers are mocked.
"""
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from pyodx.exceptions import NodeConnectionError, NodeServerError

from app import pending_actions
from app.models import Task
from app.services import node_requests, tapis_jobs
from app.tests.test_node_requests import NodeRequestTestCase, _info, _response
from nodeodm import status_codes
from nodeodm.models import ProcessingNode
from nodeodm.node_requests import (CreateFailure, NodeAuthRefused, CREATE_CONNECTION, CREATE_REJECTED,
                                   CREATE_RETRYABLE, CREATE_UNKNOWN)


def failure(failure_class, text='refused', status=200):
    return CreateFailure(failure_class, text, status)


class V2Case(NodeRequestTestCase):
    def setUp(self):
        super().setUp()
        patcher = override_settings(WO_TASK_LIFECYCLE_V2=True)
        patcher.enable()
        self.addCleanup(patcher.disable)
        self.login_token()


class CreateCase(V2Case):
    def new_task(self, **kwargs):
        return self.make_task(uuid='', status=None, **kwargs)

    def submit(self, task, **patches):
        with mock.patch.object(Task, 'scan_images', return_value=[]), \
                mock.patch.object(ProcessingNode, 'process_new_task', **patches) as submit:
            task.process()
        return submit

    def attempts(self, task):
        return self.fresh(task).create_attempts

    def open_the_wait(self, task):
        cache.delete(node_requests._create_retry_key(task))
        node_requests._create_retry_after.pop(task.pk, None)


class CreateFailureTests(CreateCase):
    def test_a_definite_rejection_fails_with_the_reason(self):
        task = self.new_task()
        self.submit(task, side_effect=failure(CREATE_REJECTED, 'ClusterODM returned error: Invalid option'))
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.FAILED)
        self.assertIn('Invalid option', task.last_error)
        self.assertIsNone(task.create_attempts)

    def test_a_connection_failure_fails_at_once(self):
        task = self.new_task()
        submit = self.submit(task, side_effect=failure(CREATE_CONNECTION, 'Failed to connect', None))
        task = self.fresh(task)
        self.assertEqual(submit.call_count, 1)
        self.assertEqual(task.status, status_codes.FAILED)
        self.assertIn('Connection error', task.last_error)

    def test_a_connection_error_from_the_wrapper_fails_at_once(self):
        task = self.new_task()
        self.submit(task, side_effect=NodeConnectionError('down'))
        self.assertEqual(self.fresh(task).status, status_codes.FAILED)

    def test_an_unknown_outcome_is_held_as_unconfirmed_and_never_sent_again(self):
        task = self.new_task()
        submit = self.submit(task, side_effect=failure(CREATE_UNKNOWN, 'No UUID in response'))
        task = self.fresh(task)
        self.assertIsNone(task.status)
        self.assertEqual(task.uuid, '')
        self.assertTrue(tapis_jobs.is_create_unconfirmed(task))
        self.assertIsNotNone(task.create_unconfirmed_at)
        self.assertIsNone(task.create_attempts)  # the hold is its own column, not a counter value
        self.assertIn('did not confirm', task.last_error)
        self.assertEqual(tapis_jobs.get_status(task.id)['tapis_state'], tapis_jobs.STATE_UNCONFIRMED)
        for _ in range(3):
            submit = self.submit(task, return_value='new-uuid')
            submit.assert_not_called()
        self.assertEqual(self.fresh(task).uuid, '')

    def test_the_unconfirmed_hold_is_kept_with_the_flag_off(self):
        task = self.new_task()
        self.submit(task, side_effect=failure(CREATE_UNKNOWN))
        with override_settings(WO_TASK_LIFECYCLE_V2=False):
            submit = self.submit(self.fresh(task), return_value='new-uuid')
            submit.assert_not_called()
            Task.objects.filter(pk=task.pk).update(pending_action=pending_actions.RESTART)
            submit = self.submit(self.fresh(task), return_value='new-uuid')
            submit.assert_not_called()
        self.assertEqual(self.fresh(task).uuid, '')

    def test_the_unconfirmed_hold_survives_a_cache_flush(self):
        task = self.new_task()
        self.submit(task, side_effect=failure(CREATE_UNKNOWN))
        cache.clear()
        submit = self.submit(task, return_value='new-uuid')
        submit.assert_not_called()

    def test_a_timeout_answered_by_the_node_with_an_error_is_unconfirmed(self):
        from nodeodm.node_requests import classify_create_failure
        self.assertEqual(classify_create_failure(200, error_text='Submission timed out'), CREATE_UNKNOWN)

    def test_a_restart_does_not_resubmit_an_unconfirmed_task(self):
        task = self.new_task()
        self.submit(task, side_effect=failure(CREATE_UNKNOWN))
        Task.objects.filter(pk=task.pk).update(pending_action=pending_actions.RESTART)
        submit = self.submit(self.fresh(task), return_value='new-uuid')
        submit.assert_not_called()
        task = self.fresh(task)
        self.assertIsNone(task.pending_action)
        self.assertTrue(tapis_jobs.is_create_unconfirmed(task))


class CreateRetryTests(CreateCase):
    def test_five_refusals_fail_the_task_with_the_message(self):
        task = self.new_task()
        for n in range(1, 5):
            self.open_the_wait(task)
            self.submit(task, side_effect=failure(CREATE_RETRYABLE, 'limit'))
            fresh = self.fresh(task)
            self.assertIsNone(fresh.status, n)
            self.assertEqual(fresh.create_attempts, n)
        self.open_the_wait(task)
        self.submit(task, side_effect=failure(CREATE_RETRYABLE, 'ClusterODM returned error: limit'))
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.FAILED)
        self.assertEqual(task.create_attempts, 5)
        self.assertIn('after 5 attempts', task.last_error)
        self.assertIn('limit', task.last_error)

    @override_settings(WO_TASK_CREATE_MAX_ATTEMPTS=2)
    def test_the_attempt_limit_is_a_setting(self):
        task = self.new_task()
        self.submit(task, side_effect=failure(CREATE_RETRYABLE))
        self.assertIsNone(self.fresh(task).status)
        self.open_the_wait(task)
        self.submit(task, side_effect=failure(CREATE_RETRYABLE))
        self.assertEqual(self.fresh(task).status, status_codes.FAILED)

    def test_attempts_are_at_least_the_wait_apart(self):
        task = self.new_task()
        self.submit(task, side_effect=failure(CREATE_RETRYABLE))
        for _ in range(3):
            submit = self.submit(task, return_value='new-uuid')
            submit.assert_not_called()
        self.assertEqual(self.attempts(task), 1)
        self.open_the_wait(task)  # the wait has passed
        submit = self.submit(task, return_value='new-uuid')
        submit.assert_called_once()

    @override_settings(WO_TASK_CREATE_RETRY_SECONDS=17)
    def test_the_wait_is_a_setting(self):
        task = self.new_task()
        with mock.patch('app.services.node_requests.cache') as fake_cache:
            fake_cache.get.return_value = None
            node_requests._wait_before_create_retry(task)
        fake_cache.set.assert_called_once_with(node_requests._create_retry_key(task), 1, 17)

    def test_success_on_the_second_attempt(self):
        task = self.new_task()
        self.submit(task, side_effect=failure(CREATE_RETRYABLE))
        self.open_the_wait(task)
        self.submit(task, return_value='new-uuid')
        task = self.fresh(task)
        self.assertEqual(task.uuid, 'new-uuid')
        self.assertEqual(task.create_attempts, 1)
        self.assertNotEqual(task.status, status_codes.FAILED)

    def test_a_cache_flush_does_not_reset_the_counter(self):  # G11
        task = self.new_task()
        self.submit(task, side_effect=failure(CREATE_RETRYABLE))
        cache.clear()
        self.assertEqual(self.attempts(task), 1)

    def test_a_restart_after_the_last_attempt_starts_again_from_zero(self):
        task = self.new_task()
        Task.objects.filter(pk=task.pk).update(create_attempts=5, status=status_codes.FAILED,
                                               pending_action=pending_actions.RESTART)
        self.submit(self.fresh(task), return_value='new-uuid')
        task = self.fresh(task)
        self.assertIsNone(task.create_attempts)
        self.assertIsNone(task.status)
        self.assertIsNone(task.pending_action)

    def test_a_restart_clears_the_stored_job_id_and_the_attempts(self):
        task = self.make_task(status=status_codes.FAILED, pending_action=pending_actions.RESTART,
                              tapis_job_id='job-1', create_attempts=2)
        with mock.patch.object(ProcessingNode, 'restart_task', return_value={'success': True}):
            task.process()
        task = self.fresh(task)
        self.assertEqual((task.uuid, task.tapis_job_id, task.create_attempts), ('node-task-1', None, None))

    def test_a_resume_clears_the_stored_job_id_and_the_attempts(self):
        task = self.make_task(status=status_codes.FAILED, pending_action=pending_actions.RESUME,
                              parent_task_uuid='parent-1', tapis_job_id='job-1', create_attempts=2)
        with mock.patch.object(ProcessingNode, 'resume_task', return_value={'uuid': 'new-version'}):
            task.process()
        task = self.fresh(task)
        self.assertEqual((task.uuid, task.tapis_job_id, task.create_attempts), ('new-version', None, None))

    def test_the_old_behaviour_with_the_flag_off(self):
        with override_settings(WO_TASK_LIFECYCLE_V2=False):
            task = self.new_task()
            for effect in (failure(CREATE_UNKNOWN), failure(CREATE_RETRYABLE), failure(CREATE_REJECTED)):
                with self.assertRaises(CreateFailure):  # raised as before: the task is tried again at the next tick
                    self.submit(task, side_effect=effect)
            task = self.fresh(task)
            self.assertIsNone(task.status)
            self.assertIsNone(task.create_attempts)
            self.assertFalse(tapis_jobs.is_create_unconfirmed(task))


class CreateOtherNodeTests(V2Case):
    def test_a_plain_node_is_not_held(self):
        task = self.make_task(node=self.plain_node, uuid='', status=None)
        with mock.patch.object(Task, 'scan_images', return_value=[]), \
                mock.patch.object(ProcessingNode, 'process_new_task', side_effect=failure(CREATE_UNKNOWN)):
            try:
                task.process()
            except CreateFailure:
                pass
        self.assertFalse(tapis_jobs.is_create_unconfirmed(task))


class CancelWithoutUuidTests(CreateCase):
    def test_a_cancel_of_a_task_with_no_create_problem_is_canceled_at_once(self):
        task = self.new_task(pending_action=pending_actions.CANCEL)
        task.process()
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)

    def test_a_cancel_of_an_unconfirmed_task_is_held_as_requested(self):  # Q9
        task = self.new_task()
        self.submit(task, side_effect=failure(CREATE_UNKNOWN))
        Task.objects.filter(pk=task.pk).update(pending_action=pending_actions.CANCEL)
        self.submit(self.fresh(task), return_value='new-uuid')
        task = self.fresh(task)
        self.assertIsNone(task.status)
        self.assertIsNone(task.pending_action)
        self.assertIsNotNone(task.cancel_requested_at)
        self.assertEqual(node_requests.cancel_view(task)['state'], 'requested')
        # it stays held, and nothing is sent: there is no node task to cancel
        with mock.patch.object(ProcessingNode, 'cancel_task') as cancel:
            submit = self.submit(task, return_value='new-uuid')
        cancel.assert_not_called()
        submit.assert_not_called()
        self.assertIsNone(self.fresh(task).status)

    def test_a_cancel_of_a_task_waiting_for_a_retry_is_canceled_at_once(self):
        task = self.new_task()
        self.submit(task, side_effect=failure(CREATE_RETRYABLE))
        Task.objects.filter(pk=task.pk).update(pending_action=pending_actions.CANCEL)
        self.fresh(task).process()
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)


class OutageCase(V2Case):
    def setUp(self):
        super().setUp()
        ProcessingNode.objects.filter(pk=self.node.pk).update(
            last_refreshed=timezone.now() - timezone.timedelta(hours=1))
        self.node.refresh_from_db()

    def outage_task(self, status, **kwargs):
        return self.make_task(status=status, auto_processing_node=True, tapis_job_id='job-1', **kwargs)

    def tick(self, task, info_error=None):
        error = info_error or NodeConnectionError('down')
        with mock.patch.object(ProcessingNode, 'get_task_info_with_raw', side_effect=error), \
                mock.patch.object(Task, 'scan_images', return_value=[]), \
                mock.patch.object(ProcessingNode, 'process_new_task', return_value='second-uuid') as submit:
            task.process()
        return submit


class OutageTests(OutageCase):
    def test_a_queued_task_keeps_its_uuid_and_node_and_is_not_resubmitted(self):
        task = self.outage_task(status_codes.QUEUED)
        submit = self.tick(task)
        submit.assert_not_called()
        task = self.fresh(task)
        self.assertEqual((task.uuid, task.processing_node_id, task.status),
                         ('node-task-1', self.node.id, status_codes.QUEUED))
        self.assertEqual(task.tapis_job_id, 'job-1')
        self.assertIsNotNone(node_requests.unreachable_since(task))

    def test_a_running_task_is_held_and_not_failed(self):
        task = self.outage_task(status_codes.RUNNING)
        submit = self.tick(task)
        submit.assert_not_called()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.RUNNING)
        self.assertIsNone(task.last_error)
        self.assertEqual(task.uuid, 'node-task-1')

    def test_the_unreachable_time_is_the_first_observation(self):
        task = self.outage_task(status_codes.RUNNING)
        self.tick(task)
        first = node_requests.unreachable_since(task)
        self.tick(self.fresh(task))
        self.assertEqual(node_requests.unreachable_since(task), first)

    def test_a_successful_read_clears_the_unreachable_time(self):
        task = self.outage_task(status_codes.RUNNING)
        self.tick(task)
        ProcessingNode.objects.filter(pk=self.node.pk).update(last_refreshed=timezone.now())
        with mock.patch.object(ProcessingNode, 'get_task_info_with_raw', return_value=(_info(), {})), \
                mock.patch.object(ProcessingNode, 'get_task_tapis_job', return_value=None):
            self.fresh(task).process()
        self.assertIsNone(node_requests.unreachable_since(task))

    def test_a_confirmed_not_found_queued_task_is_sent_again(self):
        task = self.outage_task(status_codes.QUEUED, create_attempts=1)
        tapis_jobs.record_status(task.id, {'tapisStatus': 'NOT_FOUND', 'tapisStatusAt': 1700000000000})
        submit = self.tick(task)
        task = self.fresh(task)
        self.assertEqual((task.uuid, task.status, task.processing_node_id, task.tapis_job_id, task.create_attempts),
                         ('', None, None, None, None))
        self.assertIsNone(tapis_jobs.get_status(task.id))
        submit.assert_not_called()  # the next tick assigns a node and submits

    def test_a_running_task_is_not_sent_again_even_when_the_job_is_not_found(self):
        task = self.outage_task(status_codes.RUNNING)
        tapis_jobs.record_status(task.id, {'tapisStatus': 'NOT_FOUND'})
        self.tick(task)
        task = self.fresh(task)
        self.assertEqual((task.uuid, task.status), ('node-task-1', status_codes.RUNNING))

    def test_other_statuses_do_not_confirm_a_missing_job(self):
        for status in ('RUNNING', 'QUEUED', 'FINISHED', None):
            cache.clear()
            task = self.outage_task(status_codes.QUEUED)
            tapis_jobs.record_status(task.id, {'tapisStatus': status})
            self.tick(task)
            self.assertEqual(self.fresh(task).uuid, 'node-task-1', status)

    def test_a_legacy_task_with_no_stored_job_id_is_held(self):  # D9
        task = self.make_task(status=status_codes.QUEUED, auto_processing_node=True)
        self.assertIsNone(task.tapis_job_id)
        submit = self.tick(task)
        submit.assert_not_called()
        task = self.fresh(task)
        self.assertEqual((task.uuid, task.processing_node_id), ('node-task-1', self.node.id))

    def test_a_plain_node_keeps_the_upstream_rules(self):
        ProcessingNode.objects.filter(pk=self.plain_node.pk).update(
            last_refreshed=timezone.now() - timezone.timedelta(hours=1))
        self.plain_node.refresh_from_db()
        task = self.make_task(node=self.plain_node, status=status_codes.QUEUED, auto_processing_node=True)
        with mock.patch.object(ProcessingNode, 'find_best_available_node', return_value=None):
            task.process()
        task = self.fresh(task)
        self.assertEqual((task.uuid, task.processing_node_id, task.status), ('', None, None))

    def test_the_flag_off_keeps_the_old_rules(self):
        with override_settings(WO_TASK_LIFECYCLE_V2=False):
            queued = self.outage_task(status_codes.QUEUED)
            with mock.patch.object(ProcessingNode, 'find_best_available_node', return_value=None):
                queued.process()
            queued = self.fresh(queued)
            self.assertEqual((queued.uuid, queued.processing_node_id, queued.status), ('', None, None))
            self.assertEqual(queued.tapis_job_id, 'job-1')
            running = self.outage_task(status_codes.RUNNING)
            running.process()
            self.assertEqual(self.fresh(running).status, status_codes.FAILED)


class PollErrorTests(V2Case):
    """G4: a poll that fails or answers with an error holds the task and marks the status stale."""

    def poll(self, **patch):
        task = self.make_task()
        tapis_jobs.record_status(task.id, {'tapisStatus': 'RUNNING', 'tapisStatusAt': 1700000000000})
        with mock.patch.object(ProcessingNode, 'get_task_info_with_raw', **patch):
            task.process()
        return self.fresh(task)

    def test_an_error_answer_holds_the_task_and_marks_the_status_stale(self):
        task = self.poll(side_effect=NodeServerError('ClusterODM error: something went wrong'))
        self.assertEqual(task.status, status_codes.RUNNING)
        self.assertIsNone(task.last_error)
        entry = tapis_jobs.get_status(task.id)
        self.assertTrue(entry['stale'])
        self.assertEqual(entry['tapis_state'], tapis_jobs.STATE_RUNNING)

    def test_a_200_error_body_through_the_wrapper_holds_the_task(self):
        from app.tests.test_node_requests import _response
        task = self.make_task()
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get',
                        return_value=_response({'error': 'something went wrong'})):
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.RUNNING)
        self.assertIsNone(task.last_error)

    def test_an_unknown_task_answer_holds_the_task(self):
        from app.tests.test_node_requests import _response
        task = self.make_task()
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get',
                        return_value=_response({}, 404, 'No task table entry')):
            task.process()
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)

    def test_each_failure_holds_and_marks_stale(self):
        import requests
        from app.tests.test_node_requests import _response
        cases = [{'return_value': _response({}, code, 'x')} for code in (401, 403, 404, 500, 503)]
        cases += [{'side_effect': requests.exceptions.Timeout('slow')},
                  {'side_effect': requests.exceptions.ConnectionError('down')},
                  {'return_value': _response({'error': 'x'})}]
        for effect in cases:
            cache.clear()
            task = self.make_task()
            tapis_jobs.record_status(task.id, {'tapisStatus': 'RUNNING'})
            with mock.patch('nodeodm.jwt_node_wrapper.requests.get', **effect):
                task.process()
            task = self.fresh(task)
            self.assertEqual(task.status, status_codes.RUNNING, effect)
            self.assertIsNone(task.last_error, effect)
            self.assertTrue(tapis_jobs.get_status(task.id)['stale'], effect)

    def test_the_flag_off_fails_a_task_on_an_error_body(self):
        from app.tests.test_node_requests import _response
        with override_settings(WO_TASK_LIFECYCLE_V2=False):
            task = self.make_task()
            with mock.patch('nodeodm.jwt_node_wrapper.requests.get', return_value=_response({'error': 'boom'})):
                task.process()
        self.assertEqual(self.fresh(task).status, status_codes.FAILED)


class SilentNodeTests(V2Case):
    """UX-51: a node that stopped reporting on a task is shown to its editors, polled once a minute
    and logged once an hour, and the task is still held (G4)."""

    NO_ENTRY = 'ClusterODM error: Invalid route for taskId node-task-1:info, no task table entry.'

    def error_tick(self, task):
        with mock.patch.object(ProcessingNode, 'get_task_info_with_raw', side_effect=NodeServerError(self.NO_ENTRY)) as get:
            task.process()
        return get

    def silent_for(self, task, minutes):
        since = (timezone.now() - timezone.timedelta(minutes=minutes)).isoformat()
        cache.set(node_requests._unreachable_key(task), since, 3600)
        return since

    def test_a_short_silence_is_neither_shown_nor_slowed(self):
        task = self.make_task()
        self.error_tick(task)
        self.assertIsNotNone(node_requests.unreachable_since(task))
        self.assertIsNone(node_requests.silent_since(task))
        self.assertFalse(node_requests.poll_backed_off(task))
        self.error_tick(self.fresh(task)).assert_called_once()

    def test_a_long_silence_is_shown_and_polled_at_most_once_a_minute(self):
        task = self.make_task()
        since = self.silent_for(task, 11)
        self.error_tick(task)
        task = self.fresh(task)
        self.assertEqual((task.status, task.last_error), (status_codes.RUNNING, None))
        self.assertEqual(node_requests.silent_since(task), since)
        self.assertTrue(node_requests.poll_backed_off(task))
        self.error_tick(task).assert_not_called()

    def test_the_failed_poll_is_logged_once_while_the_node_does_not_report(self):
        task = self.make_task()
        with self.assertLogs('app.logger', level='WARNING') as logs:
            for _ in range(3):
                self.error_tick(self.fresh(task))
        self.assertEqual(sum('connection/timeout error' in line for line in logs.output), 1)

    def test_a_report_ends_the_silence(self):
        task = self.make_task()
        self.silent_for(task, 11)
        self.error_tick(task)
        cache.delete(node_requests._silent_poll_key(task))  # the minute has passed
        with mock.patch.object(ProcessingNode, 'get_task_info_with_raw', return_value=(_info(), {})), \
                mock.patch.object(ProcessingNode, 'get_task_tapis_job', return_value=None):
            self.fresh(task).process()
        self.assertIsNone(node_requests.silent_since(task))
        self.assertFalse(node_requests.poll_backed_off(task))
        self.assertIsNone(cache.get(node_requests._silent_log_key(task)), 'a later silence is logged again')

    def test_an_ended_task_or_another_node_is_never_silent(self):
        task = self.make_task(status=status_codes.FAILED)
        self.silent_for(task, 11)
        self.assertIsNone(node_requests.silent_since(task))
        plain = self.make_task(node=self.plain_node)
        self.silent_for(plain, 11)
        self.assertIsNone(node_requests.silent_since(plain))

    def test_a_task_with_no_node_task_or_being_removed_is_never_silent(self):
        for fields in ({'uuid': ''}, {'pending_action': pending_actions.REMOVE}):
            task = self.make_task(**fields)
            self.silent_for(task, 11)
            self.assertIsNone(node_requests.silent_since(task), fields)

    def test_a_restart_or_a_resume_ends_the_silence(self):
        for action, call, answer in ((pending_actions.RESTART, 'restart_task', {'success': True}),
                                     (pending_actions.RESUME, 'resume_task', {'uuid': 'new-version'})):
            task = self.make_task(status=status_codes.FAILED, pending_action=action, parent_task_uuid='parent-1')
            since = self.silent_for(task, 11)
            cache.set(node_requests._silent_poll_key(task), 1, 60)
            with mock.patch.object(ProcessingNode, call, return_value=answer), \
                    mock.patch.object(ProcessingNode, 'get_task_info_with_raw',
                                      side_effect=NodeConnectionError('down')) as get:
                task.process()
            get.assert_called_once()  # the new job is polled at once
            self.assertNotEqual(node_requests.unreachable_since(task), since, action)

    def test_other_connection_errors_are_still_logged(self):
        task = self.make_task(status=status_codes.FAILED, pending_action=pending_actions.RESTART)
        self.silent_for(task, 11)
        cache.set(node_requests._silent_log_key(task), 1, 3600)  # a failed poll was just logged
        with self.assertLogs('app.logger', level='WARNING') as logs, \
                mock.patch.object(ProcessingNode, 'restart_task', side_effect=NodeConnectionError('down')):
            task.process()
        self.assertTrue(any('connection/timeout error' in line for line in logs.output), logs.output)
        self.assertTrue(node_requests.log_poll_failure(task, NodeConnectionError('down')))

    def test_the_flag_off_neither_shows_nor_slows(self):
        task = self.make_task()
        self.silent_for(task, 11)
        with override_settings(WO_TASK_LIFECYCLE_V2=False):
            self.assertIsNone(node_requests.silent_since(task))
            node_requests.slow_silent_poll(task)
            self.assertFalse(node_requests.poll_backed_off(task))
            failed_poll = NodeConnectionError('down')
            failed_poll.from_poll = True
            self.assertTrue(node_requests.log_poll_failure(task, failed_poll))


class UnreadableAnswerTests(V2Case):
    """UX-52: the answers ClusterODX gives for a task it failed itself, read through the real wrapper."""

    FAILED = {'uuid': 'node-task-1', 'name': 'node-task-1', 'dateCreated': 1796565121431, 'progress': 0,
              'processingTime': -1, 'output': [], 'tapisStatus': 'RUNNING', 'tapisStatusAt': 1796525881694,
              'status': {'code': 30, 'errorMessage': 'Tapis job j-1 stopped answering for 60 minutes, so its worker was removed.'}}

    def poll(self, task, answer):
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get', return_value=_response(answer)), \
                mock.patch.object(ProcessingNode, 'get_task_tapis_job', return_value=None):
            task.process()
        return self.fresh(task)

    def test_a_failed_answer_without_an_image_count_fails_the_task(self):
        task = self.make_task()
        cache.set(node_requests._unreachable_key(task), timezone.now().isoformat(), 3600)
        task = self.poll(task, self.FAILED)
        self.assertEqual((task.status, task.last_error), (status_codes.FAILED, self.FAILED['status']['errorMessage']))
        self.assertIsNone(node_requests.unreachable_since(task))

    def test_an_answer_that_cannot_be_read_holds_the_task(self):
        task = self.poll(self.make_task(), {'uuid': 'node-task-1', 'name': 'node-task-1'})
        self.assertEqual((task.status, task.last_error), (status_codes.RUNNING, None))
        self.assertIsNotNone(node_requests.unreachable_since(task))


class RefusedRestartTests(V2Case):
    def restart(self, effect, options=None, status=status_codes.FAILED):
        task = self.make_task(status=status, pending_action=pending_actions.RESTART,
                              options=options if options is not None else [{'name': 'rerun-from', 'value': 'odm_meshing'}],
                              tapis_job_id='job-1', create_attempts=1)
        with mock.patch.object(ProcessingNode, 'restart_task', **effect):
            task.process()
        return self.fresh(task)

    def test_a_refused_rerun_from_keeps_the_uuid_and_the_options(self):
        task = self.restart({'side_effect': NodeServerError('ClusterODM restart returned error: no checkpoint')})
        self.assertEqual(task.uuid, 'node-task-1')
        self.assertEqual(task.options, [{'name': 'rerun-from', 'value': 'odm_meshing'}])
        self.assertEqual(task.status, status_codes.FAILED)
        self.assertIsNone(task.pending_action)
        self.assertIn('will not resume from odm_meshing', task.last_error)
        self.assertIn('no checkpoint', task.last_error)
        self.assertEqual((task.tapis_job_id, task.create_attempts), ('job-1', 1))

    def test_any_other_error_with_a_rerun_from_is_a_refusal(self):
        task = self.restart({'side_effect': Exception('Failed to restart task: 500 - boom')})
        self.assertEqual(task.uuid, 'node-task-1')
        self.assertIn('will not resume from', task.last_error)

    def test_a_canceled_task_stays_canceled(self):
        task = self.restart({'side_effect': NodeServerError('no')}, status=status_codes.CANCELED)
        self.assertEqual((task.status, task.uuid), (status_codes.CANCELED, 'node-task-1'))

    def test_a_refused_restart_from_the_first_stage_starts_a_new_run(self):
        # "From Load Dataset" reruns everything; ClusterODX refuses it for a task that never
        # reached a worker, which must not leave the task with no way to run again.
        refusal = NodeServerError('ClusterODM restart returned error: Action not supported. Please create a new task.')
        task = self.restart({'side_effect': refusal}, options=[{'name': 'rerun-from', 'value': 'dataset'}])
        self.assertEqual((task.uuid, task.options, task.status, task.last_error), ('', [], None, None))
        self.assertIsNone(task.pending_action)
        self.assertEqual((task.tapis_job_id, task.create_attempts), (None, None))

    def test_a_restart_with_no_stage_that_the_node_forgot_still_starts_a_new_run(self):
        task = self.restart({'side_effect': NodeServerError('no task table entry')}, options=[])
        self.assertEqual((task.uuid, task.status), ('', None))

    def test_an_owner_refusal_leads_to_sign_in(self):
        for effect in (NodeAuthRefused(403), NodeServerError('Invalid route for taskId x (not_owner).')):
            task = self.restart({'side_effect': effect})
            self.assertTrue(task.needs_tapis_login, effect)
            self.assertEqual((task.uuid, task.status), ('node-task-1', status_codes.FAILED), effect)
            self.assertIsNone(task.pending_action)
            self.assertIsNone(task.last_error)

    def test_an_expired_session_with_a_rerun_from_still_leads_to_sign_in(self):
        task = self.restart({'side_effect': Exception('session has expired')})
        self.assertTrue(task.needs_tapis_login)
        self.assertIsNone(task.last_error)

    def test_an_unreachable_node_is_tried_again(self):
        task = self.restart({'side_effect': NodeConnectionError('down')})
        self.assertEqual(task.pending_action, pending_actions.RESTART)
        self.assertEqual(task.uuid, 'node-task-1')

    def test_the_flag_off_falls_back_to_a_full_run(self):
        with override_settings(WO_TASK_LIFECYCLE_V2=False):
            task = self.restart({'side_effect': NodeServerError('no checkpoint')})
        self.assertEqual((task.uuid, task.options, task.status), ('', [], None))
