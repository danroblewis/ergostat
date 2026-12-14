import type { Result } from "./query";

/* The Time chart's arithmetic (the Design Bible's C3; the component sheets' K-TimeChart): its series read from the
   answers with their kind, role and unit, the panes they split into (levels and rates never one chart), a scale's
   ticks, a value cut off the scale (y.clip), and the XmR limits of an individuals chart (limits: xmr). Pure: no React,
   no DOM. The drawing is components/general.tsx TimeChartView. */

export type Kind = "level" | "rate" | "count";
export interface Span { start: number; end: number | null; label?: string }
export interface TSeries {
  /** the query it is of, and its place among that query's series */
  query: string; at: number;
  name: string; times: number[]; values: (number | null)[];
  kind: Kind; role?: string; unit: string;
  /** the met region a goal's r carries (the model query: lo/hi, null unbounded) */
  band?: { lo: number | null; hi: number | null; hold?: string };
  /** when the controller ran (a goal's u: its blocks' runs) */
  effort?: Span[];
  /** how it was known when no sensor read it (a flow's rate: its items moving, its valves' openings, declared, ...) */
  how?: string;
}
/** A query entry's own words for how it is drawn (query/presets.py DRAWN): its kind, role, unit and name. */
export interface Drawn { id: string; kind?: string; role?: string; unit?: string; name?: string }

const KINDS: Kind[] = ["level", "rate", "count"];
const asKind = (k: unknown): Kind | undefined => (KINDS.includes(k as Kind) ? (k as Kind) : undefined);

/** Each answer's series (a series-shaped answer's; `skip` the queries that are a band, marks or effort, not drawn as
 *  lines), each with its kind (its entry's, else the series', else the answer's, else a level), role and unit. */
export function seriesOf(results: Result[], drawn: Drawn[], skip: Set<string>, window?: [number, number]): TSeries[] {
  const by = new Map(drawn.map((d) => [d.id, d]));
  const out: TSeries[] = [];
  for (const r of results) {
    if (skip.has(String(r.id)) || r.error) continue;
    const d0 = by.get(String(r.id));
    if (!Array.isArray(r.series) && d0?.role && window && Array.isArray(r.rows) && r.rows.length) {
      // a setpoint asked as one row (select setpoint as value ...): held across the window
      const cols: string[] = (r.columns || []).map((c: { name: string }) => c.name);
      const row = r.rows[0] as unknown[];
      const at = Math.max(0, cols.indexOf("value"));
      const v = row[at] == null ? null : Number(row[at]);
      if (v != null && Number.isFinite(v)) out.push({ query: String(r.id), at: 0, name: d0.name || d0.role, times: [window[0], window[1]],
        values: [v, v], kind: asKind(d0.kind) ?? "level", role: d0.role, unit: String(d0.unit ?? "") });
      continue;
    }
    if (!Array.isArray(r.series)) continue;
    const times: number[] = (r.times || r.time || []) as number[];
    const d = by.get(String(r.id));
    r.series.forEach((s: any, i: number) => {
      const role = d?.role ?? s.role;
      const kind = asKind(d?.kind) ?? asKind(s.kind) ?? asKind(r.kind) ?? (role === "u" ? "count" : "level");
      out.push({ query: String(r.id), at: i, name: (r.series!.length === 1 && d?.name) || s.name || s.key || String(r.id),
        times: s.times || times, values: (s.values || []).map((v: unknown) => (v == null || v === "" ? null : Number(v))),
        kind, role: role === "level" || role === "rate" || role === "count" ? undefined : role,
        unit: String(d?.unit ?? s.unit ?? r.unit ?? ""), band: s.band, effort: s.effort,
        ...(s.how ? { how: String(s.how) } : {}) });
    });
  }
  return out;
}

export interface Pane { key: string; kind: Kind; unit: string; series: TSeries[] }

/** The panes: each kind and unit its own (levels and rates are never one chart, two units never one axis), and with
 *  `split: series` each series its own (an item's numeric fields, a chart each), in the order the series come. */
export function panes(series: TSeries[], split?: string): Pane[] {
  const out = new Map<string, Pane>();
  for (const s of series) {
    // (one unit an axis, always: a pane of tickets and USD read off one scale says the wrong number of one of them)
    const key = split === "series" ? `${s.query}|${s.at}` : `${s.kind}|${s.unit ?? ""}`;
    if (!out.has(key)) out.set(key, { key, kind: s.kind, unit: s.unit, series: [] });
    out.get(key)!.series.push(s);
  }
  return [...out.values()];
}

