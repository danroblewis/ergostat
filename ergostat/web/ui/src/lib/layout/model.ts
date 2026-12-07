/* The page as a constraint problem (invariant 14: "a real constraint solver"): what is known about each panel, as
   facts, and what is left unknown for the solver to choose. Nothing here decides anything: it states, for one page and
   one width band,

   - the panels that may be on it, each with the states it may take (on the page, folded into "More on this page", or
     left out), the question it answers, how important that question is, and its place in the YAML (a preference);
   - every form each panel can be drawn in, at each span of the band's grid, legible there (contract.ts): its fit, its
     height, what it leaves out (in fit steps), whether it would be stretched past what its content needs, and the
     gestures it keeps (with whether their targets are big enough to hit);
   - every filter link a panel's gesture could make (the query hierarchy's options), and the YAML's own;
   - the grid: the spans, the most panels in a row, the gaps, the first screen's height.

   The unknowns (the panel specifications) and the rules over them are in page.lp (lib/layout/asp/), solved by an
   off-the-shelf solver (clingo). Heights are in units of UNIT px, so the solver's arithmetic stays small. Pure. */

import { modelOf, type Fit, type Role } from "./contract";
import { BAND_MIN, GAPS, linkKey, type Band, type Page, type PanelFacts } from "./description";
import { bandOf, MOST_IN_ROW, optionsOf, ROW_HEAD, Rows, SPANS } from "./solve";
import { GLANCE, TERMS } from "./terms";
import { altsOf, asAlt, type Alt } from "./alts";

/** Heights are counted in units of this many px. */
export const UNIT = 8;

export type PanelState = "shown" | "folded" | "out";

export interface ModelForm {
  span: number;
  /** "none", or the writer's role its gestures need: "range" (a drag on time), "click" */
  role: "none" | "range" | "click";
  fit: Fit;
  /** its height, in UNITs (rounded up) */
  h: number;
  /** its height in px, as the vocabulary sized it */
  px: number;
  /** what it leaves out, in tenths of a fit step (contract.ts `hidden` × 10, rounded) */
  hidden: number;
  /** drawn past what its content needs (a table's columns, a drawing): its width more than 1.15 × its natural one */
  stretched: boolean;
  /** the gestures it keeps whose targets are big enough to hit (24 px; 44 px in the narrow band: m6.targets) */
  gestures: ("drag" | "click")[];
  /** what it asks the reader to hold (contract.ts contribution.chunks) */
  chunks: number;
  /** the rendering it is a form of (ModelPanel.alts: 0 its own; else a component and options the Bible allows) */
  alt: number;
  /** drawn on a time axis (a time chart, spans): aligned with the others under one range */
  timed: boolean;
}

export interface ModelPanel {
  id: string;
  title: string;
  kind: string;
  /** its titled row (a scope the YAML drew), none: the page's top level */
  group: string | null;
  /** one figure in parts: its siblings' shared id */
  family: string | null;
  /** the question it answers (the page query's section, or `panel:<id>` for a panel the YAML wrote) */
  question: string;
  /** the question's importance, in tenths (facts.ts, a PLACEHOLDER rule of thumb) */
  importance: number;
  given: boolean;
  head: boolean;
  lead: boolean;
  /** quiet and empty at load: drawn as nothing */
  silent: boolean;
  /** its answer has nothing to draw now */
  empty: boolean;
  prose: boolean;
  timed: boolean;
  /** the YAML's order (a preference) */
  yaml: number;
  /** the YAML's size, in 12ths (a preference) */
  prefer: number | null;
  /** its query's text: two panels of one text draw the same answer */
  sig: string;
  states: PanelState[];
  /** the renderings its answer allows (alts.ts): its component and options are unknowns over these */
  alts: Pick<Alt, "kind" | "draw" | "conveys" | "own">[];
  forms: ModelForm[];
}

export interface ModelLink {
  id: string;
  dim: string;
  writer: string;
  readers: string[];
  gesture: "drag" | "click";
  /** the YAML's own (always in force when its panels are on the page); else an option the solver may take */
  yaml: boolean;
}

export interface PageModel {
  band: Band;
  width: number;
  /** the first screen's height, in UNITs */
  fold: number;
  spans: number[];
  mostInRow: number;
  /** gaps between rows, between sections, and a titled row's heading, in UNITs */
  gap: { row: number; group: number; head: number };
  /** the glance budget: panels a glance takes in (GLANCE: fixations / fixations per panel) */
  glance: number;
  /** the dimensions panels split on that some panel can write, each with the panels splitting on it */
  splits: Record<string, string[]>;
  panels: ModelPanel[];
  links: ModelLink[];
  /** the layout this viewer last saw here (its order, and each panel's row and span), a preference */
  last: { order: string[]; span: Record<string, number> } | null;
}

const up = (px: number) => Math.ceil(px / UNIT);

