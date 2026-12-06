/* M2, eye paths (ARCHITECTURE §4.3 M2, eye-scanpaths.md §3.3): where the eye goes NEXT, as a chain over the page's
   panels. The chance of moving from panel i to panel j is a conditional logit (McFadden 1974) of j's size, the
   distance and direction of the jump, whether j is next (or previous) in reading order, whether the two line up, a
   stay on i, and j's place on the page:

     u(i→j) = β·[log area_j, dist°(i,j), right, down, next_read, prev_read, aligned, self, x_j / W, y_j / fold]
     P[i][j] = exp u(i→j) / Σ_m exp u(i→m)          start: p0[j] ∝ exp γ·[log area_j, x_j / W, y_j / fold, first, °from centre]

   fitted by maximum likelihood on UEyes (Jiang et al., CHI 2023; CC BY 4.0) web and desktop scanpaths over XY-cut boxes
   (m2-params.json: dataset, date, numbers). From the chain, by absorbing-chain algebra (Kemeny & Snell 1960):
   - m2.ttff (F): per question, the expected fixations before the eye first lands on one of its answering panels,
     counted within the glance budget, E[min(T, B)] (the quantity the card checked calibrated: 11.5 predicted, 11.5
     observed on UEyes), with those panels absorbing; the gate's order statistic was this truncated form; t = (I − Q)⁻¹·1 untruncated is `ttff`;
   - m2.reach (E): per question, 1 − P(one of them is reached within the glance budget B = 15 fixations): the start
     vector propagated B − 1 steps through Q;
   - m2.order (E): per question, the chance the eye reaches one of its answering panels before the filter that narrows
     it (a reader read as if unnarrowed), both absorbing, noisy-OR over its filters.
   One chain per candidate, memoised on its geometry, so the three cost one build. General reader psychology fitted
   on strangers' free viewing (the transfer risk, ARCHITECTURE §9): never a rule for a page.

   THE VIEWPORT (the owner, 2026-12-06: a gaze stop numbered 1 on a panel below the fold). UEyes' stimuli are single
   screenshots, each seen whole on one screen: the chain is fitted, and its gate passed, only within one screen. So it is
   applied only within one: the first screen (the page from its top to the fold) is where the glance starts, and a panel
   below it is looked at only once the reader has scrolled to it (readers/viewport.ts: a scroll-depth model fitted on
   GazeMining, proposed). `viewportOf` gives, per panel: on the first screen fully, partly or not; the scroll it needs;
   P(in view within the glance); P(looked at within the glance) = P(in view) × the chain over the screen it is seen on,
   run for the fixations that screen gets. The terms read those, never the whole-page chain extrapolated past the fold.
   All three are proposed: their one-screen gates do not cover pages taller than a screen (status files). */

import type { GeoPanel, PageGeometry } from "../geometry";
import type { Term, TermInput } from "../registry";
import params from "./m2-params.json";
import m1 from "./m1-params.json";
import { lookable, needOf, onScreen, pDepth, timeInView, MIN_VISIBLE_PX } from "./viewport";

const BETA = params.beta, GAMMA = params.gamma;
/** the glance budget the reach is counted in (fixations): the owner's 15–30, the low end, where UEyes checks it */
export const GLANCE_B = params.B;
const DEG = 0.0213;
/** fixations a second (UEyes: the mean count in 7 s, m1-params.json) and the glance in seconds: the budget B's length */
export const FIX_PER_S = (m1 as { fixations: Record<string, number> }).fixations["7"] / 7;
export const GLANCE_S = GLANCE_B / FIX_PER_S;

export interface Chain {
  ids: string[];
  /** k × k, row-major: P[i*k + j] */
  P: Float64Array;
  /** where the first fixation lands */
  p0: Float64Array;
  k: number;
}

const CHAINS = new WeakMap<PageGeometry, Chain>();

/** The fitted gaze chain over a page's placed panels with an area (in reading order), memoised per geometry. Fitted on
 *  one-screen stimuli: a panel below the fold is reached here by extrapolating the fitted fall-off with y / fold (no
 *  scroll is modelled; scrolling is M6's action). */
