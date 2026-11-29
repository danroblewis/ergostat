import { useEffect, useState } from "react";
// @ts-ignore: the bundled build has the API's types
import ELK from "elkjs/lib/elk.bundled.js";
import { formatValue, parseUnit } from "./numbers";
import { Legend } from "./FormView";
import type { Note } from "./frame";
import { whenText } from "./frame";

/* A graph of one named kind (ported from the 2026-11-22 page: plots-graph.js): nodes and edges, laid out by ELK
   (layered for every kind but impact, radial). One layout is kept for each set of nodes and edges, so a refresh that
   changes only values moves no node. What a node or an edge holds is said on hover; one that holds others says how
   many; an unhealthy one is marked; an edge only declared (never seen) is dashed, one whose wait is met is muted,
   and the critical path is heavy. When a route through two edges is not evidence (paths_real false), it says so. */

const elk = new (ELK as any)();
const ALGORITHM: Record<string, string> = { process: "layered", conformance: "layered", dependency: "layered", wait_for: "layered",
  service: "layered", lineage: "layered", impact: "radial" };
const NODE_W = 112, NODE_H = 30, KEPT = 16, LABEL = 15;
const laid = new Map<string, Promise<any>>();

function layoutOf(r: any): Promise<any> {
  const n = r.nodes, e = r.edges, key = JSON.stringify([r.kind, n.id, e.source, e.target]);
  if (!laid.has(key)) {
    const at = new Map(n.id.map((id: string, i: number) => [id, `n${i}`]));
    const graph = { id: "root", layoutOptions: { "elk.algorithm": ALGORITHM[r.kind] || "layered", "elk.direction": "RIGHT",
      "elk.spacing.nodeNode": "16", "elk.layered.spacing.nodeNodeBetweenLayers": "34" },
    children: n.id.map((_: string, i: number) => ({ id: `n${i}`, width: NODE_W, height: NODE_H })),
    edges: e.id.map((_: string, i: number) => ({ id: `e${i}`, sources: [at.get(e.source[i])], targets: [at.get(e.target[i])] })) };
    laid.set(key, elk.layout(graph));
    while (laid.size > KEPT) laid.delete(laid.keys().next().value!);
  }
  return laid.get(key)!;
}

const short = (t: unknown) => (String(t).length > LABEL ? `${String(t).slice(0, LABEL - 1)}…` : String(t));
function words(r: any, part: "nodes" | "edges", i: number): string {
  const x = r[part], label = (id: string) => r.nodes.label?.[r.nodes.id.indexOf(id)] ?? id;
  const out = [part === "nodes" ? (x.label?.[i] ?? x.id[i]) : `${label(x.source[i])} → ${label(x.target[i])} (${x.relation?.[i]}, ${x.evidence?.[i]})`];
  if ((x.holds?.[i] || 1) > 1) out.push(`holds ${x.holds[i]}`);
  if (x.n?.[i] != null) out.push(`n ${x.n[i]}`);
  for (const f of x.fields || []) {
    if (f.values[i] == null) continue;
    const who = x.worst?.[i]?.[f.name];
    out.push(`${f.name} ${formatValue(f.values[i], parseUnit(f.unit))}${who ? ` (the worst, ${who})` : ""}`);
  }
  if (part === "edges" && x.last_seen) out.push(x.last_seen[i] == null ? "not seen in this window" : `last seen ${whenText(x.last_seen[i])}`);
  return out.join(" · ");
}
const marked = (x: any, name: string, i: number) => (x.fields || []).some((f: any) => f.name === name && f.values[i] > 0);

