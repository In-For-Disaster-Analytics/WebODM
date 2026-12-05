from app.api.permissions import HasRequiredAllocation
import logging
import os
import re
import shutil
import tempfile

from django.core.exceptions import ObjectDoesNotExist, ValidationError as DjangoValidationError
from django.utils.translation import gettext_lazy as _
from rest_framework import status, exceptions, parsers
from rest_framework.response import Response
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.http import HttpResponse

from app import splats
from app.models import SplatRun
from app.services import opensplat
from app.api.tasks import TaskNestedView, flatten_files, download_file_stream, download_file_response
from worker.tasks import export_splats, process_splats, TestSafeAsyncResult
from .common import check_project_perms, get_asset_download_filename
from app.security import sanitize_filename
from webodm import settings

logger = logging.getLogger('app.logger')

MAX_SPLAT_FILE_SIZE = 128 * 1024 * 1024 * 1024  # 128 GB
SPLAT_EXTENSIONS = ('.ply', '.spz', '.splat', '.ksplat', '.sog', '.sogs', '.zip', '.rad')


class TaskSplatsDownload(TaskNestedView):
    def post(self, request, pk=None, project_pk=None):
        task = self.get_and_check_task(request, pk)

        try:
            image_size = int(request.data.get('image_size', 0))
        except ValueError:
            raise exceptions.ValidationError(detail=_("Invalid image size"))
        if image_size != 0 and image_size < 16:
            raise exceptions.ValidationError(detail=_("Invalid image size"))

        for asset in ('cameras.json', 'shots.geojson'):
            if asset not in task.available_assets:
                raise exceptions.ValidationError(detail=_("Task is missing %(asset)s") % {'asset': asset})

        celery_task_id = export_splats.delay(task.id, image_size=image_size).task_id

        return Response({
            'celery_task_id': celery_task_id
        }, status=status.HTTP_200_OK)

    def get(self, request, pk=None, project_pk=None, celery_task_id=""):
        task = self.get_and_check_task(request, pk)

        res = TestSafeAsyncResult(celery_task_id)
        if not res.ready():
            raise exceptions.NotFound(_("Export is not ready"))

        result = res.get()
        if not isinstance(result, dict) or result.get('error') is not None:
            raise exceptions.ValidationError(detail=(result or {}).get('error', _("Invalid export")))

        # Same directory that the export_splats worker task writes to
        export_dir = os.path.join(settings.MEDIA_TMP, "splats_export_{}".format(re.sub('[^0-9a-zA-Z-]+', '', celery_task_id)))
        if not os.path.isdir(export_dir):
            raise exceptions.NotFound(_("Export has expired, please generate a new one"))

        filename = request.query_params.get('filename', get_asset_download_filename(task, "training.zip"))

        return download_file_stream(request, splats.export_zip(export_dir), 'attachment',
                                    download_filename=filename)


