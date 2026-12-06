/* M3 perception's terms (ARCHITECTURE §4.3 M3; the models and their constants: ../perception.ts; the proposal with
   the data, the fits and the gates: docs/solver/proposals/m3-perception.md). Three general rules of how a reader
   perceives a page, never about any one page:

   - m3.misread (E, row level): a value read off a plot drawn shorter than the precision its question needs is misread
     (Heer, Kong & Agrawala 2009's knee and slope; checked across papers on Heer & Bostock 2010).
   - m3.find-off (F, page level): the fixations to find the off thing (a red word among grey ink): guided search
     (Wolfe), fitted on the Wolfe lab's trials; and (E) the chance a form hides it.
   - m3.grouping (E, page level): a panel seen as belonging with the wrong neighbour: the pure distance law on the
     gaps between panels, with alignment and a shared heading (Kubovy et al. 1998; Claessens & Wagemans 2005).

   All three ship `proposed`: computed and explained, never voting, until their gates pass and the owner decides. */

import type { Placed, RowPlacement } from "../description";
import type { Box, GeoPanel } from "../geometry";
import { skeletonOf } from "../geometry";
import { bindLogOdds, logistic, M3, misread, selections, selectionsToFixations, type Distractors } from "../perception";
import type { Term, TermInput } from "../registry";
import type { TermContext } from "../terms";

// ---------------------------------------------------------------------------------------------------------------
// shared

/** The question a panel answers (questions.ts: its candidate view, else its own `panel:<id>`). */
const questionOf = (id: string, ctx: TermContext) => { const f = ctx.byId.get(id); return f?.view ? f.view : `panel:${id}`; };

/** Plot heights a placed time chart draws, from its skeleton (each pane's plot; a sparkline row's mark; a table's
 *  sparkline cell): what a reader reads a value off. */
export function plotHeights(p: Placed, ctx: TermContext): number[] {
  const f = ctx.byId.get(p.id);
  if (!f || f.silent || f.empty) return [];
  if (f.kind !== "time-chart" && f.kind !== "table") return [];
  const sk = skeletonOf(f, p, { click: false, drag: false });
  if (!sk) return [];
  const hs: number[] = [];
  for (const q of sk.parts) {
    if (q.role !== "marks") continue;
    if (/^pane\d+:plot$/.test(q.id) || /^sparkline\d+$/.test(q.id) || /^spark\d+$/.test(q.id)) hs.push(q.box[3]);
  }
  return hs;
}

/** One panel's misread: the mean over its plots (a reader asked for a value reads it from one of them). */
export function misreadOf(p: Placed, ctx: TermContext): number {
  const hs = plotHeights(p, ctx);
  if (!hs.length) return 0;
  return hs.reduce((a, h) => a + misread(h), 0) / hs.length;
}

// ---------------------------------------------------------------------------------------------------------------
// m3.misread

