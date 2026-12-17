/* The pivot rule (the Design Bible D9, 2026-11-30, for the owner's review): every general component draws any table
   answer (S2: dimensions and measures) by defaults, as an OLAP pivot is drawn by every chart type: the first text or
   time column its category or X, the numbers its measures; and says in one quiet line what it assumed ("category:
   source; measures: events, last minute"). What a panel's `draw:` names is taken as named, never assumed. The special
   components (frequency, candlestick, spans, graph, log, transcript, decisions, the diagram) say what they need
   instead: `cannot` says it, and the panel editor's kind select greys them with it (the Bible's 5.4). Pure: no React. */

import { FAMILY, mismatch, what, type Family } from "./forms";
import type { Result } from "./query";

export type ColType = "text" | "number" | "time";
export interface Col { name: string; type: ColType }
export type Rec = Record<string, unknown>;

const isNum = (v: unknown) => v != null && v !== "" && Number.isFinite(Number(v));
const finite = (v: unknown): number | null => (isNum(v) ? Number(v) : null);

/** Whether an answer is a table (S2: typed columns, or dimensions and measures, and rows). */
export const isTable = (r: Result | undefined): boolean => !!r && !r.error && Array.isArray(r.rows)
  && (!Array.isArray(r.series) || (!!r.x?.type && r.x.type !== "time"))     // (a category's: its rows as well as its series)
  && (Array.isArray(r.columns) || Array.isArray(r.dims) || Array.isArray(r.measures));
/** Whether an answer is values over time (S1). */
export const isSeries = (r: Result | undefined): boolean => !!r && !r.error && Array.isArray(r.series) && !r.x?.type;

/** A table's columns, each typed: its own types (SQL's, a model query's), else its dimensions (text, a time) and
 *  measures (numbers); a column of numbers with no type a number. */
export function colsOf(r: Result): Col[] {
  if (Array.isArray(r.columns) && r.columns.length) return r.columns.map((c: any, i: number) => {
    const type: ColType = c.type === "time" ? "time" : c.type === "number" ? "number"
      : c.type != null ? "text"                         // (text, a string, a series cell: not a number)
      : (r.rows || []).every((row: any) => row[i] == null || isNum(row[i])) ? "number" : "text";
    return { name: String(c.name), type };
  });
  return [...(r.dims || []).map((d: any) => ({ name: String(d.name), type: (d.type === "time" ? "time" : d.type === "number" ? "number" : "text") as ColType })),
    ...(r.measures || []).map((m: any) => ({ name: String(m.name), type: "number" as ColType }))];
}

/** A table's rows as records by column name. */
export function recsOf(r: Result): Rec[] {
  const cols = colsOf(r);
  return (r.rows || []).map((row: any) => Object.fromEntries(cols.map((c, i) => [c.name, Array.isArray(row) ? row[i] : row?.[c.name]])));
}

