/* A panel's VISUAL ELEMENTS: what the eye can land on inside a panel (the owner, 2026-12-06: "The eye tracking seems to
   only look at entire panels. It should look inside the panels."). Each component reports its elements with a role
   and a box, two ways:

   - MEASURED (measure.ts): read from the drawn page after paint (the DOM, an SVG's marks, a canvas's recorded marks:
     canvas.ts), for the explain overlay (`ergostat.explain` = "elements") and to hold the prediction to the page;
   - PREDICTED (predict.ts): computed before drawing from the component's size function (lib/vocabulary) and the
     answer's characteristics (ElementChars), so the generator can price renderings never drawn (docs/solver/MODEL.md:
     `looks[p,r,w]`).

   Both give the same shape (El), the same ids for the same thing (`row3/c1`, `pane0/line1`, `tile2/number`), and the
   same features (features.ts), so the eye models (M1, M2) read one or the other alike. Boxes are panel-relative px:
   from the panel's own top left (the `article.panel`), x right, y down. */

export type Box = [x: number, y: number, w: number, h: number];

/** What an element is, read the same in every component. Containers (row, tile, pane, lane, entry) hold leaves. */
export type ElRole =
  // the frame
  | "title" | "note" | "empty"
  // tables and logs (C1, C7)
  | "header" | "header-cell" | "row" | "cell"
  // stat tiles (C2)
  | "tile" | "number" | "unit" | "label" | "delta" | "spark"
  // time charts (C3)
  | "pane" | "pane-head" | "plot" | "line" | "latest" | "peak" | "threshold" | "mark" | "mark-label" | "tick" | "axis" | "brush"
  | "legend" | "legend-entry" | "said"
  // bars (C4)
  | "bar" | "bar-label" | "bar-value"
  // spans (C5)
  | "lane" | "lane-label" | "span" | "span-label"
  // drawings (C6, C9-C11)
  | "node" | "node-label" | "edge" | "edge-label"
  // documents, decisions (C8, C12)
  | "heading" | "paragraph" | "field-label" | "field" | "code" | "entry" | "button";

/** Roles that hold other elements: the eye lands on what they hold, never on them as well (M1 counts only what they
 *  leave uncovered). */
export const CONTAINERS = new Set<ElRole>(["row", "tile", "pane", "plot", "lane", "entry", "header", "legend"]);
/** Roles that are words (a reader reads them), against marks (a reader sees them). */
export const TEXT_ROLES = new Set<ElRole>(["title", "note", "empty", "header-cell", "cell", "number", "unit", "label", "delta",
  "pane-head", "latest", "mark-label", "tick", "legend-entry", "said", "bar-label", "bar-value", "lane-label", "span-label",
  "node-label", "edge-label", "heading", "paragraph", "field-label", "field", "code", "button"]);
export const NUMBER_ROLES = new Set<ElRole>(["number", "bar-value", "latest"]);

/** A hue that means something (invariant 13: red with the word for off, amber for a warning, the accent for
 *  interaction): none for ink. */
export type Hue = "off" | "warn" | "accent";

export interface El {
  /** unique inside its panel: `title`, `row3`, `row3/c1`, `tile0/number`, `pane0/line1`, `node:<id>` */
  id: string;
  role: ElRole;
  /** panel-relative px */
  box: Box;
  /** the container it is in (`row3` for `row3/c1`) */
  parent?: string;
  /** characters of text it shows (a word element); 0 or absent for a mark */
  chars?: number;
  /** its font size, px (a word element) */
  font?: number;
  /** its font weight (400 regular, 600 bold) or, for a mark, its stroke width ×100 */
  weight?: number;
  /** its colour's contrast against the page's background (WCAG ratio, 1 to 21) */
  contrast?: number;
  /** a hue that means something; absent: ink */
  hue?: Hue;
  /** it is what the panel answers (a stat's number, a chart's latest value, a red cell): set by the answer rule */
  answer?: boolean;
  /** its place in the component's own reading order (0 first; features.ts `rankElements`) */
  rank?: number;
  /** coordinates that are estimates (predicted only): any of x, y, w, h (as the vocabulary's `est`) */
  est?: string;
  /** its ink comes from the answer's data (a cell, a number, a line, a node, a series' name, the answer that there is
   *  none), against the page's template (a title, a note written in the configuration, a column's heading, an axis'
   *  words, a button): Tufte's data-ink (invariant 13; the owner, 2026-12-06: "track which things on a panel are
   *  derived from data"). features.ts `isDataRole`, overridden by a component's `data-ink` attribute. */
  data: boolean;
  /** words filled from a template (a panel's `says:`): how many of its characters came from the data, the rest the
   *  template's own ("12 waiting": 2 of 10). Absent: all of them (data) or none (template). */
  dataChars?: number;
}

/** A panel's elements, measured or predicted. */
export interface PanelElements {
  panel: string;
  /** the component kind (table, stat, time-chart, bars, spans, diagram, log, document, decisions), or "" unknown */
  kind: string;
  /** the form drawn (whole, narrow, tiny, sparks ...), when known */
  form?: string;
  /** the panel's box: on the page (measured: document px; predicted: the page geometry's) */
  box: Box;
  source: "measured" | "predicted";
  /** the page section that holds it, when its page names its sections (the Query page's `data-key`) */
  section?: string;
  elements: El[];
}

export const area = (b: Box) => Math.max(0, b[2]) * Math.max(0, b[3]);
export const centre = (b: Box): [number, number] => [b[0] + b[2] / 2, b[1] + b[3] / 2];
export function union(bs: Box[]): Box | null {
  const ok = bs.filter((b) => b[2] > 0 || b[3] > 0);
  if (!ok.length) return null;
  const x0 = Math.min(...ok.map((b) => b[0])), y0 = Math.min(...ok.map((b) => b[1]));
  const x1 = Math.max(...ok.map((b) => b[0] + b[2])), y1 = Math.max(...ok.map((b) => b[1] + b[3]));
  return [x0, y0, x1 - x0, y1 - y0];
}
/** Intersection over union of two boxes (0 to 1). */
export function iou(a: Box, b: Box): number {
  const x0 = Math.max(a[0], b[0]), y0 = Math.max(a[1], b[1]);
  const x1 = Math.min(a[0] + a[2], b[0] + b[2]), y1 = Math.min(a[1] + a[3], b[1] + b[3]);
  const i = Math.max(0, x1 - x0) * Math.max(0, y1 - y0);
  const u = area(a) + area(b) - i;
  return u > 0 ? i / u : 0;
}
