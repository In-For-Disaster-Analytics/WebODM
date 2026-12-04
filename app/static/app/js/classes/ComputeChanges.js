// Compute settings of an edited task (WS1.3, iterate-1 and iterate-2). Pure helpers: the
// saved task's tapis-* values seed the compute plan, and a difference from them counts as a
// change for the restart advice.

const KEYS = ['queue', 'nodes', 'maxMinutes'];

const present = v => v !== null && v !== undefined && v !== '';

// Overrides that reproduce the saved task's own values ({queue, nodes, maxMinutes}).
export function savedOverrides(previous){
  const overrides = {};
  if (!previous) return overrides;
  KEYS.forEach(key => { if (present(previous[key])) overrides[key] = previous[key]; });
  return overrides;
}

// True when `overrides` are exactly the saved values (the user has not changed anything).
export function matchesSaved(overrides, previous){
  const saved = savedOverrides(previous);
  const own = overrides || {};
  return KEYS.every(key => (own[key] === undefined ? undefined : String(own[key])) === (saved[key] === undefined ? undefined : String(saved[key])));
}

// Compute fields whose value now differs from the saved task: a subset of
// ['queue', 'nodes', 'maxMinutes', 'allocation']. A field the task never recorded, or an
// allocation not chosen yet, is not a change.
export function computeChanges({ previous, plan, allocation }){
  if (!previous || !plan) return [];
  const changed = KEYS.filter(key => present(previous[key]) && String(previous[key]) !== String(plan[key]));
  if (present(previous.allocation) && present(allocation) && String(previous.allocation) !== String(allocation)) changed.push('allocation');
  return changed;
}

const ComputeChanges = { savedOverrides, matchesSaved, computeChanges };

export default ComputeChanges;
