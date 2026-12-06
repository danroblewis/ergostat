/* M1, the eye's attention density: where the glance goes (ARCHITECTURE §4.3 M1; eye-saliency.md §2, §7, §8; the
   proposal: docs/solver/proposals/m1-attention.md).

   Two parts, both fitted on UEyes (Jiang et al. CHI 2023, CC BY 4.0: desktop UIs and webpages, 70/30 split by image)
   and shipped as data (m1-params.json, with its provenance and held-out numbers):

   - The position prior Π_d: where eyes land on a screen regardless of what is on it, a mixture of anisotropic
     Gaussians in Clarke & Tatler's coordinates (origin at the viewport's centre, both axes divided by half its
     width), one per viewing duration d ∈ {1, 3, 7 s}. A box's mass is a product of two erf differences per component.
     The prior is fitted on single screenshots seen whole (UEyes), so it holds within one screen only. Below the first
     screen a part's mass is the prior's at its place in the viewport once scrolled to, times the chance it is in view
     within d seconds at all (readers/viewport.ts: a scroll-depth model fitted on GazeMining, proposed; it replaced a
     declared fold factor of 0.3 a screen, 2026-12-06).
   - The content model: a conditional logit over the page's parts (eye-saliency §7.2). A part's utility is
       u_e = log Π_d(box_e) + θ_kind + β·log(area_e / W²) + δ·log(lineHeight_e / W) + γ·ink_e + κ·chroma_e
     and its share of the fixations is exp(u_e) over the sum, the background (gutters, margins, what no part covers)
     an outside option at log of its prior mass. A part's kind is read from its skeleton role (text: title, text,
     label, tick, legend, row, node, control, axis; number: value, number; graphic: marks). Ink and chroma are not in
     the skeleton: a kind's median from the fitting data, and a hued part (amber, red, the accent) is given the
     fitting data's 90th-percentile chroma (an assumption, said in the proposal).

   Terms (both E, a probability per question; computed and explained, never voting until the owner admits them):
   - m1.prior (row): the chance a glance of k fixations drawn from the prior alone never lands on a panel (the
     panel's prior mass m: (1 − m)^k), weighted by its importance. Row-local (a box's prior mass does not depend on
     the other rows), so the row breaker can use it exactly; it is what the placeholder `position` guessed.
   - m1.glance (page): the same with the content model's share of the whole page (the parts compete for the glance),
     for each question's best answering panel; the why says the first second's shares and the rank agreement
     (Kendall τ) between importance and attention.
   k is the fitting data's mean count of fixations in d seconds (7 s: the owner's glance of 5 to 15 s). */

import type { GeoPanel, GeoPart, PageGeometry } from "../geometry";
import type { Term, TermInput } from "../registry";
import type { TermContext } from "../terms";
import { BAND_MIN, GAPS, type Band, type Placed, type RowPlacement } from "../description";
import P from "./m1-params.json";
import { MIN_VISIBLE_PX, pDepth } from "./viewport";

export type Dur = "1" | "3" | "7";
interface Comp { w: number; mx: number; my: number; sx: number; sy: number }
interface Logit { text: number; number: number; graphic: number; face: number; beta: number; delta: number; gamma: number; kappa: number }
interface Params {
  prior: Record<Dur, Comp[]>;
  logit: Record<Dur, Logit>;
  /** fixations in d seconds (the fitting data's mean per viewer and image) */
  fixations: Record<Dur, number>;
  ink: Record<"text" | "number" | "graphic", number>;
  hueChroma: number;
}
export const PARAMS = P as unknown as Params;

/** erf (Abramowitz & Stegun 7.1.26, |error| < 1.5e-7): deterministic in every engine. */
export function erf(x: number): number {
  const s = x < 0 ? -1 : 1, a = Math.abs(x), t = 1 / (1 + 0.3275911 * a);
  const y = 1 - ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-a * a);
  return s * y;
}
const SQ2 = Math.SQRT2;

/** Per component, its cumulative mass along x at every pixel column and along y at every pixel row of one screen
 *  (the summed-area table of eye-saliency §7.2, separable since ρ = 0): a box's mass is then lookups, never an erf. */
interface Table { cx: Float64Array[]; cy: Float64Array[]; w: number[]; z: number }
const TABLES = new Map<string, Table>();
function tableOf(d: Dur, W: number, V: number): Table {
  const key = `${d}|${W}|${V}`;
  let t = TABLES.get(key);
  if (t) return t;
  const comps = PARAMS.prior[d], h = W / 2, nx = Math.ceil(W), ny = Math.ceil(V);
  const cx: Float64Array[] = [], cy: Float64Array[] = [];
  for (const c of comps) {
    const ax = new Float64Array(nx + 1), ay = new Float64Array(ny + 1);
    for (let i = 0; i <= nx; i++) ax[i] = 0.5 * erf(((i - h) / h - c.mx) / (SQ2 * c.sx));
    for (let j = 0; j <= ny; j++) ay[j] = 0.5 * erf(((j - V / 2) / h - c.my) / (SQ2 * c.sy));
    cx.push(ax); cy.push(ay);
  }
  t = { cx, cy, w: comps.map((c) => c.w), z: 1 };
  t.z = screenMass(t, 0, nx, 0, ny) || 1;
  // (one table per duration, width and fold: a handful per page; never grows past what the bands ask)
  if (TABLES.size > 64) TABLES.clear();
  TABLES.set(key, t);
  return t;
}

