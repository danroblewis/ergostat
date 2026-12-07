/* The page solved by a constraint solver (invariant 14, the owner, 2026-12-06: "leave several variables empty and
   solve for them"): the page's facts (model.ts, as atoms: facts.ts) and its rules (page.lp) given to clingo, an
   answer set solver (Potassco; clingo-wasm in the browser, the same rules as clingo on PyPI). The panels'
   specifications are its unknowns; it answers which panels are on the page, folded or left out, each one's form and
   span, its row and place, and the filter links. The answer is drawn as it is (solve.ts `decision`: nothing searched).

   Anytime: clingo improves its answer until it proves it the best or the deadline comes; the best so far is taken.
   Why not: a panel off the page is asked about by solving again with it required. When that is unsatisfiable, the
   rules that forbid it are found (each left out in turn while the rest still forbid it: a minimal set); when it is
   satisfiable, the first preference it would cost is said. */

import { pageModel, type PageModel } from "../model";
import type { Page } from "../description";
import { type Decision, type Layout, type SolveOptions } from "../solve";
import { laidOut } from "../decided";
import type { Conflict } from "../trace";
import { factsOf, rowsOf, RULES, type RuleName } from "./facts";
import LP from "./page.lp?raw";

/** The preferences, in the order of page.lp's levels (each answer's costs list them highest first). */
export const LEVELS: { level: number; id: string; says: string }[] = [
  { level: 23, id: "questions-3", says: "the most important questions (importance 3 and up) answered on the page" },
  { level: 22, id: "questions-2", says: "the questions of importance 2 answered on the page" },
  { level: 21, id: "questions-1", says: "the questions of importance 1 answered on the page" },
  { level: 20, id: "questions-0", says: "the least important questions answered on the page" },
  { level: 19, id: "answered", says: "every question answered, if only folded" },
  { level: 13, id: "first-3", says: "the most important answers on the first screen" },
  { level: 12, id: "first-2", says: "answers of importance 2 on the first screen" },
  { level: 11, id: "first-1", says: "answers of importance 1 on the first screen" },
  { level: 10, id: "first-0", says: "the other answers on the first screen" },
  { level: 9, id: "narrowed", says: "a filter where three or more panels vary" },
  { level: 8, id: "whole", says: "nothing left out of a form (fit steps given up)" },
  { level: 7, id: "stretch", says: "nothing stretched past what its content needs" },
  { level: 6, id: "white", says: "no white space inside a row" },
  { level: 5, id: "beside", says: "a filter right above what it narrows" },
  { level: 4, id: "length", says: "a page no longer than it needs to be" },
  { level: 3, id: "component", says: "each panel drawn as the YAML (or its question) drew it, not another rendering the Bible allows" },
  { level: 2, id: "sizes", says: "the YAML's sizes" },
  { level: 1, id: "order", says: "the order last seen here (else the YAML's)" },
];

/** The hard rules, in words (page.lp `rulename`). */
export const RULE_SAYS: Record<RuleName, string> = {
  grid: "the textbook grid: the band's spans, a few panels a row, each row filling its twelve columns (short only at a section's end)",
  scope: "a titled row's panels are one section, in rows of their own, one after another",
  head: "the page's head first, alone",
  purpose: "what the page is for is read first after the head, top left",
  purpose_first: "what the page is for is on the first screen",
  family: "one figure in parts stays together: shown or folded together, in one row, each part the same width",
  filters: "a filter's panel is on the page, keeps its gesture, sets one name, and is read before what it narrows",
  axes: "time charts under one range share their left edge and width",
  once: "the same answer is never drawn twice; a question is answered by its best panel",
  glance: "the first screen holds no more panels than a glance takes in",
  important: "every question of importance 2 or more is on the page, not folded",
};

type Witness = { Value: string[]; Costs?: number[] };
type ClingoResult = { Result: string; Call?: { Witnesses: Witness[] }[]; Calls?: number; Error?: string };
interface Clingo {
  run(program: string, models?: number, options?: string[], onModel?: (w: Witness) => void): Promise<ClingoResult>;
  restart(): Promise<void>;
}

