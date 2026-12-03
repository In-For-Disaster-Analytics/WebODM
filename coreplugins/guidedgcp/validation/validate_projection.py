"""Validate shots.geojson/cameras.json projection against the task's own colored point cloud.

For each image: project all cloud points, sample image color at the predicted pixel, and measure
colour agreement as a function of a global pixel shift (dx, dy). A correct projection has its
best agreement at (0, 0); a wrong frame/rotation/distortion convention does not.
"""
import json, math, sys, os
import numpy as np
import laspy, rasterio
from PIL import Image

task = sys.argv[1]
shots = json.load(open(os.path.join(task, 'assets/odm_report/shots.geojson')))['features']
cameras = json.load(open(os.path.join(task, 'assets/cameras.json')))
las = laspy.read(os.path.join(task, 'assets/odm_georeferencing/odm_georeferenced_model.laz'))
pts = np.vstack([las.x, las.y, las.z]).T
rgb = np.vstack([las.red, las.green, las.blue]).T.astype(float)
if rgb.max() > 255: rgb /= 257.0
for rel in ('assets/odm_orthophoto/odm_orthophoto.tif', 'assets/odm_dem/dsm.tif'):
    if os.path.exists(os.path.join(task, rel)):
        with rasterio.open(os.path.join(task, rel)) as r:
            print(rel, 'CRS', r.crs, 'bounds', [round(b, 1) for b in r.bounds])
RANGE = int(sys.argv[2]) if len(sys.argv) > 2 else 24
STEP = int(sys.argv[3]) if len(sys.argv) > 3 else 4
MAXPTS = int(sys.argv[4]) if len(sys.argv) > 4 else 400000
if len(pts) > MAXPTS:
    sel = np.random.default_rng(0).choice(len(pts), MAXPTS, replace=False); pts = pts[sel]; rgb = rgb[sel]
print('cloud points', len(pts), 'xyz min', pts.min(0).round(1), 'max', pts.max(0).round(1))
print('cameras:', {k: v['projection_type'] for k, v in cameras.items()})

def rodrigues(rvec):
    th = np.linalg.norm(rvec)
    if th < 1e-12: return np.eye(3)
    k = rvec / th; K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(th) * K + (1 - math.cos(th)) * K @ K

def project(cam, R, origin, w, h, world, distort=True):
    p = (world - origin) @ R.T          # camera frame: R * (X - C)
    z = p[:, 2]; ok = z > 1e-6
    x = p[:, 0] / np.where(ok, z, 1); y = p[:, 1] / np.where(ok, z, 1)
    r2 = x * x + y * y
    t = cam['projection_type']
    if t == 'perspective':
        d = 1 + cam.get('k1', 0) * r2 + cam.get('k2', 0) * r2 ** 2 if distort else 1
        u = cam['focal'] * d * x; v = cam['focal'] * d * y
    elif t == 'brown':
        k1, k2, k3, p1, p2 = (cam.get(k, 0) for k in ('k1', 'k2', 'k3', 'p1', 'p2'))
        if distort:
            rad = 1 + k1 * r2 + k2 * r2 ** 2 + k3 * r2 ** 3
            xd = x * rad + 2 * p1 * x * y + p2 * (r2 + 2 * x * x)
            yd = y * rad + 2 * p2 * x * y + p1 * (r2 + 2 * y * y)
        else:
            xd, yd = x, y
        u = cam['focal_x'] * xd + cam.get('c_x', 0); v = cam['focal_y'] * yd + cam.get('c_y', 0)
    else:
        raise ValueError(t)
    size = max(w, h)
    px = u * size + (w - 1) / 2.0; py = v * size + (h - 1) / 2.0
    return px, py, ok

