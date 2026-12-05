import React from 'react';
import { shallow } from 'enzyme';
import $ from 'jquery';
import TaskWizard from '../TaskWizard';
import EditTaskForm from '../EditTaskForm';
import ComputePlanStep from '../ComputePlanStep';
import { OutputSelectStep, OutputOptionsStep } from '../OutputSteps';
import Storage from '../../classes/Storage';
import PRESETS, { preset, customPreset } from '../../tests/mocks/systemPresets';

// A node that advertises every option the system presets and the catalog use.
const optionNames = {};
PRESETS.forEach(p => p.options.forEach(o => optionNames[o.name] = true));
['skip-orthophoto', 'skip-3dmodel', 'skip-report', 'tiles', '3d-tiles', 'pc-classify', 'dtm', 'dsm', 'camera-lens', 'cog'].forEach(n => optionNames[n] = true);
const baseNodeOptions = Object.keys(optionNames).map(name => ({ name, type: 'string', value: '' }));
const tapisOptions = [
  { name: 'tapis-queue', type: 'enum', value: 'vm-small', domain: ['vm-small', 'normal', 'development'],
    defaultByImages: [{ maxImages: 200, value: 'vm-small' }, { maxImages: 1000, value: 'normal' }] },
  { name: 'tapis-allocation', type: 'enum', value: 'BCS26030', domain: ['BCS26030'] },
  { name: 'tapis-max-run-time', type: 'int', value: '60', domain: 'integer: 1 <= x <= 2880',
    defaultByImages: [{ maxImages: 200, value: '240' }, { maxImages: 1000, value: '360' }] },
  { name: 'tapis-node', type: 'int', value: '1', domain: 'integer: 1 <= x <= 4',
    defaultByImages: [{ maxImages: 200, value: '1' }, { maxImages: 1000, value: '2' }] }
];
const tapisNode = { key: 1, id: 1, label: 'ClusterODX (queue: 0)', enabled: true, max_images: null, options: baseNodeOptions.concat(tapisOptions) };
const localNode = { key: 2, id: 2, label: 'node-odm-1', enabled: true, max_images: null, options: baseNodeOptions };
const presets = [customPreset].concat(PRESETS);

const formState = (node, extra = {}) => Object.assign({
  selectedNode: node, selectedPreset: presets[1], presets, processingNodes: [tapisNode, localNode],
  editingPreset: false, availableOptions: node.options, formReady: true
}, extra);

const names = list => list.map(o => o.name);

