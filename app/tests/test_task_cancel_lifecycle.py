"""
Cancel reconciliation and the status read of the poll (task lifecycle, flag WO_TASK_LIFECYCLE_V2).
Spec: docs/design/2026-12-04-task-lifecycle.md, section C (cancel table) and D (polling).
"""
import os
from unittest import mock

import requests
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from pyodx.exceptions import NodeConnectionError
from pyodx.types import TaskStatus

from app import pending_actions
from app.services import node_requests, tapis_jobs
from app.tests.test_node_requests import NodeRequestTestCase, _info, _response
from nodeodm import status_codes
from nodeodm.models import ProcessingNode
from nodeodm.node_requests import NodeAuthRefused

REQUESTED = {'success': False, 'cancel': 'requested'}
CONFIRMED = {'success': True, 'cancel': 'confirmed'}
FAILED = {'success': False, 'cancel': 'failed', 'reason': 'Tapis refused the cancel'}
NO_TOKEN = {'success': False, 'error': 'cancel_not_confirmed'}


def ago(**kwargs):
    return timezone.now() - timezone.timedelta(**kwargs)


class LifecycleCase(NodeRequestTestCase):
    def setUp(self):
        super().setUp()
        patcher = override_settings(WO_TASK_LIFECYCLE_V2=True)
        patcher.enable()
        self.addCleanup(patcher.disable)

    def tapis(self, task, status, at=1700000000000):
        tapis_jobs.record_status(task.id, {'tapisStatus': status, 'tapisStatusAt': at})

    def tick(self, task, cancel=None, raw=None, **cancel_patch):
        """One process() tick with the node's cancel and info answers mocked."""
        cancel_patch = cancel_patch or {'return_value': cancel if cancel is not None else REQUESTED}
        with mock.patch.object(ProcessingNode, 'cancel_task', **cancel_patch) as cancel_mock, \
                mock.patch.object(ProcessingNode, 'get_task_info_with_raw',
                                  return_value=(_info(), raw if raw is not None else {})), \
                mock.patch.object(ProcessingNode, 'get_task_tapis_job', return_value=None):
            task.process()
        return cancel_mock

    def resend(self, task, cancel=None, **cancel_patch):
        """The resend step alone, with its one-minute throttle open."""
        cache.delete(node_requests._cancel_throttle_key(task))
        cancel_patch = cancel_patch or {'return_value': cancel if cancel is not None else REQUESTED}
        with mock.patch.object(ProcessingNode, 'cancel_task', **cancel_patch) as cancel_mock:
            node_requests.resend_cancel_if_due(task)
        return cancel_mock

    def cancel_now(self, **kwargs):
        task = self.make_task(pending_action=pending_actions.CANCEL)
        self.tick(task, **kwargs)
        return self.fresh(task)


