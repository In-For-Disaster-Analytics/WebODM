import { _ } from './gettext';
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
  }
};