class TaskSplatsUpload(TaskNestedView):
    permission_classes = (HasRequiredAllocation,)
    parser_classes = (parsers.MultiPartParser, parsers.FormParser)

    def post(self, request, pk=None, project_pk=None):
        task = self.get_and_check_task(request, pk)
        check_project_perms(request, task.project, perms=("change_project", ))

        if 'georeferenced_model.laz' not in task.available_assets:
            raise exceptions.ValidationError(detail=_("Cannot upload a splats model (task is missing a point cloud)"))

        files = flatten_files(request.FILES)
        if len(files) != 1:
            raise exceptions.ValidationError(detail=_("A single file must be uploaded"))
        file = files[0]

        name = file.name
        if name is None:
            raise exceptions.ValidationError(detail=_("Invalid filename"))
        safe_name = sanitize_filename(name)
        ext = os.path.splitext(safe_name)[1].lower()
        if ext not in SPLAT_EXTENSIONS:
            raise exceptions.ValidationError(detail=_("Invalid file type"))

        chunk_info = None
        chunk_index = request.data.get('dzchunkindex')
        uuid = request.data.get('dzuuid')
        total_chunk_count = request.data.get('dztotalchunkcount', None)
        if chunk_index is not None and uuid is not None and total_chunk_count is not None:
            byte_offset = request.data.get('dzchunkbyteoffset', 0)
            try:
                chunk_index = int(chunk_index)
                byte_offset = int(byte_offset)
                total_chunk_count = int(total_chunk_count)
            except ValueError:
                raise exceptions.ValidationError(detail="chunkIndex is not an int")

            chunk_info = {
                'uuid': re.sub('[^0-9a-zA-Z-]+', "", uuid),
                'chunk_index': chunk_index,
                'byte_offset': byte_offset,
                'total_chunk_count': total_chunk_count,
            }
            chunk_info['tmp_upload_file'] = os.path.join(settings.FILE_UPLOAD_TEMP_DIR, "{}.upload".format(chunk_info['uuid']))

        if chunk_info is not None:
            if os.path.isfile(chunk_info['tmp_upload_file']) and chunk_info['chunk_index'] == 0:
                os.unlink(chunk_info['tmp_upload_file'])

            with open(chunk_info['tmp_upload_file'], 'ab') as fd:
                fd.seek(chunk_info['byte_offset'])
                if isinstance(file, InMemoryUploadedFile):
                    for chunk in file.chunks():
                        fd.write(chunk)
                else:
                    with open(file.temporary_file_path(), 'rb') as f:
                        shutil.copyfileobj(f, fd)

            if chunk_info['chunk_index'] + 1 < chunk_info['total_chunk_count']:
                return Response({'success': True, 'partial': True}, status=status.HTTP_200_OK)

            uploaded_file = chunk_info['tmp_upload_file']
        else:
            uploaded_file = os.path.join(settings.FILE_UPLOAD_TEMP_DIR, "{}.upload".format(sanitize_filename(safe_name)))
            with open(uploaded_file, 'wb+') as fd:
                if isinstance(file, InMemoryUploadedFile):
                    for chunk in file.chunks():
                        fd.write(chunk)
                else:
                    with open(file.temporary_file_path(), 'rb') as f:
                        shutil.copyfileobj(f, fd)

        fsize = os.path.getsize(uploaded_file)
        if fsize > MAX_SPLAT_FILE_SIZE:
            os.unlink(uploaded_file)
            raise exceptions.ValidationError(detail=_("File exceeds maximum allowed size"))

        if ext == '.rad':
            # No processing needed: the file becomes a new, active version
            try:
                run = opensplat.install_uploaded_model(task, request.user, uploaded_file)
            except opensplat.OpenSplatError as e:
                return _opensplat_error_response(e)
            task.refresh_from_db()
            return Response({'success': True, 'celery_task_id': None,
                             'run': opensplat.run_status(run, True, task.active_splat_run_id)}, status=status.HTTP_200_OK)
        else:
            tmp_splats_file = tempfile.mktemp('_splats' + ext, dir=settings.MEDIA_TMP)
            shutil.move(uploaded_file, tmp_splats_file)

            celery_task_id = process_splats.delay(task.id, tmp_splats_file, request.user.id).task_id
            return Response({'success': True, 'celery_task_id': celery_task_id}, status=status.HTTP_200_OK)


def _opensplat_error_response(e):
    if isinstance(e, opensplat.SigninRequired):
        return Response({'detail': str(e), 'signin_required': True, 'signin_url': opensplat.signin_url()}, status=status.HTTP_401_UNAUTHORIZED)
    if isinstance(e, (opensplat.ActiveRunExists, opensplat.VersionUnavailable, opensplat.PinLimitReached)):
        return Response({'detail': str(e)}, status=status.HTTP_409_CONFLICT)
    return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)