class CancelTableTests(LifecycleCase):
    def test_requested(self):
        task = self.cancel_now(cancel=REQUESTED)
        self.assertEqual(task.status, status_codes.RUNNING)
        self.assertIsNone(task.pending_action)
        self.assertIsNotNone(task.cancel_requested_at)
        self.assertEqual(node_requests.cancel_view(task)['state'], 'requested')

    def test_confirmed_by_success_or_by_the_cancel_field(self):
        for answer in ({'success': True}, CONFIRMED, {'success': False, 'cancel': 'confirmed'}):
            cache.clear()
            task = self.cancel_now(cancel=answer)
            self.assertEqual(task.status, status_codes.CANCELED, answer)
            self.assertIsNone(node_requests.cancel_view(task), answer)

    def test_a_later_confirmed_answer_cancels_a_requested_task(self):
        task = self.cancel_now(cancel=REQUESTED)
        self.resend(task, cancel=CONFIRMED)
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)

    def test_tapis_cancelled_confirms(self):
        task = self.make_task(cancel_requested_at=ago(minutes=1))
        self.tapis(task, 'CANCELLED')
        cancel = self.resend(task)
        cancel.assert_not_called()
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)

    def test_tapis_failed_during_cancel_is_canceled_with_a_note(self):
        task = self.make_task(cancel_requested_at=ago(minutes=1))
        self.tapis(task, 'FAILED')
        cancel = self.resend(task)
        cancel.assert_not_called()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.CANCELED)
        self.assertEqual(task.last_error, 'Canceled (the job had already stopped with an error)')

    def test_tapis_failed_before_the_first_cancel_is_canceled_with_a_note(self):
        task = self.make_task(pending_action=pending_actions.CANCEL)
        self.tapis(task, 'FAILED')
        cancel = self.tick(task)
        cancel.assert_not_called()
        task = self.fresh(task)
        self.assertEqual((task.status, task.pending_action), (status_codes.CANCELED, None))
        self.assertIn('stopped with an error', task.last_error)

    def test_tapis_failed_seen_by_the_poll_ends_the_cancel_and_not_the_task_as_failed(self):
        task = self.make_task(cancel_requested_at=ago(minutes=1))
        raw = {'tapisStatus': 'FAILED', 'tapisStatusAt': 1700000000000}
        with mock.patch.object(ProcessingNode, 'cancel_task', return_value=REQUESTED), \
                mock.patch.object(ProcessingNode, 'get_task_info_with_raw',
                                  return_value=(_info(TaskStatus.FAILED), raw)), \
                mock.patch.object(ProcessingNode, 'get_task_tapis_job', return_value=None):
            cache.set(node_requests._cancel_throttle_key(task), 1, 60)  # no resend in this tick
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.CANCELED)
        self.assertIn('stopped with an error', task.last_error)

    def failed_poll(self, task, error, output=()):
        info = _info(TaskStatus.FAILED)
        info.last_error = error
        info.output = list(output)
        with mock.patch.object(ProcessingNode, 'cancel_task', return_value=REQUESTED), \
                mock.patch.object(ProcessingNode, 'get_task_info_with_raw', return_value=(info, {})), \
                mock.patch.object(ProcessingNode, 'get_task_tapis_job', return_value=None):
            cache.set(node_requests._cancel_throttle_key(task), 1, 60)  # no resend in this tick
            task.process()
        return self.fresh(task)

    def test_a_failed_answer_from_the_node_ends_a_pending_cancel_as_canceled(self):
        # UX-51: the worker died before the cancel reached it, and ClusterODX failed the task
        error = 'Tapis job j-1 stopped answering for 61 minutes, so its worker was removed.'
        task = self.failed_poll(self.make_task(cancel_requested_at=ago(minutes=5)), error)
        self.assertEqual(task.status, status_codes.CANCELED)
        self.assertEqual(task.last_error, 'Canceled (the job had already stopped with an error): ' + error)

    def test_the_node_output_of_a_failed_answer_is_kept_when_the_cancel_ends_the_task(self):
        task = self.make_task(cancel_requested_at=ago(minutes=5))
        os.makedirs(task.task_path(), exist_ok=True)
        task = self.failed_poll(task, 'boom', output=['[ERROR] Cannot process dataset'])
        self.assertEqual(task.status, status_codes.CANCELED)
        self.assertIn('[ERROR] Cannot process dataset', task.console.output())

    def test_a_failed_answer_without_a_pending_cancel_still_fails_the_task(self):
        task = self.failed_poll(self.make_task(), 'boom')
        self.assertEqual((task.status, task.last_error), (status_codes.FAILED, 'boom'))

    def test_tapis_finished_first_is_not_canceled_and_nothing_is_sent(self):
        task = self.make_task(pending_action=pending_actions.CANCEL)
        self.tapis(task, 'FINISHED')
        cancel = self.tick(task)
        cancel.assert_not_called()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.RUNNING)
        self.assertIsNone(task.pending_action)
        self.assertIsNone(task.cancel_requested_at)

    def test_tapis_finished_during_cancel_is_not_resent_and_the_poll_completes_it(self):
        task = self.make_task(cancel_requested_at=ago(minutes=1))
        self.tapis(task, 'FINISHED')
        cancel = self.resend(task)
        cancel.assert_not_called()
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)
        # the poll then reports COMPLETED: no cancel is pending any more
        type(task).objects.filter(pk=task.pk).update(status=status_codes.COMPLETED)
        self.assertIsNone(node_requests.cancel_view(self.fresh(task)))

    def test_failed_answer_carries_its_reason_and_is_retried(self):
        task = self.cancel_now(cancel=FAILED)
        view = node_requests.cancel_view(task)
        self.assertEqual((view['state'], view['reason']), ('failed', 'Tapis refused the cancel'))
        self.assertEqual(task.status, status_codes.RUNNING)
        cancel = self.resend(task, cancel=FAILED)
        self.assertEqual(cancel.call_count, 1)

    def test_declined_answers_stay_requested_and_say_sign_in(self):
        for effect in ({'return_value': NO_TOKEN},
                       {'return_value': {'success': False, 'status': 401}},
                       {'return_value': {'success': False, 'status': 403}},
                       {'return_value': {'success': False, 'status': 404}},
                       {'side_effect': NodeAuthRefused(403)}):
            cache.clear()
            task = self.make_task(pending_action=pending_actions.CANCEL)
            self.tick(task, **effect)
            task = self.fresh(task)
            self.assertEqual(task.status, status_codes.RUNNING, effect)
            self.assertEqual(node_requests.cancel_view(task)['state'], 'declined', effect)

    def test_a_network_failure_keeps_the_last_outcome(self):
        task = self.cancel_now(cancel=FAILED)
        self.resend(task, side_effect=NodeConnectionError('down'))
        self.assertEqual(node_requests.cancel_view(self.fresh(task))['state'], 'failed')

    def test_unknown_status_stays_requested(self):
        task = self.make_task(cancel_requested_at=ago(minutes=1))
        self.tapis(task, 'PAUSED')
        cancel = self.resend(task)
        self.assertEqual(cancel.call_count, 1)  # the cancel is still sent
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)
        self.assertEqual(node_requests.cancel_view(self.fresh(task))['state'], 'requested')

    def test_no_fresh_status_stays_requested(self):
        task = self.make_task(cancel_requested_at=ago(minutes=1))
        self.tapis(task, 'FAILED')
        tapis_jobs.record_poll_failure(task.id)  # the last read failed: the status is stale
        self.resend(task)
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)
        cache.clear()  # the cache expired
        self.resend(task)
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)

    def test_bound_passed_is_not_confirmed_and_resends_continue(self):
        task = self.make_task(cancel_requested_at=ago(minutes=16))
        cancel = self.resend(task, cancel=FAILED)
        self.assertEqual(cancel.call_count, 1)
        view = node_requests.cancel_view(self.fresh(task))
        self.assertEqual((view['state'], view['reason']), ('not_confirmed', 'Tapis refused the cancel'))
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)
        cancel = self.resend(self.fresh(task), cancel=REQUESTED)
        self.assertEqual(cancel.call_count, 1)  # Q7: resends go on until the give-up

    def test_resends_stop_at_the_give_up_after_the_bound(self):
        task = self.make_task(cancel_requested_at=ago(hours=25))
        cancel = self.resend(task)
        cancel.assert_not_called()
        self.assertEqual(node_requests.cancel_view(task)['state'], 'not_confirmed')

    def test_bound_setting_is_read(self):
        task = self.make_task(cancel_requested_at=ago(minutes=6))
        self.assertEqual(node_requests.cancel_view(task)['state'], 'requested')
        with override_settings(WO_TASK_CANCEL_BOUND_MINUTES=5):
            self.assertEqual(node_requests.cancel_view(task)['state'], 'not_confirmed')

    def test_tapis_task_without_a_uuid_is_canceled_at_once(self):
        task = self.make_task(uuid='', status=None, pending_action=pending_actions.CANCEL)
        cancel = self.tick(task)
        cancel.assert_not_called()
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)

    def test_cancel_view_is_none_without_a_pending_cancel(self):
        self.assertIsNone(node_requests.cancel_view(self.make_task()))
        for status in (status_codes.CANCELED, status_codes.COMPLETED, status_codes.FAILED):
            self.assertIsNone(node_requests.cancel_view(self.make_task(status=status, cancel_requested_at=ago(minutes=1))))

    def test_restart_forgets_the_status_of_the_old_job(self):
        task = self.make_task(status=status_codes.FAILED, pending_action=pending_actions.RESTART)
        self.login_token()
        self.tapis(task, 'FAILED')
        with mock.patch.object(ProcessingNode, 'restart_task'):
            task.process()
        self.assertIsNone(tapis_jobs.get_status(task.id))


