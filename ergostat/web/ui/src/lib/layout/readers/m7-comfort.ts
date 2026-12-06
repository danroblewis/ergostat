/* M7 comfort, visual complexity (ARCHITECTURE §4.3 M7; comfort.md §1.3, §1.5, §2, §9): how busy the first screen
   looks, predicted from the layout alone, never from pixels at run time.

   The quantity is EDGE DENSITY: the share of the first screen's pixels that lie on a visible edge (a Canny-like
   detector: Gaussian σ 0.8, Sobel, thinned, contrast above 0.08). Of the raster measures it is the one that ranks
   human complexity ratings best on held-out images (SAVOIAS, Saraee, Jalal & Betke 2018: Spearman 0.73 on
   visualisations and infographics, 0.71 on adverts, 0.63 on interiors, with nothing fitted; panel coverage alone
   0.34, 0.52, 0.44), and the one clutter research keeps returning to (Mack & Oliva 2004; Rosenholtz, Li & Nakano
   2007; Miniukovich & De Angeli 2015: clutter the strongest predictor of deliberate aesthetics).

   The cheap estimator (the visual profile, §9.1, reduced to its part roles): a panel's edge pixels are an edge density
   per role group of its skeleton's parts (text weighted by 14 / font, a chart's marks, a drawing's marks, table rows,
   axes, an estimated frame's body) times the area each covers, plus edges per px of its width (its title line and
   rule); fitted by non-negative least squares on ergostat's own pages, rendered at several widths in light and dark
   (m7-params.json: our renders, shippable). The page's value is the first screen's predicted edge density: the edges
   above the fold over the width × the fold (white space and gutters add none).

   Its cost (C, comfort excess): the share by which it exceeds the ceiling c*, one-sided (Reinecke et al. 2013:
   appeal falls steeply only at high complexity, barely at low). c* is DECLARED: the 75th percentile of ergostat's own
   rendered first screens (the busiest quarter of what it draws today), until the owner's one-time flash ratings fit
   it (§11). The structural counts the architecture names (alignment points, groups, white-space balance by ink) are
   computed and said, weight zero: no licensed dataset of interface ratings exists to validate them (SAVOIAS's
   images are not grids, so its XY-cut counts do not apply), so only the owner's picks can admit them.

   A post-paint critic measures the same edge density on the rendered page (ergostat/layout/comfort.py) and the
   residual between the two is evidence (invariant 7). Proposed: computed and explained, never voting, until the owner
   decides (invariant 14). */

import type { GeoPanel, PageGeometry } from "../geometry";
import type { Term } from "../registry";
import P from "./m7-params.json";

const TEXT = new Set(["title", "text", "label", "value", "number", "tick", "legend"]);
type Group = "text" | "marks" | "drawing" | "row" | "axis" | "est";
const GROUPS: Group[] = ["text", "marks", "drawing", "row", "axis", "est"];

const groupOf = (role: string, kind: string, est?: string): Group =>
  est === "frame" ? "est" : TEXT.has(role) ? "text" : role === "marks" || role === "node" ? (kind === "diagram" || kind === "graph" ? "drawing" : "marks")
    : role === "row" ? "row" : role === "axis" ? "axis" : "text";

/** The area (px²) each role group covers in a panel, above `fold` (page px) when given: text weighted by 14 / font
 *  (smaller type is denser in edges), a title by its words (about 7 px a character), not the line it may run along. */
export function profileOf(p: GeoPanel, title = "", fold = Infinity): Record<Group, number> {
  const [x, y, w, h] = p.box;
  const fr: Record<Group, number> = { text: 0, marks: 0, drawing: 0, row: 0, axis: 0, est: 0 };
  const ylim = Math.min(y + h, fold);
  if (ylim <= y) return fr;
  for (const q of p.parts) {
    const [qx, qy, qw, qh] = q.box;
    let a = Math.max(0, Math.min(x + w, qx + qw) - Math.max(x, qx)) * Math.max(0, Math.min(ylim, qy + qh) - Math.max(y, qy));
    const g = groupOf(q.role, p.kind, q.est);
    if (q.role === "title") a = Math.min(a, 7 * title.length * (qh || 19));
    if (g === "text" && q.font) a *= 14 / q.font;
    fr[g] += a;
  }
  return fr;
}

/** A panel's predicted edge pixels (above `fold` when given): a density per role group times its area, and its frame
 *  (title line, rule) per px of width. */
export function edgesOf(p: GeoPanel, title = "", fold = Infinity): number {
  if (p.box[1] >= fold) return 0;
  const fr = profileOf(p, title, fold), c = P.coef as Record<string, number>;
  return Math.max(0, GROUPS.reduce((a, g) => a + (c[g] ?? 0) * fr[g], 0) + (c.width ?? 0) * p.box[2]);
}

