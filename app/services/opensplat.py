import hashlib
import json
import logging
import os
import re
import shutil
import stat
import tempfile
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from app.geoutils import get_rtc_offset
from app.models import SplatRun, TapisOAuth2Token, Task
from app.splats import normalize_camera_id

logger = logging.getLogger('app.logger')

MANIFEST_NAME = 'webodm-input.json'
# OpenSplat trains to 30000 iterations by default; 7000 is the usual mid-quality checkpoint and keeps a
# first run around ten minutes on an A100. A 100-iteration run only nudges the sparse points.
DEFAULT_ITERATIONS = 7000
MAX_ITERATIONS = 30000
# Optional training levers. Integers only, so the grant's canonical JSON agrees with ClusterODX and the
# worker; 0 means "let OpenSplat decide" where noted. Ranges are shared with both of them.
DEFAULT_SH_DEGREE = 3                 # spherical harmonics degree, 1..3 (lower = smaller model)
DEFAULT_MAX_GAUSSIANS = 5000000       # 0 = unlimited
MAX_MAX_GAUSSIANS = 20000000
DEFAULT_DENSIFY_UNTIL = 0             # 0 = OpenSplat's default (min(15000, half of the iterations))
DEFAULT_SEED_POINTS = 125000          # points sampled from the dense cloud to seed the model
MIN_SEED_POINTS = 10000
MAX_SEED_POINTS = 2000000
DEFAULT_IMAGE_SIZE = 1920
MAX_IMAGE_SIZE = 4096
MAX_METADATA_BYTES = 64 * 1024 * 1024
HASH_BLOCK = 1024 * 1024
# An import with no progress for this long is assumed to have lost its worker
STALE_IMPORT_SECONDS = 600
# Trained versions kept per task besides the active one; uploads are never evicted automatically
KEEP_VERSIONS = 5
MAX_PINNED = 3                        # pinned versions per task; pinned versions are never auto-evicted
PRESET_CUSTOM = 'custom'
# Quality presets are bundles of the levers above. The resolved settings are what is stored and
# trained; the preset name is kept for display. Starting values from the design spec; one run per
# preset on the acceptance task is still owed before they are frozen.
PRESETS = {
    'fast': {'num_iterations': 7000, 'image_size': 1920, 'sh_degree': 1, 'seed_points': 125000, 'max_gaussians': 2000000, 'densify_until': 0},
    'balanced': {'num_iterations': 15000, 'image_size': 2560, 'sh_degree': 2, 'seed_points': 250000, 'max_gaussians': 5000000, 'densify_until': 0},
    'best': {'num_iterations': 30000, 'image_size': 3840, 'sh_degree': 3, 'seed_points': 500000, 'max_gaussians': 0, 'densify_until': 0},
}
UUID_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')

# Tapis job status -> SplatRun state (BLOCKED/PAUSED keep the current state)
TAPIS_STATE_MAP = {
    'PENDING': SplatRun.QUEUED,
    'PROCESSING_INPUTS': SplatRun.QUEUED,
    'STAGING_INPUTS': SplatRun.QUEUED,
    'STAGING_JOB': SplatRun.QUEUED,
    'SUBMITTING_JOB': SplatRun.QUEUED,
    'QUEUED': SplatRun.QUEUED,
    'RUNNING': SplatRun.RUNNING,
    'ARCHIVING': SplatRun.RUNNING,
    'FINISHED': SplatRun.IMPORTING,
    'FAILED': SplatRun.FAILED,
    'CANCELLED': SplatRun.CANCELED,
}


class OpenSplatError(Exception):
    """Raised with a message that is safe to show to users"""


class SigninRequired(OpenSplatError):
    pass


class SubmissionUnknown(OpenSplatError):
    """The Tapis job may or may not exist"""


def is_configured():
    common = bool(settings.OPENSPLAT_ENABLED and settings.OPENSPLAT_STAGING_ROOT and
                  settings.OPENSPLAT_OUTPUT_ROOT)
    if settings.OPENSPLAT_BACKEND == 'clusterodx':
        from .nodesplat import configured
        return common and configured()
    return bool(common and settings.OPENSPLAT_BACKEND == 'direct_tapis' and settings.TAPIS_BASE_URL and
                settings.OPENSPLAT_STAGING_LS6_ROOT and settings.OPENSPLAT_OUTPUT_ARCHIVE_ROOT)


def run_input_dir(run):
    return os.path.join(settings.OPENSPLAT_STAGING_ROOT, str(run.id), 'input')


def run_input_dir_ls6(run):
    return os.path.join(settings.OPENSPLAT_STAGING_LS6_ROOT, str(run.id), 'input')


def run_output_dir(run):
    return os.path.join(settings.OPENSPLAT_OUTPUT_ROOT, str(run.id))


def run_output_dir_archive(run):
    return os.path.join(settings.OPENSPLAT_OUTPUT_ARCHIVE_ROOT, str(run.id))


def job_name(run):
    return "webodm-splat-{}".format(run.id)


# ---- splat versions ------------------------------------------------------------------------
# Every READY run owns an immutable converted model at assets/splats/runs/<run id>/model.rad. The
# task's active version is additionally materialized at assets/splats/model.rad (a hard link, or a
# copy), which is what ASSETS_MAP['splats.rad'], exports, all.zip and task duplication keep reading.

def version_relpath(run_id):
    return 'splats/runs/{}/model.rad'.format(run_id)


def run_model_relpath(run):
    return version_relpath(run.id)


def run_model_path(run, task=None):
    """Absolute path of a version's model; refuses a stored path that does not belong to this run"""
    task = task or run.task
    if not run.model_path or run.model_path != run_model_relpath(run):
        raise VersionUnavailable(_("This version has no model."))
    return task.assets_path(run.model_path)


def active_model_path(task):
    """The materialized model of the active version (ASSETS_MAP['splats.rad'])"""
    return task.get_asset_file_or_stream('splats.rad')


class VersionUnavailable(OpenSplatError):
    """The version cannot be activated or shown (no model, still running, removed)"""


class PinLimitReached(OpenSplatError):
    """The task already has MAX_PINNED pinned versions"""


def _link_or_copy(source, destination):
    try:
        os.link(source, destination)
    except OSError:
        shutil.copyfile(source, destination)


def _file_size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _materialize(task, source):
    """Atomically make `source` the task's splats/model.rad"""
    target = active_model_path(task)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = os.path.join(os.path.dirname(target), '.model.{}.tmp'.format(uuid.uuid4().hex))
    try:
        _link_or_copy(source, tmp)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _refresh_task_size(task):
    """Size changes happen on disk outside the pointer transaction; recount once the files have settled"""
    task.update_size()
    Task.objects.filter(pk=task.pk).update(size=task.size)


def _point_task_at(task, run):
    """
    Caller holds the task lock. Moves the pointer and then materializes the run's model (or clears
    it). The file swap is the last statement on purpose: if it raises, the transaction rolls back
    and splats/model.rad is untouched, so the pointer and the file never disagree.
    """
    source = run_model_path(run, task) if run is not None else None
    task.active_splat_run_id = run.id if run else None
    wanted = set(task.available_assets) - {'splats.rad'} | ({'splats.rad'} if run else set())
    task.available_assets = [asset for asset in Task.ASSETS_MAP if asset in wanted]
    Task.objects.filter(pk=task.pk).update(active_splat_run=run, available_assets=task.available_assets)
    if run is None:
        target = active_model_path(task)
        if os.path.isfile(target):
            os.unlink(target)
    else:
        _materialize(task, source)


