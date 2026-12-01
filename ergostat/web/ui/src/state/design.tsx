import { useCallback, useEffect, useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { isDesign, kindOf, pageLevels, type Design } from "../lib/designs";
import type { PageDef, PageName } from "../lib/pages";
import type { PageLevel } from "../components/panels/EditableDashboard";
import { useDashboards } from "./dashboards";

/* The page design a viewer sees (lib/designs): the address's ?design= when it names one (a link pasted opens the
   same pages), else the one this viewer chose last (kept in this browser, localStorage: a convenience, so read and
   written in try/catch and never needed), else "yours" when the project has pages of its own, else the project's
   `page-design:` (GET /api/routes), else current. "yours" draws the project's own pages (`pages:`, and an item's own
   page) over the project's `page-design:` (else current); a design chosen by name draws its own pages alone, so the
   designs can be compared with the owner's pages (round 3: a page saved for every overview hid v5's). A choice the
   address names is remembered as the viewer's. */

const KEY = "ergostat.page-design";

/** The header's choice: a design by name, or "yours" (the project's own pages, over its `page-design:`). */
export type Choice = Design | "yours";
export const isChoice = (v: unknown): v is Choice => v === "yours" || isDesign(v);

function kept(): Choice | null {
  try {
    const v = localStorage.getItem(KEY);
    return isChoice(v) ? v : null;
  } catch {
    return null;
  }
}

function keep(d: Choice | null) {
  try {
    if (d) localStorage.setItem(KEY, d); else localStorage.removeItem(KEY);
  } catch { /* this page only */ }
}

export function useDesign(): {
  /** the design whose pages are drawn (under "yours": the project's `page-design:`, else current) */
  design: Design;
  /** the project's own pages are drawn over it */
  yours: boolean;
  choice: Choice;
  /** the project has pages of its own (so "yours" is offered) */
  hasOwn: boolean;
  setDesign: (d: Choice) => void } {
  const [q, setQ] = useSearchParams();
  const { design: project, pages, items, kinds } = useDashboards();
  const hasOwn = Object.keys(pages).length > 0 || [...Object.values(items), ...Object.values(kinds)].some((x) => Object.keys(x).length > 0);
  const base: Design = isDesign(project) ? project : "current";
  const asked = q.get("design");
  const choice: Choice = isChoice(asked) ? asked : kept() ?? (hasOwn ? "yours" : base);
  useEffect(() => { if (isChoice(asked) && kept() !== asked) keep(asked); }, [asked]);
  const setDesign = useCallback((d: Choice) => {
    keep(d);
    setQ((p) => { const n = new URLSearchParams(p); n.set("design", d); return n; }, { replace: true });
  }, [setQ]);
  return { design: choice === "yours" ? base : choice, yours: choice === "yours", choice, hasOwn, setDesign };
}

/** What a page that is a default draws (lib/designs pageLevels: an item's page its own, the project's own `pages:`,
 *  else the design's, else today's), the level it comes from, and what edit mode needs to save it at each level
 *  (`PageLevel`). `key`: an item's page, the item's key in its projection (/P/KEY), for its own level. */
export function usePage(page: PageName, projection?: string, key?: string): { def: PageDef; level: PageLevel } {
  const { design, yours } = useDesign();
  const { pages, items, kinds } = useDashboards();
  const mine = yours ? pages[page] : undefined;          // (a design chosen by name: its own pages alone)
  const its = yours && projection && key != null ? items[projection]?.[key] : undefined;
  const kind = key != null ? kindOf(key) : undefined;
  const ofKind = yours && projection && kind ? kinds[projection]?.[kind] : undefined;
  const levels = useMemo(() => pageLevels(page, design, projection, mine ? { [page]: mine } : undefined, its,
    kind && ofKind ? { kind, page: ofKind } : undefined), [page, design, projection, mine, its, kind, ofKind]);
  return { def: levels[0].page, level: { page, from: levels[0].words, own: !!mine, projection,
    ...(projection && key != null ? { item: { projection, key, own: !!its,
      ...(kind ? { kind: { name: kind, own: !!ofKind } } : {}) } } : {}) } };
}
