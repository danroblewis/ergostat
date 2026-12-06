/* The page's panels' facts, registered by the page that laid them out (DashboardView, the Query page's slices), so the
   drawn page can be held to its prediction in the browser: `window.ergostatElements.compare()` measures each panel,
   predicts it at its drawn width in the form the page draws there, and compares (compare.ts). DOM side. */

import { choose, type Kind } from "../../vocabulary";
import type { PanelFacts } from "../description";
import { compareElements, type Match } from "./compare";
import { measurePage } from "./measure";
import { predictElements } from "./predict";

const FACTS = new Map<string, PanelFacts>();

/** A page's panels' facts (replacing what an earlier render registered under the same ids). */
export function registerFacts(facts: PanelFacts[]): void { for (const f of facts) FACTS.set(f.id, f); }
export const registeredFacts = (id: string) => FACTS.get(id);

/** Every drawn panel whose facts are registered: measured, predicted, compared. */
export function compareRegistered(): (Match & { width: number })[] {
  const out: (Match & { width: number })[] = [];
  for (const meas of measurePage()) {
    const f = FACTS.get(meas.panel) ?? (meas.section ? FACTS.get(meas.section) : undefined);
    if (!f || !f.cfg || !f.stats) continue;
    const kind = (f.kind === "graph" ? "diagram" : f.kind) as Kind;
    // (the gestures it writes with, as the page geometry gives them: a drag over time, a click)
    const cfg = { ...f.cfg, writes: { click: f.emits.some((e) => e.gesture === "click") ? "picked" : null, drag: f.emits.some((e) => e.gesture === "drag") } };
    const w = meas.box[2];
    let form: string;
    try { form = choose(kind, cfg, f.stats, w, null, true).id; } catch { continue; }
    const pred = { panel: f.id, kind, form, box: meas.box, source: "predicted" as const, elements: predictElements(kind, form, cfg, f.stats, f.echars || {}, w) };
    out.push({ ...compareElements(pred, meas), width: w });
  }
  return out;
}
