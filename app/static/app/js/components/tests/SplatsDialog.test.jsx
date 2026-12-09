import React from 'react';
import { mount } from 'enzyme';
import SplatsDialog from '../SplatsDialog';

const task = {id: 1, project: 1, available_assets: ['cameras.json', 'shots.geojson', 'georeferenced_model.laz'], images_count: 3, compacted: false};

describe('<SplatsDialog />', () => {
    it('renders without exploding', () => {
      const wrapper = mount(<SplatsDialog
        task={{id: 1, project: 1, available_assets: [], images_count: 3, compacted: false}}
        projectId={1}
        canEdit={true}
        onClose={() => {}}
      />);
      expect(wrapper.exists()).toBe(true);
    })
  
    it('hides Train on LS6 when the feature is unavailable', () => {
      const wrapper = mount(<SplatsDialog task={task} projectId={1} canEdit={true} onClose={() => {}} />);
      wrapper.setState({ls6: {enabled: false, run: null}, checkingShots: false});
      expect(wrapper.find('.ls6-training').length).toBe(0);
    });

    it('offers Train on LS6 when enabled and shows run progress', () => {
      const wrapper = mount(<SplatsDialog task={task} projectId={1} canEdit={true} onClose={() => {}} />);
      wrapper.setState({checkingShots: false, ls6: {enabled: true, run: null}});
      expect(wrapper.find('.splat-train-actions button.btn-primary').length).toBe(1);

      wrapper.setState({ls6: {enabled: true, run: {id: 'r', state: 'running', active: true, is_owner: true, error: ''}}});
      expect(wrapper.find('.ls6-status').text()).toContain('Training on LS6');
      expect(wrapper.find('.splat-train-actions button.btn-primary').prop('disabled')).toBe(true);
    });

    it('stops a training run only after an inline confirmation that names the elapsed time (view-4)', () => {
      global.$ = require('jquery');
      const realInterpolate = window.interpolate;
      window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
      const ajax = jest.spyOn(global.$, 'ajax').mockImplementation(() => global.$.Deferred().promise());
      try{
        const cancels = () => ajax.mock.calls.filter(c => /\/cancel$/.test(c[0].url) && c[0].type === 'POST');
        const wrapper = mount(<SplatsDialog task={task} projectId={1} canEdit={true} onClose={() => {}} />);
        const submitted = new Date(Date.now() - 95 * 60 * 1000).toISOString();
        wrapper.setState({checkingShots: false, ls6: {enabled: true,
          run: {id: 'r', state: 'running', active: true, is_owner: true, error: '', created_at: submitted}}});

        const stop = wrapper.find('button.splat-stop');
        expect(stop.text()).toBe('Stop training…');
        stop.simulate('click');
        expect(cancels().length).toBe(0);
        expect(wrapper.find('.splat-stop-confirm').text()).toMatch(/submitted about 1 h 35 min ago/);

        wrapper.find('button.splat-stop-no').simulate('click');
        expect(wrapper.find('.splat-stop-confirm').length).toBe(0);
        expect(cancels().length).toBe(0);

        wrapper.find('button.splat-stop').simulate('click');
        wrapper.find('button.splat-stop-yes').simulate('click');
        expect(cancels().length).toBe(1);
        expect(cancels()[0][0].url).toMatch(/runs\/r\/cancel$/);
      }finally{
        ajax.mockRestore();
        window.interpolate = realInterpolate;
      }
    });

    it('asks the owner to sign in again and hides actions from readers', () => {
      const wrapper = mount(<SplatsDialog task={task} projectId={1} canEdit={false} onClose={() => {}} />);
      wrapper.setState({checkingShots: false, signinUrl: '/api/oauth2/tapis/authorize/abc/',
        ls6: {enabled: true, run: {id: 'r', state: 'awaiting_signin', active: true, is_owner: true, error: ''}}});
      expect(wrapper.find('.ls6-training a').prop('href')).toContain('/api/oauth2/tapis/authorize/abc/');
      expect(wrapper.find('.ls6-training button').length).toBe(0);
    });

    it('tells a signed-out owner the model still imports, but progress waits for sign-in', () => {
      const wrapper = mount(<SplatsDialog task={task} projectId={1} canEdit={true} onClose={() => {}} />);
      wrapper.setState({checkingShots: false, signinUrl: '/api/oauth2/tapis/authorize/abc/',
        ls6: {enabled: true, run: {id: 'r', state: 'queued', active: true, is_owner: true, owner_signed_in: false, error: ''}}});
      const text = wrapper.find('.ls6-signin').text();
      expect(text).toContain('The model is still imported when training finishes');
      expect(text).not.toContain('cannot be followed or imported');
    });

    it('says an ended attempt has no worker output instead of waiting for it', () => {
      const wrapper = mount(<SplatsDialog task={task} projectId={1} canEdit={true} onClose={() => {}} />);
      const run = {id: 'r', state: 'failed', active: false, is_owner: true, backend: 'clusterodx', error: 'LS6 ended the GPU job', created_at: '2026-12-07T13:46:30Z'};
      wrapper.setState({checkingShots: false, ls6: {enabled: true, run, runs: [run]}, consoleOpen: true,
        consoleLines: [], consoleEof: false});
      expect(wrapper.find('.splat-console pre').text()).toBe('Waiting for worker output...');
      wrapper.setState({consoleEof: true});
      expect(wrapper.find('.splat-console pre').text()).toBe('This attempt has no worker output.');
    });

    it('offers a node size only when there is a choice, and names a non-default node in versions', () => {
      const small = {id: 'nodesplat-v1', label: 'Standard GPU node', queue: 'gpu-a100-small', cores_per_node: 16, memory_mb: 30720, max_minutes: 240, default: true};
      const large = {id: 'nodesplat-a100-node', label: 'Full A100 node', queue: 'gpu-a100', cores_per_node: 128, memory_mb: 245760, max_minutes: 240, default: false};
      const wrapper = mount(<SplatsDialog task={task} projectId={1} canEdit={true} onClose={() => {}} />);
      wrapper.setState({checkingShots: false, ls6: {enabled: true, run: null, node_sizes: [small]}});
      expect(wrapper.find('.splat-node-size').length).toBe(0);

      wrapper.setState({ls6: {enabled: true, run: null, node_sizes: [small, large]}});
      const select = wrapper.find('.splat-node-size select');
      expect(select.prop('value')).toBe('nodesplat-v1');
      expect(select.find('option').map(o => o.prop('value'))).toEqual(['nodesplat-v1', 'nodesplat-a100-node']);
      select.simulate('change', {target: {value: 'nodesplat-a100-node'}});
      expect(wrapper.state('nodeProfile')).toBe('nodesplat-a100-node');

      const instance = wrapper.instance();
      expect(instance.versionLabel({backend: 'clusterodx', settings: {num_iterations: 7000}, node_profile: 'nodesplat-a100-node'})).toContain('Full A100 node');
      expect(instance.versionLabel({backend: 'clusterodx', settings: {num_iterations: 7000}, node_profile: 'nodesplat-v1'})).not.toContain('Standard');
    });
  
  it('names the versions the next run removes before Train (view-5)', () => {
    global.$ = require('jquery');
    const realInterpolate = window.interpolate;
    window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
    jest.spyOn(global.$, 'ajax').mockImplementation(() => global.$.Deferred().promise());
    try{
      const wrapper = mount(<SplatsDialog task={task} projectId={1} canEdit={true} onClose={() => {}} />);
      const old = {id: 'old', state: 'ready', backend: 'direct_tapis', preset: 'fast', settings: {num_iterations: 1000}, created_at: '2026-01-02T03:04:05Z'};
      wrapper.setState({checkingShots: false, ls6: {enabled: true, keep_versions: 5, run: null, runs: [old], would_remove: ['old']}});
      expect(wrapper.find('.splat-retention-notice').text()).toMatch(/^Keeps the version shown in the 3D view and the 5 newest other trained versions.*This run removes .*1000 iterations/);
      wrapper.setState({ls6: {enabled: true, keep_versions: 5, run: null, runs: [old], would_remove: []}});
      expect(wrapper.find('.splat-retention-notice').text()).toMatch(/removes no versions\.$/);
    }finally{
      window.interpolate = realInterpolate;
    }
  });

  it('lets the user keep the shown version, and says what that run removes (WS1.7)', () => {
    global.$ = require('jquery');
    const realInterpolate = window.interpolate;
    window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
    const ajax = jest.spyOn(global.$, 'ajax').mockImplementation(() => global.$.Deferred().promise());
    try{
      const wrapper = mount(<SplatsDialog task={task} projectId={1} canEdit={true} onClose={() => {}} />);
      const old = {id: 'old', state: 'ready', backend: 'direct_tapis', preset: 'fast', settings: {num_iterations: 1000}, created_at: '2026-01-02T03:04:05Z'};
      const mid = {id: 'mid', state: 'ready', backend: 'direct_tapis', preset: 'best', settings: {num_iterations: 3000}, created_at: '2026-01-03T03:04:05Z'};
      const ls6 = {enabled: true, keep_versions: 5, run: null, runs: [mid, old], would_remove: ['old'], would_remove_kept_active: ['mid']};

      // No version shown yet: the new one is shown whatever the choice, so none is offered
      wrapper.setState({checkingShots: false, ls6: {...ls6, active_run_id: null}});
      expect(wrapper.find('.splat-make-active').exists()).toBe(false);
      expect(wrapper.find('.splat-retention-notice').text()).toContain('1000 iterations');

      wrapper.setState({ls6: {...ls6, active_run_id: 'old'}});
      const box = wrapper.find('.splat-make-active input');
      expect(box.prop('checked')).toBe(true);
      expect(wrapper.find('.splat-retention-notice').text()).toContain('1000 iterations');

      box.simulate('change', {target: {checked: false}});
      expect(wrapper.state('makeActive')).toBe(false);
      expect(wrapper.find('.splat-retention-notice').text()).toContain('3000 iterations');
      expect(wrapper.find('.splat-retention-notice').text()).not.toContain('1000 iterations');

      ajax.mockClear();
      wrapper.instance().handleTrainLs6();
      const post = ajax.mock.calls.map(c => c[0]).find(o => o.type === 'POST' && /\/runs$/.test(o.url));
      expect(post.data.make_active).toBe(0);

      wrapper.setState({makeActive: true});
      ajax.mockClear();
      wrapper.instance().handleTrainLs6();
      expect(ajax.mock.calls.map(c => c[0]).find(o => o.type === 'POST' && /\/runs$/.test(o.url)).data.make_active).toBe(1);
    }finally{
      window.interpolate = realInterpolate;
    }
  });
  describe('cost line before Train (WS2.5)', () => {
    const profiles = [
      {id: 'gpu-small', label: 'Small A100', queue: 'gpu-a100-small', cores_per_node: 32, memory_mb: 262144, max_minutes: 2880, default: true},
      {id: 'gpu-dev', label: 'Dev A100', queue: 'gpu-a100-dev', cores_per_node: 32, memory_mb: 262144, max_minutes: 120, default: false},
      {id: 'odd', label: 'Odd node', queue: 'mystery-queue', cores_per_node: 8, memory_mb: 16384, max_minutes: 600, default: false},
      {id: 'standard', label: 'Standard GPU node', queue: '', cores_per_node: 0, memory_mb: 0, max_minutes: 0, default: false},
    ];
    const open = () => {
      global.$ = require('jquery');
      jest.spyOn(global.$, 'ajax').mockImplementation(() => global.$.Deferred().promise());
      const wrapper = mount(<SplatsDialog task={task} projectId={1} canEdit={true} onClose={() => {}} />);
      wrapper.setState({checkingShots: false, ls6: {enabled: true, run: null, node_sizes: profiles}});
      return wrapper;
    };
    const realInterpolate = window.interpolate;
    beforeEach(() => {
      window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
    });
    afterEach(() => { window.interpolate = realInterpolate; jest.restoreAllMocks(); });

    it('shows node, limit and SU for the default node size', () => {
      const wrapper = open();
      expect(wrapper.find('.splat-cost-line').text()).toBe('Small A100 · ≤ 48 h · up to ~72.0 SU');
      expect(wrapper.find('.splat-cost-warning').exists()).toBe(false);
    });

    it('follows the chosen node size', () => {
      const wrapper = open();
      wrapper.setState({nodeProfile: 'gpu-dev', train: {...wrapper.state('train'), num_iterations: 1000}});
      expect(wrapper.find('.splat-cost-line').text()).toBe('Dev A100 · ≤ 2 h · up to ~6.0 SU');
    });

    it('leaves the SU part out when the queue has no known rate', () => {
      const wrapper = open();
      wrapper.setState({nodeProfile: 'odd'});
      expect(wrapper.find('.splat-cost-line').text()).toBe('Odd node · ≤ 10 h · rate unknown');
      wrapper.setState({nodeProfile: 'standard'});
      expect(wrapper.find('.splat-cost-line').text()).toBe('Standard GPU node · rate unknown');
    });

    it('warns when the estimate exceeds the node size time limit', () => {
      const wrapper = open();
      wrapper.setState({nodeProfile: 'gpu-dev', train: {...wrapper.state('train'), num_iterations: 30000, image_size: 3840}});
      expect(wrapper.find('.splat-cost-warning').text()).toContain('longer than the 2 h limit');
      wrapper.setState({train: {...wrapper.state('train'), num_iterations: 1000, image_size: 1920}});
      expect(wrapper.find('.splat-cost-warning').exists()).toBe(false);
    });
  });
});
