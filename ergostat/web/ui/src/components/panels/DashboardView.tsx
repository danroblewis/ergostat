import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { sayFirst } from "../../lib/says";
import type { Panel, Result } from "../../lib/query";
import { factsOf, modelText } from "../../lib/layout/facts";
import { registerFacts } from "../../lib/layout/elements/registry";
import { bandOf, critic, narrowed, remember, solve, splitPipes, type Written, type Band, type Layout, type Remembered } from "../../lib/layout/solve";
import { fetchLayoutMemory, layoutSeen, type LayoutMemory } from "../../lib/layout/memory";
import { scoringSetting, type ScoringMode } from "../../lib/layout/registry";
import type { Page, PanelFacts } from "../../lib/layout/description";
import { DashboardScope, RowScope, useScope, varsFor, type ScopeSteps, type Variables } from "../../state/variables";
import { usePanelResults } from "../charts/QueryPanel";
import sliceView from "../../lib/designs/slice-view.json";
import { expand, usePresets } from "../../lib/presets";
import { isRow } from "./normalize";
import { isRepeat, PanelBox, useCopies, useCopiesAnswered } from "./PanelBox";
import type { PanelDef } from "./types";
import { drawingPart, partsOf } from "../../lib/layout/split";
import { diffOf, logTrace, type SolveTrace } from "../../lib/layout/trace";
// (the explain view: an inspection tool like devtools, drawn over the page, never a panel: src/inspect)
import { explaining as explainingNow, useExplain } from "../../inspect/explain";
import { env, solverBackend } from "../../lib/env";
import { LayoutExplain } from "../../inspect/LayoutExplain";
import { firstScreenOf } from "../../lib/layout/readers/viewport";
import type { DrawnSize } from "../diagram/drawnSize";

/* A dashboard's panels on the page's grid, each asking for its own answer: what any page made of panels draws.
   ``tools`` puts a page's own buttons in a panel's head (the editor's).

   Its rows (normalize.ts: a row's mark, then its panels, each `inRow` its id): a row is its title, a heading in the
   textbook look (17/600, a hairline above, a small fold marker: no box, no fill), over its panels on a grid of their
   own. Its title folds and unfolds it, each viewer's fold remembered in their browser (localStorage, in try/catch: a
   convenience, never needed), else its `collapsed:`. A repeated row (`repeat: $VARIABLE` or `{by: QUERY}`) is drawn
   once per copy (PanelBox's `useCopies`, the binding a repeated panel has): each copy's panels in its scope (`$row`, its
   row's columns or the variable's value), its title a template of them (`row: "Goal: {name}"`, lib/says.ts). While
   editing (``row``) a repeated row is drawn once, as its source, and its fold is its `collapsed:`, saved. */

/** What the editor puts in a row's heading while editing: its handle, its title's field, its own buttons. */
export interface RowEditing {
  head: (mark: PanelDef, members: PanelDef[]) => ReactNode;
  /** a fold while editing is its `collapsed:` (saved) */
  fold: (id: string) => void;
}

type Section = { mark: PanelDef | null; panels: PanelDef[] };

/** The list cut where each row begins: the panels before a row, each row with its own, the panels after it. */
export function sections(panels: PanelDef[]): Section[] {
  const out: Section[] = [];
  for (const d of panels) {
    const last = out[out.length - 1];
    if (isRow(d)) out.push({ mark: d, panels: [] });
    else if (d.inRow && last?.mark?.id === d.inRow) last.panels.push(d);
    else if (last && !last.mark) last.panels.push(d);
    else out.push({ mark: null, panels: [d] });
  }
  return out;
}

/** The page's query (panels/kinds/pageQuery.tsx), every default dashboard's first panel. */
const isQuery = (d: PanelDef | undefined): boolean => !!d && (d.panel ?? d.kind) === "page-query";
/** A page's head: a Datasheet drawn with `crumbs:` (its name, its breadcrumbs). */
const isHead = (d: PanelDef | undefined): boolean =>
  !!d && ["datasheet", "document"].includes(String(d.panel ?? d.kind)) && !!(d.draw as Record<string, unknown> | undefined)?.crumbs;

export function DashboardView({ panels, every, refreshKey, tools, row, lead }: {
  panels: PanelDef[]; every?: number | null; refreshKey?: unknown; tools?: (def: PanelDef, i: number) => ReactNode;
  /** editing: what a row's heading holds, and its fold */
  row?: RowEditing;
  /** drawn across the grid under the page's head (its first panel, a Document with `crumbs:`), else above every panel:
   *  the dashboard's variables */
  lead?: ReactNode;
}) {
  const box = (def: PanelDef) => <PanelBox key={def.id || panels.indexOf(def)} def={def} every={every} refreshKey={refreshKey}
    tools={tools?.(def, panels.indexOf(def))} />;
  const leadCell = lead ? <div key="dash-lead" className="dash-lead">{lead}</div> : null;
  // (the variables go under the page's query and its head: the panels the page begins with, before the first row)
  const first = isQuery(panels[0]) ? 1 : 0;
  const before = first + (isHead(panels[first]) ? 1 : 0);
  const top = sections(panels)[0];
  const leadIn = !!leadCell && before > 0 && !!top && !top.mark && before <= top.panels.length;
  const grid = (ps: PanelDef[]) => (
    <div className="panel-grid">
      {leadIn && ps[0] === panels[0] ? [...ps.slice(0, before).map(box), leadCell, ...ps.slice(before).map(box)] : ps.map(box)}
    </div>
  );
  const above = leadCell && !leadIn ? leadCell : null;
  const parts = sections(panels);
  if (parts.length === 1 && !parts[0].mark) return <>{above}{grid(parts[0].panels)}</>;
  return (
    <div className="dash-sections">
      {above}
      {parts.map((s, i) => (s.mark
        ? <RowOf key={s.mark.id || i} mark={s.mark} members={s.panels} grid={grid} row={row} every={every} refreshKey={refreshKey} />
        : <div key={`top-${i}`}>{grid(s.panels)}</div>))}
    </div>
  );
}

/** A row: drawn once, or once per copy of its repeat (never while editing). */
function RowOf({ mark, members, grid, row, every, refreshKey }: {
  mark: PanelDef; members: PanelDef[]; grid: (ps: PanelDef[]) => ReactNode; row?: RowEditing;
  every?: number | null; refreshKey?: unknown;
}) {
  if (!row && isRepeat(mark.repeat)) return <Copies mark={mark} members={members} grid={grid} every={every} refreshKey={refreshKey} />;
  if (row && isRepeat(mark.repeat)) return <Source mark={mark} members={members} grid={grid} row={row} every={every} refreshKey={refreshKey} />;
  return <RowBlock mark={mark} members={members} grid={grid} row={row} title={titled(mark.title, {})} copy="" />;
}

/** A repeated row while editing: drawn once, its panels in its first copy's scope (so they answer as they will). */
function Source({ mark, members, grid, row, every, refreshKey }: {
  mark: PanelDef; members: PanelDef[]; grid: (ps: PanelDef[]) => ReactNode; row: RowEditing; every?: number | null; refreshKey?: unknown;
}) {
  const first = useCopies(mark.repeat, { every, refreshKey })[0];
  const block = <RowBlock mark={mark} members={members} grid={grid} row={row} title={titled(mark.title, {})} copy="" />;
  return first ? <RowScope row={first.row} words={first.words}>{block}</RowScope> : block;
}

function Copies({ mark, members, grid, every, refreshKey }: {
  mark: PanelDef; members: PanelDef[]; grid: (ps: PanelDef[]) => ReactNode; every?: number | null; refreshKey?: unknown;
}) {
  const copies = useCopies(mark.repeat, { every, refreshKey });
  return (
    <>
      {copies.map((c) => (
        <RowScope key={c.row} row={c.row} words={c.words}>
          <RowBlock mark={mark} copy={c.row} grid={grid} title={titled(mark.title, { name: c.title, ...c.words, row: c.row })}
            members={members.map((d) => ({ ...d, id: `${d.id || "panel"}:${c.row}` }))} />
        </RowScope>
      ))}
    </>
  );
}

/** A row's title: its template filled from its copy's words, else as written. */
const titled = (t: unknown, words: Record<string, string>): string => {
  const s = typeof t === "string" ? t : "";
  return sayFirst([s], words) ?? s;
};

const FOLDS = "ergostat.row-folds";

function readFolds(): Record<string, boolean> {
  try {
    const v = JSON.parse(localStorage.getItem(FOLDS) || "{}");
    return v && typeof v === "object" ? v : {};
  } catch {
    return {};
  }
}

