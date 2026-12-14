/* M5, memory (ARCHITECTURE §4.3 M5; memory.md; the proposal: docs/solver/proposals/m5-memory.md). Three terms, each per
   question (its first answering panel on this layout), in the architecture's currencies:

   - m5.chunks (E, WM-1): what a reader must hold at once to answer the question: each name in force on its panel
     (a filter's narrowing, down the whole chain of writers) whose writer is not beside it, and its own mappings (a
     legend's series, its scales), grouped when the legend sits by its marks. The chance a chunk is lost is the slot
     model's p = max(0, 1 − K / D) with K ≈ 4 (Cowan 2001). Twelve independent stat tiles are not a load of twelve.
   - m5.split (F, WM-3): the look-backs a question costs because what must be read together is apart: for each filter
     narrowing its panel (and a legend away from its marks), nothing within the fovea (2°), rising linearly to one
     look-back by 10°, one more across the fold, half more across an unrelated panel; two fixations a look-back.
   - m5.relearn (F, S-1/S-2/S-3: R): the extra looks, over the next H visits, to re-find the question's panel because it
     moved since this viewer last saw the page: the place learnt (the ACT-R trace, P_loc) is lost when the panel's
     order among the others flips (Misue's orthogonal order; Scarr 2013: scaling keeps it, reflow loses it), less when
     only its row-neighbours change, little when only its form changes at the same place. A panel never looked at
     moves free. Steps to re-find (Cockburn 2007's mixture): P_loc × 1 + (1 − P_loc) × the panels a reading-order
     search passes. The architecture's stability gate weighs a layout's gain against this R.

   Parameters: m5-params.json (declared, with citations; the trace's τ fitted on CC BY data). All three ship
   `proposed` (the status files say which passed their component gate). */

import { degBetween, type GeoPanel, type PageGeometry } from "../geometry";
import type { Term, TermInput } from "../registry";
import type { LayoutDescription, Link, Remembered } from "../description";
import PARAMS from "./m5-params.json";

const WM = PARAMS.wm, SPLIT = PARAMS.split, TRACE = PARAMS.trace, RL = PARAMS.relearn;

// ---------------------------------------------------------------------------------------------------------------
// the location trace (S-1)

/** The base-level sum Σ lag^−d of the sightings, each shifted `shift` visits further back: the most recent 32 exactly,
 *  older ones by Petrov's (2006) approximation, so a long trace costs no more than a short one. */
export function baseSum(lags: number[], shift = 0, d = TRACE.d): number {
  const xs = lags.length > 32 ? [...lags].sort((a, b) => a - b) : lags;
  let s = 0;
  const k = Math.min(32, xs.length);
  for (let i = 0; i < k; i++) { const l = xs[i] + shift; if (l > 0) s += l ** -d; }
  if (xs.length > k) {
    const tk = xs[k - 1] + shift, tn = xs[xs.length - 1] + shift;
    if (tn > tk) s += ((xs.length - k) * (tn ** (1 - d) - tk ** (1 - d))) / ((1 - d) * (tn - tk));
  }
  return s;
}

/** ACT-R base-level activation from the lags (in visits) of each earlier sighting; −∞ with none. */
export function activation(lags: number[], d = TRACE.d): number {
  const s = baseSum(lags, 0, d);
  return s > 0 ? Math.log(s) : -Infinity;
}

const pOfSum = (s: number) => (s > 0 ? 1 / (1 + Math.exp(-(Math.log(s) - TRACE.tau) / TRACE.s)) : 0);

/** The probability the panel's place is retrieved (P_loc), from its sightings' lags. */
export function pLoc(lags: number[]): number {
  return pOfSum(baseSum(lags));
}

/** The panel's sightings, in visits ago: the page's trace when it has one (a materialization folded from panel.seen
 *  events, ARCHITECTURE §7), else one sighting a visit ago when the remembered layout showed it, else none. */
export function sightings(x: TermInput, id: string): number[] {
  const t = x.ctx.page.trace?.[id];
  if (t) return t.filter((l) => l > 0);
  const last = x.ctx.page.last;
  return last && (last.shown ?? last.order).includes(id) ? [1] : [];
}

// ---------------------------------------------------------------------------------------------------------------
// displacement since the last layout (S-2)

interface Spot { rank: number; row: number; col: number; fit?: string }

