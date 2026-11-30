import { useEffect, useState, type ReactNode } from "react";
import { diagramHref } from "../../lib/hrefs";
import { PARAMS } from "../../lib/presets";
import { PanelFrame } from "../charts/PanelView";
import type { PanelDef } from "../panels/types";
import { AppLink } from "../ui";
import { AddressDiagram } from "./AddressDiagram";
import { Diagram } from "./Diagram";
import { openStep, viewOfQuery, withStep } from "./model";
import { useModelAnswer } from "./useModelAnswer";

/* A diagram as a dashboard's panel ({panel: diagram, query: {model: "$system | drop where internal | as dynamics"}}):
   the panel's frame, title and tools, and in it the drawing of its model query's answer, asked of /api/query
   (docs/bible/proposals/model-query.md; the Design Bible 1: the panel asks, the component draws). The query's words
   (`system: $system`, `goal: $goal` beside `model:`, and the panel's `system`) are its variables, bound by the server,
   never written into its text. With `controls: true` its controls are its own and drawn over it, every choice kept in
   the page's address and read as the steps it is (AddressDiagram.tsx): the Diagrams page's diagram. With
   `compact: true` it is drawn reduced (reduce.ts), its head a link to the whole one: a system's Overview's three. */

/** The page's words a model query entry names (those still `$WORD`: none given), and the panel's `system`. */
export function wordsOf(def: PanelDef): Record<string, unknown> {
  const q = def.query && typeof def.query === "object" ? def.query : {};
  const out: Record<string, unknown> = {};
  for (const k of PARAMS) if (q[k] != null) out[k] = q[k];
  Object.assign(out, q.params || {});
  if (typeof def.system === "string") out.system = def.system;
  for (const [k, v] of Object.entries(out)) if (typeof v === "string" && v.startsWith("$")) delete out[k];
  out.system ??= "";
  return out;
}

export function DiagramPanel({ def, tools }: { def: PanelDef; tools?: ReactNode }) {
  const text = String((def.query && typeof def.query === "object" ? def.query.model : "") || "$system | as dynamics");
  const words = wordsOf(def);
  const system0 = String(words.system || "");
  const [system, setSystem] = useState(system0);
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => { setSystem(system0); setOpen(null); }, [system0]);     // asked for another system: drawn afresh
  const view = viewOfQuery(text);
  const asked = open != null ? withStep(text, openStep(open)) : text;
  const got = useModelAnswer(def.id || "diagram", def.controls ? "" : asked, { ...words, system });
  const link = <AppLink to={diagramHref({ view, system })} className="small diagram-open">Open</AppLink>;
  return (
    <PanelFrame panel={{ id: def.id || "", title: def.title || "", note: def.note, size: def.size, tall: def.tall, form: "diagram", queries: [] }}
      tools={<>{def.compact ? link : null}{tools}</>} className={`panel-form-diagram${def.controls ? " panel-diagram-controls" : ""}${def.compact ? " panel-diagram-compact" : ""}`}>
      {def.controls ? <AddressDiagram system={system0} />
        : <Diagram data={got.data} error={got.error} view={view} system={system} system0={system0} height="100%" className="in-panel"
            reduced={!!def.compact} onOpen={setOpen} onDrill={(s) => { setSystem(s); setOpen(null); }} />}
    </PanelFrame>
  );
}
export default DiagramPanel;
