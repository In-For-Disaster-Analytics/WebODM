// Export formats for the map's layer panel (WS1.4, view-1).
//
// An elevation or plant-index layer exports the data first: a raw GeoTIFF whose pixels are
// elevations (or index values). Upstream lists the coloured picture first, which people
// took for the data. The two GeoTIFF options carry plain names so they cannot be mixed up.
import { _ } from './gettext';

export const RAW_FIRST_FORMATS = ["gtiff", "gtiff-rgb", "jpg", "png", "kmz"];

// A layer exports elevations when it is the DSM or DTM, and index values when an
// orthophoto layer has a plant-health formula chosen.
export function isDataLayer(asset, formula){
    return asset === "dsm" || asset === "dtm" || (asset === "orthophoto" && !!formula);
}

// Props for ExportAssetPanel. Empty for layers that are plain pictures (orthophoto), so
// they keep upstream's defaults.
export function exportPanelProps(asset, formula){
    if (!isDataLayer(asset, formula)) return {};
    return {
        exportFormats: RAW_FIRST_FORMATS,
        formatLabels: {
            "gtiff": _("GeoTIFF (data values)"),
            "gtiff-rgb": _("GeoTIFF (styled image)")
        }
    };
}
