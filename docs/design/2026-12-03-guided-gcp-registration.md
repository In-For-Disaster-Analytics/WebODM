# Guided GCP registration for WebODM

Status: Implementing

## Objective

Build a task-aware WebODM plugin that makes it practical to mark ground control points (GCPs) in overlapping images, both before processing and after a first reconstruction, and produces an ODX-compatible `gcp_list.txt`. Include survey-sheet import and checkpoints in the first release.

## User need

The current POSM interface makes users re-upload photos and hunt through them. A user should pick or import a real-world point once, review likely images as crops, correct each image mark, and save the result without manually assembling a text file. Users may have coordinates but no GCP file. When surveyed coordinates do not exist, users want to select approximate map coordinates; the UI must explain that these are not independent ground truth.

## Current code/system summary

- `coreplugins/posm-gcpi` serves an iframe containing `webodm-posm-gcpi`; it has no task context.
- WebODM stores uploaded images in the task directory. The authenticated image thumbnail route already supports `size`, `center_x`, `center_y`, `zoom`, and point overlays (`app/api/imageuploads.py`). Task orthophoto/DSM tiles and `shots.geojson`/`cameras.json` are available after a suitable run (`app/models/task.py`).
- ODX's `shots.geojson` includes image name, camera ID, dimensions, focal estimate, position, and rotation; `cameras.json` contains camera model parameters. These are derived from OpenSfM but are not the full reconstruction. NodeODX's default `all.zip` includes `odm_report`, `cameras.json`, and `images.json`, but **does not include `opensfm/reconstruction.json`** (`nodeodx-ls6/.../libs/Task.js`). The initial design must use exported assets or gracefully fall back, not assume reconstruction is in WebODM.
- ODX accepts a CRS header followed by `X Y Z image_x image_y image_filename point_name` rows. A `CHK-` point name marks a checkpoint (`ODX/opendm/gcp.py`). WebODM's image resize path adjusts an existing GCP file when images are resized.
- In this checkout, WebODM's `restart` route sends updated options to the processing node; it does **not** upload a newly written local GCP file (`app/api/tasks.py`, `app/models/task.py`, `nodeodm/models.py`). A local GCP edit cannot safely be described as an in-place restart. The DSO architecture page mentions newer version/resume APIs that are absent here; the current code controls this design.
- WebODM plugin API mounts and task permission helpers exist. `TaskNestedView.get_and_check_task()` permits read access to public tasks, so write routes need a separate `change_project` check.
- `Task.scan_images()` currently lists every regular file in the task input root. Drafts and temporary files there would be counted and potentially submitted as inputs.

## Proposed design

### User flow

1. A **Guided GCPs** action opens a task workspace. A fresh task with uploaded images uses **Fresh** mode; a completed task with usable camera assets uses **Refine** mode. A completed task lacking those assets falls back to Fresh-style candidate ranking.
2. Add points by (a) importing a CSV survey sheet, (b) entering name/coordinates/elevation from an identified external source, or (c) clicking an **external reference basemap** and reviewing the coordinate/elevation. The existing ESRI Satellite/OpenStreetMap basemaps can be offered; the selected provider and capture date, when known, are stored as provenance. A point clicked only on the task's own orthophoto is a draft annotation, not an exportable new GCP: its coordinates merely repeat the first reconstruction. If external tiles are unavailable, map picking is unavailable but typed coordinates and survey import remain. Display CRS, units, vertical datum, and coordinate source prominently. A map-derived coordinate is labeled **approximate** on every point and in the export preview, and the user must explicitly confirm its approximate use before Apply. A point without an external real-world position stays a draft image mark and is not exported as a GCP. CSV preview is read-only; the user explicitly accepts valid rows into the draft.
3. Fresh mode reads image EXIF GPS and optional orientation on the server, ranks nearby images, and shows a map plus a contact sheet. Missing yaw or altitude must not imply a precise footprint. Users can search/select any image, so missing or poor EXIF does not block marking.
4. Refine mode uses `shots.geojson` and the matching `cameras.json` camera model to project a point with a known 3D position into candidate images. Show predicted marks as *suggestions*, with nearby crops served from WebODM. Users explicitly confirm or move marks. Reject behind-camera, outside-frame, and unsupported-camera projections; provide the Fresh-style picker as fallback. An externally located point needs a valid height source (DSM sample or entered/surveyed elevation) for projection; any inferred height is labeled approximate. The orthophoto is a visual overlay, never the sole coordinate source for a new GCP. No fixed promise of pixel accuracy or a fixed number of candidates.
5. A point panel lists confirmed observations, skipped images, role (control/checkpoint), and validation issues. Only independently surveyed points may be checkpoints; approximate points cannot serve as independent accuracy validation. Export requires an explicit coordinate source, CRS, valid filenames, in-bounds pixels, and a height decision: surveyed/entered Z, DSM-inferred Z, or explicitly unknown Z (ODX `nan`, to be verified by a parser test). Show ODM's guidance (at least three image observations per point and around five distributed controls) as warnings, not arbitrary hard failures.
6. **Save draft** stores editable point and observation data only, in private plugin storage outside the task input root. **Export file** validates the draft and returns the exact `gcp_list.txt` as a download without changing task inputs or starting processing. **Apply to task** persists that validated file: for a fresh uncommitted task, place it in that task's input directory; for a completed task, create a new *partial* task containing only validated original source images, the new GCP file, and any explicitly supported input-side support files. This action does not submit a job. **Submit** uses the existing task commit/submission flow, with allocation and Tapis checks and an explicit confirmation of compute cost. Keep the original completed result and its assets untouched. A first-run task must not be in a queued/running state when inputs are changed.

