"""Measured ground at 10 m from the LiDAR terrain raster named in the city's bake.json (see fetch_hag.py). Reads one of the
raster's own reduced copies in place, so a whole city is a few tens of megabytes.
Writes ras/dtm10.npy: metres, NaN where there is no data, north up from (GX0, N_END). fill_dtm.py fills the rest."""
import os, sys
os.environ.update({'GDAL_DISABLE_READDIR_ON_OPEN': 'EMPTY_DIR', 'GDAL_HTTP_MAX_RETRY': '4', 'GDAL_HTTP_RETRY_DELAY': '2', 'GDAL_HTTP_TIMEOUT': '120', 'GDAL_CACHEMAX': '256'})
import threading, time, numpy as np, rasterio, concurrent.futures as cf
from rasterio.warp import transform
from rasterio.windows import Window
from scipy import ndimage
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import *

R = sys.argv[1]; RES, B = 10, 512; K = TILE // RES; NX, NY = TX1 - TX0 + 1, TY1 - TY0 + 1; tl = threading.local(); t0 = time.time()
U = json.load(open(os.path.join(CITY_DIR, 'bake.json'), encoding='utf8'))['lidar']['dtm']
U = '/vsicurl/' + U if U.startswith('http') else U
with rasterio.open(U) as r: fit = [i for i, o in enumerate(r.overviews(1)) if abs(r.res[0]) * o <= RES * 1.01]
LV = {'overview_level': fit[-1]} if fit else {}
with rasterio.open(U, **LV) as r: CRS, A, W, H = r.crs, r.transform, r.width, r.height
# where each 10 m cell falls in the raster; across 1 km a straight line is centimetres off
F = (np.arange(K) + .5) / K; FX, FN = np.meshgrid(F, 1 - F); C, L = np.empty((NY * K, NX * K)), np.empty((NY * K, NX * K))
for tx in range(TX0, TX1 + 1):
    for ty in range(TY0, TY1 + 1):
        x0, n0 = tx * TILE, ty * TILE; lon, lat = inv([x0, x0 + TILE, x0, x0 + TILE], [n0, n0, n0 + TILE, n0 + TILE]); X, Y = transform('EPSG:4326', CRS, lon, lat)
        bl = lambda v: (v[0] * (1 - FX) + v[1] * FX) * (1 - FN) + (v[2] * (1 - FX) + v[3] * FX) * FN
        c, l = ~A * (bl(X), bl(Y)); s = np.s_[(TY1 - ty) * K:(TY1 - ty + 1) * K, (tx - TX0) * K:(tx - TX0 + 1) * K]; C[s], L[s] = c - .5, l - .5
c0, c1, l0, l1 = max(0, int(C.min()) - 1), min(W, int(C.max()) + 3), max(0, int(L.min()) - 1), min(H, int(L.max()) + 3)
if c0 >= c1 or l0 >= l1: sys.exit('the terrain raster does not reach the city')
M = np.full((l1 - l0, c1 - c0), np.nan, 'f4')
bs = [(c, l) for c in range(c0 // B * B, c1, B) for l in range(l0 // B * B, l1, B)]; bs = [(max(c, c0), max(l, l0)) for c, l in bs]
print(f'reading LiDAR ground: {len(bs)} blocks at {abs(A.a):.0f} m', flush=True)
def part(b):   # up to the next block edge
    c, l = b; r = getattr(tl, 'r', None)
    if r is None: r = tl.r = rasterio.open(U, **LV)
    w, h = min((c // B + 1) * B, c1) - c, min((l // B + 1) * B, l1) - l; a = r.read(1, window=Window(c, l, w, h)).astype('f4')
    if r.nodata is not None: a[a == r.nodata] = np.nan
    a[(a < -100) | (a > 9000)] = np.nan; M[l - l0:l - l0 + h, c - c0:c - c0 + w] = a
with cf.ThreadPoolExecutor(12) as ex: list(ex.map(part, bs))
ok = np.isfinite(M); q = [L - l0, C - c0]; v = ndimage.map_coordinates(np.where(ok, M, 0), q, order=1, cval=0); k = ndimage.map_coordinates(ok.astype('f4'), q, order=1, cval=0)
D = np.where(k > .5, v / np.maximum(k, .5), np.nan).astype('f4')
np.save(R + '/dtm10.part.npy', D); os.replace(R + '/dtm10.part.npy', R + '/dtm10.npy')
print('dtm10 saved:', D.shape, f'{np.isfinite(D).mean():.0%} covered, {np.nanmin(D):.1f} to {np.nanmax(D):.1f} m, {time.time() - t0:.0f} s', flush=True)
