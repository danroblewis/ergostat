/* The renderings (chart families) and the data shapes each takes: the Design Bible's matrix (docs/DESIGN-BIBLE.md,
   2.15) in code, ported from the 2026-11-22 page (panels.js `registerPlotForm`, frames.js `meets` and `mismatch`).
   Each family declares, under `shapes`, what it takes of each answer shape the server sends (query/frames.py: series,
   table, points, distribution, response, graph); `reshape` says in words how to get there when it cannot; `options`
   are what the editor offers, by key, label, type and choices; `ask` is how a family changes a query before it is
   sent (a candlestick asks for ohlc). The editor offers only the renderings an answer allows and, for the rest, says
   what each needs; PanelView draws a family only when it takes the answer, and otherwise says why. Pure: no React. */

import type { Query, Result } from "./query";

export type Shape = "series" | "table" | "points" | "distribution" | "response" | "graph";
export const SHAPES: Shape[] = ["series", "table", "points", "distribution", "response", "graph"];

/** What a family takes of one shape (each key a constraint; none: any of that shape). */
export interface Takes { roles?: "none" | string[]; dims?: number; dim?: string; rows?: number; measures?: number; order?: string;
  form?: string[]; over_time?: boolean; has?: string }
export interface FormOption { key: string; label: string; type: "choice" | "number" | "field"; choices?: string[]; default?: any;
  min?: number; max?: number; step?: number; auto?: boolean; multiple?: boolean; when?: (o: Record<string, any>) => boolean }
export interface Family { name: string; label: string; group: string; shapes: Partial<Record<Shape, Takes>>; reshape: string;
  options: FormOption[]; ask?: (q: Query, o: Record<string, any>) => Query; check?: (r: Result) => string }

const choice = (key: string, label: string, choices: string[], when?: (o: Record<string, any>) => boolean): FormOption =>
  ({ key, label, type: "choice", choices, default: choices[0], ...(when ? { when } : {}) });
const onOff = (key: string, label: string, first = "off") => choice(key, label, first === "off" ? ["off", "on"] : ["on", "off"]);
const stackedOn = (o: Record<string, any>) => (o.stack || "none") !== "none";
const coherence = choice("coherence", "Low coherence", ["shade", "hide-low", "off"]);
const responds = { shapes: { response: { has: "frequency" } }, reshape: "ask a model query for a goal's response (goal NAME | as response), or add a frequency response query of an input and an output" };
/** The server decides whether the record supports a response at all (query/frequency.py); the page only says so. */
const refusal = (r: Result) => (r.supported === false ? `This data cannot support a frequency response: ${r.refused || "the server gave no reason"}.` : "");

