import React from 'react';
import { shallow } from 'enzyme';
import WizardSummary from '../WizardSummary';

describe('<WizardSummary />', () => {
  beforeEach(() => { window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m)); });

  it('puts the name, the image count and the node on one line', () => {
    const w = shallow(<WizardSummary name="Flight 1" imagesCount={468} nodeLabel="ClusterODX" onChange={() => {}} />);
    expect(w.text()).toMatch(/Flight 1 \u00b7 468 images \u00b7 ClusterODX/);
  });

  it('goes back through Change, and leaves out what it does not know', () => {
    const onChange = jest.fn();
    const w = shallow(<WizardSummary name="Flight 1" imagesCount={0} nodeLabel="" onChange={onChange} />);
    expect(w.text()).not.toMatch(/images/);
    w.find('.wizard-summary-change').simulate('click');
    expect(onChange).toHaveBeenCalled();
    expect(shallow(<WizardSummary name="x" />).find('.wizard-summary-change').exists()).toBe(false);
  });
});
