import unittest
from unittest import mock

import requests
from pyodx.exceptions import NodeConnectionError, NodeServerError

from .jwt_node_wrapper import JWTNodeWrapper
from .node_requests import (NodeAuthRefused, CreateFailure, classify_create_failure, CREATE_RETRYABLE,
                            CREATE_CONNECTION, CREATE_REJECTED, CREATE_UNKNOWN, request_never_sent)

def _never_connected():
    """The ``requests`` error for a refused connection, wrapped as urllib3 1.25 wraps it."""
    from urllib3.exceptions import MaxRetryError, NewConnectionError
    reason = NewConnectionError(None, 'Failed to establish a new connection: [Errno 111] Connection refused')
    return requests.exceptions.ConnectionError(MaxRetryError(None, '/task/new', reason))


def _dropped():
    """The ``requests`` error for a connection the server closed before it answered."""
    from http.client import RemoteDisconnected
    from urllib3.exceptions import ProtocolError
    return requests.exceptions.ConnectionError(
        ProtocolError('Connection aborted.', RemoteDisconnected('Remote end closed connection without response')))


UUID = '2e322b13-5382-457c-a82d-9e36b145d201'
SECRET = 'service-value-1234'
INFO = {'uuid': UUID, 'name': 'task', 'dateCreated': 1700000000000, 'processingTime': 5, 'imagesCount': 3,
        'status': {'code': 20}, 'options': [], 'output': []}


def _response(payload=None, status_code=200, text=None):
    response = mock.Mock()
    response.status_code = status_code
    response.headers = {'content-type': 'application/json'}
    response.json.return_value = payload
    response.text = text if text is not None else str(payload)
    response.content = response.text.encode('utf-8')
    response.__enter__ = lambda self: self
    response.__exit__ = lambda *args: False
    response.iter_content.return_value = [b'zipdata']
    response.headers = {'content-type': 'application/json', 'content-length': '7'}
    return response


def _wrapper(tapis_backed=True, jwt='header.payload.signature', node_token='', primary=True, port=443):
    return JWTNodeWrapper('cluster.example', port, node_token, 30, jwt, tapis_backed=tapis_backed, primary_node=primary)


def _with_secret(value=SECRET):
    return mock.patch('nodeodm.node_requests.service_secret', return_value=value)


