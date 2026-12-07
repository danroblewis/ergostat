/* The eye models over ELEMENTS, not panels (the owner, 2026-12-06: "The eye tracking seems to only look at entire
   panels. It should look inside the panels ... using a panel-level eye tracking only tells us which of the two panels
   we think a user will look at first. It's not useful.").

   Input: each panel's elements (lib/layout/elements: measured from the drawn page now, predicted before drawing when
   predict.ts lands; the same shape and ids), in one frame whose top is the page's top. Output, on the reader's first
   screen and with the scroll model of readers/viewport.ts:

   - M1 over elements: each leaf element's share of the first 3 s, the fitted UEyes prior at its place on the screen ×
     exp(the fitted content utility of what it is: words, a number, a mark; its size, its line height, its hue);
   - M2 over elements: the fitted gaze chain (m2-paths.ts) with the elements as its states, its first landing M1's
     shares (the chain's own start knows only size and place, M1 also what an element is), in the page's reading order
     (panels row-major, each panel's elements in its component's own order: features.ts `rankElements`), applied only
     within a screen (viewportOf: the first screen, then each screen scrolled to);
   - per panel, its answer elements (features.ts `markAnswers`; a question's own answer is the caller's to set): the
     looks before the eye first lands on one within the glance (B when none is on the first screen), and P(one is
     looked at within the glance), scrolling included. These are the constants the constraint model reads
     (docs/solver/MODEL.md, `looks[p,r,w]` and `seen[p,r,w]`).

   STATUS: proposed, NOT validated at element level. Both models were fitted on UEyes: M1's content model over parts,
   M2's chain over XY-cut boxes (blocks between an element and a panel in size). Applying them to ergostat's elements is
   a transfer with no element-level held-out check yet; the element-level eye data and loaders are coming
   (scratchpad/elements). Until then the numbers are a model's guess, said so wherever they are shown. */

import type { GeoPanel, PageGeometry } from "../geometry";
import type { PanelElements, Box } from "../elements/types";
import { CONTAINERS } from "../elements/types";
import { kindOfRole, pageDataInk, type PageDataInk } from "../elements/features";
import { contentUtility, priorMass } from "./m1-attention";
import { GLANCE_B, reach, ttffWithin, viewportOf, type Chain, type PanelView, type Viewport } from "./m2-paths";
import { elementsOfPage } from "../elements/page";
import type { PanelFacts } from "../description";
import { firstScreenPath } from "./viewport";

/** At most this many elements are states of the chain (the first in reading order): a page of long tables has
 *  thousands of cells, and the glance reaches the first screen's few dozen. */
export const MAX_ELEMENTS = 360;
/** half a degree at 47 px a degree (UEyes' and M2's 0.0213 °/px) */
export const PAD = 24;

export interface ElNode {
  /** `panel|element` */
  id: string;
  panel: string;
  el: string;
  role: string;
  /** in the page's frame (its top at 0) */
  box: Box;
  /** the box the models read: the drawn box, but a thin mark (a line, an edge, a tick) as the ink it draws, a square
   *  of its length × its stroke about its centre, so a diagonal edge is not a big target for its bounding box */
  ink: Box;
  thin: boolean;
  answer: boolean;
}

/** Marks drawn as strokes: what the eye sees of them is their length times their width, not their bounding box. */
export const THIN = new Set(["edge", "line", "threshold", "axis", "tick", "brush", "spark"]);
function inkBox(role: string, b: Box, weight?: number): Box {
  if (!THIN.has(role)) return b;
  const a = Math.max(1, Math.hypot(b[2], b[3])) * Math.max(1.5, (weight ?? 150) / 100);
  const side = Math.sqrt(a), cx = b[0] + b[2] / 2, cy = b[1] + b[3] / 2;
  return [cx - side / 2, cy - side / 2, side, side];
}

export interface ElementEyes {
  nodes: ElNode[];
  /** M1: each first-screen element's share of the first 3 s (the rest: the background) */
  share: Map<string, number>;
  background: number;
  /** M2: the likeliest path over the first screen's elements (ids), the first 8 */
  path: string[];
  view: Viewport;
  /** per panel: its answer elements, the looks before one is first looked at (within B), P(one is looked at within the
   *  glance, scrolling included) */
  answers: Record<string, { ids: string[]; by: "answer" | "content"; looks: number; seen: number }>;
  B: number;
}

