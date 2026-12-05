import { viewHashFromMap, parseViewHash, applyViewHash, safeLink } from '../ShareView';

const fakeMap = (lat, lng, zoom) => ({
  getCenter: () => ({ lat, lng }),
  getZoom: () => zoom,
  setView: jest.fn()
});

describe('ShareView', () => {
  it('writes the view as zoom/lat/lng', () => {
    expect(viewHashFromMap(fakeMap(30.123456789, -97.5, 17.2))).toBe('#map=17/30.12346/-97.50000');
  });

  it('writes nothing when there is no map', () => {
    expect(viewHashFromMap(null)).toBe('');
    expect(viewHashFromMap({})).toBe('');
  });

  it('reads back what it wrote', () => {
    const hash = viewHashFromMap(fakeMap(30.1, -97.5, 17));
    expect(parseViewHash(hash)).toEqual({ zoom: 17, lat: 30.1, lng: -97.5 });
  });

  it('ignores hashes that are not a valid view', () => {
    ['', '#', '#map=', '#map=1/2', '#map=a/b/c', '#map=17/95/0', '#map=17/0/181', '#map=99/0/0', '#other=1/2/3', undefined]
      .forEach(h => expect(parseViewHash(h)).toBeNull());
  });

  it('moves the map only for a valid view', () => {
    const map = fakeMap(0, 0, 1);
    expect(applyViewHash(map, '#map=17/30.1/-97.5')).toBe(true);
    expect(map.setView).toHaveBeenCalledWith([30.1, -97.5], 17);
    const other = fakeMap(0, 0, 1);
    expect(applyViewHash(other, '#nonsense')).toBe(false);
    expect(other.setView).not.toHaveBeenCalled();
  });

  it('links only to web addresses', () => {
    expect(safeLink('https://ckan.example/dataset/x')).toBe('https://ckan.example/dataset/x');
    expect(safeLink('javascript:alert(1)')).toBe('');
    expect(safeLink(null)).toBe('');
    expect(safeLink(undefined)).toBe('');
  });
});
