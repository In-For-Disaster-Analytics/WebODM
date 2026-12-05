import React from 'react';
import '../css/TaskListItem.scss';
import Console from '../Console';
import statusCodes from '../classes/StatusCodes';
import pendingActions from '../classes/PendingActions';
import ErrorMessage from './ErrorMessage';
import EditTaskPanel from './EditTaskPanel';
import { restartTask, isRestartable } from '../classes/TaskRestart';
import AssetDownloadButtons from './AssetDownloadButtons';
import HistoryNav from '../classes/HistoryNav';
import { isTaskActive } from '../classes/TaskVersions';
import PropTypes from 'prop-types';
import TaskPluginActionButtons from './TaskPluginActionButtons';
import MoveTaskDialog from './MoveTaskDialog';
import ManageMediaDialog from './ManageMediaDialog';
import SplatsDialog from './SplatsDialog';
import SplatFailure from '../classes/SplatFailure';
import PipelineSteps from '../classes/PipelineSteps';
import Css from '../classes/Css';
import Tags from '../classes/Tags';
import Utils from '../classes/Utils';
import PdfPopup from './PdfPopup';
import TaskCancel from '../classes/TaskCancel'; // fork (UX-03)
import TaskFailureAdvice from './TaskFailureAdvice'; // fork (UX-03)
import TaskStatus from './TaskStatus'; // fork (UX-29)
import TaskNodeRequests from '../classes/TaskNodeRequests'; // fork (UX-32)
import TaskRunStatus from './TaskRunStatus'; // fork (UX-36)
import TaskNotices from '../classes/TaskNotices'; // fork (UX-36)
import { unitSystem } from '../classes/Units';
import { _, interpolate } from '../classes/gettext';
import { reasonText } from '../classes/RestartAdvice'; // Fork (UX-34)

class TaskListItem extends React.Component {
  static propTypes = {
      history: PropTypes.object.isRequired,
      data: PropTypes.object.isRequired, // task json
      refreshInterval: PropTypes.number, // how often to refresh info
      onDelete: PropTypes.func,
      onMove: PropTypes.func,
      onDuplicate: PropTypes.func,
      hasPermission: PropTypes.func,
      onEdited: PropTypes.func,
      onStatusChanged: PropTypes.func, // called when the task status changes
      onTagClicked: PropTypes.func
  }

  constructor(props){
    super();

    this.historyNav = new HistoryNav(props.history);

    this.state = {
      expanded: this.historyNav.isValueInQSList("project_task_expanded", props.data.id),
      task: {},
      time: props.data.processing_time,
      actionError: "",
      actionButtonsDisabled: false,
      editing: false,
      memoryError: false,
      friendlyTaskError: "",
      pluginActionButtons: [],
      view: "basic",
      showMoveDialog: false,
      actionLoading: false,
      thumbLoadFailed: false,
      displayPdf: false,
      copiedToClipboard: false,
      showMediaDialog: false,
      showSplatsDialog: false,
      splatRun: null, // the in-progress LS6 training run, from a dedicated lightweight poll
      splatFailedRun: null, // Fork (UX-17): the newest run when it failed and is not dismissed
      resumeCheck: null, // Fork (UX-34): the node's answer on resuming this task, read when the Restart menu opens
      lastUpdated: Date.now(), // Fork (UX-29, wait-4): when the row last refreshed successfully
      refreshFailures: 0, // Fork (UX-29, wait-4): consecutive failed refreshes
    }

    for (let k in props.data){
      this.state.task[k] = props.data[k];
    }

    this.toggleExpanded = this.toggleExpanded.bind(this);
    this.consoleOutputUrl = this.consoleOutputUrl.bind(this);
    this.stopEditing = this.stopEditing.bind(this);
    this.startEditing = this.startEditing.bind(this);
    this.checkForCommonErrors = this.checkForCommonErrors.bind(this);
    this.handleEditTaskSave = this.handleEditTaskSave.bind(this);
    this.setView = this.setView.bind(this);

    // Retrieve CSS values for status bar colors
    this.backgroundSuccessColor = Css.getValue('theme-background-success', 'backgroundColor');
    this.backgroundFailedColor = Css.getValue('theme-background-failed', 'backgroundColor');
  }

  shouldRefresh(){
    return isTaskActive(this.state.task);
  }

  loadTimer(startTime){
    if (!this.processingTimeInterval){
      this._timerStart = new Date().getTime();

      this.setState({time: startTime});

      this.processingTimeInterval = setInterval(() => {
        this.setState({time: ((new Date().getTime() - this._timerStart)) + startTime } );
      }, 1000);
    }
  }

  setView(type){
      return () => {
          this.setState({view: type});
      }
  }

  unloadTimer(){
    if (this.processingTimeInterval){
        clearInterval(this.processingTimeInterval);
        this.processingTimeInterval = null;
    }
    if (this.state.task.processing_time) this.setState({time: this.state.task.processing_time});
  }

  componentDidMount(){
    if (this.shouldRefresh()) this.refreshTimeout = setTimeout(() => this.refresh(), this.props.refreshInterval || 3000);

    // Load timer if we are in running state
    if (this.state.task.status === statusCodes.RUNNING) this.loadTimer(this.state.task.processing_time);

    if (this.canHaveSplatRun()) this.probeSplatRun();
  }

  canHaveSplatRun(){
    const task = this.state.task;
    const assets = task.available_assets || [];
    return task.status === statusCodes.COMPLETED && assets.indexOf("georeferenced_model.laz") !== -1 && assets.indexOf("cameras.json") !== -1;
  }

