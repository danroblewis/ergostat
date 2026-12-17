import { drawingPart } from "../../lib/layout/split";
import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { ESCAPE, useEscape } from "../../lib/escape";
import { useNavigate, useSearchParams } from "react-router-dom";
import { diagramHref, itemHref } from "../../lib/hrefs";
import { PARAMS } from "../../lib/presets";
import { PanelFrame } from "../charts/PanelView";
import { useRoomy } from "../charts/panelSize";
import type { PanelDef } from "../panels/types";
import { expandScope, useOffer, useScope, varsFor } from "../../state/variables";
import { Legend, LEGEND_TYPE } from "../Attention";
import { AppLink } from "../ui";
import { viewOf } from "./address";
import { AddressDiagram } from "./AddressDiagram";
import { LoopNotes, LoopRows } from "./Blocks";
import { Diagram } from "./Diagram";
import { drawOf } from "./dynamicsDraw";
import { notADiagram, openStep, viewOfQuery, withStep } from "./model";
import { useModelAnswer } from "./useModelAnswer";
import { valuesKey } from "./DiagramCanvas";
import { keptGet, keptSet } from "../../lib/kept";
import { useSays } from "../panels/useSays";
import type { GridActs } from "./Process";

/* A diagram as a dashboard's panel ({panel: diagram, query: {model: "$system | drop where internal | as dynamics"}}):
   the panel's frame, title and tools, and in it the drawing of its model query's answer, asked of /api/query
   (docs/bible/proposals/model-query.md; the Design Bible 1: the panel asks, the component draws). The page's words its
   text names (`$system`, `$goal`: sent with it, normalize.ts modelWords) and the panel's own `system` are bound by the
   server, never written into its text; a word the page has not is the server's error, never the whole model. With `controls: true` its controls are its own and drawn over it, every choice kept in
   the page's address and read as the steps it is (AddressDiagram.tsx): the Diagrams page's diagram. With
   `compact: true` it is drawn reduced (reduce.ts), its head a link to the whole one: a system's Overview's three.
   The Blocks diagram's `draw: {layout: row}` draws each goal's loop as one textbook row (Blocks.tsx LoopRows) from
   the answer's `rows`, with `values`, `live`, `mark` and `notes`; `compact` then the sums, actuators and stock alone.
   With no `layout` said, the answer's own `layout` chooses: row when the query is centred on goals (`goal X | as
   control`, `about ENTRY`), else the whole diagram; `layout: system` draws the whole diagram always.
   The dashboard's variables its text names (a repeated copy's `$row`) are sent as its vars, bound by the server.
   The Dynamics view's `draw:` (dynamicsDraw.ts: loops, subscript, pending, levels-only, layout: snake, per-row), each
   drawn from the model query's answer alone (a subscript from its flow's rate by source). Every view's `draw:
   {legend: true}`: how to read the view drawn, under it (with controls, the view the address names). */

/** The page's words a model query entry names (those still `$WORD`: none given), and the panel's `system`. */
export function wordsOf(def: PanelDef): Record<string, unknown> {
  const q: Record<string, any> = def.query && typeof def.query === "object" ? def.query : {};
  const out: Record<string, unknown> = {};
  for (const k of PARAMS) if (q[k] != null) out[k] = q[k];
  Object.assign(out, q.params || {});
  if (typeof def.system === "string") out.system = def.system;
  for (const [k, v] of Object.entries(out)) if (typeof v === "string" && v.startsWith("$")) delete out[k];
  return out;
}

/** The tallest a diagram panel grows to its drawing (then it pans): about a screen. */
const GROW = 900;

