/* The page-layout solver (a prototype, the owner's correction of 2026-12-05). Given an unordered set of panels (each a
   query and a component, with what its answer looked like at load), the page's width and the last layout this viewer
   saw there, it searches for a layout description (description.ts): the panels' order and rows, each one's span (so
   its form: contract.ts), the gaps, and the query hierarchy (which panel's selection narrows which panels). Nothing is
   created: every panel can act as a filter for the page's query, and a candidate uses that or not. Hard rules are never
   broken (one writer per name, no panel reads its own, writers before readers, every form legible at its width, the
   textbook grid); the reader-model terms (terms.ts) score each candidate in demerits.

   The search is anytime: a greedy candidate at once, then better ones, the best so far returned at the deadline or as
   soon as one is under every term's threshold (satisficing). For a small page an exhaustive search over the order and
   the hierarchy runs beside it, step for step (raced); if it finishes first its answer is the best of its space.
   Deterministic while the evaluation budget, not the deadline, ends the search (ties: the YAML's order, then the id). */

import { modelOf, type Fit, type Form, type Role } from "./contract";
import { BAND_MIN, GAPS, linkKey, type Accept, type Band, type Gap, type LayoutDescription, type Link, type Page, type PanelFacts, type Placed, type Remembered, type RowPlacement } from "./description";
import { evaluate, fixed, satisfies, TERMS, termsFor, type ReaderTerm, type TermContext, type TermValues } from "./terms";
import { byTuple, evaluateCurrency, explain, rowTermsFor, termById, type Evaluated, type ScoringMode } from "./registry";
import { buildTrace, eyesOf, type Scored0, type SolveTrace } from "./trace";

export type { Band, Fit, Link, Page, PanelFacts, Placed, Remembered, LayoutDescription };
export { linkKey };

export interface Layout extends LayoutDescription {
  terms: TermValues;
  said: Record<string, string[]>;
  total: number;
  satisfied: boolean;
  search: { evaluated: number; work: number; ms: number; winner: "anytime" | "exact" | "solver"; exact: "finished" | "cut" | "too big"; ended: "good enough" | "budget" | "converged" | "quick" | "solved" };
  log: string[];
  /** every registered term on this layout (the placeholders, and the reader models' terms, proposed ones computed and
   *  explained at weight zero), which voted, and the score tuple in this scoring mode: registry.ts `explain` */
  reader?: Evaluated & { mode: ScoringMode };
  /** why it was chosen (trace.ts): recorded only when asked (`why`), for the explain view */
  trace?: SolveTrace;
}

/** The hard rules: never broken by a candidate (the terms, terms.ts, are the soft ones). The accepted list is
 *  docs/SOLVER-RULES.md's (invariant 14: the rules are mostly fixed); each is enforced where a `hard: <id>` comment says,
 *  and tests/test_solver_rules.py fails when this list, those comments and the document differ. A new or changed hard
 *  rule is a proposal (docs/solver/proposals/), decided by the owner, off by default until then (`proposed: true`). */
export const HARD: { id: string; says: string; proposed?: boolean }[] = [
  { id: "legible-forms", says: "a panel takes only a form legible at its width that keeps every gesture its role needs" },
  { id: "grid", says: "the textbook grid: twelve columns, a band's spans and most panels a row; rows never cross a titled row" },
  { id: "one-writer", says: "one writer per name; a panel writes at most one click's name; a repeated row's panel writes none" },
  { id: "writers-first", says: "a filter's writer comes before every reader in reading order (the YAML's own links too)" },
  { id: "reader-needs-writer", says: "a panel narrowed by a name the YAML's gesture sets is never shown without that gesture's panel" },
  { id: "linked-stays", says: "a panel that writes or reads a filter in force is never folded or left out" },
  { id: "head-first", says: "the page's head is first (the query bar above any other head), alone in its row, and on the page from the start" },
  { id: "lead-first", says: "what the page is for (a panel marked lead) is read first after the head, and on the page from the start" },
  { id: "no-empty", says: "a panel with nothing to draw takes no place (left off, or quiet and drawn as nothing alone in its row); when every one is empty, the most important says why" },
  { id: "says-something", says: "a page never says nothing when its query has something to show" },
  { id: "important-stays", says: "a given panel of importance 2 or more is never folded or left out" },
  { id: "adds-answer", says: "a candidate is added only when coverage or filter adequacy falls, never for a side effect of laying out" },
  { id: "family-together", says: "one figure in parts: a row never ends inside it, its parts in a row are one width, folded together" },
  { id: "separable-links", says: "no filter link between two panels of truly separable parts, except on time (terms.ts PROPOSED_RULES)", proposed: true },
];

// ---------------------------------------------------------------------------------------------------------------
// bands and the grid

/** The band a width is in, with hysteresis: within 30 px of a boundary, the band it had is kept. */
export function bandOf(width: number, had?: Band | null): Band {
  const H = 30;
  const raw: Band = width >= 1170 ? "wide" : width >= 640 ? "medium" : "narrow";
  if (!had || had === raw) return raw;
  if (had === "wide" && width >= 1170 - H) return "wide";
  if (had === "medium" && width < 1170 + H && width >= 640 - H) return "medium";
  if (had === "narrow" && width < 640 + H) return "narrow";
  return raw;
}

// hard: grid
export const SPANS: Record<Band, number[]> = { wide: [3, 4, 6, 8, 9, 12], medium: [4, 6, 8, 12], narrow: [12] };
export const MOST_IN_ROW: Record<Band, number> = { wide: 4, medium: 2, narrow: 1 };
// (BAND_MIN and GAPS live in description.ts: the page geometry (geometry.ts) reads them too)

/** A filter's group as a section of its own: its writer and its readers, one after another at the page's top level,
 *  drawn under a heading of the writer's name, with the group's gap around it. */
export const linkSection = (writer: string) => `by:${writer}`;

const COMBOS = new Map<string, number[][]>();
/** The spans `k` panels can take in a row: summing to the grid's twelve, or (`short`: the last row of a run, a grid of
 *  its own, so nothing after it flows into the gap) to less, the rest of the row left empty: a narrow table need not
 *  be stretched across the page when nothing follows it in its section. */
function combos(k: number, band: Band, short = false): number[][] {
  const memo = COMBOS.get(`${k}${band}${short}`);
  if (memo) return memo;
  const out: number[][] = [];
  COMBOS.set(`${k}${band}${short}`, out);
  const go = (left: number, acc: number[]) => {
    if (acc.length === k) { if (left === 0 || (short && band !== "narrow" && left > 0)) out.push(acc); return; }
    for (const x of SPANS[band]) if (x <= left) go(left - x, [...acc, x]);
  };
  go(12, []);
  return out;
}

// ---------------------------------------------------------------------------------------------------------------
// the query hierarchy

const NAME_OF: Record<string, string> = { time: "from,to", part: "part", field: "field", system: "insystem", goal: "goalname",
  materialization: "materializationname", block: "blockname", item: "itemid" };

/** The names a dimension's selection is written to (never a word the page owns: system, goal, item ...). */
export function namesOf(dim: string): string[] {
  return (NAME_OF[dim] ?? `pick_${dim.replace(/@.*$/, "").replace(/[^A-Za-z0-9_]/g, "_")}`).split(",");
}

/** The step that narrows a reader by a link's names. */
export function stepFor(a: Accept, names: string[]): string {
  if (a.at === "time") return `between $${names[0]} and $${names[1]}`;
  if (a.at === "parts") return `where ${a.columns[0]} = $${names[0]}`;
  const t = a.columns.map((c) => `${/[^A-Za-z0-9_]/.test(c) ? `'${c}'` : c} = $${names[0]}`);
  return `where ${t.length > 1 ? `(${t.join(" or ")})` : t[0]}`;
}

interface Option { dim: string; link: Link }

/** Every link a candidate may use: for each dimension two or more panels split on, each panel that can write it,
 *  reaching its row's panels or the page's, read by every panel that can be narrowed by it (never by itself; never
 *  written by a repeated row's panel, each copy of which would write it). */
export function optionsOf(page: Page, separable = false): Map<string, Option[]> {
  const by = new Map<string, Option[]>();
  // (PROPOSED, scope-terms.md 5: a link between panels of truly separable parts only on time)
  // hard: separable-links
  const apart = (w: PanelFacts, r: PanelFacts, dim: string) => separable && dim !== "time" && !!w.scope?.parts.length && !!r.scope?.parts.length
    && !w.scope!.parts.some((x) => r.scope!.parts.includes(x));
  const ps = page.panels.filter((p) => !p.silent);
  const shared = (dim: string) => ps.filter((p) => p.splits.some((s) => s.dim === dim)).length >= 2;
  for (const w of ps) {
    if (w.repeated) continue;                            // hard: one-writer
    for (const e of w.emits) {
      if (!shared(e.dim)) continue;
      const can = ps.filter((r) => r.id !== w.id && r.accepts.some((a) => a.dim === e.dim) && !apart(w, r, e.dim));
      for (const reach of (w.group ? ["group", "page"] : ["page"]) as ("group" | "page")[]) {
        const readers = can.filter((r) => reach === "page" || r.group === w.group).map((r) => r.id);
        if (!readers.length) continue;
        if (reach === "page" && w.group && readers.length === can.filter((r) => r.group === w.group).length) continue;
        const names = namesOf(e.dim);
        const steps: Link["steps"] = {};
        for (const r of readers) {
          const a = page.panels.find((p) => p.id === r)!.accepts.find((x) => x.dim === e.dim)!;
          steps[r] = { at: a.at, text: stepFor(a, names) };
        }
        const list = by.get(e.dim) || [];
        list.push({ dim: e.dim, link: { dim: e.dim, names, writer: w.id, gesture: e.gesture, column: e.column, readers, reach, steps } });
        by.set(e.dim, list);
      }
    }
  }
  return by;
}

