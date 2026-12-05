import React from 'react';
import { shallow } from 'enzyme';
import TaskVersionDiff from '../TaskVersionDiff';

describe('<TaskVersionDiff />', () => {
  beforeEach(() => {
    window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
    window.gettext = s => s;
  });
  const v1 = { id: 'a', version: 1, options: [{ name: 'pc-quality', value: 'low' }, { name: 'tapis-queue', value: 'vm-small' }] };

  it('lists options and compute settings that changed', () => {
    const v2 = { id: 'b', version: 2, options: [{ name: 'pc-quality', value: 'high' }, { name: 'tapis-queue', value: 'normal' }] };
    const w = shallow(<TaskVersionDiff task={v2} parent={v1} />);
    expect(w.find('.task-version-diff-title').text()).toBe('Changed since v1');
    expect(w.find('.diff-options li').map(li => li.text())).toEqual(['Pc quality: low \u2192 high']);
    expect(w.find('.diff-compute li').map(li => li.text())).toEqual(['Queue: vm-small \u2192 normal']);
  });

  it('says so when nothing changed', () => {
    const w = shallow(<TaskVersionDiff task={Object.assign({}, v1, { id: 'b', version: 2 })} parent={v1} />);
    expect(w.text()).toBe('Same settings as v1.');
  });

  it('says so when the earlier version is not listed', () => {
    expect(shallow(<TaskVersionDiff task={v1} />).text()).toMatch(/no longer listed/);
  });
});
