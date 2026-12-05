import React from 'react';
import { shallow } from 'enzyme';
import MapView from '../MapView';

describe('<MapView />', () => {
  it('renders without exploding', () => {
    const wrapper = shallow(<MapView mapItems={[{mapType: "orthophoto", tiles: ["/tiles.json"]}]} />);
    expect(wrapper.exists()).toBe(true);
  })

  const items = types => [{meta: {task: {}}, tiles: types.map(type => ({type, url: `/${type}/tiles.json`}))}];

  it('gives Surface and Terrain distinct icons and labels that are always visible (view-12)', () => {
    const wrapper = shallow(<MapView mapItems={items(['orthophoto', 'dsm', 'dtm'])} />);
    const buttons = wrapper.find('.map-type-selector button');
    const surface = buttons.filterWhere(b => b.key() === 'dsm');
    const terrain = buttons.filterWhere(b => b.key() === 'dtm');
    expect(surface.find('i').prop('className')).not.toEqual(terrain.find('i').prop('className'));
    expect(surface.text().trim()).toBe('Surface');
    expect(terrain.text().trim()).toBe('Terrain');
    expect(wrapper.find('.hidden-sm').exists() || wrapper.find('.hidden-xs').exists()).toBe(false);
  })

  it('shows a notice and falls back when the requested type is missing (view-8)', () => {
    window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => obj[k]);
    const wrapper = shallow(<MapView selectedMapType="dsm" mapItems={items(['orthophoto'])} />);
    expect(wrapper.state('selectedMapType')).toBe('orthophoto');
    expect(wrapper.find('ViewNotice').prop('text')).toBe('Surface is not available for this task, so Orthophoto is shown instead.');
  })

  it('shows no notice when the requested type exists or none was requested (view-8)', () => {
    const wrapper = shallow(<MapView selectedMapType="dsm" mapItems={items(['orthophoto', 'dsm'])} />);
    expect(wrapper.state('selectedMapType')).toBe('dsm');
    expect(wrapper.find('ViewNotice').prop('text')).toBe('');
    expect(shallow(<MapView mapItems={items(['orthophoto'])} />).find('ViewNotice').prop('text')).toBe('');
  })
});
