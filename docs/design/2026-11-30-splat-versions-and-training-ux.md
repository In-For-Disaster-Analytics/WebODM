# Splat run versions and a first-class training UI

## Status
Implementing (PR 2) — revision 2 approved by the user on 2026-11-30. PR 1 merged as In-For-Disaster-Analytics/WebODM#50 (a61222b7) and deployed the same day. PR 2 (presets, chip, pin, PLY download, viewer selector, time estimate) in progress on branch `feature/splat-training-ux` ("ok start pr2", 2026-11-30).

## Objective
Keep every successful LS6 splat training as its own viewable version of the task's splat, let users switch between them, and move splat training out of the task dropdown into the task card with quality presets on top of the training levers that already flow through the pipeline.

## User need
- **Primary user:** the WebODM operator (Will) and project editors who train splats on LS6 from an existing photogrammetry task. They understand photogrammetry outputs; most do not know OpenSplat's parameters.
- **Secondary users:** project viewers who open the 3D view to look at a splat; the ClusterODX/NodeSplat operator who watches runs and disk use on corral.
- **Job-to-be-done:** try a few training settings on a task, see which result looks best, keep the good one and get back to a previous one without retraining.
- **Current pain:** "Splats" is an item in the task's right-hand dropdown, shown only for completed tasks. The modal mixes three jobs (train on LS6, upload a model made elsewhere, view or delete the model). Importing a run silently replaces the task's single `splats/model.rad`, so the previous result disappears from the viewer; the PLY of every run stays on corral but nothing can show it. Training state is invisible unless the modal is open. The first production run (2026-11-30) was blurred because the defaults were acceptance-phase values; the levers now exist (fork 49523f82) but sit behind an Advanced toggle with no guidance.
- **Definition of success:** from the task card a user sees whether the task has a splat, whether one is training and how far along it is, and can open the viewer with one click. In the training panel they pick Fast/Balanced/Best (or adjust levers), start a run, and when it imports it appears as a new version next to the earlier ones; they can view any kept version, make it the active one, and delete versions they do not want. Nothing a user does from the UI destroys the only copy of a result.

## Current code/system summary
- `SplatRun` (`app/models/splat_run.py`): one row per training attempt with `state`, `settings` (JSON), `output_path`, `snapshot_path`, `phase`, `progress`, `error`, non-null owner `user`, `created_at`, `updated_at` (`auto_now`). A DB constraint allows one run in an active state per task (`splat_run.py:52-56`). `task.splat_runs` is listed by `GET …/splats/runs` and the dialog uses the runs only as console sources.
- Import (`app/services/opensplat.py: import_run` ~689 → `worker/tasks.py: convert_splats` ~285): validates `model.ply` + `manifest.json` under `OPENSPLAT_OUTPUT_ROOT/<run id>/`, converts with `splat-tools --quality` to a temp file and `shutil.move`s it over `assets/splats/model.rad`, then `update_available_assets_field()` and a full `task.save()`. State READY is set after conversion (`opensplat.py:717`) in the same `try` as the install.
- `Task.ASSETS_MAP` (`app/models/task.py:180-227`) is a class-level dict of static relative paths; `'splats.rad'` → `splats/model.rad`. Readers: `is_asset_available_slow` (:448), `get_asset_file_or_stream` (:645), `get_asset_download_path` (:682), `update_available_assets_field` (:1427). Writers that misuse the getter as a destination: `worker/tasks.py:303`, `app/api/splats.py:150` (upload), `:173` (delete). `all.zip` is a deferred compress of the whole task directory (:181-184). `Task.duplicate()` copies the row with `pk=None` and hard-links the task directory (:543-572); `Task.delete()` rmtree's the task directory (:1600) and cascades `SplatRun` rows, so run output and staging directories under the splat roots are already leaked on task delete. `update_size()` walks the task directory only (:1837).
- Viewer (`ModelView.jsx`): `hasSplats()` (:260) checks `available_assets` for `splats.rad` and loads `<assets>/splats/model.rad` (:816) through `TaskAssets` (`app/api/tasks.py:843`), which serves any file under the task assets directory with a path-traversal check and HTTP Range support (:859-862); the splat loader fetches by Range.
- Task card (`TaskListItem.jsx`): Map / 3D Model / Report buttons from `available_assets` (:526-548); `shouldRefresh()` polls task JSON only while `isTaskActive(task)` (:84-86), so completed tasks never poll. `TaskSerializer` (`api/tasks.py:62-117`) uses `exclude`, so any new model field is exposed writable unless listed in `read_only_fields` (:115); the list queryset is `select_related('project').defer(...)` (:136-138).
- Retention: `cleanup_splat_runs --days N` → `opensplat.cleanup_runs` (:629) removes staging and output directories of runs in READY, FAILED or CANCELED whose `updated_at` is older than the cutoff. It is not scheduled. Because it includes READY and keys on `auto_now`, it is not usable as written once versions exist.
- Corral facts (run 3f4ac799): the run output directory `splats/output/<run>/` is created by WebODM (owner `tasclient_dsso`, mode `drwxrwsrwx`), the worker's `model.ply` (14.4 MB) and `manifest.json` inside it are owned by the TACC user with mode 0644, and the converted `model.rad` is 1.7 MB. Because the directory is WebODM-owned and world-writable, WebODM can unlink the worker's files; it cannot change their mode.
- Levers already plumbed end to end but not deployed: `num_iterations`, `image_size`, `sh_degree`, `max_gaussians`, `densify_until`, `seed_points`, `validate` (WebODM 49523f82, ClusterODX 0e913fd, opensplat-ls6 952a6d6).

