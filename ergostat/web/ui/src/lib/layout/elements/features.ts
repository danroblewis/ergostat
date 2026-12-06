/* The features of an element the attention models read (M1's content utility, M2's chain), the same for a measured
   element and a predicted one: its area, its ink (contrast and weight), its text size, whether it is the answer, its
   hue (only where a token means off, a warning or interaction), its place inside the panel, and its rank in the
   component's own reading order (a table read row by row; a chart: title, latest value, then the line). Pure. */

import { CONTAINERS, NUMBER_ROLES, TEXT_ROLES, area, type Box, type El, type ElRole, type PanelElements } from "./types";

/** The contrast of each foreground token against --bg, light scheme (styles/style.css's own comments: --ink 14:1,
 *  --muted 6.7:1, --warn 4.9:1); what a predicted element is given when nothing was measured. */
export const TOKEN_CONTRAST: Record<string, number> = { ink: 14.0, "ink-2": 9.9, muted: 6.7, off: 5.6, warn: 4.9, accent: 5.6, line: 3.5 };

// ---- reading order: each kind's own (the component's internal scan), then top to bottom, left to right
const ORDER: Record<string, Partial<Record<ElRole, number>>> = {
  table: { title: 0, note: 1, header: 2, "header-cell": 2, row: 3, cell: 3, empty: 3, said: 9 },
  log: { title: 0, note: 1, header: 2, "header-cell": 2, row: 3, cell: 3, empty: 3 },
  stat: { title: 0, note: 1, tile: 2, number: 2, unit: 2, label: 2, delta: 2, spark: 2, empty: 2 },
  "time-chart": { title: 0, note: 1, latest: 2, "legend-entry": 3, legend: 3, peak: 4, "pane-head": 5, pane: 5, plot: 6, line: 6,
    threshold: 7, mark: 8, "mark-label": 8, tick: 9, axis: 10, brush: 11, said: 12 },
  bars: { title: 0, note: 1, header: 2, "header-cell": 2, row: 3, "bar-label": 3, bar: 3, "bar-value": 3, mark: 3 },
  spans: { title: 0, note: 1, lane: 2, "lane-label": 2, span: 2, "span-label": 2, axis: 3, tick: 3, said: 4, row: 5, cell: 5 },
  diagram: { title: 0, note: 1, node: 2, "node-label": 2, edge: 3, "edge-label": 3, said: 4 },
  document: { title: 0, note: 1 },
  decisions: { title: 0, note: 1 },
};
/** Inside one container, the order its parts are read in (a tile: its number, then unit, label, delta, sparkline). */
const INTRA: Partial<Record<ElRole, number>> = { number: 0, unit: 1, label: 2, delta: 3, spark: 4, "bar-label": 0, bar: 1, "bar-value": 2,
  "lane-label": 0, span: 1, "span-label": 2, node: 0, "node-label": 1, edge: 0, "edge-label": 1 };
/** Kinds read container by container (a table row by row, a stat tile by tile); others read by role first. */
const BY_CONTAINER = new Set(["table", "log", "stat", "bars", "spans", "diagram", "decisions"]);

/** Ranks the elements in the component's reading order (sets `rank`, 0 first); returns them sorted. */
export function rankElements(kind: string, els: El[]): El[] {
  const order = ORDER[kind] || {};
  const byId = new Map(els.map((e) => [e.id, e]));
  const grouped = BY_CONTAINER.has(kind);
  const key = (e: El): number[] => {
    const p = grouped && e.parent ? byId.get(e.parent) : undefined;
    const anchor = p ? p.box : e.box;
    return [order[e.role] ?? 50, grouped ? Math.round(anchor[1]) : 0, grouped ? Math.round(anchor[0]) : 0,
      CONTAINERS.has(e.role) ? 0 : 1, INTRA[e.role] ?? 9, Math.round(e.box[1]), Math.round(e.box[0])];
  };
  const keyed = els.map((e) => [key(e), e] as const);
  keyed.sort((a, b) => { for (let i = 0; i < a[0].length; i++) if (a[0][i] !== b[0][i]) return a[0][i] - b[0][i]; return a[1].id < b[1].id ? -1 : 1; });
  return keyed.map(([, e], i) => { e.rank = i; return e; });
}

/** What a panel says at a glance, before any question: a stat's numbers, a chart's latest values and the points it
 *  labels as outside, and anything drawn red or amber. A question-specific answer is the caller's to set. */
export function markAnswers(kind: string, els: El[]): void {
  for (const e of els) {
    if (e.hue === "off" || e.hue === "warn") e.answer = true;
    else if (kind === "stat" && e.role === "number") e.answer = true;
    else if (kind === "time-chart" && (e.role === "latest" || e.role === "peak")) e.answer = true;
    else if (kind === "table" && e.role === "number") e.answer = true;     // (a table drawn as its count)
  }
}

export interface Features {
  id: string;
  role: ElRole;
  /** words, a number, a mark: M1's kinds */
  kind: "text" | "number" | "graphic" | null;
  area: number;
  /** contrast (WCAG ratio) and ink: (1 − 1/contrast) × weight/400, a bold word heavier, a hairline lighter */
  contrast: number;
  ink: number;
  font: number;
  answer: boolean;
  hue: El["hue"] | null;
  /** its centre inside its panel, 0 to 1 each way */
  px: number;
  py: number;
  rank: number;
  container: boolean;
}

export function kindOfRole(role: ElRole): Features["kind"] {
  if (CONTAINERS.has(role)) return null;
  if (NUMBER_ROLES.has(role)) return "number";
  if (TEXT_ROLES.has(role)) return "text";
  return "graphic";
}

/** One element's features, inside a panel of size `panel` (w, h). */
export function featuresOf(e: El, panel: Box): Features {
  const contrast = e.contrast ?? (e.hue ? TOKEN_CONTRAST[e.hue] : TOKEN_CONTRAST.ink);
  const weight = e.weight ?? (TEXT_ROLES.has(e.role) ? 400 : 150);
  const [w, h] = [Math.max(1, panel[2]), Math.max(1, panel[3])];
  return {
    id: e.id, role: e.role, kind: kindOfRole(e.role), area: area(e.box), contrast,
    ink: Math.round((1 - 1 / Math.max(1, contrast)) * (weight / 400) * 1000) / 1000,
    font: e.font ?? 0, answer: !!e.answer, hue: e.hue ?? null,
    px: Math.min(1, Math.max(0, (e.box[0] + e.box[2] / 2) / w)), py: Math.min(1, Math.max(0, (e.box[1] + e.box[3] / 2) / h)),
    rank: e.rank ?? 0, container: CONTAINERS.has(e.role),
  };
}

/** Every element's features on a panel. */
export const panelFeatures = (p: PanelElements): Features[] => p.elements.map((e) => featuresOf(e, [0, 0, p.box[2], p.box[3]]));

/** Counts by role (a page's report). */
export function countByRole(els: El[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const e of els) out[e.role] = (out[e.role] || 0) + 1;
  return out;
}