/** A hierarchy's hard rules: one writer per name (one link a dimension, by construction), a panel writes at most one
 *  click's name, no cycle (checked by the order). */
const hierarchyOk = (links: Link[]) => {             // hard: one-writer
  const clicks = links.filter((l) => l.gesture === "click").map((l) => l.writer);
  return new Set(clicks).size === clicks.length;
};

// ---------------------------------------------------------------------------------------------------------------
// order

interface Unit { key: string; ids: string[]; yaml: number; folded: boolean }

function unitsOf(page: Page): Unit[] {
  const out = new Map<string, Unit>();
  for (const p of page.panels) {
    const key = p.group ?? `panel:${p.id}`;
    const u = out.get(key) || { key, ids: [], yaml: p.yaml, folded: p.folded };
    u.ids.push(p.id);
    u.yaml = Math.min(u.yaml, p.yaml);
    out.set(key, u);
  }
  return [...out.values()];
}

export function importanceIn(page: Page, links: Link[]): Map<string, number> {
  const m = new Map(page.panels.map((p) => [p.id, p.silent ? 0 : p.importance]));
  for (const l of links) m.set(l.writer, Math.max(m.get(l.writer)!, Math.max(...l.readers.map((r) => m.get(r)!)) + 0.1));
  return m;
}

/** The greedy order: units by their panels' summed importance over the first two (a writer's unit before its readers'),
 *  each unit's panels by importance, a writer before its readers; ties by the YAML's order. A silent panel last. */
function firstOrder(page: Page, links: Link[]): string[][] {
  const imp = importanceIn(page, links);
  // (a unit's importance: its best two panels' mean; one panel alone its own, never halved)
  const top2 = (ids: string[]) => { const xs = ids.map((i) => imp.get(i)!).sort((a, b) => b - a).slice(0, 2); return xs.reduce((a, b) => a + b, 0) / Math.max(1, xs.length); };
  const units = unitsOf(page).map((u) => ({ ...u, importance: u.folded ? 0.1 : top2(u.ids) }));
  const unitOf = new Map<string, string>();
  units.forEach((u) => u.ids.forEach((i) => unitOf.set(i, u.key)));
  const before = (a: string, b: string) => a !== b && links.some((l) => unitOf.get(l.writer) === a && l.readers.some((r) => unitOf.get(r) === b));
  const yamlOf = new Map(page.panels.map((p) => [p.id, p.yaml]));
  const rank = <T extends { key: string; importance: number; yaml: number }>(xs: T[], must: (a: string, b: string) => boolean): T[] => {
    const left = [...xs];
    const out: T[] = [];
    while (left.length) {
      const free = left.filter((x) => !left.some((y) => y !== x && must(y.key, x.key)));
      const pick = (free.length ? free : left).sort((a, b) => b.importance - a.importance || a.yaml - b.yaml || (a.key < b.key ? -1 : 1))[0];
      out.push(pick);
      left.splice(left.indexOf(pick), 1);
    }
    return out;
  };
  const silent = new Set(page.panels.filter((p) => p.silent).map((p) => p.id));
  const writes = (a: string, b: string) => links.some((l) => l.writer === a && l.readers.includes(b));
  const isUnit = (k: string, f: (p: PanelFacts) => boolean | undefined) => units.find((u) => u.key === k)!.ids.some((i) => !!f(page.panels.find((p) => p.id === i)!));
  // (the query bar before any other head; a head before the rest; what the page is for before all but a head)
  const rankOf = (k: string) => (isUnit(k, (p) => p.query) ? 3 : isUnit(k, (p) => p.head) ? 2 : isUnit(k, (p) => p.lead) ? 1 : 0);
  const headFirst = (a: string, b: string) => before(a, b) || (a !== b && rankOf(a) > 0 && (rankOf(a) > rankOf(b) || (rankOf(a) < 3 && rankOf(a) === rankOf(b))));
  // (one figure in parts ranks as one: its parts' importance summed, each part at it, so they stand together)
  const famOf = new Map(page.panels.map((p) => [p.id, p.family]));
  const famImp = (i: string) => { const f = famOf.get(i); return f ? page.panels.filter((p) => p.family === f).reduce((a, p) => a + (imp.get(p.id) ?? 0), 0) : imp.get(i)!; };
  return rank(units, headFirst).map((u) => rank(u.ids.map((i) => ({ key: i, importance: silent.has(i) ? -1 : famImp(i), yaml: yamlOf.get(i)! })), writes).map((x) => x.key));
}

/** The greedy order with each link's readers gathered: the units holding only readers of one writer moved to just
 *  after the writer's unit (their order kept), and inside the writer's unit its readers just after it. */
function gathered(units: string[][], links: Link[]): string[][] {
  let us = units.map((u) => [...u]);
  for (const l of links) {
    const wi = us.findIndex((u) => u.includes(l.writer));
    const inner = us[wi];
    const rs = inner.filter((i) => l.readers.includes(i));
    if (rs.length) { const rest = inner.filter((i) => !rs.includes(i)); const at = rest.indexOf(l.writer) + 1; us[wi] = [...rest.slice(0, at), ...rs, ...rest.slice(at)]; }
    const moving = us.filter((u, k) => k > wi && u.every((i) => l.readers.includes(i)));
    if (!moving.length) continue;
    const others = us.filter((u) => !moving.includes(u));
    const at = others.indexOf(us[wi]) + 1;
    us = [...others.slice(0, at), ...moving, ...others.slice(at)];
  }
  return us;
}

/** One figure in parts kept together: in each unit, a family's members moved to just after its first (their order
 *  kept), so the row breaker can keep them in one row. */
export function knit(units: string[][], byId: Map<string, PanelFacts>): string[][] {
  return units.map((u) => {
    if (u.length < 2 || !u.some((id) => byId.get(id)?.family)) return u;
    const out: string[] = [];
    const done = new Set<string>();
    for (const id of u) {
      if (done.has(id)) continue;
      const f = byId.get(id)?.family;
      const ms = f ? u.filter((x) => byId.get(x)?.family === f) : [id];
      for (const m of ms) { out.push(m); done.add(m); }
    }
    return out;
  });
}

/** Writers before their readers in reading order (row, then column: earlier in the order). The hard rule. */
function legal(order: string[], links: Link[], heads?: Set<string>, leads?: Set<string>): boolean {
  // (every head on the page before anything else: the query bar and the page's head document alike; a page with both
  // once had a repeated row drawn between them)
  const nHeads = heads && heads.size ? order.filter((id) => heads.has(id)).length : 0;
  if (heads && heads.size && (order[0] !== [...heads][0] || order.slice(0, nHeads).some((id) => !heads.has(id)))) return false;   // hard: head-first
  // (what the page is for is read first: right after the head, else first)
  if (leads && leads.size) { const at = nHeads; if (!leads.has(order[at])) return false; }   // hard: lead-first
  const at = new Map(order.map((id, i) => [id, i]));
  return links.every((l) => l.readers.every((r) => at.get(l.writer)! < at.get(r)!));   // hard: writers-first
}

// ---------------------------------------------------------------------------------------------------------------
// rows: an exact fixed-order row breaker (Knuth-Plass), keeping the K best partial pages at each break

/** How many partial pages the row breaker keeps at each break point (Eppstein-style K best: ARCHITECTURE §5.2). */
export const K_BEST = 12;
/** The least gain (fixed point: 0.5 demerits) for which the order search moves a panel from where importance put it. */
const REORDER_MARGIN = 500;
/** A titled row's heading and the space above it (critic.py ROW_HEAD, measured on the page). */
export const ROW_HEAD = 41;

/** One row as a solver chose it (solvers/): its panels in order, their spans, and each one's form by fit and height. */
export interface ForcedRow { ids: string[]; spans: number[]; forms?: { fit: Fit; height: number }[] }

interface Partial { at: number; rows: RowPlacement[]; placed: Placed[]; y: number; cost: number }
type Node = { at: number; prev: Node | null; row: RowPlacement | null; placed: Placed[]; y: number; cost: number; rows: number; sig: string };

const ZERO_FORM: Form = { fit: "whole", height: 0, minWidth: 0, hidden: 0, said: "", gestures: [], contribution: { salience: 0, ink: 0, read: 0, chunks: 0 } };

export class Rows {
  private forms = new Map<string, Form[]>();
  /** work done: each row candidate the breaker scored (the deterministic budget counts these) */
  work = 0;
  /** the explain view's counterfactual: one panel kept off one span (trace.ts) */
  exclude: { id: string; span: number } | null = null;
  /** a solver's rows taken as they are (solvers/: a decision with its rows): keyed by each row's first panel, its
   *  panels' count, spans and forms (fit and height); the breaker then only measures and scores them */
  force: Map<string, ForcedRow> | null = null;
  constructor(private page: Page, private band: Band, private byId: Map<string, PanelFacts>, private terms: ReaderTerm[], private k = K_BEST) {}

  pxOf(span: number): number {
    const W = BAND_MIN[this.band], g = GAPS[this.band];
    return Math.floor((span / 12) * (W + g.column) - g.column);
  }

