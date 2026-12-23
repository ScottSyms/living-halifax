import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { at, levels, rate, turns } from '../adapters/water/tide.ts';
import { chill, stations } from '../adapters/env/weather.ts';
import { severity, toEvents as warnings } from '../adapters/env/alerts.ts';
import { toEvents as closures } from '../adapters/transit/alerts.ts';
import { deckAt } from '../../../web/src/engine/decks.ts';
import { serviceAlerts } from '../../../server/src/adapters/transit/_gtfs.ts';

const T = Date.parse('2026-12-23T15:00:00Z'), MIN = 60e3;
describe('Halifax tide', () => {
  const rows = levels(Array.from({ length: 61 }, (_, i) => ({ eventDate: new Date(T + i * MIN).toISOString(), value: 1 - i * 0.005 })));
  it('measures the change over half an hour, in metres an hour', () => expect(rate(rows)).toBeCloseTo(-0.3));
  it('finds the level at a time, and nothing when no reading is near', () => { expect(at(rows, T + 10 * MIN)).toBeCloseTo(0.95); expect(at(rows, T + 300 * MIN)).toBeUndefined(); });
  it('tells highs from lows', () => expect(turns([{ t: 1, v: 0.1 }, { t: 2, v: 1.9 }, { t: 3, v: 0.5 }]).map((x) => x.type)).toEqual(['L', 'H', 'L']));
});
describe('Halifax weather', () => {
  const f = (name: string, min: number, p: object) => ({ geometry: { coordinates: [-63.5, 44.6, 4] }, properties: { 'stn_nam-value': name, 'date_tm-value': new Date(T + min * MIN).toISOString(), ...p } });
  it('keeps the newest report and turns km/h into m/s', () => {
    const s = stations({ features: [f('A', 0, { air_temp: 9, 'air_temp-uom': '°C' }), f('A', 10, { air_temp: -1, 'air_temp-uom': '°C', avg_wnd_spd_10m_pst10mts: 36, 'avg_wnd_spd_10m_pst10mts-uom': 'km/h' })] }).get('A')!;
    expect(s.tempC).toBe(-1); expect(s.windMps).toBeCloseTo(10);
  });
  it('drops a value in a unit it does not know', () => expect(stations({ features: [f('A', 0, { air_temp: 30, 'air_temp-uom': '°F' })] }).get('A')!.tempC).toBeUndefined());
  it('gives wind chill only when it is cold and windy', () => { expect(chill(-10, 30 / 3.6)).toBeCloseTo(-19.5, 0); expect(chill(15, 10)).toBeUndefined(); });
});
describe('Halifax warnings', () => {
  it('ranks by colour, then by type', () => expect([severity('warning', 'red'), severity('warning', 'yellow'), severity('warning', null), severity('statement', null)]).toEqual([3, 1, 2, 1]));
  it('drops ended and expired ones, and hides addresses', () => {
    const p = { alert_name_en: 'wind warning', alert_type: 'warning', expiration_datetime: new Date(T + 60 * MIN).toISOString(), alert_text_en: 'Gusts of 100 km/h. Write to storm@example.ca.' };
    const e = warnings({ features: [{ id: 'a', properties: p }, { id: 'b', properties: { ...p, status_en: 'ended' } }, { id: 'c', properties: { ...p, expiration_datetime: new Date(T - MIN).toISOString() } }] }, T);
    expect(e.map((x) => x.id)).toEqual(['eccc-alerts:a']); expect(e[0].detail).not.toContain('@');
  });
});
describe('Halifax Transit alerts', () => {
  const a = (id: string, routes: string[], x = {}) => ({ id, header: 'Stop closure Robie St Before Cedar St (8196) is closed for construction', text: 'Stop Closure Notice Routes: 7B Peninsula Inbound Date Effective: Immediate', causeText: 'Construction', effectText: '.Stop Closed', effect: 7, periods: [{ start: T - MIN }], routes, stops: ['8196'], ...x });
  const S = { 8196: [44.643, -63.586, 'Robie St Before Cedar St (8196)'] as [number, number, string] };
  it('joins the alerts for one stop and lists every route', () => {
    const e = closures([a('1', ['4']), a('2', ['90']), a('3', [], { stops: [] })], S, T);
    expect(e.length).toBe(1); expect(e[0].title).toBe('Bus stop closed: Robie St before Cedar St'); expect(e[0].props.routes).toEqual(['4', '7B', '90']); expect(e[0].lat).toBe(44.643);
  });
  it('leaves out one that is not in force now', () => expect(closures([a('1', ['4'], { periods: [{ start: T + MIN }] })], S, T)).toEqual([]));
  it('reads the protobuf, taking a date centuries away as open-ended', () => {
    const v = (n: number) => { const o: number[] = []; do { o.push((n % 128) | (n >= 128 ? 128 : 0)); n = Math.floor(n / 128); } while (n); return o; };
    const len = (no: number, b: number[]) => [...v(no * 8 + 2), ...v(b.length), ...b], s = (no: number, t: string) => len(no, [...Buffer.from(t)]), int = (no: number, n: number) => [...v(no * 8), ...v(n)];
    const buf = Buffer.from(len(2, [...s(1, 'x'), ...len(5, [...len(1, [...int(1, 1764560460), ...int(2, 32503694400)]), ...len(5, [...s(2, '29'), ...s(5, '8823')]), ...int(7, 7), ...len(10, len(1, [...s(1, 'Closed'), ...s(2, 'en')]))])]));
    expect(serviceAlerts(buf)).toMatchObject([{ id: 'x', header: 'Closed', effect: 7, periods: [{ start: 1764560460000, end: undefined }], routes: ['29'], stops: ['8823'] }]);
  });
});
describe('Halifax towers', () => {
  const towers = JSON.parse(readFileSync(new URL('../towers.json', import.meta.url), 'utf8')) as { name: string; from: string; levels: { h: number; rings: number[][][] }[] }[];
  it('says where each shape came from, and keeps levels lowest first with closed outlines inside the city', () => {
    for (const w of towers) {
      expect(w.from, w.name).toBeTruthy(); expect(w.levels.length, w.name).toBeGreaterThan(1);
      expect(w.levels.map((l) => l.h), w.name).toEqual([...w.levels.map((l) => l.h)].sort((a, b) => a - b));
      for (const l of w.levels) for (const r of l.rings) { expect(r[0]).toEqual(r.at(-1)); for (const [x, y] of r) { expect(x).toBeGreaterThan(-63.8); expect(x).toBeLessThan(-63.4); expect(y).toBeGreaterThan(44.5); expect(y).toBeLessThan(44.9); } }
    }
  });
});
describe('Halifax landmarks', () => {
  const read = (f: string) => JSON.parse(readFileSync(new URL(`../${f}`, import.meta.url), 'utf8')) as any[];
  it('has One 77 as the tallest building, then Fenwick Tower', () => {
    const tops = read('towers.json').map((t) => [t.name, Math.max(...t.levels.map((l: any) => l.h))] as const).sort((a, b) => b[1] - a[1]);
    expect(tops[0]).toEqual(['One 77', 111]); expect(tops.find((t) => t[0].includes('Fenwick'))![1]).toBeCloseTo(98.7);
    // a permit may count its height from the sea: any that would top One 77 has a shape of its own that says otherwise
    for (const [lon, lat] of read('newer.json').filter((b) => b[2] >= 111)) expect(read('towers.json').some((t) => t.levels.some((l: any) => l.rings[0].some((q: number[]) => Math.hypot((q[0]! - lon) * 79000, (q[1]! - lat) * 111000) < 40)))).toBe(true);
  });
  it('has a Town Clock with faces below its dome', () => {
    const c = read('models.json').find((m) => m.name === 'Halifax Town Clock'), face = c.parts.find((p: any) => p.clocks), top = Math.max(...c.parts.flatMap((p: any) => (p.profile ?? []).map((q: number[]) => q[1])));
    expect(face.z).toBeLessThan(top); expect(top).toBeCloseTo(19.7);
  });
});
describe('Halifax steeples and railings', () => {
  const read = (f: string) => JSON.parse(readFileSync(new URL(`../${f}`, import.meta.url), 'utf8')) as any[];
  it('has steeples that rise from a shoulder to a tip', () => {
    const all = read('steeples.json'); expect(all.length).toBeGreaterThan(40);
    for (const s of all) { expect(s.top).toBeGreaterThan(s.shoulder); expect(s.width).toBeGreaterThan(0.5); expect(s.width).toBeLessThan(10); expect(s.top).toBeLessThan(35); }
  });
  it('has a closed railing round the Public Gardens, with gates on its line', () => {
    const f = read('fences.json').find((w) => w.name.includes('Public Gardens')); expect(f.line[0]).toEqual(f.line.at(-1)); expect(f.gates.length).toBeGreaterThan(3); expect(f.height).toBeLessThan(3);
  });
});
describe('Halifax church roofs', () => {
  it('has pitched roofs that rise from their eaves, on churches with steeples', () => {
    const read = (f: string) => JSON.parse(readFileSync(new URL(`../${f}`, import.meta.url), 'utf8')) as any[]; const all = read('churches.json'), tips = read('steeples.json'); expect(all.length).toBeGreaterThan(35);
    for (const c of all) {
      const halls = c.parts.filter((p: any) => p.hall); expect(halls.length).toBeGreaterThan(0);
      for (const h of halls) { expect(h.z[2]).toBeGreaterThan(h.z[1]); expect(h.z[2]).toBeLessThan(22); }
      expect(tips.some((s) => Math.hypot((s.at[0] - c.at[0]) * 79000, (s.at[1] - c.at[1]) * 111000) < 45)).toBe(true);
    }
  });
});
describe('Halifax Citadel', () => {
  it('has a measured surface, an outline and buildings that stand on its parade', () => {
    const [f] = JSON.parse(readFileSync(new URL('../forts.json', import.meta.url), 'utf8')); expect(f.name).toContain('Citadel'); expect(f.outline.length).toBeGreaterThan(12);
    expect(readFileSync(new URL(`../${f.grid}`, import.meta.url)).subarray(1, 4).toString()).toBe('PNG'); expect(f.low + 255 * f.step).toBeGreaterThan(75);
    const cav = JSON.parse(readFileSync(new URL('../models.json', import.meta.url), 'utf8')).find((m: any) => m.name === 'Cavalier Building'); expect(cav.base).toBeGreaterThan(65); expect(cav.base).toBeLessThan(68);
  });
});
describe('Halifax churches', () => {
  const all = JSON.parse(readFileSync(new URL('../models.json', import.meta.url), 'utf8')) as any[];
  const top = (n: string) => Math.max(...all.find((m) => m.name === n).parts.flatMap((p: any) => [...(p.profile ?? []).map((q: number[]) => q[1]), ...(Array.isArray(p.z) ? p.z : [])]));
  it('has the landmark churches, St Mary\'s with the tallest spire', () => {
    for (const n of ["St Paul's Church", "Little Dutch Church", "St George's Round Church", "St Patrick's Church", "St Matthew's United Church"]) expect(top(n)).toBeLessThan(top("St Mary's Cathedral Basilica"));
    expect(top("St Mary's Cathedral Basilica")).toBeCloseTo(57); expect(top('Little Dutch Church')).toBeLessThan(12);
  });
  it('has a middle, a turn and known parts for each', () => {
    for (const m of all) { expect(m.at[0]).toBeGreaterThan(-64); expect(m.at[1]).toBeGreaterThan(44); expect(Number.isFinite(m.turn)).toBe(true); for (const p of m.parts) expect(['box', 'hip', 'hall', 'round', 'posts', 'clocks', 'windows', 'rail'].filter((k) => k in p)).toHaveLength(1); }
  });
});
describe('Halifax bridges', () => {
  const bridges = JSON.parse(readFileSync(new URL('../bridges.json', import.meta.url), 'utf8')) as { name: string; deck: number[][]; towers: [number, number]; ends: [number, number]; top: number }[];
  it('has the published main spans, and decks that clear the water and climb without a jump', () => {
    expect(bridges.map((b) => Math.round(b.towers[1] - b.towers[0]))).toEqual([440, 427]);
    for (const b of bridges) { const z = b.deck.map((p) => p[2]); expect(Math.max(...z)).toBeGreaterThan(53); expect(b.top).toBeGreaterThan(Math.max(...z) + 35); z.slice(1).forEach((v, i) => expect(Math.abs(v - z[i])).toBeLessThan(1.6)); }
  });
  it('puts what drives along a deck on it, and leaves the street beneath on the ground', () => {
    const d = [{ w: 14, p: [0, 0, 30, 100, 0, 50] }];
    expect(deckAt(d, 50, 5, 1, 0)).toBeCloseTo(40); expect(deckAt(d, 50, 5, -1, 0.1)).toBeCloseTo(40); expect(deckAt(d, 50, 5, 0, 1)).toBeNull(); expect(deckAt(d, 50, 20)).toBeNull(); expect(deckAt(undefined, 0, 0)).toBeNull();
  });
});