## Proposed design

### 1. Versions (PR 1)

**Storage.** Every successful run gets its own immutable file `assets/splats/runs/<run id>/model.rad`, recorded on the row as `model_path` (relative to assets, validated against the pattern `splats/runs/<uuid>/model.rad` and the traversal helper on every read). `assets/splats/model.rad` stays as the *materialized active file*: activating a run hard-links (fallback copy) `runs/<id>/model.rad` to a temp name and `os.replace`s it onto `splats/model.rad`. `ASSETS_MAP`, `available_assets`, `download/splats.rad`, `all.zip`, exports, `duplicate()` and every existing test keep working unchanged, and rolling the code back leaves a valid model in place. (Supersedes revision 1's "ASSETS_MAP resolves to the active run".)

**Pointer.** `Task.active_splat_run` (FK to `'app.SplatRun'`, `null=True`, `on_delete=SET_NULL`, `related_name='+'`), listed in `TaskSerializer.read_only_fields` and in `Task.LINEAGE_FIELDS` so `duplicate()`/versions never copy it. The pointer is the UI's source of truth; the materialized file is what the asset machinery reads. Invariant enforced in the service layer: the pointer only ever references a READY run of the same task with an existing `model_path`.

**Import.** `convert_splats(task_id, splats_file, destination_relpath)` converts to a temp file and renames it into the run directory; it no longer touches `splats/model.rad` or saves the whole task. `import_run` then, in one `transaction.atomic()` with `select_for_update()` on the task row, sets `model_path`, `state=READY`, activates the run (materialize + pointer) and updates `available_assets` with `update_fields`. Retention runs after commit in its own `try`, log-only, never able to fail the import. A requeued import whose run already has `model_path` is a no-op.

**Legacy models.** Schema-only migration; no files move. Resolution for the viewer/card is: active run's `model_path` if set, else the legacy `splats/model.rad` if it exists. `adopt_legacy_model(task)` creates a synthetic run (`backend='upload'`, state READY, `user` = the acting user, or the project owner when called from a worker) whose directory holds a hard link to the legacy file, and sets the pointer. It runs lazily, under the task lock, the first time the Versions list is requested or before the first new import writes, and it is idempotent. Rollback never needs a reverse file move. (Supersedes revision 1's data migration.)

**Upload as a run.** Both upload branches (`.rad` direct, PLY via `process_splats`) reserve a run id, install the file under `runs/<id>/`, and only then create the row as READY and activate it; a failed conversion leaves no row. Upload runs have no `output_path`, so they show no PLY download. They are never auto-evicted by retention.