  /** Every legal form a panel can take at a span with a role, at each height it can be drawn (the vocabulary's for its
   *  four kinds; estimates for the rest), the one hiding least first. */
  formsAt(p: PanelFacts, span: number, role: Role): Form[] {
    const k = `${p.id}|${span * 4 + (role.writesRange ? 2 : 0) + (role.writesClick ? 1 : 0)}`;
    const memo = this.forms.get(k);
    if (memo) return memo;
    const px = this.pxOf(span);
    let fs: Form[];
    if (p.silent) fs = [ZERO_FORM];
    // hard: legible-forms
    else fs = modelOf(p.kind, !!p.cfg).forms(px, p, role).filter((f) => f.vocab || px >= f.minWidth)
      // (legible[p,r,w], docs/solver/MODEL.md: a form whose words are under the floor is legal only at the page's full
      // width, where nothing wider can be had; narrower, a wider span is the way to draw it legibly)
      .filter((f) => f.legible !== false || span === 12)
      // (one figure in parts drawn as sparklines side by side is small multiples: their shared frame is the row, and
      // little is lost without each one's axes (the owner loves the costs drawn so)
      .map((f) => (p.family && f.fit === "sparks" ? { ...f, hidden: f.hidden * 0.25, said: `${f.said}; small multiples with its siblings` } : f))
      // (a table drawn whole in less than its columns' width scrolls sideways on the page: what is past its edge, a
      // sparkline's end, is not trusted (the owner, 2026-12-06); as costly as two fit steps)
      .map((f) => ((p.kind === "table" || p.kind === "log") && f.fit === "whole" && f.natWidth && px < 0.92 * f.natWidth
        ? { ...f, hidden: f.hidden + 2, said: `${f.said}; its columns want ${Math.round(f.natWidth)} px: the rest scrolls sideways` } : f))
      .sort((a, b) => a.hidden - b.hidden || a.height - b.height || (a.fit < b.fit ? -1 : a.fit > b.fit ? 1 : 0));
    this.forms.set(k, fs);
    return fs;
  }

  /** The form a panel takes at a span with a role: the legible one hiding least, then the shortest. */
  formOf(p: PanelFacts, span: number, role: Role): Form | null {
    return this.formsAt(p, span, role)[0] ?? null;
  }

  /** A row's variants: for each height the row can be (one of its panels' heights), each panel the form at that
   *  height or under it that leaves out least for its importance, then wastes least (ARCHITECTURE §5.2's "for a fixed
   *  height each panel independently takes its best form"). */
  private variants(ids: string[], spans: number[], roles: Map<string, Role>, ctx: TermContext): { forms: Form[]; height: number }[] {
    const none: Role = { writesRange: false, writesClick: false };
    const opts = ids.map((id, i) => this.formsAt(this.byId.get(id)!, spans[i], roles.get(id) || none));
    if (opts.some((o) => !o.length)) return [];
    const floor = Math.max(...opts.map((o) => Math.min(...o.map((f) => f.height))));
    const hs = [...new Set(opts.flat().map((f) => f.height))].filter((h) => h >= floor).sort((a, b) => a - b);
    const out: { forms: Form[]; height: number }[] = [];
    const seen = new Set<string>();
    for (const H of hs) {
      const forms = opts.map((o, i) => {
        const imp = Math.max(0.5, ctx.importance.get(ids[i]) ?? 0);
        let best: Form | null = null, bv = Infinity;
        for (const f of o) {
          if (f.height > H) continue;
          const v = fixed(1, f.hidden * imp) * 10 + (H - f.height);
          if (v < bv) { bv = v; best = f; }
        }
        return best!;
      });
      const height = Math.max(0, ...forms.map((f, i) => (this.byId.get(ids[i])!.silent ? 0 : f.height)));
      const key = forms.map((f) => `${f.fit}:${f.height}`).join(",");
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({ forms, height });
    }
    return out;
  }

  /** A solver's row as it chose it: each panel's form found by its fit and height among the legal ones (the nearest
   *  height of that fit when the solver rounded it), none when a form is not legal there. */
  private forcedVariant(ids: string[], spans: number[], roles: Map<string, Role>, f: ForcedRow): { forms: Form[]; height: number }[] {
    const none: Role = { writesRange: false, writesClick: false };
    const forms: Form[] = [];
    for (const [i, id] of ids.entries()) {
      const fs = this.formsAt(this.byId.get(id)!, spans[i], roles.get(id) || none);
      const want = f.forms?.[i];
      const same = want ? fs.filter((x) => x.fit === want.fit) : fs;
      const pick = (same.length ? same : fs).slice().sort((a, b) => Math.abs(a.height - (want?.height ?? a.height)) - Math.abs(b.height - (want?.height ?? b.height)))[0];
      if (!pick) return [];
      forms.push(pick);
    }
    return [{ forms, height: Math.max(0, ...forms.map((x, i) => (this.byId.get(ids[i])!.silent ? 0 : x.height))) }];
  }

  /** The page's rows over a fixed order: the K best partial pages at each break point, rows never crossing from one
   *  run (the top-level panels, or one titled row) to the next; the K complete pages, the best first by the row-wise
   *  terms (integers). The whole-page terms re-rank them (solve's `score`). */
  lay(units: string[][], links: Link[], ctx: TermContext): Partial[] {
    const roles = new Map<string, Role>();
    for (const l of links) { const r = roles.get(l.writer) || { writesRange: false, writesClick: false }; if (l.dim === "time") r.writesRange = true; else r.writesClick = true; roles.set(l.writer, r); }
    const { band, byId } = this;
    const g = GAPS[band];
    // (panels in no titled row, one after another, share a grid as the page draws them: one run for the row breaker)
    const runs: string[][] = [];
    let topRun = false;
    for (const u of units) {
      const top = byId.get(u[0])!.group == null;
      if (top && topRun) runs[runs.length - 1].push(...u); else runs.push([...u]);
      topRun = top;
    }
    // (a top-level run holding a filter's writer and all its readers one after another: that stretch its own section)
    const sectionOf = new Map<string, string>();
    for (let ri = 0; ri < runs.length; ri++) {
      const r = runs[ri];
      if (byId.get(r[0])!.group != null) continue;
      for (const l of links) {
        const members = [l.writer, ...l.readers];
        const at0 = r.indexOf(l.writer);
        if (at0 < 0 || members.some((m) => sectionOf.has(m))) continue;
        const seg = r.slice(at0, at0 + members.length);
        if (seg.length !== members.length || !members.every((m) => seg.includes(m))) continue;
        for (const m of members) sectionOf.set(m, linkSection(l.writer));
        const parts = [r.slice(0, at0), seg, r.slice(at0 + members.length)].filter((x) => x.length);
        runs.splice(ri, 1, ...parts);
        ri = -1;                                           // (again from the start: the runs have changed)
        break;
      }
    }
    const flat = runs.flat();
    const N = flat.length;
    const runEnd: number[] = [];
    const runStart = new Set<number>();
    let at = 0;
    for (const r of runs) { runStart.add(at); for (let i = 0; i < r.length; i++) runEnd[at + i] = at + r.length; at += r.length; }
    const rowTerms = this.terms.filter((t) => t.row);
    const beams: Node[][] = Array.from({ length: N + 1 }, () => []);
    beams[0].push({ at: 0, prev: null, row: null, placed: [], y: 0, cost: 0, rows: 0, sig: "" });
    const order = (a: Node, b: Node) => a.cost - b.cost || a.rows - b.rows || (a.sig < b.sig ? -1 : a.sig > b.sig ? 1 : 0);
    for (let i = 0; i < N; i++) {
      const beam = beams[i].sort(order).slice(0, this.k);
      beams[i] = beam;
      for (const s of beam) {
        const starts = runStart.has(i);
        const section = byId.get(flat[i])!.group ?? sectionOf.get(flat[i]) ?? null;
        const gapAbove = s.rows === 0 ? 0 : starts ? g.group : g.row;
        const y = s.y + gapAbove + (starts && section ? ROW_HEAD : 0);
        const most = Math.min(MOST_IN_ROW[band], runEnd[i] - i);
        const forced = this.force ? this.force.get(flat[i]) : undefined;
        if (this.force && !forced) continue;
        for (let n = 1; n <= most; n++) {
          if (forced && n !== forced.ids.length) continue;
          const ids = flat.slice(i, i + n);
          if (forced && ids.some((id, a) => id !== forced.ids[a])) continue;
          if (n > 1 && ids.some((id) => byId.get(id)!.silent || byId.get(id)!.head)) continue;   // hard: head-first, no-empty
          // (a row never ends inside one figure in parts, unless the figure is wider than a row can hold)
          const fa = byId.get(flat[i + n - 1])!.family, fb = i + n < runEnd[i] ? byId.get(flat[i + n])!.family : undefined;
          if (fa && fa === fb && n < most) continue;     // hard: family-together
          for (const spans of forced ? [forced.spans] : combos(n, band, i + n === runEnd[i] && runs.length > 1)) {
            if (this.exclude && ids.some((id, a) => id === this.exclude!.id && spans[a] === this.exclude!.span)) continue;
            // (one figure in parts in a row: small multiples, each part the same width)
            if (n > 1 && ids.some((id, a) => ids.some((jd, b) => b > a && byId.get(id)!.family && byId.get(id)!.family === byId.get(jd)!.family && spans[a] !== spans[b]))) continue;
            for (const v of forced ? this.forcedVariant(ids, spans, roles, forced) : this.variants(ids, spans, roles, ctx)) {
              this.work++;
              let col = 0;
              const placed: Placed[] = ids.map((id, k) => {
                const f = v.forms[k];
                const p: Placed = { id, row: s.rows, col, span: spans[k], px: this.pxOf(spans[k]), fit: f.fit, height: f.height, y, form: f, contribution: f.contribution, reason: f.said, section: sectionOf.get(id) ?? null };
                col += spans[k];
                return p;
              });
              const row: RowPlacement = { ids, spans, y, height: v.height, gapAbove, section };
              let cost = s.cost;
              for (const t of rowTerms) cost += fixed(t.weight, t.row!(row, placed, { rank: i }, ctx));
              beams[i + n].push({ at: i + n, prev: s, row, placed, y: y + v.height, cost, rows: s.rows + 1,
                sig: `${s.sig}|${spans.join(".")}:${v.height}` });
            }
          }
        }
      }
    }
    const done = beams[N].sort(order).slice(0, this.k);
    return done.map((d) => {
      const rowsOut: RowPlacement[] = [], placedOut: Placed[][] = [];
      for (let x: Node | null = d; x && x.row; x = x.prev) { rowsOut.unshift(x.row); placedOut.unshift(x.placed); }
      return { at: N, rows: rowsOut, placed: placedOut.flat(), y: d.y, cost: d.cost };
    });
  }
}

