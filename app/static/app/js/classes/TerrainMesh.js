// Geometry for the terrain layer in the 3D view, kept free of THREE so it can be tested.
//
// Input: the terrain document from GET /api/projects/{p}/tasks/{t}/terrain and the
// heights it points at (Float32Array, row-major, row 0 is the north edge, NaN = nodata).
// Output: vertex positions relative to the task's RTC offset (the caller translates the
// mesh by doc.rtc_offset, as the textured model is; local coordinates keep float32
// precision), per-vertex colours from a hypsometric ramp, and triangle indices that skip
// every triangle touching a nodata cell.

import { _, interpolate } from './gettext';

// [fraction of the height range, r, g, b]
const RAMP = [
    [0.00, 0.20, 0.42, 0.24],
    [0.30, 0.55, 0.66, 0.36],
    [0.60, 0.82, 0.74, 0.52],
    [0.85, 0.62, 0.48, 0.34],
    [1.00, 0.95, 0.95, 0.95]
];

export function rampColor(t){
    const x = Math.min(1, Math.max(0, isFinite(t) ? t : 0));
    for (let i = 1; i < RAMP.length; i++){
        const [t1, r1, g1, b1] = RAMP[i];
        if (x <= t1){
            const [t0, r0, g0, b0] = RAMP[i - 1];
            const f = t1 > t0 ? (x - t0) / (t1 - t0) : 0;
            return [r0 + (r1 - r0) * f, g0 + (g1 - g0) * f, b0 + (b1 - b0) * f];
        }
    }
    return RAMP[RAMP.length - 1].slice(1);
}

export function terrainArrays(doc, heights){
    const { width, height, cell_size: cell } = doc;
    if (!width || !height || heights.length !== width * height){
        throw new Error(`Terrain grid is ${heights.length} values, expected ${width} x ${height}`);
    }
    const [ox, oy] = doc.origin;          // north-west corner, scene coordinates (RTC removed)

    let zmin = Infinity, zmax = -Infinity;
    for (let i = 0; i < heights.length; i++){
        const z = heights[i];
        if (isFinite(z)){
            if (z < zmin) zmin = z;
            if (z > zmax) zmax = z;
        }
    }
    if (!isFinite(zmin)) throw new Error("Terrain grid has no data");
    const range = zmax - zmin || 1;

    const positions = new Float32Array(width * height * 3);
    const colors = new Float32Array(width * height * 3);
    for (let r = 0; r < height; r++){
        for (let c = 0; c < width; c++){
            const i = r * width + c;
            const z = heights[i];
            const valid = isFinite(z);
            positions[i * 3] = ox + (c + 0.5) * cell;
            positions[i * 3 + 1] = oy - (r + 0.5) * cell;
            // Nodata vertices are never referenced by a triangle, but they still count
            // towards the bounding sphere THREE uses for culling, so they must be finite.
            positions[i * 3 + 2] = valid ? z : zmin;
            const [cr, cg, cb] = rampColor(valid ? (z - zmin) / range : 0);
            colors[i * 3] = cr;
            colors[i * 3 + 1] = cg;
            colors[i * 3 + 2] = cb;
        }
    }

    const indices = [];
    const ok = (i) => isFinite(heights[i]);
    for (let r = 0; r < height - 1; r++){
        for (let c = 0; c < width - 1; c++){
            const a = r * width + c, b = a + 1, d = a + width, e = d + 1;
            // counter-clockwise seen from above (+z), so normals point up
            if (ok(a) && ok(d) && ok(b)) indices.push(a, d, b);
            if (ok(b) && ok(d) && ok(e)) indices.push(b, d, e);
        }
    }

    return {
        positions,
        colors,
        indices: Uint32Array.from(indices),
        zRange: [zmin, zmax]
    };
}

