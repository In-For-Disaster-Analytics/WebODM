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
* Fork (UX-51), flag on: once the node has not reported on a queued or running task for
  ``SILENT_NOTICE_SECONDS``, the task's editors are shown since when (``silent_since``), the task
  is polled at most once per ``SILENT_POLL_SECONDS``, and the failed poll is logged at most once
  per ``SILENT_LOG_SECONDS``. A FAILED answer for a task whose cancel is pending ends it as
  CANCELED, as a Tapis FAILED does.

With ``WO_TASK_LIFECYCLE_V2`` on, for Tapis-backed tasks only (Fork UX-34, spec sections E, F, G):

* A failed create is handled by its class (``handle_create_failure``): a definite rejection fails
  the task with the reason; a refusal made before any submission that may succeed later (the
  concurrency limit) is tried again, at most ``WO_TASK_CREATE_MAX_ATTEMPTS`` times and at least
  ``WO_TASK_CREATE_RETRY_SECONDS`` apart; a connection failure fails the task at once; any other
  failure may have left a job behind, so the task is held as UNCONFIRMED
  (``Task.create_unconfirmed_at``) and never submitted again. The hold is kept whatever the flag:
  turning the flag off does not submit a held task.
* A node outage (``outage_hold``) never clears the node task of a queued task and never fails a
  running one. A queued task is submitted again only when the node says its Tapis job does not
  exist. A poll that fails, or that gets an error answer, keeps the task as it is.
* A restart that the node refuses for a ``rerun-from`` stage after the first keeps the node task and
  its options (``hold_refused_restart``) instead of starting a full run. A refused restart from the
  first stage (``dataset``) reruns everything anyway, so it starts a new run.

Staff clear (Fork UX-34, spec D11): ``staff_clear_reason`` says whether a task is held in a way
only staff can end (a cancel not confirmed within the bound, an unconfirmed submission, a node
that stopped answering); ``staff_clear`` ends it as CANCELED after staff checked Tapis, and writes
a Django admin log entry. It never calls the node or Tapis.
"""
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache, caches
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext
from pyodx.exceptions import GenericError, NodeConnectionError, NodeServerError

from app import pending_actions
from nodeodm import status_codes
from nodeodm.node_requests import (NodeAuthRefused, CREATE_CONNECTION, CREATE_REJECTED, CREATE_RETRYABLE,
                                   is_retryable_status, is_tapis_backed_node)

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
    """
    True while a declined poll is being waited out (no poll and no log for this task), or while
    the slower polling of a silent node waits (Fork UX-51, ``slow_silent_poll``).
    """
    return bool(cache.get(_declined_key(task))) or bool(cache.get(_silent_poll_key(task)))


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


def advance_cancel(task, answer=None, node_failure=None):
    """
    One step of the cancel table for a Tapis-backed task (flag on). ``answer`` is the node's
    answer to a cancel sent now (see ``_send_cancel_raw``), or the cancel fields read from
    /info; None when nothing came in. Returns True when this step ended the task as CANCELED.

    * node confirmed (``success`` or ``cancel: confirmed``), or Tapis CANCELLED: CANCELED.
    * Tapis FAILED during the cancel: CANCELED, ``last_error`` says the job had stopped
      with an error.
    * the node's poll answer is FAILED during the cancel (``node_failure``, its error text,
      '' when it gave none): the same, with the node's text added (Fork UX-51). A cancel of a
      task routed to a worker goes to the worker, so a worker that died first leaves ClusterODX
      to fail the task instead.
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
    if (job == 'failed' or node_failure is not None) and kind != 'confirmed':
        note = gettext(STOPPED_WITH_ERROR)
        if node_failure:
            note = '{}: {}'.format(note, node_failure)  # Fork (UX-51)
        _cancel_over(task, pending, status=status_codes.CANCELED, last_error=note)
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
        cache.delete(_create_retry_key(task))
        _create_retry_after.pop(task.pk, None)
        clear_unreachable(task)  # Fork (UX-51): the new job has not been silent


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
    except Exception as e:
        tapis_jobs.record_poll_failure(task.id)
        if isinstance(e, (NodeConnectionError, NodeServerError)):
            note_unreachable(task)
            slow_silent_poll(task)  # Fork (UX-51)
        if isinstance(e, NodeServerError):
            # An error answer (HTTP 200 with an error, or an unknown task) says nothing about the job:
            # hold the task and read again at the next tick, never fail it (G4, D9)
            held = NodeConnectionError("The processing node could not report the task: {}".format(e))
            held.from_poll = True  # Fork (UX-51): see log_poll_failure
            raise held from e
        if isinstance(e, NodeConnectionError):
            e.from_poll = True  # Fork (UX-51): see log_poll_failure
        raise
    clear_unreachable(task)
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
    # Fork (UX-51): a node that reports the task FAILED while the cancel waits ends the cancel
    node_failure = (info.last_error or '') if getattr(info.status, 'value', info.status) == status_codes.FAILED else None
    return info, advance_cancel(task, answer, node_failure=node_failure)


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


