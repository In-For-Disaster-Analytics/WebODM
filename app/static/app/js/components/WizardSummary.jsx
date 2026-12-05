import React from 'react';
import PropTypes from 'prop-types';
import { _, interpolate } from '../classes/gettext';

// Fork (UX-39, setup-6): on the steps after the first, the task wizard collapses the map,
// the Name field and the Node field into this one line. "Change" goes back to the first step.
const WizardSummary = ({ name, imagesCount, nodeLabel, onChange }) => {
  const parts = [name, imagesCount > 0 ? interpolate(_("%(count)s images"), { count: imagesCount }) : "", nodeLabel].filter(Boolean);
  return (
    <p className="wizard-summary text-muted">
      <i className="fa fa-clipboard-list" aria-hidden="true"></i> {parts.join(" · ")}{" "}
      {onChange ? <a href="javascript:void(0);" className="wizard-summary-change" onClick={onChange}>{_("Change")}</a> : ""}
    </p>
  );
};

WizardSummary.propTypes = {
  name: PropTypes.string,
  imagesCount: PropTypes.number,
  nodeLabel: PropTypes.string,
  onChange: PropTypes.func
};

export default WizardSummary;
