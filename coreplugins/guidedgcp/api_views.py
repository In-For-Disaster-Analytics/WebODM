"""Private, task-scoped API for the Guided GCP editor."""

import hashlib
import json
import math
import os
import shutil
import stat
import tempfile
import uuid

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError as DjangoValidationError
from django.db import transaction
from django.http import HttpResponse
from rest_framework import exceptions, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from app.api.common import check_project_perms
from app.models import Task
from app.plugins.functions import get_plugins_persistent_path
from nodeodm import status_codes

from . import gcp_service


class DraftConflict(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = 'GCP draft changed; reload before continuing'


class CropThrottle(UserRateThrottle):
    scope = 'guidedgcp_crop'
    rate = '600/min'


class CandidateThrottle(UserRateThrottle):
    scope = 'guidedgcp_candidates'
    rate = '240/min'


def _draft_path(task):
    return get_plugins_persistent_path('guidedgcp', 'drafts', '{}.json'.format(task.id))


def _read_record(task):
    path = _draft_path(task)
    if not os.path.isfile(path):
        return {'revision': None, 'draft': {'crs': 'EPSG:4326', 'points': []}}
    with open(path, encoding='utf-8') as stream:
        record = json.load(stream)
    if not isinstance(record, dict) or not isinstance(record.get('draft'), dict):
        raise exceptions.APIException('GCP draft is invalid')
    return record


def _write_record(task, record):
    path = _draft_path(task)
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=directory, prefix='.draft-', delete=False) as stream:
            temporary = stream.name
            json.dump(record, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def _task(request, pk, write=False, lock=False):
    queryset = Task.objects.select_related('project')
    if lock:
        queryset = queryset.select_for_update()
    try:
        task = queryset.get(pk=pk)
    except (ObjectDoesNotExist, DjangoValidationError, ValueError):
        raise exceptions.NotFound()
    check_project_perms(request, task.project, ('change_project',) if write else ('view_project',))
    return task


def _revision_record(task, revision):
    record = _read_record(task)
    if not revision or record.get('revision') != revision:
        raise DraftConflict()
    return record


def _source_task(task):
    """The task whose saved draft was applied to `task` as a copy, or None.

    Nothing on the copy records where it came from, so look through the saved drafts for
    the one whose applied_task_id is this task. A source in another project is ignored.
    """
    directory = os.path.dirname(_draft_path(task))
    needle = '"{}"'.format(task.id)
    try:
        names = os.listdir(directory)
    except OSError:
        return None
    for name in names:
        source_id, extension = os.path.splitext(name)
        if extension != '.json' or source_id == str(task.id):
            continue
        try:
            with open(os.path.join(directory, name), encoding='utf-8') as stream:
                text = stream.read()
            if needle not in text or json.loads(text).get('applied_task_id') != str(task.id):
                continue
            return Task.objects.filter(pk=source_id, project=task.project).first()
        except (OSError, ValueError, DjangoValidationError):
            continue
    return None


def _task_summary(task):
    if task is None:
        return None
    # task.uuid is the processing node's id for the task, set only once the node accepted it.
    # A copy that failed with no uuid never reached the node, so there is nothing to restart.
    return {'id': str(task.id), 'name': task.name, 'status': task.status, 'partial': task.partial,
            'pending_action': task.pending_action, 'project': task.project_id,
            'ran_on_node': bool(task.uuid)}


def _validated_file(task, record):
    draft = gcp_service.validate_draft(task, record['draft'])
    return gcp_service.render_gcp(task, draft)


def _is_fresh(task):
    return bool(task.partial and not task.uuid and task.status is None and task.pending_action is None)


def _is_completed(task):
    return bool(task.status == status_codes.COMPLETED and not task.partial and task.pending_action is None)


def _apply_fresh(task, record, content):
    target_path = task.task_path('gcp_list.txt')
    current_hash = record.get('managed_input_sha256')
    if os.path.lexists(target_path):
        if os.path.islink(target_path) or not current_hash:
            raise exceptions.ValidationError('This task already has a GCP file; export the new file and review before replacing it.')
        with open(target_path, 'rb') as stream:
            actual_hash = hashlib.sha256(stream.read()).hexdigest()
        if actual_hash != current_hash:
            raise exceptions.ValidationError('The existing GCP file changed outside Guided GCPs; review it before applying again.')

    # Stage beside the task directory: same filesystem for atomic replace,
    # but outside its input root, which Task.scan_images() reads wholesale.
    staging_dir = os.path.dirname(os.path.normpath(task.task_path()))
    temporary = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=staging_dir, prefix='.gcp-', delete=False) as stream:
            temporary = stream.name
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target_path)
        record['managed_input_sha256'] = hashlib.sha256(content.encode('utf-8')).hexdigest()
        record['applied_task_id'] = str(task.id)
        task.update_size()
        task.save(update_fields=['size'])
        return task
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