def _locked_task(task_id):
    # Lock the task row only; the joined project row stays free for everything else
    return Task.objects.select_for_update(of=('self',)).select_related('project').get(pk=task_id)


def _newest_version(task, exclude=None):
    """The newest READY version whose model file still exists, or None"""
    qs = task.splat_runs.filter(state=SplatRun.READY).exclude(model_path='')
    if exclude is not None:
        qs = qs.exclude(pk=exclude)
    for run in qs.order_by('-created_at'):
        if run.model_path == run_model_relpath(run) and os.path.isfile(task.assets_path(run.model_path)):
            return run
        logger.warning("Splat version %s of task %s has no model file; skipping it", run.id, task.id)
    return None


def adopt_legacy_model(task):
    """
    A task converted before versions existed has splats/model.rad and no version row. Wrap that
    file in an uploaded version (hard link, the legacy file stays in place) owned by the project
    owner and point the task at it. Idempotent; a no-op for tasks that already have an active
    version or no legacy model.
    """
    legacy = active_model_path(task)
    if task.active_splat_run_id or not os.path.isfile(legacy):
        return None
    with transaction.atomic():
        task = _locked_task(task.pk)
        if task.active_splat_run_id or not os.path.isfile(legacy):
            return None
        run_id = uuid.uuid4()
        target = task.assets_path(version_relpath(run_id))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        _link_or_copy(legacy, target)
        try:
            run = SplatRun.objects.create(id=run_id, task=task, user=task.project.owner, state=SplatRun.READY,
                                          backend=SplatRun.UPLOAD_BACKEND, settings={}, model_path=version_relpath(run_id),
                                          model_bytes=_file_size(target))
            Task.objects.filter(pk=task.pk).update(active_splat_run=run)
        except Exception:
            shutil.rmtree(os.path.dirname(target), ignore_errors=True)
            raise
    _refresh_task_size(task)
    logger.info("Adopted the legacy splat model of task %s as version %s", task.id, run_id)
    return run


def finalize_model(run, state_from=SplatRun.IMPORTING):
    """
    The run's converted model is at run_model_relpath(run): record it and mark the run READY, in one
    transaction under the task lock. It becomes the task's active version unless the user asked to
    keep the current one (`make_active` false, WS1.7); a task with no active version always shows it.
    """
    with transaction.atomic():
        task = _locked_task(run.task_id)
        relpath = run_model_relpath(run)
        if not os.path.isfile(task.assets_path(relpath)):
            raise OpenSplatError(_("The converted model is missing."))
        if not SplatRun.objects.filter(pk=run.pk, state=state_from) \
                .update(state=SplatRun.READY, error='', model_path=relpath, updated_at=timezone.now(),
                        model_bytes=_file_size(task.assets_path(relpath))):
            raise OpenSplatError(_("This run is no longer being imported."))
        run.refresh_from_db()
        if run.make_active or task.active_splat_run_id is None:
            _point_task_at(task, run)
    _refresh_task_size(task)
    return run


def register_uploaded_model(task, user, run_id):
    """A model already installed at version_relpath(run_id) becomes a READY, active uploaded version"""
    adopt_legacy_model(task)
    with transaction.atomic():
        task = _locked_task(task.pk)
        relpath = version_relpath(run_id)
        if not os.path.isfile(task.assets_path(relpath)):
            raise OpenSplatError(_("The converted model is missing."))
        run = SplatRun.objects.create(id=run_id, task=task, user=user, state=SplatRun.READY,
                                      backend=SplatRun.UPLOAD_BACKEND, settings={}, model_path=relpath,
                                      model_bytes=_file_size(task.assets_path(relpath)))
        _point_task_at(task, run)
    _refresh_task_size(task)
    return run


def install_uploaded_model(task, user, source_file):
    """Move an already-converted .rad into a new uploaded version"""
    run_id = uuid.uuid4()
    target = task.assets_path(version_relpath(run_id))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.move(source_file, target)
    try:
        return register_uploaded_model(task, user, run_id)
    except Exception:
        shutil.rmtree(os.path.dirname(target), ignore_errors=True)
        raise


def activate_run(run):
    """Make a READY version the one the task shows"""
    with transaction.atomic():
        task = _locked_task(run.task_id)
        run = task.splat_runs.get(pk=run.pk)
        if not run.has_model:
            raise VersionUnavailable(_("This version has no model to show."))
        _point_task_at(task, run)
    _refresh_task_size(task)
    run.refresh_from_db()
    return run


def pin_run(run, pinned=True):
    """
    A pinned version is never evicted by retention (the user can still delete it). At most
    MAX_PINNED per task, counted under the task lock.
    """
    with transaction.atomic():
        task = _locked_task(run.task_id)
        run = task.splat_runs.get(pk=run.pk)
        if pinned:
            if not run.has_model:
                raise VersionUnavailable(_("Only a version with a model can be pinned."))
            if not run.pinned and task.splat_runs.filter(pinned=True, state=SplatRun.READY).count() >= MAX_PINNED:
                raise PinLimitReached(_("At most %(count)d versions can be pinned per task.") % {'count': MAX_PINNED})
        SplatRun.objects.filter(pk=run.pk).update(pinned=bool(pinned))
    run.refresh_from_db()
    return run


def run_result_file(run):
    """
    The trained PLY kept with a version (for download). Uploaded versions have none; a version
    whose output directory was cleaned is reported as unavailable, never guessed.
    """
    if run.state != SplatRun.READY or run.backend == SplatRun.UPLOAD_BACKEND:
        raise VersionUnavailable(_("This version has no training output."))
    root = run_output_dir(run)
    name = 'model.ply' if run.backend == 'clusterodx' else 'opensplat-{}.ply'.format(run.tapis_job_uuid)
    try:
        path, st = _regular_file_within(os.path.join(root, name), root)
    except (OSError, OpenSplatError):
        raise VersionUnavailable(_("The training output of this version is no longer available."))
    return path, st.st_size


def _remove_version_files(run, model_file):
    """Unlink a removed version's model and its run directories. Returns (removed, failed) paths."""
    removed, failed = [], []
    if model_file:
        try:
            if os.path.isfile(model_file):
                os.unlink(model_file)
                removed.append(model_file)
            directory = os.path.dirname(model_file)
            if os.path.isdir(directory) and not os.listdir(directory):
                os.rmdir(directory)
        except OSError as e:
            logger.warning("Cannot remove %s: %s", model_file, e)
            failed.append(model_file)
    more_removed, more_failed = remove_run_directories(run)
    return removed + more_removed, failed + more_failed


def _delete_locked(task, run):
    """
    Caller holds the task lock. Marks the version removed and re-points the task if it was the
    active one; returns a callable that removes the files once the transaction has committed.
    """
    if run.is_active:
        raise VersionUnavailable(_("This run is still active; cancel it first."))
    if run.state == SplatRun.REMOVED:
        raise VersionUnavailable(_("This version was already removed."))
    model_file = task.assets_path(run.model_path) if run.model_path else None
    SplatRun.objects.filter(pk=run.pk).update(state=SplatRun.REMOVED, pinned=False, updated_at=timezone.now())
    if task.active_splat_run_id == run.id:
        _point_task_at(task, _newest_version(task, exclude=run.pk))
    return lambda: _remove_version_files(run, model_file)


