import logging
import os
import posixpath
import re
import shutil
from datetime import datetime
import uuid as uuidmod
from wsgiref.util import FileWrapper

import mimetypes
import rasterio
from rasterio.vrt import WarpedVRT
from rasterio.enums import ColorInterp
from PIL import Image
import io
import numpy as np

from shutil import copyfileobj, move
from django.core.exceptions import ObjectDoesNotExist, SuspiciousFileOperation, ValidationError
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.core.cache import cache
from django.db import transaction
from django.http import FileResponse
from django.http import HttpResponse
from django.http import StreamingHttpResponse
from django.contrib.gis.geos import Polygon
from django.utils import timezone
from zipstream.ng import ZipStream
from rest_framework import status, serializers, viewsets, filters, exceptions, permissions, parsers
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db.models import Q

from app import models, pending_actions
from nodeodm import status_codes
from nodeodm.models import ProcessingNode
from nodeodm.node_requests import RESUME_SIGNIN_REQUIRED  # Fork (UX-34)
from worker import tasks as worker_tasks
from .common import get_and_check_project, get_asset_download_filename, check_project_perms
from .task_write_access import check_task_write_access  # fork (UX-02)
from .task_node_ids import (can_see_node_ids, hide_node_ids, node_ids_of, strip_node_ids,  # fork (UX-31)
                            uuid_input_allowed, HIDDEN_ORDERING_FIELDS,
                            lifecycle_enabled, add_tapis_fields, add_cancel_state, add_staff_clear,  # Fork (UX-36)
                            add_node_silent_since)  # Fork (UX-51)
from app.services import node_requests  # fork (UX-32)
from .permissions import HasRequiredAllocation
from .tags import TagsField
from app.security import path_traversal_check
from django.utils.translation import gettext_lazy as _
from .fields import PolygonGeometryField
from app.geoutils import geom_transform_wkt_bbox, get_srs_name_units_from_epsg_or_wkt, get_rtc_offset
from webodm import settings

logger = logging.getLogger(__name__)

def flatten_files(request_files):
    # MultiValueDict in, flat array of files out
    return [file for filesList in map(
        lambda key: request_files.getlist(key),
        [keys for keys in request_files])
     for file in filesList]

class TaskIDsSerializer(serializers.BaseSerializer):
    def to_representation(self, obj):
        return obj.id

class TaskSerializer(serializers.ModelSerializer):
    project = serializers.PrimaryKeyRelatedField(queryset=models.Project.objects.all())
    processing_node = serializers.PrimaryKeyRelatedField(queryset=ProcessingNode.objects.all())
    processing_node_name = serializers.SerializerMethodField()
    submitted_by = serializers.SlugRelatedField(slug_field='username', read_only=True)
    can_rerun_from = serializers.SerializerMethodField()
    statistics = serializers.SerializerMethodField()
    extent = serializers.SerializerMethodField()
    media = serializers.SerializerMethodField()
    tags = TagsField(required=False)
    crop = PolygonGeometryField(required=False, allow_null=True)
    srs = serializers.SerializerMethodField()
    node_notice = serializers.SerializerMethodField()  # fork (UX-32)

    def to_representation(self, obj):
        # Fork (UX-31): node identifiers only for users who can change the task
        data = super().to_representation(obj)
        sees_ids = can_see_node_ids(self.context.get('request'), obj.project)
        if not sees_ids:
            hide_node_ids(data, obj)
        elif lifecycle_enabled():  # Fork (UX-36): cached Lonestar6 status, read only
            add_tapis_fields(data, obj)
            add_node_silent_since(data, obj)  # Fork (UX-51): the node stopped reporting on the task
        if lifecycle_enabled():  # Fork (UX-36): the state of a pending cancel, shown to every viewer
            add_cancel_state(data, obj, sees_ids)
            add_staff_clear(data, obj, self.context.get('request'))  # Fork (UX-36): staff only
        return data

    def update(self, instance, validated_data):
        # Fork (UX-34): write only the columns this request sets. A full save would write back,
        # from the copy read at the start of the request, columns the worker or another request
        # wrote meanwhile: the status, a pending cancel, the submission hold, the job ID.
        for name, value in validated_data.items():
            setattr(instance, name, value)
        if validated_data:
            instance.save(update_fields=list(validated_data))
        return instance

    def validate_uuid(self, value):
        # Fork (UX-31): the node task id is set by the processing node, not by a request
        current = self.instance.uuid if isinstance(self.instance, models.Task) else ''
        if not uuid_input_allowed(value, current):
            raise serializers.ValidationError(_("This value cannot be set."))
        return value

    def get_node_notice(self, obj):
        # Fork (UX-32): shown to the users who can change the task
        if can_see_node_ids(self.context.get('request'), obj.project):
            return node_requests.get_notice(obj)
        return ''

    def get_processing_node_name(self, obj):
        if obj.processing_node is not None:
            return str(obj.processing_node)
        else:
            return None

    def get_statistics(self, obj):
        return obj.get_statistics()

    def get_can_rerun_from(self, obj):
        """
        When a task has been associated with a processing node
        and if the processing node supports the "rerun-from" parameter
        this method returns the valid values for "rerun-from" for that particular
        processing node.

        TODO: this could be improved by returning an empty array if a task was created
        and purged by the processing node (which would require knowing how long a task is being kept
        see https://github.com/OpenDroneMap/NodeODM/issues/32
        :return: array of valid rerun-from parameters
        """
        if obj.processing_node is not None:
            rerun_from_option = list(filter(lambda d: 'name' in d and d['name'] == 'rerun-from', obj.processing_node.available_options))
            if len(rerun_from_option) > 0 and 'domain' in rerun_from_option[0]:
                return rerun_from_option[0]['domain']

        return []

    def get_extent(self, obj):
        return obj.get_extent()

    def get_srs(self, obj):
        return get_srs_name_units_from_epsg_or_wkt(obj.epsg, obj.wkt)

    def get_media(self, obj):
        return len(obj.media) if obj.media else 0

    class Meta:
        model = models.Task
        # Fork (UX-36): the Tapis job ID and the create attempt counter are not serialized by
        # default; add_tapis_fields adds the job ID when the lifecycle flag is on and the user may see it
        exclude = ('orthophoto_extent', 'dsm_extent', 'dtm_extent', 'tapis_job_id', 'create_attempts', 'create_unconfirmed_at', )
        read_only_fields = ('processing_time', 'status', 'last_error', 'created_at', 'pending_action', 'available_assets', 'size', 'ckan_url',
                            'parent_task', 'parent_task_ref', 'parent_task_uuid', 'parent_task_name', 'parent_options',
                            'version', 'images_from_parent', 'resume_info', 'active_splat_run',
                            'cancel_requested_at', 'needs_tapis_login', )


