"""Earthworks too fine for the city's ground grid, such as a fort with ramparts and a ditch: set into a hole in the ground, with
measured surfaces and upright walls. From an optional cities/<CITY>/forts.json, one entry a fort:
  name   grid an 8-bit grey picture of its surface, north up   corner [lon, lat] of the middle of its first pixel   cell metres a pixel
  low, step   height = low + step * grey, above sea level   outline [[lon, lat], ...] where it meets the ground around it
  clear   metres round it with no scattered trees
  levels [{"rings": [[[lon, lat], ...], ...], "color": grass or gravel, "paved": [ring, ...]}]   its parts: rings are outer first, then holes
Each level has a smooth surface of its own, from the pixels inside it. A stone wall stands wherever two levels meet at different
heights, and what no level covers is the grass bank outside. Buildings inside the outline are left to models.json."""
import json, os
import numpy as np, shapely
from scipy import ndimage
from PIL import Image
from geo import *
TINT = {'grass': 24, 'gravel': 25, 'paved': 26, 'stone': 17}
EASE, CELL_M = 5.0, 2.5    # metres over which the edge meets the ground; size of the facets

def parts(g): return [p for p in shapely.get_parts(g) if p.geom_type == 'Polygon' and p.area > .05]
class Fort:
    def __init__(s, d):
        s.name = d['name']; s.d = d; xy = lambda P: np.column_stack(fwd(*np.array(P, float).T)); f = lambda R: shapely.Polygon(xy(R[0]), [xy(r) for r in R[1:]]).buffer(0)
        Z = d['low'] + d['step'] * np.asarray(Image.open(os.path.join(CITY_DIR, d['grid'])).convert('L'), float); s.c = d['cell']; h, w = Z.shape
        s.x0, s.n1 = xy([d['corner']])[0]; X, Y = np.meshgrid(s.x0 + np.arange(w) * s.c, s.n1 - np.arange(h) * s.c); s.area = f([d['outline']]); s.clear = s.area.buffer(d.get('clear', 0)); s.edge = shapely.boundary(s.area)
        L = [(f(v['rings']), v.get('color', 'grass'), [f([r]) for r in v.get('paved', [])]) for v in d['levels']]; L.append((s.area.difference(shapely.union_all([g for g, *_ in L])), 'grass', [])); s.levels = []
        for g, color, paved in L:
            m = shapely.contains_xy(g.buffer(-2.2 * s.c), X, Y)
            if not m.any(): m = shapely.contains_xy(g, X, Y)
            if not m.any(): continue
            near = ndimage.distance_transform_edt(~m, return_distances=False, return_indices=True); pv = shapely.union_all(paved) if paved else shapely.Polygon()
            s.levels.append((g, ndimage.gaussian_filter(Z[near[0], near[1]], 1.3), [(shapely.intersection(g, pv), 'paved'), (shapely.difference(g, pv), color)]))
    def z(s, k, p, ground):
        """The height of level k at points p."""
        v = ndimage.map_coordinates(s.levels[k][1], [(s.n1 - p[:, 1]) / s.c, (p[:, 0] - s.x0) / s.c], order=1, mode='nearest'); d = shapely.distance(shapely.points(p), s.edge); t = np.clip(d / EASE, 0, 1)
        return v * t + (ground(p[:, 0], p[:, 1]) + .06) * (1 - t)
    def meshes(s, x0, n0, size, ground, tri):
        """(points, triangles, tint) of what stands in the tile at x0, n0. `ground` is the height outside; `tri` cuts a polygon into triangles."""
        bx = shapely.box(x0, n0, x0 + size, n0 + size)
        if not bx.intersects(s.area): return
        for k, (g, _, faces) in enumerate(s.levels):
            for face, color in faces:
                q = shapely.intersection(face, bx); P, I, n = [], [], 0
                if q.is_empty: continue
                b = q.bounds; a, c = np.meshgrid(np.arange(np.floor(b[0] / CELL_M), np.ceil(b[2] / CELL_M)) * CELL_M, np.arange(np.floor(b[1] / CELL_M), np.ceil(b[3] / CELL_M)) * CELL_M); cells = shapely.box(a.ravel(), c.ravel(), a.ravel() + CELL_M, c.ravel() + CELL_M); shapely.prepare(q)
                for p in shapely.intersection(q, cells[shapely.intersects(q, cells)]):
                    for r in parts(p): v, t = tri(r); v = np.asarray(v)[:, :2]; P.append(v); I.append(np.asarray(t).reshape(-1) + n); n += len(v)
                if P: v = np.vstack(P); yield np.column_stack([v, s.z(k, v, ground)]), np.concatenate(I), TINT[color]
            P, I = [], []
            for part in parts(g):
                for ring in [part.exterior, *part.interiors]:
                    c = shapely.get_coordinates(ring)
                    for a, b in zip(c[:-1], c[1:]):
                        L = float(np.hypot(*(b - a)))
                        if L < .02: continue
                        m = max(1, int(np.ceil(L / CELL_M))); q = a + (b - a) * (np.arange(m + 1) / m)[:, None]; mid = (q[1:] + q[:-1]) / 2; nrm = np.array([(b - a)[1], -(b - a)[0]]) / L * .15; hi = s.z(k, q, ground); lo = np.full(m, -1)
                        for j, (o, *_r) in enumerate(s.levels):
                            if j != k: lo[(shapely.contains_xy(o, mid + nrm)) | (shapely.contains_xy(o, mid - nrm))] = j
                        for e in range(m):
                            if not (x0 <= mid[e][0] < x0 + size and n0 <= mid[e][1] < n0 + size): continue
                            t = hi[[e, e + 1]]; u = t - 3 if lo[e] < 0 else s.z(lo[e], q[[e, e + 1]], ground) - .3
                            if (t - u).max() <= .3: continue
                            o = 4 * len(P); u = np.minimum(u, t); P.append(np.array([[*q[e], t[0]], [*q[e + 1], t[1]], [*q[e + 1], u[1]], [*q[e], u[0]]])); I += [o, o + 2, o + 1, o, o + 3, o + 2]
            if P: yield np.vstack(P), np.array(I), TINT['stone']
def load():
    p = os.path.join(CITY_DIR, 'forts.json'); return [Fort(d) for d in json.load(open(p, encoding='utf8'))] if os.path.exists(p) else []
