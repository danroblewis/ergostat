import { useCallback, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { PanelFrame } from "../../charts/PanelView";
import { GRAPH_EVERY, graphParams, viewOf, type AddressView } from "../../diagram/address";
import { usePartPanels } from "../../diagram/PartDetail";
import { AppLink } from "../../ui";
import { ago } from "../../../lib/format";
import { projectionHref } from "../../../lib/hrefs";
import { usePanelAnswer } from "../shared";
import { Attention, ControlLoops, FeedbackLoops, feedbackCount, Legend, LEGEND_TYPE, QuietSystems, type AttentionPart } from "../../Attention";
import { useDetail } from "../../Detail";
import { GoalDetail, GoalStuck } from "../../GoalDetail";
import { GoalControl, GoalParts, GoalRunbook } from "../../GoalParts";
import { Async } from "../../ui";
import { scopedBy } from "../../../lib/scoped";
import { projectionsOfId } from "../../../lib/routes";
import { useDashboards } from "../../../state/dashboards";
import { useStatus } from "../../../state/status";
import type { PanelBodyProps, PanelKind } from "../types";
import { usePanelApi } from "../usePanelApi";
import { asQueryPanel, paramsOf } from "./core";

/* The attention group's kinds of panel (each also declared in ergostat/spec/dashboards.py, its attention block): what
   asks for the owner, how to read a drawing, the loops a view draws, the quiet systems, and one goal's runbook, parts
   and control loop. A goal named in any of them opens its detail beside the page, as the goals panel's rows do.
   The lists beside a diagram (legend, feedback-loops, control-loops, diagram-projections) say with `views:` which
   of the address's views they are drawn for (EditableDashboard) and then read the diagram the address names; the
   legend with no `view` is the address's view's. */

const listOf = (v: unknown): string[] | null =>
  Array.isArray(v) ? v.map(String) : typeof v === "string" && v ? v.split(",").map((x) => x.trim()).filter(Boolean) : null;

function useOpenGoal() {
  const detail = useDetail();
  return useCallback((name: string) => detail.open(`goal:${name}`, <GoalDetail key={name} name={name} />), [detail]);
}

/** /api/status's attention, as the app already asks it every 5 s (state/status.tsx): never asked twice. `system`:
 *  what is about a part that system contains (its goals, its agents, its projections' items); what names no part is
 *  the top level's. */
function AttentionBody({ def }: PanelBodyProps) {
  const { status } = useStatus();
  const onGoal = useOpenGoal();
  const s = scopedBy(useDashboards().table, def.system);
  const about = (a: any) => !s || (a.goal ? s.has("goals", a.goal)
    : a.item ? projectionsOfId(String(a.item)).some((k) => s.has("projections", k.name)) || s.system === ""
    : a.block || a.agent ? s.has("agents", a.block || a.agent) : s.system === "");
  return (
    <div className="panel-table">
      <Attention attention={(status?.attention || []).filter(about)} status={status} show={listOf(def.show) as AttentionPart[] | null} onGoal={onGoal} />
    </div>
  );
}

/** How to read a view: `view`, or with none the view the page's address names (?view=: the Diagrams page's). */
function LegendBody({ def }: PanelBodyProps) {
  const [q] = useSearchParams();
  const view = def.view || viewOf(q);
  return (
    <div className="panel-table">
      <p className="muted small">How to read the {LEGEND_TYPE[view] || view}.</p>
      <Legend view={view} />
    </div>
  );
}

/** The graph of `view` a diagram's list reads: with `views:` (it is drawn beside the address's diagram) the diagram
 *  the address names (address.ts graphParams: the same question as the diagram's, so a page asking it once hands it
 *  to both), else the system's whole. */
function useViewGraph(view: AddressView, { def, every, refreshKey }: PanelBodyProps) {
  const [q] = useSearchParams();
  const system = typeof def.system === "string" ? def.system : "";
  const params = def.views ? graphParams(view, system, q) : { view, ...paramsOf(def, "system") };
  const got = usePanelAnswer<any>("graph", params, def.views ? GRAPH_EVERY : every, refreshKey);
  const kind = got.data?.kind;          // a shared answer of another view (while the page changes view): not this one
  const ok = !!kind && (view === "dynamics" ? kind !== "process" && kind !== "blocks" : kind === view);
  return { ...got, data: ok ? got.data : undefined };
}

function FeedbackLoopsBody(p: PanelBodyProps) {
  const g = useViewGraph("dynamics", p);
  return (
    <div className="panel-table">
      <Async state={g}>{(d) => <><p className="muted small">{feedbackCount(d)}</p><FeedbackLoops g={d} /></>}</Async>
    </div>
  );
}

function ControlLoopsBody(p: PanelBodyProps) {
  const g = useViewGraph("blocks", p);
  const onGoal = useOpenGoal();
  return <div className="panel-table"><Async state={g}>{(d) => <ControlLoops g={d} onGoal={onGoal} />}</Async></div>;
}

/** The process map's projections (each a link to its list, its items, how it is read), since when the record is read,
 *  and the states items are in now, each opening its detail as a click on the map does. */
function DiagramProjectionsBody(p: PanelBodyProps) {
  const g = useViewGraph("process", p);
  const pick = usePartPanels(g.data, "process", NO_SYSTEMS);
  return (
    <div className="panel-table">
      <Async state={g}>
        {(d) => (
          <>
            <p className="muted small">{`${(d.projections || []).length} projection${(d.projections || []).length === 1 ? "" : "s"}`}</p>
            {(d.projections || []).map((k: any) => (
              <div key={k.name}><AppLink to={projectionHref(k.name)}>{k.name}</AppLink> <span className="muted">{k.items} item{k.items === 1 ? "" : "s"} · {k.by}</span></div>
            ))}
            {d.since && <p className="muted small">since {ago(d.since)}{d.capped ? ", capped" : ""}</p>}
            {(d.nodes || []).filter((n: any) => n.now).map((n: any) => (
              <div key={n.id}><button type="button" className="name" onClick={() => pick(n)}>{n.label}</button> <span className="muted">now {n.now}</span></div>
            ))}
          </>
        )}
      </Async>
    </div>
  );
}
const NO_SYSTEMS = { toggleSystem: () => {}, drill: () => {} };

/** The quiet systems; `quiet` (a page's): not drawn at all while no system is quiet. */
function QuietSystemsFrame({ def, every, refreshKey, tools }: PanelBodyProps & { tools?: ReactNode }) {
  const systems = usePanelApi<any[]>("systems", {}, every, refreshKey);
  if (def.quiet && !(systems.data || []).some((s) => s.quiet)) return null;
  return (
    <PanelFrame panel={asQueryPanel(def)} tools={tools} className="panel-kind-quiet-systems">
      <div className="panel-table">
        <Async state={systems}>{(d) => <QuietSystems systems={d} none={<p className="muted">No system is quiet now.</p>} />}</Async>
      </div>
    </PanelFrame>
  );
}

const goalPath = (def: PanelBodyProps["def"]) => (def.goal ? `loops/${encodeURIComponent(def.goal)}` : null);

function GoalRunbookBody({ def, every, refreshKey }: PanelBodyProps) {
  const lp = usePanelApi<any>(goalPath(def), {}, every, refreshKey);
  return <div className="panel-table"><Async state={lp} what="Goal">{(d) => <GoalRunbook name={def.goal} lp={d} />}</Async></div>;
}

/** Where a goal's loop stops, while it is off (stuck.py: kept current, read with its loop); `quiet`: not drawn while
 *  the goal is not off. */
function GoalStuckFrame({ def, every, refreshKey, tools }: PanelBodyProps & { tools?: ReactNode }) {
  const lp = usePanelApi<any>(goalPath(def), {}, every, refreshKey);
  const says = lp.data?.stuck?.says;
  if (def.quiet && !says) return null;
  return (
    <PanelFrame panel={asQueryPanel({ ...def, title: def.title || "Where its loop stops" })} tools={tools} className="panel-kind-goal-stuck">
      <div className="panel-table">
        <Async state={lp} what="Goal">{(d) => (d.stuck?.says ? <GoalStuck stuck={d.stuck} />
          : <p className="muted">{d.status === "off" ? "Nothing known holds it." : "It is not off: its loop is not stuck."}</p>)}</Async>
      </div>
    </PanelFrame>
  );
}

function GoalPartsBody({ def, every, refreshKey }: PanelBodyProps) {
  const lp = usePanelApi<any>(goalPath(def), {}, every, refreshKey);
  return <div className="panel-table"><Async state={lp} what="Goal">{(d) => <GoalParts name={def.goal} lp={d} />}</Async></div>;
}

function GoalControlBody({ def, every, refreshKey }: PanelBodyProps) {
  const ctl = usePanelApi<any>(def.goal ? "loop-control" : null, paramsOf(def, "goal"), every, refreshKey);
  const { status } = useStatus();
  return <div className="panel-table"><GoalControl ctl={ctl} off={status?.loops?.[def.goal]?.off_share} /></div>;
}

export const ATTENTION: Record<string, PanelKind> = {
  attention: { label: "What asks for you", Body: AttentionBody },
  legend: { label: "How to read a view", Body: LegendBody },
  "feedback-loops": { label: "Feedback loops", Body: FeedbackLoopsBody },
  "control-loops": { label: "Control loops", Body: ControlLoopsBody },
  "diagram-projections": { label: "The process map's projections", Body: DiagramProjectionsBody },
  "quiet-systems": { label: "Quiet systems", Frame: QuietSystemsFrame },
  "goal-runbook": { label: "A goal's runbook", needs: "goal", Body: GoalRunbookBody },
  "goal-parts": { label: "A goal's parts along its loop", needs: "goal", Body: GoalPartsBody },
  "goal-control": { label: "A goal's control loop", needs: "goal", Body: GoalControlBody },
  "goal-stuck": { label: "Where a goal's loop stops, while it is off", needs: "goal", Frame: GoalStuckFrame },
};
