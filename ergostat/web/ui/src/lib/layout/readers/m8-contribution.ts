/* M8, contribution and coverage (ARCHITECTURE §4.3 M8; docs/solver/proposals/m8-contribution.md). General reader
   psychology over the page's questions (questions.ts), nothing page-specific:
   - a question is about things: (source, field, over time or over rows) read from its panels' model queries, or the
     model's elements a drawing draws (facts.ts `queries`, `elements`);
   - a panel answers a thing as well as its form lets a reader answer that kind of question (Amar, Eagan & Stasko's
     low-level questions, read from the query's verbs; quality by form and question from a table: FLAT (1, every form
     alike) until the owner decides on the table fitted on Saket, Endert & Demiralp 2019, whose data has no licence),
     times how much of the thing it shows, times what its form keeps (1 / (1 + hidden));
   - coverage V = Σ_u w_u · mean over u's things of the best shown panel's quality: monotone submodular (Nemhauser,
     Wolsey & Fisher 1978), so a second panel saying the same thing adds nothing;
   - per question: E_u (the answer missing or misread) = 1 − coverage by what is shown or folded; A_u = the share of
     the answer only a folded panel gives (one unfold for all of it); F_u = the looks the answering form needs (F0, times the form's fitted ratio once a table ships;
     F0 for a question nothing answers: it is looked for);
   - redundancy: the share of what each shown panel answers that the other shown panels already answer, as the looks
     spent on it that bring nothing new (F).
   Four terms, all proposed (computed and explained, never voting): m8.coverage (E), m8.unfold (A), m8.answer-looks (F),
   m8.redundancy (F). The core (prepare once a page, score once a layout) is pure and exported for tests. */

import type { LayoutDescription, PanelFacts } from "../description";
import type { Question } from "../questions";
import type { Term, TermInput } from "../registry";

export type Atom = string;                               // "source\u0000field\u0000dim"
export interface M8Panel { id: string; kind: string; queries: string[]; elements?: string[]; draw?: Record<string, unknown> }
export interface M8Question { id: string; weight: number; kind: string; queries: string[]; elements?: string[];
  /** its own panels (questions.ts): one whose query says nothing readable about what it shows answers its own part
   *  of the question (the whole of it when it is the only one), never what the other panels say */
  own?: string[] }
export interface M8Table { q: Record<string, Record<string, number>>; look: Record<string, Record<string, number>> }

export const F0 = 3;     // looks to take in one panel's answer (title, main mark, a value): the solver's GLANCE.perPanel
const KEYS = new Set(["name", "title", "id"]);

export function tasksOf(queries: string[], kind: string): Record<string, number> {
  const q = queries.join(" ; ").toLowerCase();
  const tail = q.includes("| as ") ? q.split("| as ").pop()! : "";
  const t = new Set<string>();
  const sort = /\|\s*sort\b/.test(q), first = /\|\s*first\b/.test(q);
  if (sort && first) { t.add("Extremum"); t.add("Order"); } else if (sort) t.add("Order"); else if (first) t.add("Extremum");
  if (/\|\s*where\b/.test(q)) t.add("Filter");
  if (q.includes("count by time") || /^(series|time-chart)/.test(tail) || kind === "time-chart" || kind === "spans") { t.add("Range"); t.add("Anomalies"); t.add("Correlation"); }
  else if (/count by\b/.test(q) || q.includes("by state")) t.add("Distribution");
  if (/\b(state|alarm|off|how far|failed)\b/.test(q)) t.add("Anomalies");
  if (/\b(sum|total|spent|finished)\b/.test(q)) t.add("Derived");
  if (/^(dynamics|graph|process|control|blocks)/.test(tail) || kind === "diagram" || kind === "graph") t.add("Cluster");
  if (!t.size || ["stat", "table", "decisions", "document"].includes(kind)) t.add("Retrieve");
  const ks = [...t].sort();
  return Object.fromEntries(ks.map((k) => [k, 1 / ks.length]));
}

