import { useSearchParams } from "react-router-dom";
import { GRAPH_EVERY, graphParams, type AddressView } from "../../diagram/address";
import { usePartPanels } from "../../diagram/PartDetail";
import { AppLink } from "../../ui";
import { ago } from "../../../lib/format";
import { projectionHref } from "../../../lib/hrefs";
import { usePanelAnswer } from "../shared";
import { GoalControl } from "../../GoalParts";
import { Async } from "../../ui";
import { useStatus } from "../../../state/status";
import type { PanelBodyProps, PanelKind } from "../types";
import { usePanelApi } from "../usePanelApi";
import { paramsOf } from "./core";

/* The attention group's kinds of panel (each also declared in ergostat/spec/dashboards.py, its attention block): the
   process map's projections, and one goal's runbook, parts and control loop.
   diagram-projections says with `views:` which of the address's views it is drawn for (EditableDashboard: any
   panel's `views:`) and then reads the diagram the address names. */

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

function GoalControlBody({ def, every, refreshKey }: PanelBodyProps) {
  const ctl = usePanelApi<any>(def.goal ? "loop-control" : null, paramsOf(def, "goal"), every, refreshKey);
  const { status } = useStatus();
  return <div className="panel-table"><GoalControl ctl={ctl} off={status?.loops?.[def.goal]?.off_share} /></div>;
}

export const ATTENTION: Record<string, PanelKind> = {
  "diagram-projections": { label: "The process map's projections", Body: DiagramProjectionsBody },
  "goal-control": { label: "A goal's control loop", needs: "goal", Body: GoalControlBody },
};
