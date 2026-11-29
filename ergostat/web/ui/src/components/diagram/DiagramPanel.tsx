import type { ReactNode } from "react";
import { diagramHref, diagramOf } from "../../lib/hrefs";
import { PanelFrame } from "../charts/PanelView";
import type { PanelDef } from "../panels/types";
import { AppLink } from "../ui";
import { AddressDiagram } from "./AddressDiagram";
import { Diagram } from "./Diagram";

/* A diagram as a dashboard's panel ({panel: diagram, address: "/diagram?view=blocks&system=x"}): the panel's frame,
   title and tools, and in it the diagram its address names, asking for its own graph. `system` (a dashboard's
   `$system`) is the system drawn, over the address's. With `controls: true` its controls are its own and drawn over it
   (the view's tabs, the system drawn, the Process view's choices, zoom, Fit and Export SVG), every choice kept in the
   page's address (AddressDiagram.tsx): the Diagrams page's diagram. With `compact: true` it is the same diagram
   reduced (reduce.ts: flows or signals alone, ergostat's own subsystems left out), panned and zoomed like the whole
   one, its head a link to the whole one: a system's Overview's three. The panel editor's preview draws this same
   component from the same declaration. */
export function DiagramPanel({ def, tools }: { def: PanelDef; tools?: ReactNode }) {
  const d = diagramOf(def.address || "/diagram");
  const system = typeof def.system === "string" && !def.system.startsWith("$") ? def.system : d.system;
  const open = def.compact ? <AppLink to={diagramHref({ view: d.view, system })} className="small diagram-open">Open</AppLink> : null;
  return (
    <PanelFrame panel={{ id: def.id || "", title: def.title || "", note: def.note, size: def.size, tall: def.tall, form: "diagram", queries: [] }}
      tools={<>{open}{tools}</>} className={`panel-form-diagram${def.controls ? " panel-diagram-controls" : ""}${def.compact ? " panel-diagram-compact" : ""}`}>
      {def.controls ? <AddressDiagram system={system} />
        : <Diagram view={d.view} system={system} item={d.item} projection={d.projection} around={d.around} projections={d.projections}
            height="100%" className="in-panel" reduced={!!def.compact} />}
    </PanelFrame>
  );
}
export default DiagramPanel;
