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

describe('toggle accessible names (A11Y-3)', () => {
    const self = { state: { visible: true }, setState: () => {} };

    it('names the link and reports its state when given a label', () => {
      const a = mount(<Checkbox bind={[self, 'visible']} label="Show Orthophoto on the map" />).find('a');
      expect(a.prop('aria-label')).toBe('Show Orthophoto on the map');
      expect(a.prop('role')).toBe('button');
      expect(a.prop('aria-pressed')).toBe(true);
    })

    it('adds no attributes without a label', () => {
      const a = mount(<ExpandButton bind={[self, 'visible']} />).find('a');
      expect(a.prop('aria-label')).toBeUndefined();
      expect(a.prop('role')).toBeUndefined();
    })
});
