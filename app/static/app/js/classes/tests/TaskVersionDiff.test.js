import { diffTaskSettings, diffLine } from '../TaskVersionDiff';

const task = options => ({ options });

describe('diffTaskSettings (iterate-5, #43)', () => {
  beforeEach(() => { window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m)); });

  it('is empty for the same settings, ignoring order and true versus "true"', () => {
    const a = task([{ name: 'dsm', value: true }, { name: 'tapis-queue', value: 'normal' }]);
    const b = task([{ name: 'tapis-queue', value: 'normal' }, { name: 'dsm', value: 'true' }]);
    expect(diffTaskSettings(a, b)).toEqual({ compute: [], options: [] });
  });

  it('separates compute settings from ODM options and says what each changed from and to', () => {
    const a = task([{ name: 'pc-quality', value: 'low' }, { name: 'tapis-queue', value: 'vm-small' }, { name: 'tapis-max-run-time', value: '240' }]);
    const b = task([{ name: 'pc-quality', value: 'high' }, { name: 'tapis-queue', value: 'normal' }, { name: 'tapis-max-run-time', value: '240' }]);
    const diff = diffTaskSettings(a, b);
    expect(diff.options).toEqual([{ name: 'pc-quality', label: 'Pc quality', from: 'low', to: 'high' }]);
    expect(diff.compute).toEqual([{ name: 'tapis-queue', label: 'Queue', from: 'vm-small', to: 'normal' }]);
    expect(diffLine(diff.compute[0])).toBe('Queue: vm-small \u2192 normal');
  });

  it('reports added and removed settings, and flags as on and off', () => {
    const a = task([{ name: 'dsm', value: true }, { name: 'crop', value: 3 }]);
    const b = task([{ name: 'dsm', value: false }, { name: 'max-concurrency', value: 4 }]);
    const diff = diffTaskSettings(a, b);
    expect(diff.options.map(e => [e.name, e.from, e.to])).toEqual([['dsm', 'on', 'off'], ['crop', '3', 'not set']]);
    expect(diff.compute.map(e => [e.label, e.from, e.to])).toEqual([['Max concurrency', 'not set', '4']]);
  });

  it('leaves out rerun-from and sm-cluster, and copes with missing options', () => {
    const a = task([{ name: 'rerun-from', value: 'odm_dem' }, { name: 'sm-cluster', value: 'http://a' }]);
    expect(diffTaskSettings(a, task([]))).toEqual({ compute: [], options: [] });
    expect(diffTaskSettings(null, undefined)).toEqual({ compute: [], options: [] });
  });
});
