import React from 'react';
import PropTypes from 'prop-types';
import $ from 'jquery';
import HpcAccess from './classes/HpcAccess';
import { _, interpolate } from './classes/gettext';
import { SUPPORT_EMAIL } from './classes/Support';

// Fork (UX-22, nav-2): the checklist on /hpc-access/. It says in plain words whether the
// signed-in user's TACC account is ready to run WebODM jobs on Lonestar6, and offers the
// one-click fix HpcAccessBanner offers. Heading, intro and help links come from the Django
// template (fork_hpc_access.html).

const STATE = {
  CHECKING: 'checking',
  READY: 'ready',
  ACTION: 'action',
  UNKNOWN: 'unknown',
  UNAVAILABLE: 'unavailable'
};

const ICONS = {
  [STATE.CHECKING]: 'fa-circle-notch fa-spin',
  [STATE.READY]: 'fa-check-circle',
  [STATE.ACTION]: 'fa-exclamation-triangle',
  [STATE.UNKNOWN]: 'fa-question-circle',
  [STATE.UNAVAILABLE]: 'fa-ban'
};

const stateLabel = state => ({
  [STATE.CHECKING]: _("Checking…"),
  [STATE.READY]: _("Ready"),
  [STATE.ACTION]: _("Needs action"),
  [STATE.UNKNOWN]: _("Couldn't check"),
  [STATE.UNAVAILABLE]: _("Not available")
}[state]);

const Row = ({ state, title, children, className = "" }) => (
  <li className={`hpc-access-row hpc-access-row-${state} ${className}`}>
    <i className={`fa fa-fw ${ICONS[state]} hpc-access-icon`} aria-hidden="true"></i>
    <div className="hpc-access-row-body">
      <h3 className="hpc-access-row-title">
        {title} <span className="hpc-access-state">{stateLabel(state)}</span>
      </h3>
      {children}
    </div>
  </li>
);

class HpcAccessStatus extends React.Component {
  static defaultProps = {
    username: "",
    supportEmail: SUPPORT_EMAIL,
    autoLoad: true
  };

  static propTypes = {
    username: PropTypes.string,
    supportEmail: PropTypes.string,
    autoLoad: PropTypes.bool
  };

  constructor(props){
    super(props);

    this.state = {
      loading: false,
      status: null,          // payload from GET /api/tapis/hpc-access/
      allocations: null,     // array from /api/tas/allocations/
      allocationsFailed: false,
      allocationsLoading: false,
      creating: false,
      createError: "",
      created: false,
      checkedRecently: false // a "Check again" that the server did not re-run
    };

    this.load = this.load.bind(this);
    this.loadAllocations = this.loadAllocations.bind(this);
    this.handleCheckAgain = this.handleCheckAgain.bind(this);
    this.handleCreate = this.handleCreate.bind(this);
  }

  componentDidMount(){
    if (this.props.autoLoad) this.load(false);
  }

  componentWillUnmount(){
    this.unmounted = true;
    ['statusRequest', 'allocationsRequest', 'createRequest'].forEach(name => {
      if (this[name] && this[name].abort) this[name].abort();
    });
  }

  isHidden(status){
    return !!status && status.status === HpcAccess.STATUS.UNKNOWN &&
      HpcAccess.HIDDEN_CODES.indexOf(status.code) !== -1;
  }

  load(refresh){
    const previous = this.state.status;
    this.setState({loading: true, createError: "", checkedRecently: false});

    this.statusRequest = HpcAccess.fetchStatus({refresh})
      .done(payload => {
        if (this.unmounted) return;
        const status = payload || {status: HpcAccess.STATUS.UNKNOWN, code: 'unexpected_response'};
        // The server runs a forced re-check at most once per interval; an unchanged
        // timestamp means we are looking at the earlier result.
        const unchanged = refresh && !!previous && !!status.checked_at && status.checked_at === previous.checked_at;
        this.setState({status, loading: false, checkedRecently: unchanged});
        if (!this.isHidden(status)) this.loadAllocations();
      })
      .fail(jqXHR => {
        if (this.unmounted || !jqXHR || jqXHR.statusText === "abort") return;
        if (jqXHR.status === 429 && previous){
          // Throttled: keep the result we have and say so.
          this.setState({loading: false, checkedRecently: true});
          return;
        }
        this.setState({
          loading: false,
          status: {
            status: HpcAccess.STATUS.UNKNOWN,
            code: jqXHR.status === 429 ? 'throttled' : 'request_failed',
            detail: ""
          }
        });
      });
  }

