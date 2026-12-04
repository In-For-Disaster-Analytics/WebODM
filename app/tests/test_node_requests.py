from types import SimpleNamespace
from unittest import mock

import requests
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from pyodx.exceptions import NodeConnectionError
from pyodx.types import TaskStatus

from app import pending_actions
from app.models import Project, Task
from app.models.oauth2 import TapisOAuth2Client, TapisOAuth2Token
from app.services import node_requests
from app.tests.classes import BootTestCase
from app.tests.test_tapis_oauth2_tokens import _make_jwt
from nodeodm import status_codes
from nodeodm.models import ProcessingNode
from nodeodm.node_requests import NodeAuthRefused, service_headers
from webodm import settings as wo_settings

SECRET = 'service-value-1234'


def _response(payload=None, status_code=200, text=None):
    response = mock.Mock()
    response.status_code = status_code
    response.headers = {'content-type': 'application/json', 'Content-Type': 'application/json'}
    response.json.return_value = payload
    response.text = text if text is not None else str(payload)
    response.content = response.text.encode('utf-8')
    return response


def _info(status=TaskStatus.RUNNING):
    return SimpleNamespace(processing_time=1000, status=status, output=[], progress=10, last_error='')


class NodeRequestTestCase(BootTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.user = User.objects.get(username="testuser")
        self.project = Project.objects.create(owner=self.user, name="hpc")
        # a Tapis-backed node: it advertises the tapis-allocation option
        self.node = ProcessingNode.objects.create(hostname="odx-node.test", port=3000,
                                                  available_options=[{"name": "tapis-allocation"}],
                                                  last_refreshed=timezone.now())
        self.plain_node = ProcessingNode.objects.create(hostname="plain-node.test", port=3001,
                                                        available_options=[{"name": "dsm"}],
                                                        last_refreshed=timezone.now())
        self.oauth_client = TapisOAuth2Client.objects.create(
            client_id="c", client_secret="s", tenant_id="t", base_url="https://tacc.tapis.io",
            callback_url="https://webodm.example.com/api/oauth2/tapis/callback", name="c", description="c")

    def login_token(self):
        TapisOAuth2Token.objects.create(user=self.user, client=self.oauth_client, access_token=_make_jwt(),
                                        expires_at=timezone.now() + timezone.timedelta(hours=1))

    def make_task(self, node=None, **kwargs):
        defaults = dict(project=self.project, processing_node=node or self.node, auto_processing_node=False,
                        partial=False, uuid="node-task-1", status=status_codes.RUNNING)
        defaults.update(kwargs)
        return Task.objects.create(**defaults)

    def fresh(self, task):
        return Task.objects.get(pk=task.pk)


class PollHoldTests(NodeRequestTestCase):
    def poll(self, get_effect):
        task = self.make_task()
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get', **get_effect):
            task.process()
        return self.fresh(task)

    def test_declined_poll_keeps_the_status_and_leaves_a_notice(self):
        for code in (401, 403, 404):
            cache.clear()
            task = self.poll({'return_value': _response({'error': 'x'}, code, '{"error":"not_found"}')})
            self.assertEqual(task.status, status_codes.RUNNING, code)
            self.assertIsNone(task.last_error, code)
            self.assertEqual(node_requests.get_notice(task), node_requests.NOTICE_REQUEST_DECLINED, code)

    def test_server_errors_and_connection_errors_keep_the_status(self):
        for effect in ({'return_value': _response({}, 500, 'boom')},
                       {'return_value': _response({}, 503, 'boom')},
                       {'side_effect': requests.exceptions.ConnectionError('down')},
                       {'side_effect': requests.exceptions.Timeout('slow')}):
            task = self.poll(effect)
            self.assertEqual(task.status, status_codes.RUNNING, effect)
            self.assertIsNone(task.last_error, effect)

    def test_notice_clears_after_a_successful_poll(self):
        task = self.make_task()
        node_requests.set_notice(task, node_requests.NOTICE_REQUEST_DECLINED)
        with mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info()):
            task.process()
        self.assertEqual(node_requests.get_notice(task), '')

    def test_declined_download_keeps_the_task_running(self):
        task = self.make_task()
        with mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info(TaskStatus.COMPLETED)), \
                mock.patch.object(ProcessingNode, 'download_task_assets', side_effect=NodeAuthRefused(403)):
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.RUNNING)
        self.assertEqual(node_requests.get_notice(task), node_requests.NOTICE_REQUEST_DECLINED)

    def test_unreachable_download_keeps_the_task_running(self):
        task = self.make_task()
        with mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info(TaskStatus.COMPLETED)), \
                mock.patch.object(ProcessingNode, 'download_task_assets', side_effect=NodeConnectionError('down')):
            task.process()
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)