/** Every family, in the order the editor lists them. */
export const FAMILIES: Family[] = [
  { name: "line", label: "Line", group: "time", shapes: { series: {}, table: { dims: 1, dim: "number" }, points: {} },
    reshape: "ask for values over time, or plot them against a number", options: [
      choice("style", "Line style", ["linear", "smooth", "step-after", "step-before", "step-middle"]),
      choice("fill", "Fill", ["none", "area", "gradient"]),
      choice("stack", "Stacking", ["none", "stacked", "percent"]),
      choice("points", "Points", ["auto", "always", "never"]),
      { key: "width", label: "Line width", type: "number", min: 1, max: 4, step: 1, default: 1.5 },
      choice("nulls", "Missing values", ["gap", "connect", "zero"]),
    ] },
  { name: "bar", label: "Bar", group: "comparison", shapes: { series: {}, table: { dims: 1 }, distribution: { form: ["bins"] } },
    reshape: "ask for values over time or by category", options: [
      choice("orientation", "Orientation", ["vertical", "horizontal"]),
      choice("stack", "Stacking", ["none", "stacked", "percent"]),
      choice("grouping", "Several series", ["grouped", "overlaid"], (o) => !stackedOn(o)),
      choice("sort", "Sort", ["none", "value-desc", "value-asc"]),
      choice("values", "Value labels", ["off", "on"]),
    ] },
  { name: "stat", label: "Stat", group: "single value", shapes: { series: { roles: "none" }, table: { dims: 1, rows: 1 } },
    reshape: "ask for one measure over time", options: [] },
  { name: "table", label: "Table", group: "single value", shapes: { series: { roles: "none" }, table: {}, graph: {} },
    reshape: "ask for values over time, or a table", options: [] },
  { name: "scatter", label: "Scatter", group: "relationship", shapes: { series: { roles: ["input", "output"] }, table: { dims: 1, measures: 2 }, points: {} },
    reshape: "ask a model query for two numbers as points (show a, b | as points), or add a second query and use it as this one's X",
    /* a bubble's size and a point's colour come from the items, so they are asked for with the X */
    ask: (q, o) => {
      if (q.x?.type !== "field") return q;
      const x = { ...q.x };
      if (typeof o.size === "string" && !/^\d/.test(o.size)) x.size = o.size;
      if (o.color_by && o.color_by !== "series") x.color_by = o.color_by;
      return { ...q, x };
    },
    options: [
      { key: "size", label: "Point size or field", type: "field", default: 4 },
      { key: "opacity", label: "Opacity", type: "number", min: 0.1, max: 1, step: 0.1, default: 0.7 },
      choice("trend", "Trend line", ["none", "linear"]),
      { key: "color_by", label: "Colour by", type: "field", default: "series" },
    ] },
  { name: "phase", label: "Phase portrait", group: "dynamics", shapes: { series: { roles: ["input", "output"] }, points: { order: "time" } },
    reshape: "ask a model query for two parts' readings as points (keep stock.a, stock.b | as points), or add a second query and use it as this one's X, so the two are paired in time",
    check: (r) => ((r.series || []).some((x: any) => (x.xs || []).filter((v: any, i: number) => v != null && x.values[i] != null).length >= 2)
      ? "" : "A phase portrait needs at least two points in time."),
    options: [onOff("direction", "Direction marks", "on"), onOff("fade", "Fade older points", "on"), onOff("markers", "Start and end", "on")] },
  { name: "histogram", label: "Histogram", group: "distribution", shapes: { series: { roles: "none" }, distribution: { form: ["bins", "samples"] } },
    reshape: "ask a model query to spread a number (show cost | as distribution), ask for values over time, or count them in bins",
    ask: (q, o) => (q.x?.type === "bins" && o.bins != null && o.bins !== "auto" ? { ...q, x: { ...q.x, bins: Math.max(1, Math.round(+o.bins)) } } : q),
    options: [
      { key: "bins", label: "Bins", type: "number", min: 1, max: 200, step: 1, default: "auto", auto: true },
      onOff("cumulative", "Cumulative"),
      choice("normalize", "Height shows", ["count", "percent", "density"]),
      choice("stack", "Several series", ["none", "stacked"]),
    ] },
  { name: "box", label: "Box plot", group: "distribution", shapes: { distribution: { form: ["samples", "quartiles"] } },
    reshape: "ask a model query to spread a number (show cost | as distribution), or for each item's value of a numeric field by category (aggregation none)",
    /* a numeric field of items is drawn item by item, one box per category: the answer's spread, never an aggregate of it */
    ask: (q) => {
      const type = q.x?.type || "time";
      if (q.source !== "items" || !q.field || (type !== "time" && type !== "category")) return q;
      const { transform: _t, rate_per: _r, window: _w, group_by, ...rest } = q;
      return { ...rest, x: { type: "category", by: type === "category" ? q.x.by : group_by || "state" }, agg: "none" } as Query;
    },
    options: [
      choice("whiskers", "Whiskers", ["tukey", "min-max", "p5-p95"]),
      onOff("outliers", "Outliers", "on"),
      choice("orientation", "Orientation", ["vertical", "horizontal"]),
      onOff("violin", "Violin"),
    ] },
  { name: "heatmap", label: "Heatmap", group: "distribution", shapes: { points: {}, distribution: { form: ["bins"], over_time: true }, graph: {} },
    reshape: "ask a model query for points (as points), plot one numeric field of the items against another, ask for a histogram's buckets by le, or for a graph (its matrix)",
    options: [
      { key: "y_bins", label: "Y bins", type: "number", min: 2, max: 60, step: 1, default: "auto", auto: true },
      choice("scale", "Colour scale", ["linear", "log"]),
      choice("palette", "Palette", ["sequential", "diverging"]),
      choice("empty", "Empty cells", ["blank", "zero"]),
    ] },
  { name: "candlestick", label: "Candlestick", group: "time", shapes: { series: { roles: ["open", "high", "low", "close"] } },
    reshape: "set the query's aggregation to ohlc, or ask a model query for parts' series (as series)",
    /* a model query is asked for its series as candles (agg: ohlc beside its text: modelquery/answer.py `_candled`) */
    ask: (q) => (q.source === "model" ? { ...q, agg: "ohlc" }
      : (q.source === "items" || q.source === "series") && (!q.x || q.x.type === "time") ? { ...q, agg: "ohlc", transform: "none" } : q),
    check: (r) => ((r.series || []).some((x: any) => x.open) ? "" : "A candlestick chart needs open, high, low and close: set the query's aggregation to ohlc."),
    options: [choice("style", "Style", ["candle", "ohlc-bar", "hollow"]), onOff("volume", "Count pane"), choice("up_is", "A rise is", ["good", "bad"])] },
  { name: "bode", label: "Bode plot", group: "dynamics", ...responds, check: refusal,
    options: [coherence, choice("phase_wrap", "Phase", ["unwrapped", "wrapped"])] },
  { name: "nyquist", label: "Nyquist plot", group: "dynamics", ...responds,
    check: (r) => refusal(r) || ((r.frequency?.re || []).some((v: any) => v != null) ? "" : "This response has no real and imaginary parts to draw."),
    options: [onOff("unit_circle", "Unit circle", "on"), onOff("mirror", "Negative frequencies"), coherence] },
  { name: "pole-zero", label: "Pole-zero map", group: "dynamics", shapes: { response: { has: "system" } },
    reshape: "ask a model query for a goal's response from its process (goal NAME | as response), whose response has its poles",
    check: (r) => ((r.poles?.length || r.zeros?.length) ? "" : "Poles and zeros come only from a model's response."), options: [] },
  { name: "graph", label: "Graph", group: "structure", shapes: { graph: {} }, reshape: "ask for a graph: {\"source\": \"graph\", \"diagram\": \"dependency\"}",
    check: (r) => (r.kind === "sequence" ? "A sequence diagram is drawn on fixed axes, which this panel does not draw: show it as a Table." : ""), options: [] },
];
export const FAMILY: Record<string, Family> = Object.fromEntries(FAMILIES.map((f) => [f.name, f]));

