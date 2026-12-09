# Train on LS6 (OpenSplat via Tapis)

Adds a **Train on LS6** action to a task's Gaussian Splats dialog. It snapshots the task's
registered assets to shared storage, submits the `opensplat-ls6` Tapis app with the signed-in
user's own Tapis token, follows the job, and attaches the resulting splat to the task.
Disabled by default; an unconfigured deployment shows no action.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `WO_OPENSPLAT_ENABLED` | `NO` | Master switch. Also requires `WO_TAPIS_BASE_URL` and the four paths below. |
| `WO_OPENSPLAT_STAGING_ROOT` | – | Directory WebODM writes per-run input snapshots to (`<root>/<run uuid>/input`). |
| `WO_OPENSPLAT_STAGING_LS6_ROOT` | – | The same directory as seen from LS6. Must be inside the app version's `OPENSPLAT_IMPORT_PATH_ROOTS`. |
| `WO_OPENSPLAT_OUTPUT_ROOT` | – | Directory WebODM reads results from (`<root>/<run uuid>/`). |
| `WO_OPENSPLAT_OUTPUT_ARCHIVE_ROOT` | – | The same directory as the Tapis archive system sees it. Sent as `archiveSystemDir`. |
| `WO_OPENSPLAT_ARCHIVE_SYSTEM_ID` | `cloud.data` | Tapis archive system holding the output root. |
| `WO_OPENSPLAT_APP_ID` / `_APP_VERSION` | `opensplat-ls6` / `0.2.0` | App submitted. Use a candidate version registered for the staging root; 0.1.1 and 0.2.0 stay untouched. |
| `WO_OPENSPLAT_MAX_INPUT_BYTES` | 10 GiB | Per-run snapshot limit. |
| `WO_OPENSPLAT_MAX_IMAGES` | 2000 | Per-run image limit. |
| `WO_OPENSPLAT_MAX_RESULT_BYTES` | 8 GiB | Largest result that will be imported. |
| `WO_OPENSPLAT_HTTP_TIMEOUT` | 30 | Seconds for each Tapis request. |

The staging and output roots must be writable/readable by the WebODM web and worker
containers (the worker stages and imports), and the matching LS6/Tapis identities must be able
to read the snapshots and write the archive. Training working data stays in LS6 Scratch.

## Versions

Every successful run (and every uploaded model) is a **version** of the task's splat. Its converted
model lives at `assets/splats/runs/<run id>/model.rad` and never changes; the task's *active*
version is additionally materialized at `assets/splats/model.rad` (a hard link, or a copy where
linking is not possible), which is what `splats.rad`, the 3D view, downloads, `all.zip` and task
duplication keep reading. A new import or upload becomes active automatically.

- `GET …/splats/runs` lists versions with `has_model`, `model_path`, `is_active_model` and the
  task's `active_run_id`. A model converted before versions existed is adopted as an uploaded
  version the first time the list is requested (attributed to the project owner) or the next
  import lands; no files are moved by the migration (`0063_splat_versions` is schema-only).
- `POST …/splats/runs/<id>/activate` makes a READY version the shown one; `POST …/splats/runs/<id>/delete`
  marks it `removed`, re-points the task to the newest remaining version (or clears the model when
  none is left), then removes its `.rad`, its snapshot and its training output. Paths that could not
  be removed are reported in `warning`, never hidden. Both require project edit permission; a run id
  from another task is a 404. `POST …/splats/delete` no longer exists.
- The 3D view accepts `?t=splats&run=<id>` to show a specific version; without `run` it shows the
  active one. A removed version answers 404 there.
- Retention keeps the newest five trained versions plus the active one per task; uploaded versions
  and runs that are still active are never evicted. It runs after each import and after a delete,
  and a failure there can never fail the import.
- `./manage.py cleanup_splat_runs --days N` removes the directories of failed, canceled and
  removed runs older than N days, plus directories under the splat roots whose run no longer
  exists (for example after a task was deleted). It never touches READY runs. It is not scheduled
  by default.
- A run's input snapshot is removed as soon as it is READY; its training output stays until the
  version is deleted. Deleting a task removes its runs' remaining directories on the splat roots.
- `POST …/splats/runs/<id>/pin` with `pinned=1|0` marks a version **pinned**: retention never evicts
  it (the user can still delete it). At most 3 pinned versions per task (409 beyond that); only a
  version with a model can be pinned.