class ServiceHeaderTests(unittest.TestCase):
    """The service header goes on server-side calls to a Tapis-backed node, in a header only."""

    def _all_calls(self, w, get, post):
        get.return_value = _response(INFO)
        post.return_value = _response({'success': True})
        task = w.get_task(UUID)               # info
        task.info()                           # info with output
        task.output(0)                        # output
        task.restart({})                      # restart
        task.remove()                         # remove
        w.cancel_task(UUID)                   # cancel
        w._fetch_task_output(UUID)            # output
        task.download_zip('/tmp/node-requests-test-dl')   # download

    @mock.patch('nodeodm.jwt_node_wrapper.requests.post')
    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_header_sent_on_every_server_side_call_when_set(self, get, post):
        with _with_secret(), mock.patch('nodeodm.jwt_node_wrapper.os.replace'), \
                mock.patch('builtins.open', mock.mock_open()), mock.patch('nodeodm.jwt_node_wrapper.os.makedirs'):
            self._all_calls(_wrapper(), get, post)
        calls = get.call_args_list + post.call_args_list
        self.assertGreaterEqual(len(calls), 8)
        for call in calls:
            self.assertEqual(call.kwargs['headers'], {'X-ODX-Service': SECRET}, call)
            self.assertIs(call.kwargs['allow_redirects'], False, call)  # a request with the header never follows a redirect

    @mock.patch('nodeodm.jwt_node_wrapper.requests.post')
    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_header_absent_when_setting_is_empty(self, get, post):
        with _with_secret(''), mock.patch('nodeodm.jwt_node_wrapper.os.replace'), \
                mock.patch('builtins.open', mock.mock_open()), mock.patch('nodeodm.jwt_node_wrapper.os.makedirs'):
            self._all_calls(_wrapper(), get, post)
        for call in get.call_args_list + post.call_args_list:
            self.assertEqual(call.kwargs['headers'], {}, call)

    @mock.patch('nodeodm.jwt_node_wrapper.requests.post')
    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_header_not_sent_to_a_node_that_is_not_the_configured_one(self, get, post):
        get.return_value = _response(INFO)
        post.return_value = _response({'success': True})
        with _with_secret():
            # a node that advertises tapis-allocation, but is not the one CLUSTERODM_URL names
            w = _wrapper(tapis_backed=True, primary=False)
            w.get_task(UUID).remove()
            w.cancel_task(UUID)
            w2 = _wrapper(tapis_backed=False, primary=False)
            w2.get_task(UUID).remove()
            w2.cancel_task(UUID)
        self.assertGreaterEqual(len(get.call_args_list + post.call_args_list), 4)
        for call in get.call_args_list + post.call_args_list:
            self.assertEqual(call.kwargs['headers'], {})
            self.assertNotIn('allow_redirects', call.kwargs)

    @mock.patch('nodeodm.jwt_node_wrapper.requests.post')
    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_header_not_sent_over_http(self, get, post):
        get.return_value = _response(INFO)
        post.return_value = _response({'success': True})
        with _with_secret():
            w = _wrapper(port=3000)  # primary, but http
            self.assertTrue(w.base_url.startswith('http://'))
            w.get_task(UUID).remove()
            w.cancel_task(UUID)
        for call in get.call_args_list + post.call_args_list:
            self.assertEqual(call.kwargs['headers'], {})

    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_a_redirect_answer_is_not_followed_and_is_retried_later(self, get):
        get.return_value = _response({}, status_code=302, text='moved')
        with _with_secret():
            with self.assertRaises(NodeConnectionError):
                _wrapper().get_task(UUID)
        self.assertEqual(get.call_count, 1)
        self.assertIs(get.call_args.kwargs['allow_redirects'], False)

    @mock.patch('nodeodm.jwt_node_wrapper.requests.post')
    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_value_never_in_urls_or_bodies(self, get, post):
        with _with_secret(), mock.patch('nodeodm.jwt_node_wrapper.os.replace'), \
                mock.patch('builtins.open', mock.mock_open()), mock.patch('nodeodm.jwt_node_wrapper.os.makedirs'):
            self._all_calls(_wrapper(), get, post)
        for call in get.call_args_list + post.call_args_list:
            self.assertNotIn(SECRET, call.args[0])
            self.assertNotIn(SECRET, str(call.kwargs.get('json')))
            self.assertNotIn(SECRET, str(call.kwargs.get('params')))
            self.assertNotIn(SECRET, str(call.kwargs.get('data')))

    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_value_never_in_logs(self, get):
        get.return_value = _response(INFO)
        with _with_secret(), self.assertLogs('app.logger', level='DEBUG') as logs:
            _wrapper().get_task(UUID).info()
        self.assertNotIn(SECRET, '\n'.join(logs.output))

    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_value_not_in_connection_error_text(self, get):
        get.side_effect = requests.exceptions.ConnectionError('boom')
        with _with_secret():
            with self.assertRaises(NodeConnectionError) as raised:
                _wrapper().get_task(UUID)
        self.assertNotIn(SECRET, str(raised.exception))


class ServiceHeadersFunctionTests(unittest.TestCase):
    def test_arguments_are_required(self):
        from .node_requests import service_headers
        with self.assertRaises(TypeError):
            service_headers()
        with self.assertRaises(TypeError):
            service_headers(primary=True)

    def test_only_primary_over_https(self):
        from .node_requests import service_headers
        with _with_secret():
            self.assertEqual(service_headers(primary=True, scheme='https'), {'X-ODX-Service': SECRET})
            self.assertEqual(service_headers(primary=True, scheme='http'), {})
            self.assertEqual(service_headers(primary=False, scheme='https'), {})