class NeedsLoginTests(NodeRequestTestCase):
    def submit_task(self, **kwargs):
        return self.make_task(uuid='', status=None, **kwargs)

    def process(self, task, **patches):
        with mock.patch.object(Task, 'scan_images', return_value=[]), \
                mock.patch.object(ProcessingNode, 'process_new_task', **patches) as submit:
            task.process()
        return submit

    def test_submit_without_a_session_sets_the_flag_and_keeps_the_status(self):
        task = self.submit_task()
        submit = self.process(task, return_value='new-uuid')
        submit.assert_not_called()
        task = self.fresh(task)
        self.assertTrue(task.needs_tapis_login)
        self.assertIsNone(task.status)
        self.assertEqual(task.uuid, '')
        self.assertIsNone(task.last_error)

    def test_submit_goes_ahead_once_the_user_has_signed_in(self):
        task = self.submit_task()
        self.process(task, return_value='new-uuid')
        self.login_token()
        task = self.fresh(task)
        submit = self.process(task, return_value='new-uuid')
        submit.assert_called_once()
        task = self.fresh(task)
        self.assertEqual(task.uuid, 'new-uuid')
        self.assertFalse(task.needs_tapis_login)

    def test_submit_answered_with_an_expired_session_sets_the_flag(self):
        self.login_token()
        task = self.submit_task()
        self.process(task, side_effect=Exception('Your session has expired'))
        task = self.fresh(task)
        self.assertTrue(task.needs_tapis_login)
        self.assertIsNone(task.last_error)
        self.assertIsNone(task.status)

    def test_submit_on_another_node_is_not_held(self):
        task = self.submit_task(node=self.plain_node)
        submit = self.process(task, return_value='new-uuid')
        submit.assert_called_once()
        self.assertFalse(self.fresh(task).needs_tapis_login)

    def test_flag_is_not_rewritten_at_every_tick(self):
        task = self.submit_task()
        self.process(task, return_value='new-uuid')
        task = self.fresh(task)
        with mock.patch.object(node_requests, 'save_fields') as save:
            self.process(task, return_value='new-uuid')
        save.assert_not_called()

    def test_restart_without_a_session_keeps_the_status(self):
        task = self.make_task(status=status_codes.FAILED, pending_action=pending_actions.RESTART)
        with mock.patch.object(ProcessingNode, 'restart_task') as restart:
            task.process()
        restart.assert_not_called()
        task = self.fresh(task)
        self.assertTrue(task.needs_tapis_login)
        self.assertEqual(task.status, status_codes.FAILED)
        self.assertEqual(task.uuid, 'node-task-1')
        self.assertIsNone(task.pending_action)

    def test_restart_declined_keeps_the_status_and_the_node_task(self):
        self.login_token()
        task = self.make_task(status=status_codes.FAILED, pending_action=pending_actions.RESTART)
        with mock.patch.object(ProcessingNode, 'restart_task', side_effect=NodeAuthRefused(403)):
            task.process()
        task = self.fresh(task)
        self.assertTrue(task.needs_tapis_login)
        self.assertEqual(task.status, status_codes.FAILED)
        self.assertEqual(task.uuid, 'node-task-1')
        self.assertIsNone(task.pending_action)

    def test_restart_with_an_expired_session_answer_keeps_the_status(self):
        self.login_token()
        task = self.make_task(status=status_codes.FAILED, pending_action=pending_actions.RESTART)
        with mock.patch.object(ProcessingNode, 'restart_task', side_effect=Exception('session has expired')):
            task.process()
        task = self.fresh(task)
        self.assertTrue(task.needs_tapis_login)
        self.assertIsNone(task.last_error)
        self.assertEqual(task.status, status_codes.FAILED)

    def test_restart_with_an_unreachable_node_is_tried_again_and_does_not_start_a_new_run(self):
        self.login_token()
        task = self.make_task(status=status_codes.FAILED, pending_action=pending_actions.RESTART)
        with mock.patch.object(ProcessingNode, 'restart_task', side_effect=NodeConnectionError('down')):
            task.process()
        task = self.fresh(task)
        self.assertEqual(task.pending_action, pending_actions.RESTART)
        self.assertEqual(task.uuid, 'node-task-1')
        self.assertEqual(task.status, status_codes.FAILED)

    def test_restart_with_a_session_clears_the_flag(self):
        self.login_token()
        task = self.make_task(status=status_codes.FAILED, pending_action=pending_actions.RESTART, needs_tapis_login=True,
                              cancel_requested_at=timezone.now())
        with mock.patch.object(ProcessingNode, 'restart_task', return_value={'success': True}):
            task.process()
        task = self.fresh(task)
        self.assertFalse(task.needs_tapis_login)
        self.assertIsNone(task.cancel_requested_at)
        self.assertIsNone(task.pending_action)

    def test_cancel_of_a_task_waiting_for_a_login_clears_the_flag(self):
        task = self.make_task(uuid='', status=None, needs_tapis_login=True, pending_action=pending_actions.CANCEL)
        task.process()
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.CANCELED)
        self.assertFalse(task.needs_tapis_login)

    def test_resume_without_a_session_keeps_the_status(self):
        task = self.make_task(uuid='', status=status_codes.FAILED, pending_action=pending_actions.RESUME,
                              parent_task_uuid='parent-node-task')
        with mock.patch.object(ProcessingNode, 'resume_task') as resume:
            task.process()
        resume.assert_not_called()
        task = self.fresh(task)
        self.assertTrue(task.needs_tapis_login)
        self.assertEqual(task.status, status_codes.FAILED)
        self.assertIsNone(task.pending_action)
        self.assertIsNone(task.last_error)

    def test_resume_declined_keeps_the_status(self):
        self.login_token()
        task = self.make_task(uuid='', status=status_codes.FAILED, pending_action=pending_actions.RESUME,
                              parent_task_uuid='parent-node-task')
        with mock.patch.object(ProcessingNode, 'resume_task', side_effect=NodeAuthRefused(401)):
            task.process()
        task = self.fresh(task)
        self.assertTrue(task.needs_tapis_login)
        self.assertEqual(task.status, status_codes.FAILED)
        self.assertIsNone(task.last_error)


