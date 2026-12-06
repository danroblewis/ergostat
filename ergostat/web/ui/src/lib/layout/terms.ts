/* The reader-model terms: pluggable modules behind one evaluation interface. Each reads a layout description (and the
   page's facts) and says its value in demerits (one: about one panel dropped one fit) and, in words, what it counted.
   A term may count row by row (`row`: added as the row breaker places each row, so the breaker can prune on it) or on
   the whole page (`whole`), or both. Every term here is a PLACEHOLDER (its `stands for` says for what): counts of
   published regularities, not the models of eye movement, memory, perception, reading and motor control the research
   phase is bringing. They are replaced one at a time behind this interface. */

import type { LayoutDescription, Link, Page, PanelFacts, Placed, RowPlacement } from "./description";
import { linkKey } from "./description";

export interface TermContext {
  page: Page;
  byId: Map<string, PanelFacts>;
  /** the dimensions some panel could write */
  writable: Set<string>;
  /** each panel's importance on this candidate (a writer takes its readers' highest and a little more) */
  importance: Map<string, number>;
  /** the page's importance summed (the position term's denominator) */
  totalImportance: number;
  /** every panel the search may use (the YAML's and the candidates), where `page` holds those shown */
  all: PanelFacts[];
}

export interface TermValue { value: number; said: string[] }

export interface ReaderTerm {
  id: string;
  /** what model it stands in for (all are placeholders now) */
  standsFor: string;
  placeholder: boolean;
  weight: number;
  /** good enough: a candidate under every term's threshold is taken at once */
  threshold: number;
  /** its value for one row as it is placed (rank: panels placed before it) */
  row?(row: RowPlacement, placed: Placed[], before: { rank: number }, ctx: TermContext): number;
  whole?(d: LayoutDescription, ctx: TermContext): TermValue;
}

const NONE: TermValue = { value: 0, said: [] };

/** The glance budget (the owner, 2026-12-05): "at a glance" is 5 to 15 s, roughly 15 to 30 eye movements; the middle
 *  is used, and about three fixations to take in one panel (its title, its figure's main mark, one value): a PLACEHOLDER
 *  until M2's scanpath model counts fixations per panel from its skeleton. */
export const GLANCE = { fixations: 22, perPanel: 3 };

/** Filter adequacy: for each dimension some panel could write and at least two panels split on, the panels that
 *  split on it and are narrowed by nothing, weighted by log2 of its values (what a filter would remove: Hick-Hyman's
 *  information) over the page's panels; and filters beyond four. */
export const adequacy: ReaderTerm = {
  id: "adequacy", standsFor: "ARCHITECTURE M8 (contribution and coverage) and M6 (foraging): is there a way to narrow what the page varies on", placeholder: true,
  weight: 1, threshold: 0.75,
  whole(d, ctx) {
    // (over what the page would show: its given panels with something to say, and what it added; folding a panel
    // never makes a page better narrowed)
    const ps = ctx.all.filter((p) => !p.silent && !p.empty && (p.origin !== "candidate" || ctx.page.panels.includes(p)));
    // (over the page as given, a fixed number: adding a panel must not thin out what is already uncovered)
    const N = Math.max(1, ctx.all.filter((p) => !p.silent && (p.origin !== "candidate" || ctx.all.every((q) => q.origin === "candidate" || q.head))).length);
    let v = 0;
    const said: string[] = [];
    for (const dim of [...ctx.writable].sort()) {
      const split = ps.filter((p) => p.splits.some((s) => s.dim === dim));
      if (split.length < 3) continue;          // (the proposal's: "a dimension three panels vary on that nothing narrows")
      const cnt = Math.max(2, ...split.map((p) => p.splits.find((s) => s.dim === dim)!.distinct));
      const l = d.links.find((x) => x.dim === dim);
      const open = split.filter((p) => !l || (!l.readers.includes(p.id) && l.writer !== p.id));
      if (!open.length) continue;
      const x = (open.length / N) * Math.log2(cnt) * 1.5;
      v += x;
      said.push(`${dim}: ${open.length} of the ${split.length} panels that split on it are narrowed by nothing`);
    }
    if (d.links.length > 4) { v += 0.5 * (d.links.length - 4); said.push(`${d.links.length} filters: more than four`); }
    return { value: v, said };
  },
};

/** Filter placement: an unrelated panel between a writer and its last reader; a reader not under its writer's
 *  columns; time panels under one range not sharing a left edge and width; a range writer that could be a strip
 *  drawn whole. */
