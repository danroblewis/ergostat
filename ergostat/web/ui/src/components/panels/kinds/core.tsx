import { lazy, Suspense, useMemo, type ReactNode } from "react";
import { charted, presetOf, usePresets } from "../../../lib/presets";
import { dur } from "../../../lib/format";
import type { Panel } from "../../../lib/query";
import { Chart } from "../../charts/Chart";
import { ProjectionStates } from "../../charts/ProjectionStates";
import { PanelFrame } from "../../charts/PanelView";
import { Plot } from "../../charts/Plot";
import { QueryPanel } from "../../charts/QueryPanel";
import { useDetail } from "../../Detail";
import { GoalDetail } from "../../GoalDetail";
import { ALL_COLUMNS, PANEL_COLUMNS, GoalsTable } from "../../GoalsTable";
import type { GoalColumn } from "../../goals";
import { ItemsTable } from "../../items";
import { Markdown } from "../../Markdown";
import { Async, Loading } from "../../ui";
import { ancillaryMark, scopedBy } from "../../../lib/scoped";
import { useDashboards } from "../../../state/dashboards";
import { useScope, varsFor } from "../../../state/variables";
import type { PanelBodyProps, PanelDef, PanelKind } from "../types";
import { usePanelApi } from "../usePanelApi";

/* Each kind of panel a dashboard may hold, by the name the model's `dashboards:` uses (spec/dashboards.py KINDS), each
   asking its own endpoint with exactly the parameters the panel declares. */

const DiagramPanel = lazy(() => import("../../diagram/DiagramPanel"));   // only when a dashboard has one: it brings ELK

/** The parameters a panel sends its endpoint: all but its words, its size and the page's own id. */
export function paramsOf(def: PanelDef, ...keys: string[]): Record<string, unknown> {
  return Object.fromEntries(keys.filter((k) => def[k] != null).map((k) => [k, def[k]]));
}
const listOf = (v: unknown): string[] | null =>
  Array.isArray(v) ? v.map(String) : typeof v === "string" && v ? v.split(",").map((x) => x.trim()).filter(Boolean) : null;

/** A query panel's declaration as the query engine's own Panel (lib/query.ts). */
export const asQueryPanel = (def: PanelDef): Panel => ({
  id: def.id || "", title: def.title || "", note: def.note, size: def.size, tall: def.tall, fit: def.fit, form: def.form || "line",
  queries: def.queries || [], display: def.display, options: def.options, layout: def.layout,
  brush: def.on?.drag === "window", share: def.axis === "share",
});

/** A chart of queries: an entry naming a preset written out (lib/presets.ts `charted`), its title, chart family and
 *  options the preset's unless the panel says its own. */
function QueryFrame({ def, every, refreshKey, tools }: PanelBodyProps & { tools?: ReactNode }) {
  const presets = usePresets();
  const named = (def.queries || []).some((q: any) => q?.preset != null);
  const preset = named ? presetOf(def.queries, presets) : undefined;
  const { bound } = useScope();
  const panel = useMemo(() => {
    const p = asQueryPanel(def);
    const withVars = (qs: Panel["queries"]) => qs.map((q) => {           // the dashboard's variables each names
      const vars = varsFor(q.text, q.source, bound);
      return vars ? { ...q, vars } : q;
    });
    if (!named || !presets) return { ...p, queries: withVars(p.queries) };
    return { ...p, title: def.title ?? preset?.title ?? "", note: def.note ?? preset?.note, form: def.form || preset?.form || "line",
      options: { ...(preset?.options || {}), ...(def.options || {}) }, queries: withVars(charted(p.queries, presets)) };
  }, [def, presets, bound]); // eslint-disable-line react-hooks/exhaustive-deps
  if (named && !presets) return <PanelFrame panel={asQueryPanel(def)} tools={tools}><Loading /></PanelFrame>;
  return <QueryPanel panel={panel} every={every} refreshKey={refreshKey} tools={tools} />;
}

function NoteBody({ def }: PanelBodyProps) {
  return <div className="panel-text"><Markdown source={String(def.text || "")} /></div>;
}

/** The columns a goals panel shows: `columns` names them (or `all`), else the panel's few. */
export function goalColumns(v: unknown): GoalColumn[] {
  const asked = listOf(v);
  if (!asked) return PANEL_COLUMNS;
  if (asked.includes("all")) return ALL_COLUMNS;
  const known = ALL_COLUMNS.filter((c) => asked.includes(c));
  return known.length ? known : PANEL_COLUMNS;
}