  // Completed tasks never poll their task JSON, and the task list must not query runs per task, so the
  // training chip asks one cheap endpoint: once on mount, then every 15 s only while a run is active.
  probeSplatRun(){
    if (this.splatRunTimeout) clearTimeout(this.splatRunTimeout);
    if (this.splatRunRequest) this.splatRunRequest.abort();
    this.splatRunRequest = $.getJSON(`/api/projects/${this.state.task.project}/tasks/${this.state.task.id}/splats/runs?active=1`)
      .done(json => {
        const run = json && json.run && json.run.active ? json.run : null;
        const previous = this.state.splatRun;
        const failed = json && json.failed_run;
        this.setState({splatRun: run, splatFailedRun: failed && !SplatFailure.isDismissed(failed.id) ? failed : null});
        if (run){
          this.splatRunTimeout = setTimeout(() => this.probeSplatRun(), 15000);
        }else if (previous){
          // The run just finished (or failed): the task's assets may have changed
          this.refresh();
        }
      })
      .fail((xhr, textStatus) => {
        // Aborted on unmount or re-probe: nothing to do. Otherwise keep polling only while a chip
        // is showing, so a transient failure cannot freeze it on a stale state.
        if (textStatus === "abort") return;
        if (this.state.splatRun) this.splatRunTimeout = setTimeout(() => this.probeSplatRun(), 15000);
      });
  }

  // Fork (UX-29): extension points for the Lonestar6 job lifecycle (WS0.5/WS0.6): queue,
  // submitted-at, "Cancel requested" and "needs Tapis login". Return lines (nodes) for
  // `statusExtraLines` and an optional block for `statusSecondary`; TaskStatus renders them
  // under the status.
  // Fork (UX-36): the Lonestar6 run state. Both render nothing unless the task JSON carries
  // `tapis_state`, so a row without the new fields is unchanged. `cancelBoundExceeded` comes
  // from `cancel_state`. A staff clear is shown through `last_error` ("Canceled by staff...").
  statusExtraLines(){
    const task = this.state.task;
    const cancelBoundExceeded = task.cancel_state === 'not_confirmed';
    return TaskRunStatus.stateText(task, {cancelBoundExceeded}) ?
      [<TaskRunStatus key="run-state" task={task} part="state" cancelBoundExceeded={cancelBoundExceeded} />] : [];
  }

  statusSecondary(){
    const task = this.state.task;
    return TaskRunStatus.isAvailable(task) ? <TaskRunStatus task={task} part="details" /> : null;
  }

  refresh(){
    // Fetch
    this.refreshRequest = $.getJSON(`/api/projects/${this.state.task.project}/tasks/${this.state.task.id}/`, json => {
      if (json.id){
        let oldStatus = this.state.task.status;

        this.setState({task: json, actionButtonsDisabled: false, lastUpdated: Date.now(), refreshFailures: 0}); // Fork (UX-29, wait-4)

        // Update timer if we switched to running
        if (oldStatus !== this.state.task.status){
          TaskNotices.statusChanged(oldStatus, this.state.task); // Fork (UX-36): completion notice
          if (this.props.onStatusChanged) this.props.onStatusChanged(this.state.task);

          if (this.state.task.status === statusCodes.RUNNING){
            if (this.console) this.console.clear();
            if (this.basicView) this.basicView.reset();
            this.loadTimer(this.state.task.processing_time);
          }else{
            this.setState({time: this.state.task.processing_time});
            this.unloadTimer();
          }

          // A task that just completed can now carry a splat training chip
          if (this.canHaveSplatRun()) this.probeSplatRun();

          if (this.state.task.status !== statusCodes.FAILED){
            this.setState({memoryError: false, friendlyTaskError: ""});
          }
        }
      }else{
        console.warn("Cannot refresh task: " + json);
      }

      this.setAutoRefresh();
    })
    .fail((result, __, errorThrown) => {
      if (result.status === 404 || errorThrown === "Not Found"){ // Don't translate this one
        // Assume this has been deleted
        if (this.props.onDelete) this.props.onDelete(this.state.task.id);
      }else{
        this.setState(s => ({refreshFailures: s.refreshFailures + 1})); // Fork (UX-29, wait-4)
        this.setAutoRefresh();
      }
    });
  }

  setAutoRefresh(){
    if (this.shouldRefresh()) this.refreshTimeout = setTimeout(() => this.refresh(), this.props.refreshInterval || 3000);
  }

  // Fork (UX-29, wait-4): a task that starts refreshing again (restart, resume) counts "last
  // updated" from then, not from its last refresh before it ended
  componentDidUpdate(prevProps, prevState){
    if (!isTaskActive(prevState.task) && isTaskActive(this.state.task)){
      this.setState({lastUpdated: Date.now(), refreshFailures: 0});
    }
  }

  componentWillUnmount(){
    this.unloadTimer();
    if (this.refreshRequest) this.refreshRequest.abort();
    if (this.refreshTimeout) clearTimeout(this.refreshTimeout);
    if (this.splatRunRequest) this.splatRunRequest.abort();
    if (this.splatRunTimeout) clearTimeout(this.splatRunTimeout);
  }

  // Fork (UX-17, view-5): the failure chip stays until dismissed; opening it shows the reason
  splatFailedChip(){
    const run = this.state.splatFailedRun;
    if (!run) return "";
    const dismiss = () => {
      SplatFailure.dismiss(run.id);
      this.setState({splatFailedRun: null});
    };
    const text = _("Splat training failed");
    return <span className="splat-failed-badge label clickable" title={run.error ? `${text}: ${run.error}` : text}>
      <a href="javascript:void(0)" onClick={() => this.setState({showSplatsDialog: true})}><i className="fa fa-exclamation-triangle fa-fw" aria-hidden="true"></i> {text}</a>
      <button type="button" className="splat-failed-dismiss" title={_("Dismiss")} aria-label={_("Dismiss splat training failure")} onClick={dismiss}><i className="fa fa-times" aria-hidden="true"></i></button>
    </span>;
  }

