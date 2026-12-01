/* The arithmetic of the chart families, kept free of the page so each answer can be checked against a known one:
   quartiles, whiskers, bins, a least-squares line, a density estimate, phase unwrapping and axis ticks (ported from
   the 2026-11-22 page: plots-math.js). Pure: no React, no DOM. */

type N = number | null | undefined;
export const finite = (xs: N[]): number[] => xs.filter((v): v is number => v != null && Number.isFinite(v));
export const ascending = (xs: N[]) => finite(xs).sort((a, b) => a - b);

/** Linear interpolation between order statistics (Hyndman and Fan's type 7, numpy's default). */
export function quantile(sorted: number[], p: number): number | null {
  if (!sorted.length) return null;
  const at = (sorted.length - 1) * p, lo = Math.floor(at), hi = Math.ceil(at);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (at - lo);
}

export interface Box { n?: number; q1: number; median: number; q3: number; lo: number; hi: number; outliers: number[]; mean?: number;
  min?: number; max?: number; p5?: number; p95?: number; outliers_more?: number; sampled?: boolean }

/** Whiskers: tukey reaches the furthest datum within 1.5 IQR of the box; p5-p95 are those percentiles; min-max the
 *  extremes, so it has no outliers. */
export function boxStats(values: N[], whiskers = "tukey"): Box | null {
  const xs = ascending(values);
  if (!xs.length) return null;
  const q1 = quantile(xs, 0.25)!, median = quantile(xs, 0.5)!, q3 = quantile(xs, 0.75)!, iqr = q3 - q1;
  let lo: number, hi: number;
  if (whiskers === "min-max") { lo = xs[0]; hi = xs[xs.length - 1]; }
  else if (whiskers === "p5-p95") { lo = quantile(xs, 0.05)!; hi = quantile(xs, 0.95)!; }
  else {
    const low = q1 - 1.5 * iqr, high = q3 + 1.5 * iqr;
    lo = xs.find((v) => v >= low)!;
    hi = [...xs].reverse().find((v) => v <= high)!;
  }
  return { n: xs.length, q1, median, q3, lo, hi, outliers: xs.filter((v) => v < lo || v > hi),
    mean: xs.reduce((a, b) => a + b, 0) / xs.length, min: xs[0], max: xs[xs.length - 1] };
}

/** Statistics the answer worked out over every value: a whisker rule picks from them. Statistics with no percentiles
 *  are drawn exactly as given. */
export function boxFrom(given: any, whiskers = "tukey", sample: N[] = []): Box {
  const out = { outliers: [], ...given };
  if (given.p5 == null) return out;
  if (whiskers === "min-max") return { ...out, lo: given.min, hi: given.max, outliers: [], outliers_more: 0 };
  if (whiskers === "p5-p95") {
    const beyond = finite(sample).filter((v) => v < given.p5 || v > given.p95);
    return { ...out, lo: given.p5, hi: given.p95, outliers: beyond, outliers_more: 0, sampled: given.n > sample.length };
  }
  return out;
}

/** The Freedman-Diaconis width, falling back on Sturges when the middle half of the data has no spread. */
export function autoBins(values: N[]): number {
  const xs = ascending(values);
  if (xs.length < 2 || xs[0] === xs[xs.length - 1]) return 1;
  const iqr = quantile(xs, 0.75)! - quantile(xs, 0.25)!;
  const sturges = Math.ceil(Math.log2(xs.length)) + 1;
  if (iqr <= 0) return Math.min(60, sturges);
  const width = (2 * iqr) / Math.cbrt(xs.length);
  return Math.max(1, Math.min(60, Math.ceil((xs[xs.length - 1] - xs[0]) / width)));
}
export function edgesOver(lo: number, hi: number, bins: number): number[] {
  if (lo === hi) { lo -= 0.5; hi += 0.5; }
  return Array.from({ length: bins + 1 }, (_, i) => lo + ((hi - lo) * i) / bins);
}
/** Bins are closed on the left, and the last on both sides, so every value is counted once. */
export function countInto(values: N[], edges: number[]): number[] {
  const counts = new Array(edges.length - 1).fill(0), last = counts.length - 1;
  for (const v of finite(values)) {
    if (v < edges[0] || v > edges[last + 1]) continue;
    let lo = 0, hi = last;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (edges[mid] <= v) lo = mid; else hi = mid - 1; }
    counts[lo]++;
  }
  return counts;
}
/** An answer's X for bins: its edges (one more than the counts), or its centres, from which the edges are found. */
export function edgesFromX(xs: number[], n: number): number[] | null {
  if (xs.length === n + 1) return xs.slice();
  if (xs.length !== n || !n) return null;
  if (n === 1) return [xs[0] - 0.5, xs[0] + 0.5];
  const out = [xs[0] - (xs[1] - xs[0]) / 2];
  for (let i = 0; i < n - 1; i++) out.push((xs[i] + xs[i + 1]) / 2);
  out.push(xs[n - 1] + (xs[n - 1] - xs[n - 2]) / 2);
  return out;
}
interface Shaping { normalize?: string; cumulative?: boolean }
/** Counts as asked: a share in percent, or a density whose area is 1; cumulatively, a density reads as the proportion
 *  so far, which is what the integral of a density is. */