class PollTests(unittest.TestCase):
    """Poll: a refusal or an outage is reported as such, never as a failure."""

    def _poll(self, get_result):
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get') as get:
            if isinstance(get_result, Exception):
                get.side_effect = get_result
            else:
                get.return_value = get_result
            return _wrapper().get_task(UUID)

    def test_401_403_and_other_404_are_refusals(self):
        for code in (401, 403):
            with self.assertRaises(NodeAuthRefused) as raised:
                self._poll(_response({'error': 'x'}, status_code=code))
            self.assertEqual(raised.exception.status_code, code)
        with self.assertRaises(NodeAuthRefused):
            self._poll(_response({'error': 'not_found'}, status_code=404, text='{"error":"not_found"}'))

    def test_5xx_and_connection_errors_are_outages(self):
        for code in (408, 425, 429, 500, 502, 503):
            with self.assertRaises(NodeConnectionError):
                self._poll(_response({'error': 'x'}, status_code=code))
        with self.assertRaises(NodeConnectionError):
            self._poll(requests.exceptions.ConnectionError('down'))
        with self.assertRaises(NodeConnectionError):
            self._poll(requests.exceptions.Timeout('slow'))

    def test_no_fallback_request_without_the_header(self):
        w = _wrapper()
        w._node = mock.Mock()
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get', return_value=_response({}, status_code=403)):
            with self.assertRaises(NodeAuthRefused):
                w.get_task(UUID)
        w._node.get_task.assert_not_called()

    def test_unknown_task_answer_stays_a_server_error(self):
        with self.assertRaises(NodeServerError):
            self._poll(_response({}, status_code=404, text='no task table entry'))

    def test_a_node_that_is_not_tapis_backed_keeps_the_old_fallback(self):
        w = _wrapper(tapis_backed=False)
        w._node = mock.Mock()
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get', return_value=_response({}, status_code=403)):
            w.get_task(UUID)
        w._node.get_task.assert_called_once_with(UUID)


class OutputAndDownloadTests(unittest.TestCase):
    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_output_refusal_and_outage_are_raised_not_returned_as_text(self, get):
        get.return_value = _response(INFO)
        task = _wrapper().get_task(UUID)
        for code, error in ((401, NodeAuthRefused), (403, NodeAuthRefused), (500, NodeConnectionError)):
            get.return_value = _response({}, status_code=code, text='nope')
            with self.assertRaises(error):
                task.output(0)
        get.return_value = _response({}, status_code=403, text='nope')
        with self.assertRaises(NodeAuthRefused):
            _wrapper()._fetch_task_output(UUID)
        get.side_effect = requests.exceptions.ConnectionError('down')
        with self.assertRaises(NodeConnectionError):
            task.output(0)

    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_output_unknown_task_is_still_text(self, get):
        get.return_value = _response(INFO)
        task = _wrapper().get_task(UUID)
        get.return_value = _response({}, status_code=404, text='no task table entry')
        self.assertIn('Task not found', task.output(0))

    def test_download_never_tries_without_a_token_after_real_tokens(self):
        self.assertEqual(_wrapper(jwt='jwt-1', node_token='node-1')._download_tokens(), ['jwt-1', 'node-1'])
        self.assertEqual(_wrapper(jwt='jwt-1')._download_tokens(), ['jwt-1'])
        # kept for nodes that are not Tapis-backed
        self.assertEqual(_wrapper(tapis_backed=False, jwt='jwt-1')._download_tokens(), ['jwt-1', None])

    def test_download_with_no_token_at_all_still_goes_out_once_with_the_header(self):
        self.assertEqual(_wrapper(jwt=None)._download_tokens(), [None])

    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_download_refusal_and_outage(self, get):
        task_info = _response(INFO)
        get.return_value = task_info
        task = _wrapper().get_task(UUID)
        get.return_value = _response({}, status_code=403, text='nope')
        with self.assertRaises(NodeAuthRefused):
            task.download_zip('/tmp/node-requests-test-dl')
        self.assertEqual(get.call_count, 2)  # one attempt: the JWT only, no token-less retry
        get.side_effect = requests.exceptions.ConnectionError('down')
        with self.assertRaises(NodeConnectionError):
            task.download_zip('/tmp/node-requests-test-dl')