/** Whether a row is folded for this viewer (`key`: its page, its row and its copy), else its `collapsed:`; and the
 *  fold, remembered. */
function useFold(key: string, first: boolean): [boolean, () => void] {
  const [held, setHeld] = useState<{ key: string; shut: boolean }>(() => ({ key, shut: readFolds()[key] ?? first }));
  const shut = held.key === key ? held.shut : (readFolds()[key] ?? first);    // (its key changed: that fold's, afresh)
  const flip = () => {
    try {
      const all = readFolds();
      all[key] = !shut;
      localStorage.setItem(FOLDS, JSON.stringify(all));
    } catch { /* (a private window: the fold is this page's alone) */ }
    setHeld({ key, shut: !shut });
  };
  return [shut, flip];
}

function RowBlock({ mark, members, grid, row, title, copy }: {
  mark: PanelDef; members: PanelDef[]; grid: (ps: PanelDef[]) => ReactNode; row?: RowEditing; title: string; copy: string;
}) {
  const { pathname } = useLocation();
  const { chosen } = useScope();
  // (`collapsed: $VARIABLE`: folded while the address chooses it, a list filtered to a state; a fold of each remembered)
  const byVar = typeof mark.collapsed === "string" && mark.collapsed.startsWith("$") ? mark.collapsed.slice(1) : null;
  const first = byVar ? chosen(byVar) != null : !!mark.collapsed;
  const [viewerShut, flip] = useFold(`${pathname}|${mark.id}|${mark.title}|${copy}${byVar ? `|${first ? "chosen" : "not"}` : ""}`,
    first);
  const shut = row ? (byVar ? first : !!mark.collapsed) : viewerShut;
  const toggle = () => (row ? row.fold(mark.id!) : flip());
  const n = members.length;
  return (
    <section className={`dash-row${shut ? " is-folded" : ""}`} data-row={mark.id} data-copy={copy || undefined}
      aria-label={title}>
      <div className="dash-row-head">
        <button type="button" className="dash-row-fold" aria-expanded={!shut} onClick={toggle}
          title={shut ? "Unfold this row" : "Fold this row"}>
          <span className="dash-row-mark" aria-hidden="true">{shut ? "▸" : "▾"}</span>
          {!row && <h2 className="dash-row-title">{title}</h2>}
          {row && <span className="sr-only">{shut ? "Unfold" : "Fold"} {title}</span>}
        </button>
        {row?.head(mark, members)}
        {shut && <span className="muted small dash-row-count">{n} {n === 1 ? "panel" : "panels"}</span>}
        {row && isRepeat(mark.repeat) && <span className="muted small">repeated (drawn here as its first copy): one a {typeof mark.repeat === "string"
          ? `value of ${mark.repeat}` : "row of its query"}</span>}
      </div>
      {!shut && (n ? grid(members) : row ? <p className="muted small dash-row-empty">No panels in this row yet: drag one here.</p> : null)}
    </section>
  );
}

// ---------------------------------------------------------------------------------------------------------------
// Every page laid out by the solver (lib/layout/solve.ts; the owner, 2026-12-05: "the solver adds it by itself. this
// is just a layout engine"; 2026-12-06: "i think we should just always use the solver, we dont need a config anymore,
// not just dashboards or whatever": no page is laid out by hand, and the YAML's rows, sizes and order are preferences
// the solver weighs). A page is its base query: the solver chooses the content (which panels, from
// the base query's candidates and any the YAML gives as preferences) and the layout (order, rows, spans, forms,
// heights, the gaps, and which panel's selection narrows which). It runs in two steps so the first paint never waits
// for the search:
//   1. on the main thread, once the answers' shapes are known: the quick layout (budget 0: the layout this page was
//      last seen in, from the server's memory, laid out again for these answers; else the greedy order, no filters);
//   2. in a Web Worker: the whole search (a work budget, deterministic). Its result never moves the page being looked
//      at: it is remembered on the server for this page and band (lib/layout/memory.ts, ergostat.layout) with the
//      answers' bucketed shape, and kept for this session, so the next load (or a return to this band) draws it.

/** The work budget of the worker's search (row candidates scored): deterministic, no wall clock. */
export const WORKER_BUDGET = 1500000;

/** The experiment's "base query alone": no panel the YAML gives is drawn, only what the solver takes from the query. */
/** The proposed rules (terms.ts PROPOSED, the separable-links rule: docs/solver/proposals/scope-terms.md), for the
 *  owner's review: off unless this browser asks (`ergostat.layout-proposed` = 1, or the rules' ids, comma-separated). */
export function proposedRules(): boolean | string[] {
  try {
    const v = localStorage.getItem("ergostat.layout-proposed");
    if (!v || v === "0") return false;
    return v === "1" ? true : v.split(",").map((x) => x.trim()).filter(Boolean);
  } catch { return false; }
}

function bareMode(): boolean {
  return env("layoutBare") === "1";
}

/** The names a panel's gesture sets (`values: none`): the author's narrowings, which the solver chooses afresh. */
const setNamesOf = (variables?: Variables | null): string[] =>
  Object.entries(variables || {}).filter(([, v]) => !v || (v as { values?: unknown }).values === "none" || (v as { values?: unknown }).values == null).map(([n]) => n);

/** The panels as an unordered set of queries and components, their YAML's narrowings kept: a name a panel's gesture
 *  sets and other panels read is the author's, a preference the solver keeps (its writer before its readers, `fixed`)
 *  and adds its own filters beside, never over. (The prototype took those steps out for the solver to choose again;
 *  where it chose none, the panel asked another question: the goal page's "Its events" listed every event, "Its log"
 *  failed.) No height written for a spans panel: a size, which the solver chooses. */
function baseOf(panels: PanelDef[], variables?: Variables | null): { panels: PanelDef[]; variables: Variables } {
  return {
    panels: panels.map((d) => {
      if (isRow(d) || d.panel !== "spans" || !d.draw || !("height" in d.draw)) return d;
      const { height: _h, ...rest } = d.draw as Record<string, unknown>;
      return { ...d, draw: rest };
    }),
    variables: { ...(variables || {}) },
  };
}

/** The prototype's way (kept for comparison, unused): each query without the steps that read a name a panel sets. */
export function strippedOf(panels: PanelDef[], variables?: Variables | null): { panels: PanelDef[]; variables: Variables } {
  const names = setNamesOf(variables);
  const reads = (t: string) => names.some((n) => new RegExp(`\\$${n}\\b`).test(t));
  const out = panels.map((d) => {
    if (isRow(d)) return d;
    const x: PanelDef = { ...d };
    const t = modelText(d.query);
    if (t && reads(t)) x.query = { ...(d.query as object), model: splitPipes(t).filter((s, i) => i === 0 || !reads(s)).map((s) => s.trim()).join(" | ") };
    if (d.on) {
      const on = Object.fromEntries(Object.entries(d.on).filter(([, v]) => {
        const s = v && typeof v === "object" ? (v as { set?: unknown }).set : undefined;
        return !(s && (Array.isArray(s) ? s : [s]).some((n) => names.includes(String(n))));
      }));
      x.on = Object.keys(on).length ? on : undefined;
    }
    if (d.panel === "spans" && d.draw && "height" in d.draw) { const { height: _h, ...rest } = d.draw as Record<string, unknown>; x.draw = rest; }
    return x;
  });
  const kept = Object.fromEntries(Object.entries(variables || {}).filter(([n]) => !names.includes(n)));
  return { panels: out, variables: kept as Variables };
}

/** The page as its YAML lays it out, for the critic: its order, each span the CSS gives it at this viewport, the strips
 *  it draws, and the links it writes. */
