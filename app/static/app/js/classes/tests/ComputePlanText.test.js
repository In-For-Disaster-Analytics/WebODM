import ComputePlanText from '../ComputePlanText';

beforeEach(() => {
  global.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
  window.interpolate = global.interpolate;
});

describe('ComputePlanText (WS1.3)', () => {
  it('labels a queue with its limits and rate', () => {
    expect(ComputePlanText.queueLabel('normal')).toBe('normal: up to 48 h and 64 node(s), 1 SU per node-hour');
    expect(ComputePlanText.queueLabel('gpu-a100')).toBe('gpu-a100: up to 48 h and 8 node(s), 3 SU per node-hour');
  });

  it('shows a queue the catalog does not know by name only', () => {
    expect(ComputePlanText.queueLabel('mystery')).toBe('mystery');
  });

  it('writes minutes as hours without trailing zeros', () => {
    expect(ComputePlanText.hoursValue(360)).toBe('6');
    expect(ComputePlanText.hoursValue(150)).toBe('2.5');
    expect(ComputePlanText.hoursValue(100)).toBe('1.67');
  });
});
