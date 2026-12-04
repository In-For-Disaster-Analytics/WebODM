import React from 'react';
import { shallow } from 'enzyme';
import $ from 'jquery';
import TaskListItem from '../TaskListItem';
import TaskFailureAdvice from '../TaskFailureAdvice';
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

  it('shows "v2 of <root>" for versions only', () => {
    const badge = mount({ version: 2, parent_task_name: 'Flight' }).find('.task-version-badge');
    expect(badge.text().trim()).toBe('v2 of Flight');
    expect(mount({ version: 1, parent_task_name: '' }).find('.task-version-badge').exists()).toBe(false);
    expect(mount({}).find('.task-version-badge').exists()).toBe(false);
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
      expect(confirm.mock.calls[0][0]).toMatch(/Lonestar6 job.*place in the queue/);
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
});
