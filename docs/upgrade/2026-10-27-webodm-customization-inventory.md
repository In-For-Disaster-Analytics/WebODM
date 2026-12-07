# WebODM fork customization inventory

Prepared: 2026-10-27. Purpose: a traceable preservation checklist for upgrading the existing custom fork to the current WebODM/ODX ecosystem.

## Scope and evidence

- Repository: `WebODM/`, origin `In-For-Disaster-Analytics/WebODM`.
- Recorded branch: `upgrade/webodm-upstream-3.1.2`; committed baseline `8fe74e8b5bd7353982c3b142d5f208ef424a1501`.
- Comparison reference: locally cached `upstream/master` = `a4501835a0544c1bcb3acca61e376e9e3a6a4b0b` (the old OpenDroneMap-era upstream). **No fetch was performed**; this inventory does not claim to compare against the latest WebODM release.
- Earlier fork/upstream merge base: `75179368c16d605e6653087176c5ae273384e1c5`. The selected range `upstream/master..HEAD` contains **225 commits: 213 non-merge commits and 12 merges**. This includes the initial September 2025 integration through October 2026 reconciliation, across reachable branches rather than just first-parent history.
- **47 inventory entries** group related changes; commit count is not feature count. Baseline WebODM functionality is excluded unless the fork changed its behavior. The appendix includes every commit in the selected range and every path with a net difference from the cached upstream.
- Evidence comes from commit subjects/bodies, selected patch inspection, current source inspection, existing design specs and read-only `.wolf` context. “Present” means code exists at the recorded baseline, **not** freshly runtime-tested or confirmed deployed. Rationale is explicit where attributed to commits/decisions; otherwise it is inferred from implementation and named behavior. Minor iteration commits are grouped, not individually promoted to features.
- The committed baseline governs this inventory. Existing uncommitted `nodeodm/jwt_node_wrapper.py`, its new `url_security.py` and security tests, and the edited prior reconciliation spec are **excluded from committed feature claims**. `.ckg/` is untracked project tooling. Existing edits were not modified.
- The configured DSO architecture documentation root `/Volumes/Macintosh HD - Data/Github/DSO-Architecture/docs/` was unavailable here. No deployment URLs/ports were selected for new work, and no architecture documentation was changed.
- This is documentation and an upgrade checklist, not approval of upgrade implementation, schema migrations, deployment, or external writes. No credentials, certificate bodies, cookie contents or environment values were copied into the inventory.

## How to use during the upgrade

For each entry, record the new implementation location, relevant test evidence and one disposition: **preserve**, **replace with upstream equivalent**, **retire with approval**, or **defer**. All decisions are initially **unreviewed**. Use the stable IDs in upgrade specs, PRs and test plans. Partial/stub/removed entries are explicitly labeled to prevent them becoming false claims of working functionality.

Upgrade acceptance checklist, for every retained entry:

- [ ] Choose and record a disposition against the new upstream.
- [ ] Identify the implementation/API/schema equivalent.
- [ ] Run the entry-specific checks against representative data.
- [ ] Record evidence and resolve any regression before rollout.

Commit evidence links point to your fork; locally reachable commits might not be published. Use `git show <hash>` if a link is unavailable. Source paths below are relative to the WebODM repository and link to the current checkout, which may later change; the recorded commit identifies the historical baseline.

## Customization catalog

Navigation (stable IDs):

