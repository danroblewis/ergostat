import { keptGet } from "../../lib/kept";
import { loopRowsSize } from "./Blocks";
import { valuesKey } from "./DiagramCanvas";
import { drawnDynamics, drawOf, withSparks } from "./dynamicsDraw";
import { viewOfQuery } from "./model";
import { onGrid, type ProcessDraw } from "./processGrid";
import { reduced as reduce, reducedShow } from "./reduce";
import { boundsOf, emptyText, graphOf, laidOut } from "./useLayout";

/* A diagram panel's drawing measured before the page is laid out (the owner, 2026-12-06: "components should render
   without anything overflowed"): the drawing laid out exactly as the panel will draw it (DiagramPanel, Diagram,
   DiagramCanvas: the same graph, reduced or whole, the same options, the same layout, shared with the canvas through
   laidOut's cache), its box's width and height at full size. The solver reads them as the drawing's size facts
   (lib/vocabulary drawingSizeOf) in place of the estimate from its count of parts, so the width it gives a diagram is
   the width that shows the whole of it with its words legible. */

export interface DrawnSize { w: number; h: number; rw: number; rh: number }

type Def = { id?: string; panel?: string; controls?: unknown; compact?: unknown; query?: unknown; draw?: unknown; system?: unknown };

/** The drawn sizes of a diagram panel's answer, whole (a roomy panel) and reduced (a narrow one, or `compact`); null
 *  for a panel that is not drawn as a laid-out diagram (its own controls, a process grid) or not drawable. */
export async function drawnSizeOf(def: Def, answer: any): Promise<DrawnSize | null> {
  if (def.panel !== "diagram" || def.controls || !answer || answer.error) return null;
  const q = def.query && typeof def.query === "object" ? (def.query as { model?: unknown }).model : undefined;
  const view = viewOfQuery(String(q || "$system | as dynamics"));
  const draw0 = (def.draw && typeof def.draw === "object" ? def.draw : {}) as Record<string, any>;
  if (view === "blocks" && (draw0.layout ?? answer.layout) === "row") {
    // (its loops drawn as rows (LoopRows): their own size, at any width (a row too wide scrolls, never shrinks); the
    // same reduced (a narrow panel draws it whole), compact only when the panel says so)
    const got = loopRowsSize(Array.isArray(answer.rows) ? answer.rows : [], !!def.compact, !!draw0.notes);
    return got && got.w > 0 && got.h > 0 ? { w: got.w, h: got.h, rw: got.w, rh: got.h } : null;
  }
  if (view === "process" && onGrid(draw0 as ProcessDraw)) return null;
  const got = graphOf(view, answer);
  if (!got?.nodes?.length) return null;
  const draw = view === "process" ? draw0 : drawOf(draw0);
  const drawn = view === "dynamics" ? drawnDynamics(got, { per: "h", ...(draw as object) }) : got;
  const perRow = view === "dynamics" && draw.layout === "snake" ? Number(draw["per-row"]) || 4 : 0;
  const snake = perRow ? { perRow } : undefined;
  const sparks = view === "dynamics" && draw.spark === "level";
  // (the viewer's Values for this diagram, kept in this browser by the canvas: by its view and the panel's system)
  const qs = def.query && typeof def.query === "object" ? (def.query as { system?: unknown }).system : undefined;
  const system = typeof def.system === "string" ? def.system : typeof qs === "string" && !qs.startsWith("$") ? qs : "";
  const one = async (small: boolean): Promise<[number, number]> => {
    const g = small ? reduce(drawn, view) : drawn;
    const values = !small && (keptGet<boolean>(valuesKey(`${view}|${system}`)) ?? draw.values !== "none");
    const lay0 = await laidOut(g, view, small ? reducedShow(view, "") : "", snake, view === "blocks" && values);
    const lay = sparks ? withSparks(lay0, g) : lay0;
    const b = boundsOf(lay);
    return b ? [Math.ceil(b.width), Math.ceil(b.height)] : [0, 0];
  };
  const [[w, h], [rw, rh]] = await Promise.all([one(false), one(true)]);
  return w > 0 && h > 0 ? { w, h, rw: rw || w, rh: rh || h } : null;
}

/** Whether a diagram panel's answer draws nothing (the canvas's own rule over the graph it draws: emptyText after
 *  drawnDynamics), whatever size the layout would give what is left: the page model's fact that it is empty. */
export function isEmptyDrawing(def: Def, answer: any): boolean {
  if (def.panel !== "diagram" || def.controls || !answer || answer.error) return false;
  const q = def.query && typeof def.query === "object" ? (def.query as { model?: unknown }).model : undefined;
  const view = viewOfQuery(String(q || "$system | as dynamics"));
  const got = graphOf(view, answer);
  if (!got) return false;
  const draw0 = (def.draw && typeof def.draw === "object" ? def.draw : {}) as Record<string, any>;
  const g = view === "dynamics" ? drawnDynamics(got, { per: "h", ...(drawOf(draw0) as object) }) : got;
  return !!emptyText(g, view);
}
