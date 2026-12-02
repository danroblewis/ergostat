import { type ReactNode } from "react";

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

/** How to read a view's drawing: each of its marks and what it means. */
export function Legend({ view }: { view: string }) {
  return (
    <div className="legend" data-view={view}>
      {(LEGEND[view] || []).map(([k, v]) => <Glyph key={k} k={k} v={v} />)}
    </div>
  );
}


