import TaskCancel from '../TaskCancel';

const tapis = [{ name: 'tapis-queue', value: 'normal' }];

describe('TaskCancel.confirmText (fork UX-03, recover-10)', () => {
  const approved = "Cancel this task? This asks Lonestar6 to stop the job. Its place in the queue is lost once it stops.";

  it('asks Lonestar6 to stop a queued Tapis task, and does not say it has stopped', () => {
    expect(TaskCancel.confirmText({ status: 10, options: tapis })).toBe(approved);
  });

  it('uses the same wording for a running Tapis task', () => {
    expect(TaskCancel.confirmText({ status: 20, options: tapis })).toBe(approved);
  });

  it('does not mention Lonestar6 for other nodes', () => {
    expect(TaskCancel.confirmText({ status: 20, options: [{ name: 'dsm', value: true }] })).not.toMatch(/Lonestar6/);
    expect(TaskCancel.confirmText({ status: 10, options: null })).not.toMatch(/Lonestar6/);
  });

  it('a task not yet sent is only kept from being sent', () => {
    expect(TaskCancel.confirmText({ status: null, options: tapis })).toMatch(/will not be sent/);
  });
});

describe('TaskCancel.staffClearConfirmText (fork UX-34, D11)', () => {
  const originalInterpolate = window.interpolate;
  beforeAll(() => {
    window.interpolate = (text, params) => text.replace(/%\((\w+)\)s/g, (m, k) => params[k]);
  });
  afterAll(() => {
    window.interpolate = originalInterpolate;
  });

  it('names the job and asks staff to check Tapis first', () => {
    const text = TaskCancel.staffClearConfirmText({ staff_clear: 'cancel_not_confirmed', tapis_job_id: 'job-9' });
    expect(text).toMatch(/^The cancel of this task was not confirmed\./);
    expect(text).toMatch(/Check job job-9 in Tapis/);
    expect(text).toMatch(/mark this task canceled\?/);
  });

  it('explains an unconfirmed submission without a job ID', () => {
    const text = TaskCancel.staffClearConfirmText({ staff_clear: 'submission_unconfirmed', tapis_job_id: null });
    expect(text).toMatch(/did not confirm that this task was submitted/);
    expect(text).toMatch(/Check the task's job in Tapis/);
  });

  it('explains a node that stopped answering', () => {
    expect(TaskCancel.staffClearConfirmText({ staff_clear: 'node_unreachable' })).toMatch(/has not answered/);
  });
});