// ---------------------------------------------------------------------------------------------------------------
// the search

export interface SolveOptions {
  /** the work budget: row candidates the breaker scores, summed over the search (no wall clock: the same page, width
   *  and answers give the same layout every time, ARCHITECTURE §5.4). 0: the first candidate alone (greedy order, no
   *  filters, presence as given), the main thread's quick layout. */
  budget?: number;
  /** a page of at most this many panels is also searched exhaustively, raced against the anytime search */
  exactUpTo?: number;
  terms?: ReaderTerm[];
  /** how candidates are scored (registry.ts): "weighted", today's Σ weight × value of the placeholders (the default),
   *  or "currency", the score tuple (H, S, J) of the admitted terms, for experiments and the judging page; "validated",
   *  the same with the component-validated terms voting too (an experiment only) */
  scoring?: ScoringMode;
  /** compute every registered term on the chosen layout (`reader`): on by default; off for the search's own tests */
  explain?: boolean;
  /** record why (trace.ts `SolveTrace`, on `layout.trace`): the chosen layout's terms, each panel's counterfactual
   *  value and placement, what was left off and why, the runner-ups. Only for the explain view: it costs extra scoring */
  why?: boolean;
  /** the proposed rules too (terms.ts PROPOSED, the separable-links rule): all, or those named; off unless asked */
  proposed?: boolean | string[];
  trace?: boolean;
  now?: () => number;
  /** a constraint solver's answer (lib/layout/asp/): the panels' specifications it solved for, laid out and drawn as
   *  they are, with no search here */
  decision?: Decision;
}

/** The panel specifications a constraint solver chose: which panels are on the page, folded or left out, the filter
 *  links in force (their keys), the reading order, and each row (its panels, spans and forms). */
export interface Decision { shown: string[]; folded: string[]; out: string[]; links: string[]; order: string[]; rows: ForcedRow[]; solver: string; log?: string[];
  /** the component and options it chose for a panel, where not the panel's own (alts.ts) */
  components?: Record<string, { kind: string; draw: Record<string, unknown> }> }

interface Scored { desc: LayoutDescription; values: TermValues; said: Record<string, string[]>; total: number; score: number; satisfied: boolean; tie: string }

/** A total order on candidates: the integer score, then the order's text, then its rows' (ARCHITECTURE §5.4). */
const better = (a: Scored, b: Scored | null | undefined) => !b || a.score < b.score || (a.score === b.score && a.tie < b.tie);