export const misreadTerm: Term = {
  id: "m3.misread",
  module: "M3", currency: "E", level: "row", status: "proposed",
  says: "A value read off a chart drawn shorter than the precision its question needs is misread: no loss above the knee, more for each halving below it.",
  provenance: {
    kind: "declared",
    sources: ["Heer, Kong & Agrawala 2009, CHI (virtual resolution; knee 24 px, +3.5 to 4.1 units a halving)",
      "Heer & Bostock 2010, CHI (chart height: 40 px worse, plateau from 80 px; cross-paper check)",
      "the pixels-per-needed-unit rule K = c · range / precision, c = 0.6 (perception.md §2.1)"],
    dataset: "digitised from HKA09 Fig. 8/9 and HB10 Fig. 11 (published means; no raw data public)",
    heldOut: {
      metric: "mean absolute error of the error a height adds (value units), per condition, lower is better",
      value: 0.42, baseline: 2.17, ceiling: 0.31,
      baselineIs: "size-blind (each form's mean error at every height)",
      ceilingIs: "the published 95% CI half-width / 1.96 (HKA09 follow-up, predicted with the main experiment's slope)",
      transfer: { "Heer & Bostock 2010 exp. 3 (never fitted)": { value: 0.34, baseline: 0.78, ceiling: 0.54 } },
    },
    fitted: "2026-12-06, scratchpad readers/m3-perception/offline/size.py (constants declared from the paper; a free knee overfits: see the proposal)",
  },
  row(_row: RowPlacement, placed: Placed[], _b, ctx: TermContext) {
    let v = 0;
    for (const p of placed) v += (ctx.importance.get(p.id) ?? 0) * misreadOf(p, ctx);
    return v;
  },
  eval(x: TermInput) {
    const by: Record<string, number> = {};
    const panels: string[] = [], why: string[] = [];
    for (const id of x.d.order) {
      const p = x.d.placed[id];
      if (!p) continue;
      const m = misreadOf(p, x.ctx);
      if (m <= 0) continue;
      const q = questionOf(id, x.ctx);
      by[q] = 1 - (1 - (by[q] ?? 0)) * (1 - m);
      panels.push(id);
      why.push(`${id}: plots ${plotHeights(p, x.ctx).map((h) => Math.round(h)).join("/")} px under the ${Math.round(M3.read.c / M3.read.precision)} px knee, ${(100 * m).toFixed(0)}% more values misread`);
    }
    return { value: 0, byQuestion: by, panels, why: why.length ? why.join("; ") : "every plot at or above the knee for the precision asked" };
  },
};

// ---------------------------------------------------------------------------------------------------------------
// m3.find-off

/** A part's class as a distractor for a red target: another hue (grey ink, the blue accent), amber (a hue near red:
 *  guidance as weak as orientation's, declared), or red (another off word: a target too, not counted). */
function classOf(hue: string | undefined): Distractors["differs"] | null {
  if (hue === "red") return null;
  if (hue === "amber") return "shape";
  return "hue";
}

const area = (b: Box) => Math.max(0, b[2]) * Math.max(0, b[3]);

/** The fixations to find the off mark in a panel with `off` such marks, on a page whose first screen holds `panels`:
 *  a thin red word guides only near the eye (M3.search.thinRedRadiusDeg), so the eye first reaches its panel among the
 *  first screen's panels unguided (one fixation a panel visited, random order), then finds it in the panel guided;
 *  a solid red mark (an off stretch in a chart, wider than the radius) guides from anywhere on the screen. */
export function findOffFixations(target: GeoPanel, screen: GeoPanel[], solid: boolean, warnOf: (id: string) => number = () => 0): number {
  const counts = (ps: GeoPanel[]) => {
    const by: Record<string, number> = {};
    for (const p of ps) {
      for (const q of p.parts) { const c = classOf(q.hue); if (c) by[c] = (by[c] ?? 0) + 1; }
      // (its amber words: in a grey cell's place, near red in hue, so they guide less; they replace that many grey)
      const w = warnOf(p.id);
      if (w) { by.shape = (by.shape ?? 0) + w; by.hue = Math.max(0, (by.hue ?? 0) - w); }
    }
    return Object.entries(by).map(([differs, count]) => ({ differs: differs as Distractors["differs"], count }));
  };
  if (solid) return selectionsToFixations(selections(counts(screen)));
  const others = screen.filter((p) => p.id !== target.id).length;
  return (others + 2) / 2 + selectionsToFixations(selections(counts([target])));
}

