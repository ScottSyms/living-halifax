#!/bin/sh
# Refresh cities/halifax/areas.geojson from HRM's Community Boundaries (open data), simplified to about 10 m.
set -e; cd "$(dirname "$0")/.."
curl -fsSG "https://services2.arcgis.com/11XBiaBYA9Ep0yNJ/arcgis/rest/services/GSA/FeatureServer/0/query" \
  -d where=1%3D1 -d geometry=-63.7719,44.5491,-63.4181,44.8009 -d geometryType=esriGeometryEnvelope -d inSR=4326 -d outSR=4326 \
  -d spatialRel=esriSpatialRelIntersects --data-urlencode 'outFields=*' -d maxAllowableOffset=0.0001 -d geometryPrecision=5 -d f=geojson |
python3 -c "
import json, sys
d = json.load(sys.stdin)
key = 'GSA_NAME'
out = [{'type': 'Feature', 'properties': {'name': f['properties'][key].title().replace('Mcnabs', 'McNabs')}, 'geometry': f['geometry']} for f in d['features'] if f.get('geometry') and f['properties'].get(key)]
assert out, 'no areas came back'
json.dump({'type': 'FeatureCollection', 'features': out}, open('areas.geojson', 'w'), separators=(',', ':'))
print(len(out), 'areas:', ', '.join(sorted(f['properties']['name'] for f in out)))"