export function DiagramPanel({ def, tools }: { def: PanelDef; tools?: ReactNode }) {
  const { steps } = useScope();
  const text = expandScope(String((def.query && typeof def.query === "object" ? def.query.model : "") || "$system | as dynamics"), steps);
  const words = wordsOf(def);
  const system0 = words.system == null ? undefined : String(words.system);   // (none: the page has no system word)
  const [system, setSystem] = useState(system0);
  const [open, setOpen] = useState<string | null>(null);
  const [large, setLarge] = useState(false);       // (the drawing large, in its dialog, to pan and zoom)
  useEffect(() => { setSystem(system0); setOpen(null); }, [system0]);     // asked for another system: drawn afresh
  const view = viewOfQuery(text);
  const asked = open != null ? withStep(text, openStep(open)) : text;
  const { bound } = useScope();
  const wrong = def.controls ? null : notADiagram(def.query);     // (another shape: said, never asked and waited on)
  const bare = def.query && typeof def.query === "object" && typeof def.query.bare === "string" ? def.query.bare : undefined;
  const got = useModelAnswer(def.id || "diagram", def.controls || wrong ? "" : asked, system == null ? words : { ...words, system }, varsFor(asked, "model", bound) || {},
    undefined, undefined, bare, def.query && typeof def.query === "object" && typeof def.query.engine === "string" ? def.query.engine : undefined);
  const draw = useMemo(() => (def.draw && typeof def.draw === "object" ? def.draw : {}), [JSON.stringify(def.draw)]); // eslint-disable-line react-hooks/exhaustive-deps
  // (no layout said: the answer's own: row when its query is centred on goals, `goal X | as control`; modelquery)
  const row = view === "blocks" && (draw.layout ?? got.data?.layout) === "row";
  // a loop row's values: the panel's `values` its default (none unless live: the Query page draws its rows live), the
  // viewer's Values overriding it, kept for this query in this browser, as the whole diagram's Values is
  const rowKey = valuesKey(`rows:${text}`);
  const [rowChosen, setRowChosen] = useState<boolean | null>(() => keptGet<boolean>(rowKey));
  useEffect(() => { setRowChosen(keptGet<boolean>(rowKey)); }, [rowKey]);
  const rowValues = rowChosen ?? draw.values === "live";
  const rowToggle = () => { setRowChosen(!rowValues); keptSet(rowKey, !rowValues); };
  // (one part of a drawing that is not connected (draw.part: its index, lib/layout/split.ts), or the whole with what is
  // wired to nothing left out (draw.loose: drop), named in a line under it)
  const cut = draw.part != null || draw.loose === "drop";
  const data = useMemo(() => (cut && got.data ? drawingPart(got.data, typeof draw.part === "number" ? draw.part : undefined) : got.data), [got.data, cut, draw.part]); // eslint-disable-line react-hooks/exhaustive-deps
  // (what is wired to nothing is left out unsaid: a line naming it, "Wired to nothing: 10 collectors ...", is a template's
  //  words, not the figure's (2026-12-06, the textbook page); the parts drawn are their own panels)
  const acts = useGridActs(def, got.data);
  const says = useSays(def);     // (its own query: a drawing is not rows)
  const lit = useHighlight(draw.highlight, got.data);
  const link = <AppLink to={diagramHref({ view, system })} className="small diagram-open" title="On the Diagrams page">Open</AppLink>;
  const [q] = useSearchParams();
  const read = def.controls ? viewOf(q) : view;       // (with controls: the view the address names)
  return (
    <PanelFrame panel={{ id: def.id || "", title: def.title || "", note: def.note, size: def.size, tall: def.tall, fit: def.fit, form: "diagram", queries: [] } as any}
      tools={<>{def.controls ? null : link}{tools}</>} says={says} className={`panel-form-diagram${def.controls ? " panel-diagram-controls" : ""}${def.compact ? " panel-diagram-compact" : ""}${row ? " panel-diagram-rows" : ""}`}>
      {def.controls ? <AddressDiagram system={system0} />
        : wrong ? <p className="note pe-form-needs" role="status">{wrong}</p>
        : row ? (got.data ? <>
            {!def.compact && <div className="lr-values"><button type="button" className="diagram-values" aria-pressed={rowValues}
              onClick={rowToggle} title={rowValues ? "Hide each signal's value now: the symbols alone" : "Show each signal's value now under its symbol"}>Values</button></div>}
            <LoopRows rows={got.data.rows || []} draw={{ ...draw, values: rowValues ? "live" : "none" }} compact={!!def.compact} system={system} />
          </>
          : <p className={got.error ? "note lvl-error" : "muted small"} aria-busy={!got.error || undefined}>{got.error || "Loading…"}</p>)
        : <div ref={lit} className="diagram-lit-box"><Roomy adapt={draw.adapt}>{(roomy) => <Diagram data={data} error={got.error} view={view} system={system} system0={system0} grow={GROW} unlinked className="in-panel"
            reduced={!!def.compact || !roomy} draw={view === "process" ? def.draw : drawOf(draw)} gridActs={acts}
            onOpen={setOpen} onDrill={(s) => { setSystem(s); setOpen(null); }} onEnlarge={() => setLarge(true)} />}</Roomy></div>}
      {large && <DiagramDialog name={def.title || `${view} diagram`} onClose={() => setLarge(false)} open={link}>
        <Diagram data={data} error={got.error} view={view} system={system} system0={system0} unlinked height="100%" className="in-dialog"
          draw={view === "process" ? def.draw : drawOf(draw)} gridActs={acts} takenUp
          onOpen={setOpen} onDrill={(s) => { setSystem(s); setOpen(null); }} />
      </DiagramDialog>}
      {!def.controls && !wrong && !row && view === "blocks" && draw.notes && got.data && (
        // (several loops drawn whole: each one not met says, in a line, where it is stuck or what it is doing, as a row's
        //  note does)
        <LoopNotes rows={got.data.rows || []} />)}
      {draw.legend === true && (
        <div className="diagram-legend" data-legend={read}>
          <p className="muted small">How to read the {LEGEND_TYPE[read] || read}.</p>
          <Legend view={read} marks={marksIn(got.data)} />
        </div>
      )}
    </PanelFrame>
  );
}

