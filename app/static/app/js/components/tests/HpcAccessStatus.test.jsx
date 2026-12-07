import React from 'react';
import { mount } from 'enzyme';
import $ from 'jquery';
import HpcAccessStatus from '../../HpcAccessStatus';
import HpcAccess from '../../classes/HpcAccess';

const sys = (system_id, status, code = 'ok', detail = '') => ({ system_id, status, code, detail, checked_at: 't1' });
const overall = (systems, status, code = 'ok', checked_at = 't1') => ({
  ...systems[0], status, code, checked_at, systems, missing_systems: systems.filter(s => s.status === 'missing').map(s => s.system_id)
});
const READY = overall([sys('ls6', 'ready'), sys('cloud.data', 'ready')], 'ready');
const MISSING = overall([sys('ls6', 'missing', 'credential_missing'), sys('cloud.data', 'ready')], 'missing', 'credential_missing');

describe('<HpcAccessStatus />', () => {
  let statusDeferred, allocationsDeferred;

  beforeEach(() => {
    global.$ = $;
    window.$ = $;
    window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => obj[k]);
    statusDeferred = $.Deferred();
    allocationsDeferred = $.Deferred();
    jest.spyOn(HpcAccess, 'fetchStatus').mockReturnValue(statusDeferred.promise());
    jest.spyOn(HpcAccess, 'fetchAllocations').mockReturnValue(allocationsDeferred.promise());
    jest.spyOn(HpcAccess, 'createCredential');
  });

  afterEach(() => jest.restoreAllMocks());

  const render = () => mount(<HpcAccessStatus username="alice" />);

  it('shows the three rows as checking before the result arrives', () => {
    const wrapper = render();
    expect(wrapper.find('.hpc-access-row-checking').length).toBe(3);
    expect(wrapper.find('.hpc-access-check-again').prop('disabled')).toBe(true);
  });

  it('shows every row ready, with the username, systems and allocations', () => {
    const wrapper = render();
    statusDeferred.resolve(READY);
    allocationsDeferred.resolve({allocations: [{chargeCode: 'BCS26030', title: 'Flood study'}]});
    wrapper.update();
    expect(wrapper.find('.hpc-access-row-ready').length).toBe(3);
    const html = wrapper.html();
    expect(html).toMatch(/alice/);
    expect(html).toMatch(/ls6/);
    expect(html).toMatch(/cloud\.data/);
    expect(html).toMatch(/BCS26030/);
    expect(html).toMatch(/Flood study/);
    expect(html).toMatch(/Ready/);
    expect(wrapper.find('.hpc-access-setup').exists()).toBe(false);
  });

  it('offers setup when a system is missing; success shows the ready note', () => {
    const wrapper = render();
    statusDeferred.resolve(MISSING);
    allocationsDeferred.resolve({allocations: [{chargeCode: 'BCS26030'}]});
    wrapper.update();
    expect(wrapper.find('.hpc-access-row-action').length).toBe(1);
    expect(wrapper.html()).toMatch(/Needs action/);

    const createDeferred = $.Deferred();
    HpcAccess.createCredential.mockReturnValue(createDeferred.promise());
    wrapper.find('.hpc-access-setup').simulate('click');
    expect(HpcAccess.createCredential).toHaveBeenCalledTimes(1);
    createDeferred.resolve(READY);
    wrapper.update();
    expect(wrapper.find('.hpc-access-success').exists()).toBe(true);
    expect(wrapper.find('.hpc-access-setup').exists()).toBe(false);
  });

  it('shows a create failure with a retry that posts again', () => {
    const wrapper = render();
    statusDeferred.resolve(MISSING);
    allocationsDeferred.resolve({allocations: [{chargeCode: 'BCS26030'}]});
    const failed = $.Deferred();
    HpcAccess.createCredential.mockReturnValue(failed.promise());
    wrapper.update();
    wrapper.find('.hpc-access-setup').simulate('click');
    failed.reject({responseJSON: {code: 'create_failed', detail: 'nope'}});
    wrapper.update();
    expect(wrapper.find('.hpc-access-error').text()).toMatch(/nope/);

    const again = $.Deferred();
    HpcAccess.createCredential.mockReturnValue(again.promise());
    wrapper.find('.hpc-access-retry-setup').simulate('click');
    expect(HpcAccess.createCredential).toHaveBeenCalledTimes(2);
  });

  it('treats already_ready on create as success', () => {
    const wrapper = render();
    statusDeferred.resolve(MISSING);
    allocationsDeferred.resolve({allocations: [{chargeCode: 'X'}]});
    const failed = $.Deferred();
    HpcAccess.createCredential.mockReturnValue(failed.promise());
    wrapper.update();
    wrapper.find('.hpc-access-setup').simulate('click');
    failed.reject({responseJSON: {system_id: 'ls6', status: 'ready', code: 'already_ready'}});
    wrapper.update();
    expect(wrapper.find('.hpc-access-success').exists()).toBe(true);
  });

  it('explains an unknown result and offers no setup button', () => {
    const wrapper = render();
    statusDeferred.resolve(overall([sys('ls6', 'unknown', 'tapis_unreachable')], 'unknown', 'tapis_unreachable'));
    allocationsDeferred.resolve({allocations: []});
    wrapper.update();
    expect(wrapper.find('.hpc-access-row-unknown').length).toBe(1);
    expect(wrapper.html()).toMatch(/Could not reach TACC services/);
    expect(wrapper.find('.hpc-access-setup').exists()).toBe(false);
  });

  it('for a non-Tapis account shows only the sign-in row and never asks for allocations', () => {
    ['no_tapis_token', 'misconfigured', 'not_applicable'].forEach(code => {
      const d = $.Deferred();
      HpcAccess.fetchStatus.mockReturnValueOnce(d.promise());
      const wrapper = render();
      d.resolve(overall([sys('ls6', 'unknown', code)], 'unknown', code));
      wrapper.update();
      expect(wrapper.find('li.hpc-access-row').length).toBe(1);
      expect(wrapper.find('.hpc-access-row-unavailable').exists()).toBe(true);
      expect(wrapper.html()).toMatch(/does not use TACC sign-in/);
      expect(wrapper.html()).toMatch(/dso@tacc\.utexas\.edu/);
      expect(wrapper.find('.hpc-access-check-again').exists()).toBe(false);
    });
    expect(HpcAccess.fetchAllocations).not.toHaveBeenCalled();
  });

  it('says what to do when there are no allocations, and withholds the setup button', () => {
    const wrapper = render();
    statusDeferred.resolve(MISSING);
    allocationsDeferred.resolve({allocations: []});
    wrapper.update();
    expect(wrapper.html()).toMatch(/not on an active Lonestar6 allocation/);
    expect(wrapper.find('.hpc-access-setup').exists()).toBe(false);
    // UX-53: both the allocation row and the setup note send people to the DSO team
    expect(wrapper.find('a[href="mailto:dso@tacc.utexas.edu"]').length).toBe(2);
    expect(wrapper.text()).toMatch(/about collaborating/);
    expect(wrapper.text()).not.toMatch(/owner|BCS26030/);
  });

  it('marks a failed allocation lookup as could not check, and Retry looks again', () => {
    const wrapper = render();
    statusDeferred.resolve(READY);
    allocationsDeferred.reject({status: 502});
    wrapper.update();
    expect(wrapper.find('.hpc-access-row-unknown').length).toBe(1);

    const second = $.Deferred();
    HpcAccess.fetchAllocations.mockReturnValue(second.promise());
    wrapper.find('.hpc-access-retry-allocations').simulate('click');
    expect(HpcAccess.fetchAllocations).toHaveBeenCalledTimes(2);
    second.resolve({allocations: [{chargeCode: 'BCS26030'}]});
    wrapper.update();
    expect(wrapper.find('.hpc-access-row-ready').length).toBe(3);
  });

  it('Check again forces a refresh and shows the new result', () => {
    const wrapper = render();
    statusDeferred.resolve(MISSING);
    allocationsDeferred.resolve({allocations: [{chargeCode: 'X'}]});
    wrapper.update();

    const next = $.Deferred();
    HpcAccess.fetchStatus.mockReturnValue(next.promise());
    wrapper.find('.hpc-access-check-again').simulate('click');
    expect(HpcAccess.fetchStatus).toHaveBeenLastCalledWith({refresh: true});
    next.resolve({...READY, checked_at: 't2'});
    wrapper.update();
    expect(wrapper.find('.hpc-access-recent').exists()).toBe(false);
    expect(wrapper.find('.hpc-access-row-ready').length).toBe(3);
  });

  it('says it was checked recently when the refresh was not honoured', () => {
    const wrapper = render();
    statusDeferred.resolve(READY);
    allocationsDeferred.resolve({allocations: [{chargeCode: 'X'}]});
    wrapper.update();

    const next = $.Deferred();
    HpcAccess.fetchStatus.mockReturnValue(next.promise());
    wrapper.find('.hpc-access-check-again').simulate('click');
    next.resolve({...READY}); // same checked_at
    wrapper.update();
    expect(wrapper.find('.hpc-access-recent').text()).toMatch(/Checked a moment ago/);
    expect(wrapper.find('.hpc-access-row-ready').length).toBe(3);
  });

  it('keeps the current result and says so when Check again is throttled (429)', () => {
    const wrapper = render();
    statusDeferred.resolve(READY);
    allocationsDeferred.resolve({allocations: [{chargeCode: 'X'}]});
    wrapper.update();

    const next = $.Deferred();
    HpcAccess.fetchStatus.mockReturnValue(next.promise());
    wrapper.find('.hpc-access-check-again').simulate('click');
    next.reject({status: 429, statusText: 'error'});
    wrapper.update();
    expect(wrapper.find('.hpc-access-recent').exists()).toBe(true);
    expect(wrapper.find('.hpc-access-row-ready').length).toBe(3);
    expect(wrapper.find('.text-danger').exists()).toBe(false);
  });

  it('shows could-not-check, not a blank page, when the first request fails', () => {
    const wrapper = render();
    statusDeferred.reject({status: 500, statusText: 'error'});
    wrapper.update();
    expect(wrapper.find('.hpc-access-row-unknown').length).toBeGreaterThan(0);
    expect(wrapper.find('.hpc-access-setup').exists()).toBe(false);
  });

  it('lists the missing systems when the payload has no per-system entries', () => {
    const wrapper = render();
    statusDeferred.resolve({status: 'missing', code: 'missing_credentials', missing_systems: ['ls6', 'cloud.data']});
    allocationsDeferred.resolve({allocations: [{chargeCode: 'X'}]});
    wrapper.update();
    expect(wrapper.find('.hpc-access-system-action').length).toBe(2);
    expect(wrapper.find('.hpc-access-setup').exists()).toBe(true);
  });
});