def delete_run(run):
    """
    Remove a version: pointer and state first (under the task lock), files after commit. Returns
    (run, failed_paths); failed paths are reported, never hidden.
    """
    with transaction.atomic():
        task = _locked_task(run.task_id)
        run = task.splat_runs.get(pk=run.pk)
        cleanup = _delete_locked(task, run)
    _removed, failed = cleanup()
    _refresh_task_size(task)
    run.refresh_from_db()
    return run, failed


def _retention_candidates(task, active_id):
    """
    Trained versions retention may remove, newest first: READY with a model, not pinned, not an
    upload and not the version `active_id` points at. One definition for apply_retention and
    retention_preview, so the notice before Train cannot drift from what is deleted.
    """
    return task.splat_runs.filter(state=SplatRun.READY, pinned=False).exclude(model_path='') \
        .exclude(backend=SplatRun.UPLOAD_BACKEND).exclude(pk=active_id).order_by('-created_at')


def retention_preview(task, keep=KEEP_VERSIONS, make_active=True):
    """
    The runs a new run would remove once it is imported. Returns the run ids, newest first; read-only.

    A run that becomes the active version (finalize_model) is exempt itself, so the version that is
    active now stops being exempt and competes with the others for the `keep` newest slots. A run
    that leaves the current version active (`make_active` false, WS1.7) is itself the newest
    candidate: the active version stays exempt and the others compete for `keep - 1` slots.
    """
    if make_active or task.active_splat_run_id is None:
        return [run.id for run in _retention_candidates(task, None)[keep:]]
    return [run.id for run in _retention_candidates(task, task.active_splat_run_id)[max(keep - 1, 0):]]


def apply_retention(task, keep=KEEP_VERSIONS):
    """
    Keep the newest `keep` trained versions plus the active one; uploaded, pinned and still-active
    runs are never candidates. Best effort: a failure is logged and never raised, because this
    runs after an import has already succeeded. Returns the removed run ids.
    """
    removed, cleanups = [], []
    try:
        with transaction.atomic():
            task = _locked_task(task.pk)
            for run in list(_retention_candidates(task, task.active_splat_run_id)[keep:]):
                cleanups.append(_delete_locked(task, run))
                removed.append(run.id)
        for cleanup in cleanups:
            cleanup()
        if cleanups:
            _refresh_task_size(task)
    except Exception:
        logger.exception("Splat retention failed for task %s", task.pk)
    return removed


def _discard_version_file(run):
    """A conversion that landed but never became READY leaves nothing behind in the task assets"""
    try:
        directory = os.path.dirname(run.task.assets_path(run_model_relpath(run)))
        if os.path.isdir(directory) and not os.path.islink(directory):
            shutil.rmtree(directory, ignore_errors=True)
    except Exception as e:
        logger.warning("Cannot discard the model of failed run %s: %s", run.id, e)


def remove_run_directories(run, dry_run=False, staging=True, output=True):
    """
    Remove a run's staging snapshot and/or training output. Only directories derived from the run
    id directly under the configured roots are touched. Returns (removed, failed) paths.
    """
    removed, failed = [], []
    targets = []
    if staging:
        targets.append((settings.OPENSPLAT_STAGING_ROOT, os.path.dirname(run_input_dir(run))))
    if output:
        targets.append((settings.OPENSPLAT_OUTPUT_ROOT, run_output_dir(run)))
    for root, path in targets:
        if not root or not os.path.isdir(path) or os.path.islink(path):
            continue
        if os.path.dirname(os.path.realpath(path)) != os.path.realpath(root):
            continue
        if dry_run:
            removed.append(path)
            continue
        errors = []
        shutil.rmtree(path, onerror=lambda func, name, exc: errors.append(name))
        if errors or os.path.exists(path):
            logger.warning("Cannot fully remove %s (%d entries failed)", path, len(errors))
            failed.append(path)
        else:
            removed.append(path)
    return removed, failed


def remove_task_run_directories(task):
    """Before a task is deleted: its runs' directories live outside the task directory"""
    for run in task.splat_runs.all():
        remove_run_directories(run)


def clean_settings(data):
    """
    Bound user supplied training settings; unknown keys are dropped
    """
    def to_int(key, default, low, high):
        value = (data or {}).get(key, default)
        try:
            value = int(value)
        except (TypeError, ValueError):
            raise OpenSplatError(_("Invalid %(name)s") % {'name': key})
        if not low <= value <= high:
            raise OpenSplatError(_("Invalid %(name)s") % {'name': key})
        return value

    image_size = to_int('image_size', DEFAULT_IMAGE_SIZE, 0, MAX_IMAGE_SIZE)
    if 0 < image_size < 16:
        raise OpenSplatError(_("Invalid image_size"))

    max_gaussians = to_int('max_gaussians', DEFAULT_MAX_GAUSSIANS, 0, MAX_MAX_GAUSSIANS)
    if 0 < max_gaussians < 100000:
        raise OpenSplatError(_("Invalid max_gaussians"))
    densify_until = to_int('densify_until', DEFAULT_DENSIFY_UNTIL, 0, MAX_ITERATIONS)
    if 0 < densify_until < 100:
        raise OpenSplatError(_("Invalid densify_until"))

    return {
        'num_iterations': to_int('num_iterations', DEFAULT_ITERATIONS, 1, MAX_ITERATIONS),
        'image_size': image_size,
        'sh_degree': to_int('sh_degree', DEFAULT_SH_DEGREE, 1, 3),
        'max_gaussians': max_gaussians,
        'densify_until': densify_until,
        'seed_points': to_int('seed_points', DEFAULT_SEED_POINTS, MIN_SEED_POINTS, MAX_SEED_POINTS),
        'validate': to_int('validate', 0, 0, 1),
    }


def preset_for(run_settings, requested=None):
    """
    The preset whose levers the resolved settings match, else 'custom'. A name the client sends is
    kept only when it is true for these settings, so the label never disagrees with the quality
    levers that trained. `validate` is a diagnostic and not part of any preset.
    """
    candidates = [requested] if requested in PRESETS else list(PRESETS)
    for name in candidates:
        if all(run_settings.get(key) == value for key, value in PRESETS[name].items()):
            return name
    return PRESET_CUSTOM


def get_user_token(user):
    """
    Most recent locally valid Tapis OAuth2 token of the user (never a service token)
    """
    tokens = TapisOAuth2Token.objects.filter(user=user).exclude(access_token='').select_related('client').order_by('-created_at')
    for token in tokens:
        value = token.get_valid_access_token()
        if value:
            return value, token.client
    return None, None


def signin_url():
    """
    Where the user can renew their Tapis session (the client is a server-side setting)
    """
    from app.models import TapisOAuth2Client
    client = TapisOAuth2Client.objects.filter(is_active=True).first()
    if client is None:
        return None
    return "/api/oauth2/tapis/authorize/{}/".format(client.client_id)


