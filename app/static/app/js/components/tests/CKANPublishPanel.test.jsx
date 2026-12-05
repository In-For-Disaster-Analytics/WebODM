import React from 'react';
import { mount } from 'enzyme';
import $ from 'jquery';

// The plugin imports these through the webpack alias `webodm`.
jest.mock('webodm/components/FormDialog', () => {
  const React = require('react');
  return function FormDialog(props){
    return <div className="modal form-dialog" data-title={props.title}>{props.children}</div>;
  };
}, { virtual: true });
jest.mock('webodm/classes/gettext', () => require('../../classes/gettext'), { virtual: true });
jest.mock('webodm/classes/CkanPublish', () => require('../../classes/CkanPublish'), { virtual: true });

import CKANPublishPanel from '../../../../../../coreplugins/ckan/public/CKANPublishPanel';
import { READY_TO_CONFIRM } from '../../classes/CkanPublish';

const task = { id: 't1', project: 1, public: true, ckan_url: '' };

// Requests that answer when the test says so.
let requests;
const answer = (req, ok, data) => { ok ? req.resolve(data) : req.reject(data); };

describe('<CKANPublishPanel />', () => {
  let wrapper;
  beforeEach(() => {
    jest.useFakeTimers();
    requests = [];
    jest.spyOn($, 'ajax').mockImplementation(opts => {
      const d = $.Deferred();
      d.opts = opts;
      requests.push(d);
      return d;
    });
  });
  afterEach(() => {
    if (wrapper) wrapper.unmount();
    wrapper = null;
    $.ajax.mockRestore();
    jest.useRealTimers();
  });

  const lastTo = (suffix) => requests.filter(r => r.opts.url.endsWith(suffix)).pop();
  const confirmButton = () => document.body.querySelector('.ckan-publish-dialog .btn-primary');
  const open = () => { wrapper.find('button.btn-primary').first().simulate('click'); };

  it('asks the server for the publish state when it loads', () => {
    wrapper = mount(<CKANPublishPanel task={task} />);
    expect(requests[0].opts.url).toBe('/api/plugins/ckan/task/t1/publish-status');
    expect(requests[0].opts.type).toBe('GET');
  });

  it('shows a publish that is still running after a reload', () => {
    wrapper = mount(<CKANPublishPanel task={task} />);
    answer(requests[0], true, { status: 'publishing', message: 'Registering the dataset…' });
    wrapper.update();
    expect(wrapper.text()).toContain('Publishing to CKAN…');
    expect(wrapper.find('button.btn-primary').exists()).toBe(false);
    // it keeps asking until the publish ends
    jest.advanceTimersByTime(3100);
    expect(requests.filter(r => r.opts.url.endsWith('publish-status')).length).toBe(2);
  });

  it('shows the normal button when nothing is running', () => {
    wrapper = mount(<CKANPublishPanel task={task} />);
    answer(requests[0], true, { status: 'idle' });
    wrapper.update();
    expect(wrapper.text()).toContain('Publish to CKAN');
  });

  it('keeps Confirm disabled while the agent still asks a question', () => {
    wrapper = mount(<CKANPublishPanel task={task} />);
    answer(requests[0], true, { status: 'idle' });
    wrapper.update();
    open();
    answer(lastTo('/chat/start'), true, { thread_id: 'th', message: 'Which organisation should own this?', status: 'requires_action' });
    wrapper.update();
    expect(confirmButton().disabled).toBe(true);
  });

  it('enables Confirm once the record is ready, and sends it', () => {
    wrapper = mount(<CKANPublishPanel task={task} />);
    answer(requests[0], true, { status: 'idle' });
    wrapper.update();
    open();
    answer(lastTo('/chat/start'), true, { thread_id: 'th', message: READY_TO_CONFIRM, status: 'requires_action' });
    wrapper.update();
    expect(confirmButton().disabled).toBe(false);
    wrapper.find('.ckan-publish-dialog button.btn-primary').simulate('click');
    const confirm = lastTo('/chat/confirm');
    expect(JSON.parse(confirm.opts.data)).toEqual({ thread_id: 'th', make_public: false });
  });

  it('needs the consent box for a private task', () => {
    wrapper = mount(<CKANPublishPanel task={{ ...task, public: false }} />);
    answer(requests[0], true, { status: 'idle' });
    wrapper.update();
    open();
    answer(lastTo('/chat/start'), true, { thread_id: 'th', message: READY_TO_CONFIRM });
    wrapper.update();
    expect(confirmButton().disabled).toBe(true);
    wrapper.find('input[type="checkbox"]').simulate('change', { target: { checked: true } });
    expect(confirmButton().disabled).toBe(false);
  });

  it('does not send Confirm when it is not ready, even if called', () => {
    wrapper = mount(<CKANPublishPanel task={task} />);
    answer(requests[0], true, { status: 'idle' });
    wrapper.update();
    open();
    answer(lastTo('/chat/start'), true, { thread_id: 'th', message: 'Which organisation?' });
    wrapper.instance().handleConfirm();
    expect(lastTo('/chat/confirm')).toBeUndefined();
  });

  it('shows a plain message when the agent request fails', () => {
    wrapper = mount(<CKANPublishPanel task={task} />);
    answer(requests[0], true, { status: 'idle' });
    wrapper.update();
    open();
    answer(lastTo('/chat/start'), false, { status: 0, statusText: 'error' });
    wrapper.update();
    const alert = document.body.querySelector('.ckan-publish-dialog [role="alert"]');
    expect(alert.textContent).toMatch(/Could not reach WebODM/);
    expect(alert.textContent).not.toMatch(/^Error: /);
  });

  it('uses the core modal and the themed buttons', () => {
    wrapper = mount(<CKANPublishPanel task={task} />);
    answer(requests[0], true, { status: 'idle' });
    wrapper.update();
    open();
    expect(document.body.querySelector('.modal.form-dialog')).not.toBeNull();
    const html = document.body.innerHTML;
    expect(html).not.toMatch(/btn-success|btn-warning|btn-default/);
  });

  it('keeps the keyboard focus inside the dialog when Send turns itself off', () => {
    wrapper = mount(<CKANPublishPanel task={task} />);
    answer(requests[0], true, { status: 'idle' });
    wrapper.update();
    open();
    answer(lastTo('/chat/start'), true, { thread_id: 'th', message: 'Which organisation?' });
    wrapper.update();
    const reply = document.body.querySelector('.ckan-publish-dialog textarea');
    reply.focus();
    wrapper.find('textarea').simulate('change', { target: { value: 'TACC' } });
    wrapper.find('.ckan-publish-dialog textarea').simulate('keyDown', { key: 'Enter' });
    // the agent answers: the record is ready, so the reply field is off
    answer(lastTo('/chat/message'), true, { thread_id: 'th', message: READY_TO_CONFIRM });
    wrapper.update();
    const box = document.body.querySelector('.ckan-publish-dialog');
    expect(box.contains(document.activeElement)).toBe(true);
  });
});