class CancelTests(NodeRequestTestCase):
    def cancel(self, task, **patch):
        with mock.patch.object(ProcessingNode, 'cancel_task', **patch) as cancel, \
                mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info()):
            task.process()
        return cancel

    def test_confirmed_cancel_sets_canceled(self):
        task = self.make_task(pending_action=pending_actions.CANCEL)
        self.cancel(task, return_value={'success': True})
        task = self.fresh(task)
        self.assertEqual(task.status, status_codes.CANCELED)
        self.assertIsNone(task.pending_action)
        self.assertIsNone(task.cancel_requested_at)

    def test_refused_cancel_is_only_requested(self):
        for effect in ({'return_value': {'success': False, 'status': 403}},
                       {'return_value': {'success': False, 'status': 500}},
                       {'return_value': {'success': False, 'status': None}},
                       {'side_effect': NodeAuthRefused(401)},
                       {'side_effect': NodeConnectionError('down')}):
            cache.clear()
            task = self.make_task(pending_action=pending_actions.CANCEL)
            self.cancel(task, **effect)
            task = self.fresh(task)
            self.assertEqual(task.status, status_codes.RUNNING, effect)
            self.assertIsNotNone(task.cancel_requested_at, effect)
            self.assertIsNone(task.pending_action, effect)  # not carried across ticks

    def test_no_node_task_is_canceled_at_once(self):
        task = self.make_task(uuid='', status=None, pending_action=pending_actions.CANCEL)
        cancel = self.cancel(task, return_value={'success': False})
        cancel.assert_not_called()
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)

    def test_no_node_is_canceled_at_once(self):
        task = self.make_task(pending_action=pending_actions.CANCEL, processing_node=None)
        Task.objects.filter(pk=task.pk).update(processing_node=None)
        task = self.fresh(task)
        task.process()
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)

    def test_other_nodes_keep_the_old_behaviour(self):
        task = self.make_task(node=self.plain_node, pending_action=pending_actions.CANCEL)
        self.cancel(task, return_value={'success': False})
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)

    def test_cancel_is_sent_again_at_most_once_per_throttle_period(self):
        task = self.make_task(pending_action=pending_actions.CANCEL)
        first = self.cancel(task, return_value={'success': False})
        self.assertEqual(first.call_count, 1)

        task = self.fresh(task)
        again = self.cancel(task, return_value={'success': False})
        again.assert_not_called()  # inside the 60 s period

        cache.delete(node_requests._cancel_throttle_key(task))  # the period has passed
        task = self.fresh(task)
        again = self.cancel(task, return_value={'success': False})
        self.assertEqual(again.call_count, 1)
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)

        cache.delete(node_requests._cancel_throttle_key(task))
        task = self.fresh(task)
        again = self.cancel(task, return_value={'success': True})
        self.assertEqual(again.call_count, 1)
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)

    def test_throttle_period_is_sixty_seconds(self):
        self.assertEqual(node_requests.CANCEL_RESEND_SECONDS, 60)

    def test_no_resend_once_canceled_or_ended(self):
        for status in (status_codes.CANCELED, status_codes.FAILED, status_codes.COMPLETED):
            cache.clear()
            task = self.make_task(status=status, cancel_requested_at=timezone.now())
            with mock.patch.object(ProcessingNode, 'cancel_task') as cancel:
                node_requests.resend_cancel_if_due(task)
            cancel.assert_not_called()

    def test_a_pending_cancel_is_not_resent_by_the_resend_step(self):
        task = self.make_task(cancel_requested_at=timezone.now(), pending_action=pending_actions.CANCEL)
        with mock.patch.object(ProcessingNode, 'cancel_task') as cancel:
            node_requests.resend_cancel_if_due(task)
        cancel.assert_not_called()

    def test_cancel_goes_out_through_the_wrapper_with_no_info_request(self):
        self.login_token()
        task = self.make_task(pending_action=pending_actions.CANCEL)
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get') as get, \
                mock.patch('nodeodm.jwt_node_wrapper.requests.post', return_value=_response({'success': True})) as post, \
                mock.patch.object(ProcessingNode, 'get_task_info', return_value=_info()):
            task.process()
        get.assert_not_called()
        self.assertEqual(post.call_count, 1)
        self.assertEqual(self.fresh(task).status, status_codes.CANCELED)