export function solve(page0: Page, opts: SolveOptions = {}): Layout {
  // (the panels in one canonical order, the YAML's then the id, so the search never depends on the order it is given)
  const page: Page = { ...page0, panels: [...page0.panels].sort((a, b) => a.yaml - b.yaml || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)) };
  const now = opts.now ?? (() => (typeof performance !== "undefined" ? performance.now() : Date.now()));
  const t0 = now();
  const budget = opts.budget ?? 400000;
  const scoring: ScoringMode = opts.scoring ?? "weighted";
  const terms = opts.terms ?? (byTuple(scoring) ? rowTermsFor(scoring) : termsFor(opts.proposed));
  const band = bandOf(page.width);
  const byId = new Map(page.panels.map((p) => [p.id, p]));
  const heads0 = new Set(page.panels.filter((p) => p.head).map((p) => p.id));
  const totalImportance = page.panels.reduce((a, p) => a + (p.silent ? 0 : p.importance), 0) || 1;
  const options = optionsOf(page, opts.proposed === true || (Array.isArray(opts.proposed) && opts.proposed.includes("separable-links")));
  const writable = new Set(options.keys());
  const rows = new Rows(page, band, byId, terms);
  // which panels are on the page: the YAML's (a panel in a row the YAML folds stays folded there), less those the
  // search folds into "More on this page" or leaves out, and the candidates it adds (the page query's other views)
  const yamlFolded = page.panels.filter((p) => p.folded && p.origin !== "candidate").map((p) => p.id);
  type Presence = { folded: Set<string>; dropped: Set<string>; added: Set<string> };
  // (prose with no figure starts folded, one gesture away: words alone go unread (the owner, 2026-12-06); the search
  // may still unfold it when the page is better for it)
  const proseFolded = () => new Set(page.panels.filter((p) => p.prose && !p.head && !p.repeated && p.origin !== "candidate" && !p.folded).map((p) => p.id));
  let presence: Presence = { folded: proseFolded(), dropped: new Set(), added: new Set() };
  // (a candidate added and folded is in "More on this page", one gesture away: not on the page's grid)
  // (a panel with nothing to draw is never on the page: "nothing to draw", "not measurable yet", "has no states" are the
  // opposite of information (the owner, 2026-12-06), and its space goes to what has something to say. A hard rule; the
  // one exception, a page whose every question is empty now: its most important one says why)
  const live0 = page.panels.filter((p) => !p.head && !p.silent);
  const allEmpty = live0.length > 0 && live0.every((p) => p.empty);
  const keepOne = allEmpty ? [...live0].sort((a, b) => b.importance - a.importance || a.yaml - b.yaml)[0].id : null;
  const gone = new Set(live0.filter((p) => p.empty && p.id !== keepOne).map((p) => p.id));   // hard: no-empty
  // (one figure in parts: siblings shown or folded together)
  const familyOf = new Map<string, string[]>();
  for (const p of page.panels) if (p.family && !gone.has(p.id)) familyOf.set(p.family, [...(familyOf.get(p.family) || []), p.id]);
  const siblings = (id: string): string[] => { const f = byId.get(id)?.family; const m = f ? familyOf.get(f) : undefined; return m && m.length > 1 ? m : [id]; };
  const isShown = (p: PanelFacts, pr: Presence = presence) => !gone.has(p.id) && (p.origin === "candidate" ? pr.added.has(p.id) && !pr.folded.has(p.id) : !p.folded && !pr.folded.has(p.id) && !pr.dropped.has(p.id));
  let shown: Page = { ...page, panels: page.panels.filter((p) => isShown(p)) };
  // (the page's head: the first of the heads on the page; a candidate head not on it yet asks nothing of the order)
  // (the query bar, when it is on the page, is that first head: above any other head)
  // hard: head-first
  const headsOf = (ps: PanelFacts[]): Set<string> => {
    const on = [...heads0].filter((h) => ps.some((p) => p.id === h));
    const q = on.filter((h) => byId.get(h)?.query);
    // (every head on the page, the one that must be first first: the query bar when it is on the page)
    return new Set([...q, ...on.filter((h) => !q.includes(h))]);
  };
  let heads = headsOf(shown.panels);
  const leadsShown = () => new Set(shown.panels.filter((p) => p.lead).map((p) => p.id).slice(0, 1));
  const setPresence = (pr: Presence) => { presence = pr; shown = { ...page, panels: page.panels.filter((p) => isShown(p, pr)) }; heads = headsOf(shown.panels); };
  /** A link as this presence allows it: its writer shown, its readers those shown (none left: no link). */
  const fitLinks = (ls: Link[]): Link[] => ls.flatMap((l) => {
    if (!shown.panels.some((p) => p.id === l.writer)) return [];
    const readers = l.readers.filter((r) => shown.panels.some((p) => p.id === r));
    return readers.length ? [{ ...l, readers, steps: Object.fromEntries(readers.map((r) => [r, l.steps[r]])) }] : [];
  });
  const log: string[] = [];
  const seen = new Map<string, Scored | null>();
  // (the YAML's own gestures that set a name other panels read, which the solver does not choose: fixed, so each
  // writer stays before its readers, read in order)
  let relaxed = false;                                   // (no legal candidate at all: the soft rules let go, said in the log)
  const fixedAll: Link[] = (page.fixed || []).map((f) => ({ dim: `yaml:${f.names.join(",")}`, names: f.names, writer: f.writer, gesture: "click",
    readers: f.readers, reach: "page", steps: {} }));
  const withFixed = (ls: Link[]): Link[] => [...ls, ...fixedAll.flatMap((l) => {
    if (!shown.panels.some((p) => p.id === l.writer)) return [];
    const readers = l.readers.filter((r) => shown.panels.some((p) => p.id === r));
    return readers.length ? [{ ...l, readers }] : [];
  })];
  // (a page of its query alone says something: its most important question, even when every one is empty now)
  const anyCandidate = page.panels.some((p) => p.origin === "candidate" && !p.silent)
    && page.panels.every((p) => p.origin === "candidate" || p.head || p.silent);
  let evaluated = 0;
  // (the explain view's runner-ups: the best few distinct layouts scored, kept only when asked)
  let runners: Scored[] | null = opts.why ? [] : null;
  const keepRunner = (sc: Scored) => {
    const r = runners!;
    const k = `${sc.tie}|${sc.desc.folded}|${sc.desc.added}|${sc.desc.links.map(linkKey)}`;
    if (r.length >= 8 && !better(sc, r[r.length - 1])) return;
    if (r.some((x) => `${x.tie}|${x.desc.folded}|${x.desc.added}|${x.desc.links.map(linkKey)}` === k)) return;
    r.push(sc);
    r.sort((a, b) => (better(a, b) ? -1 : better(b, a) ? 1 : 0));
    if (r.length > 8) r.pop();
  };
  let best: { s: Scored; by: "anytime" | "exact" | "solver" } | null = null;

  const score = (links0: Link[], units0: string[][], by: "anytime" | "exact" | "solver"): Scored | null => {
    const links = fitLinks(links0);
    const units = knit(units0, byId);
    const order = units.flat();
    // (a page never says nothing when its query has something to say: the hard rule behind the first pass's adds)
    if (anyCandidate && !shown.panels.some((p) => !p.head && !p.silent)) return null;   // hard: says-something
    // (a panel narrowed by a name the YAML's gesture sets is never on the page without that gesture's panel: it would
    // wait for a choice no one can make)
    if (!relaxed) for (const f of fixedAll) {          // hard: reader-needs-writer
      const w = shown.panels.some((p) => p.id === f.writer);
      // (folded by the YAML, or by a constraint solver's answer (the rule `filters` allows a folded writer): its readers read the name unset)
      if (!w && !byId.get(f.writer)?.folded && !(by === "solver" && presence.folded.has(f.writer)) && f.readers.some((r) => shown.panels.some((p) => p.id === r))) return null;
    }
    if (order.length !== shown.panels.length || !shown.panels.every((p) => order.includes(p.id))) return null;
    if (!hierarchyOk(links) || !legal(order, withFixed(links), heads, leadsShown())) return null;
    evaluated++;
    const ctx: TermContext = { page: shown, all: page.panels, byId, writable, importance: importanceIn(page, links), totalImportance };
    // (the K best row breaks of this order, re-ranked by every term on the whole page: ARCHITECTURE §5.2 stage 3)
    const key = `${units.map((u) => u.join(",")).join("/")}|${links.map(linkKey).sort().join(";")}|${[...presence.folded].sort()}|${[...presence.dropped].sort()}|${[...presence.added].sort()}${rows.exclude ? `|x${rows.exclude.id}:${rows.exclude.span}` : ""}${rows.force ? `|f${[...rows.force.values()].map((r) => `${r.ids}:${r.spans}:${(r.forms || []).map((f) => f.fit + f.height)}`).join("/")}` : ""}`;
    const memo = seen.get(key);
    if (memo !== undefined) return memo;
    let got: Scored | null = null;
    for (const part of rows.lay(units, links, ctx)) {
      const placed: Record<string, Placed> = {};
      for (const p of part.placed) placed[p.id] = p;
      const folded = [...yamlFolded, ...presence.folded];
      const desc: LayoutDescription = { band, width: page.width, fold: page.fold, order, rows: part.rows, placed, links, gap: GAPS[band],
        height: part.y + (folded.length ? GAPS[band].group + 40 : 0), folded, dropped: [...new Set([...presence.dropped, ...gone])].filter((id) => byId.get(id)?.origin !== "candidate"), added: [...presence.added] };
      const tie = `${order.join(",")}|${part.rows.map((r) => r.spans.join(".") + ":" + r.height).join("/")}`;
      let sc: Scored;
      if (byTuple(scoring) && !opts.terms) {
        // (the score tuple, encoded as one integer in its lexicographic order: registry.ts `encode`)
        const e = evaluateCurrency(desc, ctx, scoring);
        sc = { desc, values: e.values, said: e.said, total: e.total, score: e.score, satisfied: e.tuple.H === 0 && e.tuple.S === 0 && satisfies(e.values, TERMS), tie };
      } else {
        const e = evaluate(desc, ctx, terms);
        sc = { desc, values: e.values, said: e.said, total: e.total, score: e.score, satisfied: satisfies(e.values, terms), tie };
      }
      if (better(sc, got)) got = sc;
      if (runners) keepRunner(sc);
    }
    seen.set(key, got);
    if (got && (!best || better(got, best.s))) best = { s: got, by };
    return got;
  };

  // the anytime search: no filters in the greedy order; then the hierarchy, a dimension at a time (most panels split
  // on it first), the option that lowers the whole candidate's demerits most; then the order, one unit or one panel
  // moved to the place that lowers them most, while one does
  const orderOf = (ls: Link[]) => {
    const fl = fitLinks(ls);
    const a = firstOrder(shown, withFixed(fl)), b = gathered(a, fl);
    const sa = score(ls, a, "anytime"), sb = score(ls, b, "anytime");
    return sb && (!sa || sb.score < sa.score) ? b : a;
  };
  const dims = [...options.keys()].sort((a, b) => count(page, b) - count(page, a) || (a < b ? -1 : 1));
  /** The hierarchy by coordinate descent from `start`: a dimension at a time, the option (or none) that lowers the
   *  whole candidate's demerits most, while one does; each option tried in the greedy order and with its readers
   *  gathered under its writer. */
  function* descend(start: Link[], fixed: string | null, out: { links: Link[]; total: number }): Generator<Scored | null, void> {
    let links = start;
    let cur = score(links, orderOf(links), "anytime");
    yield cur;
    out.links = links; out.total = cur?.score ?? Infinity;
    for (let round = 0; round < 2; round++) {
      let changed = false;
      for (const dim of dims) {
        if (dim === fixed) continue;
        const without = links.filter((l) => l.dim !== dim);
        let pick: { links: Link[]; total: number; score: number; said: string } | null = null;
        const base = without.length === links.length ? cur : score(without, orderOf(without), "anytime");
        if (without.length !== links.length) yield base;
        if (base) pick = { links: without, total: base.total, score: base.score, said: "none" };
        for (const o of options.get(dim)!) {
          const ls = [...without, o.link];
          const fl = fitLinks(ls);
          const g1 = score(ls, firstOrder(shown, withFixed(fl)), "anytime");
          const g2 = score(ls, gathered(firstOrder(shown, withFixed(fl)), fl), "anytime");
          const got = g1 && (!g2 || g1.score <= g2.score) ? g1 : g2;
          if (opts.trace) log.push(`  try ${dim} by ${o.link.writer} (${o.link.gesture}, ${o.link.reach}): ${got ? got.total.toFixed(2) : "illegal"}`);
          yield got;
          if (got && (!pick || got.score < pick.score)) pick = { links: ls, total: got.total, score: got.score, said: `${o.link.writer} (${o.link.gesture}, ${o.link.reach})` };
        }
        if (pick && pick.links.map(linkKey).join() !== links.map(linkKey).join()) {
          links = pick.links;
          cur = score(links, orderOf(links), "anytime");
          changed = true;
          if (!fixed) log.push(`anytime: ${dim}: ${pick.said}: ${pick.total.toFixed(2)}`);
          yield cur;
        }
      }
      if (!changed) break;
    }
    out.links = links; out.total = cur?.score ?? Infinity;
  }

  /** The order by local search: one unit, or one panel in its unit, moved to the place that lowers the demerits most,
   *  while one does. */
  let lastUnits: string[][] | null = null;
  function* reorder(links: Link[], out: { units: string[][]; total: number }): Generator<Scored | null, void> {
    let units = orderOf(links);
    if (lastUnits && legal(lastUnits.flat(), withFixed(links), heads, leadsShown())) {
      const a = score(links, units, "anytime"), b = score(links, lastUnits, "anytime");
      if (b && (!a || b.score <= a.score)) units = lastUnits;
    }
    let total = score(links, units, "anytime")?.score ?? Infinity;
    for (let pass = 0; pass < 4; pass++) {
      let improved = false;
      // (an order away from importance's is taken only for a clear gain: a hair's gain moved the most important loop
      // to the page's foot (2026-12-06), and such noise would move the page at every small change of its answers)
      const tryUnits = function* (u: string[][]) { const got = score(links, u, "anytime"); yield got; if (got && got.score < total - REORDER_MARGIN) { units = u; total = got.score; improved = true; } };
      for (let i = 0; i < units.length; i++) for (let j = 0; j < units.length; j++) {
        if (i === j) continue;
        const u = [...units];
        const [x] = u.splice(i, 1);
        u.splice(j, 0, x);
        yield* tryUnits(u);
      }
      for (let ui = 0; ui < units.length; ui++) {
        for (let i = 0; i < units[ui].length; i++) for (let j = 0; j < units[ui].length; j++) {
          if (i === j) continue;
          const m = [...units[ui]];
          const [x] = m.splice(i, 1);
          m.splice(j, 0, x);
          yield* tryUnits(units.map((v, k) => (k === ui ? m : v)));
        }
      }
      if (!improved) break;
    }
    out.units = units; out.total = total;
  }

  // the anytime search: no filters in the greedy order; the hierarchy by descent; the order by local search; then,
  // while time is left, a kick: each dimension forced to each of its other options, the rest descended again, kept
  // when the whole is better after its order is searched too (iterated local search)
  // (what the page is for is on it from the first, never weighed as an addition: the owner's first ask, 2026-12-06)
  const leadCands = page.panels.filter((p) => p.lead && p.origin === "candidate" && !gone.has(p.id)).map((p) => p.id).slice(0, 1);
  if (leadCands.length) setPresence({ ...presence, added: new Set([...presence.added, ...leadCands]) });   // hard: lead-first
  function* anytime(): Generator<Scored | null, void> {
    if (gone.size) log.push(`left off: nothing to draw now: ${[...gone].sort().join(", ")}`);
    if (leadCands.length) log.push(`first, what the page is for: ${leadCands.join(", ")}`);
    const first = score([], firstOrder(shown, withFixed([])), "anytime");
    log.push(`anytime: no filters, the greedy order: ${first?.total.toFixed(2)}`);
    yield first;
    // (warm start: the layout this viewer last saw here, its links and order, when they still hold)
    let warm: Link[] = [];
    if (page.last) {
      // (the panels it showed, folded and added: kept where they still can be)
      if (page.last.shown) {
        const was = new Set(page.last.shown), fold = new Set(page.last.folded || []);
        setPresence({ folded: new Set(page.panels.filter((p) => p.origin !== "candidate" && fold.has(p.id) && !p.folded).map((p) => p.id)), dropped: new Set(),
          added: new Set([...page.panels.filter((p) => p.origin === "candidate" && was.has(p.id)).map((p) => p.id), ...leadCands]) });
      }
      const keys = new Set(page.last.links);
      warm = [...options.values()].flat().map((o) => o.link).filter((l) => keys.has(linkKey(l)));
      const unitOf = (id: string) => byId.get(id)?.group ?? `panel:${id}`;
      const us: string[][] = [];
      const seen = new Map<string, string[]>();
      for (const id of page.last.order) { if (!byId.has(id) || !isShown(byId.get(id)!)) continue; const k = unitOf(id); if (!seen.has(k)) { const u: string[] = []; seen.set(k, u); us.push(u); } seen.get(k)!.push(id); }
      for (const p of shown.panels) if (!page.last.order.includes(p.id)) { const k = unitOf(p.id); if (!seen.has(k)) { const u: string[] = []; seen.set(k, u); us.push(u); } seen.get(k)!.push(p.id); }
      const got = score(warm, us, "anytime");
      log.push(`anytime: the last layout seen: ${got ? got.total.toFixed(2) : "no longer legal"}`);
      yield got;
      if (got?.satisfied) return;
      lastUnits = us;
    }
    // (a page of its base query alone, nothing given: its candidates first, each kept when it answers a question no
    // panel answers yet, so even the quick layout says what the query is)
    // Each candidate, most important first: on the page, or folded into "More on this page", or left out, whichever
    // scores best; and a page never says nothing: its most important candidate is on it (a hard rule).
    if (page.panels.every((p) => p.origin === "candidate" || p.head || p.silent)) {
      let cur = score(warm, orderOf(warm), "anytime");
      let cands = page.panels.filter((x) => x.origin === "candidate" && !x.empty && !x.silent)
        .sort((a, b) => b.importance - a.importance || a.yaml - b.yaml);
      // (every question its query asks has nothing to show now: its most important one is drawn, its empty words
      // saying why, as "every goal here is met: nothing to focus on")
      if (!cands.length) cands = page.panels.filter((x) => x.origin === "candidate" && !x.silent)
        .sort((a, b) => b.importance - a.importance || a.yaml - b.yaml).slice(0, 1);
      // (the base query's head is the page's head: on it from the first, never weighed as an addition (alone it
      // would be a page that says nothing, which the hard rule refuses)
      const candHeads = cands.filter((x) => x.head);
      if (candHeads.length) {                            // hard: head-first
        setPresence({ ...presence, added: new Set([...presence.added, ...candHeads.map((x) => x.id)]) });
        log.push(`anytime: first, the head ${candHeads.map((x) => x.id).join(", ")}`);
        cands = cands.filter((x) => !x.head);
      }
      for (const [k, p] of cands.entries()) {
        if (presence.added.has(p.id)) continue;
        // (a lesser panel never stands in for a better one of the same question already on the page or folded)
        if (p.view && cands.some((q) => q !== p && q.view === p.view && presence.added.has(q.id) && q.importance >= p.importance)) continue;
        const was = presence;
        const tries: [string, Presence][] = [["add", { ...was, added: new Set([...was.added, p.id]) }],
          ["add folded", { ...was, added: new Set([...was.added, p.id]), folded: new Set([...was.folded, p.id]) }]];
        let pick: { said: string; pr: Presence; got: Scored } | null = null;
        for (const [said, pr] of tries) {
          setPresence(pr);
          const got = score(warm, orderOf(warm), "anytime");
          yield got;
          if (got && (!pick || better(got, pick.got))) pick = { said, pr, got };
        }
        const none = !shown.panels.some((x) => x.origin === "candidate" && !x.head && x.id !== p.id) && k === 0;   // hard: says-something
        // (a panel is added only for what it answers or narrows: coverage or filter adequacy must fall, never for a
        // side effect of laying the page out again, as in the later moves)
        // hard: adds-answer
        const answers = !!pick && !!cur && ((pick.got.values.coverage ?? 0) < (cur.values.coverage ?? 0) - 1e-9
          || (pick.got.values.adequacy ?? 0) < (cur.values.adequacy ?? 0) - 1e-9
          || (pick.got.values.spine ?? 0) < (cur.values.spine ?? 0) - 1e-9);
        if (pick && (none || !cur || (answers && better(pick.got, cur)))) {
          const pr = none ? tries[0][1] : pick.pr;
          setPresence(pr);
          cur = none ? score(warm, orderOf(warm), "anytime") : pick.got;
          log.push(`anytime: first, ${none ? "add (a page says something)" : pick.said} ${p.id}: ${cur?.total.toFixed(2)}`);
        } else setPresence(was);
      }
    }
    const h = { links: warm, total: Infinity };
    yield* descend(warm, null, h);
    let links = h.links, total = h.total;
    // which panels are on the page: each move tried in turn (the least important given panel folded first; an empty
    // one, or one repeating another, left out; each candidate added, alone or as the writer of a filter), kept when
    // the whole page is better for it, its order searched again
    const linked = (id: string) => links.some((l) => l.writer === id || l.readers.includes(id));
    const moves: { said: string; pr: Presence; with?: Link }[] = [];
    // (never the page's first answers: what is most important stays on the page, a hard rule for now)
    // hard: important-stays
    const givens = page.panels.filter((p) => p.origin !== "candidate" && !p.head && !p.silent && !p.folded && (p.importance < 2 || p.empty))
      .sort((a, b) => a.importance - b.importance || a.yaml - b.yaml);
    for (const p of givens) {
      const dup = page.panels.some((q) => q !== p && q.sig === p.sig && q.origin !== "candidate");
      // (a repeated row's panel stands for each of its copies, drawn by its row: folded alone into "More on this
      // page" it would be one panel bound to none of them, so it is never folded on its own)
      if (!p.repeated) moves.push({ said: `fold ${p.id}`, pr: { ...presence, folded: new Set([...presence.folded, p.id]) } });
      if (p.empty || dup) moves.push({ said: `leave out ${p.id}`, pr: { ...presence, dropped: new Set([...presence.dropped, p.id]) } });
    }
    for (const p of page.panels.filter((x) => x.origin === "candidate")) {
      moves.push({ said: `add ${p.id}`, pr: { ...presence, added: new Set([...presence.added, p.id]) } });
      for (const o of [...options.values()].flat().filter((x) => x.link.writer === p.id))
        moves.push({ said: `add ${p.id} writing $${o.link.names.join("/$")}`, pr: { ...presence, added: new Set([...presence.added, p.id]) }, with: o.link });
    }
    let cur: Scored | null = score(links, orderOf(links), "anytime");
    // best improvement: every move tried from where the page is, the one that lowers the demerits most taken, again
    // until none does (first improvement took the least important first: a figure the owner values was folded to
    // shorten a page whose length was a drawing's below it); a fold may be undone too
    const presenceOf = (m: { said: string }, target: string): Presence | null => {
      if (m.said.startsWith("unfold")) return presence.folded.has(target) ? { ...presence, folded: new Set([...presence.folded].filter((x) => !siblings(target).includes(x))) } : null;
      // hard: linked-stays, family-together (siblings fold together)
      if (m.said.startsWith("fold") || m.said.startsWith("leave")) { if (siblings(target).some((x) => linked(x)) || presence.added.has(target) || gone.has(target)) return null; }
      if (m.said.startsWith("add") && presence.added.has(target) && !(m as { with?: Link }).with) return null;
      if (!m.said.startsWith("unfold") && (presence.folded.has(target) || presence.dropped.has(target))) return null;
      return { folded: new Set([...presence.folded, ...(m.said.startsWith("fold") ? siblings(target) : [])]),
        dropped: new Set([...presence.dropped, ...(m.said.startsWith("leave") ? [target] : [])]),
        added: new Set([...presence.added, ...(m.said.startsWith("add") ? [target] : [])]) };
    };
    for (const p of givens) moves.push({ said: `unfold ${p.id}`, pr: presence });
    for (let round = 0; round < 40; round++) {
      let pick: { m: typeof moves[number]; pr: Presence; got: Scored; ls: Link[] } | null = null;
      for (const m of moves) {
        const target = m.said.startsWith("add") ? m.said.split(" ")[1] : m.said.split(" ").pop()!;
        const pr = presenceOf(m, target);
        if (!pr) continue;
        const was = presence;
        setPresence(pr);
        const ls = m.with ? [...links.filter((l) => l.dim !== m.with!.dim), m.with] : links;
        const got = score(ls, orderOf(ls), "anytime");
        setPresence(was);
        yield got;
        if (opts.trace) log.push(`  move ${m.said}: ${got ? got.total.toFixed(2) + " " + JSON.stringify(Object.fromEntries(Object.entries(got.values).filter(([, v]) => v).map(([k, v]) => [k, +v.toFixed(2)]))) : "illegal"}`);
        // (a panel is added only for what it answers or narrows: coverage (of questions, or with the proposed rules, of
        // the model's parts: spine) or filter adequacy must fall, never for a side effect of laying the page out again)
        // hard: adds-answer
        const why = m.said.startsWith("add") && cur && got ? (got.values.coverage ?? 0) < (cur.values.coverage ?? 0) - 1e-9 || (got.values.adequacy ?? 0) < (cur.values.adequacy ?? 0) - 1e-9
          || (got.values.spine ?? 0) < (cur.values.spine ?? 0) - 1e-9 : true;
        if (got && why && got.score < total && (!pick || better(got, pick.got))) pick = { m, pr, got, ls };
      }
      if (!pick) break;
      setPresence(pick.pr);
      cur = pick.got;
      log.push(`anytime: ${pick.m.said}: ${(total / 1000).toFixed(2)} → ${pick.got.total.toFixed(2)}`);
      total = pick.got.score;
      links = pick.ls;
    }

    const o = { units: [] as string[][], total: Infinity };
    yield* reorder(links, o);
    log.push(`anytime: the order searched: ${(o.total / 1000).toFixed(2)}`);
    total = Math.min(total, o.total);
    for (const dim of dims) {
      for (const opt of [null, ...options.get(dim)!]) {
        const mine = links.find((l) => l.dim === dim);
        if ((opt && mine && linkKey(mine) === linkKey(opt.link)) || (!opt && !mine)) continue;
        const start = [...links.filter((l) => l.dim !== dim), ...(opt ? [opt.link] : [])];
        const h2 = { links: start, total: Infinity };
        yield* descend(start, dim, h2);
        if (h2.total > total + 3000) continue;          // (not near: its order will not save it)
        const o2 = { units: [] as string[][], total: Infinity };
        yield* reorder(h2.links, o2);
        if (o2.total < total) {
          links = h2.links; total = o2.total;
          log.push(`anytime: kick ${dim} to ${opt ? `${opt.link.writer} (${opt.link.gesture}, ${opt.link.reach})` : "none"}: ${(total / 1000).toFixed(2)}`);
        }
      }
    }
  }

  // the exhaustive search, for a small page: every hierarchy (each dimension none or one of its options) and every
  // legal order of units and of each unit's panels; the rows by the same breaker
  const live = page.panels.filter((p) => !p.silent).length;
  const hierarchies = dims.reduce((a, d) => a * (options.get(d)!.length + 1), 1);
  const exactOn = live <= (opts.exactUpTo ?? 7) && hierarchies <= 512;
  function* exact(): Generator<Scored | null, void> {
    const all: Link[][] = [[]];
    for (const d of dims) {
      const more: Link[][] = [];
      for (const ls of all) { more.push(ls); for (const o of options.get(d)!) more.push([...ls, o.link]); }
      all.splice(0, all.length, ...more);
    }
    const none: Presence = { folded: new Set(), dropped: new Set(), added: new Set() };
    const units = unitsOf({ ...page, panels: page.panels.filter((p) => isShown(p, none)) }).map((u) => u.ids);
    for (const links of all) {
      if (!hierarchyOk(links)) continue;
      for (const uo of perms(units)) {
        for (const inner of product(uo.map((u) => perms(u)))) {
          if (!legal(inner.flat(), withFixed(links), heads, leadsShown())) continue;
          // (the exhaustive search is over the page as written: no panel folded, left out or added)
          const save = presence;
          setPresence(none);
          const got = score(links, inner, "exact");
          setPresence(save);
          yield got;
        }
      }
    }
  }

  // raced: a step of each in turn, until one is good enough, both have ended, the budget or the deadline
  const a = anytime();
  const x = exactOn && budget > 0 ? exact() : null;
  let good: { s: Scored; by: "anytime" | "exact" | "solver" } | null = null;
  let aDone = false, xDone = !x, ended: Layout["search"]["ended"] = "converged";
  // (a constraint solver's answer: laid out as it is, its rows forced; nothing searched)
  if (opts.decision) {
    const d = opts.decision;
    const cand = (id: string) => byId.get(id)?.origin === "candidate";
    setPresence({ folded: new Set(d.folded.filter((id) => !yamlFolded.includes(id))), dropped: new Set(d.out.filter((id) => !cand(id) && !gone.has(id))),
      added: new Set([...d.shown, ...d.folded].filter(cand)) });
    const ls = [...options.values()].flat().map((o) => o.link).filter((l) => d.links.includes(linkKey(l)));
    const unitOf = (id: string) => byId.get(id)?.group ?? `panel:${id}`;
    const us: string[][] = [];
    for (const id of d.order) { if (us.length && unitOf(us[us.length - 1][0]) === unitOf(id)) us[us.length - 1].push(id); else us.push([id]); }
    rows.force = new Map(d.rows.map((r) => [r.ids[0], r]));
    let got = score(ls, us, "solver");
    rows.force = null;
    if (!got) { log.push(`${d.solver}: its rows do not fit the page's sections here: rows laid out again for its order`); got = score(ls, us, "solver"); }
    if (got) { good = { s: got, by: "solver" }; ended = "solved"; log.push(...(d.log || [])); }
    else log.push(`${d.solver}: its answer could not be laid out (order ${d.order.join(", ")})`);
    aDone = xDone = true;
  } else if (budget <= 0) {
    const bare = page.panels.every((p) => p.origin === "candidate" || p.head || p.silent);
    const steps = (page.last ? 2 : 1) + (bare ? Math.max(1, page.panels.filter((p) => p.origin === "candidate" && !p.empty).length) : 0);
    for (let i = 0; i < steps; i++) if (a.next().done) break;
    aDone = xDone = true;
    ended = "quick";
  }
  while (!(aDone && xDone)) {
    if (!aDone) { const r = a.next(); if (r.done) aDone = true; else if (r.value?.satisfied) { good = { s: r.value, by: "anytime" }; ended = "good enough"; break; } }
    if (!xDone && x) { const r = x.next(); if (r.done) xDone = true; else if (r.value?.satisfied) { good = { s: r.value, by: "exact" }; ended = "good enough"; break; } }
    if (rows.work >= budget) { ended = "budget"; break; }
  }
  if (!good && !best) {
    relaxed = true;
    seen.clear();
    log.push("no candidate kept every rule: a YAML filter's readers drawn without their writer");
    setPresence({ folded: new Set(), dropped: new Set(), added: new Set() });
    score([], firstOrder(shown, withFixed([])), "anytime");
  }
  const b = (good ?? best) as unknown as { s: Scored; by: "anytime" | "exact" | "solver" };
  const layout: Layout = {
    ...b.s.desc, terms: b.s.values, said: b.s.said, total: b.s.total, satisfied: b.s.satisfied, log,
    search: { evaluated, work: rows.work, ms: now() - t0, winner: b.by, exact: !exactOn ? "too big" : xDone ? "finished" : "cut", ended },
  };
  reasons(page, layout);
  if (opts.explain !== false && !opts.terms) {
    // (every registered term on the chosen layout, once: proposed ones computed and explained, never voting)
    try {
      const shownNow: Page = { ...page, panels: page.panels.filter((p) => layout.placed[p.id]) };
      const ctx: TermContext = { page: shownNow, all: page.panels, byId, writable, importance: importanceIn(page, layout.links), totalImportance };
      layout.reader = explain(layout, ctx, scoring);
    } catch (err) { log.push(`the reader terms could not be explained: ${String(err)}`); }
  }
  if (opts.why) {
    // (why it was chosen: each counterfactual a nearby layout scored by the same terms, never searched again; trace.ts)
    const t1 = now();
    const ranUp = (runners || []).filter((r) => r !== b.s);
    runners = null;
    try {
      const chosenPr: Presence = { folded: new Set(layout.folded.filter((id) => !yamlFolded.includes(id))), dropped: new Set(layout.dropped.filter((id) => !gone.has(id))), added: new Set(layout.added) };
      const unitOf = (id: string) => byId.get(id)?.group ?? `panel:${id}`;
      const probe = (pr: Presence, order: string[], exact: boolean, exclude?: { id: string; span: number }): Scored0 | null => {
        const was = presence;
        setPresence(pr);
        rows.exclude = exclude ?? null;
        try {
          const ids = new Set(shown.panels.map((p) => p.id));
          const o = [...order.filter((i) => ids.has(i)), ...shown.panels.map((p) => p.id).filter((i) => !order.includes(i))];
          const us: string[][] = [];
          for (const id of o) { if (us.length && unitOf(us[us.length - 1][0]) === unitOf(id)) us[us.length - 1].push(id); else us.push([id]); }
          const a = score(layout.links, us, "anytime");
          const c = exact ? null : score(layout.links, orderOf(layout.links), "anytime");
          return a && (!c || !better(c, a)) ? a : c;
        } finally { setPresence(was); rows.exclude = null; }
      };
      layout.trace = buildTrace({ mode: scoring, panels: page.panels, chosen: b.s, presence: chosenPr, score: probe, unitOf, gone, yamlFolded, runners: ranUp,
        search: { ...layout.search, budget, traceMs: 0 } }, t1, now);
      // (what the reader models and the eye models say of it, for the explain overlay's summary)
      layout.trace.models = (layout.reader?.rows || []).map((r) => ({ id: r.id, module: r.module, currency: r.currency, status: r.status,
        placeholder: r.placeholder, votes: r.votes, value: r.value, inJ: r.inJ, panels: r.panels, why: r.why, says: termById(r.id)?.says ?? "", ...(r.error ? { error: r.error } : {}) }));
      layout.trace.eyes = eyesOf(layout, byId);
    } catch (err) { log.push(`the solve trace could not be built: ${String(err)}`); }
  }
  return layout;
}

