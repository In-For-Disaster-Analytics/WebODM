# CKAN Publish Plugin

Adds a **Publish to CKAN** button to completed WebODM task pages. Clicking it opens a chat panel where the DSO agent proposes dataset metadata; after review the user confirms and the plugin registers the task outputs as a CKAN dataset on `ckan.tacc.utexas.edu`.

Publishing is mediated entirely through `dso-agent-api` — WebODM never calls CKAN directly.

## Requirements

- The logged-in user must have authenticated with Tapis (via the WebODM Tapis OAuth2 login flow). A valid `TapisOAuth2Token` must exist for their account.
- The user needs edit rights (`change_project`) on the task's project. Viewers, including anyone viewing a public task, get a 404 from the chat routes, as for any task they cannot change.
- The `dso-agent-api` pod must be reachable from the Django container at `WO_DSO_AGENT_URL`.

## Configuration

All configuration is via environment variables in `.env` or your Docker Compose override.

| Variable | Required | Description |
|---|---|---|
| `WO_DSO_AGENT_URL` | **Yes** | Base URL of the DSO agent API (e.g. `https://dso-agent-api.pods.portals.tapis.io`). Plugin is hidden when unset. |
| `WO_URL` | **Yes** | Externally reachable base URL of this WebODM instance (e.g. `https://webodm.tacc.utexas.edu`). Used to construct CKAN resource download URLs when no HTTP request context is available (e.g. inside the Celery worker). |
| `TAPIS_BASE_URL` | Yes (for auth) | Tapis tenant base URL (e.g. `https://portals.tapis.io`). Set by the Tapis OAuth2 integration. |
| `TAS_URL` | No | TACC TAS API base URL. Used to look up user email from TACC username when the Django user record has no email. Falls back gracefully if unset. |
| `TAS_SERVICE_USERNAME` | No | TAS service account username for email lookups. |
| `TAS_SERVICE_PASSWORD` | No | TAS service account password for email lookups. |

## How it works

1. User clicks **Publish to CKAN** on a completed task page.
2. Django proxies a `POST /v1/ckan-registration/runs` call to `dso-agent-api` carrying task metadata (title, notes, tags, spatial bbox, temporal coverage, output file URLs).
3. The agent proposes a CKAN dataset record and streams back a markdown summary in the chat panel.
4. The user reviews and edits the proposal via chat. If the task is private, they tick the box saying that publishing makes it public, then click **Confirm & Publish**.
5. A Celery task (`apply_ckan_publish`) sends an apply+REGISTER instruction to the agent, which creates the CKAN package and registers all output files as remote URL resources.
6. The resulting CKAN dataset URL is stored on `Task.ckan_url` and shown in the UI, and the task is made public (see below).

A conversation belongs to the user who started it. `chat/message` and `chat/confirm` answer 403 for another user's `thread_id`, or for an older one after the panel was reopened.

Publishing happens only through **Confirm & Publish**. `chat/message` does not forward a message the agent would take as approval: the word `REGISTER` (any case), or any reply while the agent waits for publish approval (a `requires_action` of type `ckan_apply_approval_required`). Both answer 409 with "To publish, use Confirm & Publish. To change the record, start a new conversation." When the agent pauses for approval, the chat shows "The record is ready. Review it, then use Confirm & Publish." instead of the agent's own text. Starting a new conversation clears the pause. Only one message per task is with the agent at a time; a second one meanwhile gets 409 "Wait for the reply to your last message." If a message reached the agent but its reply was lost (a timeout or an agent error), the chat assumes the agent is waiting for approval. A message that is not text gets 400.

A task is published once at a time. `chat/confirm` takes a lock that the Celery task releases when it ends (or after 15 minutes, if a worker is lost). While it is held, `chat/start`, `chat/message` and `chat/confirm` answer 409.

Errors from requests to the agent are reported as "The publishing agent is unavailable"; the WebODM log has the details, which include the agent's address.

On re-publish, the previously used CKAN `owner_org` is remembered in the plugin data store so the agent skips the org-selection step.

## Assets registered in CKAN

Output files are registered as **remote URL resources** pointing back to WebODM's download endpoints — no files are uploaded to CKAN. This avoids the 100 MB CKAN upload limit. The agent registers these links without fetching them.

## Visibility

The CKAN links only work for people who are not signed in if the task is public. So:

- For a private task, `chat/confirm` needs `make_public: true` in its body; the panel sends it when the user ticks the box. Without it the call answers 400.
- The task is made public only after CKAN returns the dataset URL. If publishing fails, the task keeps the visibility it had.
- `publish-status` tells users with edit rights `was_public` and `made_public`, so they can tell whether this publish changed the task.

`publish-status` can be read by anyone who can view the task, including visitors to a public task. They get the state, the message (for a partial publish, only a count such as "Registered 1 of 2 resources.") and the dataset URL. Users with edit rights also get the error text, the organisation and the agent's resource failure texts; others see "Publishing failed." The conversation's `thread_id` and its owner are never returned.

If the publish job cannot be queued, `chat/confirm` answers 503 and records the error. A record left at "publishing" by a job that stopped (its lock is gone and it has not changed for 5 minutes) is reported as failed.
- Unpublishing does not exist yet; to take the links down, turn off the task's public link in Share.

Publishable asset types: orthophoto, DSM, DTM, point cloud (LAZ/LAS/PLY), textured model (ZIP), processing report (PDF), and all-outputs archive. Intermediate files (cameras.json, shots.geojson, etc.) are excluded. Two HTML viewer links (Web Map Viewer, 3D Model Viewer) are also registered.

## Running the tests

```bash
./webodm.sh test backend app.tests.test_ckan_plugin
```
