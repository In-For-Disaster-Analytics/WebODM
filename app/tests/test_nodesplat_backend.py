import base64
import hashlib
import hmac
import json
import os
import shutil
import tempfile
import uuid
from unittest import mock

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import override_settings
from guardian.shortcuts import assign_perm
from rest_framework import status
from rest_framework.test import APIClient

from app.models import Project, Task, SplatRun
from app.services import opensplat, nodesplat
from .classes import BootTestCase

SECRET = "s" * 40
JOB = "job-0001"
CLUSTER_SETTINGS = dict(
    OPENSPLAT_ENABLED=True,
    OPENSPLAT_BACKEND='clusterodx',
    NODESPLAT_CLUSTER_URL="https://cluster.example.org",
    NODESPLAT_AUDIENCE="clusterodx-test",
    NODESPLAT_PROFILE="nodesplat-v1",
    NODESPLAT_GRANT_KEY_ID="k1",
    NODESPLAT_GRANT_SECRET=SECRET,
    OPENSPLAT_APP_ID="opensplat-app",
    OPENSPLAT_APP_VERSION="1.0",
)


def js_canonical(value):
    """Mirror of canonical() in ClusterODX/libs/splatAuth.js (ASCII-only protocol)."""
    if value is None or isinstance(value, (bool, str, int)):
        return json.dumps(value)
    if isinstance(value, list):
        return '[' + ','.join(js_canonical(v) for v in value) + ']'
    if isinstance(value, dict):
        return '{' + ','.join(json.dumps(k) + ':' + js_canonical(value[k]) for k in sorted(value)) + '}'
    raise TypeError(value)


# Every lever as clean_settings fills it in when the dialog sends nothing.
DEFAULTS = {'num_iterations': 7000, 'image_size': 1920, 'sh_degree': 3, 'max_gaussians': 5000000,
            'densify_until': 0, 'seed_points': 125000, 'validate': 0}

