/* What the solver is told about each panel (lib/layout/solve.ts PanelFacts): its component, what its answer looked
   like at load (bucketed: rows, columns, lanes, the distinct values of each column), the dimensions it splits on, the
   selections it can write (its gestures) and the narrowings it can take (where its query can read a name). Pure. */

import { arrange, arrangedStats, type ShapeMeta } from "../fieldShape";
import type { Result } from "../query";
import { splitPipes } from "./solve";
import { layeredOf } from "./split";
import { elementCharsOf } from "./elements/chars";
import { saysOf, templateChars } from "../says";
import { notADiagram } from "../../components/diagram/model";
import type { Accept, Emit, PanelFacts, Scope } from "./description";
import type { Column, Kind, PanelCfg, Stats } from "../vocabulary";

/** The kinds the vocabulary describes (forms, sizes and skeletons by arithmetic): the rest are estimates. */
export const VOCAB_KINDS = new Set<string>(["table", "stat", "time-chart", "spans", "document", "diagram", "graph", "log", "bars", "decisions"]);

type Def = { id?: string; panel: string; title?: string; inRow?: string; quiet?: boolean; none_is_answer?: boolean; size?: string; query?: unknown; fit?: boolean;
  tall?: boolean; note?: unknown; says?: unknown; axis?: string;
  draw?: Record<string, unknown>; on?: Record<string, unknown>; [k: string]: unknown };

const PART = /^(stock|flow|sensor|controller|valve|block|goal|materialization|auxiliary|parameter)\.[^\s]+$/;
const TIMEY = new Set(["time", "start", "end", "first", "last", "when", "started", "ended", "arrived", "latest", "entered"]);
const SINGULAR: Record<string, string> = { systems: "system", goals: "goal", materializations: "materialization", blocks: "block", items: "item" };
const GLOBAL = new Set(["field", "system", "goal", "materialization", "block"]);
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
  const shape = /^(show|sort|first|as|where|count|say|drop|keep|between|during|since|item|goal|materialization|with|follow)\b/;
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
  // (a document of fields answered as its value, not rows: its fields and their words, a list's joined)
  const value = (r as { value?: unknown } | undefined)?.value;
  if (r && !r.error && !Array.isArray(r.rows) && value && typeof value === "object" && !Array.isArray(value)) {
    const v = value as Record<string, unknown>;
    return { cols: Object.keys(v), rows: [Object.fromEntries(Object.entries(v).map(([k, x]) => [k, Array.isArray(x) ? x.join(", ") : x]))] };
  }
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

/** A datasheet (C19, 2026-12-16) as the vocabulary reads it: the document of fields it took over from C8, arranged by
 *  shape unless it says list or row (critic.py draw_of). The solver's facts are the same as before the split. */
export function sheetAsDocument<D extends Def>(def: D): D {
  if (def.panel !== "datasheet") return def;
  const d = (def.draw || {}) as Record<string, any>;
  const arrange = d.arrange === "list" || d.layout === "row" ? undefined : "shape";
  return { ...def, panel: "document", draw: { ...d, format: "fields", arrange } };
}

