/* The term registry and the score (ARCHITECTURE §4.5). Every rule the solver scores by is a Term here: its id, the
   reader-model module it belongs to (M1 eye density ... M8 coverage), the currency its value is in (F fixations, A
   actions, E probability of a wrong or missing answer, C comfort excess, hard violations, aspiration shortfall), the
   hook level it runs at (cell, row, page, critic), its status (proposed → component-validated → admitted → retired),
   and its provenance (declared from a citation, or inferred: dataset, licence, held-out score against a baseline and
   a ceiling). Invariant 14: the rule set is mostly fixed; a new term is a written proposal (docs/solver/proposals/),
   ships `proposed` (computed and explained, never voting) and votes only once its gate passed and the owner decided
   (its status file, lib/layout/status/<id>.json, says `admitted`).

   Two ways to score, chosen by a setting (`ScoringMode`):
   - "weighted" (the default, today's): the fifteen placeholder terms (terms.ts), Σ weight × value, fixed point. No
     page moves because of this file.
   - "currency" (for experiments and the judging page): the ScoreTuple (H, S, J): hard violations, then unmet
     aspirations, then J = Σ_q w_q (F_q + λ_A A_q + λ_E E_q) + λ_C C in fixation-equivalents, of the ADMITTED terms
     only; a placeholder still votes, at its weight in J, until an admitted term that `replaces` it does. With no
     module term admitted it scores exactly as "weighted" (a test holds it).
   - "validated" (an EXPERIMENT only, for the judging page: never a default): currency scoring in which the
     component-validated terms vote too, as if admitted (and replace the placeholders they name). It shows what the
     validated reader models would do to a page before the owner decides on any of them; it admits nothing.
   Proposed terms are computed on the chosen layout and explained (`explain`), never voting; so are component-validated
   ones outside "validated". */

import type { LayoutDescription, PanelFacts, Placed, RowPlacement } from "./description";
import { geometryOf, type PageGeometry } from "./geometry";
import { questionsOf, type Question } from "./questions";
import { STATUS, type StatusRecord } from "./status";
import { READERS } from "./readers";
import { FIXED, fixed, TERMS, type ReaderTerm, type TermContext } from "./terms";

export type ModuleId = "M1" | "M2" | "M3" | "M4" | "M5" | "M6" | "M7" | "M8" | "author";
export type Currency = "F" | "A" | "E" | "C" | "hard" | "aspiration";
export type HookLevel = "cell" | "row" | "page" | "critic";
export type Status = "proposed" | "component-validated" | "admitted" | "retired";
export type ScoringMode = "weighted" | "currency" | "validated";

/** A mode that scores by the tuple (H, S, J): "currency", or the "validated" experiment. */
export const byTuple = (m: ScoringMode | undefined) => m === "currency" || m === "validated";

export interface HeldOut {
  metric: string; value: number; baseline: number; ceiling?: number;
  /** what the baseline and ceiling are (the bias-only prior; split-half human consistency ...) */
  baselineIs?: string; ceilingIs?: string;
  /** cross-dataset results (never fitted on), by dataset */
  transfer?: Record<string, { value: number; baseline: number; ceiling?: number }>;
}

export interface Provenance {
  kind: "declared" | "inferred";
  /** citations (declared) or the papers the model is from */
  sources: string[];
  dataset?: string;
  licence?: string;
  /** may its fitted parameters ship (CC BY / CC0 / BSD / MIT data), or research-only (the owner decides) */
  shippable?: boolean;
  heldOut?: HeldOut;
  /** when and how it was fitted (a date, a script) */
  fitted?: string;
}

/** What a term reads: the candidate layout, the solver's context, and the shared substrate, built lazily (once per
 *  candidate, only if a term asks). */
export interface TermInput {
  d: LayoutDescription;
  ctx: TermContext;
  /** the page geometry (§4.1 AOI geometry), memoised for this candidate */
  geometry(): PageGeometry;
  /** the page's questions (§4.1 the question set), memoised for this candidate */
  questions(): Question[];
}