  loadAllocations(){
    if (this.allocationsRequest && this.allocationsRequest.abort) this.allocationsRequest.abort();
    this.setState({allocationsLoading: true});

    this.allocationsRequest = HpcAccess.fetchAllocations()
      .done(json => {
        if (this.unmounted) return;
        this.setState({
          allocations: json && Array.isArray(json.allocations) ? json.allocations : [],
          allocationsFailed: false,
          allocationsLoading: false
        });
      })
      .fail(jqXHR => {
        if (this.unmounted || (jqXHR && jqXHR.statusText === "abort")) return;
        this.setState({allocations: null, allocationsFailed: true, allocationsLoading: false});
      });
  }

  handleCheckAgain(){
    this.load(true);
  }

  handleCreate(){
    this.setState({creating: true, createError: "", checkedRecently: false});

    this.createRequest = HpcAccess.createCredential()
      .done(payload => {
        if (this.unmounted) return;
        this.setState({
          creating: false,
          created: !!payload && payload.status === HpcAccess.STATUS.READY,
          status: payload || this.state.status
        });
      })
      .fail(jqXHR => {
        if (this.unmounted || (jqXHR && jqXHR.statusText === "abort")) return;
        const payload = (jqXHR && jqXHR.responseJSON) || {};
        if (payload.code === 'already_ready'){
          this.setState({creating: false, created: true, status: payload});
          return;
        }
        this.setState({
          creating: false,
          createError: HpcAccess.friendlyMessage(payload.code, payload.detail)
        });
      });
  }

  // A confirmed empty list means no allocation; an unknown one must not hide the fix.
  hasNoAllocation(){
    return this.state.allocations !== null && this.state.allocations.length === 0;
  }

  // Fork (UX-53): someone without an allocation writes to the DSO team about collaborating;
  // the page does not send them to an allocation's owner.
  supportLink(){
    const { supportEmail } = this.props;
    return <a href={`mailto:${supportEmail}`}>{supportEmail}</a>;
  }

  renderSignIn(status){
    const { username, supportEmail } = this.props;

    if (!status) return <Row state={STATE.CHECKING} title={_("TACC sign-in")} />;

    if (this.isHidden(status)){
      return (
        <Row state={STATE.UNAVAILABLE} title={_("TACC sign-in")}>
          <p>{_("This account does not use TACC sign-in, so WebODM cannot run Lonestar6 jobs for it.")}</p>
          <p>{_("Please contact DSO support:")} <a href={`mailto:${supportEmail}`}>{supportEmail}</a></p>
        </Row>
      );
    }

    if (status.code === 'token_expired'){
      return (
        <Row state={STATE.ACTION} title={_("TACC sign-in")}>
          <p>{HpcAccess.friendlyMessage(status.code, status.detail)}</p>
        </Row>
      );
    }

    return (
      <Row state={STATE.READY} title={_("TACC sign-in")}>
        <p>{username ? interpolate(_("You are signed in as %(username)s."), {username}) : _("You are signed in with TACC.")}</p>
      </Row>
    );
  }

  renderSystemLine(rest){
    const id = rest.system_id || "";

    let state = STATE.UNKNOWN, text = HpcAccess.friendlyMessage(rest.code, rest.detail);
    if (rest.status === HpcAccess.STATUS.READY){
      state = STATE.READY;
      text = "";
    }else if (rest.status === HpcAccess.STATUS.MISSING){
      state = STATE.ACTION;
      text = _("Not set up yet.");
    }

    return (
      <li key={id || 'system'} className={`hpc-access-system hpc-access-system-${state}`}>
        <i className={`fa fa-fw ${ICONS[state]}`} aria-hidden="true"></i>
        {id ? <code>{id}</code> : _("Lonestar6")} <strong>{stateLabel(state)}</strong>{text ? <span> — {text}</span> : ""}
      </li>
    );
  }

  renderSetup(status){
    const { creating, createError, created } = this.state;

    if (created && status.status === HpcAccess.STATUS.READY){
      return <p className="hpc-access-success"><i className="fa fa-check" aria-hidden="true"></i> {_("HPC access is set up. You can now process imagery on Lonestar6.")}</p>;
    }

    if (status.status !== HpcAccess.STATUS.MISSING) return null;

    if (this.hasNoAllocation()){
      return <p>{_("You need an active Lonestar6 allocation before WebODM can set up HPC access for your account.")} {_("If you don't have one, contact")} {this.supportLink()} {_("about collaborating.")}</p>;
    }

    return (
      <div className="hpc-access-setup-block">
        <p>{_("WebODM will ask TACC (Tapis) to create an SSH key for your account on each system listed. This takes a few seconds and only needs to happen once.")}</p>
        <p>
          <button type="button" className="btn btn-sm btn-primary hpc-access-setup" disabled={creating} onClick={this.handleCreate}>
            {creating ?
              <span><i className="fa fa-circle-notch fa-spin fa-fw" aria-hidden="true"></i> {_("Setting up…")}</span>
            : <span><i className="fa fa-key" aria-hidden="true"></i> {_("Set up HPC access")}</span>}
          </button>
          {createError ?
            <span className="hpc-access-error text-danger" role="alert"> {createError}{" "}
              <button type="button" className="btn btn-link btn-sm hpc-access-retry-setup" onClick={this.handleCreate}>{_("Retry")}</button>
            </span>
          : ""}
        </p>
      </div>
    );
  }

