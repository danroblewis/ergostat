/* The explain overlay: on each panel the solver placed, a margin note saying why it is there, what it is worth (the
   page's score without it, lib/layout/trace.ts) and what placed it; a panel there for little reason is marked so, so it
   is not mistaken for something to comment on. An INSPECTION TOOL like devtools (inspect/explain.ts): drawn over the
   page, never a panel, never on a dashboard, off unless asked. Textbook look (invariant 13): grey ink, a hairline, no
   chips, no colour. */

import { useEffect, useLayoutEffect, useState, type RefObject } from "react";
import { createPortal } from "react-dom";
import type { Diff, SolveTrace } from "../lib/layout/trace";
import { explainMode } from "./explain";
import { Overlay } from "./Overlay";
import { foldIn } from "../lib/layout/readers/viewport";
import { measurePage } from "../lib/layout/elements/measure";
import type { PanelElements } from "../lib/layout/elements/types";
import "./explain.css";

type Box = { id: string; top: number; left: number; width: number; height: number };

/** A panel's box on the page: a dashboard's `article[data-panel]`; the Query page's slice sections pass their own. */
const PANEL = (id: string) => `article[data-panel="${CSS.escape(id)}"]`;

export function LayoutExplain({ trace, root, find = PANEL }: { trace: SolveTrace; root: RefObject<HTMLElement | null>; find?: (id: string) => string }) {
  // (the boxes are measured for one trace: a new trace (the page solved again, say on a resize) may have other panels,
  // so boxes measured for an older one are not drawn; the layout effect measures the new trace's before paint)
  const [measured, setMeasured] = useState<{ trace: SolveTrace | null; boxes: Box[]; fold: number }>({ trace: null, boxes: [], fold: 0 });
  const boxes = measured.trace === trace ? measured.boxes : [];
  const [tick, setTick] = useState(0);
  // (each panel's elements, measured from the drawn page once it settles, in the page's own frame: the eye models read
  // them, not whole panels; the owner, 2026-12-06)
  const [els, setEls] = useState<{ panels: PanelElements[]; origin: [number, number] } | null>(null);
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    let timer = 0;
    const again = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        const r = el.getBoundingClientRect();
        setEls({ panels: measurePage(el), origin: [r.left + window.scrollX, r.top + window.scrollY] });
      }, 300);
    };
    again();
    // (the overlay is drawn inside the page's box: its own changes are not the page's)
    const mine = (n: Node) => { const e = n.nodeType === 1 ? (n as Element) : n.parentElement; return !!e?.closest(".explain-layer"); };
    const mo = new MutationObserver((ms) => { if (ms.some((m) => !mine(m.target))) again(); });
    mo.observe(el, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-paints", "d", "class"] });
    return () => { window.clearTimeout(timer); mo.disconnect(); };
  }, [root, trace, tick]);
  // (`ergostat.explain` = "drawer" opens the page-level explanation at once: for screenshots)
  const [open, setOpen] = useState(() => explainMode() === "drawer");
  // ("on": the overlay over the whole page; "notes": only the margin notes; Esc hides the overlay, its handle brings it back)
  const notesOnly = explainMode() === "notes";
  const [over, setOver] = useState(!notesOnly);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") { setOver(false); setOpen(false); } };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);
  useLayoutEffect(() => {
    const el = root.current;
    if (!el) return;
    const at = el.getBoundingClientRect();
    const out: Box[] = [];
    for (const id of Object.keys(trace.panels)) {
      const a = el.querySelector<HTMLElement>(find(id));
      if (!a) continue;
      const r = a.getBoundingClientRect();
      out.push({ id, top: r.top - at.top, left: r.left - at.left, width: r.width, height: r.height });
    }
    // (the first screen in the page's own coordinates: the viewport's real height at the opening scroll, the top, less
    // where the page starts; what lies below it is seen only after the reader chooses to scroll)
    setMeasured({ trace, boxes: out, fold: foldIn(at.top + window.scrollY, window.innerHeight) });
  }, [trace, tick, root]); // eslint-disable-line react-hooks/exhaustive-deps
  // (drawn inside the page's own box, which holds it in place as the page scrolls; room made above each row for the notes)
  const [host, setHost] = useState<HTMLElement | null>(null);
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    el.classList.add("explain-host");
    setHost(el);
    return () => el.classList.remove("explain-host");
  }, [root]);
  useEffect(() => {
    const el = root.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    // (the panels grow as their answers come: measured again whenever the page's size changes)
    const bump = () => setTick((t) => t + 1);
    const ro = new ResizeObserver(bump);
    // (a taller or shorter window moves the fold without resizing the page)
    window.addEventListener("resize", bump);
    ro.observe(el);
    for (const id of Object.keys(trace.panels)) { const a = el.querySelector(find(id)); if (a) ro.observe(a); }
    return () => { ro.disconnect(); window.removeEventListener("resize", bump); };
  }, [root, trace]); // eslint-disable-line react-hooks/exhaustive-deps
  // ("elements": the elements overlay alone, inspect/ElementsOverlay.tsx; the panels' notes would cover it)
  if (!host || explainMode() === "elements") return null;
  return createPortal(
    <div className="explain-layer" aria-label="Why this layout (explain)">
      {over && <Overlay t={trace} boxes={boxes} fold={measured.fold} els={els} close={() => setOver(false)} details={() => setOpen(true)} />}
      {!over && boxes.map((b) => {
        const l = trace.panels[b.id];
        return (
          <div key={b.id} className={`explain-box${l.low ? " is-low" : ""}`} style={{ top: b.top, left: b.left, width: b.width, height: b.height }}>
            {/* (a margin note in the gap above the panel: its headline always, the rest on hover or focus) */}
            <div className={`explain-note${l.low ? " explain-low" : ""}`} data-explain={b.id} tabIndex={0}>
              <div className="explain-head">{l.note[0]}</div>
              <div className="explain-more">{l.note.slice(1).map((s, i) => <div key={i}>{s}</div>)}</div>
            </div>
          </div>
        );
      })}
      {open ? <Drawer trace={trace} close={() => setOpen(false)} />
        : over ? null : <span className="explain-handle">{!notesOnly && <><button type="button" onClick={() => setOver(true)}>Overlay</button>{" · "}</>}
          <button type="button" onClick={() => setOpen(true)}>Why this layout</button></span>}
    </div>, host);
}

