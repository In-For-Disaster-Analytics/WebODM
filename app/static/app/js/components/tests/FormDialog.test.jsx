import React from 'react';
import { shallow } from 'enzyme';
import FormDialog from '../FormDialog';

describe('<FormDialog />', () => {
  it('renders without exploding', () => {
    const wrapper = shallow(<FormDialog 
    	getFormData={() => {}}
		reset={() => {}}
		saveAction={() => {}} />);
    expect(wrapper.exists()).toBe(true);
  })

  it('is a labelled dialog for screen readers', () => {
    const wrapper = shallow(<FormDialog title="Publish to CKAN"
      getFormData={() => {}}
      saveAction={() => {}} />);
    const modal = wrapper.find('.modal');
    expect(modal.prop('role')).toBe('dialog');
    expect(modal.prop('aria-label')).toBe('Publish to CKAN');
  });
});