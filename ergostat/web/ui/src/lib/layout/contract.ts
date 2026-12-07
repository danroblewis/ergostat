import { ladder, size as vSize, skeleton, type Kind, type PanelCfg, type Stats } from "../vocabulary";
/* The component contract the solver lays out by (a prototype). Every component renders at any size, its form changing
   to fit: given a size and what its answer looks like, it says which forms it can take there, each with its height,
   what it hides, and the gestures it keeps; and two kinds of property function: psychological (what the form asks of
   a reader's eyes, memory and reading) and behavioural (what the reader can do with it, and how big the targets are).
   The solver never draws: it chooses among the forms each component offers, and the reader-model terms (terms.ts)
   read the contributions. For the four kinds the vocabulary describes (table, stat tiles, time chart, spans: lib/vocabulary, held to the
   drawn page within 2 px) the forms, their sizes and their targets are the vocabulary's ladder, sizes and skeletons,
   and only legal forms are offered (built, fitting the width, keeping every gesture the panel's role needs). The other
   kinds (diagram, document, log, bars, ...) are still first ESTIMATES from the CSS, said as such (`vocab: false`).
   What a form leaves out in demerits, and the contributions, are PLACEHOLDERS for the reader models. */

/** A form's id: the vocabulary's (whole, narrow, tiny, sparks, strip ...) for the four kinds it describes; whole,
 *  narrow or tiny by width for the rest (estimates). */
export type Fit = string;

/** How tall a panel is drawn: as tall as it shows (`fit`), the page's box (288 px, its rows scrolling inside) or the
 *  tall box (432 px). The solver chooses it; the drawn panel says it as `fit:` or `tall:`. */
export type HeightClass = "fit" | "box" | "tall";

/** What a panel's answer looked like at load, bucketed by what the forms need (never its values). */
export interface AnswerFacts {
  rows: number;
  columns: number;
  /** a spans panel's lanes (distinct values of its lane column) */
  lanes: number;
  laned: boolean;
  series: number;
  /** characters of text it says (a document) */
  text: number;
  /** stat tiles */
  tiles: number;
  /** a diagram's parts (its nodes) */
  nodes?: number;
  /** the vocabulary's description and shape (the four kinds it knows) */
  cfg?: PanelCfg;
  stats?: Stats;
}

/** The role a candidate gives the panel in the page's query hierarchy: whether its drag writes a range others read, its
 *  click a value others read. A form may keep or lose a gesture (a strip merges its lanes: no lane to click). */
export interface Role { writesRange: boolean; writesClick: boolean }

export interface Gesture { kind: "drag" | "click"; what: "range" | "row" | "lane" | "bar"; target: { w: number; h: number } }

/** What a form asks of a reader: PLACEHOLDERS for the reader models (eye: salience and ink; memory: chunks; reading:
 *  characters; perception: how many marks per area). */
export interface Contribution {
  /** how strongly it draws the eye before it is looked for: an exception said in red or amber pops out (0 to 1) */
  salience: number;
  /** marks (bars, ticks, cells, nodes) per 10,000 px² */
  ink: number;
  /** characters a reader reads to take it in */
  read: number;
  /** things it asks the reader to hold: a legend's entries, a scale, a narrowing in its head */
  chunks: number;
}

export interface Form {
  fit: Fit;
  height: number;
  /** how its height is drawn (none: the frame's own, an estimate) */
  heightClass?: HeightClass;
  /** sized by the vocabulary's arithmetic (true), or a first estimate from the CSS (false: a PLACEHOLDER) */
  vocab?: boolean;
  /** under this width the form cannot be drawn legibly (nothing cut off) */
  minWidth: number;
  /** beyond this width more width adds nothing (CSS's max-content): the rest is white (none: it fills any width) */
  natWidth?: number;
  /** what the form leaves out, in demerits (one: a fit step down) */
  hidden: number;
  said: string;
  /** the behavioural property function's result: the gestures this form keeps */
  gestures: Gesture[];
  /** the psychological property function's result */
  contribution: Contribution;
  /** false: what it draws is under the legibility floor (a drawing's words): the solver offers it only at the page's
   *  full width, where nothing wider can be had (MODEL.md's legible[p,r,w]) */
  legible?: boolean;
}

export interface ComponentModel {
  kind: string;
  /** the forms it can take at this width (each legible at it), the narrowest last */
  forms(px: number, a: AnswerFacts, role: Role): Form[];
}

// (a panel's head: none drawn in the flow since 2026-12-06, the textbook page: its title gone, its tools over its corner)
const HEAD = 0, TINY = 260, NARROW = 420, ROOMY = 560, STRIP_H = 56;
const fitAt = (px: number): Fit => (px < TINY ? "tiny" : px < NARROW ? "narrow" : "whole");
const stepOf = (f: Fit) => (f === "whole" ? 0 : f === "narrow" ? 1 : 2);
const ink = (marks: number, px: number, h: number) => (marks * 10000) / Math.max(1, px * Math.max(20, h - HEAD));
const c = (salience: number, inkV: number, read: number, chunks: number): Contribution => ({ salience, ink: inkV, read, chunks });

