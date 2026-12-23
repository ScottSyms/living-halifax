import { defineAdapter, ts } from '../../../../server/src/core/adapter.ts';
import { readings } from '../../../../server/src/adapters/env/_readings.ts';
import type { CityEvent } from '../../../../shared/model.ts';

/**
 * The tide in Halifax Harbour, from the Canadian Hydrographic Service gauge at the Bedford Institute, where
 * the Narrows open into Bedford Basin. (Station 00490, "Halifax", lists observed levels too but was not reporting any when this was
 * written.) Levels come above chart datum; the scene wants them about mean water level, which is 1.10 m up from there at this gauge.
 */
const ID = '5cebf1e23d0f4a073c4bbfac', AT = { lat: 44.682262, lon: -63.613239 }, MEAN = 1.1;
/** the highest the tide alone can bring the water here, above chart datum */
const HIGHEST_TIDE = 2.21;
const API = `https://api-iwls.dfo-mpo.gc.ca/api/v1/stations/${ID}/data`, MIN = 60e3, H = 3600e3;
export interface Level { t: number; v: number }
export const levels = (d: any): Level[] => (Array.isArray(d) ? d : []).map((x: any) => ({ t: ts(x.eventDate) ?? NaN, v: Number(x.value) })).filter((x) => Number.isFinite(x.t) && Number.isFinite(x.v)).sort((a, b) => a.t - b.t);
export const at = (rows: Level[], t: number): number | undefined => { const n = rows.reduce<Level | undefined>((b, x) => (!b || Math.abs(x.t - t) < Math.abs(b.t - t) ? x : b), undefined); return n && Math.abs(n.t - t) < 10 * MIN ? n.v : undefined; };
/** Metres an hour, against the reading about half an hour earlier, so a ripple is not called a turn of the tide. */
export function rate(rows: Level[]): number { const last = rows.at(-1)!, before = [...rows].reverse().find((r) => last.t - r.t >= 30 * MIN); return before ? (last.v - before.v) / ((last.t - before.t) / H) : 0; }
/** Highs and lows alternate, so each is a high when it stands above its neighbour. */
export const turns = (rows: Level[]) => rows.map((x, i) => { const o = rows[i + 1] ?? rows[i - 1]; return { t: x.t, m: x.v, type: o && x.v < o.v ? 'L' as const : 'H' as const }; });
const r = (v: number, n = 2) => +v.toFixed(n);

let ahead: { at: number; hilo: Level[]; fc: Level[] } | undefined;
export default defineAdapter({
  id: 'tide-halifax',
  intervalMs: 5 * MIN,
  staleAfterMs: 45 * MIN,
  async poll(ctx) {
    const now = Date.now(), iso = (t: number) => new Date(Math.floor(t / MIN) * MIN).toISOString().slice(0, 19) + 'Z';
    const get = async (code: string, a: number, b: number) => levels(await ctx.json(`${API}?time-series-code=${code}&from=${iso(a)}&to=${iso(b)}`));
    // one at a time: the service allows three requests a second
    const seen = await get('wlo', now - 2 * H, now), plan = await get('wlp', now - 2 * H, now + 10 * MIN);
    if (!ahead || now - ahead.at > 30 * MIN) ahead = { at: now, hilo: await get('wlp-hilo', now - 8 * H, now + 60 * H), fc: await get('wlf', now, now + 48 * H) };
    const live = !!seen.length && now - seen.at(-1)!.t < 45 * MIN, past = plan.filter((x) => x.t <= now), rows = live ? seen : past, last = rows.at(-1);
    if (!last) throw new Error('no water level');
    const ch = rate(rows), trend = Math.abs(ch) < 0.05 ? 'slack' : ch > 0 ? 'rising' : 'falling', p = at(plan, last.t), surge = live && p !== undefined ? last.v - p : undefined, basis = live ? 'observed' : 'estimated';
    ctx.env('tide', {
      levelM: r(last.v), levelMsl: r(last.v - MEAN), trend, rateMPerH: r(ch), datum: 'chart datum', station: 'CHS 00491 Bedford Institute',
      ...(p === undefined ? {} : { predictedM: r(p) }), ...(surge === undefined ? {} : { surgeM: r(surge) }), next: turns(ahead.hilo).filter((x) => x.t > now).slice(0, 4).map((x) => ({ ...x, m: r(x.m) })),
    }, last.t, basis);
    ctx.setEntities([{
      id: 'tide-halifax:00491', kind: 'gauge', source: 'tide-halifax', basis, label: 'Halifax Harbour tide gauge', ...AT, t: last.t,
      props: {
        readings: readings([[live ? 'Water level' : 'Predicted level', last.v, 'm above chart datum'], ['Predicted', live ? p : undefined, 'm'], ['Difference', surge, 'm'], ['Change', ch, 'm an hour']]),
        status: trend, url: 'https://www.tides.gc.ca/en/stations/00491',
      },
    }]);
    // the forecast includes the push of wind and air pressure, which the tide tables do not
    const top = ahead.fc.reduce<Level | undefined>((b, x) => (x.t > now && (!b || x.v > b.v) ? x : b), undefined), ev: CityEvent[] = [];
    if (top && top.v > HIGHEST_TIDE) ev.push({
      id: `tide-halifax:high-${new Date(top.t).toISOString().slice(0, 13)}`, kind: 'flood', source: 'tide-halifax', title: `High water of ${top.v.toFixed(1)} m forecast in Halifax Harbour`,
      detail: `Above the highest level the tide reaches by itself, ${HIGHEST_TIDE} m above chart datum. Forecast by the Canadian Hydrographic Service at the Bedford Institute; it includes the effect of wind and air pressure.`,
      ...AT, place: 'Halifax Harbour', t: ahead.at, start: top.t - H, end: top.t + H, severity: top.v > HIGHEST_TIDE + 0.4 ? 2 : 1, basis: 'estimated', expires: top.t + 2 * H, url: 'https://www.tides.gc.ca/en/stations/00491', props: { levelM: r(top.v) },
    });
    ctx.setEvents(ev);
  },
});
