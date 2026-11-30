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

/** A panel's `$WORD`s filled in from the address's words (`bind`), as the page draws it (a model query's text keeps
 *  its own: they are its variables, bound by the server from the words beside it). */
export function filled(d: PanelDef, bind: Record<string, string> = {}): PanelDef {
  const fill = (v: unknown) => (typeof v === "string" && v.startsWith("$") && bind[v.slice(1)] != null ? bind[v.slice(1)] : v);
  const words = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v)   // a query's params: {projection: $projection}
    ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, fill(x)])   // (a word the page has not: none, null)
      .filter(([, x]) => !(typeof x === "string" && x.startsWith("$")))) : v);
  const entry = (e: unknown) => (e && typeof e === "object" && !Array.isArray(e)   // (a query's words: in each entry)
    ? Object.fromEntries(Object.entries(e).map(([k, v]) => [k, ["model", "sql", "promql", "events", "text"].includes(k) ? v
      : k === "params" ? words(v) : fill(v)])) : e);
  return Object.fromEntries(Object.entries(d).map(([k, v]) => [k, k === "query" || k === "queries" ? (Array.isArray(v) ? v.map(entry) : entry(v)) : fill(v)])) as PanelDef;
}

export function normalizeDashboard(d: any): DashboardDef {
  return { title: d?.title || "", description: d?.description, since: d?.since ?? d?.window ?? null,
    panels: (Array.isArray(d?.panels) ? d.panels : []).map(normalizePanel),
    ...(d?.name ? { name: d.name } : {}), ...(d?.nav != null ? { nav: d.nav } : {}), ...(d?.page ? { page: d.page } : {}),
    ...(d?.variables && typeof d.variables === "object" && Object.keys(d.variables).length ? { variables: d.variables } : {}) };
}