export function shapeCounts(counts: number[], edges: number[], { normalize = "count", cumulative = false }: Shaping = {}): number[] {
  const total = counts.reduce((a, b) => a + b, 0) || 1;
  let run = 0;
  return counts.map((c, i) => {
    if (cumulative) {
      run += c;
      return normalize === "percent" ? (run / total) * 100 : normalize === "density" ? run / total : run;
    }
    return normalize === "percent" ? (c / total) * 100 : normalize === "density" ? c / (total * (edges[i + 1] - edges[i])) : c;
  });
}
/** Several series stacked in each bin: a percent is each one's share of its bin, so a stack reads 100; a density is
 *  over all the values, so the stack's area is 1; a count is a count. Cumulative counts run first, and are then shared. */
export function shapeStacked(rows: number[][], edges: number[], { normalize = "count", cumulative = false }: Shaping = {}): number[][] {
  const running = rows.map((counts) => { let run = 0; return counts.map((c) => { run += c; return run; }); });
  const used = cumulative ? running : rows;
  const grand = rows.reduce((a, r) => a + r.reduce((x, y) => x + y, 0), 0) || 1;
  return used.map((counts) => counts.map((c, i) => {
    if (normalize === "percent") {
      const bin = used.reduce((a, r) => a + r[i], 0);
      return bin ? (c / bin) * 100 : 0;
    }
    if (normalize === "density") return cumulative ? c / grand : c / (grand * (edges[i + 1] - edges[i]));
    return c;
  }));
}

export function linearFit(xs: N[], ys: N[]): { n: number; slope: number; intercept: number; r2: number } | null {
  let n = 0, sx = 0, sy = 0, sxx = 0, sxy = 0, syy = 0;
  xs.forEach((x, i) => {
    const y = ys[i];
    if (x == null || y == null || !Number.isFinite(x) || !Number.isFinite(y)) return;
    n++; sx += x; sy += y; sxx += x * x; sxy += x * y; syy += y * y;
  });
  const d = n * sxx - sx * sx;
  if (n < 2 || d === 0) return null;
  const slope = (n * sxy - sx * sy) / d, intercept = (sy - slope * sx) / n;
  const vy = n * syy - sy * sy;
  return { n, slope, intercept, r2: vy > 0 ? (n * sxy - sx * sy) ** 2 / (d * vy) : 1 };
}

/** A Gaussian kernel density with Silverman's bandwidth, cut at the data's range so it claims no values never seen. */
export function density(values: N[], points = 48): { at: number[]; values: number[] } | null {
  const xs = ascending(values);
  if (xs.length < 2 || xs[0] === xs[xs.length - 1]) return null;
  const mean = xs.reduce((a, b) => a + b, 0) / xs.length;
  const sd = Math.sqrt(xs.reduce((a, v) => a + (v - mean) ** 2, 0) / (xs.length - 1));
  const iqr = quantile(xs, 0.75)! - quantile(xs, 0.25)!;
  const spread = iqr > 0 ? Math.min(sd, iqr / 1.34) : sd;
  const bw = 0.9 * spread * xs.length ** -0.2;
  const lo = xs[0], hi = xs[xs.length - 1];
  const at = Array.from({ length: points }, (_, i) => lo + ((hi - lo) * i) / (points - 1));
  const norm = 1 / (xs.length * bw * Math.sqrt(2 * Math.PI));
  return { at, values: at.map((x) => norm * xs.reduce((a, v) => a + Math.exp(-0.5 * ((x - v) / bw) ** 2), 0)) };
}

