import { useState, type MouseEvent, type ReactNode } from "react";
import { ago, dur, fmt, shareText, stamp } from "../lib/format";
import { agentHref, goalHref, itemHref, projectionHref } from "../lib/hrefs";
import { RUNG_NAMES } from "../lib/rung";
import type { Result } from "../lib/query";
import { Code, Markdown } from "./Markdown";
import { AppLink, Fold, Rung } from "./ui";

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
  t.replace(/\{([A-Za-z_][A-Za-z0-9_]*)\}/g, (m, k: string) => (k in row ? say(k, row[k]) : m));

const parsed = (v: unknown): any => {
  if (typeof v !== "string") return v;
  try { return JSON.parse(v); } catch { return v; }
};

// ---- C1's cell formats

export interface ColumnDef { name: string; title?: string; format?: string; unit?: string; to?: string }
export const FORMATS = ["text", "number", "duration", "time", "ago", "share", "bar", "histogram", "list", "link", "chip",
  "rung", "code", "json"] as const;

/** A small histogram: a bar a bucket or a category, each hovered saying what it is and its count; a categorical one
 *  with its commonest values said under it. */
export function MiniHist({ spread, label }: { spread: any; label: string }) {
  const h = parsed(spread);
  if (!h || !Array.isArray(h.rows) || !h.rows.length) return <span className="muted">–</span>;
  const rows: [unknown, number][] = h.rows.map((r: any[]) => [r[0], Number(r[1]) || 0]);
  const top = Math.max(1, ...rows.map((r) => r[1]));
  const W = 120, H = 24, w = W / rows.length;
  const width = h.kind === "buckets" && h.hi != null && h.lo != null ? (h.hi - h.lo) / 10 : 0;
  const says = (r: [unknown, number]) => (h.kind === "buckets"
    ? `${fmt(h.lo + Number(r[0]) * width)} to ${fmt(h.lo + (Number(r[0]) + 1) * width)}: ${r[1]}`
    : `${typeof r[0] === "string" ? r[0] : JSON.stringify(r[0])}: ${r[1]}`);
  const shown = (v: unknown) => { const s = typeof v === "string" ? v : JSON.stringify(v); return s.length > 14 ? s.slice(0, 13) + "…" : s; };
  return (
    <span className="mini-hist" data-kind={h.kind}>
      <svg className="field-hist" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={label}>
        {rows.map((r, i) => (
          <rect key={i} x={i * w + 0.5} y={H - (H * r[1]) / top} width={Math.max(1, w - 1)} height={(H * r[1]) / top || 0.5}>
            <title>{says(r)}</title>
          </rect>
        ))}
      </svg>
      <span className="mini-hist-words muted small">
        {h.kind === "buckets" ? `${fmt(h.lo)} to ${fmt(h.hi)}`
          : rows.slice(0, 3).map((r) => shown(r[0])).join(" · ") + (h.distinct > 3 ? ` · ${h.distinct - 3} more` : "")}
      </span>
    </span>
  );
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
  if (to === "projection") return projectionHref(v);
  if (to === "agent") return agentHref(v);
  if (to === "goal") return goalHref(v);
  return null;
}

/** One cell, in its column's format. */
export function Cell({ v, c, most }: { v: unknown; c: ColumnDef; most: number }): ReactNode {
  if (v == null || v === "") return c.format === "bar" ? <CellBar v={null} most={most} /> : <span className="muted">–</span>;
  switch (c.format) {
    case "number": return typeof v === "number" ? `${fmt(v)}${c.unit && c.unit !== "share" ? ` ${c.unit}` : ""}` : String(v);
    case "duration": return dur(Number(v));
    case "time": return stamp(Number(v));
    case "ago": return ago(Number(v));
    case "share": return shareText(Number(v));
    case "bar": return <CellBar v={Number(v)} most={most} unit={c.unit} />;
    case "histogram": return <MiniHist spread={v} label={`${c.title || c.name}: how its values spread`} />;
    case "list": { const xs = parsed(v); return Array.isArray(xs) ? <span className="cell-list">{xs.map((x, i) => <span key={i} className="chip">{String(x)}</span>)}</span> : String(v); }
    case "link": { const to = linkTo(c.to, String(v)); return to ? <AppLink to={to}>{String(v)}</AppLink> : String(v); }
    case "chip": return <span className="chip" data-chip={String(v)}>{String(v)}</span>;
    case "rung": { const r = typeof v === "number" ? v : RUNG_NAMES.indexOf(String(v) as any); return <Rung rung={r >= 0 ? r : null} />; }
    case "code": return <code>{String(v)}</code>;
    case "json": return <code className="cell-json">{typeof v === "string" ? v : JSON.stringify(v)}</code>;
    default: return typeof v === "number" ? fmt(v) : String(v);
  }
}

