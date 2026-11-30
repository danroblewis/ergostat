/* C9 Dynamics' drawing options (the Design Bible C9; spec/dashboards.py DIAGRAM_DRAW; the component sheet's Options):
   how a model query's dynamics answer is drawn, never what is selected (that is the query's steps). Plain functions,
   no React: each turns the answer into the graph drawn.
     loops        the feedback loops marked, each ↻ with its tag and its name muted (all, or names, tags or goals)
     subscript    an SD array, {flow, by}: one pipe a value of the field, from the panel's query with id subscript
     pending      a dashed frame, with words, for each projection that counts no stock or flow yet
     levels-only  the stocks and their levels alone (Level 1), each named without its chain's prefix
     layout       chain, or snake (rows turning back: snake.ts), with per-row stocks a row */
import { fmt } from "../../lib/format";
import type { Result } from "../../lib/query";

export interface DynamicsDraw {
  loops?: string[] | string;
  subscript?: { flow: string; by: string; query?: string; unit?: string };
  pending?: boolean;
  "levels-only"?: boolean;
  layout?: "chain" | "snake";
  "per-row"?: number;
}

/** A loop marked on the drawing: its tag (B1), its name, and the drawn parts it runs through. */
export interface LoopMark { id: string; tag: string; name: string; parts: string[] }

/** What a drawing option asks for, read from a panel's `draw:` (unknown keys left out). */
export function drawOf(v: unknown): DynamicsDraw {
  return v && typeof v === "object" ? (v as DynamicsDraw) : {};
}

const wanted = (v: DynamicsDraw["loops"]): string[] | "all" | null =>
  v == null ? null : v === "all" || (Array.isArray(v) && v.includes("all")) ? "all"
    : (Array.isArray(v) ? v : String(v).split(",")).map((x) => String(x).trim()).filter(Boolean);

/** The loops marked: those `loops` names (by name, tag or goal), or with `all` each that is not minor. */
export function loopMarks(g: any, loops: DynamicsDraw["loops"]): LoopMark[] {
  const want = wanted(loops);
  if (!want) return [];
  const ids = new Set((g?.nodes || []).map((n: any) => n.id));
  const drawnId = (t: string) => t.replace(/^term:/, "").replace(/^(stock|flow):/, (_m, k) => `${k}:`);
  return (g?.causalLoops || [])
    .filter((l: any) => (want === "all" ? !l.minor : want.some((w) => w === l.name || w === l.label || w === l.goal || w === l.shown)))
    .map((l: any) => ({ id: String(l.label || l.name), tag: String(l.label || l.polarity || ""), name: String(l.goal || l.shown || l.name),
      parts: (l.nodes || []).map(drawnId).filter((i: string) => ids.has(i)) }))
    .filter((m: LoopMark) => m.parts.length);
}

/** A subscript's elements: each value of its field with its number, from a series' labels (its last value) or a
 *  table's rows (the field's column, and the first number beside it). */
export function elementsOf(r: Result | undefined, by: string): { value: string; n: number | null }[] {
  if (!r || r.error) return [];
  if (Array.isArray(r.series)) {
    return r.series.map((s) => {
      const vs = (s.values || []).filter((x) => x != null) as number[];
      return { value: String(s.labels?.[by] ?? s.name), n: vs.length ? vs[vs.length - 1] : null };
    });
  }
  if (Array.isArray(r.rows) && Array.isArray(r.columns)) {
    const at = r.columns.findIndex((c) => c.name === by);
    const num = r.columns.findIndex((c, i) => i !== at && c.type === "number");
    if (at < 0) return [];
    return r.rows.map((row) => ({ value: String(row[at]), n: num >= 0 && row[num] != null ? Number(row[num]) : null }));
  }
  return [];
}

/** The flow named an SD array: one valve (and its cloud) a value of the field, each labelled with its value and its
 *  number; with no values read, the one valve, its label saying its field and that none is read yet. */
