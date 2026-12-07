/* The explain overlay (the owner, 2026-12-06: "an overlay, like a div that covers the whole page and says why each
   panel was chosen, what features of the constraint / optimization model it was helping with, and some overall thing
   that says what the psychological / behavioural / design / eye tracking qualities it supposedly has").

   A layer over the whole page (the page washed pale beneath it; it scrolls with the page), on each panel's own box a
   callout: why it was chosen (the question it answers, its counterfactual worth), the objectives and constraints it
   serves and what it costs, term by term in plain words, what the eye models say of it, and the reader models that
   name it. The M1 attention model shades each box by its share of the first glance; the M2 gaze chain's likeliest path
   is drawn as numbered stops. A summary card says the page's qualities as the models see them, grouped as eye
   tracking, psychology, behaviour and design, each with its number, the term behind it and the term's status, so
   nothing looks more scientific than it is. Esc hides it; Alt+Shift+E turns explain off.

   An INSPECTION TOOL like devtools (src/inspect): never a panel kind, never on a dashboard. Textbook look (invariant
   13): ink and grey on a paper wash, hairlines, no colour. */

import { useMemo, useState } from "react";
import type { PanelElements } from "../lib/layout/elements/types";
import { elementEyes, type ElementEyes } from "../lib/layout/readers/eyes-elements";
import type { Conflict, Diff, ModelRow, PanelLine, SolveTrace } from "../lib/layout/trace";
import { firstScreenPath, lookable, onScreen, pInView, type OnScreen } from "../lib/layout/readers/viewport";
import { GLANCE_S } from "../lib/layout/readers/m2-paths";

export type Box = { id: string; top: number; left: number; width: number; height: number };
const screenOf = (b: Box, fold: number) => onScreen([b.left, b.top, b.width, b.height], fold);

/** The eye models' limits, said plainly wherever their numbers are shown (the owner, 2026-12-06). */
export const EYE_LIMITS = "The eye models (M1 attention, M2 gaze paths) are proposed, not validated for this page: they are fitted on UEyes, single screenshots each seen whole on one screen, so they are applied only within a screen. Below the line a reader must first choose to scroll, and how far is uncertain: the chance of scrolling to a panel comes from a scroll-depth model fitted on GazeMining (4 people told to explore web pages, not dashboards; proposed, its check did not pass).";
/** P(a box comes into view within the glance), by the scroll-depth model, on the reader's real first screen. */
const viewP = (b: Box, fold: number) => pInView([b.left, b.top, b.width, b.height], fold, GLANCE_S);
const secs = `${GLANCE_S.toFixed(1)} s`;

const n2 = (x: number) => (x >= 0 ? "+" : "−") + Math.abs(x).toFixed(Math.abs(x) < 0.1 ? 2 : 1);
const pct = (x: number) => `${Math.round(100 * x)}%`;

/** What a term serves when a panel raises it by being there (the page without the panel is worse in it). */
const SERVES: Record<string, (l: PanelLine) => string> = {
  coverage: (l) => `covers the question "${l.question ?? l.title}" (coverage, M8)`,
  omitted: () => "the page's YAML asks for it (what the YAML gave, M8)",
  position: () => "seen early: where the glance lands (position, M1)",
  adequacy: (l) => l.writes ? `filters ${l.writes.reduce((a, w) => a + w.readers, 0)} panels (adequacy, M8)` : "a way to narrow the page (adequacy, M8)",
  placement: () => "a filter next to what it narrows (placement, M2)",
  length: () => "keeps the page short (length, M6)",
  hidden: () => "lets panels show more of their answers (hidden, M3)",
  waste: () => "fills space that would be blank (waste, M7)",
  stretch: () => "keeps panels from stretching past their content (stretch, M7)",
  family: () => "keeps one figure's parts together (family, M3)",
  load: () => "less to hold in mind (load, M5)",
  redundancy: () => "nothing said twice (redundancy, M4)",
  author: () => "the size the YAML asks for (author)",
  motor: () => "targets easy to hit (motor, M6)",
};
/** What a term costs when a panel's being there makes it worse. */
const COSTS: Record<string, string> = {
  length: "scroll: the page is longer (length, M6)", waste: "white space beside it (waste, M7)", stretch: "stretched past its content (stretch, M7)",
  hidden: "its form, or its neighbours', leaves things out (hidden, M3)", load: "clutter: more to hold in mind (load, M5)",
  position: "pushes more important panels down (position, M1)", adequacy: "more the page could narrow (adequacy, M8)",
  placement: "a filter further from what it narrows (placement, M2)", redundancy: "says what another says (redundancy, M4)",
  author: "not the size the YAML asks for (author)", family: "splits one figure's parts (family, M3)", motor: "a target hard to hit (motor, M6)",
};

