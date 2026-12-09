import React from 'react';
import $ from 'jquery';
import '../css/SplatsDialog.scss';
import PropTypes from 'prop-types';
import ErrorMessage from './ErrorMessage';
import Dropzone from '../vendor/dropzone';
import csrf from '../django/csrf';
import UploadProgressBar from './UploadProgressBar';
import Workers from '../classes/Workers';
import Trans from './Trans';
import ResizeModes from '../classes/ResizeModes';
import Storage from '../classes/Storage';
import Utils from '../classes/Utils';
import ComputeRecommender from '../classes/ComputeRecommender';
import ComputePlanText from '../classes/ComputePlanText';
import HpcQueueCatalog from '../classes/HpcQueueCatalog';
import { _, interpolate } from '../classes/gettext';

const MAX_FILE_SIZE = 128 * 1024 * 1024 * 1024;
const ACCEPTED_EXTENSIONS = '.ply,.spz,.splat,.ksplat,.sog,.sogs,.zip,.rad';
const LS6_POLL_MS = 15000;

const LS6_STATE_LABELS = {
  preparing: "Preparing training data...",
  awaiting_signin: "Waiting for you to sign in again",
  submitting: "Submitting to LS6...",
  submission_unknown: "Checking whether the job was submitted...",
  queued: "Queued on LS6",
  running: "Training on LS6...",
  result_ready: "Finalizing training output...",
  cancel_pending: "Canceling training...",
  importing: "Importing the trained model...",
  ready: "Training complete",
  failed: "Training failed",
  canceled: "Training canceled"
};

// Quality presets are bundles of the training levers. The server sends its own table with the run
// list (app/services/opensplat.py PRESETS) and records which preset a run matched; this copy only
// covers the moment before that answer arrives.
const CLIENT_PRESETS = {
  fast: {num_iterations: 7000, image_size: 1920, sh_degree: 1, seed_points: 125000, max_gaussians: 2000000, densify_until: 0},
  balanced: {num_iterations: 15000, image_size: 2560, sh_degree: 2, seed_points: 250000, max_gaussians: 5000000, densify_until: 0},
  best: {num_iterations: 30000, image_size: 3840, sh_degree: 3, seed_points: 500000, max_gaussians: 0, densify_until: 0},
};
const PRESET_ORDER = ['fast', 'balanced', 'best'];
const PRESET_LABELS = {fast: "Fast", balanced: "Balanced", best: "Best", custom: "Custom"};
const PRESET_HINTS = {
  fast: "A quick preview: fewer iterations, smaller images, flat colors.",
  balanced: "Good quality for most datasets.",
  best: "Highest quality and the longest training; large datasets may exceed the job time limit.",
  custom: "Your own settings from the Advanced section.",
};
const DEFAULT_PRESET = 'balanced';

// Time hint constants from three production runs on 2026-11-30 (LS6 A100, 1920 px images): node
// setup (runtime image, worker start) 150 to 300 s, preparation about 0.4 s per image, training about
// 0.065 s per iteration. Larger images scale roughly with pixel area. Queue wait is not included.
const ESTIMATE = {setupSeconds: 180, prepSecondsPerImage: 0.4, secondsPerIteration: 0.065, referenceSize: 1920, originalSize: 4000};

class SplatsDialog extends React.Component {
  static defaultProps = {
    task: null,
    projectId: -1,
    canEdit: false,
  };

  static propTypes = {
    task: PropTypes.object.isRequired,
    projectId: PropTypes.number.isRequired,
    canEdit: PropTypes.bool.isRequired,
    onClose: PropTypes.func.isRequired,
    onTaskChanged: PropTypes.func,
    onRunChanged: PropTypes.func
  };

  constructor(props) {
    super(props);
    const hasModel = (props.task.available_assets || []).indexOf('splats.rad') !== -1;
    this.state = {
      error: '',
      // A task with a model opens on its versions (View in 3D is one click away); otherwise on Train
      tab: hasModel ? 'versions' : 'train',
      exporting: false,
      exportProgress: null,
      uploading: false,
      progress: 0,
      totalBytes: 0,
      totalBytesSent: 0,
      lastUpdated: 0,
      processing: false,
      hasModel,
      showTrainElsewhere: false,
      deleting: false,
      ls6: null,
      ls6Busy: false,
      selectedRunId: null,
      consoleOpen: false,
      consoleLines: [],
      consoleCursor: 0,
      consoleFollow: true,
      consoleError: "",
      // Training levers; the Balanced preset is the starting point. Validation is a diagnostic, not
      // part of any preset.
      train: {...CLIENT_PRESETS[DEFAULT_PRESET], validate: false},
      // The LS6 node size; empty means the server's default node.
      nodeProfile: "",
      // WS1.7 (view-5): whether the next run replaces the version shown in the 3D view
      makeActive: true,
      showAdvancedTraining: false,
      signinUrl: null,
      checkingShots: true,
      nadirWarning: false,
      showResizeOptions: false,
      resizeMode: Storage.getItem('splats_resize_mode') == null ? ResizeModes.YES : ResizeModes.fromString(Storage.getItem('splats_resize_mode')),
      resizeSize: parseInt(Storage.getItem('splats_resize_size')) || 1920
    };
  }

  setResizeMode = (v) => {
    return () => {
      this.setState({resizeMode: v});
      Storage.setItem('splats_resize_mode', v);
    };
  }

  handleResizeSizeChange = (e) => {
    let n = parseInt(e.target.value);
    if (isNaN(n)) n = "";
    this.setState({resizeSize: n});
    if (n !== "") Storage.setItem('splats_resize_size', n);
  }

  resetUploadState = () => {
    this.setState({
      error: "",
      uploading: false,
      progress: 0,
      totalBytes: 0,
      totalBytesSent: 0,
      lastUpdated: 0
    });
  }

  componentDidMount() {
    this._mounted = true;
    $(this.modal).modal('show');
    $(this.modal).on('hidden.bs.modal', () => {
      if (this._mounted) this.props.onClose();
    });

    this.checkNadir();
    this.loadLs6();

    // Prevent drag/drop events from leaking through the modal
    ['dragenter', 'dragover', 'dragleave', 'drop', 'dragend'].forEach(eventName => {
      $(this.modal).on(eventName, e => {
        e.stopPropagation();
        e.preventDefault();
      });
    });

    this.initDropzone();
  }