def zbuffer(px, py, ok, depth, w, h, cell=6, tol=0.5):
    """keep only points within tol metres of the nearest point in each cell x cell pixel block"""
    m = ok & (px >= 0) & (px < w) & (py >= 0) & (py < h)
    idx = np.nonzero(m)[0]
    key = (np.floor(py[idx] / cell).astype(np.int64) * (w // cell + 2) + np.floor(px[idx] / cell).astype(np.int64))
    order = np.argsort(key, kind='stable'); ks = key[order]; ds = depth[idx][order]
    starts = np.r_[0, np.nonzero(ks[1:] != ks[:-1])[0] + 1]
    mins = np.minimum.reduceat(ds, starts)
    group = np.repeat(np.arange(len(starts)), np.diff(np.r_[starts, len(ks)]))
    keep = ds <= mins[group] + tol
    out = np.zeros(len(px), bool); out[idx[order[keep]]] = True
    return out

def agreement(img, px, py, ok, w, h, shifts):
    """mean abs colour error per global shift; lower is better"""
    out = {}
    for dx, dy in shifts:
        qx = np.rint(px + dx).astype(int); qy = np.rint(py + dy).astype(int)
        m = ok & (qx >= 0) & (qx < w) & (qy >= 0) & (qy < h)
        if m.sum() < 50: out[(dx, dy)] = (np.nan, int(m.sum())); continue
        samp = img[qy[m], qx[m]].astype(float).mean(1); ref = rgb[m].mean(1)
        r = float(np.corrcoef(samp, ref)[0, 1])
        out[(dx, dy)] = (1.0 - r, int(m.sum()))   # lower is better; 0 = perfect correlation
    return out

shifts = [(dx, dy) for dx in range(-RANGE, RANGE + 1, STEP) for dy in range(-RANGE, RANGE + 1, STEP)]
summary = []
for feat in shots:
    pr = feat['properties']
    cam_id = pr['camera']; cam = cameras.get(cam_id) or cameras.get(cam_id.removeprefix('v2 '))
    path = os.path.join(task, pr['filename'])
    if cam is None or not os.path.exists(path): continue
    img = np.asarray(Image.open(path).convert('RGB'))
    h, w = img.shape[:2]
    assert (w, h) == (pr['width'], pr['height']), (w, h, pr['width'], pr['height'])
    R = rodrigues(np.array(pr['rotation'], float)); C = np.array(pr['translation'], float)
    px, py, ok = project(cam, R, C, w, h, pts)
    depth = ((pts - C) @ R.T)[:, 2]
    ok = zbuffer(px, py, ok, depth, w, h)
    res = agreement(img, px, py, ok, w, h, shifts)
    rnd = np.random.default_rng(1); rp = img[rnd.integers(0, h, ok.sum()), rnd.integers(0, w, ok.sum())].astype(float)
    randerr = 1.0 - float(np.corrcoef(rp.mean(1), rgb[ok].mean(1))[0, 1])
    best = min((v[0], k) for k, v in res.items() if not np.isnan(v[0]))
    zero = res[(0, 0)]
    # alternative conventions at zero shift
    pxn, pyn, okn = project(cam, R, C, w, h, pts, distort=False)
    nod = agreement(img, pxn, pyn, okn, w, h, [(0, 0)])[(0, 0)][0]
    pxt, pyt, okt = project(cam, R.T, C, w, h, pts)
    tr = agreement(img, pxt, pyt, okt, w, h, [(0, 0)])[(0, 0)][0]
    far = np.nanmean([v[0] for k, v in res.items() if abs(k[0]) >= RANGE - STEP or abs(k[1]) >= RANGE - STEP])
    summary.append((pr['filename'], zero[1], zero[0], best[1], best[0], nod, tr, far, randerr))
    print(f"{pr['filename']}: inframe={zero[1]:6d} err@0={zero[0]:6.2f} best={best[1]} err={best[0]:6.2f} | no-distortion={nod:6.2f} R^T={tr if not np.isnan(tr) else float('nan'):6.2f} shift@edge={far:6.2f} random={randerr:6.2f}")

errs = np.array([s[2] for s in summary]); bests = [s[3] for s in summary]
print('\nimages:', len(summary), ' mean err@(0,0)=%.2f  mean err at best shift=%.2f  mean err shift@edge=%.2f  mean no-distortion=%.2f  mean random=%.2f' % (
    errs.mean(), np.mean([s[4] for s in summary]), np.nanmean([s[7] for s in summary]), np.nanmean([s[5] for s in summary]), np.mean([s[8] for s in summary])))
print('best-shift histogram (dx,dy):', {k: bests.count(k) for k in sorted(set(bests))})
