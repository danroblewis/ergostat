import { useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent as ReactPointerEvent,
  type ReactNode } from "react";
import { Button } from "../../components/ui";
import { dropAt, nearestTall, nearestWidth, WIDTH_WORDS, WIDTHS } from "../../lib/arrange";
import { PanelBox } from "../../components/panels/PanelBox";
import type { PanelDef } from "../../components/panels/types";
import { useComponentAnswers } from "../../components/panels/kinds/general";
import { filled } from "../../components/panels/normalize";
import type { Result } from "../../lib/query";
import config from "../../lib/designs/slice-view.json";
import { arranged, readArrangement, shapeOf, writeArrangement, type Arrangement, type Cell, type Measure } from "./sliceLayout";
import { layoutMode } from "../../components/panels/DashboardView";
import { factsOf, modelText } from "../../lib/layout/facts";
import { bandOf, narrowed, solve, type Band, type Layout } from "../../lib/layout/solve";
import { scoringSetting } from "../../lib/layout/registry";
import { logTrace } from "../../lib/layout/trace";
// (the solver's explain view: an inspection tool like devtools, drawn over the page, never a panel: src/inspect)
import { explaining as explainingNow, useExplain } from "../../inspect/explain";
import { LayoutExplain } from "../../inspect/LayoutExplain";
import { DashboardScope, type Variables } from "../../state/variables";

/** The Query page's search budget (row candidates scored): a slice's sections are few, so the whole search runs at
 *  once on the main thread (measured in the report), deterministic as everywhere. */
const QUERY_BUDGET = 20000;

/* The slice view of the Query page (docs/stories/11-the-whole-slice-on-the-query-page.md; the model algebra's 12):
   a query that ends in a slice and says no `as`, or ends in a fork `as (…)`, drawn whole. The engine answers its plan
   first (`bare: "plan"`: which sections it has, the query of each, the steps that narrow each, and those it has not,
   with why); each section is then asked on its own, as an ordinary panel (PanelBox) of the component the slice view's
   configuration names (lib/designs/slice-view.json), its query the engine's and its bounds the bare slice's
   (`bare: SECTION`). All are asked at once and each is drawn as it comes, the diagrams first in the page's order.

   This is page code, not a component: it draws no data. Around each panel it puts the section's heading (its name
   and the step that keeps it alone: a click puts that query in the box and runs it), its count line (the engine's
   words for what was cut) and its narrowing steps, written as the query text they add. A click on a step adds it to
   the query and runs it, exactly as typing it and pressing ⌘↵ would; typing it, with the box's completion, is the
   main path (the owner, 2026-12-03). So the page never holds a state its text does not say.

   The sections stand on the dashboard's grid (.panel-grid, twelve columns; the owner, 2026-12-04), each at a place
   sliceLayout.ts guesses from what it draws (its rules are said there). On the Query page (`arrange`) the viewer moves
   a section by its handle ⠿ and resizes it by its right and bottom edges, as on a dashboard being edited but always,
   and with nothing to save: the arrangement is remembered in their browser by the query's shape, and Reset layout
   forgets it. The same handle, while a dashboard is open below (story 12's canvas), puts the section there when it is
   let go over it. */

export type Section = { section: string; query: string; heading: string | null; keep: string; narrow: string[];
  ask: string; projection?: string; projections?: number };
export type Plan = { shape: "slice" | "fork"; plan: true; sections: Section[]; absent: { section: string; why: string }[];
  parts?: number; of_parts?: number; took_ms?: number };

/** Whether an answer is a bare slice's (or a fork's) plan: drawn by the slice view, not as one panel. */
export const isPlan = (r?: Result): r is Result & Plan => !!r && (r as { plan?: unknown }).plan === true
  && Array.isArray((r as { sections?: unknown }).sections);

/** The sentence said wherever a panel would be made from the answer while it is a whole slice (D6). */
export const ONE_RENDERING = "A panel draws one rendering: choose a section's heading, or end the query with | as and a shape.";