  initDropzone() {
    if (!this.props.canEdit || !this.dropzone || !this.uploadBtn) return;
    if (this.dz) {
      if (this._dzButton === this.uploadBtn) return; // still the current button
      this.dz.destroy();
      this.dz = null;
    }
    this._dzButton = this.uploadBtn;

    {
      Dropzone.autoDiscover = false;
      this.dz = new Dropzone(this.dropzone, {
        paramName: 'file',
        url: this.apiUrl("upload"),
        parallelUploads: 1,
        maxFilesize: MAX_FILE_SIZE / 1024 / 1024,
        uploadMultiple: false,
        acceptedFiles: ACCEPTED_EXTENSIONS,
        autoProcessQueue: true,
        createImageThumbnails: false,
        previewTemplate: '<div style="display:none"></div>',
        clickable: this.uploadBtn,
        timeout: 2147483647,
        chunking: true,
        chunkSize: 8000000,
        retryChunks: true,
        retryChunksLimit: 20,
        headers: {
          [csrf.header]: csrf.token,
        },
      });

      this.dz.on("addedfiles", files => {
          // Single file upload
          if (files.length > 1){
            this.dz.removeAllFiles(true);
            this.setState({error: _("Please upload a single file.")});
            return;
          }

          this.resetUploadState();
          const file = files[0];
          file.deltaBytesSent = 0;
          file.trackedBytesSent = 0;
          file.retries = 0;

          this.setState({totalBytes: file.size});
        })
        .on("sending", () => {
          this.setState({uploading: true});
        })
        .on("uploadprogress", (file, progress, bytesSent) => {
            const now = new Date().getTime();

            if (bytesSent > file.size) bytesSent = file.size;

            if (progress === 100 || now - this.state.lastUpdated > 500){
                const deltaBytesSent = bytesSent - file.deltaBytesSent;
                file.trackedBytesSent += deltaBytesSent;

                const totalBytesSent = this.state.totalBytesSent + deltaBytesSent;

                this.setState({
                    progress: totalBytesSent / this.state.totalBytes * 100,
                    totalBytesSent,
                    lastUpdated: now
                });

                file.deltaBytesSent = bytesSent;
            }
        })
        .on("complete", (file) => {
            // Retry
            const retry = () => {
                const MAX_RETRIES = 15;

                if (!file.accepted){
                  throw new Error(interpolate(_('%(filename)s is not a valid file'), {filename: file.name }));
                }

                if (file.retries < MAX_RETRIES){
                    this.setState({
                        progress: 0,
                        totalBytesSent: 0,
                    });

                    file.status = Dropzone.QUEUED;
                    file.deltaBytesSent = 0;
                    file.trackedBytesSent = 0;
                    file.retries++;
                    setTimeout(() => {
                      this.dz.processQueue();
                    }, 2500 * file.retries);
                }else{
                    throw new Error(interpolate(_('Cannot upload %(filename)s, exceeded max retries (%(max_retries)s)'), {filename: file.name, max_retries: MAX_RETRIES}));
                }
            };

            try{
                if (file.status === "error"){
                    if ((file.size / 1024 / 1024) > this.dz.options.maxFilesize) {
                        throw new Error(interpolate(_('Cannot upload %(filename)s, file is too large! Default MaxFileSize is %(maxFileSize)s MB!'), { filename: file.name, maxFileSize: this.dz.options.maxFilesize }));
                    }
                    retry();
                }else{
                    let response = JSON.parse(file.xhr.response);
                    if (response.success){
                      this.resetUploadState();
                      this.dz.removeAllFiles(true);
                      if (response.celery_task_id){
                        this.monitorProcessing(response.celery_task_id);
                      }else{
                        this.handleModelAdded();
                      }
                    }else{
                        retry();
                    }
                }
            }catch(e){
                if (this.manuallyCanceled){
                  // Manually canceled, ignore error
                  this.setState({uploading: false});
                }else{
                  this.setState({error: `${e.message}`, uploading: false});
                }

                if (this.dz.files.length) this.dz.cancelUpload();
            }
        })
        .on("reset", () => {
          this.resetUploadState();
        })
        .on('error', () => {
          if (this.state.uploading && !this.manuallyCanceled){
            this.setState({ error: _('Upload failed. Check your connection and try again.') });
          }
        });
    }
  }

  componentDidUpdate() {
    this.initDropzone();
  }

  componentWillUnmount() {
    this._mounted = false;
    clearTimeout(this._ls6Timer);
    clearTimeout(this._consoleTimer);
    ['dragenter', 'dragover', 'dragleave', 'drop', 'dragend'].forEach(eventName => {
      $(this.modal).off(eventName);
    });
    if (this.dz) {
      this.dz.destroy();
      this.dz = null;
    }
    $(this.modal).off('hidden.bs.modal').modal('hide');
  }

  apiUrl(action) {
    return `/api/projects/${this.props.projectId}/tasks/${this.props.task.id}/splats/${action}`;
  }

  viewerUrl(runId) {
    const base = `/3d/project/${this.props.projectId}/task/${this.props.task.id}/?t=splats`;
    return runId ? `${base}&run=${runId}` : base;
  }

  checkNadir = () => {
    if (!this.assetsInfo().hasCameras){
      this.setState({checkingShots: false});
      return;
    }

    $.getJSON(`/api/projects/${this.props.projectId}/tasks/${this.props.task.id}/assets/odm_report/shots.geojson`)
      .always(() => {
        if (this._mounted) this.setState({checkingShots: false});
      })
      .done(data => {
        if (!this._mounted) return;

        let total = 0;
        let nadir = 0;
        (data.features || []).forEach(feat => {
          const rotation = (feat.properties || {}).rotation;
          if (!Array.isArray(rotation) || rotation.length !== 3) return;

          const [rx, ry, rz] = rotation.map(parseFloat);
          const theta = Math.sqrt(rx * rx + ry * ry + rz * rz);
          const viewZ = theta < 1e-12 ? 1.0 : Math.cos(theta) + Math.pow(rz / theta, 2) * (1.0 - Math.cos(theta));

          total++;
          // Within ~12 degrees of straight down
          if (viewZ <= -0.978) nadir++;
        });

        if (total > 0 && nadir / total > 0.98){
          this.setState({nadirWarning: true});
        }
      }); // Ignore errors
  }

  monitorProcessing = (celeryTaskId) => {
    this.setState({processing: true});
    Workers.waitForCompletion(celeryTaskId, error => {
      if (!this._mounted) return;
      this.setState({processing: false});
      if (error) this.setState({error});
      else this.handleModelAdded();
    });
  }

  handleModelAdded = () => {
    this.setState({hasModel: true, tab: 'versions'});
    this.loadLs6();
    if (this.props.onTaskChanged) this.props.onTaskChanged();
  }

