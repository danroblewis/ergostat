/* The page solved by Z3 (invariant 14; docs/solver/proposals/solver-backends.md): the page's constraint model as
   SMT-LIB (smt.ts), solved in the browser by Z3's wasm build when the page is cross-origin isolated (z3-solver needs
   SharedArrayBuffer: the server sends COOP/COEP with ERGOSTAT_ISOLATE=1), else on the server (/api/layout/z3, Z3's
   Python API, the optional extra `solver`). Either way the same text and the same lexicographic, anytime search
   (ergostat/layout/z3solve.py is its twin):

   1. a first layout from the page's start, the start's assumptions an unsatisfiable core names dropped;
   2. each preference level in turn, highest first, its cost bounded below the best so far by a binary search, fixed
      once its optimum is proved;
   3. at the deadline, the best layout so far, and how many levels are proved.

   Why not: the panel required and the hard rules as assumptions; unsatisfiable, the core's rules made minimal;
   satisfiable, the first level its best layout (a short search) meets less well. */

import { pageModel, type PageModel } from "../model";
import type { Page } from "../description";
import type { Decision, Layout, SolveOptions } from "../solve";
import type { Conflict } from "../trace";
import { laidOut } from "../decided";
import { LEVELS, RULE_SAYS } from "../asp/solve";
import type { RuleName } from "../asp/facts";
import { RULES, smtOf, type Smt } from "./smt";

export interface Z3Answer { result: string; ms: number; first_ms?: number | null; proved: number; levels: number; optimal: boolean;
  costs?: number[]; shown?: number[]; folded?: number[]; on?: number[]; place?: Record<string, [number, number, number]>; where?: string }
type WhyAnswer = { panel: number; forbidden_by?: string[]; level?: number; had?: number; would?: number; possible?: boolean; unknown?: boolean; ms: number };

// ---- Z3 in the page: z3-solver's wasm (served beside the app at z3/, loaded only when asked), one context
export interface Z3Text { eval(s: string): Promise<string> }
let Z3P: Promise<Z3Text> | null = null;
/** One solve at a time on the page's Z3 (its context runs one call at a time): the layout and its why-not queue. */
/** How long the page waits for a first layout, past the deadline when it must (the improvement stops at the deadline). */
export const FIRST_MOST = 8000;
let QUEUE: Promise<unknown> = Promise.resolve();
function serial<T>(f: () => Promise<T>): Promise<T> {
  const p = QUEUE.then(f, f);
  QUEUE = p.catch(() => undefined);
  return p;
}
export const canRunHere = () => typeof self !== "undefined" && (self as unknown as { crossOriginIsolated?: boolean }).crossOriginIsolated === true;

function z3Here(): Promise<Z3Text> {
  if (!Z3P) Z3P = (async () => {
    const base = new URL("../z3/", (self as unknown as { location: Location }).location.href).href;
    const code = await (await fetch(`${base}z3-built.js`)).text();
    (0, eval)(code);                                          // (defines initZ3 in this worker's global scope)
    const { init } = await import("z3-solver/build/low-level");
    const { Z3 } = await init((globalThis as unknown as { initZ3: never }).initZ3, { mainScriptUrlOrBlob: `${base}z3-built.js`, locateFile: (f: string) => `${base}${f}` } as never);
    const cfg = Z3.mk_config();
    const ctx = Z3.mk_context_rc(cfg);
    Z3.del_config(cfg);
    return { eval: (s: string) => Z3.eval_smtlib2_string(ctx, s) as Promise<string> };
  })();
  return Z3P;
}

/** An s-expression's atoms and lists. */
type SX = string | SX[];
function sexp(s: string): SX[] {
  const out: SX[] = [], stack: SX[][] = [out];
  for (const t of s.match(/\(|\)|[^\s()]+/g) || []) {
    if (t === "(") { const l: SX[] = []; stack[stack.length - 1].push(l); stack.push(l); }
    else if (t === ")") stack.pop();
    else stack[stack.length - 1].push(t);
  }
  return out;
}
const num = (x: SX): number => (Array.isArray(x) ? -num(x[1]) : Number(x));       // ("(- 3)" is -3)

