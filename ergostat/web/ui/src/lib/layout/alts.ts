/* A panel's component and options as unknowns (docs/solver/MODEL.md §2: `component(p)`, `options(p)`): the renderings
   the Design Bible allows its answer's shape (DESIGN-BIBLE.md 2.15, lib/pivot.ts), each with the options that change
   its geometry, and what each conveys (MODEL.md §1.5). The solver chooses among them; nothing here chooses.

   Facts only, read from the answer's characteristics the page already measured (AnswerFacts: rows, columns, series,
   tiles): its shape (series, or a table), and per rendering its vocabulary stats, so the size function (contract.ts,
   the vocabulary's ladder of forms) gives each one's legal forms and heights at each span.

   The rules (few, general; each the Bible's or MODEL.md's, not a page's):
   - shape: series → time chart, stat, table; a table → table; a table of one row → stat; a table of a label and a
     value → bars (the Bible's "table of one dimension"); bars' answer → table.
   - conveyance: a stat conveys a value (with a sparkline, a trend too); a table a value, and a comparison over its
     rows; bars a comparison; a time chart a trend, and a comparison over its series. A rendering is legal for a panel
     only when it conveys everything the panel's own (the YAML's or the candidate's) conveys: the question's need.
   - options with a finite domain: a stat's sparkline (on, off; on only over a series), a time chart's legend (below,
     at the lines' ends; only with two series or more).
   Only the general components are swapped (table, stat, bars, time chart); the special ones (diagram, spans, log,
   document, decisions) draw what only they can and stay themselves. PLACEHOLDER conveyance, for the owner's review. */

import type { PanelCfg, Stats } from "../vocabulary";
import type { PanelFacts } from "./description";

export type AnswerKind = "value" | "trend" | "comparison";

export interface Alt {
  /** the component (a Bible kind) */
  kind: string;
  /** the options it is drawn with (merged over the panel's draw) */
  draw: Record<string, unknown>;
  /** what it conveys of this answer */
  conveys: AnswerKind[];
  /** the vocabulary's reading of it, for its size function */
  cfg?: PanelCfg;
  stats?: Stats;
  /** the panel's own (the YAML's, or the candidate's) */
  own: boolean;
}

export const SWAPPABLE = new Set(["table", "stat", "bars", "time-chart"]);

const conveysOf = (kind: string, draw: Record<string, unknown>, a: { rows: number; series: number }): AnswerKind[] => {
  if (kind === "stat") return draw.spark && a.series > 0 ? ["value", "trend"] : ["value"];
  if (kind === "table") return a.rows > 1 ? ["value", "comparison"] : ["value"];
  if (kind === "bars") return ["comparison"];
  if (kind === "time-chart") return a.series > 1 ? ["trend", "comparison"] : ["trend"];
  return [];
};

/** Every rendering the panel's answer allows that conveys what its own does, its own first. */
export function altsOf(p: PanelFacts): Alt[] {
  const cfg0 = (p.cfg || {}) as PanelCfg;
  // (its own options, as the domains below name them: a legend below the chart is the default, no option)
  const ownDraw: Record<string, unknown> = { ...(cfg0.spark ? { spark: true } : {}), ...(cfg0.legend && cfg0.legend !== "below" ? { legend: cfg0.legend } : {}) };
  const own: Alt = { kind: p.kind, draw: {}, conveys: conveysOf(p.kind, ownDraw, p), cfg: p.cfg, stats: p.stats, own: true };
  if (!SWAPPABLE.has(p.kind) || p.head || p.silent || p.empty || p.family || p.repeated || !p.cfg) return [own];
  const series = p.series || 0, rows = p.rows || 0;
  const base: PanelCfg = { ...cfg0, columns: undefined, spark: false, legend: undefined };
  const out: Alt[] = [own];
  const add = (kind: string, draw: Record<string, unknown>, cfg: PanelCfg, stats: Stats) => {
    const conveys = conveysOf(kind, draw, p);
    if (!own.conveys.every((k) => conveys.includes(k))) return;                  // (conveyance: the question's need)
    if (kind === p.kind && JSON.stringify(draw) === JSON.stringify(ownDraw)) return;
    out.push({ kind, draw, conveys, cfg, stats, own: false });
  };
  const fitted = { ...base, fit: true };
  if (series > 0) {
    // (a series: a time chart, a stat of its last values (with a sparkline: its trend), a table of its series)
    const panes = p.stats?.panes ?? 1;
    add("time-chart", {}, { ...fitted }, { series, panes });
    if (series > 1) add("time-chart", { legend: "end" }, { ...fitted, legend: "end" }, { series, panes });
    if (series <= 6) {
      add("stat", {}, { ...fitted, label: true }, { tiles: series });
      add("stat", { spark: true }, { ...fitted, label: true, spark: true }, { tiles: series });
    }
    add("table", {}, { ...base, columns: [{ name: "series", chars: 16 }, { name: "value", chars: 8 }] }, { rows: series, columns: 2 });
  } else if (rows > 0) {
    // (a table: a table; of one row, a stat; of a label and a value, bars)
    const cols = p.kind === "table" && cfg0.columns?.length ? cfg0.columns : [{ name: "label", chars: 16 }, { name: "value", chars: 8 }];
    add("table", {}, { ...base, columns: cols }, { rows, columns: cols.length });
    if (rows === 1) add("stat", {}, { ...fitted, label: true }, { tiles: Math.max(1, cols.length - 1) });
    if (cols.length === 2 || p.kind === "bars") add("bars", {}, { ...base, beside: 0 }, { rows, label_chars: Math.max(4, ...cols.slice(0, 1).map((c) => c.chars ?? 8)) });
  }
  return out;
}

/** The panel's facts as the vocabulary reads it drawn as `a`. */
export const asAlt = (p: PanelFacts, a: Alt, i: number): PanelFacts => (a.own ? p : { ...p, id: `${p.id}#${i}`, kind: a.kind, cfg: a.cfg, stats: a.stats });
