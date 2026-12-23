"""Height above ground at 2 m from a pair of LiDAR surface and terrain rasters (cloud-optimized GeoTIFFs on one grid,
read in place, so only the blocks under the city's buildings are downloaded). The city's bake.json names them:
  "lidar": {"dsm": "https://.../dsm.tif", "dtm": "https://.../dtm.tif"}
Writes ras/hag2.npy: uint16 decimetres, 65535 where there is no data, north up from (GX0, N_END).
Blocks are kept in ras/hag/ as they arrive, so a stopped download carries on where it left off."""
import os, sys
os.environ.update({'GDAL_DISABLE_READDIR_ON_OPEN': 'EMPTY_DIR', 'GDAL_HTTP_MAX_RETRY': '4', 'GDAL_HTTP_RETRY_DELAY': '2', 'GDAL_HTTP_TIMEOUT': '120', 'GDAL_CACHEMAX': '256'})
import threading, time, duckdb, numpy as np, rasterio, shapely, concurrent.futures as cf
from rasterio.warp import transform
from rasterio.windows import Window
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import *

R = sys.argv[1]; GEO = os.path.dirname(R); C = R + '/hag'; os.makedirs(C, exist_ok=True)
SRC = json.load(open(os.path.join(CITY_DIR, 'bake.json'), encoding='utf8'))['lidar']
RES, B = 2, 512; K = TILE // RES; NX, NY = TX1 - TX0 + 1, TY1 - TY0 + 1; tl = threading.local(); t0 = time.time()
def level(u):
    """The overview closest to 2 m, or the full raster."""
    with rasterio.open(u) as r: res, ov = abs(r.res[0]), r.overviews(1)
    fit = [i for i, o in enumerate(ov) if res * o <= RES * 1.01]
    return {'overview_level': fit[-1]} if fit else {}
LV = {k: level(SRC[k]) for k in ('dsm', 'dtm')}
with rasterio.open(SRC['dsm'], **LV['dsm']) as a, rasterio.open(SRC['dtm'], **LV['dtm']) as b:
    CRS, A, W, H = a.crs, a.transform, a.width, a.height
    if (b.transform, b.shape) != (A, a.shape): sys.exit('the surface and terrain rasters are not on the same grid')
def read(k, w):
    r = getattr(tl, k, None)
    if r is None: r = rasterio.open(SRC[k], **LV[k]); setattr(tl, k, r)
    a = r.read(1, window=w).astype('f4')
    if r.nodata is not None: a[a == r.nodata] = np.nan
    return a
def block(b):
    p = f'{C}/{b[0]}_{b[1]}.npy'
    if os.path.exists(p): return
    w = Window(b[0] * B, b[1] * B, min(B, W - b[0] * B), min(B, H - b[1] * B)); h = read('dsm', w) - read('dtm', w); o = np.full((B, B), 65535, 'u2')
    o[:h.shape[0], :h.shape[1]] = np.where(np.isfinite(h), np.clip(np.round(np.nan_to_num(h) * 10), 0, 6000), 65535)
    np.save(p + '.part.npy', o); os.replace(p + '.part.npy', p)
# the blocks under the buildings
rows = duckdb.connect().execute(f"select wkb from '{GEO}/overture/building.parquet'").fetchall()
bb = shapely.bounds(shapely.from_wkb([bytes(r[0]) for r in rows])); need = set()
for lon, lat in ((bb[:, 0], bb[:, 1]), (bb[:, 2], bb[:, 3]), (bb[:, 0], bb[:, 3]), (bb[:, 2], bb[:, 1])):
    X, Y = transform('EPSG:4326', CRS, lon, lat); c, r = ~A * (np.array(X), np.array(Y)); need |= set(zip((c // B).astype(int).tolist(), (r // B).astype(int).tolist()))
need = sorted(b for b in need if 0 <= b[0] * B < W and 0 <= b[1] * B < H); print(f'reading LiDAR heights: {len(need)} blocks', flush=True)
with cf.ThreadPoolExecutor(12) as ex:
    for i, _ in enumerate(ex.map(block, need)):
        if i % 50 == 49: print(f'  {i + 1} of {len(need)} blocks, {time.time() - t0:.0f} s', flush=True)
# onto the city's own grid
MEM = {b: np.load(f'{C}/{b[0]}_{b[1]}.npy') for b in need}; OUT = np.full((NY * K, NX * K), 65535, 'u2')
F = (np.arange(K) + .5) / K; FX, FN = np.meshgrid(F, 1 - F)
for tx in range(TX0, TX1 + 1):
    for ty in range(TY0, TY1 + 1):
        x0, n0 = tx * TILE, ty * TILE; lon, lat = inv([x0, x0 + TILE, x0, x0 + TILE], [n0, n0, n0 + TILE, n0 + TILE]); X, Y = transform('EPSG:4326', CRS, lon, lat)
        bl = lambda v: (v[0] * (1 - FX) + v[1] * FX) * (1 - FN) + (v[2] * (1 - FX) + v[3] * FX) * FN   # centimetres off across 1 km
        c, r = ~A * (bl(X), bl(Y)); c, r = np.floor(c).astype(int), np.floor(r).astype(int); bc, br = c // B, r // B; o = OUT[(TY1 - ty) * K:(TY1 - ty + 1) * K, (tx - TX0) * K:(tx - TX0 + 1) * K]
        for b in {(i, j) for i in range(bc.min(), bc.max() + 1) for j in range(br.min(), br.max() + 1)} & MEM.keys():
            m = (bc == b[0]) & (br == b[1]); o[m] = MEM[b][r[m] - b[1] * B, c[m] - b[0] * B]
np.save(R + '/hag2.part.npy', OUT); os.replace(R + '/hag2.part.npy', R + '/hag2.npy')
print('hag2 saved:', OUT.shape, f'{(OUT != 65535).mean():.0%} covered, tallest {OUT[OUT != 65535].max() / 10:.1f} m', flush=True)
