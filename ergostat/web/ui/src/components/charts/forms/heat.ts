/* A heatmap (ported from the 2026-11-22 page: plots-heat.js): X (time or a number) by a binned Y, each cell shaded by
   how many points fell in it; or a histogram's buckets over time (the latency heatmap); or a graph's adjacency matrix;
   its scale labelled in a margin beside the plot. */

import * as F from "./frame";
import type { Build, Note } from "./frame";
import { formatValue, parseUnit } from "./numbers";
import * as M from "./plotMath";

const SCALE_W = 58;

function cellsOf(series: { xs: any[]; values: (number | null)[] }[], xr: F.Range, yr: F.Range, xBins: number, yBins: number) {
  const xEdges = M.edgesOver(xr.min, xr.max, xBins), yEdges = M.edgesOver(yr.min, yr.max, yBins);
  const counts: (number | null)[][] = Array.from({ length: xBins }, () => new Array(yBins).fill(0));
  for (const one of series) one.xs.forEach((x, i) => {
    const y = one.values[i];
    if (x == null || y == null || x < xr.min || x > xr.max || y < yr.min || y > yr.max) return;
    const cx = Math.min(xBins - 1, Math.floor(((x - xr.min) / (xr.max - xr.min)) * xBins));
    const cy = Math.min(yBins - 1, Math.floor(((y - yr.min) / (yr.max - yr.min)) * yBins));
    (counts[cx][cy] as number)++;
  });
  return { xEdges, yEdges, counts };
}
/** A histogram's buckets over time (Prometheus's _bucket by le): a column a time, a row a bucket. Each row is the same
 *  height and labelled by its bounds, so no value is placed inside a bucket as if it were known there; a time with no
 *  count is a gap, never a zero. */
function bucketsOf(result: any) {
  const { times, counts } = result.over_time, edges = result.x.edges, step = result.step || 60;
  const xEdges = [...times, times[times.length - 1] + step], yEdges = edges.map((_: number, i: number) => i);
  const unit = parseUnit(result.x.unit || "");
  return { xEdges, yEdges, counts: counts.map((c: any) => c || []), xr: { min: xEdges[0], max: xEdges[xEdges.length - 1], log: false },
    yr: { min: 0, max: edges.length - 1, log: false }, yTicks: { major: yEdges, minor: [], words: edges.map((e: number) => formatValue(e, unit)) },
    names: { xKind: "time", xUnit: null, xTitle: "Time", yTitle: F.titled(result.x.label, unit) }, said: null as null | ((cx: number, cy: number) => string), fitted: null };
}
/** A graph as its adjacency matrix (graphfit.matrix): a row for what an edge leaves, a column for what it reaches, both
 *  in group order, each cell the weight of the edges between them; row 1 at the top. */
function matrixOf(result: any) {
  const m = result.matrix, k = m.ids.length, edges = Array.from({ length: k + 1 }, (_, i) => i);
  const counts: (number | null)[][] = Array.from({ length: k }, () => new Array(k).fill(0));
  for (const [r, c, w] of m.cells) counts[c][k - 1 - r] = w;
  const every = Math.max(1, Math.ceil(k / 30)), shown = m.labels.map((w: string, i: number) => [w, i]).filter(([, i]: [string, number]) => i % every === 0);
  return { xEdges: edges, yEdges: edges, counts, xr: { min: 0, max: k, log: false }, yr: { min: 0, max: k, log: false },
    yTicks: { major: shown.map(([, i]: [string, number]) => k - 1 - i + 0.5), minor: [], words: shown.map(([w]: [string]) => String(w)) },
    names: { xKind: "number", xUnit: null, xTitle: "To (in the rows' order)", yTitle: "From" },
    said: (cx: number, cy: number) => `${m.labels[k - 1 - cy]} → ${m.labels[cx]}`, fitted: m.fitted };
}
const seat = (edges: number[], v: number) => { const i = edges.findIndex((e) => e > v); return Math.max(0, Math.min(edges.length - 2, (i < 0 ? edges.length : i) - 1)); };
/** Where a count sits on the ramp, 0 to 1. A log scale is log(1 + count), so a cell of one is still on it. */
const placer = (top: number, log: boolean) => (log ? (c: number) => Math.log1p(c) / Math.log1p(top || 1) : (c: number) => c / (top || 1));
/** Greys, never a hue (invariant 13): sequential runs from the paper to full ink; diverging runs through the paper at
 *  the average occupied cell, toward full ink above it and the muted grey below. */
function ramp(palette: string, centre: number) {
  const bg = F.ink("--bg"), hi = F.ink("--ink"), lo = F.ink("--muted");
  if (palette === "diverging") return (t: number) => (t >= centre ? F.mix(hi, bg, (t - centre) / (1 - centre || 1)) : F.mix(lo, bg, (centre - t) / (centre || 1)));
  return (t: number) => F.mix(hi, bg, 0.1 + 0.9 * t);
}

