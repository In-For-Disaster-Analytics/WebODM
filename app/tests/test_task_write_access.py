"""Write access on nested task routes (fork, UX-02; UI/UX plan WS0.1, SEC-2)."""
import glob
import importlib
import inspect
import os

from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.test import override_settings
from guardian.shortcuts import assign_perm
from rest_framework import exceptions
from rest_framework.request import Request
from rest_framework.test import APIClient, APIRequestFactory

from app.api import task_write_access as twa
from app.api.tasks import TaskNestedView
from app.models import Project, Task
from app.tests.classes import BootTestCase

WRITE_METHODS = ('post', 'put', 'patch', 'delete')

# Every nested task route with a non-GET method, and who may call it.
# A new route fails test_every_write_route_is_classified until it is added
# here and, if it is not EDIT, to app/api/task_write_access.py.
EXPECTED = {
    'app.api.media.TaskMediaManage': twa.EDIT,
    'app.api.media.TaskMediaUpload': twa.EDIT,
    'app.api.overlays.TaskOverlay': twa.PUBLIC_EDIT,
    'app.api.overlays.TaskOverlayConvert': twa.VIEW,
    'app.api.overlays.TaskOverlaysSync': twa.PUBLIC_EDIT,
    'app.api.potree.CameraView': twa.PUBLIC_EDIT,
    'app.api.potree.Scene': twa.PUBLIC_EDIT,
    'app.api.splats.TaskSplatsDownload': twa.VIEW,
    'app.api.splats.TaskSplatsRunAction': twa.EDIT,
    'app.api.splats.TaskSplatsRunActivate': twa.EDIT,
    'app.api.splats.TaskSplatsRunCancel': twa.EDIT,
    'app.api.splats.TaskSplatsRunDelete': twa.EDIT,
    'app.api.splats.TaskSplatsRunPin': twa.EDIT,
    'app.api.splats.TaskSplatsRunSync': twa.EDIT,
    'app.api.splats.TaskSplatsRuns': twa.EDIT,
    'app.api.splats.TaskSplatsUpload': twa.EDIT,
    'app.api.splats.TaskSplatsVersionAction': twa.EDIT,
    'app.api.terrain.TaskTerrain': twa.EDIT,
    'app.api.tiler.Export': twa.VIEW,
    'coreplugins.cesiumion.api_views.ClearErrorsTaskView': twa.EDIT,
    'coreplugins.cesiumion.api_views.RefreshIonTaskView': twa.EDIT,
    'coreplugins.cesiumion.api_views.ShareTaskView': twa.EDIT,
    'coreplugins.ckan.api_views.ChatConfirmView': twa.EDIT,
    'coreplugins.ckan.api_views.ChatMessageView': twa.EDIT,
    'coreplugins.ckan.api_views.ChatStartView': twa.EDIT,
    'coreplugins.contours.api.TaskContoursGenerate': twa.SIGNED_IN,
    'coreplugins.dronedb.api_views.CheckCredentialsTaskView': twa.EDIT,
    'coreplugins.dronedb.api_views.ImportDatasetTaskView': twa.EDIT,
    'coreplugins.dronedb.api_views.ShareTaskView': twa.EDIT,
    'coreplugins.dronedb.api_views.VerifyUrlTaskView': twa.EDIT,
    'coreplugins.editshortlinks.api.DeleteShortLink': twa.EDIT,
    'coreplugins.editshortlinks.api.EditShortLink': twa.EDIT,
    'coreplugins.editshortlinks.api.GetShortLink': twa.VIEW,
    'coreplugins.embeddings.api_views.TaskEmbedView': twa.EDIT,
    'coreplugins.embeddings.api_views.TaskLabelApplyView': twa.EDIT,
    'coreplugins.embeddings.api_views.TaskLabelClearView': twa.EDIT,
    'coreplugins.embeddings.api_views.TaskLabelView': twa.EDIT,
    'coreplugins.embeddings.api_views.TaskLabelsImportGeoJSONView': twa.EDIT,
    'coreplugins.embeddings.api_views.TaskPublishToSTACView': twa.EDIT,
    'coreplugins.embeddings.api_views.TaskRetractFromSTACView': twa.EDIT,
    'coreplugins.lightning.api.GetTaskSize': twa.VIEW,
    'coreplugins.lightning.api.ShareTask': twa.EDIT,
    'coreplugins.measure.api.TaskVolume': twa.VIEW,
    'coreplugins.objdetect.api.TaskObjDetect': twa.SIGNED_IN,
    'coreplugins.shortlinks.api.GetShortLink': twa.VIEW,
}

