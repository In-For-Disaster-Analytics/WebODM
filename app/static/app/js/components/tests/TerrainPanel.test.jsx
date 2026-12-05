import React from 'react';
import { mount } from 'enzyme';
import TerrainPanel from '../TerrainPanel';

const task = {id: 'abc', project: 1, epsg: 32614};
const noop = () => {};

window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => obj[k]);
describe('<TerrainPanel />', () => {
    beforeEach(() => { global.localStorage._dict = {}; });

    it('is disabled with a reason when the task is not georeferenced', () => {
        const wrapper = mount(<TerrainPanel task={{id: 'x', project: 1, epsg: null}} onShow={noop} onHide={noop} onStyleChange={noop} />);
        expect(wrapper.find('input.terrain-toggle').prop('disabled')).toBe(true);
        expect(wrapper.find('.terrain-status').text()).toContain('not georeferenced');
    });

    it('asks the server for the terrain only when switched on, and shows the controls', () => {
        const wrapper = mount(<TerrainPanel task={task} onShow={noop} onHide={noop} onStyleChange={noop} />);
        const fetch = jest.spyOn(wrapper.instance(), 'fetchTerrain').mockImplementation(() => {});
        expect(wrapper.find('.terrain-style').length).toBe(0);
        wrapper.find('input.terrain-toggle').simulate('change', {target: {checked: true}});
        expect(fetch).toHaveBeenCalledTimes(1);
        expect(wrapper.find('.terrain-style').length).toBe(1);
    });

    it('reports building, errors and the summary of a ready grid', () => {
        const wrapper = mount(<TerrainPanel task={task} onShow={noop} onHide={noop} onStyleChange={noop} />);
        wrapper.setState({show: true, status: 'building'});
        expect(wrapper.find('.terrain-status').text()).toContain('Building terrain');
        wrapper.setState({status: 'error', detail: 'No terrain is registered for this area'});
        expect(wrapper.find('.terrain-status.text-danger').text()).toContain('No terrain is registered');
        wrapper.setState({status: 'ready', stale: true, doc: {collection_ids: ['texas-terrain-1m'], items: [{id: 'travis'}], vertical: {}}});
        expect(wrapper.find('.terrain-status').text()).toContain('travis');
        expect(wrapper.find('.terrain-status').text()).toContain('out of date');
    });

    it('applies style changes and remembers them per task', () => {
        const onStyleChange = jest.fn();
        const wrapper = mount(<TerrainPanel task={task} onShow={noop} onHide={noop} onStyleChange={onStyleChange} />);
        wrapper.setState({show: true});
        wrapper.find('input.terrain-offset').simulate('change', {target: {value: '-120.5'}});
        expect(onStyleChange).toHaveBeenLastCalledWith({opacity: 0.7, wireframe: false, offset: -120.5});
        // the slider stays within its range while the number keeps the larger value
        expect(wrapper.find('input.terrain-offset-slider').prop('value')).toBe(-50);
        wrapper.find('input.terrain-wireframe').simulate('change', {target: {checked: true}});
        expect(JSON.parse(global.localStorage.getItem('terrain_style_abc'))).toEqual({opacity: 0.7, wireframe: true, offset: -120.5});

        const again = mount(<TerrainPanel task={task} onShow={noop} onHide={noop} onStyleChange={noop} />);
        expect(again.state('style').offset).toBe(-120.5);
    });

    it('hides the mesh and stops polling when switched off', () => {
        const onHide = jest.fn();
        const wrapper = mount(<TerrainPanel task={task} onShow={noop} onHide={onHide} onStyleChange={noop} />);
        jest.spyOn(wrapper.instance(), 'fetchTerrain').mockImplementation(() => {});
        wrapper.find('input.terrain-toggle').simulate('change', {target: {checked: true}});
        wrapper.setState({status: 'building'});
        wrapper.find('input.terrain-toggle').simulate('change', {target: {checked: false}});
        expect(onHide).toHaveBeenCalled();
        expect(wrapper.state('status')).toBe('idle');
    });

    it('explains what terrain is before it is switched on (view-13)', () => {
        const wrapper = mount(<TerrainPanel task={task} onShow={noop} onHide={noop} onStyleChange={noop} />);
        expect(wrapper.find('.terrain-explain').text()).toMatch(/elevation models/);
    });

    it('warns, but still offers the build, for a task outside the covered area (view-13)', () => {
        const wrapper = mount(<TerrainPanel task={{id: 'x', project: 1, epsg: 32618}} onShow={noop} onHide={noop} onStyleChange={noop} />);
        expect(wrapper.find('input.terrain-toggle').prop('disabled')).toBe(false);
        expect(wrapper.find('.terrain-hint').text()).toMatch(/zone 18N/);
        expect(wrapper.find('.terrain-hint').text()).toMatch(/still try/);
    });

    it('shows no hint inside the covered area', () => {
        const wrapper = mount(<TerrainPanel task={{id: 'x', project: 1, epsg: 32614}} onShow={noop} onHide={noop} onStyleChange={noop} />);
        expect(wrapper.find('.terrain-hint').exists()).toBe(false);
    });

    it('shows server failures in plain language (view-13)', () => {
        const wrapper = mount(<TerrainPanel task={task} onShow={noop} onHide={noop} onStyleChange={noop} />);
        wrapper.setState({show: true, status: 'error', detail: require('../../classes/TerrainMesh').plainTerrainError('No terrain is registered for this area')});
        expect(wrapper.find('.terrain-status.text-danger').text()).toMatch(/Texas only/);
    });
});
