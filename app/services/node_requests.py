"""
How a task behaves when a request to its Tapis-backed processing node (ClusterODX) is
declined, cannot be sent, or is not confirmed. Fork module (UX-32).

The rules, for tasks on a Tapis-backed node:

* A request that is declined, or that fails on the network, never changes the task
  status. Declined requests leave a notice for the task's editors.
* A start (submit, restart, resume) with no usable Tapis session sets
  ``Task.needs_tapis_login`` and leaves the status as it is.
* A cancel is confirmed only when the node answers success, or when there is no node
  task to cancel. Until then ``Task.cancel_requested_at`` is set, and the request is sent
  again at most once per ``CANCEL_RESEND_SECONDS``, for at most ``GIVE_UP_SECONDS``.
* A remove deletes the WebODM record only when the node confirms it, or says it has no
  such task. It is tried at most once per ``CANCEL_RESEND_SECONDS``, for at most
  ``GIVE_UP_SECONDS``.
* After a declined poll the task is not polled (and nothing is logged) for
  ``DECLINED_BACKOFF_SECONDS``.
"""
import logging
import time

from django.core.cache import cache, caches
from django.db import transaction
from django.utils import timezone
from pyodx.exceptions import GenericError

from app import pending_actions
from nodeodm import status_codes
from nodeodm.node_requests import NodeAuthRefused, is_retryable_status, is_tapis_backed_node

logger = logging.getLogger('app.logger')

CANCEL_RESEND_SECONDS = 60
GIVE_UP_SECONDS = 24 * 3600
DECLINED_BACKOFF_SECONDS = 120
MISSING_TOKEN_LOG_SECONDS = 3600
NOTICE_SECONDS = 3600

NOTICE_REQUEST_DECLINED = 'request_declined'
NOTICE_REMOVE_NOT_CONFIRMED = 'remove_not_confirmed'

_TERMINAL = (status_codes.FAILED, status_codes.COMPLETED, status_codes.CANCELED)


def is_tapis_task(task):
    return task.processing_node is not None and is_tapis_backed_node(task.processing_node)


# -- notices ---------------------------------------------------------------------------

def _notice_key(task):
    return 'node-request-notice:{}'.format(task.id)


def set_notice(task, code):
    cache.set(_notice_key(task), code, NOTICE_SECONDS)


def get_notice(task):
    return cache.get(_notice_key(task)) or ''


def clear_notice(task):
    cache.delete(_notice_key(task))


def _declined_key(task):
    return 'node-declined:{}'.format(task.id)


def poll_backed_off(task):
    """True while a declined poll is being waited out: no poll and no log for this task."""
    return bool(cache.get(_declined_key(task)))


def note_declined(task, error, backoff=False):
    """
    The node declined a request (401, 403, other 404). The task is left as it is. With
    ``backoff`` (a poll) the task is not polled again for DECLINED_BACKOFF_SECONDS, and the
    log line is written once per period.
    """
    set_notice(task, NOTICE_REQUEST_DECLINED)
    if backoff and not cache.add(_declined_key(task), 1, DECLINED_BACKOFF_SECONDS):
        return
    logger.error("Processing node declined a request for task {} (HTTP {}). The task status is unchanged.".format(
        task.id, getattr(error, 'status_code', '?')))


def log_missing_token(task):
    """A held task asks for a Tapis session at every tick; say so at most once an hour."""
    return not task.needs_tapis_login or bool(cache.add('node-no-token-log:{}'.format(task.id), 1, MISSING_TOKEN_LOG_SECONDS))


def _gave_up_key(task, what):
    return 'node-{}-gave-up:{}'.format(what, task.id)