class CancelConfirmedTests(NodeRequestTestCase):
    def test_only_success_true_confirms(self):
        for body, expected in (({'success': False, 'cancel': 'requested'}, False),
                               ({'success': True, 'cancel': 'confirmed'}, True),
                               ({'success': False, 'cancel': 'failed', 'reason': 'x'}, False),
                               ({'success': False, 'error': 'cancel_not_confirmed'}, False),
                               ({'cancel': 'confirmed'}, False),
                               ({'success': 'true'}, False),
                               (None, False)):
            self.assertIs(node_requests.cancel_confirmed(body), expected, body)


class RemoveTests(NodeRequestTestCase):
    def remove(self, **post_effect):
        task = self.make_task(pending_action=pending_actions.REMOVE)
        with mock.patch('nodeodm.jwt_node_wrapper.requests.post', **post_effect):
            task.process()
        return task

    def test_confirmed_or_unknown_task_removes_the_record(self):
        for effect in ({'return_value': _response({'success': True})},
                       {'return_value': _response({}, 404, 'no task table entry')}):
            task = self.remove(**effect)
            self.assertFalse(Task.objects.filter(pk=task.pk).exists(), effect)

    def test_declined_remove_keeps_the_record(self):
        for code in (401, 403, 404):
            cache.clear()
            task = self.remove(return_value=_response({}, code, 'nope'))
            kept = self.fresh(task)
            self.assertIsNone(kept.pending_action, code)
            self.assertEqual(node_requests.get_notice(kept), node_requests.NOTICE_REMOVE_NOT_CONFIRMED, code)

    def test_unreachable_node_keeps_the_record_and_tries_again(self):
        for effect in ({'return_value': _response({}, 500, 'boom')},
                       {'side_effect': requests.exceptions.ConnectionError('down')}):
            task = self.remove(**effect)
            self.assertEqual(self.fresh(task).pending_action, pending_actions.REMOVE, effect)

    def test_refused_by_the_wrapper_keeps_the_record(self):
        task = self.make_task(pending_action=pending_actions.REMOVE)
        with mock.patch.object(ProcessingNode, 'remove_task', side_effect=NodeAuthRefused(403)):
            task.process()
        self.assertTrue(Task.objects.filter(pk=task.pk).exists())

    def test_task_without_a_node_task_is_removed(self):
        task = self.make_task(uuid='', status=None, pending_action=pending_actions.REMOVE)
        task.process()
        self.assertFalse(Task.objects.filter(pk=task.pk).exists())

    def test_other_nodes_keep_the_old_behaviour(self):
        task = self.make_task(node=self.plain_node, pending_action=pending_actions.REMOVE)
        with mock.patch.object(ProcessingNode, 'remove_task', side_effect=Exception("boom")) as remove:
            try:
                task.process()
            except Exception:
                pass
        remove.assert_called_once()


