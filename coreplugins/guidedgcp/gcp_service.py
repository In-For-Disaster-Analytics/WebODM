"""Validation and image suggestions for the task-aware GCP editor.

Only confirmed image observations are written to an ODM GCP file. Candidate
positions are advisory and are never persisted by this module.
"""

import csv
import io
import json
import math
import os
import re


IMAGE_EXTENSIONS = frozenset(('.jpg', '.jpeg', '.png', '.tif', '.tiff'))
POINT_ID = re.compile(r'^[A-Za-z0-9_.-]{1,64}$')
MAX_IMAGES = 10000
MAX_POINTS = 5000
MAX_OBSERVATIONS = 100000
MAX_CSV_BYTES = 1024 * 1024
MAX_CSV_ROWS = 5000
MAX_IMAGE_PIXELS = 100_000_000
MAX_CROP_SIDE = 2048
MAX_CANDIDATES = 100
# Views of a point closer than this angle (seen from the point) show it almost
# identically and add little to triangulation; consecutive frames of a survey
# flight are often 2 to 3 degrees apart.
SIMILAR_VIEW_DEGREES = 10.0


def _finite(value, field):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('%s must be a number' % field)
    if not math.isfinite(number):
        raise ValueError('%s must be finite' % field)
    return number


def _crs(value):
    if not isinstance(value, str) or not re.fullmatch(r'EPSG:[0-9]{3,6}', value.upper()):
        raise ValueError('An EPSG CRS is required')
    code = int(value.split(':', 1)[1])
    if not 100 <= code <= 999999:
        raise ValueError('Invalid EPSG CRS')
    # Rasterio is part of WebODM. Import lazily so format-only tests can run
    # outside the Docker environment.
    try:
        from rasterio.crs import CRS
        CRS.from_epsg(code)
    except ImportError:
        pass
    except Exception:
        raise ValueError('Invalid EPSG CRS')
    return 'EPSG:%s' % code


def _image_name(filename):
    return isinstance(filename, str) and bool(filename) and '%20' not in filename.lower() and filename == os.path.basename(filename) and not any(
        c in filename for c in ('/', '\\', '\n', '\r', '\t', '\0'))


def _image_paths(task):
    """Yield regular, image-only input files without following symlinks."""
    root = task.task_path()
    try:
        entries = list(os.scandir(root))
    except FileNotFoundError:
        return []
    if len(entries) > MAX_IMAGES + 100:
        raise ValueError('Too many task files')
    result = []
    for entry in entries:
        if (entry.is_symlink() or not entry.is_file(follow_symlinks=False)
                or not _image_name(entry.name)
                or os.path.splitext(entry.name)[1].lower() not in IMAGE_EXTENSIONS):
            continue
        result.append((entry.name, entry.path))
    if len(result) > MAX_IMAGES:
        raise ValueError('Too many images')
    return sorted(result, key=lambda p: p[0].casefold())


def _dms(value):
    if not isinstance(value, (tuple, list)) or len(value) != 3:
        return None
    try:
        return float(value[0]) + float(value[1]) / 60 + float(value[2]) / 3600
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _gps_from_exif(image):
    try:
        exif = image.getexif()
        gps = exif.get_ifd(34853)
        lat = _dms(gps.get(2))
        lon = _dms(gps.get(4))
        if lat is None or lon is None:
            return None
        lat_ref = gps.get(1, 'N')
        lon_ref = gps.get(3, 'E')
        if isinstance(lat_ref, bytes):
            lat_ref = lat_ref.decode('ascii', 'ignore')
        if isinstance(lon_ref, bytes):
            lon_ref = lon_ref.decode('ascii', 'ignore')
        lat *= -1 if str(lat_ref).upper() == 'S' else 1
        lon *= -1 if str(lon_ref).upper() == 'W' else 1
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return None
        alt = gps.get(6)
        try:
            alt = float(alt) if alt is not None else None
            if alt is not None and int(gps.get(5, 0)) == 1:
                alt = -alt
            if alt is not None and not math.isfinite(alt):
                alt = None
        except (TypeError, ValueError, ZeroDivisionError):
            alt = None
        return {'lon': lon, 'lat': lat, 'alt': alt}
    except (AttributeError, TypeError, ValueError, KeyError):
        return None


INVENTORY_CACHE_VERSION = 1


def _inventory_cache_path(task):
    """Private per-task cache file, or None outside a WebODM install (unit tests)."""
    task_id = getattr(task, 'id', None)
    if task_id is None:
        return None
    try:
        from app.plugins.functions import get_plugins_persistent_path
        return get_plugins_persistent_path('guidedgcp', 'inventory', '%s.json' % task_id)
    except Exception:
        return None


def _read_image_entry(filename, path):
    from PIL import Image, UnidentifiedImageError
    try:
        with Image.open(path) as image:
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                return None
            return {'filename': filename, 'width': width, 'height': height, 'gps': _gps_from_exif(image)}
    except (OSError, ValueError, UnidentifiedImageError):
        return None


def image_inventory(task):
    """Image dimensions and EXIF location for the task's source images.

    Reading every header is slow on network storage (several seconds per hundred
    images on a cold cache), so entries are cached per task and re-read only for
    files whose size or modification time changed.
    """
    cache_path = _inventory_cache_path(task)
    cached = {}
    if cache_path and os.path.isfile(cache_path):
        try:
            with open(cache_path, encoding='utf-8') as fd:
                stored = json.load(fd)
            if stored.get('version') == INVENTORY_CACHE_VERSION and isinstance(stored.get('files'), dict):
                cached = stored['files']
        except (OSError, ValueError, AttributeError):
            cached = {}
    files = {}
    inventory = []
    changed = False
    for filename, path in _image_paths(task):
        try:
            stat = os.stat(path, follow_symlinks=False)
        except OSError:
            continue
        signature = [stat.st_size, stat.st_mtime_ns]
        hit = cached.get(filename)
        if isinstance(hit, dict) and hit.get('signature') == signature and 'entry' in hit:
            entry = hit['entry']
        else:
            entry = _read_image_entry(filename, path)
            changed = True
        files[filename] = {'signature': signature, 'entry': entry}
        if entry is not None:
            inventory.append(entry)
    if cache_path and (changed or set(files) != set(cached)):
        try:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            temporary = cache_path + '.tmp%d' % os.getpid()
            with open(temporary, 'w', encoding='utf-8') as fd:
                json.dump({'version': INVENTORY_CACHE_VERSION, 'files': files}, fd)
            os.replace(temporary, cache_path)
        except OSError:
            pass
    return inventory


def _column(headers, mapping, key, aliases, required=True):
    selected = (mapping or {}).get(key)
    if selected:
        if selected not in headers:
            raise ValueError('Missing mapped column: %s' % selected)
        return selected
    for name in aliases:
        if name in headers:
            return name
    if required:
        raise ValueError('Missing %s column' % key)
    return None