### Coordinate and image rules

- CSV v1 accepts UTF-8 with header mapping for point ID, X/Y or lon/lat, Z, role, and optional accuracy columns. Require an explicit horizontal CRS and a user-confirmed vertical datum/units when Z is supplied; show a row-level preview before import. Reject duplicate IDs with conflicting coordinates and nonfinite X/Y values. Do not silently guess axis order, feet/meters, or orthometric versus ellipsoidal height. Missing Z is represented as explicitly unknown, subject to ODX compatibility validation.
- The project uses one output CRS per GCP file. Transform imported/projected coordinates server-side with a tested CRS library. The output rows use **image pixels in the original input image dimensions** and exact task filenames. Confirm the resize behavior against the actual submission path; do not rescale twice.
- Checkpoints serialize with a `CHK-` prefix, following ODX's parser. Draft metadata retains the original point ID and coordinate provenance.
- Browser state is editable, but the server revalidates all fields and generates the file. Suggestions are never silently accepted as observations.
- The processed-task Apply path creates a fresh `Task` row rather than calling `Task.duplicate()`: initialize `partial=True`, `public=False`, `public_edit=False`, no UUID/status/available assets/prior submitter, default `resize_to=-1` because source images have already been resized, and source options filtered of stale `rerun-from`/file-path settings. Select or auto-assign a processing node through normal WebODM rules. Copy regular image files only after extension/content/filename/symlink validation. Support files are handled by an explicit allowlist (`geo.txt`, `image_groups.txt`, compatible `align.*`) or Apply stops with an explanation; the old GCP file is replaced by the new one. Use actual file copies, not hard links. Stage files before making the target task visible, remove staged files and the row on failure, and record the target task ID against the draft revision. Recheck source task state immediately before Apply.

## Files likely affected

- New `coreplugins/guidedgcp/`: manifest, plugin mounts, task API views, CSV/EXIF/projection/GCP services, frontend assets, and focused tests.
- Possibly `app/models/task.py` or `app/api/tasks.py` for a small reusable, authenticated task-clone/submission helper if plugin code cannot safely use existing primitives. Avoid changing POSM code until the new flow is proven.
- Plugin setup/help documentation and `DSO-Architecture/docs/services/webodm.md` when endpoints and user-facing behavior are implemented. The architecture repo is outside this workspace's writable roots, so updating it will need its normal access/approval path at implementation time.

## API/schema changes

Plugin-scoped endpoints under `/api/plugins/guidedgcp/task/{task_id}/` (final payloads to be fixed in implementation review):

