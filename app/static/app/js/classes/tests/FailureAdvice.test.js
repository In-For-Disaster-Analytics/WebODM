import { classify, adviceFor, adviceForTask, errorDetailsText, copyText, mailtoHref, CLASS, SUPPORT_EMAIL, USER_GUIDE_FAILURES_URL } from '../FailureAdvice';

const tapis = [{ name: 'tapis-queue', value: 'normal' }];
const task = (extra = {}) => Object.assign({ id: 42, name: 'East burn scar', uuid: 'u-1', last_error: '', options: [] }, extra);

describe('FailureAdvice.classify (fork UX-03, recover-1/2/11)', () => {
  const cases = [
    ['credentials', { last_error: 'Tapis job failed: SYSTEMS_MISSING_CREDENTIALS - no credentials' }, [], CLASS.CREDENTIALS],
    ['staging failure is a credential problem', { last_error: 'JOBS_TRANSFER_INCOMPLETE' }, [], CLASS.CREDENTIALS],
    ['Killed in the console', { last_error: 'Process exited with code 1' }, ['depth maps (88%)', 'Killed', 'Child returned 137'], CLASS.MEMORY],
    ['bad_alloc', {}, ['terminate called after throwing std::bad_alloc'], CLASS.MEMORY],
    ['Slurm out of memory', { last_error: 'slurmstepd: error: Detected 1 oom_kill event' }, [], CLASS.MEMORY],
    ['OUT_OF_MEMORY state', { last_error: 'Job state OUT_OF_MEMORY' }, [], CLASS.MEMORY],
    ['Slurm time limit', { last_error: 'JOB 123 CANCELLED AT 2026-12-04 DUE TO TIME LIMIT' }, [], CLASS.TIME_LIMIT],
    ['Slurm TIMEOUT state', { last_error: 'Job state TIMEOUT' }, [], CLASS.TIME_LIMIT],
    ['invalid account', { last_error: 'sbatch: error: Invalid account or account/partition combination' }, [], CLASS.ALLOCATION],
    ['allocation exhausted', { last_error: 'The allocation has no remaining SUs' }, [], CLASS.ALLOCATION],
    ['allocation expired', { last_error: 'sbatch: error: Your allocation has expired' }, [], CLASS.ALLOCATION],
    ['time limit exceeded', {}, ['slurmstepd: error: job exceeded its time limit'], CLASS.TIME_LIMIT],
    // ClusterODX and worker messages that say "allocation" but are not about the account.
    ['ClusterODX worker shortage is not an allocation problem', { last_error: 'No capable workers available in the parent allocation' }, [], CLASS.UNKNOWN],
    ['worker srun message is not an allocation problem', {}, ['ERROR: srun is required for a multi-node NodeODX allocation'], CLASS.UNKNOWN],
    ['a run time setting in the log is not a time limit failure', {}, ['tapis-max-minutes (time limit): 120'], CLASS.UNKNOWN],
    ['SVD did not converge', {}, ['numpy.linalg.LinAlgError: SVD did not converge'], CLASS.DATASET],
    ['illegal instruction', {}, ['Illegal instruction'], CLASS.OLD_CPU],
    ['missing program', {}, ['Child returned 127'], CLASS.MISSING_PROGRAM],
    ['bare exit code 1', { last_error: 'Process exited with code 1' }, ['nothing recognisable'], CLASS.EXIT_CODE_ONE],
    ['unrecognised error', { last_error: 'Something odd' }, [], CLASS.UNKNOWN],
    ['no error text at all', {}, [], CLASS.UNKNOWN]
  ];
  cases.forEach(([name, extra, lines, expected]) => {
    it(name, () => expect(classify(task(extra), lines)).toBe(expected));
  });

  it('prefers memory over the generic exit code', () => {
    expect(classify(task({ last_error: 'Process exited with code 1' }), ['Killed'])).toBe(CLASS.MEMORY);
  });

  it('does not take "Failed to allocate memory" for an allocation problem', () => {
    expect(classify(task(), ['Failed to allocate memory'])).toBe(CLASS.MEMORY);
  });
});

describe('FailureAdvice.classify: time limit against memory', () => {
  it('a job stopped for time that printed Killed is a time limit', () => {
    expect(classify(task({ last_error: 'JOB 1 CANCELLED AT 2026-12-04 DUE TO TIME LIMIT' }), ['Killed'])).toBe(CLASS.TIME_LIMIT);
    expect(classify(task(), ['Killed', 'slurmstepd: error: JOB 1 CANCELLED DUE TO TIME LIMIT'])).toBe(CLASS.TIME_LIMIT);
  });
  it('the task\'s own error wins over the console tail', () => {
    expect(classify(task({ last_error: 'Job state OUT_OF_MEMORY' }), ['Job state TIMEOUT'])).toBe(CLASS.MEMORY);
  });
});