**Activate, delete.** `POST …/splats/runs/<id>/activate` and `POST …/splats/runs/<id>/delete`; both look the run up through `task.splat_runs` (never a bare `SplatRun.objects.get`), validate the UUID, and run under the task lock. Delete sets state `removed` (new non-active state) and, for the active run, re-points to the newest remaining READY run (or clears the pointer and the materialized file when none remains) *before commit*; files are unlinked in `transaction.on_commit`: the run's `.rad`, and its `OPENSPLAT_OUTPUT_ROOT/<id>` and staging directories through the root-bounded helper. The helper returns what it removed and what failed; failures are logged with the path and surfaced as "some files could not be removed", never swallowed (`ignore_errors=True` goes away). The viewer treats a 404 on a run URL as "this version was removed" and reloads task JSON. `POST …/splats/delete` is removed; the frontend uses per-run delete.

**Snapshots.** A run's input snapshot under the staging root is removed as soon as the run is READY; the training output (PLY, manifest, console) stays with the version until the version is deleted.

**Retention.** `apply_retention(task)`: among READY runs with `backend != 'upload'`, ordered by `created_at`, keep the newest 5 plus the active one; delete the rest with the same delete path. Runs in any active state (including `importing`) are never candidates. Called post-commit from import and from delete; re-reads state inside the lock so a run activated a moment earlier is skipped. Pinning is deferred to PR 2 (see scope).

**`cleanup_runs` rewrite.** The management command only touches runs in FAILED, CANCELED or `removed`, selected by `created_at`, plus staging/output directories whose UUID has no row (orphans, for example from task deletion before this PR). It never touches READY runs or the active run. Scheduling it stays a separate operator decision after the rewrite ships; nothing in PR 1 depends on it.

**Task delete.** Before `super().delete()`, collect the task's run ids and remove their output and staging directories through the bounded helper, closing today's leak.

**Quota.** `update_size()` already counts `assets/splats/runs/*/model.rad`; PLYs under `OPENSPLAT_OUTPUT_ROOT` are not counted, which is intended: they are worker output, bounded by retention, and the panel shows their size separately.

**Viewer.** The 3D page accepts `?t=splats&run=<id>`; the loader fetches `<assets>/splats/runs/<id>/model.rad` and, without a run id, the active run's path (legacy path as fallback). The in-viewer version selector is deferred to PR 2.

### 2. Task card (PR 1, button) and chip (PR 2)
- `TaskListItem` adds a **Splats** action button next to Map / 3D Model when `available_assets` contains `splats.rad`, opening `/3d/…?t=splats`. This needs no new data.
- The training chip ("Training 2300 / 7000", "Converting", phase labels) moves to PR 2 with a dedicated lightweight poll (`GET …/splats/runs?active=1`, every 10 to 15 s, only while a run is active for that task) instead of a field in the hot task JSON, because completed tasks do not poll and the task list serializer must not gain a per-task query. Chip state mapping: `importing` = "Converting"; the chip clears when the task's active run id changes.

### 3. Training panel: presets over levers (PR 2)
- Two tabs: **Train** (preset, Advanced levers, Train on LS6, status, console, cancel) and **Versions** (date, preset or iteration count, image size, size on disk, state; actions View, Make active, Delete; Upload a model; collapsed "Train elsewhere" section with the offline download steps).
- Presets as client-side bundles of the existing levers; the resolved settings are stored as today plus `preset` (`fast|balanced|best|custom`) on the row (PR 2 migration):

| Preset | iterations | image_size | sh_degree | seed_points | max_gaussians |
|---|---|---|---|---|---|
| Fast | 7000 | 1920 | 1 | 125000 | 2000000 |
| Balanced (default) | 15000 | 2560 | 2 | 250000 | 5000000 |
| Best | 30000 | 3840 | 3 | 500000 | 0 (unlimited) |

  Confirmed as the starting point: one run per preset on the acceptance task before the values are frozen.
- Changing any Advanced value shows "Custom". A time hint next to the button from a fixed per-iteration, per-megapixel constant, labelled as an estimate.
- PR 2 also adds `pinned` (never auto-evicted, capped at 3 per task), the PLY download for trained runs (`GET …/splats/runs/<id>/model.ply`, streamed from the run output), and the in-viewer version selector.

