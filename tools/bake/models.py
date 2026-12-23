"""Small landmarks that a plain block cannot show, from an optional cities/<CITY>/models.json. One entry a landmark:
  name   at [lon, lat] its middle   turn degrees from east to its long side   parts, heights in metres above its lowest ground, or its
  middle ground with "ground": "middle", or a height above the sea with "base" (for a big building on a slope). Any part can move and turn: "at" [along, across], "turn" degrees.
  {"box": [length, width], "z": [low, high]}   {"hip": [length, width], "z": [eave, ridge]}   {"round": sides, "profile": [[radius, z], ...]}
  {"posts": count, "r": distance from the middle, "z": [low, high], "w": width}
  {"clocks": radius, "r": distance from the middle, "z": height}   four faces, square to the sides
  {"hall": [length, width], "z": [base, eave, ridge], "roof": color}   walls with a gable at each end, under a pitched roof
  {"plan": [[along, across], ...], "z": [low, high]}   a flat-roofed block of any outline
  {"windows": count, "size": [width, height], "z": sill, "along": distance from first to last, "out": distance from the middle, "sides": 1 or 2}
Each part has a "color": white, copper, slate, dark, granite, ironstone, brick, cream, red, brown, glass (lit at night) or boards (white walls with windows). An entry replaces the footprint it stands on.

churches.json holds more entries of the same kind, fitted to measured roofs rather than made by hand. steeples.json adds a steeple to a church that keeps its own footprint: at, turn, width, shoulder where the shaft ends, top, sides of
the spire, color, roof, and "dome": true for a round one. fences.json holds railings: line [[lon, lat], ...], height, and gates
[{"at": [lon, lat], "width": metres, "pillar": height}], where the line opens between two stone pillars."""
import json, math, os
import numpy as np, shapely, mapbox_earcut as earcut
from geo import *
COLOR = {'white': ('structure', 14), 'copper': ('structure', 12), 'dark': ('structure', 13), 'slate': ('structure', 15), 'boards': ('wood', 9),
         'granite': ('structure', 16), 'ironstone': ('structure', 17), 'brick': ('structure', 18), 'glass': ('structure', 19), 'cream': ('structure', 20), 'red': ('structure', 21), 'iron': ('structure', 22), 'crimson': ('structure', 23), 'brown': ('structure', 27)}

def ring(n, r, a=0.0): t = (np.arange(n) + .5) * 2 * math.pi / n + a; return np.column_stack([np.cos(t), np.sin(t)]) * r
def lathe(n, prof):
    V, I = [], []
    for k, (r, z) in enumerate(prof):
        V.append(np.column_stack([ring(n, r), np.full(n, float(z))]))
        if k: a = np.arange(n); b = (a + 1) % n; o = (k - 1) * n; I.append(np.column_stack([o + a, o + b, o + n + a, o + b, o + n + b, o + n + a]).reshape(-1))
    V.append([[0, 0, prof[-1][1]]]); a = np.arange(n); o = (len(prof) - 1) * n; I.append(np.column_stack([o + a, o + (a + 1) % n, np.full(n, len(prof) * n)]).reshape(-1))
    return np.vstack(V), np.concatenate(I)
def box3(l, w, z0, z1):
    V = np.array([[x * l / 2, y * w / 2, z] for z in (z0, z1) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))], float); I = []
    for i in range(4): j = (i + 1) % 4; I += [i, j, i + 4, j, j + 4, i + 4]
    return V, np.array(I + [4, 5, 6, 4, 6, 7])
def prism(c, z0, z1):
    c = np.asarray(c, float); c = c if shapely.Polygon(c).exterior.is_ccw else c[::-1]; n = len(c); V = np.vstack([np.column_stack([c, np.full(n, float(z))]) for z in (z0, z1)]); I = []
    for i in range(n): j = (i + 1) % n; I += [i, j, i + n, j, j + n, i + n]
    return V, np.concatenate([np.array(I), earcut.triangulate_float64(c, np.array([n], np.uint32)).astype(int) + n])
