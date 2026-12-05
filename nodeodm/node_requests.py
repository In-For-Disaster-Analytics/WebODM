"""
Request handling helpers for processing nodes that run through ClusterODX (Tapis-backed).

Fork module (UX-32, UX-33). It has no dependency on the Django models, so the node wrapper can
be tested without a Django project.

* ``is_tapis_backed_node`` tells whether a processing node is Tapis-backed.
* ``service_headers`` returns the header sent on server-side calls to the configured
  ClusterODX node, over https only.
* ``NodeAuthRefused`` is raised by the node wrapper when the node answers 401, 403 or a
  404 that is not an "unknown task" answer. It is not a ``pyodx`` exception on purpose:
  the task loop holds on it and does not change the task status.
* ``is_unknown_task_answer`` and ``is_unknown_task_error`` recognise the node's "no such task"
  answer (a 404 body, or a 200 answer with an ``error``).
* ``classify_create_failure`` and ``CreateFailure`` (Fork, UX-32): a failed create (task/new)
  request is classified as a connection failure, a definite rejection, a retryable refusal, or
  an unknown outcome. ``request_never_sent`` (Fork, UX-34) tells a connection failure from a
  lost reply.
  The task loop uses the class to decide between failing at once, failing with the reason,
  and a bounded retry.
"""

SERVICE_HEADER = 'X-ODX-Service'

# Wording the node uses when it has no record of a task (also matched by the wrapper
# for the output and remove routes).
UNKNOWN_TASK_MARKERS = ('no task table entry', 'invalid route')

# Fork (UX-34, lifecycle §F): the resume check's reason when the node refused the token.
RESUME_SIGNIN_REQUIRED = 'signin_required'


class NodeAuthRefused(Exception):
    """The node declined a request for a task (HTTP 401, 403, or a 404 that is not an unknown-task answer)."""

    def __init__(self, status_code, message=''):
        self.status_code = status_code
        super().__init__(message or 'The processing node refused the request (HTTP {})'.format(status_code))


def service_secret():
    """The shared secret from settings, or '' when it is not configured."""
    try:
        from django.conf import settings
        return (getattr(settings, 'CLUSTERODX_SERVICE_SECRET', '') or '').strip()
    except Exception:
        return ''


def service_headers(*, primary, scheme):
    """
    Headers for a server-side call: ``X-ODX-Service`` with the secret, only when ``primary``
    (the node is the one ``CLUSTERODM_URL`` names) and ``scheme`` is https, and the secret is
    set. Both arguments are required, so a new call site has to decide. The value is only ever
    placed in a request header, and requests that carry it must not follow redirects.
    """
    if not primary or scheme != 'https':
        return {}
    secret = service_secret()
    return {SERVICE_HEADER: secret} if secret else {}


# Answers that mean "try again later" and not "this request failed for good".
RETRY_STATUS_CODES = (408, 425, 429)


def is_retryable_status(status_code):
    """True when a node answer (or no answer, None) means "try again later"."""
    return (status_code is None or status_code >= 500 or status_code in RETRY_STATUS_CODES
            or 300 <= status_code < 400)


# Classes of a failed create (task/new) request.
CREATE_CONNECTION = 'connection'  # the request never reached the node (no connection made): fail at once
CREATE_REJECTED = 'rejected'      # the node answered with a client error: a definite rejection
CREATE_UNKNOWN = 'unknown'        # a server error, a redirect, a lost reply or no usable answer: the job may exist
CREATE_RETRYABLE = 'retryable'    # the node refused before it submitted anything, and may accept later


class CreateFailure(Exception):
    """
    A create request failed. ``failure_class`` is one of CREATE_CONNECTION, CREATE_REJECTED,
    CREATE_UNKNOWN and CREATE_RETRYABLE, and ``status_code`` is the HTTP status when there was an answer.

    It is a plain ``Exception`` on purpose: until the task loop reads the class, a failed
    create is handled as before (the task is processed again at the next tick).
    """

    def __init__(self, failure_class, message, status_code=None):
        self.failure_class = failure_class
        self.status_code = status_code
        super().__init__(message)