class TapisJobsClient:
    """
    Minimal Tapis Jobs API client authenticated with the submitting user's token.
    The token is held only for the lifetime of the object.
    """
    def __init__(self, user):
        value, client = get_user_token(user)
        if not value:
            raise SigninRequired(_("Your Tapis session has expired. Please sign in again."))
        self.base_url = client.base_url.rstrip('/')
        self.headers = {
            'X-Tapis-Token': value,
            'Content-Type': 'application/json',
        }
        if client.tenant_id:
            self.headers['X-Tapis-Tenant'] = client.tenant_id

    def _request(self, method, path, **kwargs):
        return requests.request(method, self.base_url + path, headers=self.headers,
                                timeout=settings.OPENSPLAT_HTTP_TIMEOUT, **kwargs)

    @staticmethod
    def _result(response):
        try:
            return response.json().get('result')
        except ValueError:
            return None

    def submit(self, spec):
        """
        :raises SubmissionUnknown: the request may have created a job
        :raises OpenSplatError: the request was definitively rejected
        """
        try:
            r = self._request('POST', '/v3/jobs/submit', json=spec)
        except requests.RequestException:
            raise SubmissionUnknown(_("Job submission did not complete; its status is unknown."))

        if r.status_code in (401, 403):
            raise SigninRequired(_("Tapis rejected your session. Please sign in again."))
        if r.status_code >= 500:
            raise SubmissionUnknown(_("Job submission did not complete; its status is unknown."))
        if not r.ok:
            raise OpenSplatError(_("Tapis rejected the job submission (HTTP %(status)s).") % {'status': r.status_code})

        result = self._result(r) or {}
        if not isinstance(result, dict) or not result.get('uuid'):
            raise SubmissionUnknown(_("Job submission returned an unexpected response."))
        return result

    def get(self, job_uuid):
        try:
            r = self._request('GET', '/v3/jobs/{}'.format(job_uuid))
        except requests.RequestException:
            raise OpenSplatError(_("Cannot reach Tapis. Try again shortly."))
        if r.status_code in (401, 403):
            raise SigninRequired(_("Tapis rejected your session. Please sign in again."))
        if not r.ok:
            raise OpenSplatError(_("Cannot read the Tapis job (HTTP %(status)s).") % {'status': r.status_code})
        return self._result(r) or {}

    def find_by_name(self, name):
        """
        Jobs owned by the user with this exact name, to reconcile an ambiguous submission
        """
        try:
            r = self._request('GET', '/v3/jobs/search', params={'search': 'name.eq.{}'.format(name)})
        except requests.RequestException:
            raise OpenSplatError(_("Cannot reach Tapis. Try again shortly."))
        if r.status_code in (401, 403):
            raise SigninRequired(_("Tapis rejected your session. Please sign in again."))
        if not r.ok:
            raise OpenSplatError(_("Cannot search Tapis jobs (HTTP %(status)s).") % {'status': r.status_code})
        result = self._result(r) or []
        return [j for j in result if isinstance(j, dict) and j.get('name') == name]

    def cancel(self, job_uuid):
        try:
            r = self._request('POST', '/v3/jobs/{}/cancel'.format(job_uuid))
        except requests.RequestException:
            raise OpenSplatError(_("Cannot reach Tapis. Try again shortly."))
        if r.status_code in (401, 403):
            raise SigninRequired(_("Tapis rejected your session. Please sign in again."))
        if not r.ok:
            raise OpenSplatError(_("Cannot cancel the Tapis job (HTTP %(status)s).") % {'status': r.status_code})


def build_job_spec(run):
    return {
        'name': job_name(run),
        'appId': settings.OPENSPLAT_APP_ID,
        'appVersion': settings.OPENSPLAT_APP_VERSION,
        'description': "WebODM splats run {}".format(run.id),
        'archiveSystemId': settings.OPENSPLAT_ARCHIVE_SYSTEM_ID,
        'archiveSystemDir': run_output_dir_archive(run),
        'parameterSet': {
            'appArgs': [
                {'name': 'input_path', 'arg': run_input_dir_ls6(run)},
                {'name': 'num_iterations', 'arg': str(run.settings['num_iterations'])},
            ]
        },
    }


def _hash_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(HASH_BLOCK), b''):
            digest.update(block)
    return digest.hexdigest()


def _regular_file_within(path, root):
    """
    Resolved path of a regular, non-empty file that stays inside root (symlinks included)
    """
    real = os.path.realpath(path)
    real_root = os.path.realpath(root)
    if os.path.commonpath([real, real_root]) != real_root:
        raise OpenSplatError(_("An input file is outside of the task directory."))
    st = os.stat(real)
    if not stat.S_ISREG(st.st_mode) or st.st_size <= 0:
        raise OpenSplatError(_("An input file is missing or empty."))
    return real, st


def collect_inputs(task):
    """
    Validate a task's registered assets and return what must be snapshotted:
    (relative path -> source path, images manifest entries, de-duplicated shots document).
    Like the training export, only the first shot of each image filename is kept;
    OpenSfM can list the same image more than once (e.g. overlapping submodels).
    """
    task_root = task.task_path()
    sources = {}
    for name, rel in (('cameras.json', 'cameras.json'), ('shots.geojson', 'shots.geojson'),
                      ('georeferenced_model.laz', 'cloud.laz')):
        if name not in task.available_assets:
            raise OpenSplatError(_("Task is missing %(asset)s") % {'asset': name})
        path, st = _regular_file_within(task.assets_path(task.ASSETS_MAP[name]), task_root)
        if rel != 'cloud.laz' and st.st_size > MAX_METADATA_BYTES:
            raise OpenSplatError(_("Camera metadata is too large."))
        sources[rel] = path

    with open(sources['cameras.json']) as f:
        cameras = {normalize_camera_id(k) for k in json.load(f)}
    with open(sources.pop('shots.geojson')) as f:
        shots_doc = json.load(f)

    images = []
    shots = []
    seen = set()
    for feat in shots_doc.get('features', []):
        props = feat.get('properties') or {}
        if not props.get('filename'):
            continue
        filename = os.path.basename(props['filename'])
        if normalize_camera_id(props.get('camera', '')) not in cameras:
            raise OpenSplatError(_("Image %(name)s references an unknown camera.") % {'name': filename})
        if filename in seen:
            continue
        seen.add(filename)
        if os.path.splitext(filename)[1].lower() not in ('.jpg', '.jpeg'):
            raise OpenSplatError(_("%(name)s is not a JPEG image.") % {'name': filename})

        try:
            path, _st = _regular_file_within(task.get_image_path(filename), task_root)
        except OpenSplatError:
            raise
        except Exception:
            raise OpenSplatError(_("Image %(name)s is not available.") % {'name': filename})
        rel = 'images/' + filename
        sources[rel] = path
        images.append({'filename': filename, 'path': rel})
        shots.append(feat)

    if not images:
        raise OpenSplatError(_("Task has no registered images."))
    if len(images) > settings.OPENSPLAT_MAX_IMAGES:
        raise OpenSplatError(_("Task has too many images for a training run."))

    total = sum(os.stat(p).st_size for p in sources.values())
    if total > settings.OPENSPLAT_MAX_INPUT_BYTES:
        raise OpenSplatError(_("Task input is too large for a training run."))

    shots_doc['features'] = shots
    return sources, images, shots_doc