export function factsOf(def: Def, yaml: number, result: Result | undefined, group: { id: string | null; repeated: boolean; folded: boolean },
  origin: "given" | "candidate" = "given",
  /** the heading level that heads the page the panel is on: 1 on a page, 2 in the side panel (its page has the h1) */
  top = 1,
  /** what the page is for, as its base query's kind says (DashboardView: the plan's `kind`): on an item's page, its
   *  content (docs/solver/proposals/content-emphasis.md), so a panel not known to show content shows its process */
  purpose?: string): PanelFacts {
  def = sheetAsDocument(def);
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
  // (quiet and answered with nothing: drawn as nothing; one not answered yet is not known to say nothing)
  const silent = !!def.quiet && !!result && !rows.length && !series && !countOf((result as { nodes?: unknown }).nodes);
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
  const told0 = informationOf(def, kind, result, rows, cols);
  // (its answer is none, said in its words: the Inbox's "Nothing waits for you." answers the page's question; a
  // placeholder ("no readings in the window yet") is the panel with nothing to draw. Declared by the panel
  // (`none_is_answer`), read only when its answer is empty now)
  const noneSaid = !!def.none_is_answer && !silent && !!result && !result.error && !Array.isArray(def.query)
    && ((!rows.length && !series && !countOf((result as { nodes?: unknown }).nodes) && !countOf((result as { events?: unknown }).events)) || told0.info === 0);
  const told = noneSaid ? { info: 1, said: "its answer is none, said in its words", prose: false } : told0;
  const textLen = kind === "document" ? rows.slice(0, 3).reduce((a, r) => a + Object.values(r).reduce<number>((b, v) => b + String(v ?? "").length, 0), 0) : 0;
  const ns0 = (result as { nodes?: unknown } | undefined)?.nodes;
  const loop = kind === "diagram" && Array.isArray(ns0) && (ns0 as { role?: string; kind?: string }[]).some((n) => n.role === "comparator" || n.kind === "sum");
  // (goals with one off, stuck or correcting say the page's news; every one met, that all is well: still said, lower)
  const offGoal = rows.some((r) => r.state != null && !["met", "met now"].includes(String(r.state)));
  const { importance: imp0, why: why0 } = importanceOf(def, kind, cols, rows.length, entity, group.folded, loop, offGoal);
  // (what it says scales what it is worth: a flat line, a table of blanks, a drawing of parts wired to nothing say less;
  // prose with no figure goes unread: the owner, 2026-12-06)
  // (its content share: how much of what it shows is what the item says rather than how ergostat ran it; a fact of
  // its query (`show its content`); none said: not known, not weighed.
  // An item's page is for its content: a content panel weighs up to 1.6 times its kind's worth (the owner, 2026-12-15,
  // docs/solver/proposals/content-emphasis.md; docs/SOLVER-RULES.md, content-first))
  const isHead = (kind === "document" && (!!draw.crumbs || draw.heading === top)) || kind === "page-query";
  const content = contentShareOf(def, text) ?? (purpose === "item" && !isHead ? 0 : null);
  const contentGain = content == null ? 1 : 0.4 + 1.2 * content;
  // (an answer, a quote, an abstract is the content itself, never prose about a figure)
  const proseCut = told.prose && !(content != null && content >= 0.5) && !(kind === "document" && (!!draw.crumbs || draw.heading === 1)) ? 0.4 : 1;
  // (a part of the model's view says that share of what the whole says: its question answered in part)
  const share = scopeOf(def)?.share;
  // (its share not known: one of the n parts the drawing was cut into says a part of it, never the whole again)
  const cutInto = typeof draw.part === "number" && typeof draw.parts === "number" && draw.parts > 1 ? 1 / draw.parts : 1;
  const partCut = typeof share === "number" && share > 0 && share < 1 ? share : cutInto;
  const importance = imp0 * (0.35 + 0.65 * told.info) * proseCut * partCut * contentGain;
  const why = [why0, told.said, proseCut < 1 ? "prose with no figure: words alone go unread" : "",
    content != null ? `${Math.round(100 * content)}% what the item says (×${contentGain.toFixed(1)})` : "",
    partCut < 1 ? `about ${Math.round(100 * partCut)}% of its view's parts` : ""].filter(Boolean).join("; ");
  return {
    id: String(def.id), title: String(def.title || def.id), kind, group: group.id, repeated: group.repeated, folded: group.folded, yaml,
    nodes: countOf((result as { nodes?: unknown } | undefined)?.nodes),
    rows: rows.length, columns: cols.length, lanes, series, text: textLen, tiles: kind === "stat" ? Math.max(rows.length, series) : 0, silent,
    origin, view: typeof (def as { solverView?: unknown }).solverView === "string" ? String((def as { solverView?: unknown }).solverView) : viewOf(text, kind, entity),
    // (a panel of several queries is probed by its first alone: never judged empty from it; a panel whose empty words
    // are its question's answer, `none_is_answer`, says "none" as its answer: information, never nothing to draw)
    // (a process map with no move in the window draws its known moves, from all its record, faint: something to draw)
    // (an answer of a shape its component cannot draw, a diagram of a series, is not empty: the panel says what it
    // needs, a fault its author must see)
    empty: !noneSaid && !(kind === "diagram" && !!result && !result.error && !!notADiagram(def.query, [result as { shape?: unknown }])) && ((!Array.isArray(def.query) && !silent && !!result && !result.error && !rows.length && !series && !countOf((result as { nodes?: unknown }).nodes) && !countOf((result as { events?: unknown }).events) && !countOf((result as { known?: unknown }).known) && kind !== "document")
      || (!silent && told.info === 0)),
    ...(noneSaid ? { none: true } : {}),
    info: told.info, ...(told.said ? { infoSaid: told.said } : {}), ...(content != null ? { content } : {}), ...(told.prose ? { prose: true } : {}),
    // (the page's head: a document with crumbs or the page's top heading, or the page's query bar, pinned first, full
    // width, never folded)
    head: (kind === "document" && (!!draw.crumbs || draw.heading === top)) || ["page-query"].includes(kind),
    // (the page's query bar: first of the heads, above the page's summary document: the page's query is first on every
    // page, lib/pageQuery.ts)
    ...(kind === "page-query" ? { query: true } : {}),
    ...((def as { solverLead?: unknown }).solverLead ? { lead: true } : {}), splits, emits, accepts, importance, why, sig: (text ? text.replace(/\s+/g, " ").trim() : `${kind}:${def.id}`) + (typeof draw.part === "number" ? ` #part ${draw.part}` : ""),
    ...queriesOf(def.query), ...elementsOf(kind, result),
    prefer: typeof def.size === "string" ? SPAN_OF[def.size] : undefined, laned: !!laneCol && lanes >= 2,
    ...offWords(rows, draw.columns),
    // (one figure in parts: the panels of a titled row whose queries differ only in what they show)
    ...(group.id && text && /\|\s*show\s/.test(text) ? { family: `${group.id}|${splitPipes(text).map((x) => x.trim()).filter((x) => !/^show\b/.test(x)).join(" | ")}` } : {}),
    ...(VOCAB_KINDS.has(kind) ? vocabOf((kind === "graph" ? "diagram" : kind) as Kind, def, result) : {}),
    ...(VOCAB_KINDS.has(kind) ? echarsOf(kind, draw as Record<string, any>, result) : {}),
    ...((scopeOf(def) ?? wholeOf(def, result)) ? { scope: (scopeOf(def) ?? wholeOf(def, result))! } : {}),
  };
}

