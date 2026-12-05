import React from 'react';
import PropTypes from 'prop-types';
import { _ } from '../classes/gettext';
import { downloadGroups, fetchSizes, isFinished } from '../classes/DownloadsList';
import { focusFirstControl, isEscape } from '../classes/PanelFocus';

// Fork (UX-44, view-9, #41): a "Downloads" button that opens a list of the task's outputs
// with their sizes, and says which outputs the task did not make and why.
class DownloadsPanel extends React.Component {
  static propTypes = {
    task: PropTypes.object.isRequired,
    direction: PropTypes.string,         // "up" (default) opens above the button
    canChange: PropTypes.bool            // editors also see the backup and the all-outputs ZIP of a cropped task
  };
  static defaultProps = { direction: "up", canChange: false };

  state = { open: false, sizes: {}, loadingSizes: false, fullTask: null, failed: false };

  // The map knows only a few fields of its task. When the list of outputs is missing, the
  // full task is read from the API, as the map's imagery popup does.
  task = () => this.state.fullTask || this.props.task;
  needsTask = () => !Array.isArray(this.props.task.available_assets) && !this.state.fullTask;

  componentWillUnmount(){
    this.unmounted = true;
    document.removeEventListener('mousedown', this.handleOutside);
  }

  // Same rule as the download menu on the map: without edit rights, no backup, and no all-outputs ZIP for a cropped task
  hidden = () => this.props.canChange ? [] : (this.task().crop ? ["all.zip", "backup.zip"] : ["backup.zip"]);

  produced = () => (this.task().available_assets || []).filter(a => this.hidden().indexOf(a) === -1);

  open = () => {
    this.setState({open: true, loadingSizes: true, failed: false}, () => {
      focusFirstControl(this.panel);
      document.addEventListener('mousedown', this.handleOutside);
    });
    const withTask = this.needsTask() ?
      fetch(`/api/projects/${this.props.task.project}/tasks/${this.props.task.id}/`, {credentials: "same-origin"})
        .then(res => { if (!res.ok) throw new Error(res.status); return res.json(); })
        .then(full => new Promise(resolve => this.setState({fullTask: full}, resolve)))
        .catch(() => { if (!this.unmounted) this.setState({failed: true, loadingSizes: false}); return false; }) :
      Promise.resolve(true);
    withTask.then(ok => {
      if (ok === false || this.unmounted) return null;
      return fetchSizes(this.task(), this.produced());
    }).then(sizes => {
      if (sizes && !this.unmounted) this.setState({sizes, loadingSizes: false});
    });
  }

  close = (restoreFocus) => {
    document.removeEventListener('mousedown', this.handleOutside);
    this.setState({open: false}, () => { if (restoreFocus && this.button) this.button.focus(); });
  }

  toggle = () => this.state.open ? this.close(false) : this.open();

  handleOutside = (e) => {
    if (this.root && !this.root.contains(e.target)) this.close(false);
  }

  handleKeyDown = (e) => {
    if (isEscape(e) && this.state.open){
      e.stopPropagation();
      this.close(true);
    }
  }

  renderItem = (item) => {
    if (!item.produced){
      return (<li key={item.asset} className="downloads-item downloads-item-missing">
        <div className="downloads-item-row">
          <span className="downloads-item-name"><i className={item.icon + " fa-fw"} aria-hidden="true"></i> {item.label}</span>
          <span className="downloads-item-state">{_("Not produced")}</span>
        </div>
        {item.hint ? <div className="downloads-item-hint">{item.hint}</div> : ""}
      </li>);
    }
    return (<li key={item.asset} className="downloads-item">
      <a className="downloads-item-row" href={item.url}>
        <span className="downloads-item-name"><i className={item.icon + " fa-fw"} aria-hidden="true"></i> {item.label}</span>
        <span className="downloads-item-state">{item.size || (this.state.loadingSizes ? "…" : "")}</span>
      </a>
    </li>);
  }

  render(){
    const task = this.task();
    const { open, failed } = this.state;
    const finished = isFinished(task);
    const loading = this.needsTask() && !failed;
    const groups = open && finished && !loading && !failed ? downloadGroups(task, this.state.sizes, this.hidden()) : [];

    return (<div className={"downloads-panel " + (this.props.direction === "up" ? "dropup" : "")} ref={r => this.root = r} onKeyDown={this.handleKeyDown}>
      <button type="button" className="btn btn-sm btn-secondary downloads-button" ref={r => this.button = r}
              aria-label={_("Downloads")} aria-expanded={open} aria-controls={"downloads-" + task.id} onClick={this.toggle}>
        <i className="glyphicon glyphicon-download" aria-hidden="true"></i><span className="hidden-xs hidden-sm"> {_("Downloads")}</span>
      </button>
      {open ? <div className="downloads-popover" id={"downloads-" + task.id} role="region" aria-label={_("Downloads")} tabIndex={-1} ref={r => this.panel = r}>
        {failed ? <p className="downloads-wait">{_("The list of outputs could not be loaded. Try again in a moment.")}</p> :
         loading ? <p className="downloads-wait">{_("Loading…")}</p> :
         finished ? groups.map(group => <section key={group.id} className="downloads-group">
          <h4>{group.label}</h4>
          <ul>{group.items.map(this.renderItem)}</ul>
        </section>) : <p className="downloads-wait">{_("The outputs are listed here when the task has finished.")}</p>}
        {this.hidden().indexOf("backup.zip") === -1 ? <p className="downloads-more">
          <a href={`/api/projects/${task.project}/tasks/${task.id}/backup`}>{_("Backup (to move this task to another WebODM)")}</a>
        </p> : ""}
      </div> : ""}
    </div>);
  }
}

export default DownloadsPanel;
