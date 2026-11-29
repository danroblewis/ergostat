/* A diagram reduced, to read at a dashboard cell's size (a diagram panel's `compact: true`: a system's Overview's
   three): the same graph, drawn by the same drawing, with less on it. Plain functions, no React.
   - Dynamics: its stocks, flows (pipes, valves, clouds) and closed systems alone: no auxiliaries, goals' desired and
     gap parts, or information links (connectors).
   - Blocks: its blocks and wires, without the signals' names on the wires.
   - Process: its states and moves, without the numbers on the moves (each state keeps its own count).
   What ergostat's own subsystems hold is left out by the server (`internal=hide`). */
import type { ViewKey } from "./useLayout";

const FLOWS = new Set(["stock", "valve", "disturbance", "cloud", "system", "terminal"]);

export function reduced(g: any, view: ViewKey): any {
  if (!g?.nodes) return g;
  if (view === "dynamics") {
    const nodes = g.nodes.filter((n: any) => FLOWS.has(n.kind));
    const ids = new Set(nodes.map((n: any) => n.id));
    // a closed system keeps its connection points for the flows alone
    const kept = nodes.map((n: any) => (n.kind === "system" ? { ...n, ports: (n.ports || []).filter((p: any) => FLOWS.has(p.kind)) } : n));
    return { ...g, nodes: kept, edges: g.edges.filter((e: any) => e.kind === "pipe" && ids.has(e.source) && ids.has(e.target)), causalLoops: [] };
  }
  if (view === "blocks") return { ...g, edges: g.edges.map((e: any) => ({ ...e, signal: undefined })) };
  return g;
}

/** The Process view's numbers on its moves: none when reduced. */
export const reducedShow = (view: ViewKey, show: string) => (view === "process" ? "none" : show);