/** Its answer's element characteristics (lib/layout/elements/chars.ts), never failing the facts: an answer of a shape
 *  it does not read gives none. */
function echarsOf(kind: string, draw: Record<string, any>, result: Result | undefined): { echars?: ReturnType<typeof elementCharsOf> } {
  try { return { echars: elementCharsOf(kind, draw, result) }; } catch { return {}; }
}

/** Every model query a panel asks: one, or a list's (a stat of several groups). */
function queriesOf(q: unknown): { queries?: string[] } {
  const one = modelText(q);
  if (one) return { queries: [one.replace(/\s+/g, " ").trim()] };
  if (!Array.isArray(q)) return {};
  const all = q.map(modelText).filter((x): x is string => !!x).map((x) => x.replace(/\s+/g, " ").trim());
  return all.length ? { queries: all } : {};
}

/** The elements a drawing draws: its nodes' ids (a list of nodes, or a table of columns with `id`), sorted. */
function elementsOf(kind: string, result: unknown): { elements?: string[] } {
  if (kind !== "diagram" && kind !== "graph") return {};
  const ns = (result as { nodes?: unknown } | undefined)?.nodes;
  const ids = Array.isArray(ns) ? ns.map((n) => (n && typeof n === "object" ? (n as { id?: unknown }).id : n))
    : ns && typeof ns === "object" && Array.isArray((ns as { id?: unknown }).id) ? (ns as { id: unknown[] }).id : [];
  const out = [...new Set(ids.filter((x) => x != null && x !== "").map(String))].sort();
  return out.length ? { elements: out } : {};
}

/** The cells its answer's rows have the page draw in red: a column drawn with `off: <field>` says its cell in red where
 *  the row's field is true (components/general.tsx `Cell`, `.cell-off`; invariant 13), counted over its rows. What a
 *  reader looks for at a glance (M3 find-off). A word alone ("off", "stuck") in a cell is drawn in ink like any other
 *  (`Cell` gives it no state class), so it is not counted; nothing in a table is drawn amber, so `warn` stays unset
 *  here. A fact of the answer at load, bucketed like the rest by nothing finer than a count. */