const ROLE_FOR: Record<string, string> = { text: "text", number: "value", graphic: "marks" };

/** The elements as nodes in the page's frame, in reading order: panels row-major (by their top, then left), each
 *  panel's elements in their rank; containers left out (the eye lands on what they hold). */
export function nodesOf(ps: PanelElements[], origin: [number, number] = [0, 0]): ElNode[] {
  const panels = [...ps].sort((a, b) => Math.round(a.box[1] / 8) - Math.round(b.box[1] / 8) || a.box[0] - b.box[0]);
  const out: ElNode[] = [];
  for (const p of panels) {
    const els = [...p.elements].sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0));
    for (const e of els) {
      if (CONTAINERS.has(e.role) || e.box[2] <= 0 || e.box[3] <= 0) continue;
      const box: Box = [p.box[0] - origin[0] + e.box[0], p.box[1] - origin[1] + e.box[1], e.box[2], e.box[3]];
      out.push({ id: `${p.panel}|${e.id}`, panel: p.panel, el: e.id, role: e.role, answer: !!e.answer, box,
        ink: inkBox(e.role, box, e.weight), thin: THIN.has(e.role) });
    }
  }
  return out;
}

/** The eye models over a page's elements: width W, first screen V (both in the frame's px). */
export function elementEyes(ps: PanelElements[], W: number, V: number, origin: [number, number] = [0, 0]): ElementEyes {
  const all = nodesOf(ps, origin);
  // (the cap keeps every element on the first screen and the answers, then the rest in reading order)
  const keep = all.filter((n) => n.box[1] < V || n.answer);
  for (const n of all) { if (keep.length >= MAX_ELEMENTS) break; if (!(n.box[1] < V || n.answer)) keep.push(n); }
  const keepSet = new Set(keep.map((n) => n.id));
  const nodes = all.filter((n) => keepSet.has(n.id));
  const byId = new Map<string, ElNode>(nodes.map((n) => [n.id, n]));
  const elOf = new Map<string, PanelElements["elements"][number]>(ps.flatMap((p) => p.elements.map((e) => [`${p.panel}|${e.id}`, e] as [string, typeof e])));
  const g = { width: W, fold: V, height: Math.max(V, ...nodes.map((n) => n.box[1] + n.box[3])),
    panels: nodes.map((n) => ({ id: n.id, box: n.ink, c: [n.ink[0] + n.ink[2] / 2, n.ink[1] + n.ink[3] / 2] }) as unknown as GeoPanel) } as unknown as PageGeometry;
  const view = viewportOf(g);

  // M1 over the first screen's elements (what can be looked at before any scroll)
  const share = new Map<string, number>();
  let sum = 0, covered = 0;
  const w: [string, number][] = [];
  for (const id of view.first.ids) {
    const n = byId.get(id)!, e = elOf.get(id);
    const kind = kindOfRole(n.role as never);
    if (!kind) continue;
    const vis: Box = [n.ink[0], Math.max(0, n.ink[1]), n.ink[2], Math.min(V, n.ink[1] + n.ink[3]) - Math.max(0, n.ink[1])];
    // (the prior's mass over the element and a margin of half a degree about it: a fixation lands within about a degree
    // of what it is on, so a small word or number catches the fixations near it, not only those on its ink; AOI
    // margins, Orquin, Ashby & Clarke 2016. An assumption: M1 was fitted on unpadded parts)
    const x0 = Math.max(0, vis[0] - PAD), y0 = Math.max(0, vis[1] - PAD);
    const m = priorMass("3", W, V, [x0, y0, Math.min(W, vis[0] + vis[2] + PAD) - x0, Math.min(V, vis[1] + vis[3] + PAD) - y0]);
    const u = contentUtility("3", { role: ROLE_FOR[kind], box: vis, font: e?.font, hue: e?.hue ? "warn" : "none" } as never, W);
    if (u === null || m <= 0) continue;
    covered += m;
    const x = m * Math.exp(u);
    w.push([id, x]); sum += x;
  }
  const bg = Math.max(1e-9, 1 - covered);
  for (const [id, x] of w) share.set(id, x / (bg + sum));

  // (where the first look lands: M1's shares, which know what an element is (a number, words, a mark) as well as
  // where it is; the chain's own start knows only size and place. The moves after it are the chain's.)
  const f0 = view.first;
  let z = 0;
  for (const id of f0.ids) z += share.get(id) ?? 0;
  if (z > 0) f0.ids.forEach((id, i) => { f0.p0[i] = (share.get(id) ?? 0) / z; });
  // (and a background state: a fixation lands on no element with M1's background share, as 45% of UEyes' do; without
  // it the chain over-predicts each element's reach: held-out Brier 0.106 against 0.095 with it, scripts/eyes/
  // element_eval.py)
  const bgShare = Math.min(0.95, bg / (bg + sum));
  const f = withBackground(f0, bgShare);
  f0.ids.forEach((id, i) => { const pv = view.panels.get(id); if (pv) pv.pLooked = reach(f, new Set([i]), view.B0); });
  const path = firstScreenPath(f0.ids, f0.p0, f0.P, new Set(f0.ids), 8);

  const answers: ElementEyes["answers"] = {};
  for (const p of ps) {
    // (its marked answer elements; a panel with none marked (a table, a chart drawn without its latest value) is
    // answered by what it shows: its elements but its title and note)
    let ids = nodes.filter((n) => n.panel === p.panel && n.answer).map((n) => n.id);
    const by: "answer" | "content" = ids.length ? "answer" : "content";
    if (!ids.length) ids = nodes.filter((n) => n.panel === p.panel && n.role !== "title" && n.role !== "note").map((n) => n.id);
    if (!ids.length) continue;
    const t = new Set(ids.map((id) => f.ids.indexOf(id)).filter((i) => i >= 0));
    // (the first screen's answers through the chain with its background, those below by their scroll and screen)
    let below = 1;
    for (const id of ids) { const pv = view.panels.get(id); if (pv && pv.need > 0) below *= 1 - pv.pLooked; }
    const seen = 1 - (t.size ? 1 - reach(f, t, view.B0) : 1) * below;
    answers[p.panel] = { ids, by, looks: t.size ? ttffWithin(f, t) : GLANCE_B, seen };
  }
  return { nodes, share, background: bg / (bg + sum), path, view, answers, B: GLANCE_B };
}

