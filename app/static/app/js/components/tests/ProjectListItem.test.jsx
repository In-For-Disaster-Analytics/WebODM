import React from 'react';
import { shallow } from 'enzyme';
import $ from 'jquery';
import ProjectListItem from '../ProjectListItem';
import createHistory from 'history/createBrowserHistory';
const projectMock = require('../../tests/utils/MockLoader').load("project.json");

const withCounts = (task_counts, tasks = [1, 2, 3, 4]) =>
  Object.assign({}, projectMock, {tasks, task_counts});

const mountItem = data => shallow(<ProjectListItem history={createHistory()} data={data} />);

describe('<ProjectListItem />', () => {
  // The jest setup mocks Django's interpolate as a no-op: use a real named-placeholder one
  const originalInterpolate = window.interpolate;
  beforeAll(() => {
    window.interpolate = (text, params) => text.replace(/%\((\w+)\)s/g, (m, k) => params[k]);
  });
  afterAll(() => {
    window.interpolate = originalInterpolate;
  });

  it('renders without exploding', () => {
    const wrapper = shallow(<ProjectListItem 
    	history={createHistory()} 
    	data={projectMock} />);
    expect(wrapper.exists()).toBe(true);
  });

  // Fork (UX-26, nav-5)
  describe('shared project', () => {
    const shared = permissions => mountItem(Object.assign({}, projectMock, {owned: false, permissions}));
    const linkLabels = wrapper => wrapper.find('a[href="javascript:void(0);"]').map(a => a.text().trim());

    it('offers "Hide", not "Delete", because it only hides the project', () => {
      const labels = linkLabels(shared(['view']));
      expect(labels).toContain("Hide");
      expect(labels).not.toContain("Delete");
    });

    it('does not offer Hide to the owner', () => {
      const wrapper = mountItem(Object.assign({}, projectMock, {owned: true, permissions: ['view', 'change', 'delete']}));
      expect(linkLabels(wrapper)).not.toContain("Hide");
    });
  });

  // Fork (UX-19, wait-5)
  describe('phone layout and task count', () => {
    const taskLink = wrapper => wrapper.find('.project-links a').first().text();

    it('says "1 Task" for one task and "2 Tasks" for more', () => {
      expect(taskLink(mountItem(Object.assign({}, projectMock, {tasks: [1]})))).toMatch(/^1 Task\s/);
      expect(taskLink(mountItem(Object.assign({}, projectMock, {tasks: [1, 2]})))).toMatch(/^2 Tasks\s/);
    });

    it('gives the upload and import buttons a word on phones', () => {
      // With "add" the upload area needs a real DOM (Dropzone), so skip componentDidMount
      const wrapper = shallow(<ProjectListItem history={createHistory()} data={Object.assign({}, projectMock, {permissions: ['add']})} />,
                              {disableLifecycleMethods: true});
      expect(wrapper.find('.project-buttons .visible-xs-inline').map(n => n.text())).toContain('Images');
      const importLabel = wrapper.find('.btn-import span').filterWhere(n => n.text() === 'Import');
      expect(importLabel.length).toBe(1);
      expect(importLabel.hasClass('hidden-xs')).toBe(false);
    });
  });

  it('shows the non-zero task counts in the header, collapsed', () => {
    const wrapper = mountItem(withCounts({total: 4, queued: 1, running: 2, failed: 1}));
    expect(wrapper.state('showTaskList')).toBe(false);
    expect(wrapper.find('.task-counts').text()).toBe("2 running · 1 queued · 1 failed");
  });

  it('marks each count with its state class and separates them subtly', () => {
    const wrapper = mountItem(withCounts({total: 4, queued: 1, running: 2, failed: 1}));
    expect(wrapper.find('.task-count-running').text()).toBe("2 running");
    expect(wrapper.find('.task-count-queued').text()).toBe("1 queued");
    expect(wrapper.find('.task-count-failed').text()).toBe("1 failed");
    expect(wrapper.find('.task-count-separator').length).toBe(2);
  });

  it('omits zero buckets', () => {
    const wrapper = mountItem(withCounts({total: 4, queued: 0, running: 3, failed: 0}));
    expect(wrapper.find('.task-counts').text()).toBe("3 running");
    expect(wrapper.find('.task-count-queued').exists()).toBe(false);
    expect(wrapper.find('.task-count-failed').exists()).toBe(false);
  });

  it('explains the failed window in a tooltip', () => {
    const wrapper = mountItem(withCounts({total: 1, queued: 0, running: 0, failed: 1}, [1]));
    expect(wrapper.find('.task-count-failed').prop('title')).toMatch(/last 7 days/);
  });

  it('hides the summary when the project has no tasks', () => {
    const wrapper = mountItem(withCounts({total: 0, queued: 0, running: 0, failed: 0}, []));
    expect(wrapper.find('.task-counts').exists()).toBe(false);
  });

  it('hides the summary when there is nothing active (only completed tasks)', () => {
    const wrapper = mountItem(withCounts({total: 3, queued: 0, running: 0, failed: 0}, [1, 2, 3]));
    expect(wrapper.find('.task-counts').exists()).toBe(false);
  });

  it('hides the summary when the data has no task_counts (detail payload)', () => {
    const data = Object.assign({}, projectMock, {tasks: [1]});
    delete data.task_counts;
    const wrapper = mountItem(data);
    expect(wrapper.find('.task-counts').exists()).toBe(false);
  });

  describe('stale task_counts refresh', () => {
    let getJSON, listResponse, detail;

    // jqXHR stand-in that resolves synchronously through done/fail/always
    const fakeXhr = json => {
      const req = {
        done: cb => { cb(json); return req; },
        fail: () => req,
        always: cb => { cb(); return req; },
        abort: jest.fn()
      };
      return req;
    };

    beforeEach(() => {
      jest.useFakeTimers();
      listResponse = [];
      detail = Object.assign({}, projectMock);
      delete detail.task_counts;
      getJSON = jest.spyOn($, 'getJSON').mockImplementation(url =>
        url.indexOf("/api/projects/?id=") === 0 ? fakeXhr(listResponse) : fakeXhr(detail));
    });

    afterEach(() => {
      getJSON.mockRestore();
      jest.useRealTimers();
    });

    const listCalls = () => getJSON.mock.calls.filter(c => c[0].indexOf("/api/projects/?id=") === 0);

    it('updates counts from the list endpoint (by id) after refresh()', () => {
      const wrapper = mountItem(withCounts({total: 1, queued: 1, running: 0, failed: 0}, [1]));
      listResponse = [{id: projectMock.id, task_counts: {total: 2, queued: 0, running: 2, failed: 0}}];
      wrapper.instance().refresh();
      jest.runAllTimers();

      expect(listCalls()[0][0]).toBe("/api/projects/?id=" + projectMock.id);
      expect(wrapper.state('data').task_counts).toEqual({total: 2, queued: 0, running: 2, failed: 0});
      expect(wrapper.find('.task-counts').text()).toBe("2 running");
    });

    it('shows the summary once a project with no tasks gets its first task', () => {
      const wrapper = mountItem(withCounts({total: 0, queued: 0, running: 0, failed: 0}, []));
      expect(wrapper.find('.task-counts').exists()).toBe(false);

      listResponse = [{id: projectMock.id, task_counts: {total: 1, queued: 1, running: 0, failed: 0}}];
      wrapper.instance().newTaskAdded();
      jest.runAllTimers();

      expect(wrapper.find('.task-counts').text()).toBe("1 queued");
    });

    it('debounces bursts into one list request', () => {
      const wrapper = mountItem(withCounts({total: 1, queued: 1, running: 0, failed: 0}, [1]));
      wrapper.instance().refreshTaskCounts();
      wrapper.instance().refreshTaskCounts();
      wrapper.instance().refreshTaskCounts();
      jest.runAllTimers();
      expect(listCalls().length).toBe(1);
    });

    it('ignores failures and an empty response, keeping the old counts', () => {
      const counts = {total: 1, queued: 1, running: 0, failed: 0};
      const wrapper = mountItem(withCounts(counts, [1]));
      listResponse = [];
      wrapper.instance().refreshTaskCounts();
      jest.runAllTimers();
      expect(wrapper.state('data').task_counts).toEqual(counts);

      getJSON.mockImplementation(() => { const r = {done: () => r, fail: cb => { cb(); return r; }, abort: () => {}}; return r; });
      wrapper.instance().refreshTaskCounts();
      jest.runAllTimers();
      expect(wrapper.state('data').task_counts).toEqual(counts);
    });

    it('cancels the pending request on unmount', () => {
      const wrapper = mountItem(withCounts({total: 1, queued: 1, running: 0, failed: 0}, [1]));
      wrapper.instance().refreshTaskCounts();
      wrapper.unmount();
      jest.runAllTimers();
      expect(listCalls().length).toBe(0);
    });
  });

  it('keeps task_counts when the row refreshes itself from the detail endpoint', () => {
    const detail = Object.assign({}, projectMock, {name: "Renamed"});
    delete detail.task_counts;
    const req = {done: cb => { cb(detail); return req; }, fail: () => req, always: cb => { cb(); return req; }};
    const getJSON = jest.spyOn($, 'getJSON').mockReturnValue(req);

    const counts = {total: 4, queued: 1, running: 2, failed: 1};
    const wrapper = mountItem(withCounts(counts));
    wrapper.instance().refresh();

    expect(wrapper.state('data').name).toBe("Renamed");
    expect(wrapper.state('data').task_counts).toEqual(counts);
    getJSON.mockRestore();
  });

  // Fork (UX-38, setup-8)
  describe('creating a task', () => {
    const taskInfo = { name: 'Flight 1', options: [], selectedNode: { id: 1, key: 1 }, alignTo: 'auto' };
    const itemWithDropzone = () => {
      const wrapper = shallow(<ProjectListItem history={createHistory()} data={Object.assign({}, projectMock, {permissions: ['add']})} />,
                              {disableLifecycleMethods: true});
      const item = wrapper.instance();
      item.dz = { options: {}, processQueue: jest.fn(), removeAllFiles: jest.fn() };
      wrapper.setState({upload: Object.assign({}, wrapper.state('upload'), {editing: true, files: [{name: 'a.jpg'}], totalCount: 1})});
      return { wrapper, item };
    };

    it('keeps the files and the panel open when the server refuses, and says so', () => {
      const request = $.Deferred();
      jest.spyOn($, 'ajax').mockReturnValue(request);
      const { wrapper, item } = itemWithDropzone();
      const created = item.handleTaskSaved(taskInfo);
      expect(wrapper.state('upload').uploading).toBe(true);
      const failed = jest.fn();
      created.fail(failed);

      request.reject();
      expect(failed).toHaveBeenCalled();
      const upload = wrapper.state('upload');
      expect(upload.uploading).toBe(false);
      expect(upload.editing).toBe(true);
      expect(upload.files).toEqual([{name: 'a.jpg'}]);
      expect(upload.totalCount).toBe(1);
      expect(upload.error).toMatch(/files and choices are kept/);
      expect(item.dz.removeAllFiles).not.toHaveBeenCalled();
      expect(item.dz.processQueue).not.toHaveBeenCalled();
    });

    it('keeps them when the answer is not a task, and clears the old error on a new try', () => {
      const request = $.Deferred();
      jest.spyOn($, 'ajax').mockReturnValue(request);
      const { wrapper, item } = itemWithDropzone();
      item.handleTaskSaved(taskInfo);
      request.resolve({detail: 'nope'});
      expect(wrapper.state('upload').editing).toBe(true);
      expect(wrapper.state('upload').error).toMatch(/Invalid response from server/);

      const again = $.Deferred();
      $.ajax.mockReturnValue(again);
      item.handleTaskSaved(taskInfo);
      expect(wrapper.state('upload').error).toBe("");
      expect(wrapper.state('upload').uploading).toBe(true);
    });

    it('closes the panel and starts the upload once the task exists', () => {
      const request = $.Deferred();
      jest.spyOn($, 'ajax').mockReturnValue(request);
      const { wrapper, item } = itemWithDropzone();
      const created = item.handleTaskSaved(taskInfo);
      const done = jest.fn();
      created.done(done);
      request.resolve({id: 'abc'});
      expect(done).toHaveBeenCalled();
      expect(wrapper.state('upload').editing).toBe(false);
      expect(wrapper.state('upload').uploading).toBe(true);
      expect(item.dz.options.url).toMatch(/tasks\/abc\/upload\//);
      expect(item.dz.processQueue).toHaveBeenCalled();
    });
  });
});