| Method/path | Purpose | Permission |
| --- | --- | --- |
| `GET state` | Mode, inputs, asset readiness, saved draft, coordinate provenance | Authenticated project view |
| `POST survey-preview` | Parse/validate a bounded CSV upload; return rows and errors without saving; UI acceptance sends chosen rows in `PUT draft` | Project change |
| `POST candidates` | Rank images or project a 3D point; return coordinates/confidence/fallback reason | Authenticated project view |
| `GET crop/{image}` | Bounded image crop based on validated filename and pixel window | Authenticated project view |
| `PUT draft` | Validate and atomically save draft with revision token | Project change |
| `POST export` | Validate current saved draft/revision; return a `gcp_list.txt` attachment, with no task-input write | Project change |
| `POST apply` | Validate saved draft/revision and persist GCP input to an uncommitted task or create a new partial task from completed inputs; return the target task ID, no job submission | Project change |
| Existing task `POST commit` | Explicit submit on the target partial task after compute-cost review | Existing WebODM commit permissions, allocation, and Tapis checks |

No database migration is planned. Store versioned draft JSON in private plugin persistent storage outside task inputs, with atomic replacement and a revision token to avoid overwriting another editor. All plugin endpoints perform explicit authenticated project permission checks, including for otherwise-public tasks; public-task visibility alone never exposes EXIF positions, survey coordinates, drafts, crops, or candidates. Require `change_project` for preview, save, export, and apply. Resolve image names against an image-only inventory, reject path components and symlinks, and validate finite numeric fields and bounded point IDs (including preventing newline/whitespace injection and accidental `CHK-` prefix). Limit CSV bytes/rows, crop dimensions/total decode work, candidate count, and request rate. Keep Tapis tokens server-side. Exact route naming and whether crop can reuse the existing thumbnail implementation are implementation decisions. Apply must serialize concurrent requests against the source task, persist a revision-to-target mapping, and recover or clean up after a partial failure so retries cannot create duplicate tasks.

## Data flow

`task images + EXIF / shots.geojson + cameras.json + external reference basemap + optional orthophoto/DSM` → server candidate service → browser review of crops → confirmed per-image pixels + surveyed/external approximate coordinates → validated private draft → optional downloaded GCP file → explicit apply to task input directory → separate standard task submission. The processed-task path creates a new private partial task with source images and the GCP file; outputs from the original task remain available for comparison.

## Risks and tradeoffs

- **Accuracy:** Image overlap or a map click cannot create surveyed ground truth. Approximate coordinates from an external basemap may help coarse placement but can bias a reconstruction or make it worse; distinguish them from surveyed controls, require explicit confirmation, and do not claim survey-grade improvement. A point copied from the task's own orthophoto is circular and is never offered as new control. Image-only tie-point optimization is outside this release.
- **Projection:** Exported shots may not fully capture all camera/distortion models or may be absent for split/multispectral/pseudogeoreferenced tasks. Implement and test supported models explicitly; fall back to manual selection rather than present unreliable crosshairs.
- **Height and datum:** A 2D map click cannot be projected accurately without a 3D height. DSM values inherit first-run errors; geoid/ellipsoid mismatch can create systematic vertical error. Unknown Z disables projected crosshairs but can still support Fresh-style image selection if ODX's `nan` path is verified.
- **Task handoff:** A WebODM local file edit does not reach an already completed remote NodeODM task through `restart`. A new task submission costs compute and must preserve the original. A real LS6 handoff test must prove the GCP file reaches ODX before promising Apply in production.
- **Concurrency/security:** Public task read access must not expose private photo/EXIF/survey data through this plugin. Bound image and CSV work to prevent resource exhaustion; validate filenames/CRS/IDs, protect draft revisions, and recover partial Apply operations.
- **Existing dirty checkout:** Several WebODM files and `.wolf/` already have unrelated changes. Implementation must preserve them and treat `.wolf/` as read-only.

## Alternatives considered

- **Extend the POSM iframe:** Retains its separate image-upload workflow and lacks task context; use a new task-aware plugin.
- **Use full `opensfm/reconstruction.json`:** Best projection fidelity, but not in current default NodeODX output archive; defer any remote asset/API expansion until proven necessary.
- **Edit GCP then call WebODM `restart`:** Rejected because the existing restart call does not upload changed inputs.
- **Use only manual image marking:** Reliable fallback, but it misses the main usability improvement when camera data exists.
- **Treat GPS/map points as surveyed GCPs:** Rejected as misleading for accuracy. Approximate points must come from a named external coordinate source, never solely from the task's own orthophoto, and cannot be checkpoints.

