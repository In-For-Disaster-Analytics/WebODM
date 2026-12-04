import TaskCancel from '../TaskCancel';

const tapis = [{ name: 'tapis-queue', value: 'normal' }];

describe('TaskCancel.confirmText (fork UX-03, recover-10)', () => {
  it('names the Lonestar6 queue for a queued Tapis task', () => {
    expect(TaskCancel.confirmText({ status: 10, options: tapis })).toMatch(/Lonestar6 job; its place in the queue is lost/);
  });

  it('names the lost work for a running Tapis task', () => {
    expect(TaskCancel.confirmText({ status: 20, options: tapis })).toMatch(/work done so far and its place in the queue/);
  });

  it('does not mention Lonestar6 for other nodes', () => {
    expect(TaskCancel.confirmText({ status: 20, options: [{ name: 'dsm', value: true }] })).not.toMatch(/Lonestar6/);
    expect(TaskCancel.confirmText({ status: 10, options: null })).not.toMatch(/Lonestar6/);
  });

  it('a task not yet sent is only kept from being sent', () => {
    expect(TaskCancel.confirmText({ status: null, options: tapis })).toMatch(/will not be sent/);
  });
});