# Write methods that never load the task (they act on the caller's own
# plugin settings), so the task check cannot apply to them.
NO_TASK_LOOKUP = {
    'coreplugins.dronedb.api_views.CheckCredentialsTaskView',
    'coreplugins.dronedb.api_views.VerifyUrlTaskView',
}


def _import_route_modules():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    paths = glob.glob(os.path.join(root, 'app', 'api', '*.py')) + \
        glob.glob(os.path.join(root, 'coreplugins', '*', 'api*.py'))
    for path in sorted(paths):
        package = os.path.relpath(os.path.dirname(path), root).replace(os.sep, '.')
        module = os.path.splitext(os.path.basename(path))[0]
        if module != '__init__':
            importlib.import_module('{}.{}'.format(package, module))


def _subclasses(cls):
    for sub in cls.__subclasses__():
        yield sub
        yield from _subclasses(sub)


def _write_routes():
    _import_route_modules()
    routes = {}
    for cls in _subclasses(TaskNestedView):
        # Inherited handlers count: a route is classified by its own class name.
        methods = [m for m in WRITE_METHODS if hasattr(cls, m)]
        if methods:
            routes['{}.{}'.format(cls.__module__, cls.__qualname__)] = (cls, methods)
    return routes


class TestRouteInventory(BootTestCase):
    def test_every_write_route_is_classified(self):
        routes = _write_routes()
        self.assertEqual(sorted(routes), sorted(EXPECTED))
        for name, (cls, _) in routes.items():
            self.assertEqual(twa.write_access(cls()), EXPECTED[name], name)

    def test_tables_name_real_routes(self):
        routes = _write_routes()
        for name in twa.VIEW_ROUTES | twa.SIGNED_IN_ROUTES | twa.PUBLIC_EDIT_ROUTES:
            self.assertIn(name, routes)

    def test_write_methods_load_the_task_through_the_check(self):
        for name, (cls, methods) in _write_routes().items():
            if name in NO_TASK_LOOKUP:
                continue
            for method in methods:
                source = inspect.getsource(getattr(cls, method))
                self.assertIn('get_and_check_task(', source, '{}.{}'.format(name, method))


class _View:
    """Stands in for a route; write_access is read from the class attribute."""
    def __init__(self, access):
        self.write_access = access


