/* A drawing's parts that are not connected, found by graph analysis (invariant 8: "disconnected parts are found by
   graph analysis, never separated by declaration"). The owner, 2026-12-06, of the Overview's diagrams: "If there are 2
   completely separate non-connected stocks-and-flows diagrams, why aren't they rendered as separate panels?" and, of
   the control loops, "at least 3 distinct feedback loops could be rendered separately", and of the collectors drawn as
   blocks wired to nothing: "a function block with no input and no output, so what is it? does it belong there?".

   Pure: an answer's nodes and edges in, its parts out. The solver makes each part a panel of its own (the diagram's
   query and `draw: {part: K}`); the diagram panel draws only that part (DiagramPanel: the same function, so the two
   agree). A node wired to nothing is either blank (a cloud, a collector, an input or output alone: nothing of how the
   system works) and left out, named in a line under the drawing; or a thing with readings of its own (a stock, a
   subsystem's box), gathered into one last part, "the rest". */

type Node = { id: string; kind?: string; role?: string; label?: string; parent?: string | null };
type Edge = { source?: string; target?: string; from?: string; to?: string };

export interface DrawingPart {
  /** its nodes' ids */
  nodes: string[];
  /** what it is about, in a few words (a loop's goal, a subsystem's name, its stocks) */
  label: string;
  /** the rest: content wired to nothing, gathered */
  rest?: boolean;
}

export interface DrawingParts {
  parts: DrawingPart[];
  /** blank nodes wired to nothing: left out of every part */
  loose: { id: string; label: string; role: string }[];
}

/** A node that says nothing of how the system works when it is wired to nothing. */
const blank = (n: Node) => n.kind === "cloud" || n.role === "collector" || n.role === "sampler" || n.kind === "input" || n.kind === "output" || n.kind === "term";

const word = (n: Node | undefined) => (n ? String(n.label || n.id).replace(/^(r|y|Σ)\s+/, "") : "");

/** The parts of a drawing (dynamics, control or process: nodes and edges), the largest first. */
export function partsOf(answer: unknown): DrawingParts {
  const a = (answer || {}) as { nodes?: Node[]; edges?: Edge[] };
  const nodes = Array.isArray(a.nodes) ? a.nodes : [];
  const edges = Array.isArray(a.edges) ? a.edges : [];
  const ids = new Set(nodes.map((n) => String(n.id)));
  const up = new Map<string, string>(nodes.map((n) => [String(n.id), String(n.id)]));
  const find = (x: string): string => { let r = x; while (up.get(r) !== r) r = up.get(r)!; up.set(x, r); return r; };
  const join = (x: string, y: string) => { if (!ids.has(x) || !ids.has(y)) return; const a1 = find(x), b1 = find(y); if (a1 !== b1) up.set(a1 < b1 ? b1 : a1, a1 < b1 ? a1 : b1); };
  const degree = new Map<string, number>();
  for (const e of edges) {
    const s = String(e.source ?? e.from ?? ""), t = String(e.target ?? e.to ?? "");
    join(s, t);
    degree.set(s, (degree.get(s) || 0) + 1);
    degree.set(t, (degree.get(t) || 0) + 1);
  }
  for (const n of nodes) if (n.parent && ids.has(String(n.parent))) { join(String(n.id), String(n.parent)); degree.set(String(n.id), (degree.get(String(n.id)) || 0) + 1); }
  const groups = new Map<string, Node[]>();
  for (const n of nodes) { const r = find(String(n.id)); groups.set(r, [...(groups.get(r) || []), n]); }
  const parts: DrawingPart[] = [];
  const rest: Node[] = [];
  const loose: DrawingParts["loose"] = [];
  for (const g of groups.values()) {
    if (g.length === 1 && !degree.get(String(g[0].id))) {
      if (blank(g[0])) loose.push({ id: String(g[0].id), label: word(g[0]), role: String(g[0].role || g[0].kind || "") });
      else rest.push(g[0]);
      continue;
    }
    parts.push({ nodes: g.map((n) => String(n.id)), label: labelOf(g, degree) });
  }
  parts.sort((x, y) => y.nodes.length - x.nodes.length || (x.nodes[0] < y.nodes[0] ? -1 : 1));
  // (content wired to nothing: one last part, unless it is all there is)
  if (rest.length) parts.push({ nodes: rest.map((n) => String(n.id)), label: rest.map(word).filter(Boolean).slice(0, 3).join(", "), rest: true });
  loose.sort((x, y) => (x.id < y.id ? -1 : 1));
  return { parts, loose };
}

/** What a part is about: a control loop's goal (its comparator's), a subsystem's name, else its stocks, else its most
 *  wired node. */
function labelOf(g: Node[], degree: Map<string, number>): string {
  const sums = g.filter((n) => n.kind === "sum" || n.role === "comparator").map((n) => String(n.id).replace(/^sum:/, ""));
  if (sums.length) return sums.slice(0, 2).join(", ");
  const subs = g.filter((n) => n.role === "subsystem" || n.kind === "system").map(word);
  if (subs.length) return subs.slice(0, 2).join(", ");
  const stocks = g.filter((n) => n.kind === "stock").map(word);
  if (stocks.length) return stocks.slice(0, 2).join(", ");
  const top = [...g].sort((x, y) => (degree.get(String(y.id)) || 0) - (degree.get(String(x.id)) || 0) || (String(x.id) < String(y.id) ? -1 : 1))[0];
  return word(top);
}

