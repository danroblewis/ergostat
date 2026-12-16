import { useLayoutEffect, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { useWidth } from "../hooks/useWidth";
import { apiPost } from "../lib/api";
import { ago, clock, clockSec, dur, fmt, linkPair, shareText, stamp, textOf, timeField, usd, wordsOf } from "../lib/format";
import { agentHref, goalHref, itemHref, materializationHref, routeTable, scopeHref } from "../lib/hrefs";
import { RUNG_NAMES } from "../lib/rung";
import { scaleCount, sparkScaleOf, sharedScales, type SparkScale } from "../lib/sparkScale";
import { fill, sayFirst, sayFirstParts } from "../lib/says";
import { arrange as arrange_, fieldWords, LIST_FIRST, type Arrangement, type Block, type ShapeMeta } from "../lib/fieldShape";
import type { Result } from "../lib/query";
import { bucketed, clipTop, dashOf, deltaAt, errorOf, excludedOf, numbers, panes, ticks, unitWord, valueAt, xmr, type Span, type TSeries } from "../lib/timechart";
import { timeTicks } from "./charts/forms/plotMath";
import { Code, Markdown } from "./Markdown";
import { StateGraph, type SheetBox } from "./StateGraph";
import { AppLink, Fold, Rung } from "./ui";
import { asksForPage, useDialog } from "./dialogContext";

/* The Design Bible's general components (docs/DESIGN-BIBLE.md section 3), drawn from an answer of the table shape (S2:
   typed columns and rows) and configured by their options, knowing nothing of ergostat but what reaches them as data
   or options: C1 the table (and its cell formats), C2 stat tiles, C4 bars, C5 spans, C8 the document. Each panel of
   one asks its query (components/panels/kinds/general.tsx) and hands the answer here. */

export type Row = Record<string, any>;

/** An answer's rows as records by column name, and its columns in order (a table's typed columns, else its names
 *  then its measures). */
export function rowsOf(r: Result | undefined): { columns: string[]; rows: Row[] } {
  if (!r || !Array.isArray(r.rows)) return { columns: [], rows: [] };
  const columns = r.columns ? r.columns.map((c) => c.name)
    : [...(r.dims || []), ...(r.measures || [])].map((c: { name: string }) => c.name);
  return { columns, rows: r.rows.map((row) => Object.fromEntries(columns.map((c, i) => [c, (row as unknown[])[i]]))) };
}

/** A template's `{column}`s filled from a row (an unknown one left as written). */
export const filledIn = (t: string, row: Row, say: (k: string, v: unknown) => string = (_k, v) => fmt(v)) =>
  t.replace(/\{([A-Za-z_][A-Za-z0-9_ ]*?)\}/g, (m, k: string) => (k in row ? say(k, row[k]) : m));   // (a column of words: {rung n})

const parsed = (v: unknown): any => {
  if (typeof v !== "string") return v;
  try { return JSON.parse(v); } catch { return v; }
};

// ---- C1's cell formats

/** An address a link pair names (lib/format linkPair): an item's (/item/ID, as ergostat's own answers write it) at its
 *  materialization's address; another of the page's as written; a web address as it is. */
export const pairHref = (to: string): string => {
  const [path, q = ""] = to.split("?");
  const rest = (head: string) => { const t = path.slice(head.length); try { return decodeURIComponent(t); } catch { return t; } };
  if (path.startsWith("/item/")) return itemHref(rest("/item/"), undefined, new URLSearchParams(q).get("materialization"));
  if (path.startsWith("/materializations/")) return materializationHref(rest("/materializations/"));
  if (path.startsWith("/goals/")) return goalHref(rest("/goals/"));
  if (path.startsWith("/agents/")) return agentHref(rest("/agents/"));
  if (path === "/query" || path === "/diagrams" || path === "/inbox") return scopeHref("", path.slice(1), q);
  return to;
};

/** A link pair drawn: its text, linked when it names where to (a web address opened apart). */
export function PairLink({ text, to }: { text: string; to: string | null }) {
  if (!to) return <>{text}</>;
  return /^https?:\/\//.test(to) ? <a href={to} target="_blank" rel="noopener noreferrer">{text}</a> : <AppLink to={pairHref(to)}>{text}</AppLink>;
}

/** Link pairs in a line: " · " between them, a space alone after words that end in a colon (a note: its sentence,
 *  then its links). */
export function PairLine({ pairs }: { pairs: { text: string; to: string | null }[] }) {
  return (
    <span className="cell-list" data-links>{pairs.map((l, i) => (
      <span key={i}>{i ? (pairs[i - 1].text.endsWith(":") || (!l.to && l.text.startsWith("(")) ? " " : " · ") : ""}<PairLink {...l} /></span>))}</span>
  );
}

/** A map or a list where a word goes (a cell, a tile's label): its link pairs as links; else its words, cut at `n`
 *  letters, in full on hover. Never "[object Object]". */
export function Brief({ v, n = 80 }: { v: unknown; n?: number }) {
  const xs = Array.isArray(v) ? v : [v];
  const links = xs.map(linkPair);
  if (xs.length && links.every(Boolean)) return <PairLine pairs={links as { text: string; to: string | null }[]} />;
  const w = wordsOf(v);
  return <span className="cell-words" title={w}>{w.length > n ? `${w.slice(0, n - 1)}…` : w}</span>;
}

export interface ColumnDef {
  /** unit: the words after a number (a time in hours, h or hours, said as a duration: 21m); `{column}` the row's own
   *  unit (a goal's `unit` reading: each goal in its own) */
  name: string; title?: string; format?: string; unit?: string; to?: string;
  /** what a cell with no value says (an empty list too): "–" when not given, "" nothing */
  none?: string;
  /** a list cell: a value a line (its row as tall as its longest list), not separated by dots on one line */
  lines?: boolean;
  /** sparkline: two muted dashes (numbers, or columns of the row); bars a bucket; a bucket above y.max cut, with a
   *  break; from: a query whose series named by the row's `join` column is its cell; bucket: seconds a point, its
   *  counts summed (60: a point a minute) */
  range?: [number | string, number | string]; style?: string; y?: { max?: number }; from?: string; bucket?: number;
  /** indicator: the value's column, the setpoint range and the scale's ends (numbers, or columns; a scale's hi auto) */
  value?: string; band?: [number | string | null, number | string | null]; scale?: [number | string, number | string];
  /** actions: the column naming what its buttons answer (none: id); indicator: the words with no value ({column}s) */
  id?: string; empty?: string; width?: number;
  /** the cell's words, filled from its row: `{column}`, `{column|duration}` (lib/says.ts); none, or not all there: its value */
  text?: string | string[];
  /** words said small and grey after the text's (filled as text is; left out when the same or not all there): an
   *  item's key beside its name */
  aside?: string;
  /** a column of the row: where it is true, the cell is said in red (its words carry what stopped: invariant 13) */
  off?: string;
  /** B3 with a panel (the Bible's dialogs): the cell a link that opens the panel of this id on the row's page (its id
   *  and kind, as B1 builds it) beside this page; Cmd, Ctrl or Shift click goes to that page; the row still navigates */
  beside?: string;
}
/** The units a time is kept in (spec/compile.py HOUR_WORDS): a number in one is said as a duration. */
const HOUR_UNITS = ["h", "hour", "hours", "hr", "hrs"];
const MONEY = ["usd", "$", "dollar", "dollars"];
export const isHours = (u?: string | null): boolean => !!u && HOUR_UNITS.includes(u.trim().toLowerCase());

/** A column's unit for this row: its `unit`, or the row's column a `{column}` names. */
export function unitOf(c: ColumnDef, row: Row): string | undefined {
  const m = c.unit ? /^\{([^{}]+)\}$/.exec(c.unit) : null;
  if (!m) return c.unit;
  const v = row[m[1]];
  return v == null || v === "" ? undefined : String(v);
}

/** A number in its unit's words: a time kept in hours as a duration (0.35 h: 21m), else the number and its unit. */
export function inUnit(v: number, unit?: string): string {
  if (unit && HOUR_UNITS.includes(unit.trim().toLowerCase())) return v === 0 ? "0" : `${v < 0 ? "−" : ""}${dur(Math.abs(v) * 3600)}`;
  if (unit && MONEY.includes(unit.trim().toLowerCase())) return usd(v);        // money as money: $0.03, never 0.0301 USD
  if (unit === "%") return `${fmt(v)}%`;
  return `${fmt(v)}${unit && unit !== "share" && !/^[0-9.]+$/.test(unit) ? ` ${unit}` : ""}`;   // (the unit "1": no unit)
}

export const FORMATS = ["text", "number", "duration", "time", "ago", "share", "bar", "histogram", "list", "link",
  "rung", "code", "json", "sparkline", "actions", "indicator"] as const;

/** What a cell may need beyond its row: the panel's other answers (a sparkline's `from`, matched on `join`), and the
 *  action set its buttons answer through (C1's actions: the Bible's *actions are not queries*). */
export interface CellContext {
  answers?: Map<string, Result>; join?: string; answer?: string; answered?: () => void;
  /** a table's sparkline columns: each row's scale, shared by the column's rows of its unit (TableView) */
  scales?: Map<string, Map<Row, SparkScale | null>>;
}

/** A row's number from an option: a number as it is, or the named column's. */
const numOf = (x: unknown, row: Row): number | null => {
  const v = typeof x === "number" ? x : typeof x === "string" && x in row ? row[x] : typeof x === "string" ? x : null;
  return v == null || v === "" || !Number.isFinite(Number(v)) ? null : Number(v);
};

/** A series cell's values: `{values: [...]}` (a model query's `show R over window`), a list, or its JSON. */
function seriesValues(v: unknown): (number | null)[] | null {
  const x = parsed(v);
  const vs = Array.isArray(x) ? x : x && Array.isArray(x.values) ? x.values : null;
  return vs ? vs.map((y: unknown) => (y == null || y === "" || !Number.isFinite(Number(y)) ? null : Number(y))) : null;
}

/** C1's sparkline: a short series in ink, a line (or `style: bars`, a bar a bucket); `range` two muted dashes (the
 *  usual range); a bucket above `y.max` cut at the top with a break, its value said when hovered (B10). Its scale from
 *  zero is `scale`, shared by the column's rows (a tile's by the panel's tiles) so that rows compare; none given, its
 *  own, which its words say. */
export function Sparkline({ values, c, row, label, scale }: { values: (number | null)[]; c: ColumnDef; row: Row; label: string; scale?: SparkScale | null }) {
  const W = c.width && c.width > 40 ? c.width : 120, H = 22, pad = 2;
  const got = values.filter((v): v is number => v != null);
  if (!got.length) return <span className="muted">–</span>;
  const lo = c.range ? numOf(c.range[0], row) : null, hi = c.range ? numOf(c.range[1], row) : null;
  const cap = c.y?.max != null && Number.isFinite(Number(c.y.max)) ? Number(c.y.max) : null;
  const own = !scale;
  const { top, bottom } = scale ?? sparkScaleOf([{ values, lo, hi }], cap);
  const Y = (v: number) => H - pad - ((H - 2 * pad) * (Math.min(v, top) - bottom)) / (top - bottom || 1);
  const n = values.length, w = W / Math.max(1, n);
  const X = (i: number) => (n > 1 ? (W * i) / (n - 1) : W / 2);
  const cut = values.map((v, i) => (cap != null && v != null && v > cap ? i : -1)).filter((i) => i >= 0);
  const said = `${label}: from ${fmt(Math.min(...got))} to ${fmt(Math.max(...got))}, the last ${fmt(got[got.length - 1])}`
    + (lo != null && hi != null ? `; most from ${fmt(lo)} to ${fmt(hi)}` : "")
    + (cut.length ? `; ${cut.map((i) => fmt(values[i]!)).join(", ")} off the scale, cut at ${fmt(cap!)}` : "")
    + (own || scale!.shared < 2 ? `; on its own scale, ${fmt(bottom)} to ${fmt(top)}`
      : `; on the scale its column's ${scale!.shared} rows${scale!.unit ? ` in ${scale!.unit}` : ""} share, ${fmt(bottom)} to ${fmt(top)}`);
  const bars = c.style === "bars";
  let line = "";
  if (!bars) values.forEach((v, i) => { if (v != null) line += `${line && values[i - 1] != null ? "L" : "M"}${X(i).toFixed(1)},${Y(v).toFixed(1)}`; });
  return (
    <svg className="cell-spark" data-spark={bars ? "bars" : "line"} data-scale={own || scale!.shared < 2 ? "own" : "shared"} data-top={top} width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={said}>
      <title>{said}</title>
      {lo != null && <line className="spark-range" data-range="lo" x1={0} x2={W} y1={Y(lo)} y2={Y(lo)} />}
      {hi != null && <line className="spark-range" data-range="hi" x1={0} x2={W} y1={Y(hi)} y2={Y(hi)} />}
      {bars ? values.map((v, i) => (v == null ? null : (
        <rect key={i} className="spark-bar" x={i * w + 0.5} y={Y(v)} width={Math.max(1, w - 1)} height={Math.max(0.5, Y(bottom) - Y(v))} />
      ))) : <path className="spark-line" d={line} />}
      {cut.map((i) => {
        const x = bars ? i * w + w / 2 : X(i);
        return <path key={`cut${i}`} className="spark-cut" data-cut={values[i]} d={`M${x - 3},${pad + 3} L${x + 3},${pad + 1} M${x - 3},${pad + 6} L${x + 3},${pad + 4}`} />;
      })}
    </svg>
  );
}

/** C1's indicator: the goal against its target on a hairline scale, the setpoint range a grey segment, the value an
 *  ink tick; the scale's ends said under it. No value: the column's `empty` words. */
export function Indicator({ c, row }: { c: ColumnDef; row: Row }) {
  const v = numOf(c.value ?? c.name, row);
  if (v == null) return <span className="muted small">{c.empty ? filledIn(c.empty, row, (_k, x) => String(x ?? "")) : "–"}</span>;
  const W = c.width && c.width > 60 ? c.width : 160, H = 24, mid = 8;
  const b0 = c.band ? numOf(c.band[0], row) : null, b1 = c.band ? numOf(c.band[1], row) : null;
  const s0 = c.scale ? numOf(c.scale[0], row) ?? 0 : Math.min(0, v, b0 ?? 0);
  const auto = Math.max(v, b1 ?? 0, b0 ?? 0) * 1.25 || 1;
  const s1 = c.scale && c.scale[1] !== "auto" ? numOf(c.scale[1], row) ?? auto : auto;
  const X = (x: number) => 1 + ((W - 2) * (Math.max(s0, Math.min(s1, x)) - s0)) / (s1 - s0 || 1);
  // (its numbers in its unit's words: a time kept in hours as a duration, its setpoint and ends too; else bare)
  const u = unitOf(c, row), timed = !!u && HOUR_UNITS.includes(u.trim().toLowerCase());
  const say = (x: number) => inUnit(x, u), bare = (x: number) => (timed ? inUnit(x, u) : fmt(x));
  const said = say(v) + (c.band ? `, its setpoint range ${b0 == null ? "below" : bare(b0)}${b1 == null ? " and above" : ` to ${bare(b1)}`}` : "")
    + `, on a scale from ${bare(s0)} to ${bare(s1)}`;
  return (
    <svg className="cell-indicator" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={said} data-value={v}>
      <title>{said}</title>
      <line className="ind-scale" x1={1} x2={W - 1} y1={mid} y2={mid} />
      {c.band && <rect className="ind-band" data-band x={X(b0 ?? s0)} y={mid - 3} width={Math.max(1, X(b1 ?? s1) - X(b0 ?? s0))} height={6} />}
      <line className="ind-value" data-tick x1={X(v)} x2={X(v)} y1={mid - 6} y2={mid + 6} />
      <text className="ind-end" x={1} y={H - 1}>{bare(s0)}</text>
      <text className="ind-end" x={W - 1} y={H - 1} textAnchor="end">{bare(s1)}</text>
    </svg>
  );
}

/** The writes a row's buttons answer through (a fixed list: the Bible's *actions are not queries*); never a URL a
 *  configuration writes. */
const ACTION_SETS: Record<string, (id: string, verb: string) => Promise<unknown>> = {
  inbox: (id, verb) => apiPost(`inbox/${encodeURIComponent(id)}/${encodeURIComponent(verb)}`, {}),
  // a loop's proposals (a goal's `proposals`): accepted (a step test approved) or dismissed, as its control box did
  control: (id, verb) => apiPost(`control/${encodeURIComponent(id)}/${verb === "approve" ? "accept" : encodeURIComponent(verb)}`),
};
const VERB_SAID: Record<string, string> = { approve: "Approved", deny: "Denied", accept: "Accepted", done: "Done", dismiss: "Dismissed" };

/** C1's actions: the row's verbs as buttons, each answering the row through the panel's action set; then said in
 *  words, and the panel asks its query again. */
function Actions({ verbs, id, ctx }: { verbs: string[]; id: string; ctx?: CellContext }) {
  const [said, setSaid] = useState<string | null>(null);
  const set = ctx?.answer ? ACTION_SETS[ctx.answer] : undefined;
  if (said) return <span className="small" data-answered>{said}</span>;
  if (!set) return <span className="muted small" title="draw.answer names no action set">{verbs.join(", ")}</span>;
  return (
    <span className="cell-actions">
      {verbs.map((verb, i) => (
        <button type="button" key={verb} className={i === 0 ? "primary" : undefined} data-answer={verb}
          onClick={() => set(id, verb).then(() => { setSaid(`${VERB_SAID[verb] || verb} by you`); ctx?.answered?.(); },
            (x) => setSaid(`Not answered: ${x.message}`))}>
          {verb.charAt(0).toUpperCase() + verb.slice(1)}
        </button>
      ))}
    </span>
  );
}

/** A sparkline's series from another of the panel's answers: the one named by the row's `join` column. */
function joined(c: ColumnDef, row: Row, ctx?: CellContext): Spark | null {
  const r = c.from ? ctx?.answers?.get(c.from) : undefined;
  if (!r || !Array.isArray(r.series) || !ctx?.join) return null;
  const want = String(row[ctx.join] ?? "");
  const s: any = r.series.find((x: any) => String(x.name) === want || String(x.labels?.[ctx.join!] ?? "") === want);
  const vs = s ? seriesValues(s) : null;
  return vs ? { values: vs, times: Array.isArray(r.times) && r.times.length === vs.length ? r.times : undefined } : null;
}

/** A series cell's values, and their times when it says them (a model query's: its `since` and `step`). */
interface Spark { values: (number | null)[]; times?: number[] }

function sparkOf(v: unknown): Spark | null {
  const vs = seriesValues(v);
  if (!vs) return null;
  const x = parsed(v);
  const step = Number(x?.step), since = Number(x?.since);
  return { values: vs, times: step > 0 && Number.isFinite(since) ? vs.map((_, i) => since + (i + 1) * step) : undefined };
}

/** A sparkline cell's values: its series cell's (or the `from` answer's matched by `join`), in its buckets. */
export function sparkValues(c: ColumnDef, v: unknown, row: Row, ctx?: CellContext): (number | null)[] | null {
  const s = c.from ? joined(c, row, ctx) : sparkOf(v);
  return s ? sparkBuckets(s, c.bucket) : null;
}

/** The scales of a table's sparkline columns: each row's, shared by the column's rows of its unit (`unit`, or the
 *  row's `{column}`); rows of no unit, one scale. */
export function columnScales(cols: ColumnDef[], rows: Row[], ctx?: CellContext): Map<string, Map<Row, SparkScale | null>> {
  const out = new Map<string, Map<Row, SparkScale | null>>();
  for (const c of cols.filter((x) => x.format === "sparkline")) {
    const cap = c.y?.max != null && Number.isFinite(Number(c.y.max)) ? Number(c.y.max) : null;
    const scales = sharedScales(rows.map((r) => ({
      values: sparkValues(c, r[c.name], r, ctx) ?? [], unit: unitOf(c, r),
      lo: c.range ? numOf(c.range[0], r) : null, hi: c.range ? numOf(c.range[1], r) : null,
    })), cap);
    out.set(c.name, new Map(rows.map((r, i) => [r, scales[i]])));
  }
  return out;
}

/** A sparkline's points merged into buckets of `seconds` (C1 sparkline `bucket`, as the Time chart's: 60, a point a
 *  minute), a bucket's counts summed; a series that says no times, or a step already as long, as it was. */
export function sparkBuckets(s: Spark, seconds: number | undefined): (number | null)[] {
  if (!(Number(seconds) > 0) || !s.times || s.times.length < 2) return s.values;
  const [t0, t1] = s.times;
  if (t1 - t0 >= Number(seconds)) return s.values;
  return bucketed([{ query: "", at: 0, name: "", times: s.times, values: s.values, kind: "count", unit: "" } as any],
    Number(seconds))[0].values;
}

/** A small histogram, a cell's own: a strip of bars at the row's text height (a sparkline's size), a bar a bucket or a
 *  category, with no words under it; a hovered bar says what it is and its count (B10), in the chart's readout. */
export function MiniHist({ spread, label }: { spread: any; label: string }) {
  const [on, setOn] = useState<number | null>(null);
  const h = parsed(spread);
  if (!h || !Array.isArray(h.rows) || !h.rows.length) return <span className="muted">–</span>;
  // (a bucket is [its index, count] with the spread's lo and hi, or S4's own [lo, hi, count])
  const own = h.kind === "buckets" && h.rows.every((r: any[]) => Array.isArray(r) && r.length >= 3);
  const rows: [unknown, number][] = h.rows.map((r: any[], i: number) => (own ? [i, Number(r[2]) || 0] : [r[0], Number(r[1]) || 0]));
  const top = Math.max(1, ...rows.map((r) => r[1]));
  const W = 80, H = 12, w = W / rows.length;
  const width = h.kind === "buckets" && h.hi != null && h.lo != null ? (h.hi - h.lo) / 10 : 0;
  const what = (r: [unknown, number]) => (own ? `${fmt(h.rows[Number(r[0])][0])} to ${fmt(h.rows[Number(r[0])][1])}`
    : h.kind === "buckets"
    ? `${fmt(h.lo + Number(r[0]) * width)} to ${fmt(h.lo + (Number(r[0]) + 1) * width)}`
    : typeof r[0] === "string" ? r[0] : JSON.stringify(r[0]));
  const says = (r: [unknown, number]) => `${what(r)}: ${fmt(r[1])}`;
  const more = h.kind !== "buckets" && h.distinct > rows.length ? `, ${h.distinct - rows.length} more values` : "";
  return (
    <span className="mini-hist" data-kind={h.kind} onMouseLeave={() => setOn(null)}>
      <svg className="field-hist" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img"
        aria-label={`${label}: ${rows.map(says).join(", ")}${more}`}>
        {rows.map((r, i) => (
          <rect key={i} x={i * w + 0.5} y={H - (H * r[1]) / top} width={Math.max(1, w - 1)} height={(H * r[1]) / top || 0.5}
            className={on === i ? "is-on" : undefined} onMouseEnter={() => setOn(i)} data-says={says(r)}>
            <title>{says(r)}</title>
          </rect>
        ))}
      </svg>
      {on != null && rows[on] && (
        <span className="chart-tip mini-hist-tip" role="status">
          <span>{what(rows[on])}</span> <span className="num">{fmt(rows[on][1])}</span>
        </span>
      )}
    </span>
  );
}

/** A cell's text, as its full words on hover when cut short (a list's values separated by a centred dot). */
const cellText = (v: unknown, c: ColumnDef): string => {
  if (v == null) return "";
  if (c.format === "list" || c.format === "code") { const xs = parsed(v); if (Array.isArray(xs)) return xs.map((x) => wordsOf(x, 1)).join(" · "); }
  return typeof v === "string" ? v : c.format === "json" ? JSON.stringify(v) : wordsOf(v);
};

/** The formats whose cells are words of any length (the others are short: a number, a time, a bar, a strip). */
const TEXTUAL = new Set(["", "text", "code", "link", "list", "json"]);

/** The column that takes the rest of a table's width, cut short with an ellipsis (C1 `flex`): the one named, else the
 *  textual column whose longest cell is the longest (none: every column is as wide as its content). */
export function flexColumn(columns: ColumnDef[], rows: Row[], named?: string | null): string | null {
  if (named === "none") return null;
  if (named && columns.some((c) => c.name === named)) return named;
  let best: string | null = null, most = 0;
  for (const c of columns) {
    if (!TEXTUAL.has(c.format || "")) continue;
    const longest = Math.max(0, ...rows.map((r) => cellText(r[c.name], c).length));
    if (longest > most) { most = longest; best = c.name; }
  }
  return best;
}

/** A share or a value against the column's most, as a bar with its number. */
function CellBar({ v, most, unit }: { v: number | null; most: number; unit?: string }) {
  if (v == null) return <span className="muted">–</span>;
  const share = unit === "share";
  const at = share ? v : most ? v / most : 0;
  return (
    <span className="cell-bar" title={share ? shareText(v) : fmt(v)}>
      <span className="cell-bar-track"><span className="cell-bar-fill" style={{ width: `${Math.max(0, Math.min(1, at)) * 100}%` }} /></span>
      <span className="cell-bar-n">{share ? shareText(v) : fmt(v)}</span>
    </span>
  );
}

function linkTo(to: string | undefined, v: string): string | null {
  if (!v) return null;
  if (to === "item") return itemHref(v);
  if (to === "materialization") return materializationHref(v);
  if (to === "agent") return agentHref(v);
  if (to === "goal") return goalHref(v);
  if (to === "path") return v.startsWith("/") ? v : null;          // (an address ergostat wrote: a step's, a finding's)
  if (to === "system") return routeTable()?.scopes?.[v] ? scopeHref(v) : null;   // (a system the page knows: its Overview)
  return null;
}

/** The page a row is of (B1): its `kind` (item, materialization, agent, goal; none: item) and its `id`. */
export function rowHref(r: Row): string | null {
  const id = r.id ?? Object.values(r)[0];
  if (id == null || id === "") return null;
  const k = String(r.kind || "item");
  return k === "materialization" ? materializationHref(String(id)) : k === "agent" ? agentHref(String(id))
    : k === "goal" ? goalHref(String(id)) : itemHref(String(id));
}

/** A cell whose column opens beside (`beside: ID`): a link to the panel on the row's page, opened as a dialog. */
function BesideLink({ to, id, children }: { to: string; id: string; children: ReactNode }) {
  const dialog = useDialog();
  return (
    <a href={to} data-beside={id} title="Open it beside the page (Cmd-click: its page)"
      onClick={(e) => { if (asksForPage(e)) return; e.preventDefault(); e.stopPropagation(); dialog.open(to, { opener: e.currentTarget }); }}>
      {children}
    </a>
  );
}

/** One cell, in its column's format. */
export function Cell({ v, c, most, row = {}, ctx }: { v: unknown; c: ColumnDef; most: number; row?: Row; ctx?: CellContext }): ReactNode {
  if (c.beside) {
    const page = rowHref(row);
    const inner = <Cell v={v} c={{ ...c, beside: undefined, format: c.format === "link" ? undefined : c.format }} most={most} row={row} ctx={ctx} />;
    const empty = v == null || v === "" || (Array.isArray(v) && !v.length);
    return page && !empty ? <BesideLink to={`${page.split("#")[0]}#${c.beside}`} id={c.beside}>{inner}</BesideLink> : inner;
  }
  if (c.off && row[c.off]) return <span className="cell-off" data-off><Cell v={v} c={{ ...c, off: undefined }} most={most} row={row} ctx={ctx} /></span>;
  if (c.text != null) {          // its words filled from its row (a template: lib/says.ts), its link still its value's
    const t = sayFirst(Array.isArray(c.text) ? c.text : [c.text], row);
    if (t != null) {
      const a = c.aside != null ? sayFirst([c.aside], row) : null;
      const said = a && a !== t ? <>{t}<span className="muted small" data-aside> {a}</span></> : t;
      const to = c.format === "link" ? linkTo(c.to, String(v ?? "")) : null;
      return to ? <AppLink to={to}>{said}</AppLink> : said;
    }
  }
  if (c.format === "indicator") return <Indicator c={c} row={row} />;
  if (c.format === "sparkline") {
    const vs = sparkValues(c, v, row, ctx);
    const scale = ctx?.scales?.get(c.name)?.get(row);
    return vs ? <Sparkline values={vs} c={c} row={row} label={c.title || c.name} scale={scale} /> : <span className="muted">–</span>;
  }
  if (v == null || v === "" || (Array.isArray(v) && !v.length)) return c.format === "bar" ? <CellBar v={null} most={most} />
    : c.none != null ? c.none : <span className="muted">–</span>;
  switch (c.format) {
    case "actions": {
      const xs = parsed(v);
      const verbs = (Array.isArray(xs) ? xs : String(xs).split(",")).map((x: unknown) => String(x).trim()).filter(Boolean);
      const id = row[c.id || "id"];
      return verbs.length && id != null ? <Actions verbs={verbs} id={String(id)} ctx={ctx} /> : <span className="muted">–</span>;
    }
    case "number": return typeof v === "number" ? inUnit(v, unitOf(c, row)) : String(v);
    case "duration": return dur(Number(v));
    case "time": return stamp(Number(v));
    case "ago": return ago(Number(v));
    case "share": return shareText(Number(v));
    case "bar": return <CellBar v={Number(v)} most={most} unit={c.unit} />;
    case "histogram": return <MiniHist spread={v} label={`${c.title || c.name}: how its values spread`} />;
    case "list": { const xs = parsed(v); return !Array.isArray(xs) ? (xs && typeof xs === "object" ? <Brief v={xs} /> : String(v))
      : c.lines ? <span className="cell-lines">{xs.map((x, i) => <span key={i}>{x && typeof x === "object" ? <Brief v={x} /> : String(x)}</span>)}</span>
      : xs.some((x) => x && typeof x === "object") ? <Brief v={xs} />           // (links, or maps in words)
      : <span className="cell-list">{xs.map(String).join(" · ")}</span>; }
    case "link": {
      if (typeof v === "object") return <Brief v={v} />;               // (a link pair, or a list of them: their own)
      const to = linkTo(c.to, String(v)); return to ? <AppLink to={to}>{String(v)}</AppLink> : String(v); }
    case "rung": { const r = typeof v === "number" ? v : RUNG_NAMES.indexOf(String(v) as any); return <Rung rung={r >= 0 ? r : null} />; }
    case "code": { const xs = parsed(v); return !Array.isArray(xs) ? <code>{textOf(xs)}</code>   // a list: each in code,
      : c.lines ? <span className="cell-lines">{xs.map((x, i) => <code key={i}>{wordsOf(x, 1)}</code>)}</span>   // a line each
      : <span className="cell-list">{xs.map((x, i) => <span key={i}>{i ? " · " : ""}<code>{wordsOf(x, 1)}</code></span>)}</span>; }
    case "json": return <code className="cell-json">{typeof v === "string" ? v : JSON.stringify(v)}</code>;
    default: return typeof v === "number" ? fmt(v) : typeof v === "object" ? <Brief v={v} /> : String(v);
  }
}

/** What a click on a row, a tile, a bar or a span does (the panel's `on: {click: ...}`), and which is chosen: drawn
 *  in the accent alone (invariant 13). */
export interface Pick { pick: (r: Row) => void; picked: (r: Row) => boolean; label: string }

const pickedClass = (p: Pick | undefined, r: Row) => (p ? (p.picked(r) ? "is-pickable is-picked" : "is-pickable") : "");

/** The pivot's hierarchy (S3) as C1 draws it: rows grouped by `by` (outermost first), each group headed by its value
 *  (`head`, a template filled from its first row; none: `COLUMN: VALUE`) with `totals` summed in their columns. */
export interface Grouping { by: string[]; totals?: string[] | boolean; head?: string; folded?: boolean }

/** The room a table's cut-short column has (C1 `flex`): its box's width less every other column's, set on the box as
 *  `--cell-flex-room` whenever the table would be wider than its box, so the table fits its panel and only that column
 *  is cut short (the rest are as wide as their content); measured again as the box is resized. A table whose other
 *  columns alone are wider than its box (less than FLEX_LEAST left) still scrolls in it, its column at its most. */
const FLEX_LEAST = 160;
function useFlexRoom() {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const box = ref.current;
    if (!box) return;
    const fit = () => {
      const table = box.querySelector("table"), th = table?.querySelector<HTMLElement>("thead th.cell-flex");
      if (!table || !th) { box.style.removeProperty("--cell-flex-room"); return; }
      const others = table.getBoundingClientRect().width - th.getBoundingClientRect().width;
      const cs = getComputedStyle(th), pad = (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0);
      const room = Math.floor(box.clientWidth - others - pad - 1);
      const now = parseFloat(box.style.getPropertyValue("--cell-flex-room")) || null;
      if (room < FLEX_LEAST) {           // (the other columns alone fill it: the table scrolls, its column not crushed)
        if (now != null) box.style.removeProperty("--cell-flex-room");
      } else if (table.scrollWidth > box.clientWidth + 1 || now != null) {
        const next = room;
        if (now !== next) box.style.setProperty("--cell-flex-room", `${next}px`);
      }
    };
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(box);
    return () => ro.disconnect();
  });
  return ref;
}

