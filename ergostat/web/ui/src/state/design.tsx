import { useCallback, useEffect, useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { isDesign, pageLevels, type Design } from "../lib/designs";
import type { PageDef, PageName } from "../lib/pages";
import type { PageLevel } from "../components/panels/EditableDashboard";
import { useDashboards } from "./dashboards";

/* The page design a viewer sees (lib/designs): the address's ?design= when it names one (a link pasted opens the
   same pages), else the one this viewer chose last (kept in this browser, localStorage: a convenience, so read and
   written in try/catch and never needed), else the project's `page-design:` (GET /api/routes), else current. A
   design the address names is remembered as the viewer's choice. */

const KEY = "ergostat.page-design";

function kept(): Design | null {
  try {
    const v = localStorage.getItem(KEY);
    return isDesign(v) ? v : null;
  } catch {
    return null;
  }
}

function keep(d: Design | null) {
  try {
    if (d) localStorage.setItem(KEY, d); else localStorage.removeItem(KEY);
  } catch { /* this page only */ }
}

export function useDesign(): { design: Design; setDesign: (d: Design) => void } {
  const [q, setQ] = useSearchParams();
  const { design: project } = useDashboards();
  const asked = q.get("design");
  const design: Design = isDesign(asked) ? asked : kept() ?? (isDesign(project) ? project : "current");
  useEffect(() => { if (isDesign(asked) && kept() !== asked) keep(asked); }, [asked]);
  const setDesign = useCallback((d: Design) => {
    keep(d);
    setQ((p) => { const n = new URLSearchParams(p); n.set("design", d); return n; }, { replace: true });
  }, [setQ]);
  return { design, setDesign };
}

/** What a page that is a default draws (lib/designs pageLevels: an item's page its own, the project's own `pages:`,
 *  else the design's, else today's), the level it comes from, and what edit mode needs to save it at each level
 *  (`PageLevel`). `key`: an item's page, the item's key in its projection (/P/KEY), for its own level. */
export function usePage(page: PageName, projection?: string, key?: string): { def: PageDef; level: PageLevel } {
  const { design } = useDesign();
  const { pages, items } = useDashboards();
  const mine = pages[page];
  const its = projection && key != null ? items[projection]?.[key] : undefined;
  const levels = useMemo(() => pageLevels(page, design, projection, mine ? { [page]: mine } : undefined, its),
    [page, design, projection, mine, its]);
  return { def: levels[0].page, level: { page, from: levels[0].words, own: !!mine, projection,
    ...(projection && key != null ? { item: { projection, key, own: !!its } } : {}) } };
}
