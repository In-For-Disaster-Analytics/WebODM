import React from 'react';
import { shallow } from 'enzyme';
import ExportAssetPanel from '../ExportAssetPanel';

const taskMock = require('../../tests/utils/MockLoader').load("task.json");

describe('<ExportAssetPanel />', () => {
  it('renders without exploding', () => {
    const wrapper = shallow(<ExportAssetPanel
        asset={"orthophoto"}
        task={taskMock} />);
    expect(wrapper.exists()).toBe(true);
  })

  it('renames formats with formatLabels and leaves the others alone (view-1)', () => {
    const wrapper = shallow(<ExportAssetPanel
        asset={"dsm"}
        task={taskMock}
        exportFormats={["gtiff", "gtiff-rgb", "jpg"]}
        formatLabels={{gtiff: "GeoTIFF (data values)", "gtiff-rgb": "GeoTIFF (styled image)"}} />);
    const labels = wrapper.find('.dropdown-menu a').map(a => a.text().trim());
    expect(labels).toEqual(["GeoTIFF (data values)", "GeoTIFF (styled image)", "JPEG (RGB)"]);
    expect(wrapper.find('.btn-export').text()).toMatch(/GeoTIFF \(data values\)/);
  })

  it('keeps upstream labels and order without formatLabels', () => {
    const wrapper = shallow(<ExportAssetPanel asset={"orthophoto"} task={taskMock} />);
    expect(wrapper.find('.btn-export').text()).toMatch(/GeoTIFF \(RGB\)/);
  })
});
