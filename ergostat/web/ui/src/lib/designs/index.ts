import { filled, flatten } from "../../components/panels/normalize";
import type { DashboardDef, PanelDef } from "../../components/panels/types";
import type { PageDef, PageName } from "../pages";
import { CURRENT } from "./current";
import { V1 } from "./v1";
import { V2 } from "./v2";
import { V3 } from "./v3";
import { V4 } from "./v4";
import { V5 } from "./v5";

/* The page designs: ergostat's built-in default dashboards come in sets, today's (`current`: current.json, every page) and
   Story 1's design directions (v1 system dynamics first, v2 control first, v3 process first, v4 control-room levels, v5 question-led), each a set of default dashboards made
   of the same components. A set may leave a page out, and then today's is drawn there. A set may also give one
   projection's items a page of their own (`items`), drawn in place of the item page for that projection's items, and
   one projection a list page of its own (`lists`: the ladder's, an overview of every role), drawn in place of its list.
   Which set a viewer sees is state/design.tsx's (the address's ?design=, else the viewer's choice, else the
   project's `page-design:`, else current); an owner's own dashboard, copied into the model when a default is edited
   (the Design Bible's D5), always wins over any set's default (Resolve.tsx asks for it first). Between them, the
   project's own pages (`pages:` in its main ergostat.yaml, state/dashboards.tsx), drawn over whichever set is chosen
   (`pageLevels`). */

export const DESIGNS = ["current", "v1", "v2", "v3", "v4", "v5"] as const;      // (spec/dashboards.py DESIGNS)
export type Design = (typeof DESIGNS)[number];
export const isDesign = (v: unknown): v is Design => typeof v === "string" && (DESIGNS as readonly string[]).includes(v);

/** A design's words in the header's select. */
export const DESIGN_WORDS: Record<Design, string> = {
  current: "current", v1: "v1", v2: "v2", v3: "v3", v4: "v4", v5: "v5",
};

/** A set of default dashboards: the pages it draws its own way, and the item pages of the projections it gives one. */
export type DesignSet = { pages: Partial<Record<PageName, PageDef>>; items?: Record<string, PageDef>;
  lists?: Record<string, PageDef> };

export const SETS: Record<Design, DesignSet> = { current: CURRENT, v1: V1, v2: V2, v3: V3, v4: V4, v5: V5 };

/** A page's name in words. */
export const PAGE_WORDS: Record<PageName, string> = {
  overview: "overview", diagrams: "Diagrams page", goals: "Goals page", agents: "Agents page",
  inbox: "Inbox", agent: "agent page", goal: "goal page", projection: "projection list", item: "item page",
  session: "session page",
};

const INBOX = "ergostat.inbox";

/** An item's kind: its key's first part, when its key has more than one (an Inbox entry's `change` in change/KEY:
 *  /ergostat.inbox/change/KEY); none for a key of one part. */
export const kindOf = (key: string): string | undefined => {
  const i = key.indexOf("/");
  return i > 0 && i < key.length - 1 ? key.slice(0, i) : undefined;
};

/** The levels a page drawn from a default is saved at, in words: for this item only (an item's page: `item`, its key,
 *  kept under its projection), for every item of its kind (`kind`: an item whose key leads with a kind, an Inbox
 *  entry's change/KEY), for this one (where its Save writes today: the system's dashboard of that name, the
 *  projection's own list or show, the `page:` dashboard), and for every such page in the project (`pages:`). `name`:
 *  the system's (the project's at the top level); `projection`: the address's. */
export function levelWords(page: PageName, name: string, projection?: string, item?: string): { item?: string; kind?: string; one: string; every: string } {
  const entry = projection === INBOX;
  const only = item == null ? {} : { item: page === "agent" || page === "goal" ? `Save for this ${page} only (${item})`
    : entry ? `Save for this entry only (${item})` : `Save for this item only (${item})` };
  const kind = item != null ? kindOf(item) : undefined;
  const ofKind = kind ? { kind: entry ? `Save for every ${kind} entry` : `Save for every ${kind} item of ${projection}` } : {};
  switch (page) {
    case "projection": return { one: `Save for this projection's list (${projection})`, every: "Save for every projection's list" };
    case "item": return { ...only, ...ofKind, one: entry ? "Save for every entry" : `Save for every ${projection} item`,
      every: "Save for every item of every projection" };
    case "session": return { ...only, one: `Save for every ${projection} item`, every: "Save for every session's page" };
    case "agent": case "goal":
      return { ...only, one: `Save for every ${page}`, every: `Save for every ${page}'s page in this project` };
    default: return { one: `Save for this ${PAGE_WORDS[page]} (${name})`, every: `Save for every ${PAGE_WORDS[page]} in this project` };
  }
}

