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
MAX_CROP_SIDE = 1024
MAX_CANDIDATES = 24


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


def image_inventory(task):
    """Image dimensions and EXIF location for the task's source images."""
    from PIL import Image, UnidentifiedImageError
    inventory = []
    for filename, path in _image_paths(task):
        try:
            with Image.open(path) as image:
                width, height = image.size
                if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                    continue
                inventory.append({
                    'filename': filename, 'width': width, 'height': height,
                    'gps': _gps_from_exif(image),
                })
        except (OSError, ValueError, UnidentifiedImageError):
            continue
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
            clean_observations.append({'filename': filename, 'x': px, 'y': py})
        normalized.append({
            'id': identifier, 'x': x, 'y': y, 'z': z,
            'source': source, 'source_detail': source_detail.strip(),
            'role': role, 'observations': clean_observations,
        })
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


def _projected_candidates(task, point, images):
    """Project a point with a known height into every supported shot of a completed task."""
    if point.get('z') in (None, '') or not task.epsg:
        return []
    shots_path = task.assets_path('odm_report', 'shots.geojson')
    cameras_path = task.assets_path('cameras.json')
    if not (os.path.isfile(shots_path) and os.path.isfile(cameras_path)):
        return []
    if os.path.getsize(shots_path) > MAX_SHOTS_BYTES or os.path.getsize(cameras_path) > MAX_CAMERAS_BYTES:
        return []
    try:
        from rasterio.warp import transform
        with open(shots_path, encoding='utf-8') as fd:
            shots = json.load(fd).get('features', [])
        with open(cameras_path, encoding='utf-8') as fd:
            cameras = json.load(fd)
        target_crs = 'EPSG:%s' % task.epsg
        source_crs = _crs(point.get('crs', 'EPSG:4326'))
        tx, ty = transform(source_crs, target_crs, [_finite(point.get('x'), 'X')], [_finite(point.get('y'), 'Y')])
        world = (tx[0], ty[0], _finite(point.get('z'), 'Z'))
    except (ImportError, OSError, ValueError, KeyError, TypeError):
        return []
    indexed = {i['filename']: i for i in images}
    projected = []
    for feature in shots:
        try:
            props = feature['properties']
            image = indexed.get(props['filename'])
            camera = _camera_model(cameras, props.get('camera'))
            if image is None or camera is None:
                continue
            if (int(props['width']), int(props['height'])) != (image['width'], image['height']):
                # The task was processed from differently sized images; pixel predictions
                # would not line up with the files the user is marking.
                continue
            result = project_world_point(props, camera, world)
            if result is None:
                continue
            px, py, depth = result
            if not (0 <= px < image['width'] and 0 <= py < image['height']):
                continue
            # Prefer views where the point is near the image centre: less distortion,
            # less chance of occlusion, and easier to confirm.
            centrality = math.hypot((px - (image['width'] - 1) / 2.0) / image['width'],
                                    (py - (image['height'] - 1) / 2.0) / image['height'])
            projected.append({'filename': props['filename'], 'x': float(px), 'y': float(py),
                              'score': float(centrality), 'depth': float(depth), 'mode': 'projection'})
        except (KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError):
            continue
    return sorted(projected, key=lambda row: row['score'])[:MAX_CANDIDATES]


def candidates(task, point, enable_projection=False):
    """Rank images by EXIF GPS, optionally returning validated projection hints."""
    if not isinstance(point, dict):
        raise ValueError('Point must be an object')
    images = image_inventory(task)
    if enable_projection:
        projected = _projected_candidates(task, point, images)
        if projected:
            return {'candidates': projected, 'reason': 'Camera projection suggestions; confirm each mark'}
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
    return {'candidates': ranked[:MAX_CANDIDATES], 'reason': reason}


def crop_jpeg(task, filename, x=None, y=None, size=512):
    """Return a bounded, unmarked JPEG crop from an input image."""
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
            left = max(0, min(width - side, int(cx - side / 2)))
            top = max(0, min(height - side, int(cy - side / 2)))
            image = image.crop((left, top, min(width, left + side), min(height, top + side)))
            crop_width, crop_height = image.size
            out = io.BytesIO()
            image.convert('RGB').save(out, format='JPEG', quality=82)
            return out.getvalue(), left, top, crop_width, crop_height
    except (OSError, UnidentifiedImageError):
        raise ValueError('Cannot read image')
