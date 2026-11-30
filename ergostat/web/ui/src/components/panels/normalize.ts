import { modelFromAddress } from "../diagram/model";
import type { DashboardDef, PanelDef } from "./types";

/* A panel as written anywhere, made one shape: a draft kept by an older page (a query panel with no `panel`, a
   diagram as `form: diagram` with `diagram: {view, system}`), or one the model declares (its size with -tall). */

export function normalizePanel(x: any, i = 0): PanelDef {
  const p: PanelDef = { ...x };
  if (!p.panel) {
    if (p.form === "diagram") {
      const d = p.diagram || {};
      p.panel = "diagram";
      const q = new URLSearchParams(Object.entries({ item: d.item, projection: d.projection }).filter(([, v]) => v) as [string, string][]);
      const view = d.view === "blocks" || d.view === "process" ? d.view : "dynamics";
      p.query = { model: modelFromAddress(view, q).text.replace(/\$item\b/, JSON.stringify(d.item || "")) };
      if (d.system) p.system = d.system;
      delete p.diagram; delete p.form; delete p.queries;
    } else p.panel = "query";
  }
  if (typeof p.size === "string" && p.size.endsWith("-tall")) { p.size = p.size.slice(0, -5) as PanelDef["size"]; p.tall = true; }
  if (!p.id) p.id = `p${i + 1}`;
  return p;
}

/** The page's own words (query/parse.py ADDRESS): a query's `:WORD` (SQL) or `$WORD` (a model or an event query)
 *  reads the page's word of that name itself, nothing written beside it. */
export const ADDRESS = ["system", "projection", "item", "agent", "goal", "session"];

/** A SQL text's code: its strings, quoted names and comments blanked (as datasources/_interpolate.py sql_code). */
export function sqlCode(text: string): string {
  return text.replace(/'(?:[^']|'')*'?|"(?:[^"]|"")*"?|`[^`]*`?|\[[^\]]*\]?|--[^\n]*|\/\*[\s\S]*?(?:\*\/|$)/g,
    (m) => m.replace(/[^\n]/g, " "));
}

/** The page's words a query's text names, each sent with it so the server binds it (never written into the text): a
 *  model query's `$WORD` and a SQL query's `:WORD` beside it (its params, query/parse.py PARAMS), an event query's
 *  `$WORD` under `params` (the `item:` and `system:` beside it narrow it, a different thing); a preset's, every word of
 *  the page's (lib/presets.ts `expand` keeps those it takes). A word the page has not is not sent, and the server says
 *  the query reads a word this page has not (SQL: unless it tests `:WORD is null`, all or one). */
export function modelWords(e: Record<string, unknown>, bind: Record<string, string>): Record<string, unknown> {
  const sql = typeof e.sql === "string" ? e.sql : e.source === "sql" && typeof e.text === "string" ? e.text : null;
  const text = typeof e.model === "string" ? e.model : typeof e.events === "string" ? e.events : sql;
  const more: Record<string, string> = {};
  if (e.preset != null) {
    for (const w of ADDRESS) if (bind[w] != null) more[w] = bind[w];
  } else if (text == null) return e;
  else if (sql != null) {
    for (const m of sqlCode(sql).matchAll(/(?<![:A-Za-z0-9_]):([A-Za-z_][A-Za-z0-9_]*)/g)) {
      if (ADDRESS.includes(m[1]) && bind[m[1]] != null) more[m[1]] = bind[m[1]];
    }
  } else {
    const name = typeof e.model === "string" ? /\$([A-Za-z_][A-Za-z0-9_-]*)/g : /\$([A-Za-z_][A-Za-z0-9_]*)/g;   // (each language's)
    for (const m of text.matchAll(name)) if (bind[m[1]] != null) more[m[1]] = bind[m[1]];
  }
  if (!Object.keys(more).length) return e;
  const own = e.params && typeof e.params === "object" ? (e.params as Record<string, unknown>) : {};
  return typeof e.events === "string" ? { ...e, params: { ...more, ...own } } : { ...more, ...e };
}

/** A panel's `$WORD`s filled in from the address's words (`bind`), as the page draws it (a model query's and an event
 *  query's text keep their own: the server binds each from the page's words it names, sent with it: `modelWords`). A repeat's query (`repeat: {by: QUERY}`) has its words filled as the panel's own query has. */
