import { isDataLayer, exportPanelProps, RAW_FIRST_FORMATS } from '../ElevationExport';

describe('isDataLayer', () => {
    it('is true for the DSM, the DTM and an index formula on the orthophoto', () => {
        expect(isDataLayer('dsm', '')).toBe(true);
        expect(isDataLayer('dtm', '')).toBe(true);
        expect(isDataLayer('orthophoto', 'NDVI')).toBe(true);
    });

    it('is false for a plain orthophoto and for layers without an asset', () => {
        expect(isDataLayer('orthophoto', '')).toBe(false);
        expect(isDataLayer('orthophoto', undefined)).toBe(false);
        expect(isDataLayer(undefined, 'NDVI')).toBe(false);
    });
});

describe('exportPanelProps', () => {
    it('puts the raw GeoTIFF first for elevation layers, with plain names', () => {
        const props = exportPanelProps('dsm', '');
        expect(props.exportFormats[0]).toBe('gtiff');
        expect(props.exportFormats).toEqual(RAW_FIRST_FORMATS);
        expect(props.formatLabels.gtiff).toBe('GeoTIFF (data values)');
        expect(props.formatLabels['gtiff-rgb']).toBe('GeoTIFF (styled image)');
    });

    it('keeps every upstream format, only reordered', () => {
        expect(RAW_FIRST_FORMATS.slice().sort()).toEqual(["gtiff-rgb", "gtiff", "jpg", "png", "kmz"].sort());
    });

    it('leaves a plain orthophoto on the upstream defaults', () => {
        expect(exportPanelProps('orthophoto', '')).toEqual({});
    });
});
