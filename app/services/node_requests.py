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
  With ``WO_TASK_LIFECYCLE_V2`` on, ``advance_cancel`` also reads the node's cancel answer
  and the cached Tapis status (Fork UX-34, spec task-lifecycle section C); ``cancel_view``
  says what the cancel looks like. With the flag off nothing of that runs.
* A remove deletes the WebODM record only when the node confirms it, or says it has no
  such task. It is tried at most once per ``CANCEL_RESEND_SECONDS``, for at most
  ``GIVE_UP_SECONDS``.
* After a declined poll the task is not polled (and nothing is logged) for
  ``DECLINED_BACKOFF_SECONDS``.
"""
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache, caches
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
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

# Fork (UX-34): states of a pending cancel (cancel_view)
CANCEL_REQUESTED = 'requested'
CANCEL_DECLINED = 'declined'
CANCEL_FAILED = 'failed'
CANCEL_NOT_CONFIRMED = 'not_confirmed'
CANCEL_OUTCOME_SECONDS = 3600
JOB_ID_LOOKUP_SECONDS = 30
STOPPED_WITH_ERROR = 'Canceled (the job had already stopped with an error)'


def is_tapis_task(task):
    return task.processing_node is not None and is_tapis_backed_node(task.processing_node)


def lifecycle_v2():
    """Fork (UX-34): the task lifecycle flag (WO_TASK_LIFECYCLE_V2)."""
    return bool(getattr(settings, 'WO_TASK_LIFECYCLE_V2', False))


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


def _send_cancel_raw(task):
    """
    Send one cancel to the node and return what came back: the node's answer (a dict), or
    ``{'success': False, 'declined': True}`` when the node refused the session, or
    ``{'success': False, 'unreachable': True}`` when the request failed.
    """
    _mark_cancel_sent(task)
    try:
        return task.processing_node.cancel_task(task.uuid, jwt_token=task._get_tapis_jwt_token())
    except NodeAuthRefused as e:
        note_declined(task, e)
        return {'success': False, 'declined': True}
    except GenericError as e:
        logger.warning("Could not cancel {} on the processing node: {}".format(task, e))
        return {'success': False, 'unreachable': True}


def send_cancel(task):
    """Send one cancel to the node. Returns True only when the node confirms it."""
    return cancel_confirmed(_send_cancel_raw(task))


def process_cancel(task):
    """The CANCEL pending action for a task that has a node task: send once, never fail."""
    if lifecycle_v2():  # Fork (UX-34)
        _cancel_step(task)
        return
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
    v2 = lifecycle_v2()  # Fork (UX-34)
    if v2 and _job_state(task) is not None:
        advance_cancel(task)  # the job has ended: settle the cancel from its status, send nothing
        return
    if (timezone.now() - task.cancel_requested_at).total_seconds() > GIVE_UP_SECONDS:
        _log_give_up_once(task, 'cancel')  # the editor notice stays
        return
    if not _cancel_resend_allowed(task):
        return
    if v2:
        advance_cancel(task, _send_cancel_raw(task))  # Fork (UX-34)
    elif send_cancel(task):
        save_fields(task, status=status_codes.CANCELED)


# -- cancel reconciliation (task lifecycle, flag on) ------------------------------------

def _outcome_key(task):
    return 'node-cancel-outcome:{}'.format(task.id)


def _set_outcome(task, kind, reason=None):
    cache.set(_outcome_key(task), {'kind': kind, 'reason': reason}, CANCEL_OUTCOME_SECONDS)


def _get_outcome(task):
    outcome = cache.get(_outcome_key(task))
    return outcome if isinstance(outcome, dict) else {}


def _job_state(task):
    """
    'finished', 'failed' or 'cancelled' when the node's last successful status read (not a
    stale one) says the Tapis job has ended, else None (unknown, not read, or still active).
    """
    from app.services import tapis_jobs
    entry = tapis_jobs.get_status(task.id)
    if not entry or entry.get('stale'):
        return None
    state = entry.get('tapis_state')
    return state if state in (tapis_jobs.STATE_FINISHED, tapis_jobs.STATE_FAILED, tapis_jobs.STATE_CANCELLED) else None


def classify_cancel_answer(answer):
    """
    What a node's cancel answer says, as ``(kind, reason)``. kind is 'confirmed', 'declined'
    (401, 403, 404, or no usable token on the node), 'failed' (``cancel: failed`` with its
    reason), 'requested', or None for no answer at all (the request failed on the network):
    that says nothing and keeps the last outcome.
    """
    if not isinstance(answer, dict) or answer.get('unreachable'):
        return None, None
    if cancel_confirmed(answer) or answer.get('cancel') == 'confirmed':
        return 'confirmed', None
    if answer.get('declined') or answer.get('error') == 'cancel_not_confirmed' or answer.get('status') in (401, 403, 404):
        return CANCEL_DECLINED, None
    if answer.get('cancel') == 'failed':
        reason = answer.get('reason')
        return CANCEL_FAILED, reason[:200] if isinstance(reason, str) and reason else None
    return CANCEL_REQUESTED, None


def advance_cancel(task, answer=None):
    """
    One step of the cancel table for a Tapis-backed task (flag on). ``answer`` is the node's
    answer to a cancel sent now (see ``_send_cancel_raw``), or the cancel fields read from
    /info; None when nothing came in. Returns True when this step ended the task as CANCELED.

    * node confirmed (``success`` or ``cancel: confirmed``), or Tapis CANCELLED: CANCELED.
    * Tapis FAILED during the cancel: CANCELED, ``last_error`` says the job had stopped
      with an error.
    * Tapis FINISHED: not canceled; the cancel is dropped and the poll completes the task
      with its results (D10).
    * declined, failed, requested, unknown or stale status, bound passed: the task stays as
      it is with ``cancel_requested_at`` set; the answer is remembered for ``cancel_view``.
    A cancel is never marked CANCELED without one of the first three.
    """
    if task.status in _TERMINAL:
        return False
    pending = task.pending_action == pending_actions.CANCEL
    if task.cancel_requested_at is None and not pending:
        return False

    job = _job_state(task)
    kind, reason = classify_cancel_answer(answer)

    if job == 'finished':
        _cancel_over(task, pending)
        return False
    if job == 'failed' and kind != 'confirmed':
        _cancel_over(task, pending, status=status_codes.CANCELED, last_error=gettext(STOPPED_WITH_ERROR))
        return True
    if kind == 'confirmed' or job == 'cancelled':
        _cancel_over(task, pending, status=status_codes.CANCELED)
        return True

    fields = {}
    if task.cancel_requested_at is None:
        logger.warning("Cancel of {} is not confirmed; it will be sent again".format(task))
        fields['cancel_requested_at'] = timezone.now()
    if fields or pending:
        save_fields(task, clear_pending=pending_actions.CANCEL if pending else None, **fields)
    if kind is not None:
        _set_outcome(task, kind, reason)
    return False


def _cancel_over(task, pending, **fields):
    """The cancel is settled: write the outcome (if any) and forget what was remembered."""
    cache.delete(_outcome_key(task))
    if fields.get('status') == status_codes.CANCELED:
        fields.setdefault('needs_tapis_login', False)
    if fields or pending:
        save_fields(task, clear_pending=pending_actions.CANCEL if pending else None, **fields)


def _cancel_step(task):
    """Send one cancel (unless the Tapis job has ended) and settle what comes back."""
    advance_cancel(task, None if _job_state(task) is not None else _send_cancel_raw(task))


def cancel_view(task):
    """
    Read-only. None when no cancel is pending; else ``{'state', 'reason', 'requested_at'}``
    with state 'requested', 'declined' (sign in to Tapis to finish it), 'failed' (``reason``
    is the node's), or 'not_confirmed' (the bound ``WO_TASK_CANCEL_BOUND_MINUTES`` from
    ``cancel_requested_at`` has passed; ``reason`` is the last failure, if any). Reads the
    database timestamp, so the bound holds across a worker restart (G5).
    """
    requested_at = task.cancel_requested_at
    if requested_at is None or task.status in _TERMINAL:
        return None
    outcome = _get_outcome(task)
    state = outcome.get('kind') if outcome.get('kind') in (CANCEL_DECLINED, CANCEL_FAILED) else CANCEL_REQUESTED
    reason = outcome.get('reason') if state == CANCEL_FAILED else None
    bound = timedelta(minutes=max(1, int(getattr(settings, 'WO_TASK_CANCEL_BOUND_MINUTES', 15))))
    if timezone.now() - requested_at > bound:
        state, reason = CANCEL_NOT_CONFIRMED, outcome.get('reason')
    return {'state': state, 'reason': reason, 'requested_at': requested_at}


# -- polling (task lifecycle, flag on) --------------------------------------------------

def forget_job_status(task):
    """A restart or resume starts a new job: the cached status of the old one must not be read."""
    if lifecycle_v2():
        from app.services import tapis_jobs
        tapis_jobs.clear_status(task.id)
        cache.delete(_outcome_key(task))


def poll_task_info(task, lines, jwt_token):
    """
    The poll of a task's node info, as ``(info, canceled)``.

    Flag off, or not a Tapis-backed task: exactly ``get_task_info`` and ``canceled`` False.
    Flag on: reads the raw /info answer too, records the Tapis status it carries for display
    (a node that sends none records nothing), stores the job ID (looked up on /tapis while
    unknown), and lets a pending cancel settle from the cancel fields and the status. A failed
    read keeps the last known status, marked stale, and raises as before (G4).
    ``canceled`` is True when the cancel ended the task (the caller skips the poll result).
    """
    node = task.processing_node
    if not (lifecycle_v2() and is_tapis_task(task)):
        return node.get_task_info(task.uuid, lines, jwt_token), False

    from app.services import tapis_jobs
    try:
        info, raw = node.get_task_info_with_raw(task.uuid, lines, jwt_token)
    except Exception:
        tapis_jobs.record_poll_failure(task.id)
        raise
    # /tapis gives the job ID, queue and submit time; asked while any of them is unknown
    if ((not task.tapis_job_id or not tapis_jobs.job_details_known(task.id))
            and cache.add('node-job-id-lookup:{}'.format(task.id), 1, JOB_ID_LOOKUP_SECONDS)):
        reply = task.lookup_tapis_job(jwt_token)
        tapis_jobs.store_job_id(task, reply)
        tapis_jobs.record_job_details(task.id, reply)
    tapis_jobs.record_status(task.id, raw)
    if task.cancel_requested_at is None or task.pending_action is not None:
        return info, False
    answer = None
    if isinstance(raw, dict) and raw.get('cancel') is not None:
        answer = {'success': False, 'cancel': raw.get('cancel'), 'reason': raw.get('cancelReason')}
    return info, advance_cancel(task, answer)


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