const SKIP = /^(\$\w+|all|as |sort|first|drop |say |keep \$)/;
function infoOne(query: string): Atom[] {
  const steps = query.split("|").map((s) => s.trim()).filter((s) => s && !SKIP.test(s));
  const src: string[] = []; let fields: string[] = [];
  for (const s of steps) {
    const m = /^show (.*)$/.exec(s);
    if (m) fields.push(...m[1].split(",").map((f) => f.trim()).filter(Boolean));
    else if (/^(where|count by|has|lacks)\b/.test(s)) continue;
    else src.push(s.split(" where ")[0].trim());
  }
  const view = /\|\s*as (dynamics|graph|process|control|blocks|diagram)\b/.exec(query);
  if (view) src.push(`as ${view[1]}`);
  const source = src.join(" / ") || "?";
  if (fields.some((f) => !KEYS.has(f))) fields = fields.filter((f) => !KEYS.has(f));
  const dim = /count by time|\|\s*as (series|time-chart)/.test(query) ? "time" : "rows";
  return (fields.length ? fields : ["*"]).map((f) => `${source}\u0000${f}\u0000${dim}`);
}

/** What a question (or panel) is about: its queries' sources and fields, or the elements a drawing draws. */
export function infoOf(queries: string[], elements?: string[]): Atom[] {
  if (elements && elements.length) {
    const view = /\|\s*as (\w[\w-]*)/.exec(queries[0] || "");
    return [...new Set(elements.map((e) => `${e}\u0000drawn\u0000${view ? view[1] : "?"}`))].sort();
  }
  const all = queries.length ? queries.flatMap(infoOne) : ["?\u0000*\u0000rows"];
  return [...new Set(all)].sort();
}

const split = (a: Atom) => a.split("\u0000") as [string, string, string];

export function match(p: Atom[], atom: Atom): number {
  const [s, f, d] = split(atom);
  let best = 0;
  for (const x of p) {
    const [s2, f2, d2] = split(x);
    if (s2 !== s || s === "?") continue;
    const m = f2 === f ? 1 : f === "*" || f2 === "*" ? 0.5 : 0;
    best = Math.max(best, m * (d2 === d ? 1 : f2 === f && f !== "*" ? 0.25 : 0));
  }
  return best;
}

export function atomsOf(u: Atom[], known: Set<Atom>): Atom[] {
  const out: Atom[] = [];
  for (const a of u) {
    const [s, f, d] = split(a);
    if (f !== "*") { out.push(a); continue; }
    const fs = [...new Set([...known].map(split).filter(([s2, f2, d2]) => s2 === s && d2 === d && f2 !== "*").map(([, f2]) => f2))].sort();
    if (fs.length) out.push(...fs.map((f2) => `${s}\u0000${f2}\u0000${d}`)); else out.push(a);
  }
  return out;
}

const FORM: Record<string, string> = { table: "table", stat: "table", decisions: "table", "time-chart": "linechart", bars: "barchart", spans: "barchart" };
export const formOf = (kind: string, draw?: Record<string, unknown>) => (kind === "time-chart" && draw?.style === "bars" ? "barchart" : FORM[kind]);

export interface M8Prepared {
  qs: Array<{ id: string; w: number; n: number; look: number[]; cells: Array<Array<[number, number]>> }>;
  ids: string[];
}