const PANEL_BOX = 288, PANEL_TALL = 432;

/** A diagram's drawing width from its count of parts (nodes): an ESTIMATE, the same as critic.py's DIAGRAM_W, until
 *  the diagrams describe themselves (ARCHITECTURE §2). Its parts laid out about square, about 110 px a column. */
export const diagramWidth = (nodes: number) => (nodes > 0 ? 120 + 110 * Math.ceil(Math.sqrt(nodes)) : 0);

/** What a vocabulary form leaves out, in demerits (one: about a fit step down): a PLACEHOLDER rule on the skeleton's
 *  hidden counts (columns and series by their share; rows scrolled by half their share; a count for a whole table; the
 *  axes; lanes merged, free for a range filter with no lane to click). */
function hiddenOf(kind: string, form: string, hd: Record<string, number>, st: Stats, role: Role): number {
  const share = (n: number | undefined, of: number | undefined) => (n && of ? Math.min(1, n / of) : 0);
  let v = 0;
  if (kind === "table") {
    if (form === "tiny") return 1.5;
    // (data that needs a scroll to be seen is not trusted (the owner, 2026-12-06: "I wonder if the sparkline is flat
    // because it's actually flat or because I haven't scrolled there yet"): sideways, as much as a fit step and more;
    // rows scrolled inside the box, by their share)
    v += share(hd.cols, st.columns) + share(hd.rows, st.rows) + (hd.overflowPx ? 2 : 0);
  } else if (kind === "time-chart") {
    if (form === "sparks") v += 1 + share(hd.series, st.series);
  } else if (kind === "stat") {
    if (form === "tiny") v += 0.25;
  } else if (kind === "spans" && form === "strip") {
    v += role.writesRange && !role.writesClick ? 0.25 : 1 + Math.min(2, (st.lanes ?? 1) / 6);
  } else if (kind === "diagram") {
    // (never cut by its box: always drawn whole; its words under the label floor (legal only at the page's full width);
    // drawn reduced)
    v += (hd.small ? 0.75 : 0) + (hd.wires ? 0.5 : 0);
  } else if (kind === "log") {
    v += 0.5 * share(hd.rows, st.rows) + (hd.overflowPx ? 2 : 0);
  } else if (kind === "bars") {
    v += share(hd.cols, (hd.cols ?? 0) + 1);
  } else if (kind === "document" && form === "lead") v += 1;
  else if (kind === "decisions" && form === "list") v += 1;
  return v;
}

/** The vocabulary's legal forms at a width, each at the heights the page can draw it (fit, the box, the tall box). */
function vocabForms(kind: Kind, px: number, a: AnswerFacts, role: Role): Form[] {
  const cfg0: PanelCfg = { ...(a.cfg || {}), writes: { click: role.writesClick ? "picked" : null, drag: role.writesRange } };
  const st = a.stats || {};
  const out: Form[] = [];
  for (const f of ladder(kind, cfg0, st, px, null)) {
    if (!f.built || !f.fits || !f.legal) continue;
    const classes: HeightClass[] = ["fit"];
    const fitted = skeleton(kind, f.id, { ...cfg0, fit: true, tall: false }, st, px);
    if ((kind === "table" && f.id !== "tiny") || kind === "log") {
      if (fitted.box[3] > PANEL_BOX + 1) classes.push("box");
      if (fitted.box[3] > PANEL_TALL + 1) classes.push("tall");
    }
    const sz = vSize(kind, f.id, cfg0, st, px);
    for (const hc of classes) {
      const sk = hc === "fit" ? fitted : skeleton(kind, f.id, { ...cfg0, fit: false, tall: hc === "tall" }, st, px);
      const h = sk.box[3];
      const marks = sk.parts.filter((x) => x.role === "marks" || x.role === "row" || x.role === "value" || x.role === "number").length;
      const chunks = kind === "diagram" ? 3 : (kind === "time-chart" ? (st.panes ?? 1) + (sk.parts.some((x) => x.role === "legend") ? Math.min(6, st.series ?? 1) : 0) : 1);
      out.push({
        fit: f.id, height: h, heightClass: hc, vocab: true, minWidth: sz.minW, natWidth: sz.natW || undefined,
        hidden: hiddenOf(kind, f.id, sk.hidden, st, role),
        said: f.reason + (hc === "box" ? `; ${PANEL_BOX} px box, ${sk.hidden.rows ?? 0} rows scroll` : hc === "tall" ? `; ${PANEL_TALL} px box, ${sk.hidden.rows ?? 0} rows scroll` : ""),
        gestures: sk.targets.map((t) => ({ kind: t.gesture, what: t.what as Gesture["what"], target: { w: t.box[2], h: t.box[3] } })),
        ...(f.legible === false ? { legible: false } : {}),
        contribution: kind === "diagram" ? c(0.1, 3, px >= ROOMY ? 200 : 80, chunks) : kind === "document" ? c(0, 1, (a.stats?.chars ?? a.text) || 40, 1)
          : c(kind === "stat" ? 0.4 : 0, ink(marks, px, h), Math.round(sk.parts.length * 8), chunks),
      });
    }
  }
  return out;
}

