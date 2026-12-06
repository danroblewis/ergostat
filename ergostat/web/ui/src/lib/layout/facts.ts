/* What the solver is told about each panel (lib/layout/solve.ts PanelFacts): its component, what its answer looked
   like at load (bucketed: rows, columns, lanes, the distinct values of each column), the dimensions it splits on, the
   selections it can write (its gestures) and the narrowings it can take (where its query can read a name). Pure. */

import type { Result } from "../query";
import { splitPipes } from "./solve";
import type { Accept, Emit, PanelFacts } from "./description";
import type { Column, Kind, PanelCfg, Stats } from "../vocabulary";

/** The kinds the vocabulary describes (forms, sizes and skeletons by arithmetic): the rest are estimates. */
export const VOCAB_KINDS = new Set<string>(["table", "stat", "time-chart", "spans", "document", "diagram", "graph", "log", "bars", "decisions"]);

type Def = { id?: string; panel: string; title?: string; inRow?: string; quiet?: boolean; size?: string; query?: unknown; fit?: boolean;
  tall?: boolean; note?: unknown; says?: unknown; axis?: string;
  draw?: Record<string, unknown>; on?: Record<string, unknown>; [k: string]: unknown };

const PART = /^(stock|flow|sensor|controller|valve|block|goal|projection|auxiliary|parameter)\.[^\s]+$/;
const TIMEY = new Set(["time", "start", "end", "first", "last", "when", "started", "ended", "arrived", "latest", "entered"]);
const SINGULAR: Record<string, string> = { systems: "system", goals: "goal", projections: "projection", blocks: "block", items: "item" };
const GLOBAL = new Set(["field", "system", "goal", "projection", "block"]);
/** Columns that hold a row's values, not what it is about: never a filter's dimension (a change's from and to, a
 *  field's value, a lane's own name, a link). */
const VALUES = new Set(["from", "to", "value", "lane", "link", "now", "op", "event", "past", "finished", "declared", "why", "title",
  "subject", "text", "says", "note", "description", "words", "times", "events", "count"]);
const SPAN_OF: Record<string, number> = { s: 4, m: 6, l: 8, full: 12 };

/** A model query's text (none: another source). */
export function modelText(q: unknown): string | null {
  if (q && typeof q === "object" && !Array.isArray(q) && typeof (q as { model?: unknown }).model === "string") return (q as { model: string }).model;
  return null;
}

/** What a query's rows are: the word of its last step that turns parts into rows (`items`, `goals`, `changes` ...). */
function entityOf(text: string): string {
  const segs = splitPipes(text).map((s) => s.trim());
  const shape = /^(show|sort|first|as|where|count|say|drop|keep|between|during|since|item|goal|projection|with|follow)\b/;
  for (let i = segs.length - 1; i > 0; i--) if (!shape.test(segs[i])) return segs[i].split(/[\s,]+/)[0];
  return "";
}

/** Whether a query never turns its parts into rows (a diagram, or the parts' readings). */
function partsLevel(text: string, kind: string): boolean {
  if (kind === "diagram") return true;
  const segs = splitPipes(text).slice(1).map((s) => s.trim());
  return segs.every((s) => /^(as|drop|where|keep|goal|stocks|flows|auxiliaries|open|fold|show)\b/.test(s));
}

const rowsOfResult = (r?: Result): { cols: string[]; rows: Record<string, unknown>[] } => {
  if (!r || r.error || !Array.isArray(r.columns) || !Array.isArray(r.rows)) return { cols: [], rows: [] };
  const cols = r.columns.map((c) => c.name);
  return { cols, rows: r.rows.map((row) => Object.fromEntries(cols.map((c, i) => [c, (row as unknown[])[i]]))) };
};

/** The dimension a column is a value of: a part of the model (its values `kind.name`), the page-wide ones by name
 *  (field, system, goal ...), a row's own name or id (the thing its rows are: a goal, a system), else the column of
 *  that kind of row (`state@goals`: a goal's state is not an item's). */