export function offWords(rows: Record<string, unknown>[], columns?: unknown): { off?: number; warn?: number } {
  const flags = (Array.isArray(columns) ? columns : [])
    .map((c) => (c && typeof c === "object" ? (c as { off?: unknown }).off : undefined))
    .filter((f): f is string => typeof f === "string" && f !== "");
  let off = 0;
  for (const r of rows) for (const f of flags) if (r[f]) off++;
  return off ? { off } : {};
}

/** The scope a panel's definition carries (`solverScope`: a candidate's, or a drawing's segment's), when it is one. */
function scopeOf(def: Def): Scope | null {
  const s = (def as { solverScope?: unknown }).solverScope as Partial<Scope> | undefined;
  if (!s || typeof s.id !== "string" || !Array.isArray(s.elements)) return null;
  return { id: s.id, view: String(s.view || ""), elements: s.elements.map(String), parts: Array.isArray(s.parts) ? s.parts.map(String) : [],
    ...(typeof s.share === "number" ? { share: s.share } : {}) };
}

/** A whole drawing's scope (none given): every part of its view, from its answer's scope graph (modelquery/scopes.py),
 *  so it is known to be about each of them; none when the answer carries no scope graph or the drawing is cut. */
function wholeOf(def: Def, result: Result | undefined): Scope | null {
  const r = result as unknown as { shape?: string; scope_graph?: { scopes?: { scope: string; view: string; ids: string[]; parts: string[]; rest?: boolean }[] } } | undefined;
  const view = r?.shape;
  if (!r?.scope_graph?.scopes || !view || !["dynamics", "control", "process"].includes(view) || typeof (def.draw || {}).part === "number") return null;
  const mine = r.scope_graph.scopes.filter((s) => s.view === view);
  if (!mine.length) return null;
  return { id: `${view}:*`, view, elements: [...new Set(mine.flatMap((s) => s.ids))].sort(), parts: [...new Set(mine.flatMap((s) => s.parts))].sort() };
}

/** How many a field of an answer holds: a list its length, a table of columns (a graph's nodes, column by column) its
 *  longest column (a number is a count of something else, never the field's own: a process map's events read). */
export const countOf = (x: unknown): number => (Array.isArray(x) ? x.length
  : x && typeof x === "object" ? (Array.isArray((x as { id?: unknown }).id) ? ((x as { id: unknown[] }).id.length)
    : Math.max(0, ...Object.entries(x as Record<string, unknown>).filter(([k]) => k !== "fields").map(([, v]) => (Array.isArray(v) ? v.length : 0)))) : 0);

const blank = (v: unknown) => v == null || v === "" || (Array.isArray(v) && !v.length);
/** A series' numbers (its values, or its points' second element), the nulls left out. */
const numbersOf = (s: Record<string, unknown>): number[] => {
  const vs = (Array.isArray(s.values) ? s.values : Array.isArray(s.points) ? (s.points as unknown[]).map((p) => (Array.isArray(p) ? p[1] : p)) : []) as unknown[];
  return vs.filter((v) => v != null && v !== "" && Number.isFinite(Number(v))).map(Number);
};

/** How much a panel's answer says, 0 to 1, and what lowered it (the owner, 2026-12-06: an empty state is "the opposite of
 *  information"; a sparkline that may be flat only because it is cut off is not trusted; parts wired to nothing are
 *  not information). 0: nothing to draw (the panel is left off the page). Measured on the answer at load, never on its
 *  title or kind:
 *  - a table: the share of its shown cells that hold something (every shown cell blank: nothing; a quiet table's "–");
 *  - a time chart: its series with a reading (none: nothing), a flat series (one value all the window) a third;
 *  - a stat that hides its zeros: every value zero or none is nothing;
 *  - a drawing: its parts that are wired to something (a cloud, a collector, a box alone say nothing of how it works);
 *  - a document: prose (sentences, no number, no fields) is said as such: words alone, read only with a reason. */
