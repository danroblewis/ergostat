import { createContext, useContext, useEffect, useRef, useState } from "react";

/* A panel's measured size, and the rendering each general component chooses by it (Design Bible §5.7, owner,
   2026-12-05: "panels dynamically adjust their rendering format based on their size"). The frame (PanelView's
   PanelFrame) measures its own width as it is drawn and resized; a component reads it with `usePanelFit` and draws
   itself whole, narrow or tiny. A panel's `draw: {adapt: false}` keeps it whole at any size. Unmeasured (before the
   first layout, a test without layout): whole, never a flash of the small form. */

/** The breakpoints, in CSS pixels of the panel's own width (stated in the Design Bible §5.7). */
export const TINY = 260;        // below: a table is its count, a stat tile drops its sparkline
export const NARROW = 420;      // below: a time chart is a sparkline a series with its last value; a table its key columns; bars only their measure
export const ROOMY = 560;       // below: a diagram is drawn reduced (no values or names on its wires)

export type Fit = "whole" | "narrow" | "tiny";

/** The panel's measured width (null: not measured yet). */
export const PanelWidth = createContext<number | null>(null);

/** How a component in this panel draws itself: whole, narrow or tiny, by its measured width; `adapt` false: whole. */
export function fitOf(w: number | null, adapt?: unknown): Fit {
  if (adapt === false || w == null || w <= 0) return "whole";
  return w < TINY ? "tiny" : w < NARROW ? "narrow" : "whole";
}

/** This panel's fit (inside its frame). */
export function usePanelFit(adapt?: unknown): Fit {
  return fitOf(useContext(PanelWidth), adapt);
}

/** Whether this panel has room for a diagram's labels on its wires (at least ROOMY wide, or unmeasured). */
export function useRoomy(adapt?: unknown): boolean {
  const w = useContext(PanelWidth);
  return adapt === false || w == null || w <= 0 || w >= ROOMY;
}

/** Measures an element's width as it is laid out and resized (rounded to 10 px: a change of a pixel draws nothing). */
export function useMeasuredWidth<T extends HTMLElement>() {
  const ref = useRef<T | null>(null);
  const [w, setW] = useState<number | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((es) => {
      const x = Math.round((es[0]?.contentRect.width ?? 0) / 10) * 10;
      setW((old) => (old === x ? old : x));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}