export interface TermEval {
  /** its value in its currency, FIXED POINT (×1000, an integer). For a per-question term: Σ_q w_q × value_q (the
   *  registry fills it from `byQuestion` when left 0 and byQuestion is given). For an E term, a probability ×1000. */
  value: number;
  /** the value as a float before it was fixed (a placeholder gives it, so currency scoring with only placeholders
   *  rounds exactly as terms.ts `evaluate` does) */
  raw?: number;
  /** per question, in the currency's own units (floats: fixations, actions, a probability) */
  byQuestion?: Record<string, number>;
  panels: string[];
  questions?: string[];
  why: string;
}

export interface Term {
  id: string;
  module: ModuleId;
  currency: Currency;
  level: HookLevel;
  /** the status it is written with; its status file (status/<id>.json) overrides it */
  status: Status;
  /** one of the fifteen first rules of thumb (terms.ts), not a reader model */
  placeholder?: boolean;
  /** what it means, in a sentence (the debug view and SOLVER-RULES.md say it) */
  says: string;
  provenance: Provenance;
  eval(x: TermInput): TermEval;
  /** row level: its value for one row as the breaker places it, in its currency's units (a float) */
  row?(row: RowPlacement, placed: Placed[], before: { rank: number }, ctx: TermContext): number;
  /** an admissible bound for branch-and-bound (fixed point) */
  lowerBound?(x: TermInput): number;
  /** an aspiration (Simon): the largest acceptable value (its units, a float); above it, tier S counts it unmet */
  aspiration?: number;
  /** the placeholders it stands in for: once this term is admitted, they stop voting in currency scoring */
  replaces?: string[];
  /** E terms: the way of failing it estimates ("unseen": the answer's panel not looked at within the glance). Terms
   *  that estimate the SAME failure are not independent ways of failing: in a question's noisy-OR they enter once, as
   *  the mean of the voting estimates (ARCHITECTURE §4.2 "independent ways of failing"; §4.4 "one model with two
   *  outputs"). Without one, a term is its own way of failing. */
  failure?: string;
  /** a placeholder's weight (demerits → fixation-equivalents, declared: its value in J is weight × value) */
  weight?: number;
}

// ---------------------------------------------------------------------------------------------------------------
// the exchange rates (§4.5 tier J): three numbers, at the architecture's priors

export const EXCHANGE = {
  /** fixations per action: one fixation ≈ 250 ms (Rayner 1998), KLM's M ≈ 1.35 s (Card, Moran & Newell 1983): a
   *  decision ≈ 5 fixations (a scroll and re-find ≈ 10 is counted as two actions) */
  lambdaA: 5,
  /** fixations per failure: one glance budget B ≈ 10, "a wrong or missing answer costs at least another full look";
   *  the weakest prior, the owner's picks move it most */
  lambdaE: 10,
  /** fixations per unit of comfort excess: small (no published model links comfort to understanding, §M7) */
  lambdaC: 1,
} as const;

export const rateOf = (c: Currency): number =>
  c === "A" ? EXCHANGE.lambdaA : c === "E" ? EXCHANGE.lambdaE : c === "C" ? EXCHANGE.lambdaC : 1;

// ---------------------------------------------------------------------------------------------------------------
// the placeholders (terms.ts), as registry terms

const PLACEHOLDER_META: Record<string, { module: ModuleId; currency: Currency }> = {
  adequacy: { module: "M8", currency: "A" }, placement: { module: "M2", currency: "F" }, position: { module: "M1", currency: "E" },
  hidden: { module: "M3", currency: "E" }, waste: { module: "M7", currency: "C" }, stretch: { module: "M7", currency: "C" },
  family: { module: "M3", currency: "F" }, length: { module: "M6", currency: "A" }, load: { module: "M5", currency: "E" },
  motor: { module: "M6", currency: "A" }, stability: { module: "M5", currency: "F" }, author: { module: "author", currency: "F" },
  redundancy: { module: "M4", currency: "F" }, omitted: { module: "M8", currency: "E" }, coverage: { module: "M8", currency: "E" },
};