export const findOffTerm: Term = {
  id: "m3.find-off",
  module: "M3", currency: "F", level: "page", status: "proposed",
  says: "The looks it takes to find what is off: a red word guides the eye only from near it, so it is found by reaching its panel; a form that hides its rows may hide it.",
  provenance: {
    kind: "inferred",
    sources: ["Wolfe 2021, Guided Search 6.0", "Duncan & Humphreys 1989 (target-distractor similarity)", "Rayner 1998 (250 ms a fixation)",
      "gap-peripheral report (red in thin strokes unseen beyond 2 to 3°: declared, unverified)"],
    dataset: "Wolfe, Palmer & Horowitz 2010 RT data (feature, conjunction, 2-among-5 search; 113,069 correct trials, 29 observers), search.bwh.harvard.edu",
    licence: "none stated (\"please tell your readers where you got it\"): internal validation; the three fitted numbers ship only with the owner's decision",
    shippable: false,
    heldOut: {
      metric: "mean absolute error of a held-out observer's target-absent slope (ms/item), never fitted on absent trials, lower is better",
      value: 14.25, baseline: 38.33, ceiling: 14.38,
      baselineIs: "no guidance: one serial slope for every search, absent twice present",
      ceilingIs: "the other observers' own mean absent slope in that search (29 observers, leave one out)",
    },
    fitted: "2026-12-06, scratchpad readers/m3-perception/offline/search.py: t 86 ms a selection, γ colour 0.97, γ orientation 0.60",
  },
  eval(x: TermInput) {
    const g = x.geometry();
    const screen = g.panels.filter((p) => p.firstScreen);
    const byQ: Record<string, number> = {};
    const panels: string[] = [], why: string[] = [];
    for (const p of g.panels) {
      const f = x.ctx.byId.get(p.id);
      const off = f?.off ?? 0;
      if (!off) continue;
      const q = questionOf(p.id, x.ctx);
      // (a red mark wider than the radius a thin word guides from: an off stretch's tint in a chart)
      const r = M3.search.thinRedRadiusDeg / g.degPerPx;
      const solid = p.parts.some((s) => s.hue === "red" && Math.min(s.box[2], s.box[3]) >= 0.25 * r && area(s.box) >= r * r * 0.25);
      // (below the first screen: reached only by scrolling, M6's; counted here as every first-screen panel passed)
      const fx = p.firstScreen ? findOffFixations(p, screen, solid, (id) => x.ctx.byId.get(id)?.warn ?? 0) : screen.length + 1 + selectionsToFixations(selections([]));
      byQ[q] = Math.max(byQ[q] ?? 0, fx);
      panels.push(p.id);
      const hiddenRows = p.hidden.rows ?? 0, rows = f?.rows ?? 0;
      const lost = rows > 0 ? Math.min(1, hiddenRows / rows) : 0;
      why.push(`${p.id}: ${off} off, about ${fx.toFixed(1)} looks to find${p.firstScreen ? "" : " (below the first screen)"}${lost > 0 ? `; ${Math.round(100 * lost)}% of its rows hidden by its form` : ""}`);
    }
    return { value: 0, byQuestion: byQ, panels, why: why.length ? why.join("; ") : "nothing off on the page" };
  },
};

// ---------------------------------------------------------------------------------------------------------------
// m3.grouping

/** Edge-to-edge distance between two boxes, px. */
export function gapBetween(a: Box, b: Box): number {
  const dx = Math.max(0, Math.max(a[0], b[0]) - Math.min(a[0] + a[2], b[0] + b[2]));
  const dy = Math.max(0, Math.max(a[1], b[1]) - Math.min(a[1] + a[3], b[1] + b[3]));
  return Math.hypot(dx, dy);
}

/** Two boxes aligned: a shared left edge, right edge or top edge (within 2 px). */
export const aligned = (a: Box, b: Box) => Math.abs(a[0] - b[0]) <= 2 || Math.abs(a[0] + a[2] - (b[0] + b[2])) <= 2 || Math.abs(a[1] - b[1]) <= 2;

/** The groups a page means (never invented): a filter with what it narrows, one figure in parts (a family), the
 *  panels of a titled YAML row. Each a sorted list of ids, of panels placed on the grid, at least two. */