_REAPPLY_STATUSES = (status_codes.FAILED, status_codes.CANCELED)


def _requested(value):
    """A request flag: true, 1 or the strings 1, true, yes, on. A form-encoded "false" is not."""
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes', 'on')
    return value is True or value == 1
_SUPPORT_FILES = {'geo.txt', 'image_groups.txt', 'align.las', 'align.laz', 'align.tif'}
_OLD_GCP_FILES = {'gcp_list.txt', 'gcp_list.csv'}
_STALE_OPTIONS = {'rerun', 'rerun-all', 'rerun-from', 'gcp', 'geo', 'align'}


def _new_task_from_inputs(source, content):
    """Make a private partial task from validated inputs, never processed assets."""
    images = gcp_service.image_inventory(source)
    if len(images) < 2:
        raise exceptions.ValidationError('At least two valid source images are required.')
    names = {item['filename'] for item in images}
    source_dir = os.path.normpath(source.task_path())
    for entry in os.scandir(source_dir):
        if not entry.is_file(follow_symlinks=False):
            continue
        if entry.name not in names and entry.name not in _SUPPORT_FILES and entry.name not in _OLD_GCP_FILES:
            raise exceptions.ValidationError('Unsupported task input file: {}'.format(entry.name))
        if entry.is_symlink():
            raise exceptions.ValidationError('Symlinked task inputs are not supported.')

    options = [dict(option) for option in (source.options or [])
               if isinstance(option, dict) and option.get('name') not in _STALE_OPTIONS]
    parent = os.path.dirname(source_dir)
    staging = tempfile.mkdtemp(prefix='.guidedgcp-', dir=parent)
    # mkdtemp makes a 0700 directory. Processing jobs run on the HPC system as a different
    # user who reaches task folders through group permissions (and on ACL filesystems the
    # 0700 mode also zeroes the ACL mask), so match the source task folder's mode.
    os.chmod(staging, stat.S_IMODE(os.stat(source_dir).st_mode))
    target = None
    target_dir = None
    try:
        for name in sorted(names):
            shutil.copyfile(source.get_image_path(name), os.path.join(staging, name))
        for name in sorted(_SUPPORT_FILES):
            support = source.task_path(name)
            if os.path.isfile(support) and not os.path.islink(support):
                shutil.copyfile(support, os.path.join(staging, name))
        with open(os.path.join(staging, 'gcp_list.txt'), 'w', encoding='utf-8') as stream:
            stream.write(content)

        target = Task.objects.create(
            project=source.project,
            name='{} - GCP'.format(source.name or 'Task'),
            partial=True,
            public=False,
            public_edit=False,
            uuid='',
            status=None,
            pending_action=None,
            submitted_by=None,
            processing_node=None,
            auto_processing_node=True,
            available_assets=[],
            options=options,
            resize_to=-1,
            images_count=len(names),
        )
        target_dir = os.path.normpath(target.task_path())
        os.replace(staging, target_dir)
        staging = None
        target.update_size()
        target.save(update_fields=['size'])
        return target
    except Exception:
        if target_dir and os.path.isdir(target_dir):
            shutil.rmtree(target_dir)
        if target is not None:
            Task.objects.filter(pk=target.pk).delete()
        raise
    finally:
        if staging and os.path.isdir(staging):
            shutil.rmtree(staging)


class GuidedGCPView(APIView):
    permission_classes = (IsAuthenticated,)
    parser_classes = (JSONParser, MultiPartParser, FormParser)

    def initial(self, request, *args, **kwargs):
        try:
            size = int(request.META.get('CONTENT_LENGTH') or 0)
        except (TypeError, ValueError):
            raise exceptions.ValidationError('Invalid request size')
        if size > 4 * 1024 * 1024:
            raise exceptions.ValidationError('GCP request exceeds 4 MiB')
        super().initial(request, *args, **kwargs)

    def task(self, request, pk, write=False, lock=False):
        return _task(request, pk, write, lock)