  handleDownload = () => {
    const imageSize = this.state.resizeMode === ResizeModes.NO ? 0 : (parseInt(this.state.resizeSize) || 1920);
    this.setState({exporting: true, exportProgress: null, showResizeOptions: false, error: ""});
    $.ajax({
        url: this.apiUrl("download"),
        type: 'POST',
        data: { image_size: imageSize }
    }).done(result => {
        if (result.celery_task_id){
            Workers.waitForCompletion(result.celery_task_id, error => {
                if (!this._mounted) return;
                this.setState({exporting: false});
                if (error) this.setState({error});
                else window.location.href = this.apiUrl(`download/${result.celery_task_id}`);
            }, (_status, progress) => {
                if (!this._mounted) return;
                if (progress === 100) this.setState({exportProgress: null}); // Don't show the last bit
                else this.setState({exportProgress: progress});
            });
        }else{
            this.setState({exporting: false, error: interpolate(_("Invalid response: %(error)s"), {error: JSON.stringify(result)})});
        }
    }).fail(e => {
        this.setState({exporting: false, error: (e.responseJSON || {}).detail || (e.responseJSON || {})[0] || _("Cannot export training data.")});
    });
  }

  // --- versions -------------------------------------------------------------

  versions = () => {
    const ls6 = this.state.ls6 || {};
    return (ls6.runs || []).filter(r => r.has_model);
  }

  handleDeleteVersion = (run) => {
    if (!window.confirm(_('Delete this splat version? This cannot be undone.'))) return;
    this.setState({deleting: true, error: ""});
    $.ajax({url: this.apiUrl(`runs/${run.id}/delete`), type: 'POST', dataType: 'json'})
      .done(resp => {
        if (!this._mounted) return;
        this.setState({deleting: false, error: resp.warning || "", hasModel: !!resp.active_run_id});
        this.loadLs6();
        if (this.props.onTaskChanged) this.props.onTaskChanged();
      })
      .fail(e => { if (this._mounted) this.setState({deleting: false, error: this.ls6Error(e) || _('Cannot delete splats model.')}); });
  }

  handleActivateVersion = (run) => {
    this.setState({ls6Busy: true, error: ""});
    $.ajax({url: this.apiUrl(`runs/${run.id}/activate`), type: 'POST', dataType: 'json'})
      .done(() => {
        if (!this._mounted) return;
        this.setState({ls6Busy: false, hasModel: true});
        this.loadLs6();
        if (this.props.onTaskChanged) this.props.onTaskChanged();
      })
      .fail(e => { if (this._mounted) this.setState({ls6Busy: false, error: this.ls6Error(e)}); });
  }

  handlePinVersion = (run) => {
    this.setState({ls6Busy: true, error: ""});
    $.ajax({url: this.apiUrl(`runs/${run.id}/pin`), type: 'POST', dataType: 'json', data: {pinned: run.pinned ? 0 : 1}})
      .done(resp => {
        if (!this._mounted) return;
        this.setState(state => ({ls6Busy: false, ls6: {...state.ls6, runs: (state.ls6.runs || []).map(r => r.id === resp.run.id ? {...r, ...resp.run} : r)}}));
        this.loadLs6(); // WS1.7: a pin changes what the next run removes
      })
      .fail(e => { if (this._mounted) this.setState({ls6Busy: false, error: this.ls6Error(e)}); });
  }

  versionLabel = (r) => {
    if (r.backend === 'upload') return _("Uploaded");
    const s = r.settings || {};
    const preset = r.preset && r.preset !== 'custom' ? _(PRESET_LABELS[r.preset] || r.preset) : null;
    const iterations = interpolate(_("%(count)s iterations"), {count: s.num_iterations});
    const label = preset ? `${preset} (${iterations})` : iterations;
    // Only a non-default node is worth naming in the list.
    const node = this.nodeSizes().find(n => n.id === r.node_profile);
    return node && !node.default ? `${label}, ${node.label}` : label;
  }

  // WS1.7 (view-5): the choice only matters when a version is shown already; otherwise the new one is
  keepsShownVersion = () => {
    const ls6 = this.state.ls6 || {};
    return !this.state.makeActive && !!ls6.active_run_id;
  }

  renderMakeActive() {
    if (!(this.state.ls6 || {}).active_run_id) return null;
    return <label className="splat-checkbox splat-make-active" title={_("Unchecked, the version shown now stays in the 3D view. You can show the new one later from Versions with Make active.")}>
      <input type="checkbox" checked={this.state.makeActive} disabled={this.state.ls6Busy}
        onChange={e => this.setState({makeActive: e.target.checked})} /> {_("Show the new version in the 3D view when it is ready")}
    </label>;
  }

  // WS1.7 (view-5): which versions the next run deletes, named from the server's retention rules
  renderRetentionNotice(runs) {
    const { ls6 } = this.state;
    const wouldRemove = this.keepsShownVersion() ? ls6.would_remove_kept_active : ls6.would_remove;
    if (!Array.isArray(wouldRemove)) return null;
    const keep = ls6.keep_versions || 5;
    const named = wouldRemove.map(id => (runs || []).find(r => r.id === id)).filter(r => r)
      .map(r => `${new Date(r.created_at).toLocaleString()} (${this.versionLabel(r)})`);
    const removes = named.length ? named.join("; ") : _("no versions");
    return <p className="splat-retention-notice">
      {interpolate(_("Keeps the version shown in the 3D view and the %(count)s newest other trained versions, plus pinned and uploaded ones. This run removes %(removes)s."), {count: keep, removes: removes})}
    </p>;
  }

  // The chosen node size: the selected one, else the server's default, else the first.
  selectedNodeSize = () => {
    const sizes = this.nodeSizes();
    return sizes.find(n => n.id === this.state.nodeProfile) || sizes.find(n => n.default) || sizes[0] || null;
  }

  // Time limit and cost for the chosen node size, from the node size's queue
  // (HpcQueueCatalog rate) and its max_minutes. A size with no known queue shows no SU figure.
  trainCost = () => {
    const size = this.selectedNodeSize();
    if (!size) return null;
    const maxMinutes = parseInt(size.max_minutes, 10) || 0;
    const info = HpcQueueCatalog.lookup(size.queue);
    const estimatedSU = info && maxMinutes > 0 ? ComputeRecommender.estimateSU(1, maxMinutes, info.suPerNodeHour) : null;
    const overLimit = maxMinutes > 0 && this.estimateSeconds() / 60 > maxMinutes;
    return {label: size.label, maxMinutes, estimatedSU, overLimit};
  }