export function intendedGroups(x: TermInput): { kind: string; ids: string[] }[] {
  const placed = (ids: string[]) => [...new Set(ids)].filter((i) => x.d.placed[i] && !x.ctx.byId.get(i)?.silent).sort();
  const out: { kind: string; ids: string[] }[] = [];
  for (const l of x.d.links) out.push({ kind: `filter ${l.writer}`, ids: placed([l.writer, ...l.readers]) });
  const fam = new Map<string, string[]>(), rows = new Map<string, string[]>();
  for (const id of Object.keys(x.d.placed)) {
    const f = x.ctx.byId.get(id);
    if (f?.family) fam.set(f.family, [...(fam.get(f.family) || []), id]);
    if (f?.group) rows.set(f.group, [...(rows.get(f.group) || []), id]);
  }
  for (const [k, ids] of fam) out.push({ kind: `parts of ${k.split("|")[0]}`, ids: placed(ids) });
  for (const [k, ids] of rows) out.push({ kind: `row ${k}`, ids: placed(ids) });
  return out.filter((g) => g.ids.length >= 2).sort((a, b) => (a.kind < b.kind ? -1 : 1));
}

/** For each member of a group: the chance it is seen with its nearest outsider instead of its nearest fellow. */
export function misgroups(x: TermInput): { group: string; id: string; with: string; p: number }[] {
  const g = x.geometry();
  const rowOf = (id: string) => x.ctx.byId.get(id)?.group ?? null;
  const out: { group: string; id: string; with: string; p: number }[] = [];
  for (const grp of intendedGroups(x)) {
    const members = new Set(grp.ids);
    for (const id of grp.ids) {
      const me = g.byId.get(id);
      if (!me) continue;
      let fellow: GeoPanel | null = null, fg = Infinity, out_: GeoPanel | null = null, og = Infinity;
      for (const p of g.panels) {
        if (p.id === id) continue;
        const d = gapBetween(me.box, p.box);
        if (members.has(p.id)) { if (d < fg || (d === fg && fellow && p.id < fellow.id)) { fg = d; fellow = p; } }
        else if (d < og || (d === og && out_ && p.id < out_.id)) { og = d; out_ = p; }
      }
      if (!fellow || !out_) continue;
      const region = (a: string, b: string) => rowOf(a) != null && rowOf(a) === rowOf(b);
      const lo = bindLogOdds(fg, og, aligned(me.box, fellow.box), aligned(me.box, out_.box), region(id, fellow.id), region(id, out_.id));
      out.push({ group: grp.kind, id, with: out_.id, p: 1 - logistic(lo) });
    }
  }
  return out;
}

export const groupingTerm: Term = {
  id: "m3.grouping",
  module: "M3", currency: "E", level: "page", status: "proposed",
  says: "Panels meant to be read together (a filter and what it narrows, one figure in parts, a titled row) are seen together: each nearer its fellows than anything else, or aligned with them, or under one heading.",
  provenance: {
    kind: "declared",
    sources: ["Kubovy, Holcombe & Wagemans 1998 (the pure distance law)", "Claessens & Wagemans 2005 (10.3 log-odds per unit of distance ratio; alignment +1.08)",
      "Palmer 1992 (common region overrides proximity: a weight of 3, declared, unfitted)", "Koch & Oulasvirta 2016 (Gestalt laws on layout elements)"],
    dataset: "published dot-lattice estimates (no panel-layout judgements yet: the gate needs the owner's)",
    fitted: "2026-12-06, scratchpad readers/m3-perception/offline/grouping.py (cross-paper check of the law's form only)",
  },
  eval(x: TermInput) {
    const by: Record<string, number> = {};
    const panels: string[] = [], why: string[] = [];
    for (const m of misgroups(x)) {
      if (m.p < 0.01) continue;
      const q = questionOf(m.id, x.ctx);
      by[q] = 1 - (1 - (by[q] ?? 0)) * (1 - m.p);
      panels.push(m.id);
      why.push(`${m.id} (${m.group}) may be read with ${m.with}: ${Math.round(100 * m.p)}%`);
    }
    return { value: 0, byQuestion: by, panels: [...new Set(panels)].sort(), why: why.length ? why.join("; ") : "every intended group reads as one" };
  },
};

export const M3_TERMS: Term[] = [misreadTerm, findOffTerm, groupingTerm];
