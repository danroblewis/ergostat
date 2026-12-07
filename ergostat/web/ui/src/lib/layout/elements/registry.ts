/* The page's panels' facts, registered by the page that laid them out (DashboardView, the Query page's slices), so the
   drawn page can be held to its prediction in the browser: `window.ergostatElements.compare()` measures each panel,
   predicts it at its drawn width in the form the page draws there, and compares (compare.ts). DOM side. */

import { choose, type Kind } from "../../vocabulary";
import type { PanelFacts } from "../description";
import { compareElements, type Match } from "./compare";
import { measureChrome, measurePage } from "./measure";
import { pageDataInk, type PageDataInk } from "./features";
import { predictElements } from "./predict";
import type { PanelElements } from "./types";

const FACTS = new Map<string, PanelFacts>();

/** A page's panels' facts (replacing what an earlier render registered under the same ids). */
export function registerFacts(facts: PanelFacts[]): void { for (const f of facts) FACTS.set(f.id, f); }
export const registeredFacts = (id: string) => FACTS.get(id);

/** Every drawn panel whose facts are registered: measured, and predicted at its drawn width in the form the page draws
 *  there. */
export function predictedBesideMeasured(): [PanelElements, PanelElements][] {
  const out: [PanelElements, PanelElements][] = [];
  for (const meas of measurePage()) {
    const f = FACTS.get(meas.panel) ?? (meas.section ? FACTS.get(meas.section) : undefined);
    if (!f || !f.cfg || !f.stats) continue;
    const kind = (f.kind === "graph" ? "diagram" : f.kind) as Kind;
    // (the gestures it writes with, as the page geometry gives them: a drag over time, a click)
    const cfg = { ...f.cfg, writes: { click: f.emits.some((e) => e.gesture === "click") ? "picked" : null, drag: f.emits.some((e) => e.gesture === "drag") } };
    const w = meas.box[2];
    let form: string;
    try { form = choose(kind, cfg, f.stats, w, null, true).id; } catch { continue; }
    out.push([{ panel: f.id, kind, form, box: meas.box, source: "predicted", elements: predictElements(kind, form, cfg, f.stats, f.echars || {}, w) }, meas]);
  }
  return out;
}

/** Every drawn panel whose facts are registered: measured, predicted, compared. */
export function compareRegistered(): (Match & { width: number })[] {
  return predictedBesideMeasured().map(([pred, meas]) => ({ ...compareElements(pred, meas), width: meas.box[2] }));
}

/** The page's data-ink (features.ts): `page` the whole page measured (its panels and what lies outside them:
 *  measure.ts `measureChrome`), `measured` its panels alone, `chrome` outside them alone; `predicted` the panels whose
 *  facts are registered, and `measuredRegistered` those same panels measured, so the two are of one set. */
export function dataInkRegistered(): { page: PageDataInk; measured: PageDataInk; predicted: PageDataInk; measuredRegistered: PageDataInk; chrome: PageDataInk | null } {
  const pairs = predictedBesideMeasured();
  const ps = measurePage(), chrome = measureChrome();
  return { page: pageDataInk(chrome ? [...ps, chrome] : ps), measured: pageDataInk(ps), chrome: chrome ? pageDataInk([chrome]) : null,
    predicted: pageDataInk(pairs.map((x) => x[0])), measuredRegistered: pageDataInk(pairs.map((x) => x[1])) };
}