function* perms<T>(xs: T[]): Generator<T[]> {
  if (xs.length <= 1) { yield xs; return; }
  for (let i = 0; i < xs.length; i++) for (const rest of perms([...xs.slice(0, i), ...xs.slice(i + 1)])) yield [xs[i], ...rest];
}
function* product<T>(gens: Generator<T>[]): Generator<T[]> {
  const lists = gens.map((g) => [...g]);
  const go = function* (i: number, acc: T[]): Generator<T[]> { if (i === lists.length) { yield acc; return; } for (const x of lists[i]) yield* go(i + 1, [...acc, x]); };
  yield* go(0, []);
}

function count(page: Page, dim: string): number {
  return page.panels.filter((p) => p.splits.some((s) => s.dim === dim)).length;
}

/** Each panel's reason, in one line, from the decisions that placed it. */
function reasons(page: Page, l: Layout): void {
  const byId = new Map(page.panels.map((p) => [p.id, p]));
  const title = (id: string) => byId.get(id)?.title || id;
  const imp = importanceIn(page, l.links);
  for (const [i, id] of l.order.entries()) {
    const p = l.placed[id];
    if (!p) continue;
    const f = byId.get(id)!;
    if (f.silent) { p.reason = "quiet and empty at load: drawn as nothing, alone in its row at its unit's end"; continue; }
    const writes = l.links.filter((k) => k.writer === id);
    const reads = l.links.filter((k) => k.readers.includes(id));
    const bits = [`#${i + 1}, importance ${imp.get(id)!.toFixed(1)} (${f.why}${writes.length ? "; a writer: its readers' highest and a little more" : ""})`];
    const others = l.rows[p.row].ids.filter((x) => x !== id).map(title);
    bits.push(p.span === 12 ? "full width" : `${p.span}/12 beside ${others.join(", ")}`);
    bits.push(p.fit === "strip" ? `a strip: ${p.form.said}${writes.some((w) => w.dim === "time") && !f.laned ? " (free: it is the range filter)" : ""}` : p.fit === "whole" ? "whole" : `${p.fit}: ${p.form.said}`);
    for (const w of writes) bits.push(`writes $${w.names.join(", $")} (${w.gesture}${w.column ? ` on ${w.column}` : ""}) for ${w.readers.map(title).join(", ")}`);
    for (const r of reads) bits.push(`narrowed by ${title(r.writer)}'s $${r.names.join("/$")}`);
    p.reason = bits.join("; ");
  }
}

