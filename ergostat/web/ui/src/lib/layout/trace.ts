/* The solve trace: why the solver chose a layout, for the owner to read (the owner, 2026-12-06: "I would like to know
   why a certain layout was chosen, what things it was optimizing for and what value it had ... I am very likely to
   misinterpret a panel chosen for little to no reason as something that I need to comment on").

   An INSPECTION TOOL, like the browser's devtools: never page content, never a panel kind, never on a dashboard. It is
   recorded only when asked (`solve(page, { why: true })`, which the page does only with explain on: `?explain` in the
   address, or Alt+Shift+E), and costs nothing otherwise.

   A search solver's decision path is not a reason (it tried things in some order); the honest "why" is a
   COUNTERFACTUAL: the score of the best nearby layout without the panel, or with it a place later or at another width,
   against the chosen one's. Every number here is a score difference in the solver's own units (demerits in "weighted"
   scoring, fixation-equivalents in "currency"), broken down by term, each term in its own words.

   This file is the stable interface: the search fills a `TraceProbe` (solve.ts), and the term breakdown reads the
   registry (registry.ts: each term's weight or currency rate, its module, status and words), so the placeholder
   terms and the reader models' terms explain alike. */

import type { LayoutDescription, PanelFacts } from "./description";
import { byTuple, decode, rateOf, statusOf, termById, voting, type ScoringMode } from "./registry";
import { questionsOf } from "./questions";
import { geometryOf } from "./geometry";
import { attention } from "./readers/m1-attention";
import { chainOf, ttffWithin, viewportOf, GLANCE_B, type PanelView } from "./readers/m2-paths";
import { elementConstants, elementDataInk } from "./readers/eyes-elements";

/** Below this (in score units) a panel is there for little reason: the overlay says so, so it is not commented on. */
export const LOW_VALUE = 0.25;

/** Each term in a few plain words (the overlay's), else its own `says`. */
const SHORT: Record<string, string> = {
  position: "importance × where the eye lands", coverage: "a question answered", omitted: "what the YAML gave",
  length: "the page's length", hidden: "what a form leaves out", waste: "white space", stretch: "stretched past its content",
  adequacy: "a way to narrow", placement: "a filter next to what it narrows", family: "parts of one figure together",
  load: "what a screen asks to hold", motor: "targets easy to hit", stability: "where it was last time",
  author: "the YAML's size", redundancy: "the same thing twice",
};
export const wordsOf = (id: string) => SHORT[id] ?? termById(id)?.says ?? id;

export interface TermLine {
  id: string; words: string; says: string;
  /** its value in its own units */
  value: number;
  /** what one unit of it costs (a placeholder's weight, a module term's currency rate) */
  weight: number;
  /** weight × value: its part of the total */
  contribution: number;
  said: string[]; module?: string; currency?: string; status?: string; votes: boolean;
}

export interface TermDelta { id: string; words: string; delta: number }
/** Another layout against the chosen one: `delta` > 0, it scores worse (by that much); its terms' deltas, largest first. */
export interface Diff { delta: number; tier?: "hard rule" | "aspiration"; terms: TermDelta[] }

export interface CandidateLine {
  id: string; title: string; kind: string; origin: "given" | "candidate"; question?: string; scope?: string;
  importance: number; why: string; empty: boolean; info?: number; infoSaid?: string;
  decision: "shown" | "folded" | "left out" | "not added" | "nothing to draw";
  because: string;
  /** with it on the page (for one not shown): what that would cost */
  withIt?: Diff | null;
}

export interface PanelLine {
  id: string; title: string; question?: string; covers: string[]; rank: number; row: number; col: number; span: number; fit: string;
  /** the best nearby page without it, against this one: its value (null: no legal page without it) */
  without: Diff | null;
  value: number | null;
  low: boolean;
  /** what keeps it on the page when its value is low or negative */
  keptBy?: string;
  later: Diff | null; earlier: Diff | null; resized: Diff | null;
  /** the filters it writes (the names, how many panels they narrow) and the writer whose filter narrows it */
  writes?: { names: string[]; readers: number }[];
  readBy?: string[];
  /** the terms that put it where it is (what a move would cost), in words */
  placedBy: string[];
  note: string[];
}

export interface RunnerUp { rank: number; total: number; diff: Diff; differs: string[] }