/** The search, by SMT-LIB text (the twin of z3solve.py `optimise`). */
async function optimiseHere(z: Z3Text, s: Smt, deadlineMs: number, extra = "", start = true, firstMost = FIRST_MOST): Promise<{ values: number[] | null; proved: number; firstMs: number | null; vals: Map<string, string> }> {
  // (anytime: the first layout is waited for past the deadline, up to FIRST_MOST; the levels are improved only until it)
  const t0 = performance.now(), tEnd = t0 + deadlineMs;
  let until = t0 + Math.max(deadlineMs, firstMost);
  const left = () => Math.max(1, Math.round(until - performance.now()));
  const st = start ? s.start : [];
  const costs = s.objectives.map((x, k) => `(declare-const cost_${k} Int)\n(assert (= cost_${k} ${x}))`).join("\n");
  await z.eval(`(reset)\n${s.hard}\n${costs}\n${st.map((x, k) => `(declare-const st_${k} Bool)\n(assert (=> st_${k} ${x}))`).join("\n")}\n${extra}`);
  const rules = RULES.map((r) => `rule_${r}`).join(" ");
  const names = [...s.objectives.map((_, k) => `cost_${k}`), ...s.panels.flatMap((_, i) => [`sh_${i}`, `fo_${i}`, `f_${i}`, `r_${i}`, `k_${i}`]), ...s.links.map((_, k) => `on_${k}`)];
  const declared = new Set((s.hard.match(/declare-const (\S+)/g) || []).map((d) => d.slice(14)));
  const asked = names.filter((x) => x.startsWith("cost_") || declared.has(x));
  const read = async () => {
    const v = new Map<string, string>();
    for (const pair of sexp(await z.eval(`(get-value (${asked.join(" ")}))`))[0] as SX[]) v.set(String((pair as SX[])[0]), JSON.stringify((pair as SX[])[1]));
    return v;
  };
  const check = async (assume: string) => (await z.eval(`(set-option :timeout ${left()})\n(check-sat-assuming (${rules} ${assume}))`)).trim();
  let on = st.map((_, k) => `st_${k}`), r = "";
  for (let n = 0; n < 8; n++) {
    r = await check(on.join(" "));
    if (r === "sat" || r !== "unsat" || !on.length) break;
    const core = new Set((sexp(await z.eval("(get-unsat-core)"))[0] as SX[]).map(String));
    const keep = on.filter((x) => !core.has(x));
    on = keep.length === on.length ? [] : keep;
  }
  if (r !== "sat") { if (!on.length) return { values: null, proved: 0, firstMs: null, vals: new Map() }; r = await check(""); if (r !== "sat") return { values: null, proved: 0, firstMs: null, vals: new Map() }; }
  const firstMs = performance.now() - t0;
  until = tEnd;
  let vals = await read();
  const cost = (k: number) => num(JSON.parse(vals.get(`cost_${k}`)!));
  let values = s.objectives.map((_, k) => cost(k)), proved = 0;
  await z.eval("(push)");
  for (let k = 0; k < values.length; k++) {
    let lo = 0, hi = values[k];
    while (lo < hi && performance.now() < tEnd) {
      const mid = Math.floor((lo + hi) / 2);
      await z.eval(`(push)\n(assert (<= cost_${k} ${mid}))`);
      const got = await check("");
      if (got === "sat") { vals = await read(); values = s.objectives.map((_, j) => cost(j)); hi = values[k]; }
      await z.eval("(pop)");
      if (got === "unsat") lo = mid + 1; else if (got !== "sat") break;
    }
    if (lo < hi) break;
    await z.eval(`(assert (= cost_${k} ${hi}))`);
    proved = k + 1;
  }
  await z.eval("(pop)");
  return { values, proved, firstMs, vals };
}

async function solveHere(s: Smt, deadlineMs: number, z0?: Z3Text): Promise<Z3Answer> {
  const t0 = performance.now();
  const z = z0 ?? await z3Here();
  const t1 = performance.now();
  const o = await optimiseHere(z, s, deadlineMs);
  const out: Z3Answer = { result: o.values ? "sat" : "unknown", ms: Math.round(performance.now() - t1), first_ms: o.firstMs && Math.round(o.firstMs), proved: o.proved,
    levels: s.objectives.length, optimal: o.proved === s.objectives.length, where: `in the page (Z3 wasm${t1 - t0 > 50 ? `, loaded in ${Math.round(t1 - t0)} ms` : ""})` };
  if (!o.values) return out;
  const b = (x: string) => o.vals.get(x) === '"true"';
  const n = (x: string) => num(JSON.parse(o.vals.get(x) ?? "0"));
  out.costs = o.values;
  out.shown = s.panels.map((_, i) => i).filter((i) => b(`sh_${i}`));
  out.folded = s.panels.map((_, i) => i).filter((i) => b(`fo_${i}`));
  out.on = s.links.map((_, k) => k).filter((k) => b(`on_${k}`));
  out.place = Object.fromEntries(out.shown.map((i) => [String(i), [n(`f_${i}`), n(`r_${i}`), n(`k_${i}`)] as [number, number, number]]));
  return out;
}

