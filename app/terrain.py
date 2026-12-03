"""
Terrain under the point cloud.

Builds a small height grid of the ground around a task from DEMs registered in the
DSO STAC API (for Texas: the ``texas-terrain-1m`` county DTMs on Corral), already in
the point cloud's scene frame, so the 3D view can draw the surface the UAS cloud was
flown over. Design: odm-suite ``docs/design/2026-12-03-terrain-stac-uas-viewer.md``,
Part B.

The build runs on the Celery worker (``worker.tasks.build_terrain``) and caches two
files under the task's assets, ``terrain/terrain.json`` and ``terrain/heights.bin``
(little-endian float32, row-major, row 0 is the north edge, NaN for nodata). The API
view (``app.api.terrain``) serves the JSON and enqueues builds; the heights file is
served by the ordinary task-assets endpoint.

Steps, in order (each raises :class:`TerrainError` with a reason the viewer shows):
frame, footprint, discovery, read and warp, vertical datum, offset, write.
"""
import hashlib
import json
import logging
import math
import os
import re
import time
from datetime import datetime, timezone as dt_timezone

import numpy as np
import requests
from django.core.cache import cache
from django.conf import settings

logger = logging.getLogger('app.logger')

TERRAIN_DIR = 'terrain'
JSON_NAME = 'terrain.json'
HEIGHTS_NAME = 'heights.bin'
TERRAIN_KEYWORD = 'dso:terrain-dem'   # Collections that hold terrain DEMs advertise this keyword
DATUMS = ('ellipsoidal', 'orthometric')
FRAME_TOLERANCE_M = 20000.0           # EPT bounds minus RTC offset must lie this close to the origin
EXTENT_TOLERANCE_DEG = 0.01           # footprint vs task extents cross-check
STAC_TIMEOUT = 60
COLLECTIONS_CACHE_SECONDS = 3600
DISCOVERY_CACHE_SECONDS = 3600

#: GDAL settings for header-and-window reads of remote COGs.
GDAL_ENV = {
    'GDAL_DISABLE_READDIR_ON_OPEN': 'EMPTY_DIR',
    'CPL_VSIL_CURL_ALLOWED_EXTENSIONS': '.tif,.tiff,.json',
    'GDAL_HTTP_TIMEOUT': '120',
    'GDAL_HTTP_MAX_RETRY': '3',
    'GDAL_HTTP_RETRY_DELAY': '2',
    'VSI_CACHE': 'TRUE',
}


class TerrainError(Exception):
    """A build failure with a reason meant for the person looking at the 3D view."""


def is_enabled():
    return bool(getattr(settings, 'STAC_API_URL', ''))


# --- cache files ---------------------------------------------------------------

def terrain_path(task, *args):
    return task.assets_path(TERRAIN_DIR, *args)


def read_cached(task):
    """The cached ``terrain.json`` as a dict, or None."""
    path = terrain_path(task, JSON_NAME)
    if not os.path.isfile(path):
        return None
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        logger.warning("Unreadable terrain cache for task %s", task.id)
        return None


def clear(task):
    """Remove the cached terrain of a task (called when its assets are rebuilt)."""
    import shutil
    shutil.rmtree(terrain_path(task), ignore_errors=True)


def _write_atomic(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, path)


def _now_iso():
    return datetime.now(dt_timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _parse_iso(value):
    try:
        return datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt_timezone.utc)
    except (TypeError, ValueError):
        return None


def error_expired(doc):
    """A cached failure is retried once it is older than ``TERRAIN_ERROR_TTL`` seconds."""
    generated = _parse_iso((doc or {}).get('generated_at'))
    if generated is None:
        return True
    age = (datetime.now(dt_timezone.utc) - generated).total_seconds()
    return age > settings.TERRAIN_ERROR_TTL


# --- build coordination (Redis, best effort) -----------------------------------

def _redis():
    try:
        import redis
        return redis.Redis.from_url(settings.CELERY_BROKER_URL)
    except Exception:  # no broker configured (tests), or redis not importable
        return None


def building_key(task_id):
    return 'terrain:building:%s' % task_id