export function chainOf(g: PageGeometry): Chain {
  const hit = CHAINS.get(g);
  if (hit) return hit;
  // (a panel with no area, a folded or empty one, is nowhere to look: it is not a state of the chain)
  const ps: GeoPanel[] = g.panels.filter((p) => p.box[2] > 0 && p.box[3] > 0);
  const k = ps.length, W = g.width || 1, H = g.fold || 780;
  const la = ps.map((p) => Math.log(Math.max(1, p.box[2] * p.box[3]) / (W * H)));
  const P = new Float64Array(k * k), p0 = new Float64Array(k);
  const u = new Float64Array(k);
  for (let i = 0; i < k; i++) {
    const a = ps[i];
    let mx = -Infinity;
    for (let j = 0; j < k; j++) {
      const b = ps[j];
      const dx = b.c[0] - a.c[0], dy = b.c[1] - a.c[1], d = Math.hypot(dx, dy);
      let v = BETA[0] * la[j] + BETA[1] * d * DEG + BETA[8] * (b.c[0] / W) + BETA[9] * (b.c[1] / H);
      if (i === j) v += BETA[7];
      else {
        if (d > 0) v += BETA[2] * (dx / d) + BETA[3] * (dy / d);
        if (j === i + 1) v += BETA[4];
        if (j === i - 1) v += BETA[5];
        const vo = Math.max(0, Math.min(a.box[1] + a.box[3], b.box[1] + b.box[3]) - Math.max(a.box[1], b.box[1])) / Math.max(1, Math.min(a.box[3], b.box[3]));
        const ho = Math.max(0, Math.min(a.box[0] + a.box[2], b.box[0] + b.box[2]) - Math.max(a.box[0], b.box[0])) / Math.max(1, Math.min(a.box[2], b.box[2]));
        if (vo > 0.5 || ho > 0.5) v += BETA[6];
      }
      u[j] = v;
      if (v > mx) mx = v;
    }
    let s = 0;
    for (let j = 0; j < k; j++) { const e = Math.exp(u[j] - mx); P[i * k + j] = e; s += e; }
    for (let j = 0; j < k; j++) P[i * k + j] /= s;
  }
  let mx = -Infinity;
  for (let j = 0; j < k; j++) {
    const b = ps[j];
    u[j] = GAMMA[0] * la[j] + GAMMA[1] * (b.c[0] / W) + GAMMA[2] * (b.c[1] / H) + (j === 0 ? GAMMA[3] : 0) +
      GAMMA[4] * Math.hypot(b.c[0] - W / 2, b.c[1] - H / 2) * DEG;
    if (u[j] > mx) mx = u[j];
  }
  let s = 0;
  for (let j = 0; j < k; j++) { p0[j] = Math.exp(u[j] - mx); s += p0[j]; }
  for (let j = 0; j < k; j++) p0[j] /= s;
  const c: Chain = { ids: ps.map((p) => p.id), P, p0, k };
  CHAINS.set(g, c);
  return c;
}

/** Expected fixations before the first one on any of `target` (indices): (I − Q) t = 1 over the other states, by
 *  Gaussian elimination with partial pivoting; π0ᵀ t (a start on a target counts 0). */
export function ttff(c: Chain, target: Set<number>): number {
  const k = c.k, idx: number[] = [];
  for (let i = 0; i < k; i++) if (!target.has(i)) idx.push(i);
  const n = idx.length;
  if (!target.size) return Infinity;
  if (!n) return 0;
  const A = new Float64Array(n * (n + 1));
  for (let r = 0; r < n; r++) {
    for (let q = 0; q < n; q++) A[r * (n + 1) + q] = (r === q ? 1 : 0) - c.P[idx[r] * k + idx[q]];
    A[r * (n + 1) + n] = 1;
  }
  for (let col = 0; col < n; col++) {
    let piv = col;
    for (let r = col + 1; r < n; r++) if (Math.abs(A[r * (n + 1) + col]) > Math.abs(A[piv * (n + 1) + col])) piv = r;
    if (piv !== col) for (let q = 0; q <= n; q++) { const t = A[col * (n + 1) + q]; A[col * (n + 1) + q] = A[piv * (n + 1) + q]; A[piv * (n + 1) + q] = t; }
    const d = A[col * (n + 1) + col];
    if (Math.abs(d) < 1e-12) return Infinity;
    for (let r = 0; r < n; r++) {
      if (r === col) continue;
      const f = A[r * (n + 1) + col] / d;
      if (f) for (let q = col; q <= n; q++) A[r * (n + 1) + q] -= f * A[col * (n + 1) + q];
    }
  }
  let e = 0;
  for (let r = 0; r < n; r++) e += c.p0[idx[r]] * (A[r * (n + 1) + n] / A[r * (n + 1) + r]);
  return e;
}

