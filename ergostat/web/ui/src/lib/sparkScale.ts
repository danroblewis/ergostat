/* The y scales of small lines (Design Bible C1's sparkline cell, C2's tile spark, the Spark of a goal or a narrow time
   chart). Pure, so a test runs them in node (tests/test_spark_scale.py).

   Two rules, from the honest-inference review (2026-12-05):
   - sparklines side by side are read as a comparison, so the rows of one column (a panel's tiles) share one scale, a
     scale for each unit when their rows say different units; a row rising from 2 to 3 never draws as tall as one
     rising from 200 to 300;
   - a small line of a quantity that starts at zero (ergostat's counts, levels and rates) includes zero, so a small
     change never looks large; where the scale leaves zero out (a goal's band sets it, or values below zero), it says
     so: `cut` is true and the drawing marks the break. */

/** A sparkline's vertical scale: `bottom` to `top`; `shared` how many rows draw on it (1: its own); `unit` theirs. */
export interface SparkScale { bottom: number; top: number; shared: number; unit?: string }

/** One row of a column of sparklines: its values, its unit, and its `range` dashes (null: none). */
export interface SparkRow { values: (number | null)[]; unit?: string; lo?: number | null; hi?: number | null }

const fin = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** The scale of rows drawn together: from zero (or the lowest value or dash below it) to the highest value or dash,
 *  or to `cap` (C1's y.max: a value above it cut, with a break). */
export function sparkScaleOf(rows: SparkRow[], cap?: number | null): Omit<SparkScale, "shared" | "unit"> {
  const vs = rows.flatMap((r) => r.values.filter(fin));
  const los = rows.map((r) => r.lo).filter(fin), his = rows.map((r) => r.hi).filter(fin);
  const top = fin(cap) ? cap : Math.max(...vs, ...his, 1e-9);
  const bottom = Math.min(0, ...vs, ...los);
  return { bottom, top: top > bottom ? top : bottom + 1 };
}

/** Each row's scale, shared with the rows of its unit (a column's rows that say no unit: one scale for all). A row
 *  with no value has none (null). */
export function sharedScales(rows: SparkRow[], cap?: number | null): (SparkScale | null)[] {
  const by = new Map<string, SparkRow[]>();
  for (const r of rows) {
    if (!r.values.some(fin)) continue;
    const k = r.unit ?? "";
    if (!by.has(k)) by.set(k, []);
    by.get(k)!.push(r);
  }
  const scales = new Map([...by].map(([k, rs]) => [k, { ...sparkScaleOf(rs, cap), shared: rs.length, unit: k || undefined }]));
  return rows.map((r) => (r.values.some(fin) ? scales.get(r.unit ?? "")! : null));
}

/** How many scales a column's rows are drawn on (more than one: a scale a unit, said in the heading). */
export const scaleCount = (scales: (SparkScale | null)[]): number => new Set(scales.filter(Boolean)).size;

/** A goal or a narrow time chart's line (charts/Spark.tsx): its values, its goal's allowed region or setpoint. */
export interface SparkGoal { lo: number | null; hi: number | null; floor?: number | null }

/** The domain of a small line: with a goal, its values and the goal's allowed region (or setpoint), never below a
 *  count's floor; with none, its values and zero, unless `zero` is false (a quantity whose zero means nothing). `cut`:
 *  zero is left out of it, which the drawing must say. */
export function sparkDomain(values: number[], allowed?: SparkGoal | null, setpoint?: number | null,
  zero = true): { lo: number; hi: number; cut: boolean } {
  const vs = values.filter(fin);
  let lo = vs.length ? Math.min(...vs) : 0, hi = vs.length ? Math.max(...vs) : 0;
  const edges = allowed ? [allowed.lo, allowed.hi].filter(fin) : fin(setpoint) ? [setpoint] : [];
  for (const e of edges) { lo = Math.min(lo, e); hi = Math.max(hi, e); }
  if (allowed?.floor != null) lo = Math.max(allowed.floor, Math.min(lo, allowed.floor));
  else if (!allowed && !fin(setpoint) && zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
  if (hi === lo) hi = lo + 1;
  return { lo, hi, cut: lo > 0 || hi < 0 };
}
