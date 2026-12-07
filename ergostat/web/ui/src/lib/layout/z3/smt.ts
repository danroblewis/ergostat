/* The page's constraint model (docs/solver/MODEL.md §2–§5) as SMT-LIB 2 over linear integer arithmetic, for Z3: the
   same facts (model.ts), the same eleven named hard rules and the same eighteen preference levels as page.lp (clingo),
   so the two backends are compared on one model. Pure: a page model in, the program's text out; the solver is
   whatever reads SMT-LIB (Z3 in Python on the server, z3-solver's wasm in the browser).

   The unknowns (MODEL.md §2), per panel slot i:
     sh_i, fo_i            on the page, folded, or (neither) left out
     f_i                   its form: one rendering the Bible allows its answer (alts.ts: component and options), at a
                           span, at a height its size function gives (model.ts forms); so component(p), options(p),
                           width(p) and height(p) are one choice, and the size function is a table constraint
     r_i, k_i              its row and place in the row (integers: no row × place grid of booleans)
     on_l                  each filter link
   Derived (§3): span_i, h_i, alt_i, timed_i from the form; rh_i (its row's height, the row's tallest), y_i (its row's
   top, in units: rows' heights and gaps summed by the chain row r+1 = row r + its height + the gap), first_i (on the
   first screen), the page's height (the lowest row's bottom).

   Z3's arithmetic changes the encoding from clingo's in three places: positions and heights are integer terms (y, the
   row height as a max, the page height as the bottom), not atoms grounded per value; white space is a sum over
   panels (its row's height less its own), linear; and the grid is two integers a panel, not a choice of row and slot
   atoms. The rules are the same.

   Each hard rule is guarded by a literal `rule_NAME`; "why not" asks with the panel required (`need_i`) and the rules
   as assumptions, and an unsatisfiable core names the rules that forbid it. */

import type { PageModel } from "../model";

export const RULES = ["grid", "scope", "head", "purpose", "purpose_first", "family", "filters", "axes", "once", "glance", "important"] as const;
export const THRESHOLD = 20;

/** The preference levels, highest first (page.lp's priorities; asp/solve.ts LEVELS). */
export const LEVEL_IDS = ["questions-3", "questions-2", "questions-1", "questions-0", "answered", "first-3", "first-2", "first-1", "first-0",
  "narrowed", "whole", "stretch", "white", "beside", "length", "component", "sizes", "order"] as const;

export interface Smt {
  /** declarations and every hard rule (guarded by its rule literal), and the definitions of what is derived */
  hard: string;
  /** one integer term per level, LEVEL_IDS order */
  objectives: string[];
  /** where the search starts (clingo's domain heuristic's start, as assumptions the solver may drop): each panel the
   *  page gives on the page, alone in its row at the full width in its own rendering, heads first, then what the page
   *  is for, then the YAML's order; what is not the page's own left out. Never a rule: dropped where it conflicts. */
  start: string[];
  /** the panels' ids by index, the links' ids by index */
  panels: string[];
  links: string[];
  rows: number;
}

const and = (xs: string[]) => (xs.length === 0 ? "true" : xs.length === 1 ? xs[0] : `(and ${xs.join(" ")})`);
const or = (xs: string[]) => (xs.length === 0 ? "false" : xs.length === 1 ? xs[0] : `(or ${xs.join(" ")})`);
const sum = (xs: string[]) => (xs.length === 0 ? "0" : xs.length === 1 ? xs[0] : `(+ ${xs.join(" ")})`);
const ite1 = (c: string) => `(ite ${c} 1 0)`;
const tierOf = (imp: number) => (imp >= 30 ? 3 : imp >= 20 ? 2 : imp >= 10 ? 1 : 0);

