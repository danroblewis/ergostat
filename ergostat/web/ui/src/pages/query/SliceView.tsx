import type { DrawnSize } from "../../components/diagram/drawnSize";
import { createPortal } from "react-dom";
import { useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent,
  type ReactNode } from "react";
import { Button } from "../../components/ui";
import { PanelBox } from "../../components/panels/PanelBox";
import { PanelCaption } from "../../components/charts/PanelView";
import type { PanelDef } from "../../components/panels/types";
import { useComponentAnswers } from "../../components/panels/kinds/general";
import { filled } from "../../components/panels/normalize";
import type { Result } from "../../lib/query";
import config from "../../lib/designs/slice-view.json";
import { arranged, type Cell, type Measure } from "./sliceLayout";
import { factsOf, modelText } from "../../lib/layout/facts";
import { drawingPart, partsOf } from "../../lib/layout/split";
import { registerFacts } from "../../lib/layout/elements/registry";
import { bandOf, narrowed, solve, type Band, type Layout } from "../../lib/layout/solve";
import { scoringSetting } from "../../lib/layout/registry";
import { solverBackend } from "../../lib/env";
import { proposedRules, searchInWorker } from "../../components/panels/DashboardView";
import { logTrace } from "../../lib/layout/trace";
import { PARAMS } from "../../lib/presets";
import { layoutOf, layoutSetting, modelBackend, useLastLayout, useMasonry, useModelSolve, type ModelInput } from "../../lib/layout/modelSolve";
// (the solver's explain view: an inspection tool like devtools, drawn over the page, never a panel: src/inspect)
import { explaining as explainingNow, useExplain } from "../../inspect/explain";
import { LayoutExplain } from "../../inspect/LayoutExplain";
import { firstScreenOf } from "../../lib/layout/readers/viewport";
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

   The sections stand on the dashboard's grid (.panel-grid, twelve columns; the owner, 2026-12-04), laid out by the page
   solver as every page is (the owner, 2026-12-06: "i think we should just always use the solver"): the plan's sections
   are its candidates, and it chooses which to draw, their order, spans, forms, heights and the filters between them.
   On the Query page each section's handle ⠿, while a dashboard is open below (story 12's canvas), puts the section
   there when it is let go over it (Enter: at its end). */

export type Section = { section: string; query: string; heading: string | null; keep: string; narrow: string[];
  ask: string; materialization?: string; materializations?: number;
  /** a drawing section cut by the scope graph (the plan's `scoped`): the part's name, and its scope, a solver fact */
  label?: string; scope?: { id: string; view: string; elements: string[]; parts: string[] };
  /** one of the plan's candidates (today's candidate generation, modelquery/candidates.py), offered to the constraint
   *  model as a section of its own: its panel, its draw options and its question */
  cand?: { id: string; panel: string; draw?: Record<string, unknown>; says?: string } };
export type Plan = { shape: "slice" | "fork"; plan: true; sections: Section[]; absent: { section: string; why: string }[];
  parts?: number; of_parts?: number; took_ms?: number;
  /** the drawings cut by the scope graph, one section a part: offered to the solver, never drawn by the slice as written */
  scoped?: Section[];
  /** the candidate panels the base query's kind offers (modelquery/candidates.py): offered to the constraint model */
  candidates?: { id: string; panel: string; query: string; draw?: Record<string, unknown>; says?: string; quiet?: boolean }[];
  /** the candidates' kind: "general" when generated (bare: "plan-general", layout/candidates_gen.py) */
  kind?: string };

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
  if (s.cand) return filled({ panel: s.cand.panel, id: `slice-${i}`, title: "", size: "full",
    query: { model: s.query, system: "$system" }, ...(s.cand.draw ? { draw: s.cand.draw } : {}) } as PanelDef, bind);
  const shape = s.section.split("|").pop()!.trim();
  const d: Drawn = fork ? MEMBERS[shape] || { panel: MEMBERS[shape] ? shape : "table" } : SECTIONS[s.section] || { panel: "table" };
  return filled({ panel: d.panel, id: `slice-${i}`, title: "", size: "full", ...(d.fit ? { fit: true } : {}),
    query: { model: s.query, bare: s.ask, system: "$system" }, ...(d.draw ? { draw: d.draw } : {}) } as PanelDef, bind);
}


/** A section's name in the index and over it: its word, an Items section's materialization, a fork's member as written. */
const nameOf = (s: { section: string; materialization?: string; label?: string; cand?: { says?: string; id: string } }, fork: boolean) =>
  s.cand ? s.cand.says || s.cand.id : fork ? s.section : s.section === "items" && s.materialization ? `Items: ${s.materialization}` : `${WORDS[s.section] || s.section}${s.label ? `: ${s.label}` : ""}`;
const anchor = (i: number) => `slice-section-${i}`;

/** A figure's caption, as a textbook labels one: its subject in data terms (the parts what it conveys is about, else its
 *  own name), then its most important takeaway when that is worth saying; a drawing always says its subject (it does
 *  not name itself), other panels only with a takeaway (their columns and series name them). */
