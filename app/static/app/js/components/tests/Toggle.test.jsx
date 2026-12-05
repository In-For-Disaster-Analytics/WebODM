import React from 'react';
import { mount } from 'enzyme';
import { Checkbox, ExpandButton } from '../Toggle';

describe('<Checkbox />', () => {
    it('renders without exploding', () => {
      const self = {
          state:{
              visible: true
          },
          setState: () => {}
      };

      const wrapper = mount(<Checkbox bind={[self, 'visible']}  />);
      expect(wrapper.exists()).toBe(true);
    })
});

describe('<ExpandButton />', () => {
    it('renders without exploding', () => {
      const self = {
          state:{
              visible: true
          },
          setState: () => {}
      };

      const wrapper = mount(<ExpandButton bind={[self, 'visible']}  />);
      expect(wrapper.exists()).toBe(true);
    })
});

describe('toggle accessible names (A11Y-3, WS2.2)', () => {
    const self = { state: { visible: true }, setState: () => {} };

    it('is a real button named by its label, with checkbox state for a Checkbox', () => {
      const b = mount(<Checkbox bind={[self, 'visible']} label="Show Orthophoto on the map" />).find('button');
      expect(b.prop('aria-label')).toBe('Show Orthophoto on the map');
      expect(b.prop('type')).toBe('button');
      expect(b.prop('role')).toBe('checkbox');
      expect(b.prop('aria-checked')).toBe(true);
    })

    it('reports aria-expanded on the expand toggle', () => {
      const open = mount(<ExpandButton bind={[self, 'visible']} label="Show options" />).find('button');
      expect(open.prop('aria-expanded')).toBe(true);
      const closed = mount(<ExpandButton bind={[{state: {visible: false}, setState: () => {}}, 'visible']} label="Show options" />).find('button');
      expect(closed.prop('aria-expanded')).toBe(false);
    })

    it('toggles on click, which is what Space and Enter do on a button', () => {
      const parent = { state: { visible: false }, setState: jest.fn() };
      mount(<Checkbox bind={[parent, 'visible']} label="x" />).find('button').simulate('click');
      expect(parent.setState).toHaveBeenCalledWith({visible: true});
    })

    it('keeps the plain link and adds no attributes without a label', () => {
      const a = mount(<ExpandButton bind={[self, 'visible']} />).find('a');
      expect(a.prop('aria-label')).toBeUndefined();
      expect(a.prop('role')).toBeUndefined();
    })
});
