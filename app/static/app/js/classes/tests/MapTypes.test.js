import { mapTypeButtons, missingMapType, mapTypeLabel } from '../MapTypes';

describe('mapTypeButtons', () => {
    it('gives Surface and Terrain different icons and short labels', () => {
        const byType = {};
        mapTypeButtons(false).forEach(b => { byType[b.type] = b; });
        expect(byType.dsm.icon).not.toEqual(byType.dtm.icon);
        expect(byType.dsm.label).toBe('Surface');
        expect(byType.dtm.label).toBe('Terrain');
        expect(byType.dsm.title).toMatch(/DSM/);
        expect(byType.dtm.title).toMatch(/DTM/);
    });

    it('uses a distinct icon for every type', () => {
        const icons = mapTypeButtons(false).map(b => b.icon);
        expect(new Set(icons).size).toBe(icons.length);
    });

    it('names the plant button Thermal for thermal maps', () => {
        expect(mapTypeLabel('plant', true)).toBe('Thermal');
        expect(mapTypeLabel('plant', false)).toBe('Plant Health');
    });
});

describe('missingMapType', () => {
    const has = types => type => types.indexOf(type) !== -1;

    it('returns the requested type when the task has no tiles of it', () => {
        expect(missingMapType('dsm', has(['orthophoto']))).toBe('dsm');
    });

    it('returns nothing for auto, for an empty request or for an available type', () => {
        expect(missingMapType('auto', has([]))).toBe('');
        expect(missingMapType('', has([]))).toBe('');
        expect(missingMapType(undefined, has([]))).toBe('');
        expect(missingMapType('dsm', has(['dsm']))).toBe('');
    });
});