# -- create attempts (task lifecycle, flag on) -------------------------------------------

_create_retry_after = {}  # used only when the cache is a dummy one (debug runs)


def _create_retry_key(task):
    return 'node-create-retry:{}'.format(task.id)


def _create_retry_seconds():
    return max(1, int(getattr(settings, 'WO_TASK_CREATE_RETRY_SECONDS', 60)))


def _create_max_attempts():
    return max(1, int(getattr(settings, 'WO_TASK_CREATE_MAX_ATTEMPTS', 5)))


def _create_retry_waiting(task):
    if type(caches['default']).__name__ == 'DummyCache':
        return time.monotonic() < _create_retry_after.get(task.pk, 0)
    return cache.get(_create_retry_key(task)) is not None


def _wait_before_create_retry(task):
    seconds = _create_retry_seconds()
    cache.set(_create_retry_key(task), 1, seconds)
    _create_retry_after[task.pk] = time.monotonic() + seconds


def create_unconfirmed(task):
    """
    Tapis-backed task: True while its submission is held as UNCONFIRMED. Not gated on the flag:
    only the flag-on create path sets the hold, and turning the flag off must not submit a task
    whose first job may exist.
    """
    if not is_tapis_task(task):
        return False
    from app.services import tapis_jobs
    return tapis_jobs.is_create_unconfirmed(task)


def create_on_hold(task):
    """
    Flag on, Tapis-backed task: True when the task must not be submitted at this tick. Either
    the submission is UNCONFIRMED (the display status is refreshed for as long as it is held), or
    the wait before the next attempt has not passed. The count itself is in the database, so a
    cache flush can shorten a wait but never lengthen the number of attempts.
    """
    if create_unconfirmed(task):
        from app.services import tapis_jobs
        tapis_jobs.record_status(task.id, {'tapisStatus': tapis_jobs.UNCONFIRMED})
        return True
    return lifecycle_v2() and is_tapis_task(task) and _create_retry_waiting(task)


def handle_create_failure(task, failure):
    """
    A create request failed with a ``CreateFailure`` (flag on, Tapis-backed task). Raises
    ``NodeServerError`` when the task must fail, with the reason; returns when the task waits
    for another attempt or is held. By class:

    * connection (the request never reached the node: refused, not resolved, connect
      timeout, certificate not verified): fails at once;
    * rejected (a definite refusal: 4xx, or a 200 error that is not a retryable refusal): fails
      with the reason;
    * retryable (refused before any submission, e.g. the concurrency limit): counts an attempt
      in ``Task.create_attempts``, tries again no sooner than ``WO_TASK_CREATE_RETRY_SECONDS``,
      and fails with the reason after ``WO_TASK_CREATE_MAX_ATTEMPTS`` attempts;
    * unknown (a server error, a read timeout, a dropped connection, no usable answer): the job
      may exist, so the task is held as UNCONFIRMED (``Task.create_unconfirmed_at``) and is not
      submitted again.
    """
    from app.services import tapis_jobs
    reason = str(failure)
    failure_class = getattr(failure, 'failure_class', None)
    if failure_class == CREATE_CONNECTION:
        raise NodeServerError(gettext('Connection error: %(error)s') % {'error': reason})
    if failure_class == CREATE_REJECTED:
        raise NodeServerError(reason)
    if failure_class == CREATE_RETRYABLE:
        attempts = tapis_jobs.increment_create_attempts(task)
        limit = _create_max_attempts()
        if attempts >= limit:
            cache.delete(_create_retry_key(task))
            _create_retry_after.pop(task.pk, None)
            raise NodeServerError(gettext('The task could not be started after %(count)d attempts: %(error)s')
                                  % {'count': attempts, 'error': reason})
        _wait_before_create_retry(task)
        logger.warning("Task {} was refused by the processing node (attempt {} of {}); trying again in {} s: {}".format(
            task.id, attempts, limit, _create_retry_seconds(), reason))
        return
    tapis_jobs.mark_create_unconfirmed(task)
    tapis_jobs.record_status(task.id, {'tapisStatus': tapis_jobs.UNCONFIRMED})
    logger.error("Task {}: the processing node did not confirm the submission, so a job may exist. The task is held "
                 "and will not be submitted again: {}".format(task.id, reason))
    save_fields(task, last_error=gettext(
        'Lonestar6 did not confirm that the job was submitted. The task is not submitted again, so that no '
        'second job is started. Ask an administrator to check Tapis.'))