function dimOf(col: string, values: unknown[], entity: string): string {
  const vs = values.filter((v) => v != null && v !== "").map(String);
  if (vs.length && vs.filter((v) => PART.test(v)).length >= 0.8 * vs.length) return "part";
  if ((col === "name" || col === "id") && SINGULAR[entity]) return SINGULAR[entity];
  if (GLOBAL.has(col)) return col;
  if (TIMEY.has(col) && vs.length && vs.every((v) => /^\d{9,11}(\.\d+)?$/.test(v))) return "time";
  return `${col}@${entity}`;
}

const distinct = (xs: unknown[]) => new Set(xs.filter((v) => v != null && v !== "").map(String)).size;

/** A column a filter could be on: a few distinct short values (not a free text, not a number, not every row its own). */
function filterable(values: unknown[]): boolean {
  const vs = values.filter((v) => v != null && v !== "").map(String);
  const d = distinct(vs);
  if (d < 2 || d > 60) return false;
  if (vs.some((v) => v.length > 48)) return false;
  if (vs.every((v) => /^-?\d+(\.\d+)?$/.test(v))) return false;
  return true;
}

const VIEWS = new Set(["dynamics", "control", "process"]);
const ENTITY_VIEW: Record<string, string> = { items: "items", runs: "runs", events: "events", changes: "events", through: "process" };

/** The question a panel answers, in the bare plan's words: a diagram by its `as`, readings over time, a log or a list of
 *  events, items, runs (none: something else, a goal's table, a document). */
function viewOf(text: string | null, kind: string, entity: string): string | undefined {
  if (!text) return undefined;
  const as = /\|\s*as\s+([a-z-]+)\s*$/.exec(text.replace(/\s+/g, " "))?.[1];
  if (as && VIEWS.has(as)) return as;
  if (kind === "time-chart" || as === "series") return "readings";
  if (kind === "log" || as === "log") return "events";
  return ENTITY_VIEW[entity];
}

