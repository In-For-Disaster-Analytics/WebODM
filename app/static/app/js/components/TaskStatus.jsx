import React from 'react';
import PropTypes from 'prop-types';
import { _, interpolate } from '../classes/gettext';

// How old the last successful refresh may get before the row says it is not updating
export const STALE_AFTER_MS = 60000;
// Consecutive failed refreshes before the row says it is not updating
export const STALE_AFTER_FAILURES = 2;

// "just now", "20 s ago", "2 min ago", "3 h ago"
export const formatAgo = ms => {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 10) return _("just now");
  if (s < 60) return interpolate(_("%(n)s s ago"), {n: s});
  const m = Math.floor(s / 60);
  if (m < 60) return interpolate(_("%(n)s min ago"), {n: m});
  return interpolate(_("%(n)s h ago"), {n: Math.floor(m / 60)});
};

// Fork (UX-29, wait-2, wait-4, wait-5): the status of a task row. It shows the % as text,
// a progress bar with role=progressbar, a polite live region for status changes, how
// recently the row was refreshed (and a stale state when refreshes keep failing) and a
// short status word on phones.
//
// Extension points for the Lonestar6 job lifecycle (queue, submitted-at, "Cancel requested",
// "needs Tapis login"): `extraLines` adds lines below the status, and `secondary` adds a
// block (for example a notice with a link) below those. Both are optional and render nothing
// when empty, so callers can plug in without changing this component.
// Fork (UX-36): TaskListItem fills both with TaskRunStatus (the Lonestar6 run state, queue and
// job ID); this component is unchanged.
class TaskStatus extends React.Component {
  static propTypes = {
    text: PropTypes.string.isRequired,       // the full status text
    shortText: PropTypes.string,             // one word, shown on phones (defaults to `text`)
    type: PropTypes.oneOf(['neutral', 'done', 'error']),
    icon: PropTypes.string,                  // icon class names
    fillColor: PropTypes.string,             // tint for the whole label when there is no bar
    progress: PropTypes.number,              // 0-100 for a determinate bar; omit for none
    updatedAt: PropTypes.number,             // ms timestamp of the last successful refresh; omit when the row does not refresh
    refreshFailures: PropTypes.number,       // consecutive failed refreshes
    extraLines: PropTypes.arrayOf(PropTypes.node),
    secondary: PropTypes.node
  };

  static defaultProps = {
    type: 'neutral',
    icon: '',
    fillColor: 'rgba(255, 255, 255, 0)',
    refreshFailures: 0,
    extraLines: []
  };

  state = { now: Date.now() };

  componentDidMount(){
    if (this.props.updatedAt !== undefined) this.startClock();
  }

  componentDidUpdate(){
    if (this.props.updatedAt !== undefined) this.startClock();
    else this.stopClock();
  }

  componentWillUnmount(){
    this.stopClock();
  }

  startClock(){
    if (!this.clock) this.clock = setInterval(() => this.setState({now: Date.now()}), 10000);
  }

  stopClock(){
    if (this.clock){
      clearInterval(this.clock);
      this.clock = null;
    }
  }

  isStale(age){
    return this.props.refreshFailures >= STALE_AFTER_FAILURES || age > STALE_AFTER_MS;
  }

  render(){
    const { text, shortText, type, icon, fillColor, progress, updatedAt, extraLines, secondary } = this.props;
    const determinate = typeof progress === 'number' && isFinite(progress);
    const percent = determinate ? Math.max(0, Math.min(100, Math.round(progress))) : null;
    const age = updatedAt !== undefined ? Math.max(0, Math.max(this.state.now, updatedAt) - updatedAt) : 0;
    const stale = updatedAt !== undefined && this.isStale(age);

    // With a bar the label stays untinted; otherwise the whole label carries the tint
    const background = determinate ? 'none' : `linear-gradient(90deg, ${fillColor} 100%, rgba(255, 255, 255, 0) 100%)`;
    const lines = extraLines.filter(l => l !== null && l !== undefined && l !== false && l !== "");

    return (
      <div className="fork-task-status">
        <div className={"status-label theme-border-primary " + type} style={{background}} title={text}>
          <i className={icon} aria-hidden="true"></i>
          <div className="fork-status-text">
            <span className="fork-status-full"> {text}</span>
            <span className="fork-status-short"> {shortText || text}</span>
            {determinate ? <span className="fork-status-percent"> {percent}%</span> : ""}
          </div>
        </div>
        {determinate ?
          <div className="fork-status-bar" role="progressbar" aria-label={text}
               aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
            <span style={{width: percent + '%'}}></span>
          </div>
        : ""}
        {updatedAt !== undefined ?
          <div className={"fork-status-updated" + (stale ? " stale" : "")}>
            {stale ?
              <span><i className="fa fa-exclamation-triangle" aria-hidden="true"></i> {interpolate(_("Not updating. Last updated %(ago)s"), {ago: formatAgo(age)})}</span>
            : interpolate(_("Updated %(ago)s"), {ago: formatAgo(age)})}
          </div>
        : ""}
        {lines.map((line, i) => <div key={i} className="fork-status-line">{line}</div>)}
        {secondary ? <div className="fork-status-secondary">{secondary}</div> : ""}
        <span className="sr-only" role="status" aria-live="polite" aria-atomic="true">
          {stale ? _("Not updating") : text}
        </span>
      </div>
    );
  }
}

export default TaskStatus;