export function informationOf(def: Def, kind: string, result: Result | undefined, rows: Record<string, unknown>[], cols: string[]): { info: number; said: string; prose: boolean } {
  const none = { info: 1, said: "", prose: false };
  if (!result || result.error || Array.isArray(def.query)) return none;     // (asked several, or not answered: not judged)
  const draw = kind === "document" ? docDraw((def.draw || {}) as Record<string, any>, result) : (def.draw || {}) as Record<string, any>;
  if (kind === "table" || kind === "bars") {
    if (!rows.length) return none;
    const named = (Array.isArray(draw.columns) ? draw.columns : []).map((c: unknown) => (c && typeof c === "object" ? String((c as { name?: unknown }).name ?? "") : String(c)))
      .filter((c: string) => c && c !== "...");
    const shown = (named.length ? named : cols.filter((c) => c !== "id"));
    if (!shown.length) return none;
    let filled = 0;
    for (const r of rows) for (const c of shown) if (!blank(r[c])) filled++;
    if (!filled) return { info: 0, said: "every cell it shows is blank", prose: false };
    const share = filled / (rows.length * shown.length);
    return share >= 0.5 ? none : { info: 0.4 + share, said: `${Math.round(100 * (1 - share))}% of its cells blank`, prose: false };
  }
  if (kind === "time-chart") {
    const ss = (Array.isArray(result.series) ? result.series : []) as unknown as Record<string, unknown>[];
    if (!ss.length) return none;
    const nums = ss.map(numbersOf);
    const read = nums.filter((n) => n.length);
    if (!read.length) return { info: 0, said: "no reading in the window", prose: false };
    // (a count of rows zero in every bucket counted nothing: none of its rows in the window; characteristics.py)
    if (ss.every((s, i) => String(s.kind ?? s.role ?? "") === "count" && nums[i].length > 0 && nums[i].every((x) => x === 0)))
      return { info: 0, said: "nothing counted in the window", prose: false };
    const moving = read.filter((n) => Math.max(...n) - Math.min(...n) > 1e-12).length;
    if (moving) return none;
    return { info: 0.35, said: read.length > 1 ? `its ${read.length} series flat all the window` : "a flat line all the window", prose: false };
  }
  if (kind === "stat" && draw.hide_zero) {
    if (!rows.length) return none;
    const v = String(draw.value || "");
    const vals = rows.map((r) => (v ? r[v] : Object.values(r).find((x) => typeof x === "number")));
    if (vals.every((x) => blank(x) || Number(x) === 0)) return { info: 0, said: "every number zero, and it hides its zeros", prose: false };
    return none;
  }
  if (kind === "diagram" || kind === "graph") {
    const n0 = (result as { nodes?: unknown }).nodes, e0 = (result as { edges?: unknown }).edges;
    const ns = (Array.isArray(n0) ? n0 : []) as Record<string, unknown>[];
    const es = (Array.isArray(e0) ? e0 : []) as Record<string, unknown>[];
    if (!ns.length) return none;
    const wired = new Set<string>();
    for (const e of es) { wired.add(String(e.source ?? e.from)); wired.add(String(e.target ?? e.to)); }
    const alone = ns.filter((n) => !wired.has(String(n.id)));
    if (!alone.length) return none;
    const share = alone.length / ns.length;
    if (share >= 1) return { info: 0.15, said: "none of its parts is wired to another", prose: false };
    return { info: Math.max(0.3, 1 - 0.8 * share), said: `${alone.length} of its ${ns.length} parts wired to nothing`, prose: false };
  }
  if (kind === "document") {
    const f = String(draw.format || "markdown");
    // (fields every one of which is blank: "root –, who acts –, how –" says nothing; a page's head never judged so)
    if (f === "fields" && rows.length && !draw.crumbs && draw.heading !== 1) {
      const named = (Array.isArray(draw.columns) ? draw.columns : []).map((c: unknown) => (c && typeof c === "object" ? String((c as { name?: unknown }).name ?? "") : String(c))).filter(Boolean);
      // (its heading shows fields too: `name:` a column, `kind:` words with {column}s in them, as a part's head
      // "Valve, {rung}" over its name)
      const headed = [typeof draw.name === "string" ? draw.name : "",
        ...[...String(draw.kind ?? "").matchAll(/\{([^}]+)\}/g)].map((m) => m[1])].filter(Boolean);
      const shown = [...(named.length ? named : cols.filter((c) => c !== "id")), ...headed];
      if (shown.length && rows.every((r) => shown.every((c: string) => blank(r[c])))) return { info: 0, said: "every field it shows is blank", prose: false };
      return none;
    }
    if (f !== "markdown" && f !== "text") return none;
    const text = rows.map((r) => String(r[String(draw.column || cols[0] || "")] ?? "")).join(" ");
    const sentences = (text.match(/[.!?](\s|$)/g) || []).length;
    const numbers = (text.match(/\d/g) || []).length;
    return sentences >= 1 && numbers < 3 && text.length > 80 ? { info: 1, said: "", prose: true } : none;
  }
  return none;
}

