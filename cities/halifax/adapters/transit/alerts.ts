import { readFileSync } from 'node:fs';
import { defineAdapter, plain, redact } from '../../../../server/src/core/adapter.ts';
import { serviceAlerts, type RtAlert } from '../../../../server/src/adapters/transit/_gtfs.ts';
import { inBounds, type CityEvent } from '../../../../shared/model.ts';

/**
 * Halifax Transit service alerts. The agency sends one alert for each route and direction, so a closed stop served by
 * four routes comes four times: these are put back together, one for each stop, and placed where the stop is. Places come from
 * stops.json (see bake/stops.py), because a closed stop is dropped from the timetable.
 */
const FEED = 'https://gtfs.halifax.ca/realtime/Alert/Alerts.pb', H = 3600e3;
export type Stops = Record<string, [lat: number, lon: number, name: string]>;
const STOPS: Stops = JSON.parse(readFileSync(new URL('../../stops.json', import.meta.url), 'utf8'));
/** "Robie St Before Cedar St (8196)" → "Robie St before Cedar St" */
const place = (s: string) => s.replace(/\s*\(\d+\)\s*$/, '').replace(/ (Before|After|Opposite|At|In Front Of) /g, (m) => m.toLowerCase());
const EFFECT = ['', 'No service', 'Reduced service', 'Delays', 'Detour', 'Extra service', 'Changed service'];
export function toEvents(list: RtAlert[], stops: Stops, now = Date.now()): CityEvent[] {
  const out = new Map<string, CityEvent>();
  for (const a of list) {
    const on = a.periods.length ? a.periods.find((p) => (p.start ?? 0) <= now && (p.end ?? Infinity) > now) : {}; if (!on) continue;
    const head = plain(a.header, 200), body = redact(plain(a.text, 500)), named = /\((\d{4})\)/.exec(head)?.[1], ids = a.stops.length ? [...new Set(a.stops)] : named ? [named] : [], closed = /stop clos/i.test(head) || /stop closed/i.test(a.effectText ?? '');
    const s = ids.length === 1 ? stops[ids[0]] : undefined; if (s && !inBounds(s[0], s[1], 0.05)) continue;
    const said = /(?:clos(?:ure|ed)(?: for)?(?: Stops?)?|Location:)\s*[-:]?\s*([A-Z][^@(]*?)\s*\(\d{4}\)/.exec(`${head} | ${body}`)?.[1], where = place(s?.[2] || said || '');
    const key = closed && ids.length === 1 ? 'stop-' + ids[0] : a.id, routes = [...new Set([...a.routes, ...[.../\bRoutes(?: affected)?:\s*(.+?)(?=\s(?:Date|Direction|Location|Stop|Cause)\b|$)/i.exec(body)?.[1].matchAll(/\b\d{1,3}[A-Z]?\b/g) ?? []].map((m) => m[0])])];
    const was = out.get('transit-alerts-halifax:' + key);
    if (was) { was.props.routes = [...new Set([...(was.props.routes as string[]), ...routes])]; was.t = Math.max(was.t, on.start ?? 0); continue; }
    out.set('transit-alerts-halifax:' + key, {
      id: 'transit-alerts-halifax:' + key, kind: 'transit-alert', source: 'transit-alerts-halifax', title: closed && where ? `Bus stop closed: ${where}` : head, detail: closed ? undefined : body || undefined,
      ...(s ? { lat: s[0], lon: s[1], ...(where ? { place: where } : {}) } : {}), t: on.start ?? now, start: on.start, end: on.end, severity: closed ? 0 : a.effect === 1 || a.effect === 3 ? 2 : 1, basis: 'observed', expires: now + H, url: 'https://www.halifax.ca/transportation/halifax-transit/service-disruptions',
      props: { routes, effect: closed ? 'Stop closed' : EFFECT[a.effect ?? 0] || undefined, cause: plain(a.causeText, 60) || undefined, stop: ids.length === 1 ? ids[0] : undefined },
    });
  }
  for (const e of out.values()) {
    const n = e.props.routes as string[]; n.sort((a, b) => parseInt(a) - parseInt(b) || a.localeCompare(b));
    if (e.props.effect === 'Stop closed') e.detail = [n.length && `Route${n.length > 1 ? 's' : ''} ${n.join(', ')}.`, e.props.cause && `Cause: ${String(e.props.cause).toLowerCase()}.`].filter(Boolean).join(' ') || undefined;
  }
  return [...out.values()];
}
export default defineAdapter({
  id: 'transit-alerts-halifax',
  intervalMs: 60e3,
  staleAfterMs: 15 * 60e3,
  async poll(ctx) {
    const list = serviceAlerts(await ctx.buffer(FEED));
    ctx.setEvents(toEvents(list, STOPS));
  },
});
