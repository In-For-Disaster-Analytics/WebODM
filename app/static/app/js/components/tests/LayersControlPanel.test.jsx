import React from 'react';
import { mount } from 'enzyme';
import LayersControlPanel from '../LayersControlPanel';

describe('<LayersControlPanel />', () => {
    it('renders without exploding', () => {
      const wrapper = mount(<LayersControlPanel onClose={() => {}} layers={[]} map={{}} />);
      expect(wrapper.exists()).toBe(true);
    })

    it('is a named region with a real close button, and Esc closes it (view-3)', () => {
      const onClose = jest.fn();
      const wrapper = mount(<LayersControlPanel onClose={onClose} layers={[]} map={{}} />);
      const panel = wrapper.find('.layers-control-panel');
      expect(panel.prop('role')).toBe('region');
      expect(panel.prop('aria-label')).toBe('Layers');
      const close = wrapper.find('button.close-button');
      expect(close.prop('aria-label')).toMatch(/Close/);
      close.simulate('click');
      expect(onClose).toHaveBeenCalledTimes(1);
      panel.simulate('keydown', {key: 'Escape'});
      expect(onClose).toHaveBeenCalledTimes(2);
      panel.simulate('keydown', {key: 'a'});
      expect(onClose).toHaveBeenCalledTimes(2);
    })

    it('moves focus to its first control on request', () => {
      const host = document.createElement('div');
      document.body.appendChild(host);
      const wrapper = mount(<LayersControlPanel onClose={() => {}} layers={[]} map={{}} />, {attachTo: host});
      wrapper.instance().focusFirst();
      expect(document.activeElement.className).toMatch(/close-button/);
      wrapper.detach();
      document.body.removeChild(host);
    })
});
