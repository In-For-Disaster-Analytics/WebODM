"""Who may send non-GET requests to a task's nested API routes (fork, UX-02).

`TaskNestedView.get_and_check_task` lets anyone read a public task. Without
this module, the same check also let anyone (signed in or not) call the
task's POST/PATCH/DELETE routes. `check_task_write_access` runs after that
check, and decides by route:

- EDIT (the default): the caller needs `change_project` on the task's project.
- VIEW: anyone who can view the task. For routes that only produce a download
  or a preview. Callers without edit rights are rate-limited.
- PUBLIC_EDIT: anyone, when the task or its project allows public edits
  ("Allow edits" in Share); otherwise `change_project`. For map overlays and
  the saved 3D view.

Routes are listed here by dotted class name, so upstream files need no edits.
A fork-owned view may instead set a `write_access` class attribute.
`app/tests/test_task_write_access.py` lists every nested route with non-GET
methods, so a new route has to be classified on purpose.
"""
from rest_framework import exceptions
from rest_framework.permissions import SAFE_METHODS
from rest_framework.throttling import UserRateThrottle

from .common import check_project_perms

EDIT = 'edit'
VIEW = 'view'
PUBLIC_EDIT = 'public_edit'

VIEW_ROUTES = frozenset((
    'app.api.overlays.TaskOverlayConvert',  # converts an upload for display; stores nothing
    'app.api.splats.TaskSplatsDownload',
    'app.api.tiler.Export',
    'coreplugins.contours.api.TaskContoursGenerate',
    'coreplugins.editshortlinks.api.GetShortLink',
    'coreplugins.lightning.api.GetTaskSize',
    'coreplugins.measure.api.TaskVolume',
    'coreplugins.objdetect.api.TaskObjDetect',
    'coreplugins.shortlinks.api.GetShortLink',
))

PUBLIC_EDIT_ROUTES = frozenset((
    'app.api.overlays.TaskOverlay',
    'app.api.overlays.TaskOverlaysSync',
    'app.api.potree.CameraView',
    'app.api.potree.Scene',
))


class TaskViewWriteThrottle(UserRateThrottle):
    """Per user, or per client address when signed out."""
    scope = 'task_view_write'
    rate = '30/min'


def route_name(view):
    cls = type(view)
    return '{}.{}'.format(cls.__module__, cls.__qualname__)


def write_access(view):
    declared = getattr(view, 'write_access', None)
    if declared:
        return declared
    name = route_name(view)
    if name in VIEW_ROUTES:
        return VIEW
    if name in PUBLIC_EDIT_ROUTES:
        return PUBLIC_EDIT
    return EDIT


def check_task_write_access(view, request, task):
    if request.method in SAFE_METHODS:
        return

    access = write_access(view)
    if access == VIEW:
        if not request.user.has_perm('change_project', task.project):
            throttle = TaskViewWriteThrottle()
            if not throttle.allow_request(request, view):
                raise exceptions.Throttled(throttle.wait())
        return
    if access == PUBLIC_EDIT and not task.check_public_edit():
        return

    check_project_perms(request, task.project, perms=('change_project',))