class ServiceHeaderTests(NodeRequestTestCase):
    def setUp(self):
        super().setUp()
        # the node CLUSTERODM_URL names: https, port 443
        self.primary = ProcessingNode.objects.create(hostname="cluster.test", port=443, available_options=[],
                                                     last_refreshed=timezone.now())
        patcher = mock.patch.object(wo_settings, 'CLUSTERODM_URL', 'https://cluster.test')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_setting_reads_the_environment(self):
        self.assertTrue(hasattr(wo_settings, 'CLUSTERODX_SERVICE_SECRET'))

    def test_header_when_set_and_none_when_empty(self):
        with override_settings(CLUSTERODX_SERVICE_SECRET=SECRET):
            self.assertEqual(service_headers(primary=True, scheme='https'), {'X-ODX-Service': SECRET})
        with override_settings(CLUSTERODX_SERVICE_SECRET=''):
            self.assertEqual(service_headers(primary=True, scheme='https'), {})

    def test_tapis_job_lookup_sends_the_header_to_the_configured_node_without_redirects(self):
        with override_settings(CLUSTERODX_SERVICE_SECRET=SECRET), \
                mock.patch('pyodx.api.requests.get', return_value=_response({'tapisJobId': 'j1'})) as get:
            self.assertEqual(self.primary.get_task_tapis_job('node-task-1')['tapisJobId'], 'j1')
        self.assertEqual(get.call_args.kwargs['headers'], {'X-ODX-Service': SECRET})
        self.assertIs(get.call_args.kwargs['allow_redirects'], False)
        self.assertNotIn(SECRET, get.call_args.args[0])

    def test_no_header_for_a_node_that_only_advertises_tapis_allocation(self):
        with override_settings(CLUSTERODX_SERVICE_SECRET=SECRET), \
                mock.patch('pyodx.api.requests.get', return_value=_response({'tapisJobId': 'j1'})) as get:
            self.node.get_task_tapis_job('node-task-1')
        self.assertEqual(get.call_args.kwargs['headers'], {})
        self.assertNotIn('allow_redirects', get.call_args.kwargs)

    def test_no_header_over_http_even_for_the_configured_node(self):
        http_node = ProcessingNode.objects.create(hostname="cluster.test", port=3000, available_options=[],
                                                  last_refreshed=timezone.now())
        with override_settings(CLUSTERODX_SERVICE_SECRET=SECRET), \
                mock.patch.object(wo_settings, 'CLUSTERODM_URL', 'http://cluster.test:3000'), \
                mock.patch('pyodx.api.requests.get', return_value=_response({'tapisJobId': 'j1'})) as get:
            http_node.get_task_tapis_job('node-task-1')
        self.assertEqual(get.call_args.kwargs['headers'], {})

    def test_resume_check_does_not_send_the_header(self):
        with override_settings(CLUSTERODX_SERVICE_SECRET=SECRET), \
                mock.patch('nodeodm.models.requests.get', return_value=_response({'resumable': True})) as get:
            self.primary.get_task_resume_info('node-task-1', 'user.jwt.token')
        self.assertNotIn('headers', get.call_args.kwargs)
        self.assertNotIn(SECRET, get.call_args.args[0])
        self.assertNotIn(SECRET, str(get.call_args.kwargs.get('params')))

    def test_poll_goes_out_with_the_header_even_without_a_user_session(self):
        task = self.make_task(node=self.primary)
        with override_settings(CLUSTERODX_SERVICE_SECRET=SECRET), \
                mock.patch('nodeodm.jwt_node_wrapper.requests.get', return_value=_response({}, 403, 'no')) as get:
            task.process()
        self.assertTrue(get.called)
        for call in get.call_args_list:
            self.assertEqual(call.kwargs['headers'], {'X-ODX-Service': SECRET})
            self.assertIs(call.kwargs['allow_redirects'], False)
            self.assertNotIn(SECRET, call.args[0])

    def test_poll_of_a_node_that_only_advertises_tapis_allocation_has_no_header(self):
        task = self.make_task()
        with override_settings(CLUSTERODX_SERVICE_SECRET=SECRET), \
                mock.patch('nodeodm.jwt_node_wrapper.requests.get', return_value=_response({}, 403, 'no')) as get:
            task.process()
        self.assertTrue(get.called)
        for call in get.call_args_list:
            self.assertEqual(call.kwargs['headers'], {})

    def test_value_not_in_the_log_lines_of_a_failed_poll(self):
        task = self.make_task(node=self.primary)
        with override_settings(CLUSTERODX_SERVICE_SECRET=SECRET), \
                mock.patch('nodeodm.jwt_node_wrapper.requests.get', return_value=_response({}, 403, 'no')), \
                self.assertLogs('app.logger', level='DEBUG') as logs:
            task.process()
        self.assertNotIn(SECRET, '\n'.join(logs.output))

    def test_primary_node_is_tapis_backed_by_url(self):
        from nodeodm.node_requests import is_tapis_backed_node
        self.assertTrue(is_tapis_backed_node(self.primary))
        with mock.patch.object(wo_settings, 'CLUSTERODM_URL', ''):
            self.assertFalse(is_tapis_backed_node(self.primary))