export interface SolveTrace {
  version: 1;
  /** whose account this is: the constraint model's (its takeaways, rules and why-nots; no weighted worth), or the quick
   *  layout drawn while the model solves (no worth either: it is not the model's) */
  account?: "model" | "quick";
  mode: ScoringMode;
  unit: "demerits" | "fixation-equivalents";
  total: number;
  terms: TermLine[];
  questions: { id: string; weight: number; answering: string[]; folded: string[]; words?: string }[];
  candidates: CandidateLine[];
  panels: Record<string, PanelLine>;
  runnersUp: RunnerUp[];
  search: { evaluated: number; work: number; ms: number; winner: string; exact: string; ended: string; budget: number; traceMs: number };
  /** WHY NOT, from a constraint solver (ergostat.solver.backend; invariant 14 as of 2026-12-06): for a panel, a form
   *  or a placement that is not in the layout, a minimal set of constraints that together make it unsatisfiable (an
   *  unsat core). A backend that has them fills this; the explain overlay shows them before any score difference. */
  conflicts?: Conflict[];
  /** the chosen layout scored again by the probe: true when it scores as chosen (the counterfactuals are on its scale) */
  rescored: boolean;
  /** filled by the page: its base query, and the page as its YAML lays it out (the hand/solve switch's other side) */
  base?: { query?: string; purpose?: string };
  hand?: { total: number; diff: Diff };
  drawn?: { from: string; differs: string[] };
  /** every registered term on this layout, the reader models' and the placeholders' (registry.ts `explain`): its
   *  module, currency, status, value, whether it votes, its words; filled by the search from `layout.reader` */
  models?: ModelRow[];
  /** what the eye models say of this layout (M1 attention, M2 gaze chain), when they are in */
  eyes?: Eyes | null;
}

/** One "why not": what could not be (a panel on the page, at a place, in a form), and the constraints that together
 *  forbid it, each in its own words; minimal: drop any one and it becomes possible. */
export interface Conflict {
  /** the panel it is about (an id), or none for the page as a whole */
  panel?: string;
  /** what was asked: "on the page", "first", "at 6/12", "drawn whole" ... */
  what: string;
  constraints: { id: string; says: string; kind?: "hard" | "preference" | "fact" }[];
}

export interface ModelRow { id: string; module: string; currency: string; status: string; placeholder: boolean; votes: boolean; value: number; inJ: number; panels: string[]; why: string; says: string; error?: string }

export interface Eyes {
  /** M1: each panel's share of the fixations in the first 3 s (and the background's) */
  attention: Record<string, number>; background: number;
  /** M2, over the FIRST SCREEN only (the solver's fold): where the first fixation lands, the expected fixations before
   *  each panel there is first looked at (within the glance budget B), the chance each panel is looked at within the
   *  glance (below the fold: only after scrolling to it), and the likeliest path over the first screen */
  first: Record<string, number>; ttff: Record<string, number>; reach: Record<string, number>; path: string[]; B: number;
  status: Record<string, string>;
  /** the gaze chain itself (its panels, start and k × k transitions, row-major), so the overlay can draw the path over
   *  only what is on the reader's real first screen (readers/viewport.ts), and the fold the solver assumed */
  chain?: { ids: string[]; p0: number[]; P: number[] };
  fold?: number;
  /** per panel, the viewport facts (readers/m2-paths.ts `viewportOf`): on the first screen fully, partly or not, the
   *  scroll it needs, P(in view within the glance), P(looked at within it); and the glance in seconds */
  view?: Record<string, PanelView>;
  glance?: number;
  /** per panel, from its PREDICTED elements (readers/eyes-elements.ts `elementConstants`): its answer elements, the
   *  looks before one is first looked at (within B) and P(one is seen in the glance): MODEL.md's constants */
  elements?: Record<string, { ids: string[]; by: "answer" | "content"; looks: number; seen: number }>;
  /** the page's data-ink from its PREDICTED elements (readers/eyes-elements.ts `elementDataInk`): data ink / all ink by
   *  area, the page's and each panel's (Tufte; the owner, 2026-12-06) */
  dataInk?: { ratio: number; data: number; all: number; panels: Record<string, number> };
}