class TaskSplatsVersionAction(TaskNestedView):
    """
    Editor mutations of one version (activate/pin/delete). Runs are always looked up through the
    task, so a run id from another task is a 404, never a cross-task write.
    """
    action = None

    def post(self, request, pk=None, project_pk=None, run_pk=None):
        task = self.get_and_check_task(request, pk)
        check_project_perms(request, task.project, perms=("change_project", ))
        try:
            run = task.splat_runs.select_related('task').get(pk=run_pk)
        except (ObjectDoesNotExist, DjangoValidationError):
            raise exceptions.NotFound()

        failed = []
        try:
            if self.action == 'activate':
                run = opensplat.activate_run(run)
            elif self.action == 'pin':
                pinned = str(request.data.get('pinned', '1')).lower() not in ('0', 'false', 'no', '')
                run = opensplat.pin_run(run, pinned)
            else:
                run, failed = opensplat.delete_run(run)
        except opensplat.OpenSplatError as e:
            return _opensplat_error_response(e)

        task.refresh_from_db()
        data = {'run': opensplat.run_status(run, run.user_id == request.user.id, task.active_splat_run_id),
                'active_run_id': str(task.active_splat_run_id) if task.active_splat_run_id else None}
        if failed:
            data['warning'] = _("The version was removed, but %(count)d of its files could not be deleted.") % {'count': len(failed)}
        return Response(data, status=status.HTTP_200_OK)


class TaskSplatsRunActivate(TaskSplatsVersionAction):
    action = 'activate'


class TaskSplatsRunDelete(TaskSplatsVersionAction):
    action = 'delete'


class TaskSplatsRunPin(TaskSplatsVersionAction):
    action = 'pin'


class TaskSplatsRunModel(TaskNestedView):
    """The trained PLY kept with a version, for anyone who can view the task. Uploads have none."""
    def get(self, request, pk=None, project_pk=None, run_pk=None):
        task = self.get_and_check_task(request, pk)
        try:
            run = task.splat_runs.get(pk=run_pk)
        except (ObjectDoesNotExist, DjangoValidationError):
            raise exceptions.NotFound()
        try:
            path, _size = opensplat.run_result_file(run)
            filename = get_asset_download_filename(task, "splats-{}.ply".format(str(run.id)[:8]))
            response = download_file_response(request, path, 'attachment', download_filename=filename)
        except opensplat.OpenSplatError as e:
            raise exceptions.NotFound(str(e))
        except OSError:
            raise exceptions.NotFound(_("The training output of this version is no longer available."))
        response['Content-Type'] = 'application/octet-stream'
        return response


class TaskSplatsRuns(TaskNestedView):
    """
    GET: latest LS6 training run for the task (sanitized). POST: start a new run.
    """
    def get_permissions(self):
        permissions = super().get_permissions()
        if self.request.method == 'POST':
            permissions.append(HasRequiredAllocation())
        return permissions

    def get(self, request, pk=None, project_pk=None):
        task = self.get_and_check_task(request, pk)
        active_id = task.active_splat_run_id
        if request.query_params.get('active') == '1':
            # Lightweight poll for the task card's training chip: the in-progress run, if any, and
            # the pointer. No adoption, no list, no file access.
            run = task.splat_runs.filter(state__in=SplatRun.ACTIVE_STATES).first()
            # The newest run, when idle and failed, so the chip can keep saying so until dismissed
            failed = None
            if not run:
                latest = task.splat_runs.exclude(state=SplatRun.REMOVED).first()
                failed = latest if latest and latest.state == SplatRun.FAILED else None
            return Response({
                'active_run_id': str(active_id) if active_id else None,
                'run': opensplat.run_status(run, run.user_id == request.user.id, active_id) if run else None,
                'failed_run': opensplat.run_status(failed, failed.user_id == request.user.id, active_id) if failed else None
            }, status=status.HTTP_200_OK)
        # A model converted before versions existed becomes the first version the first time
        # anyone looks at the list (attributed to the project owner, never to a viewer).
        try:
            if opensplat.adopt_legacy_model(task):
                task.refresh_from_db()
                active_id = task.active_splat_run_id
        except Exception:
            logger.exception("Cannot adopt the legacy splat model of task %s", task.id)
        run = task.splat_runs.exclude(state=SplatRun.REMOVED).first()
        enabled = opensplat.is_configured()
        return Response({
            'enabled': enabled,
            'node_sizes': opensplat.node_sizes(request.user) if enabled else [],
            'signin_url': opensplat.signin_url(),
            'active_run_id': str(active_id) if active_id else None,
            'presets': opensplat.PRESETS,
            'max_pinned': opensplat.MAX_PINNED,
            'keep_versions': opensplat.KEEP_VERSIONS,
            'would_remove': [str(run_id) for run_id in opensplat.retention_preview(task)],
            # WS1.7: what the next run removes when it leaves the current version active
            'would_remove_kept_active': [str(run_id) for run_id in opensplat.retention_preview(task, make_active=False)],
            'runs': [opensplat.run_status(r, r.user_id == request.user.id, active_id, with_output=True) for r in task.splat_runs.all()[:50]],
            'run': opensplat.run_status(run, run.user_id == request.user.id, active_id) if run else None
        }, status=status.HTTP_200_OK)

    def post(self, request, pk=None, project_pk=None):
        task = self.get_and_check_task(request, pk)
        check_project_perms(request, task.project, perms=("change_project", ))
        if not opensplat.is_configured():
            raise exceptions.NotFound()

        try:
            run = opensplat.create_run(task, request.user, request.data)
        except opensplat.OpenSplatError as e:
            return _opensplat_error_response(e)

        return Response({'run': opensplat.run_status(run, True)}, status=status.HTTP_201_CREATED)