describe('<TaskWizard />', () => {
  let allocationsDeferred;

  beforeEach(() => {
    global.$ = $;
    window.$ = $;
    global.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
    window.interpolate = global.interpolate;
    allocationsDeferred = $.Deferred();
    // Each click is a second apart unless a test pins the clock (see the double-click tests).
    let clock = 0;
    jest.spyOn(TaskWizard, 'now').mockImplementation(() => (clock += 1000));
    jest.spyOn($, 'getJSON').mockImplementation(url => {
      if (url.indexOf('/api/tas/allocations/') === 0) return allocationsDeferred.promise();
      return $.Deferred().promise();
    });
    global.localStorage._dict = {};
  });

  afterEach(() => {
    jest.restoreAllMocks();
    global.localStorage._dict = {};
  });

  const mountWizard = ({ node = tapisNode, imagesCount = 468, props = {}, state = formState(node) } = {}) => {
    const onSubmit = jest.fn();
    const wrapper = shallow(<TaskWizard imagesCount={imagesCount} onSubmit={onSubmit} {...props} />);
    const taskForm = {
      handleEditPreset: jest.fn(),
      handleDuplicateSavePreset: jest.fn(() => $.Deferred().resolve({ id: 9 })),
      saveLastPresetToStorage: jest.fn(),
      checkFilesCount: () => true,
      getTaskInfo: jest.fn(() => ({ name: 'Flight 1', selectedNode: node, options: [], tags: [] }))
    };
    wrapper.instance().taskForm = taskForm;
    wrapper.instance().handleFormStateChange(state);
    wrapper.update();
    return { wrapper, taskForm, onSubmit };
  };

  const formProps = wrapper => wrapper.find(EditTaskForm).props();

  describe('step 1 and defaults', () => {
    it('derives base and defaults from the Default preset once presets load', () => {
      const { wrapper } = mountWizard();
      expect(wrapper.state('ready')).toBe(true);
      expect(wrapper.state('selected')).toEqual(['orthophoto', 'dsm', 'dtm', 'point-cloud', 'model-3d', 'report']);
      expect(wrapper.state('choices')['pc-quality']).toBe('low');
      expect(wrapper.state('base').length).toBe(7);
      expect(wrapper.state('base')).toContainEqual({ name: 'pc-filter', value: 5 });
      expect(wrapper.state('baseRemovals')).toEqual([]);
      expect(wrapper.state('extras')).toEqual([]); // the pipeline settings are the base, not extras
      expect(wrapper.find('.wizard-steps li').map(li => li.text())).toEqual(['1Outputs', '2Options', '3Compute', '4Review']);
      expect(wrapper.find(OutputSelectStep).exists()).toBe(true);
    });

    it('does not mutate the Default preset, and ignores later changes to it', () => {
      const { wrapper } = mountWizard();
      const base = JSON.stringify(wrapper.state('base'));
      preset('Default').options.find(o => o.name === 'split').value = 1;
      wrapper.instance().handleFormStateChange(formState(tapisNode));
      expect(JSON.stringify(wrapper.state('base'))).toBe(base);
      preset('Default').options.find(o => o.name === 'split').value = 75;
    });

    it('Next is disabled until the form is ready and an output is ticked', () => {
      const { wrapper } = mountWizard({ state: formState(tapisNode, { formReady: false }) });
      expect(wrapper.find('.wizard-next').exists()).toBe(false);
      expect(wrapper.instance().canAdvance()).toBe(false);

      wrapper.instance().handleFormStateChange(formState(tapisNode));
      wrapper.update();
      expect(wrapper.find('.wizard-next').prop('disabled')).toBe(false);

      wrapper.setState({ selected: [] });
      expect(wrapper.find('.wizard-next').prop('disabled')).toBe(true);
    });

    it('keeps the form mounted with the wizard-owned props on every step, and hides the Tapis group', () => {
      const { wrapper } = mountWizard();
      expect(formProps(wrapper).presetDialogHiddenGroups).toEqual(['tapis']);
      expect(typeof formProps(wrapper).onOptionsEdited).toBe('function');
      expect(typeof formProps(wrapper).onStateChange).toBe('function');
      wrapper.setState({ step: 'options' });
      expect(wrapper.find(EditTaskForm).exists()).toBe(true);
      expect(wrapper.find(OutputOptionsStep).exists()).toBe(true);
      expect(wrapper.find('div.disabled').exists()).toBe(true);
    });

    it('an empty presets array calls onUnavailable exactly like a missing Default', () => {
      const warn = jest.spyOn(console, 'warn').mockImplementation(() => {});
      const onUnavailable = jest.fn();
      const before = shallow(<TaskWizard imagesCount={3} onSubmit={() => {}} onUnavailable={onUnavailable} />);
      before.instance().handleFormStateChange(formState(tapisNode, { presets: [], loadedPresets: false }));
      expect(onUnavailable).not.toHaveBeenCalled(); // not loaded yet: wait

      before.instance().handleFormStateChange(formState(tapisNode, { presets: [], loadedPresets: true }));
      expect(onUnavailable).toHaveBeenCalledTimes(1);
      expect(warn).toHaveBeenCalledTimes(1);
      expect(before.state('ready')).toBe(false);
    });

    it('falls back to the classic form (onUnavailable, one console.warn) when there is no system Default preset', () => {
      const warn = jest.spyOn(console, 'warn').mockImplementation(() => {});
      const onUnavailable = jest.fn();
      const withoutDefault = formState(tapisNode, { presets: presets.filter(p => p.name !== 'Default') });
      const { wrapper } = mountWizard({ props: { onUnavailable }, state: withoutDefault });
      expect(onUnavailable).toHaveBeenCalledTimes(1);
      expect(warn).toHaveBeenCalledTimes(1);
      expect(wrapper.state('ready')).toBe(false);
      expect(wrapper.find(OutputSelectStep).exists()).toBe(false);

      // later emissions do not warn again
      wrapper.instance().handleFormStateChange(withoutDefault);
      expect(warn).toHaveBeenCalledTimes(1);
    });
  });

  describe('options state', () => {
    it('passes the composed options to the form as optionsOverride (before the base is known it is an empty, controlled list)', () => {
      const shell = shallow(<TaskWizard imagesCount={10} onSubmit={() => {}} />);
      expect(formProps(shell).optionsOverride).toEqual([]);

      const { wrapper } = mountWizard({ node: localNode });
      const override = formProps(wrapper).optionsOverride;
      expect(names(override)).toEqual(expect.arrayContaining(['split', 'merge', 'dsm', 'dtm', 'pc-classify', 'pc-quality', 'mesh-size']));
      expect(names(override)).not.toContain('skip-orthophoto');

      wrapper.instance().handleToggleOutput('report', false);
      expect(formProps(wrapper).optionsOverride.map(o => o.name)).toContain('skip-report');
    });

    it('a new task starts with cloud-optimised GeoTIFFs on and the site\'s own setup answers', () => {
      const { wrapper } = mountWizard({ node: localNode });
      expect(wrapper.state('choices')).toMatchObject({ cog: 'cog', 'feature-quality': 'high', crop: '3', 'auto-boundary': 'on' });
      expect(formProps(wrapper).optionsOverride).toContainEqual({ name: 'cog', value: true });
      expect(names(wrapper.state('base'))).not.toEqual(expect.arrayContaining(['crop', 'feature-quality', 'min-num-features', 'auto-boundary']));
    });

    it('starting from a preset keeps cog on for a new task', () => {
      const { wrapper } = mountWizard({ node: localNode });
      wrapper.instance().handlePresetStart(preset('Fast Orthophoto'));
      expect(wrapper.state('choices').cog).toBe('cog');
    });

    it('a new task on a node without cog does not list cog as "not offered", and does not send it', () => {
      const bare = Object.assign({}, localNode, { options: localNode.options.filter(o => ['cog', 'camera-lens'].indexOf(o.name) === -1) });
      const { wrapper } = mountWizard({ node: bare });
      expect(names(formProps(wrapper).optionsOverride)).not.toContain('cog');
      wrapper.setState({ step: 'review' });
      wrapper.update();
      expect(wrapper.find('.review-unsupported').exists()).toBe(false);
    });

    it('a node that offers cog gets it on a new task, and a preset does not turn it on in an edit', () => {
      const { wrapper } = mountWizard({ node: localNode });
      expect(names(formProps(wrapper).optionsOverride)).toContain('cog');
    });

    it('the Options step offers the advanced editor and the options that will be sent', () => {
      const { wrapper } = mountWizard({ node: localNode });
      wrapper.setState({ step: 'options' });
      wrapper.update();
      const step = wrapper.find(OutputOptionsStep);
      expect(step.prop('onAdvanced')).toBe(wrapper.instance().handleAdjustOptions);
      expect(step.prop('options')).toEqual(wrapper.instance().composed().options);
      expect(step.prop('availableOptions')).toEqual(localNode.options);
    });

    it('hands what the form gets to getTaskInfo through optionsOverride', () => {
      const { wrapper } = mountWizard({ node: localNode });
      wrapper.instance().handleChoice('pc-quality', 'high');
      const props = formProps(wrapper);
      const form = shallow(<EditTaskForm optionsOverride={props.optionsOverride} />);
      form.setState({ namePlaceholder: 'x', loadedProcessingNodes: true, loadedPresets: true, processingNodes: [localNode], selectedNode: localNode, presets, selectedPreset: presets[1] });
      const options = form.instance().getTaskInfo().options;
      expect(options.find(o => o.name === 'pc-quality').value).toBe('high');
      expect(options.find(o => o.name === 'split').value).toBe(75);
    });

    it('ticking DTM ticks the point cloud with a notice; unticking a required output is refused', () => {
      const { wrapper } = mountWizard();
      wrapper.setState({ selected: ['orthophoto'] });
      wrapper.instance().handleToggleOutput('dtm', true);
      expect(wrapper.state('selected')).toEqual(['orthophoto', 'dtm', 'point-cloud']);
      expect(wrapper.state('notice')).toMatch(/Also ticked Point cloud/);

      wrapper.instance().handleToggleOutput('point-cloud', false);
      expect(wrapper.state('selected')).toEqual(['orthophoto', 'dtm', 'point-cloud']);
      expect(wrapper.state('refusal')).toEqual({ id: 'point-cloud', dependents: ['dtm'] });
      wrapper.update();
      expect(wrapper.find(OutputSelectStep).prop('refusal')).toEqual({ id: 'point-cloud', dependents: ['dtm'] });
    });

    it('the surface model resolution follows the orthophoto resolution until it is set separately', () => {
      const { wrapper } = mountWizard();
      wrapper.instance().handleChoice('orthophoto-resolution', '2');
      expect(wrapper.state('choices')['dsm-resolution']).toBe('2');
      wrapper.instance().handleChoice('dsm-resolution', '1');
      wrapper.instance().handleChoice('orthophoto-resolution', '5');
      expect(wrapper.state('choices')['dsm-resolution']).toBe('1');
    });

    it('"Start from a preset" inspects the preset into the checklist, choices and extras', () => {
      const { wrapper } = mountWizard();
      wrapper.find(OutputSelectStep).prop('onPresetStart')(preset('Field'));
      expect(wrapper.state('selected')).toEqual(['orthophoto', 'report']); // Point cloud unticked = Fast mode
      expect(names(wrapper.state('extras')).sort()).toEqual(['matcher-neighbors', 'sfm-algorithm']);
    });

    it('saving the advanced dialog inspects the saved options into state exactly once', () => {
      const { wrapper } = mountWizard({ node: localNode });
      const setState = jest.spyOn(wrapper.instance(), 'setState');
      const saved = [{ name: 'dsm', value: true }, { name: 'pc-quality', value: 'high' }, { name: 'min-num-features', value: '18000' }];
      formProps(wrapper).onOptionsEdited(saved);
      expect(setState).toHaveBeenCalledTimes(1);
      expect(wrapper.state('selected')).toEqual(expect.arrayContaining(['dsm', 'point-cloud']));
      expect(wrapper.state('choices')['pc-quality']).toBe('high');
      expect(wrapper.state('extras')).toEqual([{ name: 'min-num-features', value: '18000' }]);

      // the composed list now reflects them, and onStateChange never re-inspects
      wrapper.update();
      const override = formProps(wrapper).optionsOverride;
      expect(override.find(o => o.name === 'min-num-features').value).toBe('18000');
      const before = JSON.stringify(wrapper.state('extras'));
      wrapper.instance().handleFormStateChange(formState(localNode));
      expect(JSON.stringify(wrapper.state('extras'))).toBe(before);
    });
  });

  describe('advanced dialog edge cases', () => {
    it('Point cloud unticked is the only Fast mode: it writes fast-orthophoto and skip-3dmodel, ticking it back removes both', () => {
      const { wrapper } = mountWizard({ node: localNode });
      wrapper.setState({ selected: ['orthophoto', 'dsm', 'point-cloud'] });
      wrapper.instance().handleToggleOutput('point-cloud', false);
      const fast = formProps(wrapper).optionsOverride.map(o => o.name);
      expect(fast).toEqual(expect.arrayContaining(['fast-orthophoto', 'skip-3dmodel']));
      expect(fast).not.toContain('pc-quality');

      wrapper.instance().handleToggleOutput('point-cloud', true);
      const normal = formProps(wrapper).optionsOverride.map(o => o.name);
      expect(normal).not.toContain('fast-orthophoto');
      expect(normal).toContain('pc-quality');
    });

    it('keeps use-3dmesh from re-ticking an unticked 3D model; saving the dialog unchanged does not re-tick it', () => {
      const { wrapper } = mountWizard({ node: localNode });
      wrapper.find(OutputSelectStep).prop('onPresetStart')(preset('3D Model'));
      wrapper.instance().handleToggleOutput('model-3d', false);
      let options = formProps(wrapper).optionsOverride;
      expect(names(options)).not.toContain('use-3dmesh');
      expect(options).toContainEqual({ name: 'skip-3dmodel', value: true });

      formProps(wrapper).onOptionsEdited(options);
      expect(wrapper.state('selected')).not.toContain('model-3d');
      options = formProps(wrapper).optionsOverride;
      expect(names(options)).not.toContain('use-3dmesh');
    });

    it('honours a base option deleted in the dialog, lists it on review, and resets on "Start from a preset"', () => {
      const { wrapper } = mountWizard({ node: localNode });
      const composed = formProps(wrapper).optionsOverride;
      expect(names(composed)).toContain('split');
      formProps(wrapper).onOptionsEdited(composed.filter(o => o.name !== 'split' && o.name !== 'merge'));
      expect(wrapper.state('baseRemovals').sort()).toEqual(['merge', 'split']);
      const after = formProps(wrapper).optionsOverride;
      expect(names(after)).not.toContain('split');
      expect(names(after)).not.toContain('merge');
      expect(names(after)).toContain('crop');

      wrapper.setState({ step: 'review' });
      wrapper.update();
      expect(wrapper.find('.review-removed').text().split(', ').sort()).toEqual(['merge', 'split']);
      expect(wrapper.find('.review-pipeline').text()).not.toMatch(/split:|merge:/);

      wrapper.instance().handlePresetStart(preset('Fast Orthophoto'));
      expect(wrapper.state('baseRemovals')).toEqual([]);
      expect(names(formProps(wrapper).optionsOverride)).toContain('split');
    });

    it('merges the options the node lacks back into the saved list, so saving the dialog keeps them', () => {
      const node = Object.assign({}, localNode, { options: baseNodeOptions.filter(o => o.name !== 'tiles' && o.name !== 'split') });
      const { wrapper } = mountWizard({ node });
      wrapper.instance().handleToggleOutput('tiles', true);
      expect(wrapper.state('selected')).toContain('tiles');
      const given = formProps(wrapper).optionsOverride;
      expect(names(given)).not.toContain('tiles');

      formProps(wrapper).onOptionsEdited(given); // what the dialog hands back
      expect(wrapper.state('selected')).toContain('tiles');
      expect(wrapper.state('baseRemovals')).toEqual([]); // the unsupported base option split is not a removal
      wrapper.update();
      wrapper.setState({ step: 'review' });
      wrapper.update();
      expect(wrapper.find('.review-unsupported').text()).toMatch(/Tiles/);
      expect(wrapper.find('.review-unsupported').text()).toMatch(/Split into 75-image chunks/);
    });

    it('saved values win over the unsupported ones on a name clash', () => {
      const node = Object.assign({}, localNode, { options: baseNodeOptions.filter(o => o.name !== 'crop') });
      const { wrapper } = mountWizard({ node });
      wrapper.setState({ extras: [{ name: 'crop', value: 9 }] });
      formProps(wrapper).onOptionsEdited([{ name: 'crop', value: 4 }, { name: 'dsm', value: true }]);
      expect(wrapper.state('extras')).toContainEqual({ name: 'crop', value: 4 });
    });

    it('never shows DTM or the 3D model ticked without Point cloud after a preset, a dialog save or stored outputs', () => {
      const { wrapper } = mountWizard({ node: localNode });
      wrapper.find(OutputSelectStep).prop('onPresetStart')({ id: 90, name: 'Odd', options: [{ name: 'dtm', value: true }, { name: 'fast-orthophoto', value: true }] });
      expect(wrapper.state('selected')).toEqual(expect.arrayContaining(['dtm', 'point-cloud']));

      formProps(wrapper).onOptionsEdited([{ name: 'tiles', value: true }, { name: '3d-tiles', value: true }, { name: 'fast-orthophoto', value: true }]);
      expect(wrapper.state('selected')).toEqual(expect.arrayContaining(['tiles-3d', 'model-3d', 'point-cloud']));

      Storage.setItem('last_outputs', JSON.stringify({ selected: ['orthophoto', 'dtm'] }));
      expect(mountWizard().wrapper.state('selected')).toEqual(['orthophoto', 'dtm', 'point-cloud']);
    });
  });

  describe('last_outputs', () => {
    it('reads the last outputs on mount and ignores unknown ids', () => {
      Storage.setItem('last_outputs', JSON.stringify({
        selected: ['orthophoto', 'bogus', 'dsm'], choices: { 'pc-quality': 'ultra', bogus: 'x', 'mesh-detail': 'nope' }, imagery: 'camera'
      }));
      const { wrapper } = mountWizard();
      expect(wrapper.state('selected')).toEqual(['orthophoto', 'dsm']);
      expect(wrapper.state('choices')['pc-quality']).toBe('ultra');
      expect(wrapper.state('choices')['mesh-detail']).toBe('standard');
      expect(wrapper.state('choices').bogus).toBeUndefined();
      expect(wrapper.state('imagery')).toBe('camera');
    });

    it('survives garbage in storage', () => {
      Storage.setItem('last_outputs', '{not json');
      expect(mountWizard().wrapper.state('selected')).toContain('dtm');
      Storage.setItem('last_outputs', JSON.stringify({ selected: ['bogus'] }));
      expect(mountWizard().wrapper.state('selected')).toContain('dtm'); // nothing valid: defaults stay
    });

    it('writes the outputs on submit', () => {
      const { wrapper, onSubmit } = mountWizard({ node: localNode });
      wrapper.instance().handleChoice('pc-quality', 'medium');
      wrapper.instance().handleToggleOutput('report', false);
      wrapper.setState({ step: 'review' });
      wrapper.update();
      wrapper.find('.wizard-start').simulate('click');
      expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ name: 'Flight 1' }));
      const saved = JSON.parse(Storage.getItem('last_outputs'));
      expect(saved.selected).toEqual(['orthophoto', 'dsm', 'dtm', 'point-cloud', 'model-3d']);
      expect(saved.choices['pc-quality']).toBe('medium');
      expect(Storage.getItem('last_goal_id') == null).toBe(true);
    });
  });

  describe('no accidental starts (WS0.2)', () => {
    const toReview = wrapper => {
      allocationsDeferred.resolve({ allocations: [{ chargeCode: 'BCS26030' }], preferred: 'BCS26030' });
      wrapper.update();
      wrapper.find('.wizard-next').simulate('click');
      wrapper.find('.wizard-next').simulate('click');
      wrapper.find('.wizard-next').simulate('click');
      expect(wrapper.state('step')).toBe('review');
    };

    it('ignores the second click of a double-click on Next (setup-1)', () => {
      const { wrapper, onSubmit } = mountWizard();
      allocationsDeferred.resolve({ allocations: [{ chargeCode: 'BCS26030' }], preferred: 'BCS26030' });
      wrapper.update();
      wrapper.find('.wizard-next').simulate('click');
      wrapper.find('.wizard-next').simulate('click');
      expect(wrapper.state('step')).toBe('compute');

      // Two clicks 150 ms apart: the first changes the step, the second lands on Start.
      TaskWizard.now.mockReturnValue(50000);
      wrapper.find('.wizard-next').simulate('click');
      wrapper.update();
      expect(wrapper.state('step')).toBe('review');
      TaskWizard.now.mockReturnValue(50150);
      wrapper.find('.wizard-start').simulate('click');
      expect(onSubmit).not.toHaveBeenCalled();

      // A deliberate click after the pause starts the job.
      TaskWizard.now.mockReturnValue(51000);
      wrapper.find('.wizard-start').simulate('click');
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    it('a double-click on Next does not skip a step', () => {
      const { wrapper } = mountWizard();
      TaskWizard.now.mockReturnValue(50000);
      wrapper.find('.wizard-next').simulate('click');
      TaskWizard.now.mockReturnValue(50100);
      wrapper.find('.wizard-next').simulate('click');
      expect(wrapper.state('step')).toBe('options');
    });

    it('Start and Next are different elements', () => {
      const { wrapper } = mountWizard();
      expect(wrapper.find('.wizard-next').key()).toBe('next');
      toReview(wrapper);
      expect(wrapper.find('.wizard-start').key()).toBe('start');
    });

    it('shows Start only on Review', () => {
      const { wrapper } = mountWizard();
      expect(wrapper.find('.wizard-start').exists()).toBe(false);
      toReview(wrapper);
      expect(wrapper.find('.wizard-start').exists()).toBe(true);
      expect(wrapper.find('.wizard-next').exists()).toBe(false);
    });

    it('moves focus to the new step heading after a step change', () => {
      const { wrapper } = mountWizard();
      const focus = jest.fn();
      wrapper.instance().activeStepHeading = { focus };  // shallow rendering attaches no refs
      wrapper.find('.wizard-next').simulate('click');
      expect(wrapper.state('step')).toBe('options');
      expect(focus).toHaveBeenCalledTimes(1);
    });

    it('marks the current step for focus and assistive technology', () => {
      const { wrapper } = mountWizard();
      const active = wrapper.find('.wizard-steps li.active');
      expect(active.prop('aria-current')).toBe('step');
      expect(active.prop('tabIndex')).toBe(-1);
    });

    it('disables Start and says why when HPC access is missing (setup-4)', () => {
      const { wrapper, onSubmit } = mountWizard();
      toReview(wrapper);
      wrapper.instance().handleHpcStatus({ status: 'missing', code: 'missing_credentials', missing_systems: ['ls6'] });
      wrapper.update();
      expect(wrapper.find('.wizard-start').prop('disabled')).toBe(true);
      expect(wrapper.find('.wizard-hpc-missing').text()).toMatch(/Set up HPC access/);
      wrapper.find('.wizard-start').simulate('click');
      expect(onSubmit).not.toHaveBeenCalled();
    });

    it('asks before starting when HPC access could not be confirmed', () => {
      const { wrapper, onSubmit } = mountWizard();
      toReview(wrapper);
      wrapper.instance().handleHpcStatus({ status: 'unknown', code: 'tapis_unreachable' });
      wrapper.update();
      expect(wrapper.find('.wizard-start').prop('disabled')).toBe(false);
      const confirm = jest.spyOn(window, 'confirm').mockReturnValue(false);
      wrapper.find('.wizard-start').simulate('click');
      expect(confirm).toHaveBeenCalledTimes(1);
      expect(onSubmit).not.toHaveBeenCalled();
      confirm.mockReturnValue(true);
      wrapper.find('.wizard-start').simulate('click');
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    it('does not ask when the check does not apply to this account', () => {
      const { wrapper, onSubmit } = mountWizard();
      toReview(wrapper);
      wrapper.instance().handleHpcStatus({ status: 'unknown', code: 'no_tapis_token' });
      const confirm = jest.spyOn(window, 'confirm');
      wrapper.find('.wizard-start').simulate('click');
      expect(confirm).not.toHaveBeenCalled();
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    it('does not block a node that is not a Tapis node', () => {
      const { wrapper, onSubmit } = mountWizard({ node: localNode });
      wrapper.find('.wizard-next').simulate('click');
      wrapper.find('.wizard-next').simulate('click');
      expect(wrapper.state('step')).toBe('review');
      wrapper.instance().handleHpcStatus({ status: 'missing', code: 'missing_credentials' });
      wrapper.update();
      expect(wrapper.find('.wizard-start').prop('disabled')).toBe(false);
      wrapper.find('.wizard-start').simulate('click');
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });
  });

  describe('compute and review', () => {
    it('walks outputs -> options -> compute -> review and submits with the wizard-owned tapis values', () => {
      const { wrapper, taskForm, onSubmit } = mountWizard();
      allocationsDeferred.resolve({ allocations: [{ chargeCode: 'PT2050-DataX' }, { chargeCode: 'BCS26030', title: 'Open Drone Map Suite' }], preferred: 'BCS26030' });
      wrapper.update();
      expect(wrapper.state('allocation')).toBe('BCS26030');

      wrapper.find('.wizard-next').simulate('click');
      expect(wrapper.state('step')).toBe('options');
      wrapper.find('.wizard-next').simulate('click');
      expect(wrapper.state('step')).toBe('compute');
      expect(wrapper.find(ComputePlanStep).prop('allocation')).toBe('BCS26030');
      expect(formProps(wrapper).tapisOverrides).toEqual({ queue: 'normal', nodes: 2, maxMinutes: 360, allocation: 'BCS26030' });

      wrapper.find('.wizard-next').simulate('click');
      expect(wrapper.state('step')).toBe('review');
      expect(wrapper.find('.wizard-review').text()).toMatch(/normal queue, 2 node/);

      wrapper.find('.adjust-options').simulate('click');
      expect(taskForm.handleEditPreset).toHaveBeenCalled();

      wrapper.find('.wizard-start').simulate('click');
      expect(onSubmit).toHaveBeenCalledTimes(1);
      expect(taskForm.saveLastPresetToStorage).not.toHaveBeenCalled();
    });

    it('feeds the chosen quality to the compute plan: ultra on a small job escalates', () => {
      const { wrapper } = mountWizard({ imagesCount: 150 });
      expect(formProps(wrapper).tapisOverrides.queue).toBe('vm-small');
      wrapper.instance().handleChoice('pc-quality', 'ultra');
      expect(formProps(wrapper).tapisOverrides).toEqual(expect.objectContaining({ queue: 'development', nodes: 1, maxMinutes: 120 }));
    });

    it('skips the compute step for a node without allocation and sends no overrides', () => {
      const { wrapper } = mountWizard({ node: localNode });
      expect(wrapper.find('.wizard-steps li').map(li => li.text())).toEqual(['1Outputs', '2Options', '3Review']);
      expect(formProps(wrapper).tapisOverrides).toBeNull();
      expect(formProps(wrapper).presetDialogHiddenGroups).toEqual([]);
    });

    it('does not preselect an allocation the user must choose between and blocks on none', () => {
      const { wrapper } = mountWizard();
      allocationsDeferred.resolve({ allocations: [{ chargeCode: 'A' }, { chargeCode: 'B' }], preferred: 'BCS26030' });
      wrapper.update();
      expect(wrapper.state('allocation')).toBe('');
      wrapper.setState({ step: 'compute' });
      expect(wrapper.find('.wizard-next').prop('disabled')).toBe(true);
      wrapper.instance().handleComputeChange({ allocation: 'B' });
      wrapper.update();
      expect(wrapper.find('.wizard-next').prop('disabled')).toBe(false);

      allocationsDeferred = $.Deferred();
      const none = mountWizard();
      allocationsDeferred.resolve({ allocations: [], preferred: 'BCS26030' });
      none.wrapper.setState({ step: 'compute' });
      expect(none.wrapper.find('.wizard-next').prop('disabled')).toBe(true);
    });

    it('treats an allocation lookup failure as retryable', () => {
      const { wrapper } = mountWizard();
      allocationsDeferred.reject({ status: 503, statusText: 'error' });
      wrapper.setState({ step: 'compute' });
      wrapper.update();
      expect(wrapper.find(ComputePlanStep).prop('allocationsError')).toBe(true);
      allocationsDeferred = $.Deferred();
      wrapper.find(ComputePlanStep).prop('onRetryAllocations')();
      allocationsDeferred.resolve({ allocations: [{ chargeCode: 'BCS26030' }], preferred: 'BCS26030' });
      expect(wrapper.state('allocationsError')).toBe(false);
      expect(wrapper.state('allocation')).toBe('BCS26030');
    });

    it('review lists outputs with choices, pipeline settings, kept extras and what the node does not offer', () => {
      const limited = Object.assign({}, localNode, { options: baseNodeOptions.filter(o => o.name !== 'split' && o.name !== 'sm-cluster') });
      const { wrapper } = mountWizard({ node: limited });
      wrapper.find(OutputSelectStep).prop('onPresetStart')({ id: 77, name: 'Mine', options: preset('Default').options.concat([{ name: 'min-num-features', value: '18000' }]) });
      wrapper.setState({ step: 'review' });
      wrapper.update();
      const review = wrapper.find('.wizard-review');
      expect(review.find('.review-outputs').text()).toMatch(/Orthophoto \(map\) \(Standard \(5 cm\/px\)\)/);
      expect(review.find('.review-outputs').text()).toMatch(/Point cloud \(Low\)/);
      expect(review.find('.review-extras').text()).toBe('Min num features: 18000');
      expect(review.find('.review-pipeline').text()).toMatch(/Merge step: all/);
      expect(review.find('.review-pipeline').text()).not.toMatch(/split|sm-cluster|min-num-features|Min num features/i);
      expect(review.find('.review-unsupported').text()).toMatch(/Split into 75-image chunks/);
      expect(review.find('.review-unsupported').text()).not.toMatch(/sm-cluster/); // cluster internals stay hidden
    });

    it('lists the pipeline settings (base) when the defaults are untouched', () => {
      const { wrapper } = mountWizard({ node: localNode });
      wrapper.setState({ step: 'review' });
      wrapper.update();
      expect(wrapper.find('.review-pipeline').text()).toMatch(/Split into 75-image chunks/);
      expect(wrapper.find('.review-pipeline').text()).not.toMatch(/sm-cluster|max-concurrency|split:75/);
      expect(wrapper.find('.review-extras').exists()).toBe(false);
      expect(wrapper.find('.review-unsupported').exists()).toBe(false);
    });

    // WS2.1 (setup-6, setup-8, setup-10, deferred QA items)
    describe('wizard and versions (WS2.1)', () => {
      const toStep = (wrapper, step) => { wrapper.setState({ step }); wrapper.update(); };

      it('collapses the map, Name and Node after step 1 and shows one summary line instead (setup-6)', () => {
        const { wrapper } = mountWizard({ imagesCount: 120 });
        expect(wrapper.find('WizardSummary').exists()).toBe(false);
        expect(wrapper.find('div.wizard-collapsed').exists()).toBe(false);

        toStep(wrapper, 'options');
        expect(wrapper.find('div.wizard-collapsed').exists()).toBe(true);
        const summary = wrapper.find('WizardSummary');
        expect(summary.prop('name')).toBe('Flight 1');
        expect(summary.prop('imagesCount')).toBe(120);
        expect(summary.prop('nodeLabel')).toBe('ClusterODX');
        // the form (and the map in the step-one extras) stay mounted, only hidden
        expect(wrapper.find(EditTaskForm).exists()).toBe(true);

        toStep(wrapper, 'compute');
        expect(wrapper.find('WizardSummary').exists()).toBe(true);
        toStep(wrapper, 'review');
        expect(wrapper.find('WizardSummary').exists()).toBe(false); // Review lists the same facts
      });

      it('Change on the summary goes back to the first step, and the map is told to resize', () => {
        const { wrapper } = mountWizard();
        toStep(wrapper, 'options');
        const resize = jest.fn();
        window.addEventListener('resize', resize);
        wrapper.find('WizardSummary').prop('onChange')();
        wrapper.update();
        expect(wrapper.state('step')).toBe('outputs');
        expect(wrapper.find('div.wizard-collapsed').exists()).toBe(false);
        expect(resize).toHaveBeenCalled();
        window.removeEventListener('resize', resize);
      });

      it('says why Next is off on the Compute step, and the reason goes away with a choice (setup-10)', () => {
        const { wrapper } = mountWizard();
        allocationsDeferred.resolve({ allocations: [{ chargeCode: 'A' }, { chargeCode: 'B' }], preferred: '' });
        toStep(wrapper, 'compute');
        expect(wrapper.find('.wizard-next').prop('disabled')).toBe(true);
        expect(wrapper.find('.wizard-blocked').text()).toBe('Choose a TACC allocation to continue.');
        wrapper.instance().handleComputeChange({ allocation: 'B' });
        wrapper.update();
        expect(wrapper.find('.wizard-blocked').exists()).toBe(false);
      });

      it('says why Next is off when no output is ticked, and when no allocation exists', () => {
        const { wrapper } = mountWizard();
        wrapper.setState({ selected: [] });
        expect(wrapper.find('.wizard-blocked').text()).toMatch(/at least one output/);

        allocationsDeferred = $.Deferred();
        const none = mountWizard();
        allocationsDeferred.resolve({ allocations: [], preferred: '' });
        toStep(none.wrapper, 'compute');
        expect(none.wrapper.find('.wizard-blocked').text()).toMatch(/no active TACC allocation/);
      });

      it('shows the allocation on Review under the Compute step\'s label, and the cluster concurrency', () => {
        const { wrapper } = mountWizard();
        allocationsDeferred.resolve({ allocations: [{ chargeCode: 'BCS26030', title: 'Open Drone Map Suite' }], preferred: 'BCS26030' });
        wrapper.setState({ extras: [{ name: 'max-concurrency', value: 4 }] });
        toStep(wrapper, 'review');
        expect(wrapper.find('.review-allocation').text()).toBe('Open Drone Map Suite (BCS26030)');
        expect(wrapper.find('.review-concurrency').text()).toBe('4');
        expect(wrapper.find('.wizard-review').text()).not.toMatch(/ on BCS26030/);
        expect(wrapper.find('.wizard-review').text()).not.toMatch(/TAS /);
      });

      it('says Review has no allocation yet when none is chosen, and shows no concurrency row without one', () => {
        const { wrapper } = mountWizard();
        allocationsDeferred.resolve({ allocations: [{ chargeCode: 'A' }, { chargeCode: 'B' }], preferred: '' });
        wrapper.setState({ extras: [], base: [] });
        toStep(wrapper, 'review');
        expect(wrapper.find('.review-allocation').text()).toBe('Not chosen yet');
        expect(wrapper.find('.review-concurrency').exists()).toBe(false);
      });

      it('tells a new task to keep the tab open until the upload finishes (setup-8)', () => {
        const { wrapper } = mountWizard();
        toStep(wrapper, 'review');
        expect(wrapper.find('.wizard-upload-note').text()).toMatch(/Keep this tab open until the upload finishes/);
      });

      it('leaves its Loading state when the host reports that creating the task failed (setup-8)', () => {
        const created = $.Deferred();
        const { wrapper, onSubmit } = mountWizard();
        onSubmit.mockReturnValue(created.promise());
        toStep(wrapper, 'review');
        wrapper.find('.wizard-start').simulate('click');
        expect(wrapper.state('loading')).toBe(true);
        created.reject();
        expect(wrapper.state('loading')).toBe(false);
        wrapper.update();
        expect(wrapper.find('.wizard-start').exists()).toBe(true);
        expect(wrapper.state('selected').length).toBeGreaterThan(0); // the choices are still there
      });

      it('stays busy when the host answers with a request that succeeds', () => {
        const created = $.Deferred();
        const { wrapper, onSubmit } = mountWizard();
        onSubmit.mockReturnValue(created.promise());
        toStep(wrapper, 'review');
        wrapper.find('.wizard-start').simulate('click');
        created.resolve({});
        expect(wrapper.state('loading')).toBe(true);
      });
    });

    it('Save as preset calls the form on the controlled options', () => {
      const { wrapper, taskForm } = mountWizard();
      wrapper.setState({ step: 'review' });
      wrapper.update();
      const prompt = jest.spyOn(window, 'prompt').mockImplementation(() => '  Field flights ');
      wrapper.find('.save-preset').simulate('click');
      expect(prompt).toHaveBeenCalledWith('Preset name', 'My Preset');
      expect(taskForm.handleDuplicateSavePreset).toHaveBeenCalledTimes(1);
      expect(taskForm.handleDuplicateSavePreset).toHaveBeenCalledWith('Field flights');
      expect(wrapper.state('presetSaved')).toBe(true);
    });

    it('Save as preset does nothing when the name prompt is cancelled or left empty', () => {
      const { wrapper, taskForm } = mountWizard();
      wrapper.setState({ step: 'review' });
      wrapper.update();
      const prompt = jest.spyOn(window, 'prompt');
      [null, '', '   '].forEach(answer => {
        prompt.mockImplementation(() => answer);
        wrapper.find('.save-preset').simulate('click');
      });
      expect(taskForm.handleDuplicateSavePreset).not.toHaveBeenCalled();
      expect(wrapper.state('presetSaved')).toBe(false);
    });

    it('keeps the form editable while the option editor is open on a later step', () => {
      const { wrapper } = mountWizard();
      wrapper.setState({ step: 'review' });
      expect(wrapper.instance().formWrapperClass()).toBe('disabled wizard-collapsed');
      wrapper.instance().handleFormStateChange(formState(tapisNode, { editingPreset: true }));
      expect(wrapper.instance().formWrapperClass()).toBe('');
    });
  });

  it('renders the host extras in their slots and reports state changes to the host', () => {
    const onChange = jest.fn();
    const stepOneExtras = slot => <div key={slot} className={'slot-' + slot}>{slot}</div>;
    const { wrapper } = mountWizard({ props: { stepOneExtras, onChange } });
    expect(wrapper.find('.slot-top').exists()).toBe(true);
    expect(wrapper.find('.slot-bottom').exists()).toBe(true);
    expect(onChange).toHaveBeenCalled();
    wrapper.setState({ step: 'options' });
    expect(wrapper.find('.slot-top').exists()).toBe(true);
    expect(wrapper.find('.slot-bottom').exists()).toBe(false);
  });

  describe('edit mode', () => {
    const STAGES = ['dataset', 'opensfm', 'openmvs', 'odm_filterpoints', 'odm_meshing', 'mvs_texturing', 'odm_georeferencing', 'odm_dem', 'odm_orthophoto', 'odm_report', 'odm_postprocess'];
    const RESUMABLE = { resumable: true, reason: null, expires_at: '2026-12-01T00:00:00Z', stages_completed: STAGES, engine_version: '1.0.18', checkpoint_bytes: 1, split: false, resumable_classes: [] };
    const nodeWithForeign = Object.assign({}, tapisNode, { options: tapisNode.options.concat([{ name: 'min-num-features', type: 'int', value: '' }]) });

    const makeTask = (extra = {}) => Object.assign({
      id: 'abc', project: 4, status: 40, processing_node: 1, import_url: '', compacted: false, images_count: 468,
      available_assets: ['orthophoto.tif'], can_rerun_from: STAGES.slice(),
      options: [
        { name: 'dsm', value: true }, { name: 'dtm', value: true }, { name: 'pc-classify', value: true },
        { name: 'skip-3dmodel', value: true }, { name: 'min-num-features', value: 8000 },
        { name: 'tapis-queue', value: 'normal' }, { name: 'tapis-node', value: '2' }, { name: 'tapis-max-run-time', value: '480' },
        { name: 'tapis-allocation', value: 'BCS26030' }, { name: 'rerun-from', value: 'odm_report' }
      ]
    }, extra);

    let resumeDeferred;
    let getJSONCalls;

    beforeEach(() => {
      resumeDeferred = $.Deferred();
      getJSONCalls = [];
      $.getJSON.mockImplementation(url => {
        getJSONCalls.push(url);
        if (url.indexOf('/resume/') !== -1) return resumeDeferred.promise();
        if (url.indexOf('/api/tas/allocations/') === 0) return allocationsDeferred.promise();
        return $.Deferred().promise();
      });
    });

    const mountEdit = ({ task = makeTask(), resume = RESUMABLE, node = nodeWithForeign, props = {} } = {}) => {
      const mounted = mountWizard({ node, imagesCount: task.images_count, props: Object.assign({ mode: 'edit', task }, props), state: formState(node) });
      // shallow mounting runs componentDidMount before the form is attached, as in the app
      if (resume) resumeDeferred.resolve(resume);
      mounted.wrapper.update();
      return mounted;
    };

    const lines = wrapper => wrapper.find('.restart-advice li').map(li => li.text().trim());
    const toReview = wrapper => { wrapper.setState({ step: 'review' }); wrapper.update(); };

    it('starts from the inspected task options with an empty base, stripping rerun-from and tapis-*', () => {
      const onUnavailable = jest.fn();
      const { wrapper } = mountEdit({ props: { onUnavailable } });
      expect(onUnavailable).not.toHaveBeenCalled();
      expect(wrapper.state('ready')).toBe(true);
      expect(wrapper.state('base')).toEqual([]);
      expect(wrapper.state('selected')).toEqual(['orthophoto', 'dsm', 'dtm', 'point-cloud', 'report']);
      expect(wrapper.state('extras')).toEqual([{ name: 'min-num-features', value: 8000 }]);
      expect(wrapper.find(OutputSelectStep).exists()).toBe(true);
      expect(formProps(wrapper).task.id).toBe('abc');
    });

    it('edit mode ignores a Save that follows a step change too closely (setup-1)', () => {
      const { wrapper, onSubmit } = mountEdit();
      TaskWizard.now.mockReturnValue(50000);
      wrapper.instance().goToStep('options');
      TaskWizard.now.mockReturnValue(50100);
      wrapper.instance().handleEditSubmit(null)();
      expect(onSubmit).not.toHaveBeenCalled();
      TaskWizard.now.mockReturnValue(51000);
      wrapper.instance().handleEditSubmit(null)();
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    it('edit mode ignores the stored last outputs and needs no Default preset', () => {
      Storage.setItem('last_outputs', JSON.stringify({ selected: ['orthophoto'], choices: {}, imagery: '' }));
      const withoutDefault = formState(nodeWithForeign, { presets: [], loadedPresets: true });
      const { wrapper } = mountEdit({ node: nodeWithForeign, props: {} });
      expect(wrapper.state('selected')).toContain('dtm');
      const task = makeTask();
      const bare = shallow(<TaskWizard mode="edit" task={task} imagesCount={468} onSubmit={() => {}} />);
      bare.instance().handleFormStateChange(withoutDefault);
      expect(bare.state('ready')).toBe(true);
    });

    it('the composed options are the task options plus extras, with no base injected', () => {
      const { wrapper } = mountEdit();
      const composed = wrapper.instance().composed().options;
      expect(composed).toContainEqual({ name: 'min-num-features', value: 8000 });
      expect(composed).toContainEqual({ name: 'dsm', value: true });
      ['split', 'pc-filter', 'use-3dmesh', 'rerun-from'].forEach(n => expect(names(composed)).not.toContain(n));
      expect(formProps(wrapper).optionsOverride).toEqual(composed);
    });

    it('an edit does not gain cog, and the setup answers it writes are not reported as changes', () => {
      const { wrapper } = mountEdit();
      expect(wrapper.state('choices').cog).toBe('standard');
      expect(names(wrapper.instance().composed().options)).not.toContain('cog');
      const changed = names(wrapper.instance().changes().changed);
      ['camera-lens', 'feature-quality', 'crop', 'auto-boundary', 'cog'].forEach(n => expect(changed).not.toContain(n));
    });

    it('an old task saved without any setup option has no changes and gets no restart advice until something is edited', () => {
      const { wrapper } = mountEdit({ task: makeTask({ options: [{ name: 'dsm', value: true }, { name: 'pc-classify', value: true }, { name: 'dtm', value: true }, { name: 'skip-3dmodel', value: true }] }) });
      expect(wrapper.instance().changes()).toEqual({ changed: [], removedOutputs: [] });
      wrapper.instance().handleChoice('feature-quality', 'ultra');
      expect(names(wrapper.instance().changes().changed)).toEqual(['feature-quality']);
    });

    it('starting from a preset in an edit does not switch cog on', () => {
      const { wrapper } = mountEdit();
      wrapper.instance().handlePresetStart(preset('Fast Orthophoto'));
      expect(wrapper.state('choices').cog).toBe('standard');
    });

    it('the name, tags and node fields come from the form (task prop), still on step 1', () => {
      const { wrapper } = mountEdit();
      expect(wrapper.find(OutputSelectStep).exists()).toBe(true);
      expect(wrapper.find('div.disabled').exists()).toBe(false);
    });

    it('fetches the resume lookup once on mount, only for a restartable task', () => {
      mountEdit();
      expect(getJSONCalls.filter(u => u === '/api/projects/4/tasks/abc/resume/').length).toBe(1);

      getJSONCalls = [];
      mountEdit({ task: makeTask({ compacted: true }), resume: null });
      expect(getJSONCalls.filter(u => u.indexOf('/resume/') !== -1).length).toBe(0);
    });

    it('no option changes: Save only, no advice', () => {
      const { wrapper } = mountEdit();
      wrapper.setState({ runMode: 'replace' });
      toReview(wrapper);
      expect(wrapper.find('.wizard-save').hasClass('btn-primary')).toBe(true);
      expect(wrapper.find('.wizard-restart-action').exists()).toBe(false);
      expect(lines(wrapper)).toEqual([]);
      expect(wrapper.instance().changes()).toEqual({ changed: [], removedOutputs: [] });
    });

    it('adding 3D model, resumable, replace: Save and restart from Meshing', () => {
      const { wrapper } = mountEdit();
      wrapper.setState({ runMode: 'replace' });
      wrapper.instance().handleToggleOutput('model-3d', true);
      toReview(wrapper);
      expect(wrapper.instance().changes().changed.map(o => o.name).sort()).toEqual(['mesh-octree-depth', 'mesh-size', 'skip-3dmodel']);
      expect(wrapper.find('.wizard-restart-action').text()).toMatch(/Save and restart from Meshing/);
      expect(lines(wrapper)[0]).toBe('Only Meshing and later stages need to re-run.');
      expect(lines(wrapper).join(' ')).toMatch(/checkpoint is valid until/);
    });

    it('the same change as a new version: Save and run as new version', () => {
      const { wrapper } = mountEdit();
      expect(wrapper.state('runMode')).toBe('version');
      wrapper.instance().handleToggleOutput('model-3d', true);
      toReview(wrapper);
      expect(wrapper.find('.wizard-restart-action').text()).toMatch(/Save and run as new version/);
      expect(wrapper.find('input.run-mode-version').prop('checked')).toBe(true);
    });

    it('run mode defaults to new version with assets, replace without', () => {
      expect(mountEdit().wrapper.state('runMode')).toBe('version');
      expect(mountEdit({ task: makeTask({ available_assets: [] }) }).wrapper.state('runMode')).toBe('replace');
    });

    it('is not resumable: a full restart with the reason, never "Resumable"', () => {
      const { wrapper } = mountEdit({ resume: { resumable: false, reason: 'expired', split: false } });
      wrapper.setState({ runMode: 'replace' });
      wrapper.instance().handleToggleOutput('model-3d', true);
      toReview(wrapper);
      expect(wrapper.find('.wizard-restart-action').text()).toMatch(/Save and restart from the beginning/);
      expect(lines(wrapper).join(' ')).toMatch(/Full run: its checkpoint has expired/);
      expect(wrapper.text()).not.toMatch(/esumable/);
    });

    it('while the lookup runs there is no restart action, only a note', () => {
      const { wrapper } = mountEdit({ resume: null });
      wrapper.setState({ runMode: 'replace' });
      wrapper.instance().handleToggleOutput('model-3d', true);
      toReview(wrapper);
      expect(wrapper.find('.wizard-restart-action').exists()).toBe(false);
      expect(lines(wrapper)[0]).toMatch(/Checking whether this task can resume/);
    });

    it('a failed lookup falls back to a full run', () => {
      const { wrapper } = mountEdit({ resume: null });
      resumeDeferred.reject({ status: 500 });
      wrapper.setState({ runMode: 'replace' });
      wrapper.instance().handleToggleOutput('model-3d', true);
      toReview(wrapper);
      expect(lines(wrapper).join(' ')).toMatch(/Full run: the resume check failed/);
    });

    it('removing DSM: Save only, with the assets note', () => {
      const { wrapper } = mountEdit();
      wrapper.setState({ runMode: 'replace' });
      wrapper.instance().handleToggleOutput('dsm', false);
      toReview(wrapper);
      expect(wrapper.find('.wizard-restart-action').exists()).toBe(false);
      expect(wrapper.find('.wizard-save').hasClass('btn-primary')).toBe(true);
      expect(lines(wrapper)[0]).toMatch(/Existing files for Surface model .* are not deleted/);
    });

    it('a changed option with no stage: Save only and "restart from the beginning"', () => {
      const { wrapper } = mountEdit();
      wrapper.setState({ runMode: 'replace', extras: [{ name: 'min-num-features', value: 8000 }, { name: 'max-concurrency', value: 4 }] });
      toReview(wrapper);
      expect(wrapper.find('.wizard-restart-action').exists()).toBe(false);
      expect(lines(wrapper)).toEqual(['Restart from the beginning to apply these changes.']);
    });

    it('FAILED task: the partial restart comes with the safety note', () => {
      const { wrapper } = mountEdit({ task: makeTask({ status: 30 }) });
      wrapper.setState({ runMode: 'replace' });
      wrapper.instance().handleToggleOutput('model-3d', true);
      toReview(wrapper);
      expect(wrapper.find('.wizard-restart-action').exists()).toBe(true);
      expect(lines(wrapper).join(' ')).toMatch(/Earlier stages must have completed; restarting from the beginning is the safe choice/);
    });

    it('compacted (or otherwise not restartable): Save only, no run mode', () => {
      const { wrapper } = mountEdit({ task: makeTask({ compacted: true }), resume: null });
      wrapper.instance().handleToggleOutput('model-3d', true);
      toReview(wrapper);
      expect(wrapper.find('.wizard-restart-action').exists()).toBe(false);
      expect(wrapper.find('.run-mode').exists()).toBe(false);
      expect(lines(wrapper)).toEqual(['This task cannot be restarted from here, so your changes are saved only.']);

      const noPermission = mountEdit({ props: { canRestart: false }, resume: null }).wrapper;
      toReview(noPermission);
      expect(noPermission.find('.wizard-restart-action').exists()).toBe(false);
    });

    it('split task: advice is by class', () => {
      const split = Object.assign({}, RESUMABLE, { split: true, resumable_classes: ['M', 'O'] });
      const { wrapper } = mountEdit({ resume: split });
      wrapper.setState({ runMode: 'replace' });

      wrapper.instance().handleToggleOutput('tiles', true);
      toReview(wrapper);
      expect(lines(wrapper)[0]).toBe('Only the merge step re-runs (minutes).');
      expect(wrapper.find('.wizard-restart-action').text()).toMatch(/re-run the merge/);

      wrapper.instance().handleChoice('orthophoto-resolution', '2');
      wrapper.update();
      expect(lines(wrapper)[0]).toMatch(/Each section rebuilds its surface and map/);
      expect(wrapper.find('.wizard-restart-action').text()).toMatch(/rebuild surfaces and maps/);

      wrapper.instance().handleChoice('pc-quality', 'high');
      wrapper.update();
      expect(lines(wrapper)[0]).toMatch(/Full run: pc-quality changes how the point cloud is built/);
      expect(wrapper.find('.wizard-restart-action').text()).toMatch(/restart from the beginning/);
    });

    it('resume reason codes reach the review text', () => {
      ['no_manifest', 'legacy_manifest', 'partial', 'write_failed', 'expired', 'optimize_disk_space', 'inconsistent', 'disabled', 'not_owner', 'not_tapis'].forEach(reason => {
        const { wrapper } = mountEdit({ resume: { resumable: false, reason, split: false } });
        wrapper.instance().handleToggleOutput('model-3d', true);
        wrapper.setState({ runMode: 'replace', step: 'review' });
        wrapper.update();
        expect(lines(wrapper)[0]).toMatch(/^Full run: .+\.$/);
        expect(lines(wrapper)[0]).not.toMatch(/this task cannot be resumed/);
      });
    });

    it('submit reports the action, run mode and restart target', () => {
      const { wrapper, onSubmit } = mountEdit();
      wrapper.setState({ runMode: 'replace' });
      wrapper.instance().handleToggleOutput('model-3d', true);
      toReview(wrapper);

      wrapper.find('.wizard-save').simulate('click');
      expect(onSubmit).toHaveBeenLastCalledWith(expect.objectContaining({ name: 'Flight 1' }), { action: 'save', runMode: 'replace', restartFrom: null, resumeClass: null });

      wrapper.find('.wizard-restart-action').simulate('click');
      expect(onSubmit).toHaveBeenLastCalledWith(expect.objectContaining({ name: 'Flight 1' }), { action: 'restart', runMode: 'replace', restartFrom: 'odm_meshing', resumeClass: null });

      wrapper.setState({ runMode: 'version' });
      wrapper.find('.wizard-restart-action').simulate('click');
      expect(onSubmit).toHaveBeenLastCalledWith(expect.anything(), { action: 'version', runMode: 'version', restartFrom: 'odm_meshing', resumeClass: null });
    });

    it('a busy host disables the buttons; edit mode never saves last_outputs', () => {
      Storage.setItem('last_outputs', 'sentinel');
      const { wrapper, onSubmit } = mountEdit({ props: { busy: true } });
      toReview(wrapper);
      expect(wrapper.find('.wizard-save').prop('disabled')).toBe(true);
      wrapper.setProps({ busy: false });
      wrapper.find('.wizard-save').simulate('click');
      expect(onSubmit).toHaveBeenCalled();
      expect(Storage.getItem('last_outputs')).toBe('sentinel');
    });

    it('compute step: previous run values, allocation preselected, partial restart reason', () => {
      const { wrapper } = mountEdit();
      allocationsDeferred.resolve({ allocations: [{ chargeCode: 'OTHER', title: 'Other' }, { chargeCode: 'BCS26030', title: 'ODM' }], preferred: 'OTHER' });
      wrapper.update();
      expect(wrapper.state('allocation')).toBe('BCS26030');

      wrapper.setState({ runMode: 'replace' });
      wrapper.instance().handleToggleOutput('model-3d', true);
      wrapper.setState({ step: 'compute' });
      wrapper.update();
      const step = wrapper.find(ComputePlanStep);
      expect(step.prop('previous')).toEqual({ queue: 'normal', nodes: '2', maxMinutes: '480', allocation: 'BCS26030' });
      expect(step.prop('partialStage')).toBe('odm_meshing');
    });

    it('new mode does not pass edit-only values to the compute step', () => {
      const { wrapper } = mountWizard();
      wrapper.setState({ step: 'compute', allocations: [], allocation: 'BCS26030' });
      wrapper.update();
      expect(wrapper.find(ComputePlanStep).prop('previous')).toBeNull();
      expect(wrapper.find(ComputePlanStep).prop('partialStage')).toBeNull();
    });

    describe('WS1.3: wizard and edit keep settings', () => {
      const loadAllocations = wrapper => {
        allocationsDeferred.resolve({ allocations: [{ chargeCode: 'BCS26030', title: 'ODM' }], preferred: 'BCS26030' });
        wrapper.update();
      };

      it('iterate-1: an untouched edit sends the task\'s own compute values, not the recommendation', () => {
        const { wrapper } = mountEdit();
        loadAllocations(wrapper);
        // recommended for 468 images is normal / 2 / 360; the task ran with 480
        expect(wrapper.instance().tapisOverrides()).toEqual({ queue: 'normal', nodes: 2, maxMinutes: 480, allocation: 'BCS26030' });
        expect(formProps(wrapper).tapisOverrides.maxMinutes).toBe(480);
        expect(wrapper.instance().computeChanged()).toEqual([]);
        wrapper.setState({ runMode: 'replace' });
        expect(wrapper.instance().advice().action).toBeNull();
      });

      it('iterate-1: choosing a value writes it; "Use recommended" returns to the recommendation', () => {
        const { wrapper } = mountEdit();
        loadAllocations(wrapper);
        const saved = wrapper.state('computeOverrides');
        wrapper.instance().handleComputeChange({ overrides: Object.assign({}, saved, { maxMinutes: 600 }) });
        expect(wrapper.instance().tapisOverrides().maxMinutes).toBe(600);
        wrapper.instance().handleComputeChange({ overrides: {} });
        expect(wrapper.instance().tapisOverrides().maxMinutes).toBe(360);
      });

      it('iterate-1: a task that recorded no compute values starts from the recommendation', () => {
        const task = makeTask({ options: makeTask().options.filter(o => o.name.indexOf('tapis-') !== 0) });
        const { wrapper } = mountEdit({ task });
        expect(wrapper.state('computeOverrides')).toEqual({});
        expect(wrapper.instance().computeChanged()).toEqual([]);
      });

      it('iterate-2: a run time change is a change: the restart advice says so and offers a restart', () => {
        const { wrapper } = mountEdit();
        loadAllocations(wrapper);
        wrapper.setState({ runMode: 'replace' });
        wrapper.instance().handleComputeChange({ overrides: Object.assign({}, wrapper.state('computeOverrides'), { maxMinutes: 600 }) });
        toReview(wrapper);
        expect(wrapper.instance().computeChanged()).toEqual(['maxMinutes']);
        expect(lines(wrapper)).toEqual(['Run time changed: restart to apply.']);
        expect(wrapper.find('.wizard-restart-action').text()).toMatch(/Save and restart from the beginning/);
        expect(wrapper.find('.wizard-restart-full').exists()).toBe(false); // the primary action already is the full run
      });

      it('iterate-2: in version mode the advice does not claim nothing changed', () => {
        const { wrapper } = mountEdit();
        loadAllocations(wrapper);
        wrapper.instance().handleComputeChange({ overrides: Object.assign({}, wrapper.state('computeOverrides'), { maxMinutes: 600 }) });
        toReview(wrapper);
        expect(lines(wrapper).join(' ')).toMatch(/Run time changed/);
        expect(lines(wrapper).join(' ')).not.toMatch(/no options were changed/);
      });

      it('iterate-2: choosing another allocation is a change too', () => {
        const { wrapper } = mountEdit();
        loadAllocations(wrapper);
        wrapper.setState({ allocation: 'OTHER' });
        expect(wrapper.instance().computeChanged()).toEqual(['allocation']);
      });

      it('iterate-4: a FAILED task also gets "Restart from the beginning" beside the partial restart', () => {
        const { wrapper, onSubmit } = mountEdit({ task: makeTask({ status: 30 }) });
        loadAllocations(wrapper);
        wrapper.setState({ runMode: 'replace' });
        wrapper.instance().handleToggleOutput('model-3d', true);
        toReview(wrapper);
        expect(wrapper.find('.wizard-restart-action').text()).toMatch(/restart from Meshing/);
        expect(wrapper.find('.wizard-restart-full').text()).toMatch(/Save and restart from the beginning/);
        expect(wrapper.find('.wizard-restart-full').hasClass('btn-default')).toBe(true);
        wrapper.find('.wizard-restart-full').simulate('click');
        expect(onSubmit).toHaveBeenLastCalledWith(expect.anything(), { action: 'restart', runMode: 'replace', restartFrom: null, resumeClass: null });
      });

      it('iterate-4: with the advice "restart from the beginning" and no action, the button is offered', () => {
        const { wrapper } = mountEdit();
        loadAllocations(wrapper);
        wrapper.setState({ runMode: 'replace', extras: [{ name: 'min-num-features', value: 8000 }, { name: 'max-concurrency', value: 4 }] });
        toReview(wrapper);
        expect(wrapper.find('.wizard-restart-action').exists()).toBe(false);
        expect(wrapper.find('.wizard-restart-full').exists()).toBe(true);
      });

      it('iterate-4: no extra button when nothing recommends a full restart', () => {
        const { wrapper } = mountEdit();
        loadAllocations(wrapper);
        wrapper.setState({ runMode: 'replace' });
        wrapper.instance().handleToggleOutput('model-3d', true);
        toReview(wrapper);
        expect(wrapper.find('.wizard-restart-full').exists()).toBe(false);
      });

      it('iterate-3: edit mode has "Review & save" on every step before Review', () => {
        const { wrapper } = mountEdit();
        loadAllocations(wrapper);
        expect(wrapper.find('.wizard-review-save').text()).toMatch(/Review & save/);
        wrapper.find('.wizard-review-save').simulate('click');
        expect(wrapper.state('step')).toBe('review');
        expect(wrapper.find('.wizard-review-save').exists()).toBe(false);
        expect(wrapper.find('.wizard-save').exists()).toBe(true);
      });

      it('iterate-3: it waits for the allocation the skipped Compute step needs, and is absent in new mode', () => {
        const { wrapper } = mountEdit();
        expect(wrapper.find('.wizard-review-save').prop('disabled')).toBe(true); // allocations still loading
        loadAllocations(wrapper);
        expect(wrapper.find('.wizard-review-save').prop('disabled')).toBe(false);
        expect(mountWizard().wrapper.find('.wizard-review-save').exists()).toBe(false);
      });

      it('iterate-3: a click right after a step change is ignored (setup-1 guard)', () => {
        const { wrapper } = mountEdit();
        loadAllocations(wrapper);
        TaskWizard.now.mockReturnValue(50000);
        wrapper.instance().goToStep('options');
        TaskWizard.now.mockReturnValue(50100);
        wrapper.instance().handleReview();
        expect(wrapper.state('step')).toBe('options');
      });
    });
  });

  describe('WS1.3: new tasks', () => {
    it('setup-11: Cancel is a default button, apart from the primary Back and Next', () => {
      const { wrapper } = mountWizard({ props: { onCancel: jest.fn() } });
      expect(wrapper.find('.wizard-cancel').hasClass('btn-default')).toBe(true);
      expect(wrapper.find('.wizard-cancel').hasClass('btn-danger')).toBe(false);
    });

    it('setup-2: the options step warns about qualities above Low and hides the 1.0 x line', () => {
      const { wrapper } = mountWizard();
      wrapper.instance().handleChoice('pc-quality', 'high');
      wrapper.setState({ step: 'options' });
      wrapper.update();
      expect(wrapper.find(OutputOptionsStep).prop('multiplier')).toBe(16);
      wrapper.instance().handleChoice('pc-quality', 'low');
      wrapper.update();
      expect(wrapper.find(OutputOptionsStep).prop('multiplier')).toBeNull();
    });

    it('setup-5: Review drops the queue count from the node name', () => {
      const { wrapper } = mountWizard();
      wrapper.setState({ step: 'review' });
      wrapper.update();
      expect(wrapper.find('.wizard-review dd').last().text()).toBe('ClusterODX');
    });
  });
});