def stage_run_input(run):
    """
    Copy the run's inputs into an immutable snapshot and write the manifest last.
    Copies (no hard links) so later changes to the task cannot alter the run.
    """
    task = run.task
    sources, images, shots_doc = collect_inputs(task)
    rtc_offset = get_rtc_offset(task)

    input_dir = run_input_dir(run)
    if os.path.exists(input_dir):
        raise OpenSplatError(_("This run has already been staged."))
    os.makedirs(input_dir)

    limit = settings.OPENSPLAT_MAX_INPUT_BYTES
    copied = 0
    try:
        for rel, src in sources.items():
            dst = os.path.join(input_dir, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            before = os.stat(src)
            with open(src, 'rb') as fin, open(dst, 'xb') as fout:
                for block in iter(lambda: fin.read(HASH_BLOCK), b''):
                    copied += len(block)
                    if copied > limit:
                        raise OpenSplatError(_("Task input is too large for a training run."))
                    fout.write(block)
            after = os.stat(src)
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns) or \
                    os.path.getsize(dst) != before.st_size:
                raise OpenSplatError(_("A task file changed while it was being copied. Try again."))

        with open(os.path.join(input_dir, 'shots.geojson'), 'w') as f:
            json.dump(shots_doc, f)

        manifest = {
            'schema_version': 1,
            'input_format': 'webodm-assets',
            'task_id': str(task.id),
            'cameras_path': 'cameras.json',
            'shots_path': 'shots.geojson',
            'point_cloud_path': 'cloud.laz',
            'images': images,
            'rtc_offset': [float(rtc_offset[0]), float(rtc_offset[1])],
            'image_size': run.settings['image_size'],
            'seed_points': run.settings.get('seed_points', DEFAULT_SEED_POINTS),
        }
        tmp_manifest = os.path.join(input_dir, MANIFEST_NAME + '.tmp')
        with open(tmp_manifest, 'w') as f:
            json.dump(manifest, f)
        os.replace(tmp_manifest, os.path.join(input_dir, MANIFEST_NAME))
    except BaseException:
        shutil.rmtree(os.path.dirname(input_dir), ignore_errors=True)
        raise

    return input_dir


def map_tapis_status(job):
    """
    SplatRun state for a Tapis job object, or None to keep the current state
    """
    return TAPIS_STATE_MAP.get((job or {}).get('status'))


def check_job_ownership(run, job):
    """
    A Tapis job returned for a run must be that run's job for the expected app
    """
    if job.get('name') != job_name(run) or job.get('appId') != settings.OPENSPLAT_APP_ID or \
            job.get('appVersion') != settings.OPENSPLAT_APP_VERSION:
        raise OpenSplatError(_("The Tapis job does not match this run."))


def find_result(run):
    """
    Validate the run's archived output and return (ply_path, bytes).
    Success is never inferred without the job's own provenance manifest.
    """
    if run.backend == 'clusterodx':
        return find_cluster_result(run)
    out_dir = run_output_dir(run)
    ply = os.path.join(out_dir, 'opensplat-{}.ply'.format(run.tapis_job_uuid))
    manifest_path = os.path.join(out_dir, 'opensplat-{}.manifest.json'.format(run.tapis_job_uuid))

    for path in (ply, manifest_path):
        if not os.path.isfile(path):
            raise OpenSplatError(_("The training result is not available yet."))

    real_ply, st = _regular_file_within(ply, out_dir)
    real_manifest, _st = _regular_file_within(manifest_path, out_dir)
    if st.st_size > settings.OPENSPLAT_MAX_RESULT_BYTES:
        raise OpenSplatError(_("The training result is too large."))

    with open(real_manifest) as f:
        provenance = json.load(f)

    if provenance.get('tapis_job_uuid') not in ('', None, run.tapis_job_uuid) or \
            (provenance.get('app') or {}).get('id') != settings.OPENSPLAT_APP_ID or \
            (provenance.get('preparation') or {}).get('task_id') != str(run.task_id) or \
            os.path.normpath(str(provenance.get('input_project', ''))).rstrip('/').split('/')[-2:-1] != [str(run.id)]:
        raise OpenSplatError(_("The training result does not match this run."))

    output = provenance.get('output') or {}
    if output.get('bytes') != st.st_size or output.get('sha256') != _hash_file(real_ply):
        raise OpenSplatError(_("The training result failed integrity verification."))

    return real_ply, st.st_size


def _fail(run, message, state=SplatRun.FAILED):
    SplatRun.objects.filter(pk=run.pk).update(state=state, error=message[:500])
    run.refresh_from_db()


def node_sizes(user):
    """Node sizes offered in the Train dialog; empty when the backend has no choice of node."""
    if settings.OPENSPLAT_BACKEND != 'clusterodx':
        return []
    from .nodesplat import node_profiles
    return node_profiles(user)


def wants_active(data):
    """
    WS1.7: a new run becomes the active version unless the request says otherwise: false, 0, or
    the strings 0, false, no, off. Anything else, null and a missing field included, is the default.
    """
    value = (data or {}).get('make_active')
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() not in ('0', 'false', 'no', 'off')
    return True


def create_run(task, user, data):
    """
    Create a run (at most one active per task) and queue it for staging
    """
    from worker.tasks import stage_splat_run

    if not is_configured():
        raise OpenSplatError(_("Training on LS6 is not enabled."))
    run_settings = clean_settings(data)
    if get_user_token(user)[0] is None:
        raise SigninRequired(_("Your Tapis session has expired. Please sign in again."))
    profile = ''
    if settings.OPENSPLAT_BACKEND == 'clusterodx':
        profiles = node_sizes(user)
        requested = (data or {}).get('node_profile') or next((p['id'] for p in profiles if p['default']), settings.NODESPLAT_PROFILE)
        if requested not in [p['id'] for p in profiles]:
            raise OpenSplatError(_("This node size is not available. Reload the dialog and choose another."))
        profile = requested

    with transaction.atomic():
        Task.objects.select_for_update().get(pk=task.pk)
        if SplatRun.objects.filter(task=task, state__in=SplatRun.ACTIVE_STATES).exists():
            raise ActiveRunExists(_("This task already has a training run in progress."))
        run = SplatRun.objects.create(task=task, user=user, settings=run_settings,
            preset=preset_for(run_settings, (data or {}).get('preset')),
            backend=settings.OPENSPLAT_BACKEND, backend_profile=profile,
            make_active=wants_active(data))

    stage_splat_run.delay(str(run.id))
    return run


def submit_run(run_id):
    """
    Celery body: stage the snapshot (once) then submit the Tapis job with the
    owner's stored token. Never retries an ambiguous submission.
    """
    try:
        run = SplatRun.objects.select_related('task', 'user').get(pk=run_id)
    except SplatRun.DoesNotExist:
        return
    if run.state != SplatRun.PREPARING:
        return

    try:
        if not run.snapshot_path:
            run.snapshot_path = stage_run_input(run)
            run.output_path = run_output_dir(run)
            SplatRun.objects.filter(pk=run.pk, state=SplatRun.PREPARING).update(
                snapshot_path=run.snapshot_path, output_path=run.output_path)
            os.makedirs(run.output_path, exist_ok=True)

        if run.backend == 'clusterodx':
            submit_cluster_run(run)
            return

        try:
            client = TapisJobsClient(run.user)
        except SigninRequired:
            SplatRun.objects.filter(pk=run.pk, state=SplatRun.PREPARING).update(state=SplatRun.AWAITING_SIGNIN)
            return

        # Claim submission; fails if the run was canceled meanwhile
        if not SplatRun.objects.filter(pk=run.pk, state=SplatRun.PREPARING).update(state=SplatRun.SUBMITTING):
            return

        try:
            job = client.submit(build_job_spec(run))
        except SubmissionUnknown as e:
            _fail(run, str(e), SplatRun.SUBMISSION_UNKNOWN)
            return
        except SigninRequired as e:
            _fail(run, str(e))
            return

        SplatRun.objects.filter(pk=run.pk, state=SplatRun.SUBMITTING).update(
            tapis_job_uuid=job['uuid'], state=SplatRun.QUEUED, error='')
    except OpenSplatError as e:
        _fail(run, str(e))
    except Exception as e:
        logger.exception("Splat run %s failed", run_id)
        _fail(run, _("Unexpected error while preparing the run."))