/** A diagram large, to pan and zoom (the owner, 2026-12-06: "might make more sense to make it a pop-up dialog that has
 *  pan/zoom"): the conversation's dialog frame (Dialog.tsx's centred modal: its head, ×, a flat cover over the page),
 *  closed by ×, Escape or a click outside it; focus back where it was. */
function DiagramDialog({ name, open, onClose, children }: { name: string; open: ReactNode; onClose: () => void; children: ReactNode }) {
  const title = useId();
  const was = useRef<Element | null>(null);
  useEscape(ESCAPE.modal, onClose);
  useEffect(() => {
    was.current = document.activeElement;
    document.querySelector<HTMLElement>(".diagram-dialog [data-dialog-title]")?.focus({ preventScroll: true });
    return () => { (was.current as HTMLElement | null)?.focus?.({ preventScroll: true }); };
  }, []);
  return createPortal(<>
    <div className="dialog-scrim" data-dialog-scrim aria-hidden onMouseDown={onClose} />
    <div className="dialog-modal diagram-dialog" role="dialog" aria-modal="true" aria-labelledby={title} data-testid="diagram-dialog">
      <div className="dialog-head">
        <div className="dialog-names">
          <div className="kind">Diagram · the wheel zooms, a drag pans</div>
          <h2 id={title} tabIndex={-1} data-dialog-title>{name}</h2>
        </div>
        <span className="dialog-tools">
          {open}
          <button type="button" className="ghost close" aria-label="Close" title="Close (Escape)" onClick={onClose}>×</button>
        </span>
      </div>
      {/* (a part clicked here opens its side panel, as on the page: the dialog gives way to it) */}
      <div className="dialog-body diagram-dialog-body"
        onClick={(e) => { if ((e.target as Element).closest?.(".node")) window.setTimeout(onClose, 0); }}>{children}</div>
    </div>
  </>, document.body);
}

/** `draw: {highlight: $VARIABLE}` (a prototype, for the owner's review: the design panel's "figures highlight"): the
 *  part the variable holds (`stock.waiting`) drawn in the accent where it is, the drawing and its layout kept. Marked on
 *  the drawn nodes by their ids (`stock:waiting`), looked for again as the drawing is laid out. */
function useHighlight(highlight: unknown, data: unknown) {
  const box = useRef<HTMLDivElement>(null);
  const { bound } = useScope();
  const v = typeof highlight === "string" && highlight.startsWith("$") ? bound[highlight.slice(1)]?.values : undefined;
  const part = v && v.length === 1 ? v[0] : null;
  useEffect(() => {
    const mark = () => {
      const el = box.current;
      if (!el) return;
      const name = part ? part.split(".").slice(1).join(".") : null;
      el.querySelectorAll<SVGGElement>("g.node[data-id]").forEach((g) => {
        const id = g.getAttribute("data-id") || "";
        const on = !!name && (id === part || id.split(":").slice(1).join(":") === name || id === name);
        g.classList.toggle("selected", on);
      });
    };
    mark();
    const t = window.setInterval(mark, 400);
    return () => window.clearInterval(t);
  }, [part, data]);
  return box;
}

/** The block marks a Blocks answer draws (its nodes', and its rows' controllers' and chains'), for the legend's lines. */
function marksIn(data: any): Set<string> {
  const out = new Set<string>();
  for (const n of data?.nodes || []) if (n?.mark?.key) out.add(n.mark.key);
  for (const r of data?.rows || []) for (const b of [r?.controller, ...(r?.chain || [])]) if (b?.mark?.key) out.add(b.mark.key);
  return out;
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

/** Inside its frame: whether the panel is wide enough for a diagram's labels on its wires (Design Bible §5.7); narrower,
 *  it is drawn reduced, as a dashboard cell's (`draw: {adapt: false}`: whole at any width). */
function Roomy({ adapt, children }: { adapt?: unknown; children: (roomy: boolean) => ReactNode }) {
  return <>{children(useRoomy(adapt))}</>;
}