class NodeSplatBase(BootTestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.overrides = override_settings(
            OPENSPLAT_STAGING_ROOT=os.path.join(self.root, "staging"),
            OPENSPLAT_STAGING_LS6_ROOT="/scratch/staging",
            OPENSPLAT_OUTPUT_ROOT=os.path.join(self.root, "output"),
            OPENSPLAT_OUTPUT_ARCHIVE_ROOT="/corral/output",
            TAPIS_BASE_URL="https://tacc.tapis.io",
            **CLUSTER_SETTINGS)
        self.overrides.enable()
        self.user = User.objects.get(username="testuser")
        self.project = Project.objects.create(owner=self.user, name="nodesplat")
        self.task = Task.objects.create(project=self.project)
        self.api = APIClient()
        self.api.force_authenticate(user=self.user)
        self.import_ = mock.patch("worker.tasks.import_splat_run.delay")
        self.import_mock = self.import_.start()
        from django.core.cache import cache
        cache.delete(nodesplat.PROFILES_CACHE_KEY)

    def tearDown(self):
        self.import_.stop()
        self.overrides.disable()
        shutil.rmtree(self.root, ignore_errors=True)

    def make_run(self, **kwargs):
        defaults = dict(task=self.task, user=self.user, settings={'num_iterations': 100, 'image_size': 1920},
                        backend='clusterodx', backend_profile='nodesplat-v1')
        defaults.update(kwargs)
        return SplatRun.objects.create(**defaults)

    def url(self, run, suffix="/output"):
        return "/api/projects/{}/tasks/{}/splats/runs/{}{}".format(self.project.id, self.task.id, run.id, suffix)


class TestNodeSplatModelAndConfig(NodeSplatBase):
    def test_new_fields_default_to_direct_backend(self):
        run = self.make_run(backend='direct_tapis', backend_profile='')
        run.refresh_from_db()
        self.assertEqual(run.backend, 'direct_tapis')
        self.assertIsNone(run.cluster_task_uuid)
        self.assertEqual(run.phase, '')
        self.assertIsNone(run.progress)
        # Model defaults themselves (no explicit backend given)
        self.assertEqual(SplatRun._meta.get_field('backend').default, 'direct_tapis')

    def test_active_states_and_constraint(self):
        self.assertIn(SplatRun.RESULT_READY, SplatRun.ACTIVE_STATES)
        self.assertIn(SplatRun.CANCEL_PENDING, SplatRun.ACTIVE_STATES)
        for state in (SplatRun.RESULT_READY, SplatRun.CANCEL_PENDING):
            run = self.make_run(state=state)
            with self.assertRaises(IntegrityError), transaction.atomic():
                self.make_run()
            run.state = SplatRun.FAILED
            run.save()
        self.make_run(state=SplatRun.READY)

    def test_is_configured_clusterodx(self):
        self.assertTrue(opensplat.is_configured())
        for override in (dict(NODESPLAT_CLUSTER_URL='', CLUSTERODM_URL=''), dict(NODESPLAT_GRANT_KEY_ID=''),
                         dict(NODESPLAT_GRANT_SECRET=''), dict(NODESPLAT_GRANT_SECRET='short'),
                         dict(NODESPLAT_AUDIENCE=''), dict(NODESPLAT_CLUSTER_URL='ftp://x'),
                         dict(NODESPLAT_CLUSTER_URL='https://u:p@x.org')):
            with override_settings(**override):
                self.assertFalse(opensplat.is_configured(), override)

    def test_cluster_url_falls_back_to_clusterodm_url(self):
        from app.services import nodesplat
        with override_settings(NODESPLAT_CLUSTER_URL='', CLUSTERODM_URL='https://clusterodm.example.org:3000'):
            self.assertEqual(nodesplat.cluster_url(), 'https://clusterodm.example.org:3000')
            self.assertTrue(opensplat.is_configured())
        # A bare host follows the existing CLUSTERODM_URL convention
        with override_settings(NODESPLAT_CLUSTER_URL='', CLUSTERODM_URL='clusterodm.example.org'):
            self.assertEqual(nodesplat.cluster_url(), 'https://clusterodm.example.org')
        # An explicit value wins
        with override_settings(NODESPLAT_CLUSTER_URL='https://splat.example.org', CLUSTERODM_URL='https://other.example.org'):
            self.assertEqual(nodesplat.cluster_url(), 'https://splat.example.org')
        # An unsafe fallback is rejected like an unsafe explicit URL
        with override_settings(NODESPLAT_CLUSTER_URL='', CLUSTERODM_URL='https://u:p@x.org'):
            self.assertFalse(opensplat.is_configured())
        with override_settings(NODESPLAT_CLUSTER_URL='', CLUSTERODM_URL=''):
            self.assertEqual(nodesplat.cluster_url(), '')

    def test_is_configured_clusterodx_does_not_need_tapis_roots(self):
        with override_settings(TAPIS_BASE_URL='', OPENSPLAT_STAGING_LS6_ROOT='', OPENSPLAT_OUTPUT_ARCHIVE_ROOT=''):
            self.assertTrue(opensplat.is_configured())

    def test_direct_backend_unchanged(self):
        with override_settings(OPENSPLAT_BACKEND='direct_tapis', NODESPLAT_CLUSTER_URL='', CLUSTERODM_URL='', NODESPLAT_GRANT_SECRET=''):
            self.assertTrue(opensplat.is_configured())
            with override_settings(TAPIS_BASE_URL=''):
                self.assertFalse(opensplat.is_configured())
        with override_settings(OPENSPLAT_BACKEND='bogus'):
            self.assertFalse(opensplat.is_configured())

    def test_create_run_pins_backend(self):
        from django.utils import timezone
        from app.models import TapisOAuth2Client, TapisOAuth2Token
        from .test_tapis_oauth2_tokens import _make_jwt
        client = TapisOAuth2Client.objects.create(client_id="c", client_secret="s", tenant_id="t",
            base_url="https://tacc.tapis.io", callback_url="https://x/cb", name="n", description="d")
        TapisOAuth2Token.objects.create(user=self.user, client=client, access_token=_make_jwt(),
            expires_at=timezone.now() + timezone.timedelta(hours=1))
        with mock.patch("worker.tasks.stage_splat_run.delay"), \
                mock.patch.object(nodesplat, 'node_profiles', return_value=[nodesplat.default_profile()]):
            run = opensplat.create_run(self.task, self.user, {'num_iterations': '7', 'image_size': '0'})
        self.assertEqual((run.backend, run.backend_profile), ('clusterodx', 'nodesplat-v1'))
        self.assertEqual(run.settings, dict(DEFAULTS, num_iterations=7, image_size=0))

    def test_create_run_settings_validation(self):
        for bad in ({'num_iterations': 0}, {'num_iterations': 30001}, {'num_iterations': 'x'},
                    {'image_size': 5}, {'image_size': 4097}, {'image_size': -1},
                    {'sh_degree': 0}, {'sh_degree': 4}, {'max_gaussians': 50000}, {'max_gaussians': 20000001},
                    {'densify_until': 50}, {'densify_until': 30001}, {'seed_points': 9999}, {'seed_points': 2000001},
                    {'validate': 2}, {'validate': -1}):
            with self.assertRaises(opensplat.OpenSplatError):
                opensplat.clean_settings(bad)
        self.assertEqual(opensplat.clean_settings({'num_iterations': 30000, 'image_size': 16}),
                         dict(DEFAULTS, num_iterations=30000, image_size=16))
        self.assertEqual(opensplat.clean_settings({}), DEFAULTS)
        self.assertEqual(opensplat.clean_settings({'sh_degree': '2', 'max_gaussians': 0, 'densify_until': 4000, 'seed_points': 500000, 'validate': 1}),
                         dict(DEFAULTS, sh_degree=2, max_gaussians=0, densify_until=4000, seed_points=500000, validate=1))


LARGE = {'id': 'nodesplat-a100-node', 'label': 'Full A100 node', 'queue': 'gpu-a100', 'cores_per_node': 128,
         'memory_mb': 245760, 'max_minutes': 240, 'default': False}
SMALL = {'id': 'nodesplat-v1', 'label': 'Standard GPU node', 'queue': 'gpu-a100-small', 'cores_per_node': 16,
         'memory_mb': 30720, 'max_minutes': 240, 'default': True}


class TestNodeSizes(NodeSplatBase):
    def signed_in(self):
        return mock.patch.object(nodesplat, 'get_user_token', return_value=('tok', mock.Mock(tenant_id='t')))

    def test_profiles_validated_and_cached_for_everyone(self):
        calls = []

        def fake_request(self_, method, path, **kwargs):
            calls.append((method, path))
            return {'profiles': [SMALL, dict(LARGE, extra='ignored')]}

        with self.signed_in(), mock.patch.object(nodesplat.ClusterClient, 'request', fake_request):
            self.assertEqual(nodesplat.node_profiles(self.user), [SMALL, LARGE])
            other = User.objects.create(username='other-node-size-user')
            self.assertEqual(nodesplat.node_profiles(other), [SMALL, LARGE])
        self.assertEqual(calls, [('GET', '/splat/profiles')])

    def test_malformed_profiles_rejected(self):
        bad_lists = ({}, {'profiles': []}, {'profiles': ['x']}, {'profiles': [dict(LARGE, id='Bad Id')]},
                     {'profiles': [dict(LARGE, memory_mb='lots')]}, {'profiles': [dict(LARGE, memory_mb=True)]},
                     {'profiles': [dict(LARGE, label='')]}, {'profiles': [dict(LARGE, cores_per_node=0)]})
        for value in bad_lists:
            with self.signed_in(), mock.patch.object(nodesplat.ClusterClient, 'request', return_value=value):
                with self.assertRaises(opensplat.OpenSplatError, msg=value):
                    nodesplat.ClusterClient(self.user).profiles()

    def test_unavailable_list_falls_back_to_default(self):
        from django.core.cache import cache
        # Signed out: default only, and nothing cached (the next signed-in user asks again).
        with mock.patch.object(nodesplat, 'get_user_token', return_value=(None, None)):
            self.assertEqual([p['id'] for p in nodesplat.node_profiles(self.user)], ['nodesplat-v1'])
        self.assertIsNone(cache.get(nodesplat.PROFILES_CACHE_KEY))
        # ClusterODX down or older than node sizes (404): default only, remembered briefly.
        with self.signed_in(), mock.patch.object(nodesplat.ClusterClient, 'request',
                                                side_effect=opensplat.SubmissionUnknown('down')) as request:
            self.assertEqual([p['id'] for p in nodesplat.node_profiles(self.user)], ['nodesplat-v1'])
            nodesplat.node_profiles(self.user)
        self.assertEqual(request.call_count, 1)

    def test_create_run_takes_a_listed_node_size(self):
        with mock.patch("worker.tasks.stage_splat_run.delay"), \
                mock.patch.object(opensplat, 'get_user_token', return_value=('tok', None)), \
                mock.patch.object(nodesplat, 'node_profiles', return_value=[SMALL, LARGE]):
            run = opensplat.create_run(self.task, self.user, {'node_profile': 'nodesplat-a100-node'})
            self.assertEqual(run.backend_profile, 'nodesplat-a100-node')
            self.assertEqual(opensplat.run_status(run, True)['node_profile'], 'nodesplat-a100-node')
            run.state = SplatRun.FAILED
            run.save()
            # Nothing chosen: the list's default.
            run = opensplat.create_run(self.task, self.user, {'node_profile': ''})
            self.assertEqual(run.backend_profile, 'nodesplat-v1')
            run.state = SplatRun.FAILED
            run.save()
            count = SplatRun.objects.count()
            with self.assertRaises(opensplat.OpenSplatError):
                opensplat.create_run(self.task, self.user, {'node_profile': 'nodesplat-h100'})
            self.assertEqual(SplatRun.objects.count(), count, 'an unknown node size leaves no run behind')

    def test_runs_list_offers_node_sizes(self):
        with mock.patch.object(nodesplat, 'node_profiles', return_value=[SMALL, LARGE]):
            res = self.api.get('/api/projects/{}/tasks/{}/splats/runs'.format(self.project.id, self.task.id))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual([n['id'] for n in res.data['node_sizes']], ['nodesplat-v1', 'nodesplat-a100-node'])


class TestClusterGrant(NodeSplatBase):
    def test_grant_envelope_matches_js_verifier(self):
        run = self.make_run()
        user_client = mock.Mock(tenant_id='tenant-x')
        captured = {}

        def fake_request(self_, method, path, **kwargs):
            captured.update(method=method, path=path, **kwargs)
            return {'uuid': str(uuid.uuid4())}

        with mock.patch.object(nodesplat, 'get_user_token', return_value=('tok', user_client)), \
                mock.patch.object(nodesplat.ClusterClient, 'request', fake_request):
            nodesplat.ClusterClient(self.user).submit(run, 'a' * 64)

        self.assertEqual((captured['method'], captured['path']), ('POST', '/splat/task/new'))
        body = captured['json']
        self.assertEqual(set(body), {'run_id', 'source_task_id', 'manifest_sha256', 'profile_id', 'settings', 'grant'})
        grant = body['grant']
        self.assertEqual((grant['version'], grant['key_id']), (1, 'k1'))
        payload = grant['payload']
        self.assertEqual(payload['issuer'], 'webodm')
        self.assertEqual(payload['audience'], 'clusterodx-test')
        self.assertEqual(payload['owner'], {'username': 'testuser', 'tenant': 'tenant-x'})
        self.assertEqual(payload['run_id'], body['run_id'])
        self.assertEqual(payload['settings'], body['settings'])
        # The grant binds the node size the request asks for.
        self.assertEqual(payload['profile_id'], body['profile_id'])
        self.assertEqual(payload['profile_id'], 'nodesplat-v1')
        self.assertEqual(payload['expires_at'] - payload['issued_at'], 300)
        # JS verifier signs canonical({version, key_id, payload}), base64url, no padding
        signed = js_canonical({'version': 1, 'key_id': 'k1', 'payload': payload}).encode()
        expected = base64.urlsafe_b64encode(hmac.new(SECRET.encode(), signed, hashlib.sha256).digest()).decode().rstrip('=')
        self.assertEqual(grant['signature'], expected)
        self.assertNotIn('=', grant['signature'])

    def test_non_ascii_identifier_rejected(self):
        run = self.make_run()
        user = User.objects.get(username="testuser")
        user.username = "tést"
        with mock.patch.object(nodesplat, 'get_user_token', return_value=('tok', mock.Mock(tenant_id='t'))):
            client = nodesplat.ClusterClient(user)
        with mock.patch.object(nodesplat.ClusterClient, 'request') as request:
            with self.assertRaises(opensplat.OpenSplatError):
                client.submit(run, 'a' * 64)
            request.assert_not_called()

    def test_missing_token_requires_signin(self):
        with mock.patch.object(nodesplat, 'get_user_token', return_value=(None, None)):
            with self.assertRaises(opensplat.SigninRequired):
                nodesplat.ClusterClient(self.user)

    def test_request_error_mapping(self):
        with mock.patch.object(nodesplat, 'get_user_token', return_value=('tok', mock.Mock())):
            client = nodesplat.ClusterClient(self.user)

        def response(code, payload=None):
            r = mock.Mock(status_code=code, ok=200 <= code < 300)
            r.json.return_value = payload if payload is not None else {}
            return r

        cases = [(401, opensplat.SigninRequired), (403, opensplat.OpenSplatError), (502, opensplat.SubmissionUnknown),
                 (400, opensplat.OpenSplatError)]
        for code, exc in cases:
            with mock.patch.object(nodesplat.requests, 'request', return_value=response(code)):
                with self.assertRaises(exc):
                    client.request('GET', '/x')
        with mock.patch.object(nodesplat.requests, 'request', side_effect=nodesplat.requests.ConnectionError()):
            with self.assertRaises(opensplat.SubmissionUnknown):
                client.request('GET', '/x')
        with mock.patch.object(nodesplat.requests, 'request', return_value=response(200, [])):
            with self.assertRaises(opensplat.SubmissionUnknown):
                client.request('GET', '/x')
        with mock.patch.object(nodesplat.requests, 'request', return_value=response(200, {'a': 1})) as req:
            self.assertEqual(client.request('GET', '/x'), {'a': 1})
            self.assertEqual(req.call_args[1]['headers']['Authorization'], 'Bearer tok')
            self.assertFalse(req.call_args[1]['allow_redirects'])

    def test_output_response_validation(self):
        with mock.patch.object(nodesplat, 'get_user_token', return_value=('tok', mock.Mock())):
            client = nodesplat.ClusterClient(self.user)
        good = {'lines': ['a', 'b'], 'next_line': 5, 'truncated': False, 'eof': True}
        with mock.patch.object(nodesplat.ClusterClient, 'request', return_value=good):
            out = client.output(uuid.uuid4(), 3)
        self.assertEqual((out['from_line'], out['next_line'], out['eof']), (3, 5, True))
        for bad in ({'lines': ['a'], 'next_line': 9}, {'lines': [1], 'next_line': 4}, {'lines': 'x', 'next_line': 0},
                    {'lines': ['a'] * 501, 'next_line': 501}, {'lines': ['a' * 262145], 'next_line': 1}):
            with mock.patch.object(nodesplat.ClusterClient, 'request', return_value=bad):
                with self.assertRaises(opensplat.OpenSplatError):
                    client.output(uuid.uuid4(), 0)


class TestApplyClusterStatus(NodeSplatBase):
    def setUp(self):
        super().setUp()
        self.cluster_uuid = uuid.uuid4()
        self.run = self.make_run(state=SplatRun.SUBMITTING)

    def data(self, **kw):
        d = {'uuid': str(self.cluster_uuid), 'run_id': str(self.run.id), 'state': 'queued', 'phase': 'Waiting',
             'tapis_job_uuid': JOB, 'progress': None}
        d.update(kw)
        return d

    def test_accepts_and_binds(self):
        opensplat.apply_cluster_status(self.run, self.data())
        self.run.refresh_from_db()
        self.assertEqual((self.run.state, self.run.cluster_task_uuid, self.run.tapis_job_uuid),
                         ('queued', self.cluster_uuid, JOB))
        self.assertEqual(self.run.phase, 'Waiting')

    def test_rejects_mismatches(self):
        opensplat.apply_cluster_status(self.run, self.data())
        for bad in (self.data(run_id=str(uuid.uuid4())), self.data(uuid=str(uuid.uuid4())),
                    self.data(tapis_job_uuid='other-job'), self.data(state='bogus'), self.data(state=None)):
            with self.assertRaises(opensplat.OpenSplatError):
                opensplat.apply_cluster_status(self.run, bad)
        with self.assertRaises(opensplat.SubmissionUnknown):
            opensplat.apply_cluster_status(self.run, {'uuid': 'not-a-uuid'})
        self.run.refresh_from_db()
        self.assertEqual((self.run.state, self.run.tapis_job_uuid), ('queued', JOB))

    def test_progress_sanitized(self):
        for progress, expected in (({'iteration': 5, 'total': 100}, {'iteration': 5, 'total': 100}),
                                   ({'iteration': 101, 'total': 100}, None), ({'iteration': -1, 'total': 100}, None),
                                   ({'iteration': 1, 'total': 30001}, None), ({'iteration': 1, 'total': 30000}, {'iteration': 1, 'total': 30000}), ({'iteration': '1', 'total': 5}, None),
                                   ('50%', None)):
            opensplat.apply_cluster_status(self.run, self.data(state='running', progress=progress))
            self.run.refresh_from_db()
            self.assertEqual(self.run.progress, expected, progress)

    def test_ready_imports_exactly_once(self):
        opensplat.apply_cluster_status(self.run, self.data(state='ready'))
        self.run.refresh_from_db()
        self.assertEqual(self.run.state, SplatRun.IMPORTING)
        self.import_mock.assert_called_once_with(str(self.run.id))
        # A repeated ready response must not requeue (importing is not updated by cluster responses)
        opensplat.apply_cluster_status(self.run, self.data(state='ready'))
        self.assertEqual(self.import_mock.call_count, 1)

    def test_ready_without_job_rejected(self):
        with self.assertRaises(opensplat.OpenSplatError):
            opensplat.apply_cluster_status(self.run, self.data(state='ready', tapis_job_uuid=None))
        self.import_mock.assert_not_called()

    def test_failed_uses_generic_error(self):
        opensplat.apply_cluster_status(self.run, self.data(state='failed', error={'message': '/secret/path token'}))
        self.run.refresh_from_db()
        self.assertEqual(self.run.state, SplatRun.FAILED)
        self.assertNotIn('/secret', self.run.error)
        self.assertTrue(self.run.error)

    def test_failed_shows_clusterodx_curated_reason_only(self):
        reason = 'Tapis rejected the job (HTTP 400): JOBS_ARCHIVE_DIR_INVALID: cannot evaluate HOST_EVAL.'
        opensplat.apply_cluster_status(self.run, self.data(state='failed', error={'code': 'submission_rejected', 'message': reason}))
        self.run.refresh_from_db()
        self.assertEqual(self.run.state, SplatRun.FAILED)
        self.assertEqual(self.run.error, reason)

    def test_failed_out_of_memory_reason_shown(self):
        reason = 'The GPU training worker ran out of host memory (RAM) on the Standard GPU node. Try a smaller maximum image size or a larger node size.'
        opensplat.apply_cluster_status(self.run, self.data(state='failed', error={'code': 'out_of_memory', 'message': reason}))
        self.run.refresh_from_db()
        self.assertEqual((self.run.state, self.run.error), (SplatRun.FAILED, reason))

    def test_failed_hides_uncurated_or_oversized_remote_text(self):
        cases = (({'code': 'something_else', 'message': '/secret/path'}, '/secret'),
                 ({'code': 'submission_rejected', 'message': 'x' * 1000}, None),
                 ({'code': 'submission_rejected', 'message': 12345}, None),
                 ({'message': '/secret/path'}, '/secret'))
        for error, hidden in cases:
            SplatRun.objects.filter(pk=self.run.pk).update(state=SplatRun.RUNNING, error='')
            self.run.refresh_from_db()
            opensplat.apply_cluster_status(self.run, self.data(state='failed', error=error))
            self.run.refresh_from_db()
            self.assertEqual(self.run.state, SplatRun.FAILED)
            self.assertTrue(self.run.error)
            self.assertLessEqual(len(self.run.error), 300)
            if hidden:
                self.assertNotIn(hidden, self.run.error)

    def test_terminal_run_not_overwritten(self):
        SplatRun.objects.filter(pk=self.run.pk).update(state=SplatRun.CANCELED)
        opensplat.apply_cluster_status(self.run, self.data(state='running'))
        self.run.refresh_from_db()
        self.assertEqual(self.run.state, SplatRun.CANCELED)


class TestFindClusterResult(NodeSplatBase):
    def setUp(self):
        super().setUp()
        self.cluster_uuid = uuid.uuid4()
        self.run = self.make_run(state=SplatRun.IMPORTING, cluster_task_uuid=self.cluster_uuid, tapis_job_uuid=JOB)
        self.out = opensplat.run_output_dir(self.run)
        os.makedirs(self.out)
        self.ply = b'ply\nend_header\n' + b'\x00' * 32
        with open(os.path.join(self.out, 'model.ply'), 'wb') as f:
            f.write(self.ply)

    def write_manifest(self, **overrides):
        m = {'schema_version': 1, 'run_id': str(self.run.id), 'source_task_id': str(self.task.id),
             'cluster_task_uuid': str(self.cluster_uuid), 'tapis_job_uuid': JOB, 'profile_id': 'nodesplat-v1',
             'settings': self.run.settings, 'app': {'id': 'opensplat-app', 'version': '1.0'},
             'output': {'bytes': len(self.ply), 'sha256': hashlib.sha256(self.ply).hexdigest()}}
        m.update(overrides)
        with open(os.path.join(self.out, 'manifest.json'), 'w') as f:
            json.dump(m, f)

    def test_valid(self):
        self.write_manifest()
        path, size = opensplat.find_result(self.run)
        self.assertEqual((os.path.basename(path), size), ('model.ply', len(self.ply)))

    def test_mismatches_rejected(self):
        for override in ({'run_id': str(uuid.uuid4())}, {'source_task_id': str(uuid.uuid4())},
                         {'cluster_task_uuid': str(uuid.uuid4())}, {'tapis_job_uuid': 'x'},
                         {'profile_id': 'other'}, {'settings': {'num_iterations': 1, 'image_size': 1}},
                         {'app': {'id': 'evil', 'version': '1.0'}}, {'app': {'id': 'opensplat-app', 'version': '9'}},
                         {'output': {'bytes': len(self.ply), 'sha256': '0' * 64}},
                         {'output': {'bytes': 1, 'sha256': hashlib.sha256(self.ply).hexdigest()}},
                         {'schema_version': 2}):
            self.write_manifest(**override)
            with self.assertRaises(opensplat.OpenSplatError, msg=override):
                opensplat.find_result(self.run)

    def test_missing_job_and_symlink_rejected(self):
        self.write_manifest()
        SplatRun.objects.filter(pk=self.run.pk).update(tapis_job_uuid='')
        self.run.refresh_from_db()
        with self.assertRaises(opensplat.OpenSplatError):
            opensplat.find_result(self.run)
        SplatRun.objects.filter(pk=self.run.pk).update(tapis_job_uuid=JOB)
        self.run.refresh_from_db()
        outside = os.path.join(self.root, 'outside.ply')
        with open(outside, 'wb') as f:
            f.write(self.ply)
        os.unlink(os.path.join(self.out, 'model.ply'))
        os.symlink(outside, os.path.join(self.out, 'model.ply'))
        with self.assertRaises(opensplat.OpenSplatError):
            opensplat.find_result(self.run)

    def test_size_limit(self):
        self.write_manifest()
        with override_settings(OPENSPLAT_MAX_RESULT_BYTES=4):
            with self.assertRaises(opensplat.OpenSplatError):
                opensplat.find_result(self.run)


class TestSignedOutImport(NodeSplatBase):
    """A finished model on shared storage is imported even after the owner's Tapis session expired."""

    def setUp(self):
        super().setUp()
        self.cluster_uuid = uuid.uuid4()
        self.run = self.make_run(state=SplatRun.RUNNING, cluster_task_uuid=self.cluster_uuid, tapis_job_uuid=JOB)
        self.out = opensplat.run_output_dir(self.run)
        os.makedirs(self.out)
        self.ply = b'ply\nend_header\n' + b'\x00' * 32
        self.signed_out = mock.patch.object(nodesplat, 'get_user_token', return_value=(None, None))

    def publish(self, **overrides):
        with open(os.path.join(self.out, 'model.ply'), 'wb') as f:
            f.write(self.ply)
        m = {'schema_version': 1, 'run_id': str(self.run.id), 'source_task_id': str(self.task.id),
             'cluster_task_uuid': str(self.cluster_uuid), 'tapis_job_uuid': JOB, 'profile_id': 'nodesplat-v1',
             'settings': self.run.settings, 'app': {'id': 'opensplat-app', 'version': '1.0'},
             'output': {'bytes': len(self.ply), 'sha256': hashlib.sha256(self.ply).hexdigest()}}
        m.update(overrides)
        with open(os.path.join(self.out, 'manifest.json'), 'w') as f:
            json.dump(m, f)

    def set_state(self, state):
        SplatRun.objects.filter(pk=self.run.pk).update(state=state)
        self.run.refresh_from_db()

    def test_verified_result_is_imported_without_a_token(self):
        self.publish()
        for state in opensplat.SIGNED_OUT_IMPORT_STATES:
            self.set_state(state)
            self.import_mock.reset_mock()
            with self.signed_out:
                run = opensplat.sync_run(self.run)
            self.assertEqual(run.state, SplatRun.IMPORTING, state)
            self.assertEqual(run.phase, 'Training artifacts ready')
            self.assertEqual(run.error, '')
            self.import_mock.assert_called_once_with(str(self.run.id))

    def test_reconciler_imports_a_signed_out_run(self):
        self.publish()
        with self.signed_out:
            opensplat.reconcile_runs()
        self.run.refresh_from_db()
        self.assertEqual(self.run.state, SplatRun.IMPORTING)
        self.import_mock.assert_called_once()

    def test_nothing_on_disk_still_waits_for_signin(self):
        with self.signed_out, self.assertRaises(opensplat.SigninRequired):
            opensplat.sync_run(self.run)
        self.run.refresh_from_db()
        self.assertEqual(self.run.state, SplatRun.RUNNING)
        self.import_mock.assert_not_called()

    def test_unverifiable_result_is_left_alone(self):
        from django.core.cache import cache
        for override in ({'output': {'bytes': len(self.ply), 'sha256': '0' * 64}},
                         {'cluster_task_uuid': str(uuid.uuid4())}, {'tapis_job_uuid': 'other-job'},
                         {'run_id': str(uuid.uuid4())}):
            cache.delete(opensplat.SIGNED_OUT_REJECT_KEY.format(self.run.id))
            self.publish(**override)
            with self.signed_out, self.assertRaises(opensplat.SigninRequired, msg=override):
                opensplat.sync_run(self.run)
            self.run.refresh_from_db()
            self.assertEqual(self.run.state, SplatRun.RUNNING, override)
            self.assertEqual(self.run.error, '')
        self.import_mock.assert_not_called()

    def test_rejected_result_is_not_rehashed_until_it_changes(self):
        from django.core.cache import cache
        cache.delete(opensplat.SIGNED_OUT_REJECT_KEY.format(self.run.id))
        self.publish(output={'bytes': len(self.ply), 'sha256': '0' * 64})
        real = opensplat.find_cluster_result
        with self.signed_out, mock.patch.object(opensplat, 'find_cluster_result', side_effect=real) as find:
            for _ in range(3):
                with self.assertRaises(opensplat.SigninRequired):
                    opensplat.sync_run(self.run)
            self.assertEqual(find.call_count, 1, 'an unchanged rejected result is checked once')
            # The worker republishes a good result: the changed files are checked again and imported
            self.ply = self.ply + b'\x00'
            self.publish()
            run = opensplat.sync_run(self.run)
        self.assertEqual(find.call_count, 2)
        self.assertEqual(run.state, SplatRun.IMPORTING)
        self.import_mock.assert_called_once()

    def test_signed_out_submit_still_requires_signin(self):
        SplatRun.objects.filter(pk=self.run.pk).update(state=SplatRun.SUBMITTING, cluster_task_uuid=None)
        self.run.refresh_from_db()
        self.publish()
        with self.signed_out, self.assertRaises(opensplat.SigninRequired):
            opensplat.sync_run(self.run)
        self.run.refresh_from_db()
        self.assertEqual(self.run.state, SplatRun.SUBMITTING)
        self.import_mock.assert_not_called()

    def test_states_that_need_the_owner_are_not_imported(self):
        self.publish()
        for state in (SplatRun.CANCEL_PENDING, SplatRun.SUBMISSION_UNKNOWN):
            self.set_state(state)
            with self.signed_out, self.assertRaises(opensplat.SigninRequired, msg=state):
                opensplat.sync_run(self.run)
            self.run.refresh_from_db()
            self.assertEqual(self.run.state, state)
        self.import_mock.assert_not_called()

    def test_run_without_job_identity_is_not_imported(self):
        self.publish()
        SplatRun.objects.filter(pk=self.run.pk).update(tapis_job_uuid='')
        self.run.refresh_from_db()
        with self.signed_out, self.assertRaises(opensplat.SigninRequired):
            opensplat.sync_run(self.run)
        self.import_mock.assert_not_called()

    def test_signed_in_owner_uses_clusterodx_not_shared_storage(self):
        self.publish()
        with mock.patch.object(nodesplat, 'get_user_token', return_value=('tok', mock.Mock())), \
                mock.patch.object(nodesplat.ClusterClient, 'sync',
                                  return_value={'uuid': str(self.cluster_uuid), 'state': 'running', 'phase': 'training'}) as sync, \
                mock.patch.object(opensplat, 'find_cluster_result') as find:
            run = opensplat.sync_run(self.run)
        sync.assert_called_once()
        find.assert_not_called()
        self.assertEqual(run.state, SplatRun.RUNNING)
        self.import_mock.assert_not_called()

    def test_session_rejected_by_clusterodx_falls_back_to_shared_storage(self):
        self.publish()
        with mock.patch.object(nodesplat, 'get_user_token', return_value=('tok', mock.Mock())), \
                mock.patch.object(nodesplat.ClusterClient, 'sync',
                                  side_effect=opensplat.SigninRequired('Your Tapis session was rejected.')):
            run = opensplat.sync_run(self.run)
        self.assertEqual(run.state, SplatRun.IMPORTING)
        self.import_mock.assert_called_once()

    def test_concurrent_state_change_wins(self):
        self.publish()
        real = opensplat.find_cluster_result

        def owner_synced_meanwhile(run):
            result = real(run)
            SplatRun.objects.filter(pk=run.pk).update(state=SplatRun.IMPORTING)
            return result
        with self.signed_out, mock.patch.object(opensplat, 'find_cluster_result', side_effect=owner_synced_meanwhile), \
                self.assertRaises(opensplat.SigninRequired):
            opensplat.sync_run(self.run)
        self.import_mock.assert_not_called()


class TestCancelClusterRun(NodeSplatBase):
    def test_cancel_sets_pending_and_calls_cluster(self):
        cu = uuid.uuid4()
        run = self.make_run(state=SplatRun.RUNNING, cluster_task_uuid=cu, tapis_job_uuid=JOB)
        with mock.patch.object(nodesplat, 'get_user_token', return_value=('tok', mock.Mock())), \
                mock.patch.object(nodesplat.ClusterClient, 'cancel', autospec=True,
                                  return_value={'uuid': str(cu), 'state': 'cancel_pending', 'cancel_pending': True}) as cancel:
            result = opensplat.cancel_run(run)
        cancel.assert_called_once()
        self.assertEqual(cancel.call_args[0][1], cu)
        self.assertEqual(result.state, SplatRun.CANCEL_PENDING)
        self.assertTrue(result.is_active)

    def test_cancel_confirmed(self):
        cu = uuid.uuid4()
        run = self.make_run(state=SplatRun.QUEUED, cluster_task_uuid=cu, tapis_job_uuid=JOB)
        with mock.patch.object(nodesplat, 'get_user_token', return_value=('tok', mock.Mock())), \
                mock.patch.object(nodesplat.ClusterClient, 'cancel', return_value={'uuid': str(cu), 'state': 'canceled'}):
            self.assertEqual(opensplat.cancel_run(run).state, SplatRun.CANCELED)

    def test_cancel_refused_while_importing_or_without_task(self):
        run = self.make_run(state=SplatRun.IMPORTING, cluster_task_uuid=uuid.uuid4())
        with self.assertRaises(opensplat.OpenSplatError):
            opensplat.cancel_run(run)

    def _client_patch(self):
        return mock.patch.object(nodesplat, 'get_user_token', return_value=('tok', mock.Mock()))

    def test_cancel_unknown_submission_never_accepted_by_cluster(self):
        for state in (SplatRun.SUBMITTING, SplatRun.SUBMISSION_UNKNOWN):
            run = self.make_run(state=state)
            with self._client_patch(), mock.patch.object(nodesplat.ClusterClient, 'lookup', return_value=None) as lookup, \
                    mock.patch.object(nodesplat.ClusterClient, 'cancel') as cancel:
                result = opensplat.cancel_run(run)
            lookup.assert_called_once()
            cancel.assert_not_called()
            self.assertEqual(result.state, SplatRun.CANCELED)
            self.assertFalse(result.is_active)
        # The run no longer blocks a new attempt on the same task
        self.make_run(state=SplatRun.PREPARING)

    def test_cancel_unknown_submission_adopts_and_cancels_the_cluster_task(self):
        cu = uuid.uuid4()
        run = self.make_run(state=SplatRun.SUBMISSION_UNKNOWN)
        found = {'uuid': str(cu), 'run_id': str(run.id), 'state': 'queued', 'tapis_job_uuid': JOB}
        with self._client_patch(), mock.patch.object(nodesplat.ClusterClient, 'lookup', return_value=found), \
                mock.patch.object(nodesplat.ClusterClient, 'cancel', autospec=True,
                                  return_value={'uuid': str(cu), 'state': 'cancel_pending', 'cancel_pending': True}) as cancel:
            result = opensplat.cancel_run(run)
        cancel.assert_called_once()
        self.assertEqual(cancel.call_args[0][1], cu)
        self.assertEqual(result.cluster_task_uuid, cu)
        self.assertEqual(result.state, SplatRun.CANCEL_PENDING)

    def test_cancel_unknown_submission_keeps_run_when_cluster_unreachable(self):
        run = self.make_run(state=SplatRun.SUBMISSION_UNKNOWN)
        with self._client_patch(), mock.patch.object(nodesplat.ClusterClient, 'lookup',
                                                     side_effect=opensplat.SubmissionUnknown('down')):
            with self.assertRaises(opensplat.SubmissionUnknown):
                opensplat.cancel_run(run)
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.SUBMISSION_UNKNOWN)
        self.assertTrue(run.is_active)

    def test_lookup_only_trusts_the_nodesplat_not_found_shape(self):
        client = nodesplat.ClusterClient.__new__(nodesplat.ClusterClient)
        client.token, client.client, client.user = 'tok', mock.Mock(), self.user

        def response(status, body):
            r = mock.Mock(status_code=status, ok=status < 400)
            r.json.return_value = body
            return r
        with mock.patch.object(nodesplat.requests, 'request',
                               return_value=response(404, {'error': {'code': 'not_found'}, 'uuid': None})):
            self.assertIsNone(client.lookup(uuid.uuid4()))
        # A 404 from anything else (proxy, wrong service) is an unknown outcome, never "not found"
        for body in ({'error': 'Cannot handle /splat/run/x'}, {'other': 1}, {'error': {'code': 'disabled'}}):
            with mock.patch.object(nodesplat.requests, 'request', return_value=response(404, body)):
                with self.assertRaises(opensplat.SubmissionUnknown):
                    client.lookup(uuid.uuid4())
        with mock.patch.object(nodesplat.requests, 'request', return_value=response(200, {'uuid': 'x', 'state': 'queued'})):
            self.assertEqual(client.lookup(uuid.uuid4())['state'], 'queued')