const serves = (l: PanelLine, d: Diff) => d.terms.filter((t) => t.delta > 0).slice(0, 4).map((t) => `${(SERVES[t.id] ?? (() => t.words))(l)} ${n2(t.delta)}`);
const costs = (d: Diff) => d.terms.filter((t) => t.delta < 0).slice(0, 3).map((t) => `${COSTS[t.id] ?? t.words} ${n2(-t.delta)}`);

const STATUS_WORDS: Record<string, string> = { placeholder: "a placeholder rule of thumb", proposed: "proposed: computed, not checked on data",
  "component-validated": "checked on data, not admitted: does not vote", admitted: "admitted: votes", retired: "retired" };
const statusOf = (r: ModelRow) => (r.placeholder ? "placeholder" : r.status);

/** Looks in plain words: one fixation ≈ 250 ms (Rayner 1998), the exchange rates' prior. */
const looks = (f: number) => (f < 1.5 ? "at once" : `about ${Math.round(f)} looks${f * 0.25 >= 1 ? ` (~${Math.round(f * 0.25)} s)` : ""}`);
const inN = (p: number) => (p <= 0.02 ? "almost no reader" : p >= 0.98 ? "almost every reader" : p >= 0.5 ? `${Math.round(p * 10)} in 10 readers` : `1 in ${Math.max(2, Math.round(1 / p))} readers`);
/** What the eye models say of one panel, in words, the raw numbers on hover. */
export function eyeWords(t: SolveTrace, id: string, on?: OnScreen, h = 0, pView?: number): { text: string; raw: string } | null {
  const e = t.eyes;
  if (!e) return null;
  // (below the first screen, or only a sliver of it on it: nothing to say about where the eye goes first; it is seen
  // only after the reader chooses to scroll, which these models do not model; said of every panel there, whether or
  // not the eye models have elements of it: a drawing, with no title since 2026-12-06, may have none)
  if (on && !lookable(on, h)) return { text: `below the first screen: seen only after scrolling (probability ${pView != null ? pct(pView) : "?"} within a ${secs} glance, scroll model, proposed)`,
    raw: `${Math.round(on.visible)} px of it on the first screen; P(in view within ${secs}) ${pView != null ? pView.toFixed(3) : "?"}; P(looked at within the glance, the solver's fold) ${e.reach[id] != null ? e.reach[id].toFixed(3) : "?"}` };
  if (e.attention[id] == null && e.ttff[id] == null) return null;
  const share = e.attention[id] ?? 0, f = e.ttff[id], r = e.reach[id];
  const bits = [share >= 0.2 ? "draws much of the first glance" : share >= 0.05 ? "gets some of the first glance" : "gets little of the first glance"];
  if (f != null) bits.push(f * 0.25 <= 2 ? `likely seen in the first 2 seconds (${looks(f)})` : `first looked at after ${looks(f)}`);
  if (r != null && r < 0.95) bits.push(`${inN(1 - r)} would miss it in a ${e.B}-look glance`);
  if (on?.where === "part") bits.unshift(`partly on the first screen (${pct(on.frac)} of it before scrolling; only that part can be looked at)`);
  return { text: bits.join("; "), raw: `M1 (${e.status["m1.glance"] ?? "?"}): ${pct(share)} of the first 3 s' fixations. M2 (${e.status["m2.ttff"] ?? "?"}): ${f != null ? f.toFixed(2) : "?"} expected fixations before the first on it (within ${e.B}); P(looked at within ${e.B}) = ${r != null ? r.toFixed(3) : "?"}; P(first fixation) = ${(e.first[id] ?? 0).toFixed(3)}` };
}