/** A pane's unit as its head says it: the unit's own word; `1` (or another bare number: a ratio, a score, a scaled
 *  error) "dimensionless"; none "unit ?", as the Dynamics view marks a stock with no unit (a check finding: no-unit).
 *  With `split: unit` each is its own pane: the stocks without a unit together, never with a unit's. */
export function unitWord(unit: string): string {
  const u = (unit || "").trim();
  if (!u) return "unit ?";
  if (u === "s") return "durations";                 // (seconds: its scale said as durations, 4m, 2h 10m)
  if (/^[0-9]+(\.[0-9]+)?$/.test(u)) return u === "1" ? "dimensionless" : `dimensionless, ×${u}`;
  return u;
}

/** The values a pane draws, its nulls left out. */
export const numbers = (vs: (number | null)[]): number[] => vs.filter((v): v is number => v != null && Number.isFinite(v));

/** The p-th quantile (0..1) of some numbers, interpolated. */
export function quantile(xs: number[], p: number): number | null {
  if (!xs.length) return null;
  const s = [...xs].sort((a, b) => a - b);
  const at = (s.length - 1) * p, lo = Math.floor(at), hi = Math.ceil(at);
  return s[lo] + (s[hi] - s[lo]) * (at - lo);
}

/** A nice round step for about `n` ticks from lo to hi. */
export function niceStep(lo: number, hi: number, n = 3): number {
  const raw = (hi - lo) / Math.max(1, n) || 1;
  const p = 10 ** Math.floor(Math.log10(raw));
  const m = raw / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
}

/** The scale's ticks from lo to hi, each a multiple of a nice step. */
export function ticks(lo: number, hi: number, n = 3): number[] {
  const step = niceStep(lo, hi, n);
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(+v.toPrecision(12));
  return out;
}

/** The top of a scale cut by `y.clip` (p95: a little over the 95th percentile, when the largest is far over it; a
 *  number: that), or null when nothing is cut. */
export function clipTop(values: number[], clip: unknown): number | null {
  if (typeof clip === "number" && Number.isFinite(clip)) return values.some((v) => v > clip) ? clip : null;
  if (clip === "outliers") {
    // Tukey's far fence (q3 + 3 × the interquartile range) of the values read: a burst a few points long (a collector's
    // backfill, recorded at once) is cut whatever share of the window is still before the record began (its zeros)
    const read = values.filter((v) => v > 0);
    if (read.length < 4) return null;
    const q1 = quantile(read, 0.25)!, q3 = quantile(read, 0.75)!;
    const fence = q3 + 3 * Math.max(q3 - q1, q3 * 0.1);
    return Math.max(...read) > fence ? fence : null;
  }
  if (clip !== "p95" || values.length < 4) return null;
  const q = quantile(values, 0.95)!;
  const most = Math.max(...values);
  return q > 0 && most > 2 * q ? q * 1.25 : null;
}

export interface Limits { mean: number; mr: number; lo: number; hi: number; outside: number[]; used: number }

/** The XmR (individuals) chart's limits over the points not excluded (`excluded`: their places): the centre line the
 *  mean, the natural process limits mean ± 2.66 × the mean moving range (the lower floored at 0 when no value is
 *  below 0), and the places of the points outside them. Null with fewer than two points to read. */
export function xmr(values: (number | null)[], excluded: Set<number> = new Set()): Limits | null {
  const kept: [number, number][] = [];
  values.forEach((v, i) => { if (v != null && Number.isFinite(v) && !excluded.has(i)) kept.push([i, v]); });
  if (kept.length < 2) return null;
  const mean = kept.reduce((a, [, v]) => a + v, 0) / kept.length;
  let ranges = 0;
  for (let k = 1; k < kept.length; k++) ranges += Math.abs(kept[k][1] - kept[k - 1][1]);
  const mr = ranges / (kept.length - 1);
  const floor = kept.every(([, v]) => v >= 0) ? 0 : -Infinity;
  const lo = Math.max(floor, mean - 2.66 * mr), hi = mean + 2.66 * mr;
  return { mean, mr, lo, hi, used: kept.length, outside: kept.filter(([, v]) => v > hi || v < lo).map(([i]) => i) };
}