  splatRunChip(){
    const run = this.state.splatRun;
    if (!run) return "";
    const labels = {
      preparing: _("Preparing splats"),
      submitting: _("Submitting splats to LS6"),
      submission_unknown: _("Checking splat submission"),
      queued: _("Splats queued on LS6"),
      running: _("Training splats"),
      result_ready: _("Finalizing splats"),
      cancel_pending: _("Canceling splat training"),
      importing: _("Converting splats"),
      awaiting_signin: _("Splats: sign in again"),
    };
    let text = labels[run.state] || _("Preparing splats");
    if (run.state === 'running' && run.progress && run.progress.total) text = interpolate(_("Training %(done)s / %(total)s"), {done: run.progress.iteration, total: run.progress.total});
    if (run.owner_signed_in === false && run.is_owner) text = _("Splats: sign in again to follow this run");
    return <span className="splat-training-badge label label-info clickable" title={text} onClick={() => this.setState({showSplatsDialog: true})}>
      <i className="fa fa-circle-notch fa-spin fa-fw"></i> {text}
    </span>;
  }

  toggleExpanded(){
    const expanded = !this.state.expanded;

    this.historyNav.toggleQSListItem("project_task_expanded", this.props.data.id, expanded);

    this.setState({
      expanded: expanded
    });
  }

  consoleOutputUrl(line, download){
    let url = `/api/projects/${this.state.task.project}/tasks/${this.state.task.id}/output/`;
    
    if (download !== undefined){
      url += `?f=raw`;
    }else{
      url += `?f=json`;
    }

    if (line !== undefined){
      url += `&line=${line}&limit=-502`;
    }

    console.log(`[Console] Requesting task output from WebODM API: ${url}`);

    return url;
  }

  thumbnailUrl = () => {
    return `/api/projects/${this.state.task.project}/tasks/${this.state.task.id}/thumbnail?size=164`;  
  }

  hoursMinutesSecs(t){
    if (t === 0 || t === -1) return "-- : -- : --";

    let ch = 60 * 60 * 1000,
          cm = 60 * 1000,
          h = Math.floor(t / ch),
          m = Math.floor( (t - h * ch) / cm),
          s = Math.round( (t - h * ch - m * cm) / 1000),
          pad = function(n){ return n < 10 ? '0' + n : n; };
    if( s === 60 ){
      m++;
      s = 0;
    }
    if( m === 60 ){
      h++;
      m = 0;
    }
    return [pad(h), pad(m), pad(s)].join(':');
  }

  genActionApiCall(action, options = {}){
    return () => {
      const doAction = () => {
        this.setState({actionButtonsDisabled: true});

        let url = `/api/projects/${this.state.task.project}/tasks/${this.state.task.id}/${action}/`;
        $.post(url,
          Object.assign({
            uuid: this.state.task.uuid
          }, options.data || {}) // Fork (UX-34): extra fields, such as the staff clear's confirm
        ).done(json => {
            if (json.success || json.id){
              this.refresh();
              if (options.success !== undefined) options.success(json);
            }else{
              this.setState({
                actionError: json.error || options.defaultError || _("Cannot complete operation."),
                actionButtonsDisabled: false,
                expanded: true
              });
            }
        })
        .fail(jqXHR => {
            // Fork (UX-34): a refused request (409) says why
            const refusal = jqXHR && jqXHR.status === 409 && jqXHR.responseJSON && jqXHR.responseJSON.error;
            this.setState({
              actionError: refusal || options.defaultError || _("Cannot complete operation."),
              actionButtonsDisabled: false
            });
        })
        .always(() => {
            if (options.always !== undefined) options.always();
        });
      }

      if (options.confirm){
        if (window.confirm(options.confirm)){
          doAction();
        }
      }else{
        doAction();
      }
    };
  }

  optionsToList(options){
    if (!Array.isArray(options)) return "";
    else if (options.length === 0) return "Default";
    else {
      return options.map(opt => {
        if (opt.name === "boundary") return `${opt.name}:geojson`;
        else return `${opt.name}:${opt.value}`
      }).join(", ");
    }
  }

  startEditing(){
    this.setState({expanded: true, editing: true});
  }

  stopEditing(){
    this.setState({editing: false});
  }

  copyToClipboard = (text) => {
    if (navigator.clipboard !== undefined){
      navigator.clipboard.writeText(text);
    }else{
      // navigator.clipboard is only available in secure contexts (HTTPS)
      const el = document.createElement('textarea');
      el.value = text;
      el.style.position = 'fixed';
      el.style.opacity = '0';
      document.body.appendChild(el);
      el.select();
      try{
        document.execCommand('copy');
      }finally{
        document.body.removeChild(el);
      }
    }
    this.setState({copiedToClipboard: true});
    if (this._clipboardTimeout){
      clearTimeout(this._clipboardTimeout);
      this._clipboardTimeout = null;
    }
    setTimeout(() => {
      this.setState({copiedToClipboard: false});
    }, 2000);
  }