/** A chain with a background state (the last): from any element the eye goes to no element with probability `bg`, else
 *  by the chain; from the background back to an element by the start vector. */
export function withBackground(c: Chain, bg: number): Chain {
  const k = c.k, n = k + 1, P = new Float64Array(n * n), p0 = new Float64Array(n);
  for (let i = 0; i < k; i++) {
    for (let j = 0; j < k; j++) P[i * n + j] = (1 - bg) * c.P[i * k + j];
    P[i * n + k] = bg;
  }
  for (let j = 0; j < k; j++) { P[k * n + j] = (1 - bg) * c.p0[j]; p0[j] = (1 - bg) * c.p0[j]; }
  P[k * n + k] = bg; p0[k] = bg;
  return { ids: [...c.ids, "|background"], P, p0, k: n };
}

/** The constants the constraint model reads (docs/solver/MODEL.md §1.6), from PREDICTED elements, so a rendering never
 *  drawn can be priced: per panel, its answer elements' looks and P(seen in the glance), on a laid-out page. */
export function elementConstants(g: PageGeometry, byId: Map<string, PanelFacts>): ElementEyes["answers"] {
  return elementEyes(elementsOfPage(g, byId), g.width, g.fold).answers;
}

/** The page's data-ink from its PREDICTED elements (data ink / all ink, by area: elements/features.ts), the page's and
 *  each panel's, so the solver can weigh a rendering's template words before it draws it. */
export function elementDataInk(g: PageGeometry, byId: Map<string, PanelFacts>): PageDataInk {
  return pageDataInk(elementsOfPage(g, byId));
}

/** One element's viewport facts (on the first screen, the scroll it needs, P(in view), P(looked at)). */
export const elementView = (x: ElementEyes, id: string): PanelView | undefined => x.view.panels.get(id);
