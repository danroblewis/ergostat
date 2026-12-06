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

import { useState } from "react";
import type { Diff, ModelRow, PanelLine, SolveTrace } from "../lib/layout/trace";

export type Box = { id: string; top: number; left: number; width: number; height: number };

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

function Callout({ l, b, t }: { l: PanelLine; b: Box; t: SolveTrace }) {
  const e = t.eyes;
  const share = e?.attention[l.id];
  const models = (t.models || []).filter((m) => !m.placeholder && m.panels.includes(l.id) && m.why).slice(0, 3);
  const head = l.value == null ? "required" : l.low ? `low value ${n2(l.value)}` : `worth ${n2(l.value)}`;
  const answer = l.note[1];
  return (
    <div className={`xo-box${l.low ? " is-low" : ""}`} style={{ top: b.top, left: b.left, width: b.width, height: b.height,
      ...(share != null ? { ["--xo-heat" as string]: `${Math.min(22, Math.round(share * 60))}%` } : {}) }} data-explain={l.id}>
      <div className="xo-card" tabIndex={0}>
        <div className="xo-title"><b>#{l.rank} {l.title}</b> <span className="xo-worth">{head}</span></div>
        <div>{answer}{l.low ? <i>: {l.keptBy}; not a reason to comment on it</i> : null}</div>
        {l.without && serves(l, l.without).length > 0 && <div><span className="xo-k">serves</span> {serves(l, l.without).join(" · ")}</div>}
        {l.without && costs(l.without).length > 0 && <div><span className="xo-k">costs</span> {costs(l.without).join(" · ")}</div>}
        {(l.writes || l.readBy) && <div><span className="xo-k">filters</span> {[...(l.writes || []).map((w) => `writes $${w.names.join("/$")} for ${w.readers} panel${w.readers > 1 ? "s" : ""}`),
          ...(l.readBy || []).map((w) => `narrowed by ${t.panels[w]?.title ?? w}`)].join("; ")}</div>}
        <div><span className="xo-k">placed</span> {l.note[3]}; {l.note[4]}</div>
        {e && share != null && <div><span className="xo-k">eyes</span> {pct(share)} of the first 3 s (M1, {e.status["m1.glance"] ?? "?"})
          {e.ttff[l.id] != null ? `; first looked at after ${e.ttff[l.id].toFixed(1)} fixations, ${pct(e.reach[l.id])} within ${e.B} (M2, ${e.status["m2.ttff"] ?? "?"})` : ""}</div>}
        {models.map((m) => <div key={m.id} className="xo-model"><span className="xo-k">{m.id}</span> {m.why} ({statusOf(m)})</div>)}
      </div>
    </div>
  );
}

/** The M2 gaze chain's likeliest path over the panels: numbered stops joined by a thin line. */
function Path({ t, boxes }: { t: SolveTrace; boxes: Box[] }) {
  const at = new Map(boxes.map((b) => [b.id, b]));
  const pts = (t.eyes?.path || []).map((id) => at.get(id)).filter((b): b is Box => !!b).map((b) => [b.left + b.width / 2, b.top + Math.min(b.height / 2, 60)] as const);
  if (pts.length < 2) return null;
  return (
    <svg className="xo-path" aria-label="the likeliest gaze path (M2)">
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
const unitOf = (r: ModelRow) => (r.placeholder ? "demerits" : UNIT[r.currency] ?? r.currency);

function Summary({ t, close, details }: { t: SolveTrace; close: () => void; details: () => void }) {
  const [shut, setShut] = useState(false);
  const rows = t.models || [];
  const live = rows.filter((r) => !r.placeholder && !r.error);
  // (what it is worst at: the reader-model term costing most in fixation-equivalents, at the exchange rates' priors)
  const cost = (r: ModelRow) => r.value * (r.currency === "E" ? 10 : r.currency === "A" ? 5 : r.currency === "hard" ? 100 : 1);
  const worst = [...live].sort((a, b) => cost(b) - cost(a))[0];
  const e = t.eyes;
  const by = (c: string) => live.filter((r) => r.currency === c).reduce((a, r) => a + r.value, 0);
  if (shut) return <button type="button" className="xo-summary-handle" onClick={() => setShut(false)}>The page's qualities</button>;
  return (
    <aside className="xo-summary" aria-label="The page's qualities, as the models see them">
      <div className="xo-summary-head"><b>Why this layout</b>
        <span><button type="button" onClick={details}>details</button> · <button type="button" onClick={() => setShut(true)}>fold</button> · <button type="button" onClick={close} title="Esc">hide</button></span></div>
      <p>Score {t.total.toFixed(2)} {t.unit} ({t.mode}), lower is better. {Object.keys(t.panels).length} panels on the page,
        {" "}{t.candidates.filter((c) => c.decision !== "shown").length} left off or folded. Each box: why it is there, what it serves and costs.</p>
      <p><span className="xo-k">eyes</span> {e ? <>the first fixation likeliest on {t.panels[e.path[0]]?.title ?? e.path[0]} ({pct(e.first[e.path[0]] ?? 0)});
        the likeliest path {e.path.map((id) => t.panels[id]?.rank ?? "?").join(" → ")} (by rank; numbered on the page);
        {" "}{pct(e.background)} of the first 3 s on no panel (M1 {e.status["m1.glance"] ?? "?"}, M2 {e.status["m2.ttff"] ?? "?"})</> : "eye models not yet in"}</p>
      <p><span className="xo-k">totals</span> the reader models (none voting unless admitted): {by("F").toFixed(1)} fixations to find the page's answers,
        {" "}{by("A").toFixed(1)} actions, {by("E").toFixed(2)} misses, {by("C").toFixed(1)} comfort excess (each summed over the page's questions × their weights).
        {worst ? <> Worst at: <b>{worst.id}</b>, {worst.why || worst.says}.</> : null}</p>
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

export function Overlay({ t, boxes, close, details }: { t: SolveTrace; boxes: Box[]; close: () => void; details: () => void }) {
  return (
    <div className="xo-layer" aria-label="Explain: why each panel is here">
      {boxes.map((b) => t.panels[b.id] && <Callout key={b.id} l={t.panels[b.id]} b={b} t={t} />)}
      <Path t={t} boxes={boxes} />
      <Summary t={t} close={close} details={details} />
    </div>
  );
}