  renderTrainCost() {
    const cost = this.trainCost();
    if (!cost) return null;
    return <div className="splat-train-cost">
      <p className="splat-cost-line" title={_("The most the run can use: its time limit on one node.")}>
        {ComputePlanText.splatCost(cost)}
      </p>
      {cost.overLimit ? <p className="splat-cost-warning text-warning">
        <i className="fa fa-exclamation-triangle fa-fw"></i> {interpolate(_("This run is estimated at %(time)s, longer than the %(limit)s limit of this node size. It may be stopped before it finishes. Choose a larger node size or a faster quality preset."),
          {time: this.formatDuration(this.estimateSeconds()), limit: ComputePlanText.hours(cost.maxMinutes)})}
      </p> : null}
    </div>;
  }

  nodeSizes = () => {
    return (this.state.ls6 && this.state.ls6.node_sizes) || [];
  }

  renderNodeSize(active) {
    const sizes = this.nodeSizes();
    if (sizes.length < 2) return null;
    const selected = this.state.nodeProfile || (sizes.find(n => n.default) || sizes[0]).id;
    const describe = n => n.memory_mb ? interpolate(_("%(label)s (%(queue)s, %(cores)s cores, %(memory)s GB RAM)"),
      {label: n.label, queue: n.queue, cores: n.cores_per_node, memory: Math.round(n.memory_mb / 1024)}) : n.label;
    return <label className="splat-node-size" title={_("OpenSplat keeps every training image in memory, so many or large images need a node with more RAM. Larger nodes cost more allocation and can wait longer in the queue.")}>
      {_("Node size")} <select value={selected} disabled={active} onChange={e => this.setState({nodeProfile: e.target.value})}>
        {sizes.map(n => <option key={n.id} value={n.id}>{describe(n)}</option>)}
      </select>
    </label>;
  }

  renderVersionsTable = () => {
    const ls6 = this.state.ls6 || {};
    const active = ls6.active_run_id;
    const versions = this.versions();
    const inProgress = ls6.run && ls6.run.active ? ls6.run : null;
    if (!versions.length && !inProgress){
      return <p className="splat-versions-empty">{_("This task has no splat model yet. Train one on LS6 or upload a model.")}</p>;
    }
    const maxPinned = ls6.max_pinned || 3;
    const pinnedCount = versions.filter(r => r.pinned).length;
    const busy = this.state.ls6Busy || this.state.deleting;
    return <table className="table table-condensed splat-versions">
      <thead><tr>
        <th></th><th>{_("Created")}</th><th>{_("Quality")}</th><th className="hidden-xs">{_("Image size")}</th><th className="hidden-xs">{_("Size")}</th><th></th>
      </tr></thead>
      <tbody>
        {inProgress ? <tr className="in-progress">
          <td><i className="fa fa-circle-notch fa-spin fa-fw"></i></td>
          <td>{new Date(inProgress.created_at).toLocaleString()}</td>
          <td>{this.versionLabel(inProgress)}</td>
          <td className="hidden-xs">{(inProgress.settings || {}).image_size || _("original")}</td>
          <td className="hidden-xs"></td>
          <td className="version-actions"><em>{_(LS6_STATE_LABELS[inProgress.state] || inProgress.state)}</em></td>
        </tr> : null}
        {versions.map(r => <tr key={r.id} className={r.id === active ? "active-version" : ""}>
          <td>{r.id === active ? <i className="fa fa-check-circle fa-fw" title={_("Shown in the 3D view")}></i> : null}
              {r.pinned ? <i className="fa fa-thumbtack fa-fw" title={_("Pinned: never removed automatically")}></i> : null}</td>
          <td>{new Date(r.created_at).toLocaleString()}</td>
          <td>{this.versionLabel(r)}</td>
          <td className="hidden-xs">{r.backend === 'upload' ? "" : ((r.settings || {}).image_size || _("original"))}</td>
          <td className="hidden-xs" title={r.ply_bytes ? interpolate(_("Model %(model)s, training output %(ply)s"), {model: Utils.bytesToSize(r.model_bytes), ply: Utils.bytesToSize(r.ply_bytes)}) : ""}>
            {r.model_bytes ? Utils.bytesToSize(r.model_bytes) : ""}</td>
          <td className="version-actions">
            <a className="btn btn-xs btn-default" href={this.viewerUrl(r.id === active ? null : r.id)} title={_("View in 3D")}><i className="fa fa-splat"></i></a>
            {r.ply_bytes ? <a className="btn btn-xs btn-default" href={this.apiUrl(`runs/${r.id}/model.ply`)} title={_("Download the trained PLY")}><i className="fa fa-download"></i></a> : null}
            {this.props.canEdit && r.id !== active ?
              <button type="button" className="btn btn-xs btn-default" disabled={busy} onClick={() => this.handleActivateVersion(r)}>{_("Make active")}</button> : null}
            {this.props.canEdit ?
              <button type="button" className={"btn btn-xs " + (r.pinned ? "btn-info" : "btn-default")} disabled={busy || (!r.pinned && pinnedCount >= maxPinned)}
                title={r.pinned ? _("Unpin") : (pinnedCount >= maxPinned ? interpolate(_("At most %(count)s versions can be pinned"), {count: maxPinned}) : _("Pin: keep this version when older ones are removed automatically"))}
                onClick={() => this.handlePinVersion(r)}><i className="fa fa-thumbtack"></i></button> : null}
            {this.props.canEdit ?
              <button type="button" className="btn btn-xs btn-danger" disabled={busy} title={_("Delete this version")} onClick={() => this.handleDeleteVersion(r)}><i className="fa fa-trash"></i></button> : null}
          </td>
        </tr>)}
      </tbody>
    </table>;
  }

  handleClose = () => {
    $(this.modal).modal('hide');
  };

  cancelUpload = () => {
    this.dz.removeAllFiles(true);
  }

  handleCancel = () => {
    this.manuallyCanceled = true;
    this.cancelUpload();
    setTimeout(() => {
      this.manuallyCanceled = false;
    }, 500);
  }

  // --- LS6 training -----------------------------------------------------------

  ls6Error = (e) => {
    const resp = e.responseJSON || {};
    if (resp.signin_required) this.setState({signinUrl: resp.signin_url || this.state.signinUrl});
    return resp.detail || _("Cannot reach the training service.");
  }

  loadLs6 = () => {
    $.getJSON(this.apiUrl("runs")).done(data => {
      if (!this._mounted) return;
      const update = {ls6: data, signinUrl: data.signin_url || null, hasModel: !!data.active_run_id || this.state.hasModel};
      if (!data.enabled && this.state.tab === 'train' && !this._tabChosen) update.tab = 'versions';
      this.setState(update);
      this.scheduleLs6Sync(data.run);
      if (this.state.consoleOpen) this.loadConsole();
    }); // Ignore errors: the action simply stays hidden
  }