describe('FailureAdvice.adviceFor', () => {
  it('sends out-of-memory on Lonestar6 to the normal queue, with each queue\'s memory', () => {
    const plain = global.interpolate;
    global.interpolate = window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
    let a;
    try { a = adviceFor(CLASS.MEMORY, { onLs6: true }); } finally { global.interpolate = window.interpolate = plain; }
    expect(a.step).toMatch(/Compute step, choose the normal queue: its nodes have 256 GB of memory, against 29 GB on vm-small/);
    expect(a.step).not.toMatch(/larger node/);
  });
  it('sends a time limit to more run time or the normal queue', () => {
    const a = adviceFor(CLASS.TIME_LIMIT, { onLs6: true });
    expect(a.step).toMatch(/more run time/);
    expect(a.step).toMatch(/normal queue/);
  });
  it('sends allocation problems to the DSO team, not to the allocation owner', () => {
    const plain = global.interpolate;
    global.interpolate = window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
    let step;
    try { step = adviceFor(CLASS.ALLOCATION).step; } finally { global.interpolate = window.interpolate = plain; }
    expect(step).toMatch(/dso@tacc\.utexas\.edu/);
    expect(step).toMatch(/about collaborating/);
    expect(step).not.toMatch(/owner/);
  });
  it('sends credentials to HPC access', () => {
    expect(adviceFor(CLASS.CREDENTIALS).step).toMatch(/HPC access/);
  });
  it('gives local, non-Docker memory advice off Lonestar6', () => {
    const a = adviceFor(CLASS.MEMORY, { onLs6: false });
    expect(a.step).not.toMatch(/Compute step|larger node/);
    expect(JSON.stringify(a)).not.toMatch(/docker/i);
  });
  it('gives an unknown error a generic but useful message', () => {
    const a = adviceFor(CLASS.UNKNOWN);
    expect(a.summary).toMatch(/error/);
    expect(a.step).toMatch(/copy the error details/);
  });
  it('links the options reference for exit code 1 only when one is configured', () => {
    expect(adviceFor(CLASS.EXIT_CODE_ONE, { optionsDocsLink: 'https://docs.opendronemap.org/arguments/' }).links[0].href)
      .toBe('https://docs.opendronemap.org/arguments/');
    expect(adviceFor(CLASS.EXIT_CODE_ONE).links).toEqual([]);
  });
  it('picks the Lonestar6 wording from the task options', () => {
    const small = [{ name: 'tapis-queue', value: 'vm-small' }];
    expect(adviceForTask(task({ options: small }), ['Killed']).step).toMatch(/normal queue/);
    expect(adviceForTask(task(), ['Killed']).step).not.toMatch(/normal queue/);
  });

  describe('fits the Lonestar6 step to the queue the task ran on', () => {
    const plain = global.interpolate;
    beforeEach(() => { global.interpolate = window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m)); });
    afterEach(() => { global.interpolate = window.interpolate = plain; });
    const step = (key, queue) => adviceFor(key, { onLs6: true, queue }).step;

    it('out of memory: a small node goes to normal; a full node lowers the work', () => {
      expect(step(CLASS.MEMORY, 'vm-small')).toMatch(/choose the normal queue: its nodes have 256 GB of memory, against 29 GB on vm-small/);
      for (const queue of ['normal', 'development']){
        expect(step(CLASS.MEMORY, queue)).toMatch(/already ran on a node with 256 GB/);
        expect(step(CLASS.MEMORY, queue)).not.toMatch(/choose the normal queue/);
      }
    });
    it('time limit: development goes to normal; a 48-hour queue asks for more time first', () => {
      expect(step(CLASS.TIME_LIMIT, 'development')).toMatch(/normal queue, which allows jobs of up to 48 hours instead of 2 on development/);
      expect(step(CLASS.TIME_LIMIT, 'normal')).toMatch(/up to 48 hours on the normal queue/);
      expect(step(CLASS.TIME_LIMIT, 'vm-small')).toMatch(/up to 48 hours on the vm-small queue/);
    });
    it('an unknown or missing queue keeps the general step', () => {
      expect(step(CLASS.MEMORY, 'gpu-a100')).toMatch(/If it already ran on normal/);
      expect(step(CLASS.TIME_LIMIT, '')).toMatch(/more run time, or choose the normal queue/);
    });
  });
  it('links the user guide\'s failure page', () => {
    expect(USER_GUIDE_FAILURES_URL).toBe('https://in-for-disaster-analytics.github.io/WEBODM_USERGUIDE/when-a-run-fails/');
  });
});

describe('FailureAdvice error details and Copy text', () => {
  it('shows last_error plus the console lines that matched', () => {
    const text = errorDetailsText(task({ last_error: 'Process exited with code 1' }),
      ['[INFO] depth maps', 'Killed', 'Child returned 137'], CLASS.MEMORY);
    expect(text).toBe('Process exited with code 1\nKilled\nChild returned 137');
  });
  it('falls back to the last console lines when nothing matched', () => {
    const lines = ['a', 'b', 'c', 'd', 'e', 'f', ''];
    expect(errorDetailsText(task(), lines, CLASS.UNKNOWN)).toBe('b\nc\nd\ne\nf');
  });
  it('is capped in length', () => {
    expect(errorDetailsText(task({ last_error: 'x'.repeat(5000) }), [], CLASS.UNKNOWN).length).toBe(2000);
  });
  it('copy text carries task, summary, next step and error', () => {
    const a = adviceFor(CLASS.ALLOCATION);
    const text = copyText(task(), a, 'Invalid account');
    expect(text).toContain('Task: East burn scar (ID 42, processing UUID u-1)');
    expect(text).toContain('Summary: ' + a.summary);
    expect(text).toContain('Next step: ' + a.step);
    expect(text).toContain('Error: Invalid account');
  });
  it('says so when there is no error text', () => {
    expect(copyText(task(), adviceFor(CLASS.UNKNOWN), '')).toContain('(no error text recorded)');
  });
  it('the email goes to TACC support with the task id and text', () => {
    const long = decodeURIComponent(mailtoHref(task(), 'x'.repeat(5000)).split('&body=')[1]);
    expect(long.length).toBeLessThan(820);
    expect(long.endsWith('…')).toBe(true);
    const href = mailtoHref(task(), 'a b');
    expect(href.startsWith('mailto:' + SUPPORT_EMAIL + '?subject=')).toBe(true);
    expect(href).toContain('WebODM%20task%2042%20failed');
    expect(href).toContain('body=a%20b');
    expect(SUPPORT_EMAIL).toBe('dso@tacc.utexas.edu');
  });
});