def _apply_job(run, job):
    """
    Record a Tapis job's progress; dispatches the import once on success
    """
    from worker.tasks import import_splat_run

    check_job_ownership(run, job)
    state = map_tapis_status(job)
    if state is None or state == run.state:
        return

    active = (SplatRun.QUEUED, SplatRun.RUNNING, SplatRun.SUBMISSION_UNKNOWN, SplatRun.SUBMITTING)
    changed = SplatRun.objects.filter(pk=run.pk, state__in=active).update(
        state=state, tapis_job_uuid=job.get('uuid') or run.tapis_job_uuid, updated_at=timezone.now(),
        error=_("The training job failed.") if state == SplatRun.FAILED else '')
    if changed and state == SplatRun.IMPORTING:
        import_splat_run.delay(str(run.id))


def sync_run(run):
    """
    Refresh a run from Tapis using its owner's token. Returns the refreshed run.
    """
    from worker.tasks import stage_splat_run

    if run.backend == 'clusterodx':
        return sync_cluster_run(run)

    if run.state == SplatRun.AWAITING_SIGNIN:
        if get_user_token(run.user)[0] is None:
            raise SigninRequired(_("Your Tapis session has expired. Please sign in again."))
        if SplatRun.objects.filter(pk=run.pk, state=SplatRun.AWAITING_SIGNIN).update(state=SplatRun.PREPARING):
            stage_splat_run.delay(str(run.id))

    elif run.state == SplatRun.SUBMISSION_UNKNOWN:
        jobs = TapisJobsClient(run.user).find_by_name(job_name(run))
        if len(jobs) == 1:
            _apply_job(run, jobs[0])
        elif not jobs:
            _fail(run, _("The job was never created. It is safe to start a new run."))
        else:
            _fail(run, _("Multiple jobs match this run; contact an administrator."))

    elif run.state in (SplatRun.QUEUED, SplatRun.RUNNING) and run.tapis_job_uuid:
        _apply_job(run, TapisJobsClient(run.user).get(run.tapis_job_uuid))

    elif run.state == SplatRun.IMPORTING:
        requeue_stale_import(run)

    run.refresh_from_db()
    return run


def requeue_stale_import(run):
    """
    Re-dispatch an import whose worker disappeared (e.g. a restart). The claim
    makes this safe if the original delivery is actually still running.
    """
    from worker.tasks import import_splat_run

    cutoff = timezone.now() - timedelta(seconds=STALE_IMPORT_SECONDS)
    if SplatRun.objects.filter(pk=run.pk, state=SplatRun.IMPORTING, updated_at__lt=cutoff) \
            .update(conversion_celery_id='', updated_at=timezone.now()):
        import_splat_run.delay(str(run.id))


def reconcile_runs():
    """
    Periodic body: advance runs that have a Tapis job even when nobody has the
    dialog open. Uses each run owner's stored token; owners whose session
    expired are skipped until they sign in again.
    """
    if not is_configured():
        return

    states = (SplatRun.QUEUED, SplatRun.RUNNING, SplatRun.SUBMISSION_UNKNOWN, SplatRun.IMPORTING,
              SplatRun.RESULT_READY, SplatRun.CANCEL_PENDING)
    for run in SplatRun.objects.filter(state__in=states).select_related('user', 'task'):
        try:
            sync_run(run)
        except SigninRequired:
            continue
        except OpenSplatError as e:
            logger.warning("Cannot reconcile splat run %s: %s", run.id, e)
        except Exception:
            logger.exception("Cannot reconcile splat run %s", run.id)


def cleanup_runs(days, dry_run=False):
    """
    Remove leftovers older than `days` (counted from the run's last state change): the directories
    of failed, canceled and removed runs, and directories under the splat roots whose run no longer exists (for example after a task was
    deleted before versions existed). READY runs are never touched here: trained versions are
    bounded per task by apply_retention and removed explicitly by the user.
    Returns the removed (or, with dry_run, removable) directories.
    """
    cutoff = timezone.now() - timedelta(days=days)
    removed = []
    for run in SplatRun.objects.filter(state__in=(SplatRun.FAILED, SplatRun.CANCELED, SplatRun.REMOVED),
                                       updated_at__lt=cutoff):
        done, _failed = remove_run_directories(run, dry_run=dry_run)
        removed.extend(done)
    known = set(str(pk) for pk in SplatRun.objects.values_list('id', flat=True))
    for root in (settings.OPENSPLAT_STAGING_ROOT, settings.OPENSPLAT_OUTPUT_ROOT):
        if not root or not os.path.isdir(root):
            continue
        for name in os.listdir(root):
            path = os.path.join(root, name)
            if name in known or not UUID_RE.match(name) or os.path.islink(path) or not os.path.isdir(path):
                continue
            if datetime.fromtimestamp(os.path.getmtime(path), dt_timezone.utc) >= cutoff:
                continue
            removed.append(path)
            if not dry_run:
                shutil.rmtree(path, onerror=lambda func, p, exc: logger.warning("Cannot remove %s", p))
    return removed


def cancel_run(run):
    if run.backend == 'clusterodx' and not run.cluster_task_uuid and \
            run.state in (SplatRun.SUBMITTING, SplatRun.SUBMISSION_UNKNOWN):
        # The submission outcome is unknown: ask ClusterODX instead of guessing or re-submitting.
        from .nodesplat import ClusterClient
        remote = ClusterClient(run.user).lookup(run.id)
        if remote is None:
            # ClusterODX never accepted this run, so there is nothing remote to stop.
            if SplatRun.objects.filter(pk=run.pk, state=run.state, cluster_task_uuid__isnull=True) \
                    .update(state=SplatRun.CANCELED, error='', updated_at=timezone.now()):
                shutil.rmtree(os.path.dirname(run_input_dir(run)), ignore_errors=True)
            run.refresh_from_db()
            return run
        apply_cluster_status(run, remote)  # adopt the task id, then cancel through it below
        run.refresh_from_db()
        if not run.is_active:
            return run
    if run.backend == 'clusterodx' and run.state not in (SplatRun.PREPARING, SplatRun.AWAITING_SIGNIN):
        if not run.is_active or run.state == SplatRun.IMPORTING or not run.cluster_task_uuid:
            raise ActiveRunExists(_("This run cannot be canceled right now. Refresh its status first."))
        from .nodesplat import ClusterClient
        # Persist cancellation intent before contacting the remote service.
        SplatRun.objects.filter(pk=run.pk, state__in=SplatRun.ACTIVE_STATES).update(state=SplatRun.CANCEL_PENDING)
        apply_cluster_status(run, ClusterClient(run.user).cancel(run.cluster_task_uuid))
        run.refresh_from_db()
        return run
    if run.state in (SplatRun.PREPARING, SplatRun.AWAITING_SIGNIN):
        if SplatRun.objects.filter(pk=run.pk, state=run.state).update(state=SplatRun.CANCELED):
            shutil.rmtree(os.path.dirname(run_input_dir(run)), ignore_errors=True)
    elif run.state in (SplatRun.QUEUED, SplatRun.RUNNING) and run.tapis_job_uuid:
        TapisJobsClient(run.user).cancel(run.tapis_job_uuid)
        SplatRun.objects.filter(pk=run.pk, state__in=(SplatRun.QUEUED, SplatRun.RUNNING)).update(state=SplatRun.CANCELED)
    else:
        raise ActiveRunExists(_("This run cannot be canceled right now."))
    run.refresh_from_db()
    return run


