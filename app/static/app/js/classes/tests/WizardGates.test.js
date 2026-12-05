import { allocationLabel, allocationBlockedReason, nextBlockedReason } from '../WizardGates';

describe('WizardGates (setup-10)', () => {
  const ok = { loading: false, error: false, allocations: [{ chargeCode: 'BCS26030', title: 'Drone project' }], allocation: 'BCS26030' };

  it('names an allocation with its title when known', () => {
    expect(allocationLabel(ok.allocations, 'BCS26030')).toBe('Drone project (BCS26030)');
    expect(allocationLabel(ok.allocations, 'XYZ')).toBe('XYZ');
    expect(allocationLabel(null, 'XYZ')).toBe('XYZ');
  });

  it('gives a reason for every way the Compute step can be blocked, and none when ready', () => {
    expect(allocationBlockedReason(ok)).toBeNull();
    expect(allocationBlockedReason(Object.assign({}, ok, { loading: true }))).toMatch(/to load/);
    expect(allocationBlockedReason(Object.assign({}, ok, { error: true }))).toMatch(/could not be loaded/);
    expect(allocationBlockedReason(Object.assign({}, ok, { allocations: [], allocation: '' }))).toMatch(/no active TACC allocation/);
    expect(allocationBlockedReason(Object.assign({}, ok, { allocation: '' }))).toBe('Choose a TACC allocation to continue.');
  });

  it('uses one term for the allocation, never TAS', () => {
    const texts = [{ loading: true }, { error: true }, { allocations: [], allocation: '' }, { allocation: '' }]
      .map(extra => allocationBlockedReason(Object.assign({}, ok, extra)));
    texts.forEach(text => expect(text).not.toMatch(/TAS /));
  });

  it('asks for an output on step one and an allocation on the Compute step', () => {
    expect(nextBlockedReason({ step: 'outputs', selectedCount: 0, compute: ok })).toMatch(/at least one output/);
    expect(nextBlockedReason({ step: 'outputs', selectedCount: 2, compute: ok })).toBeNull();
    expect(nextBlockedReason({ step: 'compute', selectedCount: 2, compute: Object.assign({}, ok, { allocation: '' }) })).toMatch(/Choose a TACC allocation/);
    expect(nextBlockedReason({ step: 'options', selectedCount: 2, compute: Object.assign({}, ok, { allocation: '' }) })).toBeNull();
  });
});