def mark_building(task_id, ttl=None):
    """Claim the per-task build marker. True when this caller should enqueue a build;
    False when one is already pending. Without Redis every caller enqueues."""
    r = _redis()
    if r is None:
        return True
    try:
        return bool(r.set(building_key(task_id), str(time.time()), nx=True, ex=ttl or settings.TERRAIN_BUILD_TIME_LIMIT + 60))
    except Exception:
        return True


def is_building(task_id):
    r = _redis()
    if r is None:
        return False
    try:
        return bool(r.exists(building_key(task_id)))
    except Exception:
        return False


def release_building(task_id):
    r = _redis()
    if r is None:
        return
    try:
        r.delete(building_key(task_id))
    except Exception:
        pass


# --- step 1: frame --------------------------------------------------------------

def _read_json(path):
    if not os.path.isfile(path):
        return None
    with open(path) as f:
        return json.load(f)


def read_rtc_offset(task):
    """The georeferencing offset the point cloud was shifted by (``coords.txt`` line 2,
    or the legacy ``odm_georeferencing_model_geo.txt``). Missing means unknown, never zero."""
    candidates = (
        task.assets_path('odm_georeferencing', 'odm_georeferencing_model_geo.txt'),
        task.assets_path('odm_georeferencing', 'coords.txt'),
    )
    for path in candidates:
        if not os.path.isfile(path):
            continue
        with open(path) as f:
            lines = f.read().splitlines()
        if len(lines) < 2:
            raise TerrainError("The georeferencing file is malformed")
        try:
            x, y = [float(v) for v in lines[1].split()[:2]]
        except ValueError:
            raise TerrainError("The georeferencing file is malformed")
        return [x, y], os.path.basename(path)
    raise TerrainError("The point cloud's georeferencing offset (coords.txt) is missing")


def read_frame(task):
    """CRS, bounds and RTC offset of the task's point cloud.

    Returns ``{'crs', 'bounds': [minx, miny, minz, maxx, maxy, maxz], 'frame_source',
    'rtc_offset': [x, y], 'offset_source'}``. The EPT is preferred; a legacy Potree
    ``cloud.js`` (no projection of its own) takes the CRS from the task row.
    """
    crs = bounds = source = None
    ept = _read_json(task.assets_path('entwine_pointcloud', 'ept.json'))
    if ept:
        srs = ept.get('srs') or {}
        if srs.get('authority') and srs.get('horizontal'):
            crs = '%s:%s' % (srs['authority'], srs['horizontal'])
        elif srs.get('wkt'):
            crs = srs['wkt']
        bounds = ept.get('boundsConforming') or ept.get('bounds')
        source = 'ept'
    else:
        cloud = _read_json(task.assets_path('potree_pointcloud', 'cloud.js'))
        if cloud:
            bb = cloud.get('tightBoundingBox') or cloud.get('boundingBox') or {}
            bounds = [bb.get(k) for k in ('lx', 'ly', 'lz', 'ux', 'uy', 'uz')]
            crs = (cloud.get('projection') or '').strip() or None
            source = 'potree'
    if bounds is None or any(v is None for v in bounds):
        raise TerrainError("This task has no point cloud to place the terrain under")
    if not crs:
        if task.epsg:
            crs = 'EPSG:%d' % task.epsg
        elif task.wkt:
            crs = task.wkt
        else:
            raise TerrainError("The point cloud is not georeferenced")
        source += '+task'
    offset, offset_source = read_rtc_offset(task)

    # Cross-check 1: the cloud minus its offset must sit near the scene origin.
    minx, miny, _, maxx, maxy, _ = bounds
    ox, oy = offset
    if max(abs(minx - ox), abs(maxx - ox), abs(miny - oy), abs(maxy - oy)) > FRAME_TOLERANCE_M:
        raise TerrainError("The point cloud's frame does not match its georeferencing offset")

    frame = {'crs': crs, 'bounds': [float(v) for v in bounds], 'frame_source': source,
             'rtc_offset': [float(ox), float(oy)], 'offset_source': offset_source}

    # Cross-check 2: the cloud must overlap the task's own 2D extents when those exist.
    extent = task.get_extent()
    if extent:
        w, s, e, n = footprint_bbox_4326(frame, 0.0)
        if e < extent[0] - EXTENT_TOLERANCE_DEG or w > extent[2] + EXTENT_TOLERANCE_DEG or \
           n < extent[1] - EXTENT_TOLERANCE_DEG or s > extent[3] + EXTENT_TOLERANCE_DEG:
            raise TerrainError("The point cloud does not overlap the task's map extents; its frame is not trusted")
    return frame