function placeholderTerm(t: ReaderTerm): Term {
  const meta = PLACEHOLDER_META[t.id] ?? { module: "author" as ModuleId, currency: "F" as Currency };
  return {
    id: t.id, module: meta.module, currency: meta.currency, level: t.row && !t.whole ? "row" : "page",
    status: "admitted", placeholder: true, says: t.standsFor, weight: t.weight,
    provenance: { kind: "declared", sources: [`terms.ts (a PLACEHOLDER: ${t.standsFor})`] },
    eval(x) {
      let v = 0;
      if (t.row) { let rank = 0; for (const r of x.d.rows) { const ps = r.ids.map((i) => x.d.placed[i]); v += t.row(r, ps, { rank }, x.ctx); rank += ps.length; } }
      const w = t.whole ? t.whole(x.d, x.ctx) : { value: 0, said: [] };
      v += w.value;
      return { value: Math.round(v * FIXED), raw: v, panels: [], why: w.said.join("; ") || (v ? `${v.toFixed(2)} demerits` : "") };
    },
    ...(t.row ? { row: t.row } : {}),
  };
}

export const PLACEHOLDERS: Term[] = TERMS.map(placeholderTerm);

// ---------------------------------------------------------------------------------------------------------------
// the registry

const REGISTRY = new Map<string, Term>();
/** the voting terms, and their ids, kept once per scoring mode (voting, evaluateCurrency) */
const VOTING = new Map<ScoringMode, Term[]>();
const VOTE_IDS = new Map<ScoringMode, Set<string>>();
for (const t of PLACEHOLDERS) REGISTRY.set(t.id, t);
// (the reader modules' terms: readers/index.ts lists them; a module file only exports its Term objects, so nothing
// here depends on the order modules are loaded in)
for (const t of READERS) register(t);

/** Add a term (an experiment or a test may add one at run time; a module's terms are listed in readers/index.ts).
 *  An id may be registered once. */
export function register(t: Term): Term {
  if (REGISTRY.has(t.id) && REGISTRY.get(t.id) !== t) throw new Error(`term ${t.id} registered twice`);
  REGISTRY.set(t.id, t);
  forgetVoting();
  return t;
}

/** Every term, the placeholders first, then by id. */
export function terms(): Term[] {
  return [...REGISTRY.values()].sort((a, b) => (a.placeholder === b.placeholder ? (a.id < b.id ? -1 : 1) : a.placeholder ? -1 : 1));
}
export const termById = (id: string) => REGISTRY.get(id);

/** A term's status: its status file's, else what it was written with. */
export function statusOf(t: Term): Status {
  const s = (STATUS as Record<string, StatusRecord | undefined>)[t.id]?.status;
  return (s as Status) || t.status;
}

/** The terms that vote in a scoring mode: weighted, the placeholders; currency, every admitted term, less the
 *  placeholders an admitted term replaces; validated (the experiment), the same over admitted and component-validated
 *  terms. Fixed for a build (the status files are compiled in), so kept once per mode. */
export function voting(mode: ScoringMode): Term[] {
  const got = VOTING.get(mode);
  if (got) return got;
  const all = terms();
  let out: Term[];
  if (mode === "weighted") out = all.filter((t) => t.placeholder && statusOf(t) === "admitted");
  else {
    const ok = (t: Term) => statusOf(t) === "admitted" || (mode === "validated" && statusOf(t) === "component-validated");
    const admitted = all.filter(ok);
    const replaced = new Set(admitted.filter((t) => !t.placeholder).flatMap((t) => t.replaces ?? []));
    out = admitted.filter((t) => !(t.placeholder && replaced.has(t.id)));
  }
  VOTING.set(mode, out);
  return out;
}
/** (a test or an experiment that registers a term at run time drops the kept lists) */
function forgetVoting() { VOTING.clear(); VOTE_IDS.clear(); }

// ---------------------------------------------------------------------------------------------------------------
// the score tuple

export interface ScoreTuple {
  /** hard violations */
  H: number;
  /** unmet aspirations, and their total shortfall (fixed point, in the terms' own units) */
  S: number; Sshort: number;
  /** fixation-equivalents, fixed point ×1000 */
  J: number;
}

/** The tuple as one safe integer, ordered exactly as the lexicographic tuple within its caps (H ≤ 8, S ≤ 9, shortfall
 *  ≤ 999 units, J < 1e11, i.e. 1e8 fixation-equivalents), so the search's integer comparisons work unchanged. */