def preview_csv(file, crs, mapping=None):
    """Parse a bounded survey CSV without writing to disk."""
    _crs(crs)
    data = file.read(MAX_CSV_BYTES + 1) if hasattr(file, 'read') else file
    if isinstance(data, str):
        data = data.encode('utf-8')
    if not isinstance(data, bytes) or len(data) > MAX_CSV_BYTES:
        raise ValueError('CSV exceeds 1 MB limit')
    try:
        content = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ValueError('CSV must be UTF-8')
    rows = csv.DictReader(io.StringIO(content))
    if not rows.fieldnames:
        raise ValueError('CSV needs a header')
    headers = [h.strip().lower() if h else '' for h in rows.fieldnames]
    if len(headers) != len(set(headers)):
        raise ValueError('Duplicate CSV header')
    normalized_mapping = {}
    for source, normalized in zip(rows.fieldnames, headers):
        normalized_mapping[source] = normalized
    name_col = _column(headers, mapping, 'id', ('id', 'point_id', 'name', 'label'))
    x_col = _column(headers, mapping, 'x', ('x', 'lon', 'longitude', 'easting'))
    y_col = _column(headers, mapping, 'y', ('y', 'lat', 'latitude', 'northing'))
    z_col = _column(headers, mapping, 'z', ('z', 'elevation', 'altitude', 'height'), False)
    role_col = _column(headers, mapping, 'role', ('role', 'type'), False)
    result, errors, seen = [], [], {}
    for line_number, raw in enumerate(rows, 2):
        if line_number > MAX_CSV_ROWS + 1:
            raise ValueError('CSV exceeds row limit')
        row = {normalized_mapping.get(k, ''): (v or '').strip() for k, v in raw.items() if k is not None}
        try:
            identifier = row.get(name_col, '')
            role = (row.get(role_col, '') if role_col else '').lower()
            if identifier.upper().startswith('CHK-'):
                identifier = identifier[4:]
                role = 'checkpoint'
            if not POINT_ID.fullmatch(identifier) or identifier.upper().startswith('CHK-'):
                raise ValueError('Invalid point ID')
            if role in ('', 'gcp', 'control'):
                role = 'gcp'
            elif role in ('checkpoint', 'check'):
                role = 'checkpoint'
            else:
                raise ValueError('Invalid role')
            x = _finite(row.get(x_col), 'X')
            y = _finite(row.get(y_col), 'Y')
            z_raw = row.get(z_col, '') if z_col else ''
            z = _finite(z_raw, 'Z') if z_raw else None
            key = identifier.casefold()
            coords = (x, y, z, role)
            if key in seen:
                if seen[key] != coords:
                    raise ValueError('Duplicate ID has conflicting coordinates or role')
                raise ValueError('Duplicate point ID')
            seen[key] = coords
            result.append({
                'id': identifier, 'x': x, 'y': y, 'z': z, 'role': role,
                'source': 'survey', 'source_detail': 'Imported survey CSV',
                'observations': [],
            })
        except ValueError as exc:
            errors.append({'row': line_number, 'error': str(exc)})
    return {'rows': result, 'errors': errors}


def validate_draft(task, payload):
    """Normalize draft data; allow incomplete points, but not unsafe values."""
    if not isinstance(payload, dict):
        raise ValueError('Draft must be an object')
    crs = _crs(payload.get('crs'))
    vertical_datum = payload.get('vertical_datum', 'unknown')
    z_units = payload.get('z_units', 'unknown')
    if vertical_datum not in ('ellipsoidal', 'orthometric', 'unknown'):
        raise ValueError('Invalid vertical datum')
    if z_units not in ('m', 'ft', 'unknown'):
        raise ValueError('Invalid height units')
    points = payload.get('points')
    if not isinstance(points, list) or len(points) > MAX_POINTS:
        raise ValueError('Invalid point list')
    images = {i['filename']: i for i in image_inventory(task)}
    ids, normalized, observation_count = set(), [], 0
    for point in points:
        if not isinstance(point, dict):
            raise ValueError('Invalid point')
        identifier = point.get('id')
        if not isinstance(identifier, str) or not POINT_ID.fullmatch(identifier) or identifier.upper().startswith('CHK-'):
            raise ValueError('Invalid point ID')
        if identifier.casefold() in ids:
            raise ValueError('Duplicate point ID')
        ids.add(identifier.casefold())
        source = point.get('source')
        if source not in ('survey', 'manual', 'map'):
            raise ValueError('Invalid coordinate source')
        source_detail = point.get('source_detail')
        if (not isinstance(source_detail, str) or not source_detail.strip()
                or len(source_detail) > 256 or any(c in source_detail for c in '\r\n\0')):
            raise ValueError('Coordinate source detail is required')
        if source != 'survey' and ('orthophoto' in source_detail.strip().lower()
                                   or source_detail.strip().lower() == 'dsm'):
            raise ValueError('Coordinates must come from an external source')
        role = point.get('role', 'gcp')
        if role not in ('gcp', 'checkpoint') or (role == 'checkpoint' and source != 'survey'):
            raise ValueError('Only surveyed points can be checkpoints')
        x = _finite(point.get('x'), 'X')
        y = _finite(point.get('y'), 'Y')
        z = None if point.get('z') in (None, '') else _finite(point.get('z'), 'Z')
        if z is not None and ('vertical_datum' not in payload or 'z_units' not in payload or z_units == 'unknown'):
            raise ValueError('Choose vertical datum and height units for points with elevation')
        if crs == 'EPSG:4326' and (not -180 <= x <= 180 or not -90 <= y <= 90):
            raise ValueError('Longitude or latitude out of range')
        observations = point.get('observations', [])
        if not isinstance(observations, list):
            raise ValueError('Invalid observations')
        observation_count += len(observations)
        if observation_count > MAX_OBSERVATIONS:
            raise ValueError('Too many observations')
        seen_images, clean_observations = set(), []
        for observation in observations:
            if not isinstance(observation, dict):
                raise ValueError('Invalid observation')
            filename = observation.get('filename')
            image = images.get(filename)
            if image is None or filename in seen_images:
                raise ValueError('Unknown or duplicate image')
            seen_images.add(filename)
            px = _finite(observation.get('x'), 'Image X')
            py = _finite(observation.get('y'), 'Image Y')
            if not (0 <= px < image['width'] and 0 <= py < image['height']):
                raise ValueError('Image mark is outside image bounds')
            mark_source = observation.get('source', 'manual')
            if mark_source not in ('manual', 'accepted'):
                raise ValueError('Invalid observation source')
            clean_observations.append({'filename': filename, 'x': px, 'y': py, 'source': mark_source})
        # Proposals the user removed: kept so they stay hidden after a reload. They
        # never reach the GCP file.
        rejected = point.get('rejected', [])
        if not isinstance(rejected, list) or len(rejected) > MAX_IMAGES:
            raise ValueError('Invalid removed images')
        clean_rejected = []
        for filename in rejected:
            if filename not in images:
                raise ValueError('Unknown removed image')
            if filename not in seen_images and filename not in clean_rejected:
                clean_rejected.append(filename)
        height_source = point.get('height_source')
        if z is None or height_source in (None, ''):
            height_source = None
        elif (not isinstance(height_source, str) or len(height_source) > 256
              or any(c in height_source for c in '\r\n\0')):
            raise ValueError('Invalid height source')
        clean = {
            'id': identifier, 'x': x, 'y': y, 'z': z,
            'source': source, 'source_detail': source_detail.strip(),
            'role': role, 'observations': clean_observations, 'rejected': clean_rejected,
        }
        if height_source:
            clean['height_source'] = height_source.strip()
        normalized.append(clean)
    return {'crs': crs, 'vertical_datum': vertical_datum, 'z_units': z_units,
            'points': normalized}