let CLINGO: Promise<Clingo> | null = null;
/** clingo, loaded once (its own worker in the browser, about 0.9 MB of wasm gzipped). */
export function clingo(): Promise<Clingo> {
  if (!CLINGO) CLINGO = import("clingo-wasm").then(async (m) => { await m.init(); return m as unknown as Clingo; });
  return CLINGO;
}

export interface Run { result: string; best: Witness | null; firstMs: number | null; ms: number; optimal: boolean }

/** One solve: the rules, the page's facts and `extra`, the best answer found by `deadlineMs` (`optimise`: off, any
 *  answer; for a "why not", only whether there is one). */
export async function runOnce(program: string, rows: number, deadlineMs: number, optimise = true): Promise<Run> {
  const c = await clingo();
  const t0 = performance.now();
  let best: Witness | null = null, firstMs: number | null = null;
  const opts = ["-c", `rows=${rows}`, "--warn=none", "--heuristic=Domain", ...(optimise ? ["--opt-strategy=bb", "--opt-mode=opt"] : ["--opt-mode=ignore"])];
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<null>((res) => { timer = setTimeout(() => res(null), deadlineMs); });
  const r = await Promise.race([c.run(program, optimise ? 0 : 1, opts, (w) => { best = w; if (firstMs == null) firstMs = performance.now() - t0; }), timeout]);
  clearTimeout(timer);
  if (!r) await c.restart();                                     // (the deadline: clingo stopped, its best kept)
  const last = r?.Call?.[(r.Calls ?? 1) - 1]?.Witnesses;
  if (r && last && last.length) best = last[last.length - 1];
  return { result: r ? r.Result : "TIMEOUT", best, firstMs, ms: performance.now() - t0, optimal: r?.Result === "OPTIMUM FOUND" };
}

/** An atom's name and arguments (strings unquoted, numbers as numbers). */
export function atom(s: string): { name: string; args: (string | number)[] } {
  const i = s.indexOf("(");
  if (i < 0) return { name: s, args: [] };
  const args: string[] = [];
  let cur = "", q = false, depth = 0;
  for (const ch of s.slice(i + 1, -1)) {
    if (q) { if (ch === "\\") { cur += ch; continue; } if (ch === '"') q = false; cur += ch; continue; }
    if (ch === '"') { q = true; cur += ch; continue; }
    if (ch === "(") depth++;
    if (ch === ")") depth--;
    if (ch === "," && depth === 0) { args.push(cur); cur = ""; continue; }
    cur += ch;
  }
  args.push(cur);
  return { name: s.slice(0, i), args: args.map((a) => (a.startsWith('"') ? JSON.parse(a) : /^-?\d+$/.test(a) ? +a : a)) };
}

/** An answer as the panels' specifications. */
export function decisionOf(m: PageModel, w: Witness, solver = "clingo"): Decision {
  const byId = new Map(m.panels.map((p) => [p.id, p]));
  const shown: string[] = [], folded: string[] = [], out: string[] = [], links: string[] = [];
  const form = new Map<string, number>(), row = new Map<string, number>(), at = new Map<string, number>();
  for (const s of w.Value) {
    const { name, args } = atom(s);
    if (name === "shown") shown.push(String(args[0]));
    else if (name === "folded") folded.push(String(args[0]));
    else if (name === "out") out.push(String(args[0]));
    else if (name === "on") links.push(String(args[0]));
    else if (name === "use") form.set(String(args[0]), Number(args[1]));
    else if (name === "in") row.set(String(args[0]), Number(args[1]));
    else if (name === "at") at.set(String(args[0]), Number(args[1]));
  }
  const order = [...shown].sort((a, b) => row.get(a)! - row.get(b)! || at.get(a)! - at.get(b)!);
  // (the component and options it chose, where not the panel's own: the form's rendering)
  const components: Record<string, { kind: string; draw: Record<string, unknown> }> = {};
  for (const id of shown) {
    const p = byId.get(id)!, f = p.forms[form.get(id)!];
    const a = f && p.alts?.[f.alt ?? 0];
    if (a && !a.own) components[id] = { kind: a.kind, draw: a.draw };
  }
  const rows: Decision["rows"] = [];
  let r = -1;
  for (const id of order) {
    const f = byId.get(id)!.forms[form.get(id)!];
    if (row.get(id) !== r) { rows.push({ ids: [], spans: [], forms: [] }); r = row.get(id)!; }
    const x = rows[rows.length - 1];
    x.ids.push(id); x.spans.push(f.span); x.forms!.push({ fit: f.fit, height: f.px });
  }
  return { shown, folded, out, links, order, rows, solver, components };
}