def hip(l, w, z0, z1):
    q = max(0.0, (l - w) / 2); V = np.array([[-l / 2, -w / 2, z0], [l / 2, -w / 2, z0], [l / 2, w / 2, z0], [-l / 2, w / 2, z0], [-q, 0, z1], [q, 0, z1]], float)
    return V, np.array([0, 1, 5, 0, 5, 4, 1, 2, 5, 2, 3, 4, 2, 4, 5, 3, 0, 4])
def hall(l, w, z0, z1, z2, over=.35):
    """(walls, roof): the roof stands proud of the walls by `over`."""
    a, b = l / 2, w / 2; V = np.array([[x, y, z] for z in (z0, z1) for x, y in ((-a, -b), (a, -b), (a, b), (-a, b))] + [[-a, 0, z2], [a, 0, z2]], float); I = []
    for i in range(4): j = (i + 1) % 4; I += [i, j, i + 4, j, j + 4, i + 4]
    I += [5, 6, 9, 7, 4, 8]; a += over; e = z1 - (z2 - z1) / b * over + .12; b += over; z2 += .12
    return (V, np.array(I)), (np.array([[-a, -b, e], [a, -b, e], [a, 0, z2], [-a, 0, z2], [a, b, e], [-a, b, e], [-a, -b, e - .3], [a, -b, e - .3], [a, b, e - .3], [-a, b, e - .3]], float), np.array([0, 1, 2, 0, 2, 3, 4, 5, 3, 4, 3, 2, 6, 7, 1, 6, 1, 0, 8, 9, 5, 8, 5, 4]))
def arch(w, h, z, x, out):
    """A tall window with a pointed head, on the side facing +y."""
    s = h - min(h * .4, w * .9); return np.array([[x + w / 2, out, z], [x - w / 2, out, z], [x - w / 2, out, z + s], [x, out, z + h], [x + w / 2, out, z + s]], float), np.array([0, 1, 2, 0, 2, 3, 0, 3, 4])
def bar(a, b, z0, z1, w):
    """A box from a to b on the plan, w wide; z0 and z1 may each be a pair, for a slope."""
    a, b = np.asarray(a, float), np.asarray(b, float); d = (b - a) / max(1e-6, float(np.hypot(*(b - a)))); m = np.array([-d[1], d[0]]) * w / 2; lo, hi = np.broadcast_to(z0, 2), np.broadcast_to(z1, 2)
    V = np.array([[*q, z[k]] for z in (lo, hi) for q, k in ((a - m, 0), (b - m, 1), (b + m, 1), (a + m, 0))]); I = []
    for i in range(4): j = (i + 1) % 4; I += [i, j, i + 4, j, j + 4, i + 4]
    return V, np.array(I + [4, 5, 6, 4, 6, 7])
def slab(u, half, r, off, a, thick=.05):
    """A flat bar on a clock face: `u` from the middle outwards at angle `a`, standing `off` in front of the wall at `r`."""
    d, m = np.array([math.sin(a), math.cos(a)]), np.array([math.cos(a), -math.sin(a)]); c = [d * u[0] - m * half, d * u[1] - m * half, d * u[1] + m * half, d * u[0] + m * half]
    return np.array([[r + off, y, z] for y, z in c]), np.array([0, 1, 2, 0, 2, 3])
