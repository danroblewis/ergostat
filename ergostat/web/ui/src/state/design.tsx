import { useCallback, useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import { isDesign, type Design } from "../lib/designs";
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
