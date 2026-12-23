"""Roof heights for building footprints from the 2 m LiDAR grid (ras/hag2.npy, see fetch_hag.py), plus an optional
cities/<CITY>/newer.json of buildings put up since the LiDAR was flown: [[lon, lat, height m, storeys, year], ...]."""
import json, os, sys
import numpy as np, shapely
from shapely import STRtree
from rasterio.features import rasterize, shapes
from rasterio.transform import Affine
from scipy import ndimage
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import *
RES, PAD = 2, 60          # metres a pixel; margin round each tile, so footprints on its edge are measured whole
K = (TILE + 2 * PAD) // RES
N_END = (TY1 + 1) * TILE

class Roofs:
    def __init__(s, geo):
        p = geo + '/ras/hag2.npy'; s.H = np.load(p, mmap_mode='r') if os.path.exists(p) else None
        p = os.path.join(CITY_DIR, 'newer.json'); s.new = json.load(open(p)) if os.path.exists(p) else []
        s.tree = STRtree(shapely.points(*fwd([r[0] for r in s.new], [r[1] for r in s.new]))) if s.new else None
    def newer(s, g):
        """Approved height of a building put up since the LiDAR: its permit is pinned inside the footprint."""
        if s.tree is None: return None
        q = s.tree.query(g, predicate='intersects'); return max((s.new[i][2] for i in q), default=None)
    def grid(s, tx, ty):
        r0 = (N_END - (ty * TILE + TILE + PAD)) // RES; c0 = (tx * TILE - PAD - GX0) // RES; out = np.full((K, K), np.nan, 'f4')
        a, b, c, d = max(r0, 0), min(r0 + K, s.H.shape[0]), max(c0, 0), min(c0 + K, s.H.shape[1])
        if a < b and c < d: v = s.H[a:b, c:d]; out[a - r0:b - r0, c - c0:d - c0] = np.where(v == 65535, np.nan, v / 10)
        return out, Affine(RES, 0, tx * TILE - PAD, 0, -RES, ty * TILE + TILE + PAD)
    def tile(s, tx, ty, geoms):
        """[(height or None, tiers)] per footprint. None: no roof there when the LiDAR was flown."""
        if s.H is None or not len(geoms): return [(None, None)] * len(geoms)
        H, T = s.grid(tx, ty); lab = rasterize([(g, i + 1) for i, g in enumerate(geoms)], out_shape=(K, K), transform=T, dtype='i4')
        # how far each cell stands off its neighbours: a roof is smooth, a tree crown is not
        F = np.nan_to_num(H); R = np.abs(F - ndimage.median_filter(F, 3)); L = ndimage.find_objects(lab); out = []
        for i, g in enumerate(geoms):
            w = L[i] if i < len(L) else None
            if w is None: out.append((None, None)); continue
            m = lab[w] == i + 1; h, r = H[w][m], R[w][m]; ok = np.isfinite(h)
            top = measure(h[ok], r[ok], g.area)
            out.append((top, tiers(g, H[w], m, T * Affine.translation(w[1].start, w[0].start)) if top and top > 14 and g.area > 350 else None))
        return out

def measure(h, r, area):
    """Roof height from the cells inside a footprint, or None when what was there is not this building."""
    if len(h) < 3: return None
    med, rough = float(np.median(h)), float(np.median(r))
    if med < 2.2: return None                                                  # bare ground: built since
    if rough > .75 or (med > 10 and rough > (.25 if area < 350 else .45)): return None   # tree crowns: woods before the lot was cleared, or a hidden roof
    if area < 350: return max(2.6, float(min(np.percentile(h, 90), med + 2.4)))   # the ridge, whatever tree leans over it
    return max(2.6, float(np.percentile(h[h > med * .5], 85)))

def split(v):
    """Otsu's threshold: the height that best parts two levels, and how much of the spread that explains."""
    v = np.sort(v); n = len(v); c = np.cumsum(v); k = np.arange(1, n); a, b = c[:-1] / k, (c[-1] - c[:-1]) / (n - k)
    q = k * (n - k) / n * (a - b) ** 2; j = int(np.argmax(q)); return (v[j] + v[j + 1]) / 2, a[j], b[j], q[j] / max(((v - v.mean()) ** 2).sum(), 1e-6)
def tiers(g, H, m, T, base=0.0):
    """[(polygon, bottom, top)], lowest first: a podium under a tower, a church under its steeple. None when it is one block."""
    v = H[m & np.isfinite(H)]
    if len(v) < 60: return None
    t, lo, hi, q = split(v)
    if hi - lo < 6 or q < .55: return None
    up = ndimage.binary_opening(m & (np.nan_to_num(H) > t), np.ones((2, 2))); lb, n = ndimage.label(up); low = max(base + 1, 3.0, float(np.percentile(v[v <= t], 70))); out = [(g, base, low)]
    for i in range(1, n + 1):
        c = lb == i
        if c.sum() < 25: continue
        ps = [shapely.geometry.shape(s) for s, z in shapes(c.astype('u1'), mask=c, transform=T, connectivity=4)]
        p = max(ps, key=lambda e: e.area); p = shapely.Polygon(p.exterior)
        with np.errstate(invalid='ignore'): r = shapely.minimum_rotated_rectangle(p)
        q_ = r if p.area / r.area > .78 else p.simplify(2.6)
        q_ = shapely.intersection(q_, g)
        q_ = max((e for e in getattr(q_, 'geoms', [q_]) if e.geom_type == 'Polygon'), key=lambda e: e.area, default=None)
        if q_ is None or q_.area < 80: continue
        sub = tiers(q_, H, c, T, low) if not base else None
        out += sub or [(q_, low, max(low + 1, float(np.percentile(H[c], 80))))]
    return out if len(out) > 1 else None