class CancelGapTests(LifecycleCase):
    def test_g1_a_poll_404_does_not_cancel_or_confirm(self):
        task = self.make_task(cancel_requested_at=ago(minutes=1))
        self.tapis(task, 'RUNNING')
        cache.set(node_requests._cancel_throttle_key(task), 1, 60)
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get',
                        return_value=_response({'error': 'x'}, 404, '{"error":"not_found"}')):
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.RUNNING)
        self.assertIsNotNone(task.cancel_requested_at)
        self.assertTrue(tapis_jobs.get_status(task.id)['stale'])

    def test_g3_a_cancel_with_no_stored_job_id_is_sent_and_stays_requested_until_confirmed(self):
        task = self.cancel_now(cancel=REQUESTED)
        self.assertIsNone(task.tapis_job_id)
        self.assertEqual(node_requests.cancel_view(task)['state'], 'requested')
        self.resend(task)
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)
        # the node later confirms (the job ID arrives, or the node cancels the queued task)
        self.resend(task, cancel=CONFIRMED)
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)

    def test_g3_the_bound_applies_when_the_job_id_never_arrives(self):
        task = self.make_task(cancel_requested_at=ago(minutes=20))
        self.resend(task)
        self.assertIsNone(self.fresh(task).tapis_job_id)
        self.assertEqual(node_requests.cancel_view(self.fresh(task))['state'], 'not_confirmed')

    def test_g5_the_bound_is_read_from_the_database_timestamp(self):
        task = self.make_task(cancel_requested_at=ago(minutes=16))
        cache.clear()  # a worker restart loses every in-memory and cached value
        node_requests._sent_in_process.clear()
        restarted = self.fresh(task)
        self.assertEqual(node_requests.cancel_view(restarted)['state'], 'not_confirmed')
        self.assertEqual(node_requests.cancel_view(restarted)['requested_at'], restarted.cancel_requested_at)

    def test_g6_a_flag_flip_never_cancels_without_a_confirmed_answer(self):
        for flag in (True, False):
            for answer in (REQUESTED, FAILED, NO_TOKEN, {'success': False, 'status': 500}):
                cache.clear()
                with override_settings(WO_TASK_LIFECYCLE_V2=flag):
                    task = self.make_task(cancel_requested_at=ago(minutes=1))
                    self.resend(task, cancel=answer)
                    self.assertEqual(self.fresh(task).status, status_codes.RUNNING, (flag, answer))
                    self.assertIsNotNone(self.fresh(task).cancel_requested_at)

    def test_g12_canceled_never_shows_while_the_cancel_is_only_requested(self):
        for answer in (REQUESTED, FAILED, NO_TOKEN):
            cache.clear()
            task = self.cancel_now(cancel=answer)
            self.assertNotEqual(task.status, status_codes.CANCELED)
            view = node_requests.cancel_view(task)
            self.assertIsNotNone(view)
            self.assertIn(view['state'], ('requested', 'declined', 'failed'))
        task = self.cancel_now(cancel=CONFIRMED)
        self.assertEqual(task.status, status_codes.CANCELED)
        self.assertIsNone(node_requests.cancel_view(task))


