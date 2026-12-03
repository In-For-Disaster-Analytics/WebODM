from django.utils.translation import gettext_lazy as _
from rest_framework import status, exceptions
from rest_framework.response import Response

from app import terrain
from app.api.tasks import TaskNestedView
from .common import check_project_perms


def _can_change(request, task):
    try:
        check_project_perms(request, task.project, perms=("change_project", ))
        return True
    except exceptions.APIException:
        return False


def _enqueue(task, datum=None):
    from worker.tasks import build_terrain
    build_terrain.delay(str(task.id), datum)


class TaskTerrain(TaskNestedView):
    """
    GET: the task's cached terrain document (200), or 202 ``{"status": "building"}`` once a
    build has been enqueued; the viewer polls. A ready cache whose inputs changed is served
    with ``"stale": true`` to readers and rebuilt for editors. Cached failures are returned
    with status ``error`` until their TTL passes, then retried.

    POST (change permission): force a rebuild; body may set ``datum`` to ``ellipsoidal`` or
    ``orthometric``.
    """
    def get(self, request, pk=None, project_pk=None):
        task = self.get_and_check_task(request, pk)
        if not terrain.is_enabled():
            raise exceptions.NotFound()

        doc = terrain.read_cached(task)
        if doc is None:
            return self._build_response(task)

        if doc.get('status') == 'error':
            if terrain.error_expired(doc):
                return self._build_response(task)
            return Response(doc, status=status.HTTP_200_OK)

        if terrain.is_stale(task, doc):
            if _can_change(request, task):
                return self._build_response(task, previous=doc)
            doc['stale'] = True
        return Response(doc, status=status.HTTP_200_OK)

    def post(self, request, pk=None, project_pk=None):
        task = self.get_and_check_task(request, pk)
        if not terrain.is_enabled():
            raise exceptions.NotFound()
        check_project_perms(request, task.project, perms=("change_project", ))

        datum = request.data.get('datum')
        if datum is not None and datum not in terrain.DATUMS:
            raise exceptions.ValidationError(detail=_("datum must be one of: %(datums)s") % {'datums': ', '.join(terrain.DATUMS)})

        terrain.release_building(task.id)  # a forced rebuild supersedes a pending one
        return self._build_response(task, datum=datum, force=True)

    def _build_response(self, task, datum=None, previous=None, force=False):
        if force or terrain.mark_building(task.id):
            if force:
                terrain.mark_building(task.id)
            _enqueue(task, datum)
        body = {'status': 'building'}
        if previous is not None:
            body['previous'] = previous
        return Response(body, status=status.HTTP_202_ACCEPTED)