/** The page, at its width, as facts for the constraint model. */
export function pageModel(page0: Page): PageModel {
  const page: Page = { ...page0, panels: [...page0.panels].sort((a, b) => a.yaml - b.yaml || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)) };
  const band = bandOf(page.width);
  const byId = new Map(page.panels.map((p) => [p.id, p]));
  const rows = new Rows(page, band, byId, TERMS);
  const options = optionsOf(page);
  const W = BAND_MIN[band], g = GAPS[band];
  const px = (span: number) => Math.floor((span / 12) * (W + g.column) - g.column);
  const target = band === "narrow" ? 44 : 24;
  const writes = new Map<string, Set<"range" | "click">>();
  for (const o of [...options.values()].flat()) {
    const s = writes.get(o.link.writer) || new Set();
    s.add(o.link.dim === "time" ? "range" : "click");
    writes.set(o.link.writer, s);
  }
  const roles: Record<"none" | "range" | "click", Role> = {
    none: { writesRange: false, writesClick: false }, range: { writesRange: true, writesClick: false }, click: { writesRange: false, writesClick: true } };
  const formsOf = (p: PanelFacts, alts: Alt[]): ModelForm[] => {
    const out: ModelForm[] = [];
    alts.forEach((a, ai) => {
      const q = asAlt(p, a, ai);
      for (const span of SPANS[band]) for (const role of ["none", ...(writes.get(p.id) || [])] as ("none" | "range" | "click")[]) {
        const seen = new Set<string>();
        for (const f of rows.formsAt(q, span, roles[role])) {
          const h = p.silent ? 0 : up(f.height);
          const key = `${f.fit}:${h}`;
          if (seen.has(key)) continue;
          seen.add(key);
          const nat = f.natWidth;
          const stretchy = !(p.silent || p.head || ["time-chart", "spans", "page-query"].includes(q.kind));
          out.push({ span, role, fit: f.fit, h, px: p.silent ? 0 : f.height, hidden: Math.round(f.hidden * 10), stretched: stretchy && nat != null && px(span) > nat * 1.15,
            gestures: f.gestures.filter((x) => Math.min(x.target.w, x.target.h) >= target).map((x) => x.kind), chunks: f.contribution.chunks,
            alt: ai, timed: q.kind === "time-chart" || q.kind === "spans" });
        }
      }
    });
    return out;
  };
  // (a panel with nothing to draw is never on the page, unless every question is empty: then the most important says why)
  const live = page.panels.filter((p) => !p.head && !p.silent);
  const allEmpty = live.length > 0 && live.every((p) => p.empty);
  const keepOne = allEmpty ? [...live].sort((a, b) => b.importance - a.importance || a.yaml - b.yaml)[0].id : null;
  const panels: ModelPanel[] = page.panels.map((p) => {
    const given = p.origin !== "candidate";
    const gone = !p.head && !p.silent && p.empty && p.id !== keepOne;
    const states: PanelState[] = gone ? ["out"] : given && p.folded ? ["folded"] : p.head || p.silent ? ["shown"] : ["shown", "folded", "out"];
    const alts = gone ? [] : altsOf(p);
    return {
      id: p.id, title: p.title || p.id, kind: p.kind, group: p.group, family: p.family ?? null,
      question: p.view ?? (given ? `panel:${p.id}` : `cand:${p.id}`), importance: Math.round(Math.max(0, p.importance) * 10),
      given, head: !!p.head, lead: !!p.lead, silent: p.silent, empty: p.empty, prose: !!p.prose,
      timed: p.kind === "time-chart" || p.kind === "spans", yaml: p.yaml, prefer: p.prefer ?? null, sig: p.sig, states,
      alts: alts.map(({ kind, draw, conveys, own }) => ({ kind, draw, conveys, own })),
      forms: gone ? [] : formsOf(p, alts),
    };
  });
  const links: ModelLink[] = [];
  for (const o of [...options.values()].flat()) links.push({ id: linkKey(o.link), dim: o.link.dim, writer: o.link.writer, readers: o.link.readers, gesture: o.link.gesture, yaml: false });
  for (const f of page.fixed || []) links.push({ id: `yaml:${f.writer}>${f.readers.join(",")}`, dim: `yaml:${f.names.join(",")}`, writer: f.writer, readers: f.readers, gesture: "click", yaml: true });
  const splits: Record<string, string[]> = {};
  for (const dim of options.keys()) splits[dim] = page.panels.filter((p) => !p.silent && p.splits.some((s) => s.dim === dim)).map((p) => p.id);
  const last = page.last && (!page.last.band || page.last.band === band) ? { order: page.last.order, span: page.last.span } : null;
  return { band, width: page.width, fold: Math.floor(page.fold / UNIT), spans: SPANS[band], mostInRow: MOST_IN_ROW[band],
    gap: { row: up(g.row), group: up(g.group), head: up(ROW_HEAD) }, glance: Math.floor(GLANCE.fixations / GLANCE.perPanel),
    splits, panels, links, last };
}
