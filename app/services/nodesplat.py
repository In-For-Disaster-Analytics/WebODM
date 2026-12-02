"""Server-only ClusterODX adapter for the fixed NodeSplat workflow."""
import base64
import hashlib
import hmac
import json
import logging
import re
import time
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.core.cache import cache

from .opensplat import OpenSplatError, SigninRequired, SubmissionUnknown, get_user_token

logger = logging.getLogger('app.logger')

PROFILE_ID = re.compile(r'^[a-z0-9][a-z0-9-]{0,63}$')
# The node-size list is the same for every user, so one cached copy serves all of them.
PROFILES_CACHE_KEY = 'nodesplat:profiles'
PROFILES_CACHE_SECONDS = 600
PROFILES_FAILURE_CACHE_SECONDS = 60


def default_profile():
    """The node size used when ClusterODX cannot be asked (and by WebODM before node sizes existed)."""
    return {'id': settings.NODESPLAT_PROFILE, 'label': 'Standard GPU node', 'queue': '',
            'cores_per_node': 0, 'memory_mb': 0, 'max_minutes': 0, 'default': True}


def node_profiles(user):
    """
    Node sizes the user may train on: ClusterODX's list (cached for everyone), or only the default
    when it cannot be fetched (signed out, ClusterODX down or older). Never raises.
    """
    profiles = cache.get(PROFILES_CACHE_KEY)
    if profiles is None:
        try:
            profiles = ClusterClient(user).profiles()
        except SigninRequired:
            # Says nothing about ClusterODX; the next signed-in user fetches the real list.
            return [default_profile()]
        except OpenSplatError as e:
            # ClusterODX down, or older than node sizes: remember briefly so every dialog does not wait on it.
            logger.info("NodeSplat node sizes unavailable, offering only the default: %s", e)
            profiles = [default_profile()]
            cache.set(PROFILES_CACHE_KEY, profiles, PROFILES_FAILURE_CACHE_SECONDS)
            return profiles
        cache.set(PROFILES_CACHE_KEY, profiles, PROFILES_CACHE_SECONDS)
    return profiles


def cluster_url():
    """Explicit NodeSplat URL, else the primary ClusterODM URL WebODM already uses for its node."""
    url = (settings.NODESPLAT_CLUSTER_URL or getattr(settings, 'CLUSTERODM_URL', '') or '').strip()
    # Same convention as the existing CLUSTERODM_URL handling: a bare host means https
    return url if not url or '://' in url else 'https://' + url


def configured():
    url = urlsplit(cluster_url())
    return bool(url.scheme in ('https', 'http') and url.netloc and not url.username and not url.password
                and not url.query and not url.fragment and settings.NODESPLAT_AUDIENCE
                and settings.NODESPLAT_GRANT_KEY_ID and len(settings.NODESPLAT_GRANT_SECRET.encode('utf-8')) >= 32)