class TestCheckTaskWriteAccess(BootTestCase):
    def setUp(self):
        self.owner = User.objects.get(username='testuser')
        self.viewer = User.objects.get(username='testuser2')
        project = Project.objects.get(owner=self.owner)
        assign_perm('view_project', self.viewer, project)
        self.task = Task.objects.create(project=project, name='Public task', public=True)
        self.factory = APIRequestFactory()

    def _request(self, method, user):
        request = Request(getattr(self.factory, method)('/'))
        request.user = user
        return request

    def _check(self, access, method, user):
        twa.check_task_write_access(_View(access), self._request(method, user), self.task)

    def test_reads_are_never_checked(self):
        for access in (twa.EDIT, twa.VIEW, twa.SIGNED_IN, twa.PUBLIC_EDIT):
            self._check(access, 'get', AnonymousUser())

    def test_edit_needs_change_project(self):
        self._check(twa.EDIT, 'post', self.owner)
        for user in (AnonymousUser(), self.viewer):
            with self.assertRaises(exceptions.NotFound):
                self._check(twa.EDIT, 'post', user)
            with self.assertRaises(exceptions.NotFound):
                self._check(twa.EDIT, 'delete', user)

    def test_public_edit_follows_allow_edits(self):
        with self.assertRaises(exceptions.NotFound):
            self._check(twa.PUBLIC_EDIT, 'post', AnonymousUser())
        self.task.public_edit = True
        self.task.save()
        self._check(twa.PUBLIC_EDIT, 'post', AnonymousUser())

    def test_view_routes_are_open_but_rate_limited(self):
        view = _View(twa.VIEW)
        request = self._request('post', self.viewer)
        key = twa.TaskViewWriteThrottle().get_cache_key(request, view)
        cache.delete(key)
        try:
            for _ in range(30):
                twa.check_task_write_access(view, self._request('post', self.viewer), self.task)
            with self.assertRaises(exceptions.Throttled):
                twa.check_task_write_access(view, self._request('post', self.viewer), self.task)
            # Editors are not limited.
            twa.check_task_write_access(view, self._request('post', self.owner), self.task)
        finally:
            cache.delete(key)

    def test_signed_in_routes_refuse_signed_out_callers(self):
        with self.assertRaises(exceptions.NotAuthenticated):
            self._check(twa.SIGNED_IN, 'post', AnonymousUser())

    def test_signed_in_routes_rate_limit_non_editors(self):
        view = _View(twa.SIGNED_IN)
        key = twa.TaskViewWriteThrottle().get_cache_key(self._request('post', self.viewer), view)
        cache.delete(key)
        try:
            for _ in range(30):
                twa.check_task_write_access(view, self._request('post', self.viewer), self.task)
            with self.assertRaises(exceptions.Throttled):
                twa.check_task_write_access(view, self._request('post', self.viewer), self.task)
            twa.check_task_write_access(view, self._request('post', self.owner), self.task)
        finally:
            cache.delete(key)

    @override_settings(REST_FRAMEWORK=dict(settings.REST_FRAMEWORK, NUM_PROXIES=1))
    def test_signed_out_address_ignores_a_forged_forwarded_for(self):
        # With WO_NUM_PROXIES=1 (the default) only the address WebODM's nginx
        # appended counts; whatever the caller sent before it does not.
        throttle = twa.TaskViewWriteThrottle()
        idents = {throttle.get_ident(Request(self.factory.post('/', HTTP_X_FORWARDED_FOR=forged + ', 10.0.0.5')))
                  for forged in ('1.1.1.1', '2.2.2.2, 3.3.3.3')}
        self.assertEqual(idents, {'10.0.0.5'})


class TestNestedRouteWiring(BootTestCase):
    """The check runs inside TaskNestedView.get_and_check_task. (The CKAN
    tests cover an EDIT route through the same path.)"""

    THROTTLE_KEY = 'throttle_task_view_write_127.0.0.1'

    def setUp(self):
        cache.delete(self.THROTTLE_KEY)

    def tearDown(self):
        cache.delete(self.THROTTLE_KEY)

    def test_signed_out_overlay_conversion_is_rate_limited(self):
        project = Project.objects.get(owner=User.objects.get(username='testuser'))
        task = Task.objects.create(project=project, name='Public task', public=True)
        url = '/api/projects/{}/tasks/{}/overlays/convert'.format(project.id, task.id)
        client = APIClient()

        for _ in range(30):
            # Past the access check: rejected only for the missing file.
            self.assertEqual(client.post(url).status_code, 400)
        self.assertEqual(client.post(url).status_code, 429)

    def test_signed_out_visitors_cannot_start_contours_or_detection(self):
        project = Project.objects.get(owner=User.objects.get(username='testuser'))
        task = Task.objects.create(project=project, name='Public task', public=True)
        client = APIClient()
        for route in ('contours/generate', 'detect'):
            plugin = 'contours' if route.startswith('contours') else 'objdetect'
            url = '/api/plugins/{}/task/{}/{}'.format(plugin, task.id, route)
            res = client.post(url, {'layer': 'DSM'})
            self.assertIn(res.status_code, (401, 403), url)
            self.assertEqual(res.data['detail'], 'Sign in to use this tool.', url)


class TestSignedInPluginAssets(BootTestCase):
    """Contours and object detection are not offered to signed-out visitors."""

    def test_tool_scripts_are_served_only_when_signed_in(self):
        from app.plugins import get_plugin_by_name
        from django.test import RequestFactory
        for name in ('contours', 'objdetect'):
            plugin = get_plugin_by_name(name, only_active=False)
            request = RequestFactory().get('/plugins/{}/main.js'.format(name))
            request.user = AnonymousUser()
            self.assertFalse(plugin.serve_public_assets(request), name)
            request.user = User.objects.get(username='testuser2')
            self.assertTrue(plugin.serve_public_assets(request), name)