/** What to remember of a layout, to score the next one's stability against. */
export function remember(l: LayoutDescription): Remembered {
  const out: Remembered = { band: l.band, shown: Object.keys(l.placed), folded: l.folded, order: l.order, row: {}, span: {}, fit: {}, links: l.links.map(linkKey),
    height: {}, full: l.links, gap: l.gap, section: {} };
  for (const [id, p] of Object.entries(l.placed)) { out.row[id] = p.row; out.span[id] = p.span; out.fit[id] = p.fit; if (p.form?.heightClass) out.height![id] = p.form.heightClass; if (p.section) out.section![id] = p.section; }
  return out;
}

// ---------------------------------------------------------------------------------------------------------------
// a reader's query with a link's step in it

/** A time step after the start's select steps; a parts test after the start; a rows test before its trailing
 *  sort, first and as. */
export function narrowed(text: string, step: { at: Accept["at"]; text: string }): string {
  const segs = splitPipes(text).map((s) => s.trim());
  let i: number;
  if (step.at === "time" || step.at === "parts") {
    i = 1;
    const select = /^(item|goal|keep|materialization|loop|scope|around|connecting|path|focus|about|budget|drop|where|during|since|between|fold|open)\b/;
    if (step.at === "time") while (i < segs.length && select.test(segs[i])) i++;
  } else {
    i = segs.length;
    while (i > 1 && /^(as|first|sort|say)\b/.test(segs[i - 1])) i--;
  }
  segs.splice(i, 0, step.text);
  return segs.join(" | ");
}