class ClusterClient:
    def __init__(self, user):
        self.token, self.client = get_user_token(user)
        self.user = user
        if not self.token:
            raise SigninRequired('Your Tapis session has expired. Please sign in again.')

    def request(self, method, path, allow_missing=False, **kwargs):
        try:
            response = requests.request(method, cluster_url().rstrip('/') + path,
                headers={'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'},
                timeout=settings.OPENSPLAT_HTTP_TIMEOUT, allow_redirects=False, **kwargs)
        except requests.RequestException:
            raise SubmissionUnknown('Cannot reach ClusterODX. Submission status may be unknown; refresh this attempt before starting another.')
        if response.status_code == 404 and allow_missing:
            # Only NodeSplat's own not_found counts as "no such run"; any other 404 (proxy, wrong service)
            # is an unknown outcome and must never be read as permission to discard the run.
            try:
                error = response.json().get('error')
            except (ValueError, AttributeError):
                error = None
            if isinstance(error, dict) and error.get('code') == 'not_found':
                return None
            raise SubmissionUnknown('ClusterODX returned an unexpected response. Refresh this attempt.')
        if response.status_code == 401:
            raise SigninRequired('Your Tapis session was rejected. Please sign in again.')
        if response.status_code == 403:
            raise OpenSplatError('Permission denied by ClusterODX. Check your allocation and training access.')
        if response.status_code >= 500:
            raise SubmissionUnknown('ClusterODX is unavailable. Refresh this attempt to reconcile its status.')
        if not response.ok or 300 <= response.status_code < 400:
            raise OpenSplatError('ClusterODX rejected the request (HTTP {}).'.format(response.status_code))
        try:
            result = response.json()
        except ValueError:
            raise SubmissionUnknown('ClusterODX returned an unexpected response. Refresh this attempt.')
        if not isinstance(result, dict):
            raise SubmissionUnknown('ClusterODX returned an unexpected response. Refresh this attempt.')
        return result

    def submit(self, run, manifest_hash):
        stamp = int(time.time())
        payload = {'issuer': 'webodm', 'audience': settings.NODESPLAT_AUDIENCE,
            'run_id': str(run.id), 'source_task_id': str(run.task_id),
            'owner': {'username': self.user.username, 'tenant': self.client.tenant_id},
            'manifest_sha256': manifest_hash, 'settings': run.settings,
            # Binds the node size, so ClusterODX cannot be asked for a different one than WebODM signed.
            'profile_id': run.backend_profile,
            'issued_at': stamp, 'expires_at': stamp + 300}
        envelope = {'version': 1, 'key_id': settings.NODESPLAT_GRANT_KEY_ID, 'payload': payload}
        wire = json.dumps(envelope, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
        # Restrict the fixed protocol to ASCII strings, matching the JS validator.
        try:
            wire.decode('utf-8').encode('ascii')
        except UnicodeEncodeError:
            raise OpenSplatError('NodeSplat identifiers must use ASCII characters.')
        envelope['signature'] = base64.urlsafe_b64encode(hmac.new(
            settings.NODESPLAT_GRANT_SECRET.encode('utf-8'), wire, hashlib.sha256).digest()).decode('ascii').rstrip('=')
        return self.request('POST', '/splat/task/new', json={
            'run_id': str(run.id), 'source_task_id': str(run.task_id),
            'manifest_sha256': manifest_hash, 'profile_id': run.backend_profile,
            'settings': run.settings, 'grant': envelope})

    def profiles(self):
        """The node sizes ClusterODX offers, validated; raises OpenSplatError on anything malformed."""
        items = self.request('GET', '/splat/profiles').get('profiles')
        if not isinstance(items, list) or not 1 <= len(items) <= 20:
            raise OpenSplatError('Invalid node size list from ClusterODX.')
        result = []
        for item in items:
            if not isinstance(item, dict):
                raise OpenSplatError('Invalid node size list from ClusterODX.')
            value = {'id': item.get('id'), 'label': item.get('label'), 'queue': item.get('queue'),
                     'cores_per_node': item.get('cores_per_node'), 'memory_mb': item.get('memory_mb'),
                     'max_minutes': item.get('max_minutes'), 'default': item.get('default') is True}
            if (not isinstance(value['id'], str) or not PROFILE_ID.match(value['id'])
                    or not isinstance(value['label'], str) or not 0 < len(value['label']) <= 80
                    or not isinstance(value['queue'], str) or len(value['queue']) > 64
                    or any(not isinstance(value[k], int) or isinstance(value[k], bool) or value[k] < 1
                           for k in ('cores_per_node', 'memory_mb', 'max_minutes'))):
                raise OpenSplatError('Invalid node size list from ClusterODX.')
            result.append(value)
        return result

    def lookup(self, run_id):
        """The ClusterODX task for this run, or None when ClusterODX never accepted it."""
        return self.request('GET', '/splat/run/{}'.format(run_id), allow_missing=True)

    def sync(self, uuid):
        return self.request('POST', '/splat/task/{}/sync'.format(uuid), json={})

    def cancel(self, uuid):
        return self.request('POST', '/splat/task/cancel', json={'uuid': str(uuid)})

    def output(self, uuid, line):
        result = self.request('GET', '/splat/task/{}/output'.format(uuid), params={'line': line})
        lines = result.get('lines')
        cursor = result.get('next_line')
        if (not isinstance(lines, list) or len(lines) > 500 or any(not isinstance(s, str) for s in lines)
                or len('\n'.join(lines).encode('utf-8')) > 262144
                or not isinstance(cursor, int) or cursor != line + len(lines)):
            raise OpenSplatError('Invalid training console response.')
        return {'run_id': str(uuid), 'lines': lines, 'from_line': line, 'next_line': cursor,
                'truncated': bool(result.get('truncated')), 'eof': bool(result.get('eof'))}