const WORDS: Record<string, string> = { dynamics: "Dynamics", control: "Control", process: "Process", parts: "Parts",
  items: "Items", readings: "Readings", events: "Events", runs: "Runs" };
type Drawn = { panel: string; fit?: boolean; draw?: Record<string, unknown> };
const SECTIONS = config.sections as Record<string, Drawn>;
const MEMBERS = config.members as Record<string, Drawn>;

/** A step added to a query: on a line of its own when its last line ends in a comment (the engine's `_then`). */
export function withStep(q: string, step: string): string {
  const t = q.replace(/\s+$/, "");
  const last = t.slice(t.lastIndexOf("\n") + 1);
  return last.includes("#") ? `${t}\n${step}` : `${t} ${step}`;
}

/** The panel a section is drawn by: the configuration's, its query the engine's, asked under the section's bounds. */
function defOf(s: Section, i: number, fork: boolean, bind: Record<string, string>): PanelDef {
  const shape = s.section.split("|").pop()!.trim();
  const d: Drawn = fork ? MEMBERS[shape] || { panel: MEMBERS[shape] ? shape : "table" } : SECTIONS[s.section] || { panel: "table" };
  return filled({ panel: d.panel, id: `slice-${i}`, title: "", size: "full", ...(d.fit ? { fit: true } : {}),
    query: { model: s.query, bare: s.ask, system: "$system" }, ...(d.draw ? { draw: d.draw } : {}) } as PanelDef, bind);
}


/** A section's name in the index and over it: its word, an Items section's projection, a fork's member as written. */
const nameOf = (s: { section: string; projection?: string }, fork: boolean) =>
  fork ? s.section : s.section === "items" && s.projection ? `Items: ${s.projection}` : WORDS[s.section] || s.section;
const anchor = (i: number) => `slice-section-${i}`;

/** Each section's key, which its place is remembered by: its section (an Items section's projection with it), or a
 *  fork's member as written; a second of the same numbered. */
function keysOf(plan: Plan): string[] {
  const seen = new Map<string, number>();
  return plan.sections.map((s) => {
    const k = plan.shape === "fork" ? s.section : s.projection ? `${s.section}:${s.projection}` : s.section;
    const n = seen.get(k) || 0;
    seen.set(k, n + 1);
    return n ? `${k}#${n + 1}` : k;
  });
}

const FORMS: Record<string, Measure["form"]> = { diagram: "diagram", table: "table", "time-chart": "series", log: "log", stat: "stat" };

/** What a section draws, from its panel's kind and (once here) its answer. */
function measureOf(def: PanelDef, r?: Result): Measure {
  const form = FORMS[def.panel] || "table";
  if (!r || r.error) return { form };
  const a = r as Record<string, any>;
  const n = form === "diagram" ? a.nodes?.length : form === "series" ? a.series?.length : form === "log" ? a.events?.length
    : Array.isArray(a.rows) ? a.rows.length : undefined;
  return typeof n === "number" ? { form, n } : { form };
}

/** A section as it is arranged: the plan's section and its place on the grid. */
export type ArrangedSection = { s: Section; cell: Cell };

/** What the Query page does with a section beyond the slice view (story 12's canvas): its handle, let go over the
 *  dashboard below while one is open, puts it there; Enter on it puts it at that dashboard's end. */
export interface Out {
  open: boolean;
  drag: (a: ArrangedSection, e: ReactPointerEvent<HTMLElement>) => void;
  put: (a: ArrangedSection) => void;
}