export const placement: ReaderTerm = {
  id: "placement", standsFor: "ARCHITECTURE M2 (paths) and WM-3, C1 contiguity: a filter seen before, and next to, what it changes", placeholder: true,
  weight: 1.5, threshold: 1,
  whole(d, ctx) {
    let v = 0;
    const said: string[] = [];
    for (const l of d.links) {
      const w = d.placed[l.writer];
      // (a filter is one more thing to learn and it pulls its writer above all it narrows: it must earn its place, never
      // be taken for a hair's gain; the Overview's Inside table, a filter of two systems, headed the page for 0.02)
      v += 0.3;
      const last = Math.max(...l.readers.map((r) => d.order.indexOf(r)));
      const between = d.order.slice(d.order.indexOf(l.writer) + 1, last).filter((i) => !l.readers.includes(i) && !ctx.byId.get(i)!.silent);
      if (between.length) { v += 0.5 * between.length; said.push(`${between.length} panels that do not read ${l.names.join("/")} between ${l.writer} and its readers`); }
      for (const r of l.readers) {
        const x = d.placed[r];
        if (x.row > w.row && !(x.col < w.col + w.span && w.col < x.col + x.span)) { v += 0.25; said.push(`${r} not under its writer`); }
      }
      if (l.dim === "time") {
        const timed = [l.writer, ...l.readers].filter((i) => ["spans", "time-chart"].includes(ctx.byId.get(i)!.kind));
        const edges = new Set(timed.map((i) => `${d.placed[i].col}:${d.placed[i].span}`));
        if (edges.size > 1) { v += edges.size - 1; said.push(`${edges.size} different time axes under one range`); }
        const wf = ctx.byId.get(l.writer)!;
        if (w.fit !== "strip" && wf.kind === "spans" && !wf.laned) { v += 0.5; said.push(`${l.writer} writes a range, drawn whole`); }
      }
    }
    return { value: v, said };
  },
};

/** Importance × where the eye goes: a slot's value falls with its distance down the page (attention decays as the reader
 *  scrolls: about a third left a screen and a half down) and a little to the right of the row's first (the F-pattern's
 *  left edge); summed importance × (1 − value), over the page's importance. */
export const position: ReaderTerm = {
  id: "position", standsFor: "ARCHITECTURE M1 (attention density) and M2 (paths): where the glance lands, and in what order", placeholder: true,
  weight: 10, threshold: 0.2,
  row(row, placed, _before, ctx) {
    const total = ctx.totalImportance;
    let v = 0;
    for (const p of placed) {
      // (the F-pattern's left edge: a row read from its left, each column further right a little later)
      const value = Math.max(0.05, Math.exp(-row.y / (1.5 * ctx.page.fold))) * (1 - 0.15 * (p.col / 12));
      v += (ctx.importance.get(p.id) ?? 0) * (1 - value);
    }
    return v / total;
  },
};

/** What the chosen forms leave out (a fit step down, columns dropped, a table as its count). */
export const hidden: ReaderTerm = {
  id: "hidden", standsFor: "ARCHITECTURE M3 (perception) and the skeleton's hidden: what a smaller form takes away", placeholder: true,
  weight: 2, threshold: 1.5,
  // (what is hidden counts as much as the panel matters: a goals table cut to its key columns costs more than a footnote)
  row(_row, placed, _b, ctx) { return placed.reduce((a, p) => a + (ctx.byId.get(p.id)!.silent ? 0 : p.form.hidden * Math.max(0.5, ctx.byId.get(p.id)!.importance)), 0); },
};

/** White space that carries nothing, as a share of a screen's area: below a panel shorter than its row's tallest, and
 *  right of a panel wider than its content needs (a two-column table across the page); and the page's height beyond a
 *  screen and a half. (Not white space as such: the gaps between figures are the page's own.) */
export const waste: ReaderTerm = {
  id: "waste", standsFor: "ARCHITECTURE M7 (comfort): white space that carries nothing, a page too long", placeholder: true,
  weight: 1, threshold: 1.5,
  row(row, placed, _b, ctx) {
    const screen = Math.max(1, ctx.page.width * ctx.page.fold);
    let area = 0;
    for (const p of placed) {
      if (ctx.byId.get(p.id)!.silent) continue;
      area += (row.height - p.height) * p.px;
    }
    // (a row short of the grid's twelve: the gap at its end, white outside any panel, half as bad as white inside one)
    const used = row.spans.reduce((a, b) => a + b, 0);
    if (used < 12) area += 0.5 * ((12 - used) / 12) * ctx.page.width * row.height;
    return (2 * area) / screen;
  },
};