/** A model query's steps: its text cut at each `|` outside parentheses and quotes. */
export function splitPipes(text: string): string[] {
  const out: string[] = [];
  let depth = 0, q: string | null = null, cur = "";
  for (const ch of text) {
    if (q) { cur += ch; if (ch === q) q = null; continue; }
    if (ch === "'" || ch === '"') { q = ch; cur += ch; continue; }
    if (ch === "(") depth++;
    if (ch === ")") depth--;
    if (ch === "|" && depth === 0) { out.push(cur); cur = ""; continue; }
    cur += ch;
  }
  out.push(cur);
  return out;
}

// ---------------------------------------------------------------------------------------------------------------
// the critic: any layout (the hand-placed one) described and scored by the same terms

/** A layout as written: its order, each panel's span at this width (the CSS's), the strips its YAML draws, and the
 *  links its YAML writes (a panel's `on: set` and the queries that read the name). */
export interface Written { order: string[]; span: Record<string, number>; strip: string[]; links: { names: string[]; writer: string; gesture: "drag" | "click"; readers: string[] }[] }

const DIM_OF_NAME: Record<string, string> = Object.fromEntries(Object.entries(NAME_OF).map(([d, n]) => [n.split(",")[0], d]));

export function critic(page: Page, w: Written, terms: ReaderTerm[] = TERMS, scoring: ScoringMode = "weighted"): Layout {
  const band = bandOf(page.width);
  const byId = new Map(page.panels.map((p) => [p.id, p]));
  const writable = new Set(optionsOf(page).keys());
  const links: Link[] = w.links.map((l) => ({ dim: DIM_OF_NAME[l.names[0]] ?? l.names[0], names: l.names, writer: l.writer, gesture: l.gesture, readers: l.readers, reach: "page", steps: {} }));
  const ctx: TermContext = { page: { ...page, panels: page.panels.filter((p) => p.origin !== "candidate" && !p.folded) }, all: page.panels, byId, writable, importance: importanceIn(page, links), totalImportance: page.panels.reduce((a, p) => a + (p.silent ? 0 : p.importance), 0) || 1 };
  const g = GAPS[band], W = BAND_MIN[band];
  const rowsOut: RowPlacement[] = [];
  const placed: Record<string, Placed> = {};
  let y = 0, cur: { ids: string[]; spans: number[]; used: number; section: string } | null = null;
  const flush = (newSection: boolean) => {
    if (!cur || !cur.ids.length) return;
    const gapAbove = rowsOut.length ? (newSection ? g.group : g.row) : 0;
    y += gapAbove;
    const height = Math.max(0, ...cur.ids.map((i) => placed[i].height));
    rowsOut.push({ ids: cur.ids, spans: cur.spans, y, height, gapAbove, section: byId.get(cur.ids[0])!.group });
    cur.ids.forEach((i) => { placed[i].row = rowsOut.length - 1; placed[i].y = y; });
    y += height;
  };
  const rows = new Rows(page, band, byId, terms);
  let lastSection: string | null = null;
  const yamlFolded = w.order.filter((id) => byId.get(id)?.folded);
  for (const id of w.order) {
    const p = byId.get(id)!;
    if (!p || p.folded || p.origin === "candidate") continue;      // (a row the YAML folds: one line, its heading)
    const section = p.group ?? "top";
    const span = w.span[id] ?? 12;
    if (cur && (section !== cur.section || cur.used + span > 12)) { const ns = section !== cur.section; flush(ns); cur = null; }
    if (!cur) cur = { ids: [], spans: [], used: 0, section };
    if (p.silent) { placed[id] = mk(id, span, null); continue; }
    const role: Role = { writesRange: links.some((l) => l.writer === id && l.dim === "time"), writesClick: links.some((l) => l.writer === id && l.dim !== "time") };
    // (as the page draws it: the vocabulary's form at its width, at the height its YAML says: fit, else the box)
    const all = modelOf(p.kind, !!p.cfg).forms(Math.floor((span / 12) * (W + g.column) - g.column), p, role);
    const hc = p.cfg?.fit ? "fit" : p.cfg?.tall ? "tall" : "box";
    const pool = w.strip.includes(id) ? all.filter((x) => x.fit === "strip") : all.filter((x) => x.fit !== "strip");
    const f = pool.find((x) => !x.heightClass || x.heightClass === hc) ?? pool[0] ?? rows.formOf(p, span, role);
    placed[id] = mk(id, span, f);
    placed[id].col = cur.used;
    cur.ids.push(id); cur.spans.push(span); cur.used += span;
    lastSection = section;
  }
  flush(false);
  void lastSection;
  function mk(id: string, span: number, f: Form | null): Placed {
    const px = Math.floor((span / 12) * (W + g.column) - g.column);
    const form: Form = f ?? { fit: "whole", height: 0, minWidth: 0, hidden: 0, said: "", gestures: [], contribution: { salience: 0, ink: 0, read: 0, chunks: 0 } };
    return { id, row: Math.max(0, rowsOut.length - 1), col: 0, span, px, fit: form.fit, height: form.height, y, form, contribution: form.contribution, reason: "" };
  }
  // (a silent panel draws nothing: give it the row before it, as the grid does)
  const desc: LayoutDescription = { band, width: page.width, fold: page.fold, order: w.order.filter((id) => placed[id]), rows: rowsOut, placed, links: links.filter((l) => placed[l.writer]).map((l) => ({ ...l, readers: l.readers.filter((r) => placed[r]) })).filter((l) => l.readers.length), gap: g,
    height: y + (yamlFolded.length ? g.group + 40 : 0), folded: yamlFolded, dropped: [], added: [] };
  const e = evaluate(desc, ctx, terms);
  let reader: Layout["reader"];
  try { reader = explain(desc, ctx, scoring); } catch { reader = undefined; }
  return { ...desc, terms: e.values, said: e.said, total: e.total, satisfied: satisfies(e.values, terms), log: [], search: { evaluated: 1, work: 0, ms: 0, winner: "anytime", exact: "too big", ended: "converged" }, ...(reader ? { reader } : {}) };
}


/** For tests: the row breaker alone over a fixed order and no filters, keeping `k` partial pages at each break (k
 *  unbounded: every row break, an exhaustive search), the complete pages' row-wise costs, the best first. */
export function breakRows(page: Page, order: string[], k: number): number[] {
  const band = bandOf(page.width);
  const byId = new Map(page.panels.map((p) => [p.id, p]));
  const ctx: TermContext = { page, all: page.panels, byId, writable: new Set(), importance: new Map(page.panels.map((p) => [p.id, p.importance])),
    totalImportance: page.panels.reduce((a, p) => a + p.importance, 0) || 1 };
  return new Rows(page, band, byId, TERMS, k).lay(order.map((id) => [id]), [], ctx).map((x) => x.cost);
}