## Files likely affected
- PR 1: `app/models/splat_run.py` (`model_path`, `removed` state, `backend='upload'`, constraint untouched), `app/models/task.py` (`active_splat_run`, `LINEAGE_FIELDS`, pre-delete cleanup), one schema migration; `app/services/opensplat.py` (activate/materialize, adopt_legacy_model, delete, apply_retention, cleanup_runs rewrite, import_run ordering, run_status fields), `worker/tasks.py` (`convert_splats` destination), `app/api/splats.py` + `app/api/urls.py` (activate, delete, upload refactor, remove `splats/delete`), `app/api/tasks.py` (`read_only_fields`), `app/static/app/js/ModelView.jsx` (run URL), `TaskListItem.jsx` (button), `SplatsDialog.jsx` (per-run delete and activate in the existing model-actions block; the full Versions tab is PR 2). Tests: `test_splat_runs.py`, `test_nodesplat_backend.py`, `test_splats.py`, `test_api_task.py`.
- PR 2: `SplatsDialog.jsx` tabs/presets/versions list, chip poll in `TaskListItem.jsx`, `preset`/`pinned` migration, PLY download endpoint, viewer selector, `SplatsDialog.scss`.
- Docs: `docs/upgrade/opensplat-ls6-training.md`; DSO architecture WebODM page for the new endpoints.
- No change in ClusterODX or opensplat-ls6.

## API/schema changes
- PR 1 — `SplatRun`: `+model_path varchar(1024) default ''`, new state `removed` (non-active), backend value `upload`. `Task`: `+active_splat_run_id uuid null` (read-only in the API). Run list entries gain `model_path`, `is_active`, `backend`. New: `POST …/splats/runs/<id>/activate`, `POST …/splats/runs/<id>/delete`. Changed: `POST …/splats/upload` returns the created run. Removed: `POST …/splats/delete`. Asset URL `splats/runs/<run id>/model.rad` served by the existing `TaskAssets` route.
- PR 2 — `SplatRun`: `+pinned bool`, `+preset varchar(16)`, `+model_bytes bigint`. New: `POST …/runs/<id>/pin`, `GET …/runs/<id>/model.ply`, `GET …/splats/runs?active=1`.

## Data flow
1. Train (unchanged contract): dialog → `POST …/splats/runs` with resolved settings → staging, ClusterODX, Tapis, NodeSplat, artifact verification.
2. Import: `adopt_legacy_model` if needed → convert to `runs/<id>/model.rad` → lock task row → `model_path`, READY, materialize `splats/model.rad`, pointer, `available_assets` → commit → `apply_retention` (log-only).
3. Viewer: `runs/<id>/model.rad` for a selected or active version; task card button from `available_assets`.
4. Activate / delete: lock → pointer and materialized file updated → commit → files unlinked on commit → result reports any path that could not be removed.
5. Task delete: run directories removed through the bounded helper, then the task directory.

## Risks and tradeoffs
- **Two copies of the active model** (run file plus materialized file): a hard link costs nothing on corral; where linking fails a copy costs one extra `.rad` per task. Accepted for the compatibility it buys.
- **Deleting worker-owned files.** Works today because WebODM owns the world-writable run output directory; if the directory mode ever changes, delete reports the failure instead of pretending. Acceptance includes a delete as the service uid.
- **Lazy adoption** means a task with a legacy model has no run row until someone opens Versions or imports; the card and viewer work regardless through the fallback.
- **Retention and age cleanup are now disjoint by state** (READY only ever handled by count; FAILED/CANCELED/removed/orphans by age), so they cannot delete each other's survivors.
- **Viewer mid-stream during delete** of an inactive version yields a clean "removed" message rather than mixed bytes, because run URLs are immutable and the active file is replaced atomically.
- **Scope.** PR 1 is backend plus minimal UI (button, activate/delete in the existing dialog); PR 2 carries the visible redesign. The user sees versions working before the UI is reshaped.

## Alternatives considered
- **Dynamic `ASSETS_MAP` resolution** to the active run's file (revision 1, also the architect's preference with a per-task resolver in the three readers): rejected after the skeptic review because `all.zip`, `duplicate()`, `update_available_assets_field` and the existing tests all assume the static path and would need coordinated changes; the materialized active file gives the same UX with none of that surface.
- **Eager data migration** moving `splats/model.rad` into run directories: rejected; non-transactional file moves during `migrate` on corral can lose models on partial failure and make a code-only rollback leave old code pointing at a missing file.
- **`splat_status` in the task JSON** for the chip: rejected for PR 1; the list serializer would need a prefetch and completed tasks would need to poll full task JSON. A dedicated poll is cheaper and only runs while a chip is showing.
- **Restore on demand**, **whole-task versions**, **splat as a wizard output**, **server-side presets**: as in revision 1 (rejected, rejected for splats, deferred, deferred).

