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
   projection's items a page of their own (`items`), drawn in place of the item page for that projection's items.
   Which set a viewer sees is state/design.tsx's (the address's ?design=, else the viewer's choice, else the
   project's `page-design:`, else current); an owner's own dashboard, copied into the model when a default is edited
   (the Design Bible's D5), always wins over any set's default (Resolve.tsx asks for it first). */

export const DESIGNS = ["current", "v1", "v2", "v3", "v4", "v5"] as const;      // (spec/dashboards.py DESIGNS)
export type Design = (typeof DESIGNS)[number];
export const isDesign = (v: unknown): v is Design => typeof v === "string" && (DESIGNS as readonly string[]).includes(v);

/** A design's words in the header's select. */
export const DESIGN_WORDS: Record<Design, string> = {
  current: "current", v1: "v1", v2: "v2", v3: "v3", v4: "v4", v5: "v5",
};

/** A set of default dashboards: the pages it draws its own way, and the item pages of the projections it gives one. */
export type DesignSet = { pages: Partial<Record<PageName, PageDef>>; items?: Record<string, PageDef> };

export const SETS: Record<Design, DesignSet> = { current: CURRENT, v1: V1, v2: V2, v3: V3, v4: V4, v5: V5 };

/** A page's default dashboard in a design: its own, else today's. An item's page (`item`) of a projection the design
 *  gives a page of its own is that one. */
export function designPage(page: PageName, design: Design, projection?: string): PageDef {
  const set = SETS[design];
  const own = page === "item" && projection ? set.items?.[projection] : undefined;
  return own ?? set.pages[page] ?? CURRENT.pages[page];
}

/** Whether a page's panels give it its head (a Document drawn with `crumbs`: CLAUDE.md "The page"): then the page
 *  draws no title of its own. */
export const headed = (panels: PanelDef[] | undefined): boolean =>
  (panels || []).some((d) => d.panel === "document" && !!(d.draw as Record<string, unknown> | undefined)?.crumbs);

/** A page as a dashboard, in a design: its title, panels and variables, `$WORD`s filled in from `bind` when given (as
 *  the page fills them: components/panels/normalize.ts `filled`). */
export function pageDashboard(page: PageName, design: Design = "current", bind: Record<string, string> = {}, projection?: string): DashboardDef {
  const p = designPage(page, design, projection);
  return { title: p.title, variables: p.variables, panels: flatten(p.panels).map((x) => filled(x, bind)) };
}
