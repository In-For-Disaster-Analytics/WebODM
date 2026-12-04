import { summarise, nodeLabel } from '../OptionSummary';

beforeEach(() => {
  global.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
  window.interpolate = global.interpolate;
});

describe('OptionSummary', () => {
  it('says what split, merge and crop do in plain words', () => {
    const texts = summarise([{ name: 'split', value: 75 }, { name: 'split-overlap', value: 150 }, { name: 'merge', value: 'all' }, { name: 'crop', value: 3 }]).map(o => o.text);
    expect(texts).toEqual(['Split into 75-image chunks', 'Chunks overlap by 150 m', 'Merge step: all', 'Crop the outputs 3 m inside the survey edge']);
  });

  it('words the other pipeline settings of the Default preset', () => {
    expect(summarise([{ name: 'pc-filter', value: 5 }, { name: 'sm-no-align', value: true }]).map(o => o.text))
      .toEqual(['Point cloud noise filter: 5', 'Chunks are not re-aligned to each other before merging']);
  });

  it('leaves out cluster internals', () => {
    const list = [{ name: 'sm-cluster', value: 'https://clusterodm.example' }, { name: 'max-concurrency', value: 128 }, { name: 'split', value: 75 }];
    expect(summarise(list).map(o => o.name)).toEqual(['split']);
  });

  it('shows an unknown option as a readable name, with its value unless it is a flag', () => {
    expect(summarise([{ name: 'min-num-features', value: '18000' }, { name: 'use-fixed-camera-params', value: true }]).map(o => o.text))
      .toEqual(['Min num features: 18000', 'Use fixed camera params']);
  });

  it('copes with a missing list', () => {
    expect(summarise(null)).toEqual([]);
  });

  it('drops the cluster queue count from a node label', () => {
    expect(nodeLabel('ClusterODX (queue: 0)')).toBe('ClusterODX');
    expect(nodeLabel('lonestar6 (queue: 12)')).toBe('lonestar6');
    expect(nodeLabel('node-odm-1')).toBe('node-odm-1');
  });
});