def check_processing_node_perms(request):
    if request.data.get('processing_node'):
        try:
            pnode = ProcessingNode.objects.get(pk=int(request.data.get('processing_node')))
            if not request.user.has_perm("view_processingnode", pnode):
                raise Exception("Invalid")
        except:
            raise exceptions.ValidationError(detail=_("Cannot create task, processing node is not valid"))


class TaskViewSet(viewsets.ViewSet):
    """
    Task get/add/delete/update
    A task represents a set of images and other input to be sent to a processing node.
    Once a processing node completes processing, results are stored in the task.
    """
    queryset = models.Task.objects.all().select_related('project').defer(
        'orthophoto_extent', 'dtm_extent', 'dsm_extent',
    )

    parser_classes = (parsers.MultiPartParser, parsers.JSONParser, parsers.FormParser, )
    ordering_fields = tuple(f.name for f in models.Task._meta.fields if f.name not in HIDDEN_ORDERING_FIELDS)  # fork (UX-31)

    def get_permissions(self):
        """
        Instantiates and returns the list of permissions that this view requires.
        We don't use object level permissions on tasks, relying on
        project's object permissions instead (but standard model permissions still apply)
        and with the exception of 'retrieve' (task GET) for public tasks access
        """
        if self.action == 'retrieve':
            permission_classes = [permissions.AllowAny]
        else:
            permission_classes = [permissions.DjangoModelPermissions, ]

        # Creating tasks, uploading imagery, and committing (running) jobs
        # require an active allocation when the allocation gate is enabled.
        if self.action in ('create', 'upload', 'commit'):
            permission_classes = permission_classes + [HasRequiredAllocation]

        return [permission() for permission in permission_classes]

    def set_pending_action(self, pending_action, request, pk=None, project_pk=None, perms=('change_project', )):
        # Fork (UX-34): the row is read under a lock, so a REMOVE that is pending cannot be
        # replaced by another action that read the row before it (REMOVE wins over CANCEL)
        with transaction.atomic():
            try:
                task = self.queryset.select_for_update(of=('self', )).get(pk=pk, project=project_pk)
                check_project_perms(request, task.project, perms)
            except (ObjectDoesNotExist, ValidationError):
                raise exceptions.NotFound()

            if task.pending_action == pending_actions.REMOVE and pending_action != pending_actions.REMOVE:
                return Response({'error': _("This task is being removed, so the request was not accepted.")},
                                status=status.HTTP_409_CONFLICT)

            task.pending_action = pending_action
            task.partial = False # Otherwise this will not be processed
            if pending_action == pending_actions.RESTART:
                # Whoever restarts a task runs it under their own Tapis identity
                task.submitted_by = request.user
            task.last_error = None
            # update_fields: do not overwrite the request states the worker writes
            task.save(update_fields=['pending_action', 'partial', 'submitted_by', 'last_error'])

        # Process task right away
        worker_tasks.process_task.delay(task.id)

        return Response({'success': True})

    @action(detail=True, methods=['post'])
    def cancel(self, *args, **kwargs):
        return self.set_pending_action(pending_actions.CANCEL, *args, **kwargs)

    @action(detail=True, methods=['post'])
    def restart(self, *args, **kwargs):
        return self.set_pending_action(pending_actions.RESTART, *args, **kwargs)

    @action(detail=True, methods=['post'])
    def remove(self, *args, **kwargs):
        return self.set_pending_action(pending_actions.REMOVE, *args, perms=('delete_project', ), **kwargs)

    @action(detail=True, methods=['post'])
    def compact(self, *args, **kwargs):
        return self.set_pending_action(pending_actions.COMPACT, *args, perms=('delete_project', ), **kwargs)

    # Fork (UX-34): staff end a task held for them, after checking the job in Tapis (D11)
    @action(detail=True, methods=['post'])
    def staff_clear(self, request, pk=None, project_pk=None):
        if not request.user.is_staff:
            raise exceptions.PermissionDenied()
        try:
            task = self.queryset.get(pk=pk, project=project_pk)
        except (ObjectDoesNotExist, ValidationError):
            raise exceptions.NotFound()
        if str(request.data.get('confirm', '')).lower() not in ('1', 'true', 'yes'):
            return Response({'error': _("Confirm the clear: check the job in Tapis first.")},
                            status=status.HTTP_400_BAD_REQUEST)
        cleared = node_requests.staff_clear(task, request.user)
        if cleared == node_requests.STAFF_CLEAR_BUSY:
            return Response({'error': _("This task is being processed right now. Try again in a minute.")},
                            status=status.HTTP_409_CONFLICT)
        if cleared is None:
            return Response({'error': _("This task is not held, so there is nothing to clear.")},
                            status=status.HTTP_409_CONFLICT)
        return Response({'success': True})

    @action(detail=True, methods=['get'])
    def output(self, request, pk=None, project_pk=None):
        """
        Retrieve the console output for this task.

        An optional "line" query param can be passed to retrieve
        only the output starting from a certain line number.

        An optional "limit" query param can be passed to limit
        the number of lines to be returned

        An optional "f" query param can be either: "text" (default), "json" or "raw"
        """
        try:
            task = self.queryset.get(pk=pk, project=project_pk)
            check_project_perms(request, task.project)
        except (ObjectDoesNotExist, ValidationError):
            raise exceptions.NotFound()

        logger.info("Task output requested for project=%s task=%s with params %s", project_pk, pk, dict(request.query_params))

        try:
            line_num = max(0, int(request.query_params.get('line', 0)))
            limit = int(request.query_params.get('limit', 0)) or None
            fmt = request.query_params.get('f', 'text')
            if fmt not in ['text', 'json', 'raw']:
                raise ValueError("Invalid format")
        except ValueError:
            raise exceptions.ValidationError("Invalid parameter")

        console_text = task.console.output()
        if not can_see_node_ids(request, task.project):  # fork (UX-31)
            console_text = strip_node_ids(console_text, node_ids_of(task))
        lines = console_text.rstrip().split('\n')
        count = len(lines)
        line_start = min(line_num, count)
        line_end = None

        if limit is not None:
            if limit > 0:
                line_end = line_num + limit
            else:
                line_start = line_start if count - line_start <= abs(limit) else count - abs(limit)
                line_end = None

        logger.info("Returning task output project=%s task=%s format=%s lines(start=%s end=%s count=%s total=%s)",
                    project_pk, pk, fmt, line_start, line_end, len(lines[line_start:line_end]), count)

        if fmt == 'text':
            return Response('\n'.join(lines[line_start:line_end]))
        elif fmt == 'raw':
            return HttpResponse('\n'.join(lines[line_start:line_end]), content_type="text/plain; charset=utf-8")
        else:
            return Response({
                'lines': lines[line_start:line_end],
                'count': count
            })

    def list(self, request, project_pk=None):
        get_and_check_project(request, project_pk, defer=True)
        query = Q(project=project_pk)

        status = request.query_params.get('status')
        if status is not None:
            try:
                query &= Q(status=int(status))
            except ValueError:
                raise exceptions.ValidationError("Invalid status parameter")

        available_assets = request.query_params.get('available_assets')
        if available_assets is not None:
            assets = [a.strip() for a in available_assets.split(",") if a.strip() != ""]
            for a in assets:
                query &= Q(available_assets__contains="{" + a + "}")

        bbox = request.query_params.get('bbox')
        if bbox is not None:
            try:
                xmin, ymin, xmax, ymax = [float(v) for v in bbox.split(",")]
            except:
                raise exceptions.ValidationError("Invalid bbox parameter")

            geom = Polygon.from_bbox((xmin, ymin, xmax, ymax))
            query &= Q(orthophoto_extent__intersects=geom) | \
                     Q(dsm_extent__intersects=geom) | \
                     Q(dtm_extent__intersects=geom)

        tasks = self.queryset.filter(query)
        tasks = filters.OrderingFilter().filter_queryset(self.request, tasks, self)
        serializer = TaskSerializer(tasks, many=True, context={'request': request})
        return Response(serializer.data)

    def retrieve(self, request, pk=None, project_pk=None):
        try:
            task = self.queryset.get(pk=pk, project=project_pk)
        except (ObjectDoesNotExist, ValidationError):
            raise exceptions.NotFound()

        if not (task.public or task.project.public):
            check_project_perms(request, task.project)

        serializer = TaskSerializer(task, context={'request': request})
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    def commit(self, request, pk=None, project_pk=None):
        """
        Commit a task after all images have been uploaded
        """
        # import time
        # time.sleep(10)
        # return Response('', status=524)
        # raise exceptions.ValidationError(detail=_("Random upload failure for testing"))

        try:
            task = self.queryset.get(pk=pk, project=project_pk)
            check_project_perms(request, task.project, ('change_project', ))
        except (ObjectDoesNotExist, ValidationError):
            raise exceptions.NotFound()

        task.partial = False
        task.submitted_by = request.user
        task.images_count = len(task.scan_images())

        if task.images_count < 1:
            raise exceptions.ValidationError(detail=_("You need to upload at least 1 file before commit"))

        task.update_size()
        task.save()
        worker_tasks.process_task.delay(task.id)

        serializer = TaskSerializer(task, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'])
    def upload(self, request, pk=None, project_pk=None):
        """
        Add images to a task
        """
        try:
            task = self.queryset.get(pk=pk, project=project_pk)
            check_project_perms(request, task.project, ('change_project', ))
        except (ObjectDoesNotExist, ValidationError):
            raise exceptions.NotFound()

        files = flatten_files(request.FILES)
        if len(files) == 0:
            raise exceptions.ValidationError(detail=_("No files uploaded"))

        chunk_info = None
        chunk_index = request.data.get('dzchunkindex')
        uuid = request.data.get('dzuuid')
        total_chunk_count = request.data.get('dztotalchunkcount', None)
        if len(files) == 1 and chunk_index is not None and uuid is not None and total_chunk_count is not None:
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
                'tmp_upload_file': os.path.join(settings.FILE_UPLOAD_TEMP_DIR, f"{uuid}.upload")
            }

        # 50% of the time, raise an exception
        # import random
        # if random.random() < 0.5:
        #     import time
        #     time.sleep(10)
        #     return Response('', status=524)
        #     raise exceptions.ValidationError(detail=_("Random upload failure for testing"))

        uploaded = task.handle_images_upload(files, chunk_info)
        if len(uploaded) > 0:
            task.images_count = len(task.scan_images())
            # Update other parameters such as processing node, task name, etc.
            serializer = TaskSerializer(task, data=request.data, partial=True, context={'request': request})
            serializer.is_valid(raise_exception=True)
            serializer.save()

        return Response({'success': True, 'uploaded': uploaded}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'])
    def duplicate(self, request, pk=None, project_pk=None):
        """
        Duplicate a task
        """
        try:
            task = self.queryset.get(pk=pk, project=project_pk)
            check_project_perms(request, task.project, ('change_project', ))
        except (ObjectDoesNotExist, ValidationError):
            raise exceptions.NotFound()

        as_version = request.data.get('as_version') in (True, 'true', 'True', '1', 1)
        new_task = task.duplicate(as_version=as_version)
        if new_task:
            return Response({'success': True, 'task': TaskSerializer(new_task, context={'request': request}).data}, status=status.HTTP_200_OK)
        else:
            return Response({'error': _("Cannot duplicate task")}, status=status.HTTP_200_OK)

    RESUME_CACHE_SECONDS = 60

    @action(detail=True, methods=['get', 'post'])
    def resume(self, request, pk=None, project_pk=None):
        """
        GET: whether this task's checkpoint can be resumed (as reported by the node).
        POST: queue a resume, either replacing this task's run (task has a node task id)
        or running a new version from its parent's checkpoint (version without a node task id).
        """
        if request.method == 'POST':
            return self.post_resume(request, pk, project_pk)

        try:
            task = self.queryset.get(pk=pk, project=project_pk)
            check_project_perms(request, task.project)
        except (ObjectDoesNotExist, ValidationError):
            raise exceptions.NotFound()

        data = self.resume_check(task)
        if lifecycle_enabled():
            # Fork (UX-34): true when POST would refuse, so the row can say why instead of offering it
            data = dict(data, gated=self.resume_refused(task, data))
            if data.get('reason') == RESUME_SIGNIN_REQUIRED:
                # Fork (UX-34, §F): whose session it is: the check uses the token of the user the
                # task runs under, who may not be the one asking
                data['signin_self'] = request.user.pk == task._tapis_token_user().pk
        return Response(data)

    def resume_check(self, task):
        """What the node says about resuming this task, as the GET answers it (cached)."""
        if not task.has_tapis_node():
            return {'resumable': False, 'reason': 'not_tapis'}
        if not task.uuid:
            return {'resumable': False, 'reason': 'no_node_task'}

        cache_key = 'task-resume:{}:{}'.format(task.id, task.uuid)
        data = cache.get(cache_key)
        if data is None:
            info = task.processing_node.get_task_resume_info(task.uuid, task._get_tapis_jwt_token())
            signin = isinstance(info, dict) and info.get('reason') == RESUME_SIGNIN_REQUIRED
            if info is None or (signin and not lifecycle_enabled()):
                return {'resumable': False, 'reason': 'unavailable'}
            if signin:
                # Fork (UX-34, §F): the node refused the token, not the checkpoint. Not cached, so
                # the first check after signing in again asks the node.
                return {'resumable': False, 'reason': RESUME_SIGNIN_REQUIRED}

            data = {
                'resumable': bool(info.get('resumable')),
                'reason': info.get('reason'),
                'expires_at': info.get('expiresAt'),
                'stages_completed': info.get('stagesCompleted') or [],
                'engine_version': info.get('engineVersion'),
                'checkpoint_bytes': info.get('checkpointBytes'),
                'split': info.get('split'),
                'resumable_classes': info.get('resumableClasses') or [],
            }
            cache.set(cache_key, data, self.RESUME_CACHE_SECONDS)

        return data

    @staticmethod
    def resume_refused(task, data):
        """
        Fork (UX-34): True when the node itself answered that the task cannot be resumed.
        A task that is not on a Tapis node, has no node task, or whose check could not be
        answered ('unavailable', or the token was refused: 'signin_required') is not refused
        here: the node and the task loop decide.
        """
        return bool(task.uuid and task.has_tapis_node() and data.get('resumable') is False and
                    data.get('reason') not in ('unavailable', RESUME_SIGNIN_REQUIRED))

    def post_resume(self, request, pk, project_pk):
        try:
            task = self.queryset.get(pk=pk, project=project_pk)
            check_project_perms(request, task.project, ('change_project', ))
        except (ObjectDoesNotExist, ValidationError):
            raise exceptions.NotFound()

        rerun_from = request.data.get('rerun_from')
        resume_class = request.data.get('resume_class')
        parent_task = request.data.get('parent_task')
        for value in (rerun_from, resume_class):
            if value is not None and not isinstance(value, str):
                raise exceptions.ValidationError(detail=_("Invalid resume parameters"))
        if parent_task is not None and str(parent_task) != str(task.parent_task_ref):
            raise exceptions.ValidationError(detail=_("parent_task does not match this task's parent"))
        if not task.processing_node:
            raise exceptions.ValidationError(detail=_("Cannot resume a task that has no processing node"))

        # Replace mode keeps the existing RESTART path. A version without a node task
        # id has nothing to restart, so it resumes from its parent's checkpoint instead.
        changed = []
        if task.uuid:
            # Fork (UX-34): ask the node before any action is set; refuse with its reason
            if lifecycle_enabled():
                check = self.resume_check(task)
                if self.resume_refused(task, check):
                    return Response({'error': _("This task cannot be resumed."), 'reason': check.get('reason') or 'unknown'},
                                    status=status.HTTP_409_CONFLICT)
            pending_action = pending_actions.RESTART
        elif task.parent_task_uuid:
            pending_action = pending_actions.RESUME
            task.resume_info = {'requested_stage': rerun_from, 'resume_class': resume_class}
            changed.append('resume_info')
        else:
            raise exceptions.ValidationError(detail=_("This task has no checkpoint to resume from"))

        if rerun_from:
            task.options = [o for o in task.options if o.get('name') != 'rerun-from'] + \
                           [{'name': 'rerun-from', 'value': rerun_from}]
            changed.append('options')
        if changed:
            task.save(update_fields=changed)

        cache.delete('task-resume:{}:{}'.format(task.id, task.uuid))

        return self.set_pending_action(pending_action, request, pk=pk, project_pk=project_pk)

    def create(self, request, project_pk=None):
        project = get_and_check_project(request, project_pk, ('change_project', ))

        # Check if user has permissions to set processing node
        check_processing_node_perms(request)

        # Fork (UX-31): a new task has no node task id
        if not uuid_input_allowed(request.data.get('uuid', ''), ''):
            raise exceptions.ValidationError(detail={'uuid': [_("This value cannot be set.")]})

        # Check if an alignment field is set to a valid task
        # this means a user wants to align this task with another
        align_to = request.data.get('align_to')
        align_task = None
        if align_to is not None and align_to != "auto" and align_to != "":
            try:
                align_task = models.Task.objects.select_related('project').get(pk=align_to)
                check_project_perms(request, align_task.project, ('view_project', ))
            except ObjectDoesNotExist:
                raise exceptions.ValidationError(detail=_("Cannot create task, alignment task is not valid"))

        # If this is a partial task, we're going to upload images later
        # for now we just create a placeholder task.
        if request.data.get('partial'):
            task = models.Task.objects.create(project=project,
                                              pending_action=pending_actions.RESIZE if 'resize_to' in request.data else None)
            if align_task is not None:
                task.set_alignment_file_from(align_task)

            serializer = TaskSerializer(task, data=request.data, partial=True, context={'request': request})
            serializer.is_valid(raise_exception=True)
            serializer.save()
        else:
            files = flatten_files(request.FILES)

            if len(files) <= 1:
                raise exceptions.ValidationError(detail=_("Cannot create task, you need at least 2 images"))

            with transaction.atomic():
                task = models.Task.objects.create(project=project,
                                                  pending_action=pending_actions.RESIZE if 'resize_to' in request.data else None)
                if align_task is not None:
                    task.set_alignment_file_from(align_task)
                task.handle_images_upload(files)
                task.images_count = len(task.scan_images())

                # Update other parameters such as processing node, task name, etc.
                serializer = TaskSerializer(task, data=request.data, partial=True, context={'request': request})
                serializer.is_valid(raise_exception=True)
                serializer.save()

                worker_tasks.process_task.delay(task.id)

        return Response(serializer.data, status=status.HTTP_201_CREATED)


    def update(self, request, pk=None, project_pk=None, partial=False):
        try:
            task = self.queryset.get(pk=pk, project=project_pk)
            check_project_perms(request, task.project, ('change_project', ))
        except (ObjectDoesNotExist, ValidationError):
            raise exceptions.NotFound()

        # Check if user has permissions to set processing node
        check_processing_node_perms(request)

        # Check that a user has access to reassign a project
        if 'project' in request.data:
            try:
                get_and_check_project(request, request.data['project'], ('change_project', ), defer=True)
            except exceptions.NotFound:
                raise exceptions.PermissionDenied()

        serializer = TaskSerializer(task, data=request.data, partial=partial, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()

        # Process task right away
        worker_tasks.process_task.delay(task.id)

        return Response(serializer.data)

    def partial_update(self, request, *args, **kwargs):
        kwargs['partial'] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, pk=None, project_pk=None):
        get_and_check_project(request, project_pk, ('delete_project', ))
        try:
            task = self.queryset.get(pk=pk, project=project_pk)
        except (ObjectDoesNotExist, ValidationError):
            raise exceptions.NotFound()

        task.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TaskNestedView(APIView):
    queryset = models.Task.objects.all().select_related('project')
    permission_classes = (AllowAny, )

    def get_and_check_task(self, request, pk, annotate={}):
        try:
            task = self.queryset.annotate(**annotate).get(pk=pk)
        except (ObjectDoesNotExist, ValidationError):
            raise exceptions.NotFound()

        # Check for permissions, unless the task is public
        if not (task.public or task.project.public):
            check_project_perms(request, task.project)

        # Fork (UX-02): non-GET requests need edit rights unless the route says otherwise
        check_task_write_access(self, request, task)

        return task


class RangeFileWrapper:
    def __init__(self, file, length, blksize=8192):
        self.file = file
        self.remaining = length
        self.blksize = blksize

    def close(self):
        if hasattr(self.file, 'close'):
            self.file.close()

    def __iter__(self):
        return self

    def __next__(self):
        if self.remaining <= 0:
            raise StopIteration()
        data = self.file.read(min(self.remaining, self.blksize))
        if not data:
            raise StopIteration()
        self.remaining -= len(data)
        return data


def download_file_response(request, filePath, content_disposition, download_filename=None, accept_ranges=False):
    filename = os.path.basename(filePath)
    if download_filename is None:
        download_filename = filename
    filesize = os.stat(filePath).st_size
    file = open(filePath, "rb")
    content_type = mimetypes.guess_type(filename)[0] or "application/zip"
    range_header = request.META.get('HTTP_RANGE', '')
    if range_header:
        # Retain the fork's suffix ranges and the release's bounded, closeable stream.
        match = re.fullmatch(r'bytes=(\d*)-(\d*)', range_header)
        if match and any(match.groups()):
            first, last = match.groups()
            if first:
                start = int(first)
                end = int(last) if last else filesize - 1
            else:
                start = max(filesize - int(last), 0)
                end = filesize - 1
            if start >= filesize or end < start or (not first and int(last) == 0):
                file.close()
                response = HttpResponse(status=416)
                response['Content-Range'] = 'bytes */{}'.format(filesize)
                return response
            end = min(end, filesize - 1)
            length = end - start + 1
            file.seek(start)
            response = StreamingHttpResponse(RangeFileWrapper(file, length), status=206, content_type=content_type)
            response['Content-Range'] = 'bytes {}-{}/{}'.format(start, end, filesize)
            response['Content-Length'] = length
            response['Accept-Ranges'] = 'bytes'
            response['Content-Disposition'] = "{}; filename={}".format(content_disposition, download_filename)
            return response

    # More than 100mb, normal http response, otherwise stream
    # Django docs say to avoid streaming when possible
    stream = filesize > 1e8 or request.GET.get('_force_stream', False)
    if stream:
        response = FileResponse(file)
    else:
        response = HttpResponse(FileWrapper(file),
                                content_type=content_type)

    response['Content-Type'] = content_type
    response['Content-Disposition'] = "{}; filename={}".format(content_disposition, download_filename)
    response['Content-Length'] = filesize

    if accept_ranges:
        response['Accept-Ranges'] = 'bytes'

    # For testing
    if stream:
        response['_stream'] = 'yes'

    return response


def download_file_stream(request, stream, content_disposition, download_filename=None):
    if not isinstance(stream, ZipStream):
        # This should never happen, but just in case..
        raise exceptions.ValidationError("stream not a zipstream instance")

    response = StreamingHttpResponse(stream, content_type=(mimetypes.guess_type(download_filename)[0] or "application/zip"))

    response['Content-Type'] = mimetypes.guess_type(download_filename)[0] or "application/zip"
    response['Content-Disposition'] = "{}; filename={}".format(content_disposition, download_filename)
    response['Content-Length'] = len(stream)

    # For testing
    response['_stream'] = 'yes'

    return response


"""
Task downloads are simply aliases to download the task's assets
(but require a shorter path and look nicer the API user)
"""
class TaskDownloads(TaskNestedView):
    def get(self, request, pk=None, project_pk=None, asset=""):
        """
        Downloads a task asset (if available)
        """
        task = self.get_and_check_task(request, pk)

        # Check and download
        try:
            asset_fs = task.get_asset_file_or_stream(asset)
        except FileNotFoundError:
            raise exceptions.NotFound(_("Asset does not exist"))

        is_stream = not isinstance(asset_fs, str)
        if not is_stream and not os.path.isfile(asset_fs):
            raise exceptions.NotFound(_("Asset does not exist"))

        download_filename = request.GET.get('filename', get_asset_download_filename(task, asset))
        content_disposition = 'attachment'

        if request.GET.get('inline') is not None:
            content_disposition = 'inline'

        if is_stream:
            return download_file_stream(request, asset_fs, content_disposition, download_filename=download_filename)
        else:
            return download_file_response(request, asset_fs, content_disposition, download_filename=download_filename)


class TaskThumbnail(TaskNestedView):
    def get(self, request, pk=None, project_pk=None):
        """
        Generate a thumbnail on the fly for a particular task
        """
        task = self.get_and_check_task(request, pk)
        orthophoto_path = task.get_check_file_asset_path("orthophoto.tif")
        if orthophoto_path is None:
            raise exceptions.NotFound()

        thumb_size = 256
        try:
            thumb_size = max(1, min(1024, int(request.query_params.get('size', 256))))
        except ValueError:
            pass

        with rasterio.open(orthophoto_path, "r") as raster:
            ci = raster.colorinterp
            indexes = (1, 2, 3,)

            # More than 4 bands?
            if len(ci) > 4:
                # Try to find RGBA band order
                if ColorInterp.red in ci and \
                        ColorInterp.green in ci and \
                        ColorInterp.blue in ci:
                    indexes = (ci.index(ColorInterp.red) + 1,
                                ci.index(ColorInterp.green) + 1,
                                ci.index(ColorInterp.blue) + 1,)
            elif len(ci) < 3:
                 raise exceptions.NotFound()

            if ColorInterp.alpha in ci:
                indexes += (ci.index(ColorInterp.alpha) + 1, )

            if task.crop is not None:
                cutline, (minx, miny, maxx, maxy) = geom_transform_wkt_bbox(task.crop, raster, 'raster')

                w = maxx - minx
                h = maxy - miny
                win = rasterio.windows.Window(minx, miny, w, h)
                ratio = w / h
                if ratio > 1:
                    out_width = thumb_size
                    out_height = int(thumb_size / ratio)
                else:
                    out_height = thumb_size
                    out_width = int(thumb_size * ratio)


                with WarpedVRT(raster, cutline=cutline, nodata=0) as vrt:
                    rgb = vrt.read(indexes=indexes, window=win, fill_value=0, out_shape=(
                        len(indexes),
                        out_height,
                        out_width,
                    ), resampling=rasterio.enums.Resampling.nearest)
                img = np.zeros((len(indexes), thumb_size, thumb_size), dtype=rgb.dtype)
                y_offset = (thumb_size - out_height) // 2
                x_offset = (thumb_size - out_width) // 2

                # Place the output image in the center
                img[:, y_offset:y_offset + out_height, x_offset:x_offset + out_width] = rgb
            else:
                w = raster.width
                h = raster.height
                d = max(w, h)
                dw = (d - w) // 2
                dh = (d - h) // 2
                win = rasterio.windows.Window(-dw, -dh, d, d)

                img = raster.read(indexes=indexes, window=win, boundless=True, fill_value=0, out_shape=(
                    len(indexes),
                    thumb_size,
                    thumb_size,
                ), resampling=rasterio.enums.Resampling.nearest)

            img = img.transpose((1, 2, 0))

        if img.dtype != np.uint8:
            img = img.astype(np.float32)

            # Ignore alpha values
            minval = img[:,:,:3].min()
            maxval = img[:,:,:3].max()

            if minval != maxval:
                img[:,:,:3] -= minval
                img[:,:,:3] *= (255.0/(maxval-minval))

            # Normalize alpha
            if img.shape[2] == 4:
                img[:,:,3] = np.where(img[:,:,3]==0, 0, 255)

            img = img.astype(np.uint8)

        img = Image.fromarray(img)
        output = io.BytesIO()

        if 'image/webp' in request.META.get('HTTP_ACCEPT', ''):
            img.save(output, format='WEBP')
            res = HttpResponse(content_type="image/webp")
        else:
            img.save(output, format='PNG')
            res = HttpResponse(content_type="image/png")

        res['Content-Disposition'] = 'inline'
        res['Cache-Control'] = 'no-store'
        res.write(output.getvalue())
        output.close()

        return res


"""
Raw access to the task's asset folder resources
Useful when accessing a textured 3d model, or the Potree point cloud data
"""
class TaskAssets(TaskNestedView):
    def get(self, request, pk=None, project_pk=None, unsafe_asset_path=""):
        """
        Downloads a task asset (if available)
        """
        task = self.get_and_check_task(request, pk)

        # Check for directory traversal attacks
        try:
            asset_path = path_traversal_check(task.assets_path(unsafe_asset_path), task.assets_path(""))
        except SuspiciousFileOperation:
            raise exceptions.NotFound(_("Asset does not exist"))

        if (not os.path.exists(asset_path)) or os.path.isdir(asset_path):
            raise exceptions.NotFound(_("Asset does not exist"))

        # Enable accept ranges for .rad files
        accept_ranges = asset_path[-4:].lower() == ".rad"

        return download_file_response(request, asset_path, 'inline', accept_ranges=accept_ranges)

"""
Relative-to-center coordinates
"""
class TaskRtc(TaskNestedView):
    def get(self, request, pk=None, project_pk=None):
        """
        Retrieve the georeferencing offset (relative-to-center coordinates) for a task
        """
        task = self.get_and_check_task(request, pk)

        return Response({'coords': get_rtc_offset(task)}, status=status.HTTP_200_OK)

"""
Task backup endpoint
"""
class TaskBackup(TaskNestedView):
    def get(self, request, pk=None, project_pk=None):
        """
        Downloads a task's backup
        """
        task = self.get_and_check_task(request, pk)

        # Check and download
        try:
            asset_fs = task.get_task_backup_stream()
        except FileNotFoundError:
            raise exceptions.NotFound(_("Asset does not exist"))

        download_filename = request.GET.get('filename', get_asset_download_filename(task, "backup.zip"))

        return download_file_stream(request, asset_fs, 'attachment', download_filename=download_filename)

"""
Task assets import
"""
class TaskAssetsImport(APIView):
    permission_classes = (permissions.AllowAny,)
    parser_classes = (parsers.MultiPartParser, parsers.JSONParser, parsers.FormParser,)
    IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.tif', '.tiff'}
    GCP_FILENAMES = ('gcp_list.txt', 'gcp_list.csv')

    def _imports_base_dir(self):
        return os.path.join(settings.MEDIA_ROOT, "imports")

    def _normalize_relative_path(self, rel_path):
        rel_path = (rel_path or "").replace("\\", "/")
        rel_path = rel_path.strip("/")
        if not rel_path:
            return ""
        normalized = posixpath.normpath(rel_path)
        return "" if normalized == "." else normalized

    def _resolve_import_path(self, rel_path):
        base_dir = self._imports_base_dir()
        target_path = os.path.join(base_dir, rel_path)
        return path_traversal_check(target_path, base_dir)

    def _parse_bool(self, value):
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.lower() in ['true', '1', 'yes', 'on']
        return False

    def _collect_image_files(self, directory):
        image_paths = []
        for root, _, files in os.walk(directory):
            for file_name in files:
                ext = os.path.splitext(file_name)[1].lower()
                if ext in self.IMAGE_EXTENSIONS:
                    image_paths.append(os.path.join(root, file_name))
        image_paths.sort()
        return image_paths

    def _copy_file(self, src, dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)

    def _create_task_from_directory(self, project, directory, task_name, rel_path=None):
        images = self._collect_image_files(directory)
        if len(images) < 2:
            raise exceptions.ValidationError(detail=_("Cannot create task, you need at least 2 images in the selected directory."))

        with transaction.atomic():
            task = models.Task.objects.create(project=project, partial=True)
            dst_dir = task.task_path()
            os.makedirs(dst_dir, exist_ok=True)

            used_names = set(name.lower() for name in os.listdir(dst_dir))
            for image_path in images:
                base_name = os.path.basename(image_path)
                name, ext = os.path.splitext(base_name)
                candidate = base_name
                suffix = 1
                candidate_lower = candidate.lower()
                while candidate_lower in used_names:
                    candidate = f"{name}_{suffix}{ext}"
                    suffix += 1
                    candidate_lower = candidate.lower()
                used_names.add(candidate_lower)
                dst_path = task.get_image_path(candidate)
                self._copy_file(image_path, dst_path)

            # Copy optional support files
            for filename in self.GCP_FILENAMES:
                src = os.path.join(directory, filename)
                if os.path.isfile(src):
                    dst = task.task_path(filename)
                    self._copy_file(src, dst)

            task.name = task_name
            task.import_url = f"file://{rel_path}" if rel_path else ""
            task.images_count = len(images)
            task.partial = True
            task.update_size()
            task.save()

        serializer = TaskSerializer(task, context={'request': self.request})
        return Response({
            'task': serializer.data,
            'images': len(images)
        }, status=status.HTTP_201_CREATED)

    def get(self, request, project_pk=None):
        project = get_and_check_project(request, project_pk, ('change_project',))

        rel_path = self._normalize_relative_path(request.query_params.get('path', ''))
        base_dir = self._imports_base_dir()

        if not os.path.isdir(base_dir):
            entries = []
        else:
            try:
                target_path = self._resolve_import_path(rel_path)
            except SuspiciousFileOperation:
                raise exceptions.ValidationError(detail=_("Invalid import path."))

            if not os.path.isdir(target_path):
                raise exceptions.NotFound(_("Path does not exist."))

            entries = []
            with os.scandir(target_path) as it:
                for entry in it:
                    try:
                        stat = entry.stat()
                    except FileNotFoundError:
                        continue

                    entry_rel_path = entry.name if not rel_path else posixpath.join(rel_path, entry.name)
                    modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
                    entries.append({
                        'name': entry.name,
                        'path': entry_rel_path,
                        'is_dir': entry.is_dir(),
                        'size': stat.st_size if entry.is_file() else None,
                        'modified': modified.isoformat()
                    })

            # Sort directories first, then files alphabetically
            entries.sort(key=lambda e: (not e['is_dir'], e['name'].lower()))

        parent_path = posixpath.dirname(rel_path) if rel_path else ""
        if parent_path == ".":
            parent_path = ""

        return Response({
            'project': project.id,
            'path': rel_path,
            'parent': parent_path,
            'entries': entries
        })

    def post(self, request, project_pk=None):
        project = get_and_check_project(request, project_pk, ('change_project',))

        files = flatten_files(request.FILES)
        import_url = request.data.get('url', None)
        task_name = request.data.get('name', _('Imported Task'))
        process_directory = self._parse_bool(request.data.get('process_directory', False))
        public = bool(serializers.BooleanField(default=False, allow_null=True).to_internal_value(request.data.get('public', '')))

        if not import_url and len(files) != 1:
            raise exceptions.ValidationError(detail=_("Cannot create task, you need to upload 1 file"))

        if import_url:
            if len(files) > 0:
                raise exceptions.ValidationError(detail=_("Cannot create task, either specify a URL or upload 1 file."))
            if import_url.lower().startswith("file://"):
                rel_import_path = self._normalize_relative_path(import_url[7:])
                base_dir = self._imports_base_dir()
                if not os.path.isdir(base_dir):
                    raise exceptions.ValidationError(detail=_("Local import directory is not configured."))
                try:
                    resolved_path = self._resolve_import_path(rel_import_path)
                except SuspiciousFileOperation:
                    raise exceptions.ValidationError(detail=_("Invalid local import path."))

                if not os.path.exists(resolved_path):
                    raise exceptions.ValidationError(detail=_("Selected file does not exist."))

                # Normalize import_url to avoid duplicate path styles
                import_url = f"file://{rel_import_path}"

                if process_directory:
                    if not os.path.isdir(resolved_path):
                        raise exceptions.ValidationError(detail=_("Selected path is not a directory."))
                    return self._create_task_from_directory(project, resolved_path, task_name, rel_import_path)
            elif re.match(r"^https?:\/\/.+$", import_url.lower()) is None:
                raise exceptions.ValidationError(detail=_("Invalid URL. Did you mean %(hint)s ?") % { 'hint': f'http://{import_url}'})

        chunk_index = request.data.get('dzchunkindex')
        uuid = request.data.get('dzuuid')
        total_chunk_count = request.data.get('dztotalchunkcount', None)

        # Chunked upload?
        tmp_upload_file = None
        if len(files) > 0 and chunk_index is not None and uuid is not None and total_chunk_count is not None:
            byte_offset = request.data.get('dzchunkbyteoffset', 0)

            try:
                chunk_index = int(chunk_index)
                byte_offset = int(byte_offset)
                total_chunk_count = int(total_chunk_count)
            except ValueError:
                raise exceptions.ValidationError(detail="Some parameters are not integers")
            uuid = re.sub('[^0-9a-zA-Z-]+', "", uuid)

            # Ensure temp directory exists to avoid FileNotFoundError when writing chunks
            os.makedirs(settings.FILE_UPLOAD_TEMP_DIR, exist_ok=True)
            tmp_upload_file = os.path.join(settings.FILE_UPLOAD_TEMP_DIR, f"{uuid}.upload")
            if os.path.isfile(tmp_upload_file) and chunk_index == 0:
                os.unlink(tmp_upload_file)

            with open(tmp_upload_file, 'ab') as fd:
                fd.truncate(byte_offset)
                fd.seek(byte_offset)
                if isinstance(files[0], InMemoryUploadedFile):
                    for chunk in files[0].chunks():
                        fd.write(chunk)
                else:
                    with open(files[0].temporary_file_path(), 'rb') as f:
                        shutil.copyfileobj(f, fd)

            if chunk_index + 1 < total_chunk_count:
                return Response({'uploaded': True}, status=status.HTTP_200_OK)

        # Ready to import
        with transaction.atomic():
            task = models.Task.objects.create(project=project,
                                            auto_processing_node=False,
                                            name=task_name,
                                            import_url=import_url if import_url else "file://all.zip",
                                            status=status_codes.RUNNING,
                                            public=public,
                                            pending_action=pending_actions.IMPORT)
            task.create_task_directories()
            destination_file = task.assets_path("all.zip")

            # Non-chunked file import
            if tmp_upload_file is None and len(files) > 0:
                with open(destination_file, 'wb+') as fd:
                    if isinstance(files[0], InMemoryUploadedFile):
                        for chunk in files[0].chunks():
                            fd.write(chunk)
                    else:
                        with open(files[0].temporary_file_path(), 'rb') as file:
                            copyfileobj(file, fd)
            elif tmp_upload_file is not None:
                # Move
                shutil.move(tmp_upload_file, destination_file)

        worker_tasks.process_task.delay(task.id)

        serializer = TaskSerializer(task, context={'request': request})
        return Response(serializer.data, status=status.HTTP_201_CREATED)



"""
Task external import functions
"""

class TaskExternalImportInit(APIView):
    permission_classes = (HasRequiredAllocation,)
    parser_classes = (parsers.MultiPartParser, parsers.JSONParser, parsers.FormParser,)

    def post(self, request, project_pk=None):
        project = get_and_check_project(request, project_pk, ('change_project',))

        uuid = str(uuidmod.uuid4())
        tmp_upload_dir = os.path.join(settings.FILE_UPLOAD_TEMP_DIR, f"external-import-{uuid}")
        os.makedirs(tmp_upload_dir, exist_ok=True)

        return Response({"uuid": uuid})


EXTERNAL_ASSET_FILES = {
    'orthophoto': ['orthophoto.tif'],
    'dsm': ['dsm.tif'],
    'dtm': ['dtm.tif'],
    'pointcloud': ['georeferenced_model.laz', 'georeferenced_model.las'],
    'texturedmodel': ['textured_model.glb'],
}

def get_external_import_tmpdir(request):
    uuid = request.data.get('uuid', None)
    try:
        uuidmod.UUID(uuid, version=4)
        tmp_upload_dir = os.path.join(settings.FILE_UPLOAD_TEMP_DIR, f"external-import-{uuid}")
        if not os.path.isdir(tmp_upload_dir):
            raise ValueError("Invalid uuid")
        try:
            # Just in case
            path_traversal_check(tmp_upload_dir, settings.FILE_UPLOAD_TEMP_DIR)
        except SuspiciousFileOperation:
            raise exceptions.NotFound(_("Invalid uuid"))
        return tmp_upload_dir
    except (TypeError, ValueError, AttributeError):
        raise exceptions.ValidationError(detail=_("Invalid uuid"))


class TaskExternalImportUpload(APIView):
    permission_classes = (HasRequiredAllocation,)
    parser_classes = (parsers.MultiPartParser, parsers.JSONParser, parsers.FormParser,)

    def post(self, request, project_pk=None):
        project = get_and_check_project(request, project_pk, ('change_project',))
        files = flatten_files(request.FILES)
        tmp_upload_dir = get_external_import_tmpdir(request)

        if len(files) != 1:
            raise exceptions.ValidationError(detail=_("Cannot create task, you need to upload 1 file"))

        file_type = [k for k in request.FILES][0]
        file_ext = os.path.splitext(files[0].name)[1]

        asset_file = None
        asset_file_candidates = EXTERNAL_ASSET_FILES.get(file_type)
        if asset_file_candidates is None:
            raise exceptions.ValidationError(detail=_("Invalid file type"))

        ext_aliases = {
            '.tiff': '.tif'
        }
        for f in asset_file_candidates:
            if os.path.splitext(f)[1].lower() == ext_aliases.get(file_ext.lower(), file_ext.lower()):
                asset_file = f
                break

        if asset_file is None:
            raise exceptions.ValidationError(detail=_("Invalid file type (extension mismatch)"))

        chunk_index = request.data.get('dzchunkindex')
        uuid = request.data.get('dzuuid')
        total_chunk_count = request.data.get('dztotalchunkcount', None)

        # 50% of the time, raise an exception
        # import random
        # if random.random() < 0.5:
        #     import time
        #     time.sleep(2)
        #     return Response('', status=524)
        #     raise exceptions.ValidationError(detail=_("Random upload failure for testing"))

        # Chunked upload?
        tmp_upload_file = None
        if len(files) > 0 and chunk_index is not None and uuid is not None and total_chunk_count is not None:
            byte_offset = request.data.get('dzchunkbyteoffset', 0)

            try:
                chunk_index = int(chunk_index)
                byte_offset = int(byte_offset)
                total_chunk_count = int(total_chunk_count)
            except ValueError:
                raise exceptions.ValidationError(detail=_("Some parameters are not integers"))
            uuid = re.sub('[^0-9a-zA-Z-]+', "", uuid)

            tmp_upload_file = os.path.join(tmp_upload_dir, f"{uuid}.upload")
            if os.path.isfile(tmp_upload_file) and chunk_index == 0:
                os.unlink(tmp_upload_file)

            with open(tmp_upload_file, 'ab') as fd:
                fd.truncate(byte_offset)
                fd.seek(byte_offset)
                if isinstance(files[0], InMemoryUploadedFile):
                    for chunk in files[0].chunks():
                        fd.write(chunk)
                else:
                    with open(files[0].temporary_file_path(), 'rb') as f:
                        shutil.copyfileobj(f, fd)

            if chunk_index + 1 < total_chunk_count:
                return Response({'uploaded': True}, status=status.HTTP_200_OK)

        # Ready to move to assets
        destination_file = os.path.join(tmp_upload_dir, asset_file)

        # Non-chunked file import
        if tmp_upload_file is None and len(files) > 0:
            with open(destination_file, 'wb+') as fd:
                if isinstance(files[0], InMemoryUploadedFile):
                    for chunk in files[0].chunks():
                        fd.write(chunk)
                else:
                    with open(files[0].temporary_file_path(), 'rb') as file:
                        copyfileobj(file, fd)
        elif tmp_upload_file is not None:
            # Move
            shutil.move(tmp_upload_file, destination_file)

        return Response({'uploaded': True, 'done': True, 'asset': asset_file}, status=status.HTTP_200_OK)

class TaskExternalImportCommit(APIView):
    permission_classes = (HasRequiredAllocation,)
    parser_classes = (parsers.MultiPartParser, parsers.JSONParser, parsers.FormParser,)

    def post(self, request, project_pk=None):
        project = get_and_check_project(request, project_pk, ('change_project',))

        tmp_upload_dir = get_external_import_tmpdir(request)
        task_name = request.data.get('name', _('Imported Task'))

        # Quick assets validation (this should be fast)
        try:
            asset_count = 0
            for asset_type in EXTERNAL_ASSET_FILES:
                asset_file_candidates = EXTERNAL_ASSET_FILES[asset_type]
                for asset_file in asset_file_candidates:
                    src_path = os.path.join(tmp_upload_dir, asset_file)
                    if os.path.isfile(src_path):
                        if asset_type == "orthophoto":
                            with rasterio.open(src_path, "r") as f:
                                if f.crs is None:
                                    raise exceptions.ValidationError(detail=_("GeoTIFF must have a valid CRS"))

                        if asset_type in ["dsm", "dtm"]:
                            with rasterio.open(src_path, "r") as f:
                                if f.crs is None:
                                    raise exceptions.ValidationError(detail=_("GeoTIFF must have a valid CRS"))
                                if f.count > 2:
                                    raise exceptions.ValidationError(detail=_("Elevation model must have at most 2 band"))

                        if asset_type == "pointcloud":
                            with open(src_path, "rb") as f:
                                magic = f.read(4)
                                if magic != b"LASF":
                                    raise exceptions.ValidationError(detail=_("Point cloud must be a valid LAZ/LAS file"))

                        if asset_type == "texturedmodel":
                            with open(src_path, "rb") as f:
                                magic = f.read(4)
                                if magic != b"glTF":
                                    raise exceptions.ValidationError(detail=_("Textured model must be a valid GLB file"))
                        asset_count += 1

            if asset_count == 0:
                raise exceptions.ValidationError(detail=_("No assets uploaded"))

            with transaction.atomic():
                task = models.Task.objects.create(project=project,
                                                auto_processing_node=False,
                                                name=task_name,
                                                import_url="file://external",
                                                status=status_codes.RUNNING,
                                                pending_action=pending_actions.IMPORT)
                task.create_task_directories()

                for asset_candidates in EXTERNAL_ASSET_FILES.values():
                    for asset in asset_candidates:
                        src_path = os.path.join(tmp_upload_dir, asset)
                        if os.path.isfile(src_path):
                            dst_path = task.get_asset_download_path(asset)
                            dst_dir = os.path.dirname(dst_path)
                            os.makedirs(dst_dir, exist_ok=True)
                            shutil.move(src_path, dst_path)

            worker_tasks.process_task.delay(task.id)

            serializer = TaskSerializer(task, context={'request': request})
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        finally:
            if tmp_upload_dir and os.path.isdir(tmp_upload_dir):
                try:
                    shutil.rmtree(tmp_upload_dir)
                except OSError:
                    pass

"""
Task safe textured model endpoint
"""
class TaskSafeTexturedModel(TaskNestedView):
    def get(self, request, pk=None, project_pk=None):
        """
        Downloads a task's safe textured model (if available)
        """
        task = self.get_and_check_task(request, pk)

        platform = request.query_params.get('platform', '')
        max_size_mb = 120
        if platform == "mobile":
            max_size_mb = 60
        elif platform == "ios":
            max_size_mb = 5

        try:
            model_file = task.get_safe_textured_model(max_size_mb=max_size_mb)
            return download_file_response(request, model_file, 'attachment')
        except FileNotFoundError:
            raise exceptions.NotFound(_("Asset does not exist"))
