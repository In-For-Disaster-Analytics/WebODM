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

    it('shows again when its text changes after it was closed (WS2.2)', () => {
        const wrapper = mount(<ViewNotice text="First" />);
        wrapper.find('button.close').simulate('click');
        expect(wrapper.find('.view-notice').exists()).toBe(false);
        wrapper.setProps({text: 'Second'});
        wrapper.update();
        expect(wrapper.find('.view-notice').text()).toMatch(/Second/);
        wrapper.find('button.close').simulate('click');
        wrapper.setProps({text: 'Second'});
        wrapper.update();
        expect(wrapper.find('.view-notice').exists()).toBe(false);
    });
});
