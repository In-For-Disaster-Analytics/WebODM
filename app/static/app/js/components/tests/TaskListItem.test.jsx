import React from 'react';
import { shallow } from 'enzyme';
import $ from 'jquery';
import TaskListItem from '../TaskListItem';
import TaskFailureAdvice from '../TaskFailureAdvice';
import TaskStatus from '../TaskStatus';
import createHistory from 'history/createBrowserHistory';
const taskMock = require('../../tests/utils/MockLoader').load("task.json");

describe('<TaskListItem />', () => {
  beforeEach(() => {
    global.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
    window.interpolate = global.interpolate;
  });
  afterEach(() => jest.restoreAllMocks());

  const mount = (extra = {}, props = {}) => shallow(
    <TaskListItem history={createHistory()} data={Object.assign({}, taskMock, extra)} hasPermission={() => true} {...props} />
  );

  it('renders without exploding', () => {
  	const wrapper = shallow(<TaskListItem history={createHistory()} data={taskMock} hasPermission={() => true} />);
    expect(wrapper.exists()).toBe(true);
  });

  it('calls the unlinked copy "Copy as new task" (iterate-6)', () => {
    const labels = mount({ status: 40, pending_action: null }).find('.dropdown-menu li').map(li => li.text());
    expect(labels).toContain('Copy as new task');
    expect(labels).not.toContain('Duplicate');
  });

  it('names the icon-only task actions button (A11Y-3)', () => {
    const button = mount({}).find('button.task-actions');
    expect(button.prop('aria-label')).toBe('Task actions');
    expect(button.prop('title')).toBe('Task actions');
  });

  it('shows the failure advice for a failed, expanded task, with the console off (WS1.2)', () => {
    const failed = mount({ status: 30, last_error: 'Process exited with code 1' });
    failed.setState({ expanded: true });
    expect(failed.find(TaskFailureAdvice).exists()).toBe(true);
    expect(failed.find('Console').exists()).toBe(false);
    const ok = mount({ status: 40 });
    ok.setState({ expanded: true });
    expect(ok.find(TaskFailureAdvice).exists()).toBe(false);
  });

  it('lets the failure advice restart the task only when the user may restart it (recover-6)', () => {
    const failed = { status: 30, last_error: 'SYSTEMS_MISSING_CREDENTIALS', processing_node: 1, import_url: '', compacted: false };
    const editor = mount(failed);
    editor.setState({ expanded: true });
    expect(typeof editor.find(TaskFailureAdvice).prop('onRestart')).toBe('function');

    const viewer = mount(failed, { hasPermission: perm => perm !== 'change' });
    viewer.setState({ expanded: true });
    expect(viewer.find(TaskFailureAdvice).prop('onRestart')).toBeUndefined();
  });

  describe('status (WS1.8)', () => {
    it('passes real progress to the status display for a running task (wait-2)', () => {
      const status = mount({ status: 20, processing_node: 1, running_progress: 0.42 }).find(TaskStatus);
      expect(status.prop('progress')).toBe(42);
      expect(status.prop('shortText')).toBe('Processing');
    });

    it('passes no progress for a completed task and no refresh time (wait-2, wait-4)', () => {
      const status = mount({ status: 40, processing_node: 1 }).find(TaskStatus);
      expect(status.prop('progress')).toBeUndefined();
      expect(status.prop('updatedAt')).toBeUndefined();
    });

    it('tracks the last refresh for a task that is still refreshing (wait-4)', () => {
      const w = mount({ status: 20, processing_node: 1, running_progress: 0.1 });
      expect(typeof w.find(TaskStatus).prop('updatedAt')).toBe('number');
      expect(w.find(TaskStatus).prop('refreshFailures')).toBe(0);
      w.setState({ refreshFailures: 2 });
      expect(w.find(TaskStatus).prop('refreshFailures')).toBe(2);
    });

    it('gives phones a short word for a failed task (wait-5)', () => {
      const status = mount({ status: 30, last_error: 'Tapis job failed: a very long error', processing_node: 1 }).find(TaskStatus);
      expect(status.prop('shortText')).toBe('Failed');
      expect(status.prop('type')).toBe('error');
    });

    it('lists Task ID once in the expanded row (recover-8)', () => {
      const w = mount({ status: 40, processing_node: 1 });
      w.setState({ expanded: true });
      const labels = w.find('.info-table td strong').map(n => n.text());
      expect(labels.filter(t => t === 'Task ID:')).toHaveLength(1);
    });

    it('has lifecycle extension points that add nothing yet', () => {
      const w = mount({ status: 20, processing_node: 1 });
      expect(w.find(TaskStatus).prop('extraLines')).toEqual([]);
      expect(w.find(TaskStatus).prop('secondary')).toBeNull();
    });
  });

  it('shows "v2" for versions only, with the parent name as its tooltip', () => {
    const badge = mount({ version: 2, parent_task_name: 'Flight' }).find('.task-version-badge');
    expect(badge.text().trim()).toBe('v2');
    expect(badge.prop('title')).toBe('Version 2 of Flight');
    expect(mount({ version: 1, parent_task_name: '' }).find('.task-version-badge').exists()).toBe(false);
    expect(mount({}).find('.task-version-badge').exists()).toBe(false);
  });

  describe('node identifier hidden from viewers (fork UX-31)', () => {
    const viewed = { status: 40, processing_node: 1, import_url: '', uuid: '', options: [] };

    it('renders a view-only task with an empty uuid, with no processing id row', () => {
      const wrapper = mount(viewed, { hasPermission: () => false });
      wrapper.setState({ expanded: true });
      expect(wrapper.find('.task-uuid').exists()).toBe(false);
      expect(wrapper.find(TaskStatus).exists()).toBe(true);
    });

    it('shows the processing id to a user who can change the task', () => {
      const wrapper = mount(Object.assign({}, viewed, { uuid: 'node-task-1' }));
      wrapper.setState({ expanded: true });
      expect(wrapper.find('.task-uuid').text()).toBe('node-task-1');
    });
  });

  describe('node request states (fork UX-32)', () => {
    const running = { status: 20, processing_node: 1, import_url: '', options: [] };

    it('shows "Cancel requested" in the row while a cancel is only requested', () => {
      const wrapper = mount(Object.assign({ cancel_requested_at: '2026-12-04T10:00:00Z' }, running));
      expect(wrapper.find(TaskStatus).prop('text')).toMatch(/Cancel requested/);
    });

    it('shows "Needs Tapis login" in the row, whatever the status', () => {
      const wrapper = mount({ status: 30, processing_node: 1, import_url: '', needs_tapis_login: true });
      expect(wrapper.find(TaskStatus).prop('text')).toMatch(/Needs Tapis login/);
    });

    it('is quiet for an ordinary running task', () => {
      expect(mount(running).find(TaskStatus).prop('text')).not.toMatch(/Cancel requested|Needs Tapis login/);
      expect(mount(running).find('.node-request-notice').exists()).toBe(false);
    });

    it('explains the state in the expanded task', () => {
      const wrapper = mount(Object.assign({ cancel_requested_at: '2026-12-04T10:00:00Z' }, running));
      wrapper.setState({ expanded: true });
      expect(wrapper.find('.node-request-notice').text()).toMatch(/has not confirmed that the job stopped/);
    });
  });

  describe('cancel (recover-10)', () => {
    const running = { status: 20, processing_node: 1, import_url: '', uuid: 'u1',
                      options: [{ name: 'tapis-queue', value: 'normal' }] };
    const menuKeys = wrapper => wrapper.find('.dropdown-menu-right li').map(li => li.key());
    const menuCancel = wrapper => wrapper.find('.dropdown-menu-right li').filterWhere(li => li.key() === 'Cancel').find('a');

    it('sits at the bottom of the menu, after the divider', () => {
      const keys = menuKeys(mount(running));
      expect(keys.indexOf('Cancel')).toBeGreaterThan(keys.indexOf('sep'));
      expect(keys.indexOf('Cancel')).toBeLessThan(keys.indexOf('Delete'));
      expect(keys[0]).not.toBe('Cancel');
    });

    it('keeps its divider when the user may cancel but not delete', () => {
      const keys = menuKeys(mount(running, { hasPermission: p => p !== 'delete' }));
      expect(keys).toContain('sep');
      expect(keys).toContain('Cancel');
      expect(keys).not.toContain('Delete');
    });

    it('asks first, naming what is lost on Lonestar6', () => {
      global.$ = $;
      const post = jest.spyOn($, 'post').mockImplementation(() => $.Deferred().promise());
      const confirm = jest.spyOn(window, 'confirm').mockReturnValue(false);
      const wrapper = mount(running);
      menuCancel(wrapper).simulate('click');
      expect(confirm.mock.calls[0][0]).toMatch(/asks Lonestar6 to stop the job.*place in the queue is lost once it stops/);
      expect(post).not.toHaveBeenCalled();

      confirm.mockReturnValue(true);
      menuCancel(wrapper).simulate('click');
      expect(post).toHaveBeenCalledTimes(1);
      expect(post.mock.calls[0][0]).toMatch(/\/cancel\/$/);
    });

    it('the Cancel button in the expanded task is not a primary button', () => {
      const wrapper = mount(running);
      wrapper.setState({ expanded: true });
      const cancel = wrapper.find('.action-buttons button').filterWhere(b => b.text().indexOf('Cancel') !== -1);
      expect(cancel.length).toBe(1);
      expect(cancel.hasClass('btn-default')).toBe(true);
      expect(cancel.hasClass('btn-primary')).toBe(false);
    });
  });

  describe('restart', () => {
    const finished = { status: 40, processing_node: 1, import_url: '', compacted: false, uuid: 'u1', options: [{ name: 'dtm', value: true }, { name: 'rerun-from', value: 'odm_report' }], can_rerun_from: ['odm_dem'] };
    let calls;

    beforeEach(() => {
      calls = [];
      jest.spyOn($, 'ajax').mockImplementation(opts => {
        calls.push(opts);
        const d = $.Deferred();
        d.resolve(opts.url.indexOf('restart') !== -1 ? { success: true } : Object.assign({}, taskMock, finished, { options: JSON.parse(opts.data).options, pending_action: null }));
        return d.promise();
      });
      jest.spyOn($, 'getJSON').mockImplementation(() => $.Deferred().promise());
    });

    it('goes through the helper: one PATCH with rerun-from replaced, then restart, without mutating the task', () => {
      const wrapper = mount(finished);
      const before = JSON.stringify(wrapper.state('task').options);
      wrapper.instance().genRestartAction('odm_dem')();
      return new Promise(resolve => setImmediate(resolve)).then(() => {
        expect(calls.map(c => c.type + ' ' + c.url.replace(/^.*tasks\/[^/]+\//, ''))).toEqual(['PATCH ', 'POST restart/']);
        expect(JSON.parse(calls[0].data)).toEqual({ options: [{ name: 'dtm', value: true }, { name: 'rerun-from', value: 'odm_dem' }] });
        expect(wrapper.state('task').options).toEqual([{ name: 'dtm', value: true }, { name: 'rerun-from', value: 'odm_dem' }]);
        expect(JSON.stringify(finished.options)).toContain('odm_report');
        expect(before).toContain('odm_report');
      });
    });

    it('offers a new run from the beginning in the Restart menu, which the button only opens', () => {
      jest.spyOn(window, 'confirm').mockReturnValue(true);
      const labels = w => w.instance().getRestartSubmenuItems().map(i => i.label);
      expect(labels(mount(finished))).toEqual(['From the beginning (new run)', 'From DEM']);
      const failedWrapper = mount(Object.assign({}, finished, { status: 30, can_rerun_from: ['dataset', 'odm_dem'] }));
      expect(labels(failedWrapper).slice(0, 2)).toEqual(['Resume Processing', 'From the beginning (new run)']);
      failedWrapper.instance().getRestartSubmenuItems()[1].onClick();
      return new Promise(resolve => setImmediate(resolve)).then(() => {
        expect(window.confirm).toHaveBeenCalled();
        expect(JSON.parse(calls[0].data)).toEqual({ options: [{ name: 'dtm', value: true }], uuid: '' });
        expect(calls[1].url).toMatch(/restart\/$/);
      });
    });

    it('a full restart clears the uuid', () => {
      const wrapper = mount(finished);
      wrapper.instance().genRestartAction(null)();
      return new Promise(resolve => setImmediate(resolve)).then(() => {
        expect(JSON.parse(calls[0].data)).toEqual({ options: [{ name: 'dtm', value: true }], uuid: '' });
      });
    });

    it('a failed restart shows the error and re-enables the buttons', () => {
      $.ajax.mockImplementation(opts => {
        const d = $.Deferred();
        if (opts.url.indexOf('restart') !== -1) d.reject({ status: 500 }); else d.resolve(Object.assign({}, taskMock, finished));
        return d.promise();
      });
      const wrapper = mount(finished);
      wrapper.instance().genRestartAction('odm_dem')();
      return new Promise(resolve => setImmediate(resolve)).then(() => {
        expect(wrapper.state('actionError')).toBe('Cannot restart task.');
        expect(wrapper.state('actionButtonsDisabled')).toBe(false);
      });
    });

    it('keeps the Restart button gate (and no restart for compacted tasks)', () => {
      const open = wrapper => { wrapper.setState({ expanded: true }); return wrapper.find('.action-buttons').html(); };
      expect(open(mount(finished))).toMatch(/Restart/);
      expect(open(mount(Object.assign({}, finished, { compacted: true })))).not.toMatch(/Restart/);
      expect(open(mount(finished, { hasPermission: p => p !== 'change' }))).not.toMatch(/Restart/);
    });

    it('a version waiting to be resumed shows a status and disables the actions', () => {
      const wrapper = mount(Object.assign({}, finished, { pending_action: 7, status: null }));
      wrapper.setState({ expanded: true });
      expect(wrapper.html()).toMatch(/Resuming\.\.\./);
    });
  });

  describe('failed splat run (view-5)', () => {
    const failed = { id: 'run-1', state: 'failed', error: 'Out of memory' };
    const probe = json => {
      global.$ = $;
      jest.spyOn($, 'getJSON').mockImplementation(() => {
        const d = $.Deferred();
        d.resolve(json);
        return d.promise();
      });
    };
    const withFailure = () => {
      const wrapper = mount({});
      wrapper.instance().probeSplatRun();
      wrapper.update();
      return wrapper;
    };
    beforeEach(() => window.localStorage.clear());

    it('keeps an error chip until dismissed, and stays dismissed after a reload', () => {
      probe({ run: null, failed_run: failed });
      let wrapper = withFailure();
      const chip = wrapper.find('.splat-failed-badge');
      expect(chip.exists()).toBe(true);
      expect(chip.prop('title')).toContain('Out of memory');

      chip.find('button.splat-failed-dismiss').simulate('click');
      expect(wrapper.find('.splat-failed-badge').exists()).toBe(false);

      wrapper = withFailure(); // a fresh component, as after a reload
      expect(wrapper.find('.splat-failed-badge').exists()).toBe(false);
    });

    it('shows no chip when the newest run did not fail', () => {
      probe({ run: null, failed_run: null });
      expect(withFailure().find('.splat-failed-badge').exists()).toBe(false);
    });
  });

  // Fork (UX-36): Lonestar6 run state
  describe('Lonestar6 run state (fork UX-36)', () => {
    const running = { status: 20, processing_node: 1, import_url: '', options: [] };

    it('leaves the row unchanged when the task has no tapis_state', () => {
      const status = mount(Object.assign({ tapis_job_id: 'job-1' }, running)).find(TaskStatus);
      expect(status.prop('extraLines')).toEqual([]);
      expect(status.prop('secondary')).toBe(null);
    });

    it('fills the status lines and details when tapis_state is present', () => {
      const status = mount(Object.assign({ tapis_state: 'queued', tapis_status: 'QUEUED', tapis_job_id: 'job-1' }, running)).find(TaskStatus);
      expect(status.prop('extraLines')).toHaveLength(1);
      expect(status.prop('secondary')).not.toBe(null);
    });

    it('shows one message for a cancel requested while the job is queued', () => {
      const status = mount(Object.assign({ tapis_state: 'queued', tapis_status: 'QUEUED', cancel_requested_at: '2026-12-04T10:00:00Z' }, running)).find(TaskStatus);
      expect(status.prop('text')).toMatch(/Cancel requested/);
      expect(status.prop('extraLines')).toEqual([]);
    });
  });

  describe('staff clear (fork UX-34, D11)', () => {
    const held = { status: 20, processing_node: 1, import_url: '', uuid: 'u1', options: [],
                   cancel_requested_at: '2026-12-04T10:00:00Z', tapis_job_id: 'job-9' };
    const menuItem = wrapper => wrapper.find('.dropdown-menu-right li').filterWhere(li => li.key() === 'Mark canceled (staff)');

    it('is offered only when the API names a reason (staff only)', () => {
      expect(menuItem(mount(held)).length).toBe(0);
      expect(menuItem(mount(Object.assign({ staff_clear: null }, held))).length).toBe(0);
      expect(menuItem(mount(Object.assign({ staff_clear: 'cancel_not_confirmed' }, held))).length).toBe(1);
    });

    it('is offered to staff who may not change the task, with its divider', () => {
      const wrapper = mount(Object.assign({ staff_clear: 'node_unreachable' }, held), { hasPermission: () => false });
      const keys = wrapper.find('.dropdown-menu-right li').map(li => li.key());
      expect(keys).toContain('sep');
      expect(keys).toContain('Mark canceled (staff)');
    });

    it('asks first, then posts the confirmation', () => {
      global.$ = $;
      const post = jest.spyOn($, 'post').mockImplementation(() => $.Deferred().promise());
      const confirm = jest.spyOn(window, 'confirm').mockReturnValue(false);
      const wrapper = mount(Object.assign({ staff_clear: 'cancel_not_confirmed' }, held));
      menuItem(wrapper).find('a').simulate('click');
      expect(confirm.mock.calls[0][0]).toMatch(/Check job job-9 in Tapis/);
      expect(post).not.toHaveBeenCalled();

      confirm.mockReturnValue(true);
      menuItem(wrapper).find('a').simulate('click');
      expect(post).toHaveBeenCalledTimes(1);
      expect(post.mock.calls[0][0]).toMatch(/\/staff_clear\/$/);
      expect(post.mock.calls[0][1]).toEqual({ uuid: 'u1', confirm: 'true' });
    });
  });

  describe('cancel state and resume gate (fork UX-34, UX-36)', () => {
    const running = { status: 20, processing_node: 1, import_url: '', options: [], cancel_requested_at: '2026-12-04T10:00:00Z' };
    const stateTask = { tapis_state: 'queued', tapis_status: 'QUEUED' };

    it('shows the declined and failed cancel in the row', () => {
      expect(mount(Object.assign({ cancel_state: 'declined' }, running)).find(TaskStatus).prop('text')).toMatch(/Sign in to finish cancel/);
      expect(mount(Object.assign({ cancel_state: 'failed', cancel_reason: 'no' }, running)).find(TaskStatus).prop('text'))
        .toMatch(/Cancel did not go through: no\. Retrying\./);
    });

    it('passes cancelBoundExceeded to the run state when the cancel is not confirmed', () => {
      const lines = mount(Object.assign({ cancel_state: 'not_confirmed' }, running, stateTask)).find(TaskStatus).prop('extraLines');
      expect(lines.length).toBe(1);
      expect(lines[0].props.cancelBoundExceeded).toBe(true);
      const other = mount(Object.assign({ cancel_state: 'requested' }, running, stateTask)).find(TaskStatus).prop('extraLines');
      expect(other.length).toBe(0);
    });

    const failed = { status: 30, processing_node: 1, import_url: '', compacted: false, uuid: 'u1', can_rerun_from: ['dataset', 'odm_dem'], options: [] };
    const resumeItem = w => w.instance().getRestartSubmenuItems().find(i => i.label === 'Resume Processing');

    it('offers Resume Processing as before until the server says it will refuse', () => {
      const w = mount(failed);
      expect(resumeItem(w).disabled).toBe(false);
      w.setState({ resumeCheck: { resumable: false, reason: 'expired' } }); // no `gated`: flag off
      expect(resumeItem(w).disabled).toBe(false);
    });

    it('disables Resume Processing with the reason when the check is gated', () => {
      const w = mount(failed);
      w.setState({ resumeCheck: { resumable: false, reason: 'expired', gated: true } });
      const item = resumeItem(w);
      expect(item.disabled).toBe(true);
      expect(item.note).toBe('Not available: its checkpoint has expired.');
    });

    it('counts "last updated" from the restart when an ended task becomes active again (wait-4)', () => {
      const w = mount(failed);
      w.setState({ lastUpdated: 1000, refreshFailures: 3 });
      w.setState({ task: Object.assign({}, w.state('task'), { status: 20 }) });
      expect(Date.now() - w.state('lastUpdated')).toBeLessThan(5000);
      expect(w.state('refreshFailures')).toBe(0);
      w.instance().componentWillUnmount();
    });

    it('asks to sign in again when the node refused the token, and keeps Resume offered (§F)', () => {
      const w = mount(failed);
      w.setState({ resumeCheck: { resumable: false, reason: 'signin_required', gated: false, signin_self: true } });
      const item = resumeItem(w);
      expect(item.disabled).toBe(false);
      expect(item.note).toBe('Sign in again to resume: your Tapis session has expired.');
      expect(item.note).not.toMatch(/cannot be resumed|Not available/);
      // Someone else's session: signing in yourself would not help
      w.setState({ resumeCheck: { resumable: false, reason: 'signin_required', gated: false, signin_self: false } });
      expect(resumeItem(w).note).toBe('To resume, the user who started this task needs to sign in again: their Tapis session has expired.');
    });

    it('reads the check when the menu opens, only for a failed or canceled task with a node task', () => {
      const getJSON = jest.spyOn($, 'getJSON').mockReturnValue({ done(f){ f({ resumable: false, reason: 'expired', gated: true }); return this; }, fail(){ return this; } });
      const w = mount(failed);
      w.instance().loadResumeCheck();
      expect(getJSON).toHaveBeenCalledTimes(1);
      expect(w.state('resumeCheck').gated).toBe(true);
      getJSON.mockClear();
      mount({ status: 40, uuid: 'u1' }).instance().loadResumeCheck();
      mount({ status: 30, uuid: '' }).instance().loadResumeCheck();
      expect(getJSON).not.toHaveBeenCalled();
    });
  });
});