  scheduleLs6Sync = (run) => {
    clearTimeout(this._ls6Timer);
    if (!run || !run.active || !run.is_owner || !this.props.canEdit) return;
    this._ls6Timer = setTimeout(() => this.syncLs6(run), LS6_POLL_MS);
  }

  applyLs6Run = (run) => {
    const previous = this.state.ls6 && this.state.ls6.run;
    this.setState(state => ({ls6: {...state.ls6, run, runs: [run].concat(
      (state.ls6.runs || []).filter(r => r.id !== run.id))}, ls6Busy: false}));
    if (run.state === 'ready' && (!previous || previous.state !== 'ready')) this.handleModelAdded();
    if (this.props.onRunChanged) this.props.onRunChanged(run);
    this.scheduleLs6Sync(run);
  }

  syncLs6 = (run) => {
    if (!this._mounted) return;
    $.ajax({url: this.apiUrl(`runs/${run.id}/sync`), type: 'POST', dataType: 'json'})
      .done(resp => { if (this._mounted) this.applyLs6Run(resp.run); })
      .fail(e => {
        if (!this._mounted) return;
        this.setState({error: this.ls6Error(e), ls6Busy: false});
        // Transient failures keep polling; a lost session waits for the user
        if (!(e.responseJSON || {}).signin_required) this.scheduleLs6Sync(run);
      });
  }

  presets = () => {
    return (this.state.ls6 && this.state.ls6.presets) || CLIENT_PRESETS;
  }

  currentPreset = () => {
    const presets = this.presets();
    const train = this.state.train;
    return PRESET_ORDER.find(name => presets[name] &&
      Object.keys(presets[name]).every(k => Number(train[k]) === presets[name][k])) || 'custom';
  }

  applyPreset = (name) => {
    const bundle = this.presets()[name];
    if (!bundle) return;
    this.setState(state => ({train: {...state.train, ...bundle}}));
  }

  setLever = (key, value) => {
    this.setState(state => ({train: {...state.train, [key]: value}}));
  }

  estimateSeconds = () => {
    const train = this.state.train;
    const images = this.props.task.images_count || 0;
    const size = parseInt(train.image_size) || ESTIMATE.originalSize;
    const area = Math.pow(size / ESTIMATE.referenceSize, 2);
    const iterations = parseInt(train.num_iterations) || 0;
    return ESTIMATE.setupSeconds + images * ESTIMATE.prepSecondsPerImage * area + iterations * ESTIMATE.secondsPerIteration * area;
  }

  formatDuration = (seconds) => {
    const minutes = Math.max(1, Math.round(seconds / 60));
    if (minutes < 60) return interpolate(_("about %(minutes)s min"), {minutes});
    const hours = Math.floor(minutes / 60);
    const rest = minutes % 60;
    return rest ? interpolate(_("about %(hours)s h %(minutes)s min"), {hours, minutes: rest}) : interpolate(_("about %(hours)s h"), {hours});
  }

  handleTrainLs6 = () => {
    const train = this.state.train;
    this.setState({ls6Busy: true, error: ""});
    $.ajax({url: this.apiUrl("runs"), type: 'POST', dataType: 'json',
      data: {num_iterations: train.num_iterations, image_size: train.image_size,
             sh_degree: train.sh_degree, max_gaussians: train.max_gaussians,
             densify_until: train.densify_until, seed_points: train.seed_points,
             validate: train.validate ? 1 : 0, preset: this.currentPreset(),
             node_profile: this.state.nodeProfile,
             make_active: this.keepsShownVersion() ? 0 : 1}})
      .done(resp => { if (this._mounted) {
        this.applyLs6Run(resp.run);
        this.selectConsoleRun(resp.run.id);
      } })
      .fail(e => {
        if (this._mounted) this.setState({ls6Busy: false, error: this.ls6Error(e)});
      });
  }

  handleCancelLs6 = () => {
    const run = this.state.ls6.run;
    this.setState({ls6Busy: true, error: "", confirmStopLs6: false});
    $.ajax({url: this.apiUrl(`runs/${run.id}/cancel`), type: 'POST', dataType: 'json'})
      .done(resp => { if (this._mounted) this.applyLs6Run(resp.run); })
      .fail(e => {
        if (this._mounted) this.setState({ls6Busy: false, error: this.ls6Error(e)});
      });
  }

  consoleRun = () => {
    const ls6 = this.state.ls6 || {};
    return (ls6.runs || []).find(r => r.id === this.state.selectedRunId) || ls6.run;
  }

  selectConsoleRun = (id) => {
    this._consoleGeneration = (this._consoleGeneration || 0) + 1;
    clearTimeout(this._consoleTimer);
    this.setState({selectedRunId: id, consoleLines: [], consoleCursor: 0, consoleEof: false,
      consoleError: "", consoleFollow: true}, () => {
      if (this.state.consoleOpen) this.loadConsole();
    });
  }

  loadConsole = () => {
    clearTimeout(this._consoleTimer);
    const run = this.consoleRun();
    if (!this._mounted || !this.state.consoleOpen || !run || !run.is_owner || run.backend !== 'clusterodx') return;
    const generation = this._consoleGeneration || 0;
    const cursor = this.state.consoleCursor;
    $.getJSON(this.apiUrl(`runs/${run.id}/output`), {line: cursor}).done(data => {
      if (!this._mounted || generation !== (this._consoleGeneration || 0) || !this.state.consoleOpen ||
          !this.consoleRun() || this.consoleRun().id !== run.id) return;
      this.setState(state => ({consoleLines: state.consoleLines.concat(data.lines || []).slice(-5000),
        consoleCursor: data.next_line, consoleEof: !!data.eof, consoleError: ""}), () => {
        if (this.state.consoleFollow && this.consoleElement) this.consoleElement.scrollTop = this.consoleElement.scrollHeight;
      });
      if (!data.eof) this._consoleTimer = setTimeout(this.loadConsole,
        data.next_line > cursor && (data.lines || []).length >= 500 ? 100 : 3000);
    }).fail(e => {
      if (!this._mounted || generation !== (this._consoleGeneration || 0) || !this.consoleRun() || this.consoleRun().id !== run.id) return;
      this.setState({consoleError: this.ls6Error(e)});
      if (!(e.responseJSON || {}).signin_required) this._consoleTimer = setTimeout(this.loadConsole, LS6_POLL_MS);
    });
  }

  toggleConsole = () => {
    this._consoleGeneration = (this._consoleGeneration || 0) + 1;
    clearTimeout(this._consoleTimer);
    this.setState(state => ({consoleOpen: !state.consoleOpen}), this.loadConsole);
  }

