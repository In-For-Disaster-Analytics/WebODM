import { _ } from './gettext';

// Fork (UX-47, share-3): the rules of the "Publish to CKAN" dialog that do not need a
// browser, so they can be tested alone. coreplugins/ckan/public/CKANPublishPanel.jsx uses
// them.

// The text WebODM's chat views send when the agent has a finished record waiting for
// approval (READY_TO_CONFIRM in coreplugins/ckan/api_views.py). Keep the two the same.
export const READY_TO_CONFIRM = 'The record is ready. Review it, then use Confirm & Publish.';

// Confirm & Publish is allowed only once the agent's latest reply is that message: while
// it still asks a question (for instance which organisation to use), there is nothing to
// publish yet.
export function proposalReady(lastAgentText){
  return typeof lastAgentText === 'string' && lastAgentText.trim() === READY_TO_CONFIRM;
}

export function canConfirm({ ready, loading, locked, publishing, needsConsent, agreed }){
  if (!ready || loading || locked || publishing) return false;
  return !needsConsent || !!agreed;
}

// A short, plain message for a failed request. The server's own text is used when it
// wrote one for people (every error the CKAN views return is plain); otherwise the
// status decides.
export function requestError(xhr){
  const status = xhr && xhr.status;
  const body = xhr && xhr.responseJSON && xhr.responseJSON.error;
  if (status === 404) return _("You need edit access to this project to publish its tasks.");
  if (typeof body === 'string' && body) return body;
  if (!status) return _("Could not reach WebODM. Check your connection and try again.");
  if (status === 401) return _("You are signed out. Sign in again, then try again.");
  if (status === 403) return _("You do not have permission to publish this task.");
  return _("Something went wrong. Try again in a minute.");
}

// What the dialog shows once the status poll says a publish has finished, or stopped.
export function statusErrorText(error){
  if (typeof error === 'string' && error.trim()) return error;
  return _("Publishing did not finish. Try again.");
}