/** A box's raw prior mass inside one screenful, in whole pixels (the screen's own top at 0), unnormalised. */
function screenMass(t: Table, x0: number, x1: number, y0: number, y1: number): number {
  let m = 0;
  for (let k = 0; k < t.w.length; k++) m += t.w[k] * (t.cx[k][x1] - t.cx[k][x0]) * (t.cy[k][y1] - t.cy[k][y0]);
  return m;
}

/** The prior mass of a box on a page of width W, screen height V (the fold): the first screen's mass is a probability
 *  (the viewport sums to one); a part on a later screenful has its mass at its place in that screenful times the chance
 *  it is in view within d seconds (the scroll it needs: its top, plus what must show to be looked at, past the fold).
 *  Boxes are read to the nearest pixel. */
export function priorMass(d: Dur, W: number, V: number, box: readonly [number, number, number, number]): number {
  const [x, y, w, hgt] = box;
  if (w <= 0 || hgt <= 0 || V <= 0 || W <= 0) return 0;
  const t = tableOf(d, W, V), nx = t.cx[0].length - 1, ny = t.cy[0].length - 1;
  const x0 = Math.max(0, Math.min(nx, Math.round(x))), x1 = Math.max(0, Math.min(nx, Math.round(x + w)));
  if (x1 <= x0) return 0;
  const top = Math.round(y), bot = Math.round(y + hgt);
  let m = 0;
  const s0 = Math.max(0, Math.floor(top / ny));
  for (let s = s0; s * ny < bot; s++) {
    const a = Math.max(top, s * ny) - s * ny, b = Math.min(bot, (s + 1) * ny) - s * ny;
    if (b <= a) continue;
    const need = s === 0 ? 0 : Math.max(0, (s * ny + a + Math.min(MIN_VISIBLE_PX, b - a) - ny) / ny);
    m += screenMass(t, x0, x1, a, b) * pDepth(Number(d), need);
  }
  return m / t.z;
}

const TEXT = new Set(["title", "text", "label", "tick", "legend", "row", "node", "control", "axis"]);
const NUMBER = new Set(["value", "number"]);
/** A skeleton role as the fitted model's kind (null: background, drawn as nothing). */
export function kindOf(role: string): "text" | "number" | "graphic" | null {
  if (TEXT.has(role)) return "text";
  if (NUMBER.has(role)) return "number";
  if (role === "marks") return "graphic";
  return null;
}

/** A part's utility without its prior mass (θ_kind + β log area + δ log line height + γ ink + κ chroma). */
export function contentUtility(d: Dur, part: Pick<GeoPart, "role" | "box" | "font" | "hue">, W: number): number | null {
  const k = kindOf(part.role);
  if (!k) return null;
  const L = PARAMS.logit[d];
  const area = Math.max(1, part.box[2] * part.box[3]) / (W * W);
  let u = L[k] + L.beta * (Math.log(area) - Math.log(1e-3));
  if (k !== "graphic") {
    // (a line's height: the box's, never more than a line and a half of its font when the skeleton gives the font)
    const lh = part.font ? Math.min(part.box[3], 1.5 * part.font) : part.box[3];
    u += L.delta * (Math.log(Math.max(1, lh) / W) - Math.log(0.015));
  }
  u += L.gamma * PARAMS.ink[k];
  const hued = part.hue && part.hue !== "none";
  u += L.kappa * (hued ? PARAMS.hueChroma : 0);
  return u;
}

export interface Attention {
  d: Dur;
  /** each part's share of the fixations (`panel/part` ids) */
  parts: Map<string, number>;
  /** each panel's share (its parts' sum) */
  panels: Map<string, number>;
  background: number;
}

const ATT = new WeakMap<PageGeometry, Map<Dur, Attention>>();
/** Each part's prior mass and weight (mass × exp(utility)) per duration, page width and fold: the geometry shares a
 *  part between candidates that keep its panel in place, so a re-rank pays only for the panels that moved. */
const PANEL = new WeakMap<GeoPanel, Map<string, Float64Array>>();
const inside = (a: readonly number[], b: readonly number[]) =>
  a !== b && a[0] >= b[0] && a[1] >= b[1] && a[0] + a[2] <= b[0] + b[2] && a[1] + a[3] <= b[1] + b[3] && a[2] * a[3] > 0;
