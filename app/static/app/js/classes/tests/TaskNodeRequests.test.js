import TaskNodeRequests from '../TaskNodeRequests';

describe('TaskNodeRequests.forTask (fork UX-32)', () => {
  it('has nothing to say for an ordinary task', () => {
    expect(TaskNodeRequests.forTask({ status: 20, cancel_requested_at: null, needs_tapis_login: false, node_notice: '' })).toEqual([]);
    expect(TaskNodeRequests.forTask({ status: 20 })).toEqual([]);
  });

  it('says the cancel is requested, not done, while it is only requested', () => {
    const [notice] = TaskNodeRequests.forTask({ status: 20, cancel_requested_at: '2026-12-04T10:00:00Z' });
    expect(notice.key).toBe('cancelNotConfirmed');
    expect(notice.short).toBe('Cancel requested');
    expect(notice.text).toMatch(/Lonestar6 has not confirmed that the job stopped/);
  });

  it('says nothing once the task is canceled', () => {
    expect(TaskNodeRequests.forTask({ status: 50, cancel_requested_at: '2026-12-04T10:00:00Z' })).toEqual([]);
  });

  it('shows the needs-login state', () => {
    const [notice] = TaskNodeRequests.forTask({ status: 30, needs_tapis_login: true });
    expect(notice.short).toBe('Needs Tapis login');
  });

  it('does not show the needs-login state for a canceled task', () => {
    expect(TaskNodeRequests.forTask({ status: 50, needs_tapis_login: true })).toEqual([]);
  });

  it('shows a notice from the server by its code, and ignores unknown codes', () => {
    expect(TaskNodeRequests.forTask({ status: 20, node_notice: 'request_declined' })[0].key).toBe('request_declined');
    expect(TaskNodeRequests.forTask({ status: 20, node_notice: 'other' })).toEqual([]);
  });
});