class FlagOffTests(NodeRequestTestCase):
    """With the flag off the deployed behaviour is unchanged."""

    def test_flag_defaults_to_off(self):
        self.assertFalse(node_requests.lifecycle_v2())

    def test_cancel_answers_are_read_as_before_and_nothing_is_remembered(self):
        for answer in (REQUESTED, FAILED, NO_TOKEN):
            cache.clear()
            task = self.make_task(pending_action=pending_actions.CANCEL)
            with mock.patch.object(ProcessingNode, 'cancel_task', return_value=answer), \
                    mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info()):
                task.process()
            task = self.fresh(task)
            self.assertEqual(task.status, status_codes.RUNNING)
            self.assertIsNotNone(task.cancel_requested_at)
            self.assertEqual(node_requests._get_outcome(task), {})

    def test_confirmed_cancel_is_canceled_as_before(self):
        task = self.make_task(pending_action=pending_actions.CANCEL)
        with mock.patch.object(ProcessingNode, 'cancel_task', return_value={'success': True}):
            task.process()
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)

    def test_tapis_status_does_not_end_a_cancel(self):
        for state in ('FAILED', 'FINISHED', 'CANCELLED'):
            cache.clear()
            task = self.make_task(cancel_requested_at=ago(minutes=1))
            tapis_jobs.record_status(task.id, {'tapisStatus': state})
            with mock.patch.object(ProcessingNode, 'cancel_task', return_value={'success': False}) as cancel:
                node_requests.resend_cancel_if_due(task)
            self.assertEqual(cancel.call_count, 1, state)
            self.assertEqual(self.fresh(task).status, status_codes.RUNNING, state)

    def test_poll_uses_get_task_info_and_records_nothing(self):
        task = self.make_task()
        with mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info()) as get_info, \
                mock.patch.object(ProcessingNode, 'get_task_info_with_raw') as with_raw, \
                mock.patch.object(ProcessingNode, 'get_task_tapis_job') as tapis_job:
            task.process()
        get_info.assert_called_once()
        with_raw.assert_not_called()
        tapis_job.assert_not_called()
        self.assertIsNone(tapis_jobs.get_status(task.id))

    def test_failed_poll_records_nothing_when_off(self):
        task = self.make_task()
        tapis_jobs.record_status(task.id, {'tapisStatus': 'RUNNING'})
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get', side_effect=requests.exceptions.Timeout('slow')):
            task.process()
        self.assertFalse(tapis_jobs.get_status(task.id)['stale'])


