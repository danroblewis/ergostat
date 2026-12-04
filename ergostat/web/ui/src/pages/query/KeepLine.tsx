import { useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { Button, Select } from "../../components";
import type { PanelDef } from "../../components/panels/types";
import { WIDTH_WORDS, WIDTHS, type Width } from "../../lib/arrange";
import { useCanvasDrag } from "./building";

/* The keep line (docs/stories/12-building-a-dashboard-on-the-query-page.md, G2): under the answer drawn, the panel
   being built made a real one. Its name (required, D16; guessed from the query and selected, so typing replaces it),
   its kind said, not chosen (the `as` names it: "drawn by Diagram, from as control"), More (its caption, its words
   when empty, its size), the handle ⠿ that drags it onto the canvas below, and Put on the dashboard (the keyboard's
   way, and anyone's who would rather not drag), which opens a canvas when none is open. */

export interface Kept {
  name: string;
  says: string;
  empty: string;
  size: Width;
}

export function KeepLine({ kept, setKept, kindWords, takesEmpty, make, query, canvasOpen }: {
  kept: Kept; setKept: (k: Kept) => void;
  /** the kind in words: "drawn by Diagram, from as control" */
  kindWords: string;
  /** its kind has words for when there are no rows (`draw.empty`) */
  takesEmpty: boolean;
  /** the panel as it would be put on the dashboard */
  make: () => PanelDef;
  /** the query, said in the line while the canvas is open (kept in view as the canvas scrolls under it) */
  query: string;
  canvasOpen: boolean;
}) {
  const canvas = useCanvasDrag();
  const name = useRef<HTMLInputElement>(null);
  const [more, setMore] = useState(false);
  const set = (k: Partial<Kept>) => setKept({ ...kept, ...k });
  const missing = !kept.name.trim();
  /* held over the canvas, its height told to the page (--keep-h), so the canvas's edit bar sticks just under it: the
     two stacked, nothing between them or under them peeking out */
  const line = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = line.current, page = el?.closest<HTMLElement>(".query-page");
    if (!el || !page || !canvasOpen) return;
    const tell = () => page.style.setProperty("--keep-h", `${el.getBoundingClientRect().height}px`);
    tell();
    const seen = new ResizeObserver(tell);
    seen.observe(el);
    return () => { seen.disconnect(); page.style.removeProperty("--keep-h"); };
  }, [canvasOpen]);
  const drag = (e: ReactPointerEvent<HTMLElement>) => {
    if (!canvas || missing) return;
    canvas.drag(() => [make()], e);
  };
  return (
    <div ref={line} className={`query-keep${canvasOpen ? " is-held" : ""}`} role="group" aria-label="Keep it as a panel" data-testid="keep-line">
      <div className="query-keep-row">
        <button type="button" className="dash-grab" aria-label="Drag it onto the dashboard"
          title={missing ? "Name it first" : canvasOpen ? "Drag it onto the dashboard below" : "Open a dashboard below, then drag it there"}
          disabled={missing || !canvasOpen} onPointerDown={drag}>⠿</button>
        <label className="query-keep-name">Name{" "}
          <input ref={name} aria-label="Its name" value={kept.name} onFocus={(e) => e.currentTarget.select()}
            onChange={(e) => set({ name: e.target.value })} placeholder="what it answers" />
        </label>
        <span className="muted small" data-testid="keep-kind">{kindWords}</span>
        <Button variant="ghost" aria-expanded={more} onClick={() => setMore(!more)}>{more ? "▾" : "▸"} More</Button>
        <Button disabled={missing} onClick={() => canvas?.put([make()])}
          title={canvasOpen ? "Put it at the end of the dashboard below (unsaved until its Save)" : "Open a dashboard below, with it at its end"}>Put on the dashboard</Button>
        {missing && <span className="muted small" role="status">Name it to keep it.</span>}
        {canvasOpen && <code className="query-keep-query muted small" title={query}>{query}</code>}
      </div>
      {more && (
        <div className="query-keep-more">
          <label>Its caption (says){" "}
            <input aria-label="Its caption" value={kept.says} placeholder="{name}: {state}" onChange={(e) => set({ says: e.target.value })}
              title="The answer in words, filled from its first row: {column}, {column|number}, {#rows}" />
          </label>
          {takesEmpty && <label>Its words when empty{" "}
            <input aria-label="Its words when empty" value={kept.empty} placeholder="Nothing yet." onChange={(e) => set({ empty: e.target.value })} />
          </label>}
          <label>Its size{" "}
            <Select aria-label="Its size" value={kept.size} onChange={(e) => set({ size: e.target.value as Width })}
              options={WIDTHS.map((w) => ({ value: w, label: WIDTH_WORDS[w] }))} />
          </label>
        </div>
      )}
    </div>
  );
}

/** The handle on a bare slice's section heading (story 11 draws the sections; this is story 12's hook, row 6): drags
 *  that section onto the canvas as a panel, or (Enter, a click) puts it at the canvas's end. Nothing outside the
 *  Query page. */
export function SectionHandle({ make, label }: { make: () => PanelDef[]; label: string }) {
  const canvas = useCanvasDrag();
  if (!canvas) return null;
  return (
    <button type="button" className="dash-grab" aria-label={`Drag ${label} onto the dashboard`} data-testid="section-handle"
      title="Drag it onto the dashboard below (a click puts it at its end)"
      onPointerDown={(e) => canvas.drag(make, e)}
      onClick={(e) => { if (e.detail === 0) canvas.put(make()); }}>⠿</button>
  );
}