export function filled(d: PanelDef, bind: Record<string, string> = {}): PanelDef {
  const fill = (v: unknown) => (typeof v === "string" && v.startsWith("$") && bind[v.slice(1)] != null ? bind[v.slice(1)] : v);
  const words = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v)   // a query's params: {projection: $projection}
    ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, fill(x)])   // (a word the page has not: none, null)
      .filter(([, x]) => !(typeof x === "string" && x.startsWith("$")))) : v);
  const entry = (e: unknown) => (e && typeof e === "object" && !Array.isArray(e)   // (a query's words: in each entry)
    ? modelWords(Object.fromEntries(Object.entries(e).map(([k, v]) => [k, ["model", "sql", "promql", "events", "text"].includes(k) ? v
      : k === "params" ? words(v) : fill(v)])), bind) : e);
  const query = (v: unknown) => (Array.isArray(v) ? v.map(entry) : entry(v));
  const repeat = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v) && "by" in v
    ? { ...v, by: query((v as { by: unknown }).by) } : v);       // (row, or $VARIABLE: a name, never a word)
  const says = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v) && "query" in v
    ? { ...v, query: query((v as { query: unknown }).query) } : v);       // (`says:`: its own query's words)
  return Object.fromEntries(Object.entries(d).map(([k, v]) => [k, k === "query" || k === "queries" ? query(v)
    : k === "repeat" ? repeat(v) : k === "says" ? says(v) : fill(v)])) as PanelDef;
}

/* A dashboard's rows (`panels: - row: TITLE`, spec/dashboards.py ROW_KEYS): as written, a row holds its panels
   (`{row, repeat, collapsed, panels}`); on the page a dashboard's panels are one list, each row a mark in it
   (`{panel: "row", id, title, repeat, collapsed}`) and each of its panels after it, saying the row it is in (`inRow`:
   its id), so a panel or a row is moved, added and removed as one entry. Rows don't nest. `flatten` makes the page's
   list from either, `nest` writes it back as written. */

/** Whether an entry of the page's list is a row's mark. */
export const isRow = (d: PanelDef | undefined): boolean => d?.panel === "row";

/** A dashboard's panels as the page holds them: each row a mark, its panels after it (each `inRow` its id), every
 *  entry with its handle. A list already flat is kept as it is. */
export function flatten(list: unknown[]): PanelDef[] {
  const out: PanelDef[] = [];
  let rows = 0;
  const push = (x: any, inRow?: string) => {
    const p = normalizePanel(x, out.length);
    if (inRow) p.inRow = inRow; else delete p.inRow;
    out.push(p);
  };
  for (const x of list as any[]) {
    if (x && typeof x === "object" && "row" in x && !("panel" in x)) {
      rows++;
      let id = typeof x.id === "string" && x.id ? x.id : `row-${rows}`;
      while (out.some((y) => y.id === id)) id = `${id}-${rows}`;
      out.push({ panel: "row", id, title: String(x.row ?? ""), ...(x.repeat != null ? { repeat: x.repeat } : {}),
        ...(x.collapsed ? { collapsed: true } : {}) });
      for (const y of Array.isArray(x.panels) ? x.panels : []) push(y, id);
    } else push(x, x?.inRow);
  }
  return out;
}

/** The page's list written back as a dashboard declares it: each row `{row, repeat, collapsed, panels}` holding its
 *  panels, every other panel in its place. (`plain`: one entry as it is saved.) */
export function nest(list: PanelDef[], plain: (d: PanelDef) => PanelDef = (d) => d): unknown[] {
  const out: unknown[] = [];
  const rows = new Map<string, { panels: unknown[] }>();
  for (const d of list) {
    if (isRow(d)) {
      const r = { row: d.title || "", ...(d.repeat != null ? { repeat: d.repeat } : {}),
        ...(d.collapsed ? { collapsed: true } : {}), panels: [] as unknown[] };
      rows.set(d.id || "", r);
      out.push(r);
      continue;
    }
    const { inRow, ...p } = d;
    const r = inRow ? rows.get(inRow) : undefined;
    (r ? r.panels : out).push(plain(p as PanelDef));
  }
  return out;
}

export function normalizeDashboard(d: any): DashboardDef {
  return { title: d?.title || "", description: d?.description, since: d?.since ?? d?.window ?? null,
    panels: flatten(Array.isArray(d?.panels) ? d.panels : []),
    ...(d?.name ? { name: d.name } : {}), ...(d?.nav != null ? { nav: d.nav } : {}), ...(d?.page ? { page: d.page } : {}),
    ...(d?.variables && typeof d.variables === "object" && Object.keys(d.variables).length ? { variables: d.variables } : {}) };
}