/** Expected fixations spent before the first one on any of `target`, counted within the glance budget:
 *  E[min(T, B)] = Σ_{n<B} P(T > n), the start vector propagated with the targets absorbing. A question with no
 *  answering panel spends the whole budget (B), so taking an answer off the page never makes it cheaper to find (the
 *  untruncated t can reach 4B for a panel far down, more than a missing answer's B: the search then folded panels to
 *  save looking; integration, 2026-12-06). Beyond B the miss is m2.reach's, in E. */
export function ttffWithin(c: Chain, target: Set<number>, B = GLANCE_B): number {
  const k = c.k, P = c.P, live = new Uint8Array(k);
  let v = new Float64Array(k), w = new Float64Array(k);
  let alive = 0;
  for (let i = 0; i < k; i++) { live[i] = target.has(i) ? 0 : 1; v[i] = live[i] ? c.p0[i] : 0; alive += v[i]; }
  let e = alive;
  for (let n = 1; n < B; n++) {
    w.fill(0);
    for (let i = 0; i < k; i++) {
      const vi = v[i];
      if (!vi) continue;
      const o = i * k;
      for (let j = 0; j < k; j++) w[j] += vi * P[o + j];
    }
    alive = 0;
    for (let j = 0; j < k; j++) { if (!live[j]) w[j] = 0; alive += w[j]; }
    const t = v; v = w; w = t;
    e += alive;
  }
  return e;
}

/** P(any of `target` is fixated within the first B fixations): the start vector propagated through the chain with the
 *  targets absorbing (their mass removed), B − 1 steps. */
export function reach(c: Chain, target: Set<number>, B = GLANCE_B): number {
  const k = c.k, P = c.P, live = new Uint8Array(k);
  let v = new Float64Array(k), w = new Float64Array(k);
  for (let i = 0; i < k; i++) { live[i] = target.has(i) ? 0 : 1; v[i] = live[i] ? c.p0[i] : 0; }
  for (let n = 1; n < B; n++) {
    w.fill(0);
    for (let i = 0; i < k; i++) {
      const vi = v[i];
      if (!vi) continue;
      const o = i * k;
      for (let j = 0; j < k; j++) w[j] += vi * P[o + j];
    }
    for (let j = 0; j < k; j++) if (!live[j]) w[j] = 0;
    const t = v; v = w; w = t;
  }
  let alive = 0;
  for (let i = 0; i < k; i++) alive += v[i];
  return 1 - alive;
}

/** P(the eye reaches one of `first` before any of `second`): both absorbing; the absorption probabilities into
 *  `first`, h = (I − Q)⁻¹ R·1, from the start (a start on either set decides it). Propagated to convergence
 *  (≤ 200 steps or mass < 1e-9), so no matrix inverse is needed. */
export function before(c: Chain, first: Set<number>, second: Set<number>): number {
  const k = c.k;
  let pf = 0, rest = 0;
  let v = new Float64Array(k), w = new Float64Array(k);
  for (let i = 0; i < k; i++) {
    if (first.has(i)) pf += c.p0[i];
    else if (!second.has(i)) { v[i] = c.p0[i]; rest += v[i]; }
  }
  for (let n = 0; n < 200 && rest > 1e-9; n++) {
    w.fill(0);
    for (let i = 0; i < k; i++) {
      const vi = v[i];
      if (!vi) continue;
      for (let j = 0; j < k; j++) {
        const m = vi * c.P[i * k + j];
        if (first.has(j)) pf += m;
        else if (!second.has(j)) w[j] += m;
      }
    }
    const t = v; v = w; w = t;
    rest = 0;
    for (let i = 0; i < k; i++) rest += v[i];
  }
  return pf + rest / 2;
}

const PROV = {
  kind: "inferred" as const,
  sources: ["Stark & Ellis 1981 (scanpath theory)", "McFadden 1974 (conditional logit)", "Kemeny & Snell 1960 (absorbing chains)",
    "Jiang et al., CHI 2023 (UEyes)", "eye-scanpaths.md §3.3", "ARCHITECTURE §4.3 M2"],
  dataset: "UEyes web+desktop", licence: "CC BY 4.0", shippable: true, fitted: `${params.fitted} (readers/m2-params.json)`,
};

/** A page's band [top, top + V) as a one-screen geometry: each panel with enough of it in the band, clipped to it and
 *  moved to the band's own coordinates (its reading order kept). This is the setting the chain was fitted in. */
