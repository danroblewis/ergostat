import { type ReactNode } from "react";
import { DecisionCard, type Entry } from "./Decisions";
import { itemHref } from "../lib/hrefs";
import { dur } from "../lib/format";
import { goalsOff, waitsOnYou, type Status } from "../state/status";
import { AppLink, Fold } from "./ui";

/* What asks for the owner's attention (/api/status's attention, or a graph's in its own words), and the lists a
   diagram is read with: the parts of the Diagram page's side list, and of the attention, legend, feedback-loops,
   control-loops and quiet-systems panels. */

/** The parts of the attention, in the order they are drawn: what waits for the owner, the goals off, the model's
    housekeeping, the suggestions. */
export const ATTENTION_PARTS = ["waiting", "off", "housekeeping", "suggestions"] as const;
export type AttentionPart = typeof ATTENTION_PARTS[number];

/** An attention entry waiting on a person, as the inbox's entry it carries (state.py attention), answered on its card. */
function WaitingCard({ a }: { a: any }) {
  const e: Entry = a.entry || { id: a.what, kind: a.kind, summary: a.first || a.what, age: 0, link: a.link, verbs: a.answer || [] };
  return <DecisionCard e={e} />;
}

function Row({ a, onGoal }: { a: any; onGoal: (goal: string) => void }) {
  const word = a.state || (a.kind === "request" ? "request" : waitsOnYou(a) ? "waiting" : a.level === "bad" ? "fault" : "note");
  const what = <b className={a.level === "bad" ? "lvl-bad" : "lvl-warn"}>{a.what}</b>;
  const href = a.item ? itemHref(a.item) : a.link || null;
  return (
    <div data-row={a.what}>
      <span className="att-word">{word} · </span>
      {href ? <AppLink className="plain" to={href}>{what}</AppLink>
        : a.goal ? <button type="button" className="name" onClick={() => onGoal(a.goal)}>{what}</button> : what}{" "}
      {String(a.says || "").replace(/\. ergostat inbox .*$/, "")}
      {a.diagnosis_in ? <span className="muted"> · diagnosis in {dur(a.diagnosis_in)}</span> : null}
      {a.stuck ? (
        <div className="att-stuck" data-stuck>where it stops: {a.stuck_link ? <AppLink to={a.stuck_link}>{a.stuck}</AppLink> : a.stuck}</div>
      ) : null}
      {a.acting ? <div className="att-acting muted" data-acting>acting on it: {a.acting}</div> : null}
    </div>
  );
}

/** The attention entries, those parts of them asked for (``show``, all when none). A row waiting links to its entry
 *  (a change's page, a drafted projection in the workbench) and is answered there or by its Approve / Deny. */
export function Attention({ attention, status, show, onGoal }: {
  attention: any[]; status?: Status; show?: readonly AttentionPart[] | null; onGoal: (goal: string) => void;
}) {
  const shown = (p: AttentionPart) => !show?.length || show.includes(p);
  const problems = attention.filter((a) => a.level !== "hint"), hints = attention.filter((a) => a.level === "hint");
  const waiting = problems.filter(waitsOnYou);
  const byModelling = (a: any, b: any) => Number(!!a.modelling) - Number(!!b.modelling);
  const off = problems.filter((a) => a.goal && a.state === "stuck").sort(byModelling);
  const fixing = problems.filter((a) => a.goal && a.state === "correcting").sort(byModelling);
  const rest = problems.filter((a) => !waitsOnYou(a) && !off.includes(a) && !fixing.includes(a));
  const { off: nOff, upkeep } = goalsOff(status);
  const list = (xs: any[], none: string, cls: string) => (
    <div className={`att ${cls}`}>
      {!xs.length && <div className="none">{none}</div>}
      {xs.map((a, i) => <Row key={a.what + i} a={a} onGoal={onGoal} />)}
    </div>
  );
  return (
    <>
      {shown("waiting") && (
        <>
          {status && !status.running && <div className="att"><div><b className="lvl-warn">Not running. </b>These are the last readings.</div></div>}
          {waiting.length > 0 ? (
            <>
              <h3 className="att-head" id="waiting" tabIndex={-1}>Waiting for you <span className="muted">{waiting.length}</span></h3>
              {waiting.map((a, i) => <WaitingCard key={a.what + i} a={a} />)}
            </>
          ) : <p id="may-do" className="may-do">Nothing waits for you.</p>}
        </>
      )}
      {shown("off") && (
        <>
          <h3 className="att-head" title="Missed its setpoint, and its loop cannot act: each says where it stops">Goals stuck <span className="muted">{nOff}{upkeep ? ` · model upkeep ${upkeep}` : ""}</span></h3>
          {list(off, "No goal is stuck.", "goals-off goals-stuck")}
          {fixing.length > 0 && (
            <>
              <h3 className="att-head" title="Missed its setpoint, and its loop is acting on it">Goals correcting <span className="muted">{fixing.length}</span></h3>
              {list(fixing, "", "goals-correcting")}
            </>
          )}
        </>
      )}
      {shown("housekeeping") && (
        <Fold className="housekeeping" open={rest.some((a) => a.level === "bad")} summary={<h3 className="att-head">Model housekeeping <span className="muted">{rest.length}</span></h3>}>
          {list(rest, "Nothing to tidy.", "house")}
        </Fold>
      )}
      {shown("suggestions") && hints.length > 0 && (
        <Fold className="suggest" summary={`Suggestions (${hints.length})`}>
          {hints.map((a, i) => <div key={i} className="hint"><b>{a.what}</b> {a.says}</div>)}
        </Fold>
      )}
    </>
  );
}

