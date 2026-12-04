import React from 'react';
import PropTypes from 'prop-types';
import { _, interpolate } from '../classes/gettext';
import statusCodes from '../classes/StatusCodes';

// Fork-only file (WS0.6, task lifecycle): the Lonestar6 run state of a task, read from the
// read-only `tapis_*` task fields. The server computes `tapis_state` and `tapis_stale`, so no
// status mapping is kept here. Without `tapis_state` (flag off, old node, or a viewer who may
// not see node details) the component renders nothing and the row stays as it was.
//
// `part="state"` is one status line (for TaskStatus `extraLines`); `part="details"` is the
// queue, submit time and job ID (for TaskStatus `secondary`).

// States that say what the job is doing now. While a cancel is only requested, the cancel
// notice owns that message, so these are not repeated next to it.
const LIVE_STATES = ['preparing', 'queued', 'running', 'archiving', 'blocked', 'not_checked'];

const stateWords = {
  preparing: () => _("Lonestar6: preparing the job"),
  queued: () => _("Lonestar6: waiting in the queue"),
  running: () => _("Lonestar6: running"),
  archiving: () => _("Lonestar6: saving the results"),
  blocked: () => _("Lonestar6: waiting for resources"),
  finished: () => _("Lonestar6: finished"),
  cancelled: () => _("Lonestar6: canceled"),
  failed: () => _("Lonestar6: failed"),
  unconfirmed: () => _("Lonestar6: could not confirm that the job was submitted"),
  not_checked: () => _("Lonestar6: not checked yet")
};

const formatTime = iso => {
  if (!iso) return null;
  const d = new Date(iso);
  return isNaN(d.getTime()) ? null : d.toLocaleString(); // same style as the other times in the row
};

class TaskRunStatus extends React.Component {
  static propTypes = {
    task: PropTypes.object.isRequired,
    part: PropTypes.oneOf(['state', 'details']),
    // Not carried by the task JSON yet (the bound and the staff clear are built in WP8/WP12/WP14).
    // Until a field tells the row, callers leave these unset and the lines do not render.
    cancelBoundExceeded: PropTypes.bool,   // "Could not confirm that the job stopped."
    canceledByStaff: PropTypes.bool        // "Canceled by staff. Check job <id> in Tapis."
  };

  static defaultProps = { part: 'state' };

  // True when the task JSON carries a Lonestar6 state to show
  static isAvailable(task){
    return !!task && typeof task.tapis_state === 'string' && task.tapis_state !== '';
  }

  static cancelPending(task){
    return !!task.cancel_requested_at && task.status !== statusCodes.CANCELED;
  }

  // The status line, or null when there is nothing to say (for example a live state while a
  // cancel is requested)
  static stateText(task, { cancelBoundExceeded, canceledByStaff } = {}){
    if (!TaskRunStatus.isAvailable(task)) return null;
    const state = task.tapis_state;
    const raw = task.tapis_status;
    const jobId = task.tapis_job_id;

    if (canceledByStaff && jobId) return interpolate(_("Canceled by staff. Check job %(id)s in Tapis."), {id: jobId});

    // The last read failed: say what was last known, not a state that may have changed
    if (task.tapis_stale){
      const when = formatTime(task.tapis_status_at || task.tapis_last_checked_at);
      if (raw && when) return interpolate(_("Last known: %(status)s at %(time)s."), {status: raw, time: when});
      if (raw) return interpolate(_("Last known: %(status)s."), {status: raw});
      return _("Lonestar6 status is not available right now. Still checking.");
    }

    if (cancelBoundExceeded && LIVE_STATES.concat('unknown').indexOf(state) !== -1){
      return _("Could not confirm that the job stopped.");
    }

    if (state === 'unknown'){
      return raw ? interpolate(_("Lonestar6 reported: %(status)s. Still checking."), {status: raw})
                 : _("Lonestar6 status is not known. Still checking.");
    }

    if (TaskRunStatus.cancelPending(task) && LIVE_STATES.indexOf(state) !== -1) return null;

    return stateWords[state] ? stateWords[state]() : null;
  }

  render(){
    const { task, part } = this.props;
    if (!TaskRunStatus.isAvailable(task)) return null;

    if (part === 'state'){
      const text = TaskRunStatus.stateText(task, this.props);
      return text ? <span className="task-run-state">{text}</span> : null;
    }

    const submitted = task.tapis_submitted_at ? formatTime(task.tapis_submitted_at) : null;
    const rows = [];
    if (task.tapis_queue) rows.push(<div key="queue" className="task-run-queue">{interpolate(_("Queue: %(queue)s"), {queue: task.tapis_queue})}</div>);
    if (submitted) rows.push(<div key="submitted" className="task-run-submitted">{interpolate(_("Submitted: %(time)s"), {time: submitted})}</div>);
    if (task.tapis_job_id) rows.push(<div key="job" className="task-run-job">{interpolate(_("Lonestar6 job %(id)s"), {id: task.tapis_job_id})}</div>);
    return rows.length ? <div className="task-run-details">{rows}</div> : null;
  }
}

export default TaskRunStatus;