/** What a click on a row, a tile, a bar or a span does (the panel's `on: {click: ...}`), and which is chosen: drawn
 *  in the accent alone (invariant 13). */
export interface Pick { pick: (r: Row) => void; picked: (r: Row) => boolean; label: string }

const pickedClass = (p: Pick | undefined, r: Row) => (p ? (p.picked(r) ? "is-pickable is-picked" : "is-pickable") : "");

/** C1: rows under columns, each in its format; rows where `emphasis` is true marked; a row clicked as `pick` says;
 *  a heading clicked sorts by its column when `onSort` is given (`sort`: COLUMN, or -COLUMN descending). */
export function TableView({ columns, rows, emphasis, caption, empty, pick, sort, onSort }: {
  columns: ColumnDef[]; rows: Row[]; emphasis?: string; caption: string; empty?: string; pick?: Pick;
  sort?: string | null; onSort?: (column: string) => void;
}) {
  if (!rows.length) return <p className="muted">{empty || "Nothing to show."}</p>;
  const most = Object.fromEntries(columns.map((c) => [c.name, Math.max(0, ...rows.map((r) => (typeof r[c.name] === "number" ? r[c.name] : 0)))]));
  const num = (c: ColumnDef) => ["number", "duration", "share"].includes(c.format || "");
  const sorted = (c: ColumnDef) => (sort === c.name ? "ascending" : sort === `-${c.name}` ? "descending" : undefined);
  return (
    <div className="table-wrap">
      <table className="general-table">
        <caption className="sr-only">{caption}</caption>
        <thead><tr>{columns.map((c) => (
          <th key={c.name} scope="col" className={num(c) ? "num" : undefined} aria-sort={onSort ? sorted(c) ?? "none" : undefined}>
            {onSort ? <button type="button" className="ghost th-sort" onClick={() => onSort(c.name)}
              title={`Sort by ${c.title ?? c.name}`}>{c.title ?? c.name}{sorted(c) === "ascending" ? " ↑" : sorted(c) === "descending" ? " ↓" : ""}</button>
              : c.title ?? c.name}
          </th>
        ))}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className={[emphasis && r[emphasis] ? "row-emphasis" : "", pickedClass(pick, r)].filter(Boolean).join(" ") || undefined}
              data-row={String(r[columns[0]?.name] ?? i)} aria-selected={pick ? pick.picked(r) : undefined}
              onClick={pick ? (e) => { if (!(e.target as HTMLElement).closest("a, button")) pick.pick(r); } : undefined}
              title={pick?.label}>
              {columns.map((c, j) => (
                <td key={c.name} className={num(c) ? "num" : undefined} data-col={c.name}>
                  <Cell v={r[c.name]} c={c} most={most[c.name]} />
                  {j === 0 && emphasis && r[emphasis] ? <span className="chip row-mark" data-key-mark>key</span> : null}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A number as the format says. */
const said = (v: unknown, format?: string, unit?: string): string => (v == null ? "–" : typeof v !== "number" ? String(v)
  : format === "duration" ? dur(v) : format === "share" ? shareText(v) : format === "ago" ? ago(v) : `${fmt(v)}${unit ? ` ${unit}` : ""}`);

/** C2: a tile a row, its number large, its words under it, a link to its list. */
export function StatTiles({ rows, value, label, unit, format, href, pick }: {
  rows: Row[]; value: string; label?: string; unit?: string; format?: string; href?: string; pick?: Pick;
}) {
  return (
    <div className="panel-stats general-stats" data-count={rows.length}>
      {rows.map((r, i) => {
        const body = (
          <>
            <div className="panel-stat-num">{said(r[value], format, unit)}</div>
            {label && <div className="panel-stat-name"><span>{String(r[label] ?? "")}</span></div>}
          </>
        );
        if (pick) return (
          <button type="button" className={`panel-stat plain ${pickedClass(pick, r)}`} key={i} aria-pressed={pick.picked(r)}
            title={pick.label} onClick={() => pick.pick(r)}>{body}</button>
        );
        return <div className="panel-stat" key={i}>{href && r[href] ? <AppLink className="plain" to={String(r[href])}>{body}</AppLink> : body}</div>;
      })}
    </div>
  );
}

/** C4: a bar a row; a `range` drawn solid to its first column and lighter to its second (the median, the 90th
 *  percentile), the numbers said beside it, a hovered bar saying `hover`. */
export function BarsView({ rows, category, value, range, format, columns, hover, pick }: {
  rows: Row[]; category: string; value?: string; range?: [string, string]; format?: string; columns?: string[]; hover?: string;
  pick?: Pick;
}) {
  const hi = range ? range[1] : value || "";
  const top = Math.max(1, ...rows.map((r) => Number(r[hi]) || 0));
  const at = (x: number) => `${Math.min(100, (100 * x) / top)}%`;
  const beside = columns || (range ? [...range] : value ? [value] : []);
  const say = (k: string, v: unknown) => (typeof v === "number" && ["count", "stays", "n"].includes(k) ? fmt(v) : said(v, format));
  return (
    <table className="stays" aria-label={category}>
      <thead><tr><th>{category}</th><th />{beside.map((c) => <th key={c} className="num">{c}</th>)}</tr></thead>
      <tbody>
        {rows.map((r, i) => {
          const words = hover ? filledIn(hover, r, say) : `${r[category]}: ${say(hi, r[hi])}`;
          return (
            <tr key={i} data-state={String(r[category])} className={pickedClass(pick, r) || undefined}
              aria-selected={pick ? pick.picked(r) : undefined} onClick={pick ? () => pick.pick(r) : undefined} title={pick?.label}>
              <th scope="row">{String(r[category])}</th>
              <td className="stays-bar">
                <span className="stay-bar" title={words} aria-label={words}>
                  {range && r[range[1]] != null && <span className="stay-p90" style={{ width: at(Number(r[range[1]])) }} />}
                  {(range ? r[range[0]] : r[value || ""]) != null && <span className="stay-p50" style={{ width: at(Number(range ? r[range[0]] : r[value || ""])) }} />}
                </span>
              </td>
              {beside.map((c) => <td key={c} className="num">{say(c, r[c])}</td>)}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

const COLOURS = ["var(--c1, #3b6fd4)", "var(--c2, #d4823b)", "var(--c3, #3ba86b)", "var(--c4, #a03bd4)", "var(--c5, #d43b5c)",
  "var(--c6, #2a9db0)", "var(--c7, #8a8a2a)", "var(--c8, #b04a8a)"];

/** C5: spans of time, a row each (its end null: still open, drawn to now), in lanes or one band, coloured by a column,
 *  each hovered saying what it is, from when and for how long; the time spent by colour under them. */
export function SpansView({ rows, start, end, label, lane, colour, hover, now, pick, onBrush, hovered, onHover }: {
  rows: Row[]; start: string; end: string; label?: string; lane?: string; colour?: string; hover?: string; now: number;
  /** a click on a span (else it says what it is beneath) */
  pick?: Pick;
  /** a drag across the band: the times it went from and to (B4) */
  onBrush?: (from: number, to: number) => void;
  /** the time hovered on the dashboard's shared axis, drawn as a line (B5), and the time hovered here */
  hovered?: number | null;
  onHover?: (t: number | null) => void;
}) {
  const [on, setOn] = useState<number | null>(null);
  const [drag, setDrag] = useState<{ a: number; b: number; box: DOMRect } | null>(null);
  const spans = rows.filter((r) => r[start] != null).map((r) => ({ r, from: Number(r[start]), to: r[end] != null ? Number(r[end]) : now }));
  if (!spans.length) return null;
  const t0 = Math.min(...spans.map((s) => s.from)), t1 = Math.max(t0 + 1, ...spans.map((s) => s.to)), whole = t1 - t0;
  const timeAt = (x: number, box: DOMRect) => t0 + whole * Math.max(0, Math.min(1, (x - box.left) / (box.width || 1)));
  const pct = (t: number) => `${(100 * (t - t0)) / whole}%`;
  const band = (onBrush || onHover) ? {
    onMouseDown: onBrush ? (e: MouseEvent<HTMLDivElement>) => {
      const box = e.currentTarget.getBoundingClientRect();
      setDrag({ a: e.clientX, b: e.clientX, box });
    } : undefined,
    onMouseMove: (e: MouseEvent<HTMLDivElement>) => {
      const box = e.currentTarget.getBoundingClientRect();
      if (drag) setDrag({ ...drag, b: e.clientX });
      onHover?.(timeAt(e.clientX, box));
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
  const by = colour || label || "";
  const keys = [...new Set(spans.map((s) => String(s.r[by] ?? "")))];
  const col = (s: (typeof spans)[number]) => COLOURS[keys.indexOf(String(s.r[by] ?? "")) % COLOURS.length];
  const lanes = lane ? [...new Set(spans.map((s) => String(s.r[lane] ?? "")))] : [""];
  const says = (s: (typeof spans)[number]) => `${label ? s.r[label] : ""}: from ${stamp(s.from)} for ${dur(s.to - s.from)}`
    + `${s.r[end] == null ? " so far" : ""}${hover ? `, ${filledIn(hover, s.r, (_k, v) => String(v ?? ""))}` : ""}`;
  const spent = Object.fromEntries(keys.map((k) => [k, spans.filter((s) => String(s.r[by] ?? "") === k).reduce((a, s) => a + s.to - s.from, 0)]));
  return (
    <div className="item-timeline general-spans">
      {lanes.map((l) => (
        <div key={l} className="spans-lane">
          {lane && <div className="spans-lane-name small">{l}</div>}
          <div className="item-timeline-band" role="img" aria-label={`Spans over time: ${spans.map((s) => s.r[label || by]).join(", ")}`}
            data-brush={onBrush ? "" : undefined} {...band}>
            {spans.map((s, i) => (lane && String(s.r[lane] ?? "") !== l ? null : (
              <span key={i} className={`item-timeline-span${on === i ? " on" : ""} ${pickedClass(pick, s.r)}`} data-state={String(s.r[by] ?? "")} title={says(s)}
                onClick={() => (pick ? pick.pick(s.r) : setOn(on === i ? null : i))}
                style={{ left: `${(100 * (s.from - t0)) / whole}%`, width: `${Math.max(0.3, (100 * (s.to - s.from)) / whole)}%`, background: col(s) }} />
            )))}
            {hovered != null && hovered >= t0 && hovered <= t1 && <span className="spans-crosshair" data-crosshair style={{ left: pct(hovered) }} />}
            {drag && Math.abs(drag.b - drag.a) > 4 && (
              <span className="spans-brush" data-brushing style={{ left: pct(timeAt(Math.min(drag.a, drag.b), drag.box)),
                width: `${(100 * Math.abs(drag.b - drag.a)) / (drag.box.width || 1)}%` }} />
            )}
          </div>
        </div>
      ))}
      <div className="item-timeline-axis muted small"><span>{stamp(t0)}</span><span>{stamp(t1)}</span></div>
      {on != null && spans[on] && <p className="item-timeline-said small" data-testid="state-said"><span className="item-swatch" style={{ background: col(spans[on]) }} />{says(spans[on])}</p>}
      <table className="item-timeline-spent" aria-label="Time in each">
        <tbody>
          {keys.map((k, i) => (
            <tr key={k} data-state={k}>
              <th scope="row"><span className="item-swatch" style={{ background: COLOURS[i % COLOURS.length] }} />{k}</th>
              <td className="num">{dur(spent[k])}</td>
              <td className="num muted">{Math.round((100 * spent[k]) / whole)}%</td>
              <td className="num muted">{spans.filter((s) => String(s.r[by] ?? "") === k).length}×</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** C8: a text as its format draws it (Markdown, YAML, JSON, code), or a row as its fields; folded when asked. */
export function DocumentView({ text, row, format, fold }: { text?: unknown; row?: Row; format?: string; fold?: string }) {
  let body: ReactNode;
  if (format === "fields") body = (
    <dl className="dl general-fields">
      {Object.entries(row || {}).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v == null ? "–" : typeof v === "object" ? JSON.stringify(v) : String(v)}</dd></div>)}
    </dl>
  );
  else if (format === "markdown") body = <Markdown source={String(text ?? "")} />;
  else body = <Code code={format === "json" && typeof text !== "string" ? JSON.stringify(text, null, 2) : String(text ?? "")} lang={format === "code" ? undefined : format} />;
  return fold ? <Fold summary={fold} className="general-doc">{body}</Fold> : <div className="general-doc">{body}</div>;
}