function writtenOf(panels: PanelDef[], viewport: number): Written {
  const ps = panels.filter((d) => !isRow(d));
  const SPAN: Record<string, number> = { s: 4, m: 6, l: 8, full: 12 };
  const span = (d: PanelDef) => { const n = SPAN[String(d.size || "m")] ?? 6; return viewport <= 640 ? 12 : viewport <= 900 ? (n <= 6 ? 6 : 12) : n; };
  // (a name a query reads, in any of its sources: a model query's or the record's `$name`, SQL's `:name`)
  const textsOf = (q: unknown): string[] => (Array.isArray(q) ? q : [q]).flatMap((e) => (e && typeof e === "object"
    ? ["model", "sql", "promql", "events"].map((k) => (e as Record<string, unknown>)[k]).filter((x): x is string => typeof x === "string") : []));
  const word = /[A-Za-z0-9_-]/;
  const reads = (q: unknown, n: string) => textsOf(q).some((t) => ["$", ":"].some((p) => {
    for (let i = t.indexOf(p + n); i >= 0; i = t.indexOf(p + n, i + 1)) if (!word.test(t[i + 1 + n.length] ?? "")) return true;
    return false;
  }));
  const links: Written["links"] = [];
  for (const d of ps) for (const [k, v] of Object.entries(d.on || {})) {
    const set = v && typeof v === "object" ? (v as { set?: unknown }).set : undefined;
    if (!set) continue;
    const names = (Array.isArray(set) ? set : [set]).map(String);
    const readers = ps.filter((r) => r !== d && names.some((n) => reads(r.query, n))).map((r) => String(r.id));
    if (readers.length) links.push({ names, writer: String(d.id), gesture: k === "drag" ? "drag" : "click", readers });
  }
  const height = (d: PanelDef) => Number((d.draw as Record<string, unknown> | undefined)?.height);
  return { order: ps.map((d) => String(d.id)), span: Object.fromEntries(ps.map((d) => [String(d.id), span(d)])),
    strip: ps.filter((d) => d.panel === "spans" && height(d) > 0 && height(d) < 80).map((d) => String(d.id)), links };
}