function spotsOfLast(last: Remembered): Map<string, Spot> {
  const out = new Map<string, Spot>();
  const shown = new Set(last.shown ?? last.order);
  const at = new Map<number, number>();
  let rank = 0;
  for (const id of last.order) {
    if (!shown.has(id) || last.row[id] == null) continue;
    const r = last.row[id], c = at.get(r) ?? 0;
    out.set(id, { rank: rank++, row: r, col: c, fit: last.fit?.[id] });
    at.set(r, c + (last.span[id] ?? 12));
  }
  return out;
}

function spotsOf(d: LayoutDescription): Map<string, Spot> {
  const out = new Map<string, Spot>();
  let rank = 0;
  for (const id of d.order) { const p = d.placed[id]; if (p) out.set(id, { rank: rank++, row: p.row, col: p.col, fit: p.fit }); }
  return out;
}

/** How much of what was learnt of each panel's place this layout breaks (0 kept … 1 lost), and why. */
export function displacement(x: TermInput): Map<string, { moved: number; why: string }> {
  const out = new Map<string, { moved: number; why: string }>();
  const last = x.ctx.page.last;
  if (!last) return out;
  const was = spotsOfLast(last), now = spotsOf(x.d);
  const both = [...now.keys()].filter((id) => was.has(id));
  const sameBand = !last.band || last.band === x.d.band;
  const rowmates = (m: Map<string, Spot>, id: string) => both.filter((j) => j !== id && m.get(j)!.row === m.get(id)!.row).sort().join(",");
  for (const id of both) {
    const a = was.get(id)!, b = now.get(id)!;
    const flips = both.filter((j) => j !== id && (was.get(j)!.rank < a.rank) !== (now.get(j)!.rank < b.rank));
    if (flips.length) { out.set(id, { moved: 1, why: `read in another order (before or after ${flips.slice(0, 2).join(", ")}${flips.length > 2 ? " …" : ""})` }); continue; }
    if (sameBand && rowmates(was, id) !== rowmates(now, id)) { out.set(id, { moved: RL.neighbours, why: "other panels beside it" }); continue; }
    if (a.fit && b.fit && a.fit !== b.fit) { out.set(id, { moved: RL.formChange, why: `drawn ${b.fit} where it was ${a.fit}` }); continue; }
    out.set(id, { moved: 0, why: "" });
  }
  return out;
}

/** Extra looks over the next H visits to re-find a panel moved by `moved` (0..1), its sightings `lags`, at reading rank
 *  `rank` (a reading-order search passes rank + 1 panels to reach it). */
export function relearnCost(lags: number[], moved: number, rank: number, H = RL.H, m = RL.m): number {
  if (!moved || !lags.length) return 0;
  const search = rank + 1;
  let extra = 0, since = 0;                       // Σ i^−d over the visits after the move (1 … k − 1), at the new place
  for (let k = 1; k <= H; k++) {
    if (k > 1) since += (k - 1) ** -TRACE.d;
    const old = baseSum(lags, k - 1);
    const pStay = pOfSum(old + since), pNew = pOfSum(since), pOld = pOfSum(old);
    const stay = pStay + (1 - pStay) * search;
    const move = pNew + (1 - pNew) * search * (1 + m * pOld);
    extra += move - stay;
  }
  return moved * extra;
}

// ---------------------------------------------------------------------------------------------------------------
// what a question's panel needs read with it (the integration graph's edges into it, §4.1)

/** The names in force on a panel, down its chain of writers (each link narrowing it, and the links narrowing those
 *  writers), with the writer that sets each. Deterministic: links in order, no Set iteration that matters. */
export function namesInForce(links: Link[], panel: string): { name: string; writer: string; depth: number }[] {
  const out: { name: string; writer: string; depth: number }[] = [];
  const seen: string[] = [panel];
  let frontier = [panel];
  for (let depth = 1; frontier.length && depth <= 8; depth++) {
    const next: string[] = [];
    for (const l of links) {
      if (!frontier.some((f) => l.readers.includes(f))) continue;
      for (const n of l.names) if (!out.some((o) => o.name === n)) out.push({ name: n, writer: l.writer, depth });
      if (!seen.includes(l.writer)) { seen.push(l.writer); next.push(l.writer); }
    }
    frontier = next;
  }
  return out;
}

const portOfWriter = (w: GeoPanel) => (w.main ?? w.title ?? w).c;
const portOfReader = (r: GeoPanel) => (r.title ?? r).c;

/** One edge's look-backs: 0 within the fovea, linear to 1 by `fullDeg`, +1 across the fold, +0.5 across an unrelated
 *  panel. */