function captionOf(p: { component?: string; about?: string[]; takeaways?: [string, number][]; caption?: string | null; once?: [string, unknown][] } | undefined, name: string, worth: number): string | null {
  if (!p) return null;
  // (a table's columns of one value in every row, left out of it, said once: "every row: kind block, no system, not
  //  resident" (ergostat/layout/generator.py said_once_stated, once_words))
  const once = (p.once || []).length ? `every row: ${(p.once || []).map(([c, v]) => v === null || v === undefined ? `no ${c}` : v === true ? c : v === false ? `not ${c}` : `${c} ${String(v)}`).join(", ")}` : null;
  const own = takeawayCaption(p, name, worth);
  return own && once ? `${own}; ${once}` : own || once;
}

function takeawayCaption(p: { component?: string; about?: string[]; takeaways?: [string, number][]; caption?: string | null }, name: string, worth: number): string | null {
  const parts = [...new Set((p.about || []).map((a) => a.replace(/^[a-z]+\./, "")))].slice(0, 3);
  const subject = parts.length ? parts.join(", ") : name;
  // (the model's caption-worthy takeaway when it says one, takeaways.captionable: never the figure's own number again,
  //  a bare row count or a sentence about a measure nothing names; else its most important at that worth)
  const top = p.takeaways?.[0];
  const said = p.caption !== undefined ? p.caption ?? null : top && top[1] >= worth ? top[0] : null;
  // (a takeaway that names its subject already is said alone: "unsolved-held, router-budget: the loop holding
  //  unsolved-held is stuck" read as a list glued to a sentence)
  if (p.component === "diagram" || p.component === "graph")
    return said ? (parts.some((x) => said.includes(x)) ? said : `${subject}: ${said}`) : subject;
  return said;
}

/** Each section's key, which its place is remembered by: its section (an Items section's materialization with it), or a
 *  fork's member as written; a second of the same numbered. */