export function encode(t: ScoreTuple): number {
  const H = Math.min(8, t.H), S = Math.min(9, t.S), Ss = Math.min(999, Math.round(t.Sshort / FIXED)), J = Math.min(1e11 - 1, Math.max(0, t.J));
  return H * 1e15 + S * 1e14 + Ss * 1e11 + J;
}
export function decode(n: number): ScoreTuple {
  const H = Math.floor(n / 1e15), S = Math.floor((n % 1e15) / 1e14), Ss = Math.floor((n % 1e14) / 1e11), J = n % 1e11;
  return { H, S, Sshort: Ss * FIXED, J };
}
export const compareTuples = (a: ScoreTuple, b: ScoreTuple) => a.H - b.H || a.S - b.S || a.Sshort - b.Sshort || a.J - b.J;

export interface Evaluated {
  /** each term's value in its units (a float: demerits for a placeholder, fixations, actions, a probability) */
  values: Record<string, number>;
  said: Record<string, string[]>;
  tuple: ScoreTuple;
  /** the encoded tuple (currency) or Σ weight × value (weighted) */
  score: number;
  /** J in fixation-equivalents (currency) or the weighted total in demerits */
  total: number;
  /** per term: what it counted, whether it voted */
  rows: TermRow[];
}

export interface TermRow {
  id: string; module: ModuleId; currency: Currency; level: HookLevel; status: Status; placeholder: boolean; votes: boolean;
  /** its value in its units (float) and, if it votes, its share of J (fixation-equivalents) */
  value: number; inJ: number;
  byQuestion?: Record<string, number>;
  panels: string[]; why: string;
  aspiration?: { limit: number; met: boolean };
  error?: string;
}

/** The input terms read, its geometry and questions built once, on first use. */
export function inputOf(d: LayoutDescription, ctx: TermContext): TermInput {
  let g: PageGeometry | null = null, q: Question[] | null = null;
  return { d, ctx, geometry: () => (g ??= geometryOf(d, ctx.byId)), questions: () => (q ??= questionsOf(d, ctx.all)) };
}

/** Score a layout by a set of terms in currency scoring (the tuple), or explain every term. `vote`: the ids that vote
 *  (the rest are computed and shown, weight zero). A term that throws never breaks the page: it is shown with its
 *  error and does not vote. */
export function evaluateTerms(d: LayoutDescription, ctx: TermContext, list: Term[], vote: Set<string>): Evaluated {
  const x = inputOf(d, ctx);
  const weightOf = (id: string) => { const q = x.questions().find((y) => y.id === id); return q ? q.weight : 0; };
  const values: Record<string, number> = {}, said: Record<string, string[]> = {};
  const rows: TermRow[] = [];
  let H = 0, S = 0, Sshort = 0, J = 0;
  // (E terms per question combine as a noisy-OR, 1 − Π(1 − p_k): independent ways of failing need no weights, §4.2;
  // several estimates of one way of failing (Term.failure) enter it once, as their mean)
  const Ef = new Map<string, Map<string, number[]>>();     // question → way of failing → the voting estimates
  for (const t of list) {
    const status = statusOf(t);
    const votes = vote.has(t.id);
    let e: TermEval;
    try { e = t.eval(x); }
    catch (err) {
      rows.push({ id: t.id, module: t.module, currency: t.currency, level: t.level, status, placeholder: !!t.placeholder, votes: false, value: 0, inJ: 0, panels: [], why: "", error: String(err) });
      continue;
    }
    let fx = e.value;
    if (!fx && e.byQuestion) fx = Math.round(FIXED * Object.entries(e.byQuestion).reduce((a, [q, v]) => a + weightOf(q) * v, 0));
    const v = e.raw ?? fx / FIXED;
    values[t.id] = v;
    said[t.id] = e.why ? [e.why] : [];
    let inJ = 0;
    const asp = t.aspiration != null ? { limit: t.aspiration, met: v <= t.aspiration + 1e-9 } : undefined;
    if (votes) {
      if (t.currency === "hard") H += Math.round(v);
      else if (t.currency === "aspiration") { if (v > 1e-9) { S += 1; Sshort += fx; } }
      else if (t.placeholder) { inJ = fixed(t.weight ?? 1, v); J += inJ; }
      else if (t.currency === "E" && e.byQuestion) {
        const f = t.failure ?? t.id;
        for (const [q, p] of Object.entries(e.byQuestion)) {
          const byF = Ef.get(q) ?? new Map<string, number[]>();
          Ef.set(q, byF);
          const ps = byF.get(f) ?? [];
          byF.set(f, ps);
          ps.push(Math.min(1, Math.max(0, p)));
        }
      }
      else { inJ = Math.round(rateOf(t.currency) * fx); J += inJ; }
      if (asp && !asp.met) { S += 1; Sshort += Math.round((v - asp.limit) * FIXED); }
    }
    rows.push({ id: t.id, module: t.module, currency: t.currency, level: t.level, status, placeholder: !!t.placeholder, votes, value: v,
      inJ: inJ / FIXED, ...(e.byQuestion ? { byQuestion: e.byQuestion } : {}), panels: e.panels, why: e.why, ...(asp ? { aspiration: asp } : {}) });
  }
  for (const [q, byF] of Ef) {
    let miss = 1;
    for (const ps of byF.values()) miss *= 1 - ps.reduce((a, b) => a + b, 0) / ps.length;
    J += Math.round(EXCHANGE.lambdaE * weightOf(q) * (1 - miss) * FIXED);
  }
  const tuple: ScoreTuple = { H, S, Sshort, J };
  return { values, said, tuple, score: encode(tuple), total: J / FIXED, rows };
}

