import React from 'react';
import { shallow } from 'enzyme';
import $ from 'jquery';
import SharePopup from '../SharePopup';
const taskMock = require('../../tests/utils/MockLoader').load("task.json");

// A jQuery-style request that never resolves; records how it was chained.
const pendingRequest = () => {
  const req = {
    handlers: {},
    done(fn){ this.handlers.done = fn; return this; },
    fail(fn){ this.handlers.fail = fn; return this; },
    always(fn){ this.handlers.always = fn; return this; }
  };
  return req;
};

describe('<SharePopup />', () => {
  let ajax;
  beforeEach(() => {
    ajax = jest.spyOn($, 'ajax').mockImplementation(() => pendingRequest());
  });
  afterEach(() => ajax.mockRestore());

  it('renders without exploding', () => {
    const wrapper = shallow(<SharePopup task={taskMock} linksTarget="map" />);
    expect(wrapper.exists()).toBe(true);
  });

  it('does not change visibility when it opens', () => {
    shallow(<SharePopup task={{...taskMock, public: false}} linksTarget="map" />);
    expect(ajax).not.toHaveBeenCalled();
  });

  it('makes a private task public only when asked', () => {
    const wrapper = shallow(<SharePopup task={{...taskMock, public: false}} linksTarget="map" />);
    const create = wrapper.find('.share-private button');
    expect(create.text()).toContain('Create public link');
    create.simulate('click');
    expect(ajax).toHaveBeenCalledTimes(1);
    expect(ajax.mock.calls[0][0].type).toBe('PATCH');
    expect(JSON.parse(ajax.mock.calls[0][0].data)).toEqual({public: true});
  });

  it('shows an error when the request fails', () => {
    const wrapper = shallow(<SharePopup task={{...taskMock, public: false}} linksTarget="map" />);
    wrapper.find('.share-private button').simulate('click');
    const request = ajax.mock.results[0].value;
    request.handlers.fail();
    expect(wrapper.state('error')).not.toBe('');
  });

  it('hides the embed code for a public task', () => {
    const wrapper = shallow(<SharePopup task={{...taskMock, public: true}} linksTarget="map" />);
    expect(wrapper.find('.share-private').exists()).toBe(false);
    const embed = wrapper.find('.form-group').filterWhere(n => n.text().indexOf('HTML iframe') !== -1);
    expect(embed.hasClass('hide')).toBe(true);
  });

  it('puts the current view into the link', () => {
    const wrapper = shallow(<SharePopup task={{...taskMock, public: true}} linksTarget="map"
                                        queryParams={{t: 'orthophoto'}}
                                        getViewHash={() => '#map=17/30.10000/-97.50000'} />);
    expect(wrapper.find('ClipboardInput').first().prop('value')).toMatch(/\?t=orthophoto#map=17\/30\.10000\/-97\.50000$/);
  });

  it('leaves the view out of the embed code', () => {
    const wrapper = shallow(<SharePopup task={{...taskMock, public: true}} linksTarget="map"
                                        getViewHash={() => '#map=17/30.1/-97.5'} />);
    const embed = wrapper.find('ClipboardInput').filterWhere(n => n.prop('value').indexOf('<iframe') === 0);
    expect(embed.prop('value')).not.toContain('#map=');
  });

  it('keeps the link plain without a view', () => {
    const wrapper = shallow(<SharePopup task={{...taskMock, public: true}} linksTarget="map" />);
    expect(wrapper.find('ClipboardInput').first().prop('value')).not.toContain('#');
  });

  it('links to the CKAN record when the task has one', () => {
    const wrapper = shallow(<SharePopup task={{...taskMock, public: true, ckan_url: 'https://ckan.example/dataset/x'}} linksTarget="map" />);
    const link = wrapper.find('.share-ckan-link a');
    expect(link.prop('href')).toBe('https://ckan.example/dataset/x');
    expect(link.prop('rel')).toContain('noopener');
    expect(link.text()).toContain('Published dataset');
  });

  it('shows no CKAN link without a record, or for a link that is not a web address', () => {
    const none = shallow(<SharePopup task={{...taskMock, public: true, ckan_url: null}} linksTarget="map" />);
    expect(none.find('.share-ckan-link').exists()).toBe(false);
    const bad = shallow(<SharePopup task={{...taskMock, public: true, ckan_url: 'javascript:alert(1)'}} linksTarget="map" />);
    expect(bad.find('.share-ckan-link').exists()).toBe(false);
  });

  it('asks the task API for the CKAN record when the map gave only a few fields', () => {
    const { ckan_url, ...mapTask } = {...taskMock, public: true};
    const wrapper = shallow(<SharePopup task={mapTask} linksTarget="map" />);
    expect(ajax).toHaveBeenCalledTimes(1);
    expect(ajax.mock.calls[0][0].type.toUpperCase()).toBe('GET');
    expect(ajax.mock.calls[0][0].url).toBe(`/api/projects/${mapTask.project}/tasks/${mapTask.id}/`);
    expect(wrapper.find('.share-ckan-link').exists()).toBe(false);
    ajax.mock.results[0].value.handlers.done({ ckan_url: 'https://ckan.example/dataset/y' });
    wrapper.update();
    expect(wrapper.find('.share-ckan-link a').prop('href')).toBe('https://ckan.example/dataset/y');
  });

  it('asks nothing when the task already says whether it has a CKAN record', () => {
    shallow(<SharePopup task={{...taskMock, public: true, ckan_url: null}} linksTarget="map" />);
    expect(ajax).not.toHaveBeenCalled();
  });
});
