import React from 'react';
import PropTypes from 'prop-types';
import HpcAccessBanner from './HpcAccessBanner';
import { adviceForTask, errorDetailsText, copyText, mailtoHref, SUPPORT_EMAIL, USER_GUIDE_FAILURES_URL, CLASS } from '../classes/FailureAdvice';
import { _ } from '../classes/gettext';

// Fork (UX-03, recover-1, recover-2, recover-9, recover-11): what went wrong with a failed
// task and what to do next, without opening the console. Fetches the console tail once
// when it appears (the parent mounts it only for a failed, expanded task).
class TaskFailureAdvice extends React.Component {
  static propTypes = {
    task: PropTypes.object.isRequired,
    optionsDocsLink: PropTypes.string,
    // Optional: restarts the task. Offered once HPC access has been set up (recover-6).
    onRestart: PropTypes.func
  };

  static defaultProps = {
    optionsDocsLink: ''
  };

  state = { lines: [], copied: false };

  componentDidMount(){
    const { task } = this.props;
    this.request = $.getJSON(`/api/projects/${task.project}/tasks/${task.id}/output/?f=json&limit=-200`)
      .done(res => {
        if (res && Array.isArray(res.lines)) this.setState({lines: res.lines});
      });
  }

  componentWillUnmount(){
    this.unmounted = true;
    if (this.request && this.request.abort) this.request.abort();
    clearTimeout(this.copyTimeout);
  }

  // A copy through a hidden textarea; true when the browser says it copied
  copyWithTextarea = text => {
    const el = document.createElement('textarea');
    el.value = text;
    el.style.position = 'fixed';
    el.style.opacity = '0';
    document.body.appendChild(el);
    el.select();
    try{
      return document.execCommand('copy');
    }catch(e){
      return false;
    }finally{
      document.body.removeChild(el);
    }
  }

  // "Copied" only once the copy is known to have worked
  copied = () => {
    if (this.unmounted) return;
    this.setState({copied: true});
    clearTimeout(this.copyTimeout);
    this.copyTimeout = setTimeout(() => this.setState({copied: false}), 2000);
  }

  copy = text => {
    // navigator.clipboard is only available in secure contexts (HTTPS), and the browser may refuse it
    if (navigator.clipboard !== undefined && typeof navigator.clipboard.writeText === 'function'){
      navigator.clipboard.writeText(text).then(this.copied, () => { if (this.copyWithTextarea(text)) this.copied(); });
    }else if (this.copyWithTextarea(text)){
      this.copied();
    }
  }

  render(){
    const { task, optionsDocsLink, onRestart } = this.props;
    const advice = adviceForTask(task, this.state.lines, optionsDocsLink);
    const details = errorDetailsText(task, this.state.lines, advice.key);
    const text = copyText(task, advice, details);
    const links = advice.links.slice();
    if (USER_GUIDE_FAILURES_URL) links.push({href: USER_GUIDE_FAILURES_URL, label: _("More about failed tasks")});

    return (
      <div className="task-failure-advice">
        <div className="task-warning">
          <i className="fa fa-support"></i>
          <div className="failure-body">
            <strong className="failure-summary">{advice.summary}</strong>
            <div className="failure-step">{advice.step}</div>
            {links.length ? <div className="failure-links">
              {links.map((l, i) => <span key={l.href}>{i > 0 ? " · " : ""}<a href={l.href} target="_blank" rel="noopener noreferrer">{l.label}</a></span>)}
            </div> : ""}
            {advice.key === CLASS.CREDENTIALS ? <HpcAccessBanner compact={true} refreshOnMount={true} onRestart={onRestart} /> : ""}
          </div>
        </div>
        <div className="task-error-details">
          <strong>{_("Error details")}</strong>
          <pre className="failure-error-text">{details || _("No error text was recorded for this task.")}</pre>
          <button type="button" className="btn btn-xs btn-default failure-copy" onClick={() => this.copy(text)}>
            <i className={this.state.copied ? "fa fa-check fa-fw" : "far fa-clipboard fa-fw"}></i> {this.state.copied ? _("Copied") : _("Copy")}
          </button>
          {" "}
          <a className="btn btn-xs btn-default failure-email" href={mailtoHref(task, text)}>
            <i className="far fa-envelope fa-fw"></i> {_("Email support")} <span className="failure-email-address">({SUPPORT_EMAIL})</span>
          </a>
        </div>
      </div>
    );
  }
}

export default TaskFailureAdvice;