def _log_give_up_once(task, what):
    if cache.add(_gave_up_key(task, what), 1, 7 * 24 * 3600):
        logger.warning("Giving up on {} of task {}: the processing node did not confirm it within {} hours".format(
            what, task.id, GIVE_UP_SECONDS // 3600))


# -- writes ----------------------------------------------------------------------------

def save_fields(task, clear_pending=None, **fields):
    """
    Write ``fields`` with update_fields, under a row lock. With ``clear_pending``,
    pending_action is cleared only if it still holds that action (so an action the API
    set meanwhile is kept). The in-memory task is kept in sync.
    """
    with transaction.atomic():
        row = type(task).objects.select_for_update().get(pk=task.pk)
        update = list(fields)
        for name, value in fields.items():
            setattr(row, name, value)
        if clear_pending is not None and row.pending_action == clear_pending:
            row.pending_action = None
            update.append('pending_action')
        row.save(update_fields=update)
        for name in update:
            setattr(task, name, getattr(row, name))


# -- needs Tapis login -----------------------------------------------------------------

def hold_for_login(task, action=None):
    """
    A start could not be sent: no usable Tapis session. Keep the status, set the flag, and
    drop the pending action (the user signs in and tries again).
    """
    if task.needs_tapis_login and action is None:
        return  # already flagged; nothing to write at every tick
    logger.info("Task {} needs a Tapis login before it can be started".format(task.id))
    save_fields(task, clear_pending=action, needs_tapis_login=True)


def has_session_or_hold(task, token, action=None):
    """True when a start may go ahead. Otherwise holds the task for a login."""
    if token or not is_tapis_task(task):
        return True
    hold_for_login(task, action)
    return False


# -- cancel ----------------------------------------------------------------------------

def _cancel_throttle_key(task):
    return 'node-cancel-sent:{}'.format(task.id)


_sent_in_process = {}  # used only when the cache is a dummy one (debug runs)


def _mark_cancel_sent(task):
    cache.set(_cancel_throttle_key(task), 1, CANCEL_RESEND_SECONDS)
    _sent_in_process[task.pk] = time.monotonic()


def _cancel_resend_allowed(task):
    """True at most once per CANCEL_RESEND_SECONDS; the first caller in a period wins."""
    if type(caches['default']).__name__ == 'DummyCache':
        last = _sent_in_process.get(task.pk)
        return last is None or time.monotonic() - last >= CANCEL_RESEND_SECONDS
    return cache.add(_cancel_throttle_key(task), 1, CANCEL_RESEND_SECONDS)


def cancel_confirmed(result):
    """True when the node's answer to a cancel is a success."""
    return isinstance(result, dict) and result.get('success') is True


def send_cancel(task):
    """Send one cancel to the node. Returns True only when the node confirms it."""
    _mark_cancel_sent(task)
    try:
        result = task.processing_node.cancel_task(task.uuid, jwt_token=task._get_tapis_jwt_token())
    except NodeAuthRefused as e:
        note_declined(task, e)
        return False
    except GenericError as e:
        logger.warning("Could not cancel {} on the processing node: {}".format(task, e))
        return False
    return cancel_confirmed(result)


def process_cancel(task):
    """The CANCEL pending action for a task that has a node task: send once, never fail."""
    if send_cancel(task):
        save_fields(task, clear_pending=pending_actions.CANCEL, status=status_codes.CANCELED, needs_tapis_login=False)
    else:
        logger.warning("Cancel of {} is not confirmed; it will be sent again".format(task))
        save_fields(task, clear_pending=pending_actions.CANCEL,
                    cancel_requested_at=task.cancel_requested_at or timezone.now())


def resend_cancel_if_due(task):
    """
    While a cancel is not confirmed, send it again at most once per CANCEL_RESEND_SECONDS.
    The cancel is not carried on pending_action across ticks.
    """
    if (task.cancel_requested_at is None or task.status in _TERMINAL or not task.uuid
            or task.pending_action is not None or not is_tapis_task(task)):
        return
    if (timezone.now() - task.cancel_requested_at).total_seconds() > GIVE_UP_SECONDS:
        _log_give_up_once(task, 'cancel')  # the editor notice stays
        return
    if not _cancel_resend_allowed(task):
        return
    if send_cancel(task):
        save_fields(task, status=status_codes.CANCELED)


# -- remove ----------------------------------------------------------------------------

def _remove_first_failure_key(task):
    return 'node-remove-first-failure:{}'.format(task.id)


def _remove_not_confirmed(task, keep_pending):
    """
    The record is kept. Stops for good (pending action cleared, notice left) after a
    declined request, or after GIVE_UP_SECONDS of retries.
    """
    first = cache.get(_remove_first_failure_key(task))
    if first is None:
        cache.set(_remove_first_failure_key(task), time.time(), 2 * GIVE_UP_SECONDS)
    elif keep_pending and time.time() - first > GIVE_UP_SECONDS:
        _log_give_up_once(task, 'remove')
        keep_pending = False
    if not keep_pending:
        set_notice(task, NOTICE_REMOVE_NOT_CONFIRMED)
        save_fields(task, clear_pending=pending_actions.REMOVE)


def remove_on_node(task):
    """
    Ask the node to remove the task. Returns True when the WebODM record may be deleted
    (the node confirmed, or has no such task). Otherwise the record is kept: after a
    declined request the pending action is cleared and a notice is left; after a network
    failure the pending action stays and the request is tried again (once per
    CANCEL_RESEND_SECONDS, until GIVE_UP_SECONDS have passed).
    """
    if not cache.add('node-remove-sent:{}'.format(task.id), 1, CANCEL_RESEND_SECONDS):
        return False
    try:
        result = task.processing_node.remove_task(task.uuid, jwt_token=task._get_tapis_jwt_token())
    except NodeAuthRefused as e:
        note_declined(task, e)
        _remove_not_confirmed(task, keep_pending=False)
        return False
    except GenericError as e:
        logger.warning("Remove of {} is not confirmed ({}); it will be tried again".format(task, e))
        _remove_not_confirmed(task, keep_pending=True)
        return False

    if isinstance(result, dict) and result.get('success') is True:
        cache.delete(_remove_first_failure_key(task))
        return True

    status = result.get('status') if isinstance(result, dict) else None
    logger.warning("Remove of {} is not confirmed by the processing node (HTTP {})".format(task, status))
    _remove_not_confirmed(task, keep_pending=is_retryable_status(status))
    return False
