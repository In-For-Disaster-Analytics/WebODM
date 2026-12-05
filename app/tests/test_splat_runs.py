import hashlib
import json
import os
import shutil
import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.test import override_settings
from django.utils import timezone
from guardian.shortcuts import assign_perm
from rest_framework import status
from rest_framework.test import APIClient

from app.models import Project, Task, SplatRun, TapisOAuth2Client, TapisOAuth2Token
from app.services import opensplat
from .classes import BootTestCase
from .test_tapis_oauth2_tokens import _make_jwt


class TestSplatRuns(BootTestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.overrides = override_settings(
            OPENSPLAT_ENABLED=True,
            TAPIS_BASE_URL="https://tacc.tapis.io",
            OPENSPLAT_STAGING_ROOT=os.path.join(self.root, "staging"),
            OPENSPLAT_STAGING_LS6_ROOT="/scratch/staging",
            OPENSPLAT_OUTPUT_ROOT=os.path.join(self.root, "output"),
            OPENSPLAT_OUTPUT_ARCHIVE_ROOT="/corral/output",
        )
        self.overrides.enable()

        self.user = User.objects.get(username="testuser")
        self.project = Project.objects.create(owner=self.user, name="splat runs")
        self.task = self.make_task(self.project)

        self.oauth_client = TapisOAuth2Client.objects.create(
            client_id="c", client_secret="s", tenant_id="t", base_url="https://tacc.tapis.io",
            callback_url="https://x/cb", name="n", description="d")
        self.token = TapisOAuth2Token.objects.create(
            user=self.user, client=self.oauth_client, access_token=_make_jwt(),
            expires_at=timezone.now() + timezone.timedelta(hours=1))

        self.api = APIClient()
        self.api.force_authenticate(user=self.user)

        # Run Celery work inline without hitting a broker
        self.stage = mock.patch("worker.tasks.stage_splat_run.delay")
        self.import_ = mock.patch("worker.tasks.import_splat_run.delay")
        self.stage_mock = self.stage.start()
        self.import_mock = self.import_.start()

    def tearDown(self):
        self.stage.stop()
        self.import_.stop()
        self.overrides.disable()
        shutil.rmtree(self.root, ignore_errors=True)

    def make_task(self, project, filenames=("a.jpg", "b.jpg")):
        task = Task.objects.create(project=project)
        os.makedirs(task.assets_path("odm_georeferencing"), exist_ok=True)
        os.makedirs(task.assets_path("odm_report"), exist_ok=True)
        cam = "dji test 48 36 perspective 0.85"
        with open(task.get_asset_file_or_stream('cameras.json'), 'w') as f:
            json.dump({cam: {'projection_type': 'perspective', 'width': 48, 'height': 36, 'focal': 0.85}}, f)
        with open(task.get_asset_file_or_stream('shots.geojson'), 'w') as f:
            json.dump({'type': 'FeatureCollection', 'features': [{
                'type': 'Feature', 'geometry': None,
                'properties': {'filename': n, 'camera': 'v2 ' + cam, 'translation': [1, 2, 3], 'rotation': [0, 0, 0]}
            } for n in filenames]}, f)
        with open(task.get_asset_file_or_stream('georeferenced_model.laz'), 'wb') as f:
            f.write(b'laz')
        with open(task.assets_path("odm_georeferencing", "coords.txt"), 'w') as f:
            f.write("WGS84 UTM 14N\n348892 6744240\n")
        for n in filenames:
            with open(task.task_path(n), 'wb') as f:
                f.write(b'\xff\xd8jpeg-' + n.encode())
        task.update_available_assets_field(commit=True)
        task.refresh_from_db()
        return task

    def url(self, suffix=""):
        return "/api/projects/{}/tasks/{}/splats/runs{}".format(self.project.id, self.task.id, suffix)

    def make_run(self, **kwargs):
        defaults = dict(task=self.task, user=self.user, settings={'num_iterations': 100, 'image_size': 1920})
        defaults.update(kwargs)
        return SplatRun.objects.create(**defaults)

    # --- API -----------------------------------------------------------

    def test_disabled_feature_hides_and_rejects(self):
        with override_settings(OPENSPLAT_ENABLED=False):
            res = self.api.get(self.url())
            self.assertFalse(res.data['enabled'])
            self.assertEqual(self.api.post(self.url(), {}).status_code, status.HTTP_404_NOT_FOUND)

    def test_create_requires_edit_permission(self):
        other = User.objects.create_user("reader", password="pw")
        assign_perm('view_project', other, self.project)
        c = APIClient()
        c.force_authenticate(user=other)
        self.assertEqual(c.get(self.url()).status_code, status.HTTP_200_OK)
        self.assertEqual(c.post(self.url(), {}).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(SplatRun.objects.count(), 0)

    def test_create_validates_settings_and_token(self):
        res = self.api.post(self.url(), {'num_iterations': 10 ** 9})
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        self.token.expires_at = timezone.now() - timezone.timedelta(hours=1)
        self.token.access_token = _make_jwt(exp_seconds=-10)
        self.token.save()
        res = self.api.post(self.url(), {})
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertTrue(res.data['signin_required'])
        self.assertEqual(SplatRun.objects.count(), 0)

    def test_create_and_single_active_run(self):
        res = self.api.post(self.url(), {'num_iterations': 5, 'bogus': 'x'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        run = SplatRun.objects.get()
        self.assertEqual(run.settings, {'num_iterations': 5, 'image_size': 1920, 'sh_degree': 3, 'max_gaussians': 5000000,
                                        'densify_until': 0, 'seed_points': 125000, 'validate': 0})
        self.assertEqual(run.state, SplatRun.PREPARING)
        self.stage_mock.assert_called_once_with(str(run.id))
        # Never leaks internal paths or tokens
        self.assertNotIn('snapshot_path', res.data['run'])

        res = self.api.post(self.url(), {})
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(SplatRun.objects.count(), 1)

    def test_create_records_whether_the_run_becomes_active(self):
        """WS1.7: make_active defaults to true; 0, false, no and off keep the shown version."""
        missing = object()
        cases = [(missing, True, 'json'), (None, True, 'json'), ([], True, 'json'), ('1', True, 'json'),
                 ('true', True, 'json'), ('0', False, 'json'), ('false', False, 'json'), ('No', False, 'json'),
                 ('off', False, 'json'), (False, False, 'json'), (True, True, 'json'), (0, False, 'json'),
                 (1, True, 'json'), ('false', False, None), ('0', False, None), ('1', True, None)]
        for sent, expected, fmt in cases:
            data = {} if sent is missing else {'make_active': sent}
            res = self.api.post(self.url(), data, format=fmt) if fmt else self.api.post(self.url(), data)
            self.assertEqual(res.status_code, status.HTTP_201_CREATED, sent)
            self.assertEqual(res.data['run']['make_active'], expected, sent)
            run = SplatRun.objects.get(pk=res.data['run']['id'])
            self.assertEqual(run.make_active, expected, sent)
            SplatRun.objects.filter(pk=run.pk).update(state=SplatRun.CANCELED)

    def test_database_enforces_single_active_run(self):
        from django.db import IntegrityError, transaction
        self.make_run()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_run()
        self.make_run(state=SplatRun.FAILED)  # finished runs are not limited

    def test_sync_and_cancel_are_owner_only_and_task_scoped(self):
        run = self.make_run(state=SplatRun.RUNNING, tapis_job_uuid="job-1")
        other = User.objects.create_user("editor", password="pw")
        assign_perm('view_project', other, self.project)
        assign_perm('change_project', other, self.project)
        c = APIClient()
        c.force_authenticate(user=other)

        res = c.get(self.url())
        self.assertFalse(res.data['run']['is_owner'])
        self.assertNotIn('tapis_job_uuid', res.data['run'])
        self.assertEqual(c.post(self.url("/{}/sync".format(run.id))).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(c.post(self.url("/{}/cancel".format(run.id))).status_code, status.HTTP_403_FORBIDDEN)

        # A run id from another task is not found
        other_task = self.make_task(self.project)
        wrong = "/api/projects/{}/tasks/{}/splats/runs/{}/sync".format(self.project.id, other_task.id, run.id)
        self.assertEqual(self.api.post(wrong).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.api.post(self.url("/not-a-uuid/sync")).status_code, status.HTTP_404_NOT_FOUND)

    # --- staging -------------------------------------------------------

    def test_stage_snapshot_and_manifest(self):
        run = self.make_run()
        input_dir = opensplat.stage_run_input(run)

        with open(os.path.join(input_dir, 'webodm-input.json')) as f:
            manifest = json.load(f)
        self.assertEqual(manifest['task_id'], str(self.task.id))
        self.assertEqual(manifest['rtc_offset'], [348892.0, 6744240.0])
        self.assertEqual(manifest['image_size'], 1920)
        self.assertEqual([i['filename'] for i in manifest['images']], ['a.jpg', 'b.jpg'])
        for rel in ['cameras.json', 'shots.geojson', 'cloud.laz', 'images/a.jpg', 'images/b.jpg']:
            p = os.path.join(input_dir, rel)
            self.assertTrue(os.path.isfile(p))
            self.assertEqual(os.stat(p).st_nlink, 1)  # copied, not hard linked
        self.assertFalse(os.path.exists(os.path.join(input_dir, 'webodm-input.json.tmp')))

    def test_stage_rejects_bad_inputs(self):
        # Missing image
        os.unlink(self.task.task_path('b.jpg'))
        with self.assertRaises(opensplat.OpenSplatError):
            opensplat.stage_run_input(self.make_run(state=SplatRun.FAILED))

        # Symlink escape
        outside = os.path.join(self.root, 'secret.jpg')
        with open(outside, 'wb') as f:
            f.write(b'secret')
        os.symlink(outside, self.task.task_path('b.jpg'))
        run = self.make_run(state=SplatRun.FAILED)
        with self.assertRaises(opensplat.OpenSplatError):
            opensplat.stage_run_input(run)
        self.assertFalse(os.path.exists(os.path.join(self.root, 'staging', str(run.id))))

        # Unknown cameras
        bad = self.make_task(self.project)
        with open(bad.get_asset_file_or_stream('cameras.json'), 'w') as f:
            json.dump({"other": {}}, f)
        with self.assertRaises(opensplat.OpenSplatError):
            opensplat.collect_inputs(bad)

        # Limits
        with override_settings(OPENSPLAT_MAX_IMAGES=1):
            with self.assertRaises(opensplat.OpenSplatError):
                opensplat.collect_inputs(self.make_task(self.project))
        with override_settings(OPENSPLAT_MAX_INPUT_BYTES=4):
            with self.assertRaises(opensplat.OpenSplatError):
                opensplat.collect_inputs(self.make_task(self.project))

    def test_stage_keeps_first_shot_of_duplicated_images(self):
        task = self.make_task(self.project, filenames=("a.jpg", "a.jpg", "b.jpg"))
        _sources, images, shots = opensplat.collect_inputs(task)
        self.assertEqual([i['filename'] for i in images], ['a.jpg', 'b.jpg'])
        self.assertEqual([f['properties']['filename'] for f in shots['features']], ['a.jpg', 'b.jpg'])

        run = self.make_run(task=task)
        input_dir = opensplat.stage_run_input(run)
        with open(os.path.join(input_dir, 'shots.geojson')) as f:
            staged = json.load(f)
        self.assertEqual(len(staged['features']), 2)

    # --- submission ----------------------------------------------------

    def submit(self, run, response=None, side_effect=None):
        with mock.patch("app.services.opensplat.requests.request") as req:
            if side_effect:
                req.side_effect = side_effect
            else:
                req.return_value = response
            opensplat.submit_run(str(run.id))
            return req

    @staticmethod
    def resp(status_code=200, result=None):
        r = mock.Mock(status_code=status_code, ok=status_code < 400)
        r.json.return_value = {'result': result}
        return r

    def test_submit_uses_user_token_and_validated_paths(self):
        run = self.make_run()
        req = self.submit(run, self.resp(result={'uuid': 'job-1'}))
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.QUEUED)
        self.assertEqual(run.tapis_job_uuid, 'job-1')

        args, kwargs = req.call_args
        self.assertEqual(args[0], 'POST')
        self.assertTrue(args[1].endswith('/v3/jobs/submit'))
        self.assertEqual(kwargs['headers']['X-Tapis-Token'], self.token.access_token)
        self.assertEqual(kwargs['timeout'], 30)
        body = kwargs['json']
        self.assertEqual(body['name'], "webodm-splat-{}".format(run.id))
        self.assertEqual(body['archiveSystemDir'], "/corral/output/{}".format(run.id))
        self.assertEqual(body['parameterSet']['appArgs'][0]['arg'], "/scratch/staging/{}/input".format(run.id))
        # No token ends up in the persisted run
        self.assertNotIn(self.token.access_token, json.dumps(run.settings) + run.error)

    def test_submit_without_token_waits_for_signin_without_submitting(self):
        TapisOAuth2Token.objects.all().delete()
        run = self.make_run()
        req = self.submit(run, self.resp(result={'uuid': 'x'}))
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.AWAITING_SIGNIN)
        self.assertTrue(run.snapshot_path)
        req.assert_not_called()

    def test_ambiguous_submission_is_not_retried_and_reconciles(self):
        import requests
        run = self.make_run()
        self.submit(run, side_effect=requests.Timeout())
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.SUBMISSION_UNKNOWN)

        # Submission is not repeated by another delivery of the same task
        req = self.submit(run, self.resp(result={'uuid': 'dup'}))
        req.assert_not_called()

        job = {'uuid': 'job-9', 'name': opensplat.job_name(run), 'appId': 'opensplat-ls6',
               'appVersion': '0.2.0', 'status': 'RUNNING'}
        with mock.patch("app.services.opensplat.requests.request", return_value=self.resp(result=[job])) as req:
            run = opensplat.sync_run(run)
        self.assertEqual((run.state, run.tapis_job_uuid), (SplatRun.RUNNING, 'job-9'))
        self.assertIn('name.eq.webodm-splat-', req.call_args[1]['params']['search'])

    def test_ambiguous_submission_with_no_job_fails_safely(self):
        run = self.make_run(state=SplatRun.SUBMISSION_UNKNOWN)
        with mock.patch("app.services.opensplat.requests.request", return_value=self.resp(result=[])):
            run = opensplat.sync_run(run)
        self.assertEqual(run.state, SplatRun.FAILED)

    # --- sync ----------------------------------------------------------

    def sync(self, run, job):
        with mock.patch("app.services.opensplat.requests.request", return_value=self.resp(result=job)):
            return opensplat.sync_run(run)

    def job_for(self, run, status_, **kwargs):
        job = {'uuid': run.tapis_job_uuid, 'name': opensplat.job_name(run), 'appId': 'opensplat-ls6',
               'appVersion': '0.2.0', 'status': status_}
        job.update(kwargs)
        return job

    def test_status_mapping_and_single_import_dispatch(self):
        run = self.make_run(state=SplatRun.QUEUED, tapis_job_uuid="job-1")
        run = self.sync(run, self.job_for(run, 'RUNNING'))
        self.assertEqual(run.state, SplatRun.RUNNING)
        self.import_mock.assert_not_called()

        run = self.sync(run, self.job_for(run, 'FINISHED'))
        self.assertEqual(run.state, SplatRun.IMPORTING)
        self.import_mock.assert_called_once_with(str(run.id))

        # Syncing again does not queue a second import
        self.sync(run, self.job_for(run, 'FINISHED'))
        self.import_mock.assert_called_once()

    def test_failed_job_hides_remote_message(self):
        run = self.make_run(state=SplatRun.RUNNING, tapis_job_uuid="job-1")
        run = self.sync(run, self.job_for(run, 'FAILED', lastMessage="/scratch/secret/path exploded"))
        self.assertEqual(run.state, SplatRun.FAILED)
        self.assertNotIn("secret", run.error)

    def test_sync_rejects_mismatched_job(self):
        run = self.make_run(state=SplatRun.RUNNING, tapis_job_uuid="job-1")
        with self.assertRaises(opensplat.OpenSplatError):
            self.sync(run, self.job_for(run, 'FINISHED', appId='other-app'))
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.RUNNING)

    def test_expired_token_during_sync_requires_signin(self):
        run = self.make_run(state=SplatRun.RUNNING, tapis_job_uuid="job-1")
        TapisOAuth2Token.objects.all().delete()
        res = self.api.post(self.url("/{}/sync".format(run.id)))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertTrue(res.data['signin_required'])

    def test_resume_after_signin(self):
        run = self.make_run(state=SplatRun.AWAITING_SIGNIN)
        res = self.api.post(self.url("/{}/sync".format(run.id)))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.PREPARING)
        self.stage_mock.assert_called_once_with(str(run.id))

    def test_cancel(self):
        run = self.make_run(state=SplatRun.RUNNING, tapis_job_uuid="job-1")
        with mock.patch("app.services.opensplat.requests.request", return_value=self.resp(result=None)) as req:
            res = self.api.post(self.url("/{}/cancel".format(run.id)))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(req.call_args[0][1].endswith('/v3/jobs/job-1/cancel'))
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.CANCELED)

        # Unknown submissions must be reconciled first
        unknown = self.make_run(state=SplatRun.SUBMISSION_UNKNOWN)
        self.assertEqual(self.api.post(self.url("/{}/cancel".format(unknown.id))).status_code, status.HTTP_409_CONFLICT)

    # --- import --------------------------------------------------------

    def write_result(self, run, content=b'ply-data', task_id=None, tamper=False):
        out_dir = opensplat.run_output_dir(run)
        os.makedirs(out_dir, exist_ok=True)
        ply = os.path.join(out_dir, "opensplat-{}.ply".format(run.tapis_job_uuid))
        with open(ply, 'wb') as f:
            f.write(content)
        manifest = {
            'job_id': run.tapis_job_uuid, 'tapis_job_uuid': run.tapis_job_uuid,
            'app': {'id': 'opensplat-ls6', 'version': '0.2.0'},
            'input_project': "/scratch/staging/{}/input".format(run.id),
            'preparation': {'task_id': task_id or str(self.task.id)},
            'output': {'path': ply, 'bytes': len(content),
                       'sha256': hashlib.sha256(b'other' if tamper else content).hexdigest()},
        }
        with open(os.path.join(out_dir, "opensplat-{}.manifest.json".format(run.tapis_job_uuid)), 'w') as f:
            json.dump(manifest, f)

    def importing_run(self):
        return self.make_run(state=SplatRun.IMPORTING, tapis_job_uuid="job-1")

    def fake_convert(self, content=b'converted'):
        """convert_splats stand-in: installs `content` at the requested destination and returns it"""
        def convert(task_id, splats_file, destination):
            task = Task.objects.get(pk=task_id)
            target = task.assets_path(destination)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, 'wb') as f:
                f.write(content)
            return target
        return mock.patch("worker.tasks.convert_splats", side_effect=convert)

    def active_model(self):
        with open(self.task.get_asset_file_or_stream('splats.rad'), 'rb') as f:
            return f.read()

    def test_import_success_marks_ready_only_after_conversion(self):
        run = self.importing_run()
        self.write_result(run)
        with self.fake_convert() as convert:
            opensplat.import_run(str(run.id))
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.READY)
        task_id, tmp_file, destination = convert.call_args[0]
        self.assertEqual(task_id, self.task.id)
        self.assertFalse(os.path.exists(tmp_file))  # private copy is cleaned up
        # The run owns its version file and became the task's active model
        self.assertEqual(destination, 'splats/runs/{}/model.rad'.format(run.id))
        self.assertEqual(run.model_path, destination)
        self.task.refresh_from_db()
        self.assertEqual(self.task.active_splat_run_id, run.id)
        self.assertIn('splats.rad', self.task.available_assets)
        self.assertEqual(self.active_model(), b'converted')

        # A duplicate delivery does nothing
        with mock.patch("worker.tasks.convert_splats") as convert:
            opensplat.import_run(str(run.id))
        convert.assert_not_called()

    def test_import_conversion_failure_preserves_existing_model(self):
        model = self.task.get_asset_file_or_stream('splats.rad')
        os.makedirs(os.path.dirname(model), exist_ok=True)
        with open(model, 'wb') as f:
            f.write(b'existing')

        run = self.importing_run()
        self.write_result(run)
        with mock.patch("worker.tasks.convert_splats", side_effect=Exception("boom")):
            opensplat.import_run(str(run.id))
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.FAILED)
        self.assertNotIn("boom", run.error)
        with open(model, 'rb') as f:
            self.assertEqual(f.read(), b'existing')
        # The pre-existing model was adopted as a version before the failed import touched anything
        self.task.refresh_from_db()
        legacy = self.task.splat_runs.get(pk=self.task.active_splat_run_id)
        self.assertEqual((legacy.backend, legacy.state), (SplatRun.UPLOAD_BACKEND, SplatRun.READY))
        self.assertTrue(os.path.samefile(model, self.task.assets_path(legacy.model_path)))

    # --- versions ----------------------------------------------------------

    def import_version(self, content, job, **kwargs):
        run = self.make_run(state=SplatRun.IMPORTING, tapis_job_uuid=job, **kwargs)
        self.write_result(run)
        with self.fake_convert(content):
            opensplat.import_run(str(run.id))
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.READY, run.error)
        return run

    def test_each_import_is_a_version_and_the_newest_becomes_active(self):
        first = self.import_version(b'one', 'job-1')
        second = self.import_version(b'two', 'job-2')
        self.task.refresh_from_db()
        self.assertEqual(self.task.active_splat_run_id, second.id)
        self.assertEqual(self.active_model(), b'two')
        for run, content in ((first, b'one'), (second, b'two')):
            with open(self.task.assets_path(run.model_path), 'rb') as f:
                self.assertEqual(f.read(), content)
        # The list reports which version is shown
        data = self.api.get(self.url()).data
        self.assertEqual(data['active_run_id'], str(second.id))
        by_id = {r['id']: r for r in data['runs']}
        self.assertTrue(by_id[str(second.id)]['is_active_model'])
        self.assertFalse(by_id[str(first.id)]['is_active_model'])
        self.assertEqual(by_id[str(first.id)]['model_path'], first.model_path)

    def test_preset_is_recorded_only_when_the_settings_match_it(self):
        balanced = dict(opensplat.PRESETS['balanced'])
        # A true claim is kept
        res = self.api.post(self.url(), dict(balanced, preset='balanced'), format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data['run']['preset'], 'balanced')
        SplatRun.objects.update(state=SplatRun.CANCELED)
        # A false claim becomes custom
        res = self.api.post(self.url(), dict(balanced, preset='fast'), format='json')
        self.assertEqual(res.data['run']['preset'], 'custom')
        SplatRun.objects.update(state=SplatRun.CANCELED)
        # No claim, but the levers match a preset: recognized; validate/densify do not break the match
        res = self.api.post(self.url(), dict(opensplat.PRESETS['fast'], validate=1), format='json')
        self.assertEqual(res.data['run']['preset'], 'fast')
        SplatRun.objects.update(state=SplatRun.CANCELED)
        res = self.api.post(self.url(), dict(opensplat.PRESETS['fast'], sh_degree=3), format='json')
        self.assertEqual(res.data['run']['preset'], 'custom')
        # The list ships the table and the limits the dialog needs
        data = self.api.get(self.url()).data
        self.assertEqual(data['presets'], opensplat.PRESETS)
        self.assertEqual((data['max_pinned'], data['keep_versions']), (opensplat.MAX_PINNED, opensplat.KEEP_VERSIONS))

    def test_pinned_versions_survive_retention_and_are_capped(self):
        runs = [self.import_version(bytes(str(i), 'ascii'), 'job-{}'.format(i)) for i in range(4)]
        oldest = runs[0]
        res = self.api.post(self.url("/{}/pin".format(oldest.id)), {'pinned': 1})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data['run']['pinned'])
        # Only versions with a model can be pinned
        failed = self.make_run(state=SplatRun.FAILED, tapis_job_uuid='job-x')
        self.assertEqual(self.api.post(self.url("/{}/pin".format(failed.id))).status_code, status.HTTP_409_CONFLICT)
        # Cap of MAX_PINNED per task
        for run in runs[1:opensplat.MAX_PINNED]:
            self.assertEqual(self.api.post(self.url("/{}/pin".format(run.id))).status_code, status.HTTP_200_OK)
        res = self.api.post(self.url("/{}/pin".format(runs[opensplat.MAX_PINNED].id)))
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        # Re-pinning an already pinned version is fine; unpinning frees a slot
        self.assertEqual(self.api.post(self.url("/{}/pin".format(oldest.id))).status_code, status.HTTP_200_OK)
        res = self.api.post(self.url("/{}/pin".format(runs[1].id)), {'pinned': 0})
        self.assertFalse(res.data['run']['pinned'])
        self.assertEqual(self.api.post(self.url("/{}/pin".format(runs[opensplat.MAX_PINNED].id))).status_code, status.HTTP_200_OK)
        # Retention: with keep=0 every trained version goes except the active one and the pinned ones
        newest = self.import_version(b'new', 'job-new')
        removed = opensplat.apply_retention(self.task, keep=0)
        pinned_ids = set(self.task.splat_runs.filter(pinned=True).values_list('id', flat=True))
        self.assertTrue(pinned_ids)
        self.assertFalse(pinned_ids & set(removed))
        self.assertIn(runs[1].id, removed)           # unpinned, old
        self.assertNotIn(newest.id, removed)         # active
        for run in runs:
            run.refresh_from_db()
            self.assertEqual(run.state, SplatRun.READY if run.pinned else SplatRun.REMOVED)
        # The user can still delete a pinned version explicitly
        self.assertEqual(self.api.post(self.url("/{}/delete".format(oldest.id))).status_code, status.HTTP_200_OK)
        # Another task's run id is a 404 for pin too; a removed version cannot be pinned
        other = self.make_run(task=self.make_task(self.project), state=SplatRun.READY, tapis_job_uuid='job-o')
        self.assertEqual(self.api.post(self.url("/{}/pin".format(other.id))).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.api.post(self.url("/{}/pin".format(oldest.id))).status_code, status.HTTP_409_CONFLICT)
        oldest.refresh_from_db()
        self.assertFalse(oldest.pinned)   # deleting cleared the pin
        # JSON false and the string 'false' both unpin; a viewer cannot pin at all
        res = self.api.post(self.url("/{}/pin".format(runs[2].id)), {'pinned': False}, format='json')
        self.assertFalse(res.data['run']['pinned'])
        self.api.post(self.url("/{}/pin".format(runs[2].id)))
        res = self.api.post(self.url("/{}/pin".format(runs[2].id)), {'pinned': 'false'})
        self.assertFalse(res.data['run']['pinned'])
        viewer = User.objects.create_user("pin-viewer", password="pw")
        assign_perm('view_project', viewer, self.project)
        c = APIClient()
        c.force_authenticate(user=viewer)
        self.assertIn(c.post(self.url("/{}/pin".format(runs[2].id))).status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))
        runs[2].refresh_from_db()
        self.assertFalse(runs[2].pinned)

    def test_model_sizes_and_ply_download(self):
        run = self.import_version(b'one', 'job-1')
        self.assertEqual(run.model_bytes, 3)
        data = self.api.get(self.url()).data
        entry = next(r for r in data['runs'] if r['id'] == str(run.id))
        self.assertEqual((entry['model_bytes'], entry['ply_bytes']), (3, len(b'ply-data')))
        # The trained PLY downloads as an attachment
        res = self.api.get(self.url("/{}/model.ply".format(run.id)))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('attachment', res['Content-Disposition'])
        self.assertIn('.ply', res['Content-Disposition'])
        body = b''.join(res.streaming_content) if getattr(res, 'streaming_content', None) is not None else res.content
        self.assertEqual(body, b'ply-data')
        # A project viewer can download it too; an outsider cannot see the task
        viewer = User.objects.create_user("viewer2", password="pw")
        assign_perm('view_project', viewer, self.project)
        c = APIClient()
        c.force_authenticate(user=viewer)
        self.assertEqual(c.get(self.url("/{}/model.ply".format(run.id))).status_code, status.HTTP_200_OK)
        outsider = User.objects.create_user("outsider2", password="pw")
        c.force_authenticate(user=outsider)
        self.assertIn(c.get(self.url("/{}/model.ply".format(run.id))).status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))
        # An uploaded version has no training output (but records its model size)
        uploaded = opensplat.install_uploaded_model(self.task, self.user, self._tmp_model(b'up'))
        self.assertEqual(uploaded.model_bytes, 2)
        self.assertEqual(self.api.get(self.url("/{}/model.ply".format(uploaded.id))).status_code, status.HTTP_404_NOT_FOUND)
        # A PLY swapped for a symlink that points outside the output directory is refused, not served
        ply = os.path.join(opensplat.run_output_dir(run), "opensplat-job-1.ply")
        outside = os.path.join(self.root, "outside.ply")
        with open(outside, 'wb') as f:
            f.write(b'secret')
        os.unlink(ply)
        os.symlink(outside, ply)
        self.assertEqual(self.api.get(self.url("/{}/model.ply".format(run.id))).status_code, status.HTTP_404_NOT_FOUND)
        # A cleaned output directory is reported, not guessed
        shutil.rmtree(opensplat.run_output_dir(run))
        self.assertEqual(self.api.get(self.url("/{}/model.ply".format(run.id))).status_code, status.HTTP_404_NOT_FOUND)
        entry = next(r for r in self.api.get(self.url()).data['runs'] if r['id'] == str(run.id))
        self.assertEqual(entry['ply_bytes'], 0)

    def _tmp_model(self, content):
        path = os.path.join(self.root, 'upload-{}.rad'.format(len(content)))
        with open(path, 'wb') as f:
            f.write(content)
        return path

    def test_active_poll_is_lightweight(self):
        # No run: nothing to show, and a legacy model is NOT adopted by the poll
        model = self.task.get_asset_file_or_stream('splats.rad')
        os.makedirs(os.path.dirname(model), exist_ok=True)
        with open(model, 'wb') as f:
            f.write(b'legacy')
        res = self.api.get(self.url("?active=1"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIsNone(res.data['run'])
        self.assertIsNone(res.data['active_run_id'])
        self.assertNotIn('runs', res.data)
        self.assertEqual(self.task.splat_runs.count(), 0)
        # The full list adopts it and records its size
        self.api.get(self.url())
        adopted = self.task.splat_runs.get()
        self.assertEqual(adopted.model_bytes, len(b'legacy'))
        SplatRun.objects.filter(pk=adopted.pk).update(state=SplatRun.REMOVED)
        self.task.active_splat_run = None
        self.task.save()
        # Outsiders cannot poll
        c = APIClient()
        c.force_authenticate(user=User.objects.create_user("poll-outsider", password="pw"))
        self.assertIn(c.get(self.url("?active=1")).status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))
        # Importing counts as in progress
        importing = self.make_run(state=SplatRun.IMPORTING, tapis_job_uuid='job-i')
        self.assertEqual(self.api.get(self.url("?active=1")).data['run']['state'], 'importing')
        SplatRun.objects.filter(pk=importing.pk).update(state=SplatRun.FAILED)
        # An in-progress run is reported with its progress; finished runs are not
        run = self.make_run(state=SplatRun.RUNNING, tapis_job_uuid='job-1', progress={'iteration': 10, 'total': 100})
        res = self.api.get(self.url("?active=1"))
        self.assertEqual(res.data['run']['id'], str(run.id))
        self.assertEqual(res.data['run']['progress'], {'iteration': 10, 'total': 100})
        SplatRun.objects.filter(pk=run.pk).update(state=SplatRun.FAILED)
        res = self.api.get(self.url("?active=1"))
        self.assertIsNone(res.data['run'])
        # ... but the newest run having failed is reported so the chip can stay until dismissed
        self.assertEqual(res.data['failed_run']['id'], str(run.id))
        SplatRun.objects.filter(pk=run.pk).update(state=SplatRun.CANCELED)
        self.assertIsNone(self.api.get(self.url("?active=1")).data['failed_run'])

    def test_a_run_that_is_not_made_active_leaves_the_shown_version(self):
        """WS1.7: make_active false keeps the active version and its model file."""
        first = self.import_version(b'one', 'job-1')
        second = self.import_version(b'two', 'job-2', make_active=False)
        self.task.refresh_from_db()
        self.assertEqual(self.task.active_splat_run_id, first.id)
        self.assertEqual(self.active_model(), b'one')
        with open(self.task.assets_path(second.model_path), 'rb') as f:
            self.assertEqual(f.read(), b'two')
        by_id = {r['id']: r for r in self.api.get(self.url()).data['runs']}
        self.assertFalse(by_id[str(second.id)]['is_active_model'])
        self.assertTrue(by_id[str(second.id)]['has_model'])
        # The size counts the new version's file
        sizes = Task.objects.get(pk=self.task.pk).size
        self.assertGreater(sizes, 0)
        # It can still be shown later
        opensplat.activate_run(second)
        self.assertEqual(self.active_model(), b'two')

    def test_a_task_with_no_shown_version_shows_the_new_one_anyway(self):
        run = self.import_version(b'one', 'job-1', make_active=False)
        self.task.refresh_from_db()
        self.assertEqual(self.task.active_splat_run_id, run.id)
        self.assertEqual(self.active_model(), b'one')

    def test_retention_preview_when_the_shown_version_is_kept(self):
        """WS1.7: the kept-active preview names exactly what such an import removes."""
        runs = [self.import_version(str(i).encode(), 'job-{}'.format(i)) for i in range(6)]
        opensplat.activate_run(SplatRun.objects.get(pk=runs[0].id))  # the oldest is shown
        data = self.api.get(self.url()).data
        # Becoming active: the shown version stops being exempt, and as the oldest it goes.
        self.assertEqual(data['would_remove'], [str(runs[0].id)])
        # Kept active: it stays exempt and the new run takes a slot, so the next oldest goes.
        predicted = data['would_remove_kept_active']
        self.assertEqual(predicted, [str(runs[1].id)])
        self.import_version(b'new', 'job-new', make_active=False)
        removed = [str(r.id) for r in runs if SplatRun.objects.get(pk=r.id).state == SplatRun.REMOVED]
        self.assertEqual(removed, predicted)
        self.task.refresh_from_db()
        self.assertEqual(self.task.active_splat_run_id, runs[0].id)
        self.assertEqual(self.active_model(), b'0')

    def test_retention_preview_names_exactly_what_the_next_import_removes(self):
        runs = [self.import_version(str(i).encode(), 'job-{}'.format(i)) for i in range(7)]
        # Six versions are left (the oldest went with the seventh import). The active one stops
        # being exempt once a new run takes over, so the oldest of the six is named.
        predicted = self.api.get(self.url()).data['would_remove']
        self.assertEqual(predicted, [str(runs[1].id)])
        # Pinned versions are exempt
        pinned = opensplat.pin_run(SplatRun.objects.get(pk=runs[1].id))
        self.assertEqual(self.api.get(self.url()).data['would_remove'], [])
        opensplat.pin_run(pinned, False)
        self.import_version(b'new', 'job-new')
        removed = [str(r.id) for r in runs[1:] if SplatRun.objects.get(pk=r.id).state == SplatRun.REMOVED]
        self.assertEqual(removed, predicted)

    def test_activate_switches_the_materialized_model_under_the_pointer(self):
        first = self.import_version(b'one', 'job-1')
        self.import_version(b'two', 'job-2')
        res = self.api.post(self.url("/{}/activate".format(first.id)))
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data['active_run_id'], str(first.id))
        self.assertEqual(self.active_model(), b'one')
        # Runs without a model, and runs of other tasks, cannot be activated
        failed = self.make_run(state=SplatRun.FAILED, tapis_job_uuid='job-3')
        self.assertEqual(self.api.post(self.url("/{}/activate".format(failed.id))).status_code, status.HTTP_409_CONFLICT)
        other = self.make_run(task=self.make_task(self.project), state=SplatRun.READY, tapis_job_uuid='job-4')
        self.assertEqual(self.api.post(self.url("/{}/activate".format(other.id))).status_code, status.HTTP_404_NOT_FOUND)
        # Viewers can see versions but not change them
        reader = User.objects.create_user("versions-reader", password="pw")
        assign_perm('view_project', reader, self.project)
        api = APIClient(); api.force_authenticate(user=reader)
        self.assertEqual(api.get(self.url()).status_code, status.HTTP_200_OK)
        for action in ('activate', 'delete'):
            self.assertIn(api.post(self.url("/{}/{}".format(first.id, action))).status_code,
                          (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))
        self.assertEqual(SplatRun.objects.get(pk=first.id).state, SplatRun.READY)

    def test_delete_removes_files_and_falls_back_to_the_newest_remaining_version(self):
        first = self.import_version(b'one', 'job-1')
        second = self.import_version(b'two', 'job-2')
        third = self.import_version(b'three', 'job-3')
        for run in (first, second, third):
            os.makedirs(os.path.dirname(opensplat.run_input_dir(run)), exist_ok=True)
        # Deleting the active version: the newest remaining one takes over, its files are gone
        res = self.api.post(self.url("/{}/delete".format(third.id)))
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data['active_run_id'], str(second.id))
        self.assertNotIn('warning', res.data)
        self.assertEqual(self.active_model(), b'two')
        self.assertFalse(os.path.exists(self.task.assets_path(third.model_path)))
        self.assertFalse(os.path.exists(opensplat.run_output_dir(third)))
        self.assertFalse(os.path.exists(os.path.dirname(opensplat.run_input_dir(third))))
        third.refresh_from_db()
        self.assertEqual((third.state, third.model_path), (SplatRun.REMOVED, third.model_path))
        # An inactive version: the pointer does not move
        res = self.api.post(self.url("/{}/delete".format(first.id)))
        self.assertEqual(res.data['active_run_id'], str(second.id))
        self.assertEqual(self.active_model(), b'two')
        # The last one: no model left at all
        res = self.api.post(self.url("/{}/delete".format(second.id)))
        self.assertIsNone(res.data['active_run_id'])
        self.task.refresh_from_db()
        self.assertIsNone(self.task.active_splat_run_id)
        self.assertNotIn('splats.rad', self.task.available_assets)
        self.assertFalse(os.path.exists(self.task.get_asset_file_or_stream('splats.rad')))
        # A run that is still training cannot be deleted
        running = self.make_run(state=SplatRun.RUNNING, tapis_job_uuid='job-9')
        self.assertEqual(self.api.post(self.url("/{}/delete".format(running.id))).status_code, status.HTTP_409_CONFLICT)

    def test_delete_reports_files_it_could_not_remove(self):
        run = self.import_version(b'one', 'job-1')
        out = opensplat.run_output_dir(run)
        with mock.patch("app.services.opensplat.shutil.rmtree", side_effect=lambda path, onerror=None: onerror(os.rmdir, path, None)):
            res = self.api.post(self.url("/{}/delete".format(run.id)))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('warning', res.data)
        self.assertTrue(os.path.isdir(out))
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.REMOVED)

    def test_retention_keeps_the_newest_five_trained_versions_plus_the_active_one(self):
        runs = [self.import_version(str(i).encode(), 'job-{}'.format(i)) for i in range(7)]
        # 7 trained versions: the active (newest) one plus the newest 5 others stay, the oldest goes
        states = {r.id: SplatRun.objects.get(pk=r.id).state for r in runs}
        self.assertEqual([states[r.id] for r in runs], [SplatRun.REMOVED] + [SplatRun.READY] * 6)
        self.assertFalse(os.path.exists(self.task.assets_path(runs[0].model_path)))
        # An old version that is active survives a tighter window; the newest N others stay
        opensplat.activate_run(SplatRun.objects.get(pk=runs[1].id))
        self.assertEqual(sorted(opensplat.apply_retention(self.task, keep=3)), sorted([runs[2].id, runs[3].id]))
        kept = list(self.task.splat_runs.filter(state=SplatRun.READY).order_by('created_at').values_list('tapis_job_uuid', flat=True))
        self.assertEqual(kept, ['job-1', 'job-4', 'job-5', 'job-6'])
        self.assertEqual(self.active_model(), b'1')
        # Uploaded versions are never evicted
        upload = SplatRun.objects.create(task=self.task, user=self.user, state=SplatRun.READY, backend=SplatRun.UPLOAD_BACKEND,
                                         settings={}, model_path='splats/runs/placeholder/model.rad')
        SplatRun.objects.filter(pk=upload.pk).update(created_at=timezone.now() - timezone.timedelta(days=400))
        opensplat.apply_retention(self.task)
        self.assertEqual(SplatRun.objects.get(pk=upload.pk).state, SplatRun.READY)

    def test_retention_failure_never_fails_the_import(self):
        self.import_version(b'one', 'job-1')
        with mock.patch("app.services.opensplat._locked_task", side_effect=Exception("db hiccup")) as locked:
            self.assertEqual(opensplat.apply_retention(self.task), [])
        locked.assert_called()

    def test_legacy_model_is_adopted_lazily_and_only_once(self):
        model = self.task.get_asset_file_or_stream('splats.rad')
        os.makedirs(os.path.dirname(model), exist_ok=True)
        with open(model, 'wb') as f:
            f.write(b'legacy')
        self.task.update_available_assets_field(commit=True)
        self.assertEqual(self.task.splat_runs.count(), 0)
        # Listing the runs adopts it, attributed to the project owner
        data = self.api.get(self.url()).data
        self.task.refresh_from_db()
        run = self.task.splat_runs.get()
        self.assertEqual(data['active_run_id'], str(run.id))
        self.assertEqual((run.backend, run.state, run.user_id), (SplatRun.UPLOAD_BACKEND, SplatRun.READY, self.project.owner_id))
        self.assertTrue(os.path.samefile(model, self.task.assets_path(run.model_path)))
        self.api.get(self.url())
        self.assertEqual(self.task.splat_runs.count(), 1)
        # A later import keeps the adopted version viewable
        new = self.import_version(b'new', 'job-1')
        self.assertEqual(self.active_model(), b'new')
        with open(self.task.assets_path(run.model_path), 'rb') as f:
            self.assertEqual(f.read(), b'legacy')
        self.assertEqual(self.api.post(self.url("/{}/activate".format(run.id))).status_code, status.HTTP_200_OK)
        self.assertEqual(self.active_model(), b'legacy')

    def test_pointer_is_read_only_and_not_copied_by_duplicate(self):
        run = self.import_version(b'one', 'job-1')
        other = self.make_run(task=self.make_task(self.project), state=SplatRun.READY, tapis_job_uuid='job-2')
        res = self.api.patch("/api/projects/{}/tasks/{}/".format(self.project.id, self.task.id), {'active_splat_run': str(other.id)}, format='json')
        self.assertIn(res.status_code, (status.HTTP_200_OK, status.HTTP_400_BAD_REQUEST))
        self.task.refresh_from_db()
        self.assertEqual(self.task.active_splat_run_id, run.id)
        copy = self.task.duplicate()
        self.assertIsNone(copy.active_splat_run_id)
        self.assertEqual(copy.splat_runs.count(), 0)
        # The hard-linked legacy file still shows a model on the copy
        self.assertIn('splats.rad', copy.available_assets)
        with open(copy.get_asset_file_or_stream('splats.rad'), 'rb') as f:
            self.assertEqual(f.read(), b'one')

    def test_import_reclaims_the_snapshot_and_a_failed_import_leaves_no_model_behind(self):
        run = self.make_run(state=SplatRun.IMPORTING, tapis_job_uuid='job-1')
        staging = os.path.dirname(opensplat.run_input_dir(run))
        os.makedirs(staging)
        self.write_result(run)
        with self.fake_convert(b'one'):
            opensplat.import_run(str(run.id))
        self.assertFalse(os.path.exists(staging))                       # snapshot reclaimed once READY
        self.assertTrue(os.path.isdir(opensplat.run_output_dir(run)))    # training output stays
        # Conversion lands but the run was canceled meanwhile: no version file survives, pointer untouched
        other = self.make_run(state=SplatRun.IMPORTING, tapis_job_uuid='job-2')
        self.write_result(other)
        def convert_then_cancel(task_id, splats_file, destination):
            target = self.task.assets_path(destination)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            open(target, 'wb').write(b'late')
            SplatRun.objects.filter(pk=other.pk).update(state=SplatRun.CANCELED)
        with mock.patch("worker.tasks.convert_splats", side_effect=convert_then_cancel):
            opensplat.import_run(str(other.id))
        self.assertFalse(os.path.exists(os.path.dirname(self.task.assets_path(opensplat.run_model_relpath(other)))))
        self.task.refresh_from_db()
        self.assertEqual(self.task.active_splat_run_id, run.id)
        self.assertEqual(self.active_model(), b'one')

    def test_delete_skips_a_sibling_whose_file_is_missing(self):
        first = self.import_version(b'one', 'job-1')
        second = self.import_version(b'two', 'job-2')
        third = self.import_version(b'three', 'job-3')
        os.unlink(self.task.assets_path(second.model_path))              # damaged on disk
        res = self.api.post(self.url("/{}/delete".format(third.id)))
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data['active_run_id'], str(first.id))
        self.assertEqual(self.active_model(), b'one')

    def test_pointer_and_file_stay_consistent_when_the_swap_fails(self):
        first = self.import_version(b'one', 'job-1')
        second = self.import_version(b'two', 'job-2')
        with mock.patch("app.services.opensplat._materialize", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                opensplat.activate_run(first)
        self.task.refresh_from_db()
        self.assertEqual(self.task.active_splat_run_id, second.id)
        self.assertEqual(self.active_model(), b'two')
        self.assertIn('splats.rad', self.task.available_assets)

    def test_duplicate_keeps_only_the_materialized_model(self):
        first = self.import_version(b'one', 'job-1')
        copy = self.task.duplicate()
        self.assertFalse(os.path.exists(copy.assets_path('splats', 'runs')))
        self.assertTrue(os.path.isfile(copy.get_asset_file_or_stream('splats.rad')))
        # Listing adopts it as the copy's own first version, owned by the project owner
        self.api.get("/api/projects/{}/tasks/{}/splats/runs".format(self.project.id, copy.id))
        copy.refresh_from_db()
        adopted = copy.splat_runs.get()
        self.assertEqual((adopted.backend, adopted.user_id), (SplatRun.UPLOAD_BACKEND, self.project.owner_id))
        self.assertEqual(copy.active_splat_run_id, adopted.id)
        self.assertTrue(os.path.isfile(self.task.assets_path(first.model_path)))

    def test_viewer_run_parameter_accepts_only_uuids(self):
        from django.test import RequestFactory
        from app.views.app import _splat_run_param
        rf = RequestFactory()
        good = '11111111-1111-4111-8111-111111111111'
        self.assertEqual(_splat_run_param(rf.get('/3d/', {'run': good})), good)
        for bad in ('', 'x' * 36, good + '\n', '../../etc/passwd', '-' * 36):
            self.assertEqual(_splat_run_param(rf.get('/3d/', {'run': bad})), '', repr(bad))

    def test_task_delete_removes_run_directories(self):
        run = self.import_version(b'one', 'job-1')
        staging = os.path.dirname(opensplat.run_input_dir(run))
        os.makedirs(staging, exist_ok=True)
        out = opensplat.run_output_dir(run)
        self.assertTrue(os.path.isdir(out))
        self.task.delete()
        self.assertFalse(os.path.exists(out))
        self.assertFalse(os.path.exists(staging))

    def test_import_rejects_bad_results(self):
        cases = [
            dict(tamper=True),                       # checksum mismatch
            dict(task_id="00000000-0000-0000-0000-000000000000"),  # wrong task
        ]
        for kwargs in cases:
            run = self.make_run(state=SplatRun.IMPORTING, tapis_job_uuid="job-{}".format(len(kwargs)), )
            self.write_result(run, **kwargs)
            with mock.patch("worker.tasks.convert_splats") as convert:
                opensplat.import_run(str(run.id))
            convert.assert_not_called()
            run.refresh_from_db()
            self.assertEqual(run.state, SplatRun.FAILED)
            SplatRun.objects.filter(pk=run.pk).update(state=SplatRun.CANCELED)

    def test_import_rejects_missing_provenance_and_symlinks(self):
        run = self.importing_run()
        out_dir = opensplat.run_output_dir(run)
        os.makedirs(out_dir)
        outside = os.path.join(self.root, 'evil.ply')
        with open(outside, 'wb') as f:
            f.write(b'evil')
        os.symlink(outside, os.path.join(out_dir, "opensplat-job-1.ply"))
        with mock.patch("worker.tasks.convert_splats") as convert:
            opensplat.import_run(str(run.id))
        convert.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.FAILED)

    def test_import_rejects_oversized_result(self):
        run = self.importing_run()
        self.write_result(run, content=b'12345')
        with override_settings(OPENSPLAT_MAX_RESULT_BYTES=2), mock.patch("worker.tasks.convert_splats") as convert:
            opensplat.import_run(str(run.id))
        convert.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.FAILED)

    # --- recovery, reconciliation, cleanup -----------------------------

    def age(self, run, **delta):
        SplatRun.objects.filter(pk=run.pk).update(updated_at=timezone.now() - timezone.timedelta(**delta))

    def test_stale_import_is_requeued_but_fresh_one_is_not(self):
        run = self.make_run(state=SplatRun.IMPORTING, tapis_job_uuid="job-1", conversion_celery_id='claimed')
        opensplat.sync_run(run)
        self.import_mock.assert_not_called()

        self.age(run, hours=1)
        run.refresh_from_db()
        opensplat.sync_run(run)
        self.import_mock.assert_called_once_with(str(run.id))
        run.refresh_from_db()
        self.assertEqual(run.conversion_celery_id, '')

        # The re-dispatched import can claim and finish
        self.write_result(run)
        with self.fake_convert():
            opensplat.import_run(str(run.id))
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.READY)

    def test_reconciler_advances_runs_and_skips_signed_out_owners(self):
        run = self.make_run(state=SplatRun.RUNNING, tapis_job_uuid="job-1")
        with mock.patch("app.services.opensplat.requests.request",
                        return_value=self.resp(result=self.job_for(run, 'FINISHED'))):
            opensplat.reconcile_runs()
        run.refresh_from_db()
        self.assertEqual(run.state, SplatRun.IMPORTING)
        self.import_mock.assert_called_once_with(str(run.id))

        other = self.make_task(self.project)
        waiting = self.make_run(task=other, state=SplatRun.RUNNING, tapis_job_uuid="job-2")
        TapisOAuth2Token.objects.all().delete()
        with mock.patch("app.services.opensplat.requests.request") as req:
            opensplat.reconcile_runs()
        req.assert_not_called()
        waiting.refresh_from_db()
        self.assertEqual(waiting.state, SplatRun.RUNNING)

    def test_reconciler_is_a_noop_when_disabled(self):
        self.make_run(state=SplatRun.RUNNING, tapis_job_uuid="job-1")
        with override_settings(OPENSPLAT_ENABLED=False), mock.patch("app.services.opensplat.requests.request") as req:
            opensplat.reconcile_runs()
        req.assert_not_called()

    def created(self, run, **delta):
        SplatRun.objects.filter(pk=run.pk).update(created_at=timezone.now() - timezone.timedelta(**delta))

    def test_cleanup_removes_only_old_failed_runs_and_orphans_never_versions(self):
        ready = self.make_run(state=SplatRun.READY, model_path='splats/runs/x/model.rad')
        old_failed = self.make_run(task=self.make_task(self.project), state=SplatRun.FAILED)
        recent_failed = self.make_run(task=self.make_task(self.project), state=SplatRun.FAILED)
        removed = self.make_run(task=self.make_task(self.project), state=SplatRun.REMOVED)
        active = self.make_run(task=self.make_task(self.project), state=SplatRun.RUNNING)
        dirs = {}
        for r in (ready, old_failed, recent_failed, removed, active):
            dirs[r.id] = (os.path.dirname(opensplat.run_input_dir(r)), opensplat.run_output_dir(r))
            for d in dirs[r.id]:
                os.makedirs(d)
        for r in (ready, old_failed, removed, active):
            self.age(r, days=60)
        # Created long ago but failed only now: still inside the grace period
        self.created(recent_failed, days=60)
        # A directory whose run row no longer exists (task deleted before versions) is an orphan
        orphan = os.path.join(self.root, 'output', '11111111-1111-4111-8111-111111111111')
        os.makedirs(orphan)
        os.utime(orphan, (0, 0))
        fresh_orphan = os.path.join(self.root, 'output', '22222222-2222-4222-8222-222222222222')
        os.makedirs(fresh_orphan)

        outside = os.path.join(self.root, 'precious')
        os.makedirs(outside)
        os.symlink(outside, os.path.join(self.root, 'output', 'link'))

        removable = opensplat.cleanup_runs(30, dry_run=True)
        self.assertEqual(sorted(removable), sorted(list(dirs[old_failed.id]) + list(dirs[removed.id]) + [orphan]))
        self.assertTrue(all(os.path.isdir(d) for d in dirs[old_failed.id]))

        opensplat.cleanup_runs(30)
        for r in (old_failed, removed):
            self.assertFalse(any(os.path.exists(d) for d in dirs[r.id]))
        for r in (ready, recent_failed, active):
            self.assertTrue(all(os.path.isdir(d) for d in dirs[r.id]), r.state)
        self.assertFalse(os.path.exists(orphan))
        self.assertTrue(os.path.isdir(fresh_orphan))
        self.assertTrue(os.path.isdir(outside))