  checkForCommonErrors(lines){
    for (let line of lines){
      if (line.indexOf("Killed") !== -1 ||
          line.indexOf("MemoryError") !== -1 ||
          line.indexOf("std::bad_alloc") !== -1 ||
          line.indexOf("Child returned 137") !== -1 ||
          line.indexOf("loky.process_executor.TerminatedWorkerError:") !== -1 ||
          line.indexOf("Failed to allocate memory") !== -1){
        this.setState({memoryError: true});
      }else if (line.indexOf("SVD did not converge") !== -1 || 
                line.indexOf("0 partial reconstructions in total") !== -1){
        this.setState({friendlyTaskError: interpolate(_("It looks like there might be one of the following problems: %(problems)s You can read more about best practices for capturing good images %(link)s."), { problems: `<ul>
          <li>${_("Not enough images")}</li>
          <li>${_("Not enough overlap between images")}</li>
          <li>${_("Images might be too blurry (common with phone cameras)")}</li>
          <li>${_("The min-num-features task option is set too low, try increasing it by 25%")}</li>
        </ul>`, link: `<a href='https://docs.webodm.net/references/create-successful-maps' target='_blank'>${_("here")}</a>`})});
      }else if (line.indexOf("Illegal instruction") !== -1 ||
                line.indexOf("Child returned 132") !== -1){
        this.setState({friendlyTaskError: interpolate(_("It looks like this computer might be too old. WebODM requires a computer with a 64-bit CPU supporting MMX, SSE, SSE2, SSE3 and SSSE3 instruction set support or higher. You can still run WebODM if you compile your own docker images. See %(link)s for more information."), { link: `<a href='https://docs.webodm.org/installation/#common-troubleshooting'>${_("this page")}</a>` } )});
      }else if (line.indexOf("Child returned 127") !== -1){
        this.setState({friendlyTaskError: _("The processing node is missing a program necessary to complete the task. This might indicate a corrupted installation. If you built ODM, please check that all programs built without errors.")});
      }
    }
  }

  isMacOS(){
    return window.navigator.platform === "MacIntel";
  }

  handleEditTaskSave(task, { restarted = false } = {}){
    this.setState({task, editing: false});
    if (this.props.onEdited) this.props.onEdited(task);
    // The panel restarted the task after saving it: pick up the pending restart
    if (restarted) this.refresh();
    else this.setAutoRefresh();
  }

  // A new version was created from this task by the edit wizard: the list shows it.
  handleVersionCreated = () => {
    this.setState({editing: false});
    if (this.props.onDuplicate) this.props.onDuplicate();
  }

  handleMoveTask = () => {
    this.setState({showMoveDialog: true});
  }

  handleDuplicateTask = () => {
    this.setState({actionLoading: true});
    this.genActionApiCall("duplicate", { 
        success: (json) => {
            if (json.task){
                if (this.props.onDuplicate) this.props.onDuplicate(json.task);
            }
        },
        always: () => {
            this.setState({actionLoading: false});
        }})();
  }

  // Fork (UX-34): read what the node says about resuming, for the Resume Processing item.
  // The answer carries `gated` only when the server enforces it (flag on).
  loadResumeCheck = () => {
    const { task } = this.state;
    if (!task.uuid || [statusCodes.CANCELED, statusCodes.FAILED].indexOf(task.status) === -1) return;
    $.getJSON(`/api/projects/${task.project}/tasks/${task.id}/resume/`)
      .done(json => this.setState({resumeCheck: json && typeof json === 'object' ? json : null}))
      .fail(() => this.setState({resumeCheck: null}));
  }

  getRestartSubmenuItems(){
    const { task } = this.state;

    // Map rerun-from parameters to display items
    const rfMap = {};
    PipelineSteps.get().forEach(rf => rfMap[rf.action] = rf);

    // Create onClick handlers
    for (let rfParam in rfMap){
      rfMap[rfParam].label = interpolate(_("From %(stage)s"), { stage: rfMap[rfParam].label});
      rfMap[rfParam].onClick = this.genRestartAction(rfParam);
    }

    let items = task.can_rerun_from
            .map(rf => rfMap[rf])
            .filter(rf => rf !== undefined);

    if (items.length > 0 && [statusCodes.CANCELED, statusCodes.FAILED].indexOf(task.status) !== -1){
        // Add resume "pseudo button" to help users understand
        // how to resume a task that failed for memory/disk issues.
        // Fork (UX-34): when the server will refuse a resume (`gated`, flag on), say why instead
        const check = this.state.resumeCheck;
        const refused = !!(check && check.gated);
        // Fork (UX-34, §F): the node refused the sign-in, not the checkpoint (flag on only)
        const signin = !!(check && check.reason === 'signin_required');
        items.unshift({
            label: _("Resume Processing"),
            icon: "fa fa-bolt",
            disabled: refused,
            note: refused ? interpolate(_("Not available: %(reason)s."), { reason: reasonText(check.reason) }) :
                  signin ? (check.signin_self ? _("Sign in again to resume: your Tapis session has expired.") :
                            _("To resume, the user who started this task needs to sign in again: their Tapis session has expired.")) : null,
            onClick: this.genRestartAction(task.can_rerun_from[task.can_rerun_from.length - 1])
        });
    }

    return items;
  }

  genRestartAction(rerunFrom = null, options = {}){
    const doAction = () => {
      const { task } = this.state;
      this.setState({actionButtonsDisabled: true});

      // One PATCH (options with rerun-from), then the restart; the task is not mutated.
      restartTask(task, task.options, rerunFrom)
        .then(taskJson => {
          this.setState({task: taskJson, time: -1});
          this.refresh();
        })
        .catch(err => {
          const restartFailed = err && err.stage === 'restart';
          this.setState({
            task: err && err.task ? err.task : this.state.task,
            actionError: restartFailed
              ? (err.message && err.message !== 'restart' ? err.message : _("Cannot restart task."))
              : interpolate(_("Cannot restart task from %(stage)s."), { stage: rerunFrom || _("the start") }),
            actionButtonsDisabled: false
          });
        });
    };

    return () => {
      if (options.confirm){
        if (window.confirm(options.confirm)){
          doAction();
        }
      }else{
        doAction();
      }
    };
  }

  moveTaskAction = (formData) => {
    if (formData.project !== this.state.task.project){
        return $.ajax({
            url: `/api/projects/${this.state.task.project}/tasks/${this.state.task.id}/`,
            contentType: 'application/json',
            data: JSON.stringify(formData),
            dataType: 'json',
            type: 'PATCH'
          }).done(this.props.onMove);
    }else return false;
  }

  handleTagClick = t => {
    return () => {
      if (this.props.onTagClicked) this.props.onTagClicked(t);
    }
  }

