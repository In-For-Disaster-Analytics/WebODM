import React from 'react';
import { shallow } from 'enzyme';
import $ from 'jquery';
import StagedTaskSettings from '../StagedTaskSettings';
import NewTaskPanel from '../NewTaskPanel';

describe('<StagedTaskSettings /> (UX-38, setup-10)', () => {
  beforeEach(() => { window.gettext = s => s; });
  afterEach(() => jest.restoreAllMocks());

  const task = { id: 'abc', name: 'Imported flight' };
  const taskInfo = { name: 'Flight 2', options: [{ name: 'dsm', value: true }, { name: 'tapis-allocation', value: 'BCS26030' }],
                     selectedNode: { id: 7, key: 7 }, tags: ['a'], resizeMode: 0, alignTo: 'auto' };
  const mount = (props = {}) => shallow(<StagedTaskSettings task={task} imagesCount={120} projectId={3} onSaved={() => {}} onCancel={() => {}} {...props} />);

  it('asks the new-task questions for the staged task, with its name and image count', () => {
    const w = mount();
    const panel = w.find(NewTaskPanel);
    expect(panel.prop('filesCount')).toBe(120);
    expect(panel.prop('showResize')).toBe(false);
    return panel.prop('suggestedTaskName')().then(name => expect(name).toBe('Imported flight'));
  });

  it('saves the node, options and name on the staged task, then starts it', () => {
    const patch = $.Deferred();
    jest.spyOn($, 'ajax').mockReturnValue(patch);
    const started = $.Deferred();
    const onSaved = jest.fn(() => started.promise());
    const w = mount({ onSaved });
    const result = w.find(NewTaskPanel).prop('onSave')(taskInfo);

    const call = $.ajax.mock.calls[0][0];
    expect(call.url).toBe('/api/projects/3/tasks/abc/');
    expect(call.type).toBe('PATCH');
    expect(JSON.parse(call.data)).toEqual({ name: 'Flight 2', options: taskInfo.options, tags: ['a'], processing_node: 7, auto_processing_node: false });

    const done = jest.fn();
    result.done(done);
    patch.resolve({});
    expect(onSaved).toHaveBeenCalled();
    expect(done).not.toHaveBeenCalled();
    started.resolve({});
    expect(done).toHaveBeenCalled();
  });

  it('reports a failed save, and a failed start, so the panel can try again', () => {
    const patch = $.Deferred();
    jest.spyOn($, 'ajax').mockReturnValue(patch);
    const w = mount();
    const failed = jest.fn();
    w.find(NewTaskPanel).prop('onSave')(taskInfo).fail(failed);
    patch.reject();
    expect(failed).toHaveBeenCalled();
    expect(w.state('error')).toMatch(/Could not save the settings/);

    const patch2 = $.Deferred();
    $.ajax.mockReturnValue(patch2);
    const started = $.Deferred();
    const w2 = mount({ onSaved: () => started.promise() });
    const failed2 = jest.fn();
    w2.find(NewTaskPanel).prop('onSave')(taskInfo).fail(failed2);
    patch2.resolve({});
    started.reject();
    expect(failed2).toHaveBeenCalled();
  });
});