  renderTrainingConsole = () => {
    const run = this.consoleRun();
    if (!run || !run.is_owner || run.backend !== 'clusterodx') return null;
    const runs = ((this.state.ls6 || {}).runs || [run]).filter(r => r.is_owner && r.backend === 'clusterodx');
    return <div className="splat-console">
      <button type="button" className="btn btn-default" onClick={this.toggleConsole} aria-expanded={this.state.consoleOpen}>
        {this.state.consoleOpen ? _("Hide training logs") : _("Show training logs")}
      </button>
      {this.state.consoleOpen ? <div>
        <label>{_("Training attempt")}
          <select value={run.id} onChange={e => this.selectConsoleRun(e.target.value)}>
            {runs.map(r => <option key={r.id} value={r.id}>
              {new Date(r.created_at).toLocaleString()} — {this.versionLabel(r)} — {r.state}
            </option>)}
          </select>
        </label>
        <p>{_("Training logs are separate from photogrammetry logs.")}</p>
        <button type="button" className="btn btn-default" onClick={() => {
          if (navigator.clipboard) navigator.clipboard.writeText(this.state.consoleLines.join('\n')).catch(() => this.setState({consoleError: _("Cannot copy logs. Use Download logs.")}));
          else this.setState({consoleError: _("Cannot copy logs. Use Download logs.")});
        }}>{_("Copy visible logs")}</button>
        <a className="btn btn-default" href={this.apiUrl(`runs/${run.id}/output`) + '?download=1'}>{_("Download logs")}</a>
        <label className="splat-checkbox"><input type="checkbox" checked={this.state.consoleFollow} onChange={e => this.setState({consoleFollow: e.target.checked})} /> {_("Follow output")}</label>
        {this.state.consoleError ? <p role="alert">{this.state.consoleError}</p> : null}
        <pre ref={el => { this.consoleElement = el; }} tabIndex="0" aria-label={_("Training output")}
          onScroll={e => { const el = e.currentTarget;
            if (el.scrollHeight - el.scrollTop - el.clientHeight > 30 && this.state.consoleFollow) this.setState({consoleFollow: false});
          }}>{this.state.consoleLines.length ? this.state.consoleLines.join('\n') :
            // A finished attempt with an empty console never got a worker (e.g. LS6 ended the job first).
            this.state.consoleEof ? _("This attempt has no worker output.") : _("Waiting for worker output...")}</pre>
        <small>{_("The console shows the latest 5000 loaded lines. Download logs for the full retained output.")}</small>
      </div> : null}
    </div>;
  }

  renderTrainingSettings(active) {
    const train = this.state.train;
    const preset = this.currentPreset();
    const names = PRESET_ORDER.filter(name => this.presets()[name]);
    return <div className="splat-training-settings">
      <div className="splat-presets">
        <div className="btn-group" role="group" aria-label={_("Quality preset")}>
          {names.map(name => <button key={name} type="button" disabled={active}
            className={"btn btn-sm " + (preset === name ? "btn-primary" : "btn-default")}
            onClick={() => this.applyPreset(name)}>{_(PRESET_LABELS[name])}</button>)}
          {preset === 'custom' ? <button type="button" className="btn btn-sm btn-primary" disabled>{_(PRESET_LABELS.custom)}</button> : null}
        </div>
        <span className="preset-hint">{_(PRESET_HINTS[preset])}</span>
      </div>
      {this.renderNodeSize(active)}
      <a href="javascript:void(0)" className="advanced-toggle" onClick={() => this.setState({showAdvancedTraining: !this.state.showAdvancedTraining})}>
        <i className={"fa fa-fw " + (this.state.showAdvancedTraining ? "fa-caret-down" : "fa-caret-right")}></i> {_("Advanced")}
      </a>
      {this.state.showAdvancedTraining ? <div className="splat-training-advanced">
        <label>{_("Iterations")} <input type="number" min="1" max="30000" step="500" value={train.num_iterations} disabled={active}
          onChange={e => this.setLever('num_iterations', e.target.value)} /></label>
        <label title={_("Longest side of the training images in pixels. 0 keeps the original size.")}>{_("Maximum image size")} <input type="number" min="0" max="4096" step="128" value={train.image_size} disabled={active}
          onChange={e => this.setLever('image_size', e.target.value)} /></label>
        <label title={_("Spherical harmonics degree. 3 captures view-dependent color; 1 or 2 give a smaller model.")}>{_("Color detail")}
          <select value={train.sh_degree} disabled={active} onChange={e => this.setLever('sh_degree', parseInt(e.target.value))}>
            <option value="1">{_("Low (1)")}</option><option value="2">{_("Medium (2)")}</option><option value="3">{_("Full (3)")}</option>
          </select></label>
        <label title={_("Upper bound on the number of splats. 0 removes the limit.")}>{_("Maximum splats")}
          <input type="number" min="0" max="20000000" step="100000" value={train.max_gaussians} disabled={active}
            onChange={e => this.setLever('max_gaussians', e.target.value)} /></label>
        <label title={_("Iteration after which no new splats are created. 0 uses OpenSplat's default (half of the iterations, at most 15000).")}>{_("Densify until")}
          <input type="number" min="0" max="30000" step="500" value={train.densify_until} disabled={active}
            onChange={e => this.setLever('densify_until', e.target.value)} /></label>
        <label title={_("Points sampled from the task's dense point cloud to seed the model.")}>{_("Seed points")}
          <input type="number" min="10000" max="2000000" step="25000" value={train.seed_points} disabled={active}
            onChange={e => this.setLever('seed_points', e.target.value)} /></label>
        <label className="splat-checkbox" title={_("Withhold one random photo from training and report the model's error on it in the console.")}>
          <input type="checkbox" checked={!!train.validate} disabled={active}
            onChange={e => this.setLever('validate', e.target.checked)} /> {_("Validate on a held-out photo")}
        </label>
      </div> : null}
    </div>;
  }