/** Goals: each goal's row. `columns` (names, or `all`); `system`: the goals that system contains, an ancillary one
 *  greyer; a page may hand it `onOpen` (a click on a goal: else its detail opens beside the page) and `selected` (the
 *  goal shown as chosen). */
function GoalsBody({ def, every, refreshKey }: PanelBodyProps) {
  const loops = usePanelApi<Record<string, any>>("loops", { perf: 1 }, every, refreshKey);
  const s = scopedBy(useDashboards().table, def.system);
  const asked = listOf(def.goals);
  const detail = useDetail();
  const open = typeof def.onOpen === "function" ? def.onOpen as (name: string) => void
    : (name: string) => detail.open(`goal:${name}`, <GoalDetail key={name} name={name} />);
  return (
    <div className="panel-table">
      <Async state={loops}>
        {(data) => <GoalsTable loops={data} columns={goalColumns(def.columns)} caption={def.title || "Goals"}
          only={s ? Object.keys(data).filter((g) => s.has("goals", g) && (!asked || asked.includes(g))) : asked}
          mark={(g) => ancillaryMark(s, "goals", g)} label={s ? (g) => s.label("goals", g) : undefined} selected={def.selected ?? null} onOpen={open} />}
      </Async>
    </div>
  );
}

/** A level held between readings: each gap after a reading filled with that reading (a stock is what it was last read
 *  as until it is read again), so a sparse series draws as steps, never as scattered points. */
export function held(values: (number | null)[]): (number | null)[] {
  let at: number | null = null;
  return values.map((v) => (v != null ? (at = v) : at));
}

const unitOf = (s: any) => (s.per ? `${s.unit && s.unit !== "1" ? s.unit : ""}/${s.per === "hour" ? "h" : s.per}` : s.unit && s.unit !== "1" ? s.unit : "");

/** A chart of stocks and flows: `refs`, or with none a system's (`system`: the stocks and flows spec/scope.py says it
 *  contains, at most 8; `parts`: its stocks alone, or its flows alone). Levels and rates are never one chart: the
 *  stocks (and auxiliaries) are drawn as steps, each held between its readings; the flows as lines of their rate;
 *  each its own plot, headed with what it plots and its unit, when both are asked. */
function ChartBody({ def, every, refreshKey }: PanelBodyProps) {
  const own = listOf(def.refs);
  const sc = usePanelApi<any>(!own && typeof def.system === "string" ? "scope" : null, {}, null);
  const parts = sc.data?.systems?.[def.system]?.contains;
  const want = (p: string) => !def.parts || def.parts === p;
  const refs = own || (parts ? [...(want("stocks") ? parts.stocks || [] : []).map((r: any) => `stock.${r.name}`),
    ...(want("flows") ? parts.flows || [] : []).map((r: any) => `flow.${r.name}`)].slice(0, 8) : null);
  const got = usePanelApi<any>(refs?.length ? "series" : null, { ...paramsOf(def, "points", "replay", "fan"), refs }, every, refreshKey);
  const d = got.data;
  const what = def.parts === "stocks" ? "stocks" : def.parts === "flows" ? "flows" : "stocks or flows";
  if (refs && !refs.length) return <p className="muted">{def.system || "The top level"} has no {what} of its own.</p>;
  if (!d) return got.error ? <p className="note lvl-error">{got.error.message}</p> : <Loading />;
  const all: any[] = d.series || [];
  if (!all.length) return <p className="muted">Nothing of these in the model: {refs?.join(", ")}.</p>;
  if (!all.some((s) => s.values.some((v: number | null) => v != null))) return <p className="muted">No readings of these in the window.</p>;
  const groups = [
    { key: "levels", words: "Levels (stocks), held between readings", of: all.filter((s) => s.kind !== "flow"), step: true },
    { key: "rates", words: "Rates (flows)", of: all.filter((s) => s.kind === "flow"), step: false },
  ].filter((g) => g.of.length);
  return (
    <div className="panel-plot-col chart-groups">
      {groups.map((g) => {
        const units = new Set(g.of.map(unitOf));
        const unit = units.size === 1 ? [...units][0] : "";
        const series = g.of.map((s) => ({ label: `${s.name}${units.size > 1 && unitOf(s) ? ` (${unitOf(s)})` : ""}`, values: g.step ? held(s.values) : s.values }));
        return (
          <div key={g.key} className="chart-group" data-plots={g.key} data-step={g.step ? "1" : undefined}>
            {groups.length > 1 && <p className="chart-group-head muted small">{g.words}{unit ? `, in ${unit}` : ""}</p>}
            <Plot times={d.times} series={series} kind="line" step={g.step} unit={unit} yMin={0} legend={series.length > 1} />
          </div>
        );
      })}
    </div>
  );
}

