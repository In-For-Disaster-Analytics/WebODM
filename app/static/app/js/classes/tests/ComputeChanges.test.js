import { savedOverrides, matchesSaved, computeChanges } from '../ComputeChanges';

const previous = { queue: 'normal', nodes: '2', maxMinutes: '480', allocation: 'BCS26030' };
const plan = { queue: 'normal', nodes: 2, maxMinutes: 480 };

describe('ComputeChanges', () => {
  it('seeds overrides from the saved values and skips what the task never recorded', () => {
    expect(savedOverrides(previous)).toEqual({ queue: 'normal', nodes: '2', maxMinutes: '480' });
    expect(savedOverrides({ queue: 'normal', nodes: null, maxMinutes: '' })).toEqual({ queue: 'normal' });
    expect(savedOverrides(null)).toEqual({});
  });

  it('knows whether overrides are exactly the saved values', () => {
    expect(matchesSaved(savedOverrides(previous), previous)).toBe(true);
    expect(matchesSaved({ queue: 'normal', nodes: 2, maxMinutes: 480 }, previous)).toBe(true);
    expect(matchesSaved({ queue: 'normal', nodes: '2' }, previous)).toBe(false);
    expect(matchesSaved({ queue: 'development', nodes: '2', maxMinutes: '480' }, previous)).toBe(false);
  });

  it('reports no change while the plan equals the saved task', () => {
    expect(computeChanges({ previous, plan, allocation: 'BCS26030' })).toEqual([]);
  });

  it('reports the fields that differ, including the allocation', () => {
    expect(computeChanges({ previous, plan: Object.assign({}, plan, { maxMinutes: 600 }), allocation: 'BCS26030' })).toEqual(['maxMinutes']);
    expect(computeChanges({ previous, plan: Object.assign({}, plan, { queue: 'development', nodes: 1 }), allocation: 'OTHER' })).toEqual(['queue', 'nodes', 'allocation']);
  });

  it('does not count a field the task never recorded, or an allocation not chosen yet', () => {
    expect(computeChanges({ previous: { queue: 'normal' }, plan, allocation: '' })).toEqual([]);
    expect(computeChanges({ previous, plan, allocation: '' })).toEqual([]);
    expect(computeChanges({ previous: null, plan, allocation: 'X' })).toEqual([]);
  });
});
