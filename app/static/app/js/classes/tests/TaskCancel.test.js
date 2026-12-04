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