def spatial_refs(task):
    """Set of ``gps`` / ``gcp`` / ``alignment`` from the ODM report, or None when the
    report is missing (then GCP use is unknown, not absent)."""
    stats = task.get_statistics() or {}
    if not stats:
        return None
    return set(stats.get('spatial_refs') or [])


def default_datum(refs):
    """Clouds flown without ground control carry ellipsoidal heights; with GCPs they are
    usually orthometric already. Unknown counts as no GCPs."""
    return 'orthometric' if refs and 'gcp' in refs else 'ellipsoidal'


# --- step 2: footprint ----------------------------------------------------------

def footprint_bounds(frame, buffer_frac, max_area_km2):
    """Buffered bounds in the cloud CRS, clipped around the centre to ``max_area_km2``.
    Returns ``(minx, miny, maxx, maxy, clipped)``."""
    minx, miny, _, maxx, maxy, _ = frame['bounds']
    b = buffer_frac * max(maxx - minx, maxy - miny)
    minx, miny, maxx, maxy = minx - b, miny - b, maxx + b, maxy + b
    w, h = maxx - minx, maxy - miny
    clipped = False
    if max_area_km2 and w * h / 1e6 > max_area_km2:
        scale = math.sqrt(max_area_km2 * 1e6 / (w * h))
        cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
        w, h = w * scale, h * scale
        minx, maxx, miny, maxy = cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2
        clipped = True
    return minx, miny, maxx, maxy, clipped


def footprint_bbox_4326(frame, buffer_frac, max_area_km2=None, bounds=None):
    """EPSG:4326 bbox of the footprint, densified along the edges."""
    from pyproj import Transformer
    if bounds is None:
        minx, miny, maxx, maxy, _ = footprint_bounds(frame, buffer_frac, max_area_km2)
    else:
        minx, miny, maxx, maxy = bounds
    xs = np.linspace(minx, maxx, 9)
    ys = np.linspace(miny, maxy, 9)
    ex = np.concatenate([xs, xs, np.full(9, minx), np.full(9, maxx)])
    ey = np.concatenate([np.full(9, miny), np.full(9, maxy), ys, ys])
    t = Transformer.from_crs(frame['crs'], 'EPSG:4326', always_xy=True)
    lons, lats = t.transform(ex, ey)
    return [float(np.min(lons)), float(np.min(lats)), float(np.max(lons)), float(np.max(lats))]


# --- step 3: discovery ----------------------------------------------------------

def _stac_get(path, **kw):
    r = requests.get(settings.STAC_API_URL + path, timeout=STAC_TIMEOUT, **kw)
    r.raise_for_status()
    return r.json()


def terrain_collections():
    """Collection ids to search: ``WO_TERRAIN_COLLECTIONS`` when set, else every
    Collection on the API whose keywords include ``dso:terrain-dem`` (cached 1 h)."""
    configured = (settings.TERRAIN_COLLECTIONS or 'auto').strip()
    if configured and configured != 'auto':
        return [c.strip() for c in configured.split(',') if c.strip()]
    key = 'terrain:collections:%s' % hashlib.sha1(settings.STAC_API_URL.encode()).hexdigest()
    ids = cache.get(key)
    if ids is None:
        colls = _stac_get('/collections').get('collections', [])
        ids = sorted(c['id'] for c in colls if TERRAIN_KEYWORD in (c.get('keywords') or []))
        cache.set(key, ids, COLLECTIONS_CACHE_SECONDS)
    return ids