/** Follows the pointer from `e` until it is let go: `move` on each step, `done` at the end (false: cancelled). */
function follow(e: ReactPointerEvent<HTMLElement>, move: (ev: PointerEvent) => void, done: (ok: boolean) => void) {
  if (e.button !== 0) return;
  e.preventDefault();
  const el = e.currentTarget;
  el.setPointerCapture?.(e.pointerId);
  const end = (ok: boolean) => () => {
    el.removeEventListener("pointermove", move);
    el.removeEventListener("pointerup", up);
    el.removeEventListener("pointercancel", cancelled);
    done(ok);
  };
  const up = end(true), cancelled = end(false);
  el.addEventListener("pointermove", move);
  el.addEventListener("pointerup", up);
  el.addEventListener("pointercancel", cancelled);
}

export function SliceView({ plan, text, bind, onRun, arrange = false, out, onArranged }: { plan: Plan; text: string;
  bind: Record<string, string>;
  /** the query put in the box and run (a heading's or a narrowing step's): the address changes, Back returns */
  onRun: (q: string) => void;
  /** the sections moved and resized by the viewer, remembered by the query's shape (the Query page; not the panel
   *  editor's preview, which draws the first arrangement) */
  arrange?: boolean;
  out?: Out;
  /** the arrangement drawn, its sections with something to draw in order, each time it changes */
  onArranged?: (a: ArrangedSection[]) => void }) {
  const fork = plan.shape === "fork";
  // laid out by the solver (`layout: solve`, or this browser's override): the plan's sections are the candidates, the
  // solver chooses which to draw, their order, spans, forms, heights and the filters between them, as on every page
  const solving = layoutMode() === "solve";
  const explaining = useExplain();
  const host = useRef<HTMLDivElement>(null);
  const [answers, setAnswers] = useState<Record<string, Result>>({});
  const outer = useRef<HTMLDivElement>(null);
  const [band, setBand] = useState<{ band: Band; width: number } | null>(null);
  useEffect(() => {
    const el = outer.current;
    if (!solving || !el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((es) => {
      const w = Math.round(es[0]?.contentRect.width ?? 0);
      if (w > 0) setBand((had) => { const b = bandOf(w, had?.band); return had && had.band === b ? had : { band: b, width: w }; });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [solving]);
  // when each section's answer came, from the plan's arrival: "first drawn 140 ms · all 690 ms"
  const t0 = useRef(performance.now());
  const [came, setCame] = useState<Record<number, number>>({});
  const key = JSON.stringify(plan.sections.map((s) => s.query));
  useEffect(() => { t0.current = performance.now(); setCame({}); }, [key]);
  const arrived = (i: number) => setCame((c) => (i in c ? c : { ...c, [i]: Math.round(performance.now() - t0.current) }));
  const [empty, setEmpty] = useState<Record<number, string>>({});
  const [measures, setMeasures] = useState<Record<string, Measure>>({});
  useEffect(() => { setEmpty({}); setMeasures({}); setAnswers({}); }, [key]);
  const times = Object.values(came);
  const items = plan.sections.filter((s) => s.section === "items");
  const shownIndex = plan.sections.flatMap((s, i) => (s.section === "items" && s !== items[0] ? [] : [[s, i] as const]));
  const parts = plan.parts ?? null;
  const of = plan.of_parts ?? null;

  // the grid: the first arrangement, or the viewer's for this query's shape
  const keys = useMemo(() => keysOf(plan), [plan]);
  const shape = shapeOf(text);
  const [own, setOwn] = useState<Arrangement | null>(() => (arrange ? readArrangement(shape) : null));
  useEffect(() => { setOwn(arrange ? readArrangement(shape) : null); }, [shape, arrange]);
  const drawnKeys = keys.filter((_, i) => !empty[i]);
  const { order, cells } = arranged(drawnKeys, measures, own);
  const byKey = new Map(keys.map((k, i) => [k, i]));
  const keep = (a: Arrangement) => { setOwn(a); writeArrangement(shape, a); };
  const reset = () => { setOwn(null); writeArrangement(shape, null); };
  const told = JSON.stringify(order.map((k) => [k, cells[k]]));
  useEffect(() => {
    onArranged?.(order.map((k) => ({ s: plan.sections[byKey.get(k)!], cell: cells[k] })));
  }, [told, key]); // eslint-disable-line react-hooks/exhaustive-deps

  const grid = useRef<HTMLDivElement>(null);
  const [drop, setDrop] = useState<CSSProperties | null>(null);
  const [said, setSaid] = useState("");
  const boxOf = (k: string) => grid.current?.querySelector<HTMLElement>(`[data-key="${CSS.escape(k)}"]`) ?? null;
  const changed = (o: string[], c: Record<string, Cell>, words: string) => { keep({ order: o, cells: c }); setSaid(words); };
  const label = (k: string) => nameOf(plan.sections[byKey.get(k)!], fork);
  const sizeWords = (k: string, c: Cell) => `${label(k)}: ${WIDTH_WORDS[c.size]}${c.tall ? ", taller" : c.fit ? ", as tall as it draws" : ""}`;
  /** The section moved to just before `before` (null: the end). */
  const placedAt = (k: string, before: string | null) => {
    const rest = order.filter((x) => x !== k);
    const at = before == null ? rest.length : rest.indexOf(before);
    return at < 0 ? order : [...rest.slice(0, at), k, ...rest.slice(at)];
  };
  const grab = (k: string) => (e: ReactPointerEvent<HTMLElement>) => {
    if (out?.open) out.drag({ s: plan.sections[byKey.get(k)!], cell: cells[k] }, e);   // (let go over the dashboard below: put there)
    let to: string | null | undefined;
    follow(e, (ev) => {
      const g = grid.current?.getBoundingClientRect();
      const inside = !!g && ev.clientX >= g.left - 16 && ev.clientX <= g.right + 16 && ev.clientY >= g.top - 16 && ev.clientY <= g.bottom + 16;
      const rects = order.filter((x) => x !== k).map((x) => ({ id: x, r: boxOf(x)?.getBoundingClientRect() }))
        .filter((x): x is { id: string; r: DOMRect } => !!x.r);
      const got = inside && g ? dropAt(ev.clientX, ev.clientY, rects) : null;
      if (!got || !g) { to = undefined; setDrop(null); return; }
      to = got.before;
      const gap = parseFloat(getComputedStyle(grid.current!).columnGap) || 0;
      setDrop({ left: got.line.x - g.left + (got.after ? gap / 2 : -gap / 2), top: got.line.top - g.top, height: got.line.height });
    }, (ok) => {
      setDrop(null);
      if (!ok || to === undefined) return;
      const o = placedAt(k, to);
      changed(o, cells, `${label(k)}: ${o.indexOf(k) + 1} of ${o.length}`);
    });
  };
  const stretch = (k: string, axis: "x" | "y") => (e: ReactPointerEvent<HTMLElement>) => {
    const box = boxOf(k), g = grid.current;
    if (!box || !g) return;
    const panel = box.querySelector<HTMLElement>(".panel") ?? box;
    const h0 = panel.getBoundingClientRect().height, y0 = e.clientY, c0 = cells[k];
    let c = c0;
    follow(e, (ev) => {
      if (axis === "x") {
        const gap = parseFloat(getComputedStyle(g).columnGap) || 0;
        const size = nearestWidth(ev.clientX - box.getBoundingClientRect().left, g.clientWidth, gap);
        c = { ...c, size };
      } else {
        const { fit: _f, tall: _t, ...rest } = c0;
        c = nearestTall(h0 + ev.clientY - y0, h0, !!c0.tall) ? { ...rest, tall: true } : rest;
      }
      if (JSON.stringify(c) !== JSON.stringify(cells[k])) keep({ order, cells: { ...cells, [k]: c } });
    }, () => setSaid(sizeWords(k, c)));
  };
  // the keyboard's way: arrows earlier or later; shift and arrows narrower, wider, shorter, taller
  const keyed = (k: string) => (e: KeyboardEvent<HTMLElement>) => {
    const by = e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : 0;
    if (!by) return;
    e.preventDefault();
    const c = cells[k];
    if (e.shiftKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
      const w = WIDTHS[Math.max(0, Math.min(WIDTHS.length - 1, WIDTHS.indexOf(c.size) + by))];
      const n = { ...c, size: w };
      changed(order, { ...cells, [k]: n }, sizeWords(k, n));
    } else if (e.shiftKey) {
      const { fit: _f, tall: _t, ...rest } = c;
      const n: Cell = by > 0 ? { ...rest, tall: true } : rest;
      changed(order, { ...cells, [k]: n }, sizeWords(k, n));
    } else {
      const i = order.indexOf(k), j = Math.max(0, Math.min(order.length - 1, i + by));
      if (i === j) return;
      const o = order.filter((x) => x !== k);
      o.splice(j, 0, k);
      changed(o, cells, `${label(k)}: ${j + 1} of ${o.length}`);
    }
  };

  const hiddenKeys = keys.filter((_, i) => empty[i]);
  const all = keys.every((k) => k in answers);
  const solved: (Layout & { ms: number }) | null = useMemo(() => {
    if (!solving || !band || !all) return null;
    const facts = keys.map((k, i) => {
      const s0 = plan.sections[i];
      const d = { ...defOf(s0, i, fork, bind), id: k, title: nameOf(s0, fork), solverView: fork ? s0.section : s0.section };
      return factsOf(d as never, i, answers[k], { id: null, repeated: false, folded: false }, "candidate");
    });
    const t = performance.now();
    // (with explain on, the same solve records why: lib/layout/trace.ts; the layout is the same either way)
    const l = solve({ panels: facts, width: band.width, fold: Math.min(window.innerHeight, 900) - 120 }, { budget: QUERY_BUDGET, scoring: scoringSetting(), ...(explaining ? { why: true } : {}) });
    const out = { ...l, ms: performance.now() - t };
    if (out.trace) {
      out.trace = { ...out.trace, base: { query: text } };
      logTrace(out.trace, "/query");
      explainingNow(`the page solver's layout of this query's ${keys.length} sections: ${Object.keys(out.trace.panels).length} drawn (score ${out.trace.total.toFixed(2)} ${out.trace.unit}); hover a note, or "Why this layout"`);
    }
    (window as unknown as { __ergostatLayout?: unknown }).__ergostatLayout = { layout: out, facts, band: band.band, width: band.width, query: text, ...(out.trace ? { trace: out.trace } : {}) };
    return out;
  }, [solving, band?.band, all, key, explaining]); // eslint-disable-line react-hooks/exhaustive-deps
  const solvedVars = useMemo<Variables>(() => {
    const v: Variables = {};
    for (const l of solved?.links || []) for (const n of l.names) v[n] = { values: "none", default: "none", title: l.dim === "time" ? n : (l.column || n) } as never;
    return v;
  }, [solved]);
  /** A section as the solver draws it: its span, form and height, a writer's gesture, a reader's narrowing step. */
  const solvedDef = (k: string, def: PanelDef): PanelDef => {
    if (!solved) return def;
    const p = solved.placed[k];
    let x: PanelDef = { ...def };
    for (const l of solved.links) {
      if (l.writer === k) x.on = { ...(x.on || {}), ...(l.gesture === "drag" ? { drag: { set: l.names } } : { click: { set: l.names[0], from: l.column } }) } as PanelDef["on"];
      const st = l.steps[k];
      const t = modelText(x.query);
      if (st && t) x.query = { ...(x.query as object), model: narrowed(t, st) };
    }
    const hc = p?.form.heightClass;
    const { fit: _f, tall: _t, ...rest } = x;
    x = { ...rest, ...(hc === "fit" ? { fit: true } : hc === "tall" ? { tall: true } : {}) } as PanelDef;
    if (p?.fit === "strip") x = { ...x, draw: { ...(x.draw || {}), height: 56 } };
    return x;
  };
  const drawnOrder = solved ? solved.order : order;
  const solvedHidden = solved ? keys.filter((k) => !solved.placed[k]) : [];
  return (
    <div className={`slice-view${explaining ? " explain-host" : ""}`} data-testid="slice-view" ref={host}>
      {explaining && !solving && <ExplainArranged />}
      <p className="slice-line small" data-testid="slice-line">
        {fork ? <>A fork: {plan.sections.length} renderings, in the order written, each cut short as the whole slice's.</>
          : <>The whole slice: {parts != null && of != null && parts < of ? `${parts.toLocaleString()} parts of ${of.toLocaleString()}`
            : `${(parts ?? 0).toLocaleString()} ${parts === 1 ? "part" : "parts"}`}, each rendering it has data for, cut short.</>}
        <br /><span className="muted">{ONE_RENDERING}</span>
      </p>
      <p className="slice-index small" data-testid="slice-index">
        {shownIndex.map(([s, i], n) => (
          <span key={i} data-index={s.section}>{n > 0 && " · "}
            {empty[i] ? <span className="muted">{nameOf(s, fork)}: none, {empty[i]}</span>
              : <a href={`#${anchor(i)}`} onClick={(e) => { e.preventDefault(); document.getElementById(anchor(i))?.scrollIntoView({ block: "start" }); }}>
                {s.section === "items" && !fork ? `Items (${items.length})` : nameOf(s, fork)}</a>}
          </span>))}
        {plan.absent.map((a) => (
          <span key={a.section} className="muted" data-absent={a.section}>{" · "}{WORDS[a.section] || a.section}: none, {a.why}</span>))}
      </p>
      <p className="muted small slice-times" data-testid="slice-times">
        {times.length ? `first drawn ${Math.min(...times)} ms` : "asking each section…"}
        {times.length === plan.sections.length && times.length ? ` · all ${Math.max(...times)} ms` : ""}
        {arrange && !solving && (own
          ? <>{" · "}arranged by you, remembered in this browser for queries of this shape{" "}
            <Button variant="ghost" className="slice-reset" onClick={() => { reset(); setSaid("The first arrangement again"); }}
              title="Forget your arrangement: the sections are laid out by what each draws again">Reset layout</Button></>
          : <>{" · "}laid out by what each draws: drag ⠿ to move a section, its right or bottom edge to resize it</>)}
        {said && <span className="sr-only" role="status">{said}</span>}
      </p>
      {solving && !solved && <p className="muted small" data-solving>Laying out…</p>}
      {solved && <p className="muted small slice-times" data-testid="slice-solved">laid out by the solver: {solved.order.length} of {keys.length} sections
        {solved.links.length ? `, ${solved.links.length} filter${solved.links.length > 1 ? "s" : ""}` : ""} ({solved.ms.toFixed(0)} ms, {solved.search.work.toLocaleString()} rows scored, {solved.search.ended})</p>}
      <div ref={outer} className={solved ? "dash-solved" : undefined} data-band={solved?.band}
        style={solved ? { ["--solved-row-gap" as string]: `${solved.gap.row}px`, ["--solved-col-gap" as string]: `${solved.gap.column}px` } as CSSProperties : undefined}>
      <DashboardScope variables={solvedVars} read={[...new Set((solved?.links || []).flatMap((l) => l.names))]}>
      <div ref={grid} className="panel-grid slice-grid" data-testid="slice-grid" hidden={solving && !solved}>
        {(solving ? [...drawnOrder, ...keys.filter((k) => !drawnOrder.includes(k))] : [...order, ...hiddenKeys]).map((k) => {
          const i = byKey.get(k)!;
          const s = plan.sections[i];
          const c = cells[k];
          const p = solved?.placed[k];
          return (
            <SectionFrame key={`${k}:${s.query}`} k={k} s={s} i={i} fork={fork} text={text} bind={bind} onRun={onRun} cell={c}
              span={solving ? (p ? p.span : 0) : undefined} shape={(def) => solvedDef(k, def)}
              tools={!solving && arrange && c ? <>
                <button type="button" className="dash-grab" data-testid="section-handle" aria-label={`Arrange ${nameOf(s, fork)}`}
                  aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown Shift+ArrowLeft Shift+ArrowRight Shift+ArrowUp Shift+ArrowDown Enter"
                  title={`Drag to move it${out?.open ? "; let go over the dashboard to put it there" : ""}. Arrow keys: earlier or later; shift and arrow keys: narrower, wider, shorter, taller${out ? "; Enter: put it on a dashboard below" : ""}`}
                  onPointerDown={grab(k)} onKeyDown={keyed(k)}
                  onClick={(e) => { if (e.detail === 0) out?.put({ s, cell: c }); }}>⠿</button>
                <span className="dash-edge dash-edge-x" aria-hidden="true" title="Drag to make it narrower or wider" onPointerDown={stretch(k, "x")} />
                {FORMS[defOf(s, i, fork, bind).panel] !== "diagram" &&
                  <span className="dash-edge dash-edge-y" aria-hidden="true" title="Drag to make it shorter or taller" onPointerDown={stretch(k, "y")} />}
              </> : null}
              onAnswer={(why, m, r) => { arrived(i); setMeasures((x) => ({ ...x, [k]: m })); setAnswers((x) => ({ ...x, [k]: r })); if (why) setEmpty((e) => ({ ...e, [i]: why })); }} />
          );
        })}
        {drop && <div className="dash-drop" style={drop} aria-hidden="true" />}
      </div>
      </DashboardScope>
      </div>
      {solved && solved.folded.length > 0 && (
        <details className="slice-more" data-testid="slice-more">
          <summary>More in this slice: {solved.folded.map((k) => nameOf(plan.sections[byKey.get(k)!], fork)).join(", ")}</summary>
          <div className="panel-grid slice-grid">
            {solved.folded.map((k) => { const i = byKey.get(k)!; const s0 = plan.sections[i];
              return <SectionFrame key={`more:${k}:${s0.query}`} k={k} s={s0} i={i} fork={fork} text={text} bind={bind} onRun={onRun}
                span={12} tools={null} onAnswer={() => undefined} />; })}
          </div>
        </details>)}
      {explaining && solved?.trace && <LayoutExplain trace={solved.trace} root={host} find={(id) => `section[data-key="${CSS.escape(id)}"]`} />}
      {solvedHidden.filter((k) => !solved?.folded.includes(k)).length > 0 && <p className="muted small" data-testid="slice-left-out">Left out by the layout (empty, or what they answer is above): {solvedHidden.filter((k) => !solved?.folded.includes(k)).map((k) => nameOf(plan.sections[byKey.get(k)!], fork)).join(", ")}.</p>}
    </div>
  );
}

/** Explain on a slice laid out as arranged (not by the solver): said, never silent. */
function ExplainArranged() {
  useEffect(() => { explainingNow(`this query's sections are laid out as arranged (by what each draws, or by you), not by the page solver: set ergostat.layout to "solve" to have the solver lay them out and explain why`); }, []);
  return null;
}

/** One section: its heading (its name and the step that keeps it alone), its count line, its narrowing steps written
 *  as the text they add, then its panel, at its place on the grid. The count line is read from the section's own
 *  answer (asked as its panel asks it: the server answers the two once). */
function SectionFrame({ k, s, i, fork, text, bind, onRun, onAnswer, tools, cell, span, shape }: { k: string; s: Section; i: number; fork: boolean;
  text: string; bind: Record<string, string>; onRun: (q: string) => void; onAnswer: (empty: string | null, m: Measure, r: Result) => void;
  tools: ReactNode; cell?: Cell;
  /** the solver's span in twelfths (0: left out, not drawn); none: laid out by sliceLayout */
  span?: number;
  /** the solver's changes to its panel (span aside: its height, gesture, narrowing) */
  shape?: (def: PanelDef) => PanelDef }) {
  const def = useMemo(() => defOf(s, i, fork, bind), [s, i, fork, bind]);
  const { results } = useComponentAnswers(def);
  const r = results?.[0] as (Result & { cut_line?: string; shape?: string }) | undefined;
  const why = r ? (r.error ? null : emptyOf(r)) : undefined;
  const told = useRef(false);
  useEffect(() => {
    if (r && !told.current) { told.current = true; onAnswer(why ?? null, measureOf(def, r), r); }
  }, [r]); // eslint-disable-line react-hooks/exhaustive-deps
  // drawn at its place: as tall as it draws, or the taller height (its query and its answer the same)
  const drawn = useMemo(() => {
    if (span !== undefined) return shape ? shape(def) : def;
    if (!cell) return def;
    const { fit: _f, tall: _t, ...rest } = def;
    return { ...rest, ...(cell.fit ? { fit: true } : {}), ...(cell.tall ? { tall: true } : {}) } as PanelDef;
  }, [def, cell?.fit, cell?.tall, span, shape && shape(def)?.query, shape && JSON.stringify(shape(def))]); // eslint-disable-line react-hooks/exhaustive-deps
  const step = fork ? null : s.heading;
  return (
    // (a section with nothing to draw is not drawn: the index names it, in grey, with why: 12.2)
    <section className={`slice-section ${span !== undefined ? `panel-c${span || 12}` : `panel-${cell?.size || "full"}`}`} id={anchor(i)} data-section={s.section} data-key={k}
      data-size={span !== undefined ? `c${span}` : cell?.size} data-tall={cell?.tall ? "" : undefined} data-fit={cell?.fit ? "" : undefined}
      aria-label={nameOf(s, fork)} hidden={!!why || span === 0}>
      <div className="slice-head">
        {tools}
        <h2 className="slice-title">
          <Button variant="ghost" className="slice-keep" data-testid="slice-heading"
            title={`Keep this one alone, at its own bounds: ${s.keep}`} onClick={() => onRun(s.keep)}>
            {nameOf(s, fork)}{step && <code className="slice-step">{step}</code>}
          </Button>
        </h2>
      </div>
      <div className="slice-meta small">
        <span className="slice-count" data-testid="slice-count">
          {!r ? <span className="muted">Asking…</span>
            : r.error ? <span className="lvl-error">{String(r.error).replace(/^model: /, "")}</span>
            : why ? <span className="muted">None: {why}.</span>
            : r.cut_line ? `${r.cut_line}.` : null}
          {s.section === "items" && !fork && s.projections != null && s.projections > 1 && (
            <span className="muted"> {s.projections} projections have items here.</span>)}
        </span>
        {s.narrow.length > 0 && (
          <span className="slice-narrow" data-testid="slice-narrow">
            <span className="muted">Narrow:</span>
            {s.narrow.map((n) => (
              <Button key={n} variant="ghost" className="slice-step-add" title="Add to the query (and run it)"
                onClick={() => onRun(withStep(text, n))}><code>{n}</code></Button>))}
          </span>)}
      </div>
      {r && !r.error && !why && <PanelBox def={drawn} />}
    </section>
  );
}

/** Why an answered section has nothing to draw (none: it has). */
function emptyOf(r: Result & { shape?: string }): string | null {
  const a = r as Record<string, any>;
  if (["dynamics", "control", "process"].includes(String(a.shape))) return a.nodes?.length ? null : "nothing of it is drawn";
  if (a.shape === "series") return a.series?.length ? null : "no reading in the window";
  if (a.shape === "log") return a.events?.length ? null : "no event in the window";
  if (Array.isArray(a.rows) && !a.rows.length && a.shape !== "table") return "no rows";
  return null;
}