/** C1: rows under columns, each in its format; rows where `emphasis` is true marked; a row clicked as `pick` says;
 *  a heading clicked sorts by its column when `onSort` is given (`sort`: COLUMN, or -COLUMN descending). As wide as
 *  its content, never wrapped: every column on one line, as wide as its widest cell, numbers to the right, and one
 *  (`flex`, else the widest words) cut short with an ellipsis when the panel is narrow, its full words on hover; a
 *  table still wider than its panel scrolls in its own box. `group`: the rows under their groups' headings, each
 *  heading folding its rows when clicked (B6). */
export function TableView({ columns, rows, emphasis, caption, empty, pick, sort, onSort, flex, group, ctx, cut }: {
  columns: ColumnDef[]; rows: Row[]; emphasis?: string; caption: string; empty?: string; pick?: Pick;
  /** C1 `cut`: a hairline rule after the first `after` rows, with its words (a limit, as a chart's setpoint dash): the
   *  rows under it are past it; after the last row when they do not reach it (the room left) */
  cut?: { after: number; label: string } | null;
  sort?: string | null; onSort?: (column: string) => void;
  /** the column that is cut short (C1 `flex`; "none": none) */
  flex?: string | null; group?: Grouping; ctx?: CellContext;
}) {
  const [folded, setFolded] = useState<Set<string>>(() => new Set());
  const [opened, setOpened] = useState<Set<string>>(() => new Set());     // (group.folded: the headings opened)
  const wrap = useFlexRoom();
  if (!rows.length) return <p className="muted">{empty || "Nothing to show."}</p>;
  const by = group?.by.filter(Boolean) || [];
  const cols = by.length ? columns.filter((c) => !by.includes(c.name)) : columns;
  const scales = columnScales(cols, rows, ctx);
  const cx: CellContext | undefined = scales.size ? { ...ctx, scales } : ctx;
  // a sparkline column whose rows say different units: a scale a unit, said under its heading
  const perUnit = (c: ColumnDef) => c.format === "sparkline" && scaleCount([...(scales.get(c.name)?.values() ?? [])]) > 1;
  const most = Object.fromEntries(cols.map((c) => [c.name, Math.max(0, ...rows.map((r) => (typeof r[c.name] === "number" ? r[c.name] : 0)))]));
  const num = (c: ColumnDef) => ["number", "duration", "share"].includes(c.format || "");
  const sorted = (c: ColumnDef) => (sort === c.name ? "ascending" : sort === `-${c.name}` ? "descending" : undefined);
  const flexed = flexColumn(cols, rows, flex);
  const cls = (c: ColumnDef) => [num(c) ? "num" : "", c.name === flexed ? "cell-flex" : ""].filter(Boolean).join(" ") || undefined;
  const row = (r: Row, i: number | string) => (
    <tr key={i} className={[emphasis && r[emphasis] ? "row-emphasis" : "", pickedClass(pick, r)].filter(Boolean).join(" ") || undefined}
      data-row={String(r[cols[0]?.name] ?? i)} aria-selected={pick ? pick.picked(r) : undefined}
      onClick={pick ? (e) => { if (!(e.target as HTMLElement).closest("a, button")) pick.pick(r); } : undefined}
      title={pick?.label}>
      {cols.map((c, j) => (
        <td key={c.name} className={cls(c)} data-col={c.name} title={c.name === flexed ? cellText(r[c.name], c) || undefined : undefined}>
          {c.name === flexed ? <span className="cell-cut"><Cell v={r[c.name]} c={c} most={most[c.name]} row={r} ctx={cx} /></span>
            : <Cell v={r[c.name]} c={c} most={most[c.name]} row={r} ctx={cx} />}
          {j === 0 && emphasis && r[emphasis] ? <span className="row-mark muted" data-key-mark>key</span> : null}
        </td>
      ))}
    </tr>
  );
  const summed = group?.totals === true ? cols.filter((c) => rows.some((r) => typeof r[c.name] === "number")).map((c) => c.name)
    : Array.isArray(group?.totals) ? group!.totals : [];
  // a group's total: its rows' numbers summed; none when no row has one (a group of blocks that cost nothing known
  // is blank, never "$0": pilot B, 2026-12-06)
  const total = (rs: Row[], name: string) => {
    const ns = rs.map((r) => r[name]).filter((v) => typeof v === "number" && Number.isFinite(v)) as number[];
    return ns.length ? ns.reduce((a, v) => a + v, 0) : null;
  };
  const firstTotal = cols.findIndex((c) => summed.includes(c.name));
  const span = summed.length && firstTotal >= 0 ? Math.max(1, firstTotal) : cols.length;
  const groups = (rs: Row[], level: number, path: string): ReactNode[] => {
    if (level >= by.length) return rs.map((r, i) => row(r, `${path}/${i}`));
    const at = new Map<string, Row[]>();
    for (const r of rs) { const k = r[by[level]] == null ? "–" : textOf(r[by[level]]); if (!at.has(k)) at.set(k, []); at.get(k)!.push(r); }
    return [...at.entries()].flatMap(([k, inside]) => {
      const key = `${path}/${k}`, shut = group?.folded ? !opened.has(key) : folded.has(key);
      const words = group?.head && level === by.length - 1 ? filledIn(group.head, inside[0]) : `${by[level]}: ${k}`;
      const fold = () => (group?.folded ? setOpened : setFolded)((f) => { const n = new Set(f); if (n.has(key)) n.delete(key); else n.add(key); return n; });
      return [
        <tr key={`g${key}`} className="group-head" data-group={k} data-level={level} style={{ ["--level" as any]: level }}>
          <th scope="rowgroup" colSpan={span}>
            <button type="button" className="ghost group-fold" aria-expanded={!shut} onClick={fold}
              title={shut ? "Show its rows" : "Fold its rows"}>{shut ? "▸" : "▾"} {words}</button>
            {shut && <span className="muted small"> · {inside.length} {inside.length === 1 ? "row" : "rows"}</span>}
          </th>
          {cols.slice(span).map((c) => (
            <td key={c.name} className={num(c) || summed.includes(c.name) ? "num" : undefined} data-total={summed.includes(c.name) ? c.name : undefined}>
              {summed.includes(c.name) ? <Cell v={total(inside, c.name)} c={c.format === "bar" ? { ...c, format: "number" } : c}
                most={most[c.name]} row={{}} ctx={cx} /> : null}
            </td>
          ))}
        </tr>,
        ...(shut ? [] : groups(inside, level + 1, key)),
      ];
    });
  };
  return (
    <div className="table-wrap" ref={wrap}>
      <table className={`general-table${by.length ? " grouped" : ""}`} data-flex={flexed ?? undefined}>
        <caption className="sr-only">{caption}</caption>
        <thead><tr>{cols.map((c) => (
          <th key={c.name} scope="col" className={cls(c)} aria-sort={onSort ? sorted(c) ?? "none" : undefined}>
            {onSort ? <button type="button" className="ghost th-sort" onClick={() => onSort(c.name)}
              title={`Sort by ${c.title ?? c.name}`}>{c.title ?? c.name}{sorted(c) === "ascending" ? " ↑" : sorted(c) === "descending" ? " ↓" : ""}</button>
              : c.title ?? c.name}
            {perUnit(c) && <span className="muted small" data-scales="unit" title="Its rows share a scale with the rows of their unit">, a scale a unit</span>}
          </th>
        ))}</tr></thead>
        <tbody>{by.length ? groups(rows, 0, "") : rows.flatMap((r, i) => [
          ...(cut && i === cut.after ? [<tr key="cut" className="table-cut" data-cut={cut.after}>
            <td colSpan={cols.length}><span className="table-cut-words">{cut.label}</span></td></tr>] : []),
          row(r, i)])}
          {cut && !by.length && cut.after >= rows.length && <tr key="cut" className="table-cut" data-cut={cut.after}>
            <td colSpan={cols.length}><span className="table-cut-words">{cut.label}</span></td></tr>}</tbody>
      </table>
    </div>
  );
}