def hold_unconfirmed_cancel(task):
    """
    A cancel of a Tapis-backed task that has no node task (flag on, Q9). When its submission is
    UNCONFIRMED a job may exist that cannot be cancelled by id: the cancel is kept as requested
    (``cancel_requested_at``, shown as "Cancel requested") and the status is not changed; staff
    clear it once Tapis has been checked. Returns True when the cancel was held.
    """
    if task.uuid or not create_unconfirmed(task):
        return False
    save_fields(task, clear_pending=pending_actions.CANCEL,
                cancel_requested_at=task.cancel_requested_at or timezone.now())
    return True


# -- node outage (task lifecycle, flag on) ------------------------------------------------

UNREACHABLE_SECONDS = 7 * 24 * 3600
NOT_FOUND_STATUS = 'NOT_FOUND'


def _unreachable_key(task):
    return 'node-unreachable-since:{}'.format(task.id)


def note_unreachable(task):
    """Keeps the time of the first failed contact with the node (until a read succeeds)."""
    cache.add(_unreachable_key(task), timezone.now().isoformat(), UNREACHABLE_SECONDS)


def clear_unreachable(task):
    cache.delete_many([_unreachable_key(task), _silent_poll_key(task), _silent_log_key(task)])


def unreachable_since(task):
    """ISO time of the first failed contact with the node, or None."""
    return cache.get(_unreachable_key(task))


# Fork (UX-51): a node that stopped reporting on a task, as its editors and the log see it
SILENT_NOTICE_SECONDS = 600
SILENT_POLL_SECONDS = 60
SILENT_LOG_SECONDS = 3600


def _silent_poll_key(task):
    return 'node-silent-poll:{}'.format(task.id)


def _silent_log_key(task):
    return 'node-silent-log:{}'.format(task.id)


def silent_since(task):
    """
    Fork (UX-51). Read-only. The ISO time since which the node has not reported on a queued or
    running Tapis-backed task, once that is at least ``SILENT_NOTICE_SECONDS`` ago; else None
    (flag off, another node, no node task yet, an ended task or one being removed, a short blip).
    """
    if not (lifecycle_v2() and is_tapis_task(task) and task.uuid) or task.pending_action == pending_actions.REMOVE:
        return None
    if task.status not in (status_codes.QUEUED, status_codes.RUNNING):
        return None
    since = unreachable_since(task)
    started = parse_datetime(since) if isinstance(since, str) else None
    if started is None or (timezone.now() - started).total_seconds() < SILENT_NOTICE_SECONDS:
        return None
    return since


def slow_silent_poll(task):
    """Fork (UX-51): once the node is silent past the notice threshold, poll at most once per SILENT_POLL_SECONDS."""
    if silent_since(task):
        cache.set(_silent_poll_key(task), 1, SILENT_POLL_SECONDS)


def log_poll_failure(task, error=None):
    """
    Fork (UX-51): whether to log a connection error. A failed poll (``poll_task_info`` marks it
    ``from_poll``) of a Tapis-backed task whose node does not report (flag on) is logged the first
    time, then at most once per SILENT_LOG_SECONDS. Every other error is logged.
    """
    if not getattr(error, 'from_poll', False):
        return True
    if not (lifecycle_v2() and is_tapis_task(task)) or not unreachable_since(task):
        return True
    return bool(cache.add(_silent_log_key(task), 1, SILENT_LOG_SECONDS))


