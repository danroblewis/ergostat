import { useEffect, useState, type ReactNode } from "react";
import { Mark, MARKS_DRAWN } from "./diagram/Blocks";
import { markLines, markWidth } from "./diagram/layout";

/* The lists a diagram is read with: the parts of the Diagram page's side list, and of a diagram's legend (draw:
   {legend: true}). (What asks for the owner's attention is a table of the model query's `attention` step.) */

/* How to read each view's drawing: its marks, each with its meaning. */

export const VIEWS = ["dynamics", "blocks", "process"] as const;
export type View = typeof VIEWS[number];

const LEGEND: Record<string, [string, string][]> = {
  dynamics: [
    ["stock (level)", "what accumulates; it changes only by its flows"],
    ["flow (rate)", "a pipe with its valve, into or out of a stock; the head shows which way"],
    ["unexplained (dashed)", "a stock's residual: what its known flows do not explain, to or from a cloud, inferred from the record, never declared"],
    ["found, not declared (dashed)", "what the structure finder inferred from the readings that the model lacks: a flow between two stocks, or a stock nobody measures (its box dashed); a hint the improver may propose, drawn solid once the model has it"],
    ["connector, + / − / ?", "the cause rises, the effect rises above (+) or falls below (−) what it would have been; ? not known"],
    ["open loop", "a goal's gap whose connector ends in a short open stub: nothing in the model acts on it, so no loop closes it, and no B is drawn"],
    ["module", "a system closed: its connection points are what crosses its edge (Open draws its parts in place; Into draws it alone)"],
    ["grey", "nothing moved in the window"],
  ],
  blocks: [
    ["a block", "its function inside: C a controller, P a process (1/s a stock, an integrator), G how a stock's flows follow their inputs, H a sensor; click it for its definition"],
    ["a system as one block", "C_name when it acts on another system's process, P_name when acted on; p×m its outputs by its inputs"],
    ["a summing junction", "+ or − at each input where it enters: e = r − y_m"],
    ["r e u y d q", "reference, error (r − y_m), control signal, output, disturbance, flow (a stock's input); y_m the output as measured; subscripts name the loop or the part"],
    ["grey", "nothing moved in the window"],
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
  "unexplained (dashed)": <path d="M1,8 H24 M1,12 H24" fill="none" stroke="var(--ink)" strokeWidth={1.2} strokeDasharray="4 3" />,
  "open loop": <g fill="none" stroke="var(--ink)" strokeWidth={1.2}><path d="M3,10 H19" /><circle cx={22} cy={10} r={2.6} /></g>,
  "connector, + / − / ?": <path d="M3,15 Q12,2 22,8" fill="none" stroke="var(--ink)" strokeWidth={1.2} />,
  module: <rect x={2} y={3} width={22} height={14} rx={4} fill="none" stroke="var(--ink)" strokeWidth={1.2} />,
  "a block": <rect x={3} y={4} width={20} height={12} fill="none" stroke="var(--ink)" strokeWidth={1.2} />,
  "a summing junction": <circle cx={13} cy={10} r={7} fill="none" stroke="var(--ink)" strokeWidth={1.2} />,
  "a system as one block": <rect x={2} y={3} width={22} height={14} fill="none" stroke="var(--ink)" strokeWidth={1.6} />,
  // (with the numbers: a part where nothing moved in the window, in the muted grey; activity.py)
  grey: <rect x={3} y={4} width={20} height={12} fill="none" stroke="var(--ancillary)" strokeWidth={1.4} />,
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

/* The Blocks view's marks (marks.py; docs/bible/proposals/block-symbols.md): a line for each mark the drawing has,
   in this order, drawn by the drawing's own renderer. */
const T = (tag: string, ...k: any[]) => [tag, ...k];
const F = T("mrow", T("mi", "f"), T("mo", "("), T("mo", "·"), T("mo", ")"));
const FHAT = T("mrow", T("mover", T("mi", "f"), T("mo", "^")), T("mo", "("), T("mo", "·"), T("mo", ")"));
const KI = T("msub", T("mi", "K"), T("mi", "i"));
export const MARK_LEGEND: [string, any, string][] = [
  ["resident", { math: T("mrow", T("mi", "f"), T("mo", "("), T("mi", "x"), T("mo", ","), T("mo", "·"), T("mo", ")")) },
    "reset (the arrow up into the box, and x0): a resident AI, its own map with memory x, reset to x0, its handoff note, at each handoff"],
  ["accumulate", { math: T("mrow", T("mo", "Σ"), T("mi", "f"), T("mo", "("), T("msub", T("mi", "e"), T("mi", "k")), T("mo", ")")) },
    "an agent stepping a setting by its goal's error alone: it adds up its own steps on the error, and the step is its own"],
  ["f", { math: F }, "an agent's own map (an AI run, a program, a person), not identified; what an AI run keeps is in the world it reads"],
  ["narrow", { math: FHAT }, "a narrow AI: a fitted map (the hat)"],
  ["decision", { math: T("mrow", FHAT, T("mo", "∈"), T("mo", "{"), T("mi", "k"), T("mo", "}")) }, "a decision: a fitted map onto its k fixed answers"],
  ["external", { math: F }, "with not identified above it: an external controller whose law nobody has identified or declared"],
  ["judge", { math: T("mrow", F, T("mo", "∈"), T("mo", "{"), T("mtext", "pass"), T("mo", ","), T("mtext", "fail"), T("mo", "}")) }, "a judge"],
  ["emit", { sketch: "impulses" }, "an impulse train: an event rule, an impulse at each event it says"],
  ["Kp", { math: T("msub", T("mi", "K"), T("mi", "p")) }, "a proportional gain (with − before it in a loop's row when its valve lowers the stock)"],
  ["PI", { math: T("mrow", T("msub", T("mi", "K"), T("mi", "p")), T("mo", "+"), KI, T("mo", "/"), T("mi", "s")) }, "a PI law, declared (in z, on two lines, when sampled)"],
  ["integral", { math: T("mrow", KI, T("mi", "z"), T("mo", "/"), T("mo", "("), T("mi", "z"), T("mo", "−"), T("mn", "1"), T("mo", ")")) },
    "integral action, stepped on each reading (its continuous equivalent on hover)"],
  ["delay", { math: T("msup", T("mi", "e"), T("mrow", T("mo", "−"), T("mi", "s"), T("mi", "τ"))) }, "a pure delay of τ"],
  ["filter", { math: T("mrow", T("mi", "α"), T("mo", "/"), T("mo", "("), T("mn", "1"), T("mo", "−"), T("mo", "("), T("mn", "1"), T("mo", "−"), T("mi", "α"), T("mo", ")"), T("msup", T("mi", "z"), T("mrow", T("mo", "−"), T("mn", "1"))), T("mo", ")")) }, "a filter: a level moved α of the way to each sample"],
  ["avg", { math: T("msub", T("mtext", "avg"), T("mi", "N")) }, "the mean of the last N samples"],
  ["difference", { math: T("mrow", T("mn", "1"), T("mo", "−"), T("msup", T("mi", "z"), T("mrow", T("mo", "−"), T("mi", "L")))) }, "a sample less the one L before"],
  ["relay", { sketch: "relay" }, "a relay with its band: on/off with hysteresis (ergostat's own keep-… relay wakes a goal's actuators: most AI loops read relay → f(·) → 1/s)"],
  ["ideal-relay", { sketch: "ideal-relay" }, "an ideal relay: on and off at one threshold (a comparator, an alarm, a timer)"],
  ["ideal-relay-mirror", { sketch: "ideal-relay-mirror" }, "an ideal relay, mirrored: on when its goal is met"],
  ["saturation", { sketch: "saturation" }, "a saturation: its input clamped (a limit; a declared HPA)"],
  ["rate-limit", { math: T("mtext", "rate limit") }, "rate limit: at most so much change a second"],
  ["deadzone", { sketch: "deadzone" }, "a dead zone: no step while the error is inside its band"],
  ["zoh", { sketch: "zoh" }, "a staircase: a zero-order hold (each value held for one period), a sample, a budget's levels"],
  ["lookup", { sketch: { points: [[0, 0], [1, 1], [2, 3], [3, 3.5]] } }, "a table, drawn through its own points (a lookup; a schedule against the clock)"],
  ["cusum", { sketch: "cusum" }, "CUSUM: a sum floored at 0 against its threshold h (dashed): a drift test"],
  ["counter", { math: T("mo", "Σ") }, "a counter"],
  ["anneal", { math: T("msup", T("mi", "c"), T("mi", "k")) }, "an annealing schedule, cooled by c each step"],
  ["select", { math: T("mtext", "max") }, "a select: the max, min or first of its inputs"],
  ["expr", { math: T("mrow", T("mn", "2"), T("mi", "a"), T("mo", "−"), T("mi", "b")) }, "an expression, written as it is (f(·) when too long for its box)"],
  ["sampler", { sketch: "switch" }, "a sampler's switch: closed once every T (on events: an impulse train; on a level: Δ or ↑)"],
];
const SOURCE_LINE = "above a block: identified (and when) when its law was fitted from the record, declared when the model states it as an assumption, not identified when nobody has; on hover, where each mark comes from (declared, identified or structural)";

/** How to read a view's drawing: each of its marks and what it means; for the Blocks view, a line for each block mark
 *  the drawing has (``marks``: their keys). */
export function Legend({ view, marks: given }: { view: string; marks?: Set<string> }) {
  // (a drawing whose answer the legend's panel does not hold, the Diagrams page's: the marks it says it drew)
  const [drawn, setDrawn] = useState<Set<string> | undefined>(undefined);
  useEffect(() => {
    if (view !== "blocks") return;
    const on = (e: Event) => setDrawn(new Set(String((e as CustomEvent<string>).detail || "").split(" ").filter(Boolean)));
    window.addEventListener(MARKS_DRAWN, on);
    return () => window.removeEventListener(MARKS_DRAWN, on);
  }, [view]);
  const marks = given && given.size ? given : drawn;
  const has = (k: string) => !!marks && (marks.has(k) || (k === "sampler" && marks.has("event-sampler")) ||
    (k === "lookup" && marks.has("schedule")));
  const lines = view === "blocks" ? MARK_LEGEND.filter(([k]) => has(k)) : [];
  return (
    <div className="legend" data-view={view}>
      {(LEGEND[view] || []).map(([k, v]) => <Glyph key={k} k={k} v={v} />)}
      {lines.length > 0 && (
        // (folded: the drawing keeps its room; a line for each mark it has, opened)
        <details className="legend-marks" style={{ gridColumn: "1 / -1" }}>
          <summary>What is written inside the blocks: {lines.length} mark{lines.length > 1 ? "s" : ""} in this drawing</summary>
          <div className="legend">
            {lines.map(([k, m, v]) => (
              <span key={k} className="legend-mark" data-legend-mark={k} style={{ display: "contents" }}>
                <svg width={Math.max(52, markWidth(m, 12) + 8)} height={m.math && markLines(m.math).lines.length > 1 ? 34 : 26} aria-hidden="true">
                  {m.sketch === "switch" ? <g transform="translate(8,13)"><path className="bd-line" d="M0,0 H9 M27,0 H36 M9,0 L25,-9" />
                    <circle className="bd-dot" cx={9} cy={0} r={1.8} /><circle className="bd-dot" cx={27} cy={0} r={1.8} /></g>
                    : <Mark m={m} cx={Math.max(52, markWidth(m, 12) + 8) / 2} cy={13} room={200} size={12} />}
                </svg>
                <span>{v}</span>
              </span>
            ))}
            <span /><span>{SOURCE_LINE}</span>
          </div>
        </details>
      )}
    </div>
  );
}