export interface AspOptions { deadlineMs?: number; why?: boolean; whyDeadlineMs?: number; whyPanels?: number; scoring?: SolveOptions["scoring"] }

/** The page solved by clingo, laid out (solve.ts with its decision), with "why not" for the panels off the page when
 *  asked (`why`). */
export async function solveAsp(page: Page, o: AspOptions = {}): Promise<Layout> {
  const m = pageModel(page);
  const program = `${LP}\n${factsOf(m)}`;
  const rows = rowsOf(m);
  const run = await runOnce(program, rows, o.deadlineMs ?? 1000);
  if (!run.best) throw new Error(`clingo: no layout (${run.result}${run.result === "UNSATISFIABLE" ? ": the rules cannot all be kept on this page" : ""})`);
  const d = decisionOf(m, run.best);
  d.log = [`clingo: ${run.optimal ? "the best layout under the rules (proved)" : "the best layout found"} in ${Math.round(run.ms)} ms (first at ${Math.round(run.firstMs ?? run.ms)} ms); preferences met: ${costWords(run.best.Costs)}`];
  const layout = laidOut(page, d, { scoring: o.scoring, why: o.why });
  layout.search = { ...layout.search, ms: run.ms + layout.search.ms };
  (layout as Layout & { solver?: unknown }).solver = { name: "clingo", optimal: run.optimal, ms: Math.round(run.ms), firstMs: run.firstMs && Math.round(run.firstMs), costs: run.best.Costs ?? [] };
  if (o.why && layout.trace) layout.trace.conflicts = await whyNot(m, program, rows, d, run.best.Costs ?? [], o);
  return layout;
}

const costWords = (cs?: number[]) => (cs || []).map((c, i) => (c ? `${LEVELS[i]?.id ?? i}: ${c}` : null)).filter(Boolean).join(", ") || "all";

/** Why each panel off the page (the most important first) is not on it. */
export async function whyNot(m: PageModel, program: string, rows: number, d: Decision, costs: number[], o: AspOptions = {}): Promise<Conflict[]> {
  const out: Conflict[] = [];
  const on = new Set(d.shown);
  const asked = m.panels.filter((p) => !on.has(p.id) && p.states.includes("shown") && !p.silent && !p.head)
    .sort((a, b) => b.importance - a.importance || a.yaml - b.yaml).slice(0, o.whyPanels ?? 6);
  const each = o.whyDeadlineMs ?? 400;
  for (const p of asked) {
    const what = d.folded.includes(p.id) ? "unfolded, on the page" : "on the page";
    const need = `\n:- not shown(${JSON.stringify(p.id)}).`;
    const withRules = (rs: readonly string[]) => `${program}${need}\n${RULES.filter((r) => !rs.includes(r)).map((r) => `off(${r}).`).join("\n")}`;
    const all = await runOnce(withRules(RULES), rows, each, false);
    if (all.result === "UNSATISFIABLE") {
      // (a minimal set: each rule left out in turn, kept out when the rest still forbid it)
      let need2: string[] = [...RULES];
      for (const r of RULES) {
        const trial = need2.filter((x) => x !== r);
        const got = await runOnce(withRules(trial), rows, each, false);
        if (got.result === "UNSATISFIABLE") need2 = trial;
      }
      out.push({ panel: p.id, what, constraints: need2.map((r) => ({ id: r, says: RULE_SAYS[r as RuleName], kind: "hard" as const })) });
    } else if (all.best) {
      // (possible: what it would cost, the first preference its best layout meets less well)
      const forced = await runOnce(withRules(RULES), rows, Math.max(each, 600), true);
      const fc = forced.best?.Costs ?? [];
      const i = fc.findIndex((c, k) => c !== (costs[k] ?? 0));
      if (i >= 0 && fc[i] > (costs[i] ?? 0)) out.push({ panel: p.id, what, constraints: [{ id: LEVELS[i].id, says: `${LEVELS[i].says} (${costs[i] ?? 0} → ${fc[i]})`, kind: "preference" }] });
    }
  }
  return out;
}
