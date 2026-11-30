import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { diagramHref, itemHref } from "../../lib/hrefs";
import { PARAMS } from "../../lib/presets";
import type { Query } from "../../lib/query";
import { PanelFrame } from "../charts/PanelView";
import type { PanelDef } from "../panels/types";
import { useOffer, useScope, varsFor } from "../../state/variables";
import { AppLink } from "../ui";
import { AddressDiagram } from "./AddressDiagram";
import { LoopRows } from "./Blocks";
import { Diagram } from "./Diagram";
import { drawOf } from "./dynamicsDraw";
import { openStep, viewOfQuery, withStep } from "./model";
import { useModelAnswer } from "./useModelAnswer";
import type { GridActs } from "./Process";

/* A diagram as a dashboard's panel ({panel: diagram, query: {model: "$system | drop where internal | as dynamics"}}):
   the panel's frame, title and tools, and in it the drawing of its model query's answer, asked of /api/query
   (docs/bible/proposals/model-query.md; the Design Bible 1: the panel asks, the component draws). The query's words
   (`system: $system`, `goal: $goal` beside `model:`, and the panel's `system`) are its variables, bound by the server,
   never written into its text. With `controls: true` its controls are its own and drawn over it, every choice kept in
   the page's address and read as the steps it is (AddressDiagram.tsx): the Diagrams page's diagram. With
   `compact: true` it is drawn reduced (reduce.ts), its head a link to the whole one: a system's Overview's three.
   The Blocks diagram's `draw: {layout: row}` draws each goal's loop as one textbook row (Blocks.tsx LoopRows) from
   the answer's `rows`, with `values`, `live`, `mark` and `notes`; `compact` then the sums, actuators and stock alone.
   The dashboard's variables its text names (a repeated copy's `$row`) are sent as its vars, bound by the server.
   The Dynamics view's `draw:` (dynamicsDraw.ts: loops, subscript, pending, levels-only, layout: snake, per-row); its
   query may be a list, the model query and beside it the queries by id its drawing reads (a subscript's). */

/** A diagram's query entries: its model query, and the SQL or PromQL queries beside it, each with its id. */
export function entriesOf(def: PanelDef): { model: Record<string, any>; beside: Query[] } {
  const all: any[] = Array.isArray(def.query) ? def.query : [def.query];
  const model = all.find((e) => e && typeof e === "object" && e.model != null) || {};
  const beside = all.filter((e) => e && typeof e === "object" && e !== model && (e.sql != null || e.promql != null))
    .map((e) => ({ id: String(e.id), source: e.sql != null ? "sql" : "promql", text: String(e.sql ?? e.promql) }));
  return { model, beside };
}

/** The page's words a model query entry names (those still `$WORD`: none given), and the panel's `system`. */
export function wordsOf(def: PanelDef): Record<string, unknown> {
  const q = entriesOf(def).model;
  const out: Record<string, unknown> = {};
  for (const k of PARAMS) if (q[k] != null) out[k] = q[k];
  Object.assign(out, q.params || {});
  if (typeof def.system === "string") out.system = def.system;
  for (const [k, v] of Object.entries(out)) if (typeof v === "string" && v.startsWith("$")) delete out[k];
  out.system ??= "";
  return out;
}

export function DiagramPanel({ def, tools }: { def: PanelDef; tools?: ReactNode }) {
  const { model, beside } = entriesOf(def);
  const text = String(model.model || "$system | as dynamics");
  const words = wordsOf(def);
  const system0 = String(words.system || "");
  const [system, setSystem] = useState(system0);
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => { setSystem(system0); setOpen(null); }, [system0]);     // asked for another system: drawn afresh
  const view = viewOfQuery(text);
  const asked = open != null ? withStep(text, openStep(open)) : text;
  const { bound } = useScope();
  const got = useModelAnswer(def.id || "diagram", def.controls ? "" : asked, { ...words, system }, varsFor(asked, "model", bound) || {},
    undefined, undefined, beside);
  const draw = useMemo(() => (def.draw && typeof def.draw === "object" ? def.draw : {}), [JSON.stringify(def.draw)]); // eslint-disable-line react-hooks/exhaustive-deps
  const row = view === "blocks" && draw.layout === "row";
  const acts = useGridActs(def, got.data);
  const link = <AppLink to={diagramHref({ view, system })} className="small diagram-open">Open</AppLink>;
  return (
    <PanelFrame panel={{ id: def.id || "", title: def.title || "", note: def.note, size: def.size, tall: def.tall, fit: def.fit, form: "diagram", queries: [] } as any}
      tools={<>{def.compact ? link : null}{tools}</>} className={`panel-form-diagram${def.controls ? " panel-diagram-controls" : ""}${def.compact ? " panel-diagram-compact" : ""}${row ? " panel-diagram-rows" : ""}`}>
      {def.controls ? <AddressDiagram system={system0} />
        : row ? (got.data ? <LoopRows rows={got.data.rows || []} draw={draw} compact={!!def.compact} system={system} />
          : <p className={got.error ? "note lvl-error" : "muted small"}>{got.error || "Loading…"}</p>)
        : <Diagram data={got.data} error={got.error} view={view} system={system} system0={system0} height="100%" className="in-panel"
            reduced={!!def.compact} draw={view === "process" ? def.draw : view === "dynamics" ? drawOf(draw) : null} gridActs={acts}
            beside={got.beside} onOpen={setOpen} onDrill={(s) => { setSystem(s); setOpen(null); }} />}
    </PanelFrame>
  );
}

/** What a click does on the Process map's grid (the panel's `on:`): `{set: VARIABLE, from: state}` sets the dashboard's
 *  variable to the state clicked (B2: the chosen state drawn in the accent, a second click lets it go); an item named in
 *  a state opens its page (B1). */
function useGridActs(def: PanelDef, data: any): GridActs {
  const scope = useScope();
  const navigate = useNavigate();
  const click = def.on?.click;
  const set = click && typeof click === "object" ? (click as { set: string; from: string }) : null;
  const first = useMemo(() => {
    for (const rs of Object.values<any[]>(data?.states || {})) {
      const r = rs.find((x: any) => x.now > 0);
      if (r) return r.state as string;
    }
    return null;
  }, [data]);
  useOffer(set?.set, set ? first : null);
  const now = set ? scope.bound[set.set]?.values : undefined;
  return {
    chosen: now?.length === 1 ? now[0] : null,
    pick: set ? (state: string) => scope.set(set.set, scope.chosen(set.set) === state ? null : state) : undefined,
    open: (id: string) => navigate(itemHref(id)),
  };
}

export default DiagramPanel;
