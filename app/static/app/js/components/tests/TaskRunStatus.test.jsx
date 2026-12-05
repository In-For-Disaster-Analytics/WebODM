import React from 'react';
import { shallow } from 'enzyme';
import TaskRunStatus from '../TaskRunStatus';

describe('<TaskRunStatus /> (fork UX-36)', () => {
  const originalInterpolate = window.interpolate;
  beforeAll(() => {
    window.interpolate = (text, params) => text.replace(/%\((\w+)\)s/g, (m, k) => params[k]);
  });
  afterAll(() => { window.interpolate = originalInterpolate; });

  const base = { status: 20, tapis_state: 'queued', tapis_status: 'QUEUED' };
  const line = (extra, props = {}) => shallow(<TaskRunStatus task={Object.assign({}, base, extra)} part="state" {...props} />);
  const stateOf = extra => TaskRunStatus.stateText(Object.assign({}, base, extra));

  it('renders nothing without tapis_state', () => {
    expect(shallow(<TaskRunStatus task={{ status: 20 }} part="state" />).html()).toBe(null);
    expect(shallow(<TaskRunStatus task={{ status: 20 }} part="details" />).html()).toBe(null);
    expect(TaskRunStatus.isAvailable({ status: 20, tapis_job_id: 'abc' })).toBe(false);
  });

  it.each([
    ['preparing', /preparing/],
    ['queued', /waiting in the queue/],
    ['running', /running/],
    ['archiving', /saving the results/],
    ['blocked', /waiting for resources/],
    ['finished', /finished/],
    ['cancelled', /canceled/],
    ['failed', /failed/],
    ['unconfirmed', /could not confirm that the job was submitted/],
    ['not_checked', /not checked yet/]
  ])('says what the %s state means', (state, pattern) => {
    expect(line({ tapis_state: state }).text()).toMatch(pattern);
  });

  it('shows the raw text of an unknown status', () => {
    expect(stateOf({ tapis_state: 'unknown', tapis_status: 'PAUSED' })).toBe('Lonestar6 reported: PAUSED. Still checking.');
  });

  it('copes with an unknown status that has no text', () => {
    expect(stateOf({ tapis_state: 'unknown', tapis_status: null })).toMatch(/not known/);
  });

  it('shows the last known status with its time when stale', () => {
    const text = stateOf({ tapis_stale: true, tapis_status_at: '2026-12-04T10:00:00Z' });
    expect(text).toBe('Last known: QUEUED at ' + new Date('2026-12-04T10:00:00Z').toLocaleString() + '.');
  });

  it('shows the last known status without a time when none is recorded', () => {
    expect(stateOf({ tapis_stale: true, tapis_status_at: null, tapis_last_checked_at: null })).toBe('Last known: QUEUED.');
  });

  it('shows the job ID, queue and submit time only when present', () => {
    const none = shallow(<TaskRunStatus task={base} part="details" />);
    expect(none.html()).toBe(null);
    const full = shallow(<TaskRunStatus task={Object.assign({}, base, { tapis_job_id: 'job-123', tapis_queue: 'vm-small', tapis_submitted_at: '2026-12-04T10:00:00Z' })} part="details" />);
    expect(full.find('.task-run-job').text()).toBe('Lonestar6 job job-123');
    expect(full.find('.task-run-queue').text()).toBe('Queue: vm-small');
    expect(full.find('.task-run-submitted').exists()).toBe(true);
    const queueOnly = shallow(<TaskRunStatus task={Object.assign({}, base, { tapis_queue: 'vm-small' })} part="details" />);
    expect(queueOnly.find('.task-run-job').exists()).toBe(false);
  });

  describe('with a cancel requested', () => {
    const cancel = { cancel_requested_at: '2026-12-04T10:00:00Z' };
    it('is not pending once the task ended (fork UX-34)', () => {
      expect(TaskRunStatus.cancelPending(Object.assign({ status: 20 }, cancel))).toBe(true);
      [30, 40, 50].forEach(status => expect(TaskRunStatus.cancelPending(Object.assign({ status }, cancel))).toBe(false));
    });
    it('does not repeat or contradict the cancel notice for a live state', () => {
      expect(stateOf(cancel)).toBe(null);
      expect(stateOf(Object.assign({ tapis_state: 'running' }, cancel))).toBe(null);
    });
    it('still shows a stale or unknown status', () => {
      expect(stateOf(Object.assign({ tapis_stale: true }, cancel))).toMatch(/Last known: QUEUED/);
      expect(stateOf(Object.assign({ tapis_state: 'unknown', tapis_status: 'X' }, cancel))).toMatch(/Lonestar6 reported: X/);
    });
    it('shows a final state', () => {
      expect(stateOf(Object.assign({ tapis_state: 'finished' }, cancel))).toMatch(/finished/);
    });
    it('shows the bound text only when told to', () => {
      expect(TaskRunStatus.stateText(Object.assign({}, base, cancel), { cancelBoundExceeded: true })).toBe('Could not confirm that the job stopped.');
      expect(stateOf(cancel)).toBe(null);
    });
  });
});
