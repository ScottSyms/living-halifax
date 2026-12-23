import type { Rule } from '../../server/src/intel/engine.ts';

/** What Living Halifax points out in "City activity": the turn of the tide, the harbour off its tables, wind and warnings. */
const T = (t: number) => new Date(t).toLocaleTimeString('en-CA', { timeZone: 'America/Halifax', hour: 'numeric', minute: '2-digit' }), MIN = 60e3, AT = { lat: 44.6823, lon: -63.6132 };
export const RULES: Rule[] = [
  { id: 'tide', run(c) {
    const t = c.env('tide'); if (!t) return; const g = c.entities('gauge').filter((e) => e.source === 'tide-halifax'), nx = (t.next ?? []).find((x: any) => x.t > c.now);
    if (Math.abs(t.surgeM ?? 0) >= 0.2) c.emit({ id: 'surge', kind: 'harbor', text: `The harbour is running ${Math.round(Math.abs(t.surgeM) * 100)} cm ${t.surgeM > 0 ? 'above' : 'below'} the predicted tide.`, certainty: 'observed', ...AT, weight: Math.min(0.95, 0.4 + Math.abs(t.surgeM)), evidence: g });
    if (nx && nx.t - c.now < 45 * MIN) c.emit({ id: 'turn:' + nx.t, kind: 'harbor', text: `${nx.type === 'H' ? 'High' : 'Low'} tide in the harbour at ${T(nx.t)}, predicted at ${nx.m.toFixed(1)} m.`, certainty: 'observed', ...AT, weight: 0.45, evidence: g, expires: nx.t + 5 * MIN });
  } },
  { id: 'weather', run(c) {
    const w = c.env('weather'), al = c.events('weather-alert', 'flood').filter((e) => (e.source === 'eccc-alerts' || e.source === 'tide-halifax') && (!e.end || e.end > c.now)).sort((a, b) => b.severity - a.severity);
    for (const e of al.slice(0, 2)) c.emit({ id: 'alert:' + e.id, kind: 'weather', text: `${e.title.replace(/\.$/, '')}.`, certainty: 'observed', weight: 0.6 + e.severity * 0.12, evidence: [e], ...(e.lat == null ? {} : { lat: e.lat, lon: e.lon }) });
    if ((w?.gustMps ?? 0) > 13.8) c.emit({ id: 'wind', kind: 'weather', text: `Gusts to ${Math.round(w.gustMps * 3.6)} km/h at Shearwater.`, certainty: 'observed', lat: 44.6359, lon: -63.5149, weight: 0.6, sources: ['weather-now'] });
  } },
];
