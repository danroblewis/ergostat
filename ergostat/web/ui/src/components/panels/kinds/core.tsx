import { lazy, Suspense, useMemo, type ReactNode } from "react";
import { dur } from "../../../lib/format";
import type { Panel } from "../../../lib/query";
import { Chart } from "../../charts/Chart";
import { lineInk } from "../../charts/inks";
import { PanelFrame } from "../../charts/PanelView";
import { Plot } from "../../charts/Plot";
import { Loading } from "../../ui";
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

function CycleTimeBody({ def, every, refreshKey }: PanelBodyProps) {
  const flow = usePanelApi<any>("items-flow", paramsOf(def, "projection", "points"), every, refreshKey);
  const d = flow.data;
  const since = flow.data?.since, until = flow.data?.until;
  const options = useMemo(() => ({                      // dots over the window, however few finished in it
    series: [{}, { label: "took", stroke: () => lineInk(0).stroke, fill: () => lineInk(0).stroke, paths: () => null,   // ink dots
      points: { show: true, size: 5 } }],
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

/** Every kind of panel, by its name in `dashboards:`. */
export const CORE: Record<string, PanelKind> = {
  diagram: { label: "Diagram (a model query, drawn)", needs: "query", Frame: ({ def, tools }) => (
    <Suspense fallback={<PanelFrame panel={asQueryPanel(def)} tools={tools} className="panel-form-diagram"><Loading /></PanelFrame>}>
      <DiagramPanel def={def} tools={tools} />
    </Suspense>) },
  chart: { label: "Chart of stocks (levels, as steps) and flows (rates), each its own plot", Body: ChartBody },
  "cycle-time": { label: "A projection's cycle time", needs: "projection", Body: CycleTimeBody },
};
