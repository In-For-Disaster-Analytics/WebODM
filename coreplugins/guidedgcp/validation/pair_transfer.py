"""End-to-end check of the plugin's intended workflow: a pixel clicked in image A is
ray-cast onto the DSM to get a 3D point, projected into image B, and compared with where
normalized cross-correlation actually finds the same patch in B."""
import json, math, sys, os, itertools
import numpy as np, rasterio
from PIL import Image
from scipy.ndimage import uniform_filter, maximum_filter, sobel
from scipy.signal import fftconvolve

task = sys.argv[1]
shots = {f['properties']['filename']: f['properties'] for f in json.load(open(os.path.join(task, 'assets/odm_report/shots.geojson')))['features']}
cameras = json.load(open(os.path.join(task, 'assets/cameras.json')))
dsm_path = os.path.join(task, 'assets/odm_dem/dsm.tif')
if os.path.exists(dsm_path):
    dsm = rasterio.open(dsm_path); Z = dsm.read(1); nod = dsm.nodata; T = dsm.transform; print('height source: DSM')
else:
    import laspy
    from scipy.spatial import cKDTree
    las = laspy.read(os.path.join(task, 'assets/odm_georeferencing/odm_georeferenced_model.laz'))
    cx, cy, cz = np.asarray(las.x), np.asarray(las.y), np.asarray(las.z)
    # rasterise a top-surface DSM from the point cloud at 0.1 m: max z per cell, then fill small gaps
    res = float(sys.argv[2]) if len(sys.argv) > 2 else 0.1
    x0, y1 = cx.min(), cy.max(); cols = int((cx.max() - x0) / res) + 1; rows = int((y1 - cy.min()) / res) + 1
    Z = np.full((rows, cols), -1e9); nod = -1e9
    ci = ((cx - x0) / res).astype(int); ri = ((y1 - cy) / res).astype(int)
    np.maximum.at(Z, (ri, ci), cz)
    Z[Z == nod] = np.nan
    from scipy.ndimage import generic_filter
    for _ in range(3):
        filled = generic_filter(Z, np.nanmean, 5, mode='constant', cval=np.nan); Z = np.where(np.isnan(Z), filled, Z)
    Z = np.where(np.isnan(Z), nod, Z)
    T = rasterio.transform.from_origin(x0, y1, res, res); print('height source: point-cloud top surface at %.2f m, %dx%d' % (res, cols, rows))
def rod(rv):
    th = np.linalg.norm(rv); k = rv / th; K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(th) * K + (1 - math.cos(th)) * K @ K
def cam_of(pr): return cameras.get(pr['camera']) or cameras.get(pr['camera'].removeprefix('v2 '))
def distort(cam, x, y):
    r2 = x * x + y * y; k1, k2, k3, p1, p2 = (cam.get(k, 0) for k in ('k1', 'k2', 'k3', 'p1', 'p2'))
    rad = 1 + k1 * r2 + k2 * r2 ** 2 + k3 * r2 ** 3
    return x * rad + 2 * p1 * x * y + p2 * (r2 + 2 * x * x), y * rad + 2 * p2 * x * y + p1 * (r2 + 2 * y * y)
def project(pr, world):
    cam = cam_of(pr); R = rod(np.array(pr['rotation'])); C = np.array(pr['translation'])
    p = R @ (np.asarray(world) - C)
    if p[2] <= 0: return None
    xd, yd = distort(cam, p[0] / p[2], p[1] / p[2])
    w, h = pr['width'], pr['height']; s = max(w, h)
    return ((cam['focal_x'] * xd + cam.get('c_x', 0)) * s + (w - 1) / 2, (cam['focal_y'] * yd + cam.get('c_y', 0)) * s + (h - 1) / 2)
def undistort(cam, xd, yd):
    x, y = xd, yd
    for _ in range(20):
        ex, ey = distort(cam, x, y); x, y = x - (ex - xd), y - (ey - yd)
    return x, y
def ray(pr, px, py):
    cam = cam_of(pr); w, h = pr['width'], pr['height']; s = max(w, h)
    xd = ((px - (w - 1) / 2) / s - cam.get('c_x', 0)) / cam['focal_x']; yd = ((py - (h - 1) / 2) / s - cam.get('c_y', 0)) / cam['focal_y']
    x, y = undistort(cam, xd, yd); d = np.array([x, y, 1.0]); d /= np.linalg.norm(d)
    return np.array(pr['translation']), rod(np.array(pr['rotation'])).T @ d
def dsm_z(x, y):
    c, r = ~T * (x, y); c, r = int(c), int(r)
    if 0 <= r < Z.shape[0] and 0 <= c < Z.shape[1] and Z[r, c] != nod: return float(Z[r, c])
    return None