export default function GraphForm({ result, label }: { result: any; label: string }) {
  const [lay, setLay] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [readout, setReadout] = useState("");
  useEffect(() => {
    let alive = true;
    layoutOf(result).then((l) => { if (alive) { setLay(l); setError(null); } }, (e) => { if (alive) setError(String(e?.message || e)); });
    return () => { alive = false; };
  }, [result]);
  const n = result.nodes, e = result.edges;
  const notes: Note[] = [];
  if (!result.semantics?.paths_real) notes.push({ text: "A route through two lines is not evidence that anything took it" });
  if ((e.evidence || []).includes("declared") && result.kind !== "dependency") notes.push({ text: "dashed: declared, not seen in this window", mark: { line: { dash: "3 2" } } });
  if ((e.relation || []).includes("met")) notes.push({ text: "muted: what it waited on is finished", mark: { line: { opacity: 0.4 } } });
  if (n.id.some((_: string, i: number) => marked(n, "critical", i))) notes.push({ text: "heavy: the critical path", mark: { line: { width: 3 } } });
  if (error) return <p className="panel-message-text">The graph could not be laid out: {error}</p>;
  const at: Record<string, [number, number]> = {};
  lay?.children?.forEach((c: any, i: number) => { at[n.id[i]] = [c.x, c.y]; });
  const mid = (id: string) => [at[id][0] + NODE_W / 2, at[id][1] + NODE_H / 2];
  const model = { nodes: n.id.length, edges: e.id.length, at, notes: notes.map((x) => x.text) };
  return (
    <figure className="plot-fig plot-form plot-graph" data-form="graph" data-paints={lay ? 1 : 0} data-model={JSON.stringify(model)} aria-label={label}>
      <p className="plot-readout muted small" aria-live="polite">{readout || " "}</p>
      <div className="plot-form-body">
        <div className="panel-plot"><div className="graph-panel" role="img" aria-label={label}>
          {lay && (
            <svg className="graph-svg" viewBox={`-4 -4 ${(lay.width || NODE_W) + 8} ${(lay.height || NODE_H) + 8}`} preserveAspectRatio="xMidYMid meet">
              <defs><marker id="graph-arrow" viewBox="0 0 8 8" refX={7} refY={4} markerWidth={7} markerHeight={7} orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="graph-arrow" /></marker></defs>
              {(lay.edges || []).map((le: any, i: number) => {
                const sec = le.sections?.[0];
                const pts = sec ? [sec.startPoint, ...(sec.bendPoints || []), sec.endPoint].map((p: any) => [p.x, p.y]) : [mid(e.source[i]), mid(e.target[i])];
                const cls = ["graph-edge", e.evidence?.[i] === "declared" && result.kind !== "dependency" ? "is-declared" : "", e.relation?.[i] === "met" ? "is-met" : "",
                  marked(e, "critical", i) ? "is-critical" : ""].filter(Boolean).join(" ");
                const [hx, hy] = pts[Math.floor(pts.length / 2)];
                return (
                  <g key={e.id[i]} className={cls} data-id={e.id[i]} data-holds={e.holds?.[i] || 1} onPointerEnter={() => setReadout(words(result, "edges", i))}>
                    <path d={`M${pts.map((p: number[]) => p.join(",")).join(" L")}`} markerEnd="url(#graph-arrow)" />
                    <title>{words(result, "edges", i)}</title>
                    {(e.holds?.[i] || 1) > 1 && <text x={hx} y={hy - 3} className="graph-holds">{`×${e.holds[i]}`}</text>}
                  </g>
                );
              })}
              {n.id.map((id: string, i: number) => {
                const holds = n.holds?.[i] || 1, [x, y] = at[id] || [0, 0];
                const cls = ["graph-node", n.health?.[i] === "unhealthy" ? "is-unhealthy" : "", marked(n, "critical", i) ? "is-critical" : "",
                  holds > 1 ? "is-group" : ""].filter(Boolean).join(" ");
                return (
                  <g key={id} className={cls} data-id={id} data-holds={holds} transform={`translate(${x},${y})`} onPointerEnter={() => setReadout(words(result, "nodes", i))}>
                    <rect width={NODE_W} height={NODE_H} rx={holds > 1 ? 9 : 3} />
                    <text x={6} y={NODE_H / 2 + 4}>{short(n.label?.[i] ?? id) + (holds > 1 ? ` (${holds})` : "")}</text>
                    <title>{words(result, "nodes", i)}</title>
                  </g>
                );
              })}
            </svg>
          )}
        </div></div>
        <Legend built={{ paint: () => {}, notes }} />
      </div>
    </figure>
  );
}
