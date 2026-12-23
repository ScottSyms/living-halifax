"""Where every bus stop is, for placing service alerts. A closed stop is dropped from the timetable and from the
municipality's own list, but stays in OpenStreetMap, so both are used. Writes cities/halifax/stops.json:
{number: [lat, lon, name]}. Run after a bake, now and then:
  .geo/venv-world/bin/python cities/halifax/bake/stops.py"""
import csv, io, json, os, re, zipfile, osmium
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); GEO = os.path.join(os.path.dirname(os.path.dirname(HERE)), '.geo', 'halifax'); out = {}
for o in osmium.FileProcessor(GEO + '/osm/region.osm.pbf', osmium.osm.NODE).with_filter(osmium.filter.KeyFilter('ref')):
    t = o.tags; ref = t.get('ref') or ''
    if t.get('highway') == 'bus_stop' and re.fullmatch(r'\d{4}', ref) and 'Halifax' in (t.get('network') or '') + (t.get('operator') or ''):
        out[ref] = [round(o.location.lat, 6), round(o.location.lon, 6), re.sub(r'^\d{4}\s*-?\s*', '', t.get('name') or '')]
n = len(out)
with zipfile.ZipFile(GEO + '/misc/gtfs_0.zip') as z:
    for r in csv.DictReader(io.TextIOWrapper(z.open('stops.txt'), 'utf-8-sig')):
        if r['stop_lat'] and r['stop_lon']: out[r['stop_id']] = [round(float(r['stop_lat']), 6), round(float(r['stop_lon']), 6), re.sub(r'\s*\(\d+\)\s*$', '', r['stop_name'])]
with open(os.path.join(HERE, 'stops.json'), 'w') as w: w.write('{\n' + ',\n'.join(f'{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}' for k, v in sorted(out.items())) + '\n}\n')
print(n, 'from OpenStreetMap,', len(out), 'in all')