/** The eye models' reading of a layout (M1 attention, M2 gaze chain), or null when they are not in or fail. */
export function eyesOf(d: LayoutDescription, byId: Map<string, PanelFacts>): Eyes | null {
  try {
    const g = geometryOf(d, byId);
    const a = attention(g, "3");
    // (the whole-page chain only for the overlay, which conditions it on the reader's real first screen; every number
    // here is the viewport's: the chain within the first screen, scrolling for what is below it)
    const whole = chainOf(g), v = viewportOf(g), c = v.first;
    const first: Record<string, number> = {}, ttff: Record<string, number> = {}, reach: Record<string, number> = {}, view: Record<string, PanelView> = {};
    c.ids.forEach((id, i) => { first[id] = c.p0[i]; ttff[id] = ttffWithin(c, new Set([i])); });
    for (const [id, pv] of v.panels) { reach[id] = pv.pLooked; view[id] = pv; }
    // (the likeliest path: from the likeliest first landing, each step to the likeliest panel not yet looked at)
    const path: number[] = [];
    if (c.k) {
      let at = 0;
      for (let i = 1; i < c.k; i++) if (c.p0[i] > c.p0[at]) at = i;
      path.push(at);
      while (path.length < Math.min(c.k, 8)) {
        let nx = -1;
        for (let j = 0; j < c.k; j++) if (!path.includes(j) && (nx < 0 || c.P[at * c.k + j] > c.P[at * c.k + nx])) nx = j;
        if (nx < 0) break;
        path.push(nx); at = nx;
      }
    }
    const status: Record<string, string> = {};
    for (const id of ["m1.glance", "m1.prior", "m2.ttff", "m2.reach", "m2.order"]) { const t = termById(id); if (t) status[id] = statusOf(t); }
    return { attention: Object.fromEntries(a.panels), background: a.background, first, ttff, reach, path: path.map((i) => c.ids[i]), B: GLANCE_B, status,
      chain: { ids: whole.ids, p0: Array.from(whole.p0), P: Array.from(whole.P) }, fold: d.fold, view, glance: v.glance,
      elements: (() => { try { return elementConstants(g, byId); } catch { return undefined; } })(),
      dataInk: (() => { try { const x = elementDataInk(g, byId); return { ratio: x.ratio, data: x.data, all: x.all, panels: Object.fromEntries(x.panels.map((p) => [p.panel, p.ratio])) }; } catch { return undefined; } })() };
  } catch { return null; }
}

/** What the search gives the trace: a scored layout and a way to score another. */
export interface Scored0 { desc: LayoutDescription; values: Record<string, number>; said: Record<string, string[]>; score: number; total: number }
export interface Presence0 { folded: Set<string>; dropped: Set<string>; added: Set<string> }
export interface TraceProbe {
  mode: ScoringMode;
  panels: PanelFacts[];
  chosen: Scored0;
  /** the presence the chosen layout has */
  presence: Presence0;
  /** score a nearby layout: this presence, these links, this order (exact: only it; else also the greedy order), a
   *  panel kept off one span; null when no legal layout */
  score(pr: Presence0, order: string[], exact: boolean, exclude?: { id: string; span: number }): Scored0 | null;
  /** the unit (a titled row, else the panel) a panel moves with */
  unitOf(id: string): string;
  gone: Set<string>;
  yamlFolded: string[];
  runners: Scored0[];
  search: SolveTrace["search"];
}

// ---------------------------------------------------------------------------------------------------------------

const rateFor = (id: string, mode: ScoringMode): number => {
  const t = termById(id);
  if (!t) return 1;
  if (t.placeholder || mode === "weighted") return t.weight ?? 1;
  return rateOf(t.currency);
};

export function termLines(values: Record<string, number>, said: Record<string, string[]>, mode: ScoringMode): TermLine[] {
  const vote = new Set(voting(mode).map((t) => t.id));
  return Object.entries(values).map(([id, value]) => {
    const t = termById(id), weight = rateFor(id, mode);
    return { id, words: wordsOf(id), says: t?.says ?? id, value, weight, contribution: Math.round(weight * value * 1000) / 1000, said: said[id] || [],
      module: t?.module, currency: t?.currency, status: t ? statusOf(t) : undefined, votes: vote.has(id) };
  }).sort((a, b) => b.contribution - a.contribution || (a.id < b.id ? -1 : 1));
}

/** Terms a counterfactual leaves out: where things were the last time this viewer saw the page says where a panel
 *  is, never why it is worth its place (a page seen before would explain everything as "it was there"). Shown in the
 *  score by term, never in a diff. */
