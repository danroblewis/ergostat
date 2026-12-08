import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { keptGet, keptSet } from "../../lib/kept";
import { BlocksDrawing } from "./Blocks";
import { DynamicsDrawing, type Acts } from "./Dynamics";
import { withSparks, type DynamicsDraw } from "./dynamicsDraw";
import { ProcessDrawing } from "./Process";
import { usePanZoom } from "./usePanZoom";
import { boundsOf, emptyText, useDiagramLayout, type ViewKey } from "./useLayout";

/* A graph from /api/graph drawn in one of the three views, on a canvas that pans and zooms, with Fit, zoom and Export
   SVG at its foot. What it is placed in sizes it (.canvas-wrap fills its parent). ``children`` are drawn over it: the
   Diagram page's toolbar, say. ``scope`` names what is drawn: a new scope is shown whole, the same scope laid out
   again keeps where the reader moved it. */

export interface DiagramCanvasProps {
  g: any | undefined;
  view: ViewKey;
  acts: Acts;
  /** a reduced drawing (a dashboard cell): no values on its wires and no Values button */
  plain?: boolean;
  /** the Process view's numbers: "" counts, "times" times */
  show?: string;
  scope: string;
  /** the id of the element that names the drawing (its caption) */
  labelledBy?: string;
  /** Export SVG's file name; none: no export */
  file?: string;
  /** room left at the top for what is drawn over the canvas, when fitting */
  fitTop?: number;
  /** said over the canvas when there is no graph yet: "Loading…", or why not */
  waiting?: ReactNode;
  onBackground?: () => void;
  className?: string;
  children?: ReactNode;
  /** the drawing options (dynamicsDraw.ts: loops, layout, per-row; the Blocks view's values, live unless none) */
  draw?: DynamicsDraw;
  /** sized to the drawing: the canvas as tall as the drawing at the scale its width allows (full size, or as small as
   *  the width needs), at most this many pixels (then fitted to that height too: never a part of it outside its box) */
  grow?: number;
  /** drawn still, fitted (the owner, 2026-12-06: a diagram on a page is a figure; "I don't really know how valuable it is
   *  to be able to pan/zoom within a diagram ... might make more sense to make it a pop-up dialog that has pan/zoom"):
   *  no pan, no zoom, no zoom box; a click on a part still opens it, a click anywhere else (or Enter) calls this, the
   *  dialog with the drawing large */
  onEnlarge?: () => void;
  /** taken up at once (the large drawing in its dialog): the wheel zooms and a drag pans without a click first */
  takenUp?: boolean;
}

/** The room the fit leaves under a drawing (the zoom box) and at its sides; under a still drawing, a little. */
const FOOT = 60, SIDES = 40, STILL_FOOT = 12;

/** What a click on a still drawing that is a part's own does (opens it), not the dialog. */
const PART = ".node, .edge, .sys-btn, .hull text, a, button";

