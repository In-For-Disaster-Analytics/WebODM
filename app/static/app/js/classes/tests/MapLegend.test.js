import { legendEntries, gradientCss, renderLegend } from '../MapLegend';

const layer = (url, meta, tmeta) => ({_url: url, [Symbol.for('meta')]: meta, [Symbol.for('tile-meta')]: tmeta});
const ramps = {color_maps: [{key: 'viridis', decoded_color_map: [[68, 1, 84], [253, 231, 37]]}]};

describe('legendEntries (view-11)', () => {
  it('lists visible layers drawn with a colour ramp, with the ends of the ramp', () => {
    const plant = layer('/t/{z}.png?formula=NDVI&color_map=viridis&rescale=-0.2,0.9', {name: 'Plant Health', type: 'plant'}, ramps);
    const entries = legendEntries([plant], () => true);
    expect(entries).toHaveLength(1);
    expect(entries[0]).toMatchObject({name: 'Plant Health', min: '-0.2', max: '0.9'});
  });

  it('skips plain pictures, hidden layers and layers without a ramp or range', () => {
    const ortho = layer('/t/{z}.png', {name: 'Orthophoto', type: 'orthophoto'}, {});
    const hidden = layer('/t/{z}.png?color_map=viridis&rescale=0,1', {name: 'H'}, ramps);
    const noRange = layer('/t/{z}.png?color_map=viridis', {name: 'N'}, ramps);
    expect(legendEntries([ortho, noRange], () => true)).toEqual([]);
    expect(legendEntries([hidden], () => false)).toEqual([]);
  });

  it('falls back to the statistics when the url has no rescale', () => {
    const l = layer('/t/{z}.png?color_map=viridis', {name: 'X'}, {...ramps, statistics: {'1': {min: 1, max: 5}}});
    expect(legendEntries([l], () => true)[0]).toMatchObject({min: '1', max: '5'});
  });
});

describe('gradientCss and renderLegend', () => {
  it('builds a left to right gradient', () => {
    expect(gradientCss([[1, 2, 3], [4, 5, 6]])).toBe('linear-gradient(to right, rgb(1,2,3) 0.0%, rgb(4,5,6) 100.0%)');
  });

  it('draws the entries, hides itself when empty and skips unchanged updates', () => {
    const el = document.createElement('div');
    const entries = [{name: 'Surface', stops: [[1, 2, 3], [4, 5, 6]], min: '0 m', max: '9 m'}];
    renderLegend(el, entries);
    expect(el.querySelector('.map-legend-title').textContent).toBe('Surface');
    expect(el.querySelectorAll('.map-legend-values span').length).toBe(2);
    const first = el.firstChild;
    renderLegend(el, entries);
    expect(el.firstChild).toBe(first);
    renderLegend(el, []);
    expect(el.style.display).toBe('none');
  });
});