export const NOT_A_REASON = new Set(["stability"]);

/** `other` against `chosen`: positive, `other` is worse; the sum of its terms' deltas (NOT_A_REASON left out). */
export function diffOf(chosen: Scored0, other: Scored0, mode: ScoringMode): Diff {
  const terms: TermDelta[] = [];
  let sum = 0;
  for (const id of new Set([...Object.keys(chosen.values), ...Object.keys(other.values)])) {
    if (NOT_A_REASON.has(id)) continue;
    const d = rateFor(id, mode) * ((other.values[id] ?? 0) - (chosen.values[id] ?? 0));
    sum += d;
    if (Math.abs(d) >= 0.005) terms.push({ id, words: wordsOf(id), delta: Math.round(d * 100) / 100 });
  }
  terms.sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta) || (a.id < b.id ? -1 : 1));
  let tier: Diff["tier"];
  if (byTuple(mode)) {
    const a = decode(chosen.score), b = decode(other.score);
    if (a.H !== b.H) tier = "hard rule"; else if (a.S !== b.S) tier = "aspiration";
  }
  return { delta: Math.round(sum * 100) / 100, ...(tier ? { tier } : {}), terms };
}

const sign = (x: number) => `${x >= 0 ? "+" : "−"}${Math.abs(x).toFixed(Math.abs(x) < 0.1 && x !== 0 ? 2 : 1)}`;
const topTerms = (d: Diff, n = 2, pos = true) => d.terms.filter((t) => (pos ? t.delta > 0 : t.delta < 0)).slice(0, n)
  .map((t) => `${t.words} ${sign(t.delta)}`).join(", ");

/** What changed between two layouts, in a few words. */
export function differs(a: LayoutDescription, b: LayoutDescription, title: (id: string) => string = (x) => x): string[] {
  const out: string[] = [];
  const A = new Set(Object.keys(a.placed)), B = new Set(Object.keys(b.placed));
  for (const id of B) if (!A.has(id)) out.push(`${title(id)} on the page`);
  for (const id of A) if (!B.has(id)) out.push(`${title(id)} ${b.folded.includes(id) ? "folded" : "off the page"}`);
  const oa = a.order.filter((i) => B.has(i)), ob = b.order.filter((i) => A.has(i));
  const k = oa.findIndex((x, i) => x !== ob[i]);
  if (k >= 0) out.push(`${title(ob[k])} before ${title(oa[k])}`);
  for (const id of A) {
    if (!B.has(id)) continue;
    const p = a.placed[id], q = b.placed[id];
    if (p.span !== q.span) out.push(`${title(id)} ${p.span}/12 → ${q.span}/12`);
    else if (p.fit !== q.fit) out.push(`${title(id)} ${p.fit} → ${q.fit}`);
  }
  const la = new Set(a.links.map((l) => `${l.writer}:${l.names.join("/")}`)), lb = new Set(b.links.map((l) => `${l.writer}:${l.names.join("/")}`));
  for (const l of lb) if (!la.has(l)) out.push(`a filter by ${title(l.split(":")[0])}`);
  for (const l of la) if (!lb.has(l)) out.push(`no filter by ${title(l.split(":")[0])}`);
  return out.slice(0, 5);
}

