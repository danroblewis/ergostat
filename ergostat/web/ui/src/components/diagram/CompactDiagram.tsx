import { useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { diagramHref } from "../../lib/hrefs";
import { usePanelAnswer } from "../panels/shared";
import { DiagramCanvas } from "./DiagramCanvas";
import { graphOf, type ViewKey } from "./useLayout";

/* A diagram small enough for a dashboard's cell (a diagram panel with `compact: true`, a system's Overview's three):
   the view simplified so it reads at that size, drawn whole, and every part a way into the full diagram. The Dynamics
   view keeps its stocks, flows and clouds (its auxiliaries and connectors left out: the stocks and what fills and
   drains them), each subsystem closed; the Blocks view its loops, alike; the Process view its states map (its busiest two projections). No controls: a click on a part
   (or "Open") goes to the system's Diagrams in that view, around that part. */

/** The graph with only what a small drawing of `view` keeps. */
export function simplified(g: any, view: ViewKey): any {
  if (!g || view !== "dynamics") return g;
  const gone = new Set<string>(g.nodes.filter((n: any) => n.kind === "auxiliary").map((n: any) => n.id));
  return {
    ...g,
    nodes: g.nodes.filter((n: any) => !gone.has(n.id)),
    edges: g.edges.filter((e: any) => e.kind === "pipe" && !gone.has(e.source) && !gone.has(e.target)),
    compact: true,
  };
}

const MOST = 2;                    // projections a small process map draws
const PART: Record<string, string> = { stock: "stock", valve: "flow", disturbance: "flow", block: "block" };

export function CompactDiagram({ view, system }: { view: ViewKey; system: string }) {
  const navigate = useNavigate();
  // its subsystems closed, each one box: what the system itself holds, legible at a cell's size
  const first = usePanelAnswer<any>("graph", view === "process" ? { view, system } : { view, system, open: "-" }, 15000);
  // the Process view: its busiest projections alone (MOST), when it has more, so each map is legible
  const ks: any[] = view === "process" ? graphOf(view, first.data)?.projections || [] : [];
  const busiest = ks.length > MOST ? [...ks].sort((a, b) => (b.items || 0) - (a.items || 0)).slice(0, MOST).map((k) => k.name).join(",") : "";
  const fewer = usePanelAnswer<any>(busiest ? "graph" : null, { view, system, projections: busiest }, 15000);
  const got = busiest && fewer.data ? fewer : first;
  const g = useMemo(() => simplified(graphOf(view, got.data), view), [got.data, view]);
  const full = diagramHref({ view, system });
  const acts = useMemo(() => ({
    pick: (n: any) => {
      const kind = PART[n?.kind];
      const name = String(n?.id || "").split(":").slice(1).join(":");
      navigate(kind && name && view !== "process" ? diagramHref({ view, system, around: `${kind}/${name}` }) : full);
    },
    toggleSystem: () => navigate(full),
    drill: (name: string) => navigate(diagramHref({ view, system: name })),
    sel: null,
  }), [navigate, full, view, system]);
  return (
    <div className="diagram-compact" data-view={view}>
      <DiagramCanvas g={g} view={view} acts={acts} scope={`compact|${view}|${system}`} fitTop={8}
        waiting={got.error ? `The server is not answering (${got.error.message}).` : "Loading…"} />
    </div>
  );
}
export default CompactDiagram;