class BackoffTests(NodeRequestTestCase):
    def test_declined_poll_is_not_repeated_or_logged_for_two_minutes(self):
        task = self.make_task()
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get', return_value=_response({}, 403, 'no')) as get, \
                self.assertLogs('app.logger', level='ERROR') as logs:
            task.process()
            first_calls = get.call_count
            task.process()
            task.process()
        self.assertEqual(get.call_count, first_calls)  # not polled again
        declined = [line for line in logs.output if 'declined a request' in line]
        self.assertEqual(len(declined), 1)
        self.assertEqual(self.fresh(task).status, status_codes.RUNNING)
        self.assertEqual(node_requests.get_notice(task), node_requests.NOTICE_REQUEST_DECLINED)

    def test_polling_resumes_after_the_backoff(self):
        task = self.make_task()
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get', return_value=_response({}, 403, 'no')) as get:
            task.process()
            cache.delete(node_requests._declined_key(task))
            before = get.call_count
            task.process()
        self.assertGreater(get.call_count, before)

    def test_retryable_answers_are_not_declined(self):
        for code in (408, 425, 429):
            cache.clear()
            task = self.make_task()
            with mock.patch('nodeodm.jwt_node_wrapper.requests.get', return_value=_response({}, code, 'slow')):
                task.process()
            task = self.fresh(task)
            self.assertEqual(task.status, status_codes.RUNNING, code)
            self.assertIsNone(task.last_error, code)
            self.assertEqual(node_requests.get_notice(task), '', code)

    def test_missing_token_line_for_a_held_task_is_logged_once_an_hour(self):
        task = self.make_task(uuid='', status=None, needs_tapis_login=True)
        with mock.patch.object(Task, 'scan_images', return_value=[]), \
                self.assertLogs('app.logger', level='INFO') as logs:
            for _ in range(4):
                task.process()
        lines = [line for line in logs.output if 'No Tapis OAuth2 token' in line]
        self.assertEqual(len(lines), 1)

    def test_cancel_resends_stop_after_a_day_and_log_once(self):
        task = self.make_task(cancel_requested_at=timezone.now() - timezone.timedelta(hours=25))
        with mock.patch.object(ProcessingNode, 'cancel_task') as cancel, \
                self.assertLogs('app.logger', level='WARNING') as logs:
            for _ in range(3):
                node_requests.resend_cancel_if_due(task)
        cancel.assert_not_called()
        self.assertEqual(len([line for line in logs.output if 'Giving up' in line]), 1)
        self.assertIsNotNone(self.fresh(task).cancel_requested_at)  # the editor notice stays

    def test_cancel_resends_continue_inside_the_day(self):
        task = self.make_task(cancel_requested_at=timezone.now() - timezone.timedelta(hours=23))
        with mock.patch.object(ProcessingNode, 'cancel_task', return_value={'success': False}) as cancel:
            node_requests.resend_cancel_if_due(task)
        self.assertEqual(cancel.call_count, 1)

    def test_remove_retries_are_throttled_and_stop_after_a_day(self):
        task = self.make_task(pending_action=pending_actions.REMOVE)
        down = {'return_value': {'success': False, 'status': None}}
        with mock.patch.object(ProcessingNode, 'remove_task', **down) as remove:
            self.assertFalse(node_requests.remove_on_node(task))
            self.assertFalse(node_requests.remove_on_node(task))  # inside the throttle period
            self.assertEqual(remove.call_count, 1)
            self.assertEqual(self.fresh(task).pending_action, pending_actions.REMOVE)

            cache.set(node_requests._remove_first_failure_key(task), __import__('time').time() - 25 * 3600, 3600)
            cache.delete('node-remove-sent:{}'.format(task.id))
            with self.assertLogs('app.logger', level='WARNING') as logs:
                self.assertFalse(node_requests.remove_on_node(task))
        kept = self.fresh(task)
        self.assertIsNone(kept.pending_action)  # gave up; the record stays
        self.assertEqual(node_requests.get_notice(kept), node_requests.NOTICE_REMOVE_NOT_CONFIRMED)
        self.assertEqual(len([line for line in logs.output if 'Giving up' in line]), 1)

    def test_remove_answered_with_a_retry_code_keeps_the_pending_action(self):
        for code in (408, 425, 429, 302):
            cache.clear()
            task = self.make_task(pending_action=pending_actions.REMOVE)
            with mock.patch.object(ProcessingNode, 'remove_task', return_value={'success': False, 'status': code}):
                node_requests.remove_on_node(task)
            self.assertEqual(self.fresh(task).pending_action, pending_actions.REMOVE, code)


class MigrationTests(NodeRequestTestCase):
    def test_needs_tapis_login_keeps_its_database_default(self):
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute("SELECT column_default FROM information_schema.columns "
                           "WHERE table_name = 'app_task' AND column_name = 'needs_tapis_login'")
            self.assertEqual(cursor.fetchone()[0], 'false')

    def test_a_row_written_without_the_column_can_be_inserted(self):
        from django.db import connection
        import uuid as uuid_module
        task = self.make_task()
        columns = [f.column for f in Task._meta.concrete_fields if f.column != 'needs_tapis_login']
        selected = ['%s::uuid' if c == 'id' else c for c in columns]
        new_id = uuid_module.uuid4()
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO app_task ({}) SELECT {} FROM app_task WHERE id = %s".format(
                ', '.join(columns), ', '.join(selected)), [str(new_id), task.pk])
            cursor.execute("SELECT needs_tapis_login FROM app_task WHERE id = %s", [new_id])
            self.assertFalse(cursor.fetchone()[0])
