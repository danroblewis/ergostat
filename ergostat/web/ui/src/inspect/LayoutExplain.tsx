/* The explain overlay: on each panel the solver placed, a margin note saying why it is there, what it is worth (the
   page's score without it, lib/layout/trace.ts) and what placed it; a panel there for little reason is marked so, so it
   is not mistaken for something to comment on. An INSPECTION TOOL like devtools (inspect/explain.ts): drawn over the
   page, never a panel, never on a dashboard, off unless asked. Textbook look (invariant 13): grey ink, a hairline, no
   chips, no colour. */

import { useEffect, useLayoutEffect, useState, type RefObject } from "react";
import type { SolveTrace } from "../lib/layout/trace";
import "./explain.css";

type Box = { id: string; top: number; left: number; width: number; height: number };

export function LayoutExplain({ trace, root }: { trace: SolveTrace; root: RefObject<HTMLElement | null> }) {
  const [boxes, setBoxes] = useState<Box[]>([]);
  const [tick, setTick] = useState(0);
  useLayoutEffect(() => {
    const el = root.current;
    if (!el) return;
    const at = el.getBoundingClientRect();
    const out: Box[] = [];
    for (const id of Object.keys(trace.panels)) {
      const a = el.querySelector<HTMLElement>(`article[data-panel="${CSS.escape(id)}"]`);
      if (!a) continue;
      const r = a.getBoundingClientRect();
      out.push({ id, top: r.top - at.top, left: r.left - at.left, width: r.width, height: r.height });
    }
    setBoxes(out);
  }, [trace, tick, root]);
  useEffect(() => {
    const el = root.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    // (the panels grow as their answers come: measured again whenever the page's size changes)
    const ro = new ResizeObserver(() => setTick((t) => t + 1));
    ro.observe(el);
    el.querySelectorAll("article[data-panel]").forEach((a) => ro.observe(a));
    return () => ro.disconnect();
  }, [root, trace]);
  return (
    <div className="explain-layer" aria-label="Why this layout (explain)">
      {boxes.map((b) => {
        const l = trace.panels[b.id];
        return (
          <div key={b.id} className={`explain-box${l.low ? " is-low" : ""}`} style={{ top: b.top, left: b.left, width: b.width, height: b.height }}>
            {/* (a margin note in the gap above the panel: its headline always, the rest on hover or focus) */}
            <div className={`explain-note${l.low ? " explain-low" : ""}`} data-explain={b.id} tabIndex={0}>
              <div className="explain-head">{l.note[0]}</div>
              <div className="explain-more">{l.note.slice(1).map((s, i) => <div key={i}>{s}</div>)}</div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