const n = (x: number) => (x >= 0 ? "+" : "−") + Math.abs(x).toFixed(2);
const terms = (d: Diff, k = 3) => d.terms.slice(0, k).map((t) => `${t.words} ${n(t.delta)}`).join(", ");

/** The page-level explanation: the score by term, every panel's value, what was left off and why, the runner-ups. */
function Drawer({ trace: t, close }: { trace: SolveTrace; close: () => void }) {
  const shown = Object.values(t.panels).sort((a, b) => a.rank - b.rank);
  const off = t.candidates.filter((c) => c.decision !== "shown");
  // (the constraint model's account: each panel's takeaways, why each left out is out; no weighted score. While it
  // solves, the quick layout is drawn: said so, with nothing of its weights)
  if (t.account) return (
    <aside className="explain-drawer" aria-label="Why this layout">
      <button type="button" className="explain-close" onClick={close} aria-label="Close">×</button>
      <h2>Why this layout</h2>
      {t.account === "quick" ? <p>The quick layout, drawn while the constraint model solves: not the constraint model's.</p> : <>
        <p>Laid out by the constraint model: each panel by the takeaways it conveys and the rules it meets; what is left out, by the rules that
          together forbid it.</p>
        <h2>Each panel: what it conveys</h2>
        <table><thead><tr><th>#</th><th>panel</th><th>conveys (importance)</th><th>placed</th></tr></thead>
          <tbody>{shown.map((l) => (<tr key={l.id}><td>{l.rank}</td><td>{l.title}</td><td>{l.covers.join(" · ") || "—"}</td><td>{l.placedBy.join("; ")}</td></tr>))}</tbody></table>
        {(t.conflicts || []).length > 0 && <><h2>Why not</h2>
          <ul>{(t.conflicts || []).map((c, i) => <li key={i}>{c.panel ? `${t.panels[c.panel]?.title ?? c.panel}: ` : ""}{c.what}{c.constraints.length
            ? `: ${c.constraints.map((x) => x.says).join("; ")}` : ""}</li>)}</ul></>}
      </>}
    </aside>);
  return (
    <aside className="explain-drawer" aria-label="Why this layout">
      <button type="button" className="explain-close" onClick={close} aria-label="Close">×</button>
      <h2>Why this layout</h2>
      <p>Today's solver weighs rule costs ({t.mode} scoring; a constraint solver is replacing it): {t.total.toFixed(2)}, lower is better. {t.search.ended === "quick"
        ? "The layout last searched here, laid out again for these answers." : `Searched: ${t.search.winner} won, ${t.search.ended}.`} {t.search.evaluated} layouts
        scored, work {t.search.work} of {t.search.budget || "the quick budget"}, {Math.round(t.search.ms)} ms; this explanation {t.search.traceMs} ms.</p>
      {t.base?.query && <p>The page's query: <code>{t.base.query}</code>{t.base.purpose ? `, for "${t.base.purpose}"` : ""}.</p>}
      {t.drawn && t.drawn.differs.length > 0 && <p>Drawn as remembered here; explained as laid out now. They differ: {t.drawn.differs.join("; ")}.</p>}
      <h2>The score by term</h2>
      <table><thead><tr><th>term</th><th className="num">value</th><th className="num">×</th><th className="num">part</th></tr></thead>
        <tbody>{t.terms.filter((x) => x.value || x.contribution).map((x) => (
          <tr key={x.id} title={[x.says, ...x.said].join("\n")}><td>{x.words}{x.votes ? "" : " (proposed, not voting)"}{x.said.length ? <div className="muted">{x.said.join("; ")}</div> : null}</td>
            <td className="num">{x.value.toFixed(2)}</td><td className="num">{x.weight}</td><td className="num">{x.contribution.toFixed(2)}</td></tr>))}</tbody></table>
      <h2>Each panel: what it is worth</h2>
      <p>The page without it (folded or off, the rest laid out again nearby), less this page. Under 0.25: low value.</p>
      <table><thead><tr><th>#</th><th>panel</th><th className="num">worth</th><th>placed by</th></tr></thead>
        <tbody>{shown.map((l) => (
          <tr key={l.id} title={l.note.join("\n")}><td>{l.rank}</td><td>{l.title}{l.low ? <div><i>low value: {l.keptBy}</i></div> : null}</td>
            <td className="num">{l.value == null ? "required" : n(l.value)}</td><td>{l.placedBy.join(", ") || "—"}</td></tr>))}</tbody></table>
      {off.length > 0 && <><h2>Not on the page</h2>
        <table><tbody>{off.map((c) => (
          <tr key={c.id}><td>{c.title}<div className="muted">{c.origin === "candidate" ? "from the page's query" : "from the YAML"}{c.question ? `; ${c.question}` : ""}</div></td>
            <td>{c.decision}: {c.because}</td></tr>))}</tbody></table></>}
      {t.runnersUp.length > 0 && <><h2>The runner-ups</h2>
        <ul>{t.runnersUp.map((r) => <li key={r.rank}>#{r.rank}, {n(r.diff.delta)} worse: {r.differs.join("; ")} ({terms(r.diff) || "no one term"})</li>)}</ul></>}
      {t.hand && <><h2>As the YAML prefers it</h2>
        <p>The page as its YAML writes it (its rows, sizes and order: preferences the solver weighs) scores {t.hand.total.toFixed(2)}, {n(t.hand.diff.delta)} against this one: {terms(t.hand.diff, 4) || "the same"}.</p></>}
      <h2>Questions</h2>
      <ul>{t.questions.map((q) => <li key={q.id}>{q.words || q.id} (weight {q.weight}): {q.answering.length ? `answered by ${q.answering.join(", ")}` : q.folded.length ? "only in the folded row" : "not on the page"}</li>)}</ul>
    </aside>
  );
}
