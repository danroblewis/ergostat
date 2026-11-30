/* The chart families' builds by name (lib/forms.ts declares what each takes and its options), and the answers merged
   as a family reads them (panels.js `mergedResult` and frames.js `drawable`, ported from the 2026-11-22 page). */

import type { Query, Result } from "../../../lib/query";
import type { Build, Merged } from "./frame";
import { bar } from "./bar";
import { candlestick } from "./candle";
import { box, histogram } from "./dist";
import { bode, nyquist, poleZero } from "./freq";
import { heatmap } from "./heat";
import { line, phase, scatter } from "./xy";
import { areaTone, lineInk } from "../inks";

export { FormView } from "./FormView";

export { parseUnit } from "./numbers";

export const BUILDS: Record<string, Build> = { line, bar, scatter, phase, histogram, box, heatmap, candlestick, bode, nyquist, "pole-zero": poleZero };

const ink = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const OTHER = "other";

/** A table as `family` reads it: a scatter its first two measures against each other, the rest each measure across
 *  the one dimension. The server's own layout is kept when it has one. */
function drawable(r: Result, family: string): Result {
  if (r.shape !== "table" || r.error) return r;
  const dims = r.dims || [], ms = r.measures || [], rows: any[][] = r.rows || [], d = dims.length;
  if (family === "scatter" && ms.length >= 2) {
    return { ...r, unit: ms[1].unit, x: { type: "field", label: ms[0].name, unit: ms[0].unit, scale: "number" },
      series: [{ name: ms[1].name, xs: rows.map((x) => x[d]), values: rows.map((x) => x[d + 1]), ids: null } as any] };
  }
  if (r.x && r.series) return r;
  if (d !== 1) return { ...r, series: [] };
  const dim = dims[0], type = dim.edges ? "bins" : dim.type === "string" ? "category" : "field";
  return { ...r, x: { type, label: dim.name, unit: "", scale: type === "category" ? "category" : "number", ...(dim.edges ? { edges: dim.edges } : {}) },
    series: ms.map((m: any, j: number) => ({ name: m.name, xs: rows.map((x) => x[0]), values: rows.map((x) => x[1 + j]), ids: null })) as any };
}

/** Every shown answer's series on one list, each with its key, its ink (never a hue: its tone, dash and weight, and
 *  its grey as a band or a bar: charts/inks.ts), its X values and times; a query's word
 *  before a series' name when the panel has several queries. */
export function merged(results: Result[], queries: Query[], family: string): Merged {
  const good = results.map((r) => drawable(r, family));
  const shown = queries.filter((q) => !q.hidden), many = shown.length > 1;
  const word = (q: Query | undefined, id: string) => q?.label || q?.series || q?.field || q?.measure || q?.type || id;
  const series: Merged["series"] = [];
  const count = good.reduce((n, r) => n + ((r.series || []) as any[]).filter((one) => one.name !== OTHER).length, 0);
  let slot = 0;
  for (const r of good) {
    const q = shown.find((x) => String(x.id) === String(r.id));
    for (const one of (r.series || []) as any[]) {
      const other = one.name === OTHER;
      const own = lineInk(slot);
      const name = one.name && one.name !== "y" ? (many ? `${word(q, r.id)}: ${one.name}` : one.name) : word(q, r.id);
      series.push({ ...one, key: `${r.id}\u0000${one.name ?? ""}`, colour: other ? ink("--muted") : own.stroke,
        dash: other ? [2, 2] : own.dash, width: own.width, area: other ? ink("--fill") : areaTone(slot, count), times: one.times || r.times || null,
        name, xs: one.xs || r.times || [], values: one.values || [] });
      if (!other) slot++;
    }
  }
  const first: any = good[0] || {};
  return { ...first, xType: first.frequency ? "frequency" : first.x?.type || "time", x: first.x || { type: "time" }, series,
    capped: good.reduce((n, r) => n + (r.capped || 0), 0) };
}