/** A number as the format says. */
const said = (v: unknown, format?: string, unit?: string): string => (v == null ? "–" : typeof v !== "number" ? textOf(v)
  : format === "duration" ? dur(v) : format === "share" ? shareText(v) : format === "ago" ? ago(v) : inUnit(v, unit));

/** C2's tiles under headings (`group`), each a value of that column, in the order first met. */
function grouped(rows: Row[], by: string | undefined): [string | null, Row[]][] {
  if (!by) return [[null, rows]];
  const out = new Map<string, Row[]>();
  for (const r of rows) {
    const k = textOf(r[by]);
    out.set(k, [...(out.get(k) || []), r]);
  }
  return [...out.entries()];
}

/** A tile's number against its cap: a hairline bar filled to the share, "of CAP" under it, or "over its cap". */
function CapBar({ v, cap, format, unit }: { v: unknown; cap: unknown; format?: string; unit?: string }) {
  const n = Number(v), c = Number(cap);
  if (cap == null || cap === "" || !Number.isFinite(c) || c <= 0) return null;
  const over = Number.isFinite(n) && n > c;
  return (
    <div className="panel-stat-cap" data-cap={c}>
      <span className="stat-cap-bar" role="img" aria-label={`${said(n, format, unit)} of ${said(c, format, unit)}`}>
        <span style={{ width: `${Math.min(100, Math.max(0, (100 * (Number.isFinite(n) ? n : 0)) / c))}%` }} />
      </span>
      <span className={over ? "stat-cap-over" : "muted small"}>{over ? `over its cap of ${said(c, format, unit)}` : `of ${said(c, format, unit)}`}</span>
    </div>
  );
}

/** A thin bar of a {state, n, finished} list: a part a state as wide as its count, a finished one lighter. */
function SegmentsBar({ v }: { v: unknown }) {
  const xs = (Array.isArray(parsed(v)) ? parsed(v) : []).filter((x: any) => x && Number(x.n) > 0) as { state: string; n: number; finished?: boolean }[];
  if (!xs.length) return null;
  return (
    <span className="stat-segments" role="img" aria-label={xs.map((x) => `${x.state} ${x.n}`).join(", ")}>
      {xs.map((x) => (
        <span key={x.state} className={x.finished ? "is-done" : "is-open"} style={{ flexGrow: Number(x.n) }} title={`${x.state}: ${fmt(x.n)}`} />
      ))}
    </span>
  );
}

/** C2: a tile a row, its number large, its words under it, a link to its list; under headings by `group`, a tile
 *  with nothing to show left out (`hideZero`), its number against a `cap`, its states as `segments`. */
export function StatTiles({ rows, value, label, unit, format, href, to, pick, of, group, hideZero, cap, segments, spark, empty }: {
  rows: Row[]; value: string; label?: string; unit?: string; format?: string; href?: string; pick?: Pick;
  /** what href's column names (a table link's kinds, or dashboard: built by `toHref`); none: an address */
  to?: (v: string) => string | null;
  /** its line under it, filled from its row (lib/says.ts: a template, or a list, the first that can be said) */
  of?: string | string[];
  group?: string; hideZero?: boolean; cap?: string | number; segments?: string;
  /** a column of a series cell (its values over the window, or a list of numbers): drawn small under the number */
  spark?: string; empty?: string;
}) {
  const shown = hideZero ? rows.filter((r) => r[value] != null && r[value] !== "" && Number(r[value]) !== 0) : rows;
  if (!shown.length) return <p className="muted">{empty || "Nothing to show."}</p>;
  // the tiles' sparklines side by side share a scale (a scale a unit), so that tiles compare
  const sparkScales = spark ? new Map(sharedScales(shown.map((r) => ({ values: seriesValues(r[spark]) ?? [],
    unit: unit ?? (r.unit == null ? undefined : String(r.unit)) }))).map((sc, i) => [shown[i], sc])) : null;
  const tile = (r: Row, i: number) => {
    const u = unit ?? (r.unit == null ? undefined : String(r.unit));
    const body = (
      <>
        <div className="panel-stat-num">{said(r[value], format, u)}</div>
        {label && <div className="panel-stat-name"><span>{textOf(r[label])}</span></div>}
        {of && (() => { const t = sayFirstParts(Array.isArray(of) ? of : [of], r, shown); return t ? <div className="panel-stat-of" data-of data-ink="data" data-ink-data={t.data}>{t.text}</div> : null; })()}
        {cap != null && <CapBar v={r[value]} cap={typeof cap === "number" ? cap : r[cap] ?? (Number.isFinite(Number(cap)) ? Number(cap) : null)} format={format} unit={u} />}
        {segments && <SegmentsBar v={r[segments]} />}
        {spark && (() => {
          const vs = seriesValues(r[spark]);
          return vs && vs.some((v) => v != null)
            ? <div className="panel-stat-spark" data-spark><Sparkline values={vs} c={{ name: spark, width: 120 }} row={r} scale={sparkScales?.get(r)}
                label={label ? (r[label] == null ? spark : textOf(r[label])) : spark} /></div> : null;
        })()}
      </>
    );
    if (pick) return (
      <button type="button" className={`panel-stat plain ${pickedClass(pick, r)}`} key={i} aria-pressed={pick.picked(r)}
        title={pick.label} onClick={() => pick.pick(r)}>{body}</button>
    );
    const link = href && r[href] ? (to ? to(String(r[href])) : String(r[href])) : null;
    return <div className="panel-stat" key={i} data-tile={label ? textOf(r[label]) : undefined}>{link ? <AppLink className="plain" to={link}>{body}</AppLink> : body}</div>;
  };
  const groups = grouped(shown, group);
  if (!group) return <div className="panel-stats general-stats" data-count={shown.length}>{shown.map(tile)}</div>;
  return (
    <div className="stat-groups">
      {groups.map(([g, rs]) => (
        <section key={g ?? ""} className="stat-group" data-group={g ?? ""} aria-label={g || undefined}>
          {g && <h4 className="stat-group-head">{g}</h4>}
          <div className="panel-stats general-stats" data-count={rs.length}>{rs.map(tile)}</div>
        </section>
      ))}
    </div>
  );
}

/** Where a stat tile's href column leads, as `to` says (lib/hrefs.ts; a dashboard's name at `system`). */
export function statHref(to: string | undefined, system: string, dashboard: (system: string, name: string) => string): ((v: string) => string | null) | undefined {
  if (!to) return undefined;
  if (to === "dashboard") return (v) => (v.startsWith("/") ? v : dashboard(system, v));
  return (v) => linkTo(to, v);
}

/** A column said beside C4's bars: its name, or `{name, title, format, none}` (its own format: number, duration, share,
 *  ago; none: the bars' format; `none` what an empty cell says, `–` unless given). */
export type BesideColumn = string | { name: string; title?: string; format?: string; unit?: string; none?: string };

/** C4: a bar a row; a `range` drawn solid to its first column and lighter to its second (the median, the 90th
 *  percentile), `mark` a column's value marked on it in ink (one item against its peers': each bar then scaled to its
 *  own row, its range and mark, as a stay is read against its own state's; past the range's second, the row in
 *  amber), the numbers said beside it (each column in its own format when it gives one), a hovered bar
 *  saying `hover`. */