const CANDLE = ["open", "high", "low", "close"], TWO = ["input", "output"];
const hasRoles = (r: Result, roles: string[]) => roles.every((x) => (r.roles || []).includes(x));
const list = (xs: string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} or ${xs[xs.length - 1]}`);
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** Whether answer r meets c, what a family declared it takes of r's shape. */
export function meets(c: Takes, r: Result): boolean {
  if (r.shape === "series") {
    if (c.roles === "none") return !hasRoles(r, TWO) && !hasRoles(r, CANDLE);
    if (Array.isArray(c.roles)) return hasRoles(r, c.roles);
    return !hasRoles(r, CANDLE);                       // (candles are for a family that names their roles)
  }
  if (r.shape === "table") {
    const dims = r.dims || [];
    return (c.dims == null || dims.length === c.dims) && (c.dim == null || dims[0]?.type === c.dim)
      && (c.rows == null || (r.rows || []).length === c.rows) && (c.measures == null || (r.measures || []).length >= c.measures);
  }
  if (r.shape === "points") return !c.order || r.order === c.order;
  if (r.shape === "distribution") return (!c.form || c.form.includes(r.form)) && (!c.over_time || !!r.over_time);
  if (r.shape === "response") return !c.has || (r.has || []).includes(c.has);
  return r.shape === "graph";
}
/** What a family needs of one shape, in words. */
export function wanted(shape: string, c: Takes): string {
  if (shape === "series") return c.roles === "none" ? "values over time" : !Array.isArray(c.roles) ? "values over time or two signals"
    : c.roles[0] === "input" ? "two signals, an input and an output" : "open, high, low and close over time";
  if (shape === "table") return `a table${c.dims === 1 ? " of one dimension" : ""}${c.dim === "number" ? " that is a number" : ""}`
    + `${c.rows === 1 ? " and one row" : ""}${c.measures ? ` and ${c.measures} measures` : ""}`;
  if (shape === "points") return c.order === "time" ? "points in time order" : "points";
  if (shape === "distribution") return `a distribution as ${list(c.form || ["bins"])}${c.over_time ? " over time" : ""}`;
  if (shape === "graph") return "a graph";
  return c.has === "system" ? "a model's poles and zeros" : "a frequency response";
}
/** What an answer is, in words. */
export function what(r: Result): string {
  if (r.shape === "series") return hasRoles(r, TWO) ? "two signals" : hasRoles(r, CANDLE) ? "candles" : "values over time";
  if (r.shape === "table") return `a table of ${plural((r.dims || []).length, "dimension")}, ${plural((r.measures || []).length, "measure")} and ${plural((r.rows || []).length, "row")}`;
  if (r.shape === "points") return r.order === "time" ? "points in time order" : "points";
  if (r.shape === "distribution") return `a distribution as ${r.form}${r.over_time ? " over time" : ""}`;
  if (r.shape === "graph") return `a ${r.kind} graph of ${plural(r.nodes?.id?.length || 0, "node")} and ${plural(r.edges?.id?.length || 0, "edge")}`;
  if (r.shape === "log") return `a log of the record's events (${plural(((r as any).events || []).length, "event")}): a Log panel draws it, or ask for counts (| events | as series)`;
  if (r.shape === "response") return (r.has || []).includes("system") ? "a model's response" : "a frequency response from data";
  return `an answer of the shape ${r.shape}`;
}
/** What a family needs, in words (the editor says it beside a family the answer does not allow). */
export const needsOf = (f: Family) => list(Object.entries(f.shapes).map(([s, c]) => wanted(s, c!)));
/** Null when the family takes every one of these answers; else one sentence: what it needs, and how to get it. */
export function mismatch(f: Family | undefined, results: Result[]): string | null {
  if (!f) return null;
  for (const r of results) {
    if (!r.shape || r.error) continue;
    const c = (f.shapes as Record<string, Takes | undefined>)[r.shape];
    if (c && meets(c, r)) continue;
    const pivot = r.shape === "table" && (r.dims || []).length > 1 && f.shapes.table;
    const fix = pivot ? `pivot it by ${r.dims[1].name}` : f.reshape || "choose another chart";
    return `${f.label} needs ${needsOf(f)}; this answer is ${what(r)}: ${fix}.`;
  }
  return null;
}
/** The families that take these answers (the editor's choices), each with why not when it does not. */
export function allowed(results: Result[]): { family: Family; ok: boolean; why: string | null }[] {
  const shaped = results.filter((r) => r.shape && !r.error);
  return FAMILIES.map((f) => {
    const why = shaped.length ? mismatch(f, shaped) : null;
    return { family: f, ok: !why, why };
  });
}
/** A family's options, each its default where the panel chose none. */
export function withDefaults(f: Family | undefined, chosen: Record<string, any> = {}): Record<string, any> {
  const out: Record<string, any> = {};
  for (const o of f?.options || []) out[o.key] = o.default;
  return { ...out, ...chosen };
}
