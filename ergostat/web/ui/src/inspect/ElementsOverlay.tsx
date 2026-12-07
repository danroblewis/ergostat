/* The elements overlay: with `ergostat.explain` = "elements", every panel's visual elements boxed as the eye models
   read them (lib/layout/elements: measured from the drawn page). A DEBUG view like devtools: drawn over the page,
   never a panel, off unless asked. Greyscale: a container dashed, a leaf a hairline, the answer heavier, and an element
   drawn red or amber said by its box's weight, never a hue of the overlay's own. Template ink (a title, a note written in
   the configuration, a column's heading, an axis' words: features.ts TEMPLATE_ROLES) is hatched, the data's left
   clear, and the status line says the page's data-ink (data ink / all ink, by area).

   Also installs `window.ergostatElements` (always, it costs nothing until called): `measure()` every panel's measured
   elements, `panel(el)` one; `compare()` each panel whose facts the page registered, measured against predicted
   (lib/layout/elements/registry.ts). Tests and the eye models' fitting scripts read the page through it. */

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useLocation } from "react-router-dom";
import { measureChrome, measurePage, measurePanel } from "../lib/layout/elements/measure";
import { pageDataInk } from "../lib/layout/elements/features";
import { compareRegistered, dataInkRegistered } from "../lib/layout/elements/registry";
import { CONTAINERS, type PanelElements } from "../lib/layout/elements/types";
import { explaining, useExplainMode } from "./explain";
import "./explain.css";

declare global {
  interface Window { ergostatElements?: { measure: typeof measurePage; panel: typeof measurePanel; compare: typeof compareRegistered; dataInk: typeof dataInkRegistered } }
}
if (typeof window !== "undefined") window.ergostatElements = { measure: measurePage, panel: measurePanel, compare: compareRegistered, dataInk: dataInkRegistered };

export function ElementsOverlay() {
  const on = useExplainMode() === "elements";
  const { pathname } = useLocation();
  const [panels, setPanels] = useState<PanelElements[]>([]);
  const [chrome, setChrome] = useState<PanelElements | null>(null);
  useEffect(() => {
    if (!on) { setPanels([]); return; }
    let timer = 0;
    const again = () => {
      window.clearTimeout(timer);
      // (measured once the page has settled: its answers arrive and redraw for a while)
      timer = window.setTimeout(() => {
        const ps = measurePage(), ch = measureChrome();
        setPanels(ps);
        setChrome(ch);
        const n = ps.reduce((a, p) => a + p.elements.length, 0);
        const di = pageDataInk(ch ? [...ps, ch] : ps), dp = pageDataInk(ps);
        if (ps.length) explaining(`elements: ${n} in ${ps.length} panels (measured from the drawn page); data-ink ${Math.round(100 * di.ratio)}% of the page's ink, `
          + `${Math.round(100 * dp.ratio)}% inside its panels; template ink hatched (its words ${Math.round(100 * (di.words.all - di.words.data) / Math.max(1, di.all))}% of all ink)`);
      }, 250);
    };
    again();
    const main = document.getElementById("main") || document.body;
    const mo = new MutationObserver(again);
    mo.observe(main, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-paints", "d", "class", "style"] });
    window.addEventListener("resize", again);
    return () => { window.clearTimeout(timer); mo.disconnect(); window.removeEventListener("resize", again); };
  }, [on, pathname]);
  if (!on || !panels.length) return null;
  return createPortal(
    <div className="elements-layer" aria-hidden="true" data-testid="elements-overlay">
      {panels.flatMap((p) => p.elements.map((e) => {
        const c = CONTAINERS.has(e.role);
        const template = !c && e.role !== "brush" && (!e.data || e.dataChars === 0);
        return <div key={`${p.panel}|${e.id}`} className={`elements-box${c ? " is-container" : ""}${e.answer ? " is-answer" : ""}${e.hue ? " is-hued" : ""}${template ? " is-template" : ""}`}
          data-role={e.role} data-ink={c ? undefined : template ? "template" : "data"} style={{ left: p.box[0] + e.box[0], top: p.box[1] + e.box[1], width: Math.max(1, e.box[2]), height: Math.max(1, e.box[3]) }} />;
      }))}
      {/* (outside the panels: the page's own heads and lines, measure.ts measureChrome; a class of its own, so the panels'
          boxes are counted alone) */}
      {chrome?.elements.map((e) => <div key={`page|${e.id}`} className={`elements-chrome${e.data ? "" : " is-template"}`} data-role={e.role}
        style={{ left: chrome.box[0] + e.box[0], top: chrome.box[1] + e.box[1], width: Math.max(1, e.box[2]), height: Math.max(1, e.box[3]) }} />)}
    </div>,
    document.body,
  );
}