export function subscripted(g: any, s: DynamicsDraw["subscript"], answer: Result | undefined): any {
  if (!s?.flow || !s.by || !g?.nodes) return g;
  const vid = `flow:${s.flow}`;
  const valve = g.nodes.find((n: any) => n.id === vid);
  if (!valve) return g;
  const els = elementsOf(answer, s.by);
  const unit = s.unit ?? "/h";
  if (!els.length) {
    return { ...g, nodes: g.nodes.map((n: any) => (n.id === vid ? { ...n, subscript: { by: s.by, value: null } } : n)) };
  }
  const touching = g.edges.filter((e: any) => e.source === vid || e.target === vid);
  const cloudIds = new Set(touching.map((e: any) => (e.source === vid ? e.target : e.source)).filter((i: string) => i.startsWith("cloud:")));
  const nodes: any[] = [], edges: any[] = g.edges.filter((e: any) => !touching.includes(e));
  for (const n of g.nodes) {
    if (n.id !== vid && !cloudIds.has(n.id)) { nodes.push(n); continue; }
    if (cloudIds.has(n.id)) continue;
    // (the flow's block is said on the element it is, never on the others)
    els.forEach((el) => nodes.push({ ...n, id: `${vid}[${el.value}]`, flow: s.flow, block: n.block?.name === el.value ? n.block : undefined,
      subscript: { by: s.by, value: el.value }, rate: el.n, rateText: el.n == null ? "not read" : `${fmt(el.n)}${unit}` }));
  }
  for (const c of g.nodes.filter((n: any) => cloudIds.has(n.id))) els.forEach((el) => nodes.push({ ...c, id: `${c.id}[${el.value}]`, from: undefined }));
  const mine = (i: string, v: string) => (i === vid || cloudIds.has(i) ? `${i}[${v}]` : i);
  for (const e of touching) els.forEach((el) => edges.push({ ...e, id: `${e.id}[${el.value}]`, source: mine(e.source, el.value), target: mine(e.target, el.value) }));
  return { ...g, nodes, edges };
}

/** The common prefix of a chain's stock names, cut (tasks-provisioning → provisioning) where two or more share it. */
export function shortNames(names: string[]): Record<string, string> {
  const by: Record<string, string[]> = {};
  for (const n of names) { const i = n.indexOf("-"); if (i > 0 && i < n.length - 1) (by[n.slice(0, i + 1)] ||= []).push(n); }
  const out: Record<string, string> = {};
  for (const [p, ns] of Object.entries(by)) if (ns.length >= 2) for (const n of ns) out[n] = n.slice(p.length);
  return out;
}

/** Level 1: the stocks and their levels alone. Each valve left out, its two pipes one (no name, no rate);
 *  auxiliaries, information links and their stubs left out; each stock named without its chain's prefix. */
export function levelsOnly(g: any): any {
  const valve = (n: any) => n.kind === "valve" || n.kind === "disturbance";
  const keep = (n: any) => !(valve(n) || n.kind === "auxiliary" || (n.kind === "terminal" && n.role === "stub"));
  const short = shortNames(g.nodes.filter((n: any) => n.kind === "stock").map((n: any) => String(n.label)));
  const nodes = g.nodes.filter(keep).map((n: any) => (n.kind === "stock" ? { ...n, short: short[n.label] ?? n.short, level: true } : n));
  const ids = new Set(nodes.map((n: any) => n.id));
  const valves = new Set(g.nodes.filter(valve).map((n: any) => n.id));
  const pipes = g.edges.filter((e: any) => e.kind === "pipe");
  const edges = pipes.filter((e: any) => ids.has(e.source) && ids.has(e.target));
  for (const e of pipes) {                                   // the pipe into a valve, joined to the one out of it
    if (!valves.has(e.target) || !ids.has(e.source)) continue;
    for (const o of pipes) if (o.source === e.target && ids.has(o.target)) edges.push({ ...o, id: `${e.id}+${o.id}`, source: e.source, arrow: true });
  }
  return { ...g, nodes, edges, causalLoops: [] };
}

/** Each projection with no chain yet, as a frame to draw. */
export function withPending(g: any): any {
  const ps: any[] = g.pending || [];
  if (!ps.length) return g;
  return { ...g, nodes: [...g.nodes, ...ps.map((p) => ({ id: `pending:${p.projection}`, kind: "pending", label: p.projection,
    says: p.says, systems: p.system ? [p.system] : [] }))] };
}

/** The answer drawn as its options say: subscript first (it adds valves), then pending frames, then Level 1. */
export function drawnDynamics(g: any, draw: DynamicsDraw, beside?: Map<string, Result>): any {
  if (!g?.nodes) return g;
  let out = g;
  if (draw.subscript) out = subscripted(out, draw.subscript, beside?.get(draw.subscript.query || "subscript"));
  if (draw.pending) out = withPending(out);
  if (draw["levels-only"]) out = levelsOnly(out);
  return out;
}