## Test plan
- Backend: import writes to the run directory, materializes the active file and sets the pointer in one transaction; a crash between convert and commit leaves no READY row and the old active file intact; activate/delete under lock with pointer-first ordering; delete of the active run falls back or clears; delete reports unremovable paths; retention keeps newest 5 + active, skips upload runs and any active-state run, never fails an import; `adopt_legacy_model` idempotent and lock-safe; `cleanup_runs` never selects READY or active runs and finds orphan directories; task delete removes run directories; `duplicate()` does not copy the pointer and the copy still has a working legacy file; serializer rejects writes to `active_splat_run`; activate/delete refuse a run of another task (404) and non-READY runs (409).
- API: endpoint status codes and permissions (viewers cannot activate/delete).
- Frontend: button appears from `available_assets`; viewer loads `?run=<id>` and falls back to active; 404 on a run URL shows the removed message.
- Manual acceptance on production: import two runs, switch, delete the inactive one as the service uid and confirm the corral directory is gone, delete the active one and confirm fallback, open a task with a legacy model and confirm adoption on first Versions list.

## Documentation plan
- `docs/upgrade/opensplat-ls6-training.md`: versions, materialized active file, retention, delete semantics, new endpoints, lazy adoption.
- DSO architecture WebODM service page: new/removed endpoints.
- `nodesplat-worker` design spec: pointer to this spec under its 2026-11-30 decisions.

## Rollout/rollback plan
- PR 1: schema-only migration, deploy with `./webodm.sh liveupdate` + restart outside an active import. Rollback: redeploy the previous master; `splats/model.rad` is always a valid current model, run files are ignored by old code, the new columns are harmless.
- PR 2: frontend plus the `preset`/`pinned`/`model_bytes` migration; rollback is a code revert.
- `cleanup_splat_runs` scheduling: separate operator decision after PR 1 is in production for a week.

## Open questions
- None blocking. Project-level retention and a pin cap other than 3 can follow once usage is known.