export function factsOf(def: Def, yaml: number, result: Result | undefined, group: { id: string | null; repeated: boolean; folded: boolean },
  origin: "given" | "candidate" = "given"): PanelFacts {
  const kind = def.panel;
  const text = modelText(def.query);
  const entity = text ? entityOf(text) : "";
  const { cols, rows } = rowsOfResult(result);
  const series = Array.isArray(result?.series) ? result!.series!.length : 0;
  const draw = def.draw || {};
  const laneCol = draw.lane && typeof draw.lane === "object" ? String((draw.lane as { column?: unknown }).column ?? "") : typeof draw.lane === "string" ? draw.lane : "";
  const lanes = laneCol ? distinct(rows.map((r) => r[laneCol])) : 0;
  const dims = new Map<string, { dim: string; distinct: number; cols: string[] }>();
  for (const c of cols) {
    const vals = rows.map((r) => r[c]);
    const d = dimOf(c, vals, entity);
    if (d === "time" || (VALUES.has(c) && d !== "part")) continue;
    if (!filterable(vals) && d !== "part") continue;
    const x = dims.get(d) || { dim: d, distinct: 0, cols: [] };
    x.distinct = Math.max(x.distinct, distinct(vals));
    x.cols.push(c);
    dims.set(d, x);
  }
  const timed = cols.some((c) => dimOf(c, rows.map((r) => r[c]), entity) === "time") || series > 0 || kind === "spans";
  // what it splits on: a table, bars or spans its filterable columns; a time chart or spans its time too
  const silent = !!def.quiet && !rows.length && !series && !(result && (result as { nodes?: unknown[] }).nodes?.length);
  const splits: PanelFacts["splits"] = [];
  if (["table", "bars", "spans", "stat"].includes(kind)) for (const x of dims.values()) if (x.distinct >= 2) splits.push({ dim: x.dim, distinct: x.distinct });
  if ((kind === "spans" || kind === "time-chart") && (rows.length > 1 || series > 0)) splits.push({ dim: "time", distinct: 30 });
  // (a query that reads parts draws them from every system it holds: it varies on the system, a count not known here)
  if (text && partsLevel(text, kind) && !silent && kind !== "document") splits.push({ dim: "system", distinct: 2 });
  // what it can write: a range by a drag on a time axis; a value by a click (a table's row, a bar, a spans lane)
  const emits: Emit[] = [];
  const authorClick = def.on && (def.on as Record<string, unknown>).click;
  if (!silent && text) {
    if ((kind === "spans" || kind === "time-chart") && (rows.length > 1 || series > 0)) emits.push({ dim: "time", gesture: "drag", distinct: 30 });
    if (!authorClick && ["table", "bars"].includes(kind) && rows.length > 1)
      // (a thing's name, not its id, is what a parts test reads: where system = NAME)
      for (const x of dims.values()) if (x.distinct >= 2) emits.push({ dim: x.dim, gesture: "click", column: x.cols.includes("name") && x.dim !== "part" ? "name" : x.cols[0], distinct: x.distinct });
    if (!authorClick && kind === "spans" && laneCol && lanes >= 2) {
      // (a lane's click: a column whose value is one per lane, its own or another's: through's lanes are its parts)
      for (const x of dims.values()) {
        const one = x.cols.find((c) => { const per = new Map<string, Set<string>>(); rows.forEach((r) => { const l = String(r[laneCol]); const s = per.get(l) || new Set(); s.add(String(r[c])); per.set(l, s); }); return [...per.values()].every((s) => s.size === 1); });
        if (one) emits.push({ dim: x.dim, gesture: "click", column: one, distinct: x.distinct });
      }
    }
  }
  // what can narrow it: a model query; a time range where its rows are in time (or it is an item's diagram); a value
  // where its rows have a column of that dimension; a system where its query reads parts
  const accepts: Accept[] = [];
  // (a document is never narrowed: it says a thing, and with a name unchosen it would say "nothing chosen yet")
  if (text && !silent && kind !== "document") {
    const itemish = /\bitem\s/.test(text);
    if ((timed && kind !== "stat" && kind !== "document") || (kind === "diagram" && itemish)) accepts.push({ dim: "time", at: "time", columns: [] });
    for (const x of dims.values()) accepts.push({ dim: x.dim, at: "rows", columns: x.cols });
    if (partsLevel(text, kind) && !dims.has("system")) accepts.push({ dim: "system", at: "parts", columns: ["system"] });
  }
  const textLen = kind === "document" ? rows.slice(0, 3).reduce((a, r) => a + Object.values(r).reduce<number>((b, v) => b + String(v ?? "").length, 0), 0) : 0;
  const { importance, why } = importanceOf(def, kind, cols, rows.length, entity, group.folded);
  return {
    id: String(def.id), title: String(def.title || def.id), kind, group: group.id, repeated: group.repeated, folded: group.folded, yaml,
    nodes: Array.isArray((result as { nodes?: unknown[] } | undefined)?.nodes) ? ((result as unknown as { nodes: unknown[] }).nodes.length) : 0,
    rows: rows.length, columns: cols.length, lanes, series, text: textLen, tiles: kind === "stat" ? Math.max(rows.length, series) : 0, silent,
    origin, view: typeof (def as { solverView?: unknown }).solverView === "string" ? String((def as { solverView?: unknown }).solverView) : viewOf(text, kind, entity),
    // (a panel of several queries is probed by its first alone: never judged empty from it)
    empty: !Array.isArray(def.query) && !silent && !!result && !result.error && !rows.length && !series && !(result as { nodes?: unknown[] }).nodes?.length && !(result as { events?: unknown[] }).events?.length && kind !== "document",
    // (the page's head: a document with crumbs, or the page's query bar, pinned first, full width, never folded)
    head: (kind === "document" && (!!draw.crumbs || draw.heading === 1)) || ["page-query"].includes(kind), splits, emits, accepts, importance, why, sig: text ? text.replace(/\s+/g, " ").trim() : `${kind}:${def.id}`,
    prefer: typeof def.size === "string" ? SPAN_OF[def.size] : undefined, laned: !!laneCol && lanes >= 2,
    ...(VOCAB_KINDS.has(kind) ? vocabOf((kind === "graph" ? "diagram" : kind) as Kind, def, result) : {}),
  };
}