/** Once per page: each question's things, and each panel's quality on each (its whole form). */
export function prepare(panels: M8Panel[], questions: M8Question[], table: M8Table | null = null): M8Prepared {
  const ids = panels.map((p) => p.id);
  const form = panels.map((p) => formOf(p.kind, p.draw));
  // (by source: each panel's fields and dimensions, so a question's thing meets only the panels about its source)
  const bySource = new Map<string, Array<[number, string, string]>>();
  const fieldsOf = new Map<string, Set<string>>();          // source + dim → the fields some panel shows
  const readable = panels.map(() => false);
  panels.forEach((p, i) => {
    for (const a of infoOf(p.queries, p.elements)) {
      const [s, f, d] = split(a);
      if (s === "?") continue;
      readable[i] = true;
      (bySource.get(s) ?? bySource.set(s, []).get(s)!).push([i, f, d]);
      if (f !== "*") (fieldsOf.get(`${s}\u0000${d}`) ?? fieldsOf.set(`${s}\u0000${d}`, new Set()).get(`${s}\u0000${d}`)!).add(f);
    }
  });
  const eff = (f: string | undefined, tasks: Record<string, number>) => (table && f ? Object.entries(tasks).reduce((a, [t, w]) => a + w * (table.q[t]?.[f] ?? 1), 0) : 1);
  const look = (f: string | undefined, tasks: Record<string, number>) => (table && f ? F0 * Math.exp(Object.entries(tasks).reduce((a, [t, w]) => a + w * (table.look[t]?.[f] ?? 0), 0)) : F0);
  const qs = questions.map((u) => {
    const tasks = tasksOf(u.queries, u.kind);
    const effs = form.map((f) => eff(f, tasks));
    const own = (u.own ?? []).map((o) => ids.indexOf(o)).filter((i) => i >= 0 && !readable[i]);
    const ats: Array<[string, string, string]> = [];
    const about = infoOf(u.queries, u.elements);
    // (what a query does not say it reads is not counted when the question says what else it is about)
    const said = about.filter((a) => !a.startsWith("?\u0000"));
    for (const a of said.length ? said : own.length ? [] : about) {
      const [s, f, d] = split(a);
      const fs = f === "*" ? fieldsOf.get(`${s}\u0000${d}`) : undefined;
      if (fs && fs.size) for (const f2 of [...fs].sort()) ats.push([s, f2, d]); else ats.push([s, f, d]);
    }
    // (an own panel whose query says nothing readable answers its own part of the question, a thing only it shows:
    //  never the parts the readable panels say, nor another unreadable panel's)
    const ownAt = new Map<number, number>();
    for (const o of own) { ownAt.set(ats.length, o); ats.push(["?own", ids[o], "rows"]); }
    const cells = ats.map(([s, f, d], k) => {
      const m = new Map<number, number>();
      const o = ownAt.get(k);
      if (o !== undefined) m.set(o, 1);
      else if (s !== "?") for (const [i, f2, d2] of bySource.get(s) ?? []) {
        // (the same field over another dimension says a little of it; a whole source over another, nothing)
        const x = (f2 === f ? 1 : f === "*" || f2 === "*" ? 0.5 : 0) * (d2 === d ? 1 : f2 === f && f !== "*" ? 0.25 : 0);
        if (x > (m.get(i) ?? 0)) m.set(i, x);
      }
      return [...m].sort((a, b) => a[0] - b[0]).map(([i, x]) => [i, effs[i] * x] as [number, number]);
    });
    return { id: u.id, w: u.weight, n: Math.max(1, ats.length), look: form.map((f) => look(f, tasks)), cells };
  });
  return { qs, ids };
}

export type M8State = "shown" | "folded" | "dropped";
export interface M8Score {
  F: number; A: number; E: number; V: number; Vbest: number; Fred: number;
  questions: Array<{ id: string; w: number; q: number; best: number; by: string; F: number; A: number; E: number }>;
  redundancy: Array<{ id: string; share: number; alone: number; adds: number }>;
}

/** One layout: each panel's state and the share its chosen form leaves out. */
export function score(prep: M8Prepared, state: M8State[], hidden: number[]): M8Score {
  const n = prep.ids.length;
  const alone = new Float64Array(n), loss = new Float64Array(n);
  const out: M8Score = { F: 0, A: 0, E: 0, V: 0, Vbest: 0, Fred: 0, questions: [], redundancy: [] };
  const by = new Float64Array(n), byr = new Float64Array(n);
  for (const u of prep.qs) {
    let qs = 0, qr = 0, qb = 0;
    by.fill(0); byr.fill(0);
    for (const row of u.cells) {
      let b1 = 0, b2 = 0, r1 = 0, best = 0, who = -1, whor = -1;
      for (const [i, x] of row) {
        if (x > best) best = x;
        const st = state[i];
        if (st === "dropped") continue;
        const y = x * (1 - (hidden[i] || 0));
        if (y > r1) { r1 = y; whor = i; }
        if (st !== "shown") continue;
        alone[i] += (u.w * y) / u.n;
        if (y > b1) { b2 = b1; b1 = y; who = i; } else if (y > b2) b2 = y;
      }
      qs += b1; qr += r1; qb += best;
      if (who >= 0) { by[who] += b1; loss[who] += (u.w * (b1 - b2)) / u.n; }
      if (whor >= 0) byr[whor] += r1;
    }
    qs /= u.n; qr /= u.n; qb /= u.n;
    // (the share of the answer only an unfold brings: one action for all of it, a part of one for a part)
    const A = qr > qs + 1e-9 ? qr - qs : 0;
    const q = qr, bb = A && qr - qs >= qs ? byr : by;
    let b = -1;
    for (let i = 0; i < n; i++) if (bb[i] > 0 && (b < 0 || bb[i] > bb[b])) b = i;
    const F = b >= 0 ? u.look[b] : F0;          // (a question nothing answers is looked for, and not found)
    out.questions.push({ id: u.id, w: u.w, q, best: qb, by: b >= 0 ? prep.ids[b] : "", F, A, E: 1 - q });
    out.V += u.w * qs; out.Vbest += u.w * qb; out.F += u.w * F; out.A += u.w * A; out.E += u.w * (1 - q);
  }
  for (let i = 0; i < n; i++) {
    if (state[i] !== "shown") continue;
    const share = alone[i] <= 1e-9 ? 0 : Math.min(1, Math.max(0, 1 - loss[i] / alone[i]));
    out.redundancy.push({ id: prep.ids[i], share, alone: alone[i], adds: loss[i] });
    out.Fred += share * F0;
  }
  return out;
}