  renderTrainTab() {
    const { ls6, ls6Busy, signinUrl } = this.state;
    if (!ls6) return <div className="processing-splats"><i className="fa fa-circle-notch fa-spin fa-fw"></i></div>;
    if (!ls6.enabled) return <p>{_("Training on LS6 is not enabled on this server. You can still upload a model under Versions.")}</p>;

    const { hasPointCloud, hasCameras, missingImages } = this.assetsInfo();
    const run = ls6.run;
    const active = run && run.active;
    const canTrain = this.props.canEdit && hasPointCloud && hasCameras && !missingImages;
    const cancelable = this.props.canEdit && active && run.is_owner && ['preparing', 'awaiting_signin', 'submitting', 'submission_unknown', 'queued', 'running', 'result_ready', 'cancel_pending'].indexOf(run.state) !== -1;

    return (
      <div className="ls6-training">
        {this.renderAlerts()}
        {run && !(run.state === 'ready' && !active) ?
          <p className={"ls6-status ls6-" + run.state}>
            {active ? <i className="fa fa-circle-notch fa-spin fa-fw"></i> : ""} {_(LS6_STATE_LABELS[run.state] || run.state)}
            {run.error ? <span>: {run.error}</span> : ""}
          </p>
        : ""}
        {run && run.is_owner && (run.state === 'awaiting_signin' || (active && run.owner_signed_in === false)) ?
          <p className="ls6-signin">
            {run.state !== 'awaiting_signin' ? <span>{_("Your Tapis session has expired. The model is still imported when training finishes, but progress and failures show only after you sign in again.")} </span> : null}
            {signinUrl ? <a href={`${signinUrl}?redirect_after=${encodeURIComponent(window.location.pathname)}`}>{_("Sign in again")}</a> : _("Sign in again to continue.")}
          </p>
        : ""}
        {active && !run.is_owner ? <p>{_("Another user started this run.")}</p> : ""}
        {run && run.phase ? <p>{_("Phase")}: {run.phase}
          {run.progress ? ` (${run.progress.iteration} / ${run.progress.total})` : ''}</p> : null}
        {!this.props.canEdit ? <p>{_("You don't have permission to train a model for this task.")}</p> : null}
        {canTrain ? this.renderTrainingSettings(active) : null}
        {canTrain && !active ? this.renderMakeActive() : null}
        {canTrain && !active ? this.renderRetentionNotice(ls6.runs) : null}
        {canTrain && !active ? this.renderTrainCost() : null}
        {canTrain ? <div className="splat-train-actions">
          <button type="button" className="btn btn-primary" onClick={this.handleTrainLs6} disabled={ls6Busy || active}>
            <i className={ls6Busy ? "fa fa-circle-notch fa-spin fa-fw" : "fa fa-bolt fa-fw"}></i> {_("Train on LS6")}
          </button>
          {cancelable && !this.state.confirmStopLs6 ?
            <button type="button" className="btn btn-default splat-stop" onClick={() => this.setState({confirmStopLs6: true})} disabled={ls6Busy}>{_("Stop training…")}</button>
          : ""}
          {!active ? <span className="time-hint" title={_("A rough estimate from previous runs on LS6. Time waiting in the queue is not included.")}>
            <i className="far fa-clock"></i> {interpolate(_("Estimated training time: %(time)s (plus queue wait)"), {time: this.formatDuration(this.estimateSeconds())})}
          </span> : null}
        </div> : ""}
        {cancelable && this.state.confirmStopLs6 ?
          <div className="alert alert-warning splat-stop-confirm">
            <p>{interpolate(_("Stop this training run? It was submitted %(time)s ago. Stopping ends the Lonestar6 job, and this run will not produce a model."),
                            {time: this.formatDuration((Date.now() - new Date(run.created_at).getTime()) / 1000)})}</p>
            <button type="button" className="btn btn-danger btn-sm splat-stop-yes" onClick={this.handleCancelLs6} disabled={ls6Busy}>{_("Stop training")}</button>
            {" "}
            <button type="button" className="btn btn-default btn-sm splat-stop-no" onClick={() => this.setState({confirmStopLs6: false})}>{_("Keep training")}</button>
          </div> : ""}
        {this.renderTrainingConsole()}
      </div>
    );
  }

  renderVersionsTab() {
    const { canEdit } = this.props;
    const { uploading, processing } = this.state;
    const { hasPointCloud, hasCameras } = this.assetsInfo();
    return <div className="splat-versions-tab">
      {this.renderVersionsTable()}
      {canEdit ? <div className="splats-upload-area">
        <button ref={(el) => (this.uploadBtn = el)} disabled={uploading || processing || !hasPointCloud} type="button" className="btn btn-default"
          title={!hasPointCloud ? _("Uploading a splats model requires a point cloud.") : ""}>
          <i className="glyphicon glyphicon-upload"></i> {_('Upload a model')}
        </button>
        <span className="upload-hint">{ACCEPTED_EXTENSIONS.replace(/,/g, ", ")}</span>
        {uploading && (
          <div className="upload-progress-area">
            <UploadProgressBar
              progress={this.state.progress}
              totalBytes={this.state.totalBytes}
              totalBytesSent={this.state.totalBytesSent}
              totalCount={1}
              format={(perc) => {
                if (parseFloat(perc) === 100) return _("Finalizing... please wait");
                return `${perc}%`;
              }}
            />
            <button type="button" className="btn btn-danger btn-sm" onClick={this.handleCancel}>
              <i className="glyphicon glyphicon-remove-circle"></i> {_('Cancel')}
            </button>
          </div>
        )}
      </div> : null}
      {hasCameras || hasPointCloud ? <div className="train-elsewhere">
        <a href="javascript:void(0)" className="advanced-toggle" onClick={() => this.setState({showTrainElsewhere: !this.state.showTrainElsewhere})}>
          <i className={"fa fa-fw " + (this.state.showTrainElsewhere ? "fa-caret-down" : "fa-caret-right")}></i> {_("Train elsewhere")}
        </a>
        {this.state.showTrainElsewhere ? <div>
          {this.renderAlerts()}
          {this.renderSteps()}
        </div> : null}
      </div> : null}
    </div>;
  }

  assetsInfo() {
    const { task } = this.props;
    const availableAssets = task.available_assets || [];
    return {
      hasPointCloud: availableAssets.indexOf('georeferenced_model.laz') !== -1,
      hasCameras: availableAssets.indexOf('cameras.json') !== -1 &&
                  availableAssets.indexOf('shots.geojson') !== -1,
      missingImages: task.compacted || task.images_count === 0
    };
  }

