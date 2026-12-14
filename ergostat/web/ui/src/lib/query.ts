import { FAMILY } from "./forms";

/* What a dashboard asks the server (/api/query): every panel's queries in one request, an identical query asked once,
   each answer mapped back to its panel (panels.js queryPanels). Pure: no React, no DOM. */

export type Query = Record<string, any> & { id?: string; source: string; label?: string; hidden?: boolean; text?: string };

export interface Panel {
  id: string;
  title: string;
  note?: string;
  form: string;
  size?: "s" | "m" | "l" | "full";
  tall?: boolean;
  /** as tall as what it shows (components/panels: PanelDef.fit) */
  fit?: boolean;
  queries: Query[];
  display?: Record<string, any>;
  options?: Record<string, any>;
  layout?: { x: number; y: number; w: number; h: number };
  /** a diagram panel's (form "diagram", no queries): which view, of which system, item or materialization */
  diagram?: { view?: "dynamics" | "blocks" | "process"; system?: string; item?: string; materialization?: string };
  /** a drag across its time axis sets the page's window (B4: the panel's `on: {drag: window}`) */
  brush?: boolean;
  /** its time hovered is shown on every panel of the dashboard sharing its axis (B5: `axis: share`) */
  share?: boolean;
}

export interface Dashboard {
  title: string;
  since: string | null;
  panels: Panel[];
  rows?: any[];
  vars?: Record<string, any>;
}

export interface SeriesOut { name: string; values: (number | null)[]; labels?: Record<string, string> }
export interface Result {
  id: string;
  times?: number[];
  series?: SeriesOut[];
  step?: number;
  unit?: string;
  shape?: string;
  error?: string;
  error_kind?: string;
  /** a table's columns, in order, each typed (the Design Bible S2) */
  columns?: { name: string; type: "text" | "number" }[];
  rows?: unknown[][];
  meta?: any;
  [k: string]: any;
}
export interface Answer { now: number; since: number; until: number; step: number; results: Result[] }

/** The form a query is sent in: base64url of its JSON (as the server's q= reads it). */
export function encodeQuery(obj: unknown): string {
  const bytes = new TextEncoder().encode(JSON.stringify(obj));
  let text = "";
  for (const b of bytes) text += String.fromCharCode(b);
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** The old forms a stored dashboard may still name, read as the form and options they mean (panels.js normalizeForm). */
export function normalizeForm(p: Panel): { form: string; options: Record<string, any> } {
  const o = { ...(p.options || {}) };
  switch (p.form) {
    case "area": return { form: "line", options: { fill: "area", ...o } };
    case "stacked": return { form: "line", options: { fill: "area", stack: "stacked", ...o } };
    case "step": return { form: "line", options: { style: "step-after", ...o } };
    case "bars": return { form: "bar", options: { stack: "stacked", ...o } };
    case "hbar": return { form: "bar", options: { orientation: "horizontal", ...o } };
    default: return { form: p.form || "line", options: o };
  }
}

const plain = ({ id: _i, label: _l, hidden: _h, ...rest }: Query) => rest;
const isRef = (r: unknown): r is string | number => (typeof r === "string" || typeof r === "number") && r !== "";

/** A query as it is sent (spec/dashboards.py `sent`): its own words left out, and another query it names by id as its
 *  X (`x.query`), its input or its output written in its place (one level; one that leads nowhere is sent as named,
 *  for the server to refuse), so the batch's own ids never reach the server. A hidden query used so is still sent. */
export function resolved(q: Query, all: Query[]): Query {
  const by = new Map(all.map((x, n) => [String(x.id ?? n), x]));
  const rest: Query = plain(q) as Query;
  const inner = (r: unknown) => (isRef(r) && by.has(String(r)) && by.get(String(r)) !== q ? plain(by.get(String(r))!) : r);
  if (rest.x && typeof rest.x === "object" && isRef(rest.x.query)) rest.x = { ...rest.x, query: inner(rest.x.query) };
  for (const side of ["input", "output"]) if (isRef(rest[side])) rest[side] = inner(rest[side]);
  return rest;
}

/** Every panel's shown queries, each identical query once: what to send, and which sent id each panel's query reads.
 *  Each is first changed as its panel's family asks (lib/forms.ts `ask`: a candlestick asks for ohlc). */
export function plan(panels: Panel[]): { queries: Query[]; wanted: { panel: string; id: string; as: string }[] } {
  const asked = new Map<string, Query>();
  const wanted: { panel: string; id: string; as: string }[] = [];
  for (const p of panels) {
    const { form, options } = normalizeForm(p);
    const ask = FAMILY[form]?.ask;
    (p.queries || []).forEach((q, n) => {
      if (q.hidden) return;
      let rest: Query = resolved(q, p.queries || []);
      if (ask) rest = ask(rest, options);
      const shape = JSON.stringify(rest);
      if (!asked.has(shape)) asked.set(shape, { ...rest, id: `q${asked.size}` });
      wanted.push({ panel: p.id, id: q.id ?? String(n), as: asked.get(shape)!.id! });
    });
  }
  return { queries: [...asked.values()], wanted };
}

/** The answer split back into each panel's results, labelled as its queries are. */
export function split(panels: Panel[], answer: Answer | undefined, wanted: { panel: string; id: string; as: string }[]): Map<string, Result[]> {
  const out = new Map<string, Result[]>(panels.map((p) => [p.id, []]));
  if (!answer) return out;
  const byId = new Map((answer.results || []).map((r) => [r.id, r]));
  for (const w of wanted) {
    const r = byId.get(w.as);
    out.get(w.panel)?.push(r ? { ...r, id: w.id } : { id: w.id, error: "the answer left this query out" });
  }
  return out;
}

/** A labelled query's one series goes by its label alone ("completions", not "completions: entries"). */
export function named(p: Panel, results: Result[]): Result[] {
  const label = new Map((p.queries || []).filter((q) => q.label).map((q, n) => [String(q.id ?? n), q.label!]));
  return results.map((r) => (label.has(String(r.id)) && r.series?.length === 1 ? { ...r, series: [{ ...r.series[0], name: label.get(String(r.id))! }] } : r));
}

/** Each value as the mean of it and the n-1 before it (a stat's `recent`). */
export function recent(values: (number | null)[], n: number): (number | null)[] {
  return values.map((_, i) => {
    let sum = 0, weight = 0;
    for (let k = Math.max(0, i - n + 1); k <= i; k++) if (values[k] != null) { sum += values[k]!; weight++; }
    return weight ? sum / weight : null;
  });
}
