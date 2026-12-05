import React from 'react';
import { shallow } from 'enzyme';
import ImportTaskPanel from '../ImportTaskPanel';
import StagedTaskSettings from '../StagedTaskSettings';

describe('<ImportTaskPanel />', () => {
  it('renders without exploding', () => {
    const wrapper = shallow(<ImportTaskPanel projectId={0} onImported={() => {}} />);
    expect(wrapper.exists()).toBe(true);
  })

  // Fork (UX-38, setup-10)
  describe('a task staged from a server folder', () => {
    const staged = { id: 'abc', name: 'Imported flight' };
    const mountStaged = (props = {}) => {
      const wrapper = shallow(<ImportTaskPanel projectId={3} onImported={() => {}} {...props} />, { disableLifecycleMethods: true });
      wrapper.setState({ stagedTask: staged, stagedImagesCount: 120 });
      return wrapper;
    };

    it('asks for the settings first instead of starting with the defaults', () => {
      const wrapper = mountStaged();
      expect(wrapper.find(StagedTaskSettings).exists()).toBe(false);
      const start = wrapper.find('.staged-task-panel button.btn-primary');
      expect(start.text()).toMatch(/Choose settings and start/);
      start.simulate('click');
      const settings = wrapper.find(StagedTaskSettings);
      expect(settings.exists()).toBe(true);
      expect(settings.prop('task')).toBe(staged);
      expect(settings.prop('imagesCount')).toBe(120);
      expect(wrapper.find('.staged-task-panel').exists()).toBe(false);
    });

    it('starts the task only after the settings are saved, and Cancel goes back to the staged panel', () => {
      const wrapper = mountStaged();
      wrapper.setState({ settingsForTask: staged.id });
      const instance = wrapper.instance();
      expect(wrapper.find(StagedTaskSettings).prop('onSaved')).toBe(instance.handleStartStagedTask);
      wrapper.find(StagedTaskSettings).prop('onCancel')();
      wrapper.update();
      expect(wrapper.find(StagedTaskSettings).exists()).toBe(false);
      expect(wrapper.find('.staged-task-panel').exists()).toBe(true);
    });
  });
});
