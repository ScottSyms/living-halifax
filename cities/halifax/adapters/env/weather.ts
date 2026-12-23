import { defineAdapter, ts } from '../../../../server/src/core/adapter.ts';
import { condition } from '../../../../server/src/adapters/env/weather.ts';
import { readings } from '../../../../server/src/adapters/env/_readings.ts';
import { BOUNDS, CENTER, type Entity } from '../../../../shared/model.ts';

/**
 * Weather as measured round the harbour by Environment and Climate Change Canada. Temperature and pressure come from
 * the Dockyard, on the downtown waterfront; wind, gusts and precipitation from Shearwater, across the harbour, which
 * reports every minute and stands in the open. No station here measures cloud or visibility, so those still come from
 * Open-Meteo's model. This replaces the engine's feed of the same name.
 */
const SWOB = 'https://api.weather.gc.ca/collections/swob-realtime/items', MIN = 60e3;
const OM = `https://api.open-meteo.com/v1/forecast?latitude=${CENTER.lat}&longitude=${CENTER.lon}&wind_speed_unit=ms&timeformat=unixtime&timezone=America%2FHalifax&current=temperature_2m,apparent_temperature,dew_point_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,wind_gusts_10m,pressure_msl,visibility,cloud_cover,cloud_cover_low,cloud_cover_mid,cloud_cover_high,precipitation,rain,snowfall,snow_depth,weather_code,is_day`;
const NICE: Record<string, string> = { 'SHEARWATER RCS': 'Shearwater', 'MCNABS ISLAND (AUT)': 'McNabs Island', 'HALIFAX KOOTENAY': 'Halifax Kootenay', 'OSBORNE HEAD': 'Osborne Head', 'BEDFORD BASIN': 'Bedford Basin', 'BEDFORD RANGE': 'Bedford Range', 'HALIFAX WINDSOR PARK': 'Windsor Park', 'HALIFAX DOCKYARD': 'Halifax Dockyard', 'SHEARWATER JETTY': 'Shearwater Jetty' };
const WORDS = { clear: 'Clear', cloudy: 'Cloudy', fog: 'Fog', rain: 'Rain', snow: 'Snow', sleet: 'Sleet', thunder: 'Thunderstorm' } as const;
const num = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : undefined);
const r = (v: number | undefined, n = 1) => (v === undefined ? undefined : Math.round(v * 10 ** n) / 10 ** n);
const pct = (v: unknown) => (num(v) === undefined ? undefined : (v as number) / 100);

export interface Obs { name: string; lat: number; lon: number; t: number; tempC?: number; dewC?: number; humidity?: number; pressureHpa?: number; windMps?: number; windDir?: number; gustMps?: number; precipMmH?: number; snowDepthM?: number }
/** The newest report from each station. A value is used only in the unit it is expected in, or one known to convert. */
export function stations(d: any): Map<string, Obs> {
  const out = new Map<string, Obs>();
  for (const f of d?.features ?? []) {
    const p = f.properties ?? {}, name = p['stn_nam-value'], t = ts(p['date_tm-value'] ?? p.obs_date_tm), [lon, lat] = f.geometry?.coordinates ?? []; if (!name || !t || lat == null) continue;
    if ((out.get(name)?.t ?? 0) >= t) continue;
    const val = (k: string, units: Record<string, number>) => { const v = num(p[k]), u = units[p[k + '-uom']]; return v === undefined || u === undefined ? undefined : v * u; };
    const speed = { 'km/h': 1 / 3.6, 'm/s': 1 };
    out.set(name, {
      name, lat, lon, t, tempC: val('air_temp', { '°C': 1 }), dewC: val('dwpt_temp', { '°C': 1 }), humidity: val('rel_hum', { '%': 1 }), pressureHpa: val('mslp', { hPa: 1 }),
      windMps: val('avg_wnd_spd_10m_pst10mts', speed), windDir: num(p.avg_wnd_dir_10m_pst10mts), gustMps: val('max_wnd_spd_10m_pst10mts', speed),
      precipMmH: val('pcpn_amt_pst10mts', { mm: 6 }), snowDepthM: val('snw_dpth', { cm: 0.01 }),
    });
  }
  return out;
}
/** Environment Canada's wind chill. */
export const chill = (t?: number, mps = 0) => { const k = mps * 3.6; return t === undefined ? undefined : t <= 10 && k > 4.8 ? 13.12 + 0.6215 * t - 11.37 * k ** 0.16 + 0.3965 * t * k ** 0.16 : undefined; };

