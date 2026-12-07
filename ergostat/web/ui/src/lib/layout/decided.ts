/* A constraint solver's decision laid out (solve.ts with `decision`): each panel the solver drew as another rendering
   the Bible allows it (alts.ts) laid out as that one (its kind, options and vocabulary stats), and the layout told which,
   so the page draws it so. Shared by the backends (asp/, z3/). Pure. */

import type { Page } from "./description";
import { altsOf, asAlt } from "./alts";
import { solve, type Decision, type Layout, type SolveOptions } from "./solve";

export function laidOut(page: Page, d: Decision, o: { scoring?: SolveOptions["scoring"]; why?: boolean } = {}): Layout & { components?: Decision["components"] } {
  const comps = d.components || {};
  const panels = page.panels.map((p) => {
    const c = comps[p.id];
    if (!c) return p;
    const alts = altsOf(p);
    const i = alts.findIndex((a) => !a.own && a.kind === c.kind && JSON.stringify(a.draw) === JSON.stringify(c.draw));
    return i < 0 ? p : { ...asAlt(p, alts[i], i), id: p.id };
  });
  const layout = solve({ ...page, panels }, { budget: 0, decision: d, scoring: o.scoring, why: o.why }) as Layout & { components?: Decision["components"] };
  if (Object.keys(comps).length) {
    layout.components = comps;
    layout.log = [...layout.log, `drawn as another rendering the Bible allows: ${Object.entries(comps).map(([id, c]) => `${id} as ${c.kind}${Object.keys(c.draw).length ? ` (${JSON.stringify(c.draw)})` : ""}`).join("; ")}`];
  }
  return layout;
}