/** What the element models say of a panel's answer, in words. */
export function answerWords(x: ElementEyes, id: string): string | null {
  const a = x.answers[id];
  if (!a) return null;
  const n = a.ids.length, what = a.by === "content" ? "what it shows" : n === 1 ? `its answer (${ROLE_WORDS[a.ids[0].split("|")[1].split("/").pop()!.replace(/\d+$/, "")] ?? a.ids[0].split("|")[1]})` : `its ${n} answer elements`;
  const where = a.looks >= x.B ? `not on the first screen, or not reached on it in a ${x.B}-look glance` : `first looked at after ${looks(a.looks)}`;
  return `${what}: ${where}; ${inN(a.seen)} look at it within a ${secs} glance (scrolling included)`;
}
const ROLE_WORDS: Record<string, string> = { number: "the number", latest: "the latest value", peak: "the peak", cell: "a cell", threshold: "the setpoint line",
  line: "the line", title: "the title", "bar-value": "the bar's value", "node-label": "a node's label", field: "a field", label: "the label" };

function Callout({ l, b, t, on, fold, x }: { l: PanelLine; b: Box; t: SolveTrace; on: OnScreen; fold: number; x: ElementEyes | null }) {
  const ew = eyeWords(t, l.id, on, b.height, viewP(b, fold));
  const aw = x ? answerWords(x, l.id) : null;
  const e = t.eyes;
  // (the heat of the first glance only where a glance can land: never on what is below the first screen; on the
  // elements, not the whole panel, once they are measured)
  const share = !x && lookable(on, b.height) ? e?.attention[l.id] : undefined;
  const models = (t.models || []).filter((m) => !m.placeholder && m.panels.includes(l.id) && m.why).slice(0, 3);
  // (the constraint model's account: what it conveys and why it is placed so, never a weighted worth; the quick
  // layout drawn while the model solves: said so, no worth either)
  if (t.account) return (
    <div className="xo-box" style={{ top: b.top, left: b.left, width: b.width, height: b.height }} data-explain={l.id}>
      <div className="xo-card" tabIndex={0}>
        <div className="xo-title"><b>#{l.rank} {l.title}</b> <span className="xo-worth">{t.account === "quick" ? "quick layout, not the constraint model"
          : `conveys ${l.covers.length} takeaway${l.covers.length === 1 ? "" : "s"}`}</span></div>
        {t.account === "model" && <div className="xo-more">
          {l.covers.length > 0 && <div><span className="xo-k">conveys</span> {l.covers.join(" · ")}</div>}
          <div><span className="xo-k">placed</span> {l.placedBy.join("; ")}</div>
        </div>}
      </div>
    </div>);
  const head = l.value == null ? "required" : l.low ? `low value ${n2(l.value)}` : `worth ${n2(l.value)}`;
  const answer = l.note[1];
  return (
    <div className={`xo-box${l.low ? " is-low" : ""}`} style={{ top: b.top, left: b.left, width: b.width, height: b.height,
      ...(share != null ? { ["--xo-heat" as string]: `${Math.min(12, Math.round(share * 40))}%` } : {}) }} data-explain={l.id}>
      {/* (a one-line tab in the gap above the panel, never over what it shows; the whole callout on hover or focus) */}
      <div className="xo-card" tabIndex={0}>
        <div className="xo-title"><b>#{l.rank} {l.title}</b> <span className="xo-worth">{head}{l.low ? ": not a reason to comment on it" : ""}</span>
          <span className="xo-tabline">{" · "}{answer}</span></div>
        <div className="xo-more">
        <div>{answer}{l.low ? <i>: {l.keptBy}; not a reason to comment on it</i> : null}</div>
        {l.without && serves(l, l.without).length > 0 && <div><span className="xo-k">serves</span> {serves(l, l.without).join(" · ")}</div>}
        {l.without && costs(l.without).length > 0 && <div><span className="xo-k">costs</span> {costs(l.without).join(" · ")}</div>}
        {(l.writes || l.readBy) && <div><span className="xo-k">filters</span> {[...(l.writes || []).map((w) => `writes $${w.names.join("/$")} for ${w.readers} panel${w.readers > 1 ? "s" : ""}`),
          ...(l.readBy || []).map((w) => `narrowed by ${t.panels[w]?.title ?? w}`)].join("; ")}</div>}
        <div><span className="xo-k">placed</span> {l.note[3]}; {l.note[4]}</div>
        {aw && <div><span className="xo-k">eyes, its elements</span> {aw} <span className="xo-k">(M1, M2 over elements: the order checked on one-screen data, the chance not beyond its baseline)</span></div>}
        {ew && <div title={ew.raw}><span className="xo-k">eyes, the panel</span> {ew.text} <span className="xo-k">(M1, M2: {e?.status["m2.ttff"] ?? "?"})</span></div>}
        {models.map((m) => <div key={m.id} className="xo-model" title={`${m.value.toFixed(3)} ${m.currency}`}><span className="xo-k">{m.id}</span> {m.why} ({statusOf(m)})</div>)}
        </div>
      </div>
    </div>
  );
}

