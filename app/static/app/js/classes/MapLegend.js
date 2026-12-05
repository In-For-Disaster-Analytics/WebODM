// Fork (UX-45, view-11): a scale bar and a colour legend on the 2D map. Both sit in the
// map's own control container, and the snapshot plugin keeps them in the picture.
//
// The legend lists each visible layer that is drawn with a colour ramp (elevation models and
// plant-health indices): the ramp, and the values at its two ends.

import L from 'leaflet';
import { _, interpolate } from './gettext';
import Utils from './Utils';
import { unitSystem, getUnitSystem, onUnitSystemChanged, offUnitSystemChanged } from './Units';

export const LEGEND_CLASS = 'map-legend';
export const SCALE_CLASS = 'leaflet-control-scale';

function layerParams(layer){
  const url = layer._url || "";
  return Utils.queryParams({search: url.indexOf("?") !== -1 ? url.slice(url.indexOf("?")) : ""});
}

function parseRescale(value){
  if (!value) return null;
  const parts = decodeURIComponent(value).split(",").map(parseFloat);
  return parts.length === 2 && parts.every(isFinite) ? parts : null;
}

function statisticsRange(tmeta){
  const stats = tmeta && tmeta.statistics;
  if (!stats) return null;
  const first = stats[Object.keys(stats)[0]];
  return first && isFinite(first.min) && isFinite(first.max) ? [first.min, first.max] : null;
}

function formatValue(value, isElevation){
  if (isElevation) return unitSystem().elevation(value).toString();
  return String(Math.round(value * 100) / 100);
}

// One entry per visible layer drawn with a colour ramp: {name, stops [[r,g,b]...], min, max}.
export function legendEntries(layers, isVisible){
  const entries = [];
  layers.forEach(layer => {
    if (!isVisible(layer)) return;
    const meta = layer[Symbol.for("meta")] || {};
    const tmeta = layer[Symbol.for("tile-meta")] || {};
    const params = layerParams(layer);
    if (!params.color_map) return;
    const ramp = (tmeta.color_maps || []).find(c => c.key === params.color_map);
    if (!ramp || !ramp.decoded_color_map || ramp.decoded_color_map.length < 2) return;
    const range = parseRescale(params.rescale) || statisticsRange(tmeta);
    if (!range) return;
    const isElevation = meta.type === "dsm" || meta.type === "dtm";
    entries.push({
      name: meta.name || "",
      stops: ramp.decoded_color_map,
      min: formatValue(range[0], isElevation),
      max: formatValue(range[1], isElevation)
    });
  });
  return entries;
}

export function gradientCss(stops){
  return `linear-gradient(to right, ${stops.map((c, i) => `rgb(${c.join(",")}) ${(i / (stops.length - 1) * 100).toFixed(1)}%`).join(", ")})`;
}

// Fill the legend element; returns the signature of what is shown, so callers can skip no-op updates.
export function renderLegend(el, entries, doc = document){
  const signature = JSON.stringify(entries.map(e => [e.name, e.min, e.max, e.stops.length]));
  if (el._signature === signature) return signature;
  el._signature = signature;
  el.innerHTML = "";
  el.style.display = entries.length ? "" : "none";
  entries.forEach(e => {
    const row = doc.createElement('div');
    row.className = 'map-legend-entry';
    const title = doc.createElement('div');
    title.className = 'map-legend-title';
    title.textContent = e.name;
    const bar = doc.createElement('div');
    bar.className = 'map-legend-ramp';
    bar.style.background = gradientCss(e.stops);
    const labels = doc.createElement('div');
    labels.className = 'map-legend-values';
    const lo = doc.createElement('span');
    lo.textContent = e.min;
    const hi = doc.createElement('span');
    hi.textContent = e.max;
    labels.appendChild(lo);
    labels.appendChild(hi);
    row.appendChild(title);
    row.appendChild(bar);
    row.appendChild(labels);
    el.appendChild(row);
  });
  return signature;
}

function scaleOptions(){
  const imperial = getUnitSystem() !== 'metric';
  return {metric: !imperial, imperial, maxWidth: 140, position: 'bottomleft'};
}

// Add the scale bar and the legend to the map. Returns {scale, legend, remove}.
export function installScaleAndLegend(map, getLayers){
  let scale = L.control.scale(scaleOptions()).addTo(map);

  const Legend = L.Control.extend({
    options: {position: 'bottomright'},
    onAdd(){
      const el = L.DomUtil.create('div', LEGEND_CLASS + ' leaflet-control');
      el.setAttribute('role', 'group');
      el.setAttribute('aria-label', _("Legend"));
      L.DomEvent.disableClickPropagation(el);
      return el;
    }
  });
  const legend = new Legend().addTo(map);

  const visible = layer => !!layer._map && !(layer.isHidden && layer.isHidden());
  const refresh = () => renderLegend(legend.getContainer(), legendEntries(getLayers(), visible));
  const rebuildScale = () => {
    scale.remove();
    scale = L.control.scale(scaleOptions()).addTo(map);
  };

  map.on('layeradd layerremove moveend', refresh);
  onUnitSystemChanged(rebuildScale);
  onUnitSystemChanged(refresh);
  // The ramp's ends change when a layer's histogram is edited, which does not tell the map
  const timer = setInterval(refresh, 1000);
  refresh();

  return {
    legend,
    refresh,
    remove(){
      clearInterval(timer);
      map.off('layeradd layerremove moveend', refresh);
      offUnitSystemChanged(rebuildScale);
      offUnitSystemChanged(refresh);
      scale.remove();
      legend.remove();
    }
  };
}