/** The answer with only one part drawn (its nodes and the edges between them), and its loose nodes left out. `part`:
 *  the part's index (partsOf's order); none: every part, the loose left out. */
export function drawingPart<T>(answer: T, part?: number): T {
  const a = answer as unknown as { nodes?: Node[]; edges?: Edge[] };
  if (!a || !Array.isArray(a.nodes)) return answer;
  const { parts, loose } = partsOf(a);
  const keep = part == null ? new Set(parts.flatMap((p) => p.nodes)) : new Set(parts[part]?.nodes || []);
  if (part == null && !loose.length) return answer;
  const ok = (id: unknown) => keep.has(String(id));
  return { ...(answer as object), nodes: a.nodes.filter((n) => ok(n.id)),
    edges: (a.edges || []).filter((e) => ok(e.source ?? e.from) && ok(e.target ?? e.to)) } as unknown as T;
}

/** A line naming the loose nodes left out of a drawing ("10 collectors wired to nothing here: ec2-feed, ..."), none
 *  when there are none. */
export function looseLine(loose: DrawingParts["loose"]): string | null {
  if (!loose.length) return null;
  const by = new Map<string, string[]>();
  for (const l of loose) by.set(l.role, [...(by.get(l.role) || []), l.label]);
  const said = [...by].map(([role, ls]) => {
    const what = role === "collector" ? (ls.length > 1 ? "collectors" : "collector") : role === "cloud" ? (ls.length > 1 ? "sources and sinks" : "source or sink")
      : ls.length > 1 ? `${role}s` : role;
    const names = ls.filter(Boolean);
    return `${ls.length} ${what}${names.length ? `: ${names.slice(0, 6).join(", ")}${names.length > 6 ? ", …" : ""}` : ""}`;
  });
  return `Left out, wired to nothing here: ${said.join("; ")}.`;
}

/** A drawing's layers (its longest path, the feedback edges cut by a depth-first walk in its nodes' order) and the most
 *  parts in one layer: what its laid-out size is estimated from (lib/vocabulary drawingSizeOf; critic.py layered_of,
 *  the same). */
export function layeredOf(answer: unknown): { layers: number; breadth: number } | null {
  const a = (answer || {}) as { nodes?: Node[]; edges?: Edge[] };
  if (!Array.isArray(a.nodes) || !Array.isArray(a.edges)) return null;
  const ids = a.nodes.map((n) => String(n.id));
  if (!ids.length || !a.edges.length) return null;
  const known = new Set(ids);
  const out = new Map<string, string[]>(ids.map((i) => [i, []]));
  for (const e of a.edges) {
    const s = String(e.source ?? e.from), t = String(e.target ?? e.to);
    if (known.has(s) && known.has(t) && s !== t) out.get(s)!.push(t);
  }
  const state = new Map<string, number>();
  const dag = new Map<string, string[]>(ids.map((i) => [i, []]));
  for (const root of ids) {
    if (state.has(root)) continue;
    const stack: [string, number][] = [[root, 0]];
    state.set(root, 1);
    while (stack.length) {
      const top = stack[stack.length - 1];
      const nexts = out.get(top[0])!;
      if (top[1] >= nexts.length) { state.set(top[0], 2); stack.pop(); continue; }
      const v = nexts[top[1]++];
      if (state.get(v) === 1) continue;
      dag.get(top[0])!.push(v);
      if (!state.has(v)) { state.set(v, 1); stack.push([v, 0]); }
    }
  }
  // (depths by a reverse topological order of the cut graph)
  const seen = new Set<string>(), order: string[] = [];
  for (const root of ids) {
    if (seen.has(root)) continue;
    const stack: [string, number][] = [[root, 0]];
    seen.add(root);
    while (stack.length) {
      const top = stack[stack.length - 1];
      const nexts = dag.get(top[0])!;
      if (top[1] >= nexts.length) { order.push(top[0]); stack.pop(); continue; }
      const v = nexts[top[1]++];
      if (!seen.has(v)) { seen.add(v); stack.push([v, 0]); }
    }
  }
  // (a system's box, drawn open with its own words and readings, is about three layers wide)
  const wide = new Set(a.nodes.filter((n) => n.kind === "system").map((n) => String(n.id)));
  const depth = new Map<string, number>();
  for (const i of order) depth.set(i, (wide.has(i) ? 3 : 1) + Math.max(0, ...dag.get(i)!.map((v) => depth.get(v) ?? 0)));
  const per = new Map<number, number>();
  for (const [i, d] of depth) per.set(d - (wide.has(i) ? 2 : 0), (per.get(d - (wide.has(i) ? 2 : 0)) || 0) + 1);
  return { layers: Math.max(...depth.values()), breadth: Math.max(...per.values()) };
}