async function whyHere(s: Smt, ask: number[], costs: number[], deadlineMs: number, z0?: Z3Text): Promise<WhyAnswer[]> {
  const z = z0 ?? await z3Here();
  const tEnd = performance.now() + deadlineMs;
  const got = new Map<number, WhyAnswer>();
  // (first every panel against the hard rules alone, the program read once: the forbidden ones and their minimal sets)
  await z.eval(`(reset)\n${s.hard}`);
  const possible: number[] = [];
  for (const i of ask) {
    if (performance.now() >= tEnd) break;
    const t = performance.now();
    const check = async (rs: readonly string[]) => (await z.eval(`(set-option :timeout ${Math.max(1, Math.round(tEnd - performance.now()))})\n(check-sat-assuming (${rs.map((r) => `rule_${r}`).join(" ")} need_${i}))`)).trim();
    const r = await check(RULES);
    if (r === "unsat") {
      const core = (sexp(await z.eval("(get-unsat-core)"))[0] as SX[]).map(String).filter((x) => x.startsWith("rule_")).map((x) => x.slice(5));
      let keep = [...core];
      for (const c of core) { const trial = keep.filter((x) => x !== c); if ((await check(trial)) === "unsat") keep = trial; }
      got.set(i, { panel: i, forbidden_by: keep, ms: Math.round(performance.now() - t) });
    } else if (r === "sat") possible.push(i);
    else got.set(i, { panel: i, unknown: true, ms: Math.round(performance.now() - t) });
  }
  // (then each possible one: the first preference its best layout, a short search, meets less well)
  for (const i of possible) {
    if (performance.now() >= tEnd) break;
    const t = performance.now(), budget = Math.min(600, tEnd - performance.now());
    const o = await optimiseHere(z, s, budget, `(assert need_${i})`, false, budget);
    const lvl = (o.values || []).findIndex((v, k) => v !== costs[k]);
    if (o.values && lvl >= 0 && o.values[lvl] > costs[lvl]) got.set(i, { panel: i, level: lvl, had: costs[lvl], would: o.values[lvl], ms: Math.round(performance.now() - t) });
    else got.set(i, { panel: i, possible: true, ms: Math.round(performance.now() - t) });
  }
  return ask.filter((i) => got.has(i)).map((i) => got.get(i)!);
}

// ---- Z3 on the server
async function server<T>(body: Record<string, unknown>): Promise<T> {
  const r = await fetch("/api/layout/z3", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), credentials: "same-origin" });
  const d = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok) throw new Error(`z3 on the server: ${(d as { error?: string }).error ?? r.status}`);
  return d as T;
}

/** Where Z3 runs for this page: in the page when it can, else the server. */
export const z3Where = (): "page" | "server" => (canRunHere() ? "page" : "server");

export async function z3Solve(s: Smt, deadlineMs: number): Promise<Z3Answer> {
  if (canRunHere()) {
    try { return await serial(() => solveHere(s, deadlineMs)); } catch (e) { console.warn("ergostat z3: in the page failed, asking the server", e); }
  }
  const t = performance.now();
  const a = await server<Z3Answer>({ hard: s.hard, objectives: s.objectives, start: s.start, panels: s.panels.length, links: s.links.length, deadlineMs });
  return { ...a, where: `on the server (${Math.round(performance.now() - t)} ms with the round trip)` };
}

export async function z3Why(s: Smt, ask: number[], costs: number[], deadlineMs: number): Promise<WhyAnswer[]> {
  if (canRunHere()) { try { return await serial(() => whyHere(s, ask, costs, deadlineMs)); } catch (e) { console.warn("ergostat z3: why in the page failed", e); } }
  return (await server<{ why: WhyAnswer[] }>({ hard: s.hard, objectives: s.objectives, why: ask, costs, deadlineMs })).why;
}

