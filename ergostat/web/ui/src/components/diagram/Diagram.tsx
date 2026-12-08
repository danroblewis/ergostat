import { useCallback, useMemo } from "react";
import { diagramHref } from "../../lib/hrefs";
import { useDetail } from "../Detail";
import { AppLink } from "../ui";
import { DiagramCanvas } from "./DiagramCanvas";
import { drawnDynamics, type DynamicsDraw } from "./dynamicsDraw";
import { usePartPanels } from "./PartDetail";
import { ProcessGridDrawing, ValueStreamDrawing, type GridActs } from "./Process";
import { onGrid, type ProcessDraw } from "./processGrid";
import { reduced as reduce, reducedShow } from "./reduce";
import { graphOf, type ViewKey } from "./useLayout";

/* The diagram, on any page: one view of the control system, or of the parts a model query selected, drawn from the
   answer it is handed (the Design Bible 1: a component never fetches its data; DiagramPanel asks /api/query). A click
   on a part opens its panel; opening a system or drilling into it is said back (`onOpen`, `onDrill`) for the panel to
   ask again; "Open on the Diagram page" goes to the whole page, drawn the same.
     <Diagram data={answer} view="blocks" system="support" height={320} />
     <Diagram data={answer} view="dynamics" reduced />   the same drawing with less on it, for a dashboard's cell */

export interface DiagramProps {
  /** the model query's answer (as dynamics, as control, as process) */
  data?: any;
  /** what to say while it has none, or why it has none */
  error?: string | null;
  view?: ViewKey;
  /** the system drawn now, and the one it was asked for (a drill shows the way back) */
  system?: string;
  system0?: string;
  /** a system opened or closed: the systems open now, as the address writes them (names, or "-" for none) */
  onOpen?: (open: string) => void;
  onDrill?: (system: string) => void;
  /** CSS height of the canvas (the page's diagram fills the window; an embedded one needs its own) */
  height?: number | string;
  /** the caption over it; none: no caption */
  title?: string;
  className?: string;
  /** reduced to read at a cell's size (reduce.ts), and no link to the Diagram page drawn over it (the panel's head
   *  has one) */
  reduced?: boolean;
  /** the Process map's options (a diagram panel's `draw:`): any of them draws it on a fixed column grid, or as a value
   *  stream (processGrid.ts), not laid out by ELK */
  draw?: ProcessDraw | DynamicsDraw | null;
  /** what a click on a state, or an item named in one, does on that grid (B2, B1) */
  gridActs?: GridActs;
  /** sized to the drawing at the scale it is drawn (DiagramCanvas's grow), at most this tall; ``height`` then unused */
  grow?: number;
  /** no "Open on the Diagram page" over it: whatever holds it has the link (a panel's head) */
  unlinked?: boolean;
  /** drawn still and fitted, a click off its parts opening it large (DiagramCanvas `onEnlarge`) */
  onEnlarge?: () => void;
  /** taken up at once: panned and zoomed without a click first (the large drawing in its dialog) */
  takenUp?: boolean;
}

export function Diagram(props: DiagramProps) {
  const { data, error, view = "dynamics", draw, className, reduced = false } = props;
  if (view === "process" && onGrid(draw as ProcessDraw | null | undefined)) {
    const g = graphOf(view, data);
    return (
      <figure className={`diagram-embed diagram-grid${reduced ? " diagram-reduced" : ""}${className ? ` ${className}` : ""}`}>
        {props.title && <figcaption className="caption">{props.title}</figcaption>}
        {!g ? <p className="pm-grid-empty" aria-busy={!error || undefined}>{error || "Loading…"}</p>
          : (draw as ProcessDraw).value_stream ? <ValueStreamDrawing g={g} draw={draw as ProcessDraw} acts={props.gridActs} />
          : <ProcessGridDrawing g={g} draw={draw as ProcessDraw} compact={reduced} acts={props.gridActs} />}
        {g && (data?.notes || []).length > 0 && <p className="muted small diagram-said">{data.notes.join(" · ")}</p>}
      </figure>
    );
  }
  return <ElkDiagram {...props} />;
}

function ElkDiagram({ data, error, view = "dynamics", system = "", system0 = system, onOpen, onDrill, height = 360, title, className, reduced = false, draw: drawn0, grow, unlinked = false, onEnlarge, takenUp }: DiagramProps) {
  const draw = drawn0 as DynamicsDraw | undefined;
  const detail = useDetail();
  const got = graphOf(view, data);
  const g = useMemo(() => {
    // every rate in one time unit a diagram (an hour, unless its draw says another): never /h, /min and /day mixed
    const drawn = view === "dynamics" ? drawnDynamics(got, { per: "h", ...(draw || {}) }) : got;
    return reduced ? reduce(drawn, view) : drawn;
  }, [got, view, reduced, draw]);

  const toggleSystem = useCallback((name: string) => {
    const now = new Set<string>(g?.open || []);
    if (now.has(name)) { now.delete(name); for (const [k, v] of Object.entries<any>(g?.tree || {})) if (v.within === name) now.delete(k); }
    else now.add(name);
    onOpen?.([...now].join(",") || "-");
  }, [g, onOpen]);
  const drill = useCallback((name: string) => onDrill?.(name), [onDrill]);
  const sysActs = useMemo(() => ({ toggleSystem, drill }), [toggleSystem, drill]);
  const pick = usePartPanels(g, view, sysActs);
  const captionId = useMemo(() => `diagram-${Math.random().toString(36).slice(2, 9)}`, []);
  const said: string[] = [...(data?.notes || []), ...(data?.said || [])];

  return (
    <figure className={`diagram-embed${reduced ? " diagram-reduced" : ""}${className ? ` ${className}` : ""}`} style={grow ? undefined : { height }}>
      <DiagramCanvas grow={grow} g={g} view={view} show={reduced ? reducedShow(view, "") : ""} scope={`${view}|${system}`} plain={reduced}
        labelledBy={title ? captionId : undefined}
        acts={{ pick, toggleSystem, drill, sel: detail.key }} draw={view === "dynamics" || view === "blocks" ? draw : undefined} fitTop={title ? 36 : 12} onBackground={detail.close}
        waiting={error ? error : "Loading…"} onEnlarge={onEnlarge} takenUp={takenUp}>
        {((!reduced && !unlinked) || title || system !== system0) && (
          <div className="toolbar">
            {title && <figcaption id={captionId} className="caption">{title}</figcaption>}
            {system !== system0 && <button type="button" onClick={() => drill(system0)}>Back to {system0 || "everything"}</button>}
            {!reduced && !unlinked && <AppLink to={diagramHref({ view, system })} className="small">Open on the Diagram page</AppLink>}
          </div>
        )}
      </DiagramCanvas>
      {!reduced && said.length > 0 && <p className="muted small diagram-said">{said.join(" · ")}</p>}
    </figure>
  );
}