class CancelAndRemoveTests(unittest.TestCase):
    @mock.patch('nodeodm.jwt_node_wrapper.requests.post')
    def _cancel(self, post, response=None, error=None):
        if error:
            post.side_effect = error
        else:
            post.return_value = response
        return _wrapper().cancel_task(UUID)

    def test_cancel_confirmed_only_on_success_or_unknown_task(self):
        self.assertTrue(self._cancel(response=_response({'success': True}))['success'])
        self.assertTrue(self._cancel(response=_response({}, 404, 'no task table entry'))['success'])

    def test_cancel_unknown_task_answered_with_200_is_confirmed(self):
        # ClusterODX's route handlers answer an unknown task with HTTP 200 and an error
        unknown = {'error': 'Invalid route for taskId {}, no nodes in routing table.'.format(UUID)}
        self.assertTrue(self._cancel(response=_response(unknown))['success'])
        self.assertNotEqual(self._cancel(response=_response({'error': 'Action not supported.'})).get('success'), True)
        self.assertFalse(self._cancel(response=_response({'success': False, 'error': 'cancel_not_confirmed'}))['success'])
        self.assertFalse(self._cancel(response=_response({'success': False, 'cancel': 'requested'}, 202))['success'])

    def test_cancel_bodies_are_returned_as_sent(self):
        # Every ClusterODX cancel answer is HTTP 200; the cancel and reason fields reach the caller
        requested = self._cancel(response=_response({'success': False, 'cancel': 'requested'}))
        self.assertEqual((requested['success'], requested['cancel']), (False, 'requested'))
        confirmed = self._cancel(response=_response({'success': True, 'cancel': 'confirmed'}))
        self.assertEqual((confirmed['success'], confirmed['cancel']), (True, 'confirmed'))
        failed = self._cancel(response=_response({'success': False, 'cancel': 'failed', 'reason': 'refused'}))
        self.assertEqual((failed['success'], failed['cancel'], failed['reason']), (False, 'failed', 'refused'))
        no_token = self._cancel(response=_response({'success': False, 'error': 'cancel_not_confirmed'}))
        self.assertEqual((no_token['success'], no_token['error']), (False, 'cancel_not_confirmed'))

    def test_cancel_success_on_a_non_200_answer_is_not_confirmed(self):
        for code in (201, 202, 204):
            result = self._cancel(response=_response({'success': True, 'cancel': 'confirmed'}, code))
            self.assertFalse(result['success'], code)
            self.assertNotIn('cancel', result)

    def test_cancel_not_confirmed_when_declined_or_unreachable(self):
        for code in (401, 403, 404, 500, 502):
            self.assertFalse(self._cancel(response=_response({}, code, 'nope'))['success'], code)
        self.assertFalse(self._cancel(error=requests.exceptions.ConnectionError('down'))['success'])

    def test_cancel_keeps_the_old_answer_for_other_nodes(self):
        with mock.patch('nodeodm.jwt_node_wrapper.requests.post', return_value=_response({}, 404, 'nope')):
            self.assertTrue(_wrapper(tapis_backed=False).cancel_task(UUID)['success'])

    @mock.patch('nodeodm.jwt_node_wrapper.requests.post')
    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def _remove(self, get, post, response=None, error=None):
        get.return_value = _response(INFO)
        if error:
            post.side_effect = error
        else:
            post.return_value = response
        return _wrapper().get_task(UUID).remove()

    def test_remove_confirmed_or_unknown_task(self):
        self.assertTrue(self._remove(response=_response({'success': True}))['success'])
        self.assertTrue(self._remove(response=_response({}, 404, 'no task table entry'))['success'])

    def test_remove_unknown_task_answered_with_200_is_confirmed(self):
        unknown = {'error': 'Invalid route for taskId {}, no nodes in routing table.'.format(UUID)}
        self.assertTrue(self._remove(response=_response(unknown))['success'])
        self.assertNotEqual(self._remove(response=_response({'error': 'Action not supported.'})).get('success'), True)

    def test_remove_refused_or_unreachable_is_not_success(self):
        for code in (401, 403, 404, 500):
            result = self._remove(response=_response({}, code, 'nope'))
            self.assertFalse(result['success'], code)
            self.assertEqual(result['status'], code)
        result = self._remove(error=requests.exceptions.ConnectionError('down'))
        self.assertFalse(result['success'])
        self.assertIsNone(result['status'])

    def test_remove_keeps_the_old_answer_for_other_nodes(self):
        with mock.patch('nodeodm.jwt_node_wrapper.requests.get', return_value=_response(INFO)), \
                mock.patch('nodeodm.jwt_node_wrapper.requests.post', return_value=_response({}, 500, 'nope')):
            self.assertTrue(_wrapper(tapis_backed=False).get_task(UUID).remove()['success'])


