import { _ } from './gettext';
import statusCodes from './StatusCodes';

// Fork (UX-32): what to say when a request to the processing node was not completed.
// `short` is for the task row, `text` for the expanded task.
const notices = {
  cancelNotConfirmed: {
    short: () => _("Cancel not confirmed"),
    text: () => _("Cancel not confirmed; the Lonestar6 job may still be running. The cancel is sent again until the processing node confirms it.")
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

const pick = key => ({ key, short: notices[key].short(), text: notices[key].text() });

export default {
  // The notices to show for a task, most important first.
  forTask(task){
    const list = [];
    if (task.cancel_requested_at && task.status !== statusCodes.CANCELED) list.push(pick('cancelNotConfirmed'));
    if (task.needs_tapis_login && task.status !== statusCodes.CANCELED) list.push(pick('needsTapisLogin'));
    if (task.node_notice && notices[task.node_notice]) list.push(pick(task.node_notice));
    return list;
  }
};