function bandOf(g: PageGeometry, top: number, V: number): PageGeometry {
  const panels: GeoPanel[] = [];
  for (const p of g.panels) {
    const [x, y, w, h] = p.box;
    if (w <= 0 || h <= 0) continue;
    const a = Math.max(y, top), b = Math.min(y + h, top + V);
    if (b - a < Math.min(MIN_VISIBLE_PX, h)) continue;
    const box: [number, number, number, number] = [x, a - top, w, b - a];
    panels.push({ ...p, box, c: [x + w / 2, a - top + (b - a) / 2] });
  }
  return { ...g, fold: V, panels };
}

export interface PanelView {
  /** on the first screen wholly, partly (crossing the fold: only its visible part), or below it */
  on: "full" | "part" | "below";
  /** its share on the first screen */
  frac: number;
  /** the scroll it needs before it can be looked at (viewport heights; 0: on the first screen) */
  need: number;
  /** P(in view within the glance), P(looked at within the glance) */
  pInView: number;
  pLooked: number;
  /** the fixations the screen it is seen on gets in the glance */
  fixations: number;
}
export interface Viewport {
  fold: number;
  /** the glance, seconds (B fixations at UEyes' rate) */
  glance: number;
  /** the chain over the first screen only, and the fixations the first screen gets before the reader scrolls on */
  first: Chain;
  B0: number;
  panels: Map<string, PanelView>;
}

const VIEWS = new WeakMap<PageGeometry, Viewport>();
const clampB = (f: number) => Math.max(1, Math.min(GLANCE_B, Math.round(f)));
/** The viewport-aware reading of a page (memoised per geometry). */
export function viewportOf(g: PageGeometry): Viewport {
  const hit = VIEWS.get(g);
  if (hit) return hit;
  const V = g.fold || 780, T = GLANCE_S;
  const first = chainOf(bandOf(g, 0, V));
  // (the first screen's fixations: the glance less the time the reader has scrolled half a screen or more)
  const B0 = clampB(FIX_PER_S * (T - timeInView(T, 0.5)));
  const panels = new Map<string, PanelView>();
  const bands = new Map<number, Chain>();
  for (const p of g.panels) {
    const [, y, w, h] = p.box;
    if (w <= 0 || h <= 0) continue;
    const s = onScreen(p.box, V), need = needOf(p.box, V);
    if (lookable(s, h)) {
      const i = first.ids.indexOf(p.id);
      panels.set(p.id, { on: s.where, frac: s.frac, need: 0, pInView: 1, fixations: B0, pLooked: i < 0 ? 0 : reach(first, new Set([i]), B0) });
      continue;
    }
    const pv = pDepth(T, need);
    let pLooked = 0, fx = 0;
    if (pv > 1e-4) {
      // (seen on the screen half a screen past where it first shows, or with its top at the viewport's top if sooner)
      const top = Math.max(0, Math.round(Math.min(y, need * V + V / 2) / 24) * 24);
      let c = bands.get(top);
      if (!c) { c = chainOf(bandOf(g, top, V)); bands.set(top, c); }
      const i = c.ids.indexOf(p.id);
      fx = clampB(FIX_PER_S * timeInView(T, need) / pv);
      if (i >= 0) pLooked = pv * reach(c, new Set([i]), fx);
    }
    panels.set(p.id, { on: s.where, frac: s.frac, need, pInView: pv, fixations: fx, pLooked });
  }
  const v: Viewport = { fold: V, glance: T, first, B0, panels };
  VIEWS.set(g, v);
  return v;
}

/** P(none of `ids` is looked at within the glance): the first screen's ones through its chain together, each below
 *  the fold by its own scroll and screen (independent). */
export function missedOf(v: Viewport, ids: string[]): number {
  const on = new Set<number>();
  let below = 1;
  for (const id of ids) {
    const pv = v.panels.get(id);
    if (!pv) continue;
    if (pv.need === 0) { const i = v.first.ids.indexOf(id); if (i >= 0) on.add(i); }
    else below *= 1 - pv.pLooked;
  }
  return (on.size ? 1 - reach(v.first, on, v.B0) : 1) * below;
}

const at = (c: Chain, ids: string[]) => new Set(ids.map((id) => c.ids.indexOf(id)).filter((i) => i >= 0));
const r2 = (v: number) => Math.round(v * 100) / 100;