/** A panel's parts' prior mass and weight (mass × exp(utility)), two numbers a part, per duration, page width and fold.
 *  A part that holds others (a tile holding its number and label, a pane holding its plot and ticks) counts only what
 *  they leave uncovered, so no place is looked at twice. The geometry shares a panel between candidates that keep it
 *  in place, so a re-rank pays only for the panels that moved. */
function panelWeights(p: GeoPanel, d: Dur, W: number, V: number): Float64Array {
  let m = PANEL.get(p);
  if (!m) { m = new Map(); PANEL.set(p, m); }
  const key = `${d}|${W}|${V}`;
  let r = m.get(key);
  if (r) return r;
  const n = p.parts.length;
  r = new Float64Array(2 * n);
  const pm = p.parts.map((q) => (kindOf(q.role) ? priorMass(d, W, V, q.box) : 0));
  for (let i = 0; i < n; i++) {
    const u = contentUtility(d, p.parts[i], W);
    if (u === null || pm[i] <= 0) continue;
    let own = pm[i];
    for (let j = 0; j < n; j++) if (pm[j] > 0 && inside(p.parts[j].box, p.parts[i].box)) own -= pm[j];
    own = Math.max(0, own);
    r[2 * i] = own;
    r[2 * i + 1] = own * Math.exp(u);
  }
  m.set(key, r);
  return r;
}

/** The content model's shares on a page: every part competes for the glance, the background an outside option.
 *  Memoised per geometry and duration. */
export function attention(g: PageGeometry, d: Dur): Attention {
  let m = ATT.get(g);
  if (!m) { m = new Map(); ATT.set(g, m); }
  const hit = m.get(d);
  if (hit) return hit;
  const W = g.width, V = g.fold;
  let pageH = g.height;
  for (const p of g.panels) pageH = Math.max(pageH, p.box[1] + p.box[3]);
  const total = priorMass(d, W, V, [0, 0, W, pageH]);
  let covered = 0, sum = 0;
  const ws: Float64Array[] = g.panels.map((p) => panelWeights(p, d, W, V));
  for (const r of ws) for (let i = 0; i < r.length; i += 2) { covered += r[i]; sum += r[i + 1]; }
  const bg = Math.max(1e-9, total - covered);
  const Zs = bg + sum;
  const parts = new Map<string, number>(), panels = new Map<string, number>();
  g.panels.forEach((p, k) => {
    const r = ws[k];
    let t = 0;
    p.parts.forEach((q, i) => { if (r[2 * i + 1]) { parts.set(q.id, r[2 * i + 1] / Zs); t += r[2 * i + 1] / Zs; } });
    if (t) panels.set(p.id, t);
  });
  const a: Attention = { d, parts, panels, background: bg / Zs };
  m.set(d, a);
  return a;
}

/** The chance k fixations, each landing on the panel with probability `share`, all miss it. */
export const pMissed = (share: number, k: number) => Math.pow(Math.max(0, 1 - Math.min(1, share)), k);

/** Kendall's τ-b between two paired lists (ties counted out). */
export function kendall(a: number[], b: number[]): number {
  let c = 0, dd = 0, ta = 0, tb = 0;
  for (let i = 0; i < a.length; i++) for (let j = i + 1; j < a.length; j++) {
    const x = Math.sign(a[i] - a[j]), y = Math.sign(b[i] - b[j]);
    if (x === 0 && y === 0) continue;
    if (x === 0) { ta++; continue; }
    if (y === 0) { tb++; continue; }
    if (x === y) c++; else dd++;
  }
  const den = Math.sqrt((c + dd + ta) * (c + dd + tb));
  return den ? (c - dd) / den : 0;
}

const GLANCE: Dur = "7";
const pct = (x: number) => `${Math.round(100 * x)}%`;

const PROVENANCE = {
  kind: "inferred" as const,
  sources: ["Jiang, Leiva, Rezazadegan Tavakoli, Houssel, Kylmälä & Oulasvirta, UEyes, CHI 2023",
    "Clarke & Tatler 2014 (the prior's coordinates)", "Kümmerer, Wallis & Bethge PNAS 2015 (information gain)",
    "eye-saliency.md §2.4, §7.2, §8"],
  dataset: "UEyes desktop + webpage (Zenodo 8010312)", licence: "CC BY 4.0", shippable: true,
  fitted: "2026-12-06 m1-attention/fit.py (parameters in readers/m1-params.json; the gate's numbers in status/m1.*.json)",
};

/** The band's grid a placement was made at: the band whose span width gives its px (the solver places a row at its
 *  band's judging width, BAND_MIN, never at the window's: geometry.ts reads the same). */