// ---------------------------------------------------------------------------------------------------------------
// the terms

/** A step down in form keeps less: a form's `hidden` (contract.ts: steps of what it leaves out) as the share kept. */
export const keptOf = (hidden: number) => 1 / (1 + Math.max(0, hidden || 0));

const PREP = new WeakMap<PanelFacts[], { key: string; prep: M8Prepared; qs: Question[] }>();

/** The page's M8 questions from questions.ts's: each about what its panels' queries read (their union). */
export function m8Questions(qs: Question[], byId: Map<string, PanelFacts>): M8Question[] {
  return qs.map((q) => {
    const ps = q.panels.map((i) => byId.get(i)).filter((p): p is PanelFacts => !!p && !p.empty);
    return { id: q.id, weight: q.weight, kind: ps[0]?.kind ?? "table", own: ps.map((p) => p.id),
      queries: [...new Set(ps.flatMap((p) => p.queries ?? []))],
      elements: ps.some((p) => p.elements?.length) ? [...new Set(ps.flatMap((p) => p.elements ?? []))].sort() : undefined };
  });
}

export const m8Panels = (all: PanelFacts[]): M8Panel[] =>
  all.filter((p) => !p.empty && !p.silent && !p.head).map((p) => ({ id: p.id, kind: p.kind, queries: p.queries ?? [], elements: p.elements,
    draw: p.cfg?.mode ? { style: p.cfg.mode } : undefined }));

/** The page's prepared table (once per page: the panels the search may use and their questions), then this layout. */
const SCORED = new WeakMap<LayoutDescription, { s: M8Score; prep: M8Prepared }>();

export function m8Of(x: TermInput): { s: M8Score; prep: M8Prepared } {
  const done = SCORED.get(x.d);                         // (the four terms of one layout share its score)
  if (done) return done;
  const all = x.ctx.all;
  const qs = x.questions();
  const key = qs.map((q) => `${q.id}:${q.weight}:${q.panels.join(",")}`).join("|");
  let memo = PREP.get(all);
  if (!memo || memo.key !== key) {
    memo = { key, prep: prepare(m8Panels(all), m8Questions(qs, x.ctx.byId)), qs };
    PREP.set(all, memo);
  }
  const d: LayoutDescription = x.d;
  const folded = new Set(d.folded);
  const state = memo.prep.ids.map((i): M8State => (d.placed[i] ? "shown" : folded.has(i) ? "folded" : "dropped"));
  const hidden = memo.prep.ids.map((i) => (d.placed[i] ? 1 - keptOf(d.placed[i].form.hidden) : 0));
  const got = { s: score(memo.prep, state, hidden), prep: memo.prep };
  SCORED.set(x.d, got);
  return got;
}