/** The panels a reader can look at before scrolling (enough of them on the first screen). */
export function onFirstScreen(boxes: Box[], fold: number): Set<string> {
  return new Set(boxes.filter((b) => lookable(screenOf(b, fold), b.height)).map((b) => b.id));
}
/** The M2 gaze chain's likeliest path over the first screen only (the chain conditioned on it): numbered stops joined
 *  by a thin line, each at its panel's visible part. Nothing below the fold is numbered. */
export function firstPath(t: SolveTrace, boxes: Box[], fold: number): string[] {
  const e = t.eyes;
  if (!e) return [];
  const on = onFirstScreen(boxes, fold);
  return e.chain ? firstScreenPath(e.chain.ids, e.chain.p0, e.chain.P, on) : e.path.filter((id) => on.has(id));
}
/** The element models' reading: each first-screen element shaded by its share of the first 3 s, and the likeliest path
 *  over the first screen's elements, numbered. */
function ElementEyesLayer({ x }: { x: ElementEyes }) {
  const at = new Map(x.nodes.map((n) => [n.id, n]));
  const pts = x.path.map((id) => at.get(id)).filter((n): n is NonNullable<typeof n> => !!n).map((n) => [n.box[0] + n.box[2] / 2, n.box[1] + n.box[3] / 2, n.id] as const);
  return (
    <>
      {/* (a thin mark is shaded as its ink, not its bounding box) */}
      {[...x.share].filter(([, v]) => v >= 0.004).map(([id, v]) => { const n0 = at.get(id)!, n = n0.thin ? { box: n0.ink } : n0; return (
        <div key={id} className="xo-el" data-el={id} data-share={v.toFixed(4)} style={{ left: n.box[0], top: n.box[1], width: n.box[2], height: n.box[3], ["--xo-heat" as string]: `${Math.min(45, Math.round(v * 400))}%` }} />); })}
      {pts.length > 0 && <svg className="xo-path" aria-label="the likeliest gaze path over the first screen's elements (M2 over elements)">
        {pts.length > 1 && <polyline points={pts.map(([px, py]) => `${px},${py}`).join(" ")} />}
        {pts.map(([px, py, id], i) => <g key={i} data-el={id}><circle cx={px} cy={py} r={9} /><text x={px} y={py + 3.5}>{i + 1}</text></g>)}
      </svg>}
    </>
  );
}

