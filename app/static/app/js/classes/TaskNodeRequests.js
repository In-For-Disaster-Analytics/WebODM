import { _, interpolate } from './gettext';
import statusCodes from './StatusCodes';
import { SUPPORT_EMAIL } from './Support';

// Fork (UX-51): "Dec 5, 1:43 PM" in the viewer's locale; the raw value if it cannot be read
const shortTime = iso => {
  const d = new Date(iso);
  return isNaN(d.getTime()) ? String(iso) : d.toLocaleString([], {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'});
};

// Fork (UX-32): what to say when a request to the processing node was not completed.
// `short` is for the task row, `text` for the expanded task.
const notices = {
  cancelNotConfirmed: {
    short: () => _("Cancel requested"),
    text: () => _("Cancel requested. Lonestar6 has not confirmed that the job stopped. The cancel is sent again until it does.")
  },
  // Fork (UX-36): the node declined the cancel, or answered that it failed (task.cancel_state)
  cancelDeclined: {
    short: () => _("Sign in to finish cancel"),
    text: () => _("Sign in to Tapis to finish the cancel. The cancel stays requested.")
  },
  cancelFailed: {
    short: task => task.cancel_reason ?
      interpolate(_("Cancel did not go through: %(reason)s. Retrying."), {reason: task.cancel_reason}) :
      _("Cancel requested"),
    text: task => task.cancel_reason ?
      interpolate(_("Cancel did not go through: %(reason)s. Retrying."), {reason: task.cancel_reason}) :
      _("Cancel requested. Lonestar6 has not confirmed that the job stopped. The cancel is sent again until it does.")
  },
  // Fork (UX-51): the node has not reported on this queued or running task for a while
  // (task.node_silent_since, sent to the task's editors with the lifecycle flag on)
  nodeSilent: {
    short: task => interpolate(_("Not reporting since %(time)s"), {time: shortTime(task.node_silent_since)}),
    text: task => interpolate(_("Lonestar6 has not reported on this task since %(time)s. The job may have ended, for example at its time limit. WebODM keeps checking. If this does not change, write to %(email)s."),
                              {time: shortTime(task.node_silent_since), email: SUPPORT_EMAIL})
  },
  needsTapisLogin: {
    short: () => _("Needs Tapis login"),
    text: () => _("This task needs a Tapis login. Sign in again, then restart or resume the task.")
  },
  request_declined: {
    short: () => _("Request not accepted"),
    text: () => _("The processing node did not accept a request for this task. The task status is unchanged.")
  },
  remove_not_confirmed: {
    short: () => _("Remove not confirmed"),
    text: () => _("The processing node did not confirm the removal, so the task was kept. Try again later.")
  }
};

const pick = (key, task = {}) => ({ key, short: notices[key].short(task), text: notices[key].text(task) });

// Fork (UX-34): a task that ended (finished first, failed, canceled) has no cancel to wait for,
// even if `cancel_requested_at` is still set
const ENDED = [statusCodes.COMPLETED, statusCodes.FAILED, statusCodes.CANCELED];

export default {
  ENDED,

  // The notices to show for a task, most important first.
  forTask(task){
    const list = [];
    if (task.cancel_requested_at && ENDED.indexOf(task.status) === -1){
      // Fork (UX-36): `cancel_state` is sent only with the lifecycle flag on
      const key = task.cancel_state === 'declined' ? 'cancelDeclined' :
                  task.cancel_state === 'failed' ? 'cancelFailed' : 'cancelNotConfirmed';
      list.push(pick(key, task));
    }
    if (task.node_silent_since && ENDED.indexOf(task.status) === -1) list.push(pick('nodeSilent', task)); // Fork (UX-51)
    if (task.needs_tapis_login && task.status !== statusCodes.CANCELED) list.push(pick('needsTapisLogin'));
    if (task.node_notice && notices[task.node_notice]) list.push(pick(task.node_notice));
    return list;
  }
};
