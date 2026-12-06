/* The page's questions (ARCHITECTURE §4.1, the shared substrate's second structure): what a reader comes to the page
   to answer, each with the panels that answer it and a weight. Every per-question term (F_q, A_q, E_q) is summed over
   these, weighted by w_q.

   Where they come from, today: the page's base query's questions, as ergostat/modelquery/candidates.py derives them
   (each candidate panel's `view` is the id of the question it answers: goals, decisions, purpose, ...), and, for a
   panel the YAML wrote that answers none of them, a question of its own (`panel:<id>`, "derived per panel", §4.1).
   All of them are INFERRED (no page writes `questions:` yet): the weakest input of every per-question term
   (eye-saliency §13.7), said so on each. Weights are the panels' importance (facts.ts, a PLACEHOLDER rule of thumb by
   role) until the question set carries its own. */

import type { LayoutDescription, PanelFacts } from "./description";

export interface Question {
  /** the candidate's id (candidates.py), or `panel:<id>` */
  id: string;
  /** w_q */
  weight: number;
  /** every panel that could answer it (given or candidate), the best first */
  panels: string[];
  /** those on this layout's grid (placed), the best first: its answering panels here */
  answering: string[];
  /** folded into "More on this page" (one gesture away) */
  folded: string[];
  source: "candidates" | "panel";
  provenance: "inferred" | "declared";
}

/** The questions of a page, over every panel the search may use (`all`), answered on layout `d`. Deterministic: sorted
 *  by weight, then id. */
export function questionsOf(d: LayoutDescription, all: PanelFacts[]): Question[] {
  const by = new Map<string, PanelFacts[]>();
  for (const p of all) {
    if (p.head || p.silent) continue;
    const q = p.view ? p.view : p.origin === "given" ? `panel:${p.id}` : null;
    if (!q) continue;
    by.set(q, [...(by.get(q) || []), p]);
  }
  const folded = new Set(d.folded);
  const out: Question[] = [];
  for (const [id, ps] of by) {
    const sorted = [...ps].sort((a, b) => b.importance - a.importance || a.yaml - b.yaml || (a.id < b.id ? -1 : 1));
    const ids = sorted.map((p) => p.id);
    out.push({ id, weight: Math.max(0, ...sorted.filter((p) => !p.empty).map((p) => p.importance)), panels: ids,
      answering: ids.filter((i) => d.placed[i]), folded: ids.filter((i) => folded.has(i)),
      source: id.startsWith("panel:") ? "panel" : "candidates", provenance: "inferred" });
  }
  return out.sort((a, b) => b.weight - a.weight || (a.id < b.id ? -1 : 1));
}