function Path({ t, boxes, fold }: { t: SolveTrace; boxes: Box[]; fold: number }) {
  const at = new Map(boxes.map((b) => [b.id, b]));
  const pts = firstPath(t, boxes, fold).map((id) => at.get(id)).filter((b): b is Box => !!b)
    .map((b) => { const s = screenOf(b, fold); return [b.left + b.width / 2, s.top + Math.min(s.visible / 2, 60)] as const; });
  if (pts.length < 2) return null;
  return (
    <svg className="xo-path" aria-label="the likeliest gaze path over the first screen (M2)">
      <polyline points={pts.map(([x, y]) => `${x},${y}`).join(" ")} />
      {pts.map(([x, y], i) => <g key={i}><circle cx={x} cy={y} r={9} /><text x={x} y={y + 3.5}>{i + 1}</text></g>)}
    </svg>
  );
}

const GROUPS: [string, string, string[]][] = [
  ["Eye tracking", "where the eyes go: attention (M1) and gaze paths (M2)", ["M1", "M2"]],
  ["Psychology", "perception (M3), reading (M4), memory (M5)", ["M3", "M4", "M5"]],
  ["Behaviour", "actions and motor (M6), what each panel contributes (M8)", ["M6", "M8"]],
  ["Design", "comfort (M7) and the author's preferences", ["M7", "author"]],
];
/** A value's unit: a per-question term's value is summed over the page's questions, each × its weight. */
const UNIT: Record<string, string> = { F: "fixations (Σ weight × q)", A: "actions (Σ weight × q)", E: "misses (Σ weight × p)", C: "comfort excess", hard: "violations", aspiration: "short of its limit" };
const unitOf = (r: ModelRow) => (r.placeholder ? "rule cost" : UNIT[r.currency] ?? r.currency);

