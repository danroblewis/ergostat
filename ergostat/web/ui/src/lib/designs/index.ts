import { filled, flatten } from "../../components/panels/normalize";
import type { DashboardDef, PanelDef } from "../../components/panels/types";
import type { PageDef, PageName } from "../pages";
import { CURRENT } from "./current";

/* The default dashboards: ergostat's built-in pages (`current`: current.json, every page), each panel a model query
   and a component of the Design Bible. There were alternative sets (Story 1's v1 to v5, switched by the header's
   Design select); the owner removed them on 2026-12-05 ("focus on model query, remove other dashboards"), so one set
   is left and the select is gone. A set may give one materialization's items a page of their own (`items`) and one
   materialization a list page of its own (`lists`: the ladder's). An owner's own dashboard, copied into the model when a
   default is edited (the Design Bible's D5), always wins over the default (Resolve.tsx asks for it first). Between
   them, the project's own pages (`pages:` in its main ergostat.yaml, state/dashboards.tsx) (`pageLevels`). */

export const DESIGNS = ["current"] as const;      // (spec/dashboards.py DESIGNS)
export type Design = (typeof DESIGNS)[number];
export const isDesign = (v: unknown): v is Design => typeof v === "string" && (DESIGNS as readonly string[]).includes(v);

/** A design's words in the header's select. */
export const DESIGN_WORDS: Record<Design, string> = {
  current: "current",
};

/** A set of default dashboards: the pages it draws its own way, and the item pages of the materializations it gives one. */
export type DesignSet = { pages: Partial<Record<PageName, PageDef>>; items?: Record<string, PageDef>;
  lists?: Record<string, PageDef> };

export const SETS: Record<Design, DesignSet> = { current: CURRENT };

/** A page's name in words. */
export const PAGE_WORDS: Record<PageName, string> = {
  overview: "overview", diagrams: "Diagrams page", goals: "Goals page", agents: "Agents page",
  inbox: "Inbox", agent: "agent page", goal: "goal page", materialization: "materialization list", item: "item page",
  session: "session page",
  "part-gap": "detail of a goal's gap", "part-stock": "detail of a stock", "part-flow": "detail of a flow",
  "part-process": "detail of a process", "part-sum": "detail of a stock's sum", "part-valve": "detail of a valve",
  "part-controller": "detail of a controller", "part-sensor": "detail of a sensor", "part-sampler": "detail of a trigger",
};

const INBOX = "ergostat.inbox";

/** An item's kind: its key's first part, when its key has more than one (an Inbox entry's `change` in change/KEY:
 *  /ergostat.inbox/change/KEY); none for a key of one part. */
export const kindOf = (key: string): string | undefined => {
  const i = key.indexOf("/");
  return i > 0 && i < key.length - 1 ? key.slice(0, i) : undefined;
};

/** The levels a page drawn from a default is saved at, in words: for this item only (an item's page: `item`, its key,
 *  kept under its materialization), for every item of its kind (`kind`: an item whose key leads with a kind, an Inbox
 *  entry's change/KEY), for this one (where its Save writes today: the system's dashboard of that name, the
 *  materialization's own list or show, the `page:` dashboard), and for every such page in the project (`pages:`). `name`:
 *  the system's (the project's at the top level); `materialization`: the address's. */
export function levelWords(page: PageName, name: string, materialization?: string, item?: string): { item?: string; kind?: string; one: string; every: string } {
  const entry = materialization === INBOX;
  const only = item == null ? {} : { item: page === "agent" || page === "goal" ? `Save for this ${page} only (${item})`
    : entry ? `Save for this entry only (${item})` : `Save for this item only (${item})` };
  const kind = item != null ? kindOf(item) : undefined;
  const ofKind = kind ? { kind: entry ? `Save for every ${kind} entry` : `Save for every ${kind} item of ${materialization}` } : {};
  switch (page) {
    case "materialization": return { one: `Save for this materialization's list (${materialization})`, every: "Save for every materialization's list" };
    case "item": return { ...only, ...ofKind, one: entry ? "Save for every entry" : `Save for every ${materialization} item`,
      every: "Save for every item of every materialization" };
    case "session": return { ...only, one: `Save for every ${materialization} item`, every: "Save for every session's page" };
    case "agent": case "goal":
      return { ...only, one: `Save for every ${page}`, every: `Save for every ${page}'s page in this project` };
    default: return { one: `Save for this ${PAGE_WORDS[page]} (${name})`, every: `Save for every ${PAGE_WORDS[page]} in this project` };
  }
}

/** Each item's own page (a materialization's `dashboards: items:`, a built-in's `pages: P: items:`; GET /api/routes), by
 *  its materialization, then its key (/P/KEY). */
export type ItemPages = Record<string, Record<string, PageDef>>;

/** The project's own pages (`pages:` in its main ergostat.yaml, GET /api/routes), by the page's name. */
export type ProjectPages = Partial<Record<PageName, PageDef>>;

/** A level a page's default dashboard is drawn from, and its words ("drawn from: ..." in edit mode). */
export type Level = { level: "item" | "kind" | "project" | "design" | "current"; page: PageDef; words: string };