export function smtOf(m: PageModel, threshold = THRESHOLD): Smt {
  const P = m.panels;
  const n = P.length;
  const idx = new Map(P.map((p, i) => [p.id, i]));
  const S = P.map((p) => p.states.includes("shown") && p.forms.length > 0);
  const R = Math.max(1, S.filter(Boolean).length);
  const K = m.mostInRow;
  const out: string[] = ["(set-option :produce-unsat-cores true)"];
  const D = (s: string) => out.push(s);
  const A = (s: string) => out.push(`(assert ${s})`);
  const G = (rule: string, s: string) => out.push(`(assert (=> rule_${rule} ${s}))`);
  for (const r of RULES) D(`(declare-const rule_${r} Bool)`);
  const sh = (i: number) => (S[i] ? `sh_${i}` : "false");
  const fo = (i: number) => (P[i].states.includes("folded") ? `fo_${i}` : "false");
  const shown = P.map((_, i) => i).filter((i) => S[i]);
  const group = (i: number) => P[i].group ?? "\u0000top";

  // ---- the unknowns, with their domains
  for (let i = 0; i < n; i++) {
    const p = P[i];
    D(`(declare-const need_${i} Bool)`);
    if (S[i]) D(`(declare-const sh_${i} Bool)`);
    if (p.states.includes("folded")) D(`(declare-const fo_${i} Bool)`);
    const states = [sh(i), fo(i)].filter((x) => x !== "false");
    if (!p.states.includes("out")) A(or(states));                     // (no "out": on the page or folded)
    if (states.length === 2) A(`(not (and ${states[0]} ${states[1]}))`);
    A(`(=> need_${i} ${sh(i)})`);
    if (!S[i]) continue;
    D(`(declare-const f_${i} Int) (declare-const r_${i} Int) (declare-const k_${i} Int) (declare-const span_${i} Int) (declare-const h_${i} Int) (declare-const hm_${i} Int) (declare-const hid_${i} Int) (declare-const str_${i} Int) (declare-const alt_${i} Int) (declare-const timed_${i} Bool) (declare-const rh_${i} Int) (declare-const y_${i} Int) (declare-const gap_${i} Int) (declare-const first_${i} Bool)`);
    A(`(and (<= 0 f_${i}) (< f_${i} ${p.forms.length}) (<= 0 r_${i}) (< r_${i} ${R}) (<= 0 k_${i}) (< k_${i} ${K}) (>= y_${i} 0))`);
    // (the size function as a table: each form fixes the span, the height, the rendering and what it gives up)
    p.forms.forEach((f, k) => A(`(=> (= f_${i} ${k}) (and (= span_${i} ${f.span}) (= h_${i} ${f.h}) (= hm_${i} ${Math.min(f.h, 20)}) (= hid_${i} ${f.hidden}) (= str_${i} ${f.stretched ? 1 : 0}) (= alt_${i} ${f.alt ?? 0}) (= timed_${i} ${f.timed ?? p.timed ? "true" : "false"})))`));
  }
  const L = m.links;
  L.forEach((_, l) => D(`(declare-const on_${l} Bool)`));
  const same = (i: number, j: number) => `(= r_${i} r_${j})`;
  const before = (a: number, b: number, strict: boolean) => `(or (< r_${a} r_${b}) (and (= r_${a} r_${b}) (${strict ? "<" : "<="} k_${a} k_${b})))`;

  // ---- derived: rows' heights, gaps, tops, the first screen, the page's height
  for (const i of shown) {
    const mates = shown.filter((j) => j !== i);
    for (const j of mates) A(`(=> (and sh_${i} sh_${j} ${same(i, j)}) (>= rh_${i} h_${j}))`);
    A(`(=> sh_${i} (and (>= rh_${i} h_${i}) ${or([`(= rh_${i} h_${i})`, ...mates.map((j) => `(and sh_${j} ${same(i, j)} (= rh_${i} h_${j}))`)])}))`);
    // (a run of rows of one scope starts where the row above is another's: a section's gap, and its heading when titled)
    const prevSame = or(shown.filter((j) => j !== i && group(j) === group(i)).map((j) => `(and sh_${j} (= r_${j} (- r_${i} 1)))`));
    const titled = P[i].group != null;
    A(`(=> sh_${i} (= gap_${i} (ite (= r_${i} 0) 0 (ite ${prevSame} ${m.gap.row} ${m.gap.group + (titled ? m.gap.head : 0)}))))`);
    A(`(=> (and sh_${i} (= r_${i} 0)) (= y_${i} 0))`);
    for (const j of mates) A(`(=> (and sh_${i} sh_${j} (= r_${j} (+ r_${i} 1))) (= y_${j} (+ y_${i} rh_${i} gap_${j})))`);
    A(`(= first_${i} (and sh_${i} (<= (+ y_${i} hm_${i}) ${m.fold})))`);
  }
  D(`(declare-const page_h Int)`);
  A(`(>= page_h 0)`);
  for (const i of shown) A(`(=> sh_${i} (>= page_h (+ y_${i} rh_${i})))`);

  // ---- grid: one panel a place; places and rows one after another; a row's spans fill twelve (short only where its
  // section ends), never more; quiet panels alone
  for (const i of shown) {
    const mates = shown.filter((j) => j !== i);
    for (const j of mates) if (j > i) G("grid", `(=> (and sh_${i} sh_${j}) (or (distinct r_${i} r_${j}) (distinct k_${i} k_${j})))`);
    G("grid", `(=> (and sh_${i} (> k_${i} 0)) ${or(mates.map((j) => `(and sh_${j} ${same(i, j)} (= k_${j} (- k_${i} 1)))`))})`);
    G("grid", `(=> (and sh_${i} (> r_${i} 0)) ${or(mates.map((j) => `(and sh_${j} (= r_${j} (- r_${i} 1)))`))})`);
    const rowSum = sum([`span_${i}`, ...mates.map((j) => `(ite (and sh_${j} ${same(i, j)}) span_${j} 0)`)]);
    G("grid", `(=> sh_${i} (<= ${rowSum} 12))`);
    const runGoesOn = or(mates.filter((j) => group(j) === group(i)).map((j) => `(and sh_${j} (= r_${j} (+ r_${i} 1)))`));
    G("grid", `(=> (and sh_${i} ${runGoesOn}) (= ${rowSum} 12))`);
    if (P[i].silent) for (const j of mates) G("grid", `(=> (and sh_${i} sh_${j}) (distinct r_${i} r_${j}))`);
  }

  // ---- scope: one scope a row; a titled row's rows one after another (no other panel between its first and last)
  for (const i of shown) for (const j of shown) if (i < j && group(i) !== group(j)) G("scope", `(=> (and sh_${i} sh_${j}) (distinct r_${i} r_${j}))`);
  const groups = [...new Set(shown.map((i) => P[i].group).filter((g): g is string => g != null))];
  groups.forEach((g, gi) => {
    D(`(declare-const lo_${gi} Int) (declare-const hi_${gi} Int)`);
    A(`(and (<= -1 lo_${gi}) (<= lo_${gi} ${R}) (<= -1 hi_${gi}) (<= hi_${gi} ${R}))`);
    for (const i of shown) {
      if (P[i].group === g) A(`(=> sh_${i} (and (<= lo_${gi} r_${i}) (<= r_${i} hi_${gi})))`);
      else G("scope", `(=> sh_${i} (or (< r_${i} lo_${gi}) (> r_${i} hi_${gi})))`);
    }
  });

  // ---- head first, alone; what the page is for first after it, top left, on the first screen
  const heads = shown.filter((i) => P[i].head);
  const N = sum(heads.map((i) => ite1(`sh_${i}`)));
  for (const i of heads) {
    G("head", `(=> sh_${i} (< r_${i} ${N}))`);
    for (const j of shown) if (j !== i) G("head", `(=> (and sh_${i} sh_${j}) (distinct r_${i} r_${j}))`);
  }
  for (const i of shown.filter((i) => P[i].lead)) {
    G("purpose", `(=> sh_${i} (and (= r_${i} ${N}) (= k_${i} 0)))`);
    G("purpose_first", `(and sh_${i} first_${i})`);
  }

  // ---- one figure in parts: shown or folded together, one row (when a row can hold it), equal widths
  const fams = new Map<string, number[]>();
  P.forEach((p, i) => { if (p.family) fams.set(p.family, [...(fams.get(p.family) || []), i]); });
  for (const ms of fams.values()) for (const a of ms) for (const b of ms) if (a < b) {
    G("family", `(= ${sh(a)} ${sh(b)})`);
    G("family", `(= ${fo(a)} ${fo(b)})`);
    if (S[a] && S[b]) {
      if (ms.length <= K) G("family", `(=> (and sh_${a} sh_${b}) ${same(a, b)})`);
      G("family", `(=> (and sh_${a} sh_${b} ${same(a, b)}) (= span_${a} span_${b}))`);
    }
  }

  // ---- filters
  const dims = new Set(L.filter((l) => !l.yaml).map((l) => l.dim));
  for (const d of dims) {
    const ls = L.map((l, k) => [l, k] as const).filter(([l]) => l.dim === d).map(([, k]) => k);
    if (ls.length > 1) A(`((_ at-most 1) ${ls.map((k) => `on_${k}`).join(" ")})`);
  }
  const readersOf = (l: number) => L[l].readers.map((r) => idx.get(r)).filter((x): x is number => x != null && S[x]);
  L.forEach((l, k) => {
    const w = idx.get(l.writer);
    const rs = readersOf(k);
    if (l.yaml) A(`(= on_${k} ${w != null && S[w] ? and([`sh_${w}`, or(rs.map((q) => `sh_${q}`))]) : "false"})`);
    // (a panel narrowed by a name the YAML's gesture sets is never on the page without that gesture's panel)
    if (l.yaml) for (const q of rs) G("filters", `(=> sh_${q} ${or(w == null ? [] : [sh(w), fo(w)].filter((x) => x !== "false"))})`);
    if (w == null || !S[w]) { G("filters", `(not on_${k})`); return; }
    G("filters", `(=> on_${k} sh_${w})`);
    G("filters", `(=> on_${k} ${or(rs.map((q) => `sh_${q}`))})`);
    const keeps = P[w].forms.map((f, fi) => [f, fi] as const).filter(([f]) => f.gestures.includes(l.gesture)).map(([, fi]) => `(= f_${w} ${fi})`);
    G("filters", `(=> on_${k} ${or(keeps)})`);
    for (const q of rs) {
      if (q !== w) G("filters", `(=> (and on_${k} sh_${q}) ${before(w, q, false)})`);
      if (l.dim === "time") {
        // (axes: time charts under one range share their left edge and width)
        const col = (x: number) => sum(shown.filter((j) => j !== x).map((j) => `(ite (and sh_${j} ${same(j, x)} (< k_${j} k_${x})) span_${j} 0)`));
        if (q !== w) G("axes", `(=> (and on_${k} sh_${q} timed_${w} timed_${q}) (and (= span_${w} span_${q}) (= ${col(w)} ${col(q)})))`);
      }
    }
  });
  for (const i of shown) {
    const mine = L.map((l, k) => [l, k] as const).filter(([l]) => l.writer === P[i].id);
    const clicks = mine.filter(([l]) => l.dim !== "time").map(([, k]) => `on_${k}`);
    const ranges = mine.filter(([l]) => l.dim === "time").map(([, k]) => `on_${k}`);
    if (clicks.length > 1) G("filters", `(=> sh_${i} ((_ at-most 1) ${clicks.join(" ")}))`);
    // (a form drawn for a writer's role only when the panel writes so; a plain form only when it writes nothing)
    P[i].forms.forEach((f, fi) => {
      const ok = f.role === "range" ? or(ranges) : f.role === "click" ? or(clicks) : `(not ${or([...ranges, ...clicks])})`;
      G("filters", `(=> (and sh_${i} (= f_${i} ${fi})) ${ok})`);
    });
  }

  // ---- once: the same answer never drawn twice; a question answered by its best panel
  const ans = (i: number) => or([sh(i), fo(i)].filter((x) => x !== "false"));
  for (let a = 0; a < n; a++) for (let b = a + 1; b < n; b++) {
    if (!S[a] || !S[b] || P[a].sig !== P[b].sig) continue;
    const feeds = L.map((l, k) => [l, k] as const).filter(([l]) => (l.writer === P[a].id && l.readers.includes(P[b].id)) || (l.writer === P[b].id && l.readers.includes(P[a].id))).map(([, k]) => `on_${k}`);
    G("once", `(=> (and sh_${a} sh_${b}) ${or(feeds)})`);
  }
  const byQ = new Map<string, number[]>();
  P.forEach((p, i) => byQ.set(p.question, [...(byQ.get(p.question) || []), i]));
  for (const ms of byQ.values()) for (const a of ms) {
    if (P[a].given) continue;
    for (const b of ms) if (b !== a && P[b].importance >= P[a].importance) G("once", `(not (and ${ans(a)} ${ans(b)}))`);
  }

  // ---- the glance; the important questions on the page
  G("glance", `(<= ${sum(shown.filter((i) => !P[i].silent && !P[i].head).map((i) => ite1(`first_${i}`)))} ${m.glance})`);
  for (const i of shown) if (P[i].importance >= threshold) {
    const lesser = (byQ.get(P[i].question) || []).filter((j) => j !== i && S[j] && P[j].importance >= P[i].importance).map((j) => `sh_${j}`);
    G("important", or([`sh_${i}`, ...lesser]));
  }

  // ---- the preferences, most important first
  const objectives: string[] = [];
  const qt = new Map<string, number>();
  for (const [q, ms] of byQ) { const ne = ms.filter((i) => !P[i].empty); if (ne.length) qt.set(q, Math.max(...ne.map((i) => tierOf(P[i].importance)))); }
  const qShown = (q: string) => or(byQ.get(q)!.filter((i) => S[i]).map((i) => `sh_${i}`));
  const qAns = (q: string) => or(byQ.get(q)!.map(ans).filter((x) => x !== "false"));
  for (const t of [3, 2, 1, 0]) objectives.push(sum([...qt].filter(([, tt]) => tt === t).map(([q]) => `(ite ${qShown(q)} 0 1)`)));
  objectives.push(sum([...qt.keys()].map((q) => `(ite ${qAns(q)} 0 1)`)));
  for (const t of [3, 2, 1, 0]) objectives.push(sum(shown.filter((i) => tierOf(P[i].importance) === t && !P[i].silent).map((i) => ite1(`(and sh_${i} (not first_${i}))`))));
  objectives.push(sum([...dims].filter((d) => (m.splits[d] || []).length >= 3).map((d) => {
    const cnt = sum((m.splits[d] || []).map((id) => idx.get(id)).filter((x): x is number => x != null && S[x]).map((i) => ite1(`sh_${i}`)));
    const narrowed = or(L.map((l, k) => [l, k] as const).filter(([l]) => l.dim === d).map(([, k]) => `on_${k}`));
    return ite1(`(and (>= ${cnt} 3) (not ${narrowed}))`);
  })));
  objectives.push(sum(shown.map((i) => `(ite sh_${i} hid_${i} 0)`)));
  objectives.push(sum(shown.map((i) => `(ite sh_${i} str_${i} 0)`)));
  objectives.push(sum(shown.filter((i) => !P[i].silent).map((i) => `(ite sh_${i} (- rh_${i} h_${i}) 0)`)));
  const between: string[] = [];
  L.forEach((l, k) => {
    const w = idx.get(l.writer);
    if (w == null || !S[w]) return;
    const rs = readersOf(k);
    for (const x of shown) if (x !== w && !l.readers.includes(P[x].id))
      between.push(ite1(`(and on_${k} sh_${x} (> r_${x} r_${w}) ${or(rs.map((q) => `(and sh_${q} (> r_${q} r_${x}))`))})`));
  });
  objectives.push(sum(between));
  objectives.push("page_h");
  objectives.push(sum(shown.filter((i) => P[i].alts?.length > 1).map((i) => ite1(`(and sh_${i} (> alt_${i} 0))`))));
  objectives.push(sum(shown.filter((i) => P[i].prefer).map((i) => ite1(`(and sh_${i} (distinct span_${i} ${P[i].prefer}))`))));
  const ids = new Set(P.map((p) => p.id));
  const order = (m.last ? m.last.order : [...P].sort((a, b) => a.yaml - b.yaml).filter((p) => p.given).map((p) => p.id)).filter((id) => ids.has(id));
  const inv: string[] = [];
  for (let k = 0; k + 1 < order.length; k++) {
    const a = idx.get(order[k])!, b = idx.get(order[k + 1])!;
    if (S[a] && S[b]) inv.push(ite1(`(and sh_${a} sh_${b} (not ${before(a, b, true)}))`));
  }
  objectives.push(sum(inv));
  // ---- the start
  const start: string[] = [];
  const firsts = [...shown].filter((i) => P[i].given && !P[i].empty).sort((a, b) => Number(!!P[b].head) - Number(!!P[a].head) || Number(!!P[b].lead) - Number(!!P[a].lead) || P[a].yaml - P[b].yaml);
  firsts.forEach((i, r) => {
    const f = P[i].forms.findIndex((x) => (x.alt ?? 0) === 0 && x.span === 12 && x.role === "none");
    start.push(`sh_${i}`, `(= r_${i} ${r})`, `(= k_${i} 0)`);
    if (f >= 0) start.push(`(= f_${i} ${f})`);
  });
  for (let i = 0; i < n; i++) if (!firsts.includes(i) && S[i]) start.push(`(not sh_${i})`);
  L.forEach((l, k) => { if (!l.yaml) start.push(`(not on_${k})`); });
  return { hard: out.join("\n"), objectives, start, panels: P.map((p) => p.id), links: L.map((l) => l.id), rows: R };
}

/** The whole optimisation problem, the levels lexicographic (Z3's νZ, `:opt.priority lex`), every rule on. */
export function optimiseText(s: Smt): string {
  return `${s.hard}\n${RULES.map((r) => `(assert rule_${r})`).join("\n")}\n(set-option :opt.priority lex)\n${s.objectives.map((o) => `(minimize ${o})`).join("\n")}\n`;
}