- [AUTH-01 — Tapis OAuth2 login and WebODM user provisioning](#auth-01)
- [AUTH-02 — Token normalization, expiration, warning, and reauthentication](#auth-02)
- [AUTH-03 — JWT-aware processing-node API adapter](#auth-03)
- [NODE-01 — Cluster node registration, HTTPS, metadata, and visibility](#node-01)
- [NODE-02 — Authenticated cluster admin shortcut](#node-02)
- [DATA-01 — Tapis flight discovery and project creation](#data-01)
- [DATA-02 — Discovery preferences and background task support](#data-02)
- [DATA-03 — Server-side file/directory import browser](#data-03)
- [DATA-04 — Shared-filesystem submission to processing nodes](#data-04)
- [DATA-05 — Browser folder upload and chained folder selection](#data-05)
- [DATA-06 — Large-image limits and temporary-directory resilience](#data-06)
- [HPC-01 — TAS allocation lookup and processing controls](#hpc-01)
- [HPC-02 — Allocation-based access control and caching](#hpc-02)
- [HPC-03 — Cluster-aware categorical processing options](#hpc-03)
- [HPC-04 — Customized default and LS6 Small processing presets](#hpc-04)
- [TASK-01 — Offline/missing-task restart fallback](#task-01)
- [TASK-02 — Duplicate submission guard](#task-02)
- [TASK-03 — Celery initialization and task discovery restructuring](#task-03)
- [MAP-01 — Interactive distance measurement](#map-01)
- [MAP-02 — Temporary WMS and XYZ tile overlays](#map-02)
- [MAP-03 — Raster tile/metadata caching and CPU-load reductions](#map-03)
- [VIEW-01 — EPT-first point-cloud loading with legacy fallback](#view-01)
- [VIEW-02 — HTTP byte-range asset responses](#view-02)
- [VIEW-03 — Potree v2 experiment and subsequent removal](#view-03)
- [PLUGIN-01 — Upstream sensor connections and 2D overlays](#plugin-01)
- [PLUGIN-02 — Upstream sensor overlay in the 3D viewer](#plugin-02)
- [CKAN-01 — Agent-assisted dataset metadata and publishing conversation](#ckan-01)
- [CKAN-02 — Published resource links, visibility, and republish tracking](#ckan-02)
- [EMBED-01 — Admin-only embeddings panel and site/visit storage](#embed-01)
- [EMBED-02 — Real tile candidates and map-based sample selection](#embed-02)
- [EMBED-03 — Inline label painting, class creation, and eraser](#embed-03)
- [EMBED-04 — Label Studio authentication and annotation webhooks](#embed-04)
- [EMBED-05 — LS6 embedding generation jobs](#embed-05)
- [EMBED-06 — Embedding job polling and Continue workflow](#embed-06)
- [EMBED-07 — Embeddings workspace, diagnostics, STAC, GeoJSON import and training](#embed-07)
- [OPS-01 — Tapis/Corral deployment bootstrap and configuration](#ops-01)
- [OPS-02 — Corral service-account ownership and group inheritance](#ops-02)
- [OPS-03 — Corral-safe backups, opt-in scheduling, and operator control](#ops-03)
- [OPS-04 — Nginx logging, compression, worker and status tuning](#ops-04)
- [BUILD-01 — Custom source builds and update behavior](#build-01)
- [BUILD-02 — Database/runtime dependency compatibility](#build-02)
- [DEV-01 — Isolated local connected stack and restart smoke harness](#dev-01)
- [DEV-02 — Project intelligence and fork CI workflow removals](#dev-02)
- [UPGRADE-01 — Prior 3.1.2-era upstream reconciliation and migration preservation](#upgrade-01)
- [OPS-05 — Restore missing application logo after media loss](#ops-05)
- [UI-01 — Theme color normalization and invalid-value handling](#ui-01)
- [UI-02 — Processing UUID visibility and console diagnostics](#ui-02)
- [UX-01 — Share popup: explicit public link, no embed code](#ux-01)
- [UX-02 — Edit rights for writes on nested task routes](#ux-02)
- [UX-04 — Edit task form (umbrella)](#ux-04)
- [UX-05 — Base template: fork stylesheet and zoom](#ux-05)
- [UX-06 — Layers control (umbrella)](#ux-06)
- [UX-07 — Map component (umbrella)](#ux-07)
- [UX-08 — New task panel: escaped GCP file errors](#ux-08)
- [UX-09 — CORS allow-list and SameSite session cookie](#ux-09)
- [UX-10 — Plugin API: wait for every listener's reply](#ux-10)
- [UX-17 — Task list item: failed splat run chip](#ux-17)
- [UX-18 — Edit task form: no-usable-nodes message](#ux-18)
- [UX-20 — Map view: map type buttons and missing-type fallback](#ux-20)
- [UX-21 — 3D view: missing textured model and load failures](#ux-21)
- [UX-22 — HPC access status page](#ux-22)
- [UX-24 — Navigation: staff-only Processing Nodes, hidden Embeddings, Help and HPC access](#ux-24)
- [UX-25 — Error pages that say what to do](#ux-25)
- [UX-26 — Project list item: "Hide" for a shared project](#ux-26)
- [UX-27 — About page: TACC/DSO identity, help and source links](#ux-27)
- [UX-28 — Guided GCP workspace: 404 without access](#ux-28)
- [UX-29 — Task status display: progress, freshness, phones](#ux-29)
- [UX-30 — Task row: Task ID once, advice below the details](#ux-30)
- [UX-37 — Task versions: head, badge and settings diff](#ux-37)
- [UX-38 — Task creation: keep the wizard on failure; staged imports use the wizard](#ux-38)
- [UX-39 — Task wizard: collapsed header, allocation wording and reasons, Review](#ux-39)
- [UX-41 — Buttons for javascript:void links (all pages)](#ux-41)
- [UX-42 — Map: one "Add data" menu and a top-left analysis toolbar](#ux-42)
- [UX-43 — 3D view: sidebar buttons, names and keyboard](#ux-43)
- [UX-44 — Downloads panel on the map and in the 3D view](#ux-44)
- [UX-45 — Map: scale bar, legend and snapshot contents](#ux-45)
- [UX-46 — Share links: the map view and the CKAN record](#ux-46)
- [UX-47 — Publishing and plugin dialogs: CKAN, Upstream, Embeddings](#ux-47)
- [UX-48 — One support address constant](#ux-48)
- [UX-49 — Theme-derived `--wo-*` token block in the base template](#ux-49)
- [UX-50 — Theme admin: contrast warning on save](#ux-50)
- [UX-51 — A node that stopped reporting on a task](#ux-51)
- [UX-52 — A task info answer with no image count](#ux-52)
- [UX-53 — The sign-in page](#ux-53)
- [UX-54 — Sign-in examples open their viewer in a dialog](#ux-54)

<a id="auth-01"></a>

### AUTH-01 — Tapis OAuth2 login and WebODM user provisioning

- **State:** Present; signature-validation limitation.
- **What it does:** Replaces the ordinary interactive login experience with Tapis authorization, callback handling, and creation/update of the corresponding WebODM user.
- **Why:** Use TACC identities for access to WebODM and downstream Tapis resources (initial commit explicitly describes Tapis-only authentication).
- **How:** TapisOAuth2Backend, OAuth client/token/state models, authorization and callback views, login templates, admin registration, context processors, and environment-driven client bootstrap. The backend currently decodes JWT claims locally; its name/docstring must not be read as proof of cryptographic signature verification.
- **Commit evidence:** [`7ae29a4a`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/7ae29a4ad0a6b8285a90f1655ac74051040f8d44), [`7d9fb7c0`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/7d9fb7c0d0ddf914d9d3e4d1e4f3389372534112), [`52e53e6a`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/52e53e6a35309ba80899e438dbe63c77ac9b91d6), [`073037da`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/073037da48f11d3f7ffe26d1cd891e47a716cb14), [`4dbc16cc`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/4dbc16cc095aafb612822f69a8ad2f250ba9b248).
- **Source:** [app/auth/tapis_oauth2.py](../../app/auth/tapis_oauth2.py), [app/api/tapis_oauth2.py](../../app/api/tapis_oauth2.py), [app/models/oauth2.py](../../app/models/oauth2.py), [app/views/tapis_auth.py](../../app/views/tapis_auth.py), [app/admin.py](../../app/admin.py), [app/templates/app/registration/login.html](../../app/templates/app/registration/login.html).
- **Upgrade checks:** Preserve identity mapping, state/callback behavior, user permissions, client configuration, and login/logout redirects. Explicitly review JWT verification before choosing what to port.
- **Upgrade disposition:** Unreviewed.

<a id="auth-02"></a>

### AUTH-02 — Token normalization, expiration, warning, and reauthentication

- **State:** Present; replaces refresh behavior.
- **What it does:** Warns users before Tapis session expiry, logs them out at expiry, and rejects expired tokens in downstream operations.
- **Why:** Prevent requests from continuing with expired credentials and treat expiry as a fresh-login boundary (341bdf94).
- **How:** Token helpers normalize nested access-token payloads, compute effective expiration from stored metadata/JWT claims, and apply an expiry skew. TapisTokenManager checks every 30 seconds and warns within ten minutes. August changes removed the Tapis refresh API/call sites; the legacy refresh_token field remains. The warning text comes from `warningText()`: besides the expiry and logout, it says runs already on Lonestar6 keep running after sign-out and that signing in again is needed to restart or resume a run (Release 2, WS0.6).
- **Commit evidence:** [`95cb7148`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/95cb714899d2f2ee4f94fa36e665819b24875e23), [`9d56fdc1`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/9d56fdc1b56408e6681ef1a0cbaaafd31416b008), [`341bdf94`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/341bdf9436c149d918465fca4733698ec25ac4b8), [`b060790e`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/b060790ef31a5f5a5396090764552b594b425288).
- **Source:** [app/models/oauth2.py](../../app/models/oauth2.py), [app/static/app/js/classes/TapisTokenManager.js](../../app/static/app/js/classes/TapisTokenManager.js), [app/contexts/tapis.py](../../app/contexts/tapis.py), [app/api/tapis_oauth2.py](../../app/api/tapis_oauth2.py), [app/tests/test_tapis_oauth2_tokens.py](../../app/tests/test_tapis_oauth2_tokens.py)., [app/static/app/js/classes/tests/TapisTokenManager.test.js](../../app/static/app/js/classes/tests/TapisTokenManager.test.js)
- **Upgrade checks:** Check warning, logout once, malformed/expired tokens, near-expiry background requests, and absence of silent Tapis refresh. Label Studio PAT exchange is a separate mechanism.
- **Upgrade disposition:** Unreviewed.

<a id="auth-03"></a>

### AUTH-03 — JWT-aware processing-node API adapter

- **State:** Present.
- **What it does:** Carries the task owner’s Tapis credential through processing submission, status/output polling, restart, cancel/remove, and result download.
- **Why:** Stock processing-node calls did not satisfy the custom ClusterODM authentication contract.
- **How:** JWTNodeWrapper wraps pyodm and supplies the JWT as the token query parameter, with node-token fallback. ProcessingNode methods accept jwt_token and Task resolves the owner’s current stored token. The wrapper handles response compatibility and auth errors.
- **Commit evidence:** [`3da2d9cc`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/3da2d9ccdf9a343afef3a574528c15508e1c3fee), [`932d8390`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/932d83908d7623e5e6b55ad52902b0a481995f97), [`21b8acff`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/21b8acff0783e1ac5ce421417b4ab37ed4ca17b2), [`bd7ade13`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/bd7ade13e5df90b131159f82994d9e3f118a703f), [`c3574267`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/c3574267b0ffb64361bb272ed3d482acbe83fbdf), [`bb8ec216`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/bb8ec216c11451a434963d10f7b4431f56c1bd5b), [`60bec30e`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/60bec30e10f964f32d577e97497dd190a7758725), [`a452fe1b`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/a452fe1b8c46f59dd67af15a73492ca0c8c1595c).
- **Source:** [nodeodm/jwt_node_wrapper.py](../../nodeodm/jwt_node_wrapper.py), [nodeodm/models.py](../../nodeodm/models.py), [app/models/task.py](../../app/models/task.py), [app/api/tasks.py](../../app/api/tasks.py).
- **Upgrade checks:** Exercise the entire lifecycle against ClusterODX, including output and ZIP retrieval. Do not assume NodeODX/ClusterODX accepts identical credential transport or response envelopes.
- **Upgrade disposition:** Unreviewed.

<a id="node-01"></a>

### NODE-01 — Cluster node registration, HTTPS, metadata, and visibility

- **State:** Present.
- **What it does:** Connects WebODM to the primary cluster and makes it visible to ordinary members of the Default group.
- **Why:** Resolve cluster connection, HTTPS, missing metadata, image-limit, and object-permission problems.
- **How:** Connection/setup helpers register the node; ProcessingNode tolerates missing cluster engine fields and unlimited image counts, handles unavailable options, and selects the wrapper on port 443. Boot and node-save hooks grant object visibility for the configured primary cluster.
- **Commit evidence:** [`a24ecf0f`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/a24ecf0fe336a9b669a5383143cefc796227ead5), [`1ab34c2f`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/1ab34c2fd7b4d6bb98d1f37612560925048e1582), [`91a7037b`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/91a7037ba46b4152c370fab55f9037817894c68a), [`07320a10`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/07320a105c9651d87fb7699f1856b72cf2556fc4), [`f8360c26`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/f8360c26314e891995d68390f5acfcee7a65ed30), [`dc486272`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/dc486272510f33962d125ebd91b09f1c2ce9bfa7), [`f4ed596b`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/f4ed596bbbaebd7d4f3cb4e11995aebe789fddbf), [`f3fca5d1`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/f3fca5d136aaf135459db28f15b6e2f77bea80d8).
- **Source:** [connect_clusterodm.sh](../../connect_clusterodm.sh), [debug_clusterodm.py](../../debug_clusterodm.py), [fix_clusterodm.py](../../fix_clusterodm.py), [nodeodm/models.py](../../nodeodm/models.py), [app/boot.py](../../app/boot.py).
- **Upgrade checks:** Verify non-admin users can select ClusterODX; compare /info and /options response shapes, engine names, image limits, and HTTPS handling.
- **Upgrade disposition:** Unreviewed.

<a id="node-02"></a>

### NODE-02 — Authenticated cluster admin shortcut

- **State:** Present; superuser only.
- **What it does:** Adds a WebODM shortcut into the cluster administration UI.
- **Why:** Allow administrators to reach cluster management using their existing Tapis session.
- **How:** A protected WebODM view retrieves and checks the stored token and renders the cluster redirect template; navbar integration uses CLUSTERODM_URL.
- **Commit evidence:** [`08e22243`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/08e2224325f0cc9caf251c8293502f1748bfce18), [`6b4fef20`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/6b4fef20cef24c7432eb054057887232d1b20432).
- **Source:** [app/views/app.py](../../app/views/app.py), [app/templates/app/clusterodm_redirect.html](../../app/templates/app/clusterodm_redirect.html), [app/templates/app/logged_in_base.html](../../app/templates/app/logged_in_base.html), [app/tests/test_clusterodm_admin.py](../../app/tests/test_clusterodm_admin.py).
- **Upgrade checks:** Verify superuser-only access, token expiry, destination URL, and the ClusterODX admin authentication contract.
- **Upgrade disposition:** Unreviewed.

<a id="data-01"></a>

### DATA-01 — Tapis flight discovery and project creation

- **State:** Partial implementation.
- **What it does:** Discovers accessible ptdatax.project.* systems and flight image directories, then creates flight-tagged WebODM projects/tasks.
- **Why:** Reduce manual project setup for imagery already organized in Tapis storage.
- **How:** TapisStorageService searches Systems/Files APIs for <Flight>/code/images, constructs project metadata, and checks existing owner/tags to avoid duplicate projects. APIs and a management command expose discovery. The automatic _schedule_image_download method only logs a TODO; automatic end-to-end import is not established.
- **Commit evidence:** [`7ae29a4a`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/7ae29a4ad0a6b8285a90f1655ac74051040f8d44), [`004d0134`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/004d0134048a4dc406eb5b85c1e6eb54bdd58f8d).
- **Source:** [app/services/tapis_storage.py](../../app/services/tapis_storage.py), [app/api/tapis_storage.py](../../app/api/tapis_storage.py), [app/management/commands/discover_tapis_flights.py](../../app/management/commands/discover_tapis_flights.py).
- **Upgrade checks:** Validate real storage layout, API request/response compatibility, duplicate handling, task creation, and which image-download path is actually invoked. Do not mark discovery-to-processing as complete from project creation alone.
- **Upgrade disposition:** Unreviewed.

<a id="data-02"></a>

### DATA-02 — Discovery preferences and background task support

- **State:** Present configuration/task code; wiring needs validation.
- **What it does:** Stores per-user discovery preferences and exposes controls plus discovery/download/sync/cleanup Celery tasks.
- **Why:** Make discovery opt-in and limit repeated scans and project creation.
- **How:** TapisUserPreferences stores login discovery, limits, cooldown, notification preferences, and preferred systems. Callback code can enqueue discovery with synchronous fallback; preference/control APIs and Celery tasks supply the supporting operations. Persisted notification options do not prove notification delivery exists.
- **Commit evidence:** [`7ae29a4a`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/7ae29a4ad0a6b8285a90f1655ac74051040f8d44), [`004d0134`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/004d0134048a4dc406eb5b85c1e6eb54bdd58f8d).
- **Source:** [app/models/tapis_preferences.py](../../app/models/tapis_preferences.py), [app/api/tapis_preferences.py](../../app/api/tapis_preferences.py), [app/tasks/tapis_storage.py](../../app/tasks/tapis_storage.py), [app/api/tapis_oauth2.py](../../app/api/tapis_oauth2.py).
- **Upgrade checks:** Verify cooldown/limits/system filters at actual execution points, Celery registration and scheduling, manual synchronization, and whether each exposed preference has a working consumer.
- **Upgrade disposition:** Unreviewed.

<a id="data-03"></a>

### DATA-03 — Server-side file/directory import browser

- **State:** Present.
- **What it does:** Lets users browse server imports and import existing task assets or create a new unprocessed task from a directory of source images.
- **Why:** Use imagery already on server/Corral storage without sending it through the browser again.
- **How:** TaskAssetsImport normalizes relative paths under the configured imports root and uses path traversal checks. Source-image imports recurse, resolve duplicate basenames, hard-link or copy files, copy recognized GCP files, and create a partial task for later configuration. Asset directories can be zipped for the existing import flow.
- **Commit evidence:** [`4fe0d77c`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/4fe0d77c7084c98c642823d9e707ee5e3958632d), [`c3d0ba83`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/c3d0ba833d8febda00c024eafe5be70a706d9c30), [`44e74602`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/44e74602a2aea267e6b1d711c54a87b9f818927e), [`b060790e`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/b060790ef31a5f5a5396090764552b594b425288).
- **Source:** [app/api/tasks.py](../../app/api/tasks.py), [app/static/app/js/components/ImportTaskPanel.jsx](../../app/static/app/js/components/ImportTaskPanel.jsx), [app/models/task.py](../../app/models/task.py), [app/tests/test_api_task_import.py](../../app/tests/test_api_task_import.py).
- **Upgrade checks:** Check permissions, root confinement, image versus result import, duplicate names, nested folders, GCP handling, and later commit/processing of the partial task.
- **Upgrade disposition:** Unreviewed.

<a id="data-04"></a>

### DATA-04 — Shared-filesystem submission to processing nodes

- **State:** Present; requires shared storage.
- **What it does:** Submits the task directory as import_path instead of uploading individual image bodies to the cluster.
- **Why:** Avoid redundant transfer of large image collections already accessible from the processing environment.
- **How:** When WO_SHARED_VOLUME_ROOT is configured, Task passes its directory, ProcessingNode maps MEDIA_ROOT-relative paths into the shared root, and JWTNodeWrapper calls the path-based creation API. This is distinct from both the server import picker and browser folder upload.
- **Commit evidence:** [`b6449eb4`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/b6449eb4baf406859f7c7307a1a6bb67ba3075a5), [`24fa4bd3`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/24fa4bd3c54b6bea7614c62d04df4b387db98aec), [`50ee93df`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/50ee93dff0861a32762c52ef13f0e0f6df5d3b9a).
- **Source:** [app/models/task.py](../../app/models/task.py), [nodeodm/models.py](../../nodeodm/models.py), [nodeodm/jwt_node_wrapper.py](../../nodeodm/jwt_node_wrapper.py), [webodm/settings.py](../../webodm/settings.py).
- **Upgrade checks:** Verify container-to-Corral path mapping and ClusterODX import_path support, missing directories, root confinement, and multipart submission with shared mode disabled. Code fallback paths are not proof every fallback succeeds.
- **Upgrade disposition:** Unreviewed.

<a id="data-05"></a>

### DATA-05 — Browser folder upload and chained folder selection

- **State:** Present.
- **What it does:** Adds directory selection alongside file selection; successive picker invocations allow several directories to be added.
- **Why:** Make large flight uploads easier while retaining the ordinary upload pipeline.
- **How:** A webkitdirectory input filters accepted files and feeds Dropzone’s existing addFile/addedfiles events. The picker reopens after a successful selection; Cancel ends the chain.
- **Commit evidence:** [`41509ceb`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/41509cebe442ff8e4bddb0773ee0af9cf0f8dd3e), [`fdad2f69`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/fdad2f698523003ced05222e70f24b9dc7be81dd).
- **Source:** [app/static/app/js/components/ProjectListItem.jsx](../../app/static/app/js/components/ProjectListItem.jsx), [app/static/app/js/components/tests/ProjectListItem.directoryUpload.test.jsx](../../app/static/app/js/components/tests/ProjectListItem.directoryUpload.test.jsx).
- **Upgrade checks:** Check supported browsers, Cancel, unsupported files, duplicate names, GCP files, progress, and chunked uploads.
- **Upgrade disposition:** Unreviewed.

<a id="data-06"></a>

### DATA-06 — Large-image limits and temporary-directory resilience

- **State:** Present.
- **What it does:** Raises Django upload memory thresholds and creates task/upload temporary directories before file operations.
- **Why:** Support drone imagery and avoid failures after fresh media mounts or missing temporary directories.
- **How:** Settings raise FILE_UPLOAD_MAX_MEMORY_SIZE and DATA_UPLOAD_MAX_MEMORY_SIZE to 100 MB; task file operations ensure relevant directories exist. These are request/memory thresholds, not a documented unlimited-upload guarantee.
- **Commit evidence:** [`7ae29a4a`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/7ae29a4ad0a6b8285a90f1655ac74051040f8d44), [`a7009c67`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/a7009c67e78576691152822509cc19b8cec85019).
- **Source:** [webodm/settings.py](../../webodm/settings.py), [app/models/task.py](../../app/models/task.py), [app/api/tasks.py](../../app/api/tasks.py).
- **Upgrade checks:** Verify large and chunked image/GCP uploads after a clean mount, permissions, and new upstream upload-limit behavior.
- **Upgrade disposition:** Unreviewed.

<a id="hpc-01"></a>

### HPC-01 — TAS allocation lookup and processing controls

- **State:** Present.
- **What it does:** Lists active allocations for the current user and provides allocation, runtime, node-count, and queue inputs in task configuration.
- **Why:** Submit TACC workloads with valid accounting information and appropriate resources.
- **How:** A TAS service-account client filters active projects/resources, deduplicates charge codes, chooses a default, and exposes a user API. EditTaskForm loads allocations and inserts the scheduling options; Compose propagates TAS configuration to application services.
- **Commit evidence:** [`7ff6e4c8`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/7ff6e4c8cb8fbbe90a403eddcfe9746786888d0a), [`40c6f4de`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/40c6f4def0be886ab35da15f538a8e6f708de22b), [`f6929fc0`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/f6929fc03a0b89e032edba9142b7b22756fc6634).
- **Source:** [app/services/tas_allocations.py](../../app/services/tas_allocations.py), [app/api/tas_allocations.py](../../app/api/tas_allocations.py), [app/static/app/js/components/EditTaskForm.jsx](../../app/static/app/js/components/EditTaskForm.jsx), [docker-compose.yml](../../docker-compose.yml), [app/tests/test_tas_allocations.py](../../app/tests/test_tas_allocations.py).
- **Upgrade checks:** Verify user-to-TAS mapping, active allocations, API failures, selected charge code, and option names accepted by the new cluster/LS6 path.
- **Upgrade disposition:** Unreviewed.

<a id="hpc-02"></a>

### HPC-02 — Allocation-based access control and caching

- **State:** Present; configuration dependent.
- **What it does:** Restricts selected project/task write operations to users with an approved active allocation.
- **Why:** Prevent unauthorized uploads and job submissions without repeatedly querying TAS for each chunk.
- **How:** HasRequiredAllocation applies to project creation and task create/upload/commit. An empty required-allocation list disables the gate; superusers bypass it. Enabled checks fail closed on configuration/service errors. Charge-code results are cached, with a configurable lifetime defaulting to the WebODM JWT lifetime.
- **Commit evidence:** [`9a1948b4`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/9a1948b49a2da6dec0a462a8f5c14ff95357251c), [`1ba6a303`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/1ba6a3033e264227045dc1e0dda599609dd6e553).
- **Source:** [app/api/permissions.py](../../app/api/permissions.py), [app/api/projects.py](../../app/api/projects.py), [app/api/tasks.py](../../app/api/tasks.py), [app/services/tas_allocations.py](../../app/services/tas_allocations.py), [webodm/settings.py](../../webodm/settings.py).
- **Upgrade checks:** Check allowed/denied users, expired/revoked allocations, outage behavior, superuser bypass, and actual action coverage; current guard placement is not proof every write endpoint is covered.
- **Upgrade disposition:** Unreviewed.

<a id="hpc-03"></a>

### HPC-03 — Cluster-aware categorical processing options

- **State:** Present.
- **What it does:** Renders categorical processing options and cluster destinations as selectable values instead of unsuitable free-text controls.
- **Why:** Handle cluster option metadata and stringified enum domains consistently.
- **How:** PresetUtils normalizes known categorical domains, parses serialized lists, preserves current values, and injects discovered cluster URLs; preset/task forms pass cluster-node information.
- **Commit evidence:** [`757e2e18`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/757e2e18a53943dd71d81d62b02de493e4e8e47b).
- **Source:** [app/static/app/js/classes/PresetUtils.js](../../app/static/app/js/classes/PresetUtils.js), [app/static/app/js/components/EditTaskForm.jsx](../../app/static/app/js/components/EditTaskForm.jsx), [app/static/app/js/components/EditPresetDialog.jsx](../../app/static/app/js/components/EditPresetDialog.jsx), [app/static/app/js/components/ProcessingNodeOption.jsx](../../app/static/app/js/components/ProcessingNodeOption.jsx).
- **Upgrade checks:** Compare new ODX option domains and stage names; preserve unknown existing values and verify cluster URL selection.
- **Upgrade disposition:** Unreviewed.

<a id="hpc-04"></a>

### HPC-04 — Customized default and LS6 Small processing presets

- **State:** Present; legacy cluster values.
- **What it does:** Provides tuned default processing and an LS6 Small preset with scheduling/allocation settings.
- **Why:** Offer repeatable processing profiles for the deployed HPC environment.
- **How:** Boot creates/updates system presets with DSM/DTM/classification, quality/resolution, split/merge, concurrency, cluster URL, allocation, runtime, node-count, and queue settings. Default uses three nodes/normal; LS6 Small uses one node/vm-small.
- **Commit evidence:** [`c9425af8`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/c9425af8fc1b79aa87242e3f39d8f2fcb340429d).
- **Source:** [app/boot.py](../../app/boot.py).
- **Upgrade checks:** Review every option against ODX, especially sm-cluster, split/merge, queue, concurrency, hard-coded destination/allocation, and bootstrap overwrite behavior.
- **Upgrade disposition:** Unreviewed.

<a id="task-01"></a>

### TASK-01 — Offline/missing-task restart fallback

- **State:** Present.
- **What it does:** Attempts restart with the existing task UUID and falls back to creating a replacement when restart fails, while treating expired authentication separately.
- **Why:** Recover tasks whose processing node or retained remote task is unavailable.
- **How:** Task.process restart handling passes the owner JWT, separates authentication expiry from other failures, and sets the reprocessing path when necessary. The main Restart button now passes rerunFrom=null, requesting restart from the beginning; explicit stage choices remain in its submenu (2805c9cd).
- **Commit evidence:** [`4b8da204`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/4b8da2043876e24674e9b8e6379bf78af274f686), [`2805c9cd`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/2805c9cda52fc288dd0241f825fed4af5ae63e5e).
- **Source:** [app/models/task.py](../../app/models/task.py), [local-dev/restart-nodeodm-smoke.py](../../local-dev/restart-nodeodm-smoke.py).
- **Upgrade checks:** Exercise restart on surviving, purged, offline, and expired-token tasks; distinguish resubmission from true checkpoint restoration in the external LS6 worker.
- **Upgrade disposition:** Unreviewed.

<a id="task-02"></a>

### TASK-02 — Duplicate submission guard

- **State:** Present; best-effort bounded lock.
- **What it does:** Reduces simultaneous duplicate processing submissions by different Celery workers.
- **Why:** Slow cluster requests could outlive the existing task lock and permit a second submission (commit rationale).
- **How:** A second Redis SET NX lock named task_submit_<id> surrounds task.process with a 120-second TTL and finally cleanup. Redis errors allow best-effort processing without the extra guard.
- **Commit evidence:** [`fa3927cb`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/fa3927cb174c7354d0f2bffea63e21b458c8fd05).
- **Source:** [worker/tasks.py](../../worker/tasks.py).
- **Upgrade checks:** Check concurrent workers, submissions exceeding TTL, cleanup, and Redis outage behavior; this is not an exactly-once guarantee.
- **Upgrade disposition:** Unreviewed.

<a id="task-03"></a>

### TASK-03 — Celery initialization and task discovery restructuring

- **State:** Present.
- **What it does:** Moves the Celery application setup into the worker package and exposes a compatibility module.
- **Why:** Resolve initialization/import problems in background processing and support Tapis tasks.
- **How:** worker/__init__.py configures the app, result handling, schedules, autodiscovery, and explicit Tapis-task import fallback; worker/celery.py re-exports the app and mock result helper.
- **Commit evidence:** [`0bec2a11`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/0bec2a111cf18d7745dee5c59b86a0e91a99d0de), [`2c6a09d1`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/2c6a09d11515307dc20308bf122beac43c21fdbc), [`3ba7261b`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/3ba7261b835be4a3b30d4e2afeef739c2516fa7a), [`2ba7cb6d`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/2ba7cb6d8c6e104896b223cf6ccba1bd7bf158bd).
- **Source:** [worker/__init__.py](../../worker/__init__.py), [worker/celery.py](../../worker/celery.py), [app/tasks/tapis_storage.py](../../app/tasks/tapis_storage.py).
- **Upgrade checks:** Verify which Celery entry point actually loads schedules and all tasks, and prevent duplicate app/scheduler setup when reconciling upstream.
- **Upgrade disposition:** Unreviewed.

<a id="map-01"></a>

### MAP-01 — Interactive distance measurement

- **State:** Removed (Release 2, WS1.4).
- **What it does:** Added a ruler workflow with multiple points, live distance, finish/cancel/clear controls, and a retained summary.
- **Why:** Measure distances directly on orthophoto/maps (intent inferred from implementation).
- **Removed 2026-12-04 (WS1.4):** the code is deleted from Map.jsx and Map.scss (see UX-07); the
  measure core plugin's tool is the one that remains.
- **How:** Map.jsx manages a Leaflet measurement layer, click/double-click/Escape state, segment distances, and metric plus selected-unit display; Map.scss styles controls and labels.
- **Commit evidence:** [`06dbfadd`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/06dbfadd8bc1e36311d9be1293d0770e1c7a433a).
- **Source:** [app/static/app/js/components/Map.jsx](../../app/static/app/js/components/Map.jsx), [app/static/app/js/css/Map.scss](../../app/static/app/js/css/Map.scss).
- **Upgrade checks:** Check multi-segment measurements, units, zoom/pan interactions, double-click finish, Escape, clear, and read-only/public maps.
- **Upgrade disposition:** Unreviewed.

<a id="map-02"></a>

### MAP-02 — Temporary WMS and XYZ tile overlays

- **State:** Present; temporary layers.
- **What it does:** Lets users add external WMS or tile layers to a map and adjust their visibility/ordering controls.
- **Why:** Compare imagery with other map services without creating a permanent project integration.
- **How:** TemporaryMapLayerDialog validates layer settings; Map constructs Leaflet layers and LayersControlLayer supplies controls. A follow-up changes layer placement.
- **Commit evidence:** [`864caf55`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/864caf5540a4c271172ab2b14b5fcfe6953537e5), [`92a5407f`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/92a5407f1dc7a43e7512e6e27a02cb1f6dc275b4).
- **Source:** [app/static/app/js/components/TemporaryMapLayerDialog.jsx](../../app/static/app/js/components/TemporaryMapLayerDialog.jsx), [app/static/app/js/components/Map.jsx](../../app/static/app/js/components/Map.jsx), [app/static/app/js/components/LayersControlLayer.jsx](../../app/static/app/js/components/LayersControlLayer.jsx).
- **Upgrade checks:** Check WMS parameters, XYZ URL templates, layer order, opacity/removal, external-service failures and CORS; do not assume persistence across reloads.
- **Upgrade disposition:** Unreviewed.

<a id="map-03"></a>

### MAP-03 — Raster tile/metadata caching and CPU-load reductions

- **State:** Present.
- **What it does:** Reuses expensive raster metadata/tile responses and reduces concurrent raster computation.
- **Why:** Address slow public-map requests from thread oversubscription, repeated rendering, and HiDPI tile amplification (commit bodies).
- **How:** Thread-pool caps are configured in Compose; imagery layers disable detectRetina. Tiler cache keys incorporate raster mtime, relevant query/output parameters and crop geometry, excluding random cache-busting input; TTL is seven days. Cache failures are treated as misses/skipped writes; follow-ups addressed unpicklable values.
- **Commit evidence:** [`be4214c3`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/be4214c3e3389056e75a3f54c1a4614e560c50a1), [`42663435`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/42663435ddf847065a537587fb2b2de4905e972d), [`dffcf1f6`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/dffcf1f6bd2334bf1456851410d2ac0e11087286), [`3ee22ed9`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/3ee22ed9a903a09a67780e39bb0e3f772eda7cc2), [`2ab89b75`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/2ab89b751e262443205161cfe5a8656a45255136).
- **Source:** [docker-compose.yml](../../docker-compose.yml), [app/static/app/js/components/Map.jsx](../../app/static/app/js/components/Map.jsx), [app/api/tiler.py](../../app/api/tiler.py).
- **Upgrade checks:** Verify cache invalidation after reprocessing/crop changes, variant separation, Redis failures, serialization, and concurrency under the upgraded raster stack.
- **Upgrade disposition:** Unreviewed.

<a id="view-01"></a>

### VIEW-01 — EPT-first point-cloud loading with legacy fallback

- **State:** Present.
- **What it does:** Loads entwine_pointcloud/ept.json when available and otherwise loads legacy potree_pointcloud/cloud.js.
- **Why:** Support streaming large point clouds while retaining access to older task outputs.
- **How:** ModelView.pointCloudSource probes EPT, loads it through Potree, and passes the loaded cloud onward; the legacy path loads later. Scene saving is guarded until a viewer exists. EPT support already existed in upstream; this entry describes the fork’s changed loading/control sequence.
- **Commit evidence:** [`0c279a46`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/0c279a46d1b16aad035825b9224a51c40e7c4e33).
- **Source:** [app/static/app/js/ModelView.jsx](../../app/static/app/js/ModelView.jsx).
- **Upgrade checks:** Test EPT, legacy cloud.js, missing/corrupt clouds, scene save/restore, and the new upstream viewer implementation. Preserve behavior without blindly transplanting loader internals.
- **Upgrade disposition:** Unreviewed.

<a id="view-02"></a>

### VIEW-02 — HTTP byte-range asset responses

- **State:** Present.
- **What it does:** Serves requested portions of assets using HTTP 206 and range/content-length headers.
- **Why:** Originally introduced for Potree v2 streaming; the HTTP helper remained after that viewer experiment was removed.
- **How:** download_file_response parses start/end and suffix byte ranges and yields bounded chunks from the file.
- **Commit evidence:** [`c43adc87`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/c43adc87c274e6a115151f8454ecaad12dfff003), [`73432709`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/73432709c0dc433286301945d950b5e6096a68d9).
- **Source:** [app/api/tasks.py](../../app/api/tasks.py).
- **Upgrade checks:** Check start/end/suffix and invalid/unsatisfiable ranges against upstream behavior, large assets, authorization, and resource cleanup; do not infer complete RFC compliance.
- **Upgrade disposition:** Unreviewed.

<a id="view-03"></a>

### VIEW-03 — Potree v2 experiment and subsequent removal

- **State:** Removed/superseded.
- **What it does:** History added metadata.json/Potree-v2 preference and then explicitly removed it.
- **Why:** Record an abandoned experiment so it is not mistakenly counted as a feature that must be restored.
- **How:** February viewer/template commits iterated on format loading; 73432709 removes v2 functionality. Current loader uses EPT and legacy cloud.js.
- **Commit evidence:** [`3e78d438`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/3e78d4382880003f43c027dbe6da0b991156a810), [`9539781d`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/9539781ddb0c04317363328fad0f457aa22d8708), [`f5f4a322`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/f5f4a32298b06a6a2d718c7991d15358e97d040e), [`e014d48e`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/e014d48e2001b8e5d9b1377d597a99cc853ddae9), [`c43adc87`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/c43adc87c274e6a115151f8454ecaad12dfff003), [`ebc7b4c5`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/ebc7b4c5d321c7b904bb4e79ba212426f37e47ea), [`73432709`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/73432709c0dc433286301945d950b5e6096a68d9).
- **Source:** [app/static/app/js/ModelView.jsx](../../app/static/app/js/ModelView.jsx), [app/templates/app/3d_model_js.html](../../app/templates/app/3d_model_js.html).
- **Upgrade checks:** Treat the latest upstream format/viewer choice as a new compatibility decision; retain old-output readability rather than reviving removed code by default.
- **Upgrade disposition:** Unreviewed.

<a id="plugin-01"></a>

### PLUGIN-01 — Upstream sensor connections and 2D overlays

- **State:** Present.
- **What it does:** Connects a WebODM project to an Upstream sensor service and displays campaign/station measurements alongside imagery.
- **Why:** Bring environmental sensor context into the imagery workflow.
- **How:** A coreplugin stores project connection settings in GlobalDataStore, probes a fixed list of known API stacks, proxies campaigns/stations/measurements using the user Tapis token, and renders map controls/overlays. Login guidance is supplied when no token is available. Discovery is not arbitrary enumeration of all Tapis Pods.
- **Commit evidence:** [`f0ba3a43`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/f0ba3a4349b4b1d67afe30350c7d4bcecfec3c50), [`b318e6ec`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/b318e6ecfee5766ed7c3d146d130b724f430b721).
- **Source:** [coreplugins/upstream/plugin.py](../../coreplugins/upstream/plugin.py), [coreplugins/upstream/api.py](../../coreplugins/upstream/api.py), [coreplugins/upstream/public/app.jsx](../../coreplugins/upstream/public/app.jsx).
- **Upgrade checks:** Verify project permissions, service selection/config persistence, login guidance, measurement rendering, and updated upstream plugin hooks.
- **Upgrade disposition:** Unreviewed.

<a id="plugin-02"></a>

### PLUGIN-02 — Upstream sensor overlay in the 3D viewer

- **State:** Present.
- **What it does:** Adds sensor context and time controls inside the point-cloud viewer.
- **Why:** Compare station measurements with the reconstructed site in three dimensions.
- **How:** A new Model plugin API hook fires when viewer controls can be added. The sensor plugin converts WGS84 positions into local model coordinates using georeferencing offsets and proj4, and supplies time/measurement display controls.
- **Commit evidence:** [`f0ba3a43`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/f0ba3a4349b4b1d67afe30350c7d4bcecfec3c50), [`0c279a46`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/0c279a46d1b16aad035825b9224a51c40e7c4e33).
- **Source:** [app/static/app/js/classes/plugins/Model.js](../../app/static/app/js/classes/plugins/Model.js), [app/static/app/js/classes/plugins/API.js](../../app/static/app/js/classes/plugins/API.js), [app/static/app/js/ModelView.jsx](../../app/static/app/js/ModelView.jsx), [coreplugins/upstream/public/model.jsx](../../coreplugins/upstream/public/model.jsx).
- **Upgrade checks:** Verify hook timing, coordinates, georeferencing asset paths, time selection and cleanup with the upgraded 3D viewer.
- **Upgrade disposition:** Unreviewed.

<a id="ckan-01"></a>

### CKAN-01 — Agent-assisted dataset metadata and publishing conversation

- **State:** Present; opt-in integration.
- **What it does:** Adds a task-level CKAN publishing panel that prepares metadata, starts a DSO agent conversation, accepts user edits, and requests confirmation.
- **Why:** Reduce manual catalog entry while retaining a user review step.
- **How:** The plugin derives title/notes/tags/temporal coverage/spatial metadata from task assets and user context, calls the DSO agent with the user Tapis credential, and stores conversation/publish state. Follow-ups repair timeouts, source URL instructions, phase messages and error reporting.
- **Commit evidence:** [`c0b20497`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/c0b204974bb25e90f8c2bebbc7bad859e7d3eef6), [`4c34f581`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/4c34f58146d45db07132d8ddb49ded19c9496fb5), [`f5bcdcae`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/f5bcdcae5ffd0267f5e0ef4e8ca014a3dca03f43), [`688858a5`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/688858a564795c043b892211cf2e5834573f8376), [`7db3b4ee`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/7db3b4ee8771dc460e28b37b9dea0b239393a761), [`7b68b3b2`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/7b68b3b237779f4f4d689347e7220d66dafc1e4a), [`ff9c7478`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/ff9c7478553d5178583f67147a4ef9be017e3a69), [`189facec`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/189facec4fbc905e7c329ff6cdc1f0662b0f5e4e), [`0b9a1325`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/0b9a13259b298762913070dd1ff8222ee2236715).
- **Source:** [coreplugins/ckan/plugin.py](../../coreplugins/ckan/plugin.py), [coreplugins/ckan/api_views.py](../../coreplugins/ckan/api_views.py), [coreplugins/ckan/publisher.py](../../coreplugins/ckan/publisher.py), [coreplugins/ckan/public/CKANPublishPanel.jsx](../../coreplugins/ckan/public/CKANPublishPanel.jsx), [coreplugins/ckan/README.md](../../coreplugins/ckan/README.md).
- **Upgrade checks:** Check metadata accuracy, report URL access, agent contract, confirmation, timeouts/error recovery and configured enablement. Validate external publishing only under separate approval.
- **Upgrade disposition:** Unreviewed.

<a id="ckan-02"></a>

### CKAN-02 — Published resource links, visibility, and republish tracking

- **State:** Present; publishing changes task visibility.
- **What it does:** Publishes selected downloadable assets plus map/3D links and records the resulting CKAN dataset URL.
- **Why:** Make catalog resources reachable and permit subsequent publishing to reuse the correct organization.
- **How:** Resource generation uses the externally reachable/request-derived WebODM base URL and public viewer routes; publishing makes the task public. Task.ckan_url is stored through migration 0047 and exposed read-only. Plugin state retains owner_org and asynchronous apply/error status.
- **Commit evidence:** [`ca9fd1e4`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/ca9fd1e4c8dda9428677cbe00f15c29c2ca83316), [`fc5b8a88`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/fc5b8a88ca3f1e2967926e366e9df3f0a1119d36), [`829d2bb5`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/829d2bb5d177836f3509940badb19d0e37203692), [`ff9c7478`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/ff9c7478553d5178583f67147a4ef9be017e3a69), [`0122b947`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/0122b947908b407ee281ac12103d766e0fdb6575).
- **Source:** [coreplugins/ckan/publisher.py](../../coreplugins/ckan/publisher.py), [coreplugins/ckan/api_views.py](../../coreplugins/ckan/api_views.py), [app/models/task.py](../../app/models/task.py), [app/api/tasks.py](../../app/api/tasks.py), [app/migrations/0047_task_ckan_url.py](../../app/migrations/0047_task_ckan_url.py), [app/tests/test_ckan_plugin.py](../../app/tests/test_ckan_plugin.py).
- **Upgrade checks:** Preserve explicit public-visibility behavior and review it with the user; check anonymous resource/viewer access, asset filtering, URL provenance, organization persistence and republish behavior.
- **Upgrade disposition:** Unreviewed.

<a id="embed-01"></a>

### EMBED-01 — Admin-only embeddings panel and site/visit storage

- **State:** Present; infrastructure dependent.
- **What it does:** Adds a task panel for generating embeddings and labeling tiles, with shared site/visit identifiers and label classes.
- **Why:** Organize imagery observations for repeat visits and supervised classification work.
- **How:** A coreplugin exposes task/site/class routes and a React panel, backed by a separate Postgres/PostGIS/pgvector database via psycopg2. API permission and task-button checks restrict current functionality to superusers; task imagery determines the highest-resolution zoom.
- **Commit evidence:** [`df9681a0`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/df9681a0a5d2039edbbaf855be8ebe120a042cde), [`40f18d48`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/40f18d4858f02ab2934216a7313fe812b8820b54), [`1337cc7f`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/1337cc7f25dc3b5b593cf483fa359dcf007b1170), [`3f178647`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/3f17864758daa72209a619d750e0f46fb73d1d75), [`e105fb48`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/e105fb483d5616557fc52f03a6ca123384077b67), [`ba561511`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/ba5615110e7b0c68e6589dd568a346781189bd60).
- **Source:** [coreplugins/embeddings/plugin.py](../../coreplugins/embeddings/plugin.py), [coreplugins/embeddings/api_views.py](../../coreplugins/embeddings/api_views.py), [coreplugins/embeddings/embeddings_client.py](../../coreplugins/embeddings/embeddings_client.py), [coreplugins/embeddings/public/EmbeddingsPanel.jsx](../../coreplugins/embeddings/public/EmbeddingsPanel.jsx).
- **Upgrade checks:** Verify infrastructure enablement, admin restrictions, task/project permissions, existing site/visit reuse, zoom calculation, new-site naming, and separate database compatibility.
- **Upgrade disposition:** Unreviewed.

<a id="embed-02"></a>

### EMBED-02 — Real tile candidates and map-based sample selection

- **State:** Present.
- **What it does:** Lists imagery-backed tile candidates and lets users select sample tiles geographically.
- **Why:** Replace coordinate text entry/placeholders with usable imagery selection.
- **How:** TaskTilesView derives tile grids from raster bounds/zoom; Python/JavaScript tile math helpers and the panel map present selectable tiles linked to site/visit observations.
- **Commit evidence:** [`0e146bf9`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/0e146bf97eb08b78fb1efd5ec715f90f53aac120), [`2ad37286`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/2ad372862dbcde0d5d3b036cd0dc5748d35a3bdc).
- **Source:** [coreplugins/embeddings/api_views.py](../../coreplugins/embeddings/api_views.py), [coreplugins/embeddings/tile_math.py](../../coreplugins/embeddings/tile_math.py), [coreplugins/embeddings/public/tileMath.js](../../coreplugins/embeddings/public/tileMath.js), [coreplugins/embeddings/public/EmbeddingsPanel.jsx](../../coreplugins/embeddings/public/EmbeddingsPanel.jsx).
- **Upgrade checks:** Check grid/bounds/zoom alignment, candidate imagery, coordinate conversions, selection persistence and large-site performance.
- **Upgrade disposition:** Unreviewed.

<a id="embed-03"></a>

### EMBED-03 — Inline label painting, class creation, and eraser

- **State:** Present.
- **What it does:** Allows labeling inside the task modal using a class palette and drag painting, plus adding classes and clearing mistaken labels.
- **Why:** Make sample labeling usable without repeatedly switching tools.
- **How:** Two panel tabs drive label apply/clear endpoints; backend code creates/reuses Label Studio projects/tasks and writes site-scoped labels/observations to embeddingsdb. Follow-ups add the class UI, task-name defaults and eraser.
- **Commit evidence:** [`c2935995`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/c2935995ddf70f14038724602847f56d91add0eb), [`e105fb48`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/e105fb483d5616557fc52f03a6ca123384077b67), [`ba561511`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/ba5615110e7b0c68e6589dd568a346781189bd60), [`f1cd738a`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/f1cd738a74c0e066fc2d312cf2d46224bfdb7abe).
- **Source:** [coreplugins/embeddings/public/EmbeddingsPanel.jsx](../../coreplugins/embeddings/public/EmbeddingsPanel.jsx), [coreplugins/embeddings/api_views.py](../../coreplugins/embeddings/api_views.py), [coreplugins/embeddings/embeddings_client.py](../../coreplugins/embeddings/embeddings_client.py).
- **Upgrade checks:** Verify drag behavior, class scope, applying/clearing labels, site separation, errors and synchronization with existing Label Studio tasks.
- **Upgrade disposition:** Unreviewed.

<a id="embed-04"></a>

### EMBED-04 — Label Studio authentication and annotation webhooks

- **State:** Present.
- **What it does:** Creates Label Studio projects/tasks and imports submitted annotations back into embeddings labels.
- **Why:** Connect imagery selection with a real labeling service and correct the earlier credential mismatch.
- **How:** The server exchanges the Label Studio PAT for an access token, caches it and retries on 401. Webhook registration/receiver use a per-project HMAC-derived shared secret, throttling and task mappings; later code caps project titles to the service limit. These credentials are separate from Tapis login.
- **Commit evidence:** [`32763117`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/3276311720ae92598db29d226529abec6943e448), [`0e146bf9`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/0e146bf97eb08b78fb1efd5ec715f90f53aac120), [`3f002ec7`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/3f002ec77815aace70538ca685c61d3b5af9172d), [`bd1f8974`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/bd1f8974ce120b199e8163b1e96ab463f2910fdf).
- **Source:** [coreplugins/embeddings/label_studio_client.py](../../coreplugins/embeddings/label_studio_client.py), [coreplugins/embeddings/api_views.py](../../coreplugins/embeddings/api_views.py), [coreplugins/embeddings/embeddings_client.py](../../coreplugins/embeddings/embeddings_client.py), [coreplugins/embeddings/tests.py](../../coreplugins/embeddings/tests.py).
- **Upgrade checks:** Check PAT exchange/expiry, title limits, server-side secret handling, webhook rejection/acceptance, project/task mappings, and annotation ingestion.
- **Upgrade disposition:** Unreviewed.

<a id="embed-05"></a>

### EMBED-05 — LS6 embedding generation jobs

- **State:** Present; supersedes Actor invocation.
- **What it does:** Queues embedding generation as a Tapis Job on LS6 using the logged-in user’s stored token.
- **Why:** The Actor worker pool could not provision the large generation image; moving to LS6 follows the working HPC execution pattern (recorded design decisions).
- **How:** apply_embed_generate builds a Tapis Job referencing the configured app/version and site/visit/encoder/task/tile context. Follow-ups base64-encode MSG, shorten job names to Tapis limits, and correct runtime/payload details. The companion execution code lives outside WebODM.
- **Commit evidence:** [`df6f09ff`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/df6f09ffc929115b0e97c5122d670d8ba93ba749), [`d1ae3985`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/d1ae3985640c8250503ce0a16e97784dc4374529), [`15a33275`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/15a33275bc176aaaf5a41b7907995d8fe0f752e8), [`652ebb81`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/652ebb81e0d2201d5c20586e500728665d3c24fe), [`e1b4f2f0`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/e1b4f2f08de2a01fd0ca977c7221231cae7b4a7a).
- **Source:** [coreplugins/embeddings/embeddings_client.py](../../coreplugins/embeddings/embeddings_client.py), [coreplugins/embeddings/api_views.py](../../coreplugins/embeddings/api_views.py), [webodm/settings.py](../../webodm/settings.py), [docs/design/2026-07-22-geospatial-embeddings-classification.md](../../docs/design/2026-07-22-geospatial-embeddings-classification.md).
- **Upgrade checks:** Verify job specification, current app/version, payload, allocation/runtime, imagery access and database writes across repositories. Do not restore the superseded embed-generate Actor path.
- **Upgrade disposition:** Unreviewed.

<a id="embed-06"></a>

### EMBED-06 — Embedding job polling and Continue workflow

- **State:** Present; completion inference limited.
- **What it does:** Polls the actual Tapis job and offers continuation after a stopped/incomplete run.
- **Why:** Avoid permanently displaying running after LS6 jobs finish or fail; user feedback explicitly preferred real job polling over timeout guesses.
- **How:** Submission stores job UUID by visit in GlobalDataStore. Status queries Tapis getJobStatus; activity timeout is fallback only when UUID/polling is unavailable. The panel stops polling and offers Continue for timed_out. A terminal FINISHED job is not proof every expected tile exists.
- **Commit evidence:** [`bd1f8974`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/bd1f8974ce120b199e8163b1e96ab463f2910fdf).
- **Source:** [coreplugins/embeddings/embeddings_client.py](../../coreplugins/embeddings/embeddings_client.py), [coreplugins/embeddings/api_views.py](../../coreplugins/embeddings/api_views.py), [coreplugins/embeddings/public/EmbeddingsPanel.jsx](../../coreplugins/embeddings/public/EmbeddingsPanel.jsx), [coreplugins/embeddings/tests.py](../../coreplugins/embeddings/tests.py).
- **Upgrade checks:** Test queued/running/terminal/error states, missing UUIDs, auth/network failures and safe resubmission. Cross-check companion job upsert/idempotency before claiming full continuation guarantees.
- **Upgrade disposition:** Unreviewed.

<a id="embed-07"></a>

### EMBED-07 — Embeddings workspace, diagnostics, STAC, GeoJSON import and training

- **State:** Scaffolding/stubs; not completed features.
- **What it does:** Registers workspace/diagnostics pages and several future-action routes, but does not implement the full classifier workflow.
- **Why:** Capture the intended extension points without treating the design document as proof of delivered functionality.
- **How:** workspace_index/model_diagnostics render placeholder shells. Publish/retract STAC and GeoJSON label import explicitly return not-implemented responses; queue_model_train raises NotImplementedError and lacks a workspace/train endpoint.
- **Commit evidence:** [`df9681a0`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/df9681a0a5d2039edbbaf855be8ebe120a042cde), [`40f18d48`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/40f18d4858f02ab2934216a7313fe812b8820b54), [`df6f09ff`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/df6f09ffc929115b0e97c5122d670d8ba93ba749).
- **Source:** [coreplugins/embeddings/views.py](../../coreplugins/embeddings/views.py), [coreplugins/embeddings/templates/index.html](../../coreplugins/embeddings/templates/index.html), [coreplugins/embeddings/templates/model_diagnostics.html](../../coreplugins/embeddings/templates/model_diagnostics.html), [coreplugins/embeddings/api_views.py](../../coreplugins/embeddings/api_views.py), [coreplugins/embeddings/embeddings_client.py](../../coreplugins/embeddings/embeddings_client.py).
- **Upgrade checks:** Preserve or deliberately retire entry points; track unfinished work separately. Do not claim working STAC publishing, model training/inference, or diagnostics from route registration alone.
- **Upgrade disposition:** Unreviewed.

<a id="ops-01"></a>

### OPS-01 — Tapis/Corral deployment bootstrap and configuration

- **State:** Present; site-specific scripts.
- **What it does:** Automates deployment configuration for the custom Tapis, cluster and Corral environment.
- **Why:** Make the integrated deployment reproducible and reduce manual setup errors.
- **How:** setup.sh plus OAuth bootstrap/entrypoint scripts coordinate environment/configuration, mounts, accounts/permissions, reverse proxy/SSL setup, node connection and startup. Boot can upsert the OAuth client from configured environment values. Historical .env/certificate/cookie artifacts also exist and are not feature requirements.
- **Commit evidence:** [`ecd7c007`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/ecd7c007d28f367c2ca2a3005aeda15d927501b8), [`6b5da3b1`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/6b5da3b1e6b2114a7bdcfe689d7983192b8dbd53), [`7e655e28`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/7e655e280df8a6b9ad97ac6bfc7a3a450f2d523d), [`073037da`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/073037da48f11d3f7ffe26d1cd891e47a716cb14), [`28a44929`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/28a44929138715e0a6783dd2ac8a2a8b74f10966), [`4e07f88d`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/4e07f88deb53e519779ae5570e23f574e9f27719), [`004d0134`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/004d0134048a4dc406eb5b85c1e6eb54bdd58f8d).
- **Source:** [setup.sh](../../setup.sh), [setup_tapis_oauth2.py](../../setup_tapis_oauth2.py), [scripts/setup_tapis_oauth2.py](../../scripts/setup_tapis_oauth2.py), [scripts/entrypoint-tapis.sh](../../scripts/entrypoint-tapis.sh), [app/boot.py](../../app/boot.py), [docker-compose.yml](../../docker-compose.yml).
- **Upgrade checks:** Review scripts against current infrastructure docs before execution, preserve required configuration names/mounts, and avoid replaying historical secrets/certificates or running setup during inventory review.
- **Upgrade disposition:** Unreviewed.

<a id="ops-02"></a>

### OPS-02 — Corral service-account ownership and group inheritance

- **State:** Present.
- **What it does:** Runs media-writing application/worker processes as the configured service UID/GID and keeps shared files group writable.
- **Why:** Avoid nobody-owned files and permissions failures on root-squashed Corral NFS.
- **How:** gosu privilege drop uses WO_RUN_AS_USER, numeric UID:GID support, umask 002, setup ownership/group inheritance and throttled permission sweeps. Plugin build directories are made writable before dropping privileges. Nginx group membership is made persistent across worker forks.
- **Commit evidence:** [`d6252e13`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/d6252e13e24e2f46b7231dce37e8615223396954), [`5b370bc0`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/5b370bc029fdea454d7b2e770a28184f7b050fe5), [`bbe12add`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/bbe12adda61b9db1791042ca334205c445f1a87a), [`5b7a2a13`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/5b7a2a13abd97c32c7a22f51e6b6ba2cf0c33a12), [`8e0a58e4`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/8e0a58e46099114fd3fda1cc027d94822378b8d5).
- **Source:** [start.sh](../../start.sh), [worker.sh](../../worker.sh), [setup.sh](../../setup.sh), [Dockerfile](../../Dockerfile), [docker-compose.yml](../../docker-compose.yml).
- **Upgrade checks:** Verify ownership of uploads, task outputs, cache/logo and rebuilt plugins on the actual mount; check numeric group propagation and nginx reads after restart.
- **Upgrade disposition:** Unreviewed.

<a id="ops-03"></a>

### OPS-03 — Corral-safe backups, opt-in scheduling, and operator control

- **State:** Present scripts; deployment state unverified.
- **What it does:** Provides database/media backups and a separate control script for installation, scheduling, execution, status and removal.
- **Why:** Avoid wedging Corral with overlapping or same-mount backup I/O and allow backup maintenance without full setup.
- **How:** Backups stage dumps/media locally before pushing snapshots to Corral, use locks/timeouts/retention/logging and bounded mount preflight, and run as the current user. Cron installation is opt-in through WEBODM_ENABLE_BACKUP_CRON; backup-ctl supports explicit enable/disable and db-only runs.
- **Commit evidence:** [`b4065c7b`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/b4065c7b823cbb60457b9e9d6a7a6e46d6860c19), [`4578543c`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/4578543c3c4ac25ebc242c671875d650cb917def), [`56db916e`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/56db916e3e0221608276bcd06963dba6025913ea), [`1d198eb9`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/1d198eb95b2e735cca4b51cffcd4c246ffad30c4), [`b4db21c5`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/b4db21c5f1e8f41fc457f611ee21ee36a1598240).
- **Source:** [scripts/backup-ctl.sh](../../scripts/backup-ctl.sh), [setup.sh](../../setup.sh).
- **Upgrade checks:** Review backup destinations, local capacity, ownership, retention, failed mounts, stale locks and restore procedure. Inventory did not run backups or inspect deployed cron state.
- **Upgrade disposition:** Unreviewed.

<a id="ops-04"></a>

### OPS-04 — Nginx logging, compression, worker and status tuning

- **State:** Present.
- **What it does:** Adjusts proxy worker behavior, request logging/compression and local status inspection.
- **Why:** Improve serving behavior and visibility during public-map and asset workloads (intent partly inferred).
- **How:** nginx.conf.template sets worker_processes auto, accept_mutex, detailed access logs, gzip types and loopback-only nginx_status. Related history pins an nginx image and fixes mount-group behavior.
- **Commit evidence:** [`f4ed596b`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/f4ed596bbbaebd7d4f3cb4e11995aebe789fddbf), [`dbc55f2d`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/dbc55f2d7ba8e52d12f22f0566a568259ade6b93), [`ff72166f`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/ff72166f12338cae9b316b4bfa68036428e8e4a1), [`8e0a58e4`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/8e0a58e46099114fd3fda1cc027d94822378b8d5).
- **Source:** [nginx/nginx.conf.template](../../nginx/nginx.conf.template), [docker-compose.yml](../../docker-compose.yml), [start.sh](../../start.sh).
- **Upgrade checks:** Check proxy headers/timeouts, asset delivery, status access restriction, compression, image compatibility and shared-mount reads.
- **Upgrade disposition:** Unreviewed.

<a id="build-01"></a>

### BUILD-01 — Custom source builds and update behavior

- **State:** Present.
- **What it does:** Builds the customized WebODM image locally instead of replacing it with the public stock image during update.
- **Why:** Keep fork-specific integrations present after webodm.sh update (a0473f2f).
- **How:** webodm.sh update invokes the build path; Dockerfile/Compose include custom dependencies, plugin builds and an app build target. Dockerignore excludes runtime/media/local-dev state. Locale and processing submodule references are pinned/updated in later commits.
- **Commit evidence:** [`a0473f2f`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/a0473f2fa7200c6baea3c1f49d33cbb38a3e043b), [`ba28b8e8`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/ba28b8e8e5571294ca77d9612460c49e50e920b0), [`bd1f8974`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/bd1f8974ce120b199e8163b1e96ab463f2910fdf), [`ba134a99`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/ba134a99a52ab94a0ea15c63f6a60d07cbe56726), [`004d0134`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/004d0134048a4dc406eb5b85c1e6eb54bdd58f8d), [`8fe74e8b`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/8fe74e8b5bd7353982c3b142d5f208ef424a1501).
- **Source:** [webodm.sh](../../webodm.sh), [Dockerfile](../../Dockerfile), [docker-compose.build.yml](../../docker-compose.build.yml), [.dockerignore](../../.dockerignore), [.gitmodules](../../.gitmodules).
- **Upgrade checks:** Verify update/build produces the customized image, worker uses the same source, plugin assets exist, and submodule pins resolve. Do not run stock update blindly on this fork.
- **Upgrade disposition:** Unreviewed.

<a id="build-02"></a>

### BUILD-02 — Database/runtime dependency compatibility

- **State:** Present; version-specific adaptations.
- **What it does:** Adapts dependencies/settings to Tapis integration and the separate newer embeddings database.
- **Why:** Resolve tapipy/PyJWT compatibility and psycopg2/libpq/Postgres SSL and timezone failures documented in commits.
- **How:** History pins PyJWT 1.7.1, raises psycopg2-binary to 2.9.9, and patches Django 2.2 utc_tzinfo_factory for timedelta offsets. Settings tolerate newer tzlocal APIs; Dockerfile contains custom system/runtime dependencies.
- **Commit evidence:** [`981413d3`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/981413d331a686218484873750c8fe89c4618abf), [`808d6199`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/808d61998c4c823b290374e300318ceff0241b89), [`32471240`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/3247124010bdccfdd2aa94b7d48e5f81d4f4b0d1), [`7ae29a4a`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/7ae29a4ad0a6b8285a90f1655ac74051040f8d44), [`bd1f8974`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/bd1f8974ce120b199e8163b1e96ab463f2910fdf).
- **Source:** [requirements.txt](../../requirements.txt), [webodm/settings.py](../../webodm/settings.py), [Dockerfile](../../Dockerfile), [db/Dockerfile](../../db/Dockerfile).
- **Upgrade checks:** Reevaluate adaptations against new Python/Django/JWT/GDAL versions; preserve the behavior need rather than blindly retaining obsolete monkeypatches/pins.
- **Upgrade disposition:** Unreviewed.

<a id="dev-01"></a>

### DEV-01 — Isolated local connected stack and restart smoke harness

- **State:** Present; local-only.
- **What it does:** Runs a disposable WebODM → ClusterODM → NodeODM stack with connectivity checks and a restart smoke script.
- **Why:** Test control-plane/restart flows without production Corral or Tapis.
- **How:** local-dev Compose/scripts build the fork image, bind offset ports to localhost, persist isolated state, register the local node and support low-memory smoke profiles. Debug-gated WO_LOCAL_DEV_SKIP_AUTH creates/authenticates a localdev superuser. June/October commits improve startup and routing/restart handling.
- **Commit evidence:** [`f44673ee`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/f44673ee073aaf8f30ec0d250a182a63f6175e0e), [`e60b44c3`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/e60b44c39f4936590558ac62cd1d3ff7652a97c3), [`038268b9`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/038268b94dc19d9a2c46a8a0ce58739e95711fd1), [`3f957889`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/3f95788942d49259de1ff210d1295292a6d1c98b).
- **Source:** [local-dev/README.md](../../local-dev/README.md), [local-dev/docker-compose.local.yml](../../local-dev/docker-compose.local.yml), [local-dev/up.sh](../../local-dev/up.sh), [local-dev/restart-nodeodm-smoke.py](../../local-dev/restart-nodeodm-smoke.py), [app/localdev.py](../../app/localdev.py), [app/api/authentication.py](../../app/api/authentication.py).
- **Upgrade checks:** Adapt the harness to ClusterODX/NodeODX, preserve localhost/debug safeguards, and keep real LS6 checkpoint validation separate from local node restart checks.
- **Upgrade disposition:** Unreviewed.

<a id="dev-02"></a>

### DEV-02 — Project intelligence and fork CI workflow removals

- **State:** Present tooling/history changes.
- **What it does:** Adds OpenWolf/Claude project guidance and removes inherited public Docker publishing/test workflows.
- **Why:** Maintain project-specific context; the precise reason for deleting inherited workflows is not recorded in the short remove-actions commit.
- **How:** .wolf and .claude contain project memory/hooks; 5b8c8622 deletes .github/workflows/build-and-publish.yml and test-docker.yml. These are contributor/automation changes, not end-user application functionality.
- **Commit evidence:** [`86b39d90`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/86b39d9038a35b9f6a593d75553a1cc97e4e75f7), [`bd1f8974`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/bd1f8974ce120b199e8163b1e96ab463f2910fdf), [`5b8c8622`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/5b8c8622747d0bfb0ed79fdfe31db85d4afb64de).
- **Source:** [.wolf/OPENWOLF.md](../../.wolf/OPENWOLF.md), [.wolf/anatomy.md](../../.wolf/anatomy.md), [.claude/settings.json](../../.claude/settings.json), [CLAUDE.md](../../CLAUDE.md).
- **Upgrade checks:** Keep project memory read-only during upgrade unless asked; deliberately choose replacement test/build CI and image ownership rather than restoring upstream publishing credentials/targets.
- **Upgrade disposition:** Unreviewed.

<a id="upgrade-01"></a>

### UPGRADE-01 — Prior 3.1.2-era upstream reconciliation and migration preservation

- **State:** Present; earlier milestone.
- **What it does:** Merges cached old upstream into the custom branch and resolves migration-number collisions without replacing existing fork migrations.
- **Why:** Bring core WebODM forward while retaining OAuth models, preferences, CKAN field, and integrations.
- **How:** c79c488e merges a4501835. Upstream Profile.cluster_id, Redirect and Task.wkt migrations are carried as 0048/0049/0050 after fork 0047; initial Tapis migration/merge history remains. Later commits adjust tests, local stack and locale revision. These schema features originate upstream, while their reconciliation/order is custom.
- **Commit evidence:** [`a3e9c41f`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/a3e9c41f262309a0c5ee1f0cc4e74df217f5721e), [`004d0134`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/004d0134048a4dc406eb5b85c1e6eb54bdd58f8d), [`c79c488e`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/c79c488e5659bc90bfbf12583baa7155816eecb2), [`40023433`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/40023433361102d49ce72f37aab3c7c47803db69), [`b060790e`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/b060790ef31a5f5a5396090764552b594b425288), [`3f957889`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/3f95788942d49259de1ff210d1295292a6d1c98b), [`8fe74e8b`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/8fe74e8b5bd7353982c3b142d5f208ef424a1501).
- **Source:** [app/migrations/0002_tapis_oauth2_models.py](../../app/migrations/0002_tapis_oauth2_models.py), [app/migrations/0045_merge_20250910_1747.py](../../app/migrations/0045_merge_20250910_1747.py), [app/migrations/0046_auto_20250910_1902.py](../../app/migrations/0046_auto_20250910_1902.py), [app/migrations/0047_task_ckan_url.py](../../app/migrations/0047_task_ckan_url.py), [app/migrations/0048_profile_cluster_id.py](../../app/migrations/0048_profile_cluster_id.py), [app/migrations/0049_redirect.py](../../app/migrations/0049_redirect.py), [app/migrations/0050_task_wkt.py](../../app/migrations/0050_task_wkt.py), [docs/design/2026-10-05-webodm-upstream-3-1-2-reconciliation.md](../../docs/design/2026-10-05-webodm-upstream-3-1-2-reconciliation.md).
- **Upgrade checks:** Compare full migration graphs with new upstream, keep applied migrations immutable, test clean and restored databases, and preserve model/data compatibility. Earlier recorded test results are historical evidence, not a fresh validation run.
- **Upgrade disposition:** Unreviewed.

<a id="ops-05"></a>

### OPS-05 — Restore missing application logo after media loss

- **State:** Present.
- **What it does:** Restores the default application logo when a settings record survives but its media file is missing.
- **Why:** Avoid a broken application logo after a wiped/replaced media volume (explicit code comment).
- **How:** Boot checks the existing Setting logo path and writes APP_DEFAULT_LOGO when the path is absent or invalid; file handles are managed with a context manager.
- **Commit evidence:** [`058d5a0d`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/058d5a0dbafc94b7e9d0a824fe2e4531260bd45f).
- **Source:** [app/boot.py](../../app/boot.py).
- **Upgrade checks:** Verify startup with existing settings and missing media, fresh settings creation, and preservation of a valid custom logo.
- **Upgrade disposition:** Unreviewed.

<a id="ui-01"></a>

### UI-01 — Theme color normalization and invalid-value handling

- **State:** Present.
- **What it does:** Keeps template color calculations from failing on empty/invalid colors and accepts short three-digit hex colors.
- **Why:** Avoid template errors from nonstandard theme values (inferred from validation changes).
- **How:** _normalize_hexcolor validates/expands hex values; complementary and scaleby return the original input and log a warning when normalization fails.
- **Commit evidence:** [`163b0148`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/163b0148a06392ac8a36fc7f08e3975fcd3062a3), [`e4624e69`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/e4624e69c05c8548ce0251c33841029e452e6c1d).
- **Source:** [app/templatetags/settings.py](../../app/templatetags/settings.py).
- **Upgrade checks:** Check empty, malformed, three-digit and six-digit theme colors, and compare equivalent upstream helpers before porting.
- **Upgrade disposition:** Unreviewed.

<a id="ui-02"></a>

### UI-02 — Processing UUID visibility and console diagnostics

- **State:** Present.
- **What it does:** Shows the remote Processing UUID in task details and adds request/output diagnostics useful for correlating cluster activity.
- **Why:** Connect the WebODM task a user sees to the task tracked by the remote cluster (intent inferred from display/log changes).
- **How:** TaskListItem conditionally renders task.uuid and logs the output request URL; task API and JWT adapter history add output/path diagnostics. The adjacent Task ID display has upstream provenance and is not claimed as a new fork feature.
- **Commit evidence:** [`bd7ade13`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/bd7ade13e5df90b131159f82994d9e3f118a703f), [`aceb725a`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/aceb725acc1521f8de442e22caba8f673db083b8), [`50ee93df`](https://github.com/In-For-Disaster-Analytics/WebODM/commit/50ee93dff0861a32762c52ef13f0e0f6df5d3b9a).
- **Source:** [app/static/app/js/components/TaskListItem.jsx](../../app/static/app/js/components/TaskListItem.jsx), [app/static/app/js/css/TaskListItem.scss](../../app/static/app/js/css/TaskListItem.scss), [app/api/tasks.py](../../app/api/tasks.py), [nodeodm/jwt_node_wrapper.py](../../nodeodm/jwt_node_wrapper.py).
- **Upgrade checks:** Verify WebODM ID versus remote UUID display and console correlation; retain useful diagnostics without exposing tokens or sensitive paths in logs.
- **Upgrade disposition:** Unreviewed.

## UI/UX remediation entries (December 2026)

These entries record changes to upstream WebODM files made under the
[UI/UX audit remediation plan](../design/2026-12-04-ui-ux-audit-remediation.md). IDs are
assigned when the change is made; gaps in the numbering are IDs the plan reserved for a
later release. Each entry names the fork regions inside the upstream file, so an upstream
merge can keep them. Evidence is the plan's workstream commits on the release branch and
the workstream's issue on the fork.

<a id="ux-01"></a>

### UX-01 — Share popup: explicit public link, no embed code

- **State:** Present (Release 1, WS0.1, issue #61).
- **What it does:** Opening Share no longer makes a task or project public. A private item
  says who can see it and what a public link exposes, with a "Create public link" button.
  The option labels explain "Public link" and "Allow edits". The HTML embed code is hidden.
  Failed share requests now show an error.
- **Why:** Audit finding share-1: opening the popup sent `public: true` without asking. The
  embed code stays hidden until framed views render read-only (plan, Open question 1).
- **How:** Upstream file. Fork regions: the `SHOW_EMBED_CODE` constant (marked with a fork
  comment) and its use on the iframe field; the removed auto-enable block in
  `componentDidMount`; the `.share-private` block and help text in `render`;
  `.fail(this.handleApiFail)` in both toggles (upstream passed a function that never
  called the handler).
- **Source:** [app/static/app/js/components/SharePopup.jsx](../../app/static/app/js/components/SharePopup.jsx), [app/static/app/js/components/tests/SharePopup.test.jsx](../../app/static/app/js/components/tests/SharePopup.test.jsx).
- **Also (Release 3, WS2.3, share-5):** two more regions in `SharePopup.jsx`, marked
  `Fork (UX-46)`: `getRelShareLink` appends `props.getViewHash()` to the link (not to the
  embed code), and the link section adds a "Published dataset" link when the task has a web
  `ckan_url`. See UX-46.
- **Upgrade checks:** Opening Share on a private item sends no request and leaves it
  private; "Create public link" makes it public; the embed field stays hidden while
  `SHOW_EMBED_CODE` is false. If upstream stops auto-enabling sharing, drop that region.
- **Upgrade disposition:** Unreviewed.

<a id="ux-02"></a>

### UX-02 — Edit rights for writes on nested task routes

- **State:** Present (Release 1, WS0.1, issue #61).
- **What it does:** Every POST, PUT, PATCH or DELETE on a task's nested API routes (core and
  plugin) needs edit rights (`change_project`), even on a public task. Two kinds of route
  are exceptions. Routes that only produce a download or a preview stay open to anyone who
  can view the task, with a limit of 30 requests a minute for callers without edit rights.
  Routes that start server jobs (contours, object detection) are the same, but only for
  signed-in users (SEC-8; the tools are hidden from signed-out visitors by UX-12).
  Overlay and saved-3D-view edits follow the task's "Allow edits" setting.
- **Why:** Audit finding SEC-2: `get_and_check_task` skips the permission check for public
  tasks, so routes without their own check (CKAN publishing, plugin exports) were writable
  by anyone, signed in or not.
- **How:** Upstream file `app/api/tasks.py`. Fork region: one import and one call,
  `check_task_write_access(self, request, task)`, at the end of
  `TaskNestedView.get_and_check_task`. The rules and the route lists live in the fork
  module `app/api/task_write_access.py`, keyed by dotted class name, so no other upstream
  file changes. `app/tests/test_task_write_access.py` fails when a new write route is not
  classified.
- **Source:** [app/api/tasks.py](../../app/api/tasks.py), [app/api/task_write_access.py](../../app/api/task_write_access.py), [app/tests/test_task_write_access.py](../../app/tests/test_task_write_access.py).
- **Upgrade checks:** Run `app.tests.test_task_write_access`; classify any new route it
  reports. Check that a signed-out caller gets 404 from an edit route on a public task, and
  that the download routes still work for public viewers.
- **Upgrade disposition:** Unreviewed.

<a id="ux-03"></a>

### UX-03 — Task list item (umbrella)

- **State:** Partly present. Release 1 region 1 is in place (WS0.2, issue #62). Region 2
  is in place (Release 2, WS1.1). Region 3 is in place (Release 2, WS1.2). Region 4 (WS1.8) is in
  place, see UX-29 and UX-30. Later regions are planned for Release 2 (WS0.5, WS0.6).
- **What it does:** (1) Cancel asks first and says what is lost. For a task that runs
  through Tapis (it has `tapis-*` options), it says the cancel asks Lonestar6 to stop the
  job and that its place in the queue is lost once it stops (Release 2, WS0.5). Cancel is styled as a default button, not a primary one. In the ⋯ menu it moved
  from the top, directly above Edit, to the bottom group after the divider, next to Delete.
  (2) The ⋯ task menu button has an accessible name, "Task actions".
  (3) A failed task's expanded row shows what went wrong and what to do next, without the
  console: a short summary, the next step, an "Error details" block with the raw error, a
  Copy button and an email link to `dso@tacc.utexas.edu`. On Lonestar6, out of memory points
  to a larger node, a time limit to more run time or the normal queue, allocation problems
  to the allocation owner and missing credentials to HPC access. The ODM options reference
  is linked for "Process exited with code 1". For missing credentials, once HPC access is set
  up from the advice, a Restart button restarts the task, for users who may restart it
  (Release 2, recover-6).
- **Why:** (1) Audit finding recover-10: one click on the menu's first item cancelled a
  queued or running Lonestar6 job without asking.
  (2) Audit finding A11Y-3: the button held only an icon, so screen readers announced an
  unnamed button. (3) Audit findings recover-1, recover-2, recover-9 and recover-11: the
  hints showed only with Task Output on, were written for Docker, and put raw errors in a
  narrow table cell.
- **How:** Upstream file. Fork regions: (1) the `TaskCancel` import; `confirm:
  TaskCancel.confirmText(task)` and `btn-default` on the expanded row's Cancel button; in
  the menu, the `cancelable` flag (marked with a fork comment), the divider condition
  `cancelable || hasPermission("delete")`, and the Cancel entry after the divider. The
  confirmation texts live in the fork module `classes/TaskCancel.js`.
  (2) `title` and `aria-label` on `button.task-actions`, `aria-hidden` on its icon, and a
  fork comment above it. (3) `<TaskFailureAdvice>` replaces the console-only hint blocks
  (memory, friendly error, "code 1" and missing credential) in the expanded row, and the
  `TaskFailureAdvice` import. The `HpcAccess`, `HpcAccessBanner` and `Trans` imports went
  with them. `checkForCommonErrors`, its `memoryError` and `friendlyTaskError` state and the
  Console's `onAddLines` prop were removed in WS2.1 (nothing read them). `TASK_OPTIONS_DOCS_LINK` in `webodm/settings.py` is
  `https://docs.opendronemap.org/arguments/`. The patterns and wording live in the fork
  module `classes/FailureAdvice.js`; the component fetches the console tail itself; its
  styles are in `fork.css`. `USER_GUIDE_FAILURES_URL` in `FailureAdvice.js` is empty until
  the user guide (WS1.9) has a page for failed tasks. The expanded row passes
  `TaskFailureAdvice` an `onRestart` handler (the row's restart, with its confirmation) when
  `isRestartable` allows it; the advice hands it to `HpcAccessBanner`.
- **Source:** [app/static/app/js/components/TaskListItem.jsx](../../app/static/app/js/components/TaskListItem.jsx), [app/static/app/js/classes/TaskCancel.js](../../app/static/app/js/classes/TaskCancel.js), [app/static/app/js/classes/FailureAdvice.js](../../app/static/app/js/classes/FailureAdvice.js), [app/static/app/js/components/TaskFailureAdvice.jsx](../../app/static/app/js/components/TaskFailureAdvice.jsx), [webodm/settings.py](../../webodm/settings.py), [app/static/app/js/components/tests/TaskListItem.test.jsx](../../app/static/app/js/components/tests/TaskListItem.test.jsx), [app/static/app/js/classes/tests/FailureAdvice.test.js](../../app/static/app/js/classes/tests/FailureAdvice.test.js), [app/static/app/js/components/tests/TaskFailureAdvice.test.jsx](../../app/static/app/js/components/tests/TaskFailureAdvice.test.jsx).
- **Upgrade checks:** On a running Tapis task, Cancel in the menu sits after the divider
  and asks before sending anything; dismissing the question sends no request. The ⋯ button
  keeps its `aria-label` (`TaskListItem.test.jsx`, "names the icon-only task actions button").
  A failed task shows the advice and the "Error details" block with the console off
  (`TaskListItem.test.jsx`, `FailureAdvice.test.js`; browser check group `ws12`).
- **Upgrade disposition:** Unreviewed.

<a id="ux-04"></a>

### UX-04 — Edit task form (umbrella)

- **State:** Present (Release 1: region 1 in WS0.1, issue #61; region 2 in WS0.4, issue #64).
- **What it does:** (1) Shows the TAS allocation service's error text as plain text.
  (2) Starts the form on a processing node chosen in a fixed order: when editing, the
  task's own node; the registered ClusterODX (`default` in the node API, UX-11); the node
  last used in the browser; a Tapis node; then the shortest queue with the node ID
  breaking ties.
- **Why:** (1) Audit finding SEC-3: the service's error text reached an HTML error area
  unescaped. (2) Audit finding setup-3: upstream started a new task on the node last used
  in the browser or, with none, on the first node listed ("auto" names no node), and
  re-picked at random among the shortest queues when editing a task with automatic node
  choice. So a task could land on node-odx-1, which has no `tapis-*` options, and the
  wizard then dropped its Compute step.
- **How:** Upstream file, already carrying the fork's allocation controls (HPC-01). Fork
  regions: (1) `Utils.escapeHtml(response.error)` in the allocation lookup's failure path.
  (2) The `ProcessingNodeChoice` import; `default` in the node list mapping; in
  `loadProcessingNodes`, the "no enabled node" check and one call to
  `ProcessingNodeChoice.choose`, replacing upstream's random pick and its edit-mode
  branch. The order lives in the fork module `classes/ProcessingNodeChoice.js`. Unlike
  upstream, a task with automatic node choice keeps its node while that node is online,
  and a last-used node that is offline or no longer listed is skipped.
- **Source:** [app/static/app/js/components/EditTaskForm.jsx](../../app/static/app/js/components/EditTaskForm.jsx), [app/static/app/js/classes/ProcessingNodeChoice.js](../../app/static/app/js/classes/ProcessingNodeChoice.js), [app/static/app/js/classes/tests/ProcessingNodeChoice.test.js](../../app/static/app/js/classes/tests/ProcessingNodeChoice.test.js).
- **Upgrade checks:** An allocation error containing markup is shown as text. Run the
  ProcessingNodeChoice and EditTaskForm Jest tests; if upstream changes how it picks a
  node, keep the fixed order.
- **Upgrade disposition:** Unreviewed.

<a id="ux-05"></a>

### UX-05 — Base template: fork stylesheet and zoom

- **State:** Present (Release 2, WS1.1).
- **What it does:** (1) Pages can be pinch-zoomed: the viewport meta no longer carries
  `maximum-scale=1`. (2) Loads the fork stylesheet `app/static/app/css/fork.css` last in
  `<head>`, after the theme CSS and the Theme record's own CSS. The stylesheet holds the five
  contrast-safe colour pairs (as CSS custom properties with hex fallbacks) and a visible
  `:focus-visible` ring.
- **Why:** Audit findings A11Y-1 (zoom blocked), A11Y-2 (`a:focus{outline:none}` hides the
  focus ring) and STYLE-1 (five colour pairs fail 4.5:1: secondary buttons, links, muted
  text, success buttons and the Recommended badge, plan warnings).
- **How:** Upstream file `app/templates/app/base.html`: the viewport `<meta>` line and one
  `<link>` before `</head>`, each marked `Fork (UX-05, ...)`. All colour and focus rules live in
  the fork file; `theme.css` and `main.scss` are untouched. The link colour also needs a
  Theme record change on production (the `tertiary` field), made by an admin at deploy time.
- **Source:** [app/templates/app/base.html](../../app/templates/app/base.html), [app/static/app/css/fork.css](../../app/static/app/css/fork.css), [scripts/ux-audit/checks.py](../../scripts/ux-audit/checks.py) (`ws11`).
- **Upgrade checks:** The viewport meta has no `maximum-scale`; the stylesheet link is still
  the last thing in `<head>`; run `checks.py ws11`. If upstream adds its own stylesheet or
  changes the head, keep the link after it.
- **Upgrade disposition:** Unreviewed.

<a id="ux-06"></a>

### UX-06 — Layers control (umbrella)

- **State:** Present. Region 1 (Release 2, WS1.1), region 2 (Release 2, WS1.4) and region 3 (Release 3, WS2.2).
- **What it does:** (1) The map's layer list names its controls for assistive technology:
  each layer's show/hide toggle ("Show Orthophoto on the map"), its expand toggle ("Show
  options for Orthophoto"), and the Side By Side, stack-position and Zoom To links. Toggles
  report their state with `aria-pressed`. (2) The DSM, DTM and plant-index layers export the
  raw GeoTIFF first, named "GeoTIFF (data values)"; the coloured one is "GeoTIFF (styled
  image)". The orthophoto keeps upstream's order. (3) The layer panel works from the keyboard
  (view-3): the open control is a real button with `aria-expanded`, focus moves into the panel
  when it opens, Esc closes it and focus returns to the button; the close control is a
  button; the toggles are real buttons (Space and Enter work) that report checked or
  expanded state, and the overlay and annotation toggles are named too.
- **Why:** (1) Audit finding A11Y-3: these icon-only links had no accessible name. (2) Audit
  finding view-1: the main Export button gave a coloured image, which people took for elevations.
  (3) Audit finding view-3 and the Release 2 QA item "`Toggle` as a real button".
- **How:** Upstream files. Fork regions: (1) `Toggle.jsx` takes an optional `label` prop;
  with it, the link gets `role="button"`, `aria-label`, `aria-pressed` and `title`, without it
  nothing changes. `LayersControlLayer.jsx` passes `label` to its `Checkbox` and
  `ExpandButton` and adds `aria-label` to the three `layer-action` links. Each change is
  marked `Fork (UX-06, A11Y-3)`. (2) `ExportAssetPanel.jsx` takes an optional
  `formatLabels` prop (renames formats in its constructor; default `{}`), and
  `LayersControlLayer.jsx` spreads `exportPanelProps(this.asset, formula)` from the fork module
  `classes/ElevationExport.js` onto it, marked `Fork (UX-06, view-1)`. For plain pictures the
  spread is empty. (3) `Toggle.jsx`: with a `label` it renders a `<button>` instead of the
  link, with `role="checkbox"` and `aria-checked` (Checkbox), `aria-expanded` (ExpandButton) or
  `aria-pressed`; new `kind` prop. `LayersControl.jsx`: the open control is a `<button>` with
  `aria-expanded` and `aria-controls`, and `componentDidUpdate` moves focus. `LayersControlPanel.jsx`:
  `role="region"`, a `<button>` close control, an Esc handler and `focusFirst()`.
  `LayersControlOverlays.jsx` and `LayersControlAnnotations.jsx` pass `label` to their toggles.
  Marked `Fork (UX-06, view-3)` or `Fork (UX-06, A11Y-3)`. Focus helpers are in the fork module
  `classes/PanelFocus.js`; the button styles are in the WS2.2 block of `fork.css`.
- **Source:** [app/static/app/js/classes/PanelFocus.js](../../app/static/app/js/classes/PanelFocus.js), [app/static/app/js/components/LayersControl.jsx](../../app/static/app/js/components/LayersControl.jsx), [app/static/app/js/components/LayersControlPanel.jsx](../../app/static/app/js/components/LayersControlPanel.jsx), [app/static/app/js/classes/ElevationExport.js](../../app/static/app/js/classes/ElevationExport.js), [app/static/app/js/components/ExportAssetPanel.jsx](../../app/static/app/js/components/ExportAssetPanel.jsx), [app/static/app/js/components/Toggle.jsx](../../app/static/app/js/components/Toggle.jsx), [app/static/app/js/components/LayersControlLayer.jsx](../../app/static/app/js/components/LayersControlLayer.jsx), [app/static/app/js/components/tests/Toggle.test.jsx](../../app/static/app/js/components/tests/Toggle.test.jsx), [app/static/app/js/components/tests/LayersControlLayer.test.jsx](../../app/static/app/js/components/tests/LayersControlLayer.test.jsx).
- **Upgrade checks:** Run the Toggle, LayersControl, LayersControlPanel, LayersControlLayer, ExportAssetPanel and
  ElevationExport Jest tests. Open the layer panel on a map and confirm every toggle and action
  link has a name, and that Surface Model and Terrain Model export "GeoTIFF (data values)" first
  (`checks.py ws14`). Open the layer panel from the keyboard and close it with Esc (`checks.py ws22`).
- **Upgrade disposition:** Unreviewed.

<a id="ux-07"></a>

### UX-07 — Map component (umbrella)

- **State:** Present. Region 1 (Release 1); regions 2 and 3 (Release 2, WS1.4); regions 4 to 6 (Release 3, WS2.2).
- **What it does:** (1) Sets the layer popup's title as text. (2) The map's own distance
  tool (MAP-01) is removed: the measure plugin's tool is the only one. (3) The fullscreen
  button puts the whole `.map` wrapper into fullscreen, so Share, 3D, Snapshot, the opacity
  slider and the dialogs stay visible.
- **Why:** (1) Audit finding SEC-5: the title comes from tile metadata, which can include a
  task name, and was inserted as HTML. (2) Finding view-2: two measure tools with one icon and
  shared class names. (3) Finding view-10: only the Leaflet container went fullscreen
  (reproduced on the local stack: Share and the opacity slider were outside the fullscreen element).
  (4) to (6) Findings view-7, view-11 and view-9: see UX-42, UX-45 and UX-44.
- **How:** Upstream file. Fork regions: (1) the popup template has an empty `.title`
  element, filled with `textContent` after the popup is created. (2) Deleted from `Map.jsx`: the
  measurement state, fields, methods (`addMeasureControl` to `renderMeasurementSummary`) and
  render call, and the `.leaflet-control-measure`, `.map-measure-*` and `.is-measuring` rules
  in `Map.scss`. `handleUnitSystemChanged` keeps only its version bump. (3) One call after the
  map is created: `installWrapperFullscreen(this.map, this.container.parentElement)` from the
  fork module `classes/MapFullscreen.js`, which replaces `toggleFullscreen` and
  `_onFullscreenChange` on that map instance only. The fullscreen plugin is untouched.
  (4) Two calls after the upstream "add overlay" and "add map layer" controls are created:
  `installAddDataMenu` and `installAnalysisToolbar` from `classes/MapTools.js`, marked
  `Fork (UX-42, view-7)`. (5) One call, `installScaleAndLegend(map, () => imageryLayers)`
  from `classes/MapLegend.js`, and its removal in `componentWillUnmount`, marked
  `Fork (UX-45, view-11)`. (6) One line in `render`, `<DownloadsPanel>` in the action
  buttons for a single task, marked `Fork (UX-44, view-9)`.
- **Source:** [app/static/app/js/classes/MapTools.js](../../app/static/app/js/classes/MapTools.js), [app/static/app/js/classes/MapLegend.js](../../app/static/app/js/classes/MapLegend.js), [app/static/app/js/components/Map.jsx](../../app/static/app/js/components/Map.jsx), [app/static/app/js/css/Map.scss](../../app/static/app/js/css/Map.scss), [app/static/app/js/classes/MapFullscreen.js](../../app/static/app/js/classes/MapFullscreen.js), [app/static/app/js/classes/tests/MapFullscreen.test.js](../../app/static/app/js/classes/tests/MapFullscreen.test.js).
- **Upgrade checks:** A task named with markup shows that markup as text in the layer popup.
  The map has one measure control (the plugin's). In fullscreen the action buttons stay visible
  (`checks.py ws14`). If the fullscreen plugin or leaflet-fullscreen changes `_setFullscreen`
  or `isFullscreen`, re-check `MapFullscreen.js`. If upstream moves its own fullscreen into
  Map.jsx, drop region 3. Keep the three WS2.2 calls (regions 4 to 6) and re-run `checks.py ws22`.
- **Upgrade disposition:** Unreviewed.

<a id="ux-08"></a>

### UX-08 — New task panel: escaped GCP file errors

- **State:** Present (Release 1, WS0.1, issue #61).
- **What it does:** Escapes the errors from parsing a GCP file before listing them, and
  joins them without stray commas.
- **Why:** Audit finding SEC-3: parse errors can repeat text from the uploaded file and were
  inserted as HTML.
- **How:** Upstream file. Fork region: the error list is built with the escaping
  `Utils.html` template tag (one import added).
- **Source:** [app/static/app/js/components/NewTaskPanel.jsx](../../app/static/app/js/components/NewTaskPanel.jsx).
- **Upgrade checks:** A GCP file whose errors contain markup lists them as text.
- **Upgrade disposition:** Unreviewed.

<a id="ux-09"></a>

### UX-09 — CORS allow-list and SameSite session cookie

- **State:** Present (Release 1, WS0.1, issue #61).
- **What it does:** Other sites can no longer make requests with a signed-in user's cookie
  and read the answers. Cross-origin callers must be listed in `WO_CORS_ALLOWED_ORIGINS`
  (comma-separated `scheme://host[:port]`, empty by default) and authenticate with a token.
  The session cookie is `SameSite=Lax`. Rate limits identify signed-out callers by the
  address the nearest trusted proxy saw (`WO_NUM_PROXIES`, default 1).
- **Why:** Audit finding SEC-6: upstream allows every origin with credentials and leaves
  the cookie's SameSite attribute unset.
- **How:** Upstream file `webodm/settings.py`. Fork region: a block right after upstream's
  CORS lines that sets `CORS_ORIGIN_ALLOW_ALL = False`, `CORS_ORIGIN_WHITELIST` from the
  environment, `CORS_ALLOW_CREDENTIALS = False` and `SESSION_COOKIE_SAMESITE = 'Lax'`. It
  sits before the `local_settings` and `settings_override` imports, so those still win.
  `docker-compose.yml` passes the variable to the web and worker containers. A malformed
  origin stops startup (`corsheaders.E013`). A second block, right after the
  `REST_FRAMEWORK` dict, sets `REST_FRAMEWORK['NUM_PROXIES']` from `WO_NUM_PROXIES`
  (also passed by `docker-compose.yml`). Without it DRF reads the whole
  `X-Forwarded-For` header, which a caller can change on every request (security review
  of UX-02). 1 fits WebODM's own nginx; production, behind a host nginx, needs 2.
- **Source:** [webodm/settings.py](../../webodm/settings.py), [docker-compose.yml](../../docker-compose.yml), [app/tests/test_cors_settings.py](../../app/tests/test_cors_settings.py), [app/tests/test_task_write_access.py](../../app/tests/test_task_write_access.py).
- **Upgrade checks:** Run `app.tests.test_cors_settings` and `app.tests.test_task_write_access`. A request from an unlisted origin
  gets no `Access-Control-Allow-Origin`; no response carries
  `Access-Control-Allow-Credentials`. Check the cookie names if upstream moves to
  `CORS_ALLOWED_ORIGINS` (django-cors-headers 3.5 and later).
- **Upgrade disposition:** Unreviewed.

<a id="ux-10"></a>

### UX-10 — Plugin API: wait for every listener's reply

- **State:** Present (Release 1, found while checking WS0.1; issue #61).
- **What it does:** A plugin trigger, such as the task action buttons, now delivers one
  reply per listener. A listener whose dependencies fail to load, or that throws, still
  replies (with nothing) and logs the error; the other listeners still run.
- **Why:** Upstream removed the reply listener right after the first reply of any trigger.
  A plugin that loads a bundle before replying (the CKAN "Publish to CKAN" button) lost to
  one that replies at once (Guided GCPs), so the CKAN button was missing on the first task
  opened after a page load. A reply for one row could also end another row's wait.
- **How:** Upstream file `app/static/app/js/classes/plugins/ApiFactory.js`. Fork regions,
  both marked: the trigger counts the listeners when it fires and removes its reply
  listener after that many replies with its own placeholder; the dependency branch has a
  `.catch` that replies `undefined`, and the plain-callback branch a `try`/`catch` that
  does the same; the reply counter is decremented in a `finally`, so a trigger callback
  that throws does not keep the reply listener.
- **Source:** [app/static/app/js/classes/plugins/ApiFactory.js](../../app/static/app/js/classes/plugins/ApiFactory.js), [app/static/app/js/classes/plugins/tests/ApiFactory.test.js](../../app/static/app/js/classes/plugins/tests/ApiFactory.test.js).
- **Upgrade checks:** Run the ApiFactory Jest test. With Guided GCPs and CKAN enabled,
  open a completed task right after loading the dashboard: both buttons appear.
- **Upgrade disposition:** Unreviewed.

<a id="ux-11"></a>

### UX-11 — Processing-node API: default node flag

- **State:** Present (Release 1, WS0.4, issue #64).
- **What it does:** Each node in `/api/processingnodes/` carries `default`, true for the
  registered ClusterODX: the node `WO_CLUSTERODM_URL` names, by hostname and port. New
  tasks start on it (UX-04 region 2).
- **Why:** Audit finding setup-3; see UX-04. Will asked on 2026-12-04 that new tasks start
  on the registered ClusterODX.
- **How:** Upstream file `app/api/processingnodes.py`. Fork region: `is_primary_clusterodm_node`
  added to the `nodeodm.models` import, and a `default` method field on
  `ProcessingNodeSerializer`. The rule is the fork's existing `is_primary_clusterodm_node`
  in `nodeodm/models.py`.
- **Source:** [app/api/processingnodes.py](../../app/api/processingnodes.py), [nodeodm/models.py](../../nodeodm/models.py), [app/tests/test_default_node.py](../../app/tests/test_default_node.py).
- **Upgrade checks:** Run `app.tests.test_default_node`. The node list still includes
  `default` after an upstream change to the serializer.
- **Upgrade disposition:** Unreviewed.

### UX-12 — Contours and object detection only for signed-in users

- **State:** Present (Release 1, WS0.1, issue #61).
- **What it does:** The contours and object-detection plugins serve their scripts only to
  signed-in users, so signed-out visitors of a public task's map do not see either tool.
  Their API routes refuse signed-out callers (UX-02, SIGNED_IN level).
- **Why:** Audit finding SEC-8: both tools start server jobs, and a public task let anyone
  start them. Will decided on 2026-12-04 that they need sign-in.
- **How:** Upstream files `coreplugins/contours/plugin.py` and `coreplugins/objdetect/plugin.py`.
  Fork region in each: a `serve_public_assets(self, request)` override, the upstream plugin
  hook for this, returning `request.user.is_authenticated`. Plugin scripts are included on
  every page, so signed-out pages get a 404 for those two script files.
- **Source:** [coreplugins/contours/plugin.py](../../coreplugins/contours/plugin.py), [coreplugins/objdetect/plugin.py](../../coreplugins/objdetect/plugin.py), [app/api/task_write_access.py](../../app/api/task_write_access.py), [app/tests/test_task_write_access.py](../../app/tests/test_task_write_access.py).
- **Upgrade checks:** Run `app.tests.test_task_write_access` and the `ws01` group of
  `scripts/ux-audit/checks.py`. Keep the override if upstream reworks either plugin.
- **Upgrade disposition:** Unreviewed.

### UX-13 — Public pages in a frame render as for a signed-out visitor

- **State:** Present (Release 1, WS0.3, issue #63).
- **What it does:** A public map requested inside a frame (`Sec-Fetch-Dest: iframe`) gets
  the permissions a signed-out visitor would, so it offers no edit controls there, even to
  the task's editors.
- **Why:** Will allowed the DSO CKAN portal to frame the public map and 3D pages
  (2026-12-04). CKAN is on the same site as WebODM, so an editor's session cookie reaches
  the framed page. This is also the condition for showing the Share embed code again.
- **How:** Upstream file `app/views/public.py`. Fork region: one import and two calls, in
  `handle_map`, that pass `page_user(request)` instead of `request.user` to
  `get_permissions`. The rule lives in the fork module `app/views/framed.py`.
- **Source:** [app/views/public.py](../../app/views/public.py), [app/views/framed.py](../../app/views/framed.py), [app/tests/test_framed_public_pages.py](../../app/tests/test_framed_public_pages.py), [setup.sh](../../setup.sh).
- **Upgrade checks:** Run `app.tests.test_framed_public_pages`. If upstream adds a public
  view that passes the viewer's permissions, route it through `page_user` too.
- **Upgrade disposition:** Unreviewed.

### UX-14 — Host names from a setting

- **State:** Present (Release 1, WS0.1, issue #61).
- **What it does:** `ALLOWED_HOSTS` comes from `WO_ALLOWED_HOSTS` (comma-separated). Unset
  means `*`, as upstream. Production lists `webodm.tacc.utexas.edu`, `localhost` and
  `127.0.0.1`; requests with any other `Host` get 400.
- **Why:** Audit finding SEC-10; Will chose to fix it in Release 1 (2026-12-04).
- **How:** Upstream file `webodm/settings.py`: the `ALLOWED_HOSTS` line, marked
  `Fork (UX-14, SEC-10)`. `docker-compose.yml` passes the variable to the web and worker
  containers.
- **Source:** [webodm/settings.py](../../webodm/settings.py), [docker-compose.yml](../../docker-compose.yml), [app/tests/test_cors_settings.py](../../app/tests/test_cors_settings.py).
- **Upgrade checks:** Run `app.tests.test_cors_settings`. Keep the line if upstream changes
  its `ALLOWED_HOSTS` default.
- **Upgrade disposition:** Unreviewed.

<a id="ux-17"></a>

### UX-17 — Task list item: failed splat run chip

- **State:** Present (Release 2, WS1.7). Part of the UX-03 umbrella; kept apart because it
  also touches a fork API and a fork stylesheet.
- **What it does:** When the newest splat training run of a task failed, the task card shows
  an error-styled chip, "Splat training failed", until the user dismisses it. Dismissal is
  stored in the browser's `localStorage`, one key per run id, so it survives a reload but is
  per browser.
- **Why:** Audit finding view-5: a failed run disappeared from the card as soon as it
  stopped being active.
- **How:** Upstream file. In `TaskListItem.jsx`: the `SplatFailure` import, the
  `splatFailedRun` state, three lines in `probeSplatRun`, the `splatFailedChip()` method and
  one call next to `splatRunChip()`, each marked `Fork (UX-17, view-5)`. The storage lives in
  the fork module `classes/SplatFailure.js`; the styles are in `css/TaskListItem.scss` and
  the `--wo-error*` properties in `app/static/app/css/fork.css`. The poll
  (`GET .../splats/runs?active=1`, fork code in `app/api/splats.py`) returns `failed_run`.
- **Source:** [app/static/app/js/components/TaskListItem.jsx](../../app/static/app/js/components/TaskListItem.jsx), [app/static/app/js/classes/SplatFailure.js](../../app/static/app/js/classes/SplatFailure.js), [app/api/splats.py](../../app/api/splats.py), [app/static/app/js/components/tests/TaskListItem.test.jsx](../../app/static/app/js/components/tests/TaskListItem.test.jsx).
- **Upgrade checks:** After a failed run, the chip appears next to the task name; its X hides
  it and a reload keeps it hidden (`TaskListItem.test.jsx`, "failed splat run").
- **Upgrade disposition:** Unreviewed.

<a id="ux-18"></a>

### UX-18 — Edit task form: no-usable-nodes message

- **State:** Present (Release 2, WS1.3). Part of the UX-04 umbrella; kept apart because the
  call site is a separate change.
- **What it does:** When the node list has no usable node, the form's error area tells the
  researcher "Your account cannot reach a processing node yet", gives the DSO support address
  (`dso@tacc.utexas.edu`) and lists the nodes WebODM tried. The administrator's steps
  (Object Permissions, CAN VIEW PROCESSING NODE) are kept in a "For administrators" fold-out.
- **Why:** Audit finding setup-9: researchers were told to open Administration, Processing
  Nodes, Object Permissions, which they cannot do.
- **How:** Upstream file. In `EditTaskForm.jsx`: the `noNodesMessage` import, and the body of
  `noProcessingNodesError` replaced by one call, each marked `Fork (UX-18, setup-9)`. The text
  is built, and the node labels and URLs escaped, in the fork module
  `classes/NoNodesMessage.js`; the fold-out styling is in `app/static/app/css/fork.css`.
- **Source:** [app/static/app/js/components/EditTaskForm.jsx](../../app/static/app/js/components/EditTaskForm.jsx), [app/static/app/js/classes/NoNodesMessage.js](../../app/static/app/js/classes/NoNodesMessage.js), [app/static/app/js/classes/tests/NoNodesMessage.test.js](../../app/static/app/js/classes/tests/NoNodesMessage.test.js), [app/static/app/js/components/tests/EditTaskForm.test.jsx](../../app/static/app/js/components/tests/EditTaskForm.test.jsx).
- **Upgrade checks:** With an empty node list the error area shows the support message and a
  collapsed "For administrators" section (`EditTaskForm.test.jsx`, "no usable node"). If
  upstream rewrites the error area, keep the call to `noNodesMessage`.
- **Upgrade disposition:** Unreviewed.

<a id="ux-19"></a>

### UX-19 — Project list item: phone labels and the task count

- **State:** Present (Release 2, WS1.8).
- **What it does:** On phones, the upload button says "Images" and the folder button says
  "Folders" instead of showing an icon alone, and the Import button keeps its label. The task
  link says "1 Task" for one task and "N Tasks" otherwise.
- **Why:** Audit finding wait-5: the phone layout dropped the button names, and "1 Tasks" read
  wrong.
- **How:** Upstream file. In `ProjectListItem.jsx`: a `visible-xs-inline` label next to the two
  upload buttons, the `hidden-xs` class removed from the Import label, and a singular string for
  the task count, each marked `Fork (UX-19, wait-5)`.
- **Source:** [app/static/app/js/components/ProjectListItem.jsx](../../app/static/app/js/components/ProjectListItem.jsx), [app/static/app/js/components/tests/ProjectListItem.test.jsx](../../app/static/app/js/components/tests/ProjectListItem.test.jsx).
- **Upgrade checks:** Run the `ProjectListItem` Jest suite ("phone layout and task count") and
  `checks.py ws18` (wait-5 on a phone).
- **Upgrade disposition:** Unreviewed.

<a id="ux-20"></a>

### UX-20 — Map view: map type buttons and missing-type fallback

- **State:** Present (Release 2, WS1.4).
- **What it does:** (1) Surface and Terrain have different icons, short names ("Surface",
  "Terrain") that stay visible on narrow screens, and tooltips that say DSM and DTM. (2) A
  link that asks for a map type the task does not have (`?t=dsm`) falls back to the automatic
  choice and shows a dismissible notice.
- **Why:** Findings view-12 (one icon for both, labels hidden below `md`) and view-8 (a missing
  view type falls back silently).
- **How:** Upstream file `MapView.jsx`. Fork regions, each marked `Fork (UX-20, ...)`: the button
  list comes from `mapTypeButtons()` in the fork module `classes/MapTypes.js`; the button label
  `<span>` lost `hidden-sm hidden-xs`; the constructor calls `missingMapType()` and builds the notice
  (`missingMapNotice`); the auto-choice test reads the local `selectedMapType` instead of
  `props.selectedMapType`; `<ViewNotice>` renders inside `.map-container`.
- **Source:** [app/static/app/js/MapView.jsx](../../app/static/app/js/MapView.jsx), [app/static/app/js/classes/MapTypes.js](../../app/static/app/js/classes/MapTypes.js), [app/static/app/js/components/ViewNotice.jsx](../../app/static/app/js/components/ViewNotice.jsx), [app/static/app/js/tests/MapView.test.jsx](../../app/static/app/js/tests/MapView.test.jsx), [app/static/app/css/fork.css](../../app/static/app/css/fork.css) (WS1.4 block).
- **Upgrade checks:** Run the MapView, MapTypes and ViewNotice Jest tests and `checks.py ws14`. If
  upstream adds a map type or changes the selector, update `MapTypes.js`.
- **Upgrade disposition:** Unreviewed.

<a id="ux-21"></a>

### UX-21 — 3D view: missing textured model and load failures

- **State:** Present (Release 2, WS1.4); the sidebar and Downloads calls added in Release 3 (WS2.2).
- **What it does:** (0) The 3D view's sidebar and render canvas have button roles, names and
  key handling (UX-43), and a Downloads button sits in the action buttons (UX-44). (1) A task without a textured model shows a disabled "Textured model: not
  produced" option, and a `?t=mesh` or `?t=splats` link to a view the task lacks shows a notice
  over the 3D view. (2) A point cloud whose `ept.json` cannot be read, or a textured model that
  fails to load (glTF or OBJ), shows a message instead of a blank canvas or a crashed view.
- **Why:** Findings view-8 (#48) and view-14. Potree never calls back when `ept.json` is
  unreadable, and the mesh error was an `Error` object passed to React.
- **How:** Upstream file `ModelView.jsx`. Fork regions, each marked `Fork (UX-21, ...)`: a
  `notice` state; `pointCloudSource` reads `ept.json` with `$.getJSON` before calling Potree and
  reports `loading_failed` on failure; the caller shows `pointCloudFailureMessage()` for that
  type; after the point cloud loads, `missingModelNotice()` sets the notice; the glTF error and the
  OBJ/MTL loaders (new error callbacks) use `texturedModelFailureMessage()`; a disabled
  `mesh-missing` entry in `modelTypeButtons`; `<ViewNotice>` in the render area. Wording is in the
  fork module `classes/ModelLoadMessages.js`. WS2.2 adds, in the `loadGUI` callback, one call
  `watchSidebar(...)` from `classes/PotreeSidebar.js` (and its stop call in
  `componentWillUnmount`), marked `Fork (UX-43, view-6)`, and `<DownloadsPanel>` in the action
  buttons, marked `Fork (UX-44, view-9)`. `ViewNotice` now shows again when its text changes.
- **Source:** [app/static/app/js/ModelView.jsx](../../app/static/app/js/ModelView.jsx), [app/static/app/js/classes/ModelLoadMessages.js](../../app/static/app/js/classes/ModelLoadMessages.js), [app/static/app/js/components/ViewNotice.jsx](../../app/static/app/js/components/ViewNotice.jsx), [app/static/app/js/classes/tests/ModelLoadMessages.test.js](../../app/static/app/js/classes/tests/ModelLoadMessages.test.js), [app/static/app/css/fork.css](../../app/static/app/css/fork.css) (WS1.4 block).
- **Upgrade checks:** Run `checks.py ws14` (missing mesh, broken point cloud, failed mesh). There
  is no Jest test for ModelView itself (it needs THREE and Potree). If upstream
  changes `pointCloudSource` or the loaders, keep the failure paths.
- **Upgrade disposition:** Unreviewed.

<a id="ux-22"></a>

### UX-22 — HPC access status page

- **State:** Present (Release 2, WS1.5).
- **What it does:** `/hpc-access/` tells a signed-in user, in plain language, whether their
  account is ready to run WebODM jobs on Lonestar6: a checklist of TACC sign-in, job access on
  each system and allocation, each with a state in words ("Ready", "Needs action", "Couldn't
  check"). A missing system offers the same one-click "Set up HPC access" as the dashboard
  banner. "Check again" forces a re-check. An account that does not use TACC sign-in is told so
  and pointed to support. The page uses only the existing `/api/tapis/hpc-access/` and
  `/api/tas/allocations/` endpoints.
- **Why:** Audit finding nav-2: the "HPC access" sidebar entry led to the dashboard, where the
  banner shows nothing when access works.
- **How:** Fork-owned: `app/views/fork_hpc_access.py`, `app/templates/app/fork_hpc_access.html`,
  `app/static/app/js/HpcAccessStatus.jsx` (mounts itself on `[data-hpc-access-status]`) and a
  "WS1.5 — HPC access page" block in `app/static/app/css/fork.css`. Upstream call sites, each
  marked `Fork (UX-22, nav-2)`: one `url()` line and one import in `app/urls.py`, and one
  `HpcAccessStatus` entry in `webpack.config.js`. In Release 2 (recover-6) the backend codes
  `ok` and `already_ready` count as ready everywhere (`HpcAccess.isReadyCode`), so a ready
  account never reads "Could not confirm HPC access"; `HpcAccessBanner.jsx` takes an optional
  `onRestart` prop that adds a Restart button after a successful setup.
- **Source:** [app/views/fork_hpc_access.py](../../app/views/fork_hpc_access.py), [app/templates/app/fork_hpc_access.html](../../app/templates/app/fork_hpc_access.html), [app/static/app/js/HpcAccessStatus.jsx](../../app/static/app/js/HpcAccessStatus.jsx), [app/urls.py](../../app/urls.py), [webpack.config.js](../../webpack.config.js), [app/tests/test_nav_system_pages.py](../../app/tests/test_nav_system_pages.py), [app/static/app/js/components/tests/HpcAccessStatus.test.jsx](../../app/static/app/js/components/tests/HpcAccessStatus.test.jsx)., [app/static/app/js/classes/tests/HpcAccess.test.js](../../app/static/app/js/classes/tests/HpcAccess.test.js)
- **Upgrade checks:** Run `app.tests.test_nav_system_pages` ("HpcAccessPage") and the
  `HpcAccessStatus` Jest test. Keep the `HpcAccessStatus` webpack entry and the `url()` line
  when merging upstream's `urls.py` and `webpack.config.js`.
- **Upgrade disposition:** Unreviewed.

<a id="ux-24"></a>

### UX-24 — Navigation: staff-only Processing Nodes, hidden Embeddings, Help and HPC access

- **State:** Present (Release 2, WS1.5).
- **What it does:** The Processing Nodes menu entry and the node pages (`/processingnode/<id>/`)
  are for staff; others get a 403. The Embeddings menu entry shows only to superusers, who are
  the only users its pages admit. The sidebar gains "HPC access" (the HPC access page, UX-22)
  and "Help" (the About page's help
  section, or the user guide once `USER_GUIDE_URL` is set).
- **Why:** Audit finding nav-2: researchers saw a node list with a ClusterODM queue count that
  is not the Lonestar6 queue, and an Embeddings entry that answered 403.
- **How:** Fork module `app/fork_nav.py` (rules and constants) with template tags in
  `app/templatetags/fork_nav.py`. Upstream files: `app/templatetags/plugins.py`
  (`get_plugins_main_menus` takes the context and calls `visible_main_menus`),
  `app/templates/app/logged_in_base.html` (the staff condition on Processing Nodes, the two
  new entries), and `app/views/app.py` (`processing_node` raises `PermissionDenied` for
  non-staff, plus one import), each marked `Fork (UX-24, nav-2)`. Model permissions and the
  processing-node API are unchanged: researchers keep `view_processingnode`, which the task
  wizard needs to list usable nodes.
- **Source:** [app/fork_nav.py](../../app/fork_nav.py), [app/templatetags/fork_nav.py](../../app/templatetags/fork_nav.py), [app/templatetags/plugins.py](../../app/templatetags/plugins.py), [app/templates/app/logged_in_base.html](../../app/templates/app/logged_in_base.html), [app/views/app.py](../../app/views/app.py), [app/tests/test_nav_system_pages.py](../../app/tests/test_nav_system_pages.py).
- **Upgrade checks:** Run `app.tests.test_nav_system_pages`. A researcher's sidebar has no
  Processing Nodes and no Embeddings, and the new-task wizard still lists nodes. If upstream
  changes the `get_plugins_main_menus` signature, keep the `request` argument.
- **Upgrade disposition:** Unreviewed.

<a id="ux-25"></a>

### UX-25 — Error pages that say what to do

- **State:** Present (Release 2, WS1.5).
- **What it does:** A signed-in user who gets a 403 or 404 sees a page with the sidebar that
  says to ask the owner to share the project, with links to the Dashboard and DSO support
  (`dso@tacc.utexas.edu`). Signed-out visitors get the upstream 404 and a plain 403. The 500
  page says to try again and email DSO support instead of pointing at the server logs.
- **Why:** Audit finding nav-4: a colleague's map link without access said "Are you sure the
  address is correct?", and the pages dropped the sidebar.
- **How:** Fork module `app/views/fork_errors.py`, fork templates `error_signed_in.html` and
  `403.html`. Upstream files: `webodm/urls.py` (two `handler` lines at the end; Django reads
  them from the root URLconf, so the `handler404` already in `app/urls.py` was never called)
  and `app/templates/app/500.html` (one sentence), each marked `Fork (UX-25, nav-4)`. The 500
  page keeps no sidebar, since the failure may be in the code that builds it. Since WS2.3 the
  sentence takes the address from `fork_nav.SUPPORT_EMAIL` through the `fork_about` tag
  (UX-48) instead of repeating it.
- **Source:** [app/views/fork_errors.py](../../app/views/fork_errors.py), [app/templates/app/error_signed_in.html](../../app/templates/app/error_signed_in.html), [app/templates/app/403.html](../../app/templates/app/403.html), [app/templates/app/500.html](../../app/templates/app/500.html), [webodm/urls.py](../../webodm/urls.py), [app/tests/test_nav_system_pages.py](../../app/tests/test_nav_system_pages.py).
- **Upgrade checks:** Run `app.tests.test_nav_system_pages`. As a user without access, open
  `/map/project/<id>/` and see the message with the sidebar.
- **Upgrade disposition:** Unreviewed.

<a id="ux-26"></a>

### UX-26 — Project list item: "Hide" for a shared project

- **State:** Present (Release 2, WS1.5).
- **What it does:** On a project shared with the user, the link that only hides the project
  from their dashboard is labelled "Hide" instead of "Delete".
- **Why:** Audit finding nav-5.
- **How:** Upstream file. In `ProjectListItem.jsx`, the label of the `fa-eye-slash` link
  (`!canEdit && !data.owned`), marked `Fork (UX-26, nav-5)`. The confirmation text already
  said the project is hidden, not deleted.
- **Source:** [app/static/app/js/components/ProjectListItem.jsx](../../app/static/app/js/components/ProjectListItem.jsx), [app/static/app/js/components/tests/ProjectListItem.test.jsx](../../app/static/app/js/components/tests/ProjectListItem.test.jsx).
- **Upgrade checks:** Run the `ProjectListItem` Jest suite ("shared project").
- **Upgrade disposition:** Unreviewed.

<a id="ux-27"></a>

### UX-27 — About page: TACC/DSO identity, help and source links

- **State:** Present (Release 2, WS1.5).
- **What it does:** The About page says who runs this WebODM, links to the fork's source
  (`https://github.com/In-For-Disaster-Analytics/WebODM`), and has a "Help and support"
  section (`#help`): the DSO support address, the TACC help pages, the Lonestar6 user guide,
  TACC allocations and the ODM options reference. The user guide link appears once
  `USER_GUIDE_URL` in `app/fork_nav.py` is set.
- **Why:** Audit finding nav-7: the page was upstream WebODM only.
- **How:** Fork template `app/templates/app/fork_about.html`, included once from the upstream
  `about.html` (marked `Fork (UX-27, nav-7)`); styles in `fork.css` under "WS1.5".
- **Source:** [app/templates/app/fork_about.html](../../app/templates/app/fork_about.html), [app/templates/app/about.html](../../app/templates/app/about.html), [app/tests/test_nav_system_pages.py](../../app/tests/test_nav_system_pages.py).
- **Upgrade checks:** Run `app.tests.test_nav_system_pages` ("TestAboutPage").
- **Upgrade disposition:** Unreviewed.

<a id="ux-28"></a>

### UX-28 — Guided GCP workspace: 404 without access

- **State:** Present (Release 2, WS1.5).
- **What it does:** `/plugins/guidedgcp/task/<id>/` answers 404 to a signed-in user without
  access to the task's project. It was a 500.
- **Why:** Audit finding nav-4: `check_project_perms` raises a DRF `NotFound`, which only DRF
  views turn into a response.
- **How:** Fork plugin. In `coreplugins/guidedgcp/plugin.py` the workspace view checks
  `has_perm('view_project')` and raises `Http404`, marked `Fork (UX-28, nav-4)`.
- **Source:** [coreplugins/guidedgcp/plugin.py](../../coreplugins/guidedgcp/plugin.py), [coreplugins/guidedgcp/tests_api.py](../../coreplugins/guidedgcp/tests_api.py).
- **Upgrade checks:** Run the Guided GCP tests ("without access").
- **Upgrade disposition:** Unreviewed.

<a id="ux-29"></a>

### UX-29 — Task status display: progress, freshness, phones

- **State:** Present (Release 2, WS1.8). Part of the UX-03 umbrella (region 4); kept apart
  because the display is a new fork component.
- **What it does:** The status label of a task row shows the % as text and a progress bar
  with `role="progressbar"`, `aria-valuenow` and a name. A polite live region announces
  status changes. A row that still refreshes says "Updated 2 min ago"; after two failed
  refreshes, or when the last good refresh is over a minute old, it says "Not updating.
  Last updated ..." and announces it. On phones (576 px and below) the label keeps a short
  status word ("Processing", "Failed", "Waiting") plus the %. The component takes optional
  `extraLines` and `secondary` props, for the Lonestar6 job lifecycle work (queue,
  submitted-at, "Cancel requested", "needs Tapis login") to plug into.
- **Why:** Audit findings wait-2 (progress was a pale fill with no text or ARIA), wait-4
  (a row looked live when it was stale) and wait-5 (an icon only on phones).
- **How:** Upstream file `TaskListItem.jsx`, each change marked `Fork (UX-29, ...)`: the
  `TaskStatus` import; `lastUpdated` and `refreshFailures` state, set in `refresh()`;
  `getStatusLabel` now returns `<TaskStatus>`; the progress is passed only while it is real;
  and the empty `statusExtraLines()` and `statusSecondary()` methods, which are the plug-in
  points. The component is `components/TaskStatus.jsx`. Its text sits in a wrapper div so
  upstream's `.status-label > span {display: none}` phone rule in `css/TaskListItem.scss`
  does not hide it; that file is unchanged. Styles are in `fork.css` under "WS1.8".
- **Source:** [app/static/app/js/components/TaskStatus.jsx](../../app/static/app/js/components/TaskStatus.jsx), [app/static/app/js/components/TaskListItem.jsx](../../app/static/app/js/components/TaskListItem.jsx), [app/static/app/css/fork.css](../../app/static/app/css/fork.css), [app/static/app/js/components/tests/TaskStatus.test.jsx](../../app/static/app/js/components/tests/TaskStatus.test.jsx), [app/static/app/js/components/tests/TaskListItem.test.jsx](../../app/static/app/js/components/tests/TaskListItem.test.jsx).
- **Upgrade checks:** If upstream changes `getStatusLabel` or the status label markup,
  re-point the call. `TaskStatus.test.jsx`, the "status (WS1.8)" tests in
  `TaskListItem.test.jsx` and browser check group `ws18`.
- **Upgrade disposition:** Unreviewed.

<a id="ux-30"></a>

### UX-30 — Task row: Task ID once, advice below the details

- **State:** Present (Release 2, WS1.8). Part of the UX-03 umbrella (region 4).
- **What it does:** The expanded row lists Task ID once, with the copy link. The failure
  advice, and the HPC access box in it, sits below the task details in normal flow instead
  of beside them.
- **Why:** Audit finding recover-8: the box was squeezed beside, and on narrow screens over,
  the details, and Task ID was listed twice.
- **How:** Upstream file `TaskListItem.jsx`: the second Task ID row is removed, replaced by
  a `Fork (UX-30, recover-8)` comment. `fork.css` ("WS1.8") sets `clear: both` and
  `width: 100%` on `.expanded-panel .task-failure-advice`. The same commit closes two
  unclosed rules in `fork.css` (WS1.3 and WS1.4 blocks), which had swallowed the later rules
  in the browser.
- **Source:** [app/static/app/js/components/TaskListItem.jsx](../../app/static/app/js/components/TaskListItem.jsx), [app/static/app/css/fork.css](../../app/static/app/css/fork.css).
- **Upgrade checks:** Browser check group `ws18` ("recover-8"), and the "lists Task ID once"
  test in `TaskListItem.test.jsx`.
- **Upgrade disposition:** Unreviewed.

### UX-31 — Node task id shown only to users who can change the task

- **State:** Present (Maintenance: node request handling).
- **What it does:** `TaskSerializer` returns the processing node's task id (`uuid`), the
  one of the parent version (`parent_task_uuid`) and `resume_info.checkpoint_uuid` only to
  users who can change the task's project. Everyone else, anonymous visitors of a public
  task included, gets `""` (the value of a task with no node task yet). The task panel
  already hides the "Processing UUID" row when the value is empty.
- **Why:** Maintenance, 2026-12-04: the node task id is a working detail for the people who
  run the task.
- **How:** Upstream file `app/api/tasks.py`: `to_representation` on `TaskSerializer`
  (marked `fork (UX-31)`) and a `context={'request': request}` argument on every
  `TaskSerializer(...)` call. `app/views/public.py` passes the request the same way. The
  rule lives in the fork module `app/api/task_node_ids.py`. A serializer built without a
  request returns empty ids. The same ids are removed from `last_error` and the console
  output for those users. A request may set `uuid` only to `""` or to its current value
  (`validate_uuid`), and tasks cannot be sorted by the id fields.
- **Source:** [app/api/tasks.py](../../app/api/tasks.py), [app/api/task_node_ids.py](../../app/api/task_node_ids.py), [app/views/public.py](../../app/views/public.py), [app/tests/test_task_node_ids.py](../../app/tests/test_task_node_ids.py).
- **Upgrade checks:** Run `app.tests.test_task_node_ids`. A new place that serializes a
  task must pass the request in the serializer context.
- **Upgrade disposition:** Unreviewed.

### UX-32 — Requests to a Tapis-backed node: hold, not fail

- **State:** Present (Maintenance: node request handling).
- **What it does:** For tasks on a Tapis-backed node (the primary ClusterODM URL, or a node
  that advertises `tapis-allocation`):
  - A poll, output, download, cancel, remove or restart that the node declines (401, 403,
    or a 404 that is not an unknown-task answer), or that fails with a 5xx or a network
    error, never sets FAILED. A declined request leaves a notice for the task's editors
    and the status as it is. 5xx and network errors are retried at the next tick.
  - A submit, restart or resume with no usable Tapis session sets
    `Task.needs_tapis_login` and keeps the status. A submit goes ahead by itself after the
    user signs in; a restart or resume is tried again by the user.
  - A cancel sets CANCELED only when the node answers success, or when there is no node
    task. Otherwise `Task.cancel_requested_at` is set, the task row shows "Cancel not
    confirmed", and the cancel is sent again at most once a minute. The cancel is not
    carried on `pending_action`.
  - A remove deletes the WebODM record only when the node confirms it or says it has no
    such task.
  - "No such task" is a 404 whose body says so, or an answer whose `error` says so
    ("no task table entry", "invalid route"); ClusterODX answers an unknown task on its
    cancel and remove routes with HTTP 200 and such an `error`.
  - The download has no token-less retry after the real tokens.
  - Nodes that are not Tapis-backed behave as before.
- **Why:** Maintenance, 2026-12-04: a request that was not accepted should not change what
  the task says it is.
- **How:** New fields `Task.cancel_requested_at` and `Task.needs_tapis_login`
  (migration `0065_task_node_request_states`). Upstream file `app/models/task.py`: small
  call sites in `process()` marked `Fork (UX-32)` (submit, cancel, restart, resume,
  remove, the resend step, the poll, one `except`). The rules live in the fork module
  `app/services/node_requests.py`. The wrapper changes are in `nodeodm/jwt_node_wrapper.py`
  (a fork file) and `nodeodm/node_requests.py`. `nodeodm/models.py` (upstream) changes in
  `api_client`, `_task_handle` and the resume answer. The serializer adds the read-only
  `node_notice`. The UI is `app/static/app/js/classes/TaskNodeRequests.js`, with a call
  site in `TaskListItem.jsx`. Release 2 (WS0.5): `classify_create_failure` and
  `CreateFailure` in `nodeodm/node_requests.py` class a failed create (task/new) as a
  connection failure, a definite rejection, a retryable refusal or an unknown outcome. A 200
  answer with an `error` is classed by its text; `request_never_sent` counts only a request
  that never reached the node (connect timeout, connection not made, certificate not
  verified) as a connection failure; both wrapper create paths
  (`create_task` and `create_task_from_path`) raise `CreateFailure`, a plain `Exception`, so
  the task loop handles a failed create as before until it reads the class. Cancel and
  remove answers still pass through as they are; a cancel counts as confirmed only for
  `success: true`. `ProcessingNode.get_task_info_with_raw` (upstream `nodeodm/models.py`)
  and the wrapper task handle's `raw_info` give the raw `/info` answer, because pyodx
  `TaskInfo` drops the node's `tapisStatus`, `tapisStatusAt`, `cancel` and `cancelReason`.
- **Source:** [app/models/task.py](../../app/models/task.py), [app/services/node_requests.py](../../app/services/node_requests.py), [nodeodm/node_requests.py](../../nodeodm/node_requests.py), [nodeodm/jwt_node_wrapper.py](../../nodeodm/jwt_node_wrapper.py), [nodeodm/models.py](../../nodeodm/models.py), [app/migrations/0065_task_node_request_states.py](../../app/migrations/0065_task_node_request_states.py), [app/static/app/js/classes/TaskNodeRequests.js](../../app/static/app/js/classes/TaskNodeRequests.js), [app/tests/test_node_requests.py](../../app/tests/test_node_requests.py), [nodeodm/test_node_requests.py](../../nodeodm/test_node_requests.py).
- **Upgrade checks:** Run `app.tests.test_node_requests`, `app.tests.test_task_versions`,
  `python -m unittest nodeodm.test_node_requests` and the Jest suites `TaskNodeRequests`
  and `TaskListItem`. Check that a new `pending_action` branch in `Task.process` keeps the
  status when the node does not answer.
- **Upgrade disposition:** Unreviewed.

### UX-33 — Service header on server-side node calls

- **State:** Present (Maintenance: node request handling).
- **What it does:** Worker calls to the node that `CLUSTERODM_URL` names (poll, output,
  download, cancel, remove, restart and the task-job read) send the header
  `X-ODX-Service: <value>`. The value is the setting `CLUSTERODX_SERVICE_SECRET`, read from
  `WO_CLUSTERODX_SERVICE_SECRET`. Empty means the header is not sent. The value is only
  placed in a header, never in a URL, a body or a log line. Sent to the configured
  ClusterODX only, over https only, and those requests do not follow redirects. The
  resume check, which web requests trigger, does not send it.
- **Why:** Maintenance, 2026-12-04: WebODM identifies its own worker calls to the
  configured node.
- **How:** Upstream files `webodm/settings.py` (one setting, marked `Fork (UX-33)`) and
  `docker-compose.yml` (the variable passed to the worker container only). The header
  logic is `service_headers(primary=..., scheme=...)` in `nodeodm/node_requests.py` (both
  arguments required), used by `nodeodm/jwt_node_wrapper.py` and one call site in
  `nodeodm/models.py`.
- **Source:** [webodm/settings.py](../../webodm/settings.py), [docker-compose.yml](../../docker-compose.yml), [nodeodm/node_requests.py](../../nodeodm/node_requests.py), [nodeodm/models.py](../../nodeodm/models.py), [app/tests/test_node_requests.py](../../app/tests/test_node_requests.py).
- **Upgrade checks:** Run `app.tests.test_node_requests` (`ServiceHeaderTests`). A new
  worker call to the node should send `service_headers(...)` and not follow redirects.
- **Upgrade disposition:** Unreviewed.

### UX-34 — Task lifecycle fields

- **State:** Present (Release 2, WS0.5). The task lifecycle behaviour that uses the new
  fields is behind `WO_TASK_LIFECYCLE_V2` (UX-35), except the write discipline and the
  REMOVE guard.
- **What it does:** Adds `Task.tapis_job_id` (the Tapis job of the task's run, once known)
  `Task.create_attempts` (how many times creating the task on the node was tried) and
  `Task.create_unconfirmed_at` (when a create got no usable answer, so a job may exist), all
  nullable, and `SplatRun.make_active` (whether a new splat version becomes the active one,
  default true; WS1.7).
- **Why:** Release 2 plan, WS0.5 and WS1.7: the task row shows the Lonestar6 job and its
  state, create retries are bounded, and a splat re-run can leave the current version active.
- **How:** Upstream file `app/models/task.py`: three fields marked `Fork (UX-34)`. The fork
  model `app/models/splat_run.py` gets `make_active`. Migration `0066_task_lifecycle` adds
  the four columns and keeps a database default of `true` on `make_active`, so rows
  written by the previous release still insert. The fork module `app/services/tapis_jobs.py`
  stores the job ID (written once, with `update_fields`), maps the Tapis status the node
  reports to display states (FINISHED, CANCELLED and FAILED are final; BLOCKED is active; an
  unknown status keeps its text; no status field means "status not available"), caches it
  for `WO_TASK_STATUS_TTL_SECONDS`, and counts create attempts under a row lock. It reads
  only the node's answers and never calls Tapis. Write discipline in `process()` (applies with
  the flag off too): each save writes only the columns that step changed, through
  `Task.save_worker_fields()` (row lock, `update_fields`, and `pending_action` cleared only
  if it still holds the action being handled), so a cancel or remove set through the API
  during a tick is kept and a task removed during a tick is not written back.
  `extract_assets_and_complete` saves every column except `Task.REQUEST_FIELDS`; `compact()`
  no longer saves (the caller does). A cancel found on a task that already completed is
  dropped and the results are kept. With `WO_TASK_LIFECYCLE_V2` on (WP8): the poll
  (`node_requests.poll_task_info`) records the Tapis status from the raw `/info` answer,
  keeps the job ID, queue and submit time from `/tapis` (asked at most every 30 s while
  any is unknown), and marks the status stale on a failed read; a pending cancel is settled
  by `node_requests.advance_cancel` from the node's cancel answer and the status (confirmed
  or Tapis CANCELLED → canceled; Tapis FAILED → canceled with a note; Tapis FINISHED →
  normal completion; failed, declined, unknown → stays requested and is sent again);
  `cancel_view` gives the cancel state for display (requested, declined, failed, or not
  confirmed after `WO_TASK_CANCEL_BOUND_MINUTES`). Restart and resume forget the cached
  status of the old job. With the flag off nothing changes. Task API (upstream
  `app/api/tasks.py`, marked `Fork (UX-34)`): `set_pending_action` reads the row under
  `select_for_update` and answers 409 to any other action while a REMOVE is pending (not
  flag-gated: it stops a request from replacing a pending removal). With the flag on, POST
  `/resume/` runs the same node check as GET `/resume/` (`resume_check`, one cache key) and
  answers 409 with the node's reason when the task is not resumable; the GET answer then
  carries `gated`, and the row's "Resume Processing" is disabled with the reason. A task PATCH
  (`TaskSerializer.update`, not flag-gated) saves only the columns the request sets, so it
  cannot write back a status, pending cancel, job ID or submission hold the worker wrote meanwhile.
  With the flag on, for tasks on a Tapis-backed node (WP9 to WP11; plain nodes keep upstream
  behaviour): a failed create is handled by its class (UX-32). A request that never reached
  the node fails the task at once; a definite rejection fails it with the reason; a refusal
  made before any submission (the concurrency limit, no nodes, busy) is tried again up to
  `WO_TASK_CREATE_MAX_ATTEMPTS` times, at least `WO_TASK_CREATE_RETRY_SECONDS` apart,
  counted in `Task.create_attempts`; any other outcome (a server error, a read timeout, a
  dropped connection, no usable answer) sets `Task.create_unconfirmed_at` and the task is
  never submitted again by the loop, and a restart of it is dropped. A cancel of such a task
  is kept as "Cancel requested". An offline node no longer clears a queued task's node task
  or fails a running one: the task is held, and a queued task is submitted again only when
  the node reported Tapis status `NOT_FOUND`. A poll answered with an error is held, with the
  cached status marked stale, instead of failing the task. A refused `rerun-from` restart
  keeps the node task and the options and shows the reason. A restart, a resume and the
  outage resubmit clear `tapis_job_id`, `create_attempts` and `create_unconfirmed_at`.
  The UNCONFIRMED hold is kept with the flag off. Staff clear (flag on or off): POST
  `/api/projects/{project}/tasks/{task}/staff_clear/` with `confirm=true`, `is_staff` only,
  holding the worker's task lock while it writes (409 while a tick processes the task),
  ends a held task (unconfirmed submission, cancel not confirmed within the bound, node not
  answering) as CANCELED with "Canceled by staff…", resets the hold and the attempts, sends
  nothing to the node, and writes one Django admin log entry (`node_requests.staff_clear`).
- **Source:** [app/models/task.py](../../app/models/task.py), [app/models/splat_run.py](../../app/models/splat_run.py), [app/migrations/0066_task_lifecycle.py](../../app/migrations/0066_task_lifecycle.py), [app/services/tapis_jobs.py](../../app/services/tapis_jobs.py), [app/tests/test_task_lifecycle_schema.py](../../app/tests/test_task_lifecycle_schema.py), [app/tests/test_tapis_jobs.py](../../app/tests/test_tapis_jobs.py), [app/tests/test_task_process_writes.py](../../app/tests/test_task_process_writes.py), [app/services/node_requests.py](../../app/services/node_requests.py), [app/tests/test_task_cancel_lifecycle.py](../../app/tests/test_task_cancel_lifecycle.py), [app/tests/test_task_lifecycle_api.py](../../app/tests/test_task_lifecycle_api.py), [app/tests/test_task_create_and_outage.py](../../app/tests/test_task_create_and_outage.py), [app/tests/test_task_staff_clear.py](../../app/tests/test_task_staff_clear.py)
- **Upgrade checks:** Run `app.tests.test_task_lifecycle_schema`, `app.tests.test_tapis_jobs`,
  `app.tests.test_task_process_writes`, `app.tests.test_task_create_and_outage` and
  `app.tests.test_task_staff_clear`. When merging upstream's `process()`, every `self.save()`
  there must become a `save_worker_fields(...)` call again; a plain `save()` brings back lost cancels. The migration number may
  collide with upstream's at upgrade time; renumber per UPGRADE-01.
- **Upgrade disposition:** Unreviewed.

### UX-35 — Task lifecycle settings

- **State:** Present (Release 2, WS0.5 and WS0.6). The flag is off by default.
- **What it does:** `WO_TASK_LIFECYCLE_V2` (default `NO`; `YES`, `TRUE`, `1` or `ON` turn
  it on) switches on the task lifecycle behaviour. `WO_TASK_CANCEL_BOUND_MINUTES` (15),
  `WO_TASK_CREATE_MAX_ATTEMPTS` (5), `WO_TASK_CREATE_RETRY_SECONDS` (60) and
  `WO_TASK_STATUS_TTL_SECONDS` (600) set its limits. A value that is not a positive integer
  falls back to the default.
- **Why:** Release 2 plan, WS0.5 and WS0.6: the new behaviour ships off and is turned on
  after the processing node supports it.
- **How:** Upstream file `webodm/settings.py`: one block marked `Fork (UX-35)`.
  `docker-compose.yml` passes the five variables to the webapp and the worker (both read
  them), marked `Fork (UX-35)`; `.env.sample` lists them.
- **Source:** [webodm/settings.py](../../webodm/settings.py), [docker-compose.yml](../../docker-compose.yml), [.env.sample](../../.env.sample), [app/tests/test_task_lifecycle_schema.py](../../app/tests/test_task_lifecycle_schema.py)
- **Upgrade checks:** Keep the block when merging upstream's `settings.py`, and the five
  variables in both `environment` lists of `docker-compose.yml`; run
  `app.tests.test_task_lifecycle_schema`.
- **Upgrade disposition:** Unreviewed.

### UX-36 — Lonestar6 run state in the task row, and completion notice

- **State:** Present (Release 2, WS0.6). Shows only when the task data carries the run
  state, which the server sends only with `WO_TASK_LIFECYCLE_V2` on and to users who may see
  job IDs; otherwise the row is unchanged.
- **What it does:** Under the task status, one line gives the Lonestar6 run state in words
  (for example "Lonestar6: waiting in the queue"), "Last known: <status> at <time>." when the
  last read failed, or "Lonestar6 reported: <status>. Still checking." for a status it does not
  know. Below it: the queue, the submit time and the Lonestar6 job ID, each only when present.
  While a cancel is requested, the run line is left out for active states so it does not
  contradict "Cancel requested". When a task the user has on screen reaches a final state while
  the user is on another tab or window, the tab title says so, and a browser notification is
  shown if the user had already allowed notifications (it never asks).
- **Why:** Audit findings wait-1 and wait-3: the row showed "Queued" or "Running" for the
  WebODM side only, with no word on the Lonestar6 job.
- **How:** Fork-only `components/TaskRunStatus.jsx` and `classes/TaskNotices.js`. Upstream
  `TaskListItem.jsx`: the two imports, `statusExtraLines()` and `statusSecondary()` (the UX-29
  hooks, now filled) and one `TaskNotices.statusChanged` call in `refresh()`, marked
  `Fork (UX-36)`. `TaskStatus.jsx`: a comment only. Server side, upstream `app/api/tasks.py`
  (marked `Fork (UX-36)`): `TaskSerializer` excludes the columns `tapis_job_id`,
  `create_attempts` and `create_unconfirmed_at` and, only when `WO_TASK_LIFECYCLE_V2` is on and the user may change the
  project, `add_tapis_fields` (in the fork module `app/api/task_node_ids.py`) adds
  `tapis_job_id` (when stored) and, from the status cache, `tapis_status`, `tapis_status_at`,
  `tapis_queue`, `tapis_submitted_at`, `tapis_last_checked_at`, `tapis_state` and
  `tapis_stale`. The status keys are absent, not null, when there is no cache entry or the
  node reports no status. No node call is made. With the flag off the task JSON has none of
  these keys. With the flag on, every viewer also gets `cancel_state` (requested, declined,
  failed or not_confirmed) and `cancel_reason` (node IDs removed for users who cannot see
  them) while a cancel is pending (`add_cancel_state`); the row then shows "Sign in to finish
  cancel" or "Cancel did not go through: <reason>. Retrying." instead of "Cancel requested",
  and "Could not confirm that the job stopped." after the bound. Staff (`is_staff`) also get
  `staff_clear`, the reason a task is held for them or null (`add_staff_clear`), and the row's
  menu then offers "Mark canceled (staff)" with a confirmation that asks them to check the job
  in Tapis first (`TaskCancel.staffClearConfirmText`); the post sends `confirm`.
- **Source:** [app/static/app/js/components/TaskRunStatus.jsx](../../app/static/app/js/components/TaskRunStatus.jsx), [app/static/app/js/classes/TaskNotices.js](../../app/static/app/js/classes/TaskNotices.js), [app/static/app/js/components/TaskListItem.jsx](../../app/static/app/js/components/TaskListItem.jsx), [app/static/app/js/components/tests/TaskRunStatus.test.jsx](../../app/static/app/js/components/tests/TaskRunStatus.test.jsx), [app/static/app/js/classes/tests/TaskNotices.test.js](../../app/static/app/js/classes/tests/TaskNotices.test.js), [app/api/task_node_ids.py](../../app/api/task_node_ids.py), [app/api/tasks.py](../../app/api/tasks.py), [app/tests/test_task_tapis_fields.py](../../app/tests/test_task_tapis_fields.py)
- **Upgrade checks:** Run the Jest suites `TaskRunStatus`, `TaskNotices` and `TaskListItem`, and
  `app.tests.test_task_tapis_fields`. Keep `tapis_job_id`, `create_attempts` and
  `create_unconfirmed_at` in the serializer's `exclude` when merging upstream's `TaskSerializer`.
  If upstream rewrites the status area of `TaskListItem`, re-point the two methods and the one
  call.
- **Upgrade disposition:** Unreviewed.

<a id="ux-37"></a>

### UX-37 — Task versions: head, badge and settings diff

- **State:** Present (Release 3, WS2.1).
- **What it does:** A version group shows its newest finished version as the head, not its
  newest version, so a queued or failed v3 no longer hides v2's finished map (a group with
  no finished version keeps the newest as head; hidden versions are still polled and flagged
  by the status dot). The version badge reads "v2" (the parent's name is its tooltip). A
  "What changed" link on each version made from another lists the options and the compute
  settings (`tapis-*`, `max-concurrency`) that differ from its parent. The task menu's
  "Duplicate" (an unlinked copy) reads "Copy as new task"; "New version" stays in the Edit
  wizard.
- **Why:** Audit findings iterate-5 (GitHub issue #43) and iterate-6.
- **How:** Fork modules: `classes/TaskVersions.js` (head rule), `classes/TaskVersionDiff.js`,
  `components/TaskVersionDiff.jsx`, `components/TaskVersionGroup.jsx`. Upstream file
  `TaskListItem.jsx`: the badge text and the menu label, each marked `Fork (UX-37)`. No API
  change: the diff reads `options` of tasks already in the list. Styles: `fork.css` ("WS2.1").
- **Source:** [app/static/app/js/classes/TaskVersions.js](../../app/static/app/js/classes/TaskVersions.js), [app/static/app/js/classes/TaskVersionDiff.js](../../app/static/app/js/classes/TaskVersionDiff.js), [app/static/app/js/components/TaskVersionGroup.jsx](../../app/static/app/js/components/TaskVersionGroup.jsx), [app/static/app/js/components/TaskVersionDiff.jsx](../../app/static/app/js/components/TaskVersionDiff.jsx), [app/static/app/js/components/TaskListItem.jsx](../../app/static/app/js/components/TaskListItem.jsx).
- **Upgrade checks:** Jest `TaskVersions`, `TaskVersionDiff`, `TaskVersionGroup`,
  `TaskList.integration`, `TaskListItem` tests; browser check group `ws21` (versions).
- **Upgrade disposition:** Unreviewed.

<a id="ux-38"></a>

### UX-38 — Task creation: keep the wizard on failure; staged imports use the wizard

- **State:** Present (Release 3, WS2.1).
- **What it does:** (1) When creating a task fails, the new-task panel stays open with the
  selected files and the wizard's choices, the progress bar stops, and a message above the
  panel says so; Start works again. The panel now closes only once the task exists.
  (2) A task staged from the server import browser ("Process Images") no longer starts
  with default options: "Choose settings and start" opens the new-task wizard (including
  the Compute step), saves its answers on the staged task, then commits it.
- **Why:** Audit findings setup-8 and setup-10.
- **How:** Upstream `ProjectListItem.jsx`: `handleTaskSaved` keeps `editing` until the create
  answers, returns a promise, and a new `handleTaskCreateFailed` replaces `handleTaskCanceled`
  on the two failure paths. Upstream `NewTaskPanel.jsx`: `onSave` results are returned and
  `leaveBusyOnFailure`. Upstream `ImportTaskPanel.jsx`: the staged panel's button and one
  branch rendering the fork component `StagedTaskSettings.jsx`; `handleStartStagedTask`
  returns its request. All marked `Fork (UX-38)`. `TaskWizard.handleSubmit` leaves its
  Loading state when the promise fails.
- **Source:** [app/static/app/js/components/ProjectListItem.jsx](../../app/static/app/js/components/ProjectListItem.jsx), [app/static/app/js/components/NewTaskPanel.jsx](../../app/static/app/js/components/NewTaskPanel.jsx), [app/static/app/js/components/ImportTaskPanel.jsx](../../app/static/app/js/components/ImportTaskPanel.jsx), [app/static/app/js/components/StagedTaskSettings.jsx](../../app/static/app/js/components/StagedTaskSettings.jsx).
- **Upgrade checks:** Jest `ProjectListItem` ("creating a task"), `NewTaskPanel`,
  `ImportTaskPanel`, `StagedTaskSettings`; browser check `ws21_failed_create`. The staged
  import path is covered by Jest only.
- **Upgrade disposition:** Unreviewed.

<a id="ux-39"></a>

### UX-39 — Task wizard: collapsed header, allocation wording and reasons, Review

- **State:** Present (Release 3, WS2.1).
- **What it does:** After step 1 the map, Name and Node are hidden (still mounted) and one
  line shows the name, image count and node, with "Change". Next says why it is off ("Choose a
  TACC allocation to continue", no output ticked, no allocation). The allocation is called
  "TACC allocation" everywhere (Edit's messages said "TAS"); Review shows an Allocation row
  labelled as the Compute step does, `max-concurrency`, and "Keep this tab open until the
  upload finishes". The "safer first try" run-time line is hidden once the run time is already
  that long.
- **Why:** Audit findings setup-6, setup-8, setup-10 and three Release 2 QA items.
- **How:** Fork modules `components/WizardSummary.jsx`, `classes/WizardGates.js`;
  `TaskWizard.jsx`, `ComputePlanStep.jsx`, `ComputeRecommender.js` (fork files) use them.
  Upstream `EditTaskForm.jsx`: two message strings. Styles: `fork.css` ("WS2.1").
- **Source:** [app/static/app/js/components/TaskWizard.jsx](../../app/static/app/js/components/TaskWizard.jsx), [app/static/app/js/components/WizardSummary.jsx](../../app/static/app/js/components/WizardSummary.jsx), [app/static/app/js/classes/WizardGates.js](../../app/static/app/js/classes/WizardGates.js), [app/static/app/js/components/EditTaskForm.jsx](../../app/static/app/js/components/EditTaskForm.jsx).
- **Upgrade checks:** Jest `TaskWizard` ("wizard and versions"), `WizardGates`, `WizardSummary`,
  `ComputeRecommender`, `ComputePlanStep`; browser check groups `ws21` and `ws02` (the
  double-click guard).
- **Upgrade disposition:** Unreviewed.

<a id="ux-41"></a>

### UX-41 — Buttons for javascript:void links (all pages)

- **State:** Present (Release 3, WS2.2).
- **What it does:** Every `<a href="javascript:...">` on a page gets `role="button"`, and an
  `aria-label` taken from its title or icon when it has no text. Space and Enter activate it. It
  also covers links added later.
- **Why:** Audit finding A11Y-3: about 81 such links acted as unnamed buttons, and upstream
  writes them in many files (some owned by other workstreams).
- **How:** Upstream file `main.jsx`: one import and one call in the ready handler, marked
  `Fork (UX-41, A11Y-3)`. The logic is in the fork module `classes/A11yControls.js`
  (delegated keydown handler plus a `MutationObserver` for added nodes).
- **Source:** [app/static/app/js/classes/A11yControls.js](../../app/static/app/js/classes/A11yControls.js), [app/static/app/js/main.jsx](../../app/static/app/js/main.jsx), [app/static/app/js/classes/tests/A11yControls.test.js](../../app/static/app/js/classes/tests/A11yControls.test.js).
- **Upgrade checks:** Run the A11yControls Jest tests. Keep the two lines in `main.jsx`. If
  upstream stops using `javascript:` links the module is harmless; drop it then.
- **Upgrade disposition:** Unreviewed.

<a id="ux-42"></a>

### UX-42 — Map: one "Add data" menu and a top-left analysis toolbar

- **State:** Present (Release 3, WS2.2).
- **What it does:** One "+" button with a menu ("Overlay file", "Map layer from a web
  address", and a note that files can be dropped on the map) replaces the two separate add
  buttons in the top-right corner. The measure, contours, object detection and crop controls move
  to a toolbar in the top-left corner.
- **Why:** Audit finding view-7: up to ten controls were stacked top-right and three paths
  added data.
- **How:** Upstream file `Map.jsx` (see UX-07 region 4): two calls after the upstream controls
  are created. The upstream "add overlay" and "add map layer" controls stay in the page, hidden
  by `fork.css`; the menu clicks their buttons, so drop handling, DXF import and the temporary layer
  dialog are unchanged. Plugin controls move into the toolbar by selector
  (`TOOL_SELECTORS` in `classes/MapTools.js`) as they appear.
- **Source:** [app/static/app/js/classes/MapTools.js](../../app/static/app/js/classes/MapTools.js), [app/static/app/js/classes/tests/MapTools.test.js](../../app/static/app/js/classes/tests/MapTools.test.js), [app/static/app/css/fork.css](../../app/static/app/css/fork.css) (WS2.2 block).
- **Upgrade checks:** Run the MapTools tests and `checks.py ws22`. If a plugin renames its
  control class, update `TOOL_SELECTORS`; if upstream renames the two add buttons, update
  `ADD_OVERLAY_BUTTON` and `ADD_LAYER_BUTTON`.
- **Upgrade disposition:** Unreviewed.

<a id="ux-43"></a>

### UX-43 — 3D view: sidebar buttons, names and keyboard

- **State:** Present (Release 3, WS2.2).
- **What it does:** Potree's sidebar headings, tool pictures and quick buttons get button
  roles, names, tab stops and Enter/Space handling; headings report `aria-expanded`; unlabelled
  inputs get names; the render canvas's tab index above zero is reset to 0 and the canvas is labelled.
- **Why:** Audit finding view-6: the sidebar, and the fork's Terrain panel inside it, could not
  be reached from the keyboard. The vendored Potree build is not edited.
- **How:** Upstream file `ModelView.jsx` (see UX-21): one call in the `loadGUI` callback and one
  stop call on unmount, marked `Fork (UX-43, view-6)`. The logic is in the fork module
  `classes/PotreeSidebar.js`, which watches the sidebar with a `MutationObserver` as Potree adds
  content.
- **Source:** [app/static/app/js/classes/PotreeSidebar.js](../../app/static/app/js/classes/PotreeSidebar.js), [app/static/app/js/classes/tests/PotreeSidebar.test.js](../../app/static/app/js/classes/tests/PotreeSidebar.test.js).
- **Upgrade checks:** Run the PotreeSidebar tests and `checks.py ws22` (axe on the sidebar, Tab to
  a heading and press Space). After a Potree update, re-check the selectors at the top of the module.
- **Upgrade disposition:** Unreviewed.

<a id="ux-44"></a>

### UX-44 — Downloads panel on the map and in the 3D view

- **State:** Present (Release 3, WS2.2). GitHub issue #41.
- **What it does:** A "Downloads" button opens a list of every output grouped as maps and
  elevation, 3D models, reports and data, and everything. Outputs the task made have a link and a
  size; outputs it did not make say "Not produced" and, where known, what to change.
- **Why:** Audit finding view-9 and issue #41: downloads were hard to find, had no sizes, and
  outputs that were not made vanished from the list.
- **How:** Upstream files `Map.jsx` (single task) and `ModelView.jsx`: one `<DownloadsPanel>` line
  each, marked `Fork (UX-44, view-9)`. Sizes come from a one-byte `Range` read of the existing
  download URL (the total in `Content-Range`), so no API field was added. Only single-file
  outputs are sized: the ZIP downloads are zipped from a folder on every request, and a HEAD
  request is no cheaper (the server reads the whole file and gunicorn sends it), so the list
  never requests them. Backup and, for a cropped task, the all-outputs ZIP follow the same
  rule as the existing menu.
- **Source:** [app/static/app/js/components/DownloadsPanel.jsx](../../app/static/app/js/components/DownloadsPanel.jsx), [app/static/app/js/classes/DownloadsList.js](../../app/static/app/js/classes/DownloadsList.js), [app/static/app/js/classes/tests/DownloadsList.test.js](../../app/static/app/js/classes/tests/DownloadsList.test.js), [app/static/app/js/components/tests/DownloadsPanel.test.jsx](../../app/static/app/js/components/tests/DownloadsPanel.test.jsx).
- **Upgrade checks:** Run the two Jest suites and `checks.py ws22`. If `AssetDownloads.js` gains or
  renames an asset, add it to `GROUPS` in `DownloadsList.js`.
- **Upgrade disposition:** Unreviewed.

<a id="ux-45"></a>

### UX-45 — Map: scale bar, legend and snapshot contents

- **State:** Present (Release 3, WS2.2).
- **What it does:** The 2D map shows a scale bar (metric or imperial, following the unit
  selector) and a legend with the colour ramp and end values of each visible elevation or
  plant-health layer. The snapshot keeps the scale bar, legend and attribution, drops the map
  buttons, and no longer leaves its button spinning when the image cannot be made.
- **Why:** Audit finding view-11.
- **How:** Upstream file `Map.jsx` (see UX-07 region 5): one call and its removal. Upstream file
  `coreplugins/snapshot/public/main.js`: `takeScreenshot` and `registerApiActionButton` take an
  optional `keep` function for map controls; the map's ignore list no longer names the whole
  control container; a failure handler resets the button. Marked `Fork (UX-45, view-11)`. The legend
  and scale code is in the fork module `classes/MapLegend.js`.
- **Source:** [app/static/app/js/classes/MapLegend.js](../../app/static/app/js/classes/MapLegend.js), [coreplugins/snapshot/public/main.js](../../coreplugins/snapshot/public/main.js), [app/static/app/js/classes/tests/MapLegend.test.js](../../app/static/app/js/classes/tests/MapLegend.test.js).
- **Upgrade checks:** Run the MapLegend tests and `checks.py ws22`. The snapshot plugin has no
  Jest tests: take a snapshot of a map with a surface layer and check the legend and scale bar are in it.
  Keep the three `keep` edits when merging the plugin.
- **Upgrade disposition:** Unreviewed.

<a id="ux-46"></a>

### UX-46 — Share links: the map view and the CKAN record

- **State:** Present (Release 3, WS2.3, share-5).
- **What it does:** The link in the Share popup on a map ends in `#map=zoom/lat/lng`, the view
  on screen when the popup opened, and the map opens at that view when it loads with such a
  hash (a malformed hash is ignored). A task with a CKAN record also shows a "Published
  dataset" link in the popup. The map hands the popup only a few task fields, without
  `ckan_url`, so the popup reads the task API once (a GET any viewer may make) when the field
  is missing. The embed code (hidden, UX-01) never carries the view. The 3D
  view's link is unchanged: it has no hash.
- **Why:** Audit finding share-5: a link kept only the map type, and never pointed to the
  CKAN record although `ckan_url` is in the task API.
- **How:** Fork-only `classes/ShareView.js` (reading, writing and applying the hash; web-link
  check). Upstream files, each change marked `Fork (UX-46)`: `Map.jsx` (one import, one
  `applyViewHash` call after the first `fitBounds`, one `getViewHash` prop on `ShareButton`),
  `ShareButton.jsx` (passes `getViewHash` on), `SharePopup.jsx` (see UX-01). Style: the
  `/* WS2.3 */` block in `fork.css`. No server change; who may share is untouched.
- **Source:** [app/static/app/js/classes/ShareView.js](../../app/static/app/js/classes/ShareView.js), [app/static/app/js/components/Map.jsx](../../app/static/app/js/components/Map.jsx), [app/static/app/js/components/ShareButton.jsx](../../app/static/app/js/components/ShareButton.jsx), [app/static/app/js/components/SharePopup.jsx](../../app/static/app/js/components/SharePopup.jsx), [app/static/app/js/classes/tests/ShareView.test.js](../../app/static/app/js/classes/tests/ShareView.test.js), [app/static/app/js/components/tests/SharePopup.test.jsx](../../app/static/app/js/components/tests/SharePopup.test.jsx)
- **Upgrade checks:** Run the Jest suites `ShareView` and `SharePopup`. Open a map, zoom,
  open Share and copy the link: it ends in `#map=`. Open it in a new tab: the map opens at
  that view. If upstream adds its own hash handling to the map, drop `applyViewHash`.
- **Upgrade disposition:** Unreviewed.

<a id="ux-47"></a>

### UX-47 — Publishing and plugin dialogs: CKAN, Upstream, Embeddings

- **State:** Present (Release 3, WS2.3, share-3, share-4, nav-3).
- **What it does:**
  - *CKAN publish.* "Confirm & Publish" is enabled only when the agent's latest reply is the
    "record is ready" message; while the agent still asks something it stays disabled, and the
    reply field is off once the record is ready. After a page reload, a publish that is still
    running shows as "Publishing to CKAN…" on the button, and the dialog opens on its
    progress. Failed requests read as plain sentences, not as status texts.
  - *Upstream map control.* The control shows a gear icon and the word "Sensors", with an
    accessible name. The panel has a close button. "Change instance" asks first, because the
    setup is shared by everyone on the project.
  - *CKAN and Embeddings dialogs.* They use the core `FormDialog` modal (`role="dialog"`,
    focus kept inside, Esc closes) and the themed `btn-primary` and `btn-secondary` buttons,
    not `btn-success`, `btn-warning` or `btn-default`.
- **Why:** Audit findings share-3, share-4 and nav-3. The plugin dialogs were hand-made boxes
  with no dialog role, focus trap or Esc, and unthemed buttons.
- **How:** The plugins are fork-only (`coreplugins/ckan`, `upstream`, `embeddings`); their
  rules sit in fork modules that the bundles import through the `webodm` alias:
  `classes/CkanPublish.js` (ready test, Confirm rule, plain errors, and the ready text, which
  must equal `READY_TO_CONFIRM` in `coreplugins/ckan/api_views.py`) and
  `classes/UpstreamSettings.js`. The committed bundles in each plugin's `public/build/` are
  rebuilt. Upstream file `FormDialog.jsx`: `role="dialog"` and `aria-label` on the modal
  element, marked `Fork (UX-47, nav-3)`. The server is unchanged: it still blocks messages
  at the approval pause, takes the publish lock and requires `make_public` for a private
  task. The client gate does not replace those checks.
- **Source:** [app/static/app/js/classes/CkanPublish.js](../../app/static/app/js/classes/CkanPublish.js), [app/static/app/js/classes/UpstreamSettings.js](../../app/static/app/js/classes/UpstreamSettings.js), [app/static/app/js/components/FormDialog.jsx](../../app/static/app/js/components/FormDialog.jsx), [coreplugins/ckan/public/CKANPublishPanel.jsx](../../coreplugins/ckan/public/CKANPublishPanel.jsx), [coreplugins/upstream/public/app.jsx](../../coreplugins/upstream/public/app.jsx), [coreplugins/upstream/public/app.scss](../../coreplugins/upstream/public/app.scss), [coreplugins/embeddings/public/EmbeddingsPanel.jsx](../../coreplugins/embeddings/public/EmbeddingsPanel.jsx), [app/static/app/js/classes/tests/CkanPublish.test.js](../../app/static/app/js/classes/tests/CkanPublish.test.js), [app/static/app/js/classes/tests/UpstreamSettings.test.js](../../app/static/app/js/classes/tests/UpstreamSettings.test.js), [app/static/app/js/components/tests/CKANPublishPanel.test.jsx](../../app/static/app/js/components/tests/CKANPublishPanel.test.jsx), [app/static/app/js/components/tests/EmbeddingsPanel.test.jsx](../../app/static/app/js/components/tests/EmbeddingsPanel.test.jsx), [app/static/app/js/components/tests/FormDialog.test.jsx](../../app/static/app/js/components/tests/FormDialog.test.jsx)
- **Upgrade checks:** Run the Jest suites `CkanPublish`, `CKANPublishPanel`,
  `UpstreamSettings`, `EmbeddingsPanel` and `FormDialog`, and rebuild the three plugins. If
  the agent's "ready" message changes in `api_views.py`, change `READY_TO_CONFIRM` in
  `CkanPublish.js` too, or Confirm stays disabled. If upstream gives `FormDialog` a role,
  drop the fork attributes.
- **Upgrade disposition:** Unreviewed.

<a id="ux-48"></a>

### UX-48 — One support address constant

- **State:** Present (Release 3, WS2.3).
- **What it does:** The support address is written once for Python and templates
  (`SUPPORT_EMAIL` in `app/fork_nav.py`) and once for JavaScript (`classes/Support.js`).
  `FailureAdvice.js` still exports `SUPPORT_EMAIL`, from there. The 500 page reads it through
  the `fork_about` tag. The wording of the pages is unchanged.
- **Why:** The address was repeated across fork JavaScript, Python and templates (a Release 2
  QA finding).
- **How:** Fork files `NoNodesMessage.js`, `FailureAdvice.js`, `HpcAccessStatus.jsx` import the
  JS constant. Upstream template `app/templates/app/500.html` (see UX-25). Tests keep their
  expected strings.
- **Source:** [app/fork_nav.py](../../app/fork_nav.py), [app/static/app/js/classes/Support.js](../../app/static/app/js/classes/Support.js), [app/templates/app/500.html](../../app/templates/app/500.html)
- **Upgrade checks:** Run `app.tests.test_nav_system_pages` and the Jest suites
  `FailureAdvice`, `NoNodesMessage` and `HpcAccessStatus`. Change the address in the two
  constants only.
- **Upgrade disposition:** Unreviewed.

<a id="ux-49"></a>

### UX-49 — Theme-derived `--wo-*` token block in the base template

- **State:** Present (Release 3, WS3.1 phases A and B).
- **What it does:** Every page that extends `app/base.html` gets one `:root` block of ten CSS
  custom properties taken from the Theme record: `--wo-text`, `--wo-bg`, `--wo-btn-primary`,
  `--wo-header-bg`, `--wo-header-text`, `--wo-border`, `--wo-panel`, `--wo-notice-success`,
  `--wo-notice-failed`, `--wo-dialog-warning`. Each value is written as `#rrggbb`. A stored
  value that is not a colour gives that field's model default; a missing `SETTINGS` or theme
  gives the model default and a logged warning. The fixed tokens (links, muted, danger,
  on-accent, focus, error, spacing and text scales, font) live in `fork.css`; no `--wo-*`
  name is defined in both places. Nothing reads the Theme tokens yet, so they change no look.
  Phase B also loads Roboto as the body face (`fork.css` `body{font-family:var(--wo-font)}`,
  Inter stays in the stack), turns `btn-danger` and `.theme-color-button-danger` to the fixed
  `--wo-danger`, sets `btn-primary`, `btn-success` and `btn-danger` text to `--wo-on-accent`,
  and makes `btn-secondary` an alias of the `btn-default` look. These all live in `fork.css`.
- **Why:** Audit finding STYLE-2 (no shared style variables); spec
  `docs/design/2026-12-05-theme-tokens.md`.
- **How:** Upstream file `app/templates/app/base.html`: one `<style>` with an `{% include %}`
  placed after the `{% endcache %}` of the `theme_css` block, not inside it, so a fallback
  value is never cached; marked `Fork (UX-49, STYLE-2)`. Phase B adds to the same file, in the
  `<head>` just before the `fork.css` link: a `<link rel="preload">` for
  `fonts/Roboto-normal-400-latin.woff2`, a `<link>` for `fonts/Roboto.css`, and `?v=r3` on the
  `fork.css`, `Roboto.css` and preload URLs (static files are not content-hashed, so a release
  changes the number; the font URLs inside `Roboto.css` carry the same `?v=r3`). Fork files: the tag
  `app/templatetags/wo_tokens.py`, the template `app/templates/app/wo_theme_tokens.css`, the
  pure helpers `app/theme_contrast.py`, and the token block in `app/static/app/css/fork.css`.
  `theme.css` is untouched.
- **Source:** [app/templates/app/base.html](../../app/templates/app/base.html), [app/templatetags/wo_tokens.py](../../app/templatetags/wo_tokens.py), [app/templates/app/wo_theme_tokens.css](../../app/templates/app/wo_theme_tokens.css), [app/theme_contrast.py](../../app/theme_contrast.py), [app/static/app/css/fork.css](../../app/static/app/css/fork.css), [app/tests/test_theme_render.py](../../app/tests/test_theme_render.py)
- **Upgrade checks:** The include is still after the `theme_css` `{% endcache %}`; the Roboto
  links and the `?v=` strings are still before `</head>` and `fork.css` is still last; the
  Roboto and Inter licence texts (`Roboto-OFL.txt`, `Inter-OFL.txt`) still sit next to the
  font files; bump `?v=` with each release that changes `fork.css` or the fonts; run
  `scripts/ux-audit/looks.py snap` before and after and `looks.py diff` to compare against
  the approved expected-differences list; run
  `app.tests.test_theme`, `app.tests.test_theme_render` and the Jest suite
  `ForkStylesheets` (one definition per token, every read defined, fallbacks, no `rem`).
- **Upgrade disposition:** Unreviewed.

<a id="ux-50"></a>

### UX-50 — Theme admin: contrast warning on save

- **State:** Present (Release 3, WS3.1 phase A).
- **What it does:** Saving a Theme in the admin shows one warning for each text/background
  pair that renders and is below 4.5:1 (primary on secondary, white on button primary, header
  text on header background, primary on highlight, success and failed). The save is never
  blocked. Tertiary, Button Default and Button Danger are not checked.
- **Why:** Audit finding STYLE-1: five Theme colour pairs failed 4.5:1 and nothing in the form
  said so.
- **How:** Upstream file `app/admin.py`: the `ThemeAdmin.save_model` override (about 4 lines)
  and one import, each marked `Fork (UX-50, STYLE-1)`. The maths is in the fork module
  `app/theme_contrast.py`.
- **Source:** [app/admin.py](../../app/admin.py), [app/theme_contrast.py](../../app/theme_contrast.py), [app/tests/test_theme.py](../../app/tests/test_theme.py), [app/tests/test_theme_contrast.py](../../app/tests/test_theme_contrast.py)
- **Upgrade checks:** Run `app.tests.test_theme` (`TestThemeAdminWarning`) and
  `app.tests.test_theme_contrast`. If upstream adds its own `ThemeAdmin.save_model`, call
  `super()` first and keep the loop.
- **Upgrade disposition:** Unreviewed.

<a id="ux-51"></a>

### UX-51 — A node that stopped reporting on a task

- **State:** Present (2026-12-05, after the task lifecycle watch found a timed-out Lonestar6 job
  shown as running for hours).
- **What it does:** With `WO_TASK_LIFECYCLE_V2` on, for a queued or running task on a
  Tapis-backed node:
  - once the node has not reported on a task that has a node task for 10 minutes, the task's
    editors get `node_silent_since` on the task API (detail and list) and the task row says
    "Not reporting since <time>", with a longer text naming the support address; a task being
    removed shows nothing;
  - the task is then polled at most once a minute, and the failed poll is logged at most once
    an hour (the first failure is logged at once); other connection errors, such as a restart
    the node did not answer, are logged every time;
  - a restart, a resume or a re-queue after an outage starts a new job, so it ends the silence
    (`forget_job_status`), as a report from the node does;
  - a FAILED answer for a task whose cancel is pending ends it as CANCELED, with "Canceled (the
    job had already stopped with an error): <node error>", as a Tapis FAILED already did. The
    node's last output is still added to the task console. Decided 2026-12-05 after review:
    the owner asked for the cancel and the job had already stopped, so CANCELED with the error
    text is kept over FAILED.
  The task is still held, never failed, while the node does not report (UX-32, G4).
- **Why:** ClusterODX answered "no task table entry" for a task whose worker it had removed, and
  WebODM showed the task as running, with no sign to its owner and a log line every few seconds.
  ClusterODX now fails such tasks (fork be19c23); this covers the hour before that and nodes that
  do not.
- **How:** Fork modules: `app/services/node_requests.py` (`silent_since`, `slow_silent_poll`,
  `log_poll_failure`, `advance_cancel(node_failure=...)`), `app/api/task_node_ids.py`
  (`add_node_silent_since`), `app/static/app/js/classes/TaskNodeRequests.js` (`nodeSilent`).
  `poll_task_info` marks its connection errors `from_poll`, and `forget_job_status` clears the
  silence. Upstream files: `app/models/task.py` (the `NodeConnectionError` handler, 1 line, and
  the console line in the canceled-by-poll branch, 2 lines) and `app/api/tasks.py` (one import
  and one call), each marked `Fork (UX-51)`.
- **Source:** [app/services/node_requests.py](../../app/services/node_requests.py), [app/api/task_node_ids.py](../../app/api/task_node_ids.py), [app/api/tasks.py](../../app/api/tasks.py), [app/models/task.py](../../app/models/task.py), [app/static/app/js/classes/TaskNodeRequests.js](../../app/static/app/js/classes/TaskNodeRequests.js)
- **Upgrade checks:** Run `app.tests.test_task_create_and_outage` (`SilentNodeTests`),
  `app.tests.test_task_cancel_lifecycle`, `app.tests.test_task_tapis_fields`
  (`TestNodeSilentSince`) and the Jest `TaskNodeRequests.test.js`.
- **Upgrade disposition:** Unreviewed.

<a id="ux-52"></a>

### UX-52 — A task info answer with no image count

- **State:** Present (2026-12-06, after a timed-out Lonestar6 job stayed "running" although
  ClusterODX had failed its task).
- **What it does:** The JWT node wrapper fills a missing `imagesCount` with 0, as it already
  filled a missing `options` with `[]`, so the task info answer ClusterODX gives for a task it
  failed itself is read and the task fails with ClusterODX's message. An info answer pyodx still
  cannot read (a missing or wrong field) raises `NodeServerError` instead of a `KeyError`: with
  `WO_TASK_LIFECYCLE_V2` on, the task is then held as for any error answer (UX-32, UX-51: polled
  once a minute after 10 minutes, logged once an hour); with the flag off, an error answer fails
  the task, as before.
- **Why:** ClusterODX (fork be19c23) fails the tasks of a worker it removed with a minimal
  status that has no `imagesCount`. pyodx's `TaskInfo` requires it, so every poll raised
  `KeyError: 'imagesCount'` and logged a traceback every 5 s, and the task stayed running. The
  ClusterODX side is fixed separately (its design `2026-12-06-tapis-job-token-keeper.md`).
- **How:** Fork module `nodeodm/jwt_node_wrapper.py` (`_fetch_task_info`, `TaskWrapper.info`),
  each change marked `Fork (UX-52)`. No upstream file changed.
- **Source:** [nodeodm/jwt_node_wrapper.py](../../nodeodm/jwt_node_wrapper.py)
- **Upgrade checks:** Run `nodeodm.test_jwt_node_wrapper` and
  `app.tests.test_task_create_and_outage` (`UnreadableAnswerTests`).
- **Upgrade disposition:** Unreviewed.

<a id="ux-53"></a>

### UX-53 — The sign-in page

- **State:** Present (2026-12-07).
- **What it does:** The sign-in page (`/login/`) says what the service is ("WebODM at TACC"),
  names the four outputs, and says what someone needs first: a TACC account, with a link to
  request one, and time on Lonestar6. Someone without an allocation is told to contact the
  support address about collaborating, never to ask an allocation's owner. The button reads
  "Sign in with TACC" and uses the same sign-in link and `redirect_after` as before. The page
  links the user guide, its Getting started and Getting help pages, and the support address;
  with no guide set, only the address. An examples section, with an image and a public map link
  for each, appears when `SIGN_IN_EXAMPLES` lists some: two public tasks Will chose, with
  640x360 crops of their orthophoto thumbnails committed in `app/static/app/img/sign-in/`, so
  no thumbnail is rendered per visit. UX-54 changes the examples: each opens its viewer in a
  dialog, and Fire Training Grounds shows its 3D view. The view's "no sign-in
  client" and configuration errors are now shown, without a sign-in button; before, the page
  dropped them and showed a button with an empty client ID. Kept: an `error` parameter shown
  as escaped text, OAuth errors from the URL added as text only (SEC-1), and the single-user
  redirect. The page title is "Sign in". The HPC access page (UX-22) and the dashboard's
  HPC access banner use the same wording for a user with no allocation, and the failure advice
  for an allocation problem (UX-03) sends people to the support address instead of the
  allocation's owner.
- **Why:** The page said only "Login with Tapis" and linked Tapis documentation, so a new
  visitor could not tell what WebODM does or what access it needs. Will, 2026-12-07: people
  without an allocation contact the DSO team about collaborating.
- **How:** Fork template `app/templates/app/registration/login.html`, which now extends
  `base.html` directly (its own layout; `registration_base.html` is unchanged). The unused
  `app/templates/app/registration/tapis_login.html` is removed. Fork module `app/fork_nav.py`:
  `TACC_ACCOUNT_URL`, `SIGN_IN_EXAMPLES`, `guide_page()`, `sign_in_page()`; tag `fork_sign_in`
  in `app/templatetags/fork_nav.py`. Fork view `app/views/tapis_auth.py` passes the title. Styles
  in `app/static/app/css/fork.css` (`.fork-signin*`); the `fork.css` link in `base.html` moves to
  `?v=r4` (UX-49's cache-busting rule). `HpcAccessStatus.jsx` and
  `components/HpcAccessBanner.jsx`: the no-allocation text; `classes/FailureAdvice.js`: the
  allocation step; each marked `Fork (UX-53)`. Images: `app/static/app/img/sign-in/*.jpg`.
- **Source:** [app/templates/app/registration/login.html](../../app/templates/app/registration/login.html), [app/fork_nav.py](../../app/fork_nav.py), [app/templatetags/fork_nav.py](../../app/templatetags/fork_nav.py), [app/views/tapis_auth.py](../../app/views/tapis_auth.py), [app/static/app/css/fork.css](../../app/static/app/css/fork.css), [app/static/app/js/HpcAccessStatus.jsx](../../app/static/app/js/HpcAccessStatus.jsx), [app/static/app/js/components/HpcAccessBanner.jsx](../../app/static/app/js/components/HpcAccessBanner.jsx)
- **Upgrade checks:** Run `app.tests.test_sign_in_page`, `app.tests.test_tapis_login_redirect`
  and `app.tests.test_theme_render`; Jest `HpcAccessStatus.test.jsx`,
  `HpcAccessBanner.test.jsx` and `FailureAdvice.test.js`.
- **Upgrade disposition:** Unreviewed.

<a id="ux-54"></a>

### UX-54 — Sign-in examples open their viewer in a dialog

- **State:** Present (2026-12-07).
- **What it does:** Each example on the sign-in page opens the task's public viewer in a
  dialog on the page: C P Boner Road its map, Fire Training Grounds its 3D view. The card
  shows a still, the title and what it offers ("Explore the map", "Explore in 3D"). The
  dialog holds the viewer's iframe page (`/public/task/<id>/iframe/map/` or `.../iframe/3d/`)
  with an "Open full page" link and a Close button. The iframe is created on the click and
  removed when the dialog closes, so the sign-in page loads no viewer until someone asks for
  one. Focus goes back to the card on close. The script opens only this site's public task
  pages; any other `data-embed` or `href` is left to the plain link. A click with a modifier
  key, and any click without JavaScript, goes to the full public page as before. The Fire
  Training Grounds still is a 640x360 screenshot of its 3D view; the unused orthophoto still
  is removed.
- **Why:** Will, 2026-12-07: "make the Fire Training Grounds the 3d rendering. Can we make
  the two examples interactive on the landing page?"; he chose a dialog opened on click over
  viewers that load with the page.
- **How:** `SIGN_IN_EXAMPLES` in `app/fork_nav.py` gains `embed` (the iframe page) and `label`
  for each entry; `url` may be the public map or 3D page. Fork template
  `app/templates/app/registration/login.html`: the cards carry `data-embed`, `data-title` and
  `data-label`; a Bootstrap 3 modal `#fork-signin-viewer`; a script marked `Fork (UX-54)`,
  rendered only when there are examples. Styles in `app/static/app/css/fork.css`
  (`.fork-signin-example-*`, `.fork-signin-viewer*`); the `fork.css` link in `base.html` moves
  to `?v=r5`. Image `app/static/app/img/sign-in/fire-training-grounds-3d.jpg`. The public
  iframe pages are upstream's and unchanged; they are served with `X-Frame-Options:
  SAMEORIGIN`, which allows this same-site dialog.
- **Source:** [app/templates/app/registration/login.html](../../app/templates/app/registration/login.html), [app/fork_nav.py](../../app/fork_nav.py), [app/static/app/css/fork.css](../../app/static/app/css/fork.css)
- **Upgrade checks:** Run `app.tests.test_sign_in_page` and `app.tests.test_theme_render`.
  Then, signed out, open each example, check that its viewer loads in the dialog, close it,
  and check that the viewer's iframe is gone.
- **Upgrade disposition:** Unreviewed.

## Items requiring an explicit decision

1. **Tapis JWT trust:** local JWT claim decoding in the committed backend does not establish signature verification. Preserve the identity workflow while reviewing the trust boundary; this inventory is not a security audit.
2. **Dirty authentication adapter changes:** preserve and review existing uncommitted JWT wrapper/security work separately before any branch/merge operation.
3. **Automatic Tapis downloads:** discovery has real code, but `_schedule_image_download` is a logging placeholder. Do not confuse that path with working server-side image imports.
4. **Embeddings delivery boundary:** task embedding/labeling operations have implementations; global workspace/diagnostics, STAC actions, GeoJSON import and model training remain incomplete.
5. **CKAN visibility:** current publishing makes the task public. This is an intentional behavior to review and test, not just a link-format change.
6. **Version-bound code:** Django/psycopg2 timezone adaptation, JWT pins, old ODM option names and loader internals may be superseded upstream. Preserve requirements and data, not every line of implementation.
7. **Migration identities:** OAuth/preferences and CKAN changes coexist with renamed upstream compatibility migrations. Applied historical migrations must be reconciled as a graph, not copied by filename.
8. **External dependencies:** this repository’s history does not inventory custom code inside ClusterODM/ClusterODX, NodeODM/NodeODX, LS6 jobs, the DSO agent, Upstream, embeddings actors/database, or Label Studio auth. Their interface compatibility is in scope for upgrade checks; a complete inventory of those repositories is separate work.
9. **Historical operational artifacts:** `.env`, cookies, and certificate/key files appear in history. Their contents are deliberately omitted; they must not be treated as reusable configuration or required features.
10. **Historical versus new validation:** prior reconciliation notes record successful builds/migrations/tests, but this inventory runs documentation/evidence checks only. It does not certify the old or new stack at runtime.

## Evidence appendices

- [Complete commit ledger](2026-10-27-webodm-customization-commits.md): every selected commit, date, subject, changed paths and explicit/path-based catalog cross-references.
- [Machine-readable inventory](2026-10-27-webodm-customization-inventory.json): catalog fields, full commit IDs, commit bodies/path lists, provenance and mapping basis.

## Review record

- 2026-10-27: Created from local Git/source evidence at the recorded baseline. No upgrade dispositions approved yet.
- 2026-12-04: Added the UI/UX remediation entries (UX-nn) for upstream files changed in Release 1.
- 2026-12-04: Added UX-05 and UX-06, and region 2 of UX-03, for WS1.1 (colour, focus, zoom
  and accessible names on the core path).
- 2026-12-04: Added region 3 of UX-03, for WS1.2 (failure advice and error details).
- 2026-12-04: Added UX-17 for the failed splat run chip (WS1.7).
- 2026-12-04: Added UX-18 for the no-usable-nodes message in the edit task form (WS1.3).
- 2026-12-04: Added UX-20 and UX-21, extended UX-06 and UX-07, and marked MAP-01 removed, for WS1.4 (outputs and viewers).
- 2026-12-04: Added UX-24 to UX-28 for navigation and system pages: staff-only nodes, hidden Embeddings, Help and HPC access, error pages, "Hide", the About page and the Guided GCP 404 (WS1.5).
- 2026-12-04: Added UX-29 and UX-30 for the task status display, the single Task ID and the advice layout (WS1.8); closed two unclosed rules in `fork.css`.
- 2026-12-04: Added UX-22 for the HPC access status page, and pointed the sidebar's HPC access entry at it (WS1.5).
- 2026-12-04: Added UX-31, UX-32 and UX-33 for the node request handling maintenance change.
- 2026-12-04: Added UX-19 for the phone labels and the singular task count in the project list (WS1.8, wait-5).
- 2026-12-04: UX-32 also counts a 200 answer whose `error` says the task is unknown as "no such task" (cancel and remove).
- 2026-12-04: Release 2 lifecycle copy and credential panel (WP4, WP5): AUTH-02 session text, UX-03 cancel confirmation and Restart after HPC access setup, UX-22 ready codes. The UX-32 notice `cancelNotConfirmed` now reads "Cancel requested".
- 2026-12-04: Added UX-34 (task lifecycle fields, migration 0066) and UX-35 (task lifecycle settings); UX-32 classes failed creates (WP1 to WP3).
- 2026-12-04: UX-34 adds the write discipline in `process()` (WP7); added UX-36 for the Lonestar6 run state in the task row and the completion notice (WP15, WP16).
- 2026-12-04: UX-36 adds the read-only Lonestar6 job and status fields to the task API (WP12); the node ID hidden set (UX-31) also strips the job ID from error text for users without access.
- 2026-12-04: UX-34 adds cancel reconciliation and status polling behind the lifecycle flag (WP8); UX-32 exposes the raw `/info` answer.
- 2026-12-04: UX-34 adds the REMOVE guard and the resume gate (WP13, WP11 API and UI); UX-36 adds the cancel state to the task API and the row.
- 2026-12-04: UX-34 adds the create retry and unconfirmed hold, the outage hold and the refused-restart hold behind the lifecycle flag (WP9 to WP11), with the column `Task.create_unconfirmed_at`; UX-32 adds the retryable create class and `request_never_sent`.
- 2026-12-04: UX-34 adds the staff clear (WP14) and keeps the UNCONFIRMED hold with the flag off; UX-36 adds the staff-only `staff_clear` field and the row's "Mark canceled (staff)"; UX-03's `TaskCancel` gains the staff confirmation text.
- 2026-12-04: UX-35: `docker-compose.yml` passes the lifecycle variables to the webapp and the worker; without it the flag could not be turned on.
- 2026-12-04: UX-34: a task PATCH writes only the columns it sets; the staff clear takes the worker's task lock. UX-32/UX-36: no cancel notice on a task that finished, failed or was canceled.
- 2026-12-04: UX-34: a resume check the node refuses for the sign-in (401/403) reads "Sign in again to resume", uncached and not gated, with the lifecycle flag on (`nodeodm/models.py`, `app/api/tasks.py`, `TaskListItem.jsx`, `RestartAdvice.js`).
- 2026-12-05: Added UX-37 (task versions), UX-38 (failed create keeps the wizard; staged imports use it) and UX-39 (wizard header, allocation wording, Review); UX-03 loses the unused `checkForCommonErrors` state; UX-04's allocation messages say "TACC" (WS2.1).
- 2026-12-05: Added UX-46 (share links: map view and CKAN record), UX-47 (publishing and plugin dialogs, with the `FormDialog` role) and UX-48 (one support address constant); extended UX-01 (SharePopup) and UX-25 (500 page) (WS2.3).
- 2026-12-05: Added UX-41 to UX-45 and extended UX-06, UX-07 and UX-21 for map and 3D usability: keyboard layer panel and toggles, sidebar buttons in the 3D view, void-link buttons, one "Add data" menu, analysis toolbar, Downloads panel, scale bar, legend and snapshot contents (WS2.2).
- 2026-12-05: Added UX-49 (Theme-derived `--wo-*` token block in `base.html`) and UX-50 (Theme admin contrast warning); `--fork-*` custom properties renamed to `--wo-*` (WS3.1 phase A).
- 2026-12-05: UX-49 extended for WS3.1 phase B: Roboto body face, `?v=r3` cache-busting on the `fork.css` and Roboto links, `btn-danger` and `.theme-color-button-danger` on `--wo-danger`, `--wo-on-accent` button text, `btn-secondary` alias; Inter's OFL text added.
- 2026-12-07: Added UX-53 (the sign-in page with two examples; the no-allocation wording on the HPC access page and banner; the allocation failure advice); the `fork.css` link moves to `?v=r4`.
- 2026-12-07: Added UX-54 (each sign-in example opens its viewer in a dialog; Fire Training Grounds shows its 3D view); the `fork.css` link moves to `?v=r5`.
