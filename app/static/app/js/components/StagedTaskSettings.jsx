import React from 'react';
import PropTypes from 'prop-types';
import $ from 'jquery';
import ErrorMessage from './ErrorMessage';
import NewTaskPanel from './NewTaskPanel';
import { _ } from '../classes/gettext';

// Fork (UX-38, setup-10): a task staged from a server folder ("Process Images") used to start
// with default options on an automatic node, with no allocation or compute plan. This asks the
// same questions as a new task (the wizard, including its Compute step), saves the answers on
// the staged task, then hands over to the host, which starts it.
class StagedTaskSettings extends React.Component {
  static propTypes = {
    task: PropTypes.object.isRequired,       // the staged (partial) task
    imagesCount: PropTypes.number.isRequired,
    projectId: PropTypes.number.isRequired,
    onSaved: PropTypes.func.isRequired,      // settings saved: start the task (may return the request)
    onCancel: PropTypes.func.isRequired
  };

  state = { error: "" };

  // Fields of the task API that the wizard's answers set
  patchBody = taskInfo => ({
    name: taskInfo.name,
    options: taskInfo.options,
    tags: taskInfo.tags,
    processing_node: taskInfo.selectedNode.id,
    auto_processing_node: taskInfo.selectedNode.key == "auto"
  });

  // Saves the settings, then starts the task. Returns a promise that fails when either step
  // fails, so the panel leaves its busy state.
  handleSave = taskInfo => {
    this.setState({error: ""});
    const { task, projectId } = this.props;
    const result = $.Deferred();
    $.ajax({
      url: `/api/projects/${projectId}/tasks/${task.id}/`,
      contentType: 'application/json',
      data: JSON.stringify(this.patchBody(taskInfo)),
      dataType: 'json',
      type: 'PATCH'
    }).done(() => {
      const started = this.props.onSaved();
      if (started && typeof started.done === 'function') started.done(() => result.resolve()).fail(() => result.reject());
      else result.resolve();
    }).fail(() => {
      this.setState({error: _("Could not save the settings for this task. Please try again.")});
      result.reject();
    });
    return result.promise();
  };

  render(){
    const { task, imagesCount, projectId, onCancel } = this.props;
    return (
      <div className="staged-task-settings">
        <ErrorMessage bind={[this, 'error']} />
        <NewTaskPanel
          onSave={this.handleSave}
          onCancel={onCancel}
          filesCount={imagesCount}
          showResize={false}
          showAlign={false}
          projectId={projectId}
          suggestedTaskName={() => Promise.resolve(task.name || "")}
        />
      </div>
    );
  }
}

export default StagedTaskSettings;