/** The vocabulary's description of a panel and its answer's shape: the page's copy of ergostat/layout/critic.py
 *  `stats_of`, so the solver and `check --layout` size a panel alike. (No gesture here: the solver gives each panel its
 *  writes when it chooses the query hierarchy.) */
export function vocabOf(kind: Kind, def: Def, result: Result | undefined): { cfg: PanelCfg; stats: Stats } {
  const d = (def.draw || {}) as Record<string, any>;
  const ok = result && !result.error ? [result] : [];
  const series = ok.reduce((a, r) => a + (Array.isArray(r.series) ? r.series.length : 0), 0);
  const cfg: PanelCfg = { title: String(def.title || def.id || ""), size: typeof def.size === "string" ? def.size : "m",
    fit: !!def.fit || kind === "stat" || kind === "time-chart", tall: !!def.tall, note_lines: def.note || def.says ? 1 : 0,
    says: !!def.says, legend: d.legend, mode: d.mode, limits: d.limits, shared: def.axis === "share",
    lane: d.lane != null, spark: !!d.spark, of: !!d.of,
    label: d.label != null || (kind === "stat" && series > 0) };
  const { cols, rows } = rowsOfResult(result);
  if (kind === "table") {
    let named: { name: string; format?: string; title?: string }[] = (Array.isArray(d.columns) ? d.columns : [])
      .map((c: unknown) => (c && typeof c === "object" ? c as { name: string } : { name: String(c) })).filter((c: { name: string }) => c.name !== "...");
    if (!named.length) named = cols.filter((c) => c !== "id").map((c) => ({ name: c }));
    const width = (c: { name: string; title?: string }) => {
      const vals = rows.slice(0, 200).map((r) => String(r[c.name] ?? "").length).sort((a, b) => a - b);
      const p90 = vals.length ? vals[Math.floor(0.9 * (vals.length - 1))] : 6;
      return Math.max(String(c.title ?? c.name).length, cols.includes(c.name) ? p90 : 6);
    };
    cfg.columns = named.map((c): Column => ({ name: c.name, chars: Math.min(40, width(c)), format: c.format, title: c.title }));
    return { cfg, stats: { rows: rows.length || series, columns: named.length } };
  }
  if (kind === "stat") {
    const tiles = series || rows.length;
    cfg.label = cfg.label || series > 0 || !!d.count;
    return { cfg, stats: { tiles: Math.max(1, d.count ? 1 : tiles) } };
  }
  if (kind === "time-chart") {
    const ss = ok.flatMap((r) => (Array.isArray(r.series) ? r.series : [])) as { kind?: string; unit?: string }[];
    const key = (s: { kind?: string; unit?: string }, i: number) => (d.split === "series" ? String(i) : d.split === "unit" ? `${s.kind}|${s.unit}` : String(s.kind));
    return { cfg, stats: { series: Math.max(1, series), panes: Math.max(1, new Set(ss.map(key)).size) } };
  }
  if (kind === "document") return { cfg: { ...cfg, ...documentCfg(d) }, stats: documentStats(d, cols, rows) };
  if (kind === "diagram") {
    const nodes = ok.reduce((a, r) => a + (Array.isArray((r as { nodes?: unknown[] }).nodes) ? (r as unknown as { nodes: unknown[] }).nodes.length : 0), 0);
    return { cfg, stats: { nodes } };
  }
  if (kind === "log") {
    const evs = ok.reduce((a, r) => a + (Array.isArray((r as { events?: unknown[] }).events) ? (r as unknown as { events: unknown[] }).events.length : 0), 0);
    return { cfg: { ...cfg, compact: !!d.compact, changes: !!d.changes, page: typeof d.page === "number" ? d.page : undefined }, stats: { rows: evs || rows.length } };
  }
  if (kind === "bars") {
    const cat = String(d.category || cols[0] || "");
    return { cfg: { ...cfg, beside: Math.max(0, (Array.isArray(d.columns) ? d.columns.length : 0) - 1) },
      stats: { rows: rows.length, label_chars: Math.max(1, ...rows.map((r) => String(r[cat] ?? "").length)) } };
  }
  if (kind === "decisions") {
    const chars = rows.reduce((a, r) => a + Object.values(r).reduce<number>((b, v) => b + (typeof v === "string" ? v.length : 0), 0), 0);
    return { cfg, stats: { entries: rows.length, chars } };
  }
  const laneCol = typeof d.lane === "string" ? d.lane : d.lane && typeof d.lane === "object" ? String(d.lane.column ?? "") : "";
  const distinctLanes = new Set(rows.map((r) => r[laneCol]).filter((x) => laneCol && x != null));
  return { cfg, stats: { lanes: Math.max(1, distinctLanes.size), lane_chars: distinctLanes.size ? Math.max(...[...distinctLanes].map((x) => String(x).length)) : 8, labels: 0 } };
}