def cast(origin, d, step=0.25, maxd=400):
    prev = None
    for t in np.arange(1, maxd, step):
        p = origin + t * d; z = dsm_z(p[0], p[1])
        if z is None: prev = None; continue
        if p[2] <= z:
            if prev is not None:  # refine by bisection between prev and t
                a, b = prev, t
                for _ in range(20):
                    m = (a + b) / 2; q = origin + m * d; zq = dsm_z(q[0], q[1])
                    if zq is None: break
                    if q[2] <= zq: b = m
                    else: a = m
                p = origin + (a + b) / 2 * d
            return p
        prev = t
    return None

imgs = {}
def gray(name):
    if name not in imgs: imgs[name] = np.asarray(Image.open(os.path.join(task, name)).convert('L'), float)
    return imgs[name]
def corners(g, n=60, border=None):
    border = border or max(60, int(0.04 * min(g.shape)))
    gx, gy = sobel(g, 1), sobel(g, 0); w = 7
    a, b, c = uniform_filter(gx * gx, w), uniform_filter(gy * gy, w), uniform_filter(gx * gy, w)
    resp = (a * b - c * c) - 0.04 * (a + b) ** 2
    resp[:border] = resp[-border:] = 0; resp[:, :border] = resp[:, -border:] = 0
    peaks = (resp == maximum_filter(resp, 61)) & (resp > resp.max() * 0.01)
    ys, xs = np.nonzero(peaks); order = np.argsort(-resp[ys, xs])[:n]
    return list(zip(xs[order], ys[order]))
def ncc_search(gA, xa, ya, gB, xb, yb, half=20, R=40):
    pa = gA[ya - half:ya + half + 1, xa - half:xa + half + 1]
    y0, x0 = int(round(yb)) - half - R, int(round(xb)) - half - R
    if y0 < 0 or x0 < 0 or y0 + 2 * (half + R) + 1 > gB.shape[0] or x0 + 2 * (half + R) + 1 > gB.shape[1]: return None
    win = gB[y0:y0 + 2 * (half + R) + 1, x0:x0 + 2 * (half + R) + 1]
    pa = pa - pa.mean(); n = pa.size
    num = fftconvolve(win, pa[::-1, ::-1], mode='valid')
    s1 = fftconvolve(win, np.ones(pa.shape), 'valid'); s2 = fftconvolve(win * win, np.ones(pa.shape), 'valid')
    den = np.sqrt(np.maximum(s2 - s1 ** 2 / n, 1e-6) * (pa * pa).sum())
    ncc = num / den; iy, ix = np.unravel_index(np.argmax(ncc), ncc.shape)
    return ix - R + (int(round(xb)) - xb), iy - R + (int(round(yb)) - yb), float(ncc.max())

names = sorted(n for n in shots if os.path.exists(os.path.join(task, n)))
results = []
for A, B in itertools.combinations(names, 2):
    prA, prB = shots[A], shots[B]
    if np.linalg.norm(np.array(prA['translation'])[:2] - np.array(prB['translation'])[:2]) > float(os.environ.get('MAXBASE', 60)): continue
    gA, gB = gray(A), gray(B); offs = []
    for xa, ya in corners(gA):
        o, d = ray(prA, xa, ya); P = cast(o, d)
        if P is None: continue
        pb = project(prB, P)
        if pb is None or not (60 <= pb[0] < prB['width'] - 60 and 60 <= pb[1] < prB['height'] - 60): continue
        m = ncc_search(gA, xa, ya, gB, pb[0], pb[1])
        if m and m[2] > 0.7: offs.append((m[0], m[1]))
    if len(offs) >= 8:
        offs = np.array(offs); med = np.median(offs, 0); mad = np.median(np.abs(offs - med), 0)
        within5 = float(np.mean(np.hypot(*offs.T) <= 5)); within10 = float(np.mean(np.hypot(*offs.T) <= 10))
        results.append((A, B, len(offs), med, within5, within10))
        print(f"{A[-12:-4]} -> {B[-12:-4]}: matches={len(offs):3d} median offset=({med[0]:+.1f},{med[1]:+.1f}) px  MAD=({mad[0]:.1f},{mad[1]:.1f})  <=5px:{within5:.0%} <=10px:{within10:.0%}")
if results:
    allmed = np.array([r[3] for r in results])
    print(f"\npairs={len(results)} median |offset|={np.median(np.hypot(*allmed.T)):.1f}px  mean <=5px={np.mean([r[4] for r in results]):.0%}  mean <=10px={np.mean([r[5] for r in results]):.0%}")