  renderJobAccess(status){
    const title = _("Job access on each system");
    if (!status) return <Row state={STATE.CHECKING} title={title} />;

    if (status.code === 'token_expired'){
      return <Row state={STATE.UNKNOWN} title={title}><p>{_("Fix your TACC sign-in first, then check again.")}</p></Row>;
    }

    const missingIds = Array.isArray(status.missing_systems) ? status.missing_systems : [];
    let systems = [status];
    if (Array.isArray(status.systems) && status.systems.length){
      systems = status.systems;
    }else if (missingIds.length){
      systems = missingIds.map(id => ({system_id: id, status: HpcAccess.STATUS.MISSING, code: status.code}));
    }
    const state = status.status === HpcAccess.STATUS.READY ? STATE.READY :
                  status.status === HpcAccess.STATUS.MISSING ? STATE.ACTION : STATE.UNKNOWN;

    return (
      <Row state={state} title={title}>
        <ul className="hpc-access-systems list-unstyled">
          {systems.map(s => this.renderSystemLine(s))}
        </ul>
        {state === STATE.UNKNOWN && status.code === 'throttled' ?
          <p>{_("Too many checks in a short time. Please try again in a minute.")}</p> : ""}
        {this.renderSetup(status)}
      </Row>
    );
  }

  renderAllocation(status){
    const title = _("Allocation");
    const { allocations, allocationsFailed, allocationsLoading } = this.state;

    if (!status || (allocationsLoading && allocations === null)) return <Row state={STATE.CHECKING} title={title} />;

    if (allocationsFailed){
      return (
        <Row state={STATE.UNKNOWN} title={title}>
          <p>{_("We could not look up your Lonestar6 allocations right now.")}{" "}
            <button type="button" className="btn btn-link btn-sm hpc-access-retry-allocations" onClick={this.loadAllocations}>{_("Retry")}</button>
          </p>
        </Row>
      );
    }

    if (allocations === null) return <Row state={STATE.CHECKING} title={title} />;

    if (allocations.length === 0){
      return (
        <Row state={STATE.ACTION} title={title}>
          <p>{_("You are not on an active Lonestar6 allocation.")} {_("Contact")} {this.supportLink()} {_("about collaborating.")}</p>
        </Row>
      );
    }

    return (
      <Row state={STATE.READY} title={title}>
        <ul className="hpc-access-allocations list-unstyled">
          {allocations.map(a => (
            <li key={a.chargeCode}><code>{a.chargeCode}</code>{a.title ? <span> — {a.title}</span> : ""}</li>
          ))}
        </ul>
      </Row>
    );
  }

  render(){
    const { status, loading, checkedRecently } = this.state;

    if (this.isHidden(status)){
      return <ul className="hpc-access-checklist list-unstyled">{this.renderSignIn(status)}</ul>;
    }

    return (
      <div className="hpc-access-status">
        <ul className="hpc-access-checklist list-unstyled">
          {this.renderSignIn(status)}
          {this.renderJobAccess(status)}
          {this.renderAllocation(status)}
        </ul>

        <p className="hpc-access-actions">
          <button type="button" className="btn btn-default hpc-access-check-again" disabled={loading} onClick={this.handleCheckAgain}>
            {loading ?
              <span><i className="fa fa-circle-notch fa-spin fa-fw" aria-hidden="true"></i> {_("Checking…")}</span>
            : <span><i className="fa fa-sync" aria-hidden="true"></i> {_("Check again")}</span>}
          </button>
          {checkedRecently ?
            <span className="hpc-access-recent" role="status"> {_("Checked a moment ago. This is the current result.")}</span>
          : ""}
        </p>
      </div>
    );
  }
}

$(function(){
    $("[data-hpc-access-status]").each(function(){
        // Read the attributes as text: jQuery's .data() would turn a name such as "1e3" into a number
        const props = {username: $(this).attr('data-username') || '', supportEmail: $(this).attr('data-support-email') || ''};
        window.ReactDOM.render(<HpcAccessStatus {...props}/>, $(this).get(0));
    });
});

export default HpcAccessStatus;
