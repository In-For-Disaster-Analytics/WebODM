import { _, interpolate } from './gettext';
import statusCodes from './StatusCodes';

// Fork-only file (WS0.6, task lifecycle): tells the user, while the page is open, that a task
// they are watching reached a final state. The tab title changes, and a browser notification
// is shown only if permission was already granted. Both happen only while the user is away
// from the page (hidden or not focused); a user looking at the page sees the row change. This
// never asks for permission, and denied or unsupported notifications are silent. No email.

const FINAL = [statusCodes.COMPLETED, statusCodes.FAILED, statusCodes.CANCELED];
const isFinal = status => FINAL.indexOf(status) !== -1;

const outcomeText = (status, name) => {
  if (status === statusCodes.COMPLETED) return interpolate(_("%(name)s finished"), {name});
  if (status === statusCodes.FAILED) return interpolate(_("%(name)s failed"), {name});
  return interpolate(_("%(name)s was canceled"), {name});
};

let baseTitle = null;
let restoreBound = false;
const RESTORE_EVENTS = ['focus', 'click', 'keydown'];

const restoreTitle = () => {
  if (baseTitle !== null) document.title = baseTitle;
  baseTitle = null;
  RESTORE_EVENTS.forEach(e => window.removeEventListener(e, restoreTitle));
  document.removeEventListener('visibilitychange', onVisibility);
  restoreBound = false;
};

const onVisibility = () => { if (!document.hidden) restoreTitle(); };

const userIsAway = () => !!document.hidden ||
  (typeof document.hasFocus === 'function' && !document.hasFocus());

export default {
  isFinal,

  // Call with the status a task had and the task as just refreshed. Does nothing unless the
  // task moved from a non-final status to a final one.
  statusChanged(oldStatus, task){
    if (isFinal(oldStatus) || !isFinal(task.status) || !userIsAway()) return false;
    const name = task.name ? task.name : interpolate(_("Task #%(number)s"), {number: task.id});
    const text = outcomeText(task.status, name);

    if (baseTitle === null) baseTitle = document.title;
    document.title = "● " + text + " - " + baseTitle;
    if (!restoreBound){
      restoreBound = true;
      RESTORE_EVENTS.forEach(e => window.addEventListener(e, restoreTitle));
      document.addEventListener('visibilitychange', onVisibility);
    }

    if (typeof window.Notification === 'function' && window.Notification.permission === 'granted'){
      try{ new window.Notification(text); }catch(e){ /* some browsers refuse the constructor: stay silent */ }
    }
    return true;
  },

  restoreTitle
};