def job_confirmed_not_found(task):
    """
    True when the node reported that Tapis has no such job: the last status the node reported
    (fresh or stale; a job that does not exist does not come back) is ``NOT_FOUND``. A node
    that does not send it, a miss in the cache, or a status that says anything else is "not
    confirmed". A 404 or an error answer from the node itself is never this.
    """
    from app.services import tapis_jobs
    entry = tapis_jobs.get_status(task.id)
    raw = entry.get('tapis_status') if entry else None
    return isinstance(raw, str) and raw.strip().upper() == NOT_FOUND_STATUS


def outage_hold(task):
    """
    The task's processing node is offline (flag on). Returns True when the task is held as it
    is: a Tapis-backed task with a node task, queued or running. Nothing is cleared and nothing
    is failed. A running task is shown as unreachable since ``unreachable_since``. A queued task
    is not held (False: the caller sends it again) only when the node confirmed that Tapis has no
    such job. Everything else, including a task with no stored job ID (legacy) and a status that
    cannot be confirmed, is held for staff (D9).
    """
    if not (lifecycle_v2() and is_tapis_task(task) and task.uuid):
        return False
    if task.status not in (status_codes.QUEUED, status_codes.RUNNING):
        return False
    if task.status == status_codes.QUEUED and job_confirmed_not_found(task):
        return False
    note_unreachable(task)
    return True


# -- restart refused by the node (task lifecycle, flag on) ---------------------------------

# The first ODM pipeline stage: a restart from it is a full rerun, not a resume.
FIRST_STAGE = 'dataset'

def hold_refused_restart(task, error):
    """
    The node refused a restart of a Tapis-backed task (flag on). Returns True when the task is
    held: with a ``rerun-from`` stage the node task and the options are kept and the reason is
    shown, instead of starting a full run (spec section F). An answer that names the owner
    (``not_owner``) leads to the sign-in state, as a declined request does. Returns False when
    the restart has no stage, or starts from the first stage (``dataset``), which reruns
    everything: the caller starts a new run, as before. ClusterODX refuses every restart of a
    task that never reached a worker, so holding those would leave no way to run it again.
    """
    if not (lifecycle_v2() and is_tapis_task(task)):
        return False
    if '(not_owner)' in str(error):
        hold_for_login(task, pending_actions.RESTART)
        return True
    stages = [o.get('value') for o in (task.options or []) if isinstance(o, dict) and o.get('name') == 'rerun-from']
    if not stages or stages[0] == FIRST_STAGE:
        return False
    logger.warning("{} was not restarted from {}: {}".format(task, stages[0], error))
    save_fields(task, clear_pending=pending_actions.RESTART,
                last_error=gettext('Lonestar6 will not resume from %(stage)s: %(reason)s. '
                                   'Restart from the beginning to rerun everything.')
                % {'stage': stages[0], 'reason': str(error)})
    return True


# -- staff clear (task lifecycle, D11) ------------------------------------------------------

STAFF_CLEAR_CANCEL = 'cancel_not_confirmed'
STAFF_CLEAR_SUBMISSION = 'submission_unconfirmed'
STAFF_CLEAR_UNREACHABLE = 'node_unreachable'
STAFF_CLEAR_BUSY = 'busy'  # a worker is processing the task right now

# worker/tasks.py process_task: the lock key, and the age after which it treats a lock as expired
WORKER_LOCK_KEY = 'task_lock_{}'
WORKER_LOCK_SECONDS = 30


def _take_worker_lock(task):
    """
    Takes the worker's lock on the task, as ``process_task`` does, so that no tick processes
    the task while staff clear it. Returns True when taken, False when a worker holds it (a tick
    that read the row before the clear would write its poll over it), None when Redis cannot be
    reached (the clear goes ahead, as the worker itself does without Redis).
    """
    try:
        from worker.tasks import redis_client
        previous = redis_client.getset(WORKER_LOCK_KEY.format(task.id), time.time())
    except Exception:
        return None
    if previous is None:
        return True
    try:
        return time.time() - float(previous) > WORKER_LOCK_SECONDS
    except (TypeError, ValueError):
        return True