/* How to read each view's drawing: its marks, each with its meaning. */

export const VIEWS = ["dynamics", "blocks", "process"] as const;
export type View = typeof VIEWS[number];

const LEGEND: Record<string, [string, string][]> = {
  dynamics: [
    ["stock (level)", "what accumulates; it changes only by its flows"],
    ["flow (rate)", "a pipe with its valve, into or out of a stock; the head shows which way"],
    ["connector, + / − / ?", "the cause rises, the effect rises above (+) or falls below (−) what it would have been; ? not known"],
    ["module", "a system closed: its connection points are what crosses its edge (Open draws its parts in place; Into draws it alone)"],
  ],
  blocks: [
    ["a block", "its function inside: C a controller, P a process; click it for its definition"],
    ["a system as one block", "C_name when it acts on another system's process, P_name when acted on"],
    ["r e u y d", "reference, error (r − y_m), control signal, output, disturbance; subscripts name the loop or the part"],
  ],
  process: [
    ["a box", "a state items entered, or an event about them; darker the more often"],
    ["a line", "one followed the other: how many times, or the median time between (Times)"],
  ],
};

/** What each view's drawing is called. */
export const LEGEND_TYPE: Record<string, string> = { dynamics: "stock and flow diagram", blocks: "block diagram", process: "process map" };

const GLYPH: Record<string, ReactNode> = {
  "stock (level)": <rect x={3} y={4} width={20} height={12} fill="none" stroke="var(--ink)" strokeWidth={1.4} />,
  "flow (rate)": <path d="M1,8 H24 M1,12 H24 M8,5 L13,10 L8,15 Z M18,5 L13,10 L18,15 Z" fill="none" stroke="var(--ink)" strokeWidth={1.2} />,
  "connector, + / − / ?": <path d="M3,15 Q12,2 22,8" fill="none" stroke="var(--ink)" strokeWidth={1.2} />,
  module: <rect x={2} y={3} width={22} height={14} rx={4} fill="none" stroke="var(--ink)" strokeWidth={1.2} />,
  "a block": <rect x={3} y={4} width={20} height={12} fill="none" stroke="var(--ink)" strokeWidth={1.2} />,
  "a system as one block": <rect x={2} y={3} width={22} height={14} fill="none" stroke="var(--ink)" strokeWidth={1.6} />,
  "a box": <rect x={2} y={4} width={22} height={12} rx={3} fill="none" stroke="var(--ink)" strokeWidth={1.2} />,
  "a line": <path d="M2,10 H20 M16,6 L22,10 L16,14" fill="none" stroke="var(--ink)" strokeWidth={2} />,
};

function Glyph({ k, v }: { k: string; v: string }) {
  return (
    <>
      {GLYPH[k] ? <svg width={26} height={20} aria-hidden="true">{GLYPH[k]}</svg> : <span className="sym">{k}</span>}
      <span>{GLYPH[k] ? `${k}: ` : ""}{v}</span>
    </>
  );
}

/** How to read a view's drawing: each of its marks and what it means. */
export function Legend({ view }: { view: string }) {
  return (
    <div className="legend" data-view={view}>
      {(LEGEND[view] || []).map(([k, v]) => <Glyph key={k} k={k} v={v} />)}
    </div>
  );
}

/** The feedback loops a stock and flow diagram (its graph, /api/graph?view=dynamics) draws, each with its polarity. */
export function FeedbackLoops({ g }: { g: any }) {
  const causal: any[] = g?.causalLoops || [];
  return (
    <>
      {!causal.length && <div className="muted">No feedback loops in view.</div>}
      {causal.map((c) => (
        <div key={c.name} className="looprow"><b>{c.polarity || "?"}</b> {c.name}{c.goal ? <span className="muted"> · closes {c.goal}</span> : null}</div>
      ))}
    </>
  );
}

/** How many feedback loops a stock and flow diagram draws, in words. */
export const feedbackCount = (g: any): string =>
  g?.loopCount ? `${g.loopCount.named} named, ${g.loopCount.minor} minor` : String((g?.causalLoops || []).length);

/** The control loops a block diagram (its graph, /api/graph?view=blocks) draws: each goal, its status, what it holds. */
export function ControlLoops({ g, onGoal }: { g: any; onGoal: (goal: string) => void }) {
  const loops = Object.entries(g?.loops || {});
  return (
    <>
      {!loops.length && <div className="muted">No control loops in view.</div>}
      {loops.map(([name, lp]: [string, any]) => (
        <button key={name} type="button" className="looprow" data-loop={name} onClick={() => onGoal(name)}>
          <b>{name}</b> <span className={`status s-${lp.status}`}>{lp.status}</span>
          <div className="sub">{lp.stock} {lp.setpoint}{lp.value != null ? `, now ${lp.value}` : ""}</div>
        </button>
      ))}
    </>
  );
}

/** Each closed system whose every goal holds, in its own sentence (/api/systems's quiet). */
export function QuietSystems({ systems, none }: { systems: any[]; none?: ReactNode }) {
  const quiet = (systems || []).filter((s) => s.quiet);
  return (
    <div className="quiet-systems">
      {!quiet.length && none}
      {quiet.map((s) => (
        <p key={s.name} className="quiet-line" data-system={s.name}><b>{s.name}</b>: {s.quiet}</p>
      ))}
    </div>
  );
}
