import { _ } from './gettext';

// Why the task wizard's Next button is off, and how an allocation is named (Fork UX-39,
// setup-10). Pure helpers so the wizard, the Compute step and the Review step agree on the
// words: the funding account is always "TACC allocation" (or "allocation" when the context
// is clear), never "TAS allocation".

// Label of a charge code: "Title (CODE)" when the lookup knows the title.
export const allocationLabel = (allocations, code) => {
  const match = (allocations || []).find(a => a.chargeCode === code);
  return match && match.title ? `${match.title} (${match.chargeCode})` : code;
};

// Text for the Compute step: null when an allocation is chosen.
export const allocationBlockedReason = ({ loading, error, allocations, allocation }) => {
  if (loading) return _("Waiting for your TACC allocations to load.");
  if (error) return _("Your TACC allocations could not be loaded. Use Retry above, then choose one to continue.");
  if (Array.isArray(allocations) && allocations.length === 0){
    return _("You have no active TACC allocation on this processing node, so this task cannot be started from here.");
  }
  if (!allocation) return _("Choose a TACC allocation to continue.");
  return null;
};

// step: 'outputs' | 'compute' | other. Returns the reason the wizard cannot move on, or null.
export const nextBlockedReason = ({ step, selectedCount, compute }) => {
  if (step === 'outputs' && selectedCount === 0) return _("Tick at least one output to continue.");
  if (step === 'compute') return allocationBlockedReason(compute);
  return null;
};

const WizardGates = { allocationLabel, allocationBlockedReason, nextBlockedReason };

export default WizardGates;
