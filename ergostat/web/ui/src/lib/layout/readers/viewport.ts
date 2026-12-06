/* The viewport: what a reader can look at without scrolling (the owner, 2026-12-06: "the panel for 1 crosses below the
   fold so it's impossible for the user to look at that first, that would require a scroll").

   The page opens at the top. The first screen is the band of the page from its top to the viewport's bottom (the
   viewport's real height less whatever the page sits below); only what is in it can be looked at before the reader
   decides to scroll. A panel crossing the fold is partly on it: only its visible part can be looked at. Everything
   below is reached only by scrolling, a decision with an uncertain depth, never by the eye alone.

   Pure functions over boxes and a fold, shared by the explain overlay (src/inspect) and the eye models (M1, M2). */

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
export const MIN_VISIBLE_PX = 48;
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