/** An answer as the panels' specifications (the same decision clingo's answer makes: asp/solve.ts decisionOf). */
export function decisionOfZ3(m: PageModel, s: Smt, a: Z3Answer): Decision {
  const P = m.panels;
  const shown = (a.shown || []).map((i) => P[i].id), folded = (a.folded || []).map((i) => P[i].id);
  const on = new Set(shown.concat(folded));
  const out = P.map((p) => p.id).filter((id) => !on.has(id));
  const links = (a.on || []).map((k) => s.links[k]);
  const place = new Map((a.shown || []).map((i) => [P[i].id, a.place![String(i)]]));
  const order = [...shown].sort((x, y) => place.get(x)![1] - place.get(y)![1] || place.get(x)![2] - place.get(y)![2]);
  const rows: Decision["rows"] = [];
  const components: NonNullable<Decision["components"]> = {};
  let r = -1;
  for (const id of order) {
    const p = P.find((q) => q.id === id)!, [fi, row] = place.get(id)!;
    const f = p.forms[fi];
    if (row !== r) { rows.push({ ids: [], spans: [], forms: [] }); r = row; }
    const x = rows[rows.length - 1];
    x.ids.push(id); x.spans.push(f.span); x.forms!.push({ fit: f.fit, height: f.px });
    const alt = p.alts?.[f.alt ?? 0];
    if (alt && !alt.own) components[id] = { kind: alt.kind, draw: alt.draw };
  }
  return { shown, folded, out, links, order, rows, solver: "z3", components };
}

export interface Z3Options { deadlineMs?: number; why?: boolean; whyDeadlineMs?: number; whyPanels?: number; scoring?: SolveOptions["scoring"] }

const ordinal = (k: number) => LEVELS[k];

/** The page solved by Z3, laid out, with why-not for the panels off the page when asked. */
export async function solveZ3(page: Page, o: Z3Options = {}): Promise<Layout> {
  const m = pageModel(page);
  const s = smtOf(m);
  const a = await z3Solve(s, o.deadlineMs ?? 1000);
  if (a.result !== "sat" || !a.costs) throw new Error(`z3: no layout (${a.result})`);
  const d = decisionOfZ3(m, s, a);
  const words = a.costs.map((c, k) => (c ? `${ordinal(k)?.id ?? k}: ${c}` : null)).filter(Boolean).join(", ") || "all";
  const layout = laidOut(page, d, { scoring: o.scoring, why: o.why });
  layout.log = [`z3 ${a.where ?? ""}: ${a.optimal ? "the best layout under the rules (proved)" : `the best layout found, ${a.proved} of ${a.levels} levels proved`} in ${a.ms} ms (first at ${a.first_ms ?? "?"} ms); preferences met: ${words}`, ...layout.log];
  (layout as Layout & { solver?: unknown }).solver = { name: "z3", where: a.where, optimal: a.optimal, proved: a.proved, ms: a.ms, firstMs: a.first_ms, costs: a.costs };
  if (o.why && layout.trace) {
    const off = m.panels.map((p, i) => [p, i] as const).filter(([p]) => !d.shown.includes(p.id) && p.states.includes("shown") && p.forms.length && !p.silent && !p.head)
      .sort(([a1], [b1]) => b1.importance - a1.importance || a1.yaml - b1.yaml).slice(0, o.whyPanels ?? 6);
    const got = await z3Why(s, off.map(([, i]) => i), a.costs, o.whyDeadlineMs ?? 3000);
    const conflicts: Conflict[] = [];
    for (const w of got) {
      const p = m.panels[w.panel];
      const what = d.folded.includes(p.id) ? "unfolded, on the page" : "on the page";
      if (w.forbidden_by) conflicts.push({ panel: p.id, what, constraints: w.forbidden_by.map((r) => ({ id: r, says: RULE_SAYS[r as RuleName], kind: "hard" as const })) });
      else if (w.level != null) conflicts.push({ panel: p.id, what, constraints: [{ id: LEVELS[w.level].id, says: `${LEVELS[w.level].says} (${w.had} → ${w.would})`, kind: "preference" }] });
    }
    layout.trace.conflicts = conflicts;
  }
  return layout;
}

/** The page's search and why-not on a Z3 given (the benches: z3-solver's node build, the same wasm). */
export const solveWith = (z: Z3Text, s: Smt, deadlineMs: number) => solveHere(s, deadlineMs, z);
export const whyWith = (z: Z3Text, s: Smt, ask: number[], costs: number[], deadlineMs: number) => whyHere(s, ask, costs, deadlineMs, z);