/** Each item's own page (a projection's `dashboards: items:`, a built-in's `pages: P: items:`; GET /api/routes), by
 *  its projection, then its key (/P/KEY). */
export type ItemPages = Record<string, Record<string, PageDef>>;

/** The project's own pages (`pages:` in its main ergostat.yaml, GET /api/routes), by the page's name. */
export type ProjectPages = Partial<Record<PageName, PageDef>>;

/** A level a page's default dashboard is drawn from, and its words ("drawn from: ..." in edit mode). */
export type Level = { level: "item" | "kind" | "project" | "design" | "current"; page: PageDef; words: string };

/** The levels a page's default dashboard may come from, the first that has one drawn: this item's own (`item`: an
 *  item's page, kept under its projection by its key; Resolve.tsx draws the page itself whenever it has one, over any
 *  dashboard the model names), its kind's (`kind`: every item of its kind, kept under its projection by the kind; drawn
 *  as the item's own is), the project's own page (`pages:`), the chosen design's (its own page for the
 *  projection's items, then its page), today's (current.json). Below the item's own, a dashboard the model names for one
 *  system or one projection is drawn instead (Resolve.tsx, a page's own `target`). A level between (a system's own
 *  pages, for it and its subsystems; a pattern of addresses) would slot in here, read from where it is declared. */
export function pageLevels(page: PageName, design: Design, projection?: string, project?: ProjectPages, item?: PageDef,
  kind?: { kind: string; page: PageDef }): Level[] {
  const set = SETS[design];
  const out: Level[] = [];
  if (item) out.push({ level: "item", page: item, words: "this item's own" });
  if (kind) out.push({ level: "kind", page: kind.page, words: projection === INBOX ? `every ${kind.kind} entry's` : `every ${kind.kind} item's` });
  const mine = project?.[page];
  if (mine) out.push({ level: "project", page: mine, words: `this project's ${PAGE_WORDS[page]} (over design ${design})` });
  const own = page === "item" && projection ? set.items?.[projection] : undefined;
  if (own) out.push({ level: "design", page: own, words: `design ${design}'s page for ${projection} items` });
  const list = page === "projection" && projection ? set.lists?.[projection] ?? CURRENT.lists?.[projection] : undefined;
  if (list) out.push({ level: "design", page: list, words: `design ${design === "current" || !set.lists?.[projection!] ? "current" : design}'s list of ${projection}` });
  if (set.pages[page]) out.push({ level: design === "current" ? "current" : "design", page: set.pages[page]!, words: `design ${design}` });
  if (design !== "current") out.push({ level: "current", page: CURRENT.pages[page]!, words: "design current (today's)" });
  return out;
}

/** A page's default dashboard: the first level that has one (`pageLevels`). */
export function designPage(page: PageName, design: Design, projection?: string, project?: ProjectPages): PageDef {
  return pageLevels(page, design, projection, project)[0].page;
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

/** Whether a page's panels give it its head (a Document drawn with `crumbs`: CLAUDE.md "The page"): then the page
 *  draws no title of its own. */
export const headed = (panels: PanelDef[] | undefined): boolean =>
  (panels || []).some((d) => (d.panel ?? d.kind) === "document" && !!(d.draw as Record<string, unknown> | undefined)?.crumbs);   // (kind: its named panel's word)

/** A page as a dashboard, in a design: its title, panels and variables, `$WORD`s filled in from `bind` when given (as
 *  the page fills them: components/panels/normalize.ts `filled`). */
export function pageDashboard(page: PageName, design: Design = "current", bind: Record<string, string> = {}, projection?: string,
  project?: ProjectPages): DashboardDef {
  return dashboardOf(designPage(page, design, projection, project), bind);
}

/** A page's default as a dashboard: its title, panels and variables, `$WORD`s filled in from `bind` when given. */
export function dashboardOf(p: PageDef, bind: Record<string, string> = {}): DashboardDef {
  return { title: p.title, variables: p.variables, panels: flatten(p.panels).map((x) => filled(x, bind)) };
}
