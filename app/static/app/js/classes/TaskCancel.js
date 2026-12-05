import { _, interpolate } from './gettext';
import statusCodes from './StatusCodes';

// Fork (UX-03, recover-10): say what canceling a task loses before it happens.
// A task sent through Tapis carries tapis-* options; its job runs on Lonestar6.
const runsOnLonestar6 = task => Array.isArray(task.options) &&
  task.options.some(o => o && typeof o.name === 'string' && o.name.indexOf('tapis-') === 0);

export default {
  runsOnLonestar6,

  confirmText(task){
    if (task.status === null || task.status === undefined){
      return _("Cancel this task? It will not be sent for processing.");
    }
    if (runsOnLonestar6(task)){
      return _("Cancel this task? This asks Lonestar6 to stop the job. Its place in the queue is lost once it stops.");
    }
    return task.status === statusCodes.QUEUED ?
      _("Cancel this task? It leaves the processing queue.") :
      _("Cancel this task? This stops processing; the work done so far is lost.");
  },

  // Fork (UX-34, D11): the staff clear marks a held task canceled without asking Tapis, so
  // staff check the job there first. `task.staff_clear` names why the task is held.
  staffClearConfirmText(task){
    const job = task.tapis_job_id ? interpolate(_("job %(id)s"), {id: task.tapis_job_id}) : _("the task's job");
    let why;
    if (task.staff_clear === 'submission_unconfirmed'){
      why = _("Lonestar6 did not confirm that this task was submitted, so a job may exist.");
    }else if (task.staff_clear === 'cancel_not_confirmed'){
      why = _("The cancel of this task was not confirmed.");
    }else{
      why = _("The processing service has not answered for this task.");
    }
    return why + " " + interpolate(_("Check %(job)s in Tapis and cancel it there if it is still running. Then mark this task canceled? WebODM will stop tracking the job."), {job});
  }
};