/** The trace of a solved layout, from the search's probe. Pure but for the probe's scoring. */
export function buildTrace(p: TraceProbe, t0: number, now: () => number): SolveTrace {
  const { mode, chosen } = p;
  const d = chosen.desc;
  const byId = new Map(p.panels.map((x) => [x.id, x]));
  const title = (id: string) => byId.get(id)?.title || id;
  const order = d.order;
  const rescore = p.score(p.presence, order, true);
  const rescored = !!rescore && rescore.score === chosen.score;
  const vs = (s: Scored0 | null) => (s ? diffOf(chosen, s, mode) : null);
  const qs = questionsOf(d, p.panels);
  const questionOf = (f: PanelFacts) => f.view ?? (f.origin === "given" ? `panel:${f.id}` : undefined);
  const scopeOf = (f: PanelFacts) => { const s = (f as unknown as { scope?: unknown }).scope; return typeof s === "string" ? s : s && typeof s === "object" ? JSON.stringify(s) : undefined; };

  // each panel on the page: its value (the best nearby page without it), and what a move would cost
  const panels: Record<string, PanelLine> = {};
  const units = (o: string[]) => { const us: string[][] = []; for (const id of o) { const k = p.unitOf(id); if (us.length && p.unitOf(us[us.length - 1][0]) === k) us[us.length - 1].push(id); else us.push([id]); } return us; };
  const moved = (id: string, by: 1 | -1): string[] | null => {
    const us = units(order);
    const ui = us.findIndex((u) => u.includes(id));
    const u = us[ui], xi = u.indexOf(id);
    if (u.length > 1 && xi + by >= 0 && xi + by < u.length) { const m = [...u]; [m[xi], m[xi + by]] = [m[xi + by], m[xi]]; us[ui] = m; }
    else if (ui + by >= 0 && ui + by < us.length) { [us[ui], us[ui + by]] = [us[ui + by], us[ui]]; }
    else return null;
    return us.flat();
  };
  for (const [rank, id] of order.entries()) {
    const f = byId.get(id), pl = d.placed[id];
    if (!f || !pl || f.silent) continue;
    const off = (pr: Presence0) => p.score(pr, order.filter((x) => x !== id), false);
    let without: Scored0 | null = null;
    if (f.origin === "candidate") without = off({ ...p.presence, added: new Set([...p.presence.added].filter((x) => x !== id)) });
    else {
      // (as the search would do without it: folded into "More on this page", its siblings with it; left out only when
      // empty or a repeat of another, as the search's own moves)
      const sibs = f.family ? p.panels.filter((x) => x.family === f.family).map((x) => x.id) : [id];
      const dup = p.panels.some((q) => q !== f && q.sig === f.sig && q.origin !== "candidate");
      const a = f.empty || dup ? off({ ...p.presence, dropped: new Set([...p.presence.dropped, id]) }) : null;
      const b = off({ ...p.presence, folded: new Set([...p.presence.folded, ...sibs]) });
      without = a && (!b || a.score <= b.score) ? a : b;
    }
    const w = vs(without);
    const value = w ? w.delta : null;
    const later = moved(id, 1), earlier = moved(id, -1);
    const L = later ? vs(p.score(p.presence, later, true)) : null;
    const E = earlier ? vs(p.score(p.presence, earlier, true)) : null;
    const R = vs(p.score(p.presence, order, true, { id, span: pl.span }));
    // (what put it here: the terms a move away would cost most, of the moves that cost; none when a move scores better)
    const placedBy: string[] = [];
    for (const x of [L, E].filter((m): m is Diff => !!m && m.delta > 0).sort((a, b) => b.delta - a.delta))
      for (const t of x.terms) if (t.delta > 0 && !placedBy.includes(t.words) && placedBy.length < 2) placedBy.push(t.words);
    const low = value != null && value < LOW_VALUE;
    const linked = d.links.some((l) => l.writer === id || l.readers.includes(id));
    const quick = p.search.ended === "quick";
    const keptBy = !low ? undefined : f.head ? "it is the page's head (a hard rule)" : f.lead ? "what the page is for is always on it (a hard rule)"
      : value == null ? "there is no legal page without it (a hard rule)"
      : linked ? "it is part of a filter (a writer or a reader)"
      : f.origin === "given" && f.importance >= 2 && !f.empty ? "the page's YAML gives it, and the search never folds the page's first answers (importance ≥ 2)"
      : value > 0 ? (f.origin === "given" ? "the page's YAML gives it, and folding it gains nothing" : "it was added for a question it answers; folding it now gains little")
      : quick ? "this layout is the one last searched here, laid out again for these answers (not searched again): the search kept it then, and its answers may have changed since"
      : f.origin === "given" ? "the page's YAML gives it, and the search did not fold it from where it stopped (a local optimum)"
      : "it was added for a question it answers, and the search does not take candidates off again";
    const q = questionOf(f);
    const writes = d.links.filter((l) => l.writer === id).map((l) => ({ names: l.names, readers: l.readers.length }));
    const readBy = d.links.filter((l) => l.readers.includes(id)).map((l) => l.writer);
    const line: PanelLine = { ...(writes.length ? { writes } : {}), ...(readBy.length ? { readBy } : {}), id, title: title(id), question: q, covers: [q, scopeOf(f)].filter((x): x is string => !!x), rank: rank + 1, row: pl.row, col: pl.col,
      span: pl.span, fit: pl.fit, without: w, value, low, ...(keptBy ? { keptBy } : {}), later: L, earlier: E, resized: R, placedBy, note: [] };
    line.note = noteOf(line, f);
    panels[id] = line;
  }

  // every panel the search could use: shown, folded, left out or not added, and why
  const candidates: CandidateLine[] = [];
  for (const f of p.panels) {
    if (f.silent || f.head) continue;
    const base = { id: f.id, title: f.title || f.id, kind: f.kind, origin: f.origin, question: questionOf(f), scope: scopeOf(f), importance: Math.round(f.importance * 100) / 100,
      why: f.why, empty: f.empty, ...(f.info != null ? { info: f.info } : {}), ...(f.infoSaid ? { infoSaid: f.infoSaid } : {}) };
    if (d.placed[f.id]) { const pl = panels[f.id]; candidates.push({ ...base, decision: "shown", because: pl?.value != null ? `worth ${sign(pl.value)}` : "on the page" }); continue; }
    if (p.gone.has(f.id)) { candidates.push({ ...base, decision: "nothing to draw", because: "its answer had nothing to draw at load: never on the page (a hard rule)" }); continue; }
    const at = [...order, f.id];
    let withIt: Diff | null = null, decision: CandidateLine["decision"], because: string;
    if (f.origin === "candidate") {
      decision = d.folded.includes(f.id) ? "folded" : "not added";
      withIt = vs(p.score({ ...p.presence, added: new Set([...p.presence.added, f.id]), folded: new Set([...p.presence.folded].filter((x) => x !== f.id)) }, at, false));
      const better = p.panels.find((x) => x !== f && x.view && x.view === f.view && d.placed[x.id] && x.importance >= f.importance);
      because = better ? `its question is answered by ${title(better.id)}` : withIt && withIt.delta <= 0 ? "it answers nothing the page does not (a candidate is added only for a question it answers)" : "the page is better without it";
    } else if (d.folded.includes(f.id)) {
      decision = "folded";
      withIt = vs(p.score({ ...p.presence, folded: new Set([...p.presence.folded].filter((x) => x !== f.id)) }, at, false));
      because = p.yamlFolded.includes(f.id) ? "its YAML row is folded" : f.prose ? "prose with no figure starts folded" : "the page is better with it folded";
    } else {
      decision = "left out";
      withIt = vs(p.score({ ...p.presence, dropped: new Set([...p.presence.dropped].filter((x) => x !== f.id)) }, at, false));
      because = "the page is better without it";
    }
    if (withIt && withIt.delta > 0) because += `: with it ${sign(withIt.delta)} (${topTerms(withIt) || "no one term"})`;
    candidates.push({ ...base, decision, because, withIt });
  }

  const seen = new Set<string>();
  const runnersUp: RunnerUp[] = [];
  for (const r of p.runners) {
    const ds = differs(d, r.desc, title);
    const k = ds.join("|");
    if (!ds.length || seen.has(k)) continue;
    seen.add(k);
    runnersUp.push({ rank: runnersUp.length + 2, total: r.total, diff: diffOf(chosen, r, mode), differs: ds });
    if (runnersUp.length >= 3) break;
  }

  return {
    version: 1, mode, unit: byTuple(mode) ? "fixation-equivalents" : "demerits", total: chosen.total,
    terms: termLines(chosen.values, chosen.said, mode),
    questions: qs.map((q) => ({ id: q.id, weight: Math.round(q.weight * 100) / 100, answering: q.answering, folded: q.folded,
      words: q.panels.map((i) => byId.get(i)).find((x) => x?.origin === "candidate")?.title })),
    candidates, panels, runnersUp, rescored,
    search: { ...p.search, traceMs: Math.round(now() - t0) },
  };
}