class TestRunOutputApi(NodeSplatBase):
    def test_owner_reads_proxied_output(self):
        cu = uuid.uuid4()
        run = self.make_run(state=SplatRun.RUNNING, cluster_task_uuid=cu)
        payload = {'lines': ['x'], 'from_line': 2, 'next_line': 3, 'truncated': False, 'eof': False}
        with mock.patch.object(nodesplat, 'get_user_token', return_value=('tok', mock.Mock())), \
                mock.patch.object(nodesplat.ClusterClient, 'output', autospec=True, return_value=dict(payload)) as out:
            res = self.api.get(self.url(run) + "?line=2")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(out.call_args[0][1:], (cu, 2))
        self.assertEqual(res.data['lines'], ['x'])
        self.assertEqual(res.data['run_id'], str(run.id))

    def test_other_user_forbidden_even_with_view(self):
        run = self.make_run(state=SplatRun.RUNNING, cluster_task_uuid=uuid.uuid4())
        other = User.objects.create_user("viewer", password="pw")
        assign_perm('view_project', other, self.project)
        c = APIClient()
        c.force_authenticate(user=other)
        with mock.patch.object(nodesplat.ClusterClient, 'output') as out:
            self.assertEqual(c.get(self.url(run)).status_code, status.HTTP_403_FORBIDDEN)
            out.assert_not_called()

    def test_invalid_cursor(self):
        run = self.make_run(state=SplatRun.RUNNING, cluster_task_uuid=uuid.uuid4())
        for bad in ("-1", "abc", "1.5", "10000001", ""):
            self.assertEqual(self.api.get(self.url(run) + "?line=" + bad).status_code,
                             status.HTTP_400_BAD_REQUEST, bad)

    def test_unknown_run_not_found(self):
        run = self.make_run()
        run.id = uuid.uuid4()
        self.assertEqual(self.api.get(self.url(run)).status_code, status.HTTP_404_NOT_FOUND)

    def test_download_reads_retained_console(self):
        run = self.make_run(state=SplatRun.FAILED, cluster_task_uuid=uuid.uuid4())
        out = opensplat.run_output_dir(run)
        os.makedirs(out)
        with open(os.path.join(out, 'console.txt'), 'wb') as f:
            f.write(b'line one\nline two\n')
        res = self.api.get(self.url(run) + "?download=1")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.content, b'line one\nline two\n')
        self.assertIn('attachment', res['Content-Disposition'])
        self.assertIn('no-store', res['Cache-Control'])

    def test_download_missing_console(self):
        run = self.make_run(state=SplatRun.FAILED, cluster_task_uuid=uuid.uuid4())
        self.assertEqual(self.api.get(self.url(run) + "?download=1").status_code, status.HTTP_400_BAD_REQUEST)

    def test_direct_run_has_no_remote_output(self):
        run = self.make_run(backend='direct_tapis', backend_profile='', state=SplatRun.RUNNING)
        with mock.patch.object(nodesplat.ClusterClient, 'output') as out:
            res = self.api.get(self.url(run) + "?line=4")
        out.assert_not_called()
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual((res.data['lines'], res.data['next_line'], res.data['eof']), ([], 4, False))
        self.assertEqual(opensplat.run_output(run, 0)['lines'], [])
        with self.assertRaises(opensplat.OpenSplatError):
            opensplat.download_run_log(run)
