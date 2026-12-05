// Fork (UX-44, view-9, #41): what the Downloads panel lists for a task.
//
// Every output WebODM knows how to offer is listed. Outputs the task made have a link and a
// size; outputs it did not make say so and say what to change. Sizes come from a one-byte range
// read of the download URL (the total in its Content-Range), so no API field is needed.

import AssetDownloads from './AssetDownloads';
import { _, interpolate } from './gettext';

const TASK_COMPLETED = 40;

// Which group of the panel each output sits in
const GROUPS = [
  { id: "maps", label: () => _("Maps and elevation"), assets: ["orthophoto.tif", "orthophoto.mbtiles", "orthophoto_tiles.zip", "cutline.gpkg", "dsm.tif", "dsm_tiles.zip", "dtm.tif", "dtm_tiles.zip"] },
  { id: "models", label: () => _("3D models"), assets: ["georeferenced_model.laz", "3d_tiles_pointcloud.zip", "textured_model.zip", "textured_model.glb", "3d_tiles_model.zip", "splats.rad"] },
  { id: "data", label: () => _("Reports and data"), assets: ["report.pdf", "cameras.json", "shots.geojson", "ground_control_points.geojson"] },
  { id: "all", label: () => _("Everything"), assets: ["all.zip"] }
];

function optionValue(task, name){
  const found = (task.options || []).find(o => o && o.name === name);
  return found ? found.value : undefined;
}

// What to tell someone about an output the task did not make ("" when we have nothing specific).
export function notProducedHint(asset, task){
  const on = name => optionValue(task, name) === true;
  const off = on;   // "skip-*" flags read better as off(...)
  switch (asset){
    case "dsm.tif": case "dsm_tiles.zip":
      return on("dsm") ? "" : _("Turn on the surface model (dsm) in the processing options and process the task again.");
    case "dtm.tif": case "dtm_tiles.zip":
      return on("dtm") ? "" : _("Turn on the terrain model (dtm) in the processing options and process the task again.");
    case "orthophoto.tif": case "orthophoto.mbtiles": case "orthophoto_tiles.zip":
      return off("skip-orthophoto") ? _("The option skip-orthophoto was on. Turn it off and process the task again.") : "";
    case "report.pdf":
      return off("skip-report") ? _("The option skip-report was on. Turn it off and process the task again.") : "";
    case "textured_model.zip": case "textured_model.glb": case "3d_tiles_model.zip":
      return off("skip-3dmodel") ? _("The option skip-3dmodel was on. Turn it off and process the task again.") :
        _("Some tasks, such as split-merge runs, do not make a textured model.");
    case "3d_tiles_pointcloud.zip":
      return _("Turn on 3d-tiles in the processing options and process the task again.");
    case "ground_control_points.geojson":
      return _("Only made when the task used ground control points.");
    case "splats.rad":
      return _("Splats are trained separately, from the task's menu on the dashboard.");
    case "cutline.gpkg":
      return _("Only made when the task has more than one overlapping image block.");
    default:
      return "";
  }
}

export function formatSize(bytes){
  if (typeof bytes !== "number" || !isFinite(bytes) || bytes < 0) return "";
  if (bytes < 1024) return interpolate(_("%(n)s B"), {n: bytes});
  const units = ["KB", "MB", "GB", "TB"];
  let v = bytes / 1024;
  let i = 0;
  while (v >= 1024 && i < units.length - 1){ v /= 1024; i++; }
  return `${v >= 100 || i === 0 && v >= 10 ? Math.round(v) : v.toFixed(1)} ${units[i]}`;
}

// Rows for the panel, grouped. `sizes` maps an asset name to bytes (missing entries are fine).
export function downloadGroups(task, sizes = {}, hide = []){
  const available = task.available_assets || [];
  const byAsset = {};
  AssetDownloads.excludeSeparators().forEach(a => { byAsset[a.asset] = a; });
  return GROUPS.map(group => ({
    id: group.id,
    label: group.label(),
    items: group.assets.filter(asset => byAsset[asset] && hide.indexOf(asset) === -1).map(asset => {
      const produced = available.indexOf(asset) !== -1;
      return {
        asset,
        label: byAsset[asset].label,
        icon: byAsset[asset].icon,
        produced,
        url: produced ? byAsset[asset].downloadUrl(task.project, task.id) : null,
        size: produced ? formatSize(sizes[asset]) : "",
        hint: produced ? "" : notProducedHint(asset, task)
      };
    })
  })).filter(group => group.items.length);
}

export function isFinished(task){
  return !task || task.status === undefined || task.status === null || task.status === TASK_COMPLETED;
}

// Outputs the server keeps as one file on disk. The .zip downloads (all.zip, the tiles, the
// textured model and the 3D Tiles) are zipped from a folder on every request, and even a HEAD
// request makes the server build and send the whole archive, so they are never sized.
export const SIZED_ASSETS = ["orthophoto.tif", "orthophoto.mbtiles", "cutline.gpkg", "dsm.tif", "dtm.tif",
  "georeferenced_model.laz", "textured_model.glb", "splats.rad", "report.pdf", "cameras.json",
  "shots.geojson", "ground_control_points.geojson"];

// The total size in bytes from a reply to a range read: "bytes 0-0/12345" on a 206, or the
// Content-Length of a full reply. NaN when neither can be read.
export function sizeFromResponse(res){
  if (!res || !res.ok || !res.headers) return NaN;
  if (res.status === 206){
    const m = /\/(\d+)\s*$/.exec(res.headers.get("Content-Range") || "");
    return m ? parseInt(m[1], 10) : NaN;
  }
  return parseInt(res.headers.get("Content-Length"), 10);
}

// Sizes in bytes for the given assets. Each file is asked for its first byte only: a HEAD
// request is no cheaper, because the server reads (and gunicorn sends) the whole file for it.
// Never rejects: an asset whose size cannot be read is left out.
export function fetchSizes(task, assets, fetchFn = (typeof fetch !== "undefined" ? fetch : null)){
  if (!fetchFn) return Promise.resolve({});
  const sizes = {};
  const known = AssetDownloads.only(assets.filter(a => SIZED_ASSETS.indexOf(a) !== -1));
  return Promise.all(known.map(entry => {
    const asset = entry.asset;
    const url = entry.downloadUrl(task.project, task.id);
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const opts = {method: "GET", headers: {Range: "bytes=0-0"}, credentials: "same-origin"};
    if (controller) opts.signal = controller.signal;
    return fetchFn(url, opts).then(res => {
      const n = sizeFromResponse(res);
      if (isFinite(n)) sizes[asset] = n;
      // A reply that ignored the range carries the whole file: stop reading it
      if (controller && (!res || res.status !== 206)) controller.abort();
    }).catch(() => {});
  })).then(() => sizes);
}
