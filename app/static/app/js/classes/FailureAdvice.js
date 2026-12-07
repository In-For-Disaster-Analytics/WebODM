import { _, interpolate } from './gettext';
import HpcAccess from './HpcAccess';
import HpcQueueCatalog from './HpcQueueCatalog';
import TaskCancel from './TaskCancel';
import { SUPPORT_EMAIL } from './Support';

// Fork (UX-03, recover-1, recover-2, recover-11): turn a failed task's error text and
// console tail into plain advice. Pure functions, so the mapping is easy to test.

export { SUPPORT_EMAIL };
export const LS6_DOCS_URL = 'https://docs.tacc.utexas.edu/hpc/lonestar6/';
export const ALLOCATIONS_URL = 'https://tacc.utexas.edu/use-tacc/allocations/';
// The WebODM user guide's "When a run fails" page (WS1.9). The advice block links to it;
// set it to '' and no link is shown.
export const USER_GUIDE_FAILURES_URL = 'https://in-for-disaster-analytics.github.io/WEBODM_USERGUIDE/when-a-run-fails/';

const CLASS = {
  CREDENTIALS: 'credentials',
  MEMORY: 'memory',
  TIME_LIMIT: 'time-limit',
  ALLOCATION: 'allocation',
  DATASET: 'dataset',
  OLD_CPU: 'old-cpu',
  MISSING_PROGRAM: 'missing-program',
  EXIT_CODE_ONE: 'exit-code-1',
  UNKNOWN: 'unknown'
};

// Text found in ODM/NodeODM console output and in Slurm / Tapis job errors. Each entry is
// tested against every line of the console tail and against the task's last_error.
const MEMORY_PATTERNS = [
  /\bKilled\b/, /MemoryError/, /std::bad_alloc/, /Child returned 137/,
  /loky\.process_executor\.TerminatedWorkerError:/, /Failed to allocate memory/,
  /out[ _-]of[ _-]memory/i, /oom[-_ ]kill/i
];
// Only wording that names the failure. A bare "time limit" or "allocation" also appears in
// normal messages, e.g. ClusterODX's "No capable workers available in the parent allocation"
// or the worker's "srun is required for a multi-node NodeODX allocation".
const TIME_LIMIT_PATTERNS = [
  /DUE TO TIME LIMIT/i, /\bTIMEOUT\b/, /time limit (was )?(exceeded|reached)/i,
  /exceeded (its |the )?(run ?time|wall ?time|time) limit/i
];
const ALLOCATION_PATTERNS = [
  /Invalid account/i, /AssocGrp/, /QOSMax/, /Invalid qos/i,
  /insufficient (SUs|service units)/i, /(SUs|service units) (are )?(exhausted|used up)/i,
  /no remaining (SUs|service units|balance)/i,
  /allocation (has )?(expired|is (inactive|not active|exhausted))/i
];
const DATASET_PATTERNS = [/SVD did not converge/, /0 partial reconstructions in total/];
const OLD_CPU_PATTERNS = [/Illegal instruction/, /Child returned 132/];
const MISSING_PROGRAM_PATTERNS = [/Child returned 127/];

const matchesAny = (patterns, texts) => texts.some(t => patterns.some(p => p.test(t)));

// The lines worth showing under "Error details": those that matched the winning class.
const patternsFor = {
  [CLASS.MEMORY]: MEMORY_PATTERNS,
  [CLASS.TIME_LIMIT]: TIME_LIMIT_PATTERNS,
  [CLASS.ALLOCATION]: ALLOCATION_PATTERNS,
  [CLASS.DATASET]: DATASET_PATTERNS,
  [CLASS.OLD_CPU]: OLD_CPU_PATTERNS,
  [CLASS.MISSING_PROGRAM]: MISSING_PROGRAM_PATTERNS
};