/** A document's options as the vocabulary reads them (critic.py document_cfg): its format (fields, a row of fields,
 *  text, code), whether it is a page's head, the lines it is cut to. */
export function documentCfg(d: Record<string, any>): PanelCfg {
  const f = String(d.format || "markdown");
  const format = f === "fields" ? (d.layout === "row" ? "row" : "fields") : f === "yaml" || f === "log-tail" || f === "code" ? "code" : "text";
  return { format, head: !!(d.crumbs || d.heading), ...(typeof d.lines === "number" ? { lines: d.lines } : {}) };
}

/** What a document says, as the vocabulary reads it (critic.py document_stats): its fields, their characters, its
 *  labels' longest, its text's lines. */
export function documentStats(d: Record<string, any>, cols: string[], rows: Record<string, unknown>[]): Stats {
  const r = rows[0] || {};
  const named = Array.isArray(d.columns) ? d.columns.map((c: unknown) => (c && typeof c === "object" ? String((c as { name?: unknown }).name ?? "") : String(c))) : [];
  const f = String(d.format || "markdown");
  if (f === "fields") {
    const shown = named.length ? named : cols;
    const chars = shown.reduce((a: number, c: string) => a + String(r[c] ?? "").length, 0);
    return { fields: shown.length, chars, label_chars: Math.max(1, ...shown.map((c: string) => c.length)) };
  }
  const text = String(r[String(d.column || cols[0] || "")] ?? "");
  return { chars: text.length, lines: text.split("\n").length };
}

/** A panel's importance (no page here says its questions: these are the guide's rules of thumb, by what it is). */
function importanceOf(def: Def, kind: string, cols: string[], rows: number, entity: string, folded: boolean): { importance: number; why: string } {
  const draw = def.draw || {};
  let x: [number, string];
  if (kind === "document" && (draw.crumbs || draw.heading === 1)) x = [3, "the page's head"];
  else if (kind === "decisions") x = [3, "decisions"];
  else if (kind === "document" && def.quiet && /\|\s*say\s/.test(modelText(def.query) || "")) x = [2.6, "says something is off, when it speaks"];
  else if (kind === "stat") x = [2.2, "numbers at a glance"];
  else if (kind === "table" && entity === "goals" && cols.includes("state")) x = [2.0, "goals and their states"];
  else if (kind === "diagram") x = [1.6, "a figure of the model"];
  else if (kind === "spans") x = [1.5, "a life over time"];
  else if (kind === "time-chart") x = [1.3, "readings over time"];
  else if (kind === "document") x = [def.quiet ? 1.4 : 1.8, "what it is, in words"];
  else if (kind === "table") x = [rows > 0 ? 1.0 : 0.6, rows > 0 ? "a table" : "an empty table"];
  else if (kind === "bars") x = [1.0, "bars"];
  else x = [0.8, kind];
  if (folded) x = [x[0] * 0.3, `${x[1]}, in a folded row`];
  // (the items of ergostat's own projections after the world's: a slice's tickets before its modelling requests;
  // a PLACEHOLDER rule of thumb, as the rest here)
  if (/\bprojection ergostat\./.test(modelText(def.query) || "") && /\|\s*items\b/.test(modelText(def.query) || "")) x = [x[0] * 0.8, `${x[1]}, ergostat's own items`];
  return { importance: x[0], why: x[1] };
}