  renderAlerts() {
    const { hasPointCloud, hasCameras, missingImages } = this.assetsInfo();

    return [
      !hasCameras && hasPointCloud ?
        <div key="missing-cameras" className="alert alert-warning">
          <i className="fa fa-exclamation-triangle"></i> {_("This task is missing camera information. Training data cannot be downloaded.")}
        </div>
      : "",
      hasCameras && !hasPointCloud ?
        <div key="missing-pointcloud" className="alert alert-warning">
          <i className="fa fa-exclamation-triangle"></i> {_("This task is missing a point cloud. The training data will include an empty point cloud. Some training software might not work properly without one. Uploading a splats model requires a point cloud.")}
        </div>
      : "",
      !hasCameras && !hasPointCloud ?
        <div key="missing-cameras-pointcloud" className="alert alert-warning">
          <i className="fa fa-exclamation-triangle"></i> {_("This task is missing camera information and a point cloud. No splats can be downloaded or uploaded.")}
        </div>
      : "",
      hasCameras && missingImages ?
        <div key="missing-images" className="alert alert-warning">
          <i className="fa fa-exclamation-triangle"></i> {_("The images for this task are not available, so they will not be part of the download. After extracting the .zip file, copy the original images into the \"images\" folder before training.")}
        </div>
      : "",
      this.state.nadirWarning ?
        <div key="nadir" className="alert alert-warning">
          <i className="fa fa-exclamation-triangle"></i> {_("Most images in this dataset are nadir. Splats typically require obliques and/or orbits for good results.")}
        </div>
      : ""
    ];
  }

  renderSteps() {
    const { exporting, exportProgress, showResizeOptions, resizeMode } = this.state;
    const { hasCameras } = this.assetsInfo();
    const downloadDisabled = !hasCameras || exporting;

    return (
      <div>
                <div className="splats-step theme-border-highlight-9">
                  <div className="step-number step-button theme-background-highlight">1</div>
                  <div className="step-body">
                    <div className="download-area">
                      <button onClick={this.handleDownload}
                          disabled={downloadDisabled} type="button" className="btn btn-primary">
                          {exporting ? <i className="fa fa-spin fa-circle-notch fa-fw"/> : <i className="fa fa-download fa-fw"/>} {exporting ? _("Downloading...") : _("Download Training Data")}{exporting && exportProgress !== null ? ` (${exportProgress.toFixed(0)}%)` : ""}
                      </button>
                      <button type="button" className="btn btn-default toggle-options" title={_("Options")}
                          disabled={downloadDisabled}
                          onClick={() => this.setState({showResizeOptions: !showResizeOptions})}>
                          <i className="fa fa-cog"></i>
                      </button>
                      {showResizeOptions && (
                        <div className="resize-images">
                          <label>{_("Resize Images")}</label>
                          <div className="btn-group">
                            <button type="button" className="btn btn-default dropdown-toggle" data-toggle="dropdown">
                                {ResizeModes.toHuman(resizeMode)} <span className="caret"></span>
                            </button>
                            <ul className="dropdown-menu">
                                {ResizeModes.all().map(mode =>
                                <li key={mode}>
                                    <a href="javascript:void(0);"
                                        onClick={this.setResizeMode(mode)}>
                                        <i style={{opacity: resizeMode === mode ? 1 : 0}} className="fa fa-check"></i> {ResizeModes.toHuman(mode)}</a>
                                </li>
                                )}
                            </ul>
                          </div>
                          <div className={"resize-control " + (resizeMode === ResizeModes.NO ? "hide" : "")}>
                            <input
                                type="number"
                                step="100"
                                className="form-control"
                                onChange={this.handleResizeSizeChange}
                                value={this.state.resizeSize}
                            />
                            <span>{_("px")}</span>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </div>

                <div className="splats-step theme-border-highlight-9">
                  <div className="step-number theme-background-highlight">2</div>
                  <div className="step-body">
                    <p>
                      <Trans params={{link_start: `<a href="${window.__splatDocsLink}" target="_blank">`, link_end: '</a>'}}>
                        {_("Train a model using %(link_start)s compatible software %(link_end)s")}
                      </Trans>
                    </p>
                  </div>
                </div>

                <div className="splats-step last">
                  <div className="step-number theme-background-highlight">3</div>
                  <div className="step-body">
                    <p>{this.props.canEdit ? _("Upload the trained model with the button above. It becomes a new version of this task's splats.")
                                           : _("You don't have permission to upload a splats model to this task.")}</p>
                  </div>
                </div>
      </div>
    );
  }

  switchTab = (tab) => {
    this._tabChosen = true;
    this.setState({tab});
  }

  render() {
    const { processing, checkingShots, tab, ls6 } = this.state;
    const inProgress = ls6 && ls6.run && ls6.run.active;
    const versionCount = this.versions().length;

    return (
      <div ref={(el) => (this.modal = el)} className="modal splats-dialog" tabIndex="-1" data-backdrop="static">
        <div className="modal-dialog modal-lg">
          <div ref={(el) => (this.dropzone = el)} className="modal-content">
            <div className="modal-header">
              <button type="button" className="close" onClick={this.handleClose}>
                <span>&times;</span>
              </button>
              <h4 className="modal-title">{_('Gaussian Splats')}</h4>
            </div>
            <div className="modal-body">
              <ErrorMessage bind={[this, 'error']} />
              <ul className="nav nav-tabs splat-tabs" role="tablist">
                <li role="presentation" className={tab === 'train' ? "active" : ""}>
                  <a href="javascript:void(0)" role="tab" onClick={() => this.switchTab('train')}>
                    <i className="fa fa-bolt fa-fw"></i> {_("Train")}{inProgress ? <i className="fa fa-circle-notch fa-spin fa-fw tab-busy" title={_(LS6_STATE_LABELS[ls6.run.state] || ls6.run.state)}></i> : null}
                  </a>
                </li>
                <li role="presentation" className={tab === 'versions' ? "active" : ""}>
                  <a href="javascript:void(0)" role="tab" onClick={() => this.switchTab('versions')}>
                    <i className="fa fa-layer-group fa-fw"></i> {_("Versions")}{versionCount ? <span className="badge">{versionCount}</span> : null}
                  </a>
                </li>
                {this.state.hasModel ? <li role="presentation" className="pull-right">
                  <a href={this.viewerUrl(null)} className="view-3d"><i className="fa fa-splat"></i> {_("View in 3D")}</a>
                </li> : null}
              </ul>
              {processing && (
                <div className="processing-splats">
                  {_("Processing splats model... this might take a bit")} <i className="fa fa-circle-notch fa-spin fa-fw"></i>
                </div>
              )}
              {checkingShots && !processing && (
                <div className="processing-splats">
                  <i className="fa fa-circle-notch fa-spin fa-fw"></i>
                </div>
              )}
              {/* Both panes stay mounted (hidden with CSS) so an upload in progress survives a tab switch */}
              {!processing && !checkingShots ? <div style={{display: tab === 'train' ? "block" : "none"}}>{this.renderTrainTab()}</div> : ""}
              {!processing && !checkingShots ? <div style={{display: tab === 'versions' ? "block" : "none"}}>{this.renderVersionsTab()}</div> : ""}
            </div>
            <div className="modal-footer">
              <button type="button" className="btn btn-default" onClick={this.handleClose}>
                {_('Close')}
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }
}

export default SplatsDialog;