## Test plan

1. Fixture tests for CSV parsing, CRS/axis/unit/datum decisions, duplicates, malformed rows, `CHK-` serialization, unknown-Z support, filename encoding, bounds, and image resize behavior.
2. Projection tests against a known ODX fixture or synthetic cameras for supported lens models, camera-behind/outside-frame cases, and round-trip pixel error; unsupported models must return fallback, not a crosshair.
3. API tests for private/public tasks, authenticated view versus change permission, traversal/symlink attempts, malicious point IDs, crop/CSV/decode bounds, stale draft revision, and an atomic save failure.
4. Flow tests with a partial task and a completed task: survey preview → explicit row acceptance → marks → save outside task inputs → export without mutation → apply → private target task input contains only expected files → separate submit → processing node receives the GCP file. Verify original task inputs/outputs are unchanged, concurrent/retried Apply does not duplicate tasks, failure cleanup works, and only surveyed checkpoint role survives.
5. Manual UX test on a representative overlapping flight: find a point, correct marks, recover from missing EXIF/assets, and verify no projected suggestion is accepted without a click.

Passing means the generated file parses in the ODX GCP reader, the submitted processing task actually receives it, permission/size limits hold, and fallback is usable when projection data is absent. A representative LS6 fixture must prove coordinate-frame/camera-model projection accuracy before enabling predicted crosshairs; a representative LS6 submission must prove GCP handoff before enabling Apply. A real processing run is required before claiming georeferencing improvement.

## Documentation plan

Document the two modes, CSV template, horizontal/vertical CRS requirements, surveyed versus approximate coordinates, checkpoints, processing cost, and new-task behavior in plugin help. Update the DSO WebODM service page for actual endpoints and integrations after implementation.

## Rollout/rollback plan

Ship disabled by default alongside POSM. Validate on a nonproduction representative task, including the ClusterODX/LS6 path, before enabling for users. Roll back by disabling the plugin; generated tasks and exported files remain ordinary WebODM artifacts. Do not remove POSM until users have verified the new flow.

## Open questions

1. Which surveyed CSV formats must be supported beyond the proposed mapped-header CSV? A sample sheet would settle header, CRS, and height conventions.
2. ~~Which camera projection types and task configurations occur in representative LS6 output?~~ Answered 2026-12-03: all six inspected LS6 tasks use the OpenSfM Brown model with non-zero distortion (DJI M3M, M4E); see the decision below.
3. Is a single initial processing task sufficient, or should a later iteration use an explicit cheaper reconstruction-only first pass?
4. Does the current NodeODX/ODX combination accept `nan` elevation end to end for approximate map points? If not, require an entered or DSM-derived Z before apply.
5. Are the existing external basemaps suitable and available in the deployment, or should a configured external layer be required for map picking? The fallback is typed coordinates with named source or surveyed import.

## Decisions

### 2026-12-03 - Include both task stages and survey import

- **Decision:** Design Fresh and Refine modes and CSV survey-sheet import for the first release.
- **Reason:** The user explicitly selected both modes and survey-sheet import.
- **Alternatives rejected:** Refine-only and manual coordinates-only first increments.
- **User feedback:** “Both modes”; “Include survey-sheet import.”
- **Impact on implementation:** Requires EXIF candidate ranking, CSV parsing/validation, and mode fallbacks in addition to projection.

### 2026-12-03 - Use a new task to apply GCPs after processing

- **Decision:** Design processed-task application as a new task submission, preserving the original task.
- **Reason:** Current restart passes options but has no changed-input upload path.
- **Alternatives rejected:** Assuming in-place restart picks up locally saved GCPs.
- **User feedback:** Not yet reviewed.
- **Impact on implementation:** The plugin needs a safe task-input creation path and an explicit submit action.

### 2026-12-03 - Support approximate map coordinates

- **Decision:** Include map-picked approximate coordinates when no survey positions exist, with conspicuous provenance and accuracy labeling. Keep image-only tie-point optimization out of this release.
- **Reason:** The user selected approximate map coordinates as the no-survey goal.
- **Alternatives rejected:** Treating map coordinates as surveyed control; adding a separate tie-point solver to the first release.
- **User feedback:** “Approximate map coordinates.”
- **Impact on implementation:** Draft and export need coordinate provenance; projection needs an explicit height decision and fallback.

