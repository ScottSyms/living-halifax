"""Suspension bridges, from an optional cities/<CITY>/bridges.json: decks at their measured height, with towers, cables,
hangers, trusses and piers. One entry a bridge, distances in metres along the deck from its first point:
  deck [[lon, lat, height], ...]   towers [first, second]   top height of the tower tops   ends where the cables come down to the deck
  cable distance of each cable from the middle   middle how far left of the deck line the middle is   hangers spacing   sag of the side cables
  ground [[lon, lat, height], ...] the measured ground about each end, which a coarse terrain model smooths away"""
import json, os
import numpy as np, shapely, shapely.ops
from geo import *
GREEN, CABLE = 10, 11      # tints of the 'structure' style, see web/src/engine/buildings.ts
REACH = 14                 # a road this near the deck line, all along, is on the bridge

class Bridge:
    def __init__(s, d):
        a = np.array(d['deck'], float); s.name = d['name']; s.d = d; x, n = fwd(a[:, 0], a[:, 1]); s.line = shapely.LineString(np.column_stack([x, n])); s.z = a[:, 2]
        s.s = np.concatenate([[0], np.cumsum(np.hypot(np.diff(x), np.diff(n)))]); s.area = s.line.buffer(REACH, cap_style='flat')
    def deck(s, d): return np.interp(d, s.s, s.z)
    def carries(s, g): return shapely.intersection(g, s.line.buffer(REACH)).length > .9 * g.length
    def ground(s, HG, gx, gn):
        """Set the height grid to the measured ground near the ends, easing into what is around it."""
        for lon, lat, z in s.d.get('ground', []):
            x, n = fwd(np.array([lon]), np.array([lat])); i, j = int(np.argmin(abs(gx - x[0]))), int(np.argmin(abs(gn - n[0]))); d = min(np.hypot(x[0] - e[0], n[0] - e[1]) for e in (s.line.coords[0], s.line.coords[-1]))
            t = float(np.clip((150 - d) / 50, 0, 1)); HG[j, i] += (z - HG[j, i]) * t
    def room(s, g, z0):
        """How tall a building on ground at z0 can be and stay clear of the deck; no limit when it is not under it."""
        return float(s.deck(s.line.project(g.centroid))) - 6 - z0 if s.over(g) else 1e9
    def over(s, g): return g.intersects(s.area) and g.intersection(s.area).area > .04 * g.area
    def height(s, p): return s.deck(shapely.line_locate_point(s.line, shapely.points(p)))
    def at(s, d, off=0.0):
        """Point `off` metres left of the middle, with the direction along the bridge. Runs straight on past either end."""
        L = s.line.length; e = min(max(d, 1.0), L - 1.0); p = shapely.get_coordinates(shapely.line_interpolate_point(s.line, [e - 1, e + 1])); u = (p[1] - p[0]) / np.hypot(*(p[1] - p[0])); m = np.array([-u[1], u[0]])
        return p.mean(0) + u * (d - e) + m * (off + s.d.get('middle', 0)), u, m
    def cable(s, d):
        a, b = s.d['towers']; top = s.d['top'] - .6; e0, e1 = s.d['ends']
        if a <= d <= b: m = (a + b) / 2; low = float(s.deck(m)) + 2.2; return low + (top - low) * ((d - m) / (b - a) * 2) ** 2
        t = (d - e0) / (a - e0) if d < a else (e1 - d) / (e1 - b); z = float(s.deck(e0 if d < a else e1)) + 1.2
        return z + (top - z) * t - 4 * s.d['sag'] * t * (1 - t)
    def beams(s, ground, clear):
        """(start, end, width, depth, tint, small) for every member; `clear` says whether a pier can stand at a point."""
        out = []; a, b = s.d['towers']; e0, e1 = s.d['ends']; c = s.d['cable']; top = s.d['top']; P = lambda d, off, z: np.array([*s.at(d, off)[0], z])
        def add(p, q, w, h, tint=GREEN, small=False): out.append((p, q, w, h, tint, small))
        for t in (a, b):
            dk = float(s.deck(t)); leg = lambda z, k: P(t, k * (c + .25 + 3.0 * (top - z) / top), z)
            for k in (-1, 1):
                add(leg(3.0, k), leg(top, k), 2.2, 3.4)
                f = leg(3.0, k)[:2]; add(np.array([*f, -9.0]), np.array([*f, 5.0]), 7.0, 10.0, 0)
            # crossed bracing: two panels over the road, two under it
            lv = [(dk + 7.5, dk + 7.5 + (top - 2 - dk - 7.5) / 2), (dk + 7.5 + (top - 2 - dk - 7.5) / 2, top - 2), (7.0, 7.0 + (dk - 12) / 2), (7.0 + (dk - 12) / 2, dk - 5)]
            for lo, hi in lv:
                add(leg(lo, -1), leg(hi, 1), 1.0, 1.2); add(leg(hi, -1), leg(lo, 1), 1.0, 1.2)
            for z in {round(z, 2) for q in lv for z in q}: add(leg(z, -1), leg(z, 1), 1.3, 1.7)
        for k in (-1, 1):
            off = k * c
            ds = np.concatenate([np.linspace(e0, a, 14)[:-1], np.linspace(a, b, 41)[:-1], np.linspace(b, e1, 14)])
            for p, q in zip(ds[:-1], ds[1:]): add(P(p, off, s.cable(p)), P(q, off, s.cable(q)), .7, .7, CABLE)
            for e, w in ((e0, -1), (e1, 1)):   # and on down to the anchorage
                q = P(e + w * 42, off, 0); q[2] = min(float(ground(q[0], q[1])) + 1.0, float(s.deck(e)) - 6); add(P(e, off, s.cable(e)), q, .7, .7, CABLE)
            for lo, hi in ((e0, a), (a, b), (b, e1)):
                n = max(2, round((hi - lo) / s.d['hangers']))
                for d in np.linspace(lo, hi, n + 1)[1:-1]:
                    z0, z1 = float(s.deck(d)) - .6, s.cable(d)
                    if z1 - z0 > 1.6: add(P(d, off, z0), P(d, off, z1), .22, .22, CABLE, True)
            # the truss that stiffens the hung deck
            m = max(2, round((e1 - e0) / 10)); ds = np.linspace(e0, e1, m + 1)
            for i, (p, q) in enumerate(zip(ds[:-1], ds[1:])):
                z0, z1 = float(s.deck(p)), float(s.deck(q)); add(P(p, off, z0 - 4.2), P(q, off, z1 - 4.2), .6, .6); add(P(p, off, z0 - 1.5), P(q, off, z1 - 1.5), .5, .6)
                add(P(p, off, z0 - (4.2 if i % 2 else 1.5)), P(q, off, z1 - (1.5 if i % 2 else 4.2)), .35, .35, GREEN, True)
        # approach viaducts: a pair of columns every 30 m or so, moved along where a road is in the way
        for lo, hi in ((0, e0), (e1, s.line.length)):
            n = int((hi - lo) // 30)
            for d in (np.linspace(lo, hi, n + 1)[1:] if lo == 0 else np.linspace(lo, hi, n + 1)[:-1]) if n else []:
                for sh in (0, 5, -5, 9, -9):
                    q = [P(d + sh, k * c * .72, 0) for k in (-1, 1)]; dk = float(s.deck(d + sh)); g = [float(ground(p[0], p[1])) for p in q]
                    if dk - min(g) < 5: break
                    if not all(clear(p[:2]) for p in q): continue
                    for p, z in zip(q, g): add(np.array([p[0], p[1], z - 4]), np.array([p[0], p[1], dk - 2.4]), 1.6, 1.8, 0)
                    add(np.array([*P(d + sh, -c, 0)[:2], dk - 2.2]), np.array([*P(d + sh, c, 0)[:2], dk - 2.2]), 1.8, 1.8, 0); break
        return out
def clear(all_, g):
    """The part of a footprint from which the sky can be seen: under a deck the LiDAR measured the deck."""
    for w in all_:
        if w.over(g):
            q = g.difference(w.line.buffer(REACH + 3)); q = max(shapely.get_parts(q), key=lambda p: p.area, default=q)
            g = q if q.area > 60 else shapely.Polygon([(0, 0), (.1, 0), (0, .1)])
    return g
def approaches(all_, roads):
    """Streets that meet a deck: a short piece in line with it is part of it; any other comes down to the ground over its first
    45 m. Gives the roads with those pieces cut out and marked as bridges, and for each the deck's height and whether the deck is at its far end."""
    out, more, taper = [], [], {}
    for r in roads:
        g = r[0]; w = next((w for w in all_ if not r[4] and r[1] < 6 and any(w.line.distance(shapely.Point(c)) < 1.5 for c in (g.coords[0], g.coords[-1]))), None)
        if w is None: out.append(r); continue
        if max(w.line.distance(shapely.Point(c)) for c in g.coords) < 1.5: out.append((*r[:4], 1, *r[5:])); continue
        back = w.line.distance(shapely.Point(g.coords[0])) >= 1.5
        if back: g = g.reverse()
        L = min(45.0, g.length); a = shapely.ops.substring(g, 0, L); taper[len(out)] = (float(w.deck(w.line.project(shapely.Point(g.coords[0])))), back)
        out.append((a.reverse() if back else a, *r[1:4], 1, *r[5:]))
        if g.length - L > 1: b = shapely.ops.substring(g, L, g.length); more.append((b.reverse() if back else b, *r[1:]))
    return out + more, taper
def beam(p, q, w, h):
    """A square-cut bar from p to q, `w` across and `h` deep. Upright bars take `w` across the way they lean least."""
    d = q - p; d = d / np.linalg.norm(d); r = np.cross(d, [0, 0, 1.]) if abs(d[2]) < .95 else None
    if r is None or np.linalg.norm(r) < 1e-6: r = np.array([1., 0, 0])
    r = r / np.linalg.norm(r); u = np.cross(r, d); u = u / np.linalg.norm(u); r = np.cross(d, u)
    c = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]; V = np.array([e + r * a + u * b for e in (p, q) for a, b in c]); I = []
    for i in range(4): j = (i + 1) % 4; I += [i, i + 4, j, j, i + 4, j + 4]
    I += [0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6]
    t = V[np.array(I).reshape(-1, 3)]; o = np.einsum('ij,ij->i', np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), t.mean(1) - V.mean(0)); I = np.array(I).reshape(-1, 3); I[o < 0] = I[o < 0][:, ::-1]
    return V, I.reshape(-1)
def load():
    p = os.path.join(CITY_DIR, 'bridges.json'); return [Bridge(d) for d in json.load(open(p, encoding='utf8'))] if os.path.exists(p) else []
