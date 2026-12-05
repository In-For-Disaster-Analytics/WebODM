import React from 'react';
import PropTypes from 'prop-types';
import { diffTaskSettings, diffLine } from '../classes/TaskVersionDiff';
import { _, interpolate } from '../classes/gettext';

// Fork (UX-37): the settings that differ between a version and the one it was made from
// (what changed in the options and in the compute settings), shown under the version.
class TaskVersionDiff extends React.Component {
  static propTypes = {
    task: PropTypes.object.isRequired,   // the later version
    parent: PropTypes.object             // the version it was made from; missing when not listed
  }

  renderGroup(title, entries, className){
    if (entries.length === 0) return "";
    return (
      <div className={className}>
        <strong>{title}</strong>
        <ul className="list-unstyled">
          {entries.map(e => <li key={e.name}>{diffLine(e)}</li>)}
        </ul>
      </div>
    );
  }

  render(){
    const { task, parent } = this.props;
    if (!parent){
      return <div className="task-version-diff text-muted">{_("The version this one was made from is no longer listed.")}</div>;
    }

    const diff = diffTaskSettings(parent, task);
    const title = interpolate(_("Changed since v%(version)s"), { version: parent.version });
    if (diff.compute.length === 0 && diff.options.length === 0){
      return <div className="task-version-diff text-muted">{interpolate(_("Same settings as v%(version)s."), { version: parent.version })}</div>;
    }

    return (
      <div className="task-version-diff">
        <div className="task-version-diff-title text-muted">{title}</div>
        {this.renderGroup(_("Options"), diff.options, "diff-options")}
        {this.renderGroup(_("Compute settings"), diff.compute, "diff-compute")}
      </div>
    );
  }
}

export default TaskVersionDiff;