  handleThumbError = e => {
    this.setState({thumbLoadFailed: true});
  }

  spatialRefsToHuman = (refs) => {
    if (refs.indexOf("alignment") !== -1) return _("Alignment");

    let out = [];
    if (refs.indexOf("gps") !== -1){
      out.push(_("GPS"));
    }
    if (refs.indexOf("gcp") !== -1){
      out.push(_("GCP"));
    }

    return out.join("/");
  }

  displayPdf = (url, opts) => {
    if (Utils.isIOS()){
      // PDF viewer in iOS only displays the first page
      // open in a new tab instead
      window.open(url, "pdf_report");
    }else{
      this.setState({displayPdf: {
        url,
        title: opts.title || ""
      }})
    }
  }

  hidePdf = () => {
    this.setState({displayPdf: false});
  }

  render() {
    const task = this.state.task;
    const nodeNotices = TaskNodeRequests.forTask(task); // Fork (UX-32)
    const name = task.name !== null ? task.name : interpolate(_("Task #%(number)s"), { number: task.id });
    const imported = task.import_url !== "";

    let status = statusCodes.description(task.status);
    if (status === "") status = _("Sending images to processing node");

    if (!task.processing_node && !imported && task.status !== statusCodes.COMPLETED) status = _("Waiting for a node...");
    if (task.pending_action !== null) status = pendingActions.description(task.pending_action);

    const disabled = this.state.actionButtonsDisabled || 
                    ([pendingActions.CANCEL,
                      pendingActions.REMOVE,
                      pendingActions.COMPACT,
                      pendingActions.RESTART,
                      pendingActions.RESUME].indexOf(task.pending_action) !== -1);
    const editable = this.props.hasPermission("change") && [statusCodes.FAILED, statusCodes.COMPLETED, statusCodes.CANCELED].indexOf(task.status) !== -1;
    const actionLoading = this.state.actionLoading;
    const showAssetButtons = task.status === statusCodes.COMPLETED;
    
    let expanded = "";
    if (this.state.expanded){
      let actionButtons = [];
      const addActionButton = (label, className, icon, onClick, options = {}) => {
        actionButtons.push({
          className, icon, label, onClick, options
        });
      };

      if (showAssetButtons){
        if (task.available_assets.indexOf("orthophoto.tif") !== -1 || task.available_assets.indexOf("dsm.tif") !== -1 || task.available_assets.indexOf("dtm.tif") !== -1){
          addActionButton(" " + _("Map"), "btn-primary", "fa fa-globe fa-fw", () => {
            location.href = `/map/project/${task.project}/task/${task.id}/`;
          });
        }

        if (task.available_assets.indexOf("georeferenced_model.laz") !== -1 || 
            task.available_assets.indexOf("georeferenced_model.las") !== -1 ||
            task.available_assets.indexOf("textured_model.glb") !== -1 ||
            task.available_assets.indexOf("textured_model.zip") !== -1){
          addActionButton(" " + _("3D Model"), "btn-primary", "fa fa-cube fa-fw", () => {
            location.href = `/3d/project/${task.project}/task/${task.id}/`;
          });
        }

        // Splats are a first-class action: any task that can train one (point cloud + cameras) or
        // already has a model gets the button. The dialog opens on Versions (with View in 3D) when a
        // model exists, on Train otherwise.
        if (task.available_assets.indexOf("splats.rad") !== -1 ||
            (task.available_assets.indexOf("georeferenced_model.laz") !== -1 && task.available_assets.indexOf("cameras.json") !== -1)){
          addActionButton(" " + _("Splats"), "btn-primary", "fa fa-splat fa-fw", () => {
            this.setState({showSplatsDialog: true});
          });
        }

        if (task.available_assets.indexOf("report.pdf") !== -1){ 
          addActionButton(" " + _("Report"), "btn-primary", "far fa-file-pdf fa-fw", () => {
            this.displayPdf(`/api/projects/${task.project}/tasks/${task.id}/download/report.pdf?inline=1`, { 
              title: task.name || _("Report")
            });
          }, { className: "btn-margin-right" });
        }
      }

      if (this.props.hasPermission("delete")){
          addActionButton(_("Delete"), "btn-danger", "fa fa-trash fa-fw", this.genActionApiCall("remove", {
            confirm: _("All information related to this task, including images, maps and models will be deleted. Continue?"),
            defaultError: _("Cannot delete task.")
          }), {
            className: "pull-right last-button"
          });
      }

      if ([statusCodes.QUEUED, statusCodes.RUNNING, null].indexOf(task.status) !== -1 &&
         (task.processing_node || imported) && this.props.hasPermission("change")){
        addActionButton(_("Cancel"), "btn-default", "glyphicon glyphicon-remove-circle", this.genActionApiCall("cancel", {defaultError: _("Cannot cancel task."), confirm: TaskCancel.confirmText(task)}),
          {
            className: "pull-right"
          });
      }

      if (isRestartable(task, this.props.hasPermission("change"))){
          // By default restart reruns every pipeline
          // step from the beginning
          const rerunFrom = null;

          addActionButton(_("Restart"), "btn-primary", "glyphicon glyphicon-repeat", this.genRestartAction(rerunFrom, {confirm: _("Are you sure you want to restart this task?")}), {
            subItems: this.getRestartSubmenuItems(),
            onOpen: this.loadResumeCheck, // Fork (UX-34)
            className: "pull-right"
          });
      }

      if (editable || (!task.processing_node && !imported)){
        addActionButton(_("Edit"), "btn-primary pull-right edit-button", "glyphicon glyphicon-pencil", () => {
          this.startEditing();
        }, {
          className: "inline"
        });
      }

      if (!task.last_error && task.status === null && (task.processing_node || imported) && task.partial && (!task.pending_action || (task.pending_action === pendingActions.RESIZE && !task.resize_progress)) && this.props.hasPermission("change")){
        addActionButton(_("Start Processing"), "btn-primary", "glyphicon glyphicon-saved", this.genActionApiCall("commit", {
            confirm: _("Have all images been uploaded?"),
            defaultError: _("Cannot start processing task.")
          }),
          {
            className: "pull-right"
          });
      }

      actionButtons = (<div className="action-buttons">
            {showAssetButtons ?
              <AssetDownloadButtons task={this.state.task} disabled={disabled} />
            : ""}
            {actionButtons.map(button => {
              const subItems = button.options.subItems || [];
              const className = button.options.className || "";

              let buttonHtml = (<button title={button.label} type="button" className={"btn btn-sm " + button.className} onClick={button.onClick} disabled={disabled}>
                                <i className={button.icon}></i>
                                <span className="hidden-xs hidden-sm">{button.label}</span>
                            </button>);
              if (subItems.length > 0){
                  // The button expands sub items
                  buttonHtml = (<button title={button.label} type="button" className={"btn btn-sm " + button.className} data-toggle="dropdown" disabled={disabled} onClick={button.options.onOpen}>
                        <i className={button.icon}></i>
                        <span className="hidden-xs hidden-sm">{button.label}</span>
                    </button>);
              }

              return (
                  <div key={button.label} className={"inline-block " +
                                  (subItems.length > 0 ? "btn-group" : "") + " " +
                                  className}>
                    {buttonHtml}
                    {subItems.length > 0 &&
                      [<button key="dropdown-button"
                              disabled={disabled}
                              type="button"
                              className={"btn btn-sm dropdown-toggle "  + button.className}
                              onClick={button.options.onOpen}
                              data-toggle="dropdown"><span className="caret"></span></button>,
                      <ul key="dropdown-menu" className="dropdown-menu">
                        {subItems.map(subItem => <li key={subItem.label} className={subItem.disabled ? "disabled" : ""}>
                            <a href="javascript:void(0);" onClick={subItem.disabled ? undefined : subItem.onClick} title={subItem.note || undefined}><i className={subItem.icon + ' fa-fw '}></i>{subItem.label}{subItem.note ? <small className="resume-note"> {subItem.note}</small> : null}</a>
                          </li>)}
                      </ul>]}
                  </div>);
            })}
          </div>);

      const stats = task.statistics;
      const us = unitSystem();

      expanded = (
        <div className="expanded-panel theme-secondary">
          <div className="row">
            <div className="col-md-12 no-padding">
              <div className="col-md-9 col-sm-10 no-padding">
                <table className="table table-condensed info-table">
                  <tbody>
                    <tr>
                      <td><strong>{_("Task ID:")}</strong></td>
                      <td><a title={_("Copy to clipboard")} onClick={() => this.copyToClipboard(task.id)} href="javascript:void(0)" className="task-id-link">{task.id} <i className={"clipboard " + (this.state.copiedToClipboard ? "fa fa-check visible" : "far fa-clipboard")}></i></a></td>
                    </tr>
                    <tr>
                      <td><strong>{_("Created on:")}</strong></td>
                      <td>{(new Date(task.created_at)).toLocaleString()}</td>
                    </tr>
                    {task.status !== statusCodes.COMPLETED && <tr>
                      <td><strong>{_("Processing Node:")}</strong></td>
                      <td>{task.processing_node_name || "-"} ({task.auto_processing_node ? _("auto") : _("manual")})</td>
                    </tr>}
                    {Array.isArray(task.options) &&
                    <tr>
                      <td><strong>{_("Options:")}</strong></td>
                      <td>{this.optionsToList(task.options)}</td>
                    </tr>}
                    {stats && stats.gsd && 
                    <tr>
                      <td><strong>{_("Average GSD:")}</strong></td>
                      <td>{us.length(parseFloat(stats.gsd) / 100, {gsd: true}).toString()}</td>
                    </tr>}
                    {stats && stats.area &&
                    <tr>
                      <td><strong>{_("Area:")}</strong></td>
                       <td>{us.area(parseFloat(stats.area)).toString()}</td>
                    </tr>}
                    {stats && stats.pointcloud && stats.pointcloud.points &&
                    <tr>
                      <td><strong>{_("Points:")}</strong></td>
                      <td>{stats.pointcloud.points.toLocaleString()}</td>
                    </tr>}
                    {stats && stats.spatial_refs && stats.spatial_refs.length ?
                    <tr>
                      <td><strong>{_("Georeferencing:")}</strong></td>
                      <td>{this.spatialRefsToHuman(stats.spatial_refs)}</td>
                    </tr> : null}
                    {task.srs && task.srs.name ?
                    <tr>
                      <td><strong>{_("CRS:")}</strong></td>
                      <td>{task.srs.name}</td>
                    </tr> : null}
                    {task.size > 0 && 
                    <tr>
                      <td><strong>{_("Disk Usage:")}</strong></td>
                      <td>{Utils.bytesToSize(task.size * 1024 * 1024)}</td>
                    </tr>}
                    {/* Fork (UX-30, recover-8): Task ID is listed once, at the top, with the copy link */}
                    {task.uuid ?
                    <tr>
                      <td><strong>{_("Processing UUID:")}</strong></td>
                      <td><span className="task-uuid">{task.uuid}</span></td>
                    </tr> : ""}
                    <tr>
                        <td><strong>{_("Task Output:")}</strong></td>
                        <td><div className="btn-group btn-toggle"> 
                          <button onClick={this.setView("console")} className={"btn btn-xs " + (this.state.view === "basic" ? "btn-default" : "btn-primary")}>{_("On")}</button>
                          <button onClick={this.setView("basic")} className={"btn btn-xs " + (this.state.view === "console" ? "btn-default" : "btn-primary")}>{_("Off")}</button>
                        </div></td>
                    </tr>
                  </tbody>
                </table>
              </div>
              {!this.state.thumbLoadFailed && task.status === statusCodes.COMPLETED ? 
              <div className="col-md-3 col-sm-2 text-center">
                <a href={`/map/project/${task.project}/task/${task.id}/`}>
                  <img onError={this.handleThumbError} className="task-thumbnail" src={this.thumbnailUrl()} alt={_("Thumbnail")}/>
                </a>
              </div> : ""}
              
              {this.state.view === 'console' ?
                <Console
                    className="floatfix"
                    source={this.consoleOutputUrl}
                    refreshInterval={this.shouldRefresh() ? 3000 : undefined}
                    autoscroll={true}
                    height={200}
                    ref={domNode => this.console = domNode}
                    onAddLines={this.checkForCommonErrors}
                    showConsoleButtons={true}
                    maximumLines={500}
                    /> : ""}

              {nodeNotices.map(n => <div key={n.key} className="task-warning node-request-notice"><i className="fa fa-exclamation-triangle"></i> {n.text}</div>) /* Fork (UX-32) */}

              {/* Fork (UX-03, WS1.2): failure advice and error details, replacing the console-only hints */}
              {task.status === statusCodes.FAILED ?
              <TaskFailureAdvice task={task} optionsDocsLink={window.__taskOptionsDocsLink || ""}
                onRestart={isRestartable(task, this.props.hasPermission("change")) ? this.genRestartAction(null, {confirm: _("Are you sure you want to restart this task?")}) : undefined} /> : ""}
            </div>
          </div>
          <div className="row clearfix">
            {actionButtons}
            {this.state.displayPdf ? 
              <PdfPopup url={this.state.displayPdf.url} 
                        title={this.state.displayPdf.title}
                        onClose={this.hidePdf} /> : ""}
          </div>
          <TaskPluginActionButtons task={task} disabled={disabled} />
        </div>
      );

      // If we're editing, the expanded view becomes the edit panel
      if (this.state.editing){
        expanded = <div className="task-list-item">
          <div className="row no-padding">
            <EditTaskPanel
              task={this.state.task}
              onSave={this.handleEditTaskSave}
              onVersion={this.handleVersionCreated}
              canRestart={!!this.props.hasPermission("change")}
              onCancel={this.stopEditing}
            />
          </div>
        </div>;
      }
    }
    
    let statusIcon = statusCodes.icon(task.status);

    // @param type {String} one of: ['neutral', 'done', 'error']
    // @param progress {Number} 0-100 for a determinate bar, or undefined for none
    // Fork (UX-29, wait-2, wait-4, wait-5): TaskStatus draws the label
    const getStatusLabel = (text, type = 'neutral', progress, shortText) => {
      let fillColor;
      if (type === 'done') fillColor = this.backgroundSuccessColor;
      else if (type === 'error') fillColor = this.backgroundFailedColor;
      return (<TaskStatus
            text={text}
            shortText={shortText}
            type={type}
            icon={statusIcon}
            fillColor={fillColor}
            progress={progress}
            updatedAt={this.shouldRefresh() ? this.state.lastUpdated : undefined}
            refreshFailures={this.state.refreshFailures}
            extraLines={this.statusExtraLines()}
            secondary={this.statusSecondary()} />);
    }

    let statusLabel = "";
    let showEditLink = false;

    if (nodeNotices.length > 0){
      statusIcon = "fa fa-exclamation-triangle fa-fw";
      statusLabel = getStatusLabel(nodeNotices[0].short, 'neutral');
    }else if (task.last_error){
      statusLabel = getStatusLabel(task.last_error, 'error', undefined, _("Failed"));
    }else if (!task.processing_node && !imported && this.props.hasPermission("change") && task.status !== statusCodes.COMPLETED){
      statusLabel = getStatusLabel(_("Set a processing node"), 'neutral', undefined, _("Set node"));
      statusIcon = "far fa-hourglass";
      showEditLink = true;
    }else if (task.partial && (!task.pending_action || (task.pending_action === pendingActions.RESIZE && !task.resize_progress))){
      statusIcon = "far fa-hourglass";
      statusLabel = getStatusLabel(_("Waiting to start processing..."), 'neutral', undefined, _("Waiting"));
    }else{
      let progress; // Fork (UX-29): only set while there is real progress to show
      let type = 'done';

      if (task.pending_action === pendingActions.RESIZE){
          progress = task.resize_progress * 100;
      }else if (task.status === null){
          progress = task.upload_progress * 100;
      }else if (task.status === statusCodes.RUNNING){
          progress = task.running_progress * 100;
      }else if (task.status === statusCodes.FAILED){
          type = 'error';
      }else if (task.status !== statusCodes.COMPLETED){
          type = 'neutral';
      }

      if (task.pending_action === pendingActions.COMPACT){
        statusIcon = 'fa fa-cog fa-spin fa-fw';
      }

      // Fork (UX-29, wait-5): one word for phones
      const shortText = task.pending_action !== null ? _("Working") : (task.status === null ? _("Sending") : status);
      statusLabel = getStatusLabel(status, type, progress, shortText);
    }

    const taskActions = [];
    const addTaskAction = (label, icon, onClick) => {
        taskActions.push(
            <li key={label}><a href="javascript:void(0)" onClick={onClick}><i className={icon}></i>{label}</a></li>
        );
    };

    // Fork (UX-03, recover-10): Cancel moved to the bottom group, after the divider
    const cancelable = [statusCodes.QUEUED, statusCodes.RUNNING, null].indexOf(task.status) !== -1 &&
        (task.processing_node || imported) && this.props.hasPermission("change");

    // Ability to change options
    if (editable || (!task.processing_node && this.props.hasPermission("change"))){
        taskActions.push(<li key="edit"><a href="javascript:void(0)" onClick={this.startEditing}><i className="glyphicon glyphicon-pencil"></i>{_("Edit")}</a></li>);
    }

    // Media
    if (task.status === statusCodes.COMPLETED){
      taskActions.push(
            <li key="media"><a href="javascript:void(0)" onClick={() => { this.setState({showMediaDialog: true}); }}><i className="fa fa-image"></i>{_("Media")}</a></li>,
            <li key="splats"><a href="javascript:void(0)" onClick={() => { this.setState({showSplatsDialog: true}); }}><i className="fa fa-splat"></i>{_("Splats")}</a></li>,
      );
    }

    if (editable){
        taskActions.push(
            <li key="move"><a href="javascript:void(0)" onClick={this.handleMoveTask}><i className="fa fa-arrows-alt"></i>{_("Move")}</a></li>,
            <li key="duplicate"><a href="javascript:void(0)" onClick={this.handleDuplicateTask}><i className="fa fa-copy"></i>{_("Duplicate")}</a></li>
        );
    }


    if (cancelable || this.props.hasPermission("delete") || task.staff_clear){
        taskActions.push(
            <li key="sep" role="separator" className="divider"></li>
        );
    }

    // Fork (UX-34, D11): staff only (the API sends `staff_clear` to staff alone), for a held task
    if (task.staff_clear){
        addTaskAction(_("Mark canceled (staff)"), "fa fa-user-shield", this.genActionApiCall("staff_clear", {
            confirm: TaskCancel.staffClearConfirmText(task),
            data: {confirm: "true"},
            defaultError: _("Cannot clear task.")
        }));
    }

    if (cancelable){
        addTaskAction(_("Cancel"), "glyphicon glyphicon-remove-circle", this.genActionApiCall("cancel", {
            confirm: TaskCancel.confirmText(task),
            defaultError: _("Cannot cancel task.")
        }));
    }

    if (this.props.hasPermission("delete")){

        if (task.status === statusCodes.COMPLETED && !task.compacted){
          addTaskAction(_("Compact"), "fa fa-database", this.genActionApiCall("compact", {
              confirm: _("Compacting will free disk space by permanently deleting the original images used for processing. It will no longer be possible to restart the task. Maps and models will remain in place. Continue?"),
              defaultError: _("Cannot compact task.")
          }));
        }
    
        addTaskAction(_("Delete"), "fa fa-trash", this.genActionApiCall("remove", {
            confirm: _("All information related to this task, including images, maps and models will be deleted. Continue?"),
            defaultError: _("Cannot delete task.")
        }));
    }

    let taskActionsIcon = "fa-ellipsis-h";
    if (actionLoading) taskActionsIcon = "fa-circle-notch fa-spin fa-fw";
    const userTags = Tags.userTags(task.tags);

    return (
      <div className="task-list-item">
        {this.state.showMoveDialog ? 
            <MoveTaskDialog 
                task={task}
                ref={(domNode) => { this.moveTaskDialog = domNode; }}
                onHide={() => this.setState({showMoveDialog: false})}
                saveAction={this.moveTaskAction}
            />
        : ""}
        {this.state.showMediaDialog ?
            <ManageMediaDialog
                task={task}
                projectId={task.project}
                canEdit={this.props.hasPermission("change")}
                onClose={() => this.setState({showMediaDialog: false})}
            />
        : ""}
        {this.state.showSplatsDialog ?
            <SplatsDialog
                task={task}
                projectId={task.project}
                canEdit={this.props.hasPermission("change")}
                onClose={() => this.setState({showSplatsDialog: false})}
                onTaskChanged={() => this.refresh()}
                onRunChanged={() => this.probeSplatRun()}
            />
        : ""}
        <div className="row">
          <div className="col-xs-7 col-sm-6 col-md-5 col-lg-6 name">
            <i onClick={this.toggleExpanded} className={"clickable far " + (this.state.expanded ? "fa-minus-square" : " fa-plus-square")}></i> <a href="javascript:void(0);" onClick={this.toggleExpanded} className="name-link">{name}</a>{task.version > 1 ? <span className="task-version-badge label label-default" title={task.parent_task_name || ""}> {interpolate(_("v%(version)s of %(name)s"), { version: task.version, name: task.parent_task_name || "" })}</span> : ""}
            {this.splatRunChip()}
            {/* Fork (UX-17, view-5) */}
            {this.splatFailedChip()}
            {userTags.length > 0 ?
              userTags.map((t, i) => <div key={i} className="tag-badge small-badge" onClick={this.handleTagClick(t)}>{t}</div>)
              : ""}
          </div>
          <div className="col-md-1 hidden-xs hidden-sm details">
            <i className="far fa-image"></i> {task.images_count}
          </div>
          <div className="col-md-2 hidden-xs hidden-sm details">
            <i className="far fa-clock"></i> {this.hoursMinutesSecs(this.state.time)}
          </div>
          <div className="col-xs-5 col-sm-6 col-md-4 col-lg-3 actions">
            {showEditLink ?
              <a href="javascript:void(0);" onClick={this.startEditing}>{statusLabel}</a>
              : statusLabel}
            {taskActions.length > 0 ? 
                <div className="btn-group">
                {/* Fork (UX-03, A11Y-3): title and aria-label name the icon-only menu button */}
                <button disabled={disabled || actionLoading} className="btn task-actions btn-secondary btn-xs dropdown-toggle" type="button" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false"
                  title={_("Task actions")} aria-label={_("Task actions")}>
                    <i className={"fa " + taskActionsIcon} aria-hidden="true"></i>
                </button>
                <ul className="dropdown-menu dropdown-menu-right">
                    {taskActions}
                </ul>
                </div>
            : ""}
          </div>
        </div>
        <ErrorMessage bind={[this, 'actionError']} />
        {expanded}
      </div>
    );
  }
}

export default TaskListItem;
