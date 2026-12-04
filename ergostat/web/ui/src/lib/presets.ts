import { useEffect, useState } from "react";
import { apiGet } from "./api";
import type { Query } from "./query";

/* The presets (ergostat/web/presets.yaml, served at GET /api/presets; the Design Bible 4.3, 5.1): named configurations
   of a component, its query in SQL or PromQL text with the page's words it is asked with, and its options. A panel
   names one as its query ({preset: NAME}, the page's words it takes read from the page); `expand` writes it out as the queries it asks,
   as the server's query/presets.py does for `ergostat check`. Pure but for the one fetch, kept for the page's life:
   presets ship with ergostat and do not change while it runs. */

/** The page's words a query is asked with (query/parse.py PARAMS): SQL binds each as :name, never as text. */
export const PARAMS = ["system", "projection", "item", "agent", "goal", "session", "field", "state", "n", "offset", "q", "sort", "finished", "slice"] as const;

export interface Preset {
  about: string;
  panel: string;
  params: string[];
  title: string;
  note: string;
  query: { id: string; source: string; text: string }[];
  draw: Record<string, any>;
  form?: string;
  options?: Record<string, any>;
}
export type Presets = Record<string, Preset>;

/** One entry of a panel's `query:`: text in a source's language, a preset, or a source query as sent. */
export type Entry = Record<string, any> & { id?: string; model?: string; sql?: string; promql?: string; preset?: string };

let asked: Promise<Presets> | null = null;
let known: Presets | null = null;

/** Every preset, asked once. */
export function loadPresets(): Promise<Presets> {
  asked ??= apiGet<Presets>("presets", {}).then((p) => (known = p)).catch((e) => { asked = null; throw e; });
  return asked;
}

/** The presets, once they have come (null until then, and while they cannot be read). */
export function usePresets(): Presets | null {
  const [got, setGot] = useState<Presets | null>(known);
  useEffect(() => {
    if (got) return;
    let live = true;
    loadPresets().then((p) => live && setGot(p)).catch(() => undefined);
    return () => { live = false; };
  }, [got]);
  return got;
}

export const entries = (v: unknown): Entry[] => (Array.isArray(v) ? v : v && typeof v === "object" ? [v as Entry] : []);

/** The page's words an entry names, those still `$WORD` (no address gave them) left out: asked null. */
function words(e: Entry): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const k of PARAMS) if (e[k] != null) out[k] = e[k];
  Object.assign(out, e.params || {});
  for (const [k, v] of Object.entries(out)) if (typeof v === "string" && v.startsWith("$")) delete out[k];
  return out;
}

/** A panel's `query:` as the queries it asks, each `{id, source, text, params}`; a preset unknown: `error` says so. */
export function expand(v: unknown, presets: Presets): { queries: Query[]; error?: string } {
  const queries: Query[] = [];
  for (const [i, e] of entries(v).entries()) {
    if (e.preset != null) {
      const p = presets[e.preset];
      if (!p) return { queries, error: `${e.preset} is not a preset (known: ${Object.keys(presets).join(", ")})` };
      // (the words it takes: the page's words are sent with every preset, normalize.ts modelWords)
      const w = Object.fromEntries(Object.entries(words(e)).filter(([k]) => p.params.includes(k)));
      for (const q of p.query) queries.push({ ...q, params: w });
    } else if (e.model != null) {          // a model query (the fourth source): its words its variables; asked of a
      // projection's draft as tried while it is edited (`draft`: the try's id, bound, never text)
      // (`bare`: a section of a bare slice on the Query page, asked under its exploring bounds: story 11)
      queries.push({ id: String(e.id ?? i), source: "model", text: String(e.model), params: words(e),
        ...(e.draft ? { draft: String(e.draft) } : {}), ...(e.bare != null ? { bare: e.bare } : {}),
        // (a loop design at a step: its name and step, bound, never text: loopdesign/page.py)
        ...(e.design != null ? { design: String(e.design) } : {}), ...(e.version != null ? { version: String(e.version) } : {}),
        ...(e.move != null ? { move: String(e.move) } : {}) });
    } else if (e.sql != null || e.promql != null) {
      queries.push({ id: String(e.id ?? i), source: e.sql != null ? "sql" : "promql", text: String(e.sql ?? e.promql), params: words(e) });
    } else if (e.source) {
      const { preset: _p, ...rest } = e;
      queries.push({ ...rest, source: String(e.source), id: String(e.id ?? i), params: words(e) });
    } else return { queries, error: `query ${i + 1}: model:, sql:, promql: or preset:` };
  }
  return { queries };
}

/** The options the panel's presets give its component (a later one's over an earlier's): the panel's own go over them. */
export function drawOf(v: unknown, presets: Presets): Record<string, any> {
  return Object.assign({}, ...entries(v).map((e) => (e.preset && presets[e.preset]?.draw) || {}));
}

/** The first preset a panel's query names (its title, note and component), if any. */
export const presetOf = (v: unknown, presets: Presets | null): Preset | undefined =>
  presets ? entries(v).map((e) => (e.preset ? presets[e.preset] : undefined)).find(Boolean) : undefined;

/** A chart panel's `queries` with each entry naming a preset written out (one: under the entry's id; several: ID/PART),
 *  as the server's presets.charted. */
export function charted(qs: Query[], presets: Presets | null): Query[] {
  if (!presets || !qs.some((q) => q.preset != null)) return qs;
  return qs.flatMap((q, i) => {
    if (q.preset == null) return [q];
    const { label, hidden, ...e } = q as Entry;
    const got = expand([e], presets).queries;
    const own = String(q.id ?? i);
    return got.map((x) => ({ ...x, id: got.length === 1 ? own : `${own}/${x.id}`,
      ...(label != null ? { label } : {}), ...(hidden != null ? { hidden } : {}) }));
  });
}