const PROV = {
  kind: "declared" as const,
  sources: ["Amar, Eagan & Stasko 2005 (low-level analysis questions)", "Nemhauser, Wolsey & Fisher 1978 (submodular coverage)",
    "Saket, Endert & Demiralp 2019 (quality by form and question; fitted table offline, not shipped: no licence)",
    "components.md §5", "ARCHITECTURE §4.3 M8"],
  dataset: "Saket, Endert & Demiralp 2019 (the effectiveness table, offline)", licence: "none stated", shippable: false,
  heldOut: { metric: "held-out log-likelihood per answer, bits (Saket 2019, cross-dataset: fit Cars, score Movies)", value: -0.6278,
    baseline: -0.6429, ceiling: -0.6281, baselineIs: "the question alone (form never matters)",
    ceilingIs: "5-fold CV within the scored dataset",
    transfer: { "Movies -> Cars": { value: -0.5892, baseline: -0.6065, ceiling: -0.5879 } } },
};

const r3 = (v: number) => Math.round(v * 1000) / 1000;
const top = (xs: Array<{ id: string; v: number }>, n = 3) => xs.filter((x) => x.v > 1e-9).sort((a, b) => b.v - a.v || (a.id < b.id ? -1 : 1)).slice(0, n);

export const coverage: Term = {
  id: "m8.coverage", module: "M8", currency: "E", level: "page", status: "proposed",
  says: "Each of the page's questions is answered by what is shown, as well as its form lets a reader answer it; the share not answered is a wrong or missing answer.",
  provenance: PROV, replaces: ["coverage", "omitted"],
  eval(x) {
    const { s } = m8Of(x);
    const byQuestion = Object.fromEntries(s.questions.map((q) => [q.id, r3(q.E)]));
    const worst = top(s.questions.map((q) => ({ id: q.id, v: q.w * q.E })));
    return { value: 0, byQuestion, panels: [...new Set(s.questions.map((q) => q.by).filter(Boolean))].sort(), questions: s.questions.map((q) => q.id),
      why: `covers ${s.V.toFixed(2)} of ${s.Vbest.toFixed(2)} the page's panels could` + (worst.length ? `; least answered: ${worst.map((w) => `${w.id} (${(1 - s.questions.find((q) => q.id === w.id)!.q).toFixed(2)} unanswered)`).join(", ")}` : "") };
  },
};

export const unfold: Term = {
  id: "m8.unfold", module: "M8", currency: "A", level: "page", status: "proposed",
  says: "The part of a question's answer that only a folded panel gives costs an action (an unfold) to read.",
  provenance: PROV, replaces: ["omitted"],
  eval(x) {
    const { s } = m8Of(x);
    const qs = s.questions.filter((q) => q.A > 1e-9);
    return { value: 0, byQuestion: Object.fromEntries(s.questions.map((q) => [q.id, q.A])), panels: [...new Set(qs.map((q) => q.by))].sort(),
      questions: qs.map((q) => q.id), why: qs.length ? `answered better behind an unfold: ${qs.map((q) => `${q.id} (by ${q.by})`).join(", ")}` : "every question answered best by what is shown" };
  },
};

export const answerLooks: Term = {
  id: "m8.answer-looks", module: "M8", currency: "F", level: "page", status: "proposed",
  says: "Reaching an answer in the form that gives it takes the looks that form needs for that kind of question (flat until the fitted table ships).",
  provenance: PROV,
  eval(x) {
    const { s } = m8Of(x);
    return { value: 0, byQuestion: Object.fromEntries(s.questions.map((q) => [q.id, r3(q.F)])), panels: [], questions: s.questions.map((q) => q.id),
      why: `${s.F.toFixed(1)} weighted looks to the page's answers` };
  },
};

export const redundancy: Term = {
  id: "m8.redundancy", module: "M8", currency: "F", level: "page", status: "proposed",
  says: "Looks spent on a panel that answers only what other shown panels already answer bring nothing new.",
  provenance: { ...PROV, sources: [...PROV.sources, "Sweller 1994 (redundancy effect)"] }, replaces: ["redundancy"],
  eval(x) {
    const { s } = m8Of(x);
    const worst = top(s.redundancy.map((r) => ({ id: r.id, v: r.share })));
    return { value: Math.round(s.Fred * 1000), panels: worst.map((w) => w.id),
      why: worst.length ? `already said elsewhere: ${worst.map((w) => `${w.id} ${Math.round(100 * w.v)}%`).join(", ")}` : "every shown panel says something no other does" };
  },
};

export const M8_TERMS: Term[] = [coverage, unfold, answerLooks, redundancy];