### 2026-12-03 - Correct design after independent review

- **Decision:** Keep drafts in private plugin storage; use an input-only new-task constructor; require externally sourced coordinates for approximate GCPs; restrict checkpoints to surveyed points; require explicit permissions and representative LS6 projection/handoff gates.
- **Reason:** Architect, skeptic, and security reviews found task-root submission, circular georeferencing, task-state inheritance, and private-data exposure risks in the first draft.
- **Alternatives rejected:** Root-level draft JSON, unchanged `Task.duplicate()`, orthophoto-derived GCPs, public-task access to plugin data, and unvalidated projection or submission assumptions.
- **User feedback:** The user has not reviewed these revisions yet.
- **Impact on implementation:** Adds private storage, a safe task constructor, provenance checks, permission/size/concurrency controls, and LS6 validation before feature enablement.

### 2026-12-03 - Approve implementation and gate projected suggestions

- **Decision:** Implement the reviewed plugin with the importable name `guidedgcp`. Keep camera-projected crosshairs behind `WO_GUIDED_GCP_PROJECTION_VALIDATED`, off by default until a representative LS6 fixture verifies the coordinate transform.
- **Reason:** The user approved implementation; the repository's existing LS6 test fixtures do not contain enough shot pose and camera information to validate crosshairs.
- **Alternatives rejected:** Enabling unverified projected positions by default; using a hyphenated Python package name for the new plugin.
- **User feedback:** The user replied “approve” to the In Review spec.
- **Impact on implementation:** New routes use `/api/plugins/guidedgcp/`; Fresh-style candidate ranking remains available while projection validation is pending.

### 2026-12-03 - Projection validated on LS6 output; Brown model implemented; suggestions on by default

- **Decision:** `gcp_service.project_world_point` implements OpenSfM's perspective and Brown forward projections (distortion and principal point included), replacing the first implementation's "perspective with zero distortion" gate. `WO_GUIDED_GCP_PROJECTION_VALIDATED` now defaults to YES and remains a kill switch.
- **Reason:** Every production camera inspected (six LS6 tasks) is a Brown model with non-zero `k1..k3`, `p1`, `p2`, so the earlier gate would never have produced a suggestion. The conventions (camera coordinates `R·(X−C)`, normalized coordinates scaled by `max(w,h)`, pixel centre at `(w−1)/2`) were verified against two LS6 tasks by projecting each task's own colored point cloud into its images and by DSM ray-cast click transfer between overlapping frames: median transfer error 4 to 5 px, 1 px on the best nadir pairs, about 10 px on oblique urban facades. Method and numbers: `coreplugins/guidedgcp/validation/README.md`.
- **Alternatives rejected:** Keeping the flag off pending a GCP-processed task (none exists in production); using `opensfm/reconstruction.json` (not exported by NodeODX).
- **User feedback:** The user asked for this validation ("ok do it") after the status review; the default flip has not been separately confirmed.
- **Impact on implementation:** `tests_service.py` pins the convention with a real shot, camera, and point from task d08a54b5. Shots whose processed dimensions differ from the stored image are skipped. Open question 2 is closed.

### 2026-12-03 - Zoomable viewer, map-view image filter, and mark transfer

- **Decision:** Add a full-screen image viewer (wheel zoom, pan, native-resolution crops of the visible region), a map-view filter backed by a new `footprints` route, and prediction of a point's mark in every overlapping image from the marks already confirmed. One mark yields a line per image (the ray's projection) plus a best guess from the task DSM; two or more marks are triangulated.
- **Reason:** User request after the first deploy: zoom into images to find the exact location, filter images that overlap a map area, and calculate where the mark should be in the other images. Geometric tests on two LS6 tasks: triangulation from two marks with two pixels of click noise predicts a median 2.5 px from truth (90th percentile 8 to 9 px), three marks about 2 px; a single mark depends on the depth estimate (median 14 px via DSM, with a 30% tail on oblique urban imagery where rays graze the smoothed DSM), which is why one mark shows a line rather than only a point. The true mark lies a median 1.1 to 1.3 px from that line. Footprints contained 100% of the point-cloud points each camera sees on both tasks.
- **Alternatives rejected:** Single-mark point prediction from the point's coordinates alone (85 to 160 px median error with a 2.5 m coordinate offset); image matching to auto-place marks (unreliable on snow and repetitive facades, and marks must stay user-confirmed).
- **User feedback:** "ideally we should calculate approximately where the mark should be on all the other images that overlap."
- **Impact on implementation:** New `footprints` route (project view permission); `crop` gains `rw`/`rh` and a 2048 px output cap; candidate and crop throttles raised to 240 and 600 per minute for interactive use; candidates cap raised to 100 with paged cards.

