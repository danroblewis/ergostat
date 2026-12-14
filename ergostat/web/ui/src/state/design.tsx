import { useMemo } from "react";
import { kindOf, pageLevels, type Design } from "../lib/designs";
import type { PageDef, PageName } from "../lib/pages";
import type { PageLevel } from "../components/panels/EditableDashboard";
import { useDashboards } from "./dashboards";

/* The default pages a viewer sees: ergostat's one set (lib/designs, current), with the project's own pages
   (`pages:`, an item's own page, a kind's) drawn over it. The alternative designs, the header's Design select and the
   address's ?design= were removed (owner, 2026-12-05: "remove other dashboards"); an old ?design= is ignored. */

export function useDesign(): {
  /** the set whose pages are drawn: current, the only one */
  design: Design;
  /** the project's own pages are drawn over it: always */
  yours: boolean;
  /** the project has pages of its own */
  hasOwn: boolean } {
  const { pages, items, kinds } = useDashboards();
  const hasOwn = Object.keys(pages).length > 0 || [...Object.values(items), ...Object.values(kinds)].some((x) => Object.keys(x).length > 0);
  return { design: "current", yours: true, hasOwn };
}

/** What a page that is a default draws (lib/designs pageLevels: an item's page its own, the project's own `pages:`,
 *  else the design's, else today's), the level it comes from, and what edit mode needs to save it at each level
 *  (`PageLevel`). `key`: an item's page, the item's key in its materialization (/P/KEY), for its own level. */
export function usePage(page: PageName, materialization?: string, key?: string): { def: PageDef; level: PageLevel } {
  const { design, yours } = useDesign();
  const { pages, items, kinds } = useDashboards();
  const mine = yours ? pages[page] : undefined;          // (a design chosen by name: its own pages alone)
  const its = yours && materialization && key != null ? items[materialization]?.[key] : undefined;
  const kind = key != null ? kindOf(key) : undefined;
  const ofKind = yours && materialization && kind ? kinds[materialization]?.[kind] : undefined;
  const levels = useMemo(() => pageLevels(page, design, materialization, mine ? { [page]: mine } : undefined, its,
    kind && ofKind ? { kind, page: ofKind } : undefined), [page, design, materialization, mine, its, kind, ofKind]);
  return { def: levels[0].page, level: { page, from: levels[0].words, own: !!mine, materialization,
    ...(materialization && key != null ? { item: { materialization, key, own: !!its,
      ...(kind ? { kind: { name: kind, own: !!ofKind } } : {}) } } : {}) } };
}
