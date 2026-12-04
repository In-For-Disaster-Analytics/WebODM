import logging
from datetime import datetime, timedelta

import requests
from django.conf import settings
from django.core.cache import cache
from rest_framework import status
from rest_framework.response import Response

from app.plugins.data_store import GlobalDataStore
from app.plugins.views import TaskView
from app.plugins.worker import run_function_async
from nodeodm import status_codes

from . import publisher

logger = logging.getLogger('app.logger')
ds = GlobalDataStore('ckan')

# Request errors name the agent's internal address, so callers get this; the log has the detail.
AGENT_UNAVAILABLE = 'The publishing agent is unavailable. Try again later.'
# Fields of the status record that anyone who can view the task may read.
STATUS_FIELDS = ('status', 'phase', 'message', 'ckan_url', 'error', 'timestamp')
# Editors also see how the last publish changed the task.
EDITOR_STATUS_FIELDS = STATUS_FIELDS + ('owner_org', 'was_public', 'made_public')
# A publish whose lock is gone and whose record has not moved for this long has stopped
# (its worker died); the apply job's agent request times out after 120 s.
STALE_PUBLISH = timedelta(minutes=5)
# Publishing goes through Confirm & Publish only, where the editor agrees to make the
# task public and the publish lock is taken. So the chat forwards no message the agent
# would take as approval: the word REGISTER, or any reply while the agent waits for
# approval (its `requires_action` type below).
AGENT_APPROVAL = 'REGISTER'
APPROVAL_PAUSE = 'ckan_apply_approval_required'
USE_CONFIRM = 'To publish, use Confirm & Publish. To change the record, start a new conversation.'
READY_TO_CONFIRM = 'The record is ready. Review it, then use Confirm & Publish.'
# One chat message per task at a time: the approval pause is known only once the agent
# replies, so a second message must not pass the check meanwhile. Longer than the
# agent request's 180 s timeout; released when the reply is handled.
CHAT_LOCK_SECONDS = 200


def _status_key(task_id):
    return f'task_{task_id}_ckan_publish'


def _agent_url():
    return getattr(settings, 'WO_DSO_AGENT_URL', '').rstrip('/')


def _agent_available():
    return bool(_agent_url())


def _now():
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


def _publishing(task):
    """True while a confirmed publish of this task is running."""
    return cache.get(publisher.publish_lock_key(task.id)) is not None


def _chat_lock_key(task_id):
    return f'ckan_chat_{task_id}'


def _approval_pause(requires_action):
    return isinstance(requires_action, dict) and requires_action.get('type') == APPROVAL_PAUSE


def _stale(record):
    """True for a 'publishing' record left behind by a job that stopped."""
    if record.get('status') != 'publishing':
        return False
    try:
        changed = datetime.strptime(record.get('timestamp', ''), '%Y-%m-%dT%H:%M:%SZ')
    except ValueError:
        return True
    return datetime.utcnow() - changed > STALE_PUBLISH


def _busy():
    return Response(
        {'error': 'This task is being published. Wait for that to finish, then try again.'},
        status=status.HTTP_409_CONFLICT,
    )