/** A panel's margin note, in plain words: its first line the headline (drawn always), the rest on hover. */
export function noteOf(l: PanelLine, f?: PanelFacts): string[] {
  const q = f?.origin === "candidate" ? f.title : l.question && !l.question.startsWith("panel:") ? l.question : null;
  const answers = q ? `answers: ${q}` : "given by the page's YAML";
  const sibs = f?.family ? " (folded with its siblings: one figure in parts)" : "";
  const cost = l.without?.terms.filter((t) => t.delta < 0).slice(0, 2).map((t) => `${t.words} ${Math.abs(t.delta).toFixed(1)}`).join(", ") ?? "";
  let head: string, worth: string;
  if (l.value == null) { head = `required: ${l.keptBy ?? "a hard rule"}`; worth = `no legal page without it: ${l.keptBy ?? "a hard rule"}`; }
  else if (l.low && f && (f.head || f.lead)) {
    head = `required: ${f.head ? "the page's head" : "what the page is for"} (a hard rule; ${sign(l.value)} as a score)`;
    worth = `${sign(l.value)} over the page without it, but on the page by a hard rule: ${l.keptBy}`;
  } else if (l.low) {
    head = `low value (${sign(l.value)}): not a reason to comment on it`;
    worth = `${l.value < 0 ? `the page would score ${Math.abs(l.value).toFixed(1)} better without it${sibs}` : `${sign(l.value)} over the page without it${sibs}`}; here because ${l.keptBy}`;
  } else {
    head = `worth ${sign(l.value)}: ${topTerms(l.without!, 1, true) || "several terms"} · ${answers}`;
    worth = `worth ${sign(l.value)} over the page without it${sibs}: ${topTerms(l.without!, 3, true) || "several terms"}${cost ? `; it costs ${cost}` : ""}`;
  }
  const place = l.placedBy.length ? `placed #${l.rank} by ${l.placedBy.join(" and ")}`
    : (l.later || l.earlier) ? `#${l.rank}: no move tried costs (the order is not held here by the score)` : `#${l.rank}`;
  const moves = [l.later && `a place later ${sign(l.later.delta)}`, l.earlier && `a place earlier ${sign(l.earlier.delta)}`].filter(Boolean).join(", ");
  return [head, answers, worth, `${place}${moves ? `; ${moves}` : ""}`, `${l.span}/12, ${l.fit}${l.resized ? `; at another width ${sign(l.resized.delta)}${l.resized.terms.length ? ` (${l.resized.terms.slice(0, 2).map((t) => `${t.words} ${sign(t.delta)}`).join(", ")})` : ""}` : ""}`];
}