/** Width-only white space: a panel stretched past what its content needs (a table's columns, a drawing, tiles, a
 *  paragraph) to the window's width, its inside left empty. The owner, 2026-12-06, of three panels across the page:
 *  "the absence of ink does not imply anything is missing; it's just wide because my window is wide." Its area as a
 *  share of a screen. A time chart or spans draw across any width (more width, more resolution): never stretched. */
export const stretch: ReaderTerm = {
  id: "stretch", standsFor: "the owner's read of 2026-12-06 (width-only white space is not meaningful ink); M7 comfort", placeholder: true,
  weight: 3, threshold: 0.4,
  row(_row, placed, _b, ctx) {
    const screen = Math.max(1, ctx.page.width * ctx.page.fold);
    let area = 0;
    for (const p of placed) {
      const f = ctx.byId.get(p.id)!;
      if (f.silent || f.head || f.kind === "time-chart" || f.kind === "spans" || f.kind === "page-query") continue;
      const nat = p.form.natWidth;
      if (nat != null && p.px > nat * 1.15) area += (p.px - nat) * p.height;
    }
    return (2 * area) / screen;
  },
};

/** One figure in parts (siblings: a titled row's panels whose queries differ only in what they show, the costs' AI
 *  spend, CPU and memory) split across rows: read side by side, compared at a glance (the owner loves the three). */
export const family: ReaderTerm = {
  id: "family", standsFor: "the owner's read of 2026-12-06 (the tripartite cost panel); Gestalt proximity, small multiples", placeholder: true,
  weight: 1.5, threshold: 0,
  whole(d, ctx) {
    const rowsOf = new Map<string, Set<number>>();
    for (const p of Object.values(d.placed)) {
      const f = ctx.byId.get(p.id)?.family;
      if (!f) continue;
      const s = rowsOf.get(f) || new Set<number>();
      s.add(p.row);
      rowsOf.set(f, s);
    }
    let v = 0;
    const said: string[] = [];
    for (const [f, rs] of rowsOf) if (rs.size > 1) { v += rs.size - 1; said.push(`${f.split("|")[0]}'s parts over ${rs.size} rows`); }
    return { value: v, said };
  },
};

/** The page's length, a real cost (the owner, 2026-12-05: "these are very long"): each screen beyond the first, and the
 *  share of the page's importance that is not on the first screen (what a glance misses without scrolling). */
export const length: ReaderTerm = {
  id: "length", standsFor: "ARCHITECTURE M1/M2 reach within the glance, and M6 (scrolls are actions)", placeholder: true,
  weight: 2, threshold: 1,
  whole(d, ctx) {
    const screens = d.height / Math.max(400, d.fold);
    // (the share is of what the YAML gave: a panel the solver adds is judged by the questions it answers, never by
    // raising the share; a panel folded or left out is not on the first screen either. With no panel given, of all.)
    const base = ctx.all.some((p) => p.origin !== "candidate" && !p.silent && !p.head) ? ctx.all.filter((p) => p.origin !== "candidate") : ctx.all;
    const counted = base.filter((p) => !p.silent && !p.empty && !p.folded);
    const all = counted.reduce((a, p) => a + p.importance, 0) || 1;
    const first = counted.filter((p) => d.placed[p.id] && d.placed[p.id].y + Math.min(d.placed[p.id].height, 160) <= d.fold).reduce((a, p) => a + p.importance, 0);
    // (a page may run to about a screen and a half before its length costs: what is below the fold and worth a look is
    // read (the owner, 2026-12-06, read the solved Overview to its end and kept its lower charts); beyond that, each
    // screen costs as before)
    const v = Math.max(0, screens - 1.5) + 2 * (1 - first / all);
    return { value: v, said: [`${screens.toFixed(1)} screens tall; ${Math.round((100 * first) / all)}% of its importance on the first screen`] };
  },
};

/** What the reader loses when a panel the YAML wrote is folded (one gesture away) or left out: its importance, a
 *  third of it when folded; an empty panel or one that repeats another costs little to leave out. */