/** The levels a page's default dashboard may come from, the first that has one drawn: this item's own (`item`: an
 *  item's page, kept under its materialization by its key; Resolve.tsx draws the page itself whenever it has one, over any
 *  dashboard the model names), its kind's (`kind`: every item of its kind, kept under its materialization by the kind; drawn
 *  as the item's own is), the project's own page (`pages:`), the chosen design's (its own page for the
 *  materialization's items, then its page), today's (current.json). Below the item's own, a dashboard the model names for one
 *  system or one materialization is drawn instead (Resolve.tsx, a page's own `target`). A level between (a system's own
 *  pages, for it and its subsystems; a pattern of addresses) would slot in here, read from where it is declared. */
export function pageLevels(page: PageName, design: Design, materialization?: string, project?: ProjectPages, item?: PageDef,
  kind?: { kind: string; page: PageDef }): Level[] {
  const set = SETS[design];
  const out: Level[] = [];
  if (item) out.push({ level: "item", page: item, words: "this item's own" });
  if (kind) out.push({ level: "kind", page: kind.page, words: materialization === INBOX ? `every ${kind.kind} entry's` : `every ${kind.kind} item's` });
  const mine = project?.[page];
  if (mine) out.push({ level: "project", page: mine, words: `this project's ${PAGE_WORDS[page]} (over ergostat's default)` });
  const own = page === "item" && materialization ? set.items?.[materialization] : undefined;
  if (own) out.push({ level: "design", page: own, words: `ergostat's default page for ${materialization} items` });
  const list = page === "materialization" && materialization ? set.lists?.[materialization] : undefined;
  if (list) out.push({ level: "design", page: list, words: `ergostat's default list of ${materialization}` });
  out.push({ level: "current", page: set.pages[page]!, words: "ergostat's default" });
  return out;
}

/** A page's default dashboard: the first level that has one (`pageLevels`). */
export function designPage(page: PageName, design: Design, materialization?: string, project?: ProjectPages): PageDef {
  return pageLevels(page, design, materialization, project)[0].page;
}

/** A page's default dashboards (`project`'s pages:) in the designs' file shape (about, pages, items: what
 *  lib/designs/NAME.json holds), each panel with an `id` unique in its page: Copy as a design. */
export function asDesign(project: ProjectPages, about = "The project's own pages, copied as a design."): object {
  const pages: Record<string, unknown> = {};
  for (const [name, p] of Object.entries(project)) {
    if (!p) continue;
    const seen = new Set<string>();
    const idOf = (x: Record<string, unknown>, i: number) => {
      const base = String(x.title || x.row || x.panel || "panel").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || `p${i + 1}`;
      let id = base;
      for (let n = 2; seen.has(id); n++) id = `${base}-${n}`;
      seen.add(id);
      return id;
    };
    const plain = (x: Record<string, unknown>, i: number): Record<string, unknown> => {
      const kept = Object.fromEntries(Object.entries(x).filter(([k, v]) => v !== null && v !== undefined && v !== ""
        && !["id", "where", "row_index"].includes(k)));
      const panels = Array.isArray(x.panels) ? { panels: (x.panels as Record<string, unknown>[]).map(plain) } : {};
      return { ...("row" in x && !("panel" in x) ? {} : { id: idOf(x, i) }), ...kept, ...panels };
    };
    pages[name] = { title: p.title || name, ...(p.variables && Object.keys(p.variables).length ? { variables: p.variables } : {}),
      panels: (p.panels as unknown as Record<string, unknown>[]).map(plain) };
  }
  return { about, pages, items: {} };
}

/** Whether a page's panels give it its head (a Datasheet drawn with `crumbs`: CLAUDE.md "The page"): then the page
 *  draws no title of its own. */
export const headed = (panels: PanelDef[] | undefined): boolean =>
  (panels || []).some((d) => ["datasheet", "document"].includes(String(d.panel ?? d.kind)) && !!(d.draw as Record<string, unknown> | undefined)?.crumbs);   // (kind: its named panel's word)

/** A page as a dashboard, in a design: its title, panels and variables, `$WORD`s filled in from `bind` when given (as
 *  the page fills them: components/panels/normalize.ts `filled`). */
export function pageDashboard(page: PageName, design: Design = "current", bind: Record<string, string> = {}, materialization?: string,
  project?: ProjectPages): DashboardDef {
  return dashboardOf(designPage(page, design, materialization, project), bind);
}

/** A page's default as a dashboard: its title, panels and variables, `$WORD`s filled in from `bind` when given. */
export function dashboardOf(p: PageDef, bind: Record<string, string> = {}): DashboardDef {
  return { title: p.title, variables: p.variables, ...(p.scope ? { scope: p.scope } : {}), ...(p.purpose ? { purpose: p.purpose } : {}), ...(p.base ? { base: (filled({ panel: "table", query: { model: p.base } } as PanelDef, bind).query as Record<string, unknown>) } : {}), panels: flatten(p.panels).map((x) => filled(x, bind)) };
}