/** The places excluded from the limits: the first N points read, or the buckets the given times fall in. */
export function excludedOf(times: number[], values: (number | null)[], ex: { first?: number; at?: number[] } | undefined): Set<number> {
  const out = new Set<number>();
  if (!ex) return out;
  if (ex.first) for (let i = 0, n = 0; i < values.length && n < ex.first; i++) if (values[i] != null) { out.add(i); n++; }
  for (const t of ex.at || []) {
    let best = -1;
    for (let i = 0; i < times.length; i++) if (times[i] <= t) best = i;
    const next = times.findIndex((x) => x >= t);
    if (next >= 0 && (best < 0 || times[next] - t < t - times[best])) best = next;
    if (best >= 0) out.add(best);
  }
  return out;
}

/** e = r − y at each of y's times (r held at its value at or before), as the goal's setpoint reads it when its hold
 *  is a limit: 0 on its met side. */
export function errorOf(y: TSeries, r: TSeries | undefined): (number | null)[] {
  const op = (r?.band?.hold || "").trim().split(/\s+/)[0];
  return y.values.map((v, i) => {
    if (v == null || !r) return null;
    let rv: number | null = null;
    for (let k = 0; k < r.times.length; k++) if (r.times[k] <= y.times[i] && r.values[k] != null) rv = r.values[k];
    if (rv == null) rv = numbers(r.values)[0] ?? null;
    if (rv == null) return null;
    const e = rv - v;
    return op.startsWith("<") ? Math.min(0, e) : op.startsWith(">") ? Math.max(0, e) : e;
  });
}

/** The series' value at time t: its last point at or before it (null before its first). */
export function valueAt(s: TSeries, t: number): number | null {
  let v: number | null = null;
  for (let i = 0; i < s.times.length && s.times[i] <= t; i++) if (s.values[i] != null) v = s.values[i];
  return v;
}

/** Its change across time t: the first value at or after t less the last before it. */
export function deltaAt(s: TSeries, t: number): number | null {
  let before: number | null = null, after: number | null = null;
  for (let i = 0; i < s.times.length; i++) {
    const v = s.values[i];
    if (v == null) continue;
    if (s.times[i] < t) before = v;
    else if (after == null) after = v;
  }
  return before == null || after == null ? null : after - before;
}

/** A dash of its own for the n-th line of a pane (ink, never a hue: invariant 13). */
export const DASHES = ["", "6 3", "2 2", "8 3 2 3", "1 3"];
export const dashOf = (n: number): string => DASHES[n % DASHES.length];

/** Each point `seconds` long, on the clock (C3's `bucket`): the query's steps whose times fall in one merged at its
 *  end, counts summed, a rate their mean, a level its last. A series whose step is already as long is as it was. */
export function bucketed(series: TSeries[], seconds: number): TSeries[] {
  if (!(seconds > 0)) return series;
  return series.map((s) => {
    const step = s.times.length > 1 ? s.times[1] - s.times[0] : 0;
    if (!step || step >= seconds) return s;
    const times: number[] = [], values: (number | null)[] = [], got: number[][] = [];
    s.times.forEach((t, i) => {
      const end = Math.ceil(t / seconds) * seconds;
      if (times[times.length - 1] !== end) { times.push(end); got.push([]); }
      const v = s.values[i];
      if (v != null) got[got.length - 1].push(v);
    });
    for (const vs of got) {
      const sum = vs.reduce((a, b) => a + b, 0);
      values.push(!vs.length ? null : s.kind === "level" ? vs[vs.length - 1] : s.kind === "rate" ? sum / vs.length : sum);
    }
    return { ...s, times, values };
  });
}

/** At most `most` buckets (C3's `coarsen`, materialization-arrivals' rule): each run of `k` neighbouring buckets merged into
 *  one at its last time, counts summed, a rate their mean (it stays a rate), a level its last value (a level is not
 *  summed); `k` the fewest that fit. Series of fewer buckets are as they were. */
export function coarsened(series: TSeries[], most: number): { series: TSeries[]; k: number } {
  const n = Math.max(0, ...series.map((s) => s.times.length));
  const top = Math.max(1, Math.floor(most));
  if (!(n > top)) return { series, k: 1 };
  const k = Math.ceil(n / top);
  return {
    k,
    series: series.map((s) => {
      const times: number[] = [], values: (number | null)[] = [];
      for (let i = 0; i < s.times.length; i += k) {
        const vs = s.values.slice(i, i + k);
        const got = vs.filter((v): v is number => v != null);
        times.push(s.times[Math.min(i + k, s.times.length) - 1]);
        const sum = got.reduce((a, b) => a + b, 0);
        values.push(!got.length ? null : s.kind === "level" ? got[got.length - 1] : s.kind === "rate" ? sum / got.length : sum);
      }
      return { ...s, times, values };
    }),
  };
}