def _release_worker_lock(task):
    try:
        from worker.tasks import redis_client
        redis_client.delete(WORKER_LOCK_KEY.format(task.id))
    except Exception:
        pass


def staff_clear_reason(task):
    """
    Read-only. Why staff may clear this Tapis-backed task, or None:

    * ``submission_unconfirmed``: the create got no usable answer (``create_unconfirmed_at``),
      so a job may exist that WebODM has no id for;
    * ``cancel_not_confirmed``: a cancel is pending and the bound has passed (``cancel_view``);
    * ``node_unreachable``: a queued or running task whose node has not answered since
      ``unreachable_since`` (an outage hold, or failed polls).

    A finished, failed or canceled task, and a task being removed, has nothing to clear.
    """
    if not is_tapis_task(task) or task.status in _TERMINAL or task.pending_action == pending_actions.REMOVE:
        return None
    if task.create_unconfirmed_at is not None and not task.uuid:
        return STAFF_CLEAR_SUBMISSION
    view = cancel_view(task)
    if view is not None and view['state'] == CANCEL_NOT_CONFIRMED:
        return STAFF_CLEAR_CANCEL
    if task.uuid and task.status in (status_codes.QUEUED, status_codes.RUNNING) and unreachable_since(task):
        return STAFF_CLEAR_UNREACHABLE
    return None


def staff_clear(task, user):
    """
    Ends a held task as CANCELED, once staff have checked the job in Tapis (D11). Re-reads the
    row under a lock and returns the reason it cleared, None when there is nothing to clear, or
    ``STAFF_CLEAR_BUSY`` when a worker is processing the task (try again shortly). The worker's
    task lock is held during the clear, so no tick writes over it.

    The task gets status CANCELED and ``last_error`` "Canceled by staff. Check job <id> in Tapis."
    (the job ID is stripped for users who may not see it). The submission hold and the attempt
    counter are reset, so the user can restart it; ``cancel_requested_at`` is kept for the record.
    A pending cancel, restart or resume is dropped, and the cached Tapis status is forgotten (the
    task is no longer polled, so it would keep showing the last state). One Django admin log entry (``LogEntry``,
    "Recent actions") records who cleared what (Q10).
    """
    locked = _take_worker_lock(task)
    if locked is False:
        return STAFF_CLEAR_BUSY
    try:
        return _staff_clear(task, user)
    finally:
        if locked:
            _release_worker_lock(task)


def _staff_clear(task, user):
    from django.contrib.admin.models import LogEntry, CHANGE
    from django.contrib.contenttypes.models import ContentType

    with transaction.atomic():
        row = type(task).objects.select_for_update(of=('self', )).select_related('processing_node').get(pk=task.pk)
        reason = staff_clear_reason(row)
        if reason is None:
            return None
        job_id = row.tapis_job_id
        old_status = row.status
        if job_id:
            message = gettext('Canceled by staff. Check job %(id)s in Tapis.') % {'id': job_id}
        else:
            message = gettext('Canceled by staff.')
        fields = {'status': status_codes.CANCELED, 'last_error': message, 'needs_tapis_login': False,
                  'create_unconfirmed_at': None, 'create_attempts': None}
        for name, value in fields.items():
            setattr(row, name, value)
        update = list(fields)
        if row.pending_action is not None:
            row.pending_action = None
            update.append('pending_action')
        row.save(update_fields=update)

        LogEntry.objects.log_action(
            user_id=user.pk,
            content_type_id=ContentType.objects.get_for_model(type(row)).pk,
            object_id=str(row.pk),
            object_repr=str(row)[:200],
            action_flag=CHANGE,
            change_message="Staff clear ({}): status {} changed to canceled. Tapis job: {}.".format(
                reason, old_status, job_id or "not known"))

    for name in update:
        setattr(task, name, getattr(row, name))
    from app.services import tapis_jobs
    tapis_jobs.clear_status(task.id)  # the last polled state ("running") would contradict "Canceled by staff"
    cache.delete(_outcome_key(task))
    clear_unreachable(task)
    cache.delete(_create_retry_key(task))
    _create_retry_after.pop(task.pk, None)
    logger.warning("{} was cleared by staff user {} ({})".format(task, user.pk, reason))
    return reason