class TaskSplatsRunAction(TaskNestedView):
    """
    Owner-only mutations of a single run (sync/cancel)
    """
    permission_classes = (HasRequiredAllocation,)
    action = None

    def post(self, request, pk=None, project_pk=None, run_pk=None):
        task = self.get_and_check_task(request, pk)
        check_project_perms(request, task.project, perms=("change_project", ))
        if not opensplat.is_configured():
            raise exceptions.NotFound()

        try:
            run = task.splat_runs.select_related('user', 'task').get(pk=run_pk)
        except (ObjectDoesNotExist, DjangoValidationError):
            raise exceptions.NotFound()

        if run.user_id != request.user.id:
            raise exceptions.PermissionDenied(_("Only the user who started this run can do this."))

        try:
            run = opensplat.sync_run(run) if self.action == 'sync' else opensplat.cancel_run(run)
        except opensplat.OpenSplatError as e:
            return _opensplat_error_response(e)

        if run.state == SplatRun.READY:
            task.refresh_from_db()

        return Response({'run': opensplat.run_status(run, True)}, status=status.HTTP_200_OK)


class TaskSplatsRunSync(TaskSplatsRunAction):
    action = 'sync'


class TaskSplatsRunCancel(TaskSplatsRunAction):
    action = 'cancel'


class TaskSplatsRunOutput(TaskNestedView):
    """Read-only, task-scoped console. Never writes the photogrammetry log."""
    def get(self, request, pk=None, project_pk=None, run_pk=None):
        task = self.get_and_check_task(request, pk)
        try:
            run = task.splat_runs.select_related('user').get(pk=run_pk)
        except (ObjectDoesNotExist, DjangoValidationError):
            raise exceptions.NotFound()
        if run.user_id != request.user.id:
            raise exceptions.PermissionDenied(_("Only the user who started this run can read its logs."))
        try:
            line = int(request.query_params.get('line', '0'))
            if not 0 <= line <= 10000000:
                raise ValueError()
        except (TypeError, ValueError):
            raise exceptions.ValidationError(_("Invalid log cursor"))
        try:
            if request.query_params.get('download') == '1':
                text = opensplat.download_run_log(run)
                response = HttpResponse(text, content_type='text/plain; charset=utf-8')
                response['Content-Disposition'] = 'attachment; filename="nodesplat-{}.txt"'.format(run.id)
                response['Cache-Control'] = 'private, no-store'
                return response
            data = opensplat.run_output(run, line)
        except opensplat.OpenSplatError as e:
            return _opensplat_error_response(e)
        return Response(data)