- `GET …/splats/runs/<id>/model.ply` downloads the trained PLY kept with a version (anyone who can
  view the task). Uploaded versions and versions whose output directory is gone answer 404. The run
  list reports `ply_bytes` (0 when unavailable) and `model_bytes` (the converted model).
- `GET …/splats/runs?active=1` is the lightweight poll behind the task card's training chip: only the
  in-progress run and the pointer, no list, no adoption, no file access. The card asks it once on
  mount for completed tasks that have a point cloud and cameras, then every 15 s while a run is active.
- The 3D view shows a version selector when the task has more than one version; switching replaces
  the loaded model in place and updates the `run` parameter in the address bar.

## Presets

The Splats dialog has two tabs. **Train** offers three quality presets, which are bundles of the
training levers below, plus an **Advanced** section that exposes every lever; changing a quality lever
shows **Custom**. The run records the preset it matched (`preset` = `fast`, `balanced`, `best` or
`custom`); the server verifies the name against the resolved settings, so the label never disagrees
with the quality levers that trained (the held-out-photo validation is a diagnostic and not part of a
preset). **Versions** lists every version (created, quality, image size, size on disk) with View,
Download PLY, Make active, Pin and Delete, an **Upload a model** button and a collapsed
**Train elsewhere** section with the offline steps.

| Preset | iterations | image size | color detail (SH) | seed points | max splats | densify until |
|---|---|---|---|---|---|---|
| Fast | 7000 | 1920 | 1 | 125000 | 2000000 | default |
| Balanced (default) | 15000 | 2560 | 2 | 250000 | 5000000 | default |
| Best | 30000 | 3840 | 3 | 500000 | unlimited | default |

The table lives in `app/services/opensplat.py` (`PRESETS`) and is sent with the run list. These are
the starting values from the design spec; one run per preset on the acceptance task is still owed
before they are frozen. The dialog shows an estimated training time next to the button, computed
from constants measured on three production runs (node setup about 3 min, preparation about 0.4 s per
image, training about 0.065 s per iteration at 1920 px, scaled by image area); queue wait is not
included and the figure is labelled as an estimate. Note that **Best** on a large dataset can approach
the job time limit of the NodeSplat profile configured in ClusterODX (`maxMinutes` in its
`splat-config.json`); a run that hits it fails and keeps no model.

### Node size

When ClusterODX offers more than one node size (`nodeProfiles` in its `splat-config.json`, listed
by `GET /splat/profiles`), the Train dialog shows a **Node size** select naming each node's label,
queue, cores and RAM; the default is ClusterODX's base profile. OpenSplat keeps every training image
in host memory, so many images or a large maximum image size can exhaust the default node's RAM. A
run that does fails with ClusterODX's `out_of_memory` message, which suggests a smaller image size or
a larger node. The run records its node in `backend_profile` (API: `node_profile`), the signed
grant includes it, and the versions list names any non-default node. WebODM caches the list for 10
minutes for all users; when it cannot be fetched (owner signed out, ClusterODX down or older) only
the default node is offered and training still works.

## Job lifecycle

`preparing` → `submitting` → `queued` → `running` → `importing` → `ready`, plus
`awaiting_signin`, `submission_unknown`, `failed`, `canceled`. At most one run per task is
active (enforced by a partial unique index).

* **Staging** copies (never hard-links) `cameras.json`, `shots.geojson`, the colored point
  cloud (`cloud.laz`) and the registered JPEGs into `<run>/input`, then writes
  `webodm-input.json` atomically, including the task's RTC offset. Missing/duplicate images,
  unknown cameras, non-JPEGs, symlink escapes and over-limit inputs are rejected.