const vocabModel = (kind: Kind): ComponentModel => ({ kind, forms: (px, a, role) => vocabForms(kind, px, a, role) });

/** The general components: the nine the vocabulary describes (the last five, document, diagram, log, bars and
 *  decisions, with their words' and drawings' sizes estimated: lib/vocabulary ESTIMATED), and the rest, or a panel whose
 *  answer was not described, as first estimates (each form `vocab: false`). */
export const MODELS: Record<string, ComponentModel> = {
  table: vocabModel("table"),
  stat: vocabModel("stat"),
  "time-chart": vocabModel("time-chart"),
  spans: vocabModel("spans"),
  document: vocabModel("document"),
  diagram: vocabModel("diagram"),
  graph: vocabModel("diagram"),
  log: vocabModel("log"),
  bars: vocabModel("bars"),
  decisions: vocabModel("decisions"),
  "table-estimate": {
    kind: "table",
    forms(px, a, role) {
      const f = fitAt(px);
      const key = Math.min(3, a.columns);
      const shown = Math.min(a.rows, 30);
      if (f === "tiny" && a.rows > 1)
        return [{ fit: "tiny", height: HEAD + 64, minWidth: 140, hidden: 2, said: "its count alone", gestures: [], contribution: c(0.2, 1, 12, 1) }];
      const cols = f === "whole" ? a.columns : key;
      const h = HEAD + 24 * (shown + 1) + (a.rows > 30 ? 24 : 0);
      return [{
        fit: f, height: h, minWidth: 180, natWidth: 40 + 120 * cols,
        // (what a narrow table leaves out is the share of its columns it drops: two of three is more than one of nine)
        hidden: (f === "whole" ? (a.columns * 72 > px ? 0.5 : 0) : a.columns > key ? (a.columns - key) / a.columns : 0) + (a.rows > 30 ? 0.5 : 0),
        said: f === "whole" ? (a.columns * 72 > px ? "its columns crowded" : "") : `its key columns (${a.columns - key} more when wider)`,
        gestures: role.writesClick ? [{ kind: "click", what: "row", target: { w: px, h: 24 } }] : [],
        contribution: c(0, ink(shown * cols, px, h), shown * cols * 8, 1),
      }];
    },
  },
  "stat-estimate": {
    kind: "stat",
    forms(px, a) {
      const per = Math.max(1, Math.floor(px / 150));
      const n = Math.max(1, a.tiles);
      const h = HEAD + Math.ceil(n / per) * 66;
      return [{ fit: fitAt(px), height: h, minWidth: 140, natWidth: 160 * n, hidden: fitAt(px) === "tiny" ? 1 : 0, said: fitAt(px) === "tiny" ? "no sparklines" : "",
        gestures: [], contribution: c(0.4, ink(n * 3, px, h), n * 16, n) }];
    },
  },
  "time-chart-estimate": {
    kind: "time-chart",
    forms(px, a, role) {
      const f = fitAt(px);
      const s = Math.min(Math.max(1, a.series), 8);
      const h = f === "whole" ? 288 : HEAD + 26 * s + 8;
      return [{ fit: f, height: h, minWidth: 200, hidden: stepOf(f), said: f === "whole" ? "" : "a sparkline a series, no axes",
        gestures: role.writesRange && f === "whole" ? [{ kind: "drag", what: "range", target: { w: px, h: h - HEAD - 30 } }] : [],
        contribution: c(0, ink(s * 40, px, h), s * 12, f === "whole" ? 2 + Math.min(s, 6) : 1) }];
    },
  },
  "bars-estimate": {
    kind: "bars",
    forms(px, a, role) {
      const f = fitAt(px);
      const n = Math.min(Math.max(1, a.rows), 20);
      const h = HEAD + 22 * n + 10;
      return [{ fit: f, height: h, minWidth: 200, natWidth: 640, hidden: f === "whole" ? 0 : 1, said: f === "whole" ? "" : "each bar its length alone",
        gestures: role.writesClick ? [{ kind: "click", what: "bar", target: { w: px, h: 22 } }] : [], contribution: c(0, ink(n * 2, px, h), n * 12, 1) }];
    },
  },
  "spans-estimate": {
    kind: "spans",
    forms(px, a, role) {
      const lanes = Math.max(1, a.lanes);
      const h = HEAD + lanes * 26 + 34 + (a.laned ? 0 : 22 * 3);
      const whole: Form = { fit: px < 300 ? "narrow" : "whole", height: h, minWidth: 280, hidden: px < 300 ? 1 : 0, said: "",
        gestures: [...(role.writesRange ? [{ kind: "drag" as const, what: "range" as const, target: { w: px, h: lanes * 26 } }] : []),
          ...(role.writesClick ? [{ kind: "click" as const, what: "lane" as const, target: { w: 120, h: 26 } }] : [])],
        contribution: c(0, ink(a.rows, px, h), lanes * 10, a.laned ? 2 : 1) };
      // the strip (a fit chosen by height): one row of ticks, the axis named at its ends. Free for a panel whose range
      // others read and that has no lanes to lose (it is a filter drawn as one); it keeps the drag, never a lane's click.
      const strip: Form = { fit: "strip", height: HEAD + STRIP_H, minWidth: 280,
        hidden: role.writesRange && !a.laned ? 0 : a.laned ? 1 + Math.min(2, lanes / 6) : 1,
        said: a.laned ? `${lanes} lanes merged into one row of ticks` : "the time in each state left out",
        gestures: role.writesRange ? [{ kind: "drag", what: "range", target: { w: px, h: STRIP_H - 20 } }] : [],
        contribution: c(0, ink(a.rows, px, HEAD + STRIP_H), 8, 1) };
      return role.writesClick && a.laned ? [whole] : [whole, strip];
    },
  },
  "diagram-estimate": {
    kind: "diagram",
    forms(px, a) {
      // (an ESTIMATE when its answer was not described: its drawing's width from its parts, diagramWidth; always drawn
      // whole, fitted into its box, so a box narrower than that shrinks its words: under the floor, legal only at the
      // page's full width)
      const nat = diagramWidth(a.nodes ?? 0);
      const k = nat ? Math.min(1, (px - 40) / nat) : 1;
      const legible = k >= 10 / 11;
      const roomy = px >= ROOMY;
      return [{ fit: !legible ? "small" : roomy ? "whole" : "narrow", height: roomy ? 430 : 330, minWidth: 300, natWidth: nat, hidden: (legible ? 0 : 1.5) + (roomy ? 0 : 0.5),
        said: !legible ? `fitted whole at ${Math.round(100 * k)}%: its words under the floor (${nat} px estimated from its ${a.nodes} parts)` : roomy ? "" : "drawn reduced: no names or values on its wires",
        gestures: [], contribution: c(0.1, 3, roomy ? 200 : 80, 3), ...(legible ? {} : { legible: false }) }];
    },
  },
  // the page's query (a one-line box that grows with its lines: an ESTIMATE of one line and its margins)
  "page-query": {
    kind: "page-query",
    forms: () => [{ fit: "whole", height: 44, minWidth: 0, hidden: 0, said: "", gestures: [], contribution: c(0, 0.5, 30, 1) }],
  },
  "document-estimate": {
    kind: "document",
    forms(px, a) {
      const lines = Math.max(1, Math.ceil((a.text * 7.2) / Math.max(120, px - 8)));
      return [{ fit: "whole", height: HEAD + lines * 20 + 4, minWidth: 200, natWidth: Math.min(760, 40 + a.text * 7.2), hidden: 0, said: "", gestures: [], contribution: c(0, 1, a.text, 1) }];
    },
  },
  "log-estimate": {
    kind: "log",
    forms(px) {
      const f = fitAt(px);
      return [{ fit: f, height: 320, minWidth: 300, hidden: stepOf(f) ? 1 : 0, said: "", gestures: [], contribution: c(0, 4, 600, 1) }];
    },
  },
};

/** A kind's model: the vocabulary's for its four kinds (when the panel's answer was described: else the estimate), the
 *  estimates for the rest (each form marked `vocab: false`), and any other kind one form at any width over its floor. */
const VOCAB_DESCRIBED = new Set(["table", "stat", "time-chart", "spans", "document", "diagram", "graph", "log", "bars", "decisions"]);
export function modelOf(kind: string, described = true): ComponentModel {
  const m = MODELS[described ? kind : `${kind}-estimate`] ?? MODELS[kind];
  if (m && VOCAB_DESCRIBED.has(kind) && described) return m;
  if (m) return { kind, forms: (px, a, role) => m.forms(px, a, role).map((f) => ({ ...f, vocab: false })) };
  return { kind, forms: (px) => [{ fit: fitAt(px), height: 300, minWidth: 240, hidden: stepOf(fitAt(px)), said: "", gestures: [], contribution: c(0, 2, 100, 2) }] };
}