def _conversation_error(task, thread_id, user):
    """Return an error Response unless `thread_id` is this task's current
    conversation and `user` started it; None when it is."""
    if not thread_id:
        return Response(
            {'error': 'thread_id is required.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    record = ds.get_json(_status_key(task.id), {})
    if record.get('thread_id') != thread_id or record.get('started_by') != user.id:
        return Response(
            {'error': 'This publishing conversation has ended or belongs to someone else. '
                      'Close the panel and open it again to start a new one.'},
            status=status.HTTP_403_FORBIDDEN,
        )
    return None


class ChatStartView(TaskView):
    """Start a new agent analysis run and return the proposed metadata.

    Like every POST on a task route, the chat views need edit rights on the
    project (app/api/task_write_access.py).
    """

    def post(self, request, pk=None):
        if not _agent_available():
            return Response(
                {'error': 'CKAN publishing is not configured (WO_DSO_AGENT_URL not set).'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        task = self.get_and_check_task(request, pk)

        if task.status != status_codes.COMPLETED:
            return Response(
                {'error': 'Only completed tasks can be published to CKAN.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # A new conversation would replace the one whose publish is running.
        if _publishing(task):
            return _busy()

        try:
            jwt = publisher.get_user_tapis_jwt(request.user)
        except Exception as e:
            logger.exception('CKAN: failed to obtain Tapis JWT for user %s', request.user)
            return Response(
                {'error': str(e)},
                status=status.HTTP_403_FORBIDDEN,
            )

        # If this task was published before, reuse the stored owner_org so the
        # agent skips the org-selection interrupt on re-publish.
        state_record = ds.get_json(_status_key(task.id), {})
        known_owner_org = state_record.get('owner_org', '') or ''

        remote_resources = publisher.build_remote_resources(task, request)
        # Do NOT pass download URLs as source_urls — they require authentication and are
        # binary file downloads, not metadata pages. Passing them would cause the agent to
        # see the /api/projects/{pid}/tasks/{tid}/ pattern twice and invert it into wrong
        # /projects/{pid}/tasks/{uuid}/map viewer URLs for the dataset `url` field.
        source_urls = []
        file_lines = '\n'.join(
            f"  - {r['name']} ({r['format']}): {r['url']}"
            for r in remote_resources
        )
        report_url = next(
            (r['url'] for r in remote_resources if r['url'].endswith('/download/report.pdf')),
            None,
        )
        pdf_instruction = (
            f'\nYour FIRST tool call MUST be: fetch_remote_pdf({{"url": "{report_url}"}})  '
            '— do not call any other tool before reading the report.'
            if report_url else ''
        )
        message = (
            'Analyze these WebODM outputs and propose CKAN dataset metadata.\n\n'
            'The following files are available as authenticated remote downloads '
            '(they are NOT local file paths — use `fetch_remote_pdf` for any PDF URL, '
            'NOT `pdf_summarize` which requires a local path):\n'
            f'{file_lines}'
            f'{pdf_instruction}\n\n'
            'IMPORTANT — resource URLs: Register ONLY the resource URLs listed above as '
            'CKAN resources. Do NOT construct, modify, or infer any other WebODM URLs. '
            'In particular, do NOT use the /projects/ URL pattern for viewer links — '
            'use the /public/task/ URLs shown above.\n'
            'IMPORTANT — dataset `url` field: Set it to null. There is no public '
            'landing-page URL for this WebODM task; do not populate `url` with a '
            'download link or a constructed task/viewer URL.'
        )
        payload = {
            'action': 'analyze',
            'message': message,
            'schema': 'generic_ckan',
            'dataset': publisher.build_dataset(
                task, publishing_user=request.user, owner_org=known_owner_org or None
            ),
            'source_urls': source_urls,
            'remote_resources': remote_resources,
        }

        try:
            r = requests.post(
                f'{_agent_url()}/v1/ckan-registration/runs',
                headers={'Authorization': f'Bearer {jwt}'},
                json=payload,
                timeout=180,
            )
            r.raise_for_status()
        except requests.exceptions.RequestException as e:
            _body = ''
            if hasattr(e, 'response') and e.response is not None:
                try:
                    _body = e.response.text[:500]
                except Exception:
                    pass
            logger.exception('CKAN: agent start request failed (body: %s)', _body)
            return Response(
                {'error': AGENT_UNAVAILABLE},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        data = r.json()
        thread_id = data.get('thread_id', '')

        # Surface requires_action message if agent paused for input
        requires_action = data.get('requires_action')
        if _approval_pause(requires_action):
            text = READY_TO_CONFIRM
        elif requires_action and requires_action.get('message'):
            text = requires_action['message']
        else:
            text = (data.get('result') or {}).get('review_markdown') or str(data)

        # Initialise publish status so /publish-status is queryable immediately.
        # Track has_pending_interrupt so ChatMessageView can route to /resume vs /runs.
        # Preserve known_owner_org so subsequent re-publishes also skip the org prompt.
        # A publish confirmed during the agent call above keeps its record.
        if _publishing(task):
            return _busy()
        ds.set_json(_status_key(task.id), {
            'status': 'idle',
            'ckan_url': task.ckan_url or '',
            'owner_org': known_owner_org,
            'thread_id': thread_id,
            'started_by': request.user.id,
            'error': '',
            'has_pending_interrupt': bool(requires_action),
            'approval_pause': _approval_pause(requires_action),
            'timestamp': _now(),
        })

        return Response(
            {'thread_id': thread_id, 'message': text, 'status': data.get('status')},
            status=status.HTTP_201_CREATED,
        )


class ChatMessageView(TaskView):
    """Proxy a user message to the active agent run."""

    def post(self, request, pk=None):
        if not _agent_available():
            return Response(
                {'error': 'CKAN publishing is not configured.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        task = self.get_and_check_task(request, pk)
        thread_id = request.data.get('thread_id', '')
        message = request.data.get('message', '')

        error = _conversation_error(task, thread_id, request.user)
        if error:
            return error
        if _publishing(task):
            return _busy()
        if not isinstance(message, str):
            return Response({'error': 'The message must be text.'}, status=status.HTTP_400_BAD_REQUEST)
        if message.strip().upper() == AGENT_APPROVAL:
            return Response({'error': USE_CONFIRM}, status=status.HTTP_409_CONFLICT)

        lock_key = _chat_lock_key(task.id)
        if not cache.add(lock_key, request.user.id, timeout=CHAT_LOCK_SECONDS):
            return Response({'error': 'Wait for the reply to your last message.'},
                            status=status.HTTP_409_CONFLICT)
        try:
            # Read under the lock, so the previous message's reply is already recorded.
            if ds.get_json(_status_key(task.id), {}).get('approval_pause'):
                return Response({'error': USE_CONFIRM}, status=status.HTTP_409_CONFLICT)
            return self._forward(request, task, thread_id, message)
        finally:
            cache.delete(lock_key)

    def _forward(self, request, task, thread_id, message):
        try:
            jwt = publisher.get_user_tapis_jwt(request.user)
        except Exception as e:
            logger.exception('CKAN: failed to obtain Tapis JWT for user %s', request.user)
            return Response(
                {'error': str(e)},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Route to /resume only when the graph is paused at an interrupt (e.g. a
        # clarification question). After propose → END there is no pending interrupt,
        # so calling /resume returns in <20ms with no work done. Instead call /runs
        # with session_id so the intake node loads the prior state and routes the
        # message via LLM (revise, dry-run, apply, etc.).
        state_record = ds.get_json(_status_key(task.id), {})
        has_pending_interrupt = state_record.get('has_pending_interrupt', False)

        try:
            if has_pending_interrupt:
                r = requests.post(
                    f'{_agent_url()}/v1/ckan-registration/runs/{thread_id}/resume',
                    headers={'Authorization': f'Bearer {jwt}'},
                    json={'message': message},
                    timeout=180,
                )
            else:
                r = requests.post(
                    f'{_agent_url()}/v1/ckan-registration/runs',
                    headers={'Authorization': f'Bearer {jwt}'},
                    json={'session_id': thread_id, 'message': message},
                    timeout=180,
                )
            r.raise_for_status()
        except requests.exceptions.RequestException as e:
            _body = ''
            if hasattr(e, 'response') and e.response is not None:
                try:
                    _body = e.response.text[:500]
                except Exception:
                    pass
            logger.exception('CKAN: agent message request failed (body: %s)', _body)
            # If a resume call timed out, the agent likely completed on the server side.
            # Clear the interrupt flag so the next message routes to /runs instead of
            # calling /resume on an already-finished graph (which returns instantly and
            # appears "hung" to the user).
            current_record = ds.get_json(_status_key(task.id), {})
            if has_pending_interrupt and isinstance(e, requests.exceptions.Timeout):
                current_record['has_pending_interrupt'] = False
            # If the request reached the agent, it may have stopped at the approval pause
            # without WebODM seeing the reply; assume it did. Confirm still works, and a
            # new conversation clears it.
            if not isinstance(e, requests.exceptions.ConnectionError):
                current_record['approval_pause'] = True
            current_record['timestamp'] = _now()
            ds.set_json(_status_key(task.id), current_record)
            return Response(
                {'error': AGENT_UNAVAILABLE},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        data = r.json()

        # Keep the interrupt flag current so subsequent messages route correctly.
        requires_action = data.get('requires_action')
        if _publishing(task):
            return _busy()
        current_record = ds.get_json(_status_key(task.id), {})
        current_record['has_pending_interrupt'] = bool(requires_action)
        current_record['approval_pause'] = _approval_pause(requires_action)
        current_record['timestamp'] = _now()
        ds.set_json(_status_key(task.id), current_record)

        if _approval_pause(requires_action):
            text = READY_TO_CONFIRM
        elif requires_action and requires_action.get('message'):
            text = requires_action['message']
        else:
            text = (data.get('result') or {}).get('review_markdown') or str(data)

        return Response({
            'thread_id': thread_id,
            'message': text,
            'status': data.get('status'),
        })


class ChatConfirmView(TaskView):
    """Queue the Celery apply job. Returns 202 immediately."""

    def post(self, request, pk=None):
        if not _agent_available():
            return Response(
                {'error': 'CKAN publishing is not configured.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        task = self.get_and_check_task(request, pk)
        thread_id = request.data.get('thread_id', '')

        error = _conversation_error(task, thread_id, request.user)
        if error:
            return error

        # The CKAN resources link to the task's public pages and downloads, so
        # publishing makes a private task public. The caller must say so.
        if not task.public and request.data.get('make_public') is not True:
            return Response(
                {'error': 'Publishing makes this task public. Confirm that first.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Taken atomically, so a double click or a second editor cannot publish twice.
        lock_key = publisher.publish_lock_key(task.id)
        if not cache.add(lock_key, request.user.id, timeout=publisher.PUBLISH_LOCK_SECONDS):
            return _busy()

        record = ds.get_json(_status_key(task.id), {})
        ds.set_json(_status_key(task.id), {
            'status': 'publishing',
            'phase': 'queued',
            'message': 'Preparing to publish…',
            'ckan_url': '',
            'owner_org': record.get('owner_org', ''),
            'thread_id': thread_id,
            'started_by': request.user.id,
            # The conversation's state carries over, so the chat stays blocked after a
            # publish if the agent was waiting for approval.
            'has_pending_interrupt': record.get('has_pending_interrupt', False),
            'approval_pause': record.get('approval_pause', False),
            'error': '',
            'timestamp': _now(),
        })

        try:
            run_function_async(publisher.apply_ckan_publish, str(task.id), thread_id, request.user.id, lock_key)
        except Exception:
            logger.exception('CKAN: could not queue the publish job for task %s', task.id)
            cache.delete(lock_key)
            error = 'Publishing could not be started. Try again later.'
            ds.set_json(_status_key(task.id), dict(ds.get_json(_status_key(task.id), {}),
                                                   status='error', phase='failed', message='',
                                                   error=error, timestamp=_now()))
            return Response({'error': error}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        return Response(
            {'status': 'publishing', 'message': 'Publishing to CKAN…'},
            status=status.HTTP_202_ACCEPTED,
        )


class PublishStatusView(TaskView):
    """Return the current publish state for this task.

    Anyone who can view the task may read it, so the conversation's identifiers
    are never returned, and the error text only to editors.
    """

    def get(self, request, pk=None):
        task = self.get_and_check_task(request, pk)

        record = ds.get_json(_status_key(task.id), {
            'status': 'idle',
            'ckan_url': task.ckan_url or '',
            'error': '',
        })

        # Always reflect the persisted ckan_url if the task has one
        if task.ckan_url and not record.get('ckan_url'):
            record['ckan_url'] = task.ckan_url

        if not _publishing(task) and _stale(record):
            record = dict(record, status='error', phase='failed', message='',
                          error='Publishing stopped before it finished. Try again.')

        editor = request.user.has_perm('change_project', task.project)
        fields = EDITOR_STATUS_FIELDS if editor else STATUS_FIELDS
        result = {k: record[k] for k in fields if k in record}
        if editor and record.get('resource_failures'):
            result['message'] = '{} Failures: {}'.format(result.get('message', ''), '; '.join(record['resource_failures'])).strip()
        if not editor and result.get('error'):
            result['error'] = 'Publishing failed.'
        return Response(result)
