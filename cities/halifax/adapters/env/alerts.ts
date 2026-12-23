import { defineAdapter, plain, redact, ts } from '../../../../server/src/core/adapter.ts';
import { BOUNDS, type CityEvent } from '../../../../shared/model.ts';

/** Weather warnings, watches and statements in force over the map, from Environment and Climate Change Canada. */
const URL = `https://api.weather.gc.ca/collections/weather-alerts/items?f=json&lang=en&limit=50&bbox=${BOUNDS.west},${BOUNDS.south},${BOUNDS.east},${BOUNDS.north}`;
const clock = (t: number) => new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Halifax', weekday: 'short', hour: 'numeric', minute: '2-digit' }).format(t);
export function severity(type: string, colour?: string | null): 0 | 1 | 2 | 3 {
  if (/red/i.test(colour ?? '')) return 3;
  if (/orange/i.test(colour ?? '')) return 2;
  return /warning/i.test(type) && !/yellow/i.test(colour ?? '') ? 2 : 1;
}
export function toEvents(d: any, now = Date.now()): CityEvent[] {
  const out = new Map<string, CityEvent>();
  for (const f of d?.features ?? []) {
    const p = f.properties ?? {}, name = String(p.alert_name_en ?? ''); if (!name || /ended|cancel/i.test(p.status_en ?? '')) continue;
    const expires = ts(p.expiration_datetime), end = ts(p.event_end_datetime); if ((expires ?? Infinity) < now) continue;
    const ring: [number, number][] | undefined = f.geometry?.type === 'Polygon' ? f.geometry.coordinates[0].map(([x, y]: number[]) => [+y.toFixed(4), +x.toFixed(4)]) : undefined;
    const id = 'eccc-alerts:' + (f.id ?? `${p.alert_code}-${p.feature_id}`), text = redact(plain(String(p.alert_text_en ?? '').split(/\n\s*Please continue to monitor/)[0], 900));
    out.set(id, {
      id, kind: /air quality/i.test(name) ? 'air-quality' : /storm surge|coastal flood/i.test(name) ? 'flood' : 'weather-alert', source: 'eccc-alerts',
      title: name[0].toUpperCase() + name.slice(1) + (end ? ` until ${clock(end)}` : ''), detail: text || undefined, place: plain(p.feature_name_en, 120) || undefined,
      t: ts(p.publication_datetime) ?? now, end, severity: severity(p.alert_type ?? '', p.risk_colour_en), basis: 'estimated', expires, url: 'https://weather.gc.ca/?layers=alert&province=NS',
      props: { event: name, type: p.alert_type, ...(p.risk_colour_en ? { level: p.risk_colour_en } : {}), ...(p.confidence_en ? { confidence: p.confidence_en } : {}), ...(ring ? { polygon: ring } : {}) },
    });
  }
  return [...out.values()];
}
export default defineAdapter({ id: 'eccc-alerts', intervalMs: 2 * 60e3, staleAfterMs: 15 * 60e3, async poll(ctx) { const d = await ctx.json(URL); if (!Array.isArray(d?.features)) throw new Error('no alert list'); ctx.setEvents(toEvents(d)); } });