class RestartTests(unittest.TestCase):
    @mock.patch('nodeodm.jwt_node_wrapper.requests.post')
    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_restart_refusal_and_outage(self, get, post):
        get.return_value = _response(INFO)
        task = _wrapper().get_task(UUID)
        for code, error in ((401, NodeAuthRefused), (403, NodeAuthRefused), (404, NodeAuthRefused), (503, NodeConnectionError)):
            post.return_value = _response({}, code, 'nope')
            with self.assertRaises(error):
                task.restart({})
        post.side_effect = requests.exceptions.ConnectionError('down')
        with self.assertRaises(NodeConnectionError):
            task.restart({})


class HandleTests(unittest.TestCase):
    @mock.patch('nodeodm.jwt_node_wrapper.requests.get')
    def test_a_handle_without_info_makes_no_request(self, get):
        _wrapper().get_task(UUID, fetch_info=False)
        get.assert_not_called()


if __name__ == '__main__':
    unittest.main()


class CreateFailureClassTests(unittest.TestCase):
    """A failed create (task/new) request is classified for the task loop."""

    def test_classification(self):
        self.assertEqual(classify_create_failure(connection_error=True), CREATE_CONNECTION)
        self.assertEqual(classify_create_failure(None, connection_error=True), CREATE_CONNECTION)
        for code in (400, 401, 403, 404, 409, 422):
            self.assertEqual(classify_create_failure(code), CREATE_REJECTED, code)
        for code in (408, 425, 429, 500, 502, 503, 301, 302, None, 200, 202):
            self.assertEqual(classify_create_failure(code), CREATE_UNKNOWN, code)

    def test_request_never_sent(self):
        # Fork (UX-34): only an error that proves the request never reached the node
        import socket
        import ssl
        from urllib3.exceptions import MaxRetryError, SSLError as Urllib3SSLError
        self.assertTrue(request_never_sent(_never_connected()))
        self.assertTrue(request_never_sent(requests.exceptions.ConnectTimeout('connect timed out')))
        unverified = Urllib3SSLError(ssl.SSLCertVerificationError(1, 'certificate verify failed'))
        self.assertTrue(request_never_sent(requests.exceptions.SSLError(MaxRetryError(None, '/task/new', unverified))))
        # Wrapped by cause, as urllib3 2 does
        chained = requests.exceptions.ConnectionError('name not resolved')
        try:
            from urllib3.exceptions import NewConnectionError
            raise chained from NewConnectionError(None, 'Failed to resolve')
        except requests.exceptions.ConnectionError as raised:
            self.assertTrue(request_never_sent(raised))

        self.assertFalse(request_never_sent(requests.exceptions.ReadTimeout('read timed out')))
        self.assertFalse(request_never_sent(_dropped()))
        self.assertFalse(request_never_sent(requests.exceptions.ConnectionError(
            ConnectionResetError(104, 'Connection reset by peer'))))
        self.assertFalse(request_never_sent(requests.exceptions.SSLError(
            Urllib3SSLError(ssl.SSLError(1, 'decryption failed or bad record mac')))))
        self.assertFalse(request_never_sent(requests.exceptions.ChunkedEncodingError('cut short')))
        self.assertFalse(request_never_sent(socket.timeout('timed out')))

    def _create_from_path(self, response=None, error=None):
        with mock.patch('nodeodm.jwt_node_wrapper.requests.post') as post:
            if error:
                post.side_effect = error
            else:
                post.return_value = response
            return _wrapper().create_task_from_path('/shared/images', {}, 'Flight')

    def _create_upload(self, response=None, error=None):
        with mock.patch('nodeodm.jwt_node_wrapper.requests.post') as post, \
                mock.patch('nodeodm.jwt_node_wrapper.os.path.exists', return_value=True), \
                mock.patch('builtins.open', mock.mock_open()):
            if error:
                post.side_effect = error
            else:
                post.return_value = response
            return _wrapper().create_task(['/tmp/a.jpg'], {}, 'Flight')

    def _failure(self, create, **kwargs):
        with self.assertRaises(CreateFailure) as caught:
            create(**kwargs)
        return caught.exception

    def test_both_create_paths_carry_the_class(self):
        for create in (self._create_from_path, self._create_upload):
            self.assertEqual(self._failure(create, error=_never_connected()).failure_class, CREATE_CONNECTION)
            self.assertEqual(self._failure(create, error=requests.exceptions.ConnectTimeout('slow')).failure_class,
                             CREATE_CONNECTION)
            # Fork (UX-34): the node may have received the request, so the outcome is unknown
            self.assertEqual(self._failure(create, error=requests.exceptions.ReadTimeout('slow')).failure_class,
                             CREATE_UNKNOWN)
            self.assertEqual(self._failure(create, error=_dropped()).failure_class, CREATE_UNKNOWN)
            self.assertEqual(self._failure(create, error=requests.exceptions.RequestException('odd')).failure_class,
                             CREATE_UNKNOWN)
            rejected = self._failure(create, response=_response({}, 422, 'bad allocation'))
            self.assertEqual((rejected.failure_class, rejected.status_code), (CREATE_REJECTED, 422))
            self.assertIn('bad allocation', str(rejected))
            self.assertEqual(self._failure(create, response=_response({}, 503, 'busy')).failure_class, CREATE_RETRYABLE)
            self.assertEqual(self._failure(create, response=_response({}, 503, 'down')).failure_class, CREATE_UNKNOWN)
            self.assertEqual(self._failure(create, response=_response({}, 429, 'slow down')).failure_class, CREATE_UNKNOWN)
            self.assertEqual(self._failure(create, response=_response({'name': 'no id'})).failure_class, CREATE_UNKNOWN)
            self.assertEqual(self._failure(create, response=_response({'error': 'oops'})).failure_class, CREATE_REJECTED)
            bad_json = _response(None, 200, 'not json')
            bad_json.json.side_effect = ValueError('bad')
            self.assertEqual(self._failure(create, response=bad_json).failure_class, CREATE_UNKNOWN)

    def test_a_200_answer_with_an_error_is_classified_by_its_text(self):
        # ClusterODX answers a refusal it made before any submission as HTTP 200 with an error
        retryable = ['Reached maximum number of concurrent tasks: 2. Please wait until other tasks have finished, '
                     'then restart the task.',
                     'Reached maximum number of concurrent tasks. Please wait (concurrency_limit).',
                     'No nodes available', 'Cannot create task, no nodes are online.']
        rejected = ['Invalid set-uuid: abc', 'Not enough images (0 files uploaded)',
                    'Invalid route for taskId x, no task found for this token (not_owner).',
                    'Invalid option: foo', 'Cannot use this node as a split-merge cluster.']
        unconfirmed = ['Task x has a Tapis submission that is not confirmed yet (submission_unconfirmed).',
                       'Submission timed out']
        for create in (self._create_from_path, self._create_upload):
            for text in retryable:
                self.assertEqual(self._failure(create, response=_response({'error': text})).failure_class,
                                 CREATE_RETRYABLE, text)
            for text in rejected:
                self.assertEqual(self._failure(create, response=_response({'error': text})).failure_class,
                                 CREATE_REJECTED, text)
            for text in unconfirmed:
                self.assertEqual(self._failure(create, response=_response({'error': text})).failure_class,
                                 CREATE_UNKNOWN, text)

    def test_a_rejected_login_on_the_upload_path_is_a_rejection(self):
        failure = self._failure(self._create_upload, response=_response({}, 401, 'no'))
        self.assertEqual(failure.failure_class, CREATE_REJECTED)

    def test_success_returns_the_uuid(self):
        for create in (self._create_from_path, self._create_upload):
            self.assertEqual(create(response=_response({'uuid': 'remote-id'})).uuid, 'remote-id')

    def test_a_create_failure_is_a_plain_exception(self):
        # Until the task loop reads the class, a failed create is handled as before
        self.assertFalse(issubclass(CreateFailure, (NodeServerError, NodeConnectionError)))