export default defineAdapter({
  id: 'weather-now',
  intervalMs: 10 * MIN,
  staleAfterMs: 60 * MIN,
  async poll(ctx) {
    const now = Date.now(), from = new Date(Math.floor((now - 75 * MIN) / (10 * MIN)) * 10 * MIN).toISOString().slice(0, 19) + 'Z';
    const [a, b] = await Promise.allSettled([
      ctx.json(`${SWOB}?f=json&bbox=${BOUNDS.west},${BOUNDS.south},${BOUNDS.east},${BOUNDS.north}&datetime=${from}/..&limit=300&sortby=-date_tm-value`), ctx.json(OM),
    ]);
    const seen = a.status === 'fulfilled' ? stations(a.value) : new Map<string, Obs>(), c = b.status === 'fulfilled' ? b.value?.current : undefined;
    if (a.status === 'rejected') ctx.log('Environment Canada stations unavailable: ' + a.reason?.message);
    const pick = (names: string[], k: keyof Obs) => names.map((n) => seen.get(n)).find((o) => o?.[k] !== undefined);
    const town = pick(['HALIFAX DOCKYARD', 'HALIFAX WINDSOR PARK', 'SHEARWATER RCS', 'BEDFORD BASIN'], 'tempC'), open = pick(['SHEARWATER RCS', 'MCNABS ISLAND (AUT)', 'SHEARWATER JETTY', 'HALIFAX KOOTENAY'], 'windMps');
    if (!town && !c) throw (b as PromiseRejectedResult).reason ?? new Error('no current weather from any source');
    const per = c ? 3600 / (c.interval || 900) : 0, cloud = pct(c?.cloud_cover), tempC = town?.tempC ?? num(c?.temperature_2m), modelP = num(c?.precipitation) === undefined ? undefined : c.precipitation * per;
    // the gauge says how much is falling; it cannot say what, so that is the model's word, or the temperature's
    const fell = open?.precipMmH, falling = (fell ?? 0) > 0; let wx = c ? condition(num(c.weather_code) ?? 0, cloud ?? 0) : falling ? ((tempC ?? 5) <= 0.5 ? 'snow' : 'rain') : undefined;
    if (falling && (wx === 'clear' || wx === 'cloudy' || wx === 'fog')) wx = (tempC ?? 5) <= 0.5 ? 'snow' : 'rain';
    const precip = falling ? fell : modelP, snow = num(c?.snowfall), solid = wx === 'snow';
    const wind = open?.windMps ?? num(c?.wind_speed_10m), feels = town ? chill(tempC, wind) ?? tempC : num(c?.apparent_temperature);
    const out = {
      tempC: r(tempC), feelsC: r(feels), dewC: r(town ? town.dewC : num(c?.dew_point_2m)), humidity: r(town ? town.humidity : num(c?.relative_humidity_2m), 0), pressureHpa: r(town?.pressureHpa ?? num(c?.pressure_msl)),
      windMps: r(wind), windDir: r(open?.windDir ?? num(c?.wind_direction_10m), 0), gustMps: r(open ? open.gustMps : num(c?.wind_gusts_10m)), visibilityM: r(num(c?.visibility), 0),
      cloud: r(cloud, 2), cloudLow: r(pct(c?.cloud_cover_low), 2), cloudMid: r(pct(c?.cloud_cover_mid), 2), cloudHigh: r(pct(c?.cloud_cover_high), 2),
      precipMmH: r(precip, 2), rainMmH: r(solid ? 0 : precip, 2), snowMmH: r(solid ? (falling ? fell! * 10 : (snow ?? 0) * 10 * per) : 0, 2), snowDepthM: r(open?.snowDepthM ?? num(c?.snow_depth), 3),
      text: wx && WORDS[wx], isDay: c ? c.is_day === 1 : undefined, wx,
      sources: [town && `Environment Canada, ${NICE[town.name] ?? town.name}`, open && open !== town && `Environment Canada, ${NICE[open.name] ?? open.name} (wind${fell === undefined ? '' : ', precipitation'})`, c && (town ? 'Open-Meteo (cloud, visibility, kind of precipitation)' : 'Open-Meteo current (model)')].filter(Boolean),
    };
    ctx.env('weather', Object.fromEntries(Object.entries(out).filter(([, v]) => v !== undefined && v !== null)), town?.t ?? ts(c.time)!, town ? 'observed' : 'estimated');
    if (a.status === 'fulfilled') ctx.setEntities([...seen.values()].map((o): Entity => ({
      id: 'weather-now:' + o.name.toLowerCase().replace(/\W+/g, '-').replace(/-$/, ''), kind: 'sensor', source: 'weather-now', basis: 'observed', label: `${NICE[o.name] ?? o.name} weather station`, lat: o.lat, lon: o.lon, t: o.t, expires: o.t + 2.5 * 60 * MIN,
      props: { readings: readings([['Temperature', o.tempC, '°C'], ['Humidity', o.humidity, '%'], ['Wind', o.windMps === undefined ? undefined : o.windMps * 3.6, 'km/h'], ['Gust', o.gustMps === undefined ? undefined : o.gustMps * 3.6, 'km/h'], ['Wind from', o.windDir, '°'], ['Pressure', o.pressureHpa, 'hPa'], ['Precipitation', o.precipMmH, 'mm/h']]), url: 'https://weather.gc.ca/en/location/index.html?coords=44.649,-63.602' },
    })));
  },
});
