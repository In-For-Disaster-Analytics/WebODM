"""
Fork module (WS0.5 / WS0.6, task lifecycle): the Tapis job of a task.

Holds four small pieces the task lifecycle builds on:

* the job ID store: ``Task.tapis_job_id``, written once, with ``update_fields`` only;
* status parsing: a node's Tapis status string to a display state;
* a display cache of the last status the node reported, with a TTL;
* the create-attempt counter kept in ``Task.create_attempts`` (database, not cache).

It reads only what the processing node (ClusterODX) reports and never calls Tapis. A node
that does not send the status fields is a node without the capability: ``parse_node_status``
answers ``None`` and callers show "status not available". Nothing here changes a task's
state: a failed read keeps the last known status and marks it stale.
"""
import logging
import re
import time
from collections import namedtuple
from datetime import datetime, timezone as dt_timezone

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from app.models import Task

logger = logging.getLogger('app.logger')

# --- Display states ---------------------------------------------------------------------

STATE_PREPARING = 'preparing'      # PENDING .. SUBMITTING_JOB
STATE_QUEUED = 'queued'
STATE_RUNNING = 'running'
STATE_ARCHIVING = 'archiving'
STATE_BLOCKED = 'blocked'          # transient, shown as active
STATE_FINISHED = 'finished'        # terminal
STATE_CANCELLED = 'cancelled'      # terminal
STATE_FAILED = 'failed'            # terminal
STATE_UNCONFIRMED = 'unconfirmed'  # the node could not confirm the submission
STATE_UNKNOWN = 'unknown'          # any other string, including PAUSED (undocumented); raw text kept
STATE_NOT_CHECKED = 'not_checked'  # the node has not read the status yet (null)

TERMINAL_STATES = frozenset([STATE_FINISHED, STATE_CANCELLED, STATE_FAILED])

UNCONFIRMED = 'UNCONFIRMED'

_STATE_BY_STATUS = {
    'PENDING': STATE_PREPARING,
    'PROCESSING_INPUTS': STATE_PREPARING,
    'STAGING_INPUTS': STATE_PREPARING,
    'STAGING_JOB': STATE_PREPARING,
    'SUBMITTING_JOB': STATE_PREPARING,
    'QUEUED': STATE_QUEUED,
    'RUNNING': STATE_RUNNING,
    'ARCHIVING': STATE_ARCHIVING,
    'BLOCKED': STATE_BLOCKED,
    'FINISHED': STATE_FINISHED,
    'CANCELLED': STATE_CANCELLED,
    'FAILED': STATE_FAILED,
    UNCONFIRMED: STATE_UNCONFIRMED,
}

# What the node reports for the job, as parsed from /task/<uuid>/info or /task/<uuid>/tapis.
# raw: the status text as sent (None when not read yet); state: one of STATE_*;
# terminal: True only for FINISHED, CANCELLED and FAILED; status_at: aware datetime or None.
TapisStatus = namedtuple('TapisStatus', 'raw state terminal status_at')


def parse_status(raw):
    """
    Maps a Tapis status string to a ``(state, terminal)`` pair. Only the three terminal
    names are terminal; anything not listed (BLOCKED, PAUSED, a new Tapis status) is
    active or unknown, never terminal. Matching ignores case and surrounding spaces.
    """
    if not isinstance(raw, str) or not raw.strip():
        return STATE_NOT_CHECKED, False
    state = _STATE_BY_STATUS.get(raw.strip().upper(), STATE_UNKNOWN)
    return state, state in TERMINAL_STATES