export function lookBacks(a: [number, number], b: [number, number], g: PageGeometry, skip: string[]): { n: number; deg: number; fold: boolean; crosses: string | null } {
  const deg = degBetween(a, b, g.degPerPx);
  let n = Math.min(1, Math.max(0, (deg - SPLIT.foveaDeg) / (SPLIT.fullDeg - SPLIT.foveaDeg)));
  const fold = Math.floor(a[1] / Math.max(1, g.fold)) !== Math.floor(b[1] / Math.max(1, g.fold));
  if (fold) n += SPLIT.fold;
  let crosses: string | null = null;
  for (const p of g.panels) {
    if (skip.includes(p.id)) continue;
    if (segmentHitsBox(a, b, p.box)) { crosses = p.id; break; }
  }
  if (crosses) n += SPLIT.crossing;
  return { n, deg, fold, crosses };
}

function segmentHitsBox(a: [number, number], b: [number, number], box: [number, number, number, number]): boolean {
  // (Liang–Barsky clip of the segment a→b against the box, shrunk by a pixel so touching edges do not count)
  const [x0, y0, w, h] = [box[0] + 1, box[1] + 1, box[2] - 2, box[3] - 2];
  if (w <= 0 || h <= 0) return false;
  const dx = b[0] - a[0], dy = b[1] - a[1];
  let t0 = 0, t1 = 1;
  for (const [p, q] of [[-dx, a[0] - x0], [dx, x0 + w - a[0]], [-dy, a[1] - y0], [dy, y0 + h - a[1]]] as [number, number][]) {
    if (p === 0) { if (q < 0) return false; continue; }
    const r = q / p;
    if (p < 0) { if (r > t1) return false; if (r > t0) t0 = r; } else { if (r < t0) return false; if (r < t1) t1 = r; }
  }
  return t0 < t1;
}

// ---------------------------------------------------------------------------------------------------------------
// the terms

const SRC_WM = ["Cowan 2001 (about 4 chunks)", "Luck & Vogel 1997; Pashler 1988 / Cowan K (the slot form)", "Brady & Alvarez 2011 (grouped items hold as a summary)", "memory.md §1.2 WM-1"];

export const chunks: Term = {
  id: "m5.chunks",
  module: "M5", currency: "E", level: "page", status: "proposed",
  says: "What a question asks the reader to hold at once (each filter in force set away from its panel, its legend's series and scales) beyond about four chunks is a chance the answer is read wrong.",
  provenance: {
    kind: "declared", sources: SRC_WM,
    dataset: "Xu, Adam, Fang & Vogel 2018 change detection (OSF g7txf; the form checked, nothing fitted ships)", licence: "none stated (internal validation only)", shippable: false,
    fitted: "2026-12-06 m5-memory/fit/items.py (K declared 4; the form min(1, K/N) held out by set size)",
  },
  replaces: ["load"],
  eval(x) {
    const g = x.geometry();
    const byQuestion: Record<string, number> = {}, why: string[] = [], panels: string[] = [];
    for (const q of x.questions()) {
      const r = q.answering[0], gp = r ? g.byId.get(r) : undefined;
      if (!gp) continue;
      let held = 0;
      const what: string[] = [];
      for (const n of namesInForce(x.d.links, r)) {
        const w = g.byId.get(n.writer);
        const near = w && n.depth === 1 && degBetween(portOfWriter(w), portOfReader(gp), g.degPerPx) <= WM.colocatedDeg;
        if (!near) { held += 1; what.push(n.name); }
      }
      const own = Math.max(0, x.d.placed[r]?.contribution?.chunks ?? 0);
      const grouped = own > 1 && gp.legend && gp.main && degBetween(gp.legend.c, gp.main.c, g.degPerPx) <= WM.legendNearDeg;
      const ownHeld = own <= 1 ? own : grouped ? 1 + WM.groupDiscount * (own - 1) : own;
      const D = held + ownHeld;
      const p = D > 0 ? Math.max(0, 1 - WM.K / D) : 0;
      byQuestion[q.id] = p;
      if (p > 0) { panels.push(r); why.push(`${q.id}: ${D.toFixed(1)} chunks at once (${what.length ? what.join(", ") + " in force; " : ""}${ownHeld.toFixed(1)} of its own): ${(100 * p).toFixed(0)}% a chunk is lost`); }
    }
    return { value: 0, byQuestion, panels: panels.sort(), why: why.length ? why.slice(0, 4).join("; ") : "every question within about four chunks" };
  },
};

