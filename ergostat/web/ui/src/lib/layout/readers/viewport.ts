/* The viewport: what a reader can look at without scrolling (the owner, 2026-12-06: "the panel for 1 crosses below the
   fold so it's impossible for the user to look at that first, that would require a scroll").

   The page opens at the top. The first screen is the band of the page from its top to the viewport's bottom (the
   viewport's real height less whatever the page sits below); only what is in it can be looked at before the reader
   decides to scroll. A panel crossing the fold is partly on it: only its visible part can be looked at. Everything
   below is reached only by scrolling, a decision with an uncertain depth, never by the eye alone.

   Scrolling (viewport-params.json, fitted on GazeMining; proposed, not validated: see docs/solver/proposals/m2-paths.md
   "The viewport"): D(t), the deepest scroll by t seconds after the page shows, in viewport heights. A reader who scrolls
   at all (1 − q0) starts at S ~ Exp(mean τ) and goes down at a rate r ~ Exp(mean ρ) screens a second:
     P(D(t) ≥ d) = (1 − q0) ∫₀ᵗ e^(−s/τ)/τ · e^(−d / (ρ (t − s))) ds.
   A panel is in view once its lookable part is (`need`, in viewport heights of scroll).

   Pure functions over boxes and a fold, shared by the explain overlay (src/inspect) and the eye models (M1, M2). */

import VP from "./viewport-params.json";

export const SCROLL = { tau: VP.tau, rho: VP.rho, q0: VP.q0 };

/** Where a box [x, y, w, h] (page px, the page's top at 0) lies against the first screen [0, fold). */
export interface OnScreen {
  /** "full": wholly on the first screen; "part": crosses the fold; "below": wholly below it */
  where: "full" | "part" | "below";
  /** the visible part's top and height on the first screen (0 when below) */
  top: number;
  visible: number;
  /** the visible part's share of the box's height */
  frac: number;
}

export function onScreen(box: readonly [number, number, number, number] | readonly number[], fold: number): OnScreen {
  const y = box[1], h = Math.max(0, box[3]);
  const top = Math.max(0, y), bot = Math.min(fold, y + h);
  const visible = Math.max(0, bot - top);
  const frac = h > 0 ? visible / h : 0;
  const where = visible <= 0 ? "below" : y + h <= fold + 0.5 ? "full" : "part";
  return { where, top: visible > 0 ? top : 0, visible, frac };
}

/** The least of a panel that must be on the first screen for it to be looked at there: 48 px (about two lines of text
 *  and a title; under it a sliver of border is all that shows), or the whole panel when it is shorter. */
export const MIN_VISIBLE_PX = VP.minVisiblePx;
export const lookable = (s: OnScreen, h: number) => s.visible >= Math.min(MIN_VISIBLE_PX, Math.max(1, h));

/** The likeliest gaze path over the first screen only: the chain conditioned on staying on it (its start and each
 *  row renormalised over the panels that can be looked at), from the likeliest first landing, each step to the
 *  likeliest panel not yet looked at. A panel off the first screen is never a stop. */
export function firstScreenPath(ids: string[], p0: ArrayLike<number>, P: ArrayLike<number>, on: Set<string>, max = 8): string[] {
  const k = ids.length, idx: number[] = [];
  for (let i = 0; i < k; i++) if (on.has(ids[i])) idx.push(i);
  if (!idx.length) return [];
  let at = idx[0];
  for (const i of idx) if (p0[i] > p0[at]) at = i;
  const path = [at];
  while (path.length < Math.min(idx.length, max)) {
    let nx = -1;
    for (const j of idx) if (!path.includes(j) && (nx < 0 || P[at * k + j] > P[at * k + nx])) nx = j;
    if (nx < 0) break;
    path.push(nx); at = nx;
  }
  return path.map((i) => ids[i]);
}

/** The first screen's height in a host element's own coordinates: the viewport's bottom at the page's opening
 *  scroll (the top), less where the host starts in the document. The window scrolls the page here. */
export function foldIn(hostTopInDocument: number, viewportHeight: number): number {
  return Math.max(0, viewportHeight - hostTopInDocument);
}

/** P(D(t) ≥ d): the chance the reader has scrolled at least d viewport heights by t seconds (d ≤ 0: 1). Midpoint rule,
 *  96 steps (the fit's own), memoised. */
const DEPTH = new Map<string, number>();
export function pDepth(t: number, d: number): number {
  if (d <= 0) return 1;
  if (t <= 0) return 0;
  const key = `${t.toFixed(3)}|${d.toFixed(4)}`;
  const hit = DEPTH.get(key);
  if (hit !== undefined) return hit;
  const { tau, rho, q0 } = SCROLL, n = 96, h = t / n;
  let s = 0;
  for (let i = 0; i < n; i++) {
    const u = (i + 0.5) * h;
    s += (Math.exp(-u / tau) / tau) * Math.exp(-d / (rho * (t - u))) * h;
  }
  const v = (1 - q0) * s;
  if (DEPTH.size > 4096) DEPTH.clear();
  DEPTH.set(key, v);
  return v;
}

/** The scroll a box needs before it can be looked at, in viewport heights (0: lookable on the first screen). */
export function needOf(box: readonly number[], fold: number): number {
  if (fold <= 0) return Infinity;
  const y = box[1], h = Math.max(1, box[3]);
  return Math.max(0, (y + Math.min(MIN_VISIBLE_PX, h) - fold) / fold);
}

/** The chance a box comes into view (enough of it to look at) within t seconds. */
export const pInView = (box: readonly number[], fold: number, t: number) => pDepth(t, needOf(box, fold));

/** Expected seconds of [0, t] with the reader scrolled at least d (the time a box needing d is in view, its being
 *  scrolled past within a glance neglected). Midpoint rule, 24 steps. */
export function timeInView(t: number, d: number): number {
  if (d <= 0) return t;
  const n = 24, h = t / n;
  let s = 0;
  for (let i = 0; i < n; i++) s += pDepth((i + 0.5) * h, d) * h;
  return s;
}

/** The first screen's height for a page drawn in `el`: the viewport's height less where the page starts in the
 *  document (the page opens at its top). Before the page is in the document, the header's usual height is assumed. */
export function firstScreenOf(el: Element | null | undefined): number {
  if (typeof window === "undefined") return 780;
  const top = el ? el.getBoundingClientRect().top + window.scrollY : 120;
  return Math.max(200, Math.round(window.innerHeight - top));
}
