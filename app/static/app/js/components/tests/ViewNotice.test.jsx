import React from 'react';
import { mount } from 'enzyme';
import ViewNotice from '../ViewNotice';

describe('<ViewNotice />', () => {
    it('renders nothing without text', () => {
        expect(mount(<ViewNotice />).html()).toBe(null);
        expect(mount(<ViewNotice text="" />).html()).toBe(null);
    });

    it('shows its text as a status notice and can be closed', () => {
        const wrapper = mount(<ViewNotice text="No textured model" />);
        expect(wrapper.find('.view-notice').text()).toMatch(/No textured model/);
        expect(wrapper.find('.view-notice').prop('role')).toBe('status');

        wrapper.find('button.close').simulate('click');
        expect(wrapper.find('.view-notice').exists()).toBe(false);
    });

    it('shows markup as text', () => {
        const wrapper = mount(<ViewNotice text={'<b>x</b>'} />);
        expect(wrapper.find('b').exists()).toBe(false);
        expect(wrapper.text()).toMatch(/<b>x<\/b>/);
    });
});
