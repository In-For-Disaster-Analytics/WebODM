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
});
