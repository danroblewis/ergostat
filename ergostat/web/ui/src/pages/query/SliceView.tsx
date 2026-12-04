import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Button } from "../../components/ui";
import { PanelBox } from "../../components/panels/PanelBox";
import type { PanelDef } from "../../components/panels/types";
import { useComponentAnswers } from "../../components/panels/kinds/general";
import { filled } from "../../components/panels/normalize";
import type { Result } from "../../lib/query";
import config from "../../lib/designs/slice-view.json";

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
   main path (the owner, 2026-12-03). So the page never holds a state its text does not say. */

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

/** What is drawn at a section heading's start (the Query page's: story 12's drag handle). */
export type Handle = (s: Section, label: string) => ReactNode;

export function SliceView({ plan, text, bind, onRun, handle }: { plan: Plan; text: string; bind: Record<string, string>;
  handle?: Handle;
  /** the query put in the box and run (a heading's or a narrowing step's): the address changes, Back returns */
  onRun: (q: string) => void }) {
  const fork = plan.shape === "fork";
  // when each section's answer came, from the plan's arrival: "first drawn 140 ms · all 690 ms"
  const t0 = useRef(performance.now());
  const [came, setCame] = useState<Record<number, number>>({});
  const key = JSON.stringify(plan.sections.map((s) => s.query));
  useEffect(() => { t0.current = performance.now(); setCame({}); }, [key]);
  const arrived = (i: number) => setCame((c) => (i in c ? c : { ...c, [i]: Math.round(performance.now() - t0.current) }));
  const [empty, setEmpty] = useState<Record<number, string>>({});
  useEffect(() => setEmpty({}), [key]);
  const times = Object.values(came);
  const items = plan.sections.filter((s) => s.section === "items");
  const shownIndex = plan.sections.flatMap((s, i) => (s.section === "items" && s !== items[0] ? [] : [[s, i] as const]));
  const parts = plan.parts ?? null;
  const of = plan.of_parts ?? null;
  return (
    <div className="slice-view" data-testid="slice-view">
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
      </p>
      {plan.sections.map((s, i) => (
        <SectionFrame key={`${i}:${s.query}`} s={s} i={i} fork={fork} text={text} bind={bind} onRun={onRun} handle={handle}
          onAnswer={(why) => { arrived(i); if (why) setEmpty((e) => ({ ...e, [i]: why })); }} />
      ))}
    </div>
  );
}

/** One section: its heading (its name and the step that keeps it alone), its count line, its narrowing steps written
 *  as the text they add, then its panel. The count line is read from the section's own answer (asked as its panel
 *  asks it: the server answers the two once). */
function SectionFrame({ s, i, fork, text, bind, onRun, onAnswer, handle }: { s: Section; i: number; fork: boolean; text: string;
  bind: Record<string, string>; onRun: (q: string) => void; onAnswer: (empty: string | null) => void; handle?: Handle }) {
  const def = useMemo(() => defOf(s, i, fork, bind), [s, i, fork, bind]);
  const { results } = useComponentAnswers(def);
  const r = results?.[0] as (Result & { cut_line?: string; shape?: string }) | undefined;
  const why = r ? (r.error ? null : emptyOf(r)) : undefined;
  const told = useRef(false);
  useEffect(() => {
    if (r && !told.current) { told.current = true; onAnswer(why ?? null); }
  }, [r]); // eslint-disable-line react-hooks/exhaustive-deps
  const step = fork ? null : s.heading;
  return (
    // (a section with nothing to draw is not drawn: the index names it, in grey, with why: 12.2)
    <section className="slice-section" id={anchor(i)} data-section={s.section} aria-label={nameOf(s, fork)} hidden={!!why}>
      <div className="slice-head">
        {handle?.(s, nameOf(s, fork))}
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
      {r && !r.error && !why && <PanelBox def={def} />}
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
