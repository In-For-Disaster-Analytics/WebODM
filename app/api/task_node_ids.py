"""Who is shown a task's processing-node identifiers (fork, UX-31).

A task carries the identifier its processing node gave it (`uuid`), the one of its
parent version (`parent_task_uuid`) and the one of the checkpoint it resumed from
(`resume_info.checkpoint_uuid`). `TaskSerializer` returns these only to users who
can change the task's project. Everyone else, anonymous visitors of a public task
included, gets `""` (the same value as a task that has no node task yet), and the
same identifiers are removed from the task's error text and console output.

The identifier can only come from the processing node's own answer, or from a copy
of an editable task: a request may set `uuid` only to `""` or to its current value.
"""

from django.conf import settings

NODE_ID_FIELDS = ('uuid', 'parent_task_uuid')

# Fork (UX-36): the Lonestar6 job of a task and its last reported status. Shown, read-only,
# only while WO_TASK_LIFECYCLE_V2 is on and only to users who pass `can_see_node_ids`.
TAPIS_JOB_FIELD = 'tapis_job_id'
TAPIS_STATUS_FIELDS = ('tapis_status', 'tapis_status_at', 'tapis_queue', 'tapis_submitted_at',
                       'tapis_last_checked_at', 'tapis_state', 'tapis_stale')
TAPIS_FIELDS = (TAPIS_JOB_FIELD,) + TAPIS_STATUS_FIELDS
HIDDEN_ORDERING_FIELDS = NODE_ID_FIELDS
# Fork (UX-51): since when the node has not reported on a queued or running task
NODE_SILENT_FIELD = 'node_silent_since'
REMOVED = '[hidden]'


def lifecycle_enabled():
    return bool(getattr(settings, 'WO_TASK_LIFECYCLE_V2', False))


def can_see_node_ids(request, project):
    """True when the requesting user may change the project. No request: False."""
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return False

    # A task list asks once per task; the answer is the same for the whole project.
    memo = getattr(request, '_node_id_access', None)
    if memo is None:
        memo = {}
        try:
            request._node_id_access = memo
        except AttributeError:
            pass
    key = project.pk
    if key not in memo:
        memo[key] = bool(user.has_perm('change_project', project))
    return memo[key]


def uuid_input_allowed(value, current=''):
    """A request may set the node task id only to '' or to the value it already has."""
    return value in ('', current)


def node_ids_of(task):
    """The node identifiers a task carries."""
    resume_info = task.resume_info if isinstance(task.resume_info, dict) else {}
    ids = [task.uuid, task.parent_task_uuid, resume_info.get('checkpoint_uuid'), task.tapis_job_id]  # fork (UX-36)
    return [i for i in ids if isinstance(i, str) and i]


def strip_node_ids(text, ids):
    """Remove the identifiers from free text."""
    if not isinstance(text, str):
        return text
    for node_id in ids:
        text = text.replace(node_id, REMOVED)
    return text


def hide_node_ids(data, task):
    """Blank the node identifiers in a serialized task, and remove them from its error text."""
    ids = node_ids_of(task)
    for name in NODE_ID_FIELDS:
        if name in data:
            data[name] = ''
    resume_info = data.get('resume_info')
    if isinstance(resume_info, dict) and 'checkpoint_uuid' in resume_info:
        data['resume_info'] = {k: v for k, v in resume_info.items() if k != 'checkpoint_uuid'}
    # Fork (UX-36): the Tapis job and status fields are never added for these users; remove
    # them should another path have added them.
    for name in TAPIS_FIELDS + (NODE_SILENT_FIELD,):
        data.pop(name, None)
    if 'last_error' in data:
        data['last_error'] = strip_node_ids(data['last_error'], ids)
    return data


def add_tapis_fields(data, task):
    """Fork (UX-36): add the cached Tapis status of a task to its serialized form (read only).

    Values come from the stored job ID and the display cache, never from a node call.
    `tapis_job_id` is present when a job ID is stored. No cache entry, or a node that does not
    report a status: the status keys are absent.
    """
    from app.services import tapis_jobs
    if task.tapis_job_id:
        data[TAPIS_JOB_FIELD] = task.tapis_job_id
    entry = tapis_jobs.get_status(task.pk)
    if entry is None:
        return data
    for name in ('tapis_status', 'tapis_status_at', 'tapis_queue', 'tapis_submitted_at',
                 'tapis_last_checked_at', 'tapis_state'):
        data[name] = entry.get(name)
    data['tapis_stale'] = bool(entry.get('stale'))
    return data


def add_node_silent_since(data, task):
    """Fork (UX-51): add `node_silent_since` (ISO time) when the node has not reported on a
    queued or running task for a while (see `node_requests.silent_since`); absent otherwise. For
    users who pass `can_see_node_ids`, with the lifecycle flag on. Read from the cache, never
    from a node.
    """
    from app.services import node_requests
    since = node_requests.silent_since(task)
    if since:
        data[NODE_SILENT_FIELD] = since
    return data


def add_staff_clear(data, task, request):
    """Fork (UX-36): for staff only, `staff_clear` names why the task may be cleared
    (submission_unconfirmed, cancel_not_confirmed or node_unreachable), or is None. Other users
    never get the key. Read from the database and the cache, never from a node.
    """
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated or not user.is_staff:
        return data
    from app.services import node_requests
    data['staff_clear'] = node_requests.staff_clear_reason(task)
    return data


def add_cancel_state(data, task, sees_ids):
    """Fork (UX-36): add the state of a pending cancel to a serialized task (read only).

    `cancel_state` is requested, declined, failed or not_confirmed; `cancel_reason` is the
    node's reason for a failed cancel (None otherwise). Both are absent when no cancel is
    pending. Every viewer gets them; users who cannot see node IDs get the reason with the
    node IDs removed. The state is read from the database and the outcome cache, never from a node.
    """
    from app.services import node_requests
    view = node_requests.cancel_view(task)
    if view is None:
        return data
    data['cancel_state'] = view['state']
    reason = view['reason']
    data['cancel_reason'] = reason if sees_ids else strip_node_ids(reason, node_ids_of(task))
    return data