export const omitted: ReaderTerm = {
  id: "omitted", standsFor: "ARCHITECTURE M8 (contribution): what a panel the author placed would have answered", placeholder: true,
  weight: 1, threshold: 1,
  whole(d, ctx) {
    let v = 0;
    const said: string[] = [];
    // (folded is one gesture away, and a folded row is rarely opened: most of what it would have said is lost; prose
    // with no figure, little)
    for (const id of d.folded) { const f = ctx.byId.get(id)!; if (f.origin === "candidate") continue; const x = f.importance * (f.empty ? 0.05 : f.prose ? 0.15 : 1); v += x; said.push(`${id} folded (${x.toFixed(2)})`); }
    for (const id of d.dropped) { const f = ctx.byId.get(id)!; const x = f.importance * (f.empty ? 0.1 : 1); v += x; said.push(`${id} left out (${x.toFixed(2)})`); }
    return { value: v, said };
  },
};

/** The questions the page's query can answer (its bare plan's sections, and the views its panels draw) that no shown
 *  panel answers: each a share of what the page could say (a folded one half answers it). */
export const coverage: ReaderTerm = {
  id: "coverage", standsFor: "ARCHITECTURE M8 (questions answered, coverage): what the page's query could show that it does not", placeholder: true,
  weight: 1, threshold: 0.6,
  whole(d, ctx) {
    const views = new Set(ctx.all.map((p) => p.view).filter((x): x is string => !!x));
    let v = 0;
    const said: string[] = [];
    // (a question answered as well as the page's query can: by the most important panel that answers it; a lesser one
    // answers it in proportion, a folded one at half)
    for (const q of [...views].sort()) {
      const of = (ids: string[]) => Math.max(0, ...ids.map((id) => ctx.byId.get(id)!).filter((p) => p.view === q && !p.empty).map((p) => p.importance));
      const best = of(ctx.all.map((p) => p.id));
      if (!best) continue;
      const got = Math.max(of(Object.keys(d.placed)) / best, 0.5 * of(d.folded) / best);
      if (got >= 1 - 1e-9) continue;
      v += 1 - got;
      said.push(`${q} (a question inferred from the page's query): ${got === 0 ? "no panel answers it" : got <= 0.5 + 1e-9 ? "only in the folded row" : "answered by a lesser panel"}`);
    }
    return { value: v, said };
  },
};

/** Working memory on the first screen: the chunks its panels ask to hold (legends, scales, narrowings in force) beyond
 *  four (Cowan), squared; panels beyond what a glance reaches (GLANCE: the owner's 5 to 15 s, 15 to 30 eye movements;
 *  about three fixations to take in a panel's title and its figure: 22 / 3, about seven). */
export const load: ReaderTerm = {
  id: "load", standsFor: "ARCHITECTURE M5 (memory, WM-1): what a screen asks a reader to hold", placeholder: true,
  weight: 0.5, threshold: 1,
  whole(d, ctx) {
    const first = Object.values(d.placed).filter((p) => p.y < d.fold && !ctx.byId.get(p.id)!.silent);
    const named = d.links.filter((l) => d.placed[l.writer].y < d.fold).length;
    const chunks = named + first.reduce((a, p) => a + p.contribution.chunks, 0) / Math.max(1, first.length);
    const v = Math.max(0, chunks - 4) ** 2 * 0.5 + Math.max(0, first.length - Math.floor(GLANCE.fixations / GLANCE.perPanel));
    return v ? { value: v, said: [`${chunks.toFixed(1)} chunks and ${first.length} panels on the first screen`] } : NONE;
  },
};

/** Gesture targets: a writer's target under 24 px (WCAG 2.5.8) is hard to hit (Fitts). */
export const motor: ReaderTerm = {
  id: "motor", standsFor: "ARCHITECTURE M6 (motor): how hard each gesture's target is to hit", placeholder: true,
  weight: 1, threshold: 0.5,
  whole(d) {
    let v = 0;
    const said: string[] = [];
    for (const l of d.links) {
      const g = d.placed[l.writer].form.gestures.find((x) => x.kind === l.gesture);
      if (!g) { v += 3; said.push(`${l.writer}'s form has no ${l.gesture} for its filter`); continue; }
      if (Math.min(g.target.w, g.target.h) < 24) { v += 1; said.push(`${l.writer}'s ${l.gesture} target is under 24 px`); }
    }
    return { value: v, said };
  },
};