def discover_items(bbox):
    """Terrain Items intersecting ``bbox`` (EPSG:4326), as
    ``[{'id', 'collection', 'updated', 'href', 'vertical_datum', 'title'}]``, cached 1 h per bbox."""
    collections = terrain_collections()
    if not collections:
        return [], []
    key = 'terrain:items:%s' % hashlib.sha1(json.dumps([collections, [round(v, 4) for v in bbox]]).encode()).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return collections, cached
    items, body, pages = [], {'collections': collections, 'bbox': bbox, 'limit': 50}, 0
    url = settings.STAC_API_URL + '/search'
    while url and pages < 5:
        r = requests.post(url, json=body, timeout=STAC_TIMEOUT)
        r.raise_for_status()
        page = r.json()
        for f in page.get('features', []):
            href = ((f.get('assets') or {}).get('dtm') or {}).get('href')
            if not href:
                continue
            p = f.get('properties') or {}
            items.append({
                'id': f['id'], 'collection': f.get('collection'), 'updated': p.get('updated'),
                'href': href, 'vertical_datum': p.get('terrain:vertical_datum'),
                'surface': p.get('terrain:surface'), 'title': p.get('title'),
                'gsd': p.get('gsd'),
            })
        nxt = next((l for l in page.get('links', []) if l.get('rel') == 'next'), None)
        url, body, pages = (nxt.get('href'), nxt.get('body') or body, pages + 1) if nxt else (None, None, pages + 1)
    items.sort(key=lambda i: i['id'])
    cache.set(key, items, DISCOVERY_CACHE_SECONDS)
    return collections, items


# --- step 4: read and warp -------------------------------------------------------

def target_grid(bounds, source_res, max_grid):
    """A regular grid over ``bounds`` whose longer side has at most ``max_grid`` cells
    and whose cell is never finer than the source. Returns ``(transform, width, height, cell)``."""
    from rasterio.transform import from_origin
    minx, miny, maxx, maxy = bounds
    longer = max(maxx - minx, maxy - miny)
    cell = max(float(source_res or 0.0), longer / float(max_grid))
    width = max(1, int(math.ceil((maxx - minx) / cell)))
    height = max(1, int(math.ceil((maxy - miny) / cell)))
    return from_origin(minx, maxy, cell, cell), width, height, cell