export const heatmap: Build = (result, opts, off) => {
  const o = opts.options, d = opts.config.display || {};
  const buckets: any = result.over_time ? bucketsOf(result) : result.shape === "graph" && result.matrix ? matrixOf(result) : null;
  let xr: F.Range, yr: F.Range, cells: { xEdges: number[]; yEdges: number[]; counts: (number | null)[][] };
  if (buckets) { ({ xr, yr } = buckets); cells = buckets; }
  else {
    const shown = result.series.filter((x) => !off.has(x.key));
    const xs = shown.flatMap((x) => x.xs), ys = shown.flatMap((x) => x.values);
    const pairs = shown.flatMap((x) => x.xs.map((v, i) => (v != null && x.values[i] != null ? x.values[i] : null))).filter((v) => v != null);
    xr = F.range(xs, { ...d.x, log: false }, { pad: 0 }); yr = F.range(ys, { ...d.y, log: false }, { pad: 0 });
    const yBins = o.y_bins === "auto" || o.y_bins == null ? Math.max(6, Math.min(24, M.autoBins(pairs))) : Math.max(1, Math.round(+o.y_bins));
    cells = cellsOf(shown, xr, yr, Math.max(1, Math.min(48, new Set(xs.filter((v) => v != null)).size)), yBins);
  }
  const { xEdges, yEdges, counts } = cells;
  const flat = counts.flat(), top = Math.max(0, ...(flat.filter((c) => c != null) as number[])), log = o.scale === "log";
  const at = placer(top, log);
  const occupied = flat.filter((c): c is number => c != null && c > 0);
  const mean = occupied.length ? occupied.reduce((a, b) => a + b, 0) / occupied.length : 0;
  const centre = o.palette === "diverging" ? Math.max(0.05, Math.min(0.95, at(mean))) : 0;
  const n = buckets ? buckets.names : F.names(result, opts.config, opts.unit);
  let plot: F.Plotted | null = null;
  const paint = (ctx: CanvasRenderingContext2D, w: number, ht: number) => {
    const colour = ramp(o.palette, centre);
    plot = F.cartesian(ctx, w, ht, { xr, yr, xKind: n.xKind, xUnit: n.xUnit, yUnit: opts.unit, xTitle: n.xTitle, yTitle: n.yTitle, right: SCALE_W,
      yTicks: buckets?.yTicks });
    const { box, X, Y } = plot;
    F.clipTo(ctx, box, () => counts.forEach((col, cx) => col.forEach((c, cy) => {
      if (!c && c !== null && o.empty !== "zero") return;
      const x0 = Math.floor(X.at(xEdges[cx])), x1 = Math.ceil(X.at(xEdges[cx + 1])), y0 = Math.ceil(Y.at(yEdges[cy])), y1 = Math.floor(Y.at(yEdges[cy + 1]));
      ctx.fillStyle = c === null ? F.ink("--muted") : colour(at(c));    // (an edge of unknown weight: muted, off the ramp)
      ctx.fillRect(x0, y1, x1 - x0, y0 - y1);
    })));
    plot.finish();
    const barX = box.right + 8, barW = 10;
    for (let p = 0; p < box.height; p++) { ctx.fillStyle = colour(1 - p / box.height); ctx.fillRect(barX, box.top + p, barW, 1.5); }
    ctx.strokeStyle = F.ink("--line-strong");
    ctx.strokeRect(barX + 0.5, box.top + 0.5, barW - 1, box.height - 1);
    ctx.font = F.font(); ctx.fillStyle = F.ink("--muted"); ctx.textAlign = "left"; ctx.textBaseline = "middle";
    const labels = log ? [0, ...M.logTicks(1, Math.max(top, 1)).major.filter((v) => v < top), top]
      : [...M.linearTicks(0, top || 1, Math.max(2, Math.floor(box.height / 40))).filter((v) => v < top * 0.94), top];
    for (const v of [...new Set(labels.map((x) => Math.round(x)))]) {
      const y = box.bottom - at(v) * box.height;
      ctx.fillText(String(v), barX + barW + 4, Math.max(box.top + 5, Math.min(box.bottom - 5, y)));
    }
    ctx.save();
    ctx.translate(w - 5, (box.top + box.bottom) / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.textAlign = "center";
    ctx.fillText(`${buckets?.said ? "Weight" : buckets ? "In each bucket" : "Count"}${log ? " (log)" : ""}`, 0, 0);
    ctx.restore();
  };
  const pick = (x: number, y: number) => {
    if (!plot) return null;
    const { box, X, Y } = plot;
    if (x < box.left || x > box.right || y < box.top || y > box.bottom) return null;
    const cx = seat(xEdges, X.inv(x)), cy = seat(yEdges, Y.inv(y));
    if (buckets?.said) return { lines: [], text: `${buckets.said(cx, cy)}: ${counts[cx][cy] === null ? "an edge of unknown weight" : counts[cx][cy] || "no edge"}` };
    const xWord = n.xKind === "time" ? `${F.whenText(xEdges[cx])} to ${F.whenText(xEdges[cx + 1])}`
      : `${formatValue(xEdges[cx], n.xUnit)} to ${formatValue(xEdges[cx + 1], n.xUnit)}`;
    const yWord = (i: number) => (buckets ? buckets.yTicks.words[i] : formatValue(yEdges[i], opts.unit));
    return { lines: [[x, box.top, x, box.bottom], [box.left, y, box.right, y]] as [number, number, number, number][],
      text: `${xWord}; ${yWord(cy)} to ${yWord(cy + 1)}: ${counts[cx][cy] ?? "no count"}` };
  };
  const notes: Note[] = [...(o.palette === "diverging" ? [{ text: `paper is the average occupied cell (${mean.toFixed(1)})` }] : []),
    ...(buckets?.fitted?.length ? [{ text: `Fitted to 300 rows: ${buckets.fitted.join("; ")}` }] : []),
    ...(buckets?.said && flat.includes(null) ? [{ text: "a grey cell is an edge whose weight is not known" }] : [])];
  return { paint, pick, notes, entries: (result.series || []).length > 1 ? result.series.map((x) => ({ key: x.key, name: x.name, colour: x.colour, off: off.has(x.key) })) : [],
    model: { counts, xEdges, yEdges, top, total: (flat.filter((c) => c != null) as number[]).reduce((a, b) => a + b, 0), centre, at: [0, 1, top].map(at) } };
};
