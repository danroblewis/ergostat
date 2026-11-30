import { lazy, Suspense, useMemo, type ReactNode } from "react";
import { fmt, stamp } from "../../lib/format";
import { FAMILY, mismatch, withDefaults } from "../../lib/forms";
import { named, normalizeForm, recent, type Panel, type Result } from "../../lib/query";
import { BUILDS, FormView, merged, parseUnit } from "./forms";

const GraphForm = lazy(() => import("./forms/GraphForm"));   // only when a panel draws a graph: it brings ELK
import { InkKey, Plot, valueText, type PlotSeries } from "./Plot";

/* One panel, on any page: its head (title, note, and the tools a page puts there) and its body as its form draws the
   answer. Every chart family of lib/forms.ts is drawn: line, bar, stat and table on uPlot and the page's own table
   where they can be; the rest (scatter, phase portrait, histogram, box, heatmap, candlestick, Bode, Nyquist,
   pole-zero, graph, and the line and bar options uPlot does not draw) by the families ported from the 2026-11-22 page
   (charts/forms/). A family that does not take the answer's shape says what it needs and how to ask for it. */

/** Whether uPlot draws this line or bar as asked (the families' canvas draws the rest). */
function plainTime(form: string, o: Record<string, any>, results: Result[]): boolean {
  if (results.some((r) => (r.shape && r.shape !== "series") || (r.x?.type && r.x.type !== "time"))) return false;
  if (form === "line") return (o.style == null || o.style === "linear" || o.style === "step-after") && o.fill !== "gradient" && o.stack !== "percent"
    && (o.nulls == null || o.nulls === "gap") && (o.points == null || o.points === "auto") && o.width == null;
  return (o.orientation == null || o.orientation === "vertical") && (o.sort == null || o.sort === "none") && o.values !== "on"
    && o.stack !== "percent" && o.grouping !== "overlaid";
}

const last = (v: (number | null)[]) => { for (let i = v.length - 1; i >= 0; i--) if (v[i] != null) return v[i]; return null; };
const most = (v: (number | null)[]) => v.reduce<number | null>((m, x) => (x != null && (m == null || x > m) ? x : m), null);

interface Props {
  panel: Panel;
  /** its queries' answers (``usePanelResults``), undefined until the first comes */
  results: Result[] | undefined;
  loading?: boolean;
  /** the request's own failure (each query's is in its result) */
  error?: Error | null;
  /** drawn in the panel's head, after its title: a dashboard's edit buttons, say */
  tools?: ReactNode;
}

/** The series of every result on one time axis (the first that has times): what a plot over time draws. */
function onTime(results: Result[]): { times: number[]; series: PlotSeries[] } {
  const base = results.find((r) => r.times?.length)?.times || [];
  const series: PlotSeries[] = [];
  for (const r of results) for (const s of r.series || []) {
    if (!r.times || r.times === base || r.times.length === base.length) { series.push({ label: s.name || r.id, values: s.values }); continue; }
    const at = new Map(r.times.map((t, i) => [t, s.values[i]]));
    series.push({ label: s.name || r.id, values: base.map((t) => at.get(t) ?? null) });
  }
  return { times: base, series };
}