def import_run(run_id):
    """
    Celery body: validate the archived PLY, convert it into this run's version and make that the
    task's active model. Exactly one delivery wins the claim; READY is only recorded together with
    the pointer move, so a failure anywhere leaves the previous model in place.
    """
    from worker.tasks import convert_splats
    from webodm import settings as wo_settings

    claimed = SplatRun.objects.filter(pk=run_id, state=SplatRun.IMPORTING, conversion_celery_id='') \
        .update(conversion_celery_id='claimed', updated_at=timezone.now())
    if not claimed:
        return

    run = SplatRun.objects.select_related('task').get(pk=run_id)
    tmp_copy = None
    try:
        ply, _size = find_result(run)
        tmp_copy = tempfile.mktemp('_splats.ply', dir=wo_settings.MEDIA_TMP)
        shutil.copyfile(ply, tmp_copy)
        # Re-verify the private copy so a swap after validation cannot slip through
        manifest = os.path.join(run_output_dir(run), 'manifest.json' if run.backend == 'clusterodx' else
                                'opensplat-{}.manifest.json'.format(run.tapis_job_uuid))
        with open(manifest) as f:
            if json.load(f)['output']['sha256'] != _hash_file(tmp_copy):
                raise OpenSplatError(_("The training result failed integrity verification."))

        # A model from before versions existed becomes a version of its own before this one lands
        adopt_legacy_model(run.task)
        convert_splats(run.task_id, tmp_copy, run_model_relpath(run))
        finalize_model(run)
    except OpenSplatError as e:
        _fail(run, str(e))
    except Exception:
        logger.exception("Splat run %s import failed", run_id)
        _fail(run, _("Converting the training result failed. The existing model was not changed."))
    finally:
        if tmp_copy and os.path.isfile(tmp_copy):
            os.unlink(tmp_copy)
    if run.state == SplatRun.READY:
        # Only the model is needed from now on: the input snapshot is reclaimed right away,
        # the training output (PLY, manifest, console) stays with the version.
        remove_run_directories(run, output=False)
        apply_retention(run.task)
    else:
        _discard_version_file(run)


def run_status(run, is_owner, active_run_id=None, with_output=False):
    """
    Sanitized status for the API; internal paths and job identifiers are owner-only.
    `active_run_id` is the task's pointer when the caller already has it (avoids a query per run).
    `with_output` adds the size of the trained PLY kept with the version (one stat per READY run,
    so only the full list asks for it).
    """
    if active_run_id is None:
        active_run_id = run.task.active_splat_run_id
    data = {
        'id': str(run.id),
        'state': run.state,
        'active': run.is_active,
        'error': run.error,
        'settings': run.settings,
        'preset': run.preset,
        'backend': run.backend,
        'node_profile': run.backend_profile,
        'phase': run.phase,
        'progress': run.progress,
        'created_at': run.created_at,
        'updated_at': run.updated_at,
        'is_owner': is_owner,
        'has_model': run.has_model,
        'model_path': run.model_path if run.has_model else None,
        'model_bytes': run.model_bytes if run.has_model else 0,
        'is_active_model': run.has_model and run.id == active_run_id,
        'make_active': run.make_active,
        'pinned': run.pinned,
        # An in-progress run only advances while its owner's Tapis session is valid (the reconciler
        # and ClusterODX both act with that token). Telling the owner beats a run that sits
        # "queued" for hours after the session lapsed.
        'owner_signed_in': (get_user_token(run.user)[0] is not None) if run.is_active else True,
    }
    if with_output:
        try:
            data['ply_bytes'] = run_result_file(run)[1]
        except OpenSplatError:
            data['ply_bytes'] = 0
    if is_owner:
        data['tapis_job_uuid'] = run.tapis_job_uuid
    return data


class ActiveRunExists(OpenSplatError):
    pass


CLUSTER_SAFE_ERROR_CODES = ('submission_rejected', 'tapis_forbidden', 'signin_required', 'training_failed', 'out_of_memory')


def apply_cluster_status(run, data):
    """Accept only a response bound to this immutable run/task."""
    try:
        task_uuid = uuid.UUID(str(data['uuid']))
    except (ValueError, KeyError, TypeError):
        raise SubmissionUnknown(_("Invalid NodeSplat task response. Refresh this attempt."))
    if data.get('run_id', str(run.id)) != str(run.id) or (run.cluster_task_uuid and run.cluster_task_uuid != task_uuid):
        raise OpenSplatError(_("The training response does not match this run."))
    remote_state = data.get('state')
    allowed = (SplatRun.PREPARING, SplatRun.SUBMITTING, SplatRun.SUBMISSION_UNKNOWN, SplatRun.QUEUED,
               SplatRun.RUNNING, SplatRun.RESULT_READY, SplatRun.CANCEL_PENDING, SplatRun.FAILED, SplatRun.CANCELED, SplatRun.READY)
    if remote_state not in allowed:
        raise OpenSplatError(_("Invalid training state."))
    state = SplatRun.IMPORTING if remote_state == SplatRun.READY else remote_state
    values = {'cluster_task_uuid': task_uuid, 'state': state, 'phase': str(data.get('phase') or '')[:64],
              'error': '', 'updated_at': timezone.now()}
    job = data.get('tapis_job_uuid')
    if job:
        if not isinstance(job, str) or len(job) > 64 or (run.tapis_job_uuid and run.tapis_job_uuid != job):
            raise OpenSplatError(_("The training job does not match this run."))
        values['tapis_job_uuid'] = job
    if state == SplatRun.IMPORTING and not (job or run.tapis_job_uuid):
        raise OpenSplatError(_("Training completed without a job identifier."))
    progress = data.get('progress')
    values['progress'] = progress if (isinstance(progress, dict) and
        all(isinstance(progress.get(k), int) for k in ('iteration', 'total')) and
        0 <= progress['iteration'] <= progress['total'] <= MAX_ITERATIONS) else None
    if state == SplatRun.FAILED:
        # Only ClusterODX's own curated failure codes are shown (they can carry Tapis's explanation of a
        # rejected job); any other remote text stays hidden behind the generic message.
        remote = data.get('error') if isinstance(data.get('error'), dict) else {}
        reason = remote.get('message') if remote.get('code') in CLUSTER_SAFE_ERROR_CODES else None
        reason = ' '.join(reason.split())[:300] if isinstance(reason, str) else ''
        values['error'] = reason or _("Training failed. Open the training logs for details.")
    changed = SplatRun.objects.filter(pk=run.pk, state__in=tuple(s for s in SplatRun.ACTIVE_STATES if s != SplatRun.IMPORTING)).update(**values)
    if changed and state == SplatRun.IMPORTING:
        from worker.tasks import import_splat_run
        import_splat_run.delay(str(run.id))
    run.refresh_from_db()


