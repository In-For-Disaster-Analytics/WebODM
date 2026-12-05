import React from 'react';
import { mount } from 'enzyme';
import LayersControlLayer from '../LayersControlLayer';

describe('<LayersControlLayer />', () => {
    it('renders without exploding', () => {
      const map = {
          hasLayer: () => true
      };
      const wrapper = mount(<LayersControlLayer layer={{}} map={map} />);
      expect(wrapper.exists()).toBe(true);
    })

    it('moves temporary overlays above and below project layers', () => {
      const meta = {
        name: 'Temporary tiles',
        temporary: true,
        stackPosition: 'above'
      };
      const layer = {
        [Symbol.for("meta")]: meta,
        setTemporaryStackPosition: jest.fn(position => {
          meta.stackPosition = position;
        }),
        getTemporaryStackPosition: () => meta.stackPosition
      };
      const map = {
          hasLayer: () => true
      };

      const wrapper = mount(<LayersControlLayer layer={layer} map={map} overlay={true} />);
      expect(wrapper.find('.temporary-stack-action').exists()).toBe(true);

      wrapper.find('.temporary-stack-action').simulate('click');

      expect(layer.setTemporaryStackPosition).toHaveBeenCalledWith('below');
      expect(wrapper.state('temporaryStackPosition')).toBe('below');
    })

    it('names its toggles and action links (A11Y-3)', () => {
      window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => obj[k]);
      const meta = { name: 'Orthophoto', raster: true };
      const layer = { [Symbol.for("meta")]: meta, [Symbol.for("tile-meta")]: {} };
      const map = { hasLayer: () => true };

      const wrapper = mount(<LayersControlLayer layer={layer} map={map} />);
      const names = wrapper.find('a').map(a => a.prop('aria-label')).concat(wrapper.find('button').map(b => b.prop('aria-label')));
      expect(names).toContain('Show Orthophoto on the map');
      expect(names).toContain('Show options for Orthophoto');
      expect(names).toContain('Side By Side');
    })

    const elevationLayer = (url, extra = {}) => {
      const meta = { name: 'Layer', raster: true, metaUrl: url, task: { project: 1, id: 'abc' } };
      const layer = { [Symbol.for("meta")]: meta, [Symbol.for("tile-meta")]: { color_maps: [], algorithms: [] }, ...extra };
      return mount(<LayersControlLayer layer={layer} map={{ hasLayer: () => true }} expanded={true} />);
    };

    it('exports raw data values first for the DSM and DTM (view-1)', () => {
      for (const asset of ['dsm', 'dtm']){
        const panel = elevationLayer(`/api/projects/1/tasks/abc/${asset}/metadata`).find('ExportAssetPanel');
        expect(panel.prop('exportFormats')[0]).toBe('gtiff');
        expect(panel.find('.btn-export').text()).toMatch(/GeoTIFF \(data values\)/);
        expect(panel.find('.dropdown-menu a').map(a => a.text().trim())).toContain('GeoTIFF (styled image)');
      }
    })

    it('keeps the upstream export order for a plain orthophoto (view-1)', () => {
      const panel = elevationLayer('/api/projects/1/tasks/abc/orthophoto/metadata').find('ExportAssetPanel');
      expect(panel.find('.btn-export').text()).toMatch(/GeoTIFF \(RGB\)/);
    })
});