### 2026-12-03 - Feedback round: proposals, draggable marks, multispectral, speed

- **Decision:** Every overlapping image gets a proposed mark after the first hand-placed mark; proposals can be accepted individually or all at once, removed, or dragged. Marks store `source` (`manual` or `accepted`), and predictions use only manual marks. Also: 16-bit/float crops are percentile-stretched per image; the image inventory is cached per task in private plugin storage and re-read only for changed files; the map zooms fractionally (about a quarter level per wheel notch) with reused tiles; the viewer is moved to the document body above WebODM's navigation; the map-view grid reuses thumbnails and hides unposed images when the task has poses.
- **Reason:** Testing PR #56 on the multispectral task 2291091e: crops of 16-bit bands were 100% white (images appeared, then vanished under the crop); one wheel event was a full zoom level; the navigation drew over the viewer; first load re-read every image header on Corral (6.7 s cold for 173 images, repeated on every candidates request). The user asked that marks be proposed on the other images, removable, and movable.
- **Alternatives rejected:** Accepting proposals without a user action (spec rule that suggestions are never silently accepted); feeding accepted proposals back into triangulation (self-reinforcing, and it would hide mark disagreement).
- **User feedback:** "after you select a location it should propose marks on the other images and allow the user to remove them"; "they should be movable not just select or delete."
- **Impact on implementation:** Draft observations gain an optional `source` field (validated; defaults to `manual`). No route or permission changes.

### 2026-12-03 - Review queue: distinct views first, no repeats, saved removals

- **Decision:** Candidates are grouped by viewing direction (views within 10 degrees, seen from the estimated point, follow the most central one) and returned representatives first. Cards show one image per distinct view with a similar count; a progress line counts decided distinct views. The viewer's accept/remove/N jump to the next undecided image and stop when the list is done; arrow keys no longer wrap. Removed proposals are stored on the draft point as `rejected` (validated against the task's images, never exported). Card crops are cached on a 32 px grid, fetched four at a time, and retried after HTTP 429.
- **Reason:** On task fe1a55e1 (896 images, one per second, 517 posed, 30 degree oblique) a point is visible in about 300 images and the top 100 by centrality held only 40 to 50 distinct viewpoints; the user reported going through 100 images that "seem the same". The user also hit 429s: every accept/remove re-rendered all cards and refetched their crops, exhausting the 600/min crop limit.
- **Alternatives rejected:** Raising the crop rate limit (treats the symptom); dropping similar views from the response (Accept all should still cover them).
- **Impact on implementation:** Draft points gain an optional `rejected` list; candidate rows gain `similar_to` / `similar`. No new routes or permissions.

## User feedback / decisions

- 2026-12-03: User requested easier task-aware GCP registration and chose both modes, survey-sheet import, and approximate map coordinates when no survey positions exist.
- 2026-12-03: User approved the reviewed design spec and implementation plan ("approve"). Implementation is in progress.
- 2026-12-03: User asked to validate the projection against real LS6 output; validation passed and projected suggestions were enabled by default (see Decisions).
- 2026-12-03: After deploying PR #55, the user asked for image zoom, a map-area image filter, and predicted marks in all overlapping images (see Decisions).
- 2026-12-03: After deploying PR #56 the user reported fast map zoom, vanishing images, navigation over the viewer, and slow load, and asked for removable, movable proposed marks (see Decisions).
- 2026-12-03: "Currently i'm going through 100 images and they seem the same"; also reported 429 errors on crops. Approved the review-queue change (see Decisions).
