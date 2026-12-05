// Fork (UX-46, share-5): keep the map view in a share link. The link ends in
// "#map=zoom/lat/lng"; the map reads it when it opens. Pure functions over a Leaflet map.

const PREFIX = "#map=";

const inRange = (n, min, max) => isFinite(n) && n >= min && n <= max;

export function viewHashFromMap(map){
  if (!map || typeof map.getCenter !== "function" || typeof map.getZoom !== "function") return "";
  const c = map.getCenter();
  const zoom = map.getZoom();
  if (!c || !isFinite(zoom)) return "";
  return `${PREFIX}${Math.round(zoom)}/${c.lat.toFixed(5)}/${c.lng.toFixed(5)}`;
}

export function parseViewHash(hash){
  if (typeof hash !== "string" || hash.indexOf(PREFIX) !== 0) return null;
  const parts = hash.slice(PREFIX.length).split("/");
  if (parts.length !== 3) return null;
  const [zoom, lat, lng] = parts.map(Number);
  if (!inRange(zoom, 0, 30) || !inRange(lat, -90, 90) || !inRange(lng, -180, 180)) return null;
  return { zoom, lat, lng };
}

// Moves the map to the view in `hash`. Returns false, and leaves the map alone, when the
// hash holds no valid view.
export function applyViewHash(map, hash){
  const view = parseViewHash(hash);
  if (!view || !map) return false;
  map.setView([view.lat, view.lng], view.zoom);
  return true;
}

// Only web links: the CKAN address comes from the server, but a link is never built from
// anything else than http(s).
export function safeLink(url){
  return typeof url === "string" && /^https?:\/\//i.test(url) ? url : "";
}
