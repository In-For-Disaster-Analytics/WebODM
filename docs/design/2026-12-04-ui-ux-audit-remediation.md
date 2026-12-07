# UI/UX audit remediation plan

## Status

**Implemented.** Release 1 deployed to production on 2026-12-04 (PR #82; see Decisions, "Release 1 deployment"). Release 2 deployed on 2026-12-05 (PR #84), with the task lifecycle flag on (see Decisions, "Release 2 deployment"). Release 3 deployed on 2026-12-05 (PR #85; see Decisions, "Release 3 deployment"). Every finding in Appendix A is ticked; the work deferred from WS3.1 and the follow-ups are listed under "Release 3 deployment". Approved by Will on 2026-12-04 (revision 3). Revision 2 incorporated a design review and a team
review (architect, skeptic, security) of revision 1. Revision 3 regroups the work into as
few PRs and deploys as possible, at Will's request: three releases, each one PR and one
deploy. The changes are summarised under Decisions.

The plan covers the UI/UX audit of `origin/master` 7d222bca (PR #56), plus the two
look-only production passes made on webodm.tacc.utexas.edu the same day. The full audit is
a private page owned by Will (https://claude.ai/artifact/Y9mRmZzYr3wfzcEBwxjbSA).
Appendix A lists every finding, so this spec stands on its own.

The findings were re-checked against `origin/master` bf5066a8 (PR #60). Since the audit,
master has changed only `coreplugins/guidedgcp/` and its spec, so every other finding still
applies.

This is an umbrella plan. It sets the order, the grouping into releases, the rules for
touching upstream code, and how each change is verified. Two parts need their own spec
before code:
- the **task lifecycle spec** (WS0.5 and WS0.6);
- the **theme token spec** (WS3.1).

## Objective

Fix all 70 audit findings, plus the security issues and global accessibility failures found
outside the finding tables (SEC-1 to SEC-10, A11Y-1 to A11Y-3, STYLE-1 and STYLE-2). Do it in
an order that removes the worst risks first:
- data made public by accident;
- script injection;
- allocation spent by accident;
- run states that are not true.

Keep the fork easy to merge with upstream WebODM throughout.

**Definition of success**
- Every ID in Appendix A is closed by a merged PR, or deferred or rejected with the reason
  recorded under Decisions.
- Each release passes its exit criteria (see Releases), checked by a re-scan on the audit
  harness and a look-only production check after deploy.
- Every change to an upstream-owned file has an entry in the customization inventory
  (`docs/upgrade/2026-10-27-webodm-customization-inventory.md`).

## User need

- **Primary user.** A researcher who processes drone imagery on Lonestar6 through
  webodm.tacc.utexas.edu. They are expert in their own field, but not in photogrammetry
  options, SLURM queues or Tapis. They charge runs to an allocation in SUs, and they often
  share results with collaborators or publish them to CKAN.
- **Secondary user.** TACC/DSO staff. They run the service, answer support questions and
  merge upstream WebODM releases into the fork.
- **Jobs to be done.** The audit inferred these six goals from the product, the fork's
  specs and GitHub issues #36–#43 and #48. Users were not interviewed.
  `[ASSUMPTION — confirm]`
  1. Set up a run on Lonestar6 with the right compute, without spending allocation by
     mistake.
  2. Know where a run is while it waits in the Lonestar6 queue.
  3. Recover when a run fails, without opening the console.
  4. Iterate without losing settings.
  5. Find and trust the outputs.
  6. Share results deliberately.
- **Current pain.** The audit found that the setup wizard mostly works, but waiting,
  recovery and sharing are not served:
  - some states on screen are false ("Canceled" while the job may still run; a "Resume"
    that reruns everything);
  - one click on Share or a failed CKAN publish makes data public;
  - the processing node is chosen at random;
  - failure advice is hidden behind the console and written for Docker.

  Staff see the same problems as support questions.
- **Definition of success.** A researcher can do each of the six jobs without staff help
  and without an untrue screen. Staff can still merge an upstream release using the
  customization inventory. The measurable gates are in the Releases table.

## Current code/system summary

- **Stack.** The stack is Django with DRF and django-guardian, React 16, Bootstrap 3.3.6
  with Bootswatch Flatly, Leaflet and Potree. An admin Theme record injects 13 colours
  through `app/templates/app/theme.css`. HPC runs go WebODM → `nodeodm/jwt_node_wrapper.py`
  → ClusterODX → Tapis → Lonestar6. Allocations are charged in SUs.
- **Ownership of the 70 findings.**
  - 36 are in fork-owned code: the wizard, HPC access, splats, terrain and the TACC
    plugins.
  - 22 are in upstream WebODM code: the task row, task lifecycle, map, Share and Potree.
  - 12 are mixed.

  The fork merges upstream releases (see
  `docs/upgrade/2026-10-27-webodm-3.3.1-reconciliation.md`). Several files mix fork and
  upstream code: `TaskListItem.jsx`, `EditTaskForm.jsx`, `TaskWizard.jsx`, `Map.jsx` and
  `ModelView.jsx`.
- **Production facts.** These were checked on 2026-12-04, look-only, as staff.
  - Two processing nodes:
    - "ClusterODM (TACC)", which reaches Lonestar6 and has the `tapis-*` options;
    - "node-odx-1", which has no HPC options and, Will confirmed, no host behind it.
  - The wizard picks at random among the nodes with the shortest queue
    (`EditTaskForm.jsx:181-182`).
  - 11 plugins are enabled, including GCP Interface and Diagnostic.
  - nginx sends `X-Frame-Options: DENY` on every response (`setup.sh:654`).
  - The API echoes any `Origin` with `Access-Control-Allow-Credentials: true`. This was
    checked with an anonymous request that carried a foreign `Origin` header.
- **Task lifecycle facts (code, verified).**
  - The wrapper's `cancel_task` returns `{"success": False}` instead of raising, and treats
    a ClusterODM 404 as success (`jwt_node_wrapper.py:884` onwards).
  - `Task` cancel sets CANCELED regardless (`task.py:897-917`).
  - WebODM stores the Tapis job ID only when a run ends, through `TaskRun.record_from`
    (`task.py:1119`; field `task_run.py:56`). While the run is active, it can only ask
    ClusterODX through `get_task_tapis_job` (`task.py:1892-1900`), and ClusterODX loses
    queued tasks when it restarts.
- **Evidence behind each finding.** Each finding carries one of these:
  - reproduced on the local audit stack (21);
  - seen on production (28);
  - code, re-checked;
  - code only;
  - inferred.

  Every finding is reproduced first in its PR.
- **Test tooling.**
  - Django tests run with the 3.3.1 docker recipe, which uses an older local image.
  - Jest is in `package.json`, with 60 component test files.
  - The Guided GCP plugin has 46+ tests.
  - The audit's local stack, seed script, screenshot scripts and axe scripts live in a
    scratch folder that a reboot can clear. They move into the repo at the start of
    Release 1 (see Delivery rules).

## Proposed design

### Principles

1. **Safety and truth first.** Phase 0 removes data exposure, script injection and
   accidental spend. Phase 0b makes run states true.
2. **Merge-friendly changes.** When a fix can live in fork-owned code, put it there:
   - fork components, services and plugins;
   - settings;
   - one fork stylesheet, linked once from `base.html` in WS1.1.

   When an upstream file must change:
   - keep the diff as small as possible, with no reformatting and no moved code;
   - put the fork logic in a new fork module, and leave only a small call site in the
     upstream file;
   - add an inventory entry with a new `UX-nn` ID, assigned in the PR that makes the change
     (the IDs in this spec are provisional);
   - give a file touched by several workstreams one umbrella entry;
   - for mixed files, the inventory records the fork regions.

   No fixes are offered to upstream WebODM (Will, 2026-12-04). The inventory entries are what keep
   upstream merges manageable.
3. **One PR per release.** Each release is one PR and one deploy (see Releases). Inside the
   PR, each workstream is its own commit, or a short run of commits, so it can be reviewed
   and reverted on its own. Workstreams marked **Major** get specialist review:
   `security-reviewer` for auth, sharing, permissions, CORS or deploy config; `architect`
   and `skeptic` for the task lifecycle. The rest get one or two reviewers.
4. **Verify before and after.** See Delivery rules and the Test plan.
5. **One migration before Phase 2.** The lifecycle spec adds one nullable field for the
   Tapis job ID. No other schema change is planned before Phase 2.

### Releases

The work ships in three releases. Each release is one PR, merged and deployed once. The
production admin changes a release needs are made in the same deploy window.

| Release | What the PR contains | Same deploy window | Exit criteria |
|---|---|---|---|
| 1 · Safety | This spec; the audit harness; WS0.1–WS0.4 (Phase 0) | The nginx frame headers (WS0.3; the public map and 3D pages also allow the CKAN portal). node-odx-1 taken out of service (WS0.4). GCP Interface and Diagnostic disabled (nav-6), using the webapp restart the deploy already does. `WO_NUM_PROXIES=2`, after a look-only check of the live proxy chain and a check that port 8000 answers only through the host nginx. A look-only check that the node API marks the ClusterODX as `default`. `WO_ALLOWED_HOSTS=webodm.tacc.utexas.edu,localhost,127.0.0.1`, plus the host of `WO_URL` if it differs (look-only check of `WO_URL` first); then watch the webapp log for `Invalid HTTP_HOST header` for 10 minutes; rollback is to unset it and restart. A look-only check that the active Tapis OAuth client's `callback_url` host is the site's host (`webodm.tacc.utexas.edu`). After the nginx reload, `curl -I` per path: a public task's `/map/` and `/3d/` name the CKAN portal and send no X-Frame-Options; `/dashboard/` and `/iframe/map/` send SAMEORIGIN. | The security review signs off. Per-role checks pass (owner, editor, viewer, other signed-in user, anonymous). The changed screens pass a look-only production check. The merge rehearsal runs afterwards. |
| 2 · Truthful states and quick wins | The lifecycle spec; WS0.5–WS0.6 behind a feature flag (Phase 0b); WS1.1–WS1.9 (Phase 1) | The migration. The Theme link colour. | The lifecycle spec is approved before its code is written. An axe re-scan of the 10 audited views on the local stack and of the production dashboard shows 0 `meta-viewport` violations (A11Y-1), and 0 `color-contrast` nodes whose colours are one of the five STYLE-1 pairs, compared with the baseline in the Test plan. A keyboard walk-through of the dashboard, the wizard and the 2D map shows a visible focus ring on every focusable control (A11Y-2; axe cannot test this). With the flag on for a week, no task stays in "Cancel requested" past its bound. DSO-Architecture documents the new API fields. The user guide is published. |
| 3 · Streamline and foundation | WS2.1–WS2.5 (Phase 2). The theme token spec and WS3.1 (Phase 3), if the merge rehearsal shows an acceptable conflict cost. | — | Every remaining ID is closed, or deferred with a reason. If WS3.1 ships: the token spec is approved, plugins use the tokens, and the Theme form warns about pairs below 4.5:1. |

Total: **3 PRs and 3 deploys.** WS3.1 becomes a fourth release only if the merge rehearsal
shows it should wait for the next upstream merge (Open question 7). The only other PRs are
hotfixes (see Delivery rules).

Order of work:
- The lifecycle spec is written while the Release 1 PR is in review.
- Release 2 is built after Release 1 is deployed, and Release 3 after Release 2.
- The phases below group the workstreams by purpose: 0 safety, 0b task lifecycle, 1 quick
  wins, 2 streamline, 3 foundation. Each heading names the release it ships in.

### Phase 0: safety (Release 1)

#### WS0.1 · Security fixes (Major: security surface)

Findings: SEC-1 to SEC-10, share-1, share-2. (SEC-7 to SEC-10 were added on 2026-12-04, after
the security review, at Will's decision.)

The 2026-12-04 security review confirmed SEC-1 to SEC-3, share-1 and share-2 from the
code, and added SEC-4 to SEC-6. Each one is reproduced before it is fixed.

- **Login error (SEC-1, fork).** `app/templates/app/registration/login.html:49-59` reads
  `oauth_error` and `oauth_error_description` from the URL, decodes them, and passes HTML
  to `$()`. Build the message with `textContent`. Never pass URL text to `$()` or
  `.html()`.
- **Open redirect after login (SEC-4, fork).** The unvalidated `next` parameter goes into
  `redirect_after`:
  - `login.html:27`;
  - `tapis_login.html:11`;
  - `app/views/tapis_auth.py:70-71`.

  The OAuth flow then stores it and redirects to it (`app/api/tapis_oauth2.py`). A new
  fork helper, `app/auth/redirects.py`, accepts only paths and absolute URLs on this
  site's own host, and falls back to the dashboard. It uses Django's `is_safe_url`, which
  is `url_has_allowed_host_and_scheme` from Django 3.0; the fork pins Django 2.2. The
  helper runs where the target is stored and again where it is followed, and the value
  is URL-encoded in the sign-in links. `tapis_login.html` had the same text-as-HTML
  error display as SEC-1 and is fixed with it.
- **Other HTML sinks (SEC-5).**
  - `Map.jsx:626` puts a layer name into popup HTML. Overlay names can come from user
    files.
  - `NewTaskPanel.jsx:285` puts GCP-file parse errors into HTML.
  - `EditTaskForm.jsx:779` renders `state.error` as HTML.

  Trace each source, then escape it or render it as text. The first two are upstream
  files, so they get UX IDs.
- **Upstream plugin tooltip (SEC-3, fork).** `coreplugins/upstream/public/app.jsx:500` puts
  `station.name` and the sensor types, which come from a remote API, into tooltip HTML.
  Escape both.
- **Write routes on public tasks (SEC-2).** `get_and_check_task` skips the permission check
  for public tasks (`app/api/tasks.py:589-591`), and DRF does not enforce CSRF for
  anonymous callers.
  - **Writable today without `change_project`, including anonymously:**
    - CKAN `chat/start`, `chat/message` and `chat/confirm`
      (`coreplugins/ckan/api_views.py:46, 269`). A caller can publish someone else's task
      and overwrite its `ckan_url` and `public` values.
    - The splat export POST (`app/api/splats.py:31-45`).
    - The overlay convert POST (`app/api/overlays.py:226-230`).
  - **Not yet audited:** the task routes of the cesiumion, dronedb, lightning, contours,
    objdetect, measure and editshortlinks plugins.
  - **Fix:**
    - an opt-in write check that requires `change_project`
      (`get_and_check_task(..., write=True)` or a small mixin) on every non-GET handler;
    - a test that lists every `TaskNestedView` subclass with non-GET methods and fails on
      any without the check;
    - the plugin audit above.

    POSTs that only produce a download, such as the splat export, stay open to public
    viewers, with a rate limit (Will, 2026-12-04). `get_and_check_task` is upstream (UX-02).
- **Share opens public (share-1, upstream `SharePopup.jsx`, UX-01).**
  - Opening the popup must not change anything. Remove the `PATCH public:true` sent on
    mount (`:67-71`).
  - When sharing is off, offer an explicit "Create public link" button.
  - Say what a link exposes: "Anyone with the link can view and download: …". Explain what
    "Allow edits" grants.
  - Fix the `.fail(() => this.handleApiFail)` calls (`:126`), which never invoke the
    handler.
  - Add a Copy button.
  - Hide the embed code (see WS0.3).
- **CKAN publish (share-2, fork plugin).**
  - Before publishing, check whether the CKAN agent fetches the task's public URLs during
    publishing:
    - if it does not, set the task public only after CKAN succeeds;
    - if it does, keep today's order and use a short window that reverts on failure.
  - Record the prior `public` value before any change. On failure, revert only if that
    value was False, and only if nobody has made the task public since.
  - Require `change_project` to publish and to confirm (Will, 2026-12-04).
  - Check that the CKAN `thread_id` belongs to the caller.
  - Before Confirm, state that publishing makes the task's map, 3D view and downloads
    public, behind a checkbox.
- **CORS and cookies (SEC-6, upstream defaults in `webodm/settings.py:289-291`).**
  `CORS_ORIGIN_ALLOW_ALL` and `CORS_ALLOW_CREDENTIALS` let any site make credentialed
  requests and read the responses. `SESSION_COOKIE_SAMESITE = None` makes Django omit the
  SameSite attribute, so whether another site can read a signed-in user's private data
  depends on each browser's cookie defaults.
  - Allow only the origins listed in a new `WO_CORS_ALLOWED_ORIGINS` setting (name
    provisional), and set `SameSite=Lax`. No DSO service calls WebODM cross-origin today
    (Will, 2026-12-04), so the list starts empty.
  - DSO services that will call it later are added to the setting, with no code change.
    They should send a token (WebODM's JWT auth) rather than rely on the session cookie,
    so the cookie can stay `SameSite=Lax`.
  - Keep this in a fork settings override, not a change to the upstream defaults.
- **Data already exposed.** share-1 and share-2 could have made tasks and projects public
  without their owners meaning to. Will expects the only public items to be his own
  (Will, 2026-12-04), so this is a confirmation, not a clean-up:
  - In the Release 1 window, run a read-only count of public tasks and projects, and of
    `public_edit`, by owner, in a read-only transaction.
  - If anything public belongs to someone else, Will is told privately. Usernames stay out
    of GitHub, the repo and shared scratch. Nothing is unshared without his approval.
- **Sign-in state (SEC-7, fork).** The Tapis callback accepted any stored `state`, so a sign-in
  started in one browser could be finished in another. Each state is now also kept in the
  browser session (the last five, for several tabs), and the callback accepts only a state
  from its own session, once (`app/api/tapis_oauth2.py`). Any other callback goes back to
  the login page with "Sign-in not completed"; a browser that blocks cookies, or a callback
  host other than the one the sign-in started on, gets the same.
- **Compute on public tasks needs sign-in (SEC-8).** Contours and object detection start
  server jobs. Their routes move from VIEW to a new SIGNED_IN level in
  `app/api/task_write_access.py` (signed-out callers get 401/403; non-editors stay
  rate-limited), and both plugins serve their scripts only to signed-in users through the
  upstream `serve_public_assets` hook, so signed-out visitors do not see the tools (UX-12).
- **Publishing only through Confirm & Publish (SEC-9).** WebODM's chat forwards no message the
  publishing agent would take as approval: the word `REGISTER`, or any reply while the agent
  waits for publish approval (its `ckan_apply_approval_required` pause). Those get 409 with
  "To publish, use Confirm & Publish". One message per task is with the agent at a time (a
  cache lock), and the pause is read under that lock. If a message reached the agent but its
  reply was lost (timeout or agent error), the chat assumes the pause; Confirm still works
  and a new conversation clears it. Confirm keeps the conversation's flags. Messages must be
  text. The agent's own publish step also refuses without the approval now (agent repo,
  Open question 18).
- **Host names (SEC-10).** `ALLOWED_HOSTS` was `*`. A new `WO_ALLOWED_HOSTS` setting
  (comma-separated; unset means `*`, so local stacks are unchanged) lists the names WebODM
  answers to; other `Host` headers get 400. Production sets it in the deploy window (UX-14).

Tests:
- The login page renders a script payload as text.
- An external `next` is refused.
- The route-enumeration test.
- CKAN:
  - a failure restores the prior value;
  - an already-public task stays public on failure;
  - a non-editor is refused;
  - a foreign `thread_id` is refused.
- SharePopup sends no request on mount (Jest).
- CORS headers for an allowed and a foreign origin.
- Each behaviour is checked per role on the local stack: owner, editor, viewer, other
  signed-in user and anonymous.

Reviewers: `security-reviewer`, `tester`.

#### WS0.2 · No accidental spend (Standard)

Findings: setup-1, setup-4, recover-10, view-4 (the Stop part only).

- **Double-click on Next (setup-1, fork).** `TaskWizard.jsx:764-774` re-renders Next as
  Start Processing in the same place, and a double-click submitted a job without Review.
  This was reproduced locally. The fix:
  - give Next, Start and Save their own React keys;
  - ignore clicks for about 400 ms after a step change;
  - render Start only on Review;
  - move focus to the step heading after each step change.

  Edit mode gets the same treatment.
- **Missing HPC access (setup-4, fork).** When the HPC access status is "missing", disable
  Start and say why next to it, with the existing "Set up HPC access" action. When the
  status is unknown, ask the user to confirm.
- **Cancel (recover-10, upstream `TaskListItem.jsx`).**
  - Ask for confirmation, naming what is lost: "This stops the Lonestar6 job; its place in
    the queue is lost."
  - Style Cancel as default, not primary.
  - In the ⋯ menu, move it from the top (directly above Edit) to the bottom, after a
    divider, next to Delete.
- **Splat training stop (view-4, fork).**
  - Rename "Cancel" to "Stop training…" (`SplatsDialog.jsx:807`).
  - Ask for an inline confirmation that names the elapsed time.

Tests:
- Jest: a double-click on Compute never calls submit.
- Jest: Start is disabled when the status is "missing".
- Re-run the local double-click reproduction.

Reviewers: `tester`.

#### WS0.3 · Frame header (deployment change)

Findings: nav-1.

- **In `setup.sh`.** Change only the webodm server block (`:654`) to
  `add_header X-Frame-Options SAMEORIGIN always;`. Leave the ClusterODM block (`:729`) at
  `DENY`. Django sets no `X_FRAME_OPTIONS`, and no route depends on `DENY`.
- **On the host.** These steps need approval:
  1. Diff the live config against `setup.sh`, since the live one may have drifted.
  2. Take a timestamped backup.
  3. Run `nginx -t`, then reload nginx (not restart).
  4. Verify with `curl -I`.
  5. Keep the restore command ready.
- **CKAN previews (Will, 2026-12-04).** The DSO CKAN portal (`https://ckan.tacc.utexas.edu`) may
  frame the public map and 3D pages (`/public/task/<id>/map/` and `/3d/`), which the CKAN
  publisher registers as resources. Two nginx `map`s choose the headers by path: those two
  pages send `frame-ancestors 'self' https://ckan.tacc.utexas.edu` and no `X-Frame-Options`;
  every other path, the `/iframe/` embed routes included, keeps `SAMEORIGIN`. The pattern
  takes only task UUIDs (`[0-9a-f-]+`). Checked with a throwaway nginx (`nginx -t` and `curl`
  per path) and in the browser checks (CKAN can show the map; another site cannot).
- **Framed pages are read-only (UX-13).** CKAN and WebODM are the same site (both under
  `utexas.edu`), so a signed-in editor's cookie reaches the framed page. A request the
  browser marks `Sec-Fetch-Dest: iframe` gets a signed-out visitor's permissions, so the map
  offers no edit controls inside a frame (`app/views/framed.py`, called from
  `app/views/public.py`). Browsers without that header (older Safari) render as before. The
  CKAN portal must not host user-supplied HTML, since its pages may frame WebODM.
- **No cross-site framing yet.** A signed-in editor whose session is framed on a hostile
  site would get clickable edit controls, because public views use the viewer's own
  permissions (`app/views/public.py:37,45`). So the Share dialog hides its embed code until
  framed requests render as anonymous and read-only (Will, 2026-12-04).
- **Docs.** Record the header on the WebODM service page in DSO-Architecture.

Restores the in-app PDF report (`PdfPopup`), if the code reading is right. GCP Interface is
disabled instead (Will, 2026-12-04). If the PDF report does not show a blank frame when reproduced,
WS0.3 is dropped: nav-1 closes with the GCP Interface change, and nginx is not touched.

#### WS0.4 · Default node, then retire node-odx-1 (Standard, plus a production change)

Findings: setup-3. Will decided on 2026-12-04 to retire node-odx-1.

1. **Code first.**
   - Mark the registered ClusterODX, the node `WO_CLUSTERODM_URL` names
     (`is_primary_clusterodm_node`), as `default` in the processing-node list API. (Revised
     2026-12-04 at Will's request; the first draft added a `WO_DEFAULT_PROCESSING_NODE`
     setting instead.)
   - `EditTaskForm.jsx:172-194` (upstream, UX-04) chooses a node in this order:
     1. in edit mode, the task's own node;
     2. the registered ClusterODX, so new tasks start there;
     3. the last node used in this browser;
     4. nodes that pass the same Tapis check as `Task.has_tapis_node()` (`task.py:1902`,
        keyed on `tapis-allocation`);
     5. the lowest queue, with node ID as a stable tiebreak instead of a random pick.
   - Always show the Compute step for a Tapis node.
2. **Read-only inventory.** Nothing hosts node-odx-1 and nothing else uses it (Will, 2026-12-04),
   so today the wizard can send a task to a node that does not exist. Find the tasks that
   reference it, by status.
3. **Production, in the Release 1 deploy window, after the code fix is live.**
   - Take node-odx-1 out of service rather than deleting it: remove the Default group's
     view permission on it, so no new task can be sent there. This is an admin change, not
     a deploy. It is reversible and leaves old tasks' links in place.
   - Tasks that are active or queued on it cannot finish, because nothing hosts it. The
     inventory lists them for Will to decide on; nothing changes them automatically.
   - Deleting it is riskier:
     - `Task.processing_node` is `SET_NULL` (`task.py:255`), so every task that used the
       node loses its link;
     - re-adding the node creates a new row, so the links do not come back;
     - tasks with automatic node choice can be reassigned and resubmitted (`task.py:809`),
       which risks a double charge.
   - Delete only with all of these in place:
     - a `pg_dump` of the task and processing-node tables;
     - a saved task-to-node list;
     - zero active or queued tasks on the node;
     - a restore script;
     - approval.
4. **Fresh installs.** `app/boot.py:89` still names node-odx-1 as the node a newly created
   Default group can see. That runs only on fresh installs and stays as the development
   default.

### Phase 0b: task lifecycle (Release 2, one lifecycle spec)

#### WS0.5 · Truthful run states (Major: lifecycle spec)

Findings: recover-3, recover-4, recover-5, recover-6, recover-7.

The lifecycle spec confirms or changes these directions:
- **Persist the Tapis job ID at submit.** Use a nullable field on `Task` or `TaskRun`. This
  is the one migration before Phase 2.
- **Shared helper.** Add `app/services/tapis_jobs.py` (fork), next to
  `tapis_credentials.py`. It reads job status by polling the Tapis Jobs API; timing is only
  a fallback. WS0.6 uses the same helper.
- **Cancel (recover-3).**
  - Keep `pending_action = CANCEL` until Tapis reports `CANCELLED`, `FINISHED` or
    `FAILED`, and show "Cancel requested" until then.
  - Bound the wait: after N minutes unconfirmed, show the Tapis job ID and "could not
    confirm that the job stopped", and let staff clear the request.
  - Check every other reader of `pending_action` (`task.py:1661`) and the worker loop.
  - Cancel through the Tapis API only, never `scancel`.
- **Quick resume (recover-4).** Gate "Resume" and "From \<stage\>" on the resume check the
  Edit wizard uses. When the node refuses a `rerun-from`, stop and tell the user, instead
  of silently reprocessing everything (`task.py:950-951`).
- **Endless retry (recover-5).**
  - Turn the wrapper's plain `Exception` create failures into `NodeServerError`.
  - After a bounded number of attempts, fail the task with the error
    (`worker/tasks.py:186-189`).
- **Node outage while queued (recover-7).** Show "Processing service unreachable since …".
  Resubmit only after the persisted Tapis job is confirmed gone (`task.py:817-827`).
- **Credential panel (recover-6, fork).**
  - Branch the panel on the backend's diagnosis code.
  - When the backend says the credentials are fine, say that.
  - After HPC access is set up successfully, offer Restart.
- **Feature flag.** A setting switches back to today's behaviour.

Tests: mocked node and mocked Tapis responses for every path, including an unknown job
state and a failed Tapis poll.

Reviewers: `architect`, `skeptic`, `tester`.

#### WS0.6 · Lonestar6 job state and coming back later (lifecycle spec)

Findings: wait-1, wait-3.

- **Job state.**
  - Read-only task API fields, from WS0.5's persisted ID and helper: Tapis status, queue,
    submitted-at and last polled.
  - The task row shows, for example, "Waiting in LS6 normal queue since 14:02 · job …".
  - The display lives in a new fork component, with a small call site in
    `TaskListItem.jsx`.
- **Coming back later.**
  - Notify on completion through the tab title and a browser notification. The session
    warning says that runs keep going after sign-out.
  - No email (Will, 2026-12-04): the task-notification plugin stays off.
- **Docs.** The new API fields are documented in DSO-Architecture `docs/services/` for
  WebODM.

### Phase 1: quick wins (Release 2)

#### WS1.1 · Colour, focus and zoom (Standard; one production Theme change)

Findings: STYLE-1, A11Y-1, A11Y-2, A11Y-3 (core path). This workstream also clears the
contrast part of gcp-7 and view-12.

- **Fork stylesheet.** It is created here and linked once from `base.html`.
- **Five colour pairs.** They are defined as CSS custom properties with hex fallbacks, so
  they become the first WS3.1 tokens. Each is listed as current → proposed (contrast
  ratio):

  | Element | Current | Proposed |
  |---|---|---|
  | Secondary buttons, tags, version badges | white on #95A5A6 (2.56) | #2C3E50 on #E9EDF0 (9.33) |
  | Links | #3498DB (3.15) | #3D6ACC (5.08), TACC's link blue; #003399 inside tinted boxes |
  | Muted text | #8D8D8D (3.10) | #5F6B76 (5.09) |
  | "Recommended" badge and success buttons | white on #18BC9C (2.41) | white on #0E7C66 (5.13) |
  | Plan warnings | #F39C12 (2.05) | #9A5B00 (5.06) |

  The progress fill becomes a #0E7C66 bar with a % figure.
- **Where the colours change.** Overrides go in the fork stylesheet only, not in
  `theme.css` or `main.scss`. The link colour changes in the production Theme record. That
  is an admin change needing approval, with the before values exported.
- **Zoom (A11Y-1).** Remove `maximum-scale=1` from `base.html:25` (upstream, UX-05).
- **Focus ring (A11Y-2).** Override the `a:focus{outline:none}` rules with a visible
  `:focus-visible` ring in the fork stylesheet.
- **Icon-only controls (A11Y-3).** On the core path, give icon-only controls names: the
  task ⋯ menu, the map controls and the layer toggles. The rest follow in WS2.2.

#### WS1.2 · Failure advice (Standard; upstream-modified)

Findings: recover-1, recover-2, recover-9, recover-11.

The advice logic moves into a new fork component, for example `TaskFailureAdvice.jsx`, with
a small call site in `TaskListItem.jsx`.

- **Part 1: visible without the console (recover-1, recover-11).**
  - Run the common-error check whenever a failed task is shown, using the console tail
    fetched once on expand, not only when "Task Output" is on.
  - Set `TASK_OPTIONS_DOCS_LINK` to the ODM options reference,
    `https://docs.opendronemap.org/arguments/` (Open question 5).
  - Replace the generic messages.
- **Part 2: Lonestar6 guidance (recover-2, recover-9).**
  - A failure → action table:
    - out of memory → larger node;
    - time limit → more run time or the normal queue;
    - allocation problems → the allocation owner;
    - credentials → HPC access.
  - An "Error details" block in the expanded task: a short summary, the next step, a
    Copy button, and an email link to `dso@tacc.utexas.edu`.

#### WS1.3 · Wizard and edit keep settings (Standard; fork)

Findings: setup-2, setup-5, setup-7, setup-9, setup-11, iterate-1, iterate-2, iterate-3,
iterate-4.

- **Edit mode (iterate-1).** Start from the task's saved `tapis-*` values, and show the
  recommendation as an alternative. Write `tapis-*` only when the user changed them
  (`EditTaskForm.jsx:583-590`).
- **Compute changes (iterate-2).** Count them as changes, so the restart advice says "Run
  time changed: restart to apply" (`TaskOptionsComposer.js`, `RestartAdvice.js`).
- **Restart advice (iterate-4).** Offer a secondary "Restart from the beginning" button
  whenever the advice recommends it.
- **Shorter edits (iterate-3).** Add "Review & save" in edit mode.
- **Quality and run time (setup-2).** Until #38 calibrates the factors, warn for qualities
  above Low and suggest a longer run time, capped at the queue's limit. Hide the "1.0 x" line.
- **Queue choice (setup-7).** Show queue limits from `HpcQueueCatalog.js`, and use one unit
  for run time.
- **Review (setup-5).** Show plain-language settings instead of raw flags.
- **No usable nodes (setup-9).** Researchers get a message that is not admin instructions.
- **Cancel styling (setup-11).** The wizard's Cancel gets the default style, apart from
  Back and Next.

#### WS1.4 · Outputs and viewers (Standard; mostly upstream)

Findings: view-1, view-2, view-8, view-10, view-12, view-14.

- **Elevation export (view-1, UX-06).** Raw GeoTIFF becomes the default
  for DSM, DTM and plant layers, with "data values" and "styled image" labels
  (`LayersControlLayer.jsx:499-502`).
- **Measure tools (view-2).** Keep one measure tool: the plugin's.
- **Missing mesh (view-8, #48).** Show a disabled "Textured model: not produced" option.
  When a requested view type is missing, show a notice.
- **Fullscreen (view-10, UX-07).** This finding is inferred from the
  code; reproduce it first. Then make the `.map` wrapper fullscreen, not the Leaflet
  container.
- **Icons (view-12).** Surface and Terrain get distinct icons, with short labels that are
  always visible.
- **3D load failures (view-14).** Show a message instead of a blank or crashed viewer
  (`ModelView.jsx:227, 1017, 1041-1055`).

#### WS1.5 · Navigation and system pages (Standard; plus plugin and permission changes)

Findings: nav-2, nav-4, nav-5, nav-6, nav-7.

- **Staff-only items (nav-2).**
  - Make Processing Nodes staff-only.
  - Hide the Embeddings menu item from users who would get a 403. The menu tag needs the
    request for this (`app/templatetags/plugins.py`).
  - Add Help and HPC access entries. Help points to the user guide (WS1.9). HPC access
    opens a status page (Will, 2026-12-04).
- **Error pages (nav-4).**
  - A 403 or 404 page for a signed-in user says "ask the owner to share", with links to
    the Dashboard and DSO support (`dso@tacc.utexas.edu`).
  - These pages keep the sidebar.
  - The Guided GCP page returns 404, not 500, to users without access.
- **"Delete" that hides (nav-5).** Relabel it "Hide".
- **Plugins (nav-6).**
  - Disable GCP Interface (Will, 2026-12-04). This happens in the Release 1 deploy window, because
    the page is blank today.
  - Disable Diagnostic (Will, 2026-12-04). It shows the server's disk and memory use to every
    signed-in user. It is switched off in the Release 1 window, with GCP Interface.
  - Plugin changes in the production admin need approval and a webapp restart. Plugin
    data persists across disable and enable.
- **About page (nav-7).** Add TACC/DSO identity, documentation and support links, and the
  fork's public source, `https://github.com/In-For-Disaster-Analytics/WebODM`.

#### WS1.6 · Guided GCPs fixes (Standard; fork plugin)

Findings: gcp-1, gcp-2, gcp-3, gcp-4, gcp-5, gcp-7, gcp-8, gcp-9, gcp-10.

- **Text size (gcp-1).** Set `.guided-gcp{font-size:15px}`, and convert rem to em
  throughout `workspace.css`. This also fixes the 220 px point list.
- **Marks treated as one (gcp-2).** Start with a read-only diagnosis on production data:
  why do 29 manual marks give a one-mark estimate? `_estimate_world_point` builds fewer
  than two rays, or `_triangulate` returns None. SSH to the webodm host is allowed; ls6 is
  not touched. Then fix the cause, and make the message say "used N of M marks" with the
  reason.
- **No heights (gcp-3).** When any point lacks a height, make "Fill missing heights" the
  step before Apply. Do not call the draft a horizontal-only correction until the ODX NaN
  fix (nodeodm-ls6 PR #11) is live.
- **Copy and source (gcp-4).** On a copy, link back to the source draft. On the source,
  show the applied task's status, with Restart or re-Apply.
- **Entry button (gcp-5).** Show it only for new or completed tasks, and only to editors.
- **Grey buttons (gcp-7).** Fix the plugin's own button colours.
- **Viewer focus (gcp-8).** Move focus into the viewer, keep Tab inside it, and return
  focus on close.
- **Camera dots (gcp-9).** Show cameras only with "Filter images to map view". Use larger,
  labelled point markers.
- **Point names (gcp-10).** Keep names on one line, and shorten the option text.
- **Polish from the code review.**
  - Two CSS rules override the `hidden` attribute.
  - The point list has `role=listbox` with no options.
  - The basemaps are hard-coded.
  - The strings are untranslated.

#### WS1.7 · Splat failures and retention (Standard; fork)

Findings: view-5.
- Keep a failed-run chip until the user dismisses it, styled as an error.
- Before Train, say "Keeps the 5 newest; this run removes …".
- Let the user choose whether the new run becomes the active version.

#### WS1.8 · Status you can see (Standard; upstream-modified)

Findings: wait-2, wait-4, wait-5, recover-8.

The status display moves into a new fork component, with a small call site in
`TaskListItem.jsx`.
- **Progress (wait-2).**
  - Show the % as text.
  - Add `role=progressbar` with `aria-valuenow`.
  - Add a polite live region for status changes.
- **Stale rows (wait-4).** Show "updated 2 min ago", and a stale state when refreshes keep
  failing.
- **Phone layout (wait-5).** Keep a short status word on phones.
- **HPC box overlap (recover-8).** Stop the HPC box overlapping the task details, and list
  Task ID once.

#### WS1.9 · WebODM user guide (Standard; separate docs repo)

Findings: none directly. The guide gives the Help entry (nav-2), the failure advice
(recover-2) and the restart advice somewhere specific to link to.

- A new MkDocs repo in In-For-Disaster-Analytics, published with GitHub Pages and set up
  like the DYNAMO user guide. Creating the repo, the first push and enabling Pages need
  Will's approval.
- Pages follow the six jobs in User need:
  - getting started and HPC access;
  - setting up a run on Lonestar6;
  - while it runs;
  - when a run fails;
  - edit and re-run;
  - outputs and viewers, including Guided GCPs and splats;
  - share and publish;
  - getting help (`dso@tacc.utexas.edu`).
- Generic WebODM features link to docs.webodm.org instead of being copied.
- Every procedure is checked against the Release 2 build, so the guide describes the fixed
  behaviour. It is published with the Release 2 deploy. Release 2's Help entry and failure
  advice link to it.
- It adds no WebODM PR or deploy.

### Phase 2: streamline (Release 3)

#### WS2.1 · Wizard and versions (Standard)

Findings: setup-6, setup-8, setup-10, iterate-5, iterate-6.

- **Wizard layout (setup-6).** Stop re-rendering the 280 px map, Name and Node on every
  step. This starts only after WS0.2 has been proven in production.
- **Failed create (setup-8, upstream).** Keep the files and choices when creating a task
  fails.
- **Allocation (setup-10).** Make the allocation wording and gating consistent.
- **Versions and copies (iterate-5, #43; iterate-6).** Agreed (Will, 2026-12-04):
  - the head of a version group is the newest finished version, not the newest version;
  - a settings diff between versions;
  - badges read "v2", not the repeated name;
  - keep New version, and rename Duplicate to "Copy as new task".

#### WS2.2 · Map and 3D usability (Standard)

Findings: view-3, view-6, view-7, view-9, view-11, view-13, and the rest of A11Y-3 (the
controls that are off the core path).

- **Layer panel (view-3).** Real buttons and checkboxes with names,
  `aria-expanded`, focus on open, and Esc to close.
- **3D sidebar (view-6, vendor Potree).** Do not edit `potree.js`. Fix the sidebar from fork
  code after it loads: give the controls button roles and names in `ModelView.jsx`.
- **Downloads (view-9, #41).** Add a Downloads panel with sizes and "not produced" entries.
- **Terrain (view-13, fork).** Explain the source and coverage, check coverage before
  building, and use plain-language errors.
- **Last in this workstream:**
  - view-7: move the analysis tools out of the overloaded top-right corner, and merge the
    three "add data" paths;
  - view-11: add a scale bar and a legend, and include both in snapshots.

#### WS2.3 · Publishing and plugin dialogs (Standard)

Findings: share-3, share-4, share-5, nav-3.
- **CKAN Confirm (share-3).** Enable it only when a proposal is ready. Recover after a
  reload, and use plain errors.
- **Upstream ⚙ (share-4).** Give the control an icon and a label. Confirm before changing
  the instance.
- **Share links (share-5).** Keep the view in the URL, and link to the CKAN record.
- **Plugin dialogs (nav-3).** CKAN and Embeddings dialogs use the core modal and themed
  buttons.

#### WS2.4 · Guided GCPs layout (Standard; fork)

Findings: gcp-6, gcp-11.
- Collapse "How this works" after first use.
- Put CSV import behind a button.
- Keep the points and a Save / Apply bar in view, with an unsaved-changes flag.
- Show status next to the actions, with a link to the new task.

#### WS2.5 · Splat cost before Train (Standard; fork)

Findings: view-4 (cost part). WS0.2 changes the same dialog in Release 1.
- Show "node · ≤ N h · ~X SU on ALLOCATION" before Train, reusing `ComputePlanText`.
- Warn when the time estimate exceeds the limit.

### Phase 3: foundation (Release 3, or a fourth release)

#### WS3.1 · Theme tokens (Major: theme token spec)

Findings: STYLE-2.
- It ships in Release 3 if the merge rehearsal after Release 1 shows an acceptable
  conflict cost. Otherwise it waits for the next upstream merge and becomes a fourth
  release (Open question 7).
- `theme.css` emits CSS custom properties from the Theme record. Core code and plugins read
  those instead of hex values.
- Fixed scales:
  - spacing 4/8/12/16/24/32 px;
  - text 12/13/14/16/20/24 px, never in rem while the root is 10 px;
  - six named stacking layers.
- One button rule.
- Status shown as text, icon and colour together.
- One icon set: Font Awesome.
- The Theme form warns about pairs below 4.5:1.
- Keep Bootstrap 3 and jQuery.

### Delivery rules

- **Audit harness first.** Release 1 starts by moving the seed script, screenshot scripts
  and axe scripts from the audit scratch folder into the repo, under `scripts/ux-audit/`,
  next to the repo's other scripts. Every later scan uses the same harness.
- **One PR at a time, one commit per workstream.** Each release is one branch and one PR.
  Each workstream is a separate commit, or a short run of commits, whose message names the
  workstream and its finding IDs. Will can review one workstream at a time, and any one
  can be reverted without the others.
- **Shared files.** Several workstreams touch the same files:
  - `TaskListItem.jsx`: WS0.2 in Release 1; WS0.5, WS0.6, WS1.2, WS1.7 and WS1.8 in
    Release 2;
  - `TaskWizard.jsx`, `EditTaskForm.jsx`, `ModelView.jsx`, `SplatsDialog.jsx`.

  Inside one release branch these are ordinary sequential commits, with no rebasing
  across PRs. Fork logic still goes into new fork components, so the upstream files carry
  only small call-site diffs.
- **Per-role checks.** Any change to visibility or permissions is checked as owner, editor,
  viewer, other signed-in user and anonymous. That covers WS0.1, WS1.5 and gcp-5. All five
  roles are checked on the local stack, with seeded users (Open question 13). On
  production, only the views that need no extra account are checked, look-only: signed
  out (anonymous, including `curl` for headers and CORS) and Will's own staff view.
- **Per-deploy checklist.** One per release:
  1. Record the running image ID as the rollback image.
  2. Export the before values of every admin change in the window: nginx config, node
     permissions, Theme, plugins.
  3. Deploy, then make the admin changes.
  4. Smoke test: log in, dashboard, open a task, map, 3D.
  5. Run the look-only production check of the changed screens.
  6. Prune dangling images.
  7. Note the deploy in this spec.
- **Hotfixes.** A regression found after a deploy is either rolled back to the recorded
  image or fixed forward in a small PR. Hotfixes are the only PRs outside the releases.
- **Merge rehearsal.** After Release 1, merge the latest upstream WebODM tag into a scratch
  branch and record the conflicts. The result decides whether WS3.1 ships in Release 3.
- **Docs.** DSO-Architecture changes are pushed once per release, after its deploy.
- **Issues.** One GitHub issue per workstream on the fork, created after this plan is
  approved and added to the Research Dashboard project. Each release PR closes the issues
  of the workstreams it contains.
- **Size.** 3 PRs and 3 deploys, or 4 if WS3.1 waits. Release 1 covers 14 IDs, Release 2
  covers 49 and Release 3 covers 20; view-4 and A11Y-3 are split across two releases.
  Claude builds all three releases (Will, 2026-12-04). Calendar time is not estimated here.

## Files likely affected

| Workstream | Fork files | Upstream files (provisional inventory ID) |
|---|---|---|
| WS0.1 | `registration/login.html`, `registration/tapis_login.html`, `app/views/tapis_auth.py`, `app/auth/tapis_oauth2.py`, `coreplugins/ckan/*`, `coreplugins/upstream/public/app.jsx`, `EditTaskForm.jsx` (error display), a fork settings override (CORS, SameSite) | `SharePopup.jsx` (UX-01), `app/api/tasks.py` write check (UX-02), `app/api/splats.py`, `app/api/overlays.py`, `Map.jsx:626`, `NewTaskPanel.jsx:285`, plugin task routes after the audit |
| WS0.2 | `TaskWizard.jsx`, `HpcAccessBanner.jsx`, `classes/HpcAccess.js`, `SplatsDialog.jsx` | `TaskListItem.jsx` (umbrella UX-03) |
| WS0.3 | `setup.sh` (webodm block) | — (live nginx config on the host) |
| WS0.4 | `webodm/settings.py` (new setting), processing-node list API flag | `EditTaskForm.jsx` (UX-04) |
| WS0.5 | `nodeodm/jwt_node_wrapper.py`, new `app/services/tapis_jobs.py`, `app/services/tapis_credentials.py`, `classes/HpcAccess.js` | `app/models/task.py` (+ migration), `worker/tasks.py`, `TaskListItem.jsx` |
| WS0.6 | new fork run-state component, `tapis_jobs.py`, task notification plugin | `app/api/tasks.py` serializer, `TaskListItem.jsx` |
| WS1.1 | new fork stylesheet; production Theme record | `base.html` (UX-05: stylesheet link and viewport) |
| WS1.2 | new `TaskFailureAdvice` component | `TaskListItem.jsx`, `webodm/settings.py` |
| WS1.3 | `TaskWizard.jsx`, `EditTaskForm.jsx` (fork parts), `ComputeRecommender.js`, `TaskOptionsComposer.js`, `RestartAdvice.js`, `ComputePlanStep.jsx`, `OutputSteps.jsx` | — |
| WS1.4 | `Map.jsx` (fork measure tool), `ModelView.jsx` (fork EPT path) | `LayersControlLayer.jsx` (UX-06), `Map.jsx` fullscreen (UX-07), `MapView.jsx`, `ModelView.jsx` |
| WS1.5 | `coreplugins/embeddings/plugin.py`, `about.html`, production plugin state | `app/templatetags/plugins.py`, `logged_in_base.html`, `404.html`, `500.html` |
| WS1.6 | `coreplugins/guidedgcp/*` | — |
| WS1.7 | `SplatsDialog.jsx`, `app/services/opensplat.py` | `TaskListItem.jsx` (chip) |
| WS1.8 | new status component | `TaskListItem.jsx`, `css/TaskListItem.scss` |
| WS1.9 | new user-guide repo (MkDocs) | — |
| WS2.1 | `TaskWizard.jsx`, `NewTaskPanel.jsx` (fork parts), `TaskVersionGroup.jsx`, `classes/TaskVersions.js` | `ProjectListItem.jsx` |
| WS2.2 | `TerrainPanel.jsx`, `ModelView.jsx` (sidebar fix-ups) | `LayersControl*.jsx`, `Toggle.jsx`, `Map.jsx`, `AssetDownloads.js` |
| WS2.3 | `coreplugins/ckan/*`, `coreplugins/upstream/*`, `coreplugins/embeddings/*` | `ShareButton.jsx` |
| WS2.4 | `coreplugins/guidedgcp/*` | — |
| WS2.5 | `SplatsDialog.jsx`, `ComputePlanText.js` | — |
| WS3.1 | theme token spec | `theme.css` |

## API/schema changes

- **Release 1 behaviour changes (no migrations):**
  - non-GET routes on public tasks require `change_project`, except download POSTs such
    as the splat export, which stay open with a rate limit;
  - CKAN publish and confirm require `change_project`;
  - Share no longer changes visibility on open;
  - CORS allows only the origins in `WO_CORS_ALLOWED_ORIGINS`, empty by default, and the
    session cookie becomes `SameSite=Lax`;
  - the processing-node list gains a read-only `default` flag.
- **Release 2 (Phase 0b):**
  - one nullable field for the Tapis job ID (migration);
  - read-only task API fields for the job state.

  The lifecycle spec defines both.
- **WS3.1:** may add Theme fields, defined in the theme token spec.
- **Production data changes:** node-odx-1 taken out of service, the Theme link colour, and
  plugin enable/disable. Each needs approval and has its before values recorded.

## Data flow

- **CKAN.** Record the prior `public` value → proposal → confirm (editor only) → publish to
  CKAN. On success, the task is public. On failure, restore the prior value, unless the
  task was public before or was made public since.
- **Cancel (Phase 0b).** Request → node/Tapis cancel → poll the Tapis status by job ID →
  "Canceled" once confirmed. Otherwise "Cancel requested", bounded, then "could not
  confirm".
- **Queued node outage (Phase 0b).** No resubmit until the persisted job is confirmed gone.
- **Job state (Phase 0b).** The Tapis status poll feeds the task serializer and the task
  row.
- **All other workstreams are presentation-only.**

## Risks and tradeoffs

- **Task lifecycle regressions (WS0.5).** These are the riskiest changes. Mitigations:
  - their own spec, with `skeptic` and `architect` review;
  - mocked-node tests for every path;
  - a feature flag;
  - a bounded "Cancel requested" state with a staff escape hatch;
  - a deploy when no long runs are mid-submission.
- **Permission tightening breaks someone.**
  - The write check could block public viewers who use a download POST. Those POSTs stay
    open (Open question 15).
  - A future DSO service that calls WebODM cross-origin needs its origin added to the
    setting (Open question 12).
  - Mitigations: per-role tests, and a fork settings override that can be reverted alone.
- **Merge conflicts with upstream.** Mitigations:
  - new fork components and small call sites;
  - umbrella inventory entries;
  - CSS in the fork stylesheet;
  - a merge rehearsal after Release 1.
- **Share behaviour changes for current users.** People used to one-click sharing get an
  extra step. A short note goes out with the deploy, as a PR checklist item.
- **Retiring node-odx-1.** Taken out of service rather than deleted. Deletion has its own
  preconditions (WS0.4).
- **Large release PRs.** Release 2 covers about 49 IDs, including the riskiest work, the
  task lifecycle. Mitigations:
  - one commit per workstream, reviewed one at a time;
  - specialist review where a workstream is marked Major;
  - the lifecycle behind a feature flag;
  - the recorded rollback image.

  The cost: a regression in one workstream can hold up or roll back the whole release.
  The remedy is reverting that workstream's commits and redeploying, or a hotfix.
- **Disk on the webodm host.** Each `./webodm.sh liveupdate` leaves the previous image of
  about 9 GB dangling, so the checklist prunes it.
- **Evidence gaps.** The researcher (non-staff) view, a queued run, and actions that send
  requests were not checked on production. Every finding is reproduced first, and any that
  does not reproduce is closed as such.
- **Security details become public with the Release 1 PR.** The fork's repo is public, so
  this spec and the fixes reveal the WS0.1 problems once pushed. Mitigations:
  - the WS0.1 issue does not describe them;
  - the Release 1 branch is pushed only when it is ready for review;
  - Release 1 is deployed soon after merge.
- **Test environment drift.** The docker recipe uses an older image than production.
  Production behaviour is confirmed by the look-only checks.
- **Out of scope.** Engine bugs, such as the ODX NaN heights fixed in nodeodm-ls6 PR #11.
  The plan only depends on that fix being live (WS1.6).

## Alternatives considered

- **Fast-track the safety fixes ahead of this plan.** Rejected by Will on 2026-12-04: they
  are Phase 0.
- **Plan only fork-owned and mixed findings.** Rejected by Will on 2026-12-04, who chose all
  70, merge-friendly.
- **Keep node-odx-1 and default to Lonestar6.** Rejected by Will on 2026-12-04, who chose to
  retire it.
- **One PR and one deploy per workstream (revision 2, about 25 PRs).** Rejected by Will on
  2026-12-04, who asked for as few PRs and deploys as possible.
- **Fold Release 1 into Release 2 (2 PRs, 2 deploys).** Not proposed: the security fixes
  would wait until the lifecycle spec is approved and Phase 1 is built. Will can still
  choose it.
- **Ship the task lifecycle in its own release.** Not proposed: its feature flag lets it be
  switched off without a rollback, so it rides in Release 2.
- **Delete node-odx-1 straight away.** Rejected after the security review: deletion clears
  the node from every task that used it. Take it out of service first.
- **One Phase 0 exit gate for safety and lifecycle work.** Rejected after the skeptic
  review: the lifecycle work would hold the quick security fixes back. It became
  Phase 0b.
- **Separate specs for truthful states and job state.** Rejected after the architect
  review: both need the persisted job ID and the same Tapis helper. They became one
  lifecycle spec.
- **"No migrations before Phase 2".** Relaxed after the architect review: confirming a
  cancel and avoiding a double charge need the Tapis job ID stored at submit.
- **CKAN-only fix for public-task writes.** Rejected after the security review: other
  routes are writable too.
- **Share: keep public-on-open, but warn.** Rejected: a warning shown after the task is
  already public does not undo the exposure.
- **Frame header: allow any site to frame `/public/…/iframe/` now.** Rejected after the
  security review: it would expose a signed-in editor's controls to clickjacking. Revisit
  once framed views render anonymous and read-only.
- **Replace Bootstrap 3 and jQuery, or redesign.** Rejected: it would conflict with every
  upstream merge.
- **Patch the vendored Potree build.** Rejected in favour of fork-side fix-ups after load.
- **Defer view-7, view-11, iterate-5, iterate-6, setup-6 and STYLE-2.** The skeptic
  suggested this. Not adopted, because Will chose all 70. Instead:
  - view-7 and view-11 come last in WS2.2;
  - iterate-5 and iterate-6 wait for product decisions (Open question 14);
  - setup-6 waits for WS0.2 to be proven;
  - STYLE-2 waits for the merge rehearsal.

## Test plan

- **Baseline from the audit.** The exit criteria compare against these figures:
  - axe on the production dashboard: 70 contrast failures, plus the blocked zoom;
  - the local scans: dashboard 15, project expanded 26, finished task 29, wizard
    Outputs 16, Options 57, Compute 8, Review 4, Splats 4, 3D viewer 7;
  - the Guided GCP workspace on production: 50.

  9 of the 10 scanned views fail contrast.
- **Per workstream.**
  - Reproduce each finding, and record "does not reproduce" when it does not.
  - Add focused tests: Jest for components, Django tests through the 3.3.1 docker recipe,
    and the Guided GCP suite.
  - Run the suites that touch the changed files.
  - A workstream passes when:
    - its findings no longer reproduce;
    - its new tests pass;
    - the suites it touches pass, apart from known pre-existing failures such as the
      `test_api_preset` 403;
    - the re-scan of the affected views shows no new axe violations.
- **Security tests (WS0.1).** As listed in WS0.1, including the route-enumeration test.
- **Lifecycle tests (Phase 0b).** Mocked node and Tapis responses for every path, including
  an unknown job state and a failed poll.
- **Per-role checks.** See Delivery rules.
- **Production.** After each deploy, run a look-only check of the changed screens. A
  signed-in browser that Will logs into is used, and every non-GET request is blocked.
  Screenshots stay private unless Will approves sharing them.
- **Release exits.** See the Releases table.

## Documentation plan

- **Customization inventory.** Add a `UX-nn` entry for every upstream-file change, with
  umbrella entries for shared files and the fork regions of mixed files.
- **DSO-Architecture.**
  - The WebODM service page gets the Phase 0b API fields, the nginx frame header, and the
    `WO_CORS_ALLOWED_ORIGINS`, `WO_NUM_PROXIES` and `WO_ALLOWED_HOSTS` settings, and that new tasks start on
    the ClusterODX named by `WO_CLUSTERODM_URL`. It notes that a cross-origin caller must
    be added to the CORS list and send a token.
  - The environment-variables page gets both new settings.
  - Nothing changes ports or URLs.
- **Plugin READMEs.** The CKAN README covers visibility, permissions and failure behaviour.
  The Guided GCP README covers heights and the copy/source links.
- **User-facing help.** The Help entry and the About page content (Open question 5).
- **User guide (WS1.9).** A separate MkDocs site for researchers, published with
  Release 2.
- **Deploy notes.** The Share change and any permission change get a short note to users.
- **This spec.** Update its status, record decisions, and tick off IDs in Appendix A as PRs
  merge.

## Rollout/rollback plan

- Each release PR deploys once, in the usual way on the webodm host: `./webodm.sh liveupdate`
  updates the images while the site keeps running, then `./webodm.sh restart` finishes the
  deploy. Will deploys, or Claude deploys with explicit permission each time. The
  per-deploy checklist applies (Delivery rules).
- **nginx.** Diff, backup, `nginx -t`, reload, verify with `curl -I`. Rollback is restoring
  the backup and reloading.
- **CORS and SameSite.** These live in a fork settings override, so rollback is a revert
  and a restart.
- **One workstream misbehaves.** Revert its commits and redeploy, or roll back to the
  recorded image.
- **Task lifecycle (Release 2).** It ships behind a feature flag. The migration only adds a nullable field.
  Rollback is turning the flag off; the field can stay.
- **node-odx-1.** It is taken out of service by a reversible step. Deletion only with the
  WS0.4 preconditions.
- **Theme and plugins.** Before values are exported. Rollback restores them in the admin,
  then restarts the webapp for plugins.

## Open questions

Proposed answers come from the reviews. Will decides.

1. **Embed code in Share.** Resolved (Will, 2026-12-04): hide it until framed views render as
   anonymous and read-only.
2. **GCP Interface.** Resolved (Will, 2026-12-04): disable it.
3. **Diagnostic plugin.** Resolved (Will, 2026-12-04): disable it.
4. **node-odx-1.** Resolved (Will, 2026-12-04): nothing hosts it and nothing else uses it. The
   read-only inventory still lists any tasks on it.
5. **Help links.** Resolved (Will, 2026-12-04): support goes to `dso@tacc.utexas.edu`.
   The other links were proposed by Claude, and all loaded on 2026-12-04:
   - "Contact support" on error pages, in failure advice and on the About page:
     `mailto:dso@tacc.utexas.edu`;
   - the Help entry: TACC's help page, `https://docs.tacc.utexas.edu/basics/help/`, until
     a WebODM user guide exists (Open question 16);
   - Lonestar6 queues and limits: `https://docs.tacc.utexas.edu/hpc/lonestar6/`, already
     linked in the fork;
   - allocations: `https://tacc.utexas.edu/use-tacc/allocations/`;
   - task options: `https://docs.opendronemap.org/arguments/`.
6. **Upstream PRs.** Resolved (Will, 2026-12-04): none to official WebODM.
7. **Upstream merge timing.** Resolved (Will, 2026-12-05): no upstream merge soon, so WS3.1
   ships in Release 3, as the merge rehearsal recommended.
8. **Who builds.** Resolved (Will, 2026-12-04): Claude builds all three releases.
9. **Task notifications.** Resolved (Will, 2026-12-04): no email; the tab title and a browser
   notification only.
10. **CKAN permissions.** Resolved (Will, 2026-12-04): yes, publishing needs editor rights.
11. **Already-public data.** Resolved (Will, 2026-12-04): the only public items should be his own.
    A read-only count confirms it; there is no outreach.
12. **Cross-origin callers.** Resolved (Will, 2026-12-04): none today, some later. The allow-list
    starts empty and is a setting (WS0.1).
13. **Non-staff account.** Resolved (Will, 2026-12-04): no production account. Per-role
    checks run on the local stack.
14. **Versions and copies.** Resolved (Will, 2026-12-04): the head is the newest finished version,
    with a settings diff, "v2" badges, and Duplicate renamed "Copy as new task".
15. **Download POSTs on public tasks.** Resolved (Will, 2026-12-04): public download is fine. These
    POSTs stay open, with a rate limit.
16. **WebODM user guide.** Resolved (Will, 2026-12-04, with the plan approval): yes. It is
    WS1.9.
17. **Low-priority items.** Resolved (Will, 2026-12-04): short links stay open to signed-out
    visitors (at most one per public task, pointing at a page that is already public, and
    rate-limited); `ALLOWED_HOSTS` is fixed now, in Release 1 (SEC-10), not in Release 2.
18. **Publishing agent.** Resolved (Will, 2026-12-04): fix it. The fix is in the agent repo
    (In-For-Disaster-Analytics/agents), branch `fix/ckan-apply-requires-approval`: the
    publish step writes only when the request carries the approval, as its geo step already
    does. That repo deploys on every push to `main`, so it ships with Release 1's push.

## Decisions

### 2026-12-04 · Scope: all 70 findings, merge-friendly

Will chose "All 70, merge-friendly". Upstream-owned findings are fixed with the smallest
diff, recorded in the customization inventory, and offered upstream where they are
general. Rejected: fork-only scope; High severity only.

### 2026-12-04 · No fast-track for the safety fixes

Will chose to follow the plan. The safety fixes are Phase 0, not a separate early PR.

### 2026-12-04 · Retire node-odx-1

Will chose to retire it. Revision 2 changes how: it is taken out of service, and deleted
only with the preconditions in WS0.4 (see below).

### 2026-12-04 · One GitHub issue per workstream, after approval

Issues go on the fork and are added to the Research Dashboard project
(`gh project item-add 5 --owner wmobley`). They are created only after this plan is
approved.

### 2026-12-04 · Revision 2 after design and team review

- **Design review** (approvable after fixes). Adopted:
  - the Appendix A count;
  - measurable Phase 1 gates;
  - user roles and assumptions;
  - "reproduce first";
  - pending tags on open questions;
  - the already-public inventory;
  - alternatives;
  - PR pass criteria;
  - the liveupdate definition.
- **Security review** (revise). Adopted:
  - SEC-2 widened to all public-task write routes, with a route-enumeration test;
  - SEC-4 (open redirect), SEC-5 (three HTML sinks) and SEC-6 (CORS and SameSite) added.
    SEC-6 was confirmed on production by an anonymous request;
  - CKAN revert only to the prior value, and a `thread_id` ownership check;
  - frame header on the webodm block only, with `always`, and no cross-site framing;
  - a private, read-only already-public query;
  - node-odx-1 out of service rather than deleted.
- **Architect review** (revise). Adopted:
  - one lifecycle spec for truthful states and job state, with the Tapis job ID persisted
    at submit and a shared `tapis_jobs.py` helper;
  - fork components with small call sites in `TaskListItem.jsx`;
  - WS0.4 reuses the `has_tapis_node()` check, uses a `default` flag and a stable
    tiebreak, and keeps edit-mode selection first;
  - Phase 1 colours as CSS custom properties;
  - focus-ring overrides only in the fork stylesheet;
  - WS1.2 and the old WS2.2 merged;
  - merge rehearsals.
- **Skeptic review** (revise). Adopted:
  - Phase 0 split into independently deployed workstreams, with lifecycle work as
    Phase 0b;
  - per-role checks;
  - a two-PR limit, shared-file ordering and a per-deploy checklist;
  - the audit harness moved into the repo before Phase 0;
  - node removal after one release with the default-node fix;
  - setup-6 after WS0.2.

  Not adopted: deferring findings Will chose to include. They are sequenced instead (see
  Alternatives).
- **Verified by Claude before adopting:**
  - the wrapper's cancel contract;
  - when the Tapis job ID is stored;
  - `boot.py:89`, the `SET_NULL` on `processing_node`, the `next` → `redirect_after` flow
    and the three HTML sinks;
  - the CORS settings, and the production CORS response.

  The production response showed `Access-Control-Allow-Origin` echoing a foreign origin,
  with credentials allowed.
- **Renumbered workstreams:**
  - the old WS0.3 (truthful states) is now WS0.5;
  - the old WS2.1 (job state) is now WS0.6;
  - the frame header is the new WS0.3;
  - the old WS2.2 merged into WS1.2;
  - the old WS2.3–WS2.7 are now WS2.1–WS2.5.

### 2026-12-04 · As few PRs and deploys as possible (revision 3)

Will: "we want a few prs and deployments as possible". The 20 workstreams now ship in
three releases, each one PR and one deploy, with a fourth only if WS3.1 must wait for an
upstream merge. This replaces these parts of revision 2:
- Phase 0 workstreams deployed one by one → one Release 1 deploy;
- a two-PR limit and weekly batched deploys → one PR at a time;
- node-odx-1 out of service one release after the default-node fix → in the Release 1
  window, once no task is active or queued on it;
- the audit harness before Phase 0 → the first commit of Release 1.

Kept: the workstreams and their contents, the lifecycle feature flag, per-role checks,
the merge rehearsal, and one issue per workstream. Each workstream is its own commit, so
review and revert stay per workstream.

### 2026-12-04 · Answers to open questions

- **Q2 GCP Interface:** disable it, in the Release 1 window. WS0.3 now only matters for
  the PDF report, and is dropped if that does not reproduce.
- **Q4 node-odx-1:** nothing hosts it and nothing else uses it. It comes out of service in
  the Release 1 window.
- **Q10 CKAN:** publishing and confirming need `change_project`.
- **Q12 cross-origin callers:** none today, some later. CORS becomes a setting-driven
  allow-list that starts empty. Later callers are added by setting and send a token.
- **Q15 download POSTs:** stay open to public viewers, with a rate limit.
- **Q13 non-staff account:** per-role checks run on the local stack. Production is checked
  only signed out and as Will. The one thing this cannot show is production's plugin
  menu as a researcher; the same code decides it locally.

Still open: 1, 3, 5, 6, 7, 8, 9, 11, 14.

### 2026-12-04 · Answers to the remaining open questions

- **Q1 embed code:** hidden until framed views are anonymous and read-only.
- **Q3 Diagnostic:** disabled, in the Release 1 window with GCP Interface. Release 2 has
  no plugin change.
- **Q5 help links:** support goes to `dso@tacc.utexas.edu`, not the TACC ticket queue. The
  other links are as proposed in Open question 5.
- **Q6 upstream:** no PRs or issues to official WebODM. The "upstream candidate" tags are
  removed.
- **Q8 builder:** Claude builds all three releases.
- **Q9 notifications:** no email.
- **Q11 already-public data:** Will expects only his own items to be public. The Release 1
  check is a read-only count, with no outreach.
- **Q14 versions and copies:** Claude's recommendation, as written in WS2.1.

Still open: 7, and 16 (added the same day).

### 2026-12-04 · Plan approved

Will approved revision 3 ("ok i approve lets get started"). Claude read the approval as
including the proposed user guide (Open question 16), now WS1.9. Other changes made at
approval:
- the audit harness goes under `scripts/ux-audit/`, the repo's existing scripts folder,
  instead of a new `tools/` folder;
- this spec is the first commit of the Release 1 branch, `ux/release-1-safety`;
- one issue per workstream: 21 issues, including WS1.9;
- the WS0.1 issue lists finding IDs only, because the issue tracker is public.

### 2026-12-04 · Release 1 implementation notes

Deviations and choices made while building Release 1:
- **SEC-4 uses `is_safe_url`.** The spec first named `url_has_allowed_host_and_scheme`,
  which needs Django 3.0. The fork pins Django 2.2, so `app/auth/redirects.py` imports
  `is_safe_url` and falls back to it only when the newer name is missing.
- **share-1 has no separate Copy button.** The share link field (`ClipboardInput`) already
  copies on click, so the popup says "Click the link to copy it." instead of adding a
  second control.
- **share-1 stays in the upstream file.** The change is mostly a removal (the auto-enable
  on open) plus one short block, so no fork component was split out. The fork regions are
  listed in inventory entry UX-01.
- **Inventory IDs.** The provisional IDs are kept: UX-01 (`SharePopup.jsx`), UX-04
  (`EditTaskForm.jsx`, umbrella for SEC-3 and WS0.4) and UX-07 (`Map.jsx`, umbrella for
  SEC-5 and the Release 2 fullscreen change). `NewTaskPanel.jsx` (SEC-3) gets the next
  free ID, UX-08.
- **SEC-2 is deny-by-default, not opt-in.** Instead of adding `write=True` to each handler,
  `get_and_check_task` (UX-02) now checks every non-GET request, and needs
  `change_project` unless the route is listed as a view route or a public-edit route in
  the fork module `app/api/task_write_access.py`. A route someone forgets to list fails
  closed, and no other upstream file changes. The plugin audit classified all 40 nested
  write routes; the test lists them.
- **Routes that stay open to viewers** (30 requests a minute for callers without edit
  rights): splat export, map export, contours, volume measurement, object detection,
  Lightning task size, and short-link creation. Overlay convert is one of them, unlike the
  spec's SEC-2 list: it converts an uploaded file for display in a temporary folder and
  stores nothing, and upstream's own test expects signed-out viewers to use it.
- **Sharing to other services now needs edit rights**: Cesium ion, DroneDB and Lightning
  share, the DroneDB import, and short-link edits. None of these plugins is in the audit
  stack's enabled list. Whether production enables them is not checked here.
- **share-2: the agent never fetches the task's URLs during publishing.** The DSO agent
  registers WebODM outputs as CKAN link resources without downloading them
  (`agents/ckan-agent-api`, the apply node). So the task is made public only after CKAN
  returns the dataset URL, and a failed publish needs no revert. The status record keeps
  `was_public` and `made_public`.
- **share-2 consent is enforced by the API too.** For a private task, `chat/confirm`
  needs `make_public: true` (sent by the new checkbox), so a client cannot publish a
  private task without saying so.
- **share-2 thread check.** `chat/start` records who started the conversation;
  `chat/message` and `chat/confirm` answer 403 for another user's thread or an older
  one.
- **SEC-6 setting.** The name `WO_CORS_ALLOWED_ORIGINS` is kept. Listed origins may
  read responses but never with cookies (`CORS_ALLOW_CREDENTIALS = False`): other
  `*.tacc.utexas.edu` hosts are the same site, so a `Lax` cookie alone would still reach
  them. The block sits in `settings.py` right after upstream's CORS lines (UX-09), because
  `settings_override.py` is the file production may bind-mount and `local_settings.py` is
  not tracked. The Tapis callback is a top-level GET with its state kept server-side, so
  sign-in works with `Lax`.
- **Added: plugin buttons dropped (UX-10).** Not an audit finding; found by the
  Release 1 checks. The plugin API stopped listening after the first reply, so with
  Guided GCPs enabled (as in production) "Publish to CKAN" was missing on the first task
  opened after a page load, and share-2's consent box could not be reached. Fixed in
  `ApiFactory.js` as its own commit, so Will can drop it from the release.
- **Pre-existing test failures seen in Release 1:**
  `test_tapis_oauth2_tokens.test_logout_clears_legacy_refresh_token` and the Jest test
  "SplatsDialog offers Train on LS6 when enabled and shows run progress". Both also fail
  on the base commit. WS0.2 fixed the Jest test: its selector matched a button that no
  longer exists.
- **Security review of WS0.1 (2026-12-04).** No critical or high findings. Fixed on the
  branch, in a separate commit:
  - signed-out rate limits now use the address the nearest trusted proxy saw
    (`WO_NUM_PROXIES`, default 1; production needs 2, set in the deploy window);
  - `publish-status` no longer returns the conversation's identifiers, and only editors
    get the error text;
  - a task is published once at a time (a cache lock from Confirm to the end of the job;
    409 while held);
  - errors from requests to the publishing agent no longer show its address;
  - a plugin listener that throws still replies (UX-10).

  The other findings were reported to Will outside the repo, because the fork is public.
- **Security re-review (2026-12-04): signed off, with deploy-window conditions.** Fixed
  after it: viewers of `publish-status` get only a resource count (failure texts are for
  editors); a publish job that cannot be queued records an error and frees the task; a
  publish left at "publishing" by a stopped job reads as failed after 5 minutes without
  its lock; `chat/start` and `chat/message` re-check the lock before writing; a plugin
  callback that throws still counts its reply (UX-10); the webodm nginx block also sends
  `Content-Security-Policy: frame-ancestors 'self'` and `nosniff` with `always`. Deploy
  conditions: `WO_NUM_PROXIES=2`, and port 8000 reachable only through the host nginx.
  CKAN previews of the `/public/task/` map and 3D pages cannot frame them; they could not
  under `DENY` either. Will then allowed them (WS0.3, "CKAN previews").
- **Tester review (2026-12-04): ready with gaps, now closed or noted.** Added tests: a
  public task stays public when publishing fails; Start only on Review; focus moves on a
  step change; edit-mode Save guard. The route scan now counts inherited write handlers,
  which listed five splat run routes that already required edit rights. Login-page XSS
  (SEC-1) and the map popup (SEC-5) are covered by the browser checks only.
  `app.tests.test_app` `test_user_login` and `test_views` fail on the base commit too.
- **Security review of SEC-7 to SEC-9 and the CKAN frame rule (2026-12-04): signed off,
  with nits, all fixed except the follow-ups below.** Fixed: a failed sign-in callback goes
  to the login page; one chat message per task at a time, with the pause read under the
  lock; a lost agent reply assumes the pause; Confirm keeps the chat flags; messages must
  be text; the nginx pattern takes only UUIDs; framed public maps are read-only (UX-13).
  Not changed: the session keeps its pending sign-in states after sign-in (they are
  one-time and expire with the database row in 10 minutes). Follow-ups: the contours and
  object-detection download routes ignore the task in the URL (pre-existing; a result needs
  its Celery ID); any signed-in user can start those jobs on a public task within the
  30-a-minute limit (a concurrency cap is a later change).
- **Behaviour change to announce with Release 1 (SEC-6).** Other websites' scripts can no
  longer read WebODM responses, public tiles included, unless their origin is listed in
  `WO_CORS_ALLOWED_ORIGINS`. Embedding a public map in an iframe and desktop clients such
  as QGIS are not affected.
- **WS0.4 revised: new tasks start on the registered ClusterODX (Will, 2026-12-04).** No new
  setting: the API's `default` flag marks the node `WO_CLUSTERODM_URL` names, which the
  fork already uses to give the Default group access (`is_primary_clusterodm_node`).
  For a new task it wins over the browser's last-used node; editing a task keeps the
  task's own node. `WO_DEFAULT_PROCESSING_NODE` was dropped, so the deploy window sets
  nothing for WS0.4. If `WO_CLUSTERODM_URL` matches no node (different port, say), the
  form falls back to Tapis nodes; the deploy window checks the flag on production.
- **WS0.4 default node (first version, superseded above).** The audit's reading was partly wrong. The random pick applied
  only when editing a task with automatic node choice. A new task started on the node
  last used in that browser or, with none, on the first node listed, because the "auto"
  it passes names no node. Both can land on node-odx-1; `checks.py ws04` reproduces the
  new-task case on the old code (no Compute step) and passes on the new one.
  `WO_DEFAULT_PROCESSING_NODE` takes a node ID or `hostname[:port]`; the node API reports
  it as `default` (UX-11). A last-used node still comes first, as the plan says, but only
  while it is listed and online, so node-odx-1 drops out once it is out of service. The order lives in
  `classes/ProcessingNodeChoice.js` (UX-04 region 2). Deviation from upstream, as the plan
  asked: in edit mode a task with automatic node choice keeps its node while that node is
  online, instead of a fresh pick, so a restart goes back to the same system. "Always show
  the Compute step for a Tapis node" needed no change: the wizard already shows it for
  any node that offers `tapis-allocation`; the step went missing only because the random
  pick could land on node-odx-1. `prod_node_tasks.py` is the read-only inventory for the
  deploy window; it has not been run on production.
- **WS0.3 reproduced, so it stays.** Production still sends `X-Frame-Options: DENY`
  (a look-only HEAD request, 2026-12-04). On the local stack, with that header added in
  the browser, the in-app PDF report shows "127.0.0.1 refused to connect"; with
  `SAMEORIGIN` it renders (`checks.py ws03`). `setup.sh` now sends `SAMEORIGIN always`
  from the webodm block only. The seed writes a one-page report, because NodeODM's test
  results ship an empty `report.pdf`.
- **WS0.2, double-click (setup-1).** Start was already rendered only on Review. The
  double-click submitted because Next became Start in the same place. The fix that
  matters is the guard: Next, Back, Start and Save ignore clicks for 400 ms after a step
  change. The separate React keys are kept as a secondary measure. Focus moves to the new
  step's heading, which carries `aria-current="step"`. The local reproduction now reaches
  Review without a request, and a double-click on Start sends one request (`checks.py ws02`).
- **WS0.2, HPC access (setup-4).** Start is blocked only when the wizard has a Compute
  step, that is, when the job goes to Lonestar6 through Tapis. The "unknown" confirmation
  is skipped for the codes the banner already hides. Deviation: edit mode is not blocked,
  because the edit wizard shows no HPC banner and so has no status to act on. WS0.5 can add
  this when it reworks restarts.
- **WS0.2, splat stop (view-4).** The elapsed time counts from submission
  (`created_at`), so it includes queue wait; the run record has no training start time.
  Follow-up, not changed here: like the old Cancel, "Stop training…" appears only when
  the task can train. A running job on a task that has since lost its images or camera
  file has no Stop button. WS1.7 changes this dialog and can move it.
- **Upstream tests need password login.** The fork removed Django's password backend,
  so upstream tests that call `client.login` run signed out. Release 1 compared them on a
  scratch copy with the backend added back; with it, the only failures are the two that
  also fail on the base commit (splat-tools missing and an export state, both
  environment-related).
- **Release 1 deployment (2026-12-04).** PR #82 merged as c426c02c. Production ran
  `./webodm.sh liveupdate`, then `./webodm.sh restart` at about 19:01 UTC; there were no
  migrations. Before the restart: a database dump, a `.env` backup, and
  `WO_NUM_PROXIES=2` plus `WO_ALLOWED_HOSTS=webodm.tacc.utexas.edu,localhost,127.0.0.1` in
  `.env`. `WO_CORS_ALLOWED_ORIGINS` stays unset (no cross-origin callers). Checks after the
  deploy:
  - No `Invalid HTTP_HOST header` errors in the 30 minutes after the restart.
  - The node API marks the ClusterODX as `default`, and it is online.
  - A callback with an unknown state goes back to `/login/` with "Sign-in not completed".
  - A request from another origin gets no CORS header.
  - Both plugins answer 404.
  - After the nginx reload, `curl -I` gave the expected headers: a public task's `/map/`
    and `/3d/` allow the CKAN portal and send no X-Frame-Options; `/dashboard/`,
    `/login/`, `/iframe/map/` and the public `/iframe/map/` send SAMEORIGIN.

  Deviations and notes:
  - **node-odx-1:** it already had no group or user view permissions and no tasks, so
    taking it out of service changed nothing. It stays registered, and the API reports
    `default: false` for it.
  - **Port 8000:** Compose publishes it on all interfaces, but it gave no answer from
    outside TACC, so `WO_NUM_PROXIES=2` went ahead. Binding it to 127.0.0.1
    (`WO_PORT=127.0.0.1:8000`) would make that certain. Not done. Will (2026-12-04): leave
    it as it is, because the site works through nginx.
  - **Plugins:** GCP Interface and Diagnostic were turned off by setting
    `app_plugin.enabled` to false before the restart.
  - **Host nginx:** the live site file differs from `setup.sh`: it has extra `robots.txt`
    and upload-limit locations. Neither location sets its own headers, so the server-level
    headers reach every path. Will applied the change with a guarded script: expected lines
    checked, backup taken, `nginx -t` run, then a reload.
  - **CKAN agent outage:** merging the agent's approval fix (agents PR #6) rebuilt its
    image from unpinned dependencies. The build got fastapi 0.165.1, and the pod answered
    every request with 500 from about 18:48 to 19:33 UTC. Agents PR #7 makes the image
    install the versions pinned in `uv.lock`.
  - **Still owed for Release 1's exit criteria:** a signed-in, look-only browser check of
    the changed screens in production, and the merge rehearsal.

### 2026-12-04 · Release 2 follow-ups from the workstreams

- **HPC access page (WS1.5).** The sidebar's HPC access entry opens a status page at
  `/hpc-access/` instead of the dashboard. It shows the TACC sign-in, job access on each
  required system (with the one-click setup), and the user's allocations. It reuses the
  existing `/api/tapis/hpc-access/` and `/api/tas/allocations/` calls; no new API.
  Upstream call site UX-22.
- **Measure tool (WS1.4, view-2).** The fork's own "Measure distance" ruler (MAP-01) and
  its "Last measurement" box are removed; the measure plugin's tool is the only one. Kept
  as planned unless Will asks for the box back.
- **Missing mesh (WS1.4, view-8).** The disabled "Textured model: not produced" option on
  every 3D view without a mesh is accepted.
- **Quality and run time (WS1.3, setup-2).** Softer wording, and the suggestion is capped:
  the Options step explains the slower dense stage without a multiplier; the Compute step
  suggests a run time that never exceeds the queue's and the node's limit, and says when
  the limit cut it.
- **TACC colours (WS1.1).** Will asked for a review of TACC's Core-Styles library
  (v2.59). Links and the focus ring take TACC's link blue #3D6ACC (5.08:1 on white) instead
  of #1F6FA8. On tinted boxes (alerts, notices) it drops to about 4.2, so links there use
  TACC's main blue #003399. TACC's success green (#26885F, 4.40 with white text), warning
  text (#996F0A, 4.53) and grey (#707070, 4.50 on light grey) fail or sit at the limit, so
  the fork keeps its own. The production Theme change is #3498DB → #3D6ACC. Release 3
  (WS3.1) aims to match TACC's portals: Roboto, TACC buttons, possibly its icon set.
- **Active version choice (WS1.7, view-5).** The Train tab has a checkbox, "Show the new
  version in the 3D view when it is ready", checked by default and offered only when a
  version is already shown. Unchecked, the finished run becomes a version without
  replacing the shown one; the notice before Train then names what that run removes
  (the shown version stays exempt, so the new run takes one of the 5 slots). Uses
  `SplatRun.make_active` from migration 0066; lifecycle spec D-y.
- **Pre-PR QA of the whole Release 2 diff (2026-12-04).** Three independent reviews: the
  lifecycle commits (spec D-x), WS1.1 to WS1.4 and WS1.5 to WS1.8, plus WS1.7 make_active and
  the §F sign-in. No security finding. Fixed: failure advice fitted to the queue the task ran
  on, and a time-limit message beats "Killed" (0853779c); "Copied" only after a real copy;
  the support email body capped; text attributes on the HPC access page; Guided GCPs
  `reapply=false`; the "Not updating" flash after a restart; retention wording (7734f097);
  `make_active` null and the 401-only sign-in answer (7383a499). Accepted as they are: the
  3D view reads `ept.json` once before Potree (same URL and cookies, after a HEAD request
  that succeeded); the failed-splat dismissal is per browser, not per user (documented in
  `SplatFailure.js`); "Hide" reuses upstream's delete error text. Left for Release 3:
  `Toggle` as a real button (Space key, `aria-expanded` on the expand toggle); the unused
  `memoryError`/`friendlyTaskError` state in `TaskListItem.jsx`; one `SUPPORT_EMAIL`
  constant; the "safer first try" run-time line when the user's run time is already longer;
  `ViewNotice` resetting when its text changes; `max-concurrency` in the Review summary.
- **User guide (WS1.9).** Approved: a new public repo `In-For-Disaster-Analytics/WEBODM_USERGUIDE`
  (MkDocs, built-in theme, `gh-pages` branch, like `DYNAMO_USERGUIDE`), published with the
  Release 2 deploy.

### 2026-12-05 · Release 2 deployment

- **ClusterODX (lifecycle spec, rollout step 2).** At about 02:00 UTC a look-only check found
  no queued, running or not-yet-sent tasks, no pending actions and no active splat runs. The
  ClusterODX job registry held one open record: a development test job from 23:02 UTC whose
  WebODM task had already failed. It failed in processing: an 897-image split-merge run on
  `vm-small`, where one submodel's feature detection crashed. The restart did not affect it.
  After backing up the configuration and the job registry, `fcf696d` was pushed to master as
  a fast-forward from `bdc5ca1`, `worker.cancelUnknownJobs: true` was set in the Tapis
  configuration, and `./restart.sh` ran at 02:03 UTC. ClusterODX restored the one job record,
  its node and 12 routes, and WebODM shows the node online.
- **WebODM (rollout step 3).** PR #84 merged as 2365b8fa. After a database dump and a `.env`
  backup, production ran `./webodm.sh liveupdate`, then `./webodm.sh restart`, at about
  02:14 UTC. Migration 0066 is applied: the four `Task` columns and `SplatRun.make_active`,
  default true. The webapp lost the migrate race to the worker and logged "column already
  exists", which is harmless, as before. `/hpc-access/` sends signed-out visitors to sign in,
  the bundles link to the user guide, and the webapp and worker logs have no tracebacks.
- **Theme.** The Theme colours were exported first (a backup on the host). The link colour
  (`tertiary`) changed from #3498DB to #3D6ACC. Correction (2026-12-05, found while drafting
  the WS3.1 spec): nothing changed on screen. The Theme CSS uses `tertiary` only for links,
  `.progress-bar-success` and map popup links, and `fork.css` loads after it and overrides
  all three, so core links have shown #3D6ACC since the Release 2 deploy. The record now
  matches what renders. WS3.1 decides what `tertiary` drives (its Q2).
- **Lifecycle flag (rollout step 6).** A second look-only check found nothing queued, running
  or pending. `WO_TASK_LIFECYCLE_V2=YES` was added to `.env`, and production restarted at
  about 02:17 UTC. Both the webapp and the worker read YES.
- **User guide.** The four lifecycle-flag markers became page text, with each quoted label
  checked against 2365b8fa, and the site was redeployed.
- **Watch until 2026-12-12.** Exit criterion: no task stuck in "Cancel requested" past the
  24-hour give-up without a staff decision. Rollback: the flag OFF and a restart (lifecycle
  spec, rollback plan).
- **Still owed:**
  - a real task on the development queue in a signed-in session, with the flag on;
  - the signed-in walk-through of the user guide;
  - a signed-in, look-only check of the changed screens.

### 2026-12-05 · Release 3 started

- **Approved by Will (2026-12-05, "i approve").** Release 2's workstream issues #67 to #75
  are closed with a pointer to PR #84. #65 and #66 (WS0.5, WS0.6) stay open until the
  lifecycle watch ends on 2026-12-12. Release 3 starts now. WS3.1 ships in it (Open
  question 7).
- **How it is built.** As in Release 2: one worktree and one local commit per workstream
  (`ux/r3-ws21` to `ux/r3-ws25`, from `ux/release-3`), each with its own audit stack, then
  cherry-picked onto `ux/release-3`. WS3.1 is Major, so its spec,
  `docs/design/2026-12-05-theme-tokens.md`, needs Will's approval before any code, and it is
  built after the WS2.x commits land, because it touches every stylesheet.
- **UX ids reserved:** WS2.1 UX-37 to UX-40; WS2.2 UX-41 to UX-45; WS2.3 UX-46 to UX-48;
  WS2.4 UX-49; WS2.5 UX-50.
- **The six items deferred from Release 2's QA are assigned:**
  - WS2.1: the unused `TaskListItem` state, the "safer first try" line, and
    `max-concurrency` in the Review summary;
  - WS2.2: `Toggle` as a real button, and the `ViewNotice` reset;
  - WS2.3: one `SUPPORT_EMAIL` constant.
- **Release 3 ships only after** the Release 2 watch ends (2026-12-12) and Will's run on the
  development queue has passed.
- **WS3.1 spec approved (Will, 2026-12-05).** `docs/design/2026-12-05-theme-tokens.md`,
  revision 3, after a design review and architect and skeptic reviews. Release 3 takes the
  trimmed scope:
  - the `--wo-` tokens (`--fork-*` renamed after the WS2.x commits land);
  - the Theme colours emitted as tokens with fallbacks;
  - a non-blocking contrast warning on Theme save;
  - Roboto (Inter stays as the fallback);
  - a fixed danger red, #C0392B;
  - white text on coloured buttons.

  Plugin and core-file conversion, the z-index map and the TACC button layout come later.
- **WS2.5 cost line (Will, 2026-12-05).** The line before Train shows the node, the time limit
  and "up to ~X SU", without an allocation name. ClusterODX charges every splat job to the
  one allocation in its splat configuration, and its node-size list does not report it.
  Naming it waits for a ClusterODX change.

### 2026-12-05 · Release 3 integration (WS2.1 to WS2.5)

- **All five WS2.x commits are on `ux/release-3`** (local, not pushed): WS2.4 `5a3a9324`,
  WS2.5 `caa38f19`, WS2.1 `a562d0f7`, WS2.3 `f335518d`, WS2.2 `4a4f01b0`. Appendix A is
  ticked when the Release 3 PR merges, as in Release 2.
- **Tests on the integrated branch:** Jest 112 suites / 866 tests pass; the full browser
  check run (`scripts/ux-audit/checks.py`, lifecycle flag on, fresh seed) has 391 passed and
  0 failed.
- **UX ids used:** WS2.1 UX-37 to UX-39 (UX-40 unused); WS2.2 UX-41 to UX-45; WS2.3 UX-46 to
  UX-48. WS2.4 and WS2.5 changed fork-owned files only and needed no id. WS3.1 starts at UX-49.
- **Audit harness fix (`9869df5b`).** Opening a node's page refreshes the node from its host,
  which replaced the seeded Lonestar6 options and broke every later wizard check. The seed
  adds an unreachable spare node, which researchers cannot see, for the node-page checks.
- **WS2.2 deviation: Downloads sizes.** The workstream read sizes with HEAD requests. On this
  server a HEAD is not cheap: the ZIP downloads (`all.zip`, tiles, textured model, 3D Tiles)
  are zipped from a folder on every request, files under 100 MB are read into memory, and
  gunicorn's sync worker still iterates (and for files sends) the body. The list now sizes
  single files only, with a one-byte `Range` read (the total is in `Content-Range`), and
  never requests a ZIP. A browser check enforces it.
- **WS2.2 decisions for Will:** the terrain toggle's coverage pre-check is a client heuristic
  (UTM zones 13–15); a real check needs a small API field. After the pre-PR QA it is a hint,
  not a stop: outside those zones the toggle stays on offer and the server decides, so a
  catalog that grows past Texas is not blocked by the browser. Sizes would be cheaper as an
  API field, if an API change is ever allowed.
- **WS2.3 notes:** Confirm on the CKAN dialog is gated on the client only (the server half
  was out of scope); the gate copies the server's "record is ready" text. The rebuilt plugin
  bundles (`ckan`, `upstream`, `embeddings`) were built in the audit container: rebuild and
  re-check them at merge. `FormDialog` now has `role="dialog"`, which affects every form
  dialog.
- **WS2.1 choices:** the head of a version group is the newest completed version; a failed
  create shows its error above the wizard, which stays open; the staged import button reads
  "Choose settings and start".
- **WS3.1** is built in `ux/r3-ws31` from `4a4f01b0`, in two phases: phase A (the Roboto
  licence and page weight, the expected-differences list for Will, the `--fork-*` rename and
  the non-visual token code); phase B (the visible changes and the look-regression pass) after
  Will approves the list, as the WS3.1 spec requires. The rename also covers
  `coreplugins/guidedgcp/public/workspace.css`, which WS2.4 added after the spec was written.
- **WS3.1 done (2026-12-05).** Will approved the expected-differences list, the old-red fix
  (`.theme-color-button-danger`) and the TACC User Portal as the third reference page. All
  WS3.1 commits are on `ux/release-3`; its spec is Implemented. Look pass: no change outside
  the approved list on 17 screen/role snapshots, no new axe contrast violations.
- **Pre-PR QA (2026-12-05).** Backend suite, base `2365b8fa` against `ux/release-3`: 804 and
  827 tests, the same 58 failures and errors by name on both sides (the known password-login
  tests; login is Tapis-only), so no new failure. An independent QA review found no blocker,
  no permission change and no CSS injection path, and two should-fix items, both fixed: the
  site-wide key handler activated on every auto-repeat of a held key and on modified keys
  (now once per press, modifiers and IME left alone), and the terrain hint above. Nits left
  as they are: the CKAN panel reads `publish-status` once per mount; `TerrainPanel`,
  `SplatsDialog` and `ComputePlanText` (fork-owned) carry no `Fork (UX-nn)` marker; a newer
  queued or running version sits behind the completed head (UX-37, for the release notes).

### 2026-12-05 · Release 3 deployment

- **Shipped early, on Will's word (2026-12-05, "ok push and deploy").** The plan held Release
  3 until the Release 2 watch ended (2026-12-12) and Will's development-queue run had passed;
  Will chose to ship it now. Release 3 does not touch the lifecycle code, and the watch
  continues to 2026-12-12.
- **Before:** the final full browser check run on `8d8b38fb` had 391 passed and 0 failed. A
  look-only check on production found nothing queued, running or pending and no active splat
  run. The `.env` and a database dump were backed up on the host
  (`~/backups/*-pre-ux-release3-20261205-0412*`).
- **Deploy.** PR #85 merged as `e7f54ec3`. Production ran `./webodm.sh liveupdate` (a
  fast-forward from `2365b8fa`, images built, no build errors) and `./webodm.sh restart` at
  about 04:20 UTC, then cleared the `theme_css` fragment. No migration.
- **Checks after (look-only):** all containers up; no traceback in the webapp or worker logs;
  both processing nodes online. The public login page carries the `--wo-` token block with
  the production Theme values (`--wo-header-bg: #222222`, `--wo-text: #222222`,
  `--wo-btn-primary: #2c3e50`) and the Roboto preload; `fork.css?v=r3`, `Roboto.css?v=r3`, the
  Roboto 400 latin file and its licence are served, and `fork.css` has no `--fork-` left. The
  served bundles contain the Release 3 strings (task list, map and 3D views, the key-handler
  fix, the terrain hint, the splat cost line). Production rebuilt the CKAN and Upstream
  plugin bundles from source during the image build, so the bundles built in the audit
  container are not used there; the served ones contain the new strings.
- **Release 3 exit criteria.** Every ID in Appendix A is ticked. The theme token spec is
  implemented and the Theme form warns about pairs below 4.5:1. "Plugins use the tokens" is
  not met: Will chose the trimmed scope (WS3.1 Q13, Q16), which defers plugin conversion.
- **Follow-ups (not a further release in this plan):**
  - WS3.1 deferred scope: plugin colours on `--wo-*` (`ckan`, `embeddings`, `upstream`, then
    `guidedgcp`), the z-index map, TACC's button layout, removing Inter, TACC's icon set
    (after a licence and glyph check), the 3D viewer.
  - Server-side halves: a terrain coverage field (the browser hint knows only UTM 13–15),
    the CKAN Confirm gate on the server, an asset size field for the Downloads panel.
  - A11Y-3: an axe sweep of the pages outside the map and 3D views (the ~81 links were not
    re-measured).
  - User guide: check it for the renamed and moved controls ("Copy as new task", "Choose
    settings and start", the "Add data" menu, the Downloads panel, version groups, the
    Sensors control).
  - Close #65 and #66 after the watch (2026-12-12) if nothing is stuck in "Cancel requested".
  - Still owed by Will: the signed-in user guide walk-through; a signed-in look at the changed
    screens. The end-to-end run with the flag on is done (2026-12-07, below).

### 2026-12-05 · Release 3 issues

- **Approved by Will (2026-12-05, "yes do both").** Release 3's workstream issues #76 to #81
  are closed with a pointer to PR #85. The comments on #77, #78, #80 and #81 name their
  follow-ups or deviation (the list above).
- **#41 and #43 stay open, with a progress comment each.**
  - #41: the Downloads panel and the missing-mesh note exist, but the task from the original
    report has not been checked against them.
  - #43: "What changed" compares versions in a group only. Tasks made with "Copy as new
    task" and in-place reruns have no comparison view.
- **This record waits.** It is on the local branch `ux/post-release-3` and is pushed with the
  next change, not as a documentation-only PR.

### 2026-12-05 · Lifecycle watch: a timed-out job left its task running

- **What happened.** Will's 6-hour run (task 45701b5d, Tapis job ae1b9a43, 2 nodes, normal
  queue) reached its Slurm wall limit at 18:45Z (Tapis `SCHEDULER_TIMEOUT`). The owner's
  token held by ClusterODX had expired, so ClusterODX never read the job's end. At 19:43Z its
  offline sweep removed the silent worker and its routes without failing the task. From then
  on `/info` answered "no task table entry", and WebODM, with `WO_TASK_LIFECYCLE_V2` on, held
  the task as running (with the flag off, the same answer fails the task). This is the
  failure the watch was for; #65 stays open.
- **Fixed in ClusterODX (Will: "yes do 1 now").** be19c23 on the fork's `master` (fast-forward,
  no PR): the offline sweep fails the tasks routed to a worker it removes, with "Tapis job
  <uuid> stopped answering for N minutes, so its worker was removed. The job most likely
  reached its time limit. Check the job in Tapis." 44 suites pass; one QA review (no
  blocker). Deployed 2026-12-05 23:22Z after a look-only check (no open job record, no active
  task but the stuck one, no splat run), with backups `~/backups/*.pre-offline-fail-20261205-232156.json`.
  It does not reach the stuck task, whose route was already gone: it needs "Mark canceled
  (staff)".
- **WebODM side, brought forward (Will, 2026-12-05: "go ahead wwith fix 2 then i'll reset";
  first planned for the next release). UX-51, shipped with this record:**
  - after 10 minutes in which the node has not reported on a queued or running task, its
    editors get `node_silent_since` and the row says "Not reporting since <time>" (today only
    staff could tell, through the staff clear);
  - the task is then polled at most once a minute, and WebODM's warning is logged at most once
    an hour (it was every tick, ~25,000 worker log lines in 3.5 h with the wrapper's own lines);
  - a FAILED answer for a task whose cancel is pending ends it as canceled: a cancel of a
    routed task goes to the worker and leaves no cancel state in ClusterODX, so the new
    failure reaches a task the user was cancelling (QA review). The node's last output is
    still added to the console;
  - a restart, a resume or a re-queue after an outage ends the silence; a task with no node
    task, or one being removed, never shows it; other connection errors are still logged
    every time.
  The task is still held, never failed, while the node does not report (G4). One QA review
  of UX-51 (no blocker, three should-fix items, all fixed: the last three points above).
  Kept after review: CANCELED, not FAILED, for a cancel that meets a failed job, because the
  owner asked to stop it and the error text stays in the task's message and console.
- **UX-51 deployed** 2026-12-06 00:07Z: PR #86 merged (24191439), `liveupdate` and `restart`
  after a look-only check (no active task, no migration), with backups
  `~/backups/env-pre-ux51-20261205-2358` and `webodm-pre-ux51-20261205-2358.dump`. After the
  restart: nodes 1 and 4 online, no traceback, the new notice in the served bundle. The stuck
  task 45701b5d was already canceled when the deploy began, so the notice was not seen on it.
  The user guide (`while-it-runs.md`, 788681c) and the DSO architecture page (2b2520b) were
  updated.

### 2026-12-06 · The failure ClusterODX wrote could not be read (UX-52)

- **What happened.** Will restarted task 45701b5d with a 12-hour limit (Tapis job c8aa6a5f).
  The worker went silent at 12:50Z, about 12 hours after the job started. At 13:52Z
  ClusterODX's offline sweep (be19c23) failed the task as designed. Its answer for the failed
  task has no `imagesCount`, which pyodx's `TaskInfo` requires, so every WebODM poll raised
  `KeyError: 'imagesCount'` (a traceback every 5 s) and the task stayed running, with "Not
  reporting since" from UX-51.
- **Fixed in WebODM (Will: "yes do 1 now").** UX-52: the wrapper fills a missing `imagesCount`
  with 0, and an answer it still cannot read is an error answer (held, polled once a minute,
  logged once an hour) instead of a crash. ClusterODX keeps the failed task in memory for two
  days, so after this deploy WebODM reads it and the task fails with ClusterODX's message.
- **ClusterODX side, next restart:** the complete failed status, in the same restart as the
  per-job token keeper (design `2026-12-06-tapis-job-token-keeper.md` in ClusterODX, Will:
  "start the design"). The keeper follows DYNAMO's: a valid user token mints its own
  successor with `POST /v3/tokens`, so ClusterODX can keep a token for each job until it ends
  and read Tapis's own reason (TIMEOUT) instead of guessing. The restart waits until WebODM
  has read the failure, since a restart drops it.
- **UX-52 deployed** 2026-12-06 16:33Z: PR #87 merged (3f34b035), `liveupdate` and `restart`
  after a look-only check, with backups `~/backups/env-pre-ux52-20261206-1625` and
  `webodm-pre-ux52-20261206-1625.dump`. No traceback after the restart. Will had restarted
  task 45701b5d at about 16:31Z (Tapis job deb2911f, 4 nodes, 12 h), so the old failed entry
  was no longer polled and the change to Failed was not seen on it; the new run is read
  normally. ClusterODX is not restarted while that job runs. Not changed:
  failure advice does not read ClusterODX's "most likely reached its time limit" as a time
  limit, since it is a guess; with a usable token the task carries Tapis's own TIMEOUT text.
- **Later, each needs a design:**
  - end a job once its last task has failed. The same task's first run (job 13dab7f5, 4 h on
    `vm-small`) failed after 7 minutes but its worker ran to the wall limit; the worker
    ending itself needs no token;
  - the token problem behind both: the owner's token expires before long jobs end, so nobody
    can read or cancel the job (service identity or refreshed tokens).

### 2026-12-07 · The sign-in page (UX-53)

- **Asked.** Will: "we need to improve the landing page". He chose the sign-in page, with four
  goals: explain the service, show how to get access, link the guide and help, and show example
  outputs. The plan (a mock-up and six points) was presented; Will changed one line of it.
- **Will's change.** The plan's access step said to ask the owner of the default allocation to
  be added. Will: "don't do this. but they can contact dso@tacc.utexas.edu about
  collaborating." The same advice was on the HPC access page and the dashboard banner, so it
  changes there too, and in the user guide.
- **Built.** UX-53: "WebODM at TACC", the four outputs, "Before you sign in" (a TACC account;
  time on Lonestar6, or contact the support address about collaborating), "Sign in with TACC",
  and links to the guide, Getting started, Getting help and the support address. The
  "no sign-in client" error, which the page used to drop, is shown. SEC-1's text-only errors
  and the single-user redirect are kept.
- **Examples.** Will chose two public tasks "for now": C P Boner Road (fe1a55e1, project 6)
  and Fire Training Grounds (ba955119, project 1). Each image is a 640x360 crop of the task's
  orthophoto thumbnail, fetched once and committed, so the page never renders thumbnails per
  visit. Each links to the task's public map.
- **Failure advice too.** Asked whether the advice for an allocation failure ("Ask the owner
  of your allocation whether it is active and has hours left") should point to the support
  address instead, Will: "yes". It now does (`FailureAdvice.js`, UX-03).
- **UX-53 deployed** 2026-12-07 14:04Z (Will: "push and deploy"): PR #88 merged (4e4c7b7d),
  `liveupdate` and `restart` after a look-only check (no active tasks), with backups
  `~/backups/env-pre-ux53-20261207-1355` and `webodm-pre-ux53-20261207-1355.dump`. No traceback
  after the restart. The live sign-in page shows the new content, both examples load,
  `fork.css?v=r4` carries the new rules, and the built bundles carry the new wording and no
  longer the old. The user guide was published the same day with `mkdocs gh-deploy`; that also
  published the UX-51 section from 2026-12-06, which had been pushed but not published.
- **End-to-end run with the flag on: done.** Will: "The whole last run worked as well"
  (2026-12-07). Task 45701b5d, restarted 2026-12-06 about 16:31Z as Tapis job deb2911f (normal
  queue, 4 nodes, 12 h), ran to completion with `WO_TASK_LIFECYCLE_V2` on, after UX-51 and
  UX-52. This is the test plan's end-to-end check that was owed since 2026-12-05. The
  development queue was asked for only because it is the quickest and cheapest; it is not
  required.

### 2026-12-07 · Sign-in examples open their viewer (UX-54)

- **Asked.** Will: "make the Fire Training Grounds the 3d rendering. Can we make the two
  examples interactive on the landing page?" The options were viewers that load with the
  page, or a dialog that opens a viewer on click. The recommendation was the dialog: the
  sign-in page stays light, a phone visitor loads no point cloud they did not ask for, and
  without JavaScript each card is still a link to the full page. Will: "i like your
  recommendation."
- **Built.** UX-54. Each card shows a still, the title and "Explore the map" or "Explore in
  3D". A click opens a dialog with the task's public iframe page, an "Open full page" link and
  Close. The iframe is created on the click and removed when the dialog closes; focus goes
  back to the card. The script opens only `/public/task/<id>/iframe/(map|3d)/` pages, and a
  click with a modifier key still opens the full page. Fire Training Grounds now opens its 3D
  view; its still is a screenshot of that view. It has a point cloud only, so the viewer
  shows "Textured model: not produced".
- **Checked.** Backend `test_sign_in_page`, `test_theme_render` and
  `test_tapis_login_redirect` (31) pass; the full suite (860) fails the same 58 tests, by
  name, as on the UX-53 branch (the password-login tests; sign-in is Tapis-only). In Chrome (desktop and phone sizes), the local stack's
  sign-in page was opened at the production address, with only the changed files served
  locally, so each dialog loaded production's public viewer as it will after the deploy. Both
  viewers loaded: the map with its orthophoto, the 3D view with the whole point cloud. Escape
  and Close remove the viewer and return focus to the card. axe reports no violations with
  the dialog closed or open (the viewer's own page excluded). A Cmd-click opens the full page
  in a new tab, and without JavaScript the card goes to the full page.
- **Found, and fixed outside this repo: 429s on a first 3D load.** The 3D viewer loads its
  point cloud as many small files under `/api/.../assets/`. In the first runs here, a first
  load got a few 429 answers from the host in front of WebODM (4 in each run), and the page
  logged an error for each; the cloud still looked whole. This was already the case on the
  public 3D page and for signed-in users. A host change on 2026-12-07 (Will's decision,
  outside this repo) removed them: afterwards the public 3D page and the dialog's
  `/iframe/3d/` page each loaded the point cloud with no 429. One asset, missing on that
  task, answers 404 as before.

## User feedback / decisions

- 2026-12-04, Will: "I think we should build a plan to fix your audit."
- 2026-12-04, Will's answers:
  - scope: "All 70, merge-friendly";
  - fast-track: "No, follow the plan";
  - node-odx-1: "Retire it";
  - issues: "Yes, after approval".
- 2026-12-04, Will: "we want a few prs and deployments as possible".
- 2026-12-04, Will's answers:
  - Q12: "not right now they don't but they will";
  - Q15: "public download is fine";
  - Q10: "yes";
  - Q4: "nothing, no";
  - Q2: "yes";
  - Q13: "can you do this locally?".
- 2026-12-04, Will's answers:
  - Q1: "yes to your recommendation";
  - Q8: "you build";
  - Q3: "yes";
  - Q5: "look them up and recommend them to me";
  - Q9: "your recommendation is good";
  - Q11: "the only public will be owned by me its fine";
  - Q6: "none to the official webodm";
  - Q14: "your recommendation is fine".
- 2026-12-04, Will: support "should go to dso@tacc.utexas.edu"; he asked whether WebODM
  should have its own documentation site, like Upstream and MINT.
- 2026-12-04, Will: "ok i approve lets get started".
- 2026-12-04, Will, on WS0.4: new tasks "should start on clusterODX thats registered".
- 2026-12-04, Will's answers after the reviews:
  - sign-in state fix in Release 1: "yes" (SEC-7);
  - contours and object detection need sign-in: "yes" (SEC-8);
  - check the agent's side: "yes" (SEC-9);
  - low-priority items: "what are my options?";
  - push timing: "it will be fine it will be within minutes" (push, PR and deploy in one
    sitting; no deploy from an unpushed branch);
  - deploy-window steps: "yes";
  - CKAN previews may frame the public pages: "yes".
- 2026-12-04, Will's answers on the follow-ups:
  - fix the publishing agent itself: "yes";
  - short links: "a" (leave them);
  - `ALLOWED_HOSTS`: "c" (now, in Release 1);
  - remove the old local audit stack on port 8791: "yes" (done).
- 2026-12-04, Will's answers on the Release 2 workstream questions:
  - HPC access: "Build an HPC access status page.";
  - the fork's measure tool: "what measure tool?" (explained; removal kept);
  - "Textured model: not produced" on every 3D view without a mesh: "yes";
  - quality run time suggestion: "Soften the wording and cap it.";
  - create the user guide repo and turn on GitHub Pages: "yes".
  - bind port 8000 to the host only: "we have access to webodm.tacc.utexas.edu and it
    works why would i change anything?" (left as it is).
  - one line about the Release 1 SEC-6 change in the Release 2 announcement: "skip it".
  - TACC Core-Styles colours: links and the focus ring use TACC's link blue #3D6ACC, and
    links inside tinted boxes TACC's main blue #003399; the production Theme's link colour
    becomes #3D6ACC in the Release 2 window; Release 3's theme work matches TACC's portals:
    "do it".
- 2026-12-07, Will: "we need to improve the landing page": the sign-in page, to explain the
  service, show how to get access, link the guide and help, and show example outputs.
- 2026-12-07, Will, on the plan's "ask the allocation owner to add you": "don't do this. but
  they can contact dso@tacc.utexas.edu about collaborating."
- 2026-12-07, Will: the allocation failure advice points to the support address: "yes";
  examples: tasks fe1a55e1 and ba955119 "for now".
- 2026-12-07, Will: "make the Fire Training Grounds the 3d rendering. Can we make the two
  examples interactive on the landing page?"; on the click-to-open dialog: "i like your
  recommendation."

## Appendix A · Finding register

IDs are `<area>-<n>`, numbered in the order of the audit page's tables (severity first). Ticked 2026-12-04 at the Release 2 merge: Release 1 (WS0.1 to WS0.4, deployed) and the WS1.x findings (Release 2). WS0.5 and WS0.6 ticked 2026-12-05, when `WO_TASK_LIFECYCLE_V2` was turned on in production. view-4, A11Y-3 and the Release 3 findings (WS2.1 to WS2.5, WS3.1) ticked 2026-12-05 at the Release 3 merge (PR #85).
Evidence: "Local stack" = reproduced on the local audit stack; "Production" = seen on production
(rows also confirmed there are marked "+ prod"). "Done" is ticked as PRs merge.

### Set up a run (11)

| ID | Sev | Finding | Owner | Effort | Evidence | Workstream | Done |
|---|---|---|---|---|---|---|---|
| setup-1 | High | Double-clicking Next submits the job without Review. | Fork | S | Local stack | WS0.2 | ☑ |
| setup-2 | High | The recommended run time ignores the chosen quality. | Fork | S | Local stack | WS1.3 | ☑ |
| setup-3 | High | The wizard picks its processing node at random. | Upstream | S | Production | WS0.4 | ☑ |
| setup-4 | High | Missing HPC access does not stop Start. | Fork | S | Code | WS0.2 | ☑ |
| setup-5 | Medium | Review shows internal flags. | Fork | S | Local stack + prod | WS1.3 | ☑ |
| setup-6 | Medium | The 280 px map and the Name and Node fields repeat on every step. | Fork | M | Local stack + prod | WS2.1 | ☑ |
| setup-7 | Medium | Queue limits are hidden. | Fork | S | Code | WS1.3 | ☑ |
| setup-8 | Medium | A failed create discards the files and choices. | Upstream | S | Local stack | WS2.1 | ☑ |
| setup-9 | Medium | "No usable processing nodes" gives researchers admin instructions | Upstream | S | Local stack | WS1.3 | ☑ |
| setup-10 | Medium | Allocation wording and gating. | Mixed | M | Code | WS2.1 | ☑ |
| setup-11 | Low | The wizard's Cancel is red and sits beside Back and Next | Fork | S | Local stack + prod | WS1.3 | ☑ |

### Wait (5)

| ID | Sev | Finding | Owner | Effort | Evidence | Workstream | Done |
|---|---|---|---|---|---|---|---|
| wait-1 | High | No Lonestar6 job state. | Mixed | L | Local stack | WS0.6 | ☑ |
| wait-2 | High | Progress can't be seen or heard. | Upstream | S | Local stack | WS1.8 | ☑ |
| wait-3 | Medium | Nothing helps the user leave and come back. | Mixed | M | Code + prod | WS0.6 | ☑ |
| wait-4 | Medium | A row looks live when it is stale. | Upstream | S | Code | WS1.8 | ☑ |
| wait-5 | Medium | The phone layout drops meaning. | Upstream | S | Local stack + prod | WS1.8 | ☑ |

### Recover (11)

| ID | Sev | Finding | Owner | Effort | Evidence | Workstream | Done |
|---|---|---|---|---|---|---|---|
| recover-1 | High | Failure hints appear only with Task Output switched on. | Upstream | M | Local stack + prod | WS1.2 | ☑ |
| recover-2 | High | The hints are written for Docker. | Mixed | M | Code | WS1.2 | ☑ |
| recover-3 | High | "Canceled" shows even when the Lonestar6 cancel failed. | Mixed | M | Code, re-checked | WS0.5 | ☑ |
| recover-4 | High | "Resume" or "Restart from stage" can silently become a full rerun. | Upstream | M | Code, re-checked | WS0.5 | ☑ |
| recover-5 | High | Some submission errors retry forever with no message. | Mixed | S | Code, re-checked | WS0.5 | ☑ |
| recover-6 | High | The credential panel can contradict the backend. | Fork | S | Code + prod | WS0.5 | ☑ |
| recover-7 | High | A node outage silently resubmits queued runs. | Upstream | M | Code | WS0.5 | ☑ |
| recover-8 | Medium | The HPC box overlaps the task details, and Task ID is listed twice. | Fork | S | Local stack + prod | WS1.8 | ☑ |
| recover-9 | Medium | Raw errors in a narrow cell. | Mixed | S | Local stack + prod | WS1.2 | ☑ |
| recover-10 | Medium | Cancel is one click, styled primary, and listed first in the ⋯ menu | Upstream | S | Code | WS0.2 | ☑ |
| recover-11 | Low | Generic messages | Upstream | S | Code | WS1.2 | ☑ |

### Iterate (6)

| ID | Sev | Finding | Owner | Effort | Evidence | Workstream | Done |
|---|---|---|---|---|---|---|---|
| iterate-1 | High | Edit resets the compute plan, and Save writes it to the task. | Fork | S–M | Code | WS1.3 | ☑ |
| iterate-2 | High | Compute-only changes never reach the restart advice. | Fork | M | Code | WS1.3 | ☑ |
| iterate-3 | Medium | Every edit takes four steps. | Fork | S | Code | WS1.3 | ☑ |
| iterate-4 | Medium | The restart advice contradicts its own button. | Fork | S | Code | WS1.3 | ☑ |
| iterate-5 | Medium | Versions can't be compared (#43), and the newest hides the finished one. | Fork | M–L | Local stack | WS2.1 | ☑ |
| iterate-6 | Low | Two ideas of a copy | Mixed | S | Code | WS2.1 | ☑ |

### Guided GCPs (11)

| ID | Sev | Finding | Owner | Effort | Evidence | Workstream | Done |
|---|---|---|---|---|---|---|---|
| gcp-1 | High | Text renders at 8–9 px. | Fork | S | Production | WS1.6 | ☑ |
| gcp-2 | High | A point with 29 marks is treated as having one. | Fork | M | Production | WS1.6 | ☑ |
| gcp-3 | Medium | A draft with no heights is described as a horizontal-only correction. | Fork | S | Production | WS1.6 | ☑ |
| gcp-4 | Medium | Opening Guided GCPs on the GCP run starts from nothing. | Fork | S | Production | WS1.6 | ☑ |
| gcp-5 | Medium | Guided GCPs is offered where it can't finish | Fork | S | Local stack + prod | WS1.6 | ☑ |
| gcp-6 | Medium | The work sits 7,000 px down the page. | Fork | M | Production | WS2.4 | ☑ |
| gcp-7 | Medium | Grey buttons look disabled. | Fork | S | Production | WS1.6 | ☑ |
| gcp-8 | Medium | The viewer does not take focus. | Fork | S | Production | WS1.6 | ☑ |
| gcp-9 | Low | Camera dots cover the ground you pick on. | Fork | S | Production | WS1.6 | ☑ |
| gcp-10 | Low | Point names break mid-word | Fork | S | Production | WS1.6 | ☑ |
| gcp-11 | Low | Guided GCP feedback appears off screen. | Fork | S | Code | WS2.4 | ☑ |

### View and export (14)

| ID | Sev | Finding | Owner | Effort | Evidence | Workstream | Done |
|---|---|---|---|---|---|---|---|
| view-1 | High | The main DSM and DTM Export button produces a coloured image, not elevations. | Upstream | S | Code, re-checked + prod | WS1.4 | ☑ |
| view-2 | High | Two measure tools with the same icon. | Fork | S–M | Local stack + prod | WS1.4 | ☑ |
| view-3 | High | The layer panel fails with a keyboard or screen reader. | Upstream | M | Code | WS2.2 | ☑ |
| view-4 | High | Splat training: "Cancel" stops a paid Lonestar6 run in one click, and its cost is never shown before Train. | Fork | S–M | Code + prod | WS0.2 + WS2.5 | ☑ |
| view-5 | High | Splat failures vanish and versions are deleted silently. | Fork | S | Code | WS1.7 | ☑ |
| view-6 | High | The 3D sidebar can't be used from the keyboard | Upstream | M | Code | WS2.2 | ☑ |
| view-7 | Medium | The top-right corner is overloaded. | Mixed | M | Local stack + prod | WS2.2 | ☑ |
| view-8 | Medium | A missing mesh is unexplained (#48) | Upstream | S | Local stack + prod | WS1.4 | ☑ |
| view-9 | Medium | Downloads are hard to find on the map (#41). | Upstream | M | Code | WS2.2 | ☑ |
| view-10 | Medium | Fullscreen hides Share, 3D, Snapshot, the opacity slider and the dialogs. | Upstream | S | Inferred | WS1.4 | ☑ |
| view-11 | Medium | No legend or scale bar. | Upstream | M | Code | WS2.2 | ☑ |
| view-12 | Medium | Surface Model and Terrain Model share one icon | Upstream | S | Local stack + prod | WS1.4 | ☑ |
| view-13 | Medium | Terrain is unexplained. | Fork | M | Code | WS2.2 | ☑ |
| view-14 | Medium | 3D load failures are silent or crash. | Mixed | S | Code | WS1.4 | ☑ |

### Share and publish (5)

| ID | Sev | Finding | Owner | Effort | Evidence | Workstream | Done |
|---|---|---|---|---|---|---|---|
| share-1 | High | Opening Share makes the task or project public. | Upstream | S–M | Code, re-checked | WS0.1 | ☑ |
| share-2 | High | CKAN publish makes the task public before it publishes, and never reverts. | Fork | M | Code, re-checked | WS0.1 | ☑ |
| share-3 | Medium | CKAN Confirm is enabled before the proposal is ready | Fork | M | Code | WS2.3 | ☑ |
| share-4 | Medium | The Upstream ⚙ appears on every map | Fork | M | Code | WS2.3 | ☑ |
| share-5 | Low | Shared links lack context. | Fork | S–M | Code | WS2.3 | ☑ |

### Navigation and plugins (7)

| ID | Sev | Finding | Owner | Effort | Evidence | Workstream | Done |
|---|---|---|---|---|---|---|---|
| nav-1 | High | GCP Interface is a blank page on production. | Fork | S | Production | WS0.3 | ☑ |
| nav-2 | Medium | Researchers see Processing Nodes and Embeddings. | Mixed | S–M | Local stack | WS1.5 | ☑ |
| nav-3 | Medium | CKAN and Embeddings dialogs bypass the core modal. | Fork | M | Code | WS2.3 | ☑ |
| nav-4 | Medium | Error pages don't help. | Upstream | S | Code | WS1.5 | ☑ |
| nav-5 | Medium | The shared project's "Delete" only hides it | Upstream | S | Local stack | WS1.5 | ☑ |
| nav-6 | Medium | Two GCP tools, and Diagnostic, for everyone. | Mixed | S | Production | WS1.5 | ☑ |
| nav-7 | Low | The About page is upstream WebODM only | Fork | S | Code | WS1.5 | ☑ |

### Outside the finding tables (15)

| ID | Sev | Finding | Owner | Effort | Evidence | Workstream | Done |
|---|---|---|---|---|---|---|---|
| SEC-1 | High | Reflected DOM XSS on /login/: `oauth_error` and `oauth_error_description` are built into HTML and passed to `$()` (`login.html:49-59`) | Fork | S | Code (not run in a browser) | WS0.1 | ☑ |
| SEC-2 | High | Non-GET task routes skip the permission check for public tasks (`api/tasks.py:589-591`): CKAN chat start/message/confirm, splat export and overlay convert are writable without `change_project`, some anonymously; plugin task routes unaudited | Mixed | M | Code (security review) | WS0.1 | ☑ |
| SEC-3 | Medium | Upstream plugin puts `station.name` and sensor types into tooltip HTML unescaped (`coreplugins/upstream/public/app.jsx:500`) | Fork | S | Code | WS0.1 | ☑ |
| SEC-4 | Medium | Open redirect after login: unvalidated `next` goes into `redirect_after` (`login.html:27`, `tapis_login.html:11`, `tapis_auth.py:70-71`) | Fork | S | Code (security review) | WS0.1 | ☑ |
| SEC-5 | Medium | HTML sinks: layer name in popup HTML (`Map.jsx:626`), GCP parse errors (`NewTaskPanel.jsx:285`), `state.error` (`EditTaskForm.jsx:779`) | Mixed | S | Code (security review) | WS0.1 | ☑ |
| SEC-6 | High | CORS echoes any origin with credentials allowed, and the session cookie has no SameSite (`settings.py:289-291`) | Upstream | S | Code + prod (anonymous curl) | WS0.1 | ☑ |
| SEC-7 | Medium | The Tapis sign-in callback accepts a `state` that another browser started (`api/tapis_oauth2.py`) | Fork | S | Code (security re-review) | WS0.1 | ☑ |
| SEC-8 | Medium | Signed-out visitors can start contour and object-detection jobs on public tasks | Upstream | S | Code (security re-review) | WS0.1 | ☑ |
| SEC-9 | Medium | The CKAN chat could reach the agent's publish step without Confirm & Publish | Fork | S | Code (agent repo) | WS0.1 | ☑ |
| SEC-10 | Low | `ALLOWED_HOSTS` is `*` (`settings.py:72`) | Upstream | S | Code (security re-review) | WS0.1 | ☑ |
| A11Y-1 | High | Every page blocks pinch-zoom (`maximum-scale=1`, `base.html:25`) | Upstream | S | Local stack + prod (axe) | WS1.1 | ☑ |
| A11Y-2 | High | The focus ring is hidden (`a:focus{outline:none}`) | Upstream | S | Code | WS1.1 | ☑ |
| A11Y-3 | Medium | About 81 `javascript:void(0)` links act as unnamed buttons | Mixed | M | Local stack (axe) | WS1.1 + WS2.2 | ☑ |
| STYLE-1 | High | Five theme colour pairs fail contrast (secondary buttons 2.56, links 3.15, muted 3.10, success 2.41, warnings 2.05) | Mixed | S | Local stack + prod | WS1.1 | ☑ |
| STYLE-2 | Medium | No shared style variables: 39 hex colours, 27 font sizes, 34 `!important`, 4 icon systems | Mixed | L | Code | WS3.1 | ☑ |

## Appendix B · Workstream index

| Workstream | Issue | Release | Findings | Count |
|---|---|---|---|---|
| WS0.1 | #61 | 1 | share-1, share-2, SEC-1, SEC-2, SEC-3, SEC-4, SEC-5, SEC-6, SEC-7, SEC-8, SEC-9, SEC-10 | 12 |
| WS0.2 | #62 | 1 | setup-1, setup-4, recover-10, view-4 | 4 |
| WS0.3 | #63 | 1 | nav-1 | 1 |
| WS0.4 | #64 | 1 | setup-3 | 1 |
| WS0.5 | #65 | 2 | recover-3, recover-4, recover-5, recover-6, recover-7 | 5 |
| WS0.6 | #66 | 2 | wait-1, wait-3 | 2 |
| WS1.1 | #67 | 2 | A11Y-1, A11Y-2, A11Y-3, STYLE-1 | 4 |
| WS1.2 | #68 | 2 | recover-1, recover-2, recover-9, recover-11 | 4 |
| WS1.3 | #69 | 2 | setup-2, setup-5, setup-7, setup-9, setup-11, iterate-1, iterate-2, iterate-3, iterate-4 | 9 |
| WS1.4 | #70 | 2 | view-1, view-2, view-8, view-10, view-12, view-14 | 6 |
| WS1.5 | #71 | 2 | nav-2, nav-4, nav-5, nav-6, nav-7 | 5 |
| WS1.6 | #72 | 2 | gcp-1, gcp-2, gcp-3, gcp-4, gcp-5, gcp-7, gcp-8, gcp-9, gcp-10 | 9 |
| WS1.7 | #73 | 2 | view-5 | 1 |
| WS1.8 | #74 | 2 | wait-2, wait-4, wait-5, recover-8 | 4 |
| WS1.9 | #75 | 2 | none (the user guide) | 0 |
| WS2.1 | #76 | 3 | setup-6, setup-8, setup-10, iterate-5, iterate-6 | 5 |
| WS2.2 | #77 | 3 | view-3, view-6, view-7, view-9, view-11, view-13, A11Y-3 | 7 |
| WS2.3 | #78 | 3 | share-3, share-4, share-5, nav-3 | 4 |
| WS2.4 | #79 | 3 | gcp-6, gcp-11 | 2 |
| WS2.5 | #80 | 3 | view-4 | 1 |
| WS3.1 | #81 | 3 (or 4) | STYLE-2 | 1 |