def _from_epoch_ms(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(value / 1000.0, tz=dt_timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def node_reports_status(payload):
    """True when a node answer carries the status field, i.e. the node has the capability."""
    return isinstance(payload, dict) and 'tapisStatus' in payload


def parse_node_status(payload):
    """
    Reads ``tapisStatus`` and ``tapisStatusAt`` from a node answer (/info or /tapis).

    Returns None when the node does not send ``tapisStatus`` ("status not available").
    A ``tapisStatus`` of null returns state ``not_checked``. An unrecognised string keeps
    its raw text with state ``unknown``.
    """
    if not node_reports_status(payload):
        return None
    raw = payload.get('tapisStatus')
    if isinstance(raw, str):
        raw = raw.strip() or None
    else:
        raw = None
    state, terminal = parse_status(raw)
    return TapisStatus(raw, state, terminal, _from_epoch_ms(payload.get('tapisStatusAt')))


# --- Job ID store (A) -------------------------------------------------------------------

_JOB_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')


def valid_job_id(value):
    """True for a plausible Tapis job ID: a string of at most 64 safe characters."""
    return isinstance(value, str) and bool(_JOB_ID_RE.match(value.strip()))


def extract_job_id(reply):
    """
    The job ID from a ``/task/<uuid>/tapis`` answer, or None for a missing, empty or invalid
    ID, an error body, or a failed call (``get_task_tapis_job`` answers None then).
    """
    if not isinstance(reply, dict) or reply.get('error'):
        return None
    job_id = reply.get('tapisJobId')
    if not valid_job_id(job_id):
        return None
    return job_id.strip()


def store_job_id(task, reply):
    """
    Records ``Task.tapis_job_id`` from a node's ``/tapis`` answer and returns the ID now
    stored, or None when the task still has none. Idempotent (G10): the write only happens
    while the column is empty, so a second call never changes a stored ID, and it is a
    single ``UPDATE`` of that one column (never a full save). Callers retry on None.
    """
    job_id = extract_job_id(reply)
    if job_id is not None:
        updated = Task.objects.filter(pk=task.pk).filter(
            Q(tapis_job_id__isnull=True) | Q(tapis_job_id='')).update(tapis_job_id=job_id)
        if updated:
            task.tapis_job_id = job_id
            return job_id
    stored = Task.objects.filter(pk=task.pk).values_list('tapis_job_id', flat=True).first()
    if stored and job_id and stored != job_id:
        logger.warning("Task {} keeps stored Tapis job {}; the node now reports a different job".format(task.pk, stored))
    task.tapis_job_id = stored or None
    return task.tapis_job_id


# --- Display cache (B) ------------------------------------------------------------------

def _cache_key(task_id):
    return 'app:task-tapis-status:{}'.format(task_id)


def status_ttl():
    return max(1, int(getattr(settings, 'WO_TASK_STATUS_TTL_SECONDS', 600)))


def _iso(value):
    return value.isoformat() if value else None


def record_status(task_id, payload, now=None):
    """
    Stores the status a node reported, for display, for ``WO_TASK_STATUS_TTL_SECONDS``.

    ``payload`` is a node answer (/info or /tapis). Returns the cached entry, or None when
    the node does not send the status fields (nothing is cached then, so the display reads
    "status not available"). A null status is cached as ``not_checked`` with the check time.
    Keys of the entry: tapis_status (raw text or None), tapis_state, tapis_terminal,
    tapis_status_at (ISO text or None), tapis_queue, tapis_submitted_at (ISO text or None),
    tapis_last_checked_at (ISO text), stale (False), expires_at (epoch seconds).
    """
    parsed = parse_node_status(payload)
    if parsed is None:
        return None
    now = now or timezone.now()
    queue, submitted = _queue_and_submitted(payload)
    # /info carries neither; they come from the job details kept from /tapis (record_job_details)
    details = cache.get(_details_key(task_id)) or {}
    entry = {
        'tapis_status': parsed.raw,
        'tapis_state': parsed.state,
        'tapis_terminal': parsed.terminal,
        'tapis_status_at': _iso(parsed.status_at),
        'tapis_queue': queue or details.get('tapis_queue'),
        'tapis_submitted_at': submitted or details.get('tapis_submitted_at'),
        'tapis_last_checked_at': _iso(now),
        'stale': False,
        'expires_at': time.time() + status_ttl(),
    }
    cache.set(_cache_key(task_id), entry, status_ttl())
    return entry


def get_status(task_id):
    """The cached entry, or None on a miss ("not yet checked", not an error)."""
    entry = cache.get(_cache_key(task_id))
    return entry if isinstance(entry, dict) else None


def record_poll_failure(task_id):
    """
    A status read failed (401, 403, 404, 500, timeout, network error, an error body).
    Keeps the last known status and its times, marks the entry stale, and does not extend
    its lifetime. Never touches the task (G4). Returns the entry, or None if nothing is cached.
    """
    entry = get_status(task_id)
    if entry is None:
        return None
    remaining = int(entry.get('expires_at', 0) - time.time())
    if remaining <= 0:
        return None
    entry = dict(entry, stale=True)
    cache.set(_cache_key(task_id), entry, remaining)
    return entry


def clear_status(task_id):
    """Forgets the cached status and job details (a restart or resume starts a new job)."""
    cache.delete(_cache_key(task_id))
    cache.delete(_details_key(task_id))


# The queue and submit time of a job do not change while it exists, so they are kept longer
# than the status, and /tapis is asked again only while they are unknown.
JOB_DETAILS_TTL = 7 * 24 * 3600


def _details_key(task_id):
    return 'app:task-tapis-job-details:{}'.format(task_id)


def _queue_and_submitted(payload):
    if not isinstance(payload, dict):
        return None, None
    queue = payload.get('queue')
    submitted = payload.get('submittedAt')
    if isinstance(submitted, (int, float)) and not isinstance(submitted, bool):
        submitted = _iso(_from_epoch_ms(submitted))
    return (queue if isinstance(queue, str) and queue else None,
            submitted if isinstance(submitted, str) and submitted else None)


def record_job_details(task_id, reply):
    """
    Keeps the queue and submit time from a /tapis answer. Returns the details, or None when
    there was no answer (nothing is kept, so the next lookup asks again). An answer without
    them is kept as known-empty, so a node that never reports them is not asked every poll.
    """
    if not isinstance(reply, dict):
        return None
    queue, submitted = _queue_and_submitted(reply)
    details = {'tapis_queue': queue, 'tapis_submitted_at': submitted}
    cache.set(_details_key(task_id), details, JOB_DETAILS_TTL)
    return details


def job_details_known(task_id):
    return cache.get(_details_key(task_id)) is not None


# --- Create attempts (E) ----------------------------------------------------------------

def get_create_attempts(task):
    """Create attempts recorded in the database (a null column counts as 0)."""
    value = Task.objects.filter(pk=task.pk).values_list('create_attempts', flat=True).first()
    task.create_attempts = value
    return value or 0


def increment_create_attempts(task):
    """
    Adds one attempt and returns the new count. The row is locked for the read and write, so
    two concurrent callers get different counts. Writes only ``create_attempts``.
    """
    with transaction.atomic():
        current = Task.objects.select_for_update().filter(pk=task.pk).values_list('create_attempts', flat=True).first()
        new_value = (current or 0) + 1
        Task.objects.filter(pk=task.pk).update(create_attempts=new_value)
    task.create_attempts = new_value
    return new_value


def reset_create_attempts(task):
    """Clears the counter (back to null, as for a task never submitted)."""
    Task.objects.filter(pk=task.pk).update(create_attempts=None)
    task.create_attempts = None


# The submission could not be confirmed (Fork, UX-34, spec section E): the create request got no
# usable answer, so a Tapis job may exist that WebODM has no id for. ``Task.create_unconfirmed_at``
# holds the task: the loop never submits it again while the column is set.

def mark_create_unconfirmed(task):
    """Holds the task as UNCONFIRMED: no second submit while the first may exist. Writes only that column."""
    now = timezone.now()
    Task.objects.filter(pk=task.pk).update(create_unconfirmed_at=now)
    task.create_unconfirmed_at = now


def is_create_unconfirmed(task):
    """True while the task is held as UNCONFIRMED (read from the database)."""
    return Task.objects.filter(pk=task.pk, create_unconfirmed_at__isnull=False).exists()