function keysOf(plan: Plan): string[] {
  const seen = new Map<string, number>();
  return plan.sections.map((s) => {
    const k = s.cand ? `candidate:${s.cand.id}` : plan.shape === "fork" ? s.section : s.materialization ? `${s.section}:${s.materialization}` : s.section;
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

export function SliceView({ plan: plan0, text, bind, onRun, out, onArranged, beside }: { plan: Plan; text: string;
  bind: Record<string, string>;
  /** the query put in the box and run (a heading's or a narrowing step's): the address changes, Back returns */
  onRun: (q: string) => void;
  out?: Out;
  /** the arrangement drawn, its sections with something to draw in order, each time it changes */
  onArranged?: (a: ArrangedSection[]) => void;
  /** where its counts and its sections' index are put (the Query page: beside the editor); else over the sections */
  beside?: HTMLElement | null }) {
  const fork = plan0.shape === "fork";
  // laid out by the solver: the plan's sections are the candidates, the solver chooses which to draw, their order,
  // spans, forms, heights and the filters between them, as on every page
  const explaining = useExplain();
  const host = useRef<HTMLDivElement>(null);
  const captionProbe = useRef<HTMLParagraphElement>(null);
  // (the solver is also offered each drawing cut by the scope graph, a section a part: the slice as written is not)
  // (the constraint model is also offered the plan's candidates, each a section of its own: the goals, the runs ...)
  const backend = useMemo(modelBackend, []);
  const plan = useMemo<Plan>(() => {
    // (a perspective's answer, `| progress`, `| since 1h | happened`: no sections of its own, its candidates are its
    //  panels, offered whichever solver lays them out; the owner, 2026-12-06: its steps are asked here)
    const perspective = !plan0.sections.length && ["since", "progress", "forecast", "focus"].includes(plan0.kind ?? "");
    const more: Section[] = backend || perspective ? (plan0.candidates || []).filter((c) => !c.quiet && typeof c.query === "string").map((c) => ({
      // (generated from the model and the grammar, plan-general: drawn in whichever component the model chooses)
      section: plan0.kind === "general" ? "generated" : "candidate", query: c.query, heading: null, keep: c.query, narrow: [], ask: "", label: c.says || c.id,
      cand: { id: c.id, panel: c.panel, draw: c.draw, says: c.says } })) : [];
    return { ...plan0, sections: [...plan0.sections, ...(plan0.scoped || []), ...more] };
  }, [plan0, backend]);
  // (each section's answer, for the plan it was asked for: a new query's sections are named as the last one's were, so
  // its answers are never taken for theirs: the solver waits for the new ones)
  const [got, setGot] = useState<{ for: string; by: Record<string, Result> }>({ for: "", by: {} });
  const outer = useRef<HTMLDivElement>(null);
  const [band, setBand] = useState<{ band: Band; width: number } | null>(null);
  useEffect(() => {
    const el = outer.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((es) => {
      const w = Math.round(es[0]?.contentRect.width ?? 0);
      if (w > 0) setBand((had) => { const b = bandOf(w, had?.band); return had && had.band === b ? had : { band: b, width: w }; });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  // when each section's answer came, from the plan's arrival: "first drawn 140 ms · all 690 ms"
  const t0 = useRef(performance.now());
  const [came, setCame] = useState<Record<number, number>>({});
  const key = JSON.stringify(plan.sections.map((s) => s.query));
  useEffect(() => { t0.current = performance.now(); setCame({}); }, [key]);
  const arrived = (i: number) => setCame((c) => (i in c ? c : { ...c, [i]: Math.round(performance.now() - t0.current) }));
  const [empty, setEmpty] = useState<Record<number, string>>({});
  const [measures, setMeasures] = useState<Record<string, Measure>>({});
  useEffect(() => { setEmpty({}); setMeasures({}); }, [key]);
  const answers = got.for === key ? got.by : {};
  // (an answer is the plan's on the page now: a section asked again from the cache answers at once, its callback kept)
  const keyNow = useRef(key);
  keyNow.current = key;
  const times = Object.values(came);
  const items = plan.sections.filter((s) => s.section === "items");
  const shownIndex = plan.sections.flatMap((s, i) => ((s.section === "items" && s !== items[0]) || s.cand ? [] : [[s, i] as const]));
  const parts = plan.parts ?? null;
  const of = plan.of_parts ?? null;

  const keys = useMemo(() => keysOf(plan), [plan]);
  const byKey = new Map(keys.map((k, i) => [k, i]));
  const all = keys.every((k) => k in answers);
  // (each diagram section's drawing laid out before the sections are, its size the solver's fact: drawnSize.ts)
  const [drawn, setDrawn] = useState<{ key: string; sizes: Record<string, DrawnSize> } | null>(null);
  useEffect(() => {
    if (!all) return;
    let live = true;
    const sizes: Record<string, DrawnSize> = {};
    const done = () => { if (live) setDrawn({ key, sizes: { ...sizes } }); };
    const late = window.setTimeout(done, 2500);
    const defs = keys.map((k, i) => [k, defOf(plan.sections[i], i, fork, bind)] as const).filter(([, d]) => d.panel === "diagram");
    // (for the constraint model, each drawing also measured as the renderings it may choose: a stock-and-flow
    // drawing as a snake of 3, 4 and 6 stocks a row, `KEY|snake:N`; each connected part alone, `KEY|part:I`, and the
    // whole without what is wired to nothing, `KEY|loose`, cut by graph analysis as DiagramPanel draws them
    // (lib/layout/split.ts), each with its nodes)
    type Variant = readonly [string, PanelDef, Result | undefined, string[] | undefined];
    const variants = (k: string, d: PanelDef): Variant[] => {
      if (!backend) return [];
      const a = answers[k];
      if (!a || a.error) return [];
      const { parts, loose } = partsOf(a);
      const ids = (x: unknown) => ((x as { nodes?: { id: unknown }[] }).nodes || []).map((n) => String(n.id));
      // (the snakes without what is wired to nothing too: clouds and collectors are not information)
      const cut = loose.length ? drawingPart(a) : a;
      const out: Variant[] = /\|\s*as\s+dynamics\s*$/.test(String((d.query as { model?: string })?.model || ""))
        ? [3, 4, 6].map((n) => [`|snake:${n}`, { ...d, draw: { ...(d.draw || {}), layout: "snake", "per-row": n, ...(loose.length ? { loose: "drop" } : {}) } },
          cut, loose.length ? ids(cut) : undefined] as const) : [];
      if (parts.length >= 2 && parts.length <= 8) parts.forEach((_, i) => {
        const sub = drawingPart(a, i);
        out.push([`|part:${i}`, { ...d, draw: { ...(d.draw || {}), part: i, loose: "quiet" } }, sub, ids(sub)]);
      });
      if (loose.length) { const sub = drawingPart(a); out.push(["|loose", { ...d, draw: { ...(d.draw || {}), loose: "drop" } }, sub, ids(sub)]); }
      return out;
    };
    (defs.length ? import("../../components/diagram/drawnSize").then(({ drawnSizeOf, isEmptyDrawing }) => Promise.all(defs.flatMap(([k, d]) =>
      [["", d, answers[k], undefined] as Variant, ...variants(k, d)].map(([v, dv, av, nodes]) => drawnSizeOf(dv as never, av)
      .then((z) => {
        // (a drawing with nothing to draw, by the canvas's own rule over the graph it draws (Diagram: drawnDynamics,
        // then emptyText): an empty fact, no rendering, whatever size the layout gave its lone auxiliary)
        if (!v && isEmptyDrawing(dv as never, av)) sizes[k] = { w: 0, h: 0, rw: 0, rh: 0, empty: true } as unknown as DrawnSize;
        else if (z) sizes[k + v] = (nodes ? { ...z, nodes } : z) as DrawnSize;
      }).catch(() => undefined))))) : Promise.resolve())
      .catch(() => undefined).finally(() => { window.clearTimeout(late); done(); });
    return () => { live = false; window.clearTimeout(late); };
  }, [all, key]); // eslint-disable-line react-hooks/exhaustive-deps
  // the constraint model on the server (localStorage ergostat.solver.backend = "model"): asked once the answers and
  // the diagrams' drawn sizes are here; today's solver's layout drawn meanwhile, said so (lib/layout/modelSolve.ts)
  // (renderings the page drew with nothing in them: told to the model, which leaves them out next time)
  const [drewNothing, setDrewNothing] = useState<string[]>([]);
  const modelInput = useMemo<ModelInput | null>(() => {
    if (!backend || !band || !all || !drawn || drawn.key !== key) return null;
    const params = Object.fromEntries(Object.entries(bind).filter(([k, v]) => v && ["system", "materialization", "item", "agent", "goal", "session"].includes(k)));
    // (what the slice view draws with each panel beside its rendering: no heading over it now, its caption line under
    // it, one small line, measured on the probe drawn as a caption is: the model adds it to a panel that conveys a
    // takeaway, the one it says)
    const chrome = Math.max(0, Math.round(captionProbe.current?.getBoundingClientRect().height || 0));
    return { page: `/query?q=${text}`, chrome, ...(layoutSetting() === "bands" ? { layout: "bands" as const } : {}), ...(drewNothing.length ? { drew_nothing: drewNothing } : {}), answers: Object.fromEntries(keys.filter((k) => answers[k] && !answers[k].error).map((k) => [k, answers[k]])), band: band.band, width: band.width, fold: Math.round(firstScreenOf(host.current) || 860), params,
      drawn: drawn.sizes as never,
      sections: keys.map((k, i) => { const s0 = plan.sections[i]; const d = defOf(s0, i, fork, bind);
        // (asked exactly as its panel asks it: its query's words, lib/presets.ts `words`)
        const q = (d.query || {}) as Record<string, unknown>;
        const words = Object.fromEntries(PARAMS.filter((w) => typeof q[w] === "string").map((w) => [w, String(q[w])]));
        return { key: k, title: nameOf(s0, fork), kind: d.panel, params: words,
        query: typeof q.model === "string" ? q.model : s0.query, ...(s0.ask ? { ask: s0.ask } : {}), section: s0.section, ...(s0.label ? { label: s0.label } : {}), ...(s0.materialization ? { materialization: s0.materialization } : {}),
        ...(d.draw && typeof d.draw === "object" && Object.keys(d.draw).length ? { draw: d.draw as Record<string, unknown> } : {}) }; }) };
  }, [backend, band?.band, all, key, drawn, drewNothing]); // eslint-disable-line react-hooks/exhaustive-deps
  const model = useModelSolve(modelInput);
  const quick: (Layout & { ms: number; page?: import("../../lib/layout/description").Page }) | null = useMemo(() => {
    if (!band || !all || !drawn || drawn.key !== key) return null;
    const facts = keys.map((k, i) => {
      const s0 = plan.sections[i];
      const d = { ...defOf(s0, i, fork, bind), id: k, title: nameOf(s0, fork), solverView: fork ? s0.section : s0.section,
        ...(s0.scope ? { solverScope: s0.scope } : {}) };
      const z = drawn.sizes[k];
      return factsOf(d as never, i, z && answers[k] ? { ...answers[k], drawn: z } as Result : answers[k], { id: null, repeated: false, folded: false }, "candidate");
    });
    registerFacts(facts);
    const t = performance.now();
    // (with explain on, the same solve records why: lib/layout/trace.ts; the layout is the same either way)
    const page = { panels: facts, width: band.width, fold: firstScreenOf(host.current) };
    const l = solve(page, { budget: solverBackend() ? 0 : QUERY_BUDGET, scoring: scoringSetting(), proposed: proposedRules(), ...(explaining ? { why: true } : {}) });
    const out = { ...l, ms: performance.now() - t, page };
    if (out.trace) {
      out.trace = { ...out.trace, base: { query: text }, ...(backend ? { account: "quick" as const } : {}) };
      logTrace(out.trace, "/query");
      explainingNow(`the page solver's layout of this query's ${keys.length} sections: ${Object.keys(out.trace.panels).length} drawn; hover a note, or "Why this layout"`);
    }
    (window as unknown as { __ergostatLayout?: unknown }).__ergostatLayout = { layout: out, facts, band: band.band, width: band.width, query: text, ...(out.trace ? { trace: out.trace } : {}) };
    return out;
  }, [band?.band, all, key, explaining, drawn]); // eslint-disable-line react-hooks/exhaustive-deps
  // (a constraint solver, when one is the backend: its layout, in the worker, drawn when it comes; with explain on, its
  // why-not's conflict sets in the trace)
  const [bySolver, setBySolver] = useState<{ of: unknown; layout: Layout & { ms: number } } | null>(null);
  useEffect(() => {
    if (!quick?.page || !solverBackend()) return;
    let on = true;
    const t = performance.now();
    searchInWorker(quick.page, 0, scoringSetting(), explaining).then((got) => {
      if (!on || !got) return;
      const out = { ...got.layout, ms: performance.now() - t };
      if (out.trace) {
        out.trace = { ...out.trace, base: { query: text } };
        logTrace(out.trace, "/query");
        explainingNow(`the page solver's (${solverBackend()}) layout of this query's ${keys.length} sections: ${Object.keys(out.trace.panels).length} drawn; hover a note, or "Why this layout"`);
      }
      (window as unknown as { __ergostatLayout?: Record<string, unknown> }).__ergostatLayout = { layout: out, facts: quick.page!.panels, band: band?.band, width: band?.width, query: text, searched: got.layout, workerMs: got.ms, ...(out.trace ? { trace: out.trace } : {}) };
      setBySolver({ of: quick, layout: out });
    });
    return () => { on = false; };
  }, [quick]); // eslint-disable-line react-hooks/exhaustive-deps
  const searched = bySolver && bySolver.of === quick ? bySolver.layout : quick;
  // (stale while revalidating: the last layout solved for this page at once, then its own solve's)
  const last = useLastLayout(backend ? `/query?q=${text}` : null, band?.band ?? null);
  const fromModel = model.result || model.previous || last;
  const solved: (Layout & { ms: number }) | null = useMemo(() => {
    if (!backend || !fromModel || !band) return searched;
    const titles = Object.fromEntries(keys.map((k, i) => [k, nameOf(plan.sections[i], fork)]));
    const l = layoutOf(fromModel, keys, band.band, band.width, Math.round(firstScreenOf(host.current) || 860), titles);
    (window as unknown as { __ergostatLayout?: unknown }).__ergostatLayout = { layout: l, band: band.band, width: band.width, query: text, model: fromModel, trace: l.trace };
    if (explaining) explainingNow(`the constraint model's layout: ${fromModel.order.length} drawn, ${fromModel.left.length} left out; "Why not" from its unsat cores`);
    return l;
  }, [backend, fromModel, searched, explaining]); // eslint-disable-line react-hooks/exhaustive-deps
  const gridEl = useRef<HTMLDivElement>(null);
  // (the model placed the page in bands (localStorage ergostat.solver.layout = "bands"): each band a row of the 12
  // columns, each side its panels stacked: useMasonry places them)
  const bandsOf = backend && fromModel?.layout === "bands" && fromModel.bands?.length ? fromModel.bands : null;
  useMasonry(gridEl, backend && fromModel ? fromModel.placed : null, solved?.gap ?? { column: 24, row: 16, group: 48 },
    (ks) => setDrewNothing((had) => { const all2 = [...new Set([...had, ...ks])]; return all2.length === had.length ? had : all2; }), bandsOf);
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
    // (the component and options a constraint solver chose for it, among those the Bible allows its answer)
    const comp = (solved as { components?: Record<string, { kind: string; draw?: Record<string, unknown> }> }).components?.[k];
    if (comp) x = { ...x, panel: comp.kind, draw: { ...(x.draw || {}), ...(comp.draw || {}) } } as PanelDef;
    for (const l of solved.links) {
      if (l.writer === k) x.on = { ...(x.on || {}), ...(l.gesture === "drag" ? { drag: { set: l.names } } : { click: { set: l.names[0], from: l.column } }) } as PanelDef["on"];
      const st = l.steps[k];
      const t = modelText(x.query);
      if (st && t) x.query = { ...(x.query as object), model: narrowed(t, st) };
    }
    const mp = p as unknown as { component?: string; options?: Record<string, unknown> } | undefined;
    if (mp?.component) {                     // (the constraint model's: the component that draws it, and its options)
      const opts = Object.fromEntries(Object.entries(mp.options || {}).filter(([, v]) => v !== undefined));
      if (typeof opts.columns === "string") {   // (generator.py: -A+B, its long text columns left out)
        const out = new Set(String(opts.columns).replace(/^-/, "").split("+"));
        const a = answers[k] as unknown as { columns?: (string | { name: string })[] } | undefined;
        const had = (x.draw?.columns as { name: string }[] | undefined) || (a?.columns || []).map((c) => ({ name: typeof c === "string" ? c : c.name }));
        opts.columns = had.filter((c) => !out.has(c.name)) as never;
      }
      // (an option the rendering sets to none is none: the panel's own draw of it would draw another rendering than the
      // one the model sized, a time chart split by unit where the model sized it whole)
      const cleared = Object.entries(mp.options || {}).filter(([, v]) => v === undefined).map(([o]) => o);
      const own = Object.fromEntries(Object.entries((x.draw || {}) as Record<string, unknown>).filter(([o]) => !cleared.includes(o)));
      x = mp.component === def.panel ? { ...x, draw: { ...own, ...opts } } as PanelDef
        : { ...x, panel: mp.component, draw: Object.keys(opts).length ? opts : undefined } as PanelDef;
    }
    const hc = p?.form.heightClass;
    const { fit: _f, tall: _t, ...rest } = x;
    x = { ...rest, ...(hc === "fit" ? { fit: true } : hc === "tall" ? { tall: true } : {}) } as PanelDef;
    if (p?.fit === "strip") x = { ...x, draw: { ...(x.draw || {}), height: 56 } };
    return x;
  };
  // the sections as laid out, told to the page (Keep as a dashboard writes them so): the solver's order and each one's
  // width in the YAML's words (until it has laid them out: the first guess, by what each draws)
  const first = arranged(keys.filter((_, i) => !empty[i]), measures);
  // (the sections the solver folded under "More in this slice" after those on the grid: the whole slice, one gesture away)
  // (a layout solved for this page before, drawn while the page's own solve comes, may name sections this plan has not:
  //  only this plan's are drawn)
  const mine = (k: string) => byKey.has(k);
  const folded = solved ? solved.folded.filter(mine) : [];
  const order = solved ? [...solved.order.filter(mine), ...folded.filter((k) => !solved.order.includes(k))] : first.order;
  const cellOf = (k: string): Cell => {
    const p = solved?.placed[k];
    if (solved && !p) return { size: "full" };                // (folded: drawn whole, under "More in this slice")
    if (!p) return first.cells[k] ?? { size: "full" };
    const hc = p.form.heightClass;
    return { size: p.span <= 4 ? "s" : p.span <= 6 ? "m" : p.span <= 9 ? "l" : "full",
      ...(hc === "fit" ? { fit: true } : hc === "tall" ? { tall: true } : {}) };
  };
  const told = JSON.stringify(order.map((k) => [k, cellOf(k)]));
  useEffect(() => {
    onArranged?.(order.map((k) => ({ s: plan.sections[byKey.get(k)!], cell: cellOf(k) })));
  }, [told, key]); // eslint-disable-line react-hooks/exhaustive-deps
  const drawnOrder = solved ? solved.order.filter(mine) : [];
  /** A section's handle (story 12's canvas): let go over the dashboard below, it puts the section there; Enter, at its end. */
  const handleOf = (k: string, s: Section) => out ? (
    <button type="button" className="dash-grab" data-testid="section-handle" aria-label={`Put ${nameOf(s, fork)} on a dashboard`}
      aria-keyshortcuts="Enter"
      title={`${out.open ? "Drag it onto the dashboard below to put it there" : "Open a dashboard below, then drag it there"}; Enter: put it at a dashboard's end`}
      onPointerDown={(e) => { if (out.open) out.drag({ s, cell: cellOf(k) }, e); }}
      onClick={(e) => { if (e.detail === 0) out.put({ s, cell: cellOf(k) }); }}>⠿</button>) : null;
  const solvedHidden = solved ? keys.filter((k) => !solved.placed[k]) : [];
  const frameOf = (k: string) => {
    const i = byKey.get(k)!;
    const s = plan.sections[i];
    const p = solved?.placed[k];
    return (
      <SectionFrame key={`${key}|${k}:${s.query}`} k={k} s={s} i={i} fork={fork} text={text} bind={bind} onRun={onRun}
        span={p ? p.span : 0} shape={(def) => solvedDef(k, def)} modelH={(p as { modelH?: number } | undefined)?.modelH}
        tools={p ? handleOf(k, s) : null}
        caption={backend && fromModel ? captionOf(fromModel.placed[k], nameOf(s, fork), fromModel.thresholds?.imp_page ?? 5) : null}
        onNothing={(kk) => { const rid = fromModel?.placed[kk]?.rid; if (rid) setDrewNothing((had) => had.includes(`${kk}|${rid}`) ? had : [...had, `${kk}|${rid}`]); }}
        onAnswer={(why, m, r) => { arrived(i); setMeasures((x) => ({ ...x, [k]: m })); setGot((x) => ({ for: keyNow.current, by: { ...(x.for === keyNow.current ? x.by : {}), [k]: r } })); if (why) setEmpty((e) => ({ ...e, [i]: why })); }} />
    );
  };

  return (
    <div className={`slice-view${explaining ? " explain-host" : ""}`} data-testid="slice-view" ref={host}>
      {(() => {
        // (its counts and its sections' names alone: what a slice is, that a panel draws one rendering and why a section
        //  has nothing to draw are the guide's or the title's, not the page's ink)
        const head = (<div className="slice-head-lines">
          <p className="slice-line" data-testid="slice-line">
            {fork ? `${plan.sections.length} renderings`
              : parts != null && of != null && parts < of ? `${parts.toLocaleString()} parts of ${of.toLocaleString()}`
                : `${(parts ?? 0).toLocaleString()} ${parts === 1 ? "part" : "parts"}`}
          </p>
          <p className="slice-index" data-testid="slice-index">
            {shownIndex.map(([s, i], n) => (
              <span key={i} data-index={s.section}>{n > 0 && " · "}
                {empty[i] ? <span className="muted" title={empty[i]}>{nameOf(s, fork)}: none</span>
                  : <a href={`#${anchor(i)}`} onClick={(e) => { e.preventDefault(); document.getElementById(anchor(i))?.scrollIntoView({ block: "start" }); }}>
                    {s.section === "items" && !fork ? `Items ${items.length}` : nameOf(s, fork)}</a>}
              </span>))}
            {plan.absent.map((a) => (
              <span key={a.section} className="muted" data-absent={a.section} title={a.why}>{" · "}{WORDS[a.section] || a.section}: none</span>))}
          </p>
          {!solved && <p className="muted" data-solving>Laying out…</p>}
        </div>);
        return beside ? createPortal(head, beside) : <div className="small">{head}</div>;
      })()}
      {/* (a caption line as a panel draws one, out of sight: its height the model's fact for a panel's caption) */}
      <p ref={captionProbe} className="panel-caption slice-caption-probe" aria-hidden="true"><span className="panel-says">x</span></p>
      {/* (when each section's answer came and how the solver laid them out: the page's own measures, kept as data on it
          for tests and the explain view, never drawn: they are not the answer) */}
      <span hidden data-testid="slice-times" data-first-ms={times.length ? Math.min(...times) : undefined}
        data-all-ms={times.length === plan.sections.length && times.length ? Math.max(...times) : undefined} />
      {backend && model.solving && !fromModel && <p className="muted small" data-model-solving>laying out… ({model.previous ? "the layout last solved here" : "today's quick layout"} meanwhile)</p>}
      {backend && model.error && <p className="muted small" data-model-error>The constraint model could not lay it out: {model.error}</p>}
      {backend && model.result && <span hidden data-testid="slice-model" data-model-s={model.result.profile.total} data-model-hash={model.result.hash}
        data-drawn={model.result.order.length} data-left={model.result.left.length} />}
      {solved && <span hidden data-testid="slice-solved" data-drawn={solved.order.length} data-sections={keys.length} data-filters={solved.links.length}
        data-ms={solved.ms.toFixed(0)} data-work={solved.search.work} data-ended={solved.search.ended}
        data-backend={!solverBackend() ? "search" : bySolver?.of === quick ? solverBackend()! : "search"} />}
      <div ref={outer} className={solved ? "dash-solved" : undefined} data-band={solved?.band} data-laid={solved ? "" : undefined}
        style={solved ? { ["--solved-row-gap" as string]: `${solved.gap.row}px`, ["--solved-col-gap" as string]: `${solved.gap.column}px` } as CSSProperties : undefined}>
      <DashboardScope variables={solvedVars} read={[...new Set((solved?.links || []).flatMap((l) => l.names))]}>
      <div ref={gridEl} className={`panel-grid slice-grid${bandsOf ? " slice-bands" : ""}`} data-testid="slice-grid" data-layout={bandsOf ? "bands" : undefined} hidden={!solved}>
        {/* (each section once: those laid out in order, then those not yet laid out, asked here so the solver has their
            answers; a section folded under "More in this slice" is drawn there alone, never twice) */}
        {[...drawnOrder, ...keys.filter((k) => !drawnOrder.includes(k) && !folded.includes(k))].map((k) => frameOf(k))}
      </div>
      </DashboardScope>
      </div>
      {solved && folded.length > 0 && (
        <details className="slice-more" data-testid="slice-more">
          <summary>More in this slice: {folded.map((k) => nameOf(plan.sections[byKey.get(k)!], fork)).join(", ")}</summary>
          <div className="panel-grid slice-grid">
            {folded.map((k) => { const i = byKey.get(k)!; const s0 = plan.sections[i];
              return <SectionFrame key={`more:${k}:${s0.query}`} k={k} s={s0} i={i} fork={fork} text={text} bind={bind} onRun={onRun}
                span={12} tools={handleOf(k, s0)} onAnswer={() => undefined} />; })}
          </div>
        </details>)}
      {explaining && solved?.trace && <LayoutExplain trace={solved.trace} root={host} find={(id) => `section[data-key="${CSS.escape(id)}"]`} />}
      {/* (what the layout left out: a count, its why-nots in the explain view; never a list of titles on the page) */}
      {solvedHidden.filter((k) => !solved?.folded.includes(k)).length > 0 && <p className="muted small" data-testid="slice-left-out"
        data-left={solvedHidden.filter((k) => !solved?.folded.includes(k)).join(" ")}>{solvedHidden.filter((k) => !solved?.folded.includes(k)).length} left out</p>}
    </div>
  );
}

/** One section: its heading (its name and the step that keeps it alone), its count line, its narrowing steps written
 *  as the text they add, then its panel, at its place on the grid. The count line is read from the section's own
 *  answer (asked as its panel asks it: the server answers the two once). */
function SectionFrame({ k, s, i, fork, text, bind, onRun, onAnswer, tools, span, shape, caption, onNothing, modelH }: { k: string; s: Section; i: number; fork: boolean;
  text: string; bind: Record<string, string>; onRun: (q: string) => void; onAnswer: (empty: string | null, m: Measure, r: Result) => void;
  tools: ReactNode;
  /** the solver's span in twelfths (0: left out, not drawn) */
  span: number;
  /** the solver's changes to its panel (span aside: its height, gesture, narrowing) */
  shape?: (def: PanelDef) => PanelDef;
  /** its caption: the most important takeaway it conveys worth one (takeaways.py `says` and `captionable`, from its
   *  data); none on the quick solver's path */
  caption?: string | null;
  /** its rendering drew nothing (a cut drawing that keeps no node): told back to the model */
  onNothing?: (k: string) => void;
  /** its height in px, when the constraint model chose one within its rendering's range (none: as its form draws) */
  modelH?: number }) {
  const def = useMemo(() => defOf(s, i, fork, bind), [s, i, fork, bind]);
  const { results } = useComponentAnswers(def);
  const r = results?.[0] as (Result & { cut_line?: string; shape?: string }) | undefined;
  const why = r ? (r.error ? null : emptyOf(r)) : undefined;
  const told = useRef(false);
  useEffect(() => {
    if (r && !told.current) { told.current = true; onAnswer(why ?? null, measureOf(def, r), r); }
  }, [r]); // eslint-disable-line react-hooks/exhaustive-deps
  // drawn at its place: as tall as it draws, or the taller height (its query and its answer the same)
  const drawn = useMemo(() => (shape ? shape(def) : def),
    [def, span, shape && JSON.stringify(shape(def))]); // eslint-disable-line react-hooks/exhaustive-deps
  // (a drawing cut to one of its parts, or to what is wired, that keeps no node: nothing to draw, never a panel that
  //  says "Nothing to draw"; told back to the model, which leaves that rendering out)
  const cut = drawn.panel === "diagram" ? (drawn.draw as { part?: unknown; loose?: unknown } | undefined) : undefined;
  const cutEmpty = !!r && !r.error && !!cut && (typeof cut.part === "number" || cut.loose === "drop")
    && !((drawingPart(r, typeof cut.part === "number" ? cut.part : undefined) as { nodes?: unknown[] }).nodes || []).length;
  // (and a rendering that draws nothing at its size, measured once drawn: no mark at least 8 px tall in it (a strip
  //  with no lane, a plot with no point), or a drawing that says it has nothing (a reduced drawing of auxiliaries alone): never a
  //  caption standing alone, never "Nothing to draw" as a panel; told back the same way)
  const box = useRef<HTMLElement>(null);
  const [drewNone, setDrewNone] = useState(false);
  useEffect(() => { setDrewNone(false); }, [drawn]);
  useEffect(() => {
    const el = box.current;
    if (!el || !r || r.error || why || cutEmpty || !span || typeof ResizeObserver === "undefined") return;
    let t = 0;
    const look = () => {
      window.clearTimeout(t);
      t = window.setTimeout(() => {          // (settled: a drawing still being laid out is empty a moment)
        const body = el.querySelector<HTMLElement>("article.panel > .panel-body");
        // (an answer or a drawing still coming (Loading…, aria-busy) has drawn nothing YET: looked at again when it
        // changes size, never told back meanwhile)
        if (!body || body.querySelector("[aria-busy=true]")) return;
        const said = !!body.querySelector(".canvas-wrap > .empty") && !body.querySelector("svg.canvas .viewport .node");
        // (drawn: some mark at least 8 px tall, a drawing's, a table's, an image's, or words of its own)
        const drew = [...body.querySelectorAll<HTMLElement>("*")].some((e) => e.getBoundingClientRect().height >= 8
          && (["svg", "canvas", "img", "table"].includes(e.tagName.toLowerCase())
            || [...e.childNodes].some((n) => n.nodeType === 3 && !!n.textContent?.trim())));
        if (said || !drew) setDrewNone(true);
      }, 2500);
    };
    const ro = new ResizeObserver(look);
    ro.observe(el);
    look();
    return () => { ro.disconnect(); window.clearTimeout(t); };
  }, [r, why, cutEmpty, span, drawn]); // eslint-disable-line react-hooks/exhaustive-deps
  const nothing = cutEmpty || drewNone;
  useEffect(() => { if (nothing && span) onNothing?.(k); }, [nothing, span]); // eslint-disable-line react-hooks/exhaustive-deps
  const step = fork ? null : s.heading;
  // (no heading over it, no count line: the owner, 2026-12-06, "no headers, treat the content of the panels like they
  //  should be self-evident". What the heading and the count line did, keeping the section alone, its narrowing steps
  //  and what was cut, are its tools, over its corner on hover; under it, its caption: the model's takeaway for it)
  const own = (
    <span className="slice-tools">
      {tools}
      <Button variant="ghost" className="slice-keep" data-testid="slice-heading"
        title={`Keep this one alone, at its own bounds: ${s.keep}`} onClick={() => onRun(s.keep)}>
        <span className="slice-title">{nameOf(s, fork)}</span>{step && <code className="slice-step">{step}</code>}
      </Button>
      {r?.cut_line && !why && <span className="slice-count muted" data-testid="slice-count">{r.cut_line}.</span>}
      {s.narrow.length > 0 && (
        <span className="slice-narrow" data-testid="slice-narrow">
          {s.narrow.map((n) => (
            <Button key={n} variant="ghost" className="slice-step-add" title="Add to the query (and run it)"
              onClick={() => onRun(withStep(text, n))}><code>{n}</code></Button>))}
        </span>)}
    </span>);
  const cap = useMemo(() => (caption ? { panel: String(drawn.id || ""), text: caption } : null), [caption, drawn.id]);
  return (
    // (a section with nothing to draw is not drawn: the index names it, in grey, with why: 12.2)
    <section className={`slice-section panel-c${span || 12}`} id={anchor(i)} data-section={s.section} data-key={k}
      data-size={`c${span}`} data-model-h={modelH || undefined}
      style={modelH ? { ["--model-h" as string]: `${modelH}px` } as CSSProperties : undefined}
      aria-label={nameOf(s, fork)} hidden={!!why || nothing || span === 0} ref={box}>
      {!r ? <p className="muted small slice-asking">Asking…</p>
        : r.error ? <p className="small lvl-error slice-error">{nameOf(s, fork)}: {String(r.error).replace(/^model: /, "")}</p> : null}
      {r && !r.error && !why && !cutEmpty && <PanelCaption.Provider value={cap}><PanelBox def={drawn} tools={own} /></PanelCaption.Provider>}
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