function Summary({ t, close, details, boxes, fold, x }: { t: SolveTrace; close: () => void; details: () => void; boxes: Box[]; fold: number; x: ElementEyes | null }) {
  const [shut, setShut] = useState(() => typeof window !== "undefined" && window.innerWidth < 720);
  const rows = t.models || [];
  const live = rows.filter((r) => !r.placeholder && !r.error);
  // (what it is worst at: the reader-model term costing most in fixation-equivalents, at the exchange rates' priors)
  const cost = (r: ModelRow) => r.value * (r.currency === "E" ? 10 : r.currency === "A" ? 5 : r.currency === "hard" ? 100 : 1);
  const worst = [...live].sort((a, b) => cost(b) - cost(a))[0];
  const e = t.eyes;
  const path = firstPath(t, boxes, fold), on = onFirstScreen(boxes, fold);
  const below = boxes.filter((b) => !on.has(b.id)).map((b) => `${t.panels[b.id]?.title ?? b.id} (${pct(viewP(b, fold))})`);
  const by = (c: string) => live.filter((r) => r.currency === c).reduce((a, r) => a + r.value, 0);
  // (the per-question terms are Σ_q w_q × x_q: divided by Σ w_q, a question's on average)
  const W = Math.max(1e-9, t.questions.reduce((a, q) => a + q.weight, 0));
  const one = (id: string) => { const r = live.find((x) => x.id === id); return r ? r.value : null; };
  if (shut) return <button type="button" className="xo-summary-handle" onClick={() => setShut(false)}>The page's qualities</button>;
  return (
    <aside className="xo-summary" aria-label="The page's qualities, as the models see them">
      <div className="xo-summary-head"><b>Why this layout</b>
        <span><button type="button" onClick={details}>details</button> · <button type="button" onClick={() => setShut(true)}>fold</button> · <button type="button" onClick={close} title="Esc">hide</button></span></div>
      <p>{Object.keys(t.panels).length} panels on the page,
        {" "}{t.candidates.filter((c) => c.decision !== "shown").length} left off or folded. Each box: why it is there, what it serves and costs.</p>
      <p><span className="xo-k">eyes, first screen only</span> {e ? <span title={`M1 ${e.status["m1.glance"] ?? "?"}, M2 ${e.status["m2.ttff"] ?? "?"}; the first screen here is ${Math.round(fold)} px of the page; the chain over all panels: ${e.path.join(" → ")}`}>
        {path.length ? <>before any scroll, the first look most likely lands on {t.panels[path[0]]?.title ?? path[0]}{path.length > 1 ? <>, then {path.slice(1, 4).map((id) => t.panels[id]?.title ?? id).join(", then ")}</> : null} (numbered on the page).</>
          : "nothing is on the first screen."}
        {below.length ? ` Below the first screen, seen only after scrolling (the chance it comes into view within a ${secs} glance): ${below.slice(0, 5).join(", ")}${below.length > 5 ? ` and ${below.length - 5} more` : ""}.` : " Every panel is on the first screen."}
        {(() => { const missed = [...on].filter((id) => e.reach[id] != null && e.reach[id] < 0.5).map((id) => t.panels[id]?.title ?? id);
          return missed.length ? ` On the first screen, most readers would still miss in a ${e.B}-look glance: ${missed.slice(0, 5).join(", ")}.` : ""; })()}</span> : "eye models not yet in"}</p>
      {x && <p><span className="xo-k">eyes, elements</span> {x.path.length ? <>the first look most likely lands on {elWords(t, x.path[0])}, then {x.path.slice(1, 4).map((id) => elWords(t, id)).join(", then ")} (numbered on the page).</> : "nothing on the first screen to look at."}
        {" "}{x.nodes.length} elements measured on the drawn page; about {pct(x.background)} of the first 3 s lands on none. Checked on held-out element-level eye data (UEyes, MASSVIS; single screens): the order beats salience plus reading order and an area split; the chance of being looked at only ties salience plus reading order; scrolling is not checked.</p>}
      {e?.dataInk && <p><span className="xo-k">data-ink</span> {pct(e.dataInk.ratio)} of the page's ink is its answers' data, predicted
        {" "}(by area: a title, a note, a column's heading, an axis' words are template ink){(() => {
          const low = Object.entries(e.dataInk.panels).filter(([, r]) => r < 0.5).map(([id, r]) => `${t.panels[id]?.title ?? id} (${pct(r)})`);
          return low.length ? `; mostly template: ${low.slice(0, 5).join(", ")}` : ""; })()}.</p>}
      <p className="xo-k">{EYE_LIMITS}</p>
      <p title={`summed over the page's questions × their weights: ${by("F").toFixed(2)} fixations, ${by("A").toFixed(2)} actions, ${by("E").toFixed(3)} misses, ${by("C").toFixed(2)} comfort excess`}>
        <span className="xo-k">per question</span> as the reader models estimate (none votes unless admitted), averaged over the page's {t.questions.length} questions by how much each matters:
        {" "}{one("m2.ttff") != null ? `${looks(one("m2.ttff")! / W)} to find its answer (m2.ttff)` : "no eye-path model for looks"},
        {" "}{by("A") / W < 0.3 ? "almost no click or scroll" : `about ${(by("A") / W).toFixed(1)} clicks or scrolls`} (the A terms),
        {" "}{one("m2.reach") != null ? `${inN(Math.min(1, one("m2.reach")! / W))} would not look at its answer in a glance (m2.reach)` : "no glance model for misses"}{by("C") > 0.05 ? `; some discomfort on the page (${by("C").toFixed(1)}, the C terms)` : ""}.
        {worst ? <> Worst at: <b>{worst.id}</b>, {worst.why || worst.says}.</> : null}</p>
      <WhyNot t={t} />
      {GROUPS.map(([name, what, mods]) => {
        const rs = rows.filter((r) => mods.includes(r.module));
        return (
          <section key={name}>
            <h3>{name} <span className="xo-k">{what}</span></h3>
            {rs.length ? <table><tbody>{rs.map((r) => (
              <tr key={r.id} title={`${r.says}\n${STATUS_WORDS[statusOf(r)] ?? statusOf(r)}`}>
                <td>{r.id}</td><td className="num">{r.error ? "error" : r.value.toFixed(2)}</td><td>{unitOf(r)}</td>
                <td>{statusOf(r)}{r.votes ? ", votes" : ""}</td><td className="xo-why">{r.error ?? r.why}</td></tr>))}</tbody></table>
              : <p className="xo-k">no model here yet</p>}
          </section>
        );
      })}
      <p className="xo-k">Status: placeholder, a rule of thumb; proposed, computed but not checked on data; component-validated, checked on data, not yet admitted; admitted, votes. Only voting terms choose the layout.</p>
    </aside>
  );
}