class Model:
    def __init__(s, d):
        s.d = d; s.name = d['name']; x, n = fwd(np.array([d['at'][0]]), np.array([d['at'][1]])); s.c = np.array([float(x[0]), float(n[0])]); t = math.radians(d.get('turn', 0)); s.R = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])
        s.keep, s.under = d.get('keep', False), None; F = []
        for p in d['parts']:
            if 'box' in p or 'hall' in p: l, w = p.get('box') or p['hall']; F.append(shapely.Polygon(s.move(p, np.array([[-l, -w], [l, -w], [l, w], [-l, w]]) / 2) @ s.R.T + s.c))
            if 'plan' in p: F.append(shapely.Polygon(s.move(p, np.array(p['plan'], float)) @ s.R.T + s.c).buffer(0))
        s.foot = shapely.unary_union(F); s.top = max([p['z'][-1] for p in d['parts'] if isinstance(p.get('z'), list)] + [q[1] for p in d['parts'] for q in p.get('profile', [])])
    @staticmethod
    def move(p, v): t = math.radians(p.get('turn', 0)); return v @ np.array([[math.cos(t), math.sin(t)], [-math.sin(t), math.cos(t)]]) + np.array(p.get('at', [0, 0]))
    def ground(s, height):
        """The height it stands on."""
        if 'base' in s.d: return float(s.d['base'])
        if s.under is not None: b = s.under; X, Y = np.meshgrid(np.arange(b.bounds[0], b.bounds[2], 2), np.arange(b.bounds[1], b.bounds[3], 2)); m = shapely.contains_xy(b, X, Y); return float(np.median(height(X[m], Y[m])))
        c = shapely.get_coordinates(s.foot if s.foot.geom_type == 'Polygon' else s.foot.convex_hull)
        if s.d.get('ground') != 'middle': return float(height(c[:, 0], c[:, 1]).min())
        b = s.foot.bounds; X, Y = np.meshgrid(np.arange(b[0], b[2], 2), np.arange(b[1], b[3], 2)); m = shapely.contains_xy(s.foot, X, Y); return float(np.median(height(X[m], Y[m])))
    def meshes(s, z0):
        """(points, triangles, style, tint) of every part, on ground at z0."""
        def put(v, i, c, turn=0.0):
            v = np.asarray(v, float); a = np.array([[math.cos(turn), -math.sin(turn)], [math.sin(turn), math.cos(turn)]]); return np.column_stack([s.move(p, v[:, :2] @ a.T) @ s.R.T + s.c, v[:, 2] + z0]), i, *COLOR[c]
        for p in s.d['parts']:
            c = p.get('color', 'white')
            if 'box' in p: yield put(*box3(*p['box'], *p['z']), c)
            elif 'plan' in p: yield put(*prism(p['plan'], *p['z']), c)
            elif 'hip' in p: yield put(*hip(*p['hip'], *p['z']), c)
            elif 'hall' in p:
                walls, roof = hall(*p['hall'], *p['z']); yield put(*walls, c); yield put(*roof, p.get('roof', 'slate'))
            elif 'windows' in p:
                n = p['windows']
                for k in range(p.get('sides', 2)):
                    for x in (np.linspace(-.5, .5, n) * p['along'] if n > 1 else [0.0]): yield put(*arch(*p['size'], p['z'], x, p['out'] + .1), p.get('color', 'glass'), k * math.pi)
            elif 'round' in p: yield put(*lathe(p['round'], p['profile']), c)
            elif 'posts' in p:
                for a in (np.arange(p['posts']) + .5) * 2 * math.pi / p['posts']: v, i = box3(p['w'], p['w'], *p['z']); v[:, 0] += p['r']; yield put(v, i, c, a)
            elif 'rail' in p:   # a railing round `rail` sides, open on side `gap`
                n = p['rail']; q = ring(n, p['r']); z = p['z']
                for k in range(n):
                    if k == p.get('gap'): continue
                    a, b = q[k], q[(k + 1) % n]; yield put(*bar(a, b, z[1] - .08, z[1], .07), c)
                    for t in np.linspace(0, 1, 13): e = a + (b - a) * t; yield put(*bar(e - [.02, 0], e + [.02, 0], z[0], z[1], .04), c)
            elif 'clocks' in p:
                for k in range(4):
                    t = k * math.pi / 2; r, z = p['clocks'], p['z']
                    for rr, off, cc in ((r * 1.14, .06, 'white'), (r, .13, 'dark')):
                        q = ring(20, rr); v = np.column_stack([np.full(20, p['r'] + off), q[:, 0], q[:, 1] + z]); yield put(np.vstack([v, [[p['r'] + off, 0, z]]]), np.array([[j, (j + 1) % 20, 20] for j in range(20)]).reshape(-1), cc, t)
                    bars = [((r * .78, r * .93), .05, h * math.pi / 6) for h in range(12)] + [((0, r * .5), .07, -math.pi / 3), ((0, r * .75), .05, math.pi / 3)]
                    for u, w, a in bars: v, i = slab(u, w, p['r'], .2, a); v[:, 2] += z; yield put(v, i, 'white', t)
