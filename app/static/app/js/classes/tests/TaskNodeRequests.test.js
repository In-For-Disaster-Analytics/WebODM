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

  it('says nothing once the task finished first or failed (fork UX-34)', () => {
    // a requested cancel can be overtaken by the job finishing; the column is kept for the record
    expect(TaskNodeRequests.forTask({ status: 40, cancel_requested_at: '2026-12-04T10:00:00Z' })).toEqual([]);
    expect(TaskNodeRequests.forTask({ status: 30, cancel_requested_at: '2026-12-04T10:00:00Z',
                                      cancel_state: 'declined' })).toEqual([]);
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

  describe('node not reporting (fork UX-51)', () => {
    beforeEach(() => {
      global.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
      window.interpolate = global.interpolate;
    });

    it('says since when the node has not reported, and where to write', () => {
      const [notice] = TaskNodeRequests.forTask({ status: 20, node_silent_since: '2026-12-05T19:43:16+00:00' });
      expect(notice.key).toBe('nodeSilent');
      expect(notice.short).toMatch(/^Not reporting since \S/);
      expect(notice.short).not.toMatch(/%\(time\)s/);
      expect(notice.text).toMatch(/^Lonestar6 has not reported on this task since .+\. The job may have ended, for example at its time limit\./);
      expect(notice.text).toMatch(/write to dso@tacc\.utexas\.edu\.$/);
    });

    it('comes after a pending cancel, and says nothing once the task ended', () => {
      const list = TaskNodeRequests.forTask({ status: 20, cancel_requested_at: '2026-12-05T20:00:00Z', node_silent_since: '2026-12-05T19:43:16+00:00' });
      expect(list.map(n => n.key)).toEqual(['cancelNotConfirmed', 'nodeSilent']);
      [30, 40, 50].forEach(status => {
        expect(TaskNodeRequests.forTask({ status, node_silent_since: '2026-12-05T19:43:16+00:00' })).toEqual([]);
      });
    });

    it('keeps an unreadable time as it came', () => {
      const [notice] = TaskNodeRequests.forTask({ status: 10, node_silent_since: 'not-a-time' });
      expect(notice.short).toBe('Not reporting since not-a-time');
    });
  });

  describe('cancel state (fork UX-36)', () => {
    const base = { status: 20, cancel_requested_at: '2026-12-04T10:00:00Z' };
    beforeEach(() => {
      global.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
      window.interpolate = global.interpolate;
    });

    it('tells the user to sign in when the node declined the cancel', () => {
      const [notice] = TaskNodeRequests.forTask(Object.assign({ cancel_state: 'declined' }, base));
      expect(notice.key).toBe('cancelDeclined');
      expect(notice.text).toBe('Sign in to Tapis to finish the cancel. The cancel stays requested.');
    });

    it('gives the node reason when the cancel failed, and says it is retried', () => {
      const [notice] = TaskNodeRequests.forTask(Object.assign({ cancel_state: 'failed', cancel_reason: 'Tapis refused' }, base));
      expect(notice.key).toBe('cancelFailed');
      expect(notice.short).toBe('Cancel did not go through: Tapis refused. Retrying.');
    });

    it('keeps "Cancel requested" for a failure with no reason, requested and not confirmed', () => {
      expect(TaskNodeRequests.forTask(Object.assign({ cancel_state: 'failed', cancel_reason: null }, base))[0].short).toBe('Cancel requested');
      expect(TaskNodeRequests.forTask(Object.assign({ cancel_state: 'requested' }, base))[0].key).toBe('cancelNotConfirmed');
      expect(TaskNodeRequests.forTask(Object.assign({ cancel_state: 'not_confirmed' }, base))[0].key).toBe('cancelNotConfirmed');
    });
  });
});
