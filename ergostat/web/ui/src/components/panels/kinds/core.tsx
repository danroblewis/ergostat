import { lazy, Suspense } from "react";
import type { Panel } from "../../../lib/query";
import { PanelFrame } from "../../charts/PanelView";
import { Loading } from "../../ui";
import type { PanelDef, PanelKind } from "../types";

/* Each kind of panel a dashboard may hold, by the name the model's `dashboards:` uses (spec/dashboards.py KINDS), each
   asking its own endpoint with exactly the parameters the panel declares. */

const DiagramPanel = lazy(() => import("../../diagram/DiagramPanel"));   // only when a dashboard has one: it brings ELK

/** The parameters a panel sends its endpoint: all but its words, its size and the page's own id. */
export function paramsOf(def: PanelDef, ...keys: string[]): Record<string, unknown> {
  return Object.fromEntries(keys.filter((k) => def[k] != null).map((k) => [k, def[k]]));
}
/** A query panel's declaration as the query engine's own Panel (lib/query.ts). */
export const asQueryPanel = (def: PanelDef): Panel => ({
  id: def.id || "", title: def.title || "", note: def.note, size: def.size, tall: def.tall, fit: def.fit, form: def.form || "line",
  queries: def.queries || [], display: def.display, options: def.options, layout: def.layout,
  brush: def.on?.drag === "window", share: def.axis === "share",
});

/** Every kind of panel, by its name in `dashboards:`. */
export const CORE: Record<string, PanelKind> = {
  diagram: { label: "Diagram (a model query, drawn)", needs: "query", Frame: ({ def, tools }) => (
    <Suspense fallback={<PanelFrame panel={asQueryPanel(def)} tools={tools} className="panel-form-diagram"><Loading /></PanelFrame>}>
      <DiagramPanel def={def} tools={tools} />
    </Suspense>) },
};