export const split: Term = {
  id: "m5.split",
  module: "M5", currency: "F", level: "page", status: "proposed",
  says: "What must be read together (a filter and what it narrows, a legend and its marks) costs a look back when it is apart: none within the fovea, one by 10°, one more across the fold.",
  provenance: { kind: "declared", sources: ["Chandler & Sweller 1991 (split attention)", "Mayer 2009; Schroeder & Cenkci 2018 (spatial contiguity, g = 0.63)", "Wickens & Carswell 1995 (proximity compatibility)", "memory.md §1.4 WM-3"] },
  replaces: ["placement"],
  eval(x) {
    const g = x.geometry();
    const byQuestion: Record<string, number> = {}, why: string[] = [], panels: string[] = [];
    for (const q of x.questions()) {
      const r = q.answering[0], gp = r ? g.byId.get(r) : undefined;
      if (!gp) continue;
      let n = 0;
      const said: string[] = [];
      for (const l of x.d.links) {
        if (!l.readers.includes(r)) continue;
        const w = g.byId.get(l.writer);
        if (!w) continue;
        const lb = lookBacks(portOfWriter(w), portOfReader(gp), g, [w.id, gp.id]);
        if (lb.n > 0) { n += lb.n; said.push(`${l.writer} ${lb.deg.toFixed(0)}° away${lb.fold ? ", across the fold" : ""}${lb.crosses ? `, past ${lb.crosses}` : ""}`); }
      }
      if (gp.legend && gp.main) {
        const lb = lookBacks(gp.legend.c, gp.main.c, g, g.panels.map((p) => p.id));
        if (lb.n > 0) { n += lb.n; said.push(`its legend ${lb.deg.toFixed(0)}° from its marks`); }
      }
      const f = n * SPLIT.fixPerLookback;
      byQuestion[q.id] = f;
      if (f > 0) { panels.push(r); why.push(`${q.id} (${r}): ${said.join("; ")}: ${f.toFixed(1)} fixations`); }
    }
    return { value: 0, byQuestion, panels: panels.sort(), why: why.length ? why.slice(0, 4).join("; ") : "what is read together is together" };
  },
};

export const relearn: Term = {
  id: "m5.relearn",
  module: "M5", currency: "F", level: "page", status: "proposed",
  says: "Moving a panel the reader has learnt the place of costs the looks to find it again over the next visits, in proportion to how well it was learnt; rescaling it costs almost nothing.",
  provenance: {
    kind: "inferred",
    sources: ["Anderson & Schooler 1991; ACT-R base-level learning (the trace)", "Chun & Jiang 1998 (places learnt over repetitions)", "Scarr, Cockburn, Gutwin & Malacria 2013 (scaling keeps spatial memory, reflow loses it)", "Misue, Eades, Lai & Sugiyama 1995 (orthogonal order)", "Cockburn, Gutwin & Greenberg 2007 (search becomes retrieval)", "memory.md §4.2–4.4"],
    dataset: TRACE.dataset, licence: TRACE.licence, shippable: true, fitted: "2026-12-06 m5-memory/fit/fit_ship_s.py (τ; s chosen on the same set)",
  },
  replaces: ["stability"],
  eval(x) {
    const moves = displacement(x);
    if (![...moves.values()].some((m) => m.moved > 0)) return { value: 0, byQuestion: {}, panels: [], why: x.ctx.page.last ? "nothing moved since it was last seen" : "never seen before: nothing to relearn" };
    const g = x.geometry();
    const byQuestion: Record<string, number> = {}, why: string[] = [], panels: string[] = [];
    for (const q of x.questions()) {
      const r = q.answering[0], gp = r ? g.byId.get(r) : undefined;
      const mv = r ? moves.get(r) : undefined;
      if (!gp || !mv || !mv.moved) { if (r) byQuestion[q.id] = 0; continue; }
      const lags = sightings(x, r);
      const f = relearnCost(lags, mv.moved, gp.rank);
      byQuestion[q.id] = f;
      if (f > 0) { panels.push(r); why.push(`${r}: ${mv.why}; its place known at ${(100 * pLoc(lags)).toFixed(0)}% (${lags.length} sighting${lags.length === 1 ? "" : "s"}): ${f.toFixed(2)} extra looks over ${RL.H} visits`); }
    }
    return { value: 0, byQuestion, panels: panels.sort(), why: why.length ? why.slice(0, 4).join("; ") : "what moved was not yet learnt" };
  },
};

export const M5_TERMS: Term[] = [chunks, split, relearn];