/** The words of what was assumed: "category: source; measures: events, last minute". */
export const said = (parts: [string, string[] | string | undefined][]) => parts
  .filter(([, v]) => v != null && (!Array.isArray(v) || v.length))
  .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : v}`).join("; ");

const firstOf = (cols: Col[], ...types: ColType[]) => cols.find((c) => types.includes(c.type))?.name;
/** The first text column that groups the rows (fewer distinct values than rows, at most GROUPS): a column of ids, one
 *  value a row, groups nothing (a scatter of moves by item drew a legend of 500 ids and no canvas). */
const GROUPS = 12;
const groupOf = (cols: Col[], recs: Rec[]) => cols.find((c) => c.type === "text" && (() => {
  const n = new Set(recs.map((x) => String(x[c.name] ?? ""))).size;
  return n <= GROUPS && n < recs.length;
})())?.name;
const numbersOf = (cols: Col[], but: (string | undefined)[] = []) => cols.filter((c) => c.type === "number" && !but.includes(c.name)).map((c) => c.name);

// ---- each general component's defaults

/** Values over time as one number (`reduce`, as stat's): the last (none), or their avg, min, max or sum. */
export function reduced(vs: number[], reduce?: unknown): number | null {
  if (!vs.length) return null;
  return reduce === "avg" ? vs.reduce((a, b) => a + b, 0) / vs.length : reduce === "min" ? Math.min(...vs)
    : reduce === "max" ? Math.max(...vs) : reduce === "sum" ? vs.reduce((a, b) => a + b, 0) : vs[vs.length - 1];
}
const REDUCED = ["avg", "min", "max", "sum"];

/** Bars from a table: the category the first text column (else the first), its length the first number, the other
 *  numbers said beside it. From values over time: a bar a series, its length its last value, or (`reduce`, as stat's)
 *  its avg, min, max or sum over the window. */
export function barsOf(r: Result, draw: Rec): { rows: Rec[]; category: string; value?: string; beside?: string[]; assumed: string } {
  if (isSeries(r)) {
    const how = REDUCED.includes(String(draw.reduce)) ? String(draw.reduce) : "last";
    const rows = (r.series || []).map((s: any) => {
      const vs = (s.values || []).filter(isNum).map(Number);
      return { series: String(s.name ?? s.key ?? r.id), [how]: reduced(vs, how) };
    });
    return { rows, category: "series", value: how, assumed: said([["category", "each series"],
      ["measure", draw.reduce == null ? "its last value (reduce: sum, avg, min or max over the window)" : undefined]]) };
  }
  const cols = colsOf(r);
  const category = String(draw.category ?? firstOf(cols, "text", "time") ?? cols[0]?.name ?? "");
  const value = draw.value != null ? String(draw.value) : numbersOf(cols, [category])[0];
  const beside = draw.columns == null && draw.value == null ? numbersOf(cols, [category, value]) : undefined;
  const assumed = said([["category", draw.category == null ? category : undefined],
    ["measures", draw.value == null && value ? [value, ...(beside || [])] : undefined]]);
  return { rows: recsOf(r), category, value, beside, assumed };
}

/** Stat tiles from a table: each row a tile, its words the first text column, its number the last number. */
export function statOf(r: Result, draw: Rec): { label?: string; value?: string; assumed: string } {
  const cols = colsOf(r);
  const nums = numbersOf(cols);
  const value = draw.value != null ? String(draw.value) : nums[nums.length - 1] ?? cols[cols.length - 1]?.name;
  const label = draw.label != null ? String(draw.label) : (recsOf(r).length > 1 ? firstOf(cols, "text") : undefined);
  return { label, value, assumed: said([["words", draw.label == null ? label : undefined], ["number", draw.value == null ? value : undefined]]) };
}

/** A time chart's series from a table: X its first time column, a series each number (or, with a text column, one
 *  for each of its values: the long form pivoted). None without a time column: it says it needs one. */
export function timeSeriesOf(r: Result): { result: Result; assumed: string } | null {
  const cols = colsOf(r);
  const t = firstOf(cols, "time");
  if (!t) return null;
  const by = firstOf(cols, "text");
  const ms = numbersOf(cols, [t]);
  if (!ms.length) return null;
  const recs = recsOf(r);
  const times = [...new Set(recs.map((x) => finite(x[t])).filter((v): v is number => v != null))].sort((a, b) => a - b);
  const at = new Map(times.map((v, i) => [v, i]));
  const series: { name: string; values: (number | null)[] }[] = [];
  const of = new Map<string, { name: string; values: (number | null)[] }>();
  for (const x of recs) {
    const i = at.get(finite(x[t]) as number);
    if (i == null) continue;
    for (const m of ms) {
      const name = by ? (ms.length > 1 ? `${x[by] ?? ""} ${m}` : String(x[by] ?? "")) : m;
      if (!of.has(name)) { const s = { name, values: times.map(() => null as number | null) }; of.set(name, s); series.push(s); }
      of.get(name)!.values[i] = finite(x[m]);
    }
  }
  return { result: { id: r.id, shape: "series", times, series, unit: r.unit } as Result,
    assumed: said([["x", t], ["series by", by], ["measures", ms]]) };
}

/** A table's rows from values over time (the old table family's): a row a series, its last, mean, least and most. */
export function seriesRows(r: Result): { columns: string[]; rows: Rec[] } {
  const rows = (r.series || []).map((s: any) => {
    const v = (s.values || []).filter(isNum).map(Number);
    return { series: String(s.name ?? s.key ?? r.id), last: v.length ? v[v.length - 1] : null,
      avg: v.length ? v.reduce((a, b) => a + b, 0) / v.length : null,
      min: v.length ? Math.min(...v) : null, max: v.length ? Math.max(...v) : null };
  });
  return { columns: ["series", "last", "avg", "min", "max"], rows };
}

/** Points from a table, for an XY or a heatmap: X the column named, else the first time or number; Y the next number;
 *  with one number alone, X is the row's place. */
export function pointsOf(r: Result, draw: Rec, ordered = false): { result: Result; assumed: string } | null {
  const cols = colsOf(r);
  const recs = recsOf(r);
  const nums = cols.filter((c) => c.type !== "text").map((c) => c.name);
  if (!nums.length) return null;
  let x = draw.x != null ? String(draw.x) : nums.length > 1 ? nums[0] : "row";
  const y = draw.y != null ? String(draw.y) : nums.find((n) => n !== x) ?? nums[0];
  if (x === y) x = "row";
  const xs = recs.map((rec, i) => (x === "row" ? i + 1 : finite(rec[x])));
  const ys = recs.map((rec) => finite(rec[y]));
  const by = groupOf(cols, recs);
  const series = by && draw.color_by == null && !ordered ? [...new Set(recs.map((rec) => String(rec[by] ?? "")))].map((g) => ({ name: g,
    xs: xs.filter((_, i) => String(recs[i][by] ?? "") === g), values: ys.filter((_, i) => String(recs[i][by] ?? "") === g), ids: null }))
    : [{ name: y, xs, values: ys, ids: null }];
  return { result: { id: r.id, shape: "points", ...(ordered ? { order: "time" } : {}),
    // (a time column on a time axis: its ticks clock times, never 1.8 billion)
    x: { type: cols.find((c) => c.name === x)?.type === "time" ? "time" : "field", label: x === "row" ? "row" : x, unit: "", scale: "number" }, series } as Result,
  assumed: said([["x", draw.x == null ? (x === "row" ? "each row's place" : x) : undefined], ["y", draw.y == null ? y : undefined],
    ["series by", series.length > 1 ? by : undefined]]) };
}

/** A distribution from a table: the values of the column named (else the first number), one series of them, or (a
 *  box) one for each value of the first text column. */
export function spreadOf(r: Result, draw: Rec, box: boolean): { result: Result; assumed: string } | null {
  const cols = colsOf(r);
  const recs = recsOf(r);
  const value = draw.value != null ? String(draw.value) : numbersOf(cols)[0];
  if (!value) return null;
  const by = draw.by != null ? String(draw.by) : box ? firstOf(cols, "text") : undefined;
  const groups = by ? [...new Set(recs.map((x) => String(x[by] ?? "")))] : [value];
  const series = groups.map((g) => {
    const vs = recs.filter((x) => !by || String(x[by] ?? "") === g).map((x) => finite(x[value])).filter((v): v is number => v != null);
    return { name: g, xs: vs.map((_, i) => i), values: vs, ids: null };
  });
  return { result: { id: r.id, shape: "series", x: { type: "category", label: value, unit: "", scale: "number" }, series } as Result,
    assumed: said([["values", draw.value == null ? value : undefined], ["a box for each", draw.by == null ? by : undefined]]) };
}

// ---- what each component draws, and what it needs when it cannot

/** The chart family a component draws with (C13 to C17: its `draw.form`, else its first). */
export const KIND_FAMILIES: Record<string, string[]> = {
  xy: ["scatter", "phase", "line"], frequency: ["bode", "nyquist", "pole-zero"], distribution: ["histogram", "box"],
  heatmap: ["heatmap"], candlestick: ["candlestick"],
};
export const familyOf = (kind: string, draw: Rec = {}): string | undefined => {
  const all = KIND_FAMILIES[kind];
  return all ? (all.includes(String(draw.form)) ? String(draw.form) : all[0]) : undefined;
};

/** The general components: each draws any table answer by its defaults. */
export const GENERAL = ["table", "stat", "bars", "time-chart", "xy", "distribution", "heatmap", "document", "datasheet"];

/** What a special component needs, in words, and how to ask for it. */
const NEEDS: Record<string, { shapes: string[]; needs: string; ask: string }> = {
  frequency: { shapes: ["response"], needs: "a frequency response", ask: "ask a model query for a goal's response (goal NAME | as response)" },
  candlestick: { shapes: ["series"], needs: "open, high, low and close over time", ask: "ask a model query for parts' series (as series): it is asked as candles" },
  spans: { shapes: ["table"], needs: "an item and a start and end", ask: "ask for rows with a lane (or a label or id), a start and an end (select ... as start, ... as \"end\")" },
  "slice-picture": { shapes: ["slice"], needs: "a slice of the model", ask: "ask a model query with no as (all | materializations NAME)" },
  graph: { shapes: ["graph"], needs: "a graph", ask: "ask a model query ending in | as graph, or SQL of nodes and edges" },
  log: { shapes: ["log"], needs: "a log of the record's events", ask: "write an events query, or a model query ending in | events | as log" },
  transcript: { shapes: ["log"], needs: "a session's events", ask: "ask a model query ending in | events | as log" },
  decisions: { shapes: ["table"], needs: "an actions profile", ask: "ask for rows with their verbs: the Inbox's rows (a model query's inbox, or the preset inbox-decisions)" },
};

/** Whether a table plays the profile a special component reads (the Bible's column profiles): spans an item (a lane,
 *  a label or an id: a text column) and a start and an end (`draw.start`, `draw.end`, else so named); decisions the
 *  *actions* profile (a `verbs` column, or the Inbox's `fields`, which hold them) and an id. Another shape: no profile. */
function profiled(kind: string, r: Result, draw: Rec): boolean {
  if (!isTable(r)) return true;
  const cols = colsOf(r);
  const has = (n: unknown) => cols.some((c) => c.name === String(n));
  if (kind === "spans") return has(draw.start ?? "start") && has(draw.end ?? "end")
    && cols.some((c) => c.type === "text" || ["lane", "label", "id"].includes(c.name));
  if (kind === "decisions") return has("id") && (has("verbs") || has("fields"));
  return true;
}

/** Null when the component draws every one of these answers (a general one: any table, by its defaults); else one
 *  sentence: what it needs, what this answer is, and how to ask for it. */
export function cannot(kind: string, label: string, results: Result[], draw: Rec = {}): string | null {
  const shaped = results.filter((r) => r.shape && !r.error);
  if (!shaped.length) return null;
  const fam = familyOf(kind, draw);
  for (const r of shaped) {
    if (isTable(r) && GENERAL.includes(kind)) {
      if (kind === "time-chart" && !timeSeriesOf(r)) return `${label} needs a time column and a number; this answer is ${what(r)}: ask for a time and a number on each row (select ... as time), or choose Bars or a Table.`;
      if ((kind === "xy" || kind === "heatmap") && !colsOf(r).some((c) => c.type !== "text")) return `${label} needs a number; this answer is ${what(r)}: ask for a number on each row.`;
      if (kind === "distribution" && !colsOf(r).some((c) => c.type === "number")) return `${label} needs a number; this answer is ${what(r)}: ask for a number on each row.`;
      continue;
    }
    if (fam) {
      const why = mismatch(FAMILY[fam] as Family, [r]);
      if (why) return why.replace(FAMILY[fam].label, label === kind ? FAMILY[fam].label : label);
      continue;
    }
    if (kind === "table" || kind === "stat") { if (isTable(r) || Array.isArray(r.series) || r.shape === "graph" || r.shape === "pivot") continue; }
    else if (kind === "bars") { if (isTable(r) || isSeries(r) || r.shape === "distribution") continue; }
    else if (kind === "time-chart") { if (isSeries(r) || (Array.isArray(r.series) && r.x?.type === "time")) continue; }
    else if (kind === "document") { if (isTable(r) || r.shape === "document") continue; }
    else if (kind === "datasheet") { if (isTable(r) || r.shape === "schema") continue; }
    else if (NEEDS[kind]) {
      if (NEEDS[kind].shapes.includes(String(r.shape)) && profiled(kind, r, draw)) continue;
      return `${label} needs ${NEEDS[kind].needs}; this answer is ${what(r)}: ${NEEDS[kind].ask}.`;
    } else continue;                                      // (a kind that draws no query: not ours to say)
    const needs = kind === "time-chart" ? "values over time, or a table with a time column" : kind === "bars" ? "a table, or values over time"
      : kind === "document" ? "rows of text" : kind === "datasheet" ? "a table (a row a thing), or a schema" : "a table, or values over time";
    return `${label} needs ${needs}; this answer is ${what(r)}.`;
  }
  return null;
}