def submit_cluster_run(run):
    from .nodesplat import ClusterClient
    try:
        client = ClusterClient(run.user)
    except SigninRequired:
        SplatRun.objects.filter(pk=run.pk, state=SplatRun.PREPARING).update(state=SplatRun.AWAITING_SIGNIN)
        return
    if not SplatRun.objects.filter(pk=run.pk, state=SplatRun.PREPARING).update(state=SplatRun.SUBMITTING):
        return
    try:
        data = client.submit(run, _hash_file(os.path.join(run_input_dir(run), MANIFEST_NAME)))
        apply_cluster_status(run, data)
    except SubmissionUnknown as e:
        _fail(run, str(e), SplatRun.SUBMISSION_UNKNOWN)
    except SigninRequired as e:
        # Acceptance is unknown; preserve this attempt for idempotent recovery.
        _fail(run, str(e), SplatRun.SUBMISSION_UNKNOWN)


def sync_cluster_run(run):
    from .nodesplat import ClusterClient
    from worker.tasks import stage_splat_run
    if run.state == SplatRun.IMPORTING:
        requeue_stale_import(run)
    elif run.state == SplatRun.AWAITING_SIGNIN:
        ClusterClient(run.user)
        if SplatRun.objects.filter(pk=run.pk, state=SplatRun.AWAITING_SIGNIN).update(state=SplatRun.PREPARING):
            stage_splat_run.delay(str(run.id))
    elif run.is_active and run.state != SplatRun.PREPARING:
        try:
            client = ClusterClient(run.user)
            if not run.cluster_task_uuid:
                # Same signed immutable run is idempotent at ClusterODX, including after timeout.
                data = client.submit(run, _hash_file(os.path.join(run_input_dir(run), MANIFEST_NAME)))
            else:
                data = client.sync(run.cluster_task_uuid)
        except SigninRequired:
            # The owner cannot be acted for, but a finished model on shared storage needs no token.
            if not import_signed_out_result(run):
                raise
        else:
            apply_cluster_status(run, data)
    run.refresh_from_db()
    return run


# States in which a signed-out owner's run may still be imported from shared storage. Not cancel_pending (the
# owner asked to stop it) and not submission_unknown (WebODM never learned whether ClusterODX accepted it).
SIGNED_OUT_IMPORT_STATES = (SplatRun.QUEUED, SplatRun.RUNNING, SplatRun.RESULT_READY)
SIGNED_OUT_REJECT_KEY = 'splat:signed-out-reject:{}'
SIGNED_OUT_REJECT_SECONDS = 6 * 3600


def _result_fingerprint(root):
    """(mtime, size) of manifest.json and model.ply, or None when either cannot be read."""
    try:
        return tuple(v for name in ('manifest.json', 'model.ply')
                     for st in (os.stat(os.path.join(root, name)),) for v in (st.st_mtime_ns, st.st_size))
    except OSError:
        return None


def import_signed_out_result(run):
    """
    Move a signed-out owner's run to importing when its verified model is already on shared storage.
    The worker publishes model.ply and manifest.json (0644) when training ends; find_cluster_result binds
    the manifest to this run, its ClusterODX task, Tapis job, profile and settings, then checks size and
    sha256. Anything missing or mismatched leaves the run as it is: the owner's next sync decides.
    Returns True when the run was moved to importing.
    """
    if run.backend != 'clusterodx' or run.state not in SIGNED_OUT_IMPORT_STATES \
            or not run.cluster_task_uuid or not run.tapis_job_uuid:
        return False
    root = run_output_dir(run)
    if not os.path.isfile(os.path.join(root, 'manifest.json')):
        return False  # still training (or never ran): nothing to check yet
    # A result that failed verification is not re-hashed (the model can be GBs) until one of its files changes.
    from django.core.cache import cache
    key = SIGNED_OUT_REJECT_KEY.format(run.id)
    fingerprint = _result_fingerprint(root)
    if fingerprint is not None and cache.get(key) == fingerprint:
        return False
    try:
        find_cluster_result(run)
    except (OpenSplatError, OSError, ValueError) as e:
        logger.info("Splat run %s: result on shared storage not importable yet: %s", run.id, e)
        if fingerprint is not None:
            cache.set(key, fingerprint, SIGNED_OUT_REJECT_SECONDS)
        return False
    if not SplatRun.objects.filter(pk=run.pk, state=run.state).update(
            state=SplatRun.IMPORTING, phase='Training artifacts ready', error='', updated_at=timezone.now()):
        return False  # changed concurrently (e.g. the owner signed in and synced)
    from worker.tasks import import_splat_run
    import_splat_run.delay(str(run.id))
    logger.info("Splat run %s: owner signed out; importing the verified model from shared storage", run.id)
    return True


def find_cluster_result(run):
    root = run_output_dir(run)
    ply, st = _regular_file_within(os.path.join(root, 'model.ply'), root)
    manifest_path, mst = _regular_file_within(os.path.join(root, 'manifest.json'), root)
    if st.st_size > settings.OPENSPLAT_MAX_RESULT_BYTES or mst.st_size > MAX_METADATA_BYTES:
        raise OpenSplatError(_("The training result is too large."))
    with open(manifest_path) as f:
        manifest = json.load(f)
    expected = {'schema_version': 1, 'run_id': str(run.id), 'source_task_id': str(run.task_id),
                'cluster_task_uuid': str(run.cluster_task_uuid), 'tapis_job_uuid': run.tapis_job_uuid,
                'profile_id': run.backend_profile, 'settings': run.settings}
    if any(manifest.get(k) != v for k, v in expected.items()) or not run.tapis_job_uuid:
        raise OpenSplatError(_("The training result does not match this run."))
    app = manifest.get('app') or {}
    if app.get('id') != settings.OPENSPLAT_APP_ID or app.get('version') != settings.OPENSPLAT_APP_VERSION:
        raise OpenSplatError(_("The training result belongs to a different application."))
    output = manifest.get('output') or {}
    if output.get('bytes') != st.st_size or output.get('sha256') != _hash_file(ply):
        raise OpenSplatError(_("The training result failed integrity verification."))
    return ply, st.st_size


def run_output(run, line):
    if run.backend != 'clusterodx' or not run.cluster_task_uuid:
        return {'run_id': str(run.id), 'lines': [], 'from_line': line, 'next_line': line,
                'truncated': False, 'eof': not run.is_active}
    from .nodesplat import ClusterClient
    data = ClusterClient(run.user).output(run.cluster_task_uuid, line)
    data['run_id'] = str(run.id)
    return data


def download_run_log(run):
    """Read the fixed run-local retained console, without altering any log."""
    if run.backend != 'clusterodx':
        raise OpenSplatError(_("This attempt does not have a NodeSplat console."))
    root = run_output_dir(run)
    try:
        path, st = _regular_file_within(os.path.join(root, 'console.txt'), root)
    except OSError:
        raise OpenSplatError(_("Worker logs are not available yet."))
    limit = 50 * 1024 * 1024 + 1024
    if st.st_size > limit:
        raise OpenSplatError(_("Training log exceeds its retention limit."))
    with open(path, 'rb') as f:
        value = f.read(limit + 1)
    if len(value) > limit:
        raise OpenSplatError(_("Training log exceeds its retention limit."))
    return value
