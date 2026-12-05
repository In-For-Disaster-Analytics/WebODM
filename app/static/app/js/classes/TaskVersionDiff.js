import { _, interpolate } from './gettext';

// What changed between two versions of a task (Fork UX-37, iterate-5, issue #43). Pure:
// the saved `options` of two tasks in, readable lines out. The API already returns every
// task's options, including the compute settings (`tapis-*`, `max-concurrency`), so no
// server change is needed.

// Settings that say where and how the job runs. They are listed apart from the ODM options.
const COMPUTE_LABELS = {
  'tapis-allocation': () => _("Allocation"),
  'tapis-queue': () => _("Queue"),
  'tapis-node': () => _("Nodes"),
  'tapis-max-run-time': () => _("Max run time (minutes)"),
  'max-concurrency': () => _("Max concurrency")
};

// Never a setting of the run itself.
const IGNORED = ['rerun-from', 'sm-cluster'];

const readable = name => {
  const words = String(name).replace(/[-_]+/g, ' ').trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
};

const valid = o => o && typeof o.name === 'string' && IGNORED.indexOf(o.name) === -1;

const toMap = options => {
  const map = {};
  (Array.isArray(options) ? options : []).filter(valid).forEach(o => { map[o.name] = o.value; });
  return map;
};

// "true" and true are the same flag value.
const same = (a, b) => String(a).toLowerCase() === String(b).toLowerCase();

const show = value => {
  if (value === undefined) return _("not set");
  if (/^true$/i.test(String(value))) return _("on");
  if (/^false$/i.test(String(value))) return _("off");
  return String(value);
};

/**
 * @param {Object} from the earlier version (task object with `options`)
 * @param {Object} to the later version
 * @returns {{compute: Array, options: Array}} each entry {name, label, from, to}; from/to are text
 */
export const diffTaskSettings = (from, to) => {
  const before = toMap(from && from.options), after = toMap(to && to.options);
  const names = Object.keys(before).concat(Object.keys(after).filter(n => !Object.prototype.hasOwnProperty.call(before, n)));
  const result = { compute: [], options: [] };

  names.forEach(name => {
    const had = Object.prototype.hasOwnProperty.call(before, name);
    const has = Object.prototype.hasOwnProperty.call(after, name);
    if (had && has && same(before[name], after[name])) return;
    const compute = !!COMPUTE_LABELS[name];
    (compute ? result.compute : result.options).push({
      name,
      label: compute ? COMPUTE_LABELS[name]() : readable(name),
      from: show(had ? before[name] : undefined),
      to: show(has ? after[name] : undefined)
    });
  });

  return result;
};

// One line per change: "Queue: normal -> development".
export const diffLine = entry => interpolate(_("%(label)s: %(from)s → %(to)s"), { label: entry.label, from: entry.from, to: entry.to });

const TaskVersionDiff = { diffTaskSettings, diffLine };

export default TaskVersionDiff;
