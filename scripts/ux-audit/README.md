# UX audit harness

Tools for checking WebODM's user interface before and after a change. The
UI/UX audit of December 2026 used them, and the remediation plan
(`docs/design/2026-12-04-ui-ux-audit-remediation.md`) uses them to reproduce each
finding and to verify each release.

There are two parts:

- **A local stack.** A disposable WebODM on `127.0.0.1`, built from your working
  tree, seeded with realistic projects and tasks and one user per role.
  `capture.py` takes screenshots and runs axe-core accessibility scans.
- **Look-only production checks.** A browser window on production that a person
  signs in to. Check scripts attach to it and block every request that would
  change anything.

Everything these tools write goes to `.cache/` and `out/`, which git ignores.
Never commit them: they hold session keys and, for production, other people's
data.

## Requirements

- Docker.
- A WebODM webapp image (`UX_AUDIT_IMAGE`). The source is mounted from your
  working tree, so the image only supplies the runtime. If it is older than the
  source, `stack/start.sh` installs missing Python modules at boot.
- A `node_modules` folder built for this repo (`UX_AUDIT_NODE_MODULES`; defaults
  to the repo's own). The main bundles are built on the host with it.
- Python 3 with Playwright:

  ```sh
  python3 -m venv .cache/venv
  .cache/venv/bin/pip install playwright
  .cache/venv/bin/playwright install chromium
  ```

## Local stack

```sh
export UX_AUDIT_IMAGE=webodm/webodm_webapp          # or a locally built image
export UX_AUDIT_NODE_MODULES=/path/to/WebODM/node_modules
./up.sh      # snapshot, webpack build, containers ux-audit-*, wait for boot
./seed.sh    # users, projects, tasks; writes .cache/seed.json
.cache/venv/bin/python capture.py            # or: capture.py dashboard wizard
.cache/venv/bin/python checks.py             # release checks; or: checks.py ws01
./down.sh    # remove the containers, their volumes and the network
```

`checks.py ws03` opens the in-app PDF report, so it needs a browser with a PDF
viewer: point `UX_AUDIT_CHROME` at Playwright's full Chromium (`chromium-*`), not
the headless shell.

The stack runs with `WO_DEBUG=YES`, so Django shows its own technical 404 page. To check
the 403 and 404 pages (`checks.py ws15`), start it with `UX_AUDIT_DEBUG=NO ./up.sh`
(`runserver --insecure` still serves the static files).

The Release 2 task lifecycle is off by default. To check it (`checks.py lifecycle`),
start the stack with `UX_AUDIT_TASK_LIFECYCLE=YES UX_AUDIT_DEBUG=NO ./up.sh`: the Lonestar6
status is read from the cache, which needs `WO_DEBUG=NO`. `seed.sh` adds the project
"Lifecycle: Lonestar6 states" with one task per held state. No worker runs, so the states
stay as seeded; the staff clear check changes one of them, so run `./seed.sh` again before
repeating it.

`up.sh` serves on `http://127.0.0.1:8792` (`UX_AUDIT_PORT`). Containers are
named `ux-audit-*` (`UX_AUDIT_PREFIX`). Run `up.sh` again after changing code;
it re-snapshots the working tree, including uncommitted changes.

The stack sets `WO_DSO_AGENT_URL` to `http://dso-agent.invalid`, an address
that never resolves, so the CKAN publish button appears as it does in
production while no request can reach a real agent. Checks stub the agent's
answers in the browser. Set `UX_AUDIT_DSO_AGENT_URL` to use a real agent.

Do not set `WO_LOCAL_DEV_SKIP_AUTH`: it makes every API call run as a
superuser, which hides what other roles see.

### Seeded roles

| User | What it can do |
|---|---|
| `researcher` | Owns the main projects |
| `colleague` | Owns a project shared read-only with `researcher` |
| `editor` | View and change on "Bastrop County wildfire survey" |
| `viewer` | View only on that project |
| `other` | Signed in, no permissions |
| `staff` | Staff and superuser |
| (none) | Signed out: `browser(role=None)` |

"Public demo" holds one public task, for checking what signed-out visitors can
do. `.cache/seed.json` lists each role's session key and the seeded task IDs.

The TACC allocation and HPC-access endpoints are stubbed in the browser, because
the local stack has no Tapis credentials. Pass `hpc=HPC_MISSING` to
`browser()` to see the "HPC access missing" states.

### Writing a check

```python
from lib import browser, base, shot, axe, task_path

with browser(role='viewer') as page:
    page.goto(base() + task_path('ridge_v1', 'map'), wait_until='networkidle')
    shot(page, 'viewer-map')
    axe(page, 'viewer-map')
```

## Look-only production checks

These run only with the agreement of the person who signs in.

```sh
.cache/venv/bin/python prod.py window    # a person signs in in this window
# ... run check scripts that use `with prod() as page:` ...
.cache/venv/bin/python prod.py stop      # closes the window
```

Inside `with prod() as page:`, every request other than GET, HEAD and OPTIONS
is aborted before it is sent, and listed when the block ends. A POST that only
computes something can be let through with `prod(allow=[r'regex'])`. Clicking
a control that changes only what the page holds in memory is safe; reload the
page to discard it.

Screenshots and scans go to `out/prod/`. Keep them private, and share them only
with the agreement of the person who signed in.

### Counting public items

`prod_public_count.py` counts public and public-edit projects and tasks by
owner, inside a read-only transaction that it checks by attempting an update.
Run it on the WebODM host only with approval; the comment at its top has the
command. Its output names users, so keep it out of GitHub, the repo and shared
notes.

`prod_node_tasks.py` does the same for one processing node (`NODE`, default
`node-odx-1`): who can see it, its tasks by status, and the tasks that are
queued, running or not yet sent. Same rules: read-only, run with approval, keep
the output private.
