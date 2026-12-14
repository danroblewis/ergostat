import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { EditableDashboard, useEditing } from "../../components/panels";
import { GRAPH_EVERY, graphParams, viewOf } from "../../components/diagram/address";
import { SharedAnswers } from "../../components/panels/shared";
import { usePanelApi } from "../../components/panels/usePanelApi";
import { dashboardOf } from "../../lib/designs";
import { usePage } from "../../state/design";

/* A system's Diagrams (/diagrams for the top level: everything; /SYSTEM/diagrams: that system), a dashboard made by
   ergostat (lib/designs: the design chosen, else lib/designs/current.json): the diagram panel with its controls its own (`controls: true`,
   components/diagram/AddressDiagram.tsx: the view's tabs Dynamics, Blocks, Process; the system drawn; the Process
   view's choices; zoom, Fit, Export SVG; every choice in the address: ?view=, open=, around=, item=, materialization=,
   materializations=, by=, paths=, show=), then the panels that read the view drawn, each drawn for its `views:`: how to
   read it (legend), the feedback loops (Dynamics), the control loops (Blocks), the process map's materializations
   (Process). A click on a part opens its detail beside the page. The page draws only its dashboard; it asks the
   address's graph once and hands it to every panel that reads it (panels/shared.tsx), as a materialization's page does.

   Edited in place, it is saved as the dashboard named diagrams of that system, drawn here in place of this page. */


export default function DiagramPage({ system = "" }: { system?: string }) {
  const [q] = useSearchParams();
  const params = graphParams(viewOf(q), system, q);
  const graph = usePanelApi<any>("graph", params, GRAPH_EVERY);
  const { def, level } = usePage("diagrams");
  const base = useMemo(() => dashboardOf(def), [def]);
  const ed = useEditing({ base, target: { name: "diagrams", system }, bind: { system }, level });
  return (
    <div className="page diagrams-page">
      {ed.bar && <div className="page-edit">{ed.bar}</div>}
      <SharedAnswers answers={[{ path: "graph", params, state: graph }]}>
        <EditableDashboard ed={ed} every={GRAPH_EVERY} />
      </SharedAnswers>
    </div>
  );
}