export const classify = (task, lines = []) => {
  const lastError = typeof task.last_error === 'string' ? task.last_error : '';
  const texts = lines.filter(l => typeof l === 'string').concat(lastError ? [lastError] : []);

  if (HpcAccess.errorLooksLikeMissingCredential(lastError)) return CLASS.CREDENTIALS;
  // A time limit is named precisely, while a process the scheduler stops for time can also print
  // "Killed": the time-limit wording wins, and the task's own error before the console tail.
  const lastErrors = lastError ? [lastError] : [];
  if (matchesAny(TIME_LIMIT_PATTERNS, lastErrors)) return CLASS.TIME_LIMIT;
  if (matchesAny(MEMORY_PATTERNS, lastErrors)) return CLASS.MEMORY;
  if (matchesAny(TIME_LIMIT_PATTERNS, texts)) return CLASS.TIME_LIMIT;
  if (matchesAny(MEMORY_PATTERNS, texts)) return CLASS.MEMORY;
  if (matchesAny(ALLOCATION_PATTERNS, texts)) return CLASS.ALLOCATION;
  if (matchesAny(DATASET_PATTERNS, texts)) return CLASS.DATASET;
  if (matchesAny(OLD_CPU_PATTERNS, texts)) return CLASS.OLD_CPU;
  if (matchesAny(MISSING_PROGRAM_PATTERNS, texts)) return CLASS.MISSING_PROGRAM;
  if (lastError === 'Process exited with code 1') return CLASS.EXIT_CODE_ONE;
  return CLASS.UNKNOWN;
};

// The Lonestar6 queue a task asked for (its tapis-queue option), or ''.
export const queueOf = task => {
  const option = (Array.isArray(task.options) ? task.options : []).find(o => o && o.name === 'tapis-queue');
  return option && typeof option.value === 'string' ? option.value : '';
};

// Lonestar6 steps that depend on the queue the task ran on; null when the queue is not known.
const memoryStepFor = queue => {
  const ran = queue ? HpcQueueCatalog.lookup(queue) : null;
  const normal = HpcQueueCatalog.lookup('normal');
  if (!ran || !normal || !ran.memoryGB) return null;
  if (ran.memoryGB < normal.memoryGB){
    return interpolate(_("Edit the task and, in the Compute step, choose the normal queue: its nodes have %(full)s GB of memory, against %(small)s GB on %(queue)s. Then restart it."),
      {full: normal.memoryGB, small: ran.memoryGB, queue});
  }
  return interpolate(_("It already ran on a node with %(memory)s GB of memory, the most Lonestar6 offers for this work. Edit the task to lower the quality or use fewer or smaller images, then restart it."),
    {memory: ran.memoryGB});
};
const timeLimitStepFor = queue => {
  const ran = queue ? HpcQueueCatalog.lookup(queue) : null;
  const normal = HpcQueueCatalog.lookup('normal');
  if (!ran || !normal || !ran.maxMinutes) return null;
  if (ran.maxMinutes < normal.maxMinutes){
    return interpolate(_("Edit the task and choose the normal queue, which allows jobs of up to %(hours)s hours instead of %(short)s on %(queue)s, then restart it."),
      {hours: Math.round(normal.maxMinutes / 60), short: Math.round(ran.maxMinutes / 60), queue});
  }
  return interpolate(_("Edit the task and ask for more run time, up to %(hours)s hours on the %(queue)s queue. If it already had the most, lower the quality or use fewer or smaller images. Then restart it."),
    {hours: Math.round(ran.maxMinutes / 60), queue});
};