class PollRecordingTests(LifecycleCase):
    def test_status_is_recorded_from_the_raw_info(self):
        task = self.make_task()
        raw = {'tapisStatus': 'QUEUED', 'tapisStatusAt': 1700000000000}
        self.tick(task, raw=raw)
        entry = tapis_jobs.get_status(task.id)
        self.assertEqual((entry['tapis_status'], entry['tapis_state'], entry['stale']), ('QUEUED', 'queued', False))
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)  # the poll result is applied as before

    def test_a_node_without_the_fields_records_nothing(self):
        task = self.make_task()
        self.tick(task, raw={'uuid': 'node-task-1'})
        self.assertIsNone(tapis_jobs.get_status(task.id))

    def test_raw_info_reaches_the_poll_through_the_wrapper(self):
        task = self.make_task()
        body = {'uuid': 'node-task-1', 'name': 'n', 'dateCreated': 1700000000000, 'processingTime': 5,
                'status': {'code': 20}, 'options': [], 'imagesCount': 1, 'progress': 10, 'output': [],
                'tapisStatus': 'RUNNING', 'tapisStatusAt': 1700000000000}
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get', return_value=_response(body)), \
                mock.patch.object(ProcessingNode, 'get_task_tapis_job', return_value=None):
            task.process()
        self.assertEqual(tapis_jobs.get_status(task.id)['tapis_state'], 'running')

    def test_job_id_is_stored_when_the_node_reports_it(self):
        task = self.make_task()
        with mock.patch.object(ProcessingNode, 'get_task_info_with_raw', return_value=(_info(), {})), \
                mock.patch.object(ProcessingNode, 'get_task_tapis_job', return_value={'tapisJobId': 'job-123-abc'}):
            task.process()
        self.assertEqual(self.fresh(task).tapis_job_id, 'job-123-abc')

    def test_job_is_not_looked_up_again_once_its_id_and_details_are_known(self):
        task = self.make_task(tapis_job_id='job-1')
        tapis_jobs.record_job_details(task.id, {'tapisJobId': 'job-1'})
        with mock.patch.object(ProcessingNode, 'get_task_info_with_raw', return_value=(_info(), {})), \
                mock.patch.object(ProcessingNode, 'get_task_tapis_job') as lookup:
            task.process()
        lookup.assert_not_called()

    def test_queue_and_submit_time_from_tapis_are_kept_across_polls(self):
        task = self.make_task()
        raw = {'tapisStatus': 'QUEUED', 'tapisStatusAt': 1700000000000}
        reply = {'tapisJobId': 'job-9', 'queue': 'vm-small', 'submittedAt': 1700000000000}
        with mock.patch.object(ProcessingNode, 'get_task_info_with_raw', return_value=(_info(), raw)), \
                mock.patch.object(ProcessingNode, 'get_task_tapis_job', return_value=reply) as lookup:
            task.process()
            cache.delete('node-job-id-lookup:{}'.format(task.id))
            task = self.fresh(task)
            task.process()
        self.assertEqual(lookup.call_count, 1)  # ID and details known: not asked again
        entry = tapis_jobs.get_status(task.id)
        self.assertEqual(entry['tapis_queue'], 'vm-small')
        self.assertTrue(entry['tapis_submitted_at'].startswith('2023-11-14'))

    def test_restart_forgets_the_job_details(self):
        task = self.make_task()
        tapis_jobs.record_job_details(task.id, {'queue': 'vm-small'})
        tapis_jobs.clear_status(task.id)
        self.assertFalse(tapis_jobs.job_details_known(task.id))

    def test_g4_each_failed_read_keeps_the_last_known_status_and_marks_it_stale(self):
        effects = {'401': {'return_value': _response({'error': 'x'}, 401, 'no')},
                   '403': {'return_value': _response({'error': 'x'}, 403, 'no')},
                   '404': {'return_value': _response({'error': 'x'}, 404, '{"error":"not_found"}')},
                   '500': {'return_value': _response({}, 500, 'boom')},
                   'timeout': {'side_effect': requests.exceptions.Timeout('slow')},
                   'network': {'side_effect': requests.exceptions.ConnectionError('down')},
                   'error body': {'return_value': _response({'error': 'oops'}, 200, '{"error":"oops"}')}}
        for name, effect in effects.items():
            cache.clear()
            task = self.make_task()
            self.tapis(task, 'RUNNING')
            with mock.patch('nodeodm.jwt_node_wrapper.requests.get', **effect):
                task.process()
            entry = tapis_jobs.get_status(task.id)
            self.assertEqual((entry['tapis_status'], entry['stale']), ('RUNNING', True), name)
            if name != 'error body':
                # a 200 with an error body fails the task today (not changed here)
                self.assertEqual(self.fresh(task).status, status_codes.RUNNING, name)