class StateView(GuidedGCPView):
    def get(self, request, pk=None):
        task = self.task(request, pk)
        record = _read_record(task)
        applied = None
        if record.get('applied_task_id'):
            applied = Task.objects.filter(pk=record['applied_task_id'], project=task.project).first()
        shots = task.assets_path('odm_report', 'shots.geojson')
        cameras = task.assets_path('cameras.json')
        orthophoto = task.assets_path('odm_orthophoto', 'odm_orthophoto.tif')
        dsm = task.assets_path('odm_dem', 'dsm.tif')
        return Response({
            'task_id': str(task.id),
            'task_name': task.name,
            'project': task.project_id,
            'status': task.status,
            'partial': task.partial,
            'mode': 'refine' if _is_completed(task) and os.path.isfile(shots) and os.path.isfile(cameras) else 'fresh',
            'projection_enabled': bool(getattr(settings, 'WO_GUIDED_GCP_PROJECTION_VALIDATED', False)),
            'has_orthophoto': os.path.isfile(orthophoto),
            'has_dsm': os.path.isfile(dsm),
            'has_terrain': gcp_service.terrain_enabled(),
            'images': gcp_service.image_inventory(task),
            'draft': record['draft'],
            'revision': record.get('revision'),
            'applied_task_id': record.get('applied_task_id'),
            'applied_task_submittable': _is_fresh(applied) if applied else False,
            # gcp-4: the copy this draft was applied to, and the draft a copy came from
            'applied_task': _task_summary(applied),
            'source_task': _task_summary(_source_task(task)),
        })


class SurveyPreviewView(GuidedGCPView):
    def post(self, request, pk=None):
        self.task(request, pk, write=True)
        upload = request.FILES.get('file')
        if upload is None:
            raise exceptions.ValidationError('CSV file is required')
        if upload.size > 1024 * 1024:
            raise exceptions.ValidationError('CSV file exceeds 1 MiB')
        mapping = request.data.get('mapping')
        if isinstance(mapping, str) and mapping:
            try:
                mapping = json.loads(mapping)
            except json.JSONDecodeError:
                raise exceptions.ValidationError('CSV column mapping must be JSON')
        if mapping is not None and not isinstance(mapping, dict):
            raise exceptions.ValidationError('CSV column mapping must be an object')
        if mapping is not None:
            if len(mapping) > 8 or not all(isinstance(key, str) and isinstance(value, str)
                                           for key, value in mapping.items()):
                raise exceptions.ValidationError('Invalid CSV column mapping')
            mapping = {key: value.strip().lower() for key, value in mapping.items()}
        try:
            return Response(gcp_service.preview_csv(upload, request.data.get('crs'), mapping))
        except ValueError as error:
            raise exceptions.ValidationError(str(error))


class CandidatesView(GuidedGCPView):
    throttle_classes = (CandidateThrottle,)

    def post(self, request, pk=None):
        task = self.task(request, pk)
        try:
            return Response(gcp_service.candidates(
                task, request.data.get('point'),
                enable_projection=bool(getattr(settings, 'WO_GUIDED_GCP_PROJECTION_VALIDATED', False)),
            ))
        except ValueError as error:
            raise exceptions.ValidationError(str(error))


class HeightView(GuidedGCPView):
    throttle_classes = (CandidateThrottle,)

    def post(self, request, pk=None):
        task = self.task(request, pk)
        point = request.data.get('point')
        if not isinstance(point, dict):
            raise exceptions.ValidationError('Point is required')
        try:
            result, reasons = gcp_service.point_height(
                task, float(point.get('x')), float(point.get('y')), point.get('crs'),
                request.data.get('source', 'auto'))
        except (TypeError, ValueError) as error:
            raise exceptions.ValidationError(str(error))
        if result is None:
            raise exceptions.ValidationError('No height available. ' + '. '.join(reasons))
        return Response(result)


