import { terrainArrays, rampColor, terrainSummary } from '../TerrainMesh';

const doc = (extra = {}) => Object.assign({
    width: 3, height: 2, cell_size: 2, origin: [-10, 20], rtc_offset: [622452, 3362648]
}, extra);

describe('terrainArrays', () => {
    it('places cell centres from the north-west origin, row 0 at the north edge', () => {
        const { positions } = terrainArrays(doc(), Float32Array.from([1, 2, 3, 4, 5, 6]));
        // first vertex: centre of the NW cell
        expect(Array.from(positions.slice(0, 3))).toEqual([-9, 19, 1]);
        // last vertex: centre of the SE cell (row 1, col 2)
        expect(Array.from(positions.slice(15, 18))).toEqual([-5, 17, 6]);
    });

    it('builds two upward-facing triangles per quad', () => {
        const { indices, zRange } = terrainArrays(doc(), Float32Array.from([1, 2, 3, 4, 5, 6]));
        expect(indices.length).toBe(2 * 2 * 3);
        expect(zRange).toEqual([1, 6]);
        // first triangle is a(0), d(3), b(1); (d - a) x (b - a) must point up (+z)
        const p = (i) => [-9 + (i % 3) * 2, 19 - Math.floor(i / 3) * 2];
        const [a, d, b] = Array.from(indices.slice(0, 3)).map(p);
        const cross = (d[0] - a[0]) * (b[1] - a[1]) - (d[1] - a[1]) * (b[0] - a[0]);
        expect(cross).toBeGreaterThan(0);
    });

    it('drops every triangle that touches nodata and keeps the vertex finite', () => {
        const { indices, positions } = terrainArrays(doc(), Float32Array.from([NaN, 2, 3, 4, 5, 6]));
        expect(Array.from(indices)).not.toContain(0);
        expect(indices.length).toBe(3 * 3);          // one of the four triangles is gone
        expect(isFinite(positions[2])).toBe(true);
        expect(positions[2]).toBe(2);                // parked at the minimum height
    });

    it('refuses a grid of the wrong size or with no data', () => {
        expect(() => terrainArrays(doc(), new Float32Array(5))).toThrow();
        expect(() => terrainArrays(doc(), Float32Array.from([NaN, NaN, NaN, NaN, NaN, NaN]))).toThrow();
    });
});

describe('rampColor', () => {
    it('runs from green lowlands to white peaks and clamps outside the range', () => {
        const low = rampColor(0), high = rampColor(1);
        expect(low[1]).toBeGreaterThan(low[0]);
        expect(high).toEqual([0.95, 0.95, 0.95]);
        expect(rampColor(-3)).toEqual(low);
        expect(rampColor(NaN)).toEqual(low);
    });
});

describe('terrainSummary', () => {
    it('names the sources, the datum handling and the caveats', () => {
        const text = terrainSummary({
            collection_ids: ['texas-terrain-1m'],
            items: [{id: 'travis', title: 'Travis County', surface: 'bare earth'}],
            vertical: {target: 'ellipsoidal', applied: true, geoid_n_m: -25.82},
            horizontal_note: 'NAD83(2011) to WGS 84: up to 2 m residual',
            spatial_refs: null
        });
        expect(text).toContain('texas-terrain-1m');
        expect(text).toContain('Travis County');
        expect(text).toContain('bare earth');
        expect(text).toContain('geoid N');
        expect(text).toContain('up to 2 m');
        expect(text).toContain('uncontrolled flight');
    });

    it('says when the geoid was not applied and drops the flight caveat with ground control', () => {
        const text = terrainSummary({
            collection_ids: [], items: [],
            vertical: {target: 'orthometric'}, spatial_refs: ['gps', 'gcp']
        });
        expect(text).toContain('orthometric');
        expect(text).not.toContain('uncontrolled');
        expect(terrainSummary({vertical: {target: 'ellipsoidal', applied: false, reason: 'no grid'}})).toContain('geoid not applied');
    });
});


window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => obj[k]);
describe('terrain panel wording (view-13)', () => {
    const { coverageFromEpsg, outsideCoverageMessage, plainTerrainError, terrainExplanation } = require('../TerrainMesh');

    it('knows from a UTM code whether a task is in the covered area', () => {
        expect(coverageFromEpsg(32614).state).toBe('inside');
        expect(coverageFromEpsg(26915).state).toBe('inside');
        expect(coverageFromEpsg(32618)).toEqual({state: 'outside', zone: 18, north: true});
        expect(coverageFromEpsg(32755)).toEqual({state: 'outside', zone: 55, north: false});
        expect(coverageFromEpsg(2277).state).toBe('unknown');
        expect(coverageFromEpsg(null).state).toBe('unknown');
    });

    it('explains the source, and the outside-coverage reason names the zone', () => {
        expect(terrainExplanation()).toMatch(/elevation models/);
        expect(outsideCoverageMessage({zone: 18, north: true})).toMatch(/zone 18N/);
    });

    it('turns server reasons into plain language and keeps unknown ones', () => {
        expect(plainTerrainError('No terrain is registered for this area')).toMatch(/Texas only/);
        expect(plainTerrainError('No terrain collections are registered on the catalog')).toMatch(/Try again later/);
        expect(plainTerrainError('The point cloud is not georeferenced')).toMatch(/not georeferenced/);
        expect(plainTerrainError('weird failure')).toMatch(/could not be built.*weird failure/);
        expect(plainTerrainError('')).toBe('The terrain could not be built.');
    });
});