/** The trace as grouped console output, for devtools. */
export function logTrace(t: SolveTrace, where = ""): void {
  if (typeof console === "undefined" || !console.groupCollapsed) return;
  const u = t.unit === "demerits" ? "rule cost" : "fixation-equivalents";
  console.groupCollapsed(`ergostat layout ${where}: ${t.total.toFixed(2)} ${u} (lower is better), ${Object.keys(t.panels).length} panels; window.__ergostatLayout.trace`);
  console.log(`search: ${t.search.winner}, ended ${t.search.ended}, exact ${t.search.exact}, ${t.search.evaluated} layouts, work ${t.search.work}/${t.search.budget}, ${Math.round(t.search.ms)} ms; trace ${t.search.traceMs} ms${t.rescored ? "" : " (the probe did not rescore the chosen layout exactly: values approximate)"}`);
  console.table(t.terms.filter((x) => x.value || x.contribution).map((x) => ({ term: x.id, words: x.words, value: +x.value.toFixed(3), weight: x.weight, contribution: +x.contribution.toFixed(3), votes: x.votes, said: x.said.join("; ") })));
  for (const l of Object.values(t.panels).sort((a, b) => a.rank - b.rank)) {
    console.groupCollapsed(`#${l.rank} ${l.title}: ${l.value == null ? "required" : (l.value >= 0 ? "+" : "") + l.value.toFixed(2)}${l.low ? "  (low value)" : ""}`);
    for (const s of l.note.slice(1)) console.log(s);
    const rows: Record<string, unknown>[] = [];
    for (const [what, x] of [["without it", l.without], ["a place later", l.later], ["a place earlier", l.earlier], ["another width", l.resized]] as const)
      if (x) for (const tm of x.terms) rows.push({ counterfactual: what, term: tm.id, delta: tm.delta });
    if (rows.length) console.table(rows);
    console.groupEnd();
  }
  const off = t.candidates.filter((c) => c.decision !== "shown");
  if (off.length) { console.groupCollapsed(`not on the page: ${off.length}`); console.table(off.map((c) => ({ id: c.id, title: c.title, decision: c.decision, because: c.because }))); console.groupEnd(); }
  if (t.runnersUp.length) { console.groupCollapsed("runner-ups"); console.table(t.runnersUp.map((r) => ({ rank: r.rank, worse: r.diff.delta, differs: r.differs.join("; "), terms: topTerms(r.diff, 3) }))); console.groupEnd(); }
  console.groupEnd();
}