def render_gcp(task, draft):
    """Render an ODX-compatible file from a validated draft."""
    draft = validate_draft(task, draft)
    output = [draft['crs']]
    total = 0
    for point in draft['points']:
        if not point['observations']:
            continue
        point_name = ('CHK-' if point['role'] == 'checkpoint' else '') + point['id']
        # ODM GCP heights are supplied in meters. Keep draft values in their
        # declared units so repeat validation/save/export cannot rescale twice.
        z_value = point['z']
        if z_value is not None and draft['z_units'] == 'ft':
            z_value *= 0.3048
        z = 'nan' if z_value is None else format(z_value, '.12g')
        for obs in point['observations']:
            filename = obs['filename'].replace(' ', '%20')
            output.append(' '.join((
                format(point['x'], '.12g'), format(point['y'], '.12g'), z,
                format(obs['x'], '.12g'), format(obs['y'], '.12g'), filename,
                point_name,
            )))
            total += 1
    if not total:
        raise ValueError('Add at least one confirmed image mark before export')
    return '\n'.join(output) + '\n'


def _distance_m(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat = p2 - p1
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return 6371000 * 2 * math.asin(min(1, math.sqrt(a)))


def _as_lonlat(point):
    crs = _crs(point.get('crs', 'EPSG:4326'))
    x, y = _finite(point.get('x'), 'X'), _finite(point.get('y'), 'Y')
    if crs == 'EPSG:4326':
        return x, y
    try:
        from rasterio.warp import transform
        lon, lat = transform(crs, 'EPSG:4326', [x], [y])
        return lon[0], lat[0]
    except Exception:
        raise ValueError('Cannot transform point CRS')


SUPPORTED_PROJECTIONS = ('perspective', 'brown')
MAX_SHOTS_BYTES = 50 * 1024 * 1024
MAX_CAMERAS_BYTES = 5 * 1024 * 1024
# Undistorted rays further than this (in frame widths) past the frame edge are not
# distorted: the polynomial model is only meaningful near the calibrated field of view
# and can fold distant rays back into the image.
PROJECTION_MARGIN = 0.25


def _camera_model(cameras, camera_id):
    """Return the cameras.json entry for a shot, or None if its lens model is unsupported."""
    if not isinstance(camera_id, str):
        return None
    camera = cameras.get(camera_id)
    if camera is None and camera_id.startswith('v2 '):
        camera = cameras.get(camera_id[3:])
    if not isinstance(camera, dict) or camera.get('projection_type') not in SUPPORTED_PROJECTIONS:
        return None
    return camera


def _distorted_normalized(camera, x, y):
    """OpenSfM forward projection: camera-plane ratios -> normalized image coordinates.

    ``x``/``y`` are X/Z and Y/Z in the camera frame. The result is in OpenSfM's
    normalized image frame, which is scaled by max(width, height) and centred on the
    image centre. Mirrors the models in opensfm/src/geometry/camera_functions.h.
    """
    r2 = x * x + y * y
    k1 = float(camera.get('k1', 0.0))
    k2 = float(camera.get('k2', 0.0))
    if camera['projection_type'] == 'perspective':
        radial = 1.0 + k1 * r2 + k2 * r2 * r2
        focal = float(camera['focal'])
        return focal * radial * x, focal * radial * y
    k3 = float(camera.get('k3', 0.0))
    p1 = float(camera.get('p1', 0.0))
    p2 = float(camera.get('p2', 0.0))
    radial = 1.0 + k1 * r2 + k2 * r2 * r2 + k3 * r2 * r2 * r2
    xd = x * radial + 2.0 * p1 * x * y + p2 * (r2 + 2.0 * x * x)
    yd = y * radial + 2.0 * p2 * x * y + p1 * (r2 + 2.0 * y * y)
    focal_x = float(camera.get('focal_x', camera.get('focal')))
    focal_y = float(camera.get('focal_y', focal_x))
    return focal_x * xd + float(camera.get('c_x', 0.0)), focal_y * yd + float(camera.get('c_y', 0.0))


def _rotation_matrix(rotation):
    """Axis-angle (OpenSfM shot rotation, world -> camera) to a 3x3 matrix."""
    import numpy as np
    theta = float(np.linalg.norm(rotation))
    if theta < 1e-12:
        return np.eye(3)
    k = rotation / theta
    cross = np.array([[0.0, -k[2], k[1]], [k[2], 0.0, -k[0]], [-k[1], k[0], 0.0]])
    return np.eye(3) + math.sin(theta) * cross + (1.0 - math.cos(theta)) * (cross @ cross)


def project_world_point(shot, camera, world):
    """Project a world point (task CRS, metres) into a shot. Returns (px, py, depth) or None.

    ``shot`` is a ``shots.geojson`` properties dict: ``translation`` is the camera
    centre in the task CRS (ODX adds the UTM offset) and ``rotation`` is the
    world-to-camera axis-angle. Pixels are in the processed image's dimensions with
    (0, 0) at the centre of the top-left pixel, the convention the ODX GCP reader
    inverts in ``GCPFile.export_opensfm_json``. Validated 2026-12-03 against two LS6
    tasks (see validation/README.md in this plugin).
    """
    import numpy as np
    origin = np.asarray(shot['translation'], dtype=float)
    rotation = np.asarray(shot['rotation'], dtype=float)
    if origin.shape != (3,) or rotation.shape != (3,):
        return None
    cam = _rotation_matrix(rotation) @ (np.asarray(world, dtype=float) - origin)
    depth = float(cam[2])
    if depth <= 1e-6:
        return None
    x, y = float(cam[0] / depth), float(cam[1] / depth)
    width, height = int(shot['width']), int(shot['height'])
    max_side = float(max(width, height))
    focal = float(camera.get('focal_x', camera.get('focal')))
    # Reject rays well outside the field of view before applying the distortion polynomial.
    if abs(focal * x) > (0.5 + PROJECTION_MARGIN) * width / max_side or \
            abs(focal * y) > (0.5 + PROJECTION_MARGIN) * height / max_side:
        return None
    u, v = _distorted_normalized(camera, x, y)
    return u * max_side + (width - 1) / 2.0, v * max_side + (height - 1) / 2.0, depth


MAX_TRANSFER_OBSERVATIONS = 500


def _pixel_ray(shot, camera, px, py):
    """World-space ray (origin, unit direction) through a pixel of a shot."""
    import numpy as np
    width, height = int(shot['width']), int(shot['height'])
    max_side = float(max(width, height))
    x, y = _normalized_to_ray(camera, (px - (width - 1) / 2.0) / max_side, (py - (height - 1) / 2.0) / max_side)
    direction = _rotation_matrix(np.asarray(shot['rotation'], dtype=float)).T @ np.array([x, y, 1.0])
    return np.asarray(shot['translation'], dtype=float), direction / np.linalg.norm(direction)


def _triangulate_checked(rays):
    """Least-squares point closest to all rays, as (point, failure).

    The failure is None on success, else 'near_parallel' or 'behind_camera'.
    """
    import numpy as np
    a = np.zeros((3, 3))
    b = np.zeros(3)
    for origin, direction in rays:
        m = np.eye(3) - np.outer(direction, direction)
        a += m
        b += m @ origin
    if np.linalg.cond(a) > 1e8:
        return None, 'near_parallel'
    point = np.linalg.solve(a, b)
    # The point must be in front of every camera that observed it.
    if any(np.dot(point - origin, direction) <= 0 for origin, direction in rays):
        return None, 'behind_camera'
    return point, None


def _triangulate(rays):
    """Least-squares point closest to all rays; None if they are near parallel."""
    return _triangulate_checked(rays)[0]


def _ray_at_horizontal(origin, direction, x, y):
    """Point on a ray closest (horizontally) to the vertical line through (x, y)."""
    import numpy as np
    horizontal = direction[:2]
    norm = float(np.dot(horizontal, horizontal))
    if norm < 1e-9:  # a vertical ray never narrows down the height
        return None
    t = float(np.dot(np.array([x, y]) - origin[:2], horizontal) / norm)
    if t <= 0:
        return None
    return origin + t * direction


def _ray_at_surface(task, origin, direction):
    """First crossing of a ray with the task DSM, or None without a usable DSM."""
    dsm = task.assets_path('odm_dem', 'dsm.tif') if task is not None else None
    if not dsm or not os.path.isfile(dsm) or direction[2] >= -1e-3:
        return None
    ground = _ground_range(task)
    if ground is None:
        return None
    import numpy as np
    import rasterio
    try:
        with rasterio.open(dsm) as raster:
            top = origin[2] - 0.05  # start at the camera: tall buildings exceed any percentile
            bottom = ground[0] - 2.0
            if top <= bottom:
                return None
            t0 = (origin[2] - top) / -direction[2]
            t1 = (origin[2] - bottom) / -direction[2]
            step = max(abs(raster.res[0]), abs(raster.res[1]), 0.05)
            count = int(min(4000, max(2, (t1 - t0) * math.hypot(direction[0], direction[1]) / step + 2)))
            ts = np.linspace(t0, t1, count)
            samples = origin[None, :] + ts[:, None] * direction[None, :]
            nodata = raster.nodata
            heights = np.array([v[0] for v in raster.sample([(x, y) for x, y, _ in samples], masked=True)],
                               dtype=object)
    except Exception:
        return None
    previous = None
    for t, sample, height in zip(ts, samples, heights):
        if height is np.ma.masked or height is None or (nodata is not None and height == nodata):
            previous = None
            continue
        gap = sample[2] - float(height)
        if gap <= 0:
            if previous is None:
                return None  # started inside the surface or after a hole; not trustworthy
            pt, pgap = previous
            ratio = pgap / (pgap - gap)
            return origin + (pt + ratio * (t - pt)) * direction
        previous = (t, gap)
    return None


def _clean_observations(point):
    observations = point.get('observations') or []
    if not isinstance(observations, list):
        raise ValueError('Observations must be a list')
    clean = []
    for item in observations[:MAX_TRANSFER_OBSERVATIONS]:
        if not isinstance(item, dict) or not _image_name(item.get('filename')):
            continue
        # Accepted proposals came from this same estimate; feeding them back in would
        # only confirm it. Predictions use the marks the user placed by hand.
        if item.get('source') == 'accepted':
            continue
        clean.append((item['filename'], _finite(item.get('x'), 'Mark X'), _finite(item.get('y'), 'Mark Y')))
    return clean


# Why a mark cannot take part in an estimate. A mark only gives a ray when the
# reconstruction positioned its photo (shots.geojson) with a supported camera.
DROPPED_MARK_REASONS = {
    'no_pose': 'in photos the reconstruction did not position',
    'no_image': 'in photos that are not in this task',
    'no_camera': 'in photos whose camera model is not supported',
    'size_mismatch': 'in photos whose size differs from the one that was processed',
}
FAILED_COMBINE_REASONS = {
    'near_parallel': 'the marks look at the point from almost the same direction',
    'behind_camera': 'the marks disagree so much that the point falls behind a camera, so check them',
}


def _marks_note(info):
    """Say how many of the user's own marks an estimate used, and why the rest were not."""
    total, used = info.get('marks_total', 0), info.get('marks', 0)
    failure = info.get('combine_failed')
    if not total or (used == total and not failure):
        return ''
    note = 'Used %d of your %d marks.' % (used, total)
    dropped = info.get('dropped') or {}
    reasons = [('%d %s' % (dropped[key], text)) for key, text in DROPPED_MARK_REASONS.items() if dropped.get(key)]
    if reasons:
        note += ' The rest are ' + ' and '.join(reasons) + ', so they cannot help.'
    if failure:
        note += ' The %d usable marks were not combined because %s.' % (info.get('usable', used), FAILED_COMBINE_REASONS[failure])
    return note


def _estimate_world_point(task, point, shots_by_name, cameras, indexed, target_crs):
    """Best 3D estimate (task CRS) of the selected point, and how it was obtained.

    Two or more confirmed marks are triangulated from image rays alone. One mark is
    placed on its ray where it passes the point's horizontal position. Without marks,
    the point's coordinates are used when it has a height.

    The second value always reports how many of the user's own marks were usable
    (`marks_total`, `marks`, `dropped`), even when there is no estimate (`method` is
    then absent), so the caller can say why.
    """
    from rasterio.warp import transform
    import numpy as np
    rays, used, dropped = [], [], {}
    observations = _clean_observations(point)
    for filename, px, py in observations:
        shot = shots_by_name.get(filename)
        image = indexed.get(filename)
        camera = _camera_model(cameras, shot.get('camera')) if shot else None
        if shot is None:
            reason = 'no_pose' if image is not None else 'no_image'
        elif image is None:
            reason = 'no_image'
        elif camera is None:
            reason = 'no_camera'
        elif (int(shot['width']), int(shot['height'])) != (image['width'], image['height']):
            reason = 'size_mismatch'
        else:
            rays.append(_pixel_ray(shot, camera, px, py))
            used.append((shot, camera, px, py))
            continue
        dropped[reason] = dropped.get(reason, 0) + 1
    info = {'marks': len(rays), 'usable': len(rays), 'marks_total': len(observations)}
    if dropped:
        info['dropped'] = dropped
    source_crs = _crs(point.get('crs', 'EPSG:4326'))
    tx, ty = transform(source_crs, target_crs, [_finite(point.get('x'), 'X')], [_finite(point.get('y'), 'Y')])
    if len(rays) >= 2:
        world, failure = _triangulate_checked(rays)
        if world is not None:
            errors = []
            for shot, camera, px, py in used:
                projected = project_world_point(shot, camera, world)
                if projected is not None:
                    errors.append(math.hypot(projected[0] - px, projected[1] - py))
            info.update({'method': 'triangulated',
                         'residual_px': round(max(errors), 2) if errors else None,
                         'offset_m': round(math.hypot(world[0] - tx[0], world[1] - ty[0]), 2)})
            return world, info, rays
        info['combine_failed'] = failure
    if rays:
        # The task's own surface shares the reconstruction's frame, so it does not
        # inherit any offset between the point's coordinates and that frame.
        world = _ray_at_surface(task, rays[0][0], rays[0][1])
        if world is not None:
            info.update({'method': 'one_mark_surface', 'marks': 1})
            return world, info, rays
        world = _ray_at_horizontal(rays[0][0], rays[0][1], tx[0], ty[0])
        if world is not None:
            info.update({'method': 'one_mark', 'marks': 1})
            return world, info, rays
    if point.get('z') not in (None, ''):
        info.update({'method': 'coordinates'})
        return np.array([tx[0], ty[0], _finite(point.get('z'), 'Z')]), info, rays
    return None, info, rays


def _projected_candidates(task, point, images):
    """Predict the selected point's pixel position in every supported shot.

    Returns (candidates, estimate); candidates are empty when no 3D estimate exists, and
    the estimate then only reports how many of the user's marks were usable.
    """
    if not task.epsg:
        return [], None
    shots_path = task.assets_path('odm_report', 'shots.geojson')
    cameras_path = task.assets_path('cameras.json')
    if not (os.path.isfile(shots_path) and os.path.isfile(cameras_path)):
        return [], None
    if os.path.getsize(shots_path) > MAX_SHOTS_BYTES or os.path.getsize(cameras_path) > MAX_CAMERAS_BYTES:
        return [], None
    indexed = {i['filename']: i for i in images}
    try:
        with open(shots_path, encoding='utf-8') as fd:
            shots = [f['properties'] for f in json.load(fd).get('features', []) if isinstance(f, dict) and 'properties' in f]
        with open(cameras_path, encoding='utf-8') as fd:
            cameras = json.load(fd)
        shots_by_name = {props['filename']: props for props in shots if isinstance(props.get('filename'), str)}
        world, estimate, rays = _estimate_world_point(task, point, shots_by_name, cameras, indexed, 'EPSG:%s' % task.epsg)
    except (ImportError, OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
        return [], None
    if world is None:
        return [], estimate
    # With a single mark the point's depth along that ray is uncertain, so each other
    # image also gets the ray's projection: the mark must lie on this line.
    ray_samples = None
    if estimate['method'].startswith('one_mark'):
        import numpy as np
        origin, direction = rays[0]
        ground = _ground_range(task) or (float(world[2]) - 20.0, float(world[2]) + 20.0)
        if direction[2] < -1e-3:
            near = (origin[2] - min(origin[2] - 0.5, ground[1] + 3.0)) / -direction[2]
            far = (origin[2] - (ground[0] - 3.0)) / -direction[2]
        else:
            depth = float(np.dot(world - origin, direction))
            near, far = depth * 0.5, depth * 2.0
        near = max(near, 0.5)
        if far > near:
            ray_samples = [origin + t * direction for t in np.geomspace(near, far, 32)]
    projected = []
    for props in shots:
        try:
            image = indexed.get(props['filename'])
            camera = _camera_model(cameras, props.get('camera'))
            if image is None or camera is None:
                continue
            if (int(props['width']), int(props['height'])) != (image['width'], image['height']):
                # The task was processed from differently sized images; pixel predictions
                # would not line up with the files the user is marking.
                continue
            width, height = image['width'], image['height']
            result = project_world_point(props, camera, world)
            in_frame = result is not None and 0 <= result[0] < width and 0 <= result[1] < height
            segment = None
            if ray_samples is not None:
                segment = []
                for sample in ray_samples:
                    hit = project_world_point(props, camera, sample)
                    if hit is not None and -0.05 * width <= hit[0] < 1.05 * width and -0.05 * height <= hit[1] < 1.05 * height:
                        segment.append([round(hit[0], 1), round(hit[1], 1)])
                if len(segment) < 2:
                    segment = None
            if not in_frame:
                if segment is None:
                    continue
                inside = [p for p in segment if 0 <= p[0] < width and 0 <= p[1] < height]
                if not inside:
                    continue
                if result is not None:
                    inside.sort(key=lambda p: math.hypot(p[0] - result[0], p[1] - result[1]))
                    px, py = inside[0]
                else:
                    px, py = inside[len(inside) // 2]
                depth = None
            else:
                px, py, depth = result
            # Prefer views where the point is near the image centre: less distortion,
            # less chance of occlusion, and easier to confirm.
            centrality = math.hypot((px - (image['width'] - 1) / 2.0) / image['width'],
                                    (py - (image['height'] - 1) / 2.0) / image['height'])
            row = {'filename': props['filename'], 'x': float(px), 'y': float(py),
                   'score': float(centrality), 'depth': None if depth is None else float(depth),
                   'mode': 'projection'}
            if segment is not None:
                row['segment'] = segment
            projected.append((row, _view_direction(props, world)))
        except (KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError):
            continue
    estimate['world'] = [round(float(v), 3) for v in world]
    return _group_similar_views(projected), estimate


def _view_direction(shot, world):
    """Unit vector from the world point to the camera centre, or None."""
    centre = [float(v) for v in shot['translation']]
    offset = [centre[i] - float(world[i]) for i in range(3)]
    length = math.sqrt(sum(v * v for v in offset))
    return [v / length for v in offset] if length > 0 else None


def _group_similar_views(projected):
    """Order candidates so that each distinct viewpoint comes first.

    ``projected`` holds (row, view direction) pairs. In order of centrality, a view
    becomes a representative unless it lies within SIMILAR_VIEW_DEGREES of an earlier
    representative; then it is marked ``similar_to`` the nearest one. Representatives
    come first, each carrying the number of returned views ``similar`` to it.
    """
    projected = sorted(projected, key=lambda item: item[0]['score'])
    limit = math.cos(math.radians(SIMILAR_VIEW_DEGREES))
    representatives, others = [], []
    for row, direction in projected:
        nearest, best = None, limit
        if direction is not None:
            for rep_row, rep_direction in representatives:
                cosine = sum(a * b for a, b in zip(direction, rep_direction))
                if cosine >= best:
                    nearest, best = rep_row, cosine
        if nearest is None:
            representatives.append((row, direction or [0.0, 0.0, 0.0]))
        else:
            row['similar_to'] = nearest['filename']
            others.append(row)
    ordered = ([row for row, _ in representatives] + others)[:MAX_CANDIDATES]
    counts = {}
    for row in ordered:
        if 'similar_to' in row:
            counts[row['similar_to']] = counts.get(row['similar_to'], 0) + 1
    returned = {row['filename'] for row in ordered}
    for row in ordered:
        if 'similar_to' in row and row['similar_to'] not in returned:
            del row['similar_to']
        elif 'similar_to' not in row:
            row['similar'] = counts.get(row['filename'], 0)
    return ordered


def _normalized_to_ray(camera, u, v):
    """Invert ``_distorted_normalized`` by fixed-point iteration; returns X/Z, Y/Z."""
    if camera['projection_type'] == 'perspective':
        fx = fy = float(camera['focal'])
        cx = cy = 0.0
    else:
        fx = float(camera.get('focal_x', camera.get('focal')))
        fy = float(camera.get('focal_y', fx))
        cx, cy = float(camera.get('c_x', 0.0)), float(camera.get('c_y', 0.0))
    target_x, target_y = (u - cx) / fx, (v - cy) / fy
    x, y = target_x, target_y
    for _ in range(25):
        du, dv = _distorted_normalized(camera, x, y)
        ex, ey = (du - cx) / fx - target_x, (dv - cy) / fy - target_y
        x, y = x - ex, y - ey
        if abs(ex) + abs(ey) < 1e-10:
            break
    return x, y


def _ground_range(task):
    """Plausible ground heights (task CRS metres) from the DSM or the EPT bounds."""
    dsm = task.assets_path('odm_dem', 'dsm.tif')
    if os.path.isfile(dsm):
        try:
            import numpy as np
            import rasterio
            with rasterio.open(dsm) as raster:
                factor = max(1, int(max(raster.width, raster.height) / 512))
                data = raster.read(1, masked=True, out_shape=(max(1, raster.height // factor), max(1, raster.width // factor)))
                values = data.compressed()
                if values.size:
                    low, high = np.percentile(values, [2, 98])
                    return float(low), float(high)
        except Exception:  # pragma: no cover - fall through to EPT bounds
            pass
    ept = task.assets_path('entwine_pointcloud', 'ept.json')
    if os.path.isfile(ept) and os.path.getsize(ept) < 5 * 1024 * 1024:
        try:
            with open(ept, encoding='utf-8') as fd:
                meta = json.load(fd)
            bounds = meta.get('boundsConforming') or meta.get('bounds')
            low, high = float(bounds[2]), float(bounds[5])
            if math.isfinite(low) and math.isfinite(high) and high >= low:
                return low, high
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            pass
    return None


def _convex_hull(points):
    points = sorted(set(points))
    if len(points) <= 2:
        return points

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in points:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(points):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _shot_footprint(shot, camera, ground):
    """Ground polygon (task CRS) an image can see, bounded by the lowest and highest ground."""
    import numpy as np
    width, height = int(shot['width']), int(shot['height'])
    max_side = float(max(width, height))
    origin = np.asarray(shot['translation'], dtype=float)
    to_world = _rotation_matrix(np.asarray(shot['rotation'], dtype=float)).T
    edge = []
    for fx, fy in ((0, 0), (.5, 0), (1, 0), (1, .5), (1, 1), (.5, 1), (0, 1), (0, .5)):
        u = (fx * (width - 1) - (width - 1) / 2.0) / max_side
        v = (fy * (height - 1) - (height - 1) / 2.0) / max_side
        x, y = _normalized_to_ray(camera, u, v)
        direction = to_world @ np.array([x, y, 1.0])
        edge.append(direction / np.linalg.norm(direction))
    # Ground above the camera cannot be seen looking down; clamp both planes just below
    # it so the near field directly under an oblique camera stays inside the footprint.
    planes = sorted({min(float(plane), origin[2] - 0.5) for plane in ground})
    points = [(float(origin[0]), float(origin[1]))]
    for plane in planes:
        drop = origin[2] - plane
        reach = max(abs(drop), 1.0) * 6.0  # cap rays near or above the horizon
        for direction in edge:
            if drop > 0 and direction[2] < -1e-6:
                t = min(drop / -direction[2], reach / max(1e-6, math.hypot(direction[0], direction[1])))
            else:
                t = reach / max(1e-6, math.hypot(direction[0], direction[1]))
            points.append((float(origin[0] + t * direction[0]), float(origin[1] + t * direction[1])))
    return _convex_hull(points)


def footprints(task):
    """Approximate ground footprint of each task image, in longitude/latitude.

    With camera poses (completed task) each image's footprint is ray-cast onto the
    task's lowest and highest plausible ground and the union is returned, so it is a
    conservative "may overlap" area. Otherwise the EXIF GPS position is returned
    without a polygon.
    """
    images = image_inventory(task)
    result = {'source': 'gps', 'footprints': [
        {'filename': i['filename'], 'center': [i['gps']['lon'], i['gps']['lat']] if i['gps'] else None, 'polygon': None}
        for i in images]}
    shots_path = task.assets_path('odm_report', 'shots.geojson')
    cameras_path = task.assets_path('cameras.json')
    if not task.epsg or not (os.path.isfile(shots_path) and os.path.isfile(cameras_path)):
        return result
    if os.path.getsize(shots_path) > MAX_SHOTS_BYTES or os.path.getsize(cameras_path) > MAX_CAMERAS_BYTES:
        return result
    ground = _ground_range(task)
    if ground is None:
        return result
    try:
        from rasterio.warp import transform
        with open(shots_path, encoding='utf-8') as fd:
            shots = json.load(fd).get('features', [])
        with open(cameras_path, encoding='utf-8') as fd:
            cameras = json.load(fd)
    except (ImportError, OSError, ValueError):
        return result
    by_name = {row['filename']: row for row in result['footprints']}
    polygons = []
    for feature in shots:
        try:
            props = feature['properties']
            row = by_name.get(props['filename'])
            camera = _camera_model(cameras, props.get('camera'))
            if row is None or camera is None:
                continue
            hull = _shot_footprint(props, camera, ground)
            if len(hull) >= 3:
                polygons.append((row, hull, props['translation']))
        except (KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError):
            continue
    if not polygons:
        return result
    xs, ys = [], []
    for _, hull, centre in polygons:
        xs.extend([p[0] for p in hull] + [centre[0]])
        ys.extend([p[1] for p in hull] + [centre[1]])
    try:
        lons, lats = transform('EPSG:%s' % task.epsg, 'EPSG:4326', xs, ys)
    except Exception:
        return result
    at = 0
    for row, hull, _ in polygons:
        n = len(hull)
        row['polygon'] = [[round(lons[at + k], 8), round(lats[at + k], 8)] for k in range(n)]
        row['center'] = [round(lons[at + n], 8), round(lats[at + n], 8)]
        at += n + 1
    result['source'] = 'cameras'
    result['ground'] = [round(ground[0], 2), round(ground[1], 2)]
    return result


def candidates(task, point, enable_projection=False):
    """Rank images by EXIF GPS, or predict the point's position in every overlapping image."""
    if not isinstance(point, dict):
        raise ValueError('Point must be an object')
    images = image_inventory(task)
    unused_note = ''
    if enable_projection:
        projected, estimate = _projected_candidates(task, point, images)
        if projected:
            reasons = {
                'triangulated': 'Predicted from your %(marks)s confirmed marks; confirm each mark',
                'one_mark_surface': 'From one mark: the point lies on the line shown in each image (best guess from the task surface). Mark a second image for precise predictions',
                'one_mark': 'From one mark: the point lies on the line shown in each image (best guess from the point position). Mark a second image for precise predictions',
                'coordinates': 'Predicted from the point coordinates and height; confirm each mark',
            }
            reason = reasons[estimate['method']] % estimate
            note = _marks_note(estimate)
            if note:
                reason += '. ' + note
            return {'candidates': projected, 'estimate': estimate, 'reason': reason}
        unused_note = _marks_note(estimate) if estimate else ''
    lon, lat = _as_lonlat(point)
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError('Longitude or latitude out of range')
    ranked = []
    for image in images:
        gps = image['gps']
        if gps:
            distance = _distance_m(lat, lon, gps['lat'], gps['lon'])
            ranked.append({'filename': image['filename'], 'x': None, 'y': None,
                           'score': distance, 'mode': 'gps'})
    if ranked:
        ranked.sort(key=lambda row: row['score'])
        reason = 'Images ranked by camera EXIF GPS; positions are approximate'
    else:
        ranked = [{'filename': image['filename'], 'x': None, 'y': None,
                   'score': None, 'mode': 'manual'} for image in images]
        reason = 'No usable camera GPS; select images manually'
    if unused_note:
        reason = unused_note + ' ' + reason
    return {'candidates': ranked[:MAX_CANDIDATES], 'reason': reason}


def _band_limits(image):
    """2nd and 98th percentile of a high bit depth image, from a reduced copy."""
    import numpy as np
    preview = image.copy()
    preview.thumbnail((512, 512))
    values = np.asarray(preview, dtype=np.float64)
    values = values[np.isfinite(values)]
    if not values.size:
        return (0.0, 1.0)
    low, high = np.percentile(values, [2, 98])
    return (float(low), float(high if high > low else low + 1.0))


def _stretch_to_8bit(image, limits):
    import numpy as np
    from PIL import Image
    low, high = limits
    values = np.asarray(image, dtype=np.float64)
    scaled = np.clip((values - low) * (255.0 / (high - low)), 0, 255)
    return Image.fromarray(np.nan_to_num(scaled).astype(np.uint8), mode='L')


def crop_jpeg(task, filename, x=None, y=None, size=512, region_w=None, region_h=None):
    """Return a bounded, unmarked JPEG crop from an input image.

    The crop covers ``region_w`` x ``region_h`` source pixels centred on (x, y),
    clamped to the image, and is downsampled so its longer side is at most ``size``.
    Without a region the crop is ``size`` source pixels square at native resolution.
    Returns (jpeg, left, top, width, height) with the region in source pixels.
    """
    if not _image_name(filename):
        raise ValueError('Invalid image name')
    try:
        side = int(size)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('Invalid crop size')
    if not 32 <= side <= MAX_CROP_SIDE:
        raise ValueError('Crop size must be between 32 and %s' % MAX_CROP_SIDE)
    paths = dict(_image_paths(task))
    path = paths.get(filename)
    if path is None:
        raise ValueError('Unknown image')
    from PIL import Image, UnidentifiedImageError
    try:
        with Image.open(path) as image:
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                raise ValueError('Image is too large')
            cx = width / 2 if x in (None, '') else _finite(x, 'Crop X')
            cy = height / 2 if y in (None, '') else _finite(y, 'Crop Y')
            if not (0 <= cx < width and 0 <= cy < height):
                raise ValueError('Crop center is outside image')
            # 16-bit and float bands (multispectral, thermal) cannot be converted to RGB
            # directly: values above 255 all clip to white. Stretch them with limits from
            # the whole image so every crop of one image shares the same contrast.
            stretch = _band_limits(image) if image.mode not in ('1', 'L', 'P', 'RGB', 'RGBA', 'CMYK', 'YCbCr', 'LA') else None
            rw = side if region_w in (None, '') else int(_finite(region_w, 'Region width'))
            rh = side if region_h in (None, '') else int(_finite(region_h, 'Region height'))
            if rw < 8 or rh < 8:
                raise ValueError('Region is too small')
            rw, rh = min(rw, width), min(rh, height)
            left = max(0, min(width - rw, int(cx - rw / 2)))
            top = max(0, min(height - rh, int(cy - rh / 2)))
            scale = min(1.0, side / float(max(rw, rh)))
            out_w, out_h = max(1, int(round(rw * scale))), max(1, int(round(rh * scale)))
            if scale < 0.5:
                # JPEG draft mode decodes at 1/2, 1/4 or 1/8 scale, far cheaper for big regions.
                image.draft('RGB', (max(1, int(width * scale)), max(1, int(height * scale))))
            ratio_x = image.size[0] / float(width)
            ratio_y = image.size[1] / float(height)
            image = image.crop((int(left * ratio_x), int(top * ratio_y),
                                int(round((left + rw) * ratio_x)), int(round((top + rh) * ratio_y))))
            if image.size != (out_w, out_h):
                image = image.resize((out_w, out_h), Image.BILINEAR)
            if stretch is not None:
                image = _stretch_to_8bit(image, stretch)
            out = io.BytesIO()
            image.convert('RGB').save(out, format='JPEG', quality=85)
            return out.getvalue(), left, top, rw, rh
    except (OSError, UnidentifiedImageError):
        raise ValueError('Cannot read image')


# --- point heights ---------------------------------------------------------------

#: Half-width (metres) of the neighbourhood sampled around a point.
HEIGHT_WINDOW_M = 2.0
#: Highest minus lowest height in that neighbourhood above which the point is on an edge.
HEIGHT_EDGE_SPREAD_M = 1.0


def _height_stats(path, crs, x, y, gdal_env=None):
    """Height at (x, y) and the lowest/highest valid value within HEIGHT_WINDOW_M.

    Returns ``(centre, low, high)`` in the raster's height units; raises ValueError when
    the point is outside the raster or has no data.
    """
    import numpy as np
    import rasterio
    from rasterio.warp import transform
    from rasterio.windows import from_bounds

    with rasterio.Env(**(gdal_env or {})):
        with rasterio.open(path) as dataset:
            if not dataset.crs or dataset.count < 1:
                raise ValueError('Raster has no usable CRS or band')
            px, py = transform(crs, dataset.crs, [x], [y])
            px, py = px[0], py[0]
            bounds = dataset.bounds
            if not (bounds.left <= px <= bounds.right and bounds.bottom <= py <= bounds.top):
                raise ValueError('Coordinate is outside the raster')
            if dataset.crs.is_geographic:
                hy = HEIGHT_WINDOW_M / 110540.0
                hx = HEIGHT_WINDOW_M / (111320.0 * max(0.1, math.cos(math.radians(py))))
            else:
                hx = hy = HEIGHT_WINDOW_M / (dataset.crs.linear_units_factor[1] or 1.0)
            centre = next(dataset.sample([(px, py)], indexes=1, masked=True))[0]
            if np.ma.is_masked(centre) or not math.isfinite(float(centre)):
                raise ValueError('No height at this coordinate')
            window = from_bounds(px - hx, py - hy, px + hx, py + hy, dataset.transform)
            window = window.round_offsets().round_lengths()
            data = dataset.read(1, window=window, masked=True, boundless=True)
            values = data.compressed()
            values = values[np.isfinite(values)] if values.size else values
            low = float(values.min()) if values.size else float(centre)
            high = float(values.max()) if values.size else float(centre)
            return float(centre), min(low, float(centre)), max(high, float(centre))


def _height_result(centre, low, high, source, detail, warning):
    spread = high - low
    return {
        'z': round(centre, 3), 'low': round(low, 3), 'high': round(high, 3),
        'spread': round(spread, 3), 'edge': spread > HEIGHT_EDGE_SPREAD_M,
        'datum': 'ellipsoidal', 'units': 'm',
        'source': source, 'source_detail': detail, 'warning': warning,
    }


def terrain_enabled():
    from app import terrain
    return terrain.is_enabled()


def terrain_height(x, y, crs):
    """Ellipsoidal height from the DSO STAC terrain catalogue (Texas Terrain 1 m).

    Returns ``(result, None)`` or ``(None, reason)``.
    """
    from app import terrain
    if not terrain.is_enabled():
        return None, 'the terrain catalogue is not configured'
    from rasterio.warp import transform
    lons, lats = transform(_crs(crs), 'EPSG:4326', [x], [y])
    lon, lat = lons[0], lats[0]
    pad = 0.0001
    try:
        _, items = terrain.discover_items([lon - pad, lat - pad, lon + pad, lat + pad])
    except Exception as error:  # network or catalogue failure: fall back to the DSM
        return None, 'the terrain catalogue could not be searched (%s: %s)' % (error.__class__.__name__, str(error)[:160])
    if not items:
        return None, 'no terrain data covers this point'
    reasons = []
    for item in items:
        datum = (item.get('vertical_datum') or '').lower()
        href = item['href']
        path = '/vsicurl/' + href if href.startswith(('http://', 'https://')) else href
        try:
            centre, low, high = _height_stats(path, 'EPSG:4326', lon, lat, terrain.GDAL_ENV)
        except Exception as error:
            reasons.append('%s: %s' % (item['id'], error))
            continue
        name = item.get('title') or item['id']
        if 'ellipsoid' in datum:
            detail = '%s (ellipsoidal)' % name
        elif 'navd' in datum or 'orthometric' in datum:
            separation, info = terrain.geoid_separation([lon], [lat])
            if separation is None:
                return None, 'terrain found, but %s' % info['reason']
            n = float(separation[0])
            centre, low, high = centre + n, low + n, high + n
            detail = '%s, NAVD88 + geoid N %.2f m = ellipsoidal' % (name, n)
        else:
            reasons.append('%s: unknown vertical datum %r' % (item['id'], datum))
            continue
        surface = item.get('surface')
        if surface and surface not in name:
            detail += ', ' + surface
        return _height_result(centre, low, high, 'terrain', 'Texas Terrain 1 m lidar: ' + detail,
                              'Airborne lidar heights; NAD83 and WGS84 ellipsoids differ by about a metre.'), None
    return None, 'terrain could not be read (%s)' % '; '.join(reasons[:3])


def dsm_height(task, x, y, crs):
    """Height from this task's own DSM. Returns ``(result, None)`` or ``(None, reason)``."""
    path = task.assets_path('odm_dem', 'dsm.tif')
    if not os.path.isfile(path):
        return None, 'this task has no DSM'
    try:
        centre, low, high = _height_stats(path, _crs(crs), x, y)
    except (OSError, ValueError) as error:
        return None, 'the task DSM has no height here (%s)' % error
    return _height_result(centre, low, high, 'dsm', 'Heights from this task\'s first-run surface model',
                          'Follows the camera GPS heights of the first run, often a few metres off, '
                          'so this point fixes position but not height.'), None


def point_height(task, x, y, crs, source='auto'):
    """Best available height: terrain catalogue first, then the task DSM.

    Returns ``(result, reasons)``; ``result`` is None when no source has a value.
    """
    if source not in ('auto', 'terrain', 'dsm'):
        raise ValueError('Unknown height source')
    if not math.isfinite(x) or not math.isfinite(y):
        raise ValueError('Coordinates must be finite')
    _crs(crs)
    reasons = []
    if source in ('auto', 'terrain'):
        result, reason = terrain_height(x, y, crs)
        if result:
            return result, reasons
        reasons.append('Terrain: ' + reason)
    if source in ('auto', 'dsm'):
        result, reason = dsm_height(task, x, y, crs)
        if result:
            result['fallback_reason'] = '; '.join(reasons) or None
            return result, reasons
        reasons.append('Task DSM: ' + reason)
    return None, reasons