# Wording of the refusals ClusterODX makes before it submits anything (Fork, UX-34). Every
# answer of task/new that is HTTP 200 with an ``error`` is sent before the node's uuid reply,
# so no job exists behind it. These are the ones that may succeed later: the concurrency limit
# ("Reached maximum number of concurrent tasks", ``concurrency_limit``), no node available for
# the task yet, and a node that is busy.
RETRYABLE_REFUSAL_MARKERS = ('maximum number of concurrent tasks', 'concurrency_limit', 'no nodes available',
                             'no nodes are online', 'busy')
# Wording that says a submission may exist although the answer was an error (a lost or
# unconfirmed Tapis submission): never a definite rejection and never retried.
UNCONFIRMED_MARKERS = ('unconfirmed', 'not confirmed', 'timed out', 'timeout')


def _error_text_class(text):
    lowered = (text or '').lower()
    if any(marker in lowered for marker in UNCONFIRMED_MARKERS):
        return CREATE_UNKNOWN
    if any(marker in lowered for marker in RETRYABLE_REFUSAL_MARKERS):
        return CREATE_RETRYABLE
    return CREATE_REJECTED


def request_never_sent(error):
    """
    True when a ``requests`` exception proves the request never reached the node (Fork, UX-34):
    the connect timed out, the connection could not be made (refused, no route, name not
    resolved), or the server's certificate failed verification. Any other error, such as a read
    timeout or a connection dropped after it was made, may come after the node received the
    request, so what happened there is unknown. Looks through the exceptions ``requests`` and
    ``urllib3`` wrap (``args``, ``reason``, cause and context).
    """
    import ssl
    import requests
    from urllib3.exceptions import NewConnectionError

    if isinstance(error, requests.exceptions.ConnectTimeout):
        return True
    seen = set()
    pending = [error]
    while pending:
        current = pending.pop()
        if not isinstance(current, BaseException) or id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, (NewConnectionError, ssl.SSLCertVerificationError)):
            return True
        pending.extend(current.args)
        pending.extend([getattr(current, 'reason', None), current.__cause__, current.__context__])
    return False


def classify_create_failure(status_code=None, *, connection_error=False, error_text=None):
    """
    Class of a failed create request. ``connection_error`` is true only when the request never
    reached the node (see ``request_never_sent``); a read timeout or a dropped connection is
    not one. ``status_code`` is the HTTP status, or None when there was no answer.

    ``error_text`` is the ``error`` of an HTTP 200 answer, or the body of a 503. A 200 answer
    with an error text is a refusal ClusterODX made before any submission (see
    RETRYABLE_REFUSAL_MARKERS): CREATE_RETRYABLE for the ones that may succeed later,
    CREATE_REJECTED for the others (not_owner, validation, set-uuid, image count), and
    CREATE_UNKNOWN only when the text says a submission may exist. A 503 that says "busy" is
    CREATE_RETRYABLE. A 200 answer that has no uuid and no error text (invalid JSON, no uuid) is
    an unknown outcome. Other retryable statuses (408, 425, 429, 5xx, redirects) are unknown,
    other 4xx are rejections.
    """
    if connection_error:
        return CREATE_CONNECTION
    if status_code == 200 and error_text:
        return _error_text_class(error_text)
    if status_code == 503 and error_text and 'busy' in error_text.lower():
        return CREATE_RETRYABLE
    if status_code is None or is_retryable_status(status_code):
        return CREATE_UNKNOWN
    if 400 <= status_code < 500:
        return CREATE_REJECTED
    return CREATE_UNKNOWN


def is_unknown_task_answer(status_code, text):
    """True for the node's "no such task" answer: a 404 whose body says so."""
    if status_code != 404:
        return False
    body = (text or '').lower()
    return any(marker in body for marker in UNKNOWN_TASK_MARKERS)


def is_unknown_task_error(result):
    """
    True for a parsed answer whose ``error`` says the node has no such task. ClusterODX's
    cancel and remove routes answer an unknown task this way, with HTTP 200.
    """
    if not isinstance(result, dict):
        return False
    error = result.get('error')
    return isinstance(error, str) and any(marker in error.lower() for marker in UNKNOWN_TASK_MARKERS)


def is_tapis_backed_node(node):
    """
    True when the processing node is the primary ClusterODX node or advertises the
    ``tapis-allocation`` option.
    """
    if node is None:
        return False
    from nodeodm.models import is_primary_clusterodm_node
    if is_primary_clusterodm_node(node):
        return True
    options = node.available_options or []
    return any(isinstance(opt, dict) and opt.get('name') == 'tapis-allocation' for opt in options)