function gridOf(p: Placed, ctx: TermContext): { W: number; unit: number } {
  for (const b of Object.keys(BAND_MIN) as Band[]) {
    const W = BAND_MIN[b], g = GAPS[b].column;
    if (Math.floor((p.span / 12) * (W + g) - g) === p.px) return { W, unit: (W + g) / 12 };
  }
  return { W: ctx.page.width, unit: (ctx.page.width + 24) / 12 };
}

/** A panel's box from a row placement, and the page width it is judged at: the same box and width the page geometry
 *  gives it, so the row breaker's value and the page term's agree. */
function rowBox(p: Placed, row: RowPlacement, ctx: TermContext): { W: number; box: [number, number, number, number] } {
  const { W, unit } = gridOf(p, ctx);
  return { W, box: [Math.floor(p.col * unit), row.y, p.px, p.height] };
}

export const prior: Term = {
  id: "m1.prior", failure: "unseen",
  module: "M1", currency: "E", level: "row", status: "proposed",
  says: "Each answer is placed where eyes land on a screen regardless of its content (UEyes' fitted top-left prior): the chance a glance never reaches its panel.",
  provenance: PROVENANCE,
  replaces: ["position"],
  row(row, placed, _before, ctx) {
    const k = PARAMS.fixations[GLANCE];
    let v = 0;
    for (const p of placed) {
      const imp = ctx.importance.get(p.id) ?? ctx.byId.get(p.id)?.importance ?? 0;
      if (!imp || ctx.byId.get(p.id)?.silent) continue;
      const { W, box } = rowBox(p, row, ctx);
      v += imp * pMissed(priorMass(GLANCE, W, ctx.page.fold, box), k);
    }
    return v;
  },
  eval(x: TermInput) {
    const g = x.geometry(), k = PARAMS.fixations[GLANCE];
    const byQuestion: Record<string, number> = {};
    const worst: [string, number][] = [];
    for (const q of x.questions()) {
      const ps = q.answering.map((id) => g.byId.get(id)).filter((p): p is GeoPanel => !!p);
      // (answered by its best-placed panel: the most prior mass)
      const m = Math.max(0, ...ps.map((p) => priorMass(GLANCE, g.width, g.fold, p.box)));
      byQuestion[q.id] = ps.length ? pMissed(m, k) : 1;
      worst.push([q.id, byQuestion[q.id]]);
    }
    worst.sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
    return { value: 0, byQuestion, panels: [], questions: worst.slice(0, 3).map((w) => w[0]),
      why: worst.length ? `a ${k.toFixed(0)}-fixation glance by position alone misses ${worst.slice(0, 3).map(([q, p]) => `${q} ${pct(p)}`).join(", ")}` : "no questions" };
  },
};

export const glance: Term = {
  id: "m1.glance", failure: "unseen",
  module: "M1", currency: "E", level: "page", status: "proposed",
  says: "Each answer gets a share of the glance (position, and what its parts are: words, numbers, marks, their size): the chance a glance of the owner's length never lands on it.",
  provenance: PROVENANCE,
  replaces: ["position"],
  eval(x: TermInput) {
    const g = x.geometry();
    const a7 = attention(g, GLANCE), a1 = attention(g, "1");
    const k = PARAMS.fixations[GLANCE];
    const byQuestion: Record<string, number> = {};
    const imp: number[] = [], att: number[] = [];
    const worst: [string, number][] = [];
    for (const q of x.questions()) {
      const ps = q.answering.filter((id) => a7.panels.has(id));
      const share = Math.max(0, ...ps.map((id) => a7.panels.get(id)!));
      byQuestion[q.id] = ps.length ? pMissed(share, k) : 1;
      worst.push([q.id, byQuestion[q.id]]);
    }
    for (const p of g.panels) {
      const f = x.ctx.byId.get(p.id);
      if (!f || f.silent) continue;
      imp.push(x.ctx.importance.get(p.id) ?? f.importance);
      att.push(a1.panels.get(p.id) ?? 0);
    }
    const tau = kendall(imp, att);
    const first = [...a1.panels].sort((p, q) => q[1] - p[1] || (p[0] < q[0] ? -1 : 1)).slice(0, 3);
    worst.sort((p, q) => q[1] - p[1] || (p[0] < q[0] ? -1 : 1));
    return { value: 0, byQuestion, panels: first.map((f) => f[0]), questions: worst.slice(0, 3).map((w) => w[0]),
      why: `the first second goes to ${first.map(([id, s]) => `${id} ${pct(s)}`).join(", ")}; importance and attention agree τ = ${tau.toFixed(2)}; ` +
        `a ${k.toFixed(0)}-fixation glance misses ${worst.slice(0, 3).map(([q, p]) => `${q} ${pct(p)}`).join(", ") || "nothing"}` };
  },
};

export const M1_TERMS: Term[] = [prior, glance];