def read_terrain(items, crs, transform, width, height):
    """Mosaic the Items' DTMs onto the target grid (nodata-aware, first valid value
    wins). Returns a float32 array with NaN where no Item has data, and the finest
    source resolution seen."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT
    out = np.full((height, width), np.nan, dtype=np.float32)
    finest = None
    with rasterio.Env(**GDAL_ENV):
        for item in items:
            href = item['href']
            src_path = '/vsicurl/' + href if href.startswith(('http://', 'https://')) else href
            with rasterio.open(src_path) as src:
                res = float(max(abs(src.res[0]), abs(src.res[1])))
                finest = res if finest is None else min(finest, res)
                nodata = src.nodata if src.nodata is not None else -9999.0
                with WarpedVRT(src, crs=crs, transform=transform, width=width, height=height,
                               resampling=Resampling.average, src_nodata=nodata, nodata=nodata,
                               dtype='float32') as vrt:
                    data = vrt.read(1, masked=True)
            take = np.isnan(out) & ~np.ma.getmaskarray(data)
            out[take] = np.asarray(data, dtype=np.float32)[take]
    return out, finest


def source_resolution(items):
    """Coarsest ``gsd`` the Items declare, used to size the grid before any file is opened."""
    gsds = [float(i['gsd']) for i in items if i.get('gsd')]
    return max(gsds) if gsds else None


# --- step 5: vertical datum --------------------------------------------------------

_GEOID_DIR_ADDED = None


def _ensure_geoid_dir():
    """Make the geoid grid visible to pyproj. ``PROJ_DATA`` in the environment does not
    reach the pyproj wheel (it pins its bundled data directory), so the directory from
    ``WO_TERRAIN_GEOID_DIR`` is appended here, once per process."""
    global _GEOID_DIR_ADDED
    import pyproj
    d = settings.TERRAIN_GEOID_DIR
    if d and d != _GEOID_DIR_ADDED and os.path.isdir(d):
        pyproj.datadir.append_data_dir(d)
        _GEOID_DIR_ADDED = d


def geoid_transformer():
    """The ellipsoidal-to-NAVD88 operation, or ``(None, reason)`` when PROJ can only
    offer a ballpark (no grid) operation. Fail closed: a ballpark N is 0, which would
    draw the terrain 25 m wrong without saying so."""
    from pyproj.transformer import TransformerGroup
    _ensure_geoid_dir()
    tg = TransformerGroup('EPSG:6319', 'EPSG:6318+5703', always_xy=True)
    if not tg.transformers:
        return None, "no geoid operation available"
    t = tg.transformers[0]
    desc = (t.description or '').lower()
    ballpark = 'ballpark' in desc or (t.accuracy is not None and t.accuracy < 0)
    grids = [(g.short_name, g.available) for op in (t.operations or []) for g in getattr(op, 'grids', [])]
    if ballpark or not grids or not all(a for _, a in grids):
        return None, "geoid grid not available on the worker (%s)" % (', '.join(n for n, _ in grids) or 'no grid')
    return t, None


def geoid_separation(lons, lats):
    """Per-point geoid separation N = h - H (metres; about -22 to -27 m in Texas).

    Returns ``(N array or None, info)`` where ``info`` has ``applied``, ``reason`` and
    ``source``. Falls back to the constant ``WO_TERRAIN_GEOID_SHIFT`` when set and the
    grid is missing, and says so.
    """
    t, reason = geoid_transformer()
    if t is not None:
        _, _, H = t.transform(np.asarray(lons, dtype=float), np.asarray(lats, dtype=float), np.zeros(len(lons)))
        return -np.asarray(H, dtype=np.float64), {'applied': True, 'reason': None, 'source': 'geoid_grid'}
    shift = settings.TERRAIN_GEOID_SHIFT
    if shift not in (None, ''):
        try:
            n = float(shift)
        except ValueError:
            return None, {'applied': False, 'reason': "WO_TERRAIN_GEOID_SHIFT is not a number", 'source': None}
        return np.full(len(lons), n), {'applied': True, 'reason': "constant shift from WO_TERRAIN_GEOID_SHIFT; %s" % reason,
                                       'source': 'constant'}
    return None, {'applied': False, 'reason': reason, 'source': None}


def cell_centres_4326(crs, transform, width, height):
    """Lon/lat of every cell centre, as flat arrays."""
    from pyproj import Transformer
    cols = np.arange(width) + 0.5
    rows = np.arange(height) + 0.5
    cc, rr = np.meshgrid(cols, rows)
    xs = transform.c + transform.a * cc + transform.b * rr
    ys = transform.f + transform.d * cc + transform.e * rr
    t = Transformer.from_crs(crs, 'EPSG:4326', always_xy=True)
    lons, lats = t.transform(xs.ravel(), ys.ravel())
    return np.asarray(lons), np.asarray(lats)


# --- parameters and staleness ---------------------------------------------------

def build_params(datum):
    return {
        'collections': settings.TERRAIN_COLLECTIONS,
        'buffer': settings.TERRAIN_BUFFER,
        'max_grid': settings.TERRAIN_MAX_GRID,
        'max_area_km2': settings.TERRAIN_MAX_AREA_KM2,
        'datum': datum,
        'geoid_dir': settings.TERRAIN_GEOID_DIR if settings.TERRAIN_GEOID_DIR and os.path.isdir(settings.TERRAIN_GEOID_DIR) else None,
        'geoid_shift': settings.TERRAIN_GEOID_SHIFT or None,
    }


def params_hash(params, items):
    payload = {'params': params, 'items': sorted((i['collection'], i['id'], i.get('updated')) for i in items)}
    return hashlib.sha1(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def is_stale(task, doc):
    """A ready cache is stale when the settings it was built with changed, or when the
    terrain Items for its footprint changed upstream (discovery is cached for an hour,
    so this costs at most one STAC search per task per hour)."""
    if (doc or {}).get('status') != 'ready':
        return False
    params = dict(doc.get('params') or {})
    if not params:
        return True
    if build_params(params.get('datum')) != params:
        return True
    bbox = doc.get('bbox')
    if not bbox:
        return False
    try:
        _, items = discover_items(bbox)
    except requests.RequestException:
        return False  # the API is unreachable: keep serving what we have
    return params_hash(params, items) != doc.get('params_hash')


# --- the build -------------------------------------------------------------------

def build(task, datum=None):
    """Build and cache the terrain of ``task``; returns the ``terrain.json`` document.

    Failures with a reason are cached as ``{"status": "error", "detail": ...}`` so a
    broken site is not retried on every poll (see :func:`error_expired`).
    """
    started = time.time()
    try:
        doc = _build(task, datum)
    except TerrainError as e:
        doc = {'status': 'error', 'detail': str(e), 'generated_at': _now_iso()}
    except requests.RequestException as e:
        logger.warning("Terrain build for task %s: STAC API unreachable: %s", task.id, e)
        doc = {'status': 'error', 'detail': "The terrain catalog could not be reached", 'generated_at': _now_iso()}
    except Exception as e:
        logger.exception("Terrain build for task %s failed", task.id)
        doc = {'status': 'error', 'detail': "Terrain build failed: %s" % e, 'generated_at': _now_iso()}
    doc['build_seconds'] = round(time.time() - started, 2)
    _write_atomic(terrain_path(task, JSON_NAME), json.dumps(doc).encode())
    return doc


def _build(task, datum):
    if datum is None:
        datum = default_datum(spatial_refs(task))
    if datum not in DATUMS:
        raise TerrainError("Unknown datum %r" % datum)
    refs = spatial_refs(task)

    frame = read_frame(task)
    minx, miny, maxx, maxy, clipped = footprint_bounds(frame, settings.TERRAIN_BUFFER, settings.TERRAIN_MAX_AREA_KM2)
    bbox = footprint_bbox_4326(frame, 0.0, bounds=(minx, miny, maxx, maxy))

    collections, items = discover_items(bbox)
    if not collections:
        raise TerrainError("No terrain collections are registered on the catalog")
    if not items:
        raise TerrainError("No terrain is registered for this area")

    transform, width, height, cell = target_grid((minx, miny, maxx, maxy), source_resolution(items), settings.TERRAIN_MAX_GRID)
    heights, finest = read_terrain(items, frame['crs'], transform, width, height)
    if finest and finest > cell:
        # the declared gsd undersold the files: rebuild the grid no finer than the source
        transform, width, height, cell = target_grid((minx, miny, maxx, maxy), finest, settings.TERRAIN_MAX_GRID)
        heights, _ = read_terrain(items, frame['crs'], transform, width, height)
    if not np.isfinite(heights).any():
        raise TerrainError("The terrain has no data under this task")

    datums = sorted({i.get('vertical_datum') for i in items if i.get('vertical_datum')})
    vertical = {'source_datum': datums[0] if len(datums) == 1 else (datums or None), 'target': datum,
                'geoid_n_m': None, 'applied': False, 'reason': None}
    if datum == 'ellipsoidal':
        lons, lats = cell_centres_4326(frame['crs'], transform, width, height)
        n, info = geoid_separation(lons, lats)
        vertical.update({k: info[k] for k in ('applied', 'reason')})
        vertical['source'] = info.get('source')
        if n is not None:
            # h = H + N: orthometric terrain onto the ellipsoid means adding N (negative here)
            heights = heights + n.reshape(height, width).astype(np.float32)
            vertical['geoid_n_m'] = round(float(n[len(n) // 2]), 3)
    else:
        vertical['reason'] = "orthometric heights kept; the cloud is assumed to be on the geoid (ground control)"

    ox, oy = frame['rtc_offset']
    params = build_params(datum)
    doc = {
        'status': 'ready',
        'collection_ids': collections,
        'items': [{'id': i['id'], 'collection': i['collection'], 'updated': i.get('updated'),
                   'title': i.get('title'), 'surface': i.get('surface')} for i in items],
        'crs': frame['crs'],
        'origin': [float(transform.c - ox), float(transform.f - oy)],   # NW corner, scene coordinates
        'cell_size': float(cell),
        'width': int(width), 'height': int(height),
        'row_order': 'north-first',
        'nodata': 'NaN',
        'rtc_offset': [ox, oy],
        'frame_source': frame['frame_source'],
        'offset_source': frame['offset_source'],
        'spatial_refs': sorted(refs) if refs is not None else None,
        'vertical': vertical,
        'horizontal_note': "NAD83(2011) to WGS 84: up to 2 m residual" if 'EPSG:326' in frame['crs'] or 'WGS 84' in frame['crs'] else None,
        'bbox': bbox,
        'clipped': clipped,
        'z_range': [float(np.nanmin(heights)), float(np.nanmax(heights))],
        'params': params,
        'params_hash': params_hash(params, items),
        'heights_url': '%s/%s' % (TERRAIN_DIR, HEIGHTS_NAME),
        'generated_at': _now_iso(),
    }
    _write_atomic(terrain_path(task, HEIGHTS_NAME), np.ascontiguousarray(heights, dtype='<f4').tobytes())
    return doc
