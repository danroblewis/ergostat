import { SPAN, WIDTHS, type Width } from "../../lib/arrange";

/* Where a bare slice's sections go on the Query page (docs/stories/11-the-whole-slice-on-the-query-page.md, *Laid out
   on the dashboard grid*): the dashboard's grid of twelve columns (styles/panels.css; a section spans s 4, m 6, l 8,
   full 12, as a panel does), its first arrangement guessed from what each section draws, then the viewer's own, moved
   and resized there and remembered in their browser by the query's shape.

   The first arrangement, deterministic, in 12.2's order (the diagrams first), never reordered:
     1. a section that is absent, or answered with nothing to draw, is left out;
     2. a diagram (dynamics, control, process) is full width, or half when it is small (8 parts drawn or fewer);
     3. a table, a series and a log are half width, so two of them stand side by side;
     4. a small one is a third: a table of 3 rows or fewer, a stat;
     5. the rows are filled in order: a section goes on the row if it fits in what is left of the twelve columns, else
        a new row begins, and the last section of the row it ends is widened to fill it (a half alone is full width, a
        third beside a half two thirds);
     6. heights by what is drawn: a diagram as tall as its drawing (its own cap, then it pans); a table of 8 rows or
        fewer as tall as its rows, one of more than 20 the taller height; a log of more than 20 events, and a chart of
        more than 6 series, the taller height; else the usual. Past its height a section scrolls inside.
   Until a section's answer is here it is laid out by its kind alone (rules 2 and 3 at their usual sizes). */

/** A section's place on the grid: its width, the taller height, or as tall as what it draws. */
export type Cell = { size: Width; tall?: boolean; fit?: boolean };
/** What a section draws, as far as the layout needs: its form, and how many of its things (parts drawn, rows, series,
 *  events) once its answer is here. */
export type Measure = { form: "diagram" | "table" | "series" | "log" | "stat"; n?: number };
/** The viewer's arrangement: the sections' order (by key) and each one's place. */
export type Arrangement = { order: string[]; cells: Record<string, Cell> };

const SMALL_DIAGRAM = 8;
const FEW_ROWS = 3;
const FIT_ROWS = 8;
const MANY = 20;
const MANY_SERIES = 6;

function firstCell(m: Measure): Cell {
  const n = m.n;
  switch (m.form) {
    case "diagram": return { size: n != null && n <= SMALL_DIAGRAM ? "m" : "full", fit: true };
    case "stat": return { size: "s", fit: true };
    case "table": return { size: n != null && n <= FEW_ROWS ? "s" : "m", ...(n != null && n <= FIT_ROWS ? { fit: true } : n != null && n > MANY ? { tall: true } : {}) };
    case "log": return { size: "m", ...(n != null && n > MANY ? { tall: true } : {}) };
    case "series": return { size: "m", ...(n != null && n > MANY_SERIES ? { tall: true } : {}) };
  }
}

/** The first arrangement of `keys` (in order; those to leave out already left out), by rules 2 to 6. */
export function laidOut(keys: string[], measures: Record<string, Measure>): Record<string, Cell> {
  const out: Record<string, Cell> = {};
  let row: string[] = [];
  let used = 0;
  const close = () => {
    const last = row[row.length - 1];
    if (last && used < 12) {
      const want = SPAN[out[last].size] + 12 - used;
      const w = WIDTHS.find((x) => SPAN[x] === want);
      if (w) out[last] = { ...out[last], size: w };
    }
    row = [];
    used = 0;
  };
  for (const k of keys) {
    const c = firstCell(measures[k] || { form: "table" });
    if (used + SPAN[c.size] > 12) close();
    out[k] = c;
    row.push(k);
    used += SPAN[c.size];
  }
  close();
  return out;
}

/** The arrangement drawn: the viewer's where they have one (its order first, any section it does not know after it,
 *  at its first place), else the first. */
export function arranged(keys: string[], measures: Record<string, Measure>, own: Arrangement | null): { order: string[]; cells: Record<string, Cell> } {
  if (!own) return { order: keys, cells: laidOut(keys, measures) };
  const order = [...own.order.filter((k) => keys.includes(k)), ...keys.filter((k) => !own.order.includes(k))];
  const first = laidOut(order, measures);
  return { order, cells: Object.fromEntries(order.map((k) => [k, own.cells[k] || first[k]])) };
}

/** A query's shape, which an arrangement is remembered by: its start and each step's first word, its values left out
 *  (`all | goal router-budget` and `all | goal another` are one shape); an `as (…)` whole, as its members are shapes. */
export function shapeOf(text: string): string {
  const plain = text.replace(/'[^']*'|"[^"]*"/g, "''").replace(/#[^\n]*/g, "");
  return plain.split("|").map((s, i) => {
    const t = s.trim().replace(/\s+/g, " ");
    if (i > 0 && /^as\b/.test(t)) return t;
    return t.split(" ")[0];
  }).join(" | ");
}

const STORE = "ergostat.slice-layout";

function readAll(): Record<string, Arrangement> {
  try {
    const v = JSON.parse(localStorage.getItem(STORE) || "{}");
    return v && typeof v === "object" ? v : {};
  } catch {
    return {};
  }
}

/** The viewer's arrangement of a query's shape (none: the first is drawn). */
export function readArrangement(shape: string): Arrangement | null {
  const a = readAll()[shape];
  return a && Array.isArray(a.order) && a.cells && typeof a.cells === "object" ? a : null;
}

/** Remembered in this browser (null: forgotten, the first drawn again). A convenience: a private window keeps it for
 *  the page alone. */
export function writeArrangement(shape: string, a: Arrangement | null) {
  try {
    const all = readAll();
    if (a) all[shape] = a; else delete all[shape];
    localStorage.setItem(STORE, JSON.stringify(all));
  } catch { /* (storage refused: the arrangement is this page's alone) */ }
}
