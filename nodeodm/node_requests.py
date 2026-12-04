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
"""

SERVICE_HEADER = 'X-ODX-Service'

# Wording the node uses when it has no record of a task (also matched by the wrapper
# for the output and remove routes).
UNKNOWN_TASK_MARKERS = ('no task table entry', 'invalid route')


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
