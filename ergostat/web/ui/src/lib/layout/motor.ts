/* M6, motor, interaction and foraging (ARCHITECTURE §4.3 M6): the laws, pure, with their constants and where each
   comes from. The terms (m6 in the registry) read a layout through these; nothing here knows a page.

   Every constant is DECLARED (a published value, cited) and checked against held-out human data offline
   (docs/solver/proposals/m6-motor.md has the numbers):
   - Fitts (Shannon form, MacKenzie 1992): MT = a + b log2(D/W + 1), a = 0, b = 0.25 s/bit (throughput 4 bit/s, the
     middle of the ISO 9241-9 mouse range 3.7-4.9, Soukoreff & MacKenzie 2004). On Yamanaka et al. CHI 2023's mouse
     data, leave-one-participant-out, condition means: R2 0.86 (a constant: -0.01; each participant's own line: 0.97).
     Its mean pointing time there, 1.10 s, is KLM's P (1.1 s).
   - Effective width: the hit area is the target's cell (a band, a Voronoi cell), not its ink (Grossman &
     Balakrishnan 2005). Same data, bubble cursor: Fitts with the cell R2 0.59, with the ink -0.45.
   - KLM operators (Card, Moran & Newell 1980): M 1.35 s, B 0.1 s; a drag's release 1.4 x a point (MacKenzie, Sellen
     & Buxton 1991, from memory: flagged).
   - Hick-Hyman, practised choice among n: b log2(n + 1), b = 0.15 s/bit (Hick 1952). On Cho, Lee & Kim (Zenodo
     24586760, CC BY 4.0), held out by participant: slope 0.11-0.14 s/bit, R2 0.32 (a constant: -0.03; own line: 0.72).
   - A fixation-equivalent: 0.25 s (Rayner 1998). The Provo corpus' mean fixation is 0.209 s, about 0.24 s with its
     saccade.
   - Target floors: 24 CSS px for a mouse (WCAG 2.2 2.5.8; Yamanaka's misses at neutral speed: 8 px 15.7%, 24 px
     4.8%, 70 px 2.4%), 44 CSS px for touch (2.5.5; a tap's scatter fitted on Yamanaka's touch data, sd 1.13 mm,
     predicts 1% misses at 44 CSS px on a phone, 12-25% at 24).
   - Scroll and re-find (Plumlee & Ware 2006: a visit by navigation costs seconds, by eye a fraction): M + Fitts over
     the scroll + two fixations to find one's place. NOT validated: no open data found (flagged). */

export const MOTOR = {
  /** seconds per fixation-equivalent (the common currency, ARCHITECTURE §4.5) */
  fixS: 0.25,
  M: 1.35,
  B: 0.1,
  fittsA: 0,
  fittsB: 0.25,
  /** a drag's release, as a multiple of a point (from memory: flagged) */
  drag: 1.4,
  hickB: 0.15,
  /** fixations to find one's place after a scroll (flagged: not validated) */
  refind: 2,
  floorFine: 24,
  floorCoarse: 44,
  /** a tap's scatter, sd per axis in mm (fitted, Yamanaka et al. 2023 touch, neutral) */
  touchSdMm: 1.13,
} as const;

/** Fitts's pointing time (s) to a target `w` wide at distance `d` (px); the smaller side for a rectangle (SUPPLE,
 *  MacKenzie & Buxton 1992). */
export function fitts(d: number, w: number, h: number = w): number {
  const W = Math.max(1, Math.min(w, h));
  return MOTOR.fittsA + MOTOR.fittsB * Math.log2(Math.max(0, d) / W + 1);
}

/** Hick-Hyman: choosing one of `n` options, practised (s). */
export const hick = (n: number) => (n > 1 ? MOTOR.hickB * Math.log2(n + 1) : 0);

/** A tap's chance to miss a round target `wPx` CSS px across, at `mmPerPx` (a phone: about 0.16-0.19). */
export function pMissTouch(wPx: number, mmPerPx = 0.17): number {
  const r = (wPx * mmPerPx) / 2;
  return Math.exp(-(r * r) / (2 * MOTOR.touchSdMm * MOTOR.touchSdMm));
}

/** Seconds to fixation-equivalents. */
export const fe = (s: number) => s / MOTOR.fixS;

/** KLM for one use of a gesture: a click (M P B B) or a drag (M P B P_drag B). `d`: from where the pointer was, `w`/`h`:
 *  the start target, `span`/`wEnd`: a drag's travel and its end tolerance (the snap unit). Returns the seconds and
 *  the operators counted. */
export function gestureCost(kind: "click" | "drag", d: number, w: number, h: number, span = 0, wEnd = w): { s: number; ops: string; M: number; P: number } {
  if (kind === "click") return { s: MOTOR.M + fitts(d, w, h) + 2 * MOTOR.B, ops: "M P B B", M: 1, P: 1 };
  return { s: MOTOR.M + fitts(d, w, h) + MOTOR.B + MOTOR.drag * fitts(span, wEnd) + MOTOR.B, ops: "M P B D B", M: 1, P: 2 };
}

/** One scroll to bring something `dy` px away into view and find one's place: M, a wheel or thumb movement read as
 *  Fitts over the distance to a target as tall as what is brought in, two fixations to re-find. */
export function scrollCost(dy: number, targetH: number): number {
  return MOTOR.M + fitts(Math.abs(dy), Math.max(24, targetH)) + MOTOR.refind * MOTOR.fixS;
}