export function exportSvg(svg: SVGSVGElement | null, file: string) {
  if (!svg) return;
  const copy = svg.cloneNode(true) as SVGSVGElement;
  const b = svg.querySelector<SVGGElement>(".viewport")?.getBBox();
  copy.querySelector(".viewport")?.removeAttribute("transform");
  copy.removeAttribute("data-zoom");            // (saved at full size: every mark drawn, not the names of small zoom)
  if (b) copy.setAttribute("viewBox", `${b.x - 14} ${b.y - 14} ${b.width + 28} ${b.height + 28}`);
  copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  const css = [...document.styleSheets].flatMap((s) => { try { return [...s.cssRules].map((r) => r.cssText); } catch { return []; } }).join("\n");
  const style = document.createElementNS("http://www.w3.org/2000/svg", "style");
  style.textContent = css;
  copy.prepend(style);
  const url = URL.createObjectURL(new Blob([copy.outerHTML], { type: "image/svg+xml" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: file });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** The Blocks view at small zoom (block-symbols section 4, identity before law): below 60 % a block's box holds its
 *  name, not its mark and word; below 35 % its caption band goes too. */
export const zoomClass = (k: number): string | undefined => (k < 0.35 ? "tiny" : k < 0.6 ? "small" : undefined);

/** Where a viewer's Values (on or off) is kept for a diagram: by what it draws. */
export const valuesKey = (scope: string) => `ergostat:blocks-values:${scope}`;

export function DiagramCanvas({ g, view, acts, show = "", scope, labelledBy, file, fitTop = 80, waiting, onBackground, className, children, draw, grow, plain = false, onEnlarge, takenUp = false }: DiagramCanvasProps) {
  const still = !!onEnlarge;
  const perRow = draw?.layout === "snake" ? Number(draw["per-row"]) || 4 : 0;
  const snake = useMemo(() => (perRow ? { perRow } : undefined), [perRow]);
  // the Blocks view's values (owner, 2026-12-02: on, like the stocks diagram, and a toggle): the panel's `values` its
  // default (live unless none), the viewer's Values overriding it, kept for this diagram in this browser (kept.ts:
  // nothing kept, nothing breaks); off, the textbook drawing alone, as it was
  const [chosen, setChosen] = useState<boolean | null>(() => keptGet<boolean>(valuesKey(scope)));
  useEffect(() => { setChosen(keptGet<boolean>(valuesKey(scope))); }, [scope]);
  // (a reduced drawing, plain: no signals named on its wires, so no values under them and no Values to offer)
  // (the same on all three diagrams, the owner's 2026-12-03: off is the symbols alone, a stock's level, a flow's rate
  //  and a state's count and stay left out as the signals' values are)
  const values = !plain && (chosen ?? draw?.values !== "none");
  const toggleValues = () => { setChosen(!values); keptSet(valuesKey(scope), !values); };
  const laid = useDiagramLayout(g, view, show, snake, values);
  const { key, error } = laid;
  const sparks = view === "dynamics" && draw?.spark === "level";
  // (spark: level: each stock's level under the drawing, its room laid under the layout so Fit takes it in)
  const lay = useMemo(() => (sparks && laid.lay ? withSparks(laid.lay, g) : laid.lay), [laid.lay, sparks]); // eslint-disable-line react-hooks/exhaustive-deps
  const svgRef = useRef<SVGSVGElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const pz = usePanZoom(svgRef, wrapRef, scope);
  useEffect(() => { if (takenUp) pz.setActive(true); }, [takenUp]); // eslint-disable-line react-hooks/exhaustive-deps
  const fittedFor = useRef("");
  const [tall, setTall] = useState<number | null>(null);
  /** The room the fit leaves under the drawing: the zoom box's when it is drawn over the canvas, little when it is laid
   *  under it (a narrow screen); and the height of what is laid in the box beside the canvas (that zoom box). */
  const chrome = (): { foot: number; beside: number } => {
    const wrap = wrapRef.current, svg = svgRef.current, zoom = wrap?.querySelector<HTMLElement>(":scope > .zoom");
    if (still) return { foot: STILL_FOOT, beside: 0 };
    const over = !zoom || getComputedStyle(zoom).position === "absolute";
    return { foot: over ? FOOT : 12, beside: wrap && svg && wrap.clientHeight ? Math.max(0, wrap.clientHeight - svg.clientHeight) : 0 };
  };
  /** the canvas's height for the drawing ``b`` when it is sized (grow): the drawing at the scale its width allows */
  const heightFor = (b: ReturnType<typeof boundsOf>, foot: number, beside: number): number | undefined => {
    if (!grow || !b) return undefined;
    const W = (svgRef.current?.getBoundingClientRect().width || 0) - SIDES;
    const k = Math.min(1, W / Math.max(b.width, 1));
    return Math.round(Math.min(grow - beside, Math.max(fitTop + foot + 48, b.height * k + fitTop + foot)));
  };
  /** the room at the top the fit leaves: fitTop, or more when what is drawn over the canvas (a toolbar that wrapped to
   *  two lines, say) reaches lower, so the drawing's top-left is never under it */
  const topRoom = (): number => {
    const over = wrapRef.current?.querySelector<HTMLElement>(":scope > .toolbar");
    return over && getComputedStyle(over).position === "absolute" ? Math.max(fitTop, over.offsetTop + over.offsetHeight + 12) : fitTop;
  };
  const showWhole = (b: ReturnType<typeof boundsOf>) => {
    const { foot, beside } = chrome();
    const h = heightFor(b, foot, beside);
    if (h != null) setTall(h + beside);
    pz.fit(b, topRoom(), h, foot);
  };
  useEffect(() => {
    if (!lay) return;
    if (fittedFor.current !== scope || !pz.moved.current) {
      showWhole(boundsOf(lay));
      fittedFor.current = scope;
    }
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  // its box resized (the page laid out again, the window narrowed, a dialog beside it): shown whole again, unless the
  // reader moved it by hand
  const layNow = useRef(lay);
  layNow.current = lay;
  const wholeNow = useRef(showWhole);
  wholeNow.current = showWhole;
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg || typeof ResizeObserver === "undefined") return;
    let had = "", raf = 0;
    const ro = new ResizeObserver((es) => {
      const r = es[0]?.contentRect;
      const now = r ? `${Math.round(r.width)}x${Math.round(r.height)}` : "";
      if (!r || now === had) return;
      const first = !had;
      had = now;
      if (first || !layNow.current || pzNow.current.moved.current) return;
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => wholeNow.current(boundsOf(layNow.current)));
    });
    ro.observe(svg);
    return () => { ro.disconnect(); cancelAnimationFrame(raf); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // a dialog opened about a part (components/Dialog.tsx): the canvas narrows, its zoom kept (never fitted again), and
  // the part is panned into view when the narrowing hid it
  const pzNow = useRef(pz);
  pzNow.current = pz;
  useEffect(() => {
    const reveal = (ev: Event) => {
      const id = (ev as CustomEvent<string>).detail;
      const svg = svgRef.current;
      const el = id && svg ? svg.querySelector(`[data-id="${CSS.escape(id)}"]`) : null;
      if (!svg || !el) return;
      const c = svg.getBoundingClientRect(), b = el.getBoundingClientRect();
      const pad = 24;
      const dx = b.right > c.right - pad ? c.right - pad - b.right : b.left < c.left + pad ? c.left + pad - b.left : 0;
      const dy = b.bottom > c.bottom - pad ? c.bottom - pad - b.bottom : b.top < c.top + pad ? c.top + pad - b.top : 0;
      if (dx || dy) { pzNow.current.moved.current = true; pzNow.current.panBy(dx, dy); }
    };
    window.addEventListener("ergostat:reveal", reveal);
    return () => window.removeEventListener("ergostat:reveal", reveal);
  }, []);
  const empty = emptyText(g, view);

  return (
    <div ref={wrapRef} className={`canvas-wrap${pz.active && !still ? " pz-on" : ""}${still ? " canvas-still" : ""}${grow ? " canvas-sized" : ""}${!values && !plain ? " values-off" : ""}${className ? ` ${className}` : ""}`}
      style={grow ? { height: tall ?? Math.min(grow, 240) } : undefined}>
      <svg ref={svgRef} tabIndex={0} className={`canvas${view === "dynamics" ? " sd" : view === "blocks" ? " bd" : ""}`} aria-labelledby={labelledBy}
        {...(still ? { onKeyDown: (ev: React.KeyboardEvent<SVGSVGElement>) => { if (ev.target === ev.currentTarget && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); onEnlarge!(); } } } : pz.handlers)}
        aria-description={still ? "Click, or press Enter, to open the diagram large, to pan and zoom it; click a part to open it"
          : pz.active ? "Panning and zooming: the wheel zooms, a drag or the arrows pan, Esc lets go" : "Click, or press Enter, to pan and zoom the diagram"}
        data-zoom={view === "blocks" ? zoomClass(pz.view.k) : undefined} data-still={still ? "" : undefined}
        onClick={(ev) => {
          if (still) { if (!(ev.target as Element).closest?.(PART)) onEnlarge!(); return; }
          if (ev.target === ev.currentTarget) onBackground?.();
        }}>
        <g className="viewport" transform={`translate(${pz.view.x},${pz.view.y}) scale(${pz.view.k})`}>
          {lay && g && !empty && (view === "blocks" ? <BlocksDrawing g={g} lay={lay} acts={acts} values={values} mark={(draw as any)?.mark}
            zoom={Math.round(pz.view.k * 20) / 20} />
            : view === "process" ? <ProcessDrawing g={g} lay={lay} acts={acts} show={show} />
              : <DynamicsDrawing g={g} lay={lay} acts={acts} draw={draw} />)}
        </g>
      </svg>
      {children}
      {/* (a still figure: its Values alone, over its corner on hover or focus, the drawing's one layer to reveal) */}
      {still && !plain && <div className="zoom zoom-still">
        <button type="button" className="diagram-values" aria-pressed={values} onClick={toggleValues}
          title={values ? "Hide each signal's value now: the symbols alone" : "Show each signal's value now under its symbol"}>Values</button>
      </div>}
      {!still && <div className="zoom">
        <span className="panhint" aria-hidden="true">{pz.active ? "scroll zooms, drag pans · Esc" : "click to pan and zoom"}</span>
        <button type="button" className="z" title="Zoom out" aria-label="Zoom out" onClick={() => { pz.setActive(true); pz.zoomBy(1 / 1.2); }}>−</button>
        <button type="button" title="Show it whole" onClick={() => showWhole(boundsOf(lay))}>Fit</button>
        <button type="button" className="z" title="Zoom in" aria-label="Zoom in" onClick={() => { pz.setActive(true); pz.zoomBy(1.2); }}>+</button>
        {!plain && (
          <>
            <span className="sep" />
            <button type="button" className="diagram-values" aria-pressed={values} onClick={toggleValues}
              title={values ? "Hide each signal's value now: the symbols alone" : "Show each signal's value now under its symbol"}>Values</button>
          </>
        )}
        {file && (
          <>
            <span className="sep" />
            <button type="button" title="Save the diagram as an SVG file" onClick={() => exportSvg(svgRef.current, file)}>Export SVG</button>
          </>
        )}
      </div>}
      {!g && waiting && <div className="empty" aria-busy={waiting === "Loading…" || undefined}>{waiting}</div>}
      {empty && <div className="empty">{empty}</div>}
      {error && <div className="empty">The layout failed: {error}</div>}
    </div>
  );
}