/** A panel's predicted edge density (edge pixels per pixel of its box). */
export function densityOf(p: GeoPanel, title = ""): number {
  return edgesOf(p, title) / Math.max(1, p.box[2] * p.box[3]);
}

/** The first screen's predicted edge density, and each panel's edges on it. */
export function firstScreen(g: PageGeometry, titleOf: (id: string) => string, fold = g.fold): { density: number; panels: { id: string; density: number; edges: number }[] } {
  const F = Math.max(1, Math.min(fold, P.fold));
  let tot = 0;
  const panels: { id: string; density: number; edges: number }[] = [];
  for (const p of g.panels) {
    if (p.box[1] >= F) continue;
    const e = edgesOf(p, titleOf(p.id), F);
    tot += e;
    panels.push({ id: p.id, density: densityOf(p, titleOf(p.id)), edges: e });
  }
  return { density: tot / Math.max(1, g.width * F), panels };
}

/** The structural counts (said, weight zero): distinct left and top edges of first-screen panels within 4 px
 *  (Miniukovich G2), the rows, and the imbalance of predicted ink between left and right, top and bottom (Ngo's
 *  balance on ink mass: 0 balanced, 1 all on one side). */
export function structureOf(g: PageGeometry, titleOf: (id: string) => string, fold: number) {
  const first = g.panels.filter((p) => p.box[1] < fold);
  const distinct = (v: number[]) => { let n = 0, last = -1e9; for (const x of [...v].sort((a, b) => a - b)) { if (x - last > 4) n++; last = x; } return n; };
  const align = distinct(first.map((p) => p.box[0])) + distinct(first.map((p) => p.box[1]));
  const rows = new Set(first.map((p) => p.row)).size;
  const cx = g.width / 2, cy = fold / 2;
  let l = 0, r = 0, t = 0, b = 0;
  for (const p of first) {
    const [x, y, w, h] = p.box;
    const hh = Math.max(0, Math.min(fold, y + h) - y);
    const m = edgesOf(p, titleOf(p.id), fold), mx = x + w / 2, my = y + hh / 2;
    if (mx < cx) l += m * (cx - mx); else r += m * (mx - cx);
    if (my < cy) t += m * (cy - my); else b += m * (my - cy);
  }
  const imb = ((Math.abs(l - r) / Math.max(l, r, 1e-9)) + (Math.abs(t - b) / Math.max(t, b, 1e-9))) / 2;
  return { align, rows, imbalance: imb };
}

export const complexity: Term = {
  id: "m7.complexity",
  module: "M7", currency: "C", level: "page", status: "proposed",
  says: "The first screen is no busier than the ceiling: its predicted edge density (a few densities by part role, from the components' skeletons) above c* costs its share of excess.",
  provenance: {
    kind: "inferred",
    sources: ["Saraee, Jalal & Betke 2018 (SAVOIAS)", "Mack & Oliva 2004 (edge density)", "Rosenholtz, Li & Nakano 2007", "Reinecke et al. 2013", "Miniukovich & De Angeli 2015", "comfort.md §1.3, §1.5, §2, §9", "ARCHITECTURE §4.3 M7"],
    dataset: "ergostat renders (chirp copy, 4 widths, light and dark): profile; SAVOIAS: human link, research only, nothing fitted shipped",
    licence: "ours (renders); SAVOIAS images research only",
    shippable: true,
    fitted: P.fitted,
  },
  aspiration: 0,
  eval(x) {
    const g = x.geometry();
    const titleOf = (id: string) => x.ctx.byId.get(id)?.title ?? "";
    const fold = Math.min(g.fold, P.fold);
    const fs = firstScreen(g, titleOf, fold);
    const cstar = P.ceiling;
    const excess = Math.max(0, fs.density - cstar) / cstar;
    const st = structureOf(g, titleOf, fold);
    const top = [...fs.panels].sort((a, b) => b.edges - a.edges || (a.id < b.id ? -1 : 1)).slice(0, 3);
    const tot = fs.panels.reduce((a, p) => a + p.edges, 0) || 1;
    const pm = (v: number) => `${(1000 * v).toFixed(0)}‰`;
    const why = `first screen edge density ${pm(fs.density)} (ceiling ${pm(cstar)})` +
      (excess > 0 ? `, ${Math.round(100 * excess)}% over` : "") +
      `; busiest: ${top.map((p) => `${p.id} ${Math.round((100 * p.edges) / tot)}%`).join(", ")}` +
      `; said, not counted: ${st.align} alignment lines, ${st.rows} rows, ink imbalance ${st.imbalance.toFixed(2)}`;
    return { value: Math.round(excess * 1000), raw: excess, panels: excess > 0 ? top.map((p) => p.id) : [], why };
  },
};

export const M7_TERMS: Term[] = [complexity];