class Fence:
    """Iron railings: posts, two rails and pickets on the ground's own slope."""
    def __init__(s, d):
        f = lambda P: np.column_stack(fwd(*np.array(P, float).T)); s.h = d['height']; line = shapely.LineString(f(d['line'])); s.pillars = []; s.gates = []
        for g in d.get('gates', []):
            at = shapely.Point(f([g['at']])[0]); u = line.project(at); hole = line.interpolate(u).buffer(g['width'] / 2); ends = shapely.get_parts(shapely.intersection(shapely.boundary(hole), line)); s.pillars += [(e.x, e.y, g['pillar'], g.get('thick', .7)) for e in ends]; s.gates.append(hole)
        s.parts = [p for p in shapely.get_parts(shapely.difference(line, shapely.unary_union(s.gates)) if s.gates else line) if p.length > .5]
    def pieces(s, x0, n0, size, height):
        """(points, triangles, style, tint, base, fine) of all that stands in the tile at x0, n0. `fine` is only worth drawing near."""
        iron, stone, inside = COLOR['iron'], COLOR['granite'], lambda q: x0 <= q[0] < x0 + size and n0 <= q[1] < n0 + size; Z = lambda q: float(height(np.array([q[0]]), np.array([q[1]]))[0])
        for x, y, h, w in s.pillars:
            if inside((x, y)): z = Z((x, y)); yield *bar((x - w / 2, y), (x + w / 2, y), z - 1, z + h, w), *stone, z, False; yield *bar((x - w * .65, y), (x + w * .65, y), z + h, z + h + .2, w * 1.3), *stone, z, False
        for p in s.parts:
            c = shapely.get_coordinates(p)
            for a, b in zip(c[:-1], c[1:]):
                L = float(np.hypot(*(b - a))); n = max(1, round(L / 2.5)); q = [a + (b - a) * k / n for k in range(n + 1)]; z = [Z(e) for e in q]; d = (b - a) / max(L, 1e-6)
                for k in range(n):
                    if not inside((q[k] + q[k + 1]) / 2): continue
                    for r in (.25, s.h - .3): yield *bar(q[k], q[k + 1], (z[k] + r, z[k + 1] + r), (z[k] + r + .08, z[k + 1] + r + .08), .06), *iron, z[k], False
                    yield *bar(q[k] - d * .06, q[k] + d * .06, z[k] - .5, z[k] + s.h + .15, .12), *iron, z[k], False
                    m = max(1, round(L / n / .28))
                    for j in range(1, m): t = j / m; e = q[k] + (q[k + 1] - q[k]) * t; g = z[k] + (z[k + 1] - z[k]) * t; yield *bar(e - d * .02, e + d * .02, g + .1, g + s.h, .04), *iron, g, True
def steeple(d):
    w, a, b = d['width'], d['shoulder'], d['top']; c, roof = d.get('color', 'white'), d.get('roof', d.get('color', 'white'))
    if d.get('dome'): r = w / 2; h = b - a; prof = [[r, a]] + [[round(r * math.cos(t), 2), round(a + (h - .8) * math.sin(t), 2)] for t in np.linspace(.15, 1.35, 6)] + [[.08, b]]
    elif d.get('sides', 8) == 4: prof = [[w * .77, a], [.06, b]]
    else: prof = [[w * .56, a], [.06, b]]
    return {'name': d['name'], 'at': d['at'], 'turn': d['turn'], 'keep': True, 'parts': [{'box': [w * (.7 if d.get('dome') else 1)] * 2, 'z': [-4, a], 'color': c}, {'round': 16 if d.get('dome') else d.get('sides', 8), 'profile': prof, 'color': roof}]}
def read(name): p = os.path.join(CITY_DIR, name); return json.load(open(p, encoding='utf8')) if os.path.exists(p) else []
def load(): return [Model(d) for d in read('models.json') + read('churches.json') + [steeple(q) for q in read('steeples.json')]]
def fences(): return [Fence(d) for d in read('fences.json')]
