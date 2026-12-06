/* The predicted elements of a laid-out page, for the eye models (M1, M2) and the generator's constants
   (docs/solver/MODEL.md `looks[p,r,w]`): each placed panel's elements predicted in the form and box the page geometry
   gives it (geometry.ts), memoised per placed panel (the geometry shares a panel between candidates that keep it in
   place, so a re-rank predicts only what moved). Pure, no DOM. */

import type { GeoPanel, PageGeometry } from "../geometry";
import type { PanelFacts } from "../description";
import { predictPanel } from "./predict";
import type { Box, El, PanelElements } from "./types";

const MEMO = new WeakMap<GeoPanel, PanelElements>();

/** One placed panel's predicted elements (boxes panel-relative; the panel's box in page px). */
export function elementsOfPanel(gp: GeoPanel, f: PanelFacts): PanelElements {
  const hit = MEMO.get(gp);
  if (hit) return hit;
  const writes = { click: gp.targets.some((t) => t.gesture === "click") ? "picked" : null, drag: gp.targets.some((t) => t.gesture === "drag") };
  const cfg = { ...(f.cfg || { title: f.title }), writes };
  const pe = f.stats || ["table", "stat", "time-chart", "spans", "bars", "log", "document", "diagram", "graph", "decisions"].includes(f.kind)
    ? predictPanel(gp.id, f.kind, gp.form, cfg, f.stats || {}, f.echars || {}, gp.box)
    : { panel: gp.id, kind: f.kind, form: gp.form, box: gp.box, source: "predicted" as const, elements: [] };
  MEMO.set(gp, pe);
  return pe;
}

/** Every placed panel's predicted elements, in the page's reading order. */
export function elementsOfPage(g: PageGeometry, byId: Map<string, PanelFacts>): PanelElements[] {
  return g.panels.map((gp) => { const f = byId.get(gp.id); return f ? elementsOfPanel(gp, f) : null; }).filter((x): x is PanelElements => !!x);
}

/** An element's box in page px. */
export const onPage = (p: PanelElements, e: El): Box => [p.box[0] + e.box[0], p.box[1] + e.box[1], e.box[2], e.box[3]];
