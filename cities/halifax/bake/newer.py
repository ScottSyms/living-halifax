"""Buildings put up since the LiDAR flights (2018 to 2020), from the municipality's open new-building permits, with the
height or storeys each was approved for. Writes cities/halifax/newer.json, which tools/bake/bake.py reads.
Run again now and then:  python3 cities/halifax/bake/newer.py"""
import datetime as dt, json, os, urllib.parse, urllib.request
SRC = 'https://services2.arcgis.com/11XBiaBYA9Ep0yNJ/arcgis/rest/services/PPLC_Permits_Geolocated/FeatureServer/0/query?'
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'newer.json')
CITY = json.load(open(os.path.join(os.path.dirname(OUT), 'city.json'), encoding='utf8'))['bounds']
F = 'DATE_OF_PERMIT_ISSUANCE,COMPLETED_DATE,PERMIT_STATUS,NUMBER_OF_STOREYS,OVERALL_BUILDING_HEIGHT'
def page(o):
    q = dict(f='json', where="WORK_TYPE='New Building' AND TYPE_OF_STRUCTURE<>'Accessory Structure'", outFields=F, outSR=4326, orderByFields='OBJECTID', resultOffset=o, resultRecordCount=2000)
    d = json.load(urllib.request.urlopen(SRC + urllib.parse.urlencode(q), timeout=90))
    if 'error' in d: raise SystemExit(d['error'])
    return d['features']
rows, o = [], 0
while (p := page(o)): rows += p; o += len(p)
# finished buildings, and ones issued long enough ago to have reached their height
now = dt.datetime.now(dt.timezone.utc).timestamp() * 1000; YEAR = 365.25 * 864e5; out = []
for f in rows:
    a, g = f['attributes'], f.get('geometry') or {}; st, iss = a['PERMIT_STATUS'] or '', a['DATE_OF_PERMIT_ISSUANCE']
    n, h = a['NUMBER_OF_STOREYS'] or 0, a['OVERALL_BUILDING_HEIGHT'] or 0
    if not isinstance(g.get('x'), (int, float)) or not iss or n < 1: continue
    if not (CITY['west'] <= g['x'] <= CITY['east'] and CITY['south'] <= g['y'] <= CITY['north']): continue
    if not (st == 'Completed' or ((st == 'Issued' or st.startswith('Amendment')) and now - iss > (2.5 if n > 6 else 1) * YEAR)): continue
    # heights are typed by hand, some in feet and some wrong: keep one only when it fits the storeys
    if h / n > 6.5 and 2.6 <= h * .3048 / n <= 5.5: h *= .3048
    if not (2.6 <= h / n <= (8 if n == 1 else 5.5)): h = n * 3.1 + 2
    out.append([round(g['x'], 6), round(g['y'], 6), round(h, 1), n, dt.datetime.fromtimestamp((a['COMPLETED_DATE'] or iss) / 1000, dt.timezone.utc).year])
out.sort()
with open(OUT, 'w') as w: w.write('[\n' + ',\n'.join(json.dumps(r) for r in out) + '\n]\n')
print(len(rows), 'permits,', len(out), 'kept,', sum(r[3] > 6 for r in out), 'over six storeys, tallest', max(r[2] for r in out))