export function BarsView({ rows, category, value, range, mark, format, columns, hover, pick }: {
  rows: Row[]; category: string; value?: string; range?: [string, string]; mark?: string; format?: string; columns?: BesideColumn[]; hover?: string;
  pick?: Pick;
}) {
  const hi = range ? range[1] : value || "";
  // (scaled to the largest, whatever its size: a dollar's cents as long as a count's thousands; 1 only when all are 0)
  const most = (vs: number[]) => Math.max(0, ...vs) || 1;
  const top = most(rows.map((r) => Number(r[hi]) || 0));
  const past = (r: Row) => !!mark && !!range && r[mark] != null && r[range[1]] != null && Number(r[mark]) > Number(r[range[1]]);
  const rowTop = (r: Row) => (mark ? most([Number(r[hi]) || 0, Number(r[mark]) || 0]) * 1.1 : top);
  const atOf = (r: Row) => (x: number) => `${Math.min(100, (100 * x) / rowTop(r))}%`;
  const listed = (columns || (range ? [...range] : value ? [value] : []))
    .map((c) => (typeof c === "string" ? { name: c } : c)).filter((c) => c && c.name);
  // (the category's own entry in `columns` gives its heading only: it is the row's name, never a column beside)
  const head = listed.find((c) => c.name === category)?.title ?? category;
  const beside = listed.filter((c) => c.name !== category);
  const own = new Map(beside.map((c) => [c.name, c.format]));
  const unit = new Map(beside.map((c) => [c.name, (c as { unit?: string }).unit]));
  const none = new Map(beside.filter((c) => "none" in c).map((c) => [c.name, (c as { none?: string }).none ?? ""]));
  const say = (k: string, v: unknown) => (v == null && none.has(k) ? none.get(k)! : own.get(k) || unit.get(k) ? said(v, own.get(k), unit.get(k)) : typeof v === "number" && ["count", "stays", "n"].includes(k) ? fmt(v) : said(v, format));
  return (
    <table className="stays" aria-label={category}>
      <thead><tr><th>{head}</th><th />{beside.map((c) => <th key={c.name} className="num" data-col={c.name}>{c.title ?? c.name}</th>)}</tr></thead>
      <tbody>
        {rows.map((r, i) => {
          const words = hover ? filledIn(hover, r, say) : `${r[category]}: ${say(hi, r[hi])}`;
          const at = atOf(r);
          return (
            <tr key={i} data-state={textOf(r[category])} data-past={past(r) || undefined}
              className={[pickedClass(pick, r), past(r) ? "lvl-warn" : ""].filter(Boolean).join(" ") || undefined}
              aria-selected={pick ? pick.picked(r) : undefined} onClick={pick ? () => pick.pick(r) : undefined} title={pick?.label}>
              <th scope="row">{textOf(r[category])}</th>
              <td className="stays-bar">
                <span className="stay-bar" title={words} aria-label={words}>
                  {range && r[range[1]] != null && <span className="stay-p90" style={{ width: at(Number(r[range[1]])) }} />}
                  {(range ? r[range[0]] : r[value || ""]) != null && <span className="stay-p50" style={{ width: at(Number(range ? r[range[0]] : r[value || ""])) }} />}
                  {mark && r[mark] != null && <span className="stay-mark" data-mark style={{ left: at(Number(r[mark])) }} />}
                </span>
              </td>
              {beside.map((c) => <td key={c.name} className="num" data-col={c.name}>{say(c.name, r[c.name])}</td>)}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** A dashboard's shared time axis (B5, `axis: share`): the same left gutter and right margin on a Time chart and the
 *  Spans under it, so their times line up. */
export const AXIS = { left: 104, right: 96 };   // (left: a lane name as long as "model-reviewer" whole)

/** The words a span says in its place: about this many pixels a letter at the drawings' size. */
const LETTER = 6.2;

/** C5: spans of time, a row each (its end null: still open, drawn to now, outlined or dashed), in lanes (`lanes` kept
 *  in their order even when empty; a lane's name a link with `laneLink`) or one band; a span whose start is its end a
 *  tick; the spans `emphasis` marks in full ink, the others lighter (tone, never hue: invariant 13); its words inside,
 *  after it, either as they fit, or on hover only (`labelAt`); a dashed rule at now (`showNow`); over the window
 *  (`range`) or its own; each hovered saying what it is, from when and for how long; the time spent in each under a
 *  single band. */
export function SpansView({ rows, start, end, label, lane: laneAsked, laneLink, lanes, stillOpen, showNow, labelAt, emphasis, hover,
  now, range, shared, pick, onBrush, selected, onClear, hovered, onHover, strip }: {
  /** a strip (a fit chosen by height, design round 3): its lanes one row of ticks, the axis named at its ends alone */
  strip?: number;
  rows: Row[]; start: string; end: string; label?: string; lane?: string; laneLink?: boolean; lanes?: string[];
  stillOpen?: string; showNow?: boolean; labelAt?: string; emphasis?: string; hover?: string; now: number;
  /** the times drawn (the window), else the spans' own */
  range?: [number, number];
  /** on the dashboard's shared axis: its gutter and margin (AXIS) */
  shared?: boolean;
  /** a click on a span (else it says what it is beneath) */
  pick?: Pick;
  /** a drag across the band: the times it went from and to (B4) */
  onBrush?: (from: number, to: number) => void;
  /** a range brushed and held (B4, set), drawn shaded until let go; a click on it lets it go */
  selected?: [number, number];
  onClear?: () => void;
  /** the time hovered on the dashboard's shared axis, drawn as a line (B5), and the time hovered here */
  hovered?: number | null;
  onHover?: (t: number | null) => void;
}) {
  const [on, setOn] = useState<number | null>(null);
  const [drag, setDrag] = useState<{ a: number; b: number; box: DOMRect } | null>(null);
  const [box, width] = useWidth<HTMLDivElement>();
  const lane = strip ? undefined : laneAsked;
  const spans = rows.filter((r) => r[start] != null).map((r) => ({ r, from: Number(r[start]), to: r[end] != null ? Number(r[end]) : now, open: r[end] == null }));
  const named = lane ? [...new Set([...(lanes || []), ...spans.map((s) => textOf(s.r[lane]))])] : [""];
  if (!spans.length && !(lane && lanes?.length)) return null;
  const t0 = range ? range[0] : Math.min(...spans.map((s) => s.from)), t1 = range ? range[1] : Math.max(t0 + 1, ...spans.map((s) => s.to));
  const whole = Math.max(1, t1 - t0);
  // the lane names' gutter: the shared axis's (so it lines up with the charts beside it), else as wide as its longest
  // name (never one cut short), at most a third of the width
  const gutter = shared ? AXIS.left : lane ? Math.round(Math.max(AXIS.left, Math.min(width / 3,
    Math.max(0, ...named.map((n) => n.length)) * LETTER + 12))) : 0;
  const bandW = Math.max(40, width - (shared ? AXIS.left + AXIS.right : gutter));
  const timeAt = (x: number, b: DOMRect) => t0 + whole * Math.max(0, Math.min(1, (x - b.left) / (b.width || 1)));
  const pct = (t: number) => `${(100 * (Math.max(t0, Math.min(t1, t)) - t0)) / whole}%`;
  const band = (onBrush || onHover) ? {
    onMouseDown: onBrush ? (e: MouseEvent<HTMLDivElement>) => {
      const b = e.currentTarget.getBoundingClientRect();
      setDrag({ a: e.clientX, b: e.clientX, box: b });
    } : undefined,
    onMouseMove: (e: MouseEvent<HTMLDivElement>) => {
      const b = e.currentTarget.getBoundingClientRect();
      if (drag) setDrag({ ...drag, b: e.clientX });
      onHover?.(timeAt(e.clientX, b));
    },
    onMouseUp: () => {
      if (drag && Math.abs(drag.b - drag.a) > 4 && onBrush) {
        const [x, y] = [timeAt(Math.min(drag.a, drag.b), drag.box), timeAt(Math.max(drag.a, drag.b), drag.box)];
        onBrush(x, y);
      }
      setDrag(null);
    },
    onMouseLeave: () => { setDrag(null); onHover?.(null); },
  } : {};
  const words = (s: (typeof spans)[number]) => (label ? textOf(s.r[label]) : "");
  const says = (s: (typeof spans)[number]) => `${lane ? `${s.r[lane]}: ` : ""}${words(s)}${words(s) ? ", " : ""}`
    + (s.to === s.from ? `at ${stamp(s.from)}` : `from ${stamp(s.from)} for ${dur(s.to - s.from)}${s.open ? " so far" : ""}`)
    + `${hover ? `, ${filledIn(hover, s.r, (_k, v) => String(v ?? ""))}` : ""}`;
  const where = (s: (typeof spans)[number]) => {         // inside, after, or on hover only (label_at)
    const px = (bandW * (Math.min(t1, s.to) - Math.max(t0, s.from))) / whole;
    const fits = words(s).length * LETTER + 8 <= px;
    const at = labelAt || "inside";
    const after = at === "after" || (at === "auto" && !fits);
    if (after) {                                          // after it, unless the next span in its lane is in the way
      const room = ((words(s).length * LETTER + 8) * whole) / bandW;
      const next = spans.some((o) => o !== s && (!lane || o.r[lane] === s.r[lane]) && o.from >= s.to && o.from < s.to + room);
      // (past the band's right end: before it, unless the span before it in its lane is in the way)
      if (!next && s.to + room > t1) {
        const prev = spans.some((o) => o !== s && (!lane || o.r[lane] === s.r[lane]) && o.to <= s.from && o.to > s.from - room);
        return prev || s.from - room < t0 ? "hover" : "before";
      }
      return next ? "hover" : "after";
    }
    return at === "inside" || fits ? "inside" : "hover";
  };
  const lit = emphasis ? (s: (typeof spans)[number]) => !!s.r[emphasis] && s.r[emphasis] !== "0" && s.r[emphasis] !== "false" : null;
  const labels = [...new Set(spans.map(words))].filter(Boolean);
  const spent = Object.fromEntries(labels.map((k) => [k, spans.filter((s) => words(s) === k).reduce((a, s) => a + s.to - s.from, 0)]));
  const tick = whole < 600 ? clockSec : clock;     // (under ten minutes: its seconds too, or 13:28 said four times)
  const nowIn = showNow && now >= t0 && now <= t1 + 1;
  const stampOf = (ts: number[]) => (t: number, i: number) => nowIn && i === ts.length - 1 ? `now, ${tick(now)}`
    : range || (i > 0 && whole < 86400) ? tick(t) : stamp(t);
  // (the axis's words on one line: four stamps where they fit the band, else its two ends, as a strip's; a narrow
  // band's four wrapped its first date to four lines and cut its last time (c34, $system's runs at a third of 1440))
  const four = [t0, t0 + whole / 3, t0 + (2 * whole) / 3, t1];
  const fits = (ts: number[]) => ts.map(stampOf(ts)).reduce((a, w) => a + LETTER * w.length + 8, 0) <= bandW;
  const stamps = strip || !fits(four) ? [t0, t1] : four;
  return (
    <div ref={box} className={`item-timeline general-spans${shared ? " axis-shared" : ""}${strip ? " spans-strip" : ""}`}
      style={{ ...(shared ? { paddingRight: AXIS.right } : {}), ...(strip ? { ["--strip" as string]: `${Math.max(16, strip - 20)}px` } : {}) }}>
      {named.map((l) => (
        <div key={l} className="spans-lane" data-lane={l}>
          {(lane || shared) && (
            <div className="spans-lane-name small" style={{ flexBasis: gutter, width: gutter }} title={l}>
              {laneLink && l ? <AppLink to={itemHref(l)}>{l}</AppLink>
                : pick && lane && l ? (() => { const first = spans.find((s) => textOf(s.r[lane]) === l)?.r;   // (a lane's name: choose it)
                  return first ? <button type="button" className={`spans-lane-pick ${pickedClass(pick, first)}`} title={pick.label} onClick={() => pick.pick(first)}>{l}</button> : l; })()
                : l}
            </div>
          )}
          <div className="item-timeline-band" role="img" aria-label={`${l ? `${l}: ` : ""}${spans.filter((s) => !lane || textOf(s.r[lane]) === l).map(words).join(", ") || "nothing"}`}
            data-brush={onBrush ? "" : undefined} {...band}>
            {spans.map((s, i) => {
              if (lane && textOf(s.r[lane]) !== l) return null;
              if (s.to < t0 || s.from > t1) return null;
              const tick = s.to === s.from;
              const w = where(s);
              const cls = ["item-timeline-span", tick ? "span-tick" : "", s.open ? `span-open span-open-${stillOpen || "outline"}` : "",
                lit ? (lit(s) ? "span-lit" : "span-quiet") : "", on === i ? "on" : "", pickedClass(pick, s.r)].filter(Boolean).join(" ");
              return (
                <span key={i} className={cls} data-state={words(s)} data-open={s.open ? "" : undefined} data-tick={tick ? "" : undefined}
                  data-row={rows.indexOf(s.r)}
                  title={says(s)} onClick={() => (pick ? pick.pick(s.r) : setOn(on === i ? null : i))}
                  style={tick ? { left: pct(s.from) } : { left: pct(s.from), width: `max(2px, calc(${pct(s.to)} - ${pct(s.from)}))` }}>
                  {!tick && w === "inside" && words(s) ? <span className="span-words">{words(s)}</span> : null}
                </span>
              );
            })}
            {spans.map((s, i) => ((lane && textOf(s.r[lane]) !== l) || !["after", "before"].includes(where(s)) || !words(s) || s.from > t1 ? null : (
              where(s) === "after" ? <span key={`w${i}`} className="span-after small" data-after style={{ left: pct(s.to) }}>{words(s)}</span>
                : <span key={`w${i}`} className="span-after span-before small" data-before style={{ right: `calc(100% - ${pct(s.from)})` }}>{words(s)}</span>
            )))}
            {nowIn && <span className="spans-now" data-now style={{ left: pct(now) }} />}
            {selected && selected[1] >= t0 && selected[0] <= t1 && (
              <span className="spans-brushed" data-brushed title="the range chosen: click to let it go"
                onMouseDown={(e) => e.stopPropagation()} onClick={onClear}
                style={{ left: pct(selected[0]), width: `calc(${pct(selected[1])} - ${pct(selected[0])})` }} />
            )}
            {hovered != null && hovered >= t0 && hovered <= t1 && <span className="spans-crosshair" data-crosshair style={{ left: pct(hovered) }} />}
            {drag && Math.abs(drag.b - drag.a) > 4 && (
              <span className="spans-brush" data-brushing style={{ left: pct(timeAt(Math.min(drag.a, drag.b), drag.box)),
                width: `${(100 * Math.abs(drag.b - drag.a)) / (drag.box.width || 1)}%` }} />
            )}
          </div>
        </div>
      ))}
      <div className="item-timeline-axis muted small" style={lane || shared ? { marginLeft: gutter } : undefined}>
        {stamps.map((t, i) => <span key={i}>{stampOf(stamps)(t, i)}</span>)}
      </div>
      {on != null && spans[on] && <p className="item-timeline-said small" data-testid="state-said">{says(spans[on])}</p>}
      {!lane && !strip && labels.length > 0 && (
        <table className="item-timeline-spent" aria-label="Time in each">
          <tbody>
            {labels.map((k) => (
              <tr key={k} data-state={k}>
                <th scope="row">{k}</th>
                <td className="num">{dur(spent[k])}</td>
                <td className="num muted">{Math.round((100 * spent[k]) / whole)}%</td>
                <td className="num muted">{spans.filter((s) => words(s) === k).length}×</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

/** A line of a diff: kept (" "), added ("+") or taken out ("-"). */
export type DiffLine = [" " | "+" | "-", string];
const MOST_DIFF = 4000;                   // lines a side diffed line by line; past it, the whole of each side

/** Two texts' lines as kept, added and taken out (the longest common subsequence of their lines). */
export function diffLines(was: string, now: string): DiffLine[] {
  const a = was.replace(/\n$/, "").split("\n"), b = now.replace(/\n$/, "").split("\n");
  if (!was) return b.map((l) => ["+", l]);
  if (a.length > MOST_DIFF || b.length > MOST_DIFF) return [...a.map((l): DiffLine => ["-", l]), ...b.map((l): DiffLine => ["+", l])];
  const n = a.length, m = b.length;
  const L = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out: DiffLine[] = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (a[i] === b[j]) { out.push([" ", a[i]]); i++; j++; }
    else if (L[i + 1][j] >= L[i][j + 1]) out.push(["-", a[i++]]);
    else out.push(["+", b[j++]]);
  }
  while (i < n) out.push(["-", a[i++]]);
  while (j < m) out.push(["+", b[j++]]);
  return out;
}

/** A unified diff's lines (its headers left out). */
export const unifiedLines = (diff: string): DiffLine[] => diff.replace(/\n$/, "").split("\n")
  .filter((l) => !/^(---|\+\+\+|@@|diff |index )/.test(l))
  .map((l): DiffLine => [l[0] === "+" ? "+" : l[0] === "-" ? "-" : " ", l[0] === "+" || l[0] === "-" || l[0] === " " ? l.slice(1) : l]);

/** C8's `diff`: a text against another, each line added (+) or taken out (−) marked in the margin, the added on a grey
 *  wash and the taken out muted (tone, never hue: invariant 13), what is kept plain; with `context` N, only N lines
 *  around each change, the rest said as a count. */
export function DiffView({ was, now, lines, context }: { was?: string; now?: string; lines?: DiffLine[]; context?: number | string }) {
  const ls = lines ?? diffLines(was ?? "", now ?? "");
  const added = ls.filter((l) => l[0] === "+").length, out = ls.filter((l) => l[0] === "-").length;
  const near = typeof context === "number" || /^\d+$/.test(String(context ?? "")) ? Number(context) : null;
  const shown = ls.map((l, i) => near == null || l[0] !== " " || ls.slice(Math.max(0, i - near), i + near + 1).some((x) => x[0] !== " "));
  const rows: ReactNode[] = [];
  for (let i = 0; i < ls.length; i++) {
    if (!shown[i]) {
      let k = i;
      while (k < ls.length && !shown[k]) k++;
      rows.push(<div key={`gap${i}`} className="diff-gap muted small">{k - i} line{k - i === 1 ? "" : "s"} as they were</div>);
      i = k - 1;
      continue;
    }
    const [m, t] = ls[i];
    rows.push(<div key={i} className={`diff-line${m === "+" ? " diff-add" : m === "-" ? " diff-del" : ""}`} data-diff={m === " " ? "kept" : m === "+" ? "added" : "taken"}>
      <span className="diff-mark" aria-hidden="true">{m === "+" ? "+" : m === "-" ? "−" : " "}</span><span className="diff-text">{t || " "}</span></div>);
  }
  return (
    <div className="general-diff" data-diff-view>
      <p className="diff-said muted small">{added} line{added === 1 ? "" : "s"} added, {out} taken out{ls.length > added + out ? "; the rest as it was" : ""}</p>
      <pre className="diff-body">{rows}</pre>
    </div>
  );
}

/** A step of a page head's breadcrumbs (system path / kind / name): its words, and where it goes. */
export interface Crumb { text: string; to?: string }
/** A page head's options (C8 `format: fields` with `crumbs`): `kind` and `name` each a column, or a template of
 *  columns (`source: {source} · {type}`); a rung said in words (invariant 4); `trail`, a link up one level. */
export interface Head {
  crumbs: Crumb[]; kind?: string; name?: string | string[]; trail?: boolean;
  /** its heading's level (`heading`: 1 to 3; none, 1) */
  level?: number;
  /** the fields said, in order, each as a table's cell is (a link, a number, a list): the name's own too */
  columns?: ColumnDef[];
  /** a column said as a paragraph under the head's line (a description) */
  under?: string;
}

const RUNG_SAID: Record<string, string> = { person: "person", ai: "AI", "narrow-ai": "narrow AI", decision: "decision", program: "program", rule: "rule" };
/** A head's word from its row: a column's value, a template of columns filled in, or (an option the row has no
 *  column of) the words themselves: `kind: goal`. None given: the column `fallback`. */
export const headWord = (t: string | string[] | undefined, row: Row, fallback = ""): string => {
  if (Array.isArray(t)) {           // a list of them: the first whose columns the row holds, each with a value
    const ok = t.find((x) => wordColumns(x, fallback).every((k) => row[k] != null && row[k] !== ""));
    return headWord(ok ?? t[t.length - 1], row, fallback);
  }
  const say = (k: string, v: unknown) => (v == null ? "" : k === "rung" ? RUNG_SAID[String(v)] ?? String(v) : typeof v === "number" ? fmt(v) : textOf(v));
  if (!t) return fallback in row ? say(fallback, row[fallback]) : "";
  return t.includes("{") ? filledIn(t, row, say).trim() : t in row ? say(t, row[t]) : t;
};
/** The columns a head's word is made of (left out of its facts): a column's, or the {column}s of a template. */
const wordColumns = (t: string | string[] | undefined, fallback: string): string[] =>
  Array.isArray(t) ? t.flatMap((x) => wordColumns(x, fallback)) : !t ? [fallback] : t.includes("{") ? [...t.matchAll(/\{([A-Za-z_][A-Za-z0-9_]*)\}/g)].map((m) => m[1]) : [t];

/** A field's value in words, as the answer types it (`types`): a time and a duration written as one. */
/** A field's value as a document says it: a time, a duration or a share as one, a number rounded and grouped with its unit
 *  (`types` each field's type; `units` its unit: arrivals 2,729 per hour), else as it is. */
export const fieldSaid = (types: Record<string, string | undefined>, k: string, v: unknown,
  units: Record<string, string | undefined> = {}): string =>
  typeof v === "number" && types[k] === "time" ? stamp(v) : typeof v === "number" && types[k] === "duration" ? dur(v)
    : typeof v === "number" && types[k] === "share" ? shareText(v)
    : typeof v === "number" && types[k] === "number" ? inUnit(v, units[k])
    : Array.isArray(v) && v.every((x) => x == null || typeof x !== "object") ? (v.length ? v.join(", ") : "none")   // a list: its values
    : typeof v === "object" ? wordsOf(v) : String(v);

/** The page's head: its breadcrumbs, its name after its kind in small grey type, its facts in a row beside it (a
 *  name's template's columns still among them: `source`, `type`; the kind's not: `rung`). */
export function PageHeadView({ row, head, types = {}, units = {} }: { row: Row; head: Head; types?: Record<string, string | undefined>; units?: Record<string, string | undefined> }) {
  const kind = headWord(head.kind, row, "kind");
  const nameCol = typeof head.name === "string" && !head.name.includes("{") ? head.name : "name";
  const own = head.columns?.find((c) => c.name === nameCol);       // the name drawn as its column says (a link)
  const name: ReactNode = own && (head.name == null || nameCol === head.name) ? <Cell v={row[nameCol]} c={own} most={0} row={row} />
    : headWord(head.name, row, "name");
  const used = new Set([...wordColumns(head.kind, "kind"), ...(typeof head.name === "string" && !head.name.includes("{") ? [head.name]
    : head.name ? wordColumns(head.name, "name") : ["name"]), ...(head.under ? [head.under] : [])]);
  const facts = Object.entries(row).filter(([k, v]) => !used.has(k) && v != null && v !== "");
  const cols = head.columns?.filter((c) => !used.has(c.name) && (c.text != null || (row[c.name] != null && row[c.name] !== "")));
  const H = `h${Math.max(1, Math.min(3, head.level || 1))}` as "h1" | "h2" | "h3";
  const under = head.under ? row[head.under] : null;
  const crumbs = head.crumbs;
  const up = [...crumbs.slice(0, -1)].reverse().find((c) => c.to);
  return (
    <header className="page-head" data-page-head data-heading={crumbs.length ? undefined : head.level || 1}>
      {crumbs.length > 0 && (
        <nav className="page-crumbs small" aria-label="Where it is" data-crumbs>
          {crumbs.map((c, i) => (
            <span key={i} className="page-crumb">
              {i > 0 && <span className="muted" aria-hidden="true"> / </span>}
              {c.to && i < crumbs.length - 1 ? <AppLink to={c.to}>{c.text}</AppLink> : <span>{c.text}</span>}
            </span>
          ))}
        </nav>
      )}
      <div className="page-head-line">
        <H className="page-head-name" data-level={head.level || 1}>{kind && <span className="page-head-kind" data-kind>{kind} </span>}{name}</H>
        {cols ? cols.length > 0 && (
          <dl className="general-fields-row" data-layout="row">
            {cols.map((c) => <div key={c.name} data-field={c.name}>{c.title !== "" && <dt>{c.title ?? c.name}</dt>}
              <dd><Cell v={row[c.name]} c={c} most={0} row={row} /></dd></div>)}
          </dl>
        ) : facts.length > 0 && (
          <dl className="general-fields-row" data-layout="row">
            {facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{fieldSaid(types, k, v, units)}</dd></div>)}
          </dl>
        )}
      </div>
      {under != null && under !== "" && <p className="page-head-under" data-under>{String(under)}</p>}
      {head.trail && up?.to && <p className="page-trail small" data-trail><AppLink to={up.to}>Up to {up.text}</AppLink></p>}
    </header>
  );
}

/** A field's value in a document of fields: a map as rows of its keys (nested), a list as its items (each a line
 *  when any is a map or a list), a link pair (or a line of them) as links, a text of several lines as Markdown, a time
 *  or a duration as one (`types`), a number with its unit; never JSON. */
export function FieldSaid({ k, v, types = {}, units = {}, depth = 0 }: { k: string; v: unknown;
  types?: Record<string, string | undefined>; units?: Record<string, string | undefined>; depth?: number }): ReactNode {
  if (v == null || v === "") return <span className="muted">–</span>;
  const l = linkPair(v);
  if (l) return <PairLink {...l} />;
  if (typeof v === "string" && types[k] === "code") return <Code code={v} />;      // (its definition, as written: mono)
  if (Array.isArray(v)) {
    if (!v.length) return <span className="muted">none</span>;
    if (!depth && rowsLike(v)) return <RowsTable rows={v as Record<string, unknown>[]} />;
    const ls = v.map(linkPair);
    if (ls.every(Boolean)) return <PairLine pairs={ls as { text: string; to: string | null }[]} />;
    if (v.every((x) => x == null || typeof x !== "object")) return <>{v.map((x) => textOf(x)).join(", ")}</>;
    if (depth > 4) return <>{wordsOf(v)}</>;
    if (v.every((x) => Array.isArray(x) && x.length && x.every((y) => linkPair(y)))) return (     // (notes: a line each)
      <div className="field-lines">{v.map((x, i) => <div key={i}><PairLine pairs={(x as unknown[]).map((y) => linkPair(y)!)} /></div>)}</div>
    );
    return <ul className="field-list">{v.map((x, i) => <li key={i}><FieldSaid k={k} v={x} depth={depth + 1} /></li>)}</ul>;
  }
  if (typeof v === "object") {
    const es = Object.entries(v as Record<string, unknown>);
    if (!es.length) return <span className="muted">none</span>;
    if (depth > 4) return <>{wordsOf(v)}</>;
    return (
      <dl className="field-map">
        {es.map(([x, y]) => <div key={x} className="field-map-row" data-key={x}><dt>{x.replace(/_/g, " ")}</dt>
          <dd><FieldSaid k={x} v={y} depth={depth + 1} /></dd></div>)}
      </dl>
    );
  }
  if (typeof v === "string" && v.includes("\n")) return <Markdown source={v} />;
  const t = depth ? timeField(k, v) : null;            // (a time within a map, by its name: as one, its number on hover)
  if (t) return <span title={String(v)}>{t}</span>;
  // (a number with no type said: three significant figures, all of it on hover)
  if (typeof v === "number" && !types[k] && !Number.isInteger(v)) return <span title={String(v)}>{fmt(+v.toPrecision(3))}</span>;
  return <>{fieldSaid(types, k, v, units)}</>;
}

/** A list of maps with the same plain keys (a goal's loop: each part's role, rung and last act): rows of one table. */
const rowsLike = (v: unknown[]): boolean => {
  if (v.length < 1 || !v.every((x) => !!x && typeof x === "object" && !Array.isArray(x) && !linkPair(x))) return false;
  const keys = (x: unknown) => Object.keys(x as object).sort().join("\u0000");
  const plainOnly = v.every((x) => Object.values(x as object).every((y) => y == null || typeof y !== "object" || !!linkPair(y)));
  return plainOnly && new Set(v.map(keys)).size <= Math.max(1, Math.ceil(v.length / 3));
};

/** Rows of one table, a column a key (in the first row's order, then any the others add), numbered when ordered. */
function RowsTable({ rows }: { rows: Record<string, unknown>[] }) {
  const keys = [...new Set(rows.flatMap((r) => Object.keys(r)))];
  return (
    <table className="fields-table fields-rows" data-rows={rows.length}>
      <thead><tr><th />{keys.map((k) => <th key={k}>{fieldWords(k)}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}><td className="muted num">{i + 1}</td>
        {keys.map((k) => <td key={k} className={typeof r[k] === "string" && (r[k] as string).length > 24 ? undefined : "nowrap"}
          title={typeof r[k] === "string" && (r[k] as string).length > 40 ? String(r[k]) : undefined}>
          <FieldSaid k={k} v={r[k]} depth={1} /></td>)}</tr>)}</tbody>
    </table>
  );
}

/** A column of an answer as a document of fields reads it: `note` said small beside its name (how it folds), `apart`
 *  the label its field is folded under, apart from the rest (a built-in's bookkeeping). */
export interface FieldMeta { name: string; note?: string; apart?: string; about?: string; key?: boolean; section?: string;
  items?: number;
  section_at?: [number, number];
  length?: number; words?: number }

/** C19's fields (a Datasheet's body; C8's `format: fields` before 2026-12-16): each field a line, its name then its value (FieldSaid; with `columns`, those alone, in order,
 *  each as its column draws it, a title "" no name, and one with no value whose `none` is "" left out); the fields a
 *  column puts `apart` after the rest, folded under that label. `layout: row`: in one wrapped row, none with no value,
 *  one titled "" a line of its own. */
export function FieldLines({ row, columns, meta = [], types, units, layout, arrange }: { row: Row; columns?: ColumnDef[]; meta?: FieldMeta[];
  types?: Record<string, string | undefined>; units?: Record<string, string | undefined>; layout?: string; arrange?: string }) {
  const inRow = layout === "row";
  // (a value drawn as rows or items, not words: a line of its own in a row)
  const block = (v: unknown) => !!v && typeof v === "object" && !linkPair(v)
    && !(Array.isArray(v) && v.every((x) => x == null || typeof x !== "object" || linkPair(x)));
  const of = new Map(meta.map((m) => [m.name, m]));
  const cols = new Map((columns || []).map((c) => [c.name, c]));
  const blank = (v: unknown) => v == null || v === "" || (Array.isArray(v) && !v.length);
  const names = (columns ? columns.map((c) => c.name) : Object.keys(row))
    .filter((n) => !(blank(row[n]) && (inRow || cols.get(n)?.none === "") && (cols.get(n)?.text == null || !sayFirst([cols.get(n)!.text!].flat(), row))));
  const line = (n: string) => {
    const c = cols.get(n), m = of.get(n);
    return (
      <div key={n} data-field={n} data-whole={inRow && (c?.title === "" || block(row[n])) ? "" : undefined}>
        <dt>{c?.title ?? n.replace(/_/g, " ")}{m?.note && <span className="muted small rule" title="how every event it reads folds into it"> {m.note}</span>}</dt>
        <dd>{c && (c.format || c.text != null) ? <Cell v={row[n]} c={c} most={0} row={row} />
          : blank(row[n]) && c?.none != null ? c.none : <FieldSaid k={n} v={row[n]} types={types} units={units} />}</dd>
      </div>
    );
  };
  if (arrange === "shape" && !inRow) {
    const value = (n: string) => { const c = cols.get(n); return c && (c.format || c.text != null) ? <Cell v={row[n]} c={c} most={0} row={row} />
      : <FieldSaid k={n} v={row[n]} types={types} units={units} />; };
    return <FieldShape row={row} a={arrange_(row, names, meta as ShapeMeta[])} value={value} line={line}
      title={(n) => cols.get(n)?.title ?? fieldWords(n)} />;
  }
  const labels = [...new Set(names.map((n) => of.get(n)?.apart).filter(Boolean))] as string[];
  const own = names.filter((n) => !of.get(n)?.apart);
  return (
    <>
      {own.length > 0 && (inRow ? <dl className="general-fields-row" data-layout="row">{own.map(line)}</dl>
        : <dl className="dl general-fields">{own.map(line)}</dl>)}
      {labels.map((label) => {
        const ns = names.filter((n) => of.get(n)?.apart === label);
        return (
          <details key={label} className="bookkeeping" data-apart={label}>
            <summary>{label} ({ns.length} field{ns.length > 1 ? "s" : ""})</summary>
            <dl className="dl general-fields">{ns.map(line)}</dl>
          </details>
        );
      })}
    </>
  );
}

/** A long list of names or links on a line of its own, its items flowing (links as links), the first LIST_FIRST
 *  drawn and the rest behind "and N more". */
function ListLine({ k, v }: { k: string; v: unknown[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? v : v.slice(0, LIST_FIRST);
  const more = v.length - shown.length;
  return (
    <span data-items={v.length}>
      <FieldSaid k={k} v={shown} depth={1} />
      {more > 0 && <>{" "}<button type="button" className="transcript-more fields-more-items" data-more={more}
        onClick={() => setAll(true)}>and {more} more</button></>}
    </span>
  );
}

/** C19's fields arranged by shape (lib/fieldShape.ts): the lede first and larger, then each section (a small grey
 *  label over a hairline, when the materialization declares them), its prose full width, its maps of the same keys one
 *  table (a row a key, the rows its short fields name marked in words), its short values a grid of label and value
 *  pairs; the rest folded at the end, "N more fields". */
function FieldShape({ row, a, value, line, title }: { row: Row; a: Arrangement; value: (n: string) => ReactNode;
  line: (n: string) => ReactNode; title: (n: string) => string }) {
  const num = (v: unknown) => typeof v === "number" || (typeof v === "string" && v !== "" && Number.isFinite(Number(v)));
  const block = (b: Block, i: number) => {
    if (b.kind === "list") return (
      <div key={b.field} className="fields-prose fields-items" data-field={b.field}>
        <span className="fields-label">{title(b.field)}</span>{" "}<ListLine k={b.field} v={row[b.field] as unknown[]} />
      </div>
    );
    if (b.kind === "prose" || b.kind === "whole") return (
      <div key={b.field} className={`fields-prose${b.kind === "whole" ? " fields-whole" : ""}`} data-field={b.field}>
        {title(b.field) && <span className="fields-label">{title(b.field)}</span>}{" "}{value(b.field)}
      </div>
    );
    if (b.kind === "grid") return (
      <dl key={`grid${i}`} className="fields-grid" data-grid={b.fields.length}>
        {b.fields.map((n) => <div key={n} data-field={n}><dt>{title(n)}</dt><dd>{value(n)}</dd></div>)}
      </dl>
    );
    const t = b.table;
    const marked = t.keys.some((k) => t.marks[k]?.length);
    const numeric = t.maps.map((m) => t.keys.every((k) => { const v = (row[m] as Record<string, unknown>)[k]; return v == null || num(v); }));
    return (
      <table key={`table${t.maps[0]}`} className="fields-table" data-maps={t.maps.join(" ")}>
        <thead><tr><th>{t.keyTitle}</th>{t.maps.map((m, j) => <th key={m} className={numeric[j] ? "num" : undefined}>{title(m)}</th>)}
          {marked && <th />}</tr></thead>
        <tbody>
          {t.keys.map((k) => (
            <tr key={k} data-key={k}>
              <td>{k}</td>
              {t.maps.map((m, j) => <td key={m} className={numeric[j] ? "num" : undefined}>
                <FieldSaid k={m} v={(row[m] as Record<string, unknown>)[k]} depth={1} /></td>)}
              {marked && <td className="fields-mark" data-mark={(t.marks[k] || []).join(" ")}>{(t.marks[k] || []).join(", ")}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    );
  };
  const n = a.folded.length;
  return (
    <div className="fields-shape" data-arrange="shape">
      {a.lede && <p className="fields-lede" data-field={a.lede}>{value(a.lede)}</p>}
      {a.sections.map((s, i) => (
        <section key={s.label ?? `s${i}`} className="fields-section" data-section={s.label ?? ""}>
          {s.label && <h4 className="fields-section-label">{s.label}</h4>}
          {s.label && s.blocks.length === 1 && s.blocks[0].kind !== "grid" && s.blocks[0].kind !== "table"
            ? <Sole>{block(s.blocks[0], 0)}</Sole> : s.blocks.map(block)}
        </section>
      ))}
      {n > 0 && (
        <details className="bookkeeping fields-more" data-folded={n}>
          <summary>{n} more field{n > 1 ? "s" : ""}: {a.folded.slice(0, 6).map(title).join(", ")}{n > 6 ? ", …" : ""}</summary>
          <dl className="dl general-fields">{a.folded.map(line)}</dl>
        </details>
      )}
    </div>
  );
}

/** A section of one field: the section's label says it, so the field's own label is not drawn again. */
const Sole = ({ children }: { children: ReactNode }) => <div className="fields-sole" data-sole>{children}</div>;

/** C8: a text as its format draws it (Markdown, YAML, JSON, code, a log's end); folded when asked; `lines` of it drawn
 *  (a log-tail's last N, any other text's first N), the rest a click away. A row as its fields is C19's (Datasheet.tsx). */
export function DocumentView({ text, format, fold, against, context, lines }: { text?: unknown; format?: string; fold?: string;
  /** the lines drawn, the rest behind "Show all N lines": a log-tail's last N, any other text's first N */
  lines?: number;
  /** the text drawn against this one, as + and − lines (`diff: {against}`) */
  against?: unknown;
  /** a diff's lines kept around each change (all when not given) */
  context?: number | string }) {
  const [all, setAll] = useState(false);
  let body: ReactNode;
  const whole = format === "json" && typeof text !== "string" ? JSON.stringify(text, null, 2) : String(text ?? "");
  const ls = whole.replace(/\n+$/, "").split("\n");
  const cut = !all && lines != null && lines > 0 && ls.length > lines;
  const tail = format === "log-tail";
  const shown = cut ? (tail ? ls.slice(-lines!) : ls.slice(0, lines!)).join("\n") : whole;
  const more = cut ? <button type="button" className="transcript-more doc-more" data-more onClick={() => setAll(true)}>{`Show all ${ls.length} lines`}</button> : null;
  if (against !== undefined) body = <DiffView was={String(against ?? "")} now={String(text ?? "")} context={context} />;
  else if (tail) body = <>{more}<pre className="log-tail" data-lines={cut ? lines : ls.length}>{shown}</pre></>;
  else if (format === "markdown") body = <><Markdown source={shown} />{more}</>;
  else body = <><Code code={shown} lang={format === "code" ? undefined : format} />{more}</>;
  return fold ? <Fold summary={fold} className="general-doc">{body}</Fold> : <div className="general-doc">{body}</div>;
}

// ---- C3: the Time chart

/** A mark on the time axis (a query's row: time, label, id): a change written, a crossing; `lit` a bad event, in ink. */
export interface Mark { time: number; label?: string; row: Row; lit?: boolean }

/** The times rows cover, as Spans' `range: spans` reads them: the first start (or time, started) to the last end
 *  (ended; an open one, `now`); null when none has a time. A Time chart's `range: {query: ID}`: one axis with Spans. */
export function coverOf(rows: Row[], now: number): [number, number] | null {
  const t = (v: unknown) => (v == null || v === "" || !Number.isFinite(Number(v)) ? null : Number(v));
  const got = rows.map((r) => ({ from: t(r.start ?? r.started ?? r.time), to: r.end === undefined && r.ended === undefined
    ? t(r.start ?? r.started ?? r.time) : t(r.end ?? r.ended) ?? now })).filter((x) => x.from != null);
  if (!got.length) return null;
  const lo = Math.min(...got.map((x) => x.from as number)), hi = Math.max(lo + 1, ...got.map((x) => x.to as number));
  return [lo, hi];
}
/** A band: a setpoint (one value, a muted dash) or a region (lo to hi, shaded), in the pane of `pane`'s query. */
export interface Band { value?: number | null; lo?: number | null; hi?: number | null; pane?: string; label?: string }

/** A pane's number as it is said: in seconds (unit `s`) a duration (4m, 2h 10m), else as the page writes numbers. */
const inUnitSaid = (v: number, unit?: string): string => (unit === "s" ? (Math.abs(v) < 0.5 ? "0s" : `${v < 0 ? "−" : ""}${dur(Math.abs(v))}`) : fmt(+v.toPrecision(3)));

const KIND_WORD: Record<string, string> = { level: "levels", rate: "rates", count: "counts" };
const TONES = ["var(--fan-50)", "var(--fan-90)", "var(--line)", "var(--fill)"];   // a stack's bands, in greys
const short = (v: number): string => (Math.abs(v) >= 1000 ? `${fmt(+(v / 1000).toPrecision(2))}k` : fmt(+v.toPrecision(3)));

/** A pane's stacked series drawn on one another, as a cumulative flow diagram: the first on top, the last at the
 *  bottom, each drawn at its own value plus those under it (a gap counts as none), `under` holding each one's base, so
 *  a band's height is its own count and the scale starts at zero. Two or more stacked; else as they are. The readout
 *  and the legend say each one's own value (they read the series as asked). */
export function stackedOn(series: TSeries[], isStacked: (s: TSeries) => boolean, under: Map<TSeries, (number | null)[]>): TSeries[] {
  const st = series.filter(isStacked);
  if (st.length < 2) return series;
  const n = Math.max(...st.map((s) => s.values.length));
  let acc: number[] = new Array(n).fill(0);
  const drawn = new Map<TSeries, TSeries>();
  for (let i = st.length - 1; i >= 0; i--) {
    const s = st[i], was = acc;
    acc = acc.map((a, j) => a + (s.values[j] ?? 0));
    const t: TSeries = { ...s, values: acc.map((v, j) => (s.values[j] == null ? null : v)) };
    drawn.set(s, t);
    under.set(t, was);
  }
  return series.map((s) => drawn.get(s) ?? s);
}

/** `split: series`: a pane's head, its series' name, unit and value now ("round · count · now 2"). */
const seriesHead = (s: TSeries) => {
  const last = numbers(s.values).slice(-1)[0];
  return [s.name, s.unit === "s" ? null : s.unit, last != null ? `now ${inUnitSaid(last, s.unit)}` : null].filter(Boolean).join(" · ");
};

/** `range: series`: the times its series hold, from the first to the last (a bar's half step beyond each end, so
 *  the first and last bars are drawn whole); the window when they hold none. */
export function seriesRange(series: TSeries[], window: [number, number]): [number, number] {
  const ts = series.flatMap((s) => s.times.filter((_t, i) => s.values[i] != null));
  if (!ts.length) return window;
  const counts = series.filter((s) => s.kind === "count" && s.times.length > 1);
  const half = counts.length ? (counts[0].times[1] - counts[0].times[0]) / 2 : 0;
  const lo = Math.min(...ts) - half, hi = Math.max(...ts) + half;
  return [lo, hi > lo ? hi : lo + 1];
}

/** One pane's scale: from its least (0 when nothing is below) to its most, or cut at `top` (y.clip). */
function scaleOf(values: number[], y: { min?: number; max?: number } | undefined, extra: number[], top: number | null) {
  const all = [...values, ...extra];
  let lo = y?.min ?? Math.min(0, ...all);
  let hi = y?.max ?? top ?? Math.max(lo + 1, ...all);
  if (hi <= lo) hi = lo + 1;
  if (y?.max == null && top == null) hi = lo + (hi - lo) * 1.06;
  return { lo, hi };
}

interface ChartProps {
  series: TSeries[];
  /** the times drawn: the page's window (with `range: series`, the series' own times instead) */
  window: [number, number];
  mode?: string; split?: string; style?: string; range?: string;
  /** stacked: a pane's series each on the ones before it; percent: each step's share of the pane's total */
  stack?: string;
  /** a step with no value: gap (none), connect or zero */
  nulls?: string;
  /** always: a dot at each value of a line */
  points?: string;
  /** a line's width in px */
  width?: number;
  /** a query's own style and dash, by its id */
  styles?: Record<string, { style?: string; dash?: string }>;
  legend?: string; y?: { min?: number; max?: number; clip?: unknown };
  band?: Band | null; marks?: Mark[]; delta?: boolean;
  limits?: string; exclude?: { first?: number; at?: number[]; say?: string };
  /** when the controller ran (response mode's effort bar) */
  effort?: Span[];
  label: string; now: number;
  shared?: boolean; hovered?: number | null; onHover?: (t: number | null) => void;
  onBrush?: (from: number, to: number) => void;
  /** a range brushed and held (B4, set), drawn shaded until let go; a click on it lets it go */
  selected?: [number, number];
  onClear?: () => void;
  /** a mark clicked (B1: on: {click: link}) */
  onMark?: (m: Mark) => void;
  /** a series' name clicked (B2: on: {click: {set, from}}) */
  pick?: Pick;
}

interface PaneDraw { key: string; head: string; height: number; series: TSeries[]; kind: string; unit: string; role?: string }

/** Each step's share of the pane's total, in percent (`stack: percent`): what is then stacked. */
function percentOf(series: TSeries[]): TSeries[] {
  const n = Math.max(0, ...series.map((x) => x.values.length));
  const total = Array.from({ length: n }, (_, j) => series.reduce((a, x) => a + Math.max(0, x.values[j] ?? 0), 0));
  return series.map((x) => ({ ...x, unit: "%", values: x.values.map((v, j) => (v == null ? null : total[j] ? (100 * v) / total[j] : 0)) }));
}

/** A run of points as a smooth path (each joint's tangent level: never overshooting a value between two). */
const smoothPath = (run: [number, number][]) => run.map(([x, y], i) => {
  if (!i) return `M ${x} ${y}`;
  const [x0, y0] = run[i - 1], mx = (x0 + x) / 2;
  return `C ${mx} ${y0} ${mx} ${y} ${x} ${y}`;
}).join(" ");

/** A time kept in hours (0.629 hours) drawn as the durations it is (38m), so its axis, scale and setpoint read in the
 *  unit the goal says it in (≤ 45m): its series and its band in seconds, unit `s`, which the chart says as durations. */
function inSeconds(p: ChartProps): ChartProps {
  const hours = (u?: string) => !!u && HOUR_UNITS.includes(u.trim().toLowerCase());
  if (!p.series.some((x) => hours(x.unit))) return p;
  const x3600 = (v: number | null | undefined) => (v == null ? v : v * 3600);
  const series = p.series.map((x) => (hours(x.unit) ? { ...x, unit: "s", values: x.values.map((v) => (v == null ? null : v * 3600)) } : x));
  const band = p.band && p.series.every((x) => hours(x.unit) || !x.unit)
    ? { ...p.band, value: x3600(p.band.value) ?? null, lo: x3600(p.band.lo) ?? null, hi: x3600(p.band.hi) ?? null } : p.band;
  return { ...p, series, band };
}

/** C3: behaviour over time. In a chart, each kind (levels, rates, counts) its own pane, or each unit with `split:
 *  unit`, headed with its unit: levels stepped, rates a line, counts bars, every line ink and several told apart by
 *  dash; a setpoint a muted dash, a band shaded; marks a muted dash with their words; `limits: xmr` the centre line
 *  and natural process limits with a point outside drawn open and named, `exclude` left out of them and named; a
 *  value off the scale (`y.clip`) cut with a break and named. In `mode: response`, a goal's panes on one axis: y and r
 *  (the band where it is met shaded grey, r dashed), e = r − y, and u as impulses over the grey effort bar of when
 *  its controller ran (a dot a change made, a hollow dot a run that made none), each with its symbol, value now and
 *  scale. A hover says the time and each value (B10) and is shown on every panel sharing the axis (B5); a drag sets
 *  the window (B4). */
export function TimeChartView(given: ChartProps) {
  const p = inSeconds(given);
  const [box, width] = useWidth<HTMLDivElement>(720);
  const [local, setLocal] = useState<number | null>(null);
  const [drag, setDrag] = useState<{ a: number; b: number } | null>(null);
  const [t0, t1] = p.range === "series" ? seriesRange(p.series, p.window) : p.window;
  const span = Math.max(1, t1 - t0);
  const response = p.mode === "response";
  const endLegend = p.legend === "end";
  const G = AXIS.left, R = p.shared ? AXIS.right : endLegend ? 128 : 12;
  const plotW = Math.max(40, width - G - R);
  const X = (t: number) => G + (plotW * (Math.max(t0, Math.min(t1, t)) - t0)) / span;
  const timeOf = (x: number) => t0 + (span * Math.max(0, Math.min(plotW, x - G))) / plotW;
  const hovered = p.hovered !== undefined && p.onHover ? p.hovered : local;

  // ---- the panes
  const role = (r: string) => p.series.find((s) => s.role === r);
  const y = role("y"), r = role("r"), u = role("u");
  const e = role("e") ?? (y ? { ...y, role: "e", name: "e", values: errorOf(y, r) } : undefined);
  const drawnAll: PaneDraw[] = response
    ? [
      ...(y || r ? [{ key: "yr", head: "y, r", height: 96, series: [y, r].filter(Boolean) as TSeries[], kind: "level", unit: (y || r)!.unit, role: "yr" }] : []),
      ...(e ? [{ key: "e", head: "e", height: 64, series: [e], kind: "level", unit: e.unit, role: "e" }] : []),
      ...(u ? [{ key: "u", head: "u", height: 52, series: [u], kind: "count", unit: "", role: "u" }] : []),
    ]
    : panes(p.series, p.split).map((pn) => ({ key: pn.key, head: p.split === "series" ? seriesHead(pn.series[0])
        : p.split === "unit" ? unitWord(pn.unit)
        : pn.unit ? unitWord(pn.unit) : KIND_WORD[pn.kind],      // (its unit, the axis' label; "counts" or "levels" only with none)
      height: p.limits === "xmr" ? 112 : 120, series: pn.series, kind: pn.kind, unit: pn.unit }));
  // a pane with no reading in the window is not drawn (an empty axis says nothing): its unit is named under the chart
  const unread = response ? [] : drawnAll.filter((d) => !numbers(d.series.flatMap((s) => s.values)).length);
  const drawn = drawnAll.length > unread.length ? drawnAll.filter((d) => !unread.includes(d)) : drawnAll;
  const bandPane = p.band ? (drawn.find((d) => d.series.some((s) => s.query === p.band!.pane)) || drawn.find((d) => d.kind === "level") || drawn[0])?.key : null;
  const effort = p.effort || u?.effort || [];
  const said: { key: string; text: string }[] = [];
  const dashUsed = new Map<TSeries, string>();           // what is named under the chart (off the scale, outside)
  if (drawn !== drawnAll && unread.length) said.push({ key: "unread", text: `${unread.map((d) => d.head).join(", ")}: no reading in this window` });
  // a series no sensor read, said how it was known instead (a flow's rate: its items moving, its valves' openings, ...)
  const hows = p.series.filter((s) => s.how && !s.how.startsWith("measured by") && numbers(s.values).length);
  if (hows.length) said.push({ key: "how", text: hows.map((s) => `${s.name}: ${s.how}`).join("; ") });

  const toneUsed = new Map<string, string>();              // a stacked series' grey, by its name (the legend's key)
  const panesDrawn = drawn.map((d, di) => {
    const H = d.height, top = 8, base = H - (d.role === "u" ? 12 : 4);
    const under = new Map<TSeries, (number | null)[]>();
    // how each series is drawn: its query's own style, the chart's, else by its kind (a level steps, a count bars)
    const styleOf = (sr: TSeries) => (d.role === "yr" && sr.role === "r" ? "setpoint"
      : (p.styles?.[sr.query] || {}).style || p.style || (sr.kind === "level" ? "step" : sr.kind === "count" ? "bars" : "line"));
    // stacked: the style's, or the chart's stack: (D9; percent: each step's share of the pane's total, then stacked)
    const stacking = !d.role && (p.stack === "stacked" || p.stack === "percent");
    const shared = stacking && p.stack === "percent" ? percentOf(d.series) : d.series;
    const own = d.role ? d.series : stackedOn(shared, (sr) => stacking || styleOf(sr) === "stacked", under);
    // the values drawn: a missing one as zero (nulls: zero)
    const drawnValues = (sr: TSeries) => (p.nulls === "zero" ? sr.values.map((v) => v ?? 0) : sr.values);
    const barSeries = own.filter((sr) => styleOf(sr) === "bars" && !under.has(sr));
    // (its scale from the values drawn: those inside the chart's span alone, so a chart ranged to an item's life never
    //  scales to the window's readings before it: an axis to 122 under a goal that says now 19)
    const inSpan = (sr: TSeries) => drawnValues(sr).filter((_v, i) => sr.times[i] == null || (sr.times[i] >= t0 && sr.times[i] <= t1));
    const vals = numbers(own.flatMap(inSpan));
    const first = own[0];
    // XmR limits of its first series, its excluded points left out
    const ex = first && p.limits === "xmr" ? excludedOf(first.times, first.values, p.exclude) : new Set<number>();
    const lim = first && p.limits === "xmr" && !response ? xmr(first.values, ex) : null;
    const kept = lim ? numbers(first.values.filter((_v, i) => !ex.has(i))) : vals;
    const cut = lim ? null : clipTop(vals, p.y?.clip);
    const bandOn = d.key === bandPane && p.band ? p.band : null;
    const rBand = d.role === "yr" ? r?.band : undefined;
    const extra = [...(lim ? [lim.lo, lim.hi] : []), ...(bandOn?.value != null ? [bandOn.value] : []),
      ...(bandOn?.lo != null && bandOn?.hi != null ? [bandOn.lo, bandOn.hi] : [])];
    const sc = scaleOf(lim ? kept : vals.filter((v) => cut == null || v <= cut), p.y, extra, lim ? Math.max(lim.hi, ...kept) * 1.08 : cut);
    const Y = (v: number) => base - ((base - top) * (Math.max(sc.lo, Math.min(sc.hi, v)) - sc.lo)) / (sc.hi - sc.lo || 1);
    // legend: end: each line's words at its end, never one over another: pushed apart a line's height, those the
    // pane has no room for said as "and N more" (their names on hover)
    const endAt = new Map<number, number>();
    let endMore: { y: number; names: string[] } | null = null;
    if (endLegend && !d.role) {
      const GAP = 12, lo = top + 8, room = Math.max(1, Math.floor((base - lo) / GAP) + 1);
      const want = own.map((s, si) => ({ si, last: numbers(s.values).slice(-1)[0] }))
        .filter((w) => w.last != null).map((w) => ({ si: w.si, y: Math.max(lo, Math.min(base, Y(Math.min(w.last!, sc.hi)) + 4)) }))
        .sort((a, b) => a.y - b.y);
      const kept = want.length > room ? want.slice(0, room - 1) : want;
      // (down from each one's own place, then back up from the pane's foot: only those crowded there move)
      let at = -Infinity;
      const ys = kept.map((w) => (at = Math.max(w.y, at + GAP)));
      let below = base + (want.length > kept.length ? -GAP : 0) + GAP;
      for (let i = ys.length - 1; i >= 0; i--) below = ys[i] = Math.max(lo, Math.min(ys[i], below - GAP));
      kept.forEach((w, i) => endAt.set(w.si, ys[i]));
      if (want.length > kept.length) {
        endMore = { y: base, names: want.slice(kept.length).map((w) => own[w.si].name) };
      }
    }
    const off = (v: number | null) => v != null && v > sc.hi * 1.0001;
    const tickVals = (lim ? [lim.lo, lim.mean, lim.hi] : d.role ? [] : ticks(sc.lo, sc.hi, 3))
      .filter((v, i, all) => all.slice(0, i).every((w) => Math.abs(Y(w) - Y(v)) >= 12));   // (never one word over another)
    const parts: ReactNode[] = [];
    // the band where it should be: a region shaded grey, a setpoint a muted dash
    const region = rBand ? { lo: rBand.lo, hi: rBand.hi } : bandOn && bandOn.lo != null && bandOn.hi != null ? { lo: bandOn.lo, hi: bandOn.hi } : null;
    if (region) {
      const a = Y(region.hi ?? sc.hi), b = Y(region.lo ?? sc.lo);
      parts.push(<rect key="band" className="tc-band" data-band x={G} y={Math.min(a, b)} width={plotW} height={Math.max(1, Math.abs(b - a))} />);
    }
    const setpoint = d.role === "yr" ? (r ? numbers(r.values).slice(-1)[0] : undefined) : bandOn?.value ?? undefined;
    if (setpoint != null) {
      parts.push(<line key="sp" className="tc-setpoint" data-setpoint x1={G} x2={G + plotW} y1={Y(setpoint)} y2={Y(setpoint)} />);
      if (!response) parts.push(<text key="spt" className="tc-words" x={G + plotW} y={Y(setpoint) - 4} textAnchor="end">
        {bandOn?.label || `setpoint ${d.unit === "s" ? dur(setpoint) : fmt(setpoint)}`}</text>);
    }
    if (lim) {
      parts.push(<line key="cl" className="tc-centre" data-centre x1={G} x2={G + plotW} y1={Y(lim.mean)} y2={Y(lim.mean)} />);
      for (const [k, v] of [["hi", lim.hi], ["lo", lim.lo]] as const)
        parts.push(<line key={`l${k}`} className="tc-limit" data-limit={k} x1={G} x2={G + plotW} y1={Y(v)} y2={Y(v)} />);
    }
    // the scale, in the gutter: its ticks (a chart), or the pane's symbol, value now and scale (a response)
    if (d.role) {
      const s0 = d.role === "yr" ? y || r : own[0];
      const now = s0 ? numbers(s0.values).slice(-1)[0] : undefined;
      const made = d.role === "u" ? numbers(u!.values).reduce((a, v) => a + v, 0) : null;
      parts.push(
        <g key="lab" className="tc-lab" data-symbol={d.head}>
          <text className="tc-symbol" x={0} y={H / 2 - 10}>{d.head}</text>
          <text className="tc-now" x={0} y={H / 2 + 5}>{d.role === "u" ? `${fmt(made ?? 0)} made` : now == null ? "–" : inUnitSaid(now, d.unit)}</text>
          <text className="tc-words" x={0} y={H / 2 + 19}>{d.role === "e" ? "r − y" : d.role === "u" ? (effort.length ? "grey: running" : "changes made")
            : d.unit === "s" ? `${sc.lo <= 0 ? "0" : dur(sc.lo)} to ${dur(sc.hi)}`        // (a time: its ends as durations)
            : `${short(sc.lo)} to ${short(sc.hi)}${d.unit && !/^[0-9.]+$/.test(d.unit) ? ` ${d.unit}` : ""}`}</text>
        </g>,
      );
    } else if (!vals.length) parts.push(          // (no reading: said in the pane, never an empty scale)
      <text key="none" className="tc-words" data-no-reading x={G + plotW / 2} y={(top + base) / 2 + 4} textAnchor="middle">
        no reading in this window</text>,
    );
    else for (const v of tickVals) parts.push(
      <g key={`t${v}`}>
        <line className="tc-grid" x1={G} x2={G + plotW} y1={Y(v)} y2={Y(v)} />
        <text className="tc-tick" x={G - 6} y={Y(v) + 4} textAnchor="end">{inUnitSaid(v, d.unit)}</text>
      </g>,
    );
    parts.push(<line key="base" className="tc-axis" x1={G} x2={G + plotW} y1={base + 0.5} y2={base + 0.5} />);
    if (d.role === "e") parts.push(<line key="zero" className="tc-zero" x1={G} x2={G + plotW} y1={Y(0)} y2={Y(0)} />);
    // u: the effort bar under the impulses, a dot a change made, a hollow dot a run that made none
    if (d.role === "u" && u) {
      for (const [i, run] of effort.entries()) {
        const a = X(run.start), b = X(run.end ?? p.now);
        if (b < G || a > G + plotW) continue;
        parts.push(<rect key={`ef${i}`} className="tc-effort" data-effort x={a} y={base + 3} width={Math.max(2, b - a)} height={7} />);
      }
      const hits = u.times.map((t, i) => [t, u.values[i]] as const).filter(([, v]) => v != null && v > 0);
      const most = Math.max(1, ...hits.map(([, v]) => v as number));
      for (const [t, v] of hits) {
        const x = X(t), h = (base - top) * (0.6 + (0.4 * (v as number)) / most);
        parts.push(<g key={`u${t}`} data-impulse><line className="tc-impulse" x1={x} x2={x} y1={base} y2={base - h} /><circle className="tc-dot" cx={x} cy={base - h} r={2.5} /></g>);
      }
      const step = u.times.length > 1 ? u.times[1] - u.times[0] : 60;
      for (const [i, run] of effort.entries()) {
        const end = run.end ?? p.now;
        if (run.end == null) continue;                        // (one still running has made nothing yet: not hollow)
        if (hits.some(([t]) => t >= run.start - step && t <= end + step)) continue;
        parts.push(<circle key={`h${i}`} className="tc-hollow" data-hollow cx={X(end)} cy={base - 12} r={2.5} />);
      }
    } else own.forEach((s, si) => {
      const conf = p.styles?.[s.query] || {};
      const st = styleOf(s);
      if (st === "setpoint") return;
      const filled = st === "bars" || st === "stacked" || st === "area";
      const dash = conf.dash === "auto" || (!conf.dash && own.length > 1 && !(filled && (under.has(s) || st !== "area"))) ? dashOf(si) : conf.dash || "";
      dashUsed.set(s, dash);
      const values = drawnValues(s);
      const base0 = under.get(s);                          // (a stacked bar's foot: the series under it)
      const loAt = base0 ? new Map(s.times.map((t, i) => [t, base0[i]])) : null;
      const pts = s.times.map((t, i) => [t, values[i]] as const).filter(([t]) => t >= t0 - 1 && t <= t1 + 1);
      const shown = pts.filter(([, v], i) => v != null && !off(v) && !(lim && ex.has(s.times.indexOf(pts[i][0]))));
      const stepW = s.times.length > 1 ? (plotW * (s.times[1] - s.times[0])) / span : 8;
      // a value off the scale: cut at the top with a break, named under the chart (one line a series: how many, the most)
      const cutHere: [number, number][] = [];
      for (const [t, v] of pts) if (v != null && (off(v) || (lim && ex.has(s.times.indexOf(t))))) {
        const x = X(t), w = Math.max(6, Math.min(14, stepW * 0.8));
        if (off(v)) {
          parts.push(<g key={`off${si}${t}`} data-off-scale><rect className="tc-off" x={x - w / 2} y={top - 6} width={w} height={base - top + 6} />
            <path className="tc-break" d={`M ${x - w / 2} ${top} l ${w} -4 M ${x - w / 2} ${top + 4} l ${w} -4`} /></g>);
          cutHere.push([t, v]);
        } else {
          parts.push(<circle key={`ex${si}${t}`} className="tc-hollow" data-excluded cx={x} cy={Y(v)} r={2.4} />);
          said.push({ key: `ex${si}${t}`, text: `${clock(t)}: ${fmt(v)}, left out of the limits${p.exclude?.say ? ` (${p.exclude.say})` : ""}` });
        }
      }
      if (cutHere.length) {
        const [mt, mv] = cutHere.reduce((a, b) => (b[1] > a[1] ? b : a));
        const who = own.length > 1 ? `${s.name}: ` : "";
        const why = lim && p.exclude?.say && cutHere.some(([t]) => ex.has(s.times.indexOf(t))) ? ` (${p.exclude.say})` : "";
        said.push({ key: `off${si}`, text: (cutHere.length === 1 ? `${who}${clock(mt)}, off the scale: ${fmt(mv)}`
          : `${who}${cutHere.length} points off the scale, the most ${fmt(mv)} at ${clock(mt)}`) + why });
      }
      if (st === "bars") {
        // several bar series: side by side in each step (grouped), or each on the ones before it (stack); each its grey
        const k = barSeries.indexOf(s), n = Math.max(1, barSeries.length);
        const w = Math.max(n > 1 ? 1 : 2, (stepW * 0.8) / n);
        const tone = base0 || n > 1 ? { fill: TONES[si % TONES.length] } : undefined;
        if (tone) toneUsed.set(s.name, tone.fill);                // (the legend keys it by its grey)
        for (const [t, v] of shown) {
          const lo = loAt?.get(t) ?? Math.max(sc.lo, 0);
          parts.push(<rect key={`b${si}${t}`} className="tc-bar" style={tone} data-stacked={base0 ? s.name : undefined} x={X(t) - Math.max(1, stepW * 0.4) + (n > 1 ? k * w : 0)} y={Y(v as number)}
            width={w} height={Math.max(0, Y(lo) - Y(v as number))} />);
        }
      } else if (st === "points") {
        if (lim) parts.push(<polyline key={`pl${si}`} className="tc-line" points={shown.map(([t, v]) => `${X(t)},${Y(v as number)}`).join(" ")} />);
        const above: [number, number][] = [], below: [number, number][] = [];
        for (const [t, v] of shown) {
          const i = s.times.indexOf(t), out = lim && si === 0 && lim.outside.includes(i);
          parts.push(<circle key={`p${si}${t}`} className={out ? "tc-hollow" : "tc-dot"} data-outside={out ? "" : undefined} cx={X(t)} cy={Y(v as number)} r={2.4} />);
          if (out) ((v as number) > lim!.hi ? above : below).push([t, v as number]);
        }
        // outside the limits: the extreme one each side labelled (never one label over another), the rest counted
        const labelAt = (t: number, v: number, key: string) => {
          const words = `${fmt(v)}, ${clock(t)}`, w = words.length * 6.2, right = X(t) + 5 + w > G + plotW;
          parts.push(<text key={key} className="tc-words" data-outside-label x={right ? X(t) - 5 : X(t) + 5} y={Y(v) - 4}
            textAnchor={right ? "end" : "start"}>{words}</text>);
        };
        for (const [side, pts2, word] of [["hi", above, "above its upper"], ["lo", below, "below its lower"]] as const) {
          if (!pts2.length) continue;
          const [mt, mv] = pts2.reduce((a, b) => (side === "hi" ? (b[1] > a[1] ? b : a) : (b[1] < a[1] ? b : a)));
          labelAt(mt, mv, `pt${si}${side}`);
          said.push({ key: `o${si}${side}`, text: pts2.length === 1 ? `${clock(mt)}: ${fmt(mv)}, ${word} limit`
            : `${pts2.length} points ${word} limit; the ${side === "hi" ? "most" : "least"} ${fmt(mv)} at ${clock(mt)}` });
        }
      } else {
        const runs: [number, number, number][][] = [];       // a gap (null, cut) breaks the line, unless nulls: connect
        let cur: [number, number, number][] = [];
        for (const [t, v] of pts) {
          if (v == null && p.nulls === "connect") continue;
          if (v == null || off(v)) { if (cur.length) runs.push(cur); cur = []; continue; }
          cur.push([X(t), Y(v), t]);
        }
        if (cur.length) runs.push(cur);
        const stepped = st === "step" || (st !== "line" && st !== "smooth" && s.kind === "level" && st !== "area");
        const path = (run: [number, number, number][]) => (st === "smooth" ? smoothPath(run.map(([x, yy]) => [x, yy] as [number, number]))
          : run.map(([x, yy], i) => (i ? (stepped ? `H ${x} V ${yy}` : `L ${x} ${yy}`) : `M ${x} ${yy}`)).join(" ")
          + (stepped && run.length ? ` H ${Math.min(G + plotW, run[run.length - 1][0] + stepW)}` : ""));
        const floor = under.get(s);
        if (floor) {                  // a stack's band: between its top and the sum of those under it, in its grey
          const tone = TONES[si % TONES.length];
          toneUsed.set(s.name, tone);
          let band: [number, number, number][] = [];       // (x, its top's y, its base's y), a gap breaking the band
          const bands: [number, number, number][][] = [];
          for (const [t, v] of pts) {
            const j = s.times.indexOf(t);
            if (v == null || off(v)) { if (band.length) bands.push(band); band = []; continue; }
            band.push([X(t), Y(v), Y(floor[j] ?? 0)]);
          }
          if (band.length) bands.push(band);
          for (const [bi, b] of bands.entries()) {
            const end = Math.min(G + plotW, b[b.length - 1][0] + (stepped ? stepW : 0));
            const xs = b.map((q) => q[0]);
            const along = (k: 1 | 2) => b.map((q, i) => (stepped ? [[q[0], q[k]], [i + 1 < b.length ? xs[i + 1] : end, q[k]]] : [[q[0], q[k]]])).flat();
            const d2 = [...along(1), ...along(2).reverse()].map(([x, yy], i) => `${i ? "L" : "M"} ${x} ${yy}`).join(" ");
            parts.push(<path key={`s${si}${bi}`} className="tc-area" data-stacked={s.name} style={{ fill: tone }} d={`${d2} Z`} />);
          }
        }
        const lineW = p.width && Number(p.width) > 0 ? { strokeWidth: Math.min(4, Number(p.width)) } : undefined;
        for (const [ri, run] of runs.entries()) {
          if (!floor && (st === "area" || st === "stacked") && run.length) parts.push(<path key={`a${si}${ri}`} className="tc-area"
            style={{ fill: TONES[si % TONES.length] }} d={`${path(run)} V ${Y(Math.max(sc.lo, 0))} H ${run[0][0]} Z`} />);
          parts.push(run.length === 1 ? <circle key={`l${si}${ri}`} className="tc-dot" data-series={s.name} cx={run[0][0]} cy={run[0][1]} r={1.75} />
            : <path key={`l${si}${ri}`} className={floor ? "tc-line tc-edge" : "tc-line"} data-series={s.name} strokeDasharray={dash || undefined} style={lineW} d={path(run)} />);
          if (p.points === "always" && run.length > 1) for (const [x, yy, t] of run) parts.push(<circle key={`pa${si}${t}`} className="tc-dot" data-point cx={x} cy={yy} r={1.75} />);
        }
      }
      // legend: end: its name and value now at the line's end
      if (endLegend && !d.role) {
        const last = numbers(s.values).slice(-1)[0];
        if (last != null && endAt.has(si)) {
          const row: Row = { name: s.name, label: s.name, source: s.name, state: s.name, id: s.name };
          parts.push(<text key={`le${si}`} className={`tc-end${p.pick?.picked(row) ? " is-picked" : ""}`} data-legend-end={s.name} x={G + plotW + 6}
            y={endAt.get(si)} onClick={p.pick ? () => p.pick!.pick(row) : undefined}>
            {s.name.length > 16 ? `${s.name.slice(0, 15)}…` : s.name} {fmt(last)}</text>);
        }
      }
    });
    if (endMore) parts.push(<text key="le-more" className="tc-end" data-legend-more x={G + plotW + 6} y={endMore.y}>
      <title>{endMore.names.join(", ")}</title>{`and ${endMore.names.length} more`}</text>);
    // marks: a muted dash at each, its words (and the change across it) in the first pane
    const rows: number[] = [];                              // each row of mark words: where its last one ends
    for (const [mi, m] of (p.marks || []).entries()) {
      if (m.time < t0 || m.time > t1) continue;
      const x = X(m.time);
      parts.push(<line key={`m${mi}`} className={`tc-mark${m.lit ? " tc-mark-lit" : ""}`} data-mark data-lit={m.lit ? "" : undefined} x1={x} x2={x} y1={0} y2={H} onClick={p.onMark ? () => p.onMark!(m) : undefined} />);
      if (di === 0) {
        const s = response ? y : own[0];
        const dv = p.delta && s ? deltaAt(s, m.time) : null;
        const words = [m.label, dv != null ? `${dv > 0 ? "+" : ""}${fmt(dv)}` : null].filter(Boolean).join(", ");
        let row = rows.findIndex((end) => end < x);
        if (row < 0) row = rows.length;
        rows[row] = x + 4 + words.length * 6.2;
        const before = x + 4 + words.length * 6.2 > G + plotW;     // (past the plot's end: set before the mark)
        if (words && row < 3) parts.push(<text key={`mt${mi}`} className={`tc-words${m.lit ? " tc-words-lit" : ""}${p.onMark ? " is-pickable" : ""}`} data-mark-label
          x={before ? x - 4 : x + 4} y={top + 4 + 12 * row} textAnchor={before ? "end" : undefined}
          onClick={p.onMark ? () => p.onMark!(m) : undefined}>{words}</text>);
      }
    }
    if (hovered != null && hovered >= t0 && hovered <= t1) parts.push(<line key="hover" className="tc-crosshair" data-crosshair x1={X(hovered)} x2={X(hovered)} y1={0} y2={H} />);
    if (p.selected && p.selected[1] >= t0 && p.selected[0] <= t1) parts.push(<rect key="brushed" className="tc-brushed" data-brushed
      x={X(p.selected[0])} y={0} width={Math.max(1, X(p.selected[1]) - X(p.selected[0]))} height={H}
      onMouseDown={(ev) => ev.stopPropagation()} onClick={p.onClear}><title>the range chosen: click to let it go</title></rect>);
    if (drag && Math.abs(drag.b - drag.a) > 4) parts.push(<rect key="brush" className="tc-brushing" data-brushing x={Math.min(drag.a, drag.b)} y={0} width={Math.abs(drag.b - drag.a)} height={H} />);
    return (
      <div key={d.key} className="tc-pane" data-pane={d.key} data-kind={d.kind}>
        {!d.role && <p className="tc-head small muted">{d.head}</p>}
        {lim && <p className="tc-head small" data-limits>mean {fmt(lim.mean)}{d.unit ? ` ${d.unit}` : ""} · limits {fmt(lim.lo)} to {fmt(lim.hi)}</p>}
        <svg role="img" aria-label={`${p.label}: ${d.head}`} width={width} height={H} viewBox={`0 0 ${width} ${H}`}>{parts}</svg>
      </div>
    );
  });

  // a series drawn as a grey (bars of several, a stack, an area): its legend a swatch of that grey, not a line
  const toned = (s: TSeries) => {
    const st = (p.styles?.[s.query] || {}).style || p.style || (s.kind === "count" ? "bars" : "");
    const many = p.series.filter((x) => x.kind === s.kind).length > 1;
    return many && ((!!p.stack && p.stack !== "none") || st === "bars" || st === "area" || st === "stacked");
  };

  // the time axis, under the last pane
  // (at a clock's own steps, each its own words as the span wants them: never five of 10:56; plotMath.timeTicks)
  // (the series' own range over a day or more: each tick its date and time, so as wide as a stamp)
  const dated = p.range === "series" && span >= 86400;
  const xt = timeTicks(t0, t0 + span, plotW, dated ? 200 : 96);
  const detail = hovered != null && hovered >= t0 && hovered <= t1 ? [clock(hovered), ...(response
    ? [y && ["y", valueAt(y, hovered)], e && ["e", valueAt(e, hovered)],
      u && ["u", effort.some((x) => x.start <= hovered && (x.end ?? p.now) >= hovered) ? "running" : "idle"]]
    : p.series.slice(0, 4).map((s) => { const v = valueAt(s, hovered); return [s.name, s.unit === "s" && typeof v === "number" ? dur(v) : v]; }))
    .filter(Boolean).map((x) => { const [k, v] = x as [string, unknown]; return `${k} ${typeof v === "number" ? fmt(v) : v ?? "–"}`; })].join(" · ") : null;
  const mouse = {
    onMouseMove: (ev: MouseEvent<HTMLDivElement>) => {
      const x = ev.clientX - ev.currentTarget.getBoundingClientRect().left;
      if (drag) setDrag({ ...drag, b: x });
      const t = x >= G && x <= G + plotW ? timeOf(x) : null;
      setLocal(t);
      p.onHover?.(t);
    },
    onMouseLeave: () => { setLocal(null); setDrag(null); p.onHover?.(null); },
    onMouseDown: p.onBrush ? (ev: MouseEvent<HTMLDivElement>) => {
      const x = ev.clientX - ev.currentTarget.getBoundingClientRect().left;
      if (x >= G) setDrag({ a: x, b: x });
    } : undefined,
    onMouseUp: () => {
      if (drag && Math.abs(drag.b - drag.a) > 4 && p.onBrush) p.onBrush(timeOf(Math.min(drag.a, drag.b)), timeOf(Math.max(drag.a, drag.b)));
      setDrag(null);
    },
  };
  return (
    <div ref={box} className={`time-chart${response ? " tc-response" : ""}`} data-mode={response ? "response" : "chart"}>
      <div className="tc-panes" data-brush={p.onBrush ? "" : undefined} {...mouse}>
        {panesDrawn}
        <div className="tc-xaxis small muted" style={{ marginLeft: G, marginRight: R }}>{xt.major.map((t, i) => {
          const at = (X(t) - G) / plotW;     // (a word at its tick, the last one near the right edge ending at it)
          return <span key={i} data-tick={t} style={{ left: `${100 * at}%`, transform: at > 0.9 ? "translateX(-100%)" : at < 0.04 ? undefined : "translateX(-50%)" }}>{dated ? stamp(t) : xt.words[i]}</span>;
        })}</div>
        {detail && <p className="tc-detail small" data-detail style={{ left: Math.min(width - 220, Math.max(G, X(hovered!) + 8)) }}>{detail}</p>}
      </div>
      {p.legend !== "end" && p.legend !== "none" && !response && (p.series.length > 1 || (p.legend === "below" && p.series.length === 1)) && (
        <ul className="tc-legend small">
          {p.series.map((s, i) => {
            const row: Row = { name: s.name, label: s.name, source: s.name, state: s.name, id: s.name };
            return (
              <li key={i} className={p.pick ? pickedClass(p.pick, row) : undefined} onClick={p.pick ? () => p.pick!.pick(row) : undefined}>
                <svg width="22" height="8" aria-hidden="true">{toneUsed.has(s.name) || toned(s)   /* (a stack's band, bars: its grey) */
                  ? <rect className="tc-area" data-key-tone x="0" y="0" width="22" height="8"
                    style={{ fill: toneUsed.get(s.name) ?? TONES[p.series.filter((x) => x.kind === s.kind).indexOf(s) % TONES.length] }} />
                  : <line className="tc-line" x1="0" x2="22" y1="4" y2="4" strokeDasharray={dashUsed.get(s) || undefined} />}</svg>
                {" "}{s.name} <span className="muted">{!numbers(s.values).length ? "–" : s.kind === "count"   /* (a count: its total) */
                  ? fmt(numbers(s.values).reduce((a, v) => a + v, 0)) : fmt(numbers(s.values).slice(-1)[0])}</span>
              </li>
            );
          })}
        </ul>
      )}
      {said.length > 0 && <ul className="tc-said small">{said.map((x) => <li key={x.key} data-said>{x.text}</li>)}</ul>}
    </div>
  );
}

// ---- C6 Graph (S5)

/** A graph as C6 reads it, whatever answered it: S5's columnar nodes and edges (a model query's `as graph`: a
 *  materialization's states and moves, or the model's parts), or two SQL tables, `nodes` (id, label, its measures) and
 *  `edges` (source and target, or from and to; n or count). */
export interface GraphData {
  ids: string[]; labels: string[]; kinds: (string | null)[];
  /** a node field's values: numbers, or words (S5 `type: text`: an entity's key, its states) */
  field: (name: string) => (number | string | null)[] | null;
  /** the nodes' fields' names, in order */
  fieldNames?: string[];
  /** the nodes' groups (S5 `group`: a model graph's systems) */
  groups?: (string | null)[];
  /** each node's kind's datasheet (an ERD's boxes: `as graph (nodes as schema)`), by its place */
  sheets?: (SheetBox | null)[];
  edges: { from: string; to: string; n: number; relation?: string; fields: Record<string, number | string | null> }[];
  units: Record<string, string>; materialization?: string; graphKind?: string;
  /** what the answer says under the drawing (S5 `said`) */
  said?: string[];
}

export function graphOf(results: Result[]): GraphData | null {
  const s5: any = results.find((r) => r.shape === "graph" && (r as any).nodes);
  if (s5) {
    const n = s5.nodes, e = s5.edges || { id: [] };
    const fields = new Map<string, (number | string | null)[]>((n.fields || []).map((f: any) => [String(f.name), f.values]));
    const units: Record<string, string> = {};
    for (const f of [...(n.fields || []), ...(e.fields || [])]) if (f.unit) units[f.name] = f.unit;
    return {
      ids: n.id.map(String), labels: (n.label || n.id).map(String), kinds: n.type || n.id.map(() => null),
      field: (name) => fields.get(name) ?? null, units, materialization: s5.materialization, graphKind: s5.kind,
      fieldNames: [...fields.keys()], groups: n.group, sheets: Array.isArray(n.sheets) ? n.sheets : undefined, said: Array.isArray(s5.said) ? s5.said.map(String) : undefined,
      edges: (e.id || []).map((_: string, i: number) => ({
        from: String(e.source[i]), to: String(e.target[i]), n: Number(e.n?.[i] ?? 1),
        ...(e.relation?.[i] != null ? { relation: String(e.relation[i]) } : {}),
        fields: Object.fromEntries((e.fields || []).map((f: any) => [f.name, f.values[i]])),
      })),
    };
  }
  const nodes = results.find((r) => String(r.id) === "nodes"), edges = results.find((r) => String(r.id) === "edges");
  if (!nodes || !edges) return null;
  const ns = rowsOf(nodes).rows, es = rowsOf(edges).rows;
  const ids = ns.map((r) => String(r.id ?? Object.values(r)[0]));
  return {
    ids, labels: ns.map((r, i) => String(r.label ?? ids[i])), kinds: ns.map((r) => (r.kind == null ? null : String(r.kind))),
    field: (name) => (ns.some((r) => name in r) ? ns.map((r) => (r[name] == null ? null : Number(r[name]))) : null), units: {},
    edges: es.filter((r) => (r.source ?? r.from) != null && (r.target ?? r.to) != null).map((r) => ({
      from: String(r.source ?? r.from), to: String(r.target ?? r.to), n: Number(r.n ?? r.count ?? 1),
      fields: Object.fromEntries(Object.entries(r).filter(([, v]) => typeof v === "number")) as Record<string, number>,
    })),
  };
}

/** A part of the model's page, by its kind (a model graph's node ids are `kind.name`): lib/hrefs.ts, never written. */
const partHref = (id: string): string | null => {
  const [kind, ...rest] = id.split(".");
  const name = rest.join(".");
  return !name ? null : kind === "block" ? agentHref(name) : kind === "goal" ? goalHref(name) : kind === "materialization" ? materializationHref(name) : null;
};

/** A line of words over a node's or an edge's fields: a template, or a list of them (the first that can be said). */
type Words = string | string[];

export interface GraphOptions {
  layout?: string; counts?: boolean; empty?: string;
  node?: { label?: string; value?: string; finished?: string; faded?: string; lines?: Words[];
    /** each box its kind's datasheet (`as graph (nodes as schema)`: an ERD) */
    datasheet?: boolean | { of?: string; fields?: number };
    /** a field holding an agent's rung (none: `rung`, when the answer has it): a node with one is an agent's block,
     *  drawn as the Blocks diagram draws one with its rung's word in it; one without, a thing, a plain box */
    rung?: string };
  edge?: { label?: string; text?: Words[]; ends?: { from?: string; to?: string }; dashed?: string; link?: string;
    /** a field: empty, the edge does not decide the layers (a one-to-one), drawn where its ends fall */
    orders?: string };
  /** a field the nodes are boxed together by, each group under its name (a model graph's `system`) */
  group?: string;
}

/** Each line of words filled from a row of fields (lib/says.ts), those that can be said. */
const linesOf = (lines: Words[] | undefined, row: Record<string, unknown>): string[] =>
  (lines || []).map((t) => (Array.isArray(t) ? sayFirst(t.map(String), row) : fill(String(t), row))).filter((x): x is string => !!x);

/** A field's value read as "drawn dashed": true, 1, or the word inferred (invariant 11: inferred, not declared). */
const dashedOf = (v: unknown) => v === true || v === 1 || v === "true" || v === "inferred";

/** An address ergostat wrote for a materialization's list (/items/NAME?...): the list's own, in its scope. */
const listHref = (to: string): string => {
  const m = /^\/items\/([^/?]+)(?:\?(.*))?$/.exec(to);
  return m ? materializationHref(decodeURIComponent(m[1]), m[2] || "") : to;
};

/** C6: a graph laid out in layers (StateGraph's drawing: left to right in the order things pass, a move back under
 *  the boxes; or top to bottom), each node's measure in its box, a finished one boxed double, one not reached faded,
 *  each edge's count (or `edge.label`) on it; `pick` what a click on a node does (B2), else it follows its link. */
export function GraphView({ g, o, picked, pick, says }: {
  g: GraphData; o: GraphOptions; picked?: string | null; pick?: (id: string | null) => void; says?: string;
}) {
  if (!g.ids.length) return <p className="muted">{o.empty || "Nothing to draw."}</p>;
  const at = new Map(g.ids.map((id, i) => [id, i]));
  const pickField = (want: string | undefined, fallback: string) => (want ? g.field(want) : g.field(fallback));
  const value = pickField(o.node?.value, "items");
  const finished = pickField(o.node?.finished, "finished");
  const faded = pickField(o.node?.faded, "entered");
  const arrivals = g.field("arrivals");
  const rungs = pickField(o.node?.rung, "rung");
  const label = o.node?.label && o.node.label !== "label"
    ? (o.node.label === "id" ? g.ids : (g.field(o.node.label) || []).map((v, i) => (v == null ? g.labels[i] : fmt(v)))) : g.labels;
  // (a graph whose nodes hold no measure, a production chain or a lineage, numbers none of them: never a 0 it does not mean)
  const counts = Object.fromEntries(g.ids.map((id, i) => [id, value ? Number(value[i] ?? 0) : 0]));
  const moves = [
    ...g.ids.flatMap((id, i) => (arrivals && Number(arrivals[i]) > 0 ? [{ from: null, to: id, n: Number(arrivals[i]) }] : [])),
    ...g.edges.map((e, i) => ({ from: e.from, to: e.to, n: e.n, i })),
  ];
  const k = { name: g.materialization, states: g.ids, counts, moves, finished: g.ids.filter((_, i) => finished && Number(finished[i]) > 0) };
  const edgeField = o.edge?.label && o.edge.label !== "n" ? o.edge.label : null;
  const unit = edgeField ? g.units[edgeField] : "";
  const edgeLabel = edgeField ? (from: string, to: string) => {
    const v = g.edges.find((e) => e.from === from && e.to === to)?.fields[edgeField];
    return v == null ? "–" : unit === "s" ? dur(Number(v)) : fmt(Number(v));
  } : undefined;
  const nodeRow = (i: number): Record<string, unknown> => ({
    id: g.ids[i], label: g.labels[i], ...Object.fromEntries((g.fieldNames || []).map((f) => [f, g.field(f)?.[i] ?? null])) });
  const edgeRow = (i: number): Record<string, unknown> => ({ from: g.edges[i].from, to: g.edges[i].to, n: g.edges[i].n, relation: g.edges[i].relation, ...g.edges[i].fields });
  const linkOf = (id: string): string | null => {             // (a folded subsystem's own address: its diagrams)
    const v = g.field("link")?.[at.get(id) ?? -1];
    return typeof v === "string" && v.startsWith("/") ? listHref(v) : null;
  };
  const href = (id: string) => (g.materialization ? materializationHref(g.materialization, `state=${encodeURIComponent(id)}`) : partHref(id) ?? linkOf(id));
  const groupOf = o.group ? (id: string) => {
    const i = at.get(id) ?? -1;
    const v = o.group === "group" ? g.groups?.[i] : g.field(o.group!)?.[i];
    return v == null ? "" : String(v);
  } : undefined;
  const e = o.edge || {};
  // (a lineage's edges, an item's neighbours or a production chain, say what joins its ends: each its relation, and
  //  how many it stands for, unless the panel says its own words or a field: the line is the relation, never a bare count)
  const relations = new Set(g.edges.map((x) => x.relation).filter(Boolean));
  const ownText = !e.text && !edgeField && g.graphKind === "lineage" && relations.size > 1
    ? (i: number) => { const x = g.edges[i]; return x?.relation ? [x.n > 1 ? `${x.relation} (${fmt(x.n)})` : x.relation] : []; } : undefined;
  const edgeHref = e.link ? (i: number) => { const v = g.edges[i]?.fields[e.link!]; return typeof v === "string" && v.startsWith("/") ? listHref(v) : null; } : undefined;
  return (
    <div className="graph-view" data-graph={g.graphKind || "graph"} data-nodes={g.ids.length} data-edges={g.edges.length}>
      <StateGraph k={k} state={picked ?? null} onState={pick} counts={o.counts !== false}
        how={{ label: (id) => label[at.get(id) ?? 0] ?? id, href, down: o.layout === "down", edgeLabel, says, bare: value == null,
          reached: new Set(g.ids.filter((_, i) => !faded || Number(faded[i]) > 0)),
          ...(o.node?.lines ? { lines: (id: string) => linesOf(o.node!.lines, nodeRow(at.get(id) ?? 0)) } : {}),
          ...(e.text ? { edgeText: (i: number) => linesOf(e.text, edgeRow(i)) } : ownText ? { edgeText: ownText } : {}),
          ...(e.ends ? { ends: (i: number) => {
            const f = g.edges[i]?.fields || {};
            return { from: e.ends!.from && f[e.ends!.from] != null ? String(f[e.ends!.from]) : undefined,
              to: e.ends!.to && f[e.ends!.to] != null ? String(f[e.ends!.to]) : undefined };
          } } : {}),
          ...(e.dashed ? { dashed: (i: number) => dashedOf(g.edges[i]?.fields[e.dashed!]) } : {}),
          ...(e.orders ? { orders: (i: number) => { const v = g.edges[i]?.fields[e.orders!]; return v != null && v !== "" && v !== 0 && v !== "false"; } } : {}),
          ...(o.node?.datasheet && g.sheets ? { sheet: (id: string) => g.sheets![at.get(id) ?? -1] ?? null,
            sheetFields: typeof o.node.datasheet === "object" && typeof o.node.datasheet.fields === "number" ? o.node.datasheet.fields : undefined } : {}),
          ...(edgeHref ? { edgeHref } : {}),
          ...(groupOf ? { group: groupOf } : {}),
          ...(rungs ? { rung: (id: string) => { const v = rungs[at.get(id) ?? -1]; return v == null || v === "" ? null : RUNG_SAID[String(v)] || String(v); } } : {}) }} />
      {g.said && g.said.length > 0 && <ul className="tc-said small">{g.said.map((x) => <li key={x} data-said>{x}</li>)}</ul>}
    </div>
  );
}