/** Currency scoring of a candidate (the search calls it in place of terms.ts `evaluate`); `mode` "validated" for the
 *  experiment. */
export function evaluateCurrency(d: LayoutDescription, ctx: TermContext, mode: ScoringMode = "currency"): Evaluated {
  const list = voting(mode);
  let ids = VOTE_IDS.get(mode);
  if (!ids) { ids = new Set(list.map((t) => t.id)); VOTE_IDS.set(mode, ids); }
  return evaluateTerms(d, ctx, list, ids);
}

/** The row breaker's terms in currency scoring: each voting row-level term as a terms.ts ReaderTerm whose weight puts
 *  its value in J's fixed point (a placeholder at its weight; a module term at its currency's rate; a hard term at the
 *  tuple's H place). */
export function rowTermsFor(mode: ScoringMode): ReaderTerm[] {
  if (mode === "weighted") return TERMS;
  return voting(mode).filter((t) => t.row && t.currency !== "aspiration").map((t) => ({
    id: t.id, standsFor: t.says, placeholder: !!t.placeholder, threshold: Infinity,
    weight: t.placeholder ? (t.weight ?? 1) : t.currency === "hard" ? 1e15 / FIXED : rateOf(t.currency),
    row: t.row,
  }));
}

/** Every registered term computed on a layout (the chosen one), and which voted in this mode: the debug view, the
 *  judging page and `check` read it. Never on the search's path. */
export function explain(d: LayoutDescription, ctx: TermContext, mode: ScoringMode): Evaluated & { mode: ScoringMode } {
  const vote = new Set(voting(mode).map((t) => t.id));
  return { ...evaluateTerms(d, ctx, terms(), vote), mode };
}

/** The scoring mode a page asks for: `?scoring=currency` in its address, or `ergostat.solver.scoring` kept in the
 *  browser (for experiments and the judging page); "weighted" otherwise. Read on the main thread (a worker has no
 *  localStorage) and passed to the solver. */
export function scoringSetting(): ScoringMode {
  try {
    const u = typeof location !== "undefined" ? new URLSearchParams(location.search).get("scoring") : null;
    if (u === "currency" || u === "weighted" || u === "validated") return u;
    const k = typeof localStorage !== "undefined" ? localStorage.getItem("ergostat.solver.scoring") : null;
    const kk = k ? k.replace(/"/g, "") : null;
    if (kk === "currency" || kk === "validated") return kk;
  } catch { /* not kept */ }
  return "weighted";
}

export type { PageGeometry, Question, PanelFacts };
