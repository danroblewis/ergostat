import { useEffect, useMemo, useState } from "react";
import { layoutBlocks, layoutDynamics, layoutProcess, structureKey, type Layout } from "./layout";
import { pmLabel } from "./Process";

export type ViewKey = "dynamics" | "blocks" | "process";

/** /api/graph's answer when it is the view asked for (an answer for the view before is not drawn as this one). */
export function graphOf(view: ViewKey, data: any): any | undefined {
  if (!data?.kind) return undefined;
  const ok = view === "process" ? data.kind === "process" : view === "blocks" ? data.kind === "blocks" : data.kind !== "process" && data.kind !== "blocks";
  return ok ? data : undefined;
}

/** What to say instead of a drawing when there is nothing to draw; null when there is. */
export function emptyText(g: any, view: ViewKey): string | null {
  if (!g || g.nodes.length) return null;
  if (view === "process")
    // (what is on the record is not what moved in the window: a materialization with items none of which moved in it is said
    // so, and one with no states has no moves between states to map; the owner, 2026-12-06, read "nothing on the
    // record" of a materialization holding 214 items)
    return (g.materializations || []).length ? processEmpty(g.materializations) : "No materializations here: its parts are counted by sensors.";
  return g.subset ? `${g.subset.says}.` : view === "blocks" ? "No control system here: no goal, and no block that acts." : "Nothing to draw: the model is empty.";
}

/** Why a process map has nothing to draw, materialization by materialization. */
export function processEmpty(ks: { name: string; states?: string[] }[]): string {
  const stateless = ks.filter((k) => !(k.states || []).length).map((k) => k.name);
  const names = ks.map((k) => k.name).join(", ");
  return `No item of ${names} moved in the window${stateless.length ? `; ${stateless.join(", ")} ${stateless.length > 1 ? "have" : "has"} no states, so its items are mapped by their events` : ""}.`;
}

/** The key a graph's layout is made again by: its structure (and what else moves its parts) in a view. */
export function layoutKey(g: any, view: ViewKey, show = "", snake?: { perRow: number }, values = false): string {
  return g ? structureKey(g) + (view === "process" ? JSON.stringify([show, g.nodes.map((n: any) => n.count)]) : "")
    + (view === "dynamics" && snake ? ` snake ${snake.perRow}` : "") + (view === "blocks" && values ? " values" : "") : "";
}

/** The layouts made lately, by view and key: the page's solver lays a diagram out to know its size (drawnSize.ts),
 *  and the canvas then draws that same layout rather than making it again. */
const LAID = new Map<string, Promise<Layout>>();
export function laidOut(g: any, view: ViewKey, show = "", snake?: { perRow: number }, values = false): Promise<Layout> {
  const k = `${view}|${layoutKey(g, view, show, snake, values)}`;
  const had = LAID.get(k);
  if (had) return had;
  const run = view === "blocks" ? layoutBlocks(g, values) : view === "process" ? layoutProcess(g, (e) => pmLabel(e, show)) : layoutDynamics(g, snake);
  LAID.set(k, run);
  run.catch(() => LAID.delete(k));
  while (LAID.size > 48) LAID.delete(LAID.keys().next().value as string);
  return run;
}

/** The graph laid out (ELK, off the main thread's way): made again only when its structure changes, so new values
 *  are drawn where the parts already are. ``key`` changes with each new layout. */
export function useDiagramLayout(g: any, view: ViewKey, show = "", snake?: { perRow: number }, values = false): { lay: Layout | null; key: string; error: string | null } {
  const key = useMemo(() => layoutKey(g, view, show, snake, values), [g, view, show, snake?.perRow, values]); // eslint-disable-line react-hooks/exhaustive-deps
  const [laid, setLaid] = useState<{ key: string; lay: Layout } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!g || !key || laid?.key === key) return;
    let gone = false;
    laidOut(g, view, show, snake, values).then((lay) => { if (!gone) { setLaid({ key, lay }); setError(null); } })
      .catch((e) => { if (!gone) setError(String(e?.message || e)); });
    return () => { gone = true; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return { lay: laid && g ? laid.lay : null, key: laid?.key ?? "", error };
}

/** The box around everything laid out (and the captions under it), for Fit. */
export function boundsOf(lay: Layout | null): { x: number; y: number; width: number; height: number } | null {
  const xs = lay ? [...lay.children, ...lay.hulls] : [];
  if (!xs.length) return null;
  for (const c of lay!.children) for (const l of c.labels || []) {     // the labels: one may sit out beyond the parts
    if (l?.width != null && l?.x != null) xs.push({ x: c.x + l.x, y: c.y + l.y, width: l.width, height: Math.max(0, l.height - 30) } as any);
  }
  for (const e of lay!.edges) {                               // the lines too: a link may run outside every part
    const s = e.sections?.[0];
    if (s) for (const p of [s.startPoint, ...(s.bendPoints || []), s.endPoint]) xs.push({ x: p.x, y: p.y, width: 0, height: 0 } as any);
  }
  const x0 = Math.min(...xs.map((c) => c.x)), y0 = Math.min(...xs.map((c) => c.y));
  return { x: x0, y: y0, width: Math.max(...xs.map((c) => c.x + c.width)) - x0, height: Math.max(...xs.map((c) => c.y + c.height + 30)) - y0 };
}