* **Submission** uses the submitting user's valid Tapis token, loaded from the database inside
  the worker (tokens are never passed as Celery arguments or stored on the run). Training
  defaults to 7000 iterations (maximum 30000, OpenSplat's own default) and 1920 px images; both are bounded server-side.
  The dialog's Advanced section exposes the remaining levers, all bounded server-side and passed through
  ClusterODX to the worker unchanged: spherical harmonics degree (1–3), maximum splats (0 = unlimited),
  densification stop step (0 = OpenSplat's default), seed points sampled from the dense cloud
  (10000–2000000, default 125000) and a validation hold-out that withholds one random photo and reports its loss.
* **Ambiguous submissions** (timeout or 5xx) are never retried. The run enters
  `submission_unknown`; a sync looks the job up by its unique name `webodm-splat-<run uuid>`
  and either adopts it or fails the run so the user can start a new one.
* **Sync** is `POST …/splats/runs/<run>/sync`, called by the dialog every 15 s while open and on
  reopen. It verifies job name/app/version, maps the Tapis status and, on `FINISHED`, queues
  exactly one import. `GET` is read-only.
* **Import** only accepts `opensplat-<job uuid>.ply` plus its provenance manifest from the run's
  output directory: regular files within the directory, under the size limit, with matching
  app id, task id, run id and SHA-256. The existing `splats.rad` is replaced only after
  `splat-tools` succeeds; on failure the previous model is kept.

## Permissions and re-authentication

Every mutation requires the project `change_project` permission and the existing allocation
gate. Only the submitting user can sync or cancel a run. Other project viewers see a sanitized
status (no job id). If the user's Tapis token has expired, a new run is refused (401) and an
in-flight run pauses in `awaiting_signin` until the user signs in again and the dialog syncs.

## Deploying

1. Verify the staging/output roots exist and the path mappings are correct from both sides.
2. Back up the database, then run `python manage.py migrate` (adds `app_splatrun`, migration `0058`).
3. Set the variables above and restart web and worker; enable for an operator test first.
4. Roll back by setting `WO_OPENSPLAT_ENABLED=NO`. Run records, snapshots, results and existing
   splats are kept; nothing is deleted and no job is canceled automatically.

## Operator notes

* **Reconciler:** a Celery beat task (`reconcile_splat_runs`, every 60 s) syncs queued, running,
  unknown and importing runs with their owner's stored token, so runs finish with the dialog
  closed. An owner whose Tapis session expired cannot be synced, but a ClusterODX run of theirs
  that is queued, running or result-ready is still imported once its verified model is on shared
  storage: the reconciler checks `splats/output/<run>/manifest.json` and `model.ply` with the same
  provenance and sha256 checks as the import, and moves the run to importing. Progress, failures and
  cancellations of such a run show only after the owner signs in again (the worker's state file is
  not readable by WebODM). Runs in `cancel_pending` or `submission_unknown` always wait for sign-in.
* **Stuck imports:** an import with no progress for 10 minutes (e.g. after a worker restart) is
  re-queued by the next sync or reconciler pass. The import claim makes duplicates harmless.
* **Cleanup:** snapshots and results are kept until you remove them:
  `python manage.py cleanup_splat_runs --days 30 [--dry-run]` deletes the per-run directories of
  ready/failed/canceled runs older than that. Active runs are never touched.
* The Tapis job search (`name.eq.<name>`) and `archiveSystemDir` override are used as
  documented for Tapis Jobs v3 but have not yet been exercised against the live tenant.

## NodeSplat through ClusterODX (opt-in)

By default WebODM submits LS6 training directly to Tapis (`WO_OPENSPLAT_BACKEND=direct_tapis`).
Setting `WO_OPENSPLAT_BACKEND=clusterodx` pins **new** runs to a ClusterODX-managed NodeSplat
worker; existing runs keep the backend they were created with and are never silently moved.
It reuses the same staging/import path and adds a training phase, iteration progress and an
owner-only, per-attempt console in the Splats dialog.

| Variable | Default | Purpose |
|---|---|---|
| `WO_OPENSPLAT_BACKEND` | `direct_tapis` | `clusterodx` enables the NodeSplat backend |
| `WO_NODESPLAT_CLUSTER_URL` | empty | Optional override. When empty, the existing `WO_CLUSTERODM_URL` is used (a bare host means `https://`). http/https only, no credentials/query |
| `WO_NODESPLAT_PROFILE` | `nodesplat-v1` | Default node size (profile id) when ClusterODX's list is unavailable |
| `WO_NODESPLAT_AUDIENCE` | empty | Must equal ClusterODX `splat.instanceId` |
| `WO_NODESPLAT_GRANT_KEY_ID` | empty | Selects the verifier key in ClusterODX `splat.grantKeys` |
| `WO_NODESPLAT_GRANT_SECRET` | empty | HMAC secret (at least 32 bytes); deployment secret, never committed |

With neither URL set, or an empty audience, key id or a short secret, ClusterODX starts are disabled. With this backend,
`WO_OPENSPLAT_APP_ID` / `WO_OPENSPLAT_APP_VERSION` must match the NodeSplat app, because the
result manifest's app identity is verified before import. Apply the additive migration
`0059_nodesplat_backend` only after backing up the database. Logs: `GET
.../splats/runs/<run>/output?line=N` (add `download=1` for the retained console); they are
read-only and never touch the photogrammetry task log.
