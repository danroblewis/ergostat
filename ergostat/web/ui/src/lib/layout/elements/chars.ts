/* What an answer looks like to the element predictor (predict.ts): the facts of its data that decide its elements,
   beyond the vocabulary's counts (Stats): each column's widest value, the rows drawn red, each tile's number and unit
   and label lengths, each series' points and where its peak lies, the thresholds a chart draws, each lane's spans, a
   drawing's node ids. Facts, never guesses (docs/solver/MODEL.md §1.4); computed once per answer, pure. */

import type { Result } from "../../query";

export interface ElementChars {
  /** C1: the characters of each shown column's longest value among the first rows (by column name), and the rows whose
   *  cell is drawn red: [row, column name] */
  cellChars?: Record<string, number[]>;
  off?: [number, string][];
  /** C2: each tile's number, unit and label lengths in characters */
  tiles?: { num: number; unit: number; label: number; of: number }[];
  /** C3: each series' points, its peak's place along time (0 to 1) and height (0 bottom to 1 top), its latest
   *  value's height; the thresholds (setpoints, limits) it draws */
  series?: { points: number; peakAt: number; peakY: number; lastY: number }[];
  thresholds?: number;
  /** C4: each bar's length (0 to 1 of the longest) */
  bars?: number[];
  /** C5: each lane's spans */
  spans?: number[];
  /** C9-C11: the drawing's node ids and edges */
  nodeIds?: string[];
  edges?: number;
}

const rowsOf = (r?: Result): { cols: string[]; rows: Record<string, unknown>[] } => {
  if (!r || r.error || !Array.isArray(r.columns) || !Array.isArray(r.rows)) return { cols: [], rows: [] };
  const cols = r.columns.map((c) => c.name);
  return { cols, rows: r.rows.map((row) => Object.fromEntries(cols.map((c, i) => [c, (row as unknown[])[i]]))) };
};
/** a series' values, whatever came (a series may carry none) */
const valuesOf = (s: { values?: unknown }): (number | null)[] => (Array.isArray(s.values) ? s.values as (number | null)[] : []);
const len = (v: unknown) => (v == null ? 0 : typeof v === "number" ? String(Math.round(v * 100) / 100).length : String(v).length);

/** The element characteristics of a panel's answer: `kind` the component, `draw` its draw options. */
export function elementCharsOf(kind: string, draw: Record<string, any>, result: Result | undefined): ElementChars {
  const { cols, rows } = rowsOf(result);
  const out: ElementChars = {};
  if (kind === "table" || kind === "log") {
    const named: { name: string; off?: string }[] = (Array.isArray(draw.columns) ? draw.columns : cols)
      .map((c: unknown) => (c && typeof c === "object" ? c as { name: string; off?: string } : { name: String(c) }));
    out.cellChars = Object.fromEntries(named.map((c) => [c.name, rows.slice(0, 60).map((r) => len(r[c.name]))]));
    const off: [number, string][] = [];
    named.forEach((c) => { if (c.off) rows.forEach((r, i) => { if (r[c.off!]) off.push([i, c.name]); }); });
    if (off.length) out.off = off;
  } else if (kind === "stat") {
    const value = String(draw.value || cols.find((c) => typeof rows[0]?.[c] === "number") || cols[0] || "");
    const label = draw.label ? String(draw.label) : "";
    const series = Array.isArray(result?.series) ? result!.series! : [];
    if (series.length) out.tiles = series.map((s) => ({ num: len(valuesOf(s).filter((v) => v != null).slice(-1)[0]), unit: (result?.unit || "").length, label: String(s.name ?? "").length, of: 0 }));
    else out.tiles = rows.map((r) => ({ num: len(r[value]), unit: String(draw.unit || r.unit || "").length, label: label ? len(r[label]) : 0, of: draw.of ? 12 : 0 }));
  } else if (kind === "time-chart") {
    const ss = Array.isArray(result?.series) ? result!.series! : [];
    // (on the scale they share in one pane: from zero, or the least below it, to the most)
    let lo = 0, hi = -Infinity;
    for (const s of ss) for (const v of valuesOf(s)) if (v != null) { if (v < lo) lo = v; if (v > hi) hi = v; }
    out.series = ss.map((s) => {
      const all = valuesOf(s);
      const vs = all.map((v, i) => [i, v] as const).filter((x): x is readonly [number, number] => x[1] != null);
      if (!vs.length) return { points: 0, peakAt: 1, peakY: 0.5, lastY: 0.5 };
      const peak = vs.reduce((p, q) => (q[1] > p[1] ? q : p));
      const y = (v: number) => (hi > lo ? (v - lo) / (hi - lo) : 0.5);
      return { points: vs.length, peakAt: all.length > 1 ? peak[0] / (all.length - 1) : 1, peakY: y(peak[1]), lastY: y(vs[vs.length - 1][1]) };
    });
    out.thresholds = (draw.setpoint != null ? 1 : 0) + (draw.limits ? 2 : 0);
  } else if (kind === "bars") {
    const v = String(draw.value || (Array.isArray(draw.range) ? draw.range[1] : "") || cols[1] || "");
    const xs = rows.map((r) => Number(r[v]) || 0), top = Math.max(0, ...xs) || 1;
    out.bars = xs.map((x) => x / top);
  } else if (kind === "spans") {
    const lane = typeof draw.lane === "string" ? draw.lane : draw.lane && typeof draw.lane === "object" ? String(draw.lane.column ?? "") : "";
    const per = new Map<string, number>();
    for (const r of rows) { const k = lane ? String(r[lane]) : ""; per.set(k, (per.get(k) || 0) + 1); }
    out.spans = [...per.values()];
  } else if (kind === "diagram" || kind === "graph") {
    const a = (result || {}) as { nodes?: unknown; edges?: unknown };
    if (Array.isArray(a.nodes)) out.nodeIds = a.nodes.map((n) => String(n && typeof n === "object" ? (n as { id?: unknown }).id : n));
    if (Array.isArray(a.edges)) out.edges = a.edges.length;
  }
  return out;
}