/** The vocabulary's description of a panel and its answer's shape: the page's copy of ergostat/layout/critic.py
 *  `stats_of`, so the solver and `check --layout` size a panel alike. (No gesture here: the solver gives each panel its
 *  writes when it chooses the query hierarchy.) */
export function vocabOf(kind: Kind, def: Def, result: Result | undefined): { cfg: PanelCfg; stats: Stats } {
  const d = (def.draw || {}) as Record<string, any>;
  const ok = result && !result.error ? [result] : [];
  const series = ok.reduce((a, r) => a + (Array.isArray(r.series) ? r.series.length : 0), 0);
  const cfg: PanelCfg = { title: String(def.title || def.id || ""), size: typeof def.size === "string" ? def.size : "m",
    fit: !!def.fit || kind === "stat" || kind === "time-chart", tall: !!def.tall, note_lines: def.says ? 1 : 0,   // (its caption: `says:` drawn under it; a note is not drawn)
    says: !!def.says, legend: d.legend, mode: d.mode, limits: d.limits, shared: def.axis === "share",
    lane: d.lane != null, spark: !!d.spark, of: !!d.of,
    label: d.label != null || (kind === "stat" && series > 0) };
  // (its words, for the data-ink: a note's characters, a `says:` template's own and its fields at about 4 each)
  const says = saysOf(def.says);
  if (says) { const t = templateChars(says.text[0]); cfg.note_data = 4 * t.fields; cfg.note_chars = t.fixed + cfg.note_data; }
  else if (typeof def.note === "string" && def.note) cfg.note_chars = def.note.length;
  if (typeof d.empty === "string" && d.empty) cfg.empty_chars = d.empty.length;
  const { cols, rows } = rowsOfResult(result);
  if (kind === "table") {
    let named: { name: string; format?: string; title?: string }[] = (Array.isArray(d.columns) ? d.columns : [])
      .map((c: unknown) => (c && typeof c === "object" ? c as { name: string } : { name: String(c) })).filter((c: { name: string }) => c.name !== "...");
    // (no columns said: the answer's, its id too when it is the row's own name, drawn first as a link)
    if (!named.length) named = cols.filter((c) => c !== "id" || cols.length > 1 && cols[0] === "id").map((c) => ({ name: c }));
    // (a cell's words: a link pair's its text, never its object)
    const said = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v) && "text" in (v as object) ? String((v as { text?: unknown }).text ?? "") : String(v ?? ""));
    const width = (c: { name: string; title?: string }) => {
      const vals = rows.slice(0, 200).map((r) => said(r[c.name]).length).sort((a, b) => a - b);
      const p90 = vals.length ? vals[Math.floor(0.9 * (vals.length - 1))] : 6;
      return Math.max(String(c.title ?? c.name).length, cols.includes(c.name) ? p90 : 6);
    };
    // (one column is cut short with an ellipsis, its flex: the one of the longest words unless said; the rest are
    // drawn whole, no column wrapping: Design Bible C1)
    const ws = named.map(width);
    const flexAt = typeof d.flex === "string" ? named.findIndex((c) => c.name === d.flex) : d.flex === "none" ? -1 : ws.indexOf(Math.max(...ws));
    cfg.columns = named.map((c, i): Column => ({ name: c.name, chars: Math.min(i === flexAt ? 40 : 120, ws[i]), format: c.format, title: c.title }));
    // (a paged table draws a page of its rows at once, the rest a page away: those are the rows it is drawn with)
    const paged = typeof d.page === "number" && d.page > 0 ? d.page : Infinity;
    return { cfg, stats: { rows: Math.min(rows.length || series, paged), columns: named.length } };
  }
  if (kind === "stat") {
    const tiles = series || rows.length;
    cfg.label = cfg.label || series > 0 || !!d.count;
    return { cfg, stats: { tiles: Math.max(1, d.count ? 1 : tiles) } };
  }
  if (kind === "time-chart") {
    type S = { kind?: string; unit?: string; values?: unknown[] };
    const all = ok.flatMap((r) => (Array.isArray(r.series) ? r.series : [])) as S[];
    // (a pane with no reading in the window is not drawn: TimeChartView; its series counted only when some are read)
    const read = all.filter((s) => (s.values || []).some((v) => v != null && v !== "" && Number.isFinite(Number(v))));
    const ss = read.length ? read : all;
    const key = (s: S, i: number) => (d.split === "series" ? String(i) : `${s.kind}|${s.unit ?? ""}`);   // (one unit a pane: lib/timechart panes)
    return { cfg, stats: { series: Math.max(1, series), panes: Math.max(1, new Set(ss.map(key)).size) } };
  }
  if (kind === "document") { const dd = docDraw(d, result); return { cfg: { ...cfg, ...documentCfg(dd) }, stats: documentStats(dd, cols, rows, (result as { columns?: ShapeMeta[] } | undefined)?.columns) }; }
  if (kind === "diagram") {
    const nodes = ok.slice(0, 1).reduce((a, r) => a + (Array.isArray((r as { nodes?: unknown[] }).nodes) ? (r as unknown as { nodes: unknown[] }).nodes.length : 0), 0);
    const lay = ok.length ? layeredOf(ok[0]) : null;
    // (its drawing laid out and measured before the page is, when it was: components/diagram/drawnSize.ts)
    const z = (ok[0] as { drawn?: { w: number; h: number; rw: number; rh: number } } | undefined)?.drawn;
    return { cfg, stats: { nodes, ...(lay || {}), ...(z ? { drawn_w: z.w, drawn_h: z.h, reduced_w: z.rw, reduced_h: z.rh } : {}) } };
  }
  if (kind === "log") {
    const all = ok.flatMap((r) => (Array.isArray((r as { events?: unknown[] }).events) ? (r as unknown as { events: Record<string, unknown>[] }).events : []));
    const h = historyOf(!!d.changes, all);
    return { cfg: { ...cfg, compact: !!d.compact, changes: h.history, page: typeof d.page === "number" ? d.page : undefined },
      stats: { rows: all.length || rows.length, ...(h.history ? { change_lines: h.lines } : {}) } };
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

/** Whether a log with `changes` draws as an item's history (general.tsx LogBody: a work log, or one item's events
 *  some of which moved it or changed its fields; several items' events stay the table), and its change lines
 *  (characteristics.py `history`, critic.py stats_of). */
export function historyOf(changes: boolean, evs: Record<string, unknown>[]): { history: boolean; lines: number } {
  const work = evs.some((e) => !!e.row);
  const one = new Set(evs.map((e) => e.item)).size <= 1;
  const history = changes && (work || (one && evs.some((e) => "changes" in e || "move" in e)));
  return { history, lines: history ? evs.reduce((a, e) => a + (Array.isArray(e.changes) ? e.changes.length : 0), 0) : 0 };
}

/** A document's options with its format: the one its draw names, else its answer's own (a definition is YAML, a log
 *  its tail), as the page draws it (critic.py doc_draw; panels/kinds/general.tsx). */
export function docDraw(d: Record<string, any>, result: Result | undefined): Record<string, any> {
  const own = result && typeof (result as { format?: unknown }).format === "string" ? String((result as { format?: unknown }).format) : "";
  return d.format || !own ? d : { ...d, format: own };
}

/** A document's options as the vocabulary reads them (critic.py document_cfg): its format (fields, a row of fields,
 *  text, code), whether it is a page's head, the lines it is cut to. */
export function documentCfg(d: Record<string, any>): PanelCfg {
  const f = String(d.format || "markdown");
  const format = f === "fields" ? (d.layout === "row" ? "row" : d.arrange === "shape" ? "shape" : "fields")
    : f === "yaml" || f === "log-tail" || f === "code" ? "code" : "text";
  return { format, head: !!(d.crumbs || d.heading), ...(typeof d.lines === "number" ? { lines: d.lines } : {}) };
}

/** What a document says, as the vocabulary reads it (critic.py document_stats): its fields, their characters, its
 *  labels' longest, its text's lines. */
export function documentStats(d: Record<string, any>, cols: string[], rows: Record<string, unknown>[], meta?: ShapeMeta[]): Stats {
  const r = rows[0] || {};
  const named = Array.isArray(d.columns) ? d.columns.map((c: unknown) => (c && typeof c === "object" ? String((c as { name?: unknown }).name ?? "") : String(c))) : [];
  const f = String(d.format || "markdown");
  // (arranged by its values' shapes: what the page draws, lib/fieldShape.ts, sized as drawn)
  if (f === "fields" && d.arrange === "shape" && d.layout !== "row") {
    const shown = named.length ? named : cols;
    const a = arrange(r, shown.filter((c: string) => c in r), meta || []);
    const st = arrangedStats(a, r);
    return { chars: st.chars, lede: st.lede, rows: st.rows, pairs: st.pairs, heads: st.heads,
      label_chars: Math.max(1, ...shown.map((c: string) => c.length)) };
  }
  if (f === "fields") {
    const shown = named.length ? named : cols;
    const chars = shown.reduce((a: number, c: string) => a + String(r[c] ?? "").length, 0);
    return { fields: shown.length, chars, label_chars: Math.max(1, ...shown.map((c: string) => c.length)) };
  }
  const text = String(r[String(d.column || cols[0] || "")] ?? "");
  return { chars: text.length, lines: text.split("\n").length };
}

/** A panel's content share (0 to 1): 1 for a query showing an item's content (`show its content`: modelquery/content.py
 *  says which fields are content); null when not known. */
export function contentShareOf(_def: Def, text?: string | null): number | null {
  if (text && /\bshow\s+([^|]*,\s*)?its content\b/.test(text)) return 1;
  return null;
}

/** A panel's importance (no page here says its questions: these are the guide's rules of thumb, by what it is). */
function importanceOf(def: Def, kind: string, cols: string[], rows: number, entity: string, folded: boolean, loop = false, offGoal = false): { importance: number; why: string } {
  const draw = def.draw || {};
  let x: [number, string];
  const said = (def as { solverImportance?: unknown }).solverImportance;
  if (typeof said === "number") x = [said, "as its question says (what the page is for)"];
  else if (kind === "document" && (draw.crumbs || draw.heading === 1)) x = [3, "the page's head"];
  else if (kind === "decisions") x = [3, "decisions"];
  else if (kind === "document" && def.quiet && /\|\s*say\s/.test(modelText(def.query) || "")) x = [2.6, "says something is off, when it speaks"];
  else if (kind === "stat") x = [2.2, "numbers at a glance"];
  else if (kind === "table" && entity === "goals" && cols.includes("state")) x = offGoal ? [2.6, "goals, one of them not met"] : [1.6, "goals and their states, every one met"];
  // (a feedback loop drawn whole, its comparator and its return path: the control system's own figure; the owner,
  // 2026-12-06: "a very simple and readable diagram, it's good")
  // (invariant 9: the diagram is primary)
  else if (kind === "diagram" && loop) x = [2.4, "a feedback loop, drawn"];
  else if (kind === "diagram") x = [1.8, "a figure of the model"];
  else if (kind === "spans") x = [1.5, "a life over time"];
  else if (kind === "time-chart") x = [1.3, "readings over time"];
  else if (kind === "document") x = [def.quiet ? 1.4 : 1.8, "what it is, in words"];
  // (a table whose rows name parts of the model, each a link: what the owner first learns the model's names from (the
  // owner, 2026-12-06, of What consumed the most: "now I have a hook"))
  else if (kind === "table" && rows > 0 && Array.isArray(draw.columns) && draw.columns.some((c: unknown) => !!c && typeof c === "object" && (c as { format?: string }).format === "link"))
    x = draw.columns.some((c: unknown) => !!c && typeof c === "object" && ["bar", "number"].includes(String((c as { format?: string }).format)))
      ? [1.8, "a table naming parts of the model, each a link, with a measure of each"] : [1.3, "a table naming parts of the model, each a link"];
  else if (kind === "table") x = [rows > 0 ? 1.0 : 0.6, rows > 0 ? "a table" : "an empty table"];
  else if (kind === "bars") x = [1.0, "bars"];
  else x = [0.8, kind];
  if (folded) x = [x[0] * 0.3, `${x[1]}, in a folded row`];
  // (the items of ergostat's own materializations after the world's: a slice's tickets before its modelling requests;
  // a PLACEHOLDER rule of thumb, as the rest here)
  if (/\bmaterialization ergostat\./.test(modelText(def.query) || "") && /\|\s*items\b/.test(modelText(def.query) || "")) x = [x[0] * 0.8, `${x[1]}, ergostat's own items`];
  return { importance: x[0], why: x[1] };
}