export const ttffTerm: Term = {
  id: "m2.ttff", module: "M2", currency: "F", level: "page", status: "proposed",
  says: "Expected fixations before the eye first lands on a panel that answers each question, counted within the glance budget (E[min(T, 15)]), from a gaze-transition chain over the first screen's boxes fitted on UEyes (one-screen screenshots); an answer only below the fold counts the whole budget.",
  provenance: PROV,
  eval(x: TermInput) {
    const g = x.geometry(), c = viewportOf(g).first, byQuestion: Record<string, number> = {}, why: string[] = [], qs: string[] = [];
    for (const q of x.questions()) {
      if (q.weight <= 0) continue;
      const t = at(c, q.answering);
      // (no answering panel on the first screen: the whole glance spent before scrolling, not found there; the chance
      // it is found after scrolling is m2.reach's, the action M6's)
      const f = t.size ? ttffWithin(c, t) : GLANCE_B;
      byQuestion[q.id] = r2(f);
      qs.push(q.id);
    }
    const worst = Object.entries(byQuestion).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).slice(0, 3);
    for (const [q, f] of worst) why.push(`${q} ≈ ${f} fixations`);
    return { value: 0, byQuestion, panels: [], questions: qs, why: worst.length ? `slowest to find: ${why.join("; ")}` : "no question to find" };
  },
};

export const reachTerm: Term = {
  id: "m2.reach", module: "M2", currency: "E", level: "page", status: "proposed", failure: "unseen",
  says: "The chance no panel answering a question is looked at within the glance (15 fixations): on the first screen by the same chain, below the fold only after scrolling to it (a scroll-depth model, proposed).",
  provenance: PROV,
  eval(x: TermInput) {
    const g = x.geometry(), v = viewportOf(g), byQuestion: Record<string, number> = {}, qs: string[] = [], missed: string[] = [];
    for (const q of x.questions()) {
      if (q.weight <= 0) continue;
      const p = missedOf(v, q.answering);
      byQuestion[q.id] = Math.round(p * 1000) / 1000;
      qs.push(q.id);
      if (p > 0.1) missed.push(`${q.id} ${Math.round(p * 100)}%`);
    }
    return { value: 0, byQuestion, panels: [], questions: qs,
      why: missed.length ? `likely missed within ${GLANCE_B} fixations: ${missed.slice(0, 4).join("; ")}` : `every question reached within ${GLANCE_B} fixations (≥ 90%)` };
  },
};

export const orderTerm: Term = {
  id: "m2.order", module: "M2", currency: "E", level: "page", status: "proposed",
  says: "The chance the eye reaches a reader before the filter that narrows it (read as if unnarrowed), from the same chain over the first screen; what is only below the fold comes after what is on it.",
  provenance: { ...PROV, sources: [...PROV.sources, "eye-scanpaths.md §6 G2"] },
  replaces: ["placement"],
  eval(x: TermInput) {
    const g = x.geometry(), v = viewportOf(g), c = v.first, byQuestion: Record<string, number> = {}, panels = new Set<string>(), why: string[] = [];
    const qOf = new Map<string, string[]>();
    for (const q of x.questions()) for (const id of q.answering) qOf.set(id, [...(qOf.get(id) || []), q.id]);
    // (on the first screen, the chain says which is seen first; one on it and one below: the one on it; both below:
    // not modelled, an even chance)
    for (const l of x.d.links) {
      const w = at(c, [l.writer]);
      if (!v.panels.has(l.writer)) continue;
      for (const r of l.readers) {
        const rr = at(c, [r]);
        if (!v.panels.has(r)) continue;
        const p = w.size && rr.size ? before(c, rr, w) : rr.size ? 1 : w.size ? 0 : 0.5;
        for (const q of qOf.get(r) || []) byQuestion[q] = 1 - (1 - (byQuestion[q] ?? 0)) * (1 - p);
        if (p > 0.5) { panels.add(r); if (why.length < 3) why.push(`${r} before its filter ${l.writer} ${Math.round(p * 100)}%`); }
      }
    }
    for (const q of Object.keys(byQuestion)) byQuestion[q] = Math.round(byQuestion[q] * 1000) / 1000;
    return { value: 0, byQuestion, panels: [...panels].sort(), questions: Object.keys(byQuestion).sort(),
      why: x.d.links.length ? (why.length ? why.join("; ") : "each filter is likelier seen before what it narrows") : "no filter on the page" };
  },
};

export const PATHS: Term[] = [ttffTerm, reachTerm, orderTerm];