// One line describing what is drawn and how far to trust it.
export function terrainSummary(doc){
    const parts = [];
    const items = (doc.items || []).map(i => i.title || i.id);
    if (doc.collection_ids && doc.collection_ids.length) parts.push(doc.collection_ids.join(", "));
    if (items.length) parts.push(items.join(", "));
    const surfaces = Array.from(new Set((doc.items || []).map(i => i.surface).filter(s => s)));
    if (surfaces.length) parts.push(surfaces.join(", "));

    const v = doc.vertical || {};
    if (v.target === "ellipsoidal"){
        if (v.applied && v.geoid_n_m !== null && v.geoid_n_m !== undefined){
            parts.push(interpolate(_("geoid N %(n)s m applied"), {n: Number(v.geoid_n_m).toFixed(1)}));
        }else{
            parts.push(interpolate(_("geoid not applied: %(reason)s"), {reason: v.reason || _("unknown")}));
        }
    }else if (v.target === "orthometric"){
        parts.push(_("orthometric heights (ground control)"));
    }

    const caveats = [];
    if (doc.horizontal_note) caveats.push(doc.horizontal_note);
    if (!doc.spatial_refs || doc.spatial_refs.indexOf("gcp") === -1) caveats.push(_("uncontrolled flight"));
    if (doc.clipped) caveats.push(_("clipped to the area limit"));
    if (caveats.length) parts.push(_("approximate:") + " " + caveats.join("; "));
    return parts.join(" · ");
}

// ---- Fork module (view-13): what the terrain panel tells the person ----
// (kept here, free of THREE, so it can be tested)

// The area the terrain catalog covers today (county elevation models for Texas, see
// app/terrain.py terrain_collections). A hint only: the panel still offers the build and the
// server decides, so a catalog that grows past Texas is not blocked here. Update the list
// (or drop the hint) when the catalog changes.
const COVERED_UTM_ZONES = [13, 14, 15];

// "inside", "outside" or "unknown", from the task's EPSG code. Only WGS 84 and NAD83 UTM
// codes say where the task is; any other coordinate system is "unknown" and is let through.
export function coverageFromEpsg(epsg){
    const code = parseInt(epsg, 10);
    let zone = null;
    let north = true;
    if (code >= 32601 && code <= 32660) zone = code - 32600;
    else if (code >= 32701 && code <= 32760){ zone = code - 32700; north = false; }
    else if (code >= 26901 && code <= 26960) zone = code - 26900;
    if (zone === null) return {state: "unknown"};
    if (north && COVERED_UTM_ZONES.indexOf(zone) !== -1) return {state: "inside", zone};
    return {state: "outside", zone, north};
}

export function terrainExplanation(){
    return _("Shows the ground surface under the point cloud, from public elevation models, so you can check heights against it. At present the models cover Texas only.");
}

export function outsideCoverageMessage(coverage){
    const zone = `${coverage.zone}${coverage.north ? "N" : "S"}`;
    return interpolate(_("This task's area (UTM zone %(zone)s) looks to be outside the elevation models, which cover Texas only, so terrain will probably not be found. You can still try."), {zone});
}

// Server reasons (app/terrain.py) in plain language. Unknown reasons are kept after a general
// sentence so that nothing is hidden.
export function plainTerrainError(detail){
    const d = String(detail || "");
    const rules = [
        [/no terrain is registered for this area/i, _("There is no terrain data for this task's area. The elevation models cover Texas only.")],
        [/no terrain collections are registered/i, _("The terrain catalog has no elevation models right now. Try again later.")],
        [/stac api unreachable|could not reach/i, _("The terrain catalog could not be reached. Try again in a few minutes.")],
        [/no point cloud/i, _("This task has no point cloud, so there is nothing to place terrain under.")],
        [/not georeferenced/i, _("This task is not georeferenced, so terrain cannot be placed under it.")],
        [/does not overlap|frame does not match|georeferencing/i, _("The point cloud's position could not be worked out, so terrain cannot be placed under it.")],
        [/no data under this task/i, _("The elevation models have gaps under this task, so no terrain could be drawn.")],
        [/time limit|timed out|taking too long/i, _("The terrain took too long to build. Try again later.")]
    ];
    for (const [pattern, text] of rules){
        if (pattern.test(d)) return text;
    }
    return d ? `${_("The terrain could not be built.")} (${d})` : _("The terrain could not be built.");
}
