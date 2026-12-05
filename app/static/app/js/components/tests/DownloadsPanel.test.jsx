import React from 'react';
import { mount } from 'enzyme';
import DownloadsPanel from '../DownloadsPanel';

const task = {id: 'abc', project: 3, status: 40, crop: null, available_assets: ['orthophoto.tif', 'all.zip'], options: []};

describe('<DownloadsPanel /> (view-9, #41)', () => {
  beforeEach(() => { global.fetch = jest.fn(() => Promise.resolve({ok: true, status: 206, headers: {get: h => h === 'Content-Range' ? 'bytes 0-0/1048576' : '1'}})); });

  it('is a button that opens a list, and reports its state', () => {
    const wrapper = mount(<DownloadsPanel task={task} canChange={true} />);
    const button = wrapper.find('button.downloads-button');
    expect(button.prop('aria-expanded')).toBe(false);
    expect(wrapper.find('.downloads-popover').exists()).toBe(false);
    button.simulate('click');
    expect(wrapper.find('button.downloads-button').prop('aria-expanded')).toBe(true);
    expect(wrapper.find('.downloads-popover').prop('role')).toBe('region');
  });

  it('lists produced outputs as links and the others as not produced, with a reason', () => {
    const wrapper = mount(<DownloadsPanel task={task} canChange={true} />);
    wrapper.find('button.downloads-button').simulate('click');
    const links = wrapper.find('a.downloads-item-row').map(a => a.prop('href'));
    expect(links).toContain('/api/projects/3/tasks/abc/download/orthophoto.tif');
    const missing = wrapper.find('li.downloads-item-missing');
    expect(missing.length).toBeGreaterThan(5);
    expect(missing.first().text()).toMatch(/Not produced/);
    expect(wrapper.find('.downloads-item-hint').map(h => h.text()).join(' ')).toMatch(/dsm/);
  });

  it('fills in sizes from one-byte range reads when opened', async () => {
    const wrapper = mount(<DownloadsPanel task={task} canChange={true} />);
    wrapper.find('button.downloads-button').simulate('click');
    await new Promise(r => setTimeout(r, 0));
    wrapper.update();
    expect(global.fetch).toHaveBeenCalledWith(expect.stringContaining('/download/orthophoto.tif'), expect.objectContaining({method: 'GET', headers: {Range: 'bytes=0-0'}}));
    expect(global.fetch).not.toHaveBeenCalledWith(expect.stringContaining('/download/all.zip'), expect.anything());
    expect(wrapper.find('.downloads-item-state').first().text()).toBe('1.0 MB');
  });

  it('hides the backup and, for a cropped task, the all-outputs ZIP without edit rights', () => {
    const wrapper = mount(<DownloadsPanel task={{...task, crop: {type: 'Polygon'}}} canChange={false} />);
    wrapper.find('button.downloads-button').simulate('click');
    expect(wrapper.find('.downloads-more').exists()).toBe(false);
    expect(wrapper.text()).not.toMatch(/Everything/);
    const editor = mount(<DownloadsPanel task={task} canChange={true} />);
    editor.find('button.downloads-button').simulate('click');
    expect(editor.find('.downloads-more a').prop('href')).toBe('/api/projects/3/tasks/abc/backup');
  });

  it('says outputs appear when the task has finished', () => {
    const wrapper = mount(<DownloadsPanel task={{...task, status: 20}} canChange={true} />);
    wrapper.find('button.downloads-button').simulate('click');
    expect(wrapper.find('.downloads-wait').text()).toMatch(/finished/);
  });

  it('closes on Esc', () => {
    const wrapper = mount(<DownloadsPanel task={task} canChange={true} />);
    wrapper.find('button.downloads-button').simulate('click');
    wrapper.find('.downloads-panel').simulate('keydown', {key: 'Escape'});
    expect(wrapper.find('.downloads-popover').exists()).toBe(false);
  });

  it('reads the full task when the map only knows a few of its fields', async () => {
    global.fetch = jest.fn(url => url.endsWith('/tasks/abc/') ?
      Promise.resolve({ok: true, json: () => Promise.resolve({...task, available_assets: ['dsm.tif']})}) :
      Promise.resolve({ok: true, headers: {get: () => '2048'}}));
    const partial = {id: 'abc', project: 3};
    const wrapper = mount(<DownloadsPanel task={partial} canChange={true} />);
    wrapper.find('button.downloads-button').simulate('click');
    expect(wrapper.find('.downloads-wait').text()).toMatch(/Loading/);
    await new Promise(r => setTimeout(r, 0));
    await new Promise(r => setTimeout(r, 0));
    wrapper.update();
    expect(wrapper.find('a.downloads-item-row').map(a => a.prop('href'))).toEqual(['/api/projects/3/tasks/abc/download/dsm.tif']);
    expect(wrapper.find('li.downloads-item-missing').length).toBeGreaterThan(5);
  });

  it('says so when the full task cannot be read', async () => {
    global.fetch = jest.fn(() => Promise.resolve({ok: false, status: 500}));
    const wrapper = mount(<DownloadsPanel task={{id: 'abc', project: 3}} canChange={true} />);
    wrapper.find('button.downloads-button').simulate('click');
    await new Promise(r => setTimeout(r, 0));
    await new Promise(r => setTimeout(r, 0));
    wrapper.update();
    expect(wrapper.find('.downloads-wait').text()).toMatch(/could not be loaded/);
  });
});