## Decisions
- 2026-11-30 — User chose per-run versions with an active pointer ("1 is fine") over restore-on-demand and whole-task versions.
- 2026-11-30 — User liked all four UI options; this spec delivers badge, split panel and presets; splat-as-wizard-output is a follow-up spec.
- 2026-11-30 — Levers implemented first (WebODM 49523f82, ClusterODX 0e913fd, opensplat-ls6 952a6d6), not deployed while the user's test run is active; presets build on them without new fields.
- 2026-11-30 — Revision 1 approved by the user with all assumptions confirmed: auto-activate on import, fall back to newest on delete, keep 5 + active (+ pinned), weekly cleanup of 30-day-old failed leftovers, preset table as the measured starting point, time estimate included, `splats/delete` removed.
- 2026-11-30 — Architect review: proceed with changes (per-task resolver, no eager migration, read-only pointer, prefetch for status, duplicate semantics, pointer-first delete, task-delete cleanup). Skeptic review: revise (F1 `cleanup_runs` deletes READY PLYs, F2 delete failures swallowed, F3 migration unsafe, F4 static `ASSETS_MAP`, F5 writable pointer, F6–F9 ordering/locking/upload/chip, F12 scope cuts). Revision 2 adopts the skeptic's materialized-active-file design over the architect's resolver, drops the data migration for lazy adoption, rewrites `cleanup_runs` by state, makes delete report failures, locks every mutation on the task row, moves the chip to a dedicated poll in PR 2, and defers pin, PLY download and the viewer selector to PR 2. Corral evidence (run 3f4ac799) shows the run output directory is WebODM-owned and world-writable, so WebODM can delete worker PLYs; the design still reports rather than hides failures.
- 2026-11-30 — PR 1 implemented on `feature/splat-versions` as specified in revision 2. Deviations: none in design; two harness notes. (a) The pre-existing `test_splats.test_splats` fails at its first authenticated request in the local Docker harness on untouched master too (session login does not stick in that image), so the versions assertions were added as a separate `test_uploaded_models_are_versions` using token authentication, and the old test's expectations were updated for when the harness is fixed. (b) `delete_run`/`apply_retention` refresh the task size after the post-commit file removal, since the size computed inside the transaction predates the unlink. Tests: 78 pass (test_splat_runs, test_nodesplat_backend, the new splats test), `makemigrations --check` clean, JSX syntax-checked with Babel. Frontend in PR 1: Splats button on the task card, per-version View / Make active / Delete list in the dialog, viewer `?run=<id>`.
- 2026-11-30 — QA review of PR 1 (no blockers, six should-fix items) applied in commit 2: the task lock covers only the task row (`select_for_update(of=('self',))`); the fallback after deleting the active version skips siblings whose file is missing; the file swap is the last statement of every pointer transaction and the size recount runs explicitly afterwards, so a failed swap rolls back cleanly; `cleanup_runs` ages failed/canceled/removed runs by `updated_at` (a long-queued run that fails today keeps its grace period); a run's staging snapshot is reclaimed as soon as it is READY (only the model and the training output are kept, bounding growth per version); a conversion that lands but never becomes READY is discarded; the viewer's `run` parameter is parsed with `uuid.UUID`; a duplicated task drops `splats/runs` and adopts its materialized model as its own first version; legacy adoption is always attributed to the project owner. Tests: 83 pass in the Docker harness.
- 2026-11-30 — PR 1 merged (#50, a61222b7) and deployed with `./webodm.sh liveupdate` + `restart` after the 7000-iteration test run (a08c8d43) had imported; DB backed up first (`~/backups/webodm-pre-splat-versions-20261130-1500.dump`). Migration 0063 applied cleanly. Legacy models of the two tasks with READY runs were adopted as upload versions (9c169dd9, 7a2e7538) and set active; their earlier clusterodx runs stay READY with no model file, as designed. No deviations.
- 2026-11-30 — PR 2 started on `feature/splat-training-ux` ("ok start pr2"). Decisions taken while implementing: (a) the preset table is served by the backend (`PRESETS` in `app/services/opensplat.py`) and the run records `preset` only when the resolved settings really match that bundle (`preset_for`), otherwise `custom`, so the label can never lie; the dialog keeps a copy of the table only for the moment before the list loads. (b) The training chip's bootstrap: a completed task that has a point cloud and cameras probes `GET …/splats/runs?active=1` once on mount, then polls every 15 s only while a run is active; when the run ends the card refreshes its task JSON once. This is the one request per trainable card that the spec's "only while active" could not avoid without touching the list serializer. (c) `pin` is an explicit `pinned=1|0` flag, cap 3 per task (409), only READY versions with a model; a pinned version can still be deleted by the user. (d) The PLY download is open to anyone who can view the task (same as the model itself) and answers 404 for uploads and for a cleaned output directory; `ply_bytes`/`model_bytes` are reported by the list (one stat per READY run; the lightweight poll never stats). (e) The in-viewer selector replaces the SplatMesh in place and rewrites the `run` query parameter; the active version is always addressed without `run` so shared links stay valid after the next import; hidden on public shares (the run list needs a signed-in viewer). (f) Time estimate constants from three production runs read through the Tapis Jobs API on 2026-11-30 (node setup 150–300 s, preparation ≈0.4 s/image, training ≈0.065 s/iteration at 1920 px, scaled by pixel area); queue wait excluded and labelled as an estimate. The Balanced preset becomes the dialog's starting point (was 7000/1920 defaults). (g) The "Validate on a held-out photo" checkbox overlap reported by the user is fixed by dropping Bootstrap's `checkbox-inline` in that block. Measuring one run per preset before freezing the table is still owed and recorded in the upgrade guide.

## User feedback / decisions
- 2026-11-30 — "I approve." (revision 1).
- 2026-11-30 — "ok fold those into the spec and start PR 1": revision 2 approved (materialized active file, schema-only migration with lazy adoption, `cleanup_runs` by state, locked pointer-first mutations with reported delete failures, PR 1 scope = versions + activate/delete + Splats button + viewer run URL).
- 2026-11-30 — "ok go a head an merge pr and deploy it": PR 1 merged and deployed.
- 2026-11-30 — "ok start pr2": PR 2 implementation started.
