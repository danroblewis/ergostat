/* M3 perception (ARCHITECTURE §4.3 M3): three general models of how a reader perceives a page, each fitted or checked
   against published human data (docs/solver/proposals/m3-perception.md has the numbers, the data and the gates):

   1. Reading a value from a chart at a size (Heer, Kong & Agrawala 2009; Heer & Bostock 2010): error is flat above a
      knee in the plot's virtual resolution and rises linearly in log2 below it. The knee follows the precision the
      question needs: K = c · range / precision, c = 0.6 (HKA09: 24 px for 5 of 200 units).
   2. Finding the off thing (Wolfe's guided search; Duncan & Humphreys): a distractor that differs from the target on a
      guiding feature is passed over with probability γ; the rest are searched in random order. Fitted on the Wolfe lab's
      110,000 trials (feature, conjunction, 2-among-5 search): γ colour 0.97, γ orientation 0.60, 86 ms a selection.
   3. Seeing groups (the pure distance law, Kubovy et al. 1998; Claessens & Wagemans 2005): the log-odds of binding with
      one neighbour over another fall linearly with the ratio of their distances, 10.3 per unit of ratio; an alignment
      adds about 1.08.

   Pure functions of numbers: no page, no data values, no DOM. The terms (terms.ts) read them. Every constant names its
   source and whether it was fitted, checked or declared (invariant 11). */

/** The constants, with their provenance. */
export const M3 = {
  read: {
    /** pixels per needed unit at the knee: K = c · range / precision. HKA09: 24 px for precision 5 of a 200 range
     *  (c = 0.6, the authors' own regression); across papers it predicts Heer & Bostock 2010's 40 px rise (1.0 to 1.2
     *  units against 1.19 observed; RMSE 0.36 against a size-blind 0.91, noise 0.54). Declared from the paper. */
    c: 0.6,
    /** error added per halving below the knee, as a share of the axis range: 3.5 units of 200 (HKA09 follow-up; 4.1 in
     *  the main experiment) */
    slope: 3.5 / 200,
    /** the precision a reader is asked for when reading a value off a time chart, as a share of its range: HKA09's
     *  "within 5 of 200" (declared; a page's own questions may say otherwise) */
    precision: 1 / 40,
  },
  search: {
    /** ms a selection (a fitted parameter: the unguided 2-among-5 search's present slope × 2; 70 to 105 over halves) */
    tSel: 86,
    /** the chance a distractor of another hue is passed over (fitted on the feature search; 0.95 to 0.99 over halves) */
    gammaColour: 0.97,
    /** one of another orientation, or shape alone (fitted on the conjunction search; 0.47 to 0.75) */
    gammaOrient: 0.6,
    /** ms a fixation (Rayner 1998: about 250 ms in scene viewing; a declared conversion) */
    fixationMs: 250,
    /** a red mark too thin to be seen in the periphery guides only within about 2.5° of where the eye is (the
     *  research's gap-peripheral report: red in thin strokes is not seen beyond 2 to 3°). Declared, unverified. */
    thinRedRadiusDeg: 2.5,
  },
  group: {
    /** log-odds per unit of distance ratio (Claessens & Wagemans 2005, pooled; observers 6.8 to 16.8) */
    s: 10.3,
    /** log-odds an alignment adds (Claessens & Wagemans 2005, 1.05 to 1.10: "odds by a factor of almost three") */
    align: 1.08,
    /** a shared heading or rule around both: common region (Palmer 1992: it overrides proximity). Declared, unfitted. */
    region: 3,
  },
  /** degrees of visual angle per CSS px (CSS Values 4's reference pixel) */
  degPerPx: 0.0213,
} as const;

const SQRT_HALF_PI = Math.sqrt(Math.PI / 2);

/** The standard normal CDF (Abramowitz & Stegun 26.2.17, |error| < 7.5e-8). */
export function phi(x: number): number {
  const t = 1 / (1 + 0.2316419 * Math.abs(x));
  const d = 0.3989422804014327 * Math.exp((-x * x) / 2);
  const p = d * t * (0.31938153 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))));
  return x >= 0 ? 1 - p : p;
}

/** P(|e| > tol) for a half-normal error of mean m. */
const beyond = (m: number, tol: number) => (m <= 0 ? 0 : 2 * (1 - phi(tol / (m * SQRT_HALF_PI))));

/** The knee in px for a question that needs `precision` (a share of the axis range). */
export const knee = (precision: number = M3.read.precision) => M3.read.c / precision;

/** Mean error added by drawing a plot `heightPx` tall (× bands, mirrored), as a share of its range: zero above the
 *  knee, `slope` a halving below it. */
export function readError(heightPx: number, precision: number = M3.read.precision, bands = 1, mirrored = false): number {
  const v = Math.max(0.5, heightPx) * bands * (mirrored ? 2 : 1);
  return M3.read.slope * Math.max(0, Math.log2(knee(precision) / v));
}

/** The chance a value read off this plot misses the precision asked because of the plot's size: P(|e| > tol) at this
 *  height less P(|e| > tol) above the knee, where a reader above the knee misses by `tol` on average (the tolerance is
 *  what a reader achieves at a good size) and errors are half-normal. 0 at or above the knee; about 0.21 one halving
 *  below it. A reader asked only which of two is larger, or which way it goes, loses nothing to size (HKA09: 96 to 98%
 *  at every height): those questions call nothing here. */
export function misread(heightPx: number, precision: number = M3.read.precision, bands = 1, mirrored = false): number {
  const add = readError(heightPx, precision, bands, mirrored);
  if (add <= 0) return 0;
  return beyond(precision + add, precision) - beyond(precision, precision);
}

/** A class of things on the screen the eye might select while looking for an off mark: how many, and how they differ
 *  from it. `hue`: another hue than the target's (grey ink, amber, the blue accent); `same`: the target's own hue. */
export interface Distractors { count: number; differs: "hue" | "shape" | "none" }

/** Expected selections before the off mark is found (target present: random order among the candidates the guidance
 *  leaves). */
export function selections(distractors: Distractors[]): number {
  let cand = 0;
  for (const d of distractors) {
    const g = d.differs === "hue" ? M3.search.gammaColour : d.differs === "shape" ? M3.search.gammaOrient : 0;
    cand += d.count * (1 - g);
  }
  return (cand + 2) / 2;
}

/** Selections as fixations (86 ms a selection over 250 ms a fixation: about 2.9 selections a fixation, against the
 *  architecture's unvalidated 4 to 5). */
export const selectionsToFixations = (k: number) => (k * M3.search.tSel) / M3.search.fixationMs;

/** The log-odds a reader binds a panel with its intended neighbour rather than with a competitor, from the two
 *  edge-to-edge gaps and whether each pair is aligned or shares a region. Distances below 1 px count as 1. */
export function bindLogOdds(gapIntended: number, gapCompetitor: number, alignIntended = false, alignCompetitor = false,
  regionIntended = false, regionCompetitor = false): number {
  const a = Math.max(1, gapIntended), b = Math.max(1, gapCompetitor);
  // (the law is in the ratio of the longer to the shorter, either way round: symmetric about equal gaps)
  const prox = b >= a ? M3.group.s * (b / a - 1) : -M3.group.s * (a / b - 1);
  return prox + M3.group.align * (+alignIntended - +alignCompetitor) + M3.group.region * (+regionIntended - +regionCompetitor);
}

export const logistic = (x: number) => 1 / (1 + Math.exp(-x));
