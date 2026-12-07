import { useCallback, useEffect, useRef, useState, type RefObject } from "react";

/* Pan and zoom over an svg (interact.js's panZoom, without the marquee, the drags of parts and the edge hint):
   the wheel zooms about the pointer (with Ctrl or a pinch, or always), a drag on the background pans, Fit shows it all.
   ``moved`` says the view was moved by hand, so a refresh does not fit again.
   Only once it is taken up (the owner, 2026-12-06: "the diagram should need to be clicked once to get it into the
   pan/zoom mode, clicking outside of it should remove the pan/zoom mode"): until then the wheel and a touch's drag
   scroll the page over it as over anything else. A click (or a tap) in it takes it up, a part clicked still doing what
   it does; Enter or Space on it does too, then the arrows pan and + and − zoom. A click outside ``box`` (the canvas and
   its controls) or Esc lets it go. */
export interface View { x: number; y: number; k: number }

/** The drawing taken up now, by what it draws (its canvas's scope): kept across the canvas being drawn again (the page
 *  laid out anew as a dialog opened beside it), so it stays taken up until let go. */
let takenUp: string | null = null;

export function usePanZoom(svgRef: RefObject<SVGSVGElement | null>, box?: RefObject<HTMLElement | null>, scope = "") {
  const [view, setView] = useState<View>({ x: 0, y: 0, k: 1 });
  const drag = useRef<{ x: number; y: number; vx: number; vy: number; moved: boolean } | null>(null);
  const moved = useRef(false);
  const [active, setActive0] = useState(() => !!scope && takenUp === scope);
  const on = useRef(false);
  on.current = active;
  const setActive = useCallback((a: boolean) => {
    setActive0(a);
    if (a) takenUp = scope || null;
    else if (takenUp === scope) takenUp = null;
  }, [scope]);

  // let go: a press anywhere outside it (in the page, a dialog, the nav), or Esc
  useEffect(() => {
    if (!active) return;
    const within = (t: EventTarget | null) => t instanceof Node && !!(box?.current ?? svgRef.current)?.contains(t);
    const down = (ev: PointerEvent) => { if (!within(ev.target)) setActive(false); };
    const key = (ev: KeyboardEvent) => { if (ev.key === "Escape") setActive(false); };
    document.addEventListener("pointerdown", down, true);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("pointerdown", down, true); document.removeEventListener("keydown", key); };
  }, [active, box, svgRef, setActive]);

  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const wheel = (ev: WheelEvent) => {
      if (!on.current) return;                  // (not taken up: the page scrolls)
      ev.preventDefault();
      const r = svg.getBoundingClientRect();
      const px = ev.clientX - r.left, py = ev.clientY - r.top;
      const f = Math.exp(-ev.deltaY * (ev.ctrlKey ? 0.01 : 0.0015));
      moved.current = true;
      setView((v) => {
        const k = Math.min(8, Math.max(0.05, v.k * f));
        return { k, x: px - ((px - v.x) * k) / v.k, y: py - ((py - v.y) * k) / v.k };
      });
    };
    svg.addEventListener("wheel", wheel, { passive: false });
    return () => svg.removeEventListener("wheel", wheel);
  }, [svgRef]);

  const onPointerDown = useCallback((ev: React.PointerEvent<SVGSVGElement>) => {
    if (ev.button !== 0) return;
    if (!on.current) { setActive(true); return; }   // (the first press takes it up; a part pressed still opens on its click)
    if ((ev.target as Element).closest(".node, .edge, .sys-btn, .hull text")) return;
    setView((v) => { drag.current = { x: ev.clientX, y: ev.clientY, vx: v.x, vy: v.y, moved: false }; return v; });
    (ev.currentTarget as Element).setPointerCapture?.(ev.pointerId);
  }, [setActive]);
  const onPointerMove = useCallback((ev: React.PointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (!d) return;
    const dx = ev.clientX - d.x, dy = ev.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 3) return;
    d.moved = true; moved.current = true;
    setView((v) => ({ ...v, x: d.vx + dx, y: d.vy + dy }));
  }, []);
  const onPointerUp = useCallback(() => { drag.current = null; }, []);

  /** Show the box ``b`` whole, centred, at most at full size (the owner, 2026-12-06: "components should render without
   *  anything overflowed": never a part of it outside the canvas to pan to). ``h`` is the canvas's height when it is
   *  being sized to the drawing and is not yet laid out at it. */
  const fit = useCallback((b: { x: number; y: number; width: number; height: number } | null, top = 80, h?: number, foot = 60) => {
    const svg = svgRef.current;
    if (!svg || !b) return;
    const r = svg.getBoundingClientRect();
    const W = Math.max(1, r.width - 40), H = Math.max(1, (h ?? r.height) - top - foot);
    const k = Math.min(1, W / Math.max(b.width, 1), H / Math.max(b.height, 1));
    moved.current = false;
    setView({ k, x: 20 + (W - b.width * k) / 2 - b.x * k, y: top + (H - b.height * k) / 2 - b.y * k });
  }, [svgRef]);

  const zoomBy = useCallback((f: number) => {
    const svg = svgRef.current;
    const r = svg?.getBoundingClientRect();
    const px = (r?.width || 0) / 2, py = (r?.height || 0) / 2;
    moved.current = true;
    setView((v) => { const k = v.k * f; return { k, x: px - ((px - v.x) * k) / v.k, y: py - ((py - v.y) * k) / v.k }; });
  }, [svgRef]);

  /** Move the view by (dx, dy) screen pixels, its zoom kept (a part panned into view as the canvas narrows). */
  const panBy = useCallback((dx: number, dy: number) => setView((v) => ({ ...v, x: v.x + dx, y: v.y + dy })), []);

  /** The keyboard's way in: Enter or Space takes it up; taken up, the arrows pan, + and − zoom, 0 fits (``fitAll``). */
  const onKeyDown = useCallback((ev: React.KeyboardEvent<SVGSVGElement>) => {
    if (ev.target !== ev.currentTarget) return;           // (a part focused inside: its own keys)
    if (!on.current) {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); setActive(true); }
      return;
    }
    const step = 40, arrows: Record<string, [number, number]> = { ArrowLeft: [step, 0], ArrowRight: [-step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] };
    if (arrows[ev.key]) { ev.preventDefault(); moved.current = true; const [dx, dy] = arrows[ev.key]; setView((v) => ({ ...v, x: v.x + dx, y: v.y + dy })); }
    else if (ev.key === "+" || ev.key === "=") { ev.preventDefault(); zoomBy(1.2); }
    else if (ev.key === "-" || ev.key === "_") { ev.preventDefault(); zoomBy(1 / 1.2); }
  }, [zoomBy, setActive]);

  return { view, fit, zoomBy, panBy, moved, active, setActive,
    handlers: { onPointerDown, onPointerMove, onPointerUp, onPointerCancel: onPointerUp, onKeyDown } };
}