/** Each panel's answer as it is at load, asked once (the solver reads its shape: rows, columns, values' counts). */
function Probe({ panels, onDone, wait = 12000 }: { panels: PanelDef[]; onDone: (m: Map<string, Result>) => void; wait?: number }) {
  const { bound } = useScope();
  const presets = usePresets();
  const asked = useMemo<Panel[]>(() => (presets ? panels.filter((d) => !isRow(d)).flatMap((d) => {
    const q = expand(d.query, presets).queries[0];
    if (!q || typeof q.text !== "string") return [];
    const vars = varsFor(q.text, q.source, bound);
    return [{ id: String(d.id), title: "", form: "component", options: {}, queries: [{ ...q, id: "q", ...(vars ? { vars } : {}) }] }];
  }) : []), [presets, JSON.stringify(panels.map((d) => [d.id, d.query])), JSON.stringify(bound)]); // eslint-disable-line react-hooks/exhaustive-deps
  const { byPanel, loading } = usePanelResults(asked, { every: null });
  const [late, setLate] = useState(false);
  useEffect(() => { const t = window.setTimeout(() => setLate(true), wait); return () => window.clearTimeout(t); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const sent = useRef(false);
  useEffect(() => {
    if (sent.current) return;
    const all = asked.length > 0 && asked.every((p) => (byPanel.get(p.id) || []).length > 0);
    if ((all && !loading) || late || (presets && !asked.length)) {
      sent.current = true;
      onDone(new Map(asked.map((p) => [p.id, (byPanel.get(p.id) || [])[0]]).filter((x): x is [string, Result] => !!x[1])));
    }
  }, [byPanel, loading, late, presets, asked.length]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}

/** A repeated row's panels probed in its copies' scopes (`$row` and its words bound), as the page will draw them:
 *  a panel of a repeated row asked without it says only that `$row` has no value. Every copy is drawn at the one size
 *  the row is given, so each panel's answer is the copy that needs the most room (its rows' words, wide and many), of its first MOST_PROBED copies. A repeat with no copy draws nothing: its panels' answers are
 *  empty. */
/** An answer the server had no time for (`error_kind: busy`, or its words say so): not an answer yet, asked again. */
const isBusy = (r: Result | undefined) => !!r && ((r as { error_kind?: string }).error_kind === "busy" || /\bbusy\b/.test(String(r.error || "")));
const MOST_PROBED = 6;
const MOST_WAITED = 30000;   // (ms: past this the row's panels are laid out with what has answered)
function RepeatProbe({ mark, members, onDone }: { mark: PanelDef; members: PanelDef[]; onDone: (m: Map<string, Result>) => void }) {
  const { copies, answered } = useCopiesAnswered(mark.repeat, { every: null });
  const [late, setLate] = useState(false);
  const lateRef = useRef(false);
  const sent = useRef(false);
  useEffect(() => {
    const t = window.setTimeout(() => { lateRef.current = true; setLate(true); }, 9000);
    const last = window.setTimeout(() => finish(), MOST_WAITED);     // (none answered by then: their answers unknown)
    return () => { window.clearTimeout(t); window.clearTimeout(last); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const got = useRef<Map<number, Map<string, Result>>>(new Map());
  const probed = copies.slice(0, MOST_PROBED);
  const first = copies[0];
  const finish = () => {
    if (sent.current) return;
    sent.current = true;
    onDone(new Map(members.flatMap((d): [string, Result][] => {      // (a panel no copy has answered yet is unknown, not empty)
      const id = String(d.id);
      const rs = [...got.current.values()].map((m) => m.get(id)).filter((r): r is Result => !!r && !isBusy(r));
      return rs.length ? [[id, rs.reduce((a, b) => (roomOf(b) > roomOf(a) ? b : a))]] : [];
    })));
  };
  useEffect(() => {
    if (sent.current || !late) return;
    // (no copy: its panels draw nothing, said only once the copies' query has answered none; not answered yet: unknown)
    if (!first) { if (answered) { sent.current = true; onDone(new Map(members.map((d) => [String(d.id), { columns: [], rows: [] } as unknown as Result]))); } return; }
    if (got.current.size) finish();
  }, [first, late, answered]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!first) return null;
  return <>{probed.map((c, i) => (
    <RowScope key={i} row={c.row} words={c.words}><Probe panels={members} wait={MOST_WAITED} onDone={(m) => {
      if (!m.size) return;                                            // (nothing answered: left to the row's own wait)
      got.current.set(i, m);
      if (got.current.size >= probed.length || lateRef.current) finish();   // (late: the copies probed so far)
    }} /></RowScope>))}</>;
}

/** The room an answer needs drawn as a table: the widest of its rows' words summed over its columns (a cell's words
 *  at most 120 characters), times its rows (at most 50). */
function roomOf(r: Result | undefined): number {
  if (!r || r.error || !Array.isArray(r.columns) || !Array.isArray(r.rows)) return -1;
  const said = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v) && "text" in (v as object) ? String((v as { text?: unknown }).text ?? "") : String(v ?? ""));
  const rows = r.rows.slice(0, 50) as unknown[][];
  const w = r.columns.reduce((a, c, i) => a + Math.min(120, Math.max(String(c.name).length, ...rows.map((x) => said(x?.[i]).length))), 0);
  return w * Math.max(1, Math.min(r.rows.length, 50));
}

/** The panels of the page's repeated rows, by row. */
function repeatedOf(panels: PanelDef[]): { mark: PanelDef; members: PanelDef[] }[] {
  return panels.filter((d) => isRow(d) && isRepeat(d.repeat)).map((mark) => ({ mark, members: panels.filter((d) => !isRow(d) && d.inRow === mark.id) }))
    .filter((r) => r.members.length);
}

declare global { interface Window { __ergostatLayout?: Record<string, unknown> } }

const SLICE_DRAWN = sliceView.sections as Record<string, { panel: string; fit?: boolean; draw?: Record<string, unknown> }>;
const SECTION_WORDS: Record<string, string> = { dynamics: "Dynamics", control: "Control", process: "Process", parts: "Parts",
  items: "Items", readings: "Readings", events: "Events", runs: "Runs" };

/** The query's first step: the slice a perspective or a list is taken of (`$slice | progress`: `$slice`). */
const firstStep = (q: string) => splitPipes(q)[0].trim();

/** What the page asks for its candidates: its base query's plan (a bare slice's sections, story 11), and, when the base
 *  query ends in rows rather than a slice, its first step's plan too (the slice those rows are of). Without a base
 *  query: the plan of `$slice` with the words a given panel that reads it sends (none: no candidates). */
function planAsks(panels: PanelDef[], base?: string): PanelDef[] {
  if (base) {
    const out = [{ panel: "table", id: "solver-plan", query: { model: base, bare: "plan" } } as PanelDef];
    if (splitPipes(base).length > 1) out.push({ panel: "table", id: "solver-plan-0", query: { model: firstStep(base), bare: "plan" } } as PanelDef);
    return out;
  }
  const one = panels.find((d) => !isRow(d) && /^\s*\$slice\b/.test(modelText(d.query) || ""));
  if (!one) return [];
  const q = (Array.isArray(one.query) ? one.query[0] : one.query) as Record<string, unknown>;
  return [{ panel: "table", id: "solver-plan", query: { ...q, model: "$slice", bare: "plan" } } as PanelDef];
}

type PlanSection = { section: string; query: string; ask: string; materialization?: string };
/** A question the base query's kind offers (modelquery/candidates.py): its query, component and options, the line it
 *  answers, the purposes it serves, and the names it sets by a gesture (`on`, `sets`) or reads (`reads`). */
type Offered = { id: string; says: string; query: string; panel: string; draw?: Record<string, unknown>; purpose?: string[];
  head?: boolean; quiet?: boolean; none_is_answer?: boolean; fit?: boolean; on?: PanelDef["on"]; sets?: Record<string, string>; reads?: string[]; importance?: number; lead?: boolean;
  /** the scope graph's (candidates.py `scoped`): the part it is about, and the question it is a scoped version of */
  scope?: { id: string; view: string; elements: string[]; parts: string[] }; question?: string };
type Plan = { sections: PlanSection[]; candidates: Offered[]; kind?: string };
const planOf = (r?: Result): Plan | null => ((r as { plan?: boolean } | undefined)?.plan
  ? { sections: (r as unknown as Plan).sections || [], candidates: (r as unknown as Plan).candidates || [], kind: (r as unknown as Plan).kind } : null);
const sectionsOf = (r?: Result): PlanSection[] | null => planOf(r)?.sections ?? null;
/** The purposes each of the bare slice's sections serves (a PLACEHOLDER, as the questions' own: candidates.py): a
 *  drawing and the parts are how it is built and how it is now; its items, readings, events and runs how it is now. */
const SECTION_PURPOSE: Record<string, string[]> = { dynamics: ["now", "structure"], control: ["now", "structure"],
  process: ["now", "structure"], parts: ["structure"], items: ["now"], readings: ["now"], events: ["now"], runs: ["now"] };
const serves = (purposes: string[] | undefined, purpose?: string) => !purpose || !purposes || purposes.includes(purpose);

/** The candidates the page's query offers: each section of its plan, drawn as the slice view draws that section
 *  (lib/designs/slice-view.json), its query the engine's; when the base query ends in rows, the base query itself as a
 *  table, then its slice's sections. Each says the question it answers (`solverView`), which the coverage term reads. */
/** What a query asks, for telling two panels of one question apart: its steps after its first (the slice it starts from,
 *  however written), without the steps that only choose columns, order or cut (show, sort, first, say). */
export const askedOf = (t: string) => splitPipes(t.replace(/\s+/g, " ").trim()).slice(1).map((x) => x.trim())
  .filter((x) => x && !/^(show|sort|first|say)\b/.test(x)).join(" | ");

function candidatesOf(first: Map<string, Result>, base: string | undefined, words: Record<string, unknown>, purpose?: string, given: PanelDef[] = []): PanelDef[] {
  const out: PanelDef[] = [];
  const whole = planOf(first.get("solver-plan"));
  // (a question the page's own panels already ask is not offered again)
  const asked = new Set(given.filter((d) => !isRow(d)).flatMap((d) => (Array.isArray(d.query) ? d.query : [d.query])
    .map((q) => askedOf(modelText(q as PanelDef["query"]) || "")).filter(Boolean)));
  // (the questions of the base query's kind first: candidates.py, each its own question; a perspective's rows have
  // only these, never its slice's sections)
  for (const c of whole?.candidates || []) {
    if (!serves(c.purpose, purpose) || asked.has(askedOf(c.query))) continue;
    // (a scoped question counts as the question it is a version of: a drawing as its view, the rest as the whole's)
    const view = c.scope ? (["dynamics", "control", "process"].includes(String(c.question)) ? String(c.question) : `${whole?.kind || "q"}:${c.question || c.id}`) : `${whole?.kind || "q"}:${c.id}`;
    out.push({ panel: c.panel, id: `q-${c.id}`, title: c.says, size: "full", solverView: view, ...(c.scope ? { solverScope: c.scope } : {}),
      ...(c.fit ? { fit: true } : {}), ...(c.quiet ? { quiet: true } : {}),
      ...(c.none_is_answer ? { none_is_answer: true } : {}), ...(c.draw && Object.keys(c.draw).length ? { draw: c.draw } : {}),
      ...(c.on ? { on: c.on } : {}), ...(c.sets ? { solverSets: c.sets } : {}), ...(c.reads ? { solverReads: c.reads } : {}),
      ...(typeof c.importance === "number" ? { solverImportance: c.importance } : {}), ...(c.lead ? { solverLead: true } : {}),
      query: { ...words, model: c.query } } as PanelDef);
  }
  if (whole && whole.kind && ["since", "progress", "forecast", "focus"].includes(whole.kind)) return out;
  const plan = whole?.sections ?? null;
  let sections = plan;
  if (!plan && base) {
    out.push({ panel: "table", id: "cand-base", title: "The page's query", size: "full", solverView: "base",
      query: { ...words, model: `${base} | as table` } } as PanelDef);
    sections = sectionsOf(first.get("solver-plan-0"));
  }
  const seen = new Map<string, number>();
  for (const sct of sections || []) {
    if (!serves(SECTION_PURPOSE[sct.section], purpose)) continue;
    const n = seen.get(sct.section) || 0;
    seen.set(sct.section, n + 1);
    if (n >= 2) continue;                                   // (two of a kind at most: the items of two materializations)
    const d = SLICE_DRAWN[sct.section] || { panel: "table" };
    out.push({ panel: d.panel, id: `cand-${sct.section}${n ? `-${n + 1}` : ""}`, title: `${SECTION_WORDS[sct.section] || sct.section}${sct.materialization ? `: ${sct.materialization}` : ""}`,
      size: "full", solverView: sct.section, ...(d.fit ? { fit: true } : {}), ...(d.draw ? { draw: d.draw } : {}),
      query: { ...words, model: sct.query.replace(/\s*\n\s*/g, " "), bare: sct.ask } } as PanelDef);
  }
  return out;
}

/** The scope a drawn part is (the answer's segment with the same nodes, modelquery/scopes.py `drawing_items`), with the
 *  elements the segment draws; none when the answer says no segments. */
function segmentScope(a: Result, nodes: string[]): { id: string; view: string; elements: string[]; parts: string[] } | null {
  const r = a as unknown as { segments?: { nodes: string[]; elements?: string[]; scope?: string | null }[]; scope_graph?: { scopes?: { scope: string; view: string; ids: string[]; parts: string[] }[] } };
  if (!Array.isArray(r.segments)) return null;
  const mine = new Set(nodes);
  const seg = [...r.segments].sort((x, y) => y.nodes.filter((n) => mine.has(n)).length - x.nodes.filter((n) => mine.has(n)).length)[0];
  const s = seg?.scope ? (r.scope_graph?.scopes || []).find((x) => x.scope === seg.scope) : undefined;
  // (its elements are what it draws: two cuts of one scope, a drawing without its information links, are not the same)
  return s ? { id: s.scope, view: s.view, elements: seg.elements?.length ? seg.elements : s.ids, parts: s.parts } : null;
}

/** An answer's shape in buckets (what the forms read, never its values): the cache's key with the page and band. */
function bucketsOf(facts: PanelFacts[]): string {
  const b = (n: number) => (n <= 0 ? 0 : Math.ceil(Math.log2(n + 1)));
  return facts.map((f) => [f.id, b(f.rows), f.columns, b(f.series), f.lanes, b(f.tiles), f.empty ? 1 : 0, f.silent ? 1 : 0, f.head ? 1 : 0,
    b(Math.round((f.stats?.drawn_w ?? 0) / 50)),
    f.emits.map((e) => e.dim).join("+"), f.accepts.map((a) => a.dim).join("+")].join(":")).sort().join("|");
}

/** A small stable hash (FNV-1a), for the bucket key kept beside a remembered placement. */
function hash(s: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  return h.toString(36);
}

/** The solver's version: a layout remembered by another version is searched again (its terms may differ). */
const LAYOUT_VERSION_SEARCH = "solver-v5.18";
/** The solver's version, and its backend when it is not the search (a layout one remembered is not the other's). */
const layoutVersion = () => `${LAYOUT_VERSION_SEARCH}${solverBackend() ? `+${solverBackend()}` : ""}`;

/** The worker the whole search runs in: one a session, warm (its start-up is never paid per render). */
let WORKER: Worker | null | undefined;
let ASKED = 0;
function worker(): Worker | null {
  if (WORKER !== undefined) return WORKER;
  try { WORKER = new Worker(new URL("../../lib/layout/solve.worker.ts", import.meta.url), { type: "module" }); }
  catch { WORKER = null; }
  return WORKER;
}
export function searchInWorker(page: Page, budget: number, scoring = scoringSetting(), why = false): Promise<{ layout: Layout; ms: number } | null> {
  const w = worker();
  if (!w) return Promise.resolve(null);
  const id = ++ASKED;
  return new Promise((resolve) => {
    const on = (e: MessageEvent) => {
      if (e.data?.id !== id) return;
      w.removeEventListener("message", on);
      if (e.data.error) console.warn(`ergostat layout: the worker's solve failed (${solverBackend() ?? "search"}): ${e.data.error}`);
      resolve(e.data.error ? null : { layout: e.data.layout, ms: e.data.ms });
    };
    w.addEventListener("message", on);
    w.postMessage({ id, page, opts: { budget, scoring, proposed: proposedRules(), ...(why ? { why: true } : {}), ...(solverBackend() ? { backend: solverBackend() } : {}) } });
  });
}

/** What the page draws a layout from: a solved one, or one remembered (lib/layout/memory.ts) drawn again before its
 *  answers come. */
type Drawable = Pick<Layout, "band" | "order" | "links" | "folded" | "gap"> & {
  placed: Record<string, { span: number; fit: string; form: { heightClass?: string }; reason?: string; section?: string | null }>; cands?: PanelDef[] };

/** A remembered layout as one to draw, when it can be drawn as it was: its links whole, and every panel it placed
 *  still the page's (a given one) or remembered with it (a candidate). */
function drawable(r: Remembered | null, given: PanelDef[], asked: string[]): Drawable | null {
  if (!r || !r.full || !r.gap || !r.band) return null;
  // (laid out for the panels the page gives now, no more and no fewer: a panel added since (the editor's), or taken
  // away, is a new page, solved afresh; a layout remembered before this was said is taken for none of them)
  if (!r.given || r.given.length !== asked.length || !asked.every((id) => r.given!.includes(id))) return null;
  const cands = (r.cands || []) as PanelDef[];
  const ids = new Set([...given, ...cands].map((d) => String(d.id)));
  if (!r.order.every((id) => ids.has(id))) return null;
  const placed: Drawable["placed"] = {};
  for (const id of r.order) if (r.span[id] != null) placed[id] = { span: r.span[id], fit: r.fit[id], form: { heightClass: r.height?.[id] }, section: r.section?.[id] ?? null };
  return { band: r.band, order: r.order.filter((id) => placed[id]), links: r.full, folded: r.folded || [], gap: r.gap, placed, cands };
}

/** The candidates a layout draws or folds: remembered with it, so it can be drawn again before the plan is asked. */
const candsIn = (l: Layout, cands: PanelDef[]) => cands.filter((d) => l.placed[String(d.id)] || l.folded.includes(String(d.id)));

/** A remembered layout's scoring mode: none written for the default, so what pages remember today stays theirs. */
const scoringMark = (m: ScoringMode): { scoring?: ScoringMode } => (m === "weighted" ? {} : { scoring: m });
const sameScoring = (r: unknown, m: ScoringMode) => ((r as { scoring?: string } | null | undefined)?.scoring ?? "weighted") === m;

/** This session's searched layouts, by page × band × the answers' buckets. */
const SEARCHED = new Map<string, Layout>();

export function SolvedDashboard({ panels, variables, scope, read: read0, every, refreshKey, tools, lead, base: base0, purpose, memo, top = 1 }: {
  panels: PanelDef[]; variables?: Variables | null; every?: number | null; refreshKey?: unknown; tools?: (def: PanelDef) => ReactNode;
  /** the page's scope: its named narrowing steps its panels' queries continue */
  scope?: ScopeSteps | null;
  /** the variables the page's own panels read (a choice of one is a step Back undoes), beside those its links set */
  read?: string[];
  /** the dashboard's top row (its variables), drawn in the solved page's scope */
  lead?: ReactNode;
  /** the page's base query, a query entry (`{model, ...its words}`): what the page is (its candidates come from it) */
  base?: Record<string, unknown>;
  /** what the page is for: the solver offers the questions that serve it (none: all its base query's kind has) */
  purpose?: string;
  /** the key its layout is remembered by on the server (none: its address's): a dashboard drawn within another page
   *  (a part's detail in the side panel, the Query page's answer) has its own */
  memo?: string;
  /** the heading level that heads it: 1 on a page, 2 in the side panel (the page beside it has the h1) */
  top?: number;
}) {
  const { pathname } = useLocation();
  // (\$slice: the page's address, as the page binds it for its own panels: EditableDashboard's `bound`)
  const baseEntry = useMemo(() => {
    if (!base0 || typeof base0.model !== "string") return base0;
    const out: Record<string, unknown> = { ...base0 };
    if (/\$slice\b/.test(base0.model) && out.slice == null) out.slice = pathname;
    // (its other words, as the page's own panels send them: an agent page's $agent)
    for (const m of base0.model.matchAll(/\$([A-Za-z_][A-Za-z0-9_-]*)/g)) {
      if (out[m[1]] != null) continue;
      for (const d of panels) {
        const q = (Array.isArray(d.query) ? d.query[0] : d.query) as Record<string, unknown> | undefined;
        if (q && q[m[1]] != null) { out[m[1]] = q[m[1]]; break; }
      }
    }
    return out;
  }, [JSON.stringify(base0), pathname, panels]); // eslint-disable-line react-hooks/exhaustive-deps
  const baseQuery = typeof baseEntry?.model === "string" ? baseEntry.model : undefined;
  const bare = bareMode();
  // (the experiment's base-query-alone page is remembered apart from the page with its YAML's panels)
  // (a page's key: its address, the last part of a page of one thing (an item, a goal, an agent) a wildcard)
  const pageKey = (memo ?? (pathname.split("/").filter(Boolean).length >= 2 ? pathname.replace(/\/[^/]+$/, "/*") : pathname)) + (bare ? "#bare" : "");
  const base = useMemo(() => {
    const b = baseOf(panels, variables);
    // (base query alone: no panel the YAML gives, only the pinned ones: the page's query bar, when it has one)
    return bare ? { ...b, panels: b.panels.filter((d) => !isRow(d) && PINNED.has(String(d.panel ?? d.kind))), planFrom: b.panels } : { ...b, planFrom: b.panels };
  }, [JSON.stringify(panels), JSON.stringify(variables || {}), bare]); // eslint-disable-line react-hooks/exhaustive-deps
  // (the panels the page gives, each by its id and what it asks and draws: a layout remembered for others is not this
  // page's: the Query page's one panel asks a new query under the same id)
  const askedIds = useMemo(() => base.panels.filter((d) => !isRow(d))
    // (what it asks is its query's text, never the words the page binds into it: a choice in the address is the same
    // page)
    .map((d) => `${d.id}#${hash(JSON.stringify([d.panel ?? d.kind, (Array.isArray(d.query) ? d.query : [d.query]).map((q) => (q && typeof q === "object"
      ? ["model", "sql", "promql", "events", "preset"].map((k) => (q as Record<string, unknown>)[k] ?? null) : q ?? null))]))}`).sort(), [base]);
  const [firstBase, setFirst] = useState<Map<string, Result> | null>(null);
  // (the plan (what the page is for, its candidates) asked on its own: a fact every other is read with, never held
  // behind the slowest panel's answer)
  const [baseParts, setBaseParts] = useState<{ base?: Map<string, Result>; plan?: Map<string, Result> }>({});
  // (a repeated row's panels, probed in its first copy's scope: each row's answers, by its id)
  const repeated = useMemo(() => repeatedOf(base.panels), [base]);
  const [firstRep, setFirstRep] = useState<Record<string, Map<string, Result>>>({});
  const first = useMemo(() => (firstBase && repeated.every((r) => firstRep[String(r.mark.id)])
    ? new Map([...firstBase, ...repeated.flatMap((r) => [...firstRep[String(r.mark.id)]])]) : null), [firstBase, firstRep, repeated]);
  const repeatIds = new Set(repeated.flatMap((r) => r.members.map((d) => String(d.id))));
  const [answers, setAnswers] = useState<Map<string, Result> | null>(null);
  const [memory, setMemory] = useState<LayoutMemory | null | undefined>(undefined);
  const painted = useRef<Drawable | null>(null);
  // (a constraint solver's layout, when one is the backend: drawn as soon as it comes, not only remembered)
  const [live, setLive] = useState<{ key: string; layout: Layout } | null>(null);
  // (explain: the page the quick layout was solved from, solved again in the worker with its trace (lib/layout/trace.ts))
  const explaining = useExplain();
  const given = useRef<{ page: Page; scoring: ReturnType<typeof scoringSetting>; hand: Layout } | null>(null);
  const [trace, setTrace] = useState<SolveTrace | null>(null);
  useEffect(() => { let live = true; fetchLayoutMemory(pageKey).then((m) => { if (live) setMemory(m); }); return () => { live = false; }; }, [pageKey]);
  const asks = useMemo(() => planAsks(base.planFrom, baseQuery).map((d) => (baseEntry ? { ...d, query: { ...baseEntry, ...(d.query as object) } } : d)), [base, baseQuery]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (firstBase || !baseParts.base || (asks.length > 0 && !baseParts.plan)) return;
    setFirst(new Map([...baseParts.base, ...(baseParts.plan || [])]));
  }, [baseParts]); // eslint-disable-line react-hooks/exhaustive-deps
  const words = useMemo(() => {
    if (baseEntry) { const { model: _m, bare: _b, id: _i, ...rest } = baseEntry; return rest; }
    const one = base.planFrom.find((d) => !isRow(d) && /^\s*\$slice\b/.test(modelText(d.query) || ""));
    const q = (one && (Array.isArray(one.query) ? one.query[0] : one.query)) as Record<string, unknown> | undefined;
    if (!q) return {};
    const { model: _m, bare: _b, id: _i, ...rest } = q;
    return rest;
  }, [base]);
  const cands = useMemo(() => (first ? candidatesOf(first, baseQuery, words, purpose, base.panels) : []), [first]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (first && !cands.length) setAnswers(first); }, [first, cands.length]);
  const box = useRef<HTMLDivElement | null>(null);
  const [band, setBand] = useState<{ band: Band; width: number } | null>(null);
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((es) => {
      const w = Math.round(es[0]?.contentRect.width ?? 0);
      if (w <= 0) return;
      setBand((had) => { const b = bandOf(w, had?.band); return had && had.band === b ? had : { band: b, width: w }; });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  // (a drawing whose parts are not connected: each part a panel of its own, found by graph analysis (lib/layout/split.ts;
  // invariant 8); what is wired to nothing and says nothing (a cloud, a collector) left out and named under it)
  const parted = useMemo(() => {
    if (!answers) return null;
    const out = new Map(answers);
    const part = (d: PanelDef): PanelDef[] => {
      // (a diagram with its own controls draws whatever its address names: never cut into parts)
      if (isRow(d) || d.panel !== "diagram" || (d as { controls?: unknown }).controls) return [d];
      const a = answers.get(String(d.id));
      if (!a || a.error) return [d];
      const { parts, loose } = partsOf(a);
      if (parts.length >= 2 && parts.length <= 4) return parts.map((x, k) => {
        const id = `${d.id}~${k}`;
        out.set(id, drawingPart(a, k));
        const sc = segmentScope(a, x.nodes);
        // (what is left out is said once, under the first part)
        return { ...d, id, title: `${d.title || d.id}: ${x.label}`, ...(sc ? { solverScope: sc } : {}),
          draw: { ...(d.draw || {}), part: k, parts: parts.length, ...(k ? { loose: "quiet", legend: false } : {}) } } as PanelDef;
      });
      if (loose.length) { out.set(String(d.id), drawingPart(a)); return [{ ...d, draw: { ...(d.draw || {}), loose: "drop" } } as PanelDef]; }
      return [d];
    };
    return { panels: base.panels.flatMap(part), cands: cands.flatMap(part), answers: out };
  }, [answers]); // eslint-disable-line react-hooks/exhaustive-deps
  // each diagram's drawing laid out before the page is (components/diagram/drawnSize.ts): its size at full size, whole
  // and reduced, the solver's size facts for it in place of an estimate, so no diagram is given a box that cuts it or
  // shrinks its words under the floor (never waited on for more than a moment: then the estimate)
  const [measured, setMeasured] = useState<{ of: unknown; sizes: Map<string, DrawnSize> } | null>(null);
  useEffect(() => {
    if (!parted) return;
    const defs = [...parted.panels, ...parted.cands].filter((d) => !isRow(d) && d.panel === "diagram" && !(d as { controls?: unknown }).controls);
    if (!defs.length) { setMeasured({ of: parted, sizes: new Map() }); return; }
    let live = true;
    const sizes = new Map<string, DrawnSize>();
    const done = () => { if (live) setMeasured({ of: parted, sizes: new Map(sizes) }); };
    const late = window.setTimeout(done, 2500);
    import("../diagram/drawnSize").then(({ drawnSizeOf }) => Promise.all(defs.map((d) => drawnSizeOf(d as never, parted.answers.get(String(d.id)))
      .then((z) => { if (z) sizes.set(String(d.id), z); }).catch(() => undefined))))
      .catch(() => undefined)
      .finally(() => { window.clearTimeout(late); done(); });
    return () => { live = false; window.clearTimeout(late); };
  }, [parted]);
  // the facts and the quick layout: once per band (and per load), never on a selection, a hover or new data
  const solved = useMemo(() => {
    if (!answers || !parted || !band || memory === undefined || !measured) return null;     // (new answers: the sizes measured before, until theirs are)
    const { panels: P, cands: C, answers: A0 } = parted;
    // (a diagram's answer carries its drawing's measured size to its facts: lib/layout/facts.ts vocabOf)
    const A = new Map(A0);
    for (const [id, z] of measured.sizes) { const a = A.get(id); if (a) A.set(id, { ...a, drawn: z } as typeof a); }
    const groups = new Map<string, PanelDef>(P.filter(isRow).map((r) => [String(r.id), r]));
    const groupOf = (d: PanelDef) => { const g = d.inRow ? groups.get(d.inRow) : undefined; return { id: d.inRow ?? null, repeated: !!g && isRepeat(g.repeat), folded: !!g?.collapsed }; };
    // (what the page is for: its base query's kind, as the plan says it; an item's page is for its content)
    const purposeKind = planOf(first?.get("solver-plan"))?.kind;
    const facts = [...P.filter((d) => !isRow(d)).map((d, i) => factsOf(d as never, i, A.get(String(d.id)), groupOf(d), "given", top, purposeKind)),
      ...C.map((d, i) => factsOf(d as never, 1000 + i, A.get(String(d.id)), { id: null, repeated: false, folded: false }, "candidate", top, purposeKind))];
    registerFacts(facts);     // (the drawn page held to its prediction: lib/layout/elements/registry.ts)
    // (the first screen: the window's real height less where the page starts, the page opened at its top; no cap: a
    // tall screen shows more before any scroll; readers/viewport.ts)
    const fold = firstScreenOf(box.current);
    // (the scoring mode, registry.ts: "weighted" by default; "currency" and "validated" for experiments, kept apart in the cache;
    // a layout found with the proposed rules is another rule set's: remembered apart too)
    const scoring = scoringSetting();
    const proposed = proposedRules();
    // (the panels not answered yet: a layout solved without their answers is another page's, never kept as this one's)
    const unknown = [...P.filter((d) => !isRow(d) && d.query != null), ...C].filter((d) => !A.has(String(d.id)) || isBusy(A.get(String(d.id)))).map((d) => String(d.id)).sort();
    const key = hash(`${layoutVersion()}|${bucketsOf(facts)}${unknown.length ? `|unknown:${unknown.join(",")}` : ""}${scoring !== "weighted" ? `|${scoring}` : ""}${proposed ? `|${JSON.stringify(proposed)}` : ""}`);
    const cacheKey = `${pageKey}|${band.band}|${key}`;
    // (a layout remembered by another version of the solver is not this one's to keep near)
    // (nor one an experiment's scoring laid out: kept apart by its mode, so a page judged under "validated" is never
    // drawn from it in the default)
    const mine = (r: Remembered | null | undefined) => (r && (r as { v?: string }).v === layoutVersion() && sameScoring(r, scoring) ? r : null);
    const last = (SEARCHED.has(cacheKey) ? remember(SEARCHED.get(cacheKey)!) : null) ?? mine(memory?.[band.band]);
    const fixed = writtenOf([...P, ...C], 1280).links.map((l) => ({ writer: l.writer, names: l.names, readers: l.readers }));
    // (a panel the YAML narrows by a name it sets is narrowed by that alone: the solver adds no filter over it)
    const yamlRead = new Set(fixed.flatMap((f) => f.readers));
    // (a panel narrowed only by a range of time: empty over the whole window, it is empty over any part of it (more
    // filters never mean more content): its emptiness is a fact, not a wait)
    const TIME_NAMES = new Set(["from", "to"]);
    const byTimeOnly = new Set([...yamlRead].filter((id) => fixed.filter((f) => f.readers.includes(id)).every((f) => f.names.every((n) => TIME_NAMES.has(n)))));
    // (and its answer waits on that choice: empty before the choice is made says nothing of what it will show, so it
    // is not a panel with nothing to draw (the page is laid out once, the choice made after): its empty words say
    // what to choose)
    for (const f of facts) if (yamlRead.has(f.id)) { f.accepts = []; if (f.empty && !byTimeOnly.has(f.id)) { f.empty = false; f.waits = true; } }
    const page: Page = { panels: facts, width: band.width, fold, last, fixed };
    // (for the experiment: what it is given, before it is solved, so a page that fails can be solved again outside it)
    window.__ergostatLayout = Object.assign(window.__ergostatLayout || {}, { width: band.width, fixed,
      given: P.filter((d) => !isRow(d)).map((d) => ({ def: d, group: groupOf(d), answer: A.get(String(d.id)) })),
      candidates: C.map((d) => ({ def: d, answer: A.get(String(d.id)) })) });
    const t0 = performance.now();
    const layout = solve(page, { budget: 0, scoring, proposed });
    const quickMs = performance.now() - t0;
    // (a constraint solver as the backend solves every load: what it laid out before is not drawn again unsolved)
    const known = SEARCHED.has(cacheKey) || (!solverBackend() && (last as (Remembered & { key?: string }) | null)?.key === key);
    const written = writtenOf(panels, window.innerWidth);
    const hand = critic({ panels: facts, width: band.width, fold }, written, undefined, scoring);
    given.current = { page, scoring, hand };
    const info: Record<string, unknown> = { band: band.band, width: band.width, fold, layout, quickMs, known, cacheKey, facts, hand, written,
      probe: [...A].map(([k, r]) => [k, r.error || r.shape, (r.rows || []).length]),
      // (for the experiment: what it was given, so the solver can be run again outside the page)
      given: P.filter((d) => !isRow(d)).map((d) => ({ def: d, group: groupOf(d), answer: A.get(String(d.id)) })),
      candidates: C.map((d) => ({ def: d, answer: A.get(String(d.id)) })) };
    window.__ergostatLayout = Object.assign(window.__ergostatLayout || {}, info);
    const seenBy = window.__ergostatLayout;     // (the worker's result is told here, on the object the page shows)
    // the whole search, in the worker, unless this page, band and answers' shape were searched before: its result
    // remembered for the next load, never drawn over the page being looked at
    // (what is remembered is the solver's answer to these facts, never to the layout last seen: searched without it, so
    // a layout once solved from facts half answered is not kept by its own stability. A page drawn from the memory is
    // searched again too, once a load, and its memory replaced when the answer differs: the next load draws it)
    const fromMemory = known && !SEARCHED.has(cacheKey);
    if (!known || fromMemory) {
      const t1 = performance.now();
      searchInWorker({ ...page, last: null }, WORKER_BUDGET, scoring).then((got) => {
        if (!got) { seenBy.searched = "no worker"; return; }
        if (solverBackend()) setLive({ key: cacheKey, layout: got.layout });
        SEARCHED.set(cacheKey, got.layout);
        seenBy.searched = got.layout;
        seenBy.workerMs = got.ms;
        seenBy.roundTripMs = performance.now() - t1;
        if (!unknown.length) layoutSeen(pageKey, band.band, { ...remember(got.layout), given: askedIds, key, v: layoutVersion(), ...scoringMark(scoring), cands: candsIn(got.layout, [...C, ...P.filter((d) => String(d.id).includes("~"))]) } as Remembered);
      });
    } else {
      seenBy.searched = "known";
      if (solverBackend() && SEARCHED.has(cacheKey)) queueMicrotask(() => setLive({ key: cacheKey, layout: SEARCHED.get(cacheKey)! }));
      // (the layout drawn is the remembered one: kept as seen, written only if it changed)
      if (!painted.current && !unknown.length) layoutSeen(pageKey, band.band, { ...remember(layout), given: askedIds, key, v: layoutVersion(), ...scoringMark(scoring), cands: candsIn(layout, [...C, ...P.filter((d) => String(d.id).includes("~"))]) } as Remembered);
    }
    (layout as Layout & { key?: string }).key = cacheKey;
    return layout;
  }, [parted, measured, band?.band, memory]); // eslint-disable-line react-hooks/exhaustive-deps
  // the first paint of a page seen before: its remembered layout at once, while the answers are asked (never moved
  // on this load: the search's result for these answers is remembered for the next)
  // (a band crossed: the page is laid out for its new band, from what is remembered there or by the solver)
  if (painted.current && band && painted.current.band !== band.band) painted.current = null;
  // the explain view's trace: the layout drawn (the quick one, laid out from the one last seen here) solved again with
  // `why`, off the main thread; logged to the console and kept on window.__ergostatLayout.trace
  useEffect(() => {
    if (!explaining || !solved || !given.current) { if (!explaining) setTrace(null); return; }
    const g = given.current;
    let live = true;
    searchInWorker(g.page, 0, g.scoring, true).then((got) => {
      if (!live || !got?.layout.trace) return;
      const t: SolveTrace = { ...got.layout.trace, ...(baseQuery ? { base: { query: baseQuery, ...(purpose ? { purpose } : {}) } } : {}) };
      const L = got.layout;
      const as = (x: Layout) => ({ desc: x, values: x.terms, said: x.said, score: Math.round(x.total * 1000), total: x.total });
      t.hand = { total: g.hand.total, diff: diffOf(as(L), as(g.hand), g.scoring) };
      const d = painted.current;
      if (d) {
        const ds: string[] = [];
        if (d.order.join() !== L.order.join()) ds.push("the order");
        for (const id of L.order) if (d.placed[id] && L.placed[id] && d.placed[id].span !== L.placed[id].span) {
          ds.push(`${id} drawn at ${d.placed[id].span}/12, explained at ${L.placed[id].span}/12`);
          const pl = t.panels[id];
          if (pl) pl.note = [...pl.note, `drawn at ${d.placed[id].span}/12 as remembered here; explained as laid out now, at ${pl.span}/12`];
        }
        t.drawn = { from: "remembered", differs: ds };
      } else t.drawn = { from: "solved", differs: [] };
      window.__ergostatLayout = Object.assign(window.__ergostatLayout || {}, { trace: t });
      logTrace(t, pageKey);
      explainingNow(`the page solver's layout of ${Object.keys(t.panels).length} panels; hover a note, or "Why this layout"`);
      setTrace(t);
    });
    return () => { live = false; };
  }, [explaining, solved]); // eslint-disable-line react-hooks/exhaustive-deps
  const rememberedHere = memory?.[band?.band ?? "wide"];
  const remembered = !solverBackend() && band && memory && !painted.current && (rememberedHere as { v?: string } | null | undefined)?.v === layoutVersion()
    && sameScoring(rememberedHere, scoringSetting())
    ? drawable(rememberedHere ?? null, parted?.panels ?? base.panels, askedIds) : null;
  if (remembered && !painted.current) painted.current = remembered;
  // (a page of one thing remembers one layout for every thing of its kind: drawn at once, it is another thing's
  // answers' layout. Once this one's answers are known, a remembered layout that leaves off a panel this page has
  // something to show in gives way to the one solved for them: one move, never a panel with an answer hidden)
  if (painted.current && solved) {
    const kept = new Set([...painted.current.order, ...painted.current.folded]);
    if ([...solved.order, ...solved.folded].some((id) => !kept.has(id))) painted.current = null;
  }
  const shown = (solverBackend() && live && solved && live.key === (solved as Layout & { key?: string }).key && live.layout) || (painted.current ?? solved);
  if (!shown) {
    return (
      <div ref={box}><div className="dash-arrange" data-solving>
        <DashboardScope variables={base.variables} scope={scope}>
          {!firstBase && !baseParts.base && <Probe panels={base.panels.filter((d) => !repeatIds.has(String(d.id)))} onDone={(m) => setBaseParts((x) => ({ ...x, base: m }))} />}
          {!firstBase && !baseParts.plan && asks.length > 0 && <Probe panels={asks} onDone={(m) => setBaseParts((x) => ({ ...x, plan: m }))} />}
          {!first && repeated.map((r) => <RepeatProbe key={String(r.mark.id)} mark={r.mark} members={r.members}
            onDone={(m) => setFirstRep((had) => ({ ...had, [String(r.mark.id)]: m }))} />)}
          {first && cands.length > 0 && <Probe panels={cands} onDone={(m) => setAnswers(new Map([...first, ...m]))} />}
        </DashboardScope>
        <p className="muted small">Laying out…</p>
      </div></div>
    );
  }
  const probing = !solved && (
    <DashboardScope variables={base.variables} scope={scope}>
      {!firstBase && !baseParts.base && <Probe panels={base.panels.filter((d) => !repeatIds.has(String(d.id)))} onDone={(m) => setBaseParts((x) => ({ ...x, base: m }))} />}
      {!firstBase && !baseParts.plan && asks.length > 0 && <Probe panels={asks} onDone={(m) => setBaseParts((x) => ({ ...x, plan: m }))} />}
      {!first && repeated.map((r) => <RepeatProbe key={String(r.mark.id)} mark={r.mark} members={r.members}
        onDone={(m) => setFirstRep((had) => ({ ...had, [String(r.mark.id)]: m }))} />)}
      {first && cands.length > 0 && <Probe panels={cands} onDone={(m) => setAnswers(new Map([...first, ...m]))} />}
    </DashboardScope>);
  const P = parted?.panels ?? base.panels, C = parted?.cands ?? cands;
  const allCands = [...C, ...((shown as Drawable).cands || []).filter((d) => !C.some((c) => c.id === d.id))];
  // the chosen candidate drawn: its order (rows as groups, each with its own), each panel its span, form and height,
  // a range writer's strip its height, each link its writer's gesture and its readers' narrowing step
  const vars: Variables = { ...base.variables };
  // (a name a question's gesture sets, or a question reads, the page has not declared: declared here, chosen by
  // nothing until it is set; a reader drawn while its writer is the YAML's own panel, or folded, reads it unset, never
  // "$state has no value here")
  for (const d of allCands) for (const n of [...Object.keys((d as { solverSets?: Record<string, string> }).solverSets || {}),
    ...((d as { solverReads?: string[] }).solverReads || [])])
    if (!vars[n]) vars[n] = { values: "none", default: "none", title: n } as never;
  const extra = new Map<string, Partial<PanelDef>>();
  for (const l of shown.links) {
    for (const n of l.names) vars[n] = { values: "none", default: "none", title: l.dim === "time" ? n : (l.column || n) } as never;
    extra.set(l.writer, { ...(extra.get(l.writer) || {}), on: l.gesture === "drag" ? { drag: { set: l.names } } : { click: { set: l.names[0], from: l.column } } });
  }
  // (each panel the page gives as it is now: a click or a choice its page hands it, laid out where it was solved; a
  // change to which panels or what they ask is a new page, solved afresh: EditableDashboard keys it so)
  const asGiven = new Set<PanelDef>(base.panels);
  const now = new Map(baseOf(panels, variables).panels.map((d) => [String(d.id), d]));
  const byId = new Map([...P.map((d) => (asGiven.has(d) ? now.get(String(d.id)) ?? d : d)), ...allCands].map((d) => [String(d.id), d]));
  const onPage = new Set(shown.order);
  const readsName = (r: PanelDef, n: string) => new RegExp(`\\$${n}\\b`).test(modelText(r.query) || "");
  const drawn = (id: string): PanelDef => {
    let d = byId.get(id)!;
    // (a writer is never kept without a reader: a question's gesture that sets names none of the page's panels reads
    // is left off, its panel kept for the question it answers)
    const sets = Object.keys((d as { solverSets?: Record<string, string> }).solverSets || {});
    if (sets.length && d.on && ![...onPage].some((o) => o !== id && sets.some((n) => readsName(byId.get(o)!, n)))) d = { ...d, on: undefined };
    const p = shown.placed[id];
    let x: PanelDef = { ...d, size: `c${p?.span ?? 12}` as PanelDef["size"], ...(extra.get(id) || {}) };
    // (the component and options a constraint solver chose for it, among those the Bible allows its answer: drawn so)
    const comp = (shown as { components?: Record<string, { kind: string; draw?: Record<string, unknown> }> }).components?.[id];
    if (comp && comp.kind !== (x.panel ?? x.kind)) x = { ...x, panel: comp.kind, draw: { ...(x.draw || {}), ...(comp.draw || {}) } } as PanelDef;
    else if (comp?.draw) x = { ...x, draw: { ...(x.draw || {}), ...comp.draw } } as PanelDef;
    if (extra.get(id)?.on && d.on) x.on = { ...d.on, ...extra.get(id)!.on };
    for (const l of shown.links) {
      const st = l.steps[id];
      const t = modelText(x.query);
      if (st && t) x.query = { ...(x.query as object), model: narrowed(t, st) };
    }
    // (its height as the solver chose it: as tall as it shows, the box, the tall box)
    // (a diagram with its own controls sizes its drawing itself: as tall as its address's drawing, never "fit", which
    // drew it no height at all)
    const hc = (d as { controls?: unknown }).controls ? undefined : p?.form.heightClass;
    if (hc === "fit") x = { ...x, fit: true, tall: false } as PanelDef;
    else if (hc === "box") x = { ...x, fit: false, tall: false } as PanelDef;
    else if (hc === "tall") x = { ...x, fit: false, tall: true } as PanelDef;
    if (p?.fit === "strip") x = { ...x, draw: { ...(x.draw || {}), height: 56 } };
    return { ...x, solvedReason: p?.reason } as PanelDef;
  };
  const rows = P.filter(isRow);
  const ordered: PanelDef[] = [];
  const seen = new Set<string>();
  for (const id of shown.order) {
    const d = byId.get(id)!;
    if (d.inRow && !seen.has(d.inRow)) {
      seen.add(d.inRow);
      const mark = rows.find((r) => r.id === d.inRow);
      if (mark) ordered.push(mark);
      ordered.push(...shown.order.filter((i) => byId.get(i)!.inRow === d.inRow).map(drawn));
    } else if (!d.inRow) {
      // (a filter's group the solver made a section of: under its writer's name, the group's gap around it)
      const sec = shown.placed[id]?.section;
      if (sec && !seen.has(sec)) {
        seen.add(sec);
        const writer = byId.get(sec.slice(3));
        ordered.push({ panel: "row", id: `solver-${sec.replace(/[^A-Za-z0-9_-]/g, "-")}`, title: `By ${writer?.title || writer?.name || sec.slice(3)}` } as PanelDef);
      }
      ordered.push(sec ? { ...drawn(id), inRow: `solver-${sec.replace(/[^A-Za-z0-9_-]/g, "-")}` } : drawn(id));
    }
  }
  // (the rows the YAML folds, at the end as written; then the panels the solver folded: one row, folded, one gesture away)
  const pushed = new Set(ordered.map((d) => String(d.id)));
  for (const mark of rows) {
    if (seen.has(String(mark.id)) || !mark.collapsed) continue;
    const members = P.filter((d) => !isRow(d) && d.inRow === mark.id && shown.folded.includes(String(d.id)) && !pushed.has(String(d.id)));
    if (members.length) { ordered.push(mark, ...members); seen.add(String(mark.id)); members.forEach((d) => pushed.add(String(d.id))); }
  }
  const mine = shown.folded.filter((id) => !pushed.has(id));
  if (mine.length) {
    ordered.push({ panel: "row", id: "solver-more", title: "More on this page", collapsed: true } as PanelDef,
      ...mine.map((id) => ({ ...byId.get(id)!, size: "c12" as PanelDef["size"], inRow: "solver-more" })));
  }
  const read = [...new Set(shown.links.flatMap((l) => l.names))];
  // (for the experiment and the critic: the page exactly as drawn, so check --layout can score it)
  window.__ergostatLayout = Object.assign(window.__ergostatLayout || {}, { drawn: ordered, drawnGap: shown.gap, drawnFrom: painted.current ? "remembered" : "solved" });
  const style = { ["--solved-row-gap" as string]: `${shown.gap.row}px`, ["--solved-col-gap" as string]: `${shown.gap.column}px`, ["--solved-group-gap" as string]: `${shown.gap.group}px` };
  return (
    <div ref={box} className={explaining ? "explain-host" : undefined}>{probing}<DashboardScope variables={vars} scope={scope} read={[...new Set([...(read0 || []), ...read])]}>
      <div className="dash-arrange dash-solved" data-band={shown.band} data-laid={painted.current ? "remembered" : "solved"}
        style={style as CSSProperties}>
        <DashboardView panels={ordered} every={every} refreshKey={refreshKey} tools={tools ? (def) => tools(def) : undefined}
          lead={lead} />
      </div>
    </DashboardScope>{explaining && trace && <LayoutExplain trace={trace} root={box} />}</div>
  );
}

/** Panel kinds pinned first, full width, never folded or moved (the page's query bar, p-qbar: its kind's name is
 *  settled when it reaches main). */
export const PINNED = new Set<string>(["page-query"]);
