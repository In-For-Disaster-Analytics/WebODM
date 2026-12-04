from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from app.models import Task
from app.plugins import MountPoint, PluginBase

from . import strings
from .api_views import ApplyView, CandidatesView, CropView, DraftView, ExportView, FootprintsView, HeightView, StateView, SurveyPreviewView


class Plugin(PluginBase):
    def include_js_files(self):
        return ['load_buttons.js']

    def app_mount_points(self):
        plugin = self

        @login_required
        def workspace(request, pk):
            task = get_object_or_404(Task.objects.select_related('project'), pk=pk)
            # Fork (UX-28, nav-4): a plain Django view answers 404 itself; the DRF NotFound
            # that check_project_perms raises would be a 500 here
            if not request.user.has_perm('view_project', task.project):
                raise Http404()
            return render(request, plugin.template_path('workspace.html'), {
                'title': 'Guided GCPs',
                'task_id': str(task.id),
                'gcp_config': strings.workspace_config(),
            })

        def load_buttons(request):
            return render(request, plugin.template_path('load_buttons.js'), content_type='text/javascript')

        return [
            MountPoint(r'task/(?P<pk>[^/.]+)/$', workspace),
            MountPoint(r'load_buttons.js$', load_buttons),
        ]

    def api_mount_points(self):
        root = r'task/(?P<pk>[^/.]+)/'
        return [
            MountPoint(root + r'state$', StateView.as_view()),
            MountPoint(root + r'survey-preview$', SurveyPreviewView.as_view()),
            MountPoint(root + r'candidates$', CandidatesView.as_view()),
            MountPoint(root + r'height$', HeightView.as_view()),
            MountPoint(root + r'footprints$', FootprintsView.as_view()),
            MountPoint(root + r'crop/(?P<filename>[^/]+)$', CropView.as_view()),
            MountPoint(root + r'draft$', DraftView.as_view()),
            MountPoint(root + r'export$', ExportView.as_view()),
            MountPoint(root + r'apply$', ApplyView.as_view()),
        ]