class CropView(GuidedGCPView):
    throttle_classes = (CropThrottle,)

    def get(self, request, pk=None, filename=None):
        task = self.task(request, pk)
        try:
            x = float(request.query_params.get('x', 0))
            y = float(request.query_params.get('y', 0))
            size = int(request.query_params.get('size', 512))
            payload, left, top, width, height = gcp_service.crop_jpeg(
                task, filename, x, y, size,
                request.query_params.get('rw'), request.query_params.get('rh'))
        except (TypeError, ValueError) as error:
            raise exceptions.ValidationError(str(error))
        response = HttpResponse(payload, content_type='image/jpeg')
        response['Cache-Control'] = 'private, no-store'
        response['X-GCP-Left'] = str(left)
        response['X-GCP-Top'] = str(top)
        response['X-GCP-Width'] = str(width)
        response['X-GCP-Height'] = str(height)
        return response


class FootprintsView(GuidedGCPView):
    def get(self, request, pk=None):
        task = self.task(request, pk)
        return Response(gcp_service.footprints(task))


class DraftView(GuidedGCPView):
    def put(self, request, pk=None):
        with transaction.atomic():
            task = self.task(request, pk, write=True, lock=True)
            record = _read_record(task)
            if request.data.get('revision') != record.get('revision'):
                return Response({'error': 'GCP draft changed; reload before saving'}, status=status.HTTP_409_CONFLICT)
            try:
                draft = gcp_service.validate_draft(task, request.data)
            except ValueError as error:
                raise exceptions.ValidationError(str(error))
            record['draft'] = draft
            record['revision'] = uuid.uuid4().hex
            record.pop('applied_task_id', None)
            _write_record(task, record)
        return Response({'revision': record['revision'], 'draft': draft})


class ExportView(GuidedGCPView):
    def post(self, request, pk=None):
        task = self.task(request, pk, write=True)
        record = _revision_record(task, request.data.get('revision'))
        try:
            content = _validated_file(task, record)
        except ValueError as error:
            raise exceptions.ValidationError(str(error))
        response = HttpResponse(content, content_type='text/plain; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="gcp_list.txt"'
        response['Cache-Control'] = 'private, no-store'
        return response


class ApplyView(GuidedGCPView):
    def post(self, request, pk=None):
        target = None
        created_target = False
        previous_gcp = None
        fresh_target_path = None
        try:
            with transaction.atomic():
                task = self.task(request, pk, write=True, lock=True)
                record = _revision_record(task, request.data.get('revision'))
                existing = record.get('applied_task_id')
                if existing:
                    target = Task.objects.filter(pk=existing, project=task.project).first()
                    # A failed or canceled copy can be replaced by applying the draft again
                    if target is not None and _requested(request.data.get('reapply')) and target.status in _REAPPLY_STATUSES:
                        target = None
                    if target is not None:
                        return Response({
                            'task_id': str(target.id), 'project': target.project_id,
                            'already_applied': True, 'submittable': _is_fresh(target),
                        })
                if any(point.get('source') != 'survey' and point.get('observations')
                       for point in record['draft'].get('points', [])) and not request.data.get('acknowledge_approximate'):
                    raise exceptions.ValidationError('Confirm that approximate coordinates are not surveyed control before applying.')
                try:
                    content = _validated_file(task, record)
                except ValueError as error:
                    raise exceptions.ValidationError(str(error))
                if _is_fresh(task):
                    fresh_target_path = task.task_path('gcp_list.txt')
                    if os.path.isfile(fresh_target_path) and not os.path.islink(fresh_target_path):
                        with open(fresh_target_path, 'rb') as stream:
                            previous_gcp = stream.read()
                    target = _apply_fresh(task, record, content)
                elif _is_completed(task):
                    target = _new_task_from_inputs(task, content)
                    created_target = True
                    record['applied_task_id'] = str(target.id)
                else:
                    raise exceptions.ValidationError('GCPs can only be applied before first submission or after a completed task.')
                _write_record(task, record)
        except Exception:
            # The database transaction rolls back, but task input files do not.
            if created_target and target is not None and os.path.isdir(target.task_path()):
                shutil.rmtree(target.task_path())
            if fresh_target_path:
                if previous_gcp is None and os.path.isfile(fresh_target_path):
                    os.unlink(fresh_target_path)
                elif previous_gcp is not None:
                    with open(fresh_target_path, 'wb') as stream:
                        stream.write(previous_gcp)
            raise
        return Response({
            'task_id': str(target.id), 'project': target.project_id,
            'already_applied': False, 'submittable': _is_fresh(target),
        })