// Advice for one failure class: { key, summary, step, links: [{href, label}] }.
// `onLs6` picks the Lonestar6 wording; otherwise the advice names generic local remedies.
// `queue` (Lonestar6 only) is the queue the task ran on, so the step fits it.
export const adviceFor = (key, { onLs6 = false, optionsDocsLink = '', queue = '' } = {}) => {
  switch (key){
    case CLASS.CREDENTIALS:
      return {
        key,
        summary: _("This task failed because your TACC account has no credential on the processing system yet."),
        step: _("Set up your HPC access below, then restart the task."),
        links: []
      };
    case CLASS.MEMORY:
      return onLs6 ? {
        key,
        summary: _("The processing node ran out of memory."),
        // The Compute step has no memory setting: the queue decides the node, and with it the memory.
        step: memoryStepFor(queue) || interpolate(_("Edit the task and, in the Compute step, choose the normal queue: its nodes have %(full)s GB of memory, against %(small)s GB on vm-small. Then restart it. If it already ran on normal, lower the quality or use fewer or smaller images."), {
          full: HpcQueueCatalog.lookup('normal').memoryGB, small: HpcQueueCatalog.lookup('vm-small').memoryGB
        }),
        links: [{href: LS6_DOCS_URL, label: _("Lonestar6 nodes and limits")}]
      } : {
        key,
        summary: _("The processing node ran out of memory."),
        step: _("Use fewer or smaller images, lower the max-concurrency option, or process on a node with more memory."),
        links: []
      };
    case CLASS.TIME_LIMIT:
      return onLs6 ? {
        key,
        summary: _("The job reached its run time limit before processing finished."),
        step: timeLimitStepFor(queue) || _("Edit the task and ask for more run time, or choose the normal queue, which allows longer jobs, then restart it."),
        links: [{href: LS6_DOCS_URL, label: _("Lonestar6 queues and limits")}]
      } : {
        key,
        summary: _("Processing stopped because it reached a time limit."),
        step: _("Restart the task with fewer images or a lower quality setting."),
        links: []
      };
    case CLASS.ALLOCATION:
      return {
        key,
        summary: _("The job was refused because of a problem with the compute allocation (the account that pays for node time)."),
        // Fork (UX-53, Will 2026-12-07): the DSO team, not the allocation's owner, is who to write to
        step: interpolate(_("Contact %(email)s. The DSO team can check whether the allocation is active and has hours left, or talk with you about collaborating if you need one."), {email: SUPPORT_EMAIL}),
        links: [{href: ALLOCATIONS_URL, label: _("About TACC allocations")}]
      };
    case CLASS.DATASET:
      return {
        key,
        summary: _("ODM could not match the images to each other."),
        step: _("Check that there are enough images, that they overlap, and that they are sharp. Raising the min-num-features option by 25% can help."),
        links: [{href: 'https://docs.webodm.net/references/create-successful-maps', label: _("Capturing good images")}]
      };
    case CLASS.OLD_CPU:
      return {
        key,
        summary: _("The processing computer's CPU is too old for ODM."),
        step: _("ODM needs a 64-bit CPU with SSSE3 or newer. Process on a different node, or contact support."),
        links: []
      };
    case CLASS.MISSING_PROGRAM:
      return {
        key,
        summary: _("The processing node is missing a program ODM needs."),
        step: _("This points to a damaged installation on the node. Contact support and send the error details."),
        links: []
      };
    case CLASS.EXIT_CODE_ONE:
      return {
        key,
        summary: _("Part of the processing failed (\"Process exited with code 1\")."),
        step: _("Open Task Output to see which step stopped. Sometimes the dataset is the cause, and sometimes changing the task options fixes it."),
        links: optionsDocsLink ? [{href: optionsDocsLink, label: _("ODM task options reference")}] : []
      };
    default:
      return {
        key: CLASS.UNKNOWN,
        summary: _("Processing stopped with an error that WebODM does not recognise."),
        step: _("Open Task Output to read the last lines. If it is not clear what went wrong, copy the error details and send them to support."),
        links: []
      };
  }
};

export const adviceForTask = (task, lines, optionsDocsLink = '') =>
  adviceFor(classify(task, lines), {onLs6: TaskCancel.runsOnLonestar6(task), optionsDocsLink, queue: queueOf(task)});

// The raw error text: last_error plus, when the class has patterns, the console lines that
// matched (at most 5), else the last 5 console lines. Capped so the Copy text stays short.
export const errorDetailsText = (task, lines = [], key = CLASS.UNKNOWN) => {
  const parts = [];
  if (task.last_error) parts.push(String(task.last_error));
  const clean = lines.filter(l => typeof l === 'string' && l.trim() !== '');
  const patterns = patternsFor[key];
  const picked = patterns ? clean.filter(l => patterns.some(p => p.test(l))) : [];
  parts.push(...(picked.length ? picked : clean).slice(-5));
  return parts.join('\n').slice(0, 2000);
};

// The text the Copy button copies and the email carries.
export const copyText = (task, advice, details) => [
  `Task: ${task.name || ''} (ID ${task.id}${task.uuid ? ', processing UUID ' + task.uuid : ''})`,
  `Summary: ${advice.summary}`,
  `Next step: ${advice.step}`,
  `Error: ${details || '(no error text recorded)'}`
].join('\n');

// Some mail clients cut a long mailto link, so the body is capped; Copy keeps the full text.
const MAILTO_BODY_CHARS = 800;
export const mailtoHref = (task, text) => {
  const body = text.length > MAILTO_BODY_CHARS ? text.slice(0, MAILTO_BODY_CHARS) + '\n…' : text;
  return `mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent('WebODM task ' + task.id + ' failed')}&body=${encodeURIComponent(body)}`;
};

export { CLASS };