function ItemsBody({ def, every, refreshKey }: PanelBodyProps) {
  const got = usePanelApi<any>("items", { shown: 1, n: 25, ...paramsOf(def, "projection", "state", "where", "moved", "moved_since", "moved_until", "through", "followed", "search", "n") }, every, refreshKey);
  return (
    <div className="panel-table">
      <Async state={got}>
        {(d) => {
          const k = (d.projections || []).find((x: any) => x.name === def.projection);
          const its = (d.items || []).filter((i: any) => !def.projection || i.projection === def.projection);
          return its.length ? <ItemsTable items={its} show={k?.show || []} caption={def.title || `${def.projection} items`} />
            : <p className="muted">No items{def.state ? ` in ${def.state}` : ""}.</p>;
        }}
      </Async>
    </div>
  );
}

function StatesBody({ def, every, refreshKey }: PanelBodyProps) {
  const flow = usePanelApi<any>("items-flow", paramsOf(def, "projection", "points"), every, refreshKey);
  const fp = usePanelApi<any>(def.projection ? `projections/${encodeURIComponent(def.projection)}` : null, {}, every, refreshKey);
  return <ProjectionStates flow={flow.data} fp={fp.data} all={false} />;
}

function CycleTimeBody({ def, every, refreshKey }: PanelBodyProps) {
  const flow = usePanelApi<any>("items-flow", paramsOf(def, "projection", "points"), every, refreshKey);
  const d = flow.data;
  const since = flow.data?.since, until = flow.data?.until;
  const options = useMemo(() => ({                      // dots over the window, however few finished in it
    series: [{}, { label: "took", stroke: "#3b6fd4", fill: "#3b6fd4", paths: () => null, points: { show: true, size: 5 } }],
    scales: since != null && until != null ? { x: { time: true, range: () => [since, until] as [number, number] } } : {},
    axes: [{}, { size: 56, values: (_u: unknown, vs: number[]) => vs.map((v) => dur(v)) }],
  }), [since, until]);
  if (!d) return flow.error ? <p className="note lvl-error">{flow.error.message}</p> : <Loading />;
  if (!d.finished?.length) return <p className="muted">No {def.projection} finished in the window.</p>;
  return (
    <div>
      <Chart times={d.finished.map((f: any) => f.time)} series={[{ label: "took", values: d.finished.map((f: any) => f.took) }]}
        height={160} options={options as any} />
      <p className="muted small">{d.finished_total} finished{d.median != null ? `; the median took ${dur(d.median)}` : ""}.</p>
    </div>
  );
}

function NotDrawn({ def }: PanelBodyProps) {
  return <p className="note">A {def.panel} panel is not drawn on this page yet; its answer is at /api/dashboard.</p>;
}

/** Every kind of panel, by its name in `dashboards:`. */
export const CORE: Record<string, PanelKind> = {
  query: { label: "Query (PromQL or SQL)", needs: "queries", Frame: QueryFrame },
  diagram: { label: "Diagram (a model query, drawn)", needs: "query", Frame: ({ def, tools }) => (
    <Suspense fallback={<PanelFrame panel={asQueryPanel(def)} tools={tools} className="panel-form-diagram"><Loading /></PanelFrame>}>
      <DiagramPanel def={def} tools={tools} />
    </Suspense>) },
  note: { label: "Note", needs: "text", Body: NoteBody },
  goals: { label: "Goals", Body: GoalsBody },
  chart: { label: "Chart of stocks (levels, as steps) and flows (rates), each its own plot", Body: ChartBody },
  items: { label: "Items", needs: "projection", Body: ItemsBody },
  states: { label: "A projection's states over time", needs: "projection", Body: StatesBody },
  "cycle-time": { label: "A projection's cycle time", needs: "projection", Body: CycleTimeBody },
  scope: { label: "A goal's scope", needs: "goal", Body: NotDrawn },
  "items-graph": { label: "Items graph", Body: NotDrawn },
  timeline: { label: "Timeline", Body: NotDrawn },
};