const elWords = (t: SolveTrace, id: string) => { const [p, e] = id.split("|"); const r = e.split("/").pop()!.replace(/\d+$/, ""); return `${t.panels[p]?.title ?? p}: ${ROLE_WORDS[r] ?? e}`; };

const conflictWords = (c: Conflict) => c.constraints.map((k) => `${k.says}${k.kind ? ` (${k.kind})` : ""}`).join("; and ");

/** Why not: the constraint solver's minimal conflicting sets, when its trace has them; else the counterfactual costs of
 *  today's solver (a sum of rule costs, not a reason in the constraint sense: said so). */
function WhyNot({ t }: { t: SolveTrace }) {
  const off = t.candidates.filter((c) => c.decision !== "shown");
  if (t.conflicts?.length) return (
    <section><h3>Why not <span className="xo-k">from the constraint solver: the minimal set of named rules that forbid it (unsatisfiable), else the first preference it would cost</span></h3>
      <ul>{t.conflicts.map((c, i) => <li key={i}>{c.panel ? `${t.panels[c.panel]?.title ?? off.find((x) => x.id === c.panel)?.title ?? c.panel} ` : ""}{c.what}: {conflictWords(c)}</li>)}</ul></section>);
  if (!off.length) return null;
  return (
    <section><h3>Why not <span className="xo-k">today's solver weighs costs, it has no conflicting sets: what having each would cost</span></h3>
      <ul>{off.slice(0, 8).map((c) => <li key={c.id}>{c.title}: {c.decision}, {c.because}</li>)}</ul></section>);
}

export function Overlay({ t, boxes, fold, els, close, details }: { t: SolveTrace; boxes: Box[]; fold: number; els?: { panels: PanelElements[]; origin: [number, number] } | null; close: () => void; details: () => void }) {
  const W = Math.max(1, ...boxes.map((b) => b.left + b.width));
  const x = useMemo(() => {
    if (!els || !els.panels.length || fold <= 0) return null;
    try { return elementEyes(els.panels, W, fold, els.origin); } catch { return null; }
  }, [els, W, fold]);
  return (
    <div className="xo-layer" aria-label="Explain: why each panel is here">
      {boxes.map((b) => t.panels[b.id] && <Callout key={b.id} l={t.panels[b.id]} b={b} t={t} on={screenOf(b, fold)} fold={fold} x={x} />)}
      {/* (the fold: the first screen's bottom at the page's opening scroll; below it, only after the reader scrolls) */}
      <div className="xo-below" style={{ top: fold }} data-fold={Math.round(fold)}>
        <span>end of the first screen ({Math.round(fold)} px of the page here): below this line, seen only after the reader chooses to scroll (how far is uncertain)</span></div>
      {x ? <ElementEyesLayer x={x} /> : <Path t={t} boxes={boxes} fold={fold} />}
      <Summary t={t} close={close} details={details} boxes={boxes} fold={fold} x={x} />
    </div>
  );
}