export function PanelView({ panel, results, loading, error, tools }: Props) {
  const { form, options } = normalizeForm(panel);
  const d = panel.display || {};
  const unit: string = d.unit ?? results?.find((r) => r.unit)?.unit ?? "";
  const got = results ? named(panel, results) : undefined;
  const errors = (got || []).filter((r) => r.error);
  const fine = (got || []).filter((r) => !r.error);

  const family = FAMILY[form];
  const why = got && fine.length ? mismatch(family, fine) : null;
  const drawn = useMemo(() => (fine.length && BUILDS[form] ? merged(fine, panel.queries || [], form) : null), [results, form]); // eslint-disable-line react-hooks/exhaustive-deps
  const said = !why && fine.length && family?.check ? family.check(form === "graph" || !drawn ? fine[0] : (drawn as any)) : "";

  let body: ReactNode;
  if (!got) body = <p className="muted">{loading ? "Loading…" : "No answer yet."}</p>;
  else if (!fine.length && errors.length) body = null;
  else if (why || said) body = <p className="note panel-mismatch" data-testid="panel-mismatch">{why || said}</p>;
  else if (form === "graph") body = fine[0]?.nodes?.id?.length ? <Suspense fallback={<p className="muted">Loading…</p>}><GraphForm result={fine[0]} label={`Graph: ${panel.title || "Untitled"}`} /></Suspense>
    : <p className="muted">Nothing recorded for this query.</p>;
  else if (drawn && !((form === "line" || form === "bar") && plainTime(form, options, fine))) {
    const any = drawn.series.some((x: any) => (x.close || x.values || []).some((v: any) => v != null)) || !!drawn.frequency?.hz?.length
      || !!(drawn.poles?.length || drawn.zeros?.length) || !!drawn.over_time;
    body = !any ? <p className="muted">Nothing recorded in this window.</p> : (
      <FormView form={form} label={`${family?.label || form}: ${panel.title || "Untitled"}`} build={BUILDS[form]} result={drawn}
        opts={{ options: withDefaults(family, options), unit: parseUnit(unit), config: { display: panel.display, queries: panel.queries } }} />
    );
  }
  else if (form === "line" || (form === "bar" && !fine.some((r) => r.shape && r.shape !== "series"))) {
    const { times, series } = onTime(fine);
    const legendValues: string[] = d.legend_values || ["last"];
    body = !times.length || !series.length ? <p className="muted">Nothing recorded in this window.</p> : (
      <div className="panel-plot-col">
        <Plot times={times} series={series} kind={form === "bar" ? "bar" : "line"} fill={options.fill === "area"}
          stacked={options.stack === "stacked"} step={options.style === "step-after"} unit={unit} yMin={d.y?.min}
          brush={panel.brush} share={panel.share ? `plot:${panel.id}` : undefined} />
        {(series.length > 1 || d.legend) && (
          <ul className="dash-legend" style={{ display: "flex", flexWrap: "wrap", gap: "0 1em", listStyle: "none", margin: 0, padding: 0, fontSize: "var(--text-sm)" }}>
            {series.map((s, i) => (
              <li key={i}>
                <InkKey n={i} count={series.length} band={form === "bar" || options.stack === "stacked"} /> {s.label}{" "}
                <span className="muted">{legendValues.map((w) => `${w} ${valueText(w === "max" ? most(s.values) : last(s.values), unit)}`).join(", ")}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    );
  } else if (form === "stat") {
    const { series } = onTime(fine);
    body = (
      <div className="panel-stats" data-count={series.length}>
        {series.map((s, i) => {
          const values = d.recent ? recent(s.values, d.recent) : s.values;
          const v = d.whole ? fineWhole(s.values) : last(values);
          return (
            <div className="panel-stat" key={i}>
              {series.length > 1 && <div className="panel-stat-name"><span>{s.label}</span></div>}
              <div className="panel-stat-num">{v == null ? "–" : d.decimals != null && unit !== "s" ? `${v.toFixed(d.decimals)}${unit ? (unit.startsWith("/") ? "" : " ") + unit : ""}` : valueText(v, unit)}</div>
            </div>
          );
        })}
        {!series.length && <p className="muted">Nothing recorded in this window.</p>}
      </div>
    );
  } else if (form === "table") body = <ResultTable results={fine} unit={unit} />;
  else body = <p className="note">The {form} plot is not drawn on this page yet.</p>;

  // a table of a few rows as tall as its rows (a fixed height cut rows 6 to 10 with no word of it); many still scroll
  const rowsOf = (fine.find((r) => Array.isArray(r.rows))?.rows || []).length;
  const fits = form === "table" && (panel as any).fit == null && !panel.tall && rowsOf > 0 && rowsOf <= TABLE_FITS;
  return (
    <PanelFrame panel={fits ? { ...panel, fit: true } as Panel : panel} tools={tools} className={`panel-form-${form}`}>
      {error && <p className="note lvl-error" role="alert" style={{ margin: 0, fontSize: "var(--text-sm)" }}>{error.message}</p>}
      {errors.map((r) => <p key={r.id} className="note lvl-error" role="alert" style={{ margin: 0, fontSize: "var(--text-sm)" }}>{r.error}</p>)}
      {body}
    </PanelFrame>
  );
}

/** Words with links in them: `[words](/path)` a link to an address ergostat wrote (a reading's, like a projection's
 *  `process map`), the rest as written. A template's own words, filled from its answer (lib/says.ts). */
export function withLinks(text: string): ReactNode {
  const out: ReactNode[] = [];
  const re = /\[([^\]]+)\]\((\/[^)\s]*)\)/g;
  let at = 0;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    if (m.index > at) out.push(text.slice(at, m.index));
    out.push(<a key={m.index} href={m[2]}>{m[1]}</a>);
    at = m.index + m[0].length;
  }
  if (!out.length) return text;
  if (at < text.length) out.push(text.slice(at));
  return <>{out}</>;
}

/** A panel's frame, whatever it draws: its size, its head (title, note, the tools a page puts there) and its body. */
export function PanelFrame({ panel, tools, className, children, says }: { panel: Panel; tools?: ReactNode; className?: string; children: ReactNode;
  /** its words filled from its answer (`says:`): said in its note's place */
  says?: string | null }) {
  return (
    <article className={`panel panel-${panel.size || "m"}${className ? ` ${className}` : ""}${panel.tall ? " panel-tall" : ""}${(panel as any).fit ? " panel-fit" : ""}`} data-panel={panel.id} aria-label={panel.title}>
      <header className="panel-head">
        <div className="panel-names">
          {panel.title && <h3 className="panel-title" title={panel.title}>{panel.title}</h3>}
          {says ? <p className="panel-note panel-says" data-says title={panel.note || undefined}>{withLinks(says)}</p>
            : panel.note && <p className="panel-note">{panel.note}</p>}
        </div>
        {tools}
      </header>
      <div className="panel-body">{children}</div>
    </article>
  );
}

/** A number over the whole window: the median of the values read (a whole-window stat). */
function fineWhole(values: (number | null)[]): number | null {
  const v = values.filter((x): x is number => x != null).sort((a, b) => a - b);
  return v.length ? v[Math.floor(v.length / 2)] : null;
}

/** The most rows a table panel grows to show whole (more: it keeps its height and scrolls). */
const TABLE_FITS = 30;

/** A result's columns: a table's typed columns, in order (SQL's shape: "table"), else its names then measures. */
const columnsOf = (r: Result): string[] | undefined =>
  r.columns ? r.columns.map((c) => c.name) : (Array.isArray(r.dims) || Array.isArray(r.measures)
    ? [...(r.dims || []), ...(r.measures || [])].map((c: { name: string }) => c.name) : undefined);

/** A table: a result's own columns and rows when it has them (SQL), else each series' last, least and most. */
function ResultTable({ results, unit }: { results: Result[]; unit: string }) {
  const found = results.find((r) => Array.isArray(r.rows) && columnsOf(r));
  const grid = found && { ...found, columns: columnsOf(found) };
  if (grid) return (
    <div className="panel-table">
      <table>
        <thead><tr>{grid.columns!.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>{grid.rows!.map((row, i) => <tr key={i}>{row.map((x, j) => <td key={j}>{typeof x === "number"
          ? (found.columns?.[j] as { type?: string } | undefined)?.type === "time" ? stamp(x) : fmt(x) : String(x ?? "")}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
  const { series } = onTime(results);
  return (
    <div className="panel-table">
      <table>
        <thead><tr><th>Series</th><th>Last</th><th>Min</th><th>Max</th></tr></thead>
        <tbody>
          {series.map((s, i) => {
            const v = s.values.filter((x): x is number => x != null);
            return (
              <tr key={i}>
                <td className="panel-table-name">{s.label}</td>
                <td>{valueText(last(s.values), unit)}</td>
                <td>{valueText(v.length ? Math.min(...v) : null, unit)}</td>
                <td>{valueText(v.length ? Math.max(...v) : null, unit)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