/** Moves since the last layout this viewer saw at this band: a row 2, a span 1, a form 1, the order 3, a link 2. */
export const stability: ReaderTerm = {
  id: "stability", standsFor: "ARCHITECTURE M5 (location memory, S-1): what the reader learnt of where things are", placeholder: true,
  weight: 3, threshold: 0,
  whole(d, ctx) {
    const last = ctx.page.last;
    if (!last) return NONE;
    let v = 0;
    // (a layout seen at another width: its order and its links are what the reader learnt, not its rows and spans)
    if (!last.band || last.band === d.band) for (const p of Object.values(d.placed)) {
      if (last.row[p.id] == null) continue;
      if (last.row[p.id] !== p.row) v += 2;
      if (last.span[p.id] !== p.span) v += 1;
      if (last.fit[p.id] !== p.fit) v += 1;
    }
    if (last.order.filter((i) => d.placed[i]).join() !== d.order.filter((i) => last.order.includes(i)).join()) v += 3;
    // (a panel shown then and folded or gone now, or the other way: what the reader learnt is missing or new)
    if (last.shown) {
      const then = new Set(last.shown), now = new Set(Object.keys(d.placed));
      for (const id of new Set([...then, ...now])) if (then.has(id) !== now.has(id) && !ctx.byId.get(id)?.silent) v += 1;
    }
    const ls = new Set(last.links);
    const now = new Set(d.links.map(linkKey));
    for (const k of now) if (!ls.has(k)) v += 2;
    for (const k of ls) if (!now.has(k)) v += 2;
    return v ? { value: v, said: [`moved since last seen: ${v}`] } : NONE;
  },
};

/** How far its sizes are from what the YAML wrote (a preference, a tie-break). */
export const author: ReaderTerm = {
  id: "author", standsFor: "the author's preferences (not a reader model)", placeholder: false,
  weight: 0.1, threshold: Infinity,
  // (a share of the page's panels, never a count: folding a panel must not buy fewer mismatches)
  row(_r, placed, _b, ctx) { return (3 * placed.reduce((a, p) => { const w = ctx.byId.get(p.id)!.prefer; return a + (w && w !== p.span ? 1 : 0); }, 0)) / Math.max(1, ctx.all.length); },
};

/** The same answer drawn twice: two panels of one query, narrowed by the same names, drawn in the same form. (Overview
 *  and detail is not this: one of them whole and unnarrowed, the strip, the other narrowed.) */
export const redundancy: ReaderTerm = {
  id: "redundancy", standsFor: "ARCHITECTURE R-3 redundancy (M4 reading): the same thing read twice", placeholder: true,
  weight: 1, threshold: 0,
  whole(d, ctx) {
    const live = d.order.filter((i) => !ctx.byId.get(i)!.silent);
    let v = 0;
    const said: string[] = [];
    for (let i = 0; i < live.length; i++) for (let j = i + 1; j < live.length; j++) {
      const [a, b] = [live[i], live[j]];
      if (ctx.byId.get(a)!.sig !== ctx.byId.get(b)!.sig) continue;
      const feeds = d.links.some((l) => (l.writer === a && l.readers.includes(b)) || (l.writer === b && l.readers.includes(a)));
      if (feeds || d.placed[a].fit === "strip" || d.placed[b].fit === "strip") continue;
      v += 1.5;
      said.push(`${b} shows what ${a} shows`);
    }
    return { value: v, said };
  },
};

export const TERMS: ReaderTerm[] = [adequacy, placement, position, hidden, waste, stretch, family, length, load, motor, stability, author, redundancy, omitted, coverage];

export type TermValues = Record<string, number>;

/** Every term's value on a whole description (its rows' values summed and its whole value), and what each counted. */
export function evaluate(d: LayoutDescription, ctx: TermContext, terms: ReaderTerm[] = TERMS): { values: TermValues; said: Record<string, string[]>; total: number; score: number } {
  const values: TermValues = {};
  const said: Record<string, string[]> = {};
  for (const t of terms) {
    let v = 0;
    if (t.row) {
      let rank = 0;
      for (const r of d.rows) {
        const ps = r.ids.map((i) => d.placed[i]);
        v += t.row(r, ps, { rank }, ctx);
        rank += ps.length;
      }
    }
    const w = t.whole ? t.whole(d, ctx) : NONE;
    values[t.id] = v + w.value;
    said[t.id] = w.said;
  }
  const score = terms.reduce((a, t) => a + fixed(t.weight, values[t.id]), 0);
  return { values, said, total: score / FIXED, score };
}

/** Scores are integers (fixed point, ×1000, each weighted term rounded on its own) so that every comparison the search
 *  makes is exact and the same in any engine: ARCHITECTURE §5.4. */
export const FIXED = 1000;
export const fixed = (weight: number, value: number) => Math.round(weight * value * FIXED);

export const satisfies = (values: TermValues, terms: ReaderTerm[] = TERMS) => terms.every((t) => values[t.id] <= t.threshold + 1e-9);

export type { Link };