/** Phase carried across ±180 degrees. An unreliable point is placed near the last reliable one and never becomes the
 *  reference, so noise at one frequency cannot shift every phase after it by a turn. */
export function unwrapPhase(deg: N[], reliable: (i: number) => boolean = () => true): (number | null)[] {
  const out: (number | null)[] = new Array(deg.length).fill(null);
  let ref: number | null = null;
  deg.forEach((d, i) => {
    if (d == null || !Number.isFinite(d)) return;
    const v = ref == null ? d : d + 360 * Math.round((ref - d) / 360);
    out[i] = v;
    if (reliable(i) || ref == null) ref = v;
  });
  return out;
}
export const wrapPhase = (d: N): number | null => { if (d == null) return null; const w = ((d % 360) + 360) % 360; return w > 180 ? w - 360 : w; };

export function niceStep(span: number, count: number, steps: number[] | null = null): number {
  const rough = span / Math.max(1, count);
  if (steps) return steps.find((s) => s >= rough) ?? steps[steps.length - 1];
  const mag = 10 ** Math.floor(Math.log10(rough)), f = rough / mag;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * mag;
}
export function linearTicks(lo: number, hi: number, count: number, steps: number[] | null = null): number[] {
  if (!(hi > lo)) return [lo];
  const step = niceStep(hi - lo, count, steps), out: number[] = [];
  for (let k = Math.ceil(lo / step - 1e-9); k * step <= hi + step * 1e-9; k++) out.push(+(k * step).toPrecision(15));   // (15: a time's thousandths kept)
  return out;
}
// (seconds a tick: from a millisecond, so times close together still have ticks, to a month)
const TIME_STEPS = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800,
  3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800, 2592000];
const pad = (n: number, w = 2) => String(n).padStart(w, "0");
/** A time axis's ticks from `lo` to `hi` (Unix seconds) across `px` pixels, at a clock's own steps, and their words as
 *  the span wants them: days (Nov 30) over two days, else hours and minutes (10:56), under two minutes its seconds
 *  (10:56:18), under two seconds its thousandths (10:56:18.101); closer than a millisecond's steps, plain steps said
 *  from the first (+0.1 ms). Every tick a word of its own: never five of 10:56. */
export function timeTicks(lo: number, hi: number, px: number, gap = 56): { major: number[]; words: string[] } {
  const span = hi - lo;
  // (a word as wide as what it says: a clock's seconds, and its thousandths, want more room than its minutes)
  const n = Math.max(2, Math.floor(px / (span < 2 ? Math.max(gap, 96) : span < 120 ? Math.max(gap, 72) : gap)));
  const stepped = linearTicks(lo, hi, n, TIME_STEPS);
  const fine = stepped.length < 2 && span > 0;
  const major = fine ? linearTicks(lo, hi, n) : stepped;
  const step = major.length > 1 ? major[1] - major[0] : span;
  // (its words as fine as its step, whatever the span: 2.5 s at half-second ticks says thousandths, three days at
  //  twelve-hour ticks says the hour beside the day: never 23:54:50 or Dec 2 twice)
  const text = (t: number) => {
    const d = new Date(t * 1000);
    const day = d.toLocaleDateString([], { month: "short", day: "numeric" });
    if (span > 172800 && step >= 86400 - 1e-6) return day;
    const hm = d.toLocaleTimeString([], { hour12: false, hour: "2-digit", minute: "2-digit" });
    if (span > 172800) return `${day} ${hm}`;
    if (span >= 120 && step >= 60 - 1e-6) return hm;
    const ms = span < 2 || step < 1 - 1e-9 ? "." + pad(Math.round((t - Math.floor(t)) * 1000) % 1000, 3) : "";
    return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}${ms}`;
  };
  return { major, words: major.map((t, i) => (fine && i ? `+${Math.round((t - major[0]) * 1e6) / 1e3} ms` : text(t))) };
}
/** Decades as the major ticks, and 2 to 9 of each as the minor ones. */
export function logTicks(lo: number, hi: number): { major: number[]; minor: number[] } {
  const major: number[] = [], minor: number[] = [];
  for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) {
    const v = 10 ** e;
    if (v >= lo * 0.9999 && v <= hi * 1.0001) major.push(v);
    for (let m = 2; m <= 9; m++) { const w = m * v; if (w >= lo && w <= hi) minor.push(w); }
  }
  return { major, minor };
}
