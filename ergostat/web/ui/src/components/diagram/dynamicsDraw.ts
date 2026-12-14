/* C9 Dynamics' drawing options (the Design Bible C9; spec/dashboards.py DIAGRAM_DRAW; the component sheet's Options):
   how a model query's dynamics answer is drawn, never what is selected (that is the query's steps). Plain functions,
   no React: each turns the answer into the graph drawn.
     loops        the feedback loops marked, each ↻ with its tag and its name muted (all, or names, tags or goals)
     subscript    an SD array, {flow, by: source}: one pipe a source, from the flow's rate by source in the answer
     pending      a dashed frame, with words, for each materialization that counts no stock or flow yet
     levels-only  the stocks and their levels alone (Level 1), each named without its chain's prefix
     per          every rate in one time unit (min, h or day), the number and /UNIT alone: the stocks say the material
     spark        level: each stock's level over the window drawn under it, stepped, with its range and value now
     layout       chain (chain.ts: the stock-and-flow chain, wrapped at the width), or snake (the same, wrapped at
                  per-row stocks a row, each row turning back) */
import { fmt } from "../../lib/format";

export interface DynamicsDraw {
  loops?: string[] | string;
  subscript?: { flow: string; by: string; unit?: string };
  pending?: boolean;
  "levels-only"?: boolean;
  layout?: "chain" | "snake";
  "per-row"?: number;
  per?: "min" | "h" | "day";
  spark?: "level";
  /** the Blocks view's: each signal's value now under its symbol (live, the default), or the symbols alone (none) */
  values?: "live" | "none";
}

const PER_HOUR = { min: 1 / 60, h: 1, day: 24 } as const;

/** Every flow's rate (the answer's, an hour) in one time unit: `9.1/min`, the unit said once a diagram. */
export function perUnit(g: any, per: DynamicsDraw["per"]): any {
  const k = per ? PER_HOUR[per] : undefined;
  if (k == null) return g;
  return { ...g, nodes: g.nodes.map((n: any) => ((n.kind === "valve" || n.kind === "disturbance") && typeof n.rate === "number"
    ? { ...n, rateText: `${fmt(n.rate * k)}/${per}` } : n)) };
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
  const all: any[] = g?.causalLoops || [];
  // a name matching a loop the drawing names (not minor) marks that one alone: never a minor sibling of the same goal
  const hits = (w: string) => { const m = all.filter((l) => w === l.name || w === l.label || w === l.goal || w === l.shown);
    const major = m.filter((l) => !l.minor); return major.length ? major : m; };
  const chosen = want === "all" ? all.filter((l) => !l.minor) : [...new Set(want.flatMap(hits))];
  return chosen
    .map((l: any) => ({ id: String(l.label || l.name), tag: String(l.label || l.polarity || ""), name: String(l.goal || l.shown || l.name),
      parts: (l.nodes || []).map(drawnId).filter((i: string) => ids.has(i)) }))
    .filter((m: LoopMark) => m.parts.length);
}

/** A subscript's elements: each value of its field with its rate, as the model query's answer reads the flow by it
 *  (its valve's `by`: `{source: [{value, rate}]}`, modelquery/answer.py by_source). */
export function elementsOf(valve: any, by: string): { value: string; n: number | null }[] {
  const got = valve?.by?.[by];
  return Array.isArray(got) ? got.map((x: any) => ({ value: String(x.value), n: x.rate == null ? null : Number(x.rate) })) : [];
}

/** The flow named an SD array: one valve (and its cloud) a value of the field, each labelled with its value and its
 *  number; with no values read, the one valve, its label saying its field and that none is read yet. */
export function subscripted(g: any, s: DynamicsDraw["subscript"]): any {
  if (!s?.flow || !s.by || !g?.nodes) return g;
  const vid = `flow:${s.flow}`;
  const valve = g.nodes.find((n: any) => n.id === vid);
  if (!valve) return g;
  const els = elementsOf(valve, s.by);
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

/** Each materialization with no chain yet, as a frame to draw: one of the model's, or one still being drafted (an
 *  ergostat.unexplained item, its name a link to it). */
export function withPending(g: any): any {
  const ps: any[] = g.pending || [];
  if (!ps.length) return g;
  return { ...g, nodes: [...g.nodes, ...ps.map((p) => ({ id: `pending:${p.materialization}`, kind: "pending", label: p.materialization,
    says: p.says, source: p.source, item: p.item, systems: p.system ? [p.system] : [] }))] };
}

/** The answer drawn as its options say: subscript first (it adds valves), then pending frames, then Level 1. */
export function drawnDynamics(g: any, draw: DynamicsDraw): any {
  if (!g?.nodes) return g;
  let out = g;
  if (draw.subscript) out = subscripted(out, draw.subscript);
  if (draw.per) out = perUnit(out, draw.per);
  if (draw.pending) out = withPending(out);
  if (draw["levels-only"]) out = levelsOnly(out);
  return out;
}

/* ---- spark: level (the Design Bible C9; design v5's proposal 1): under each stock its level over the window, stepped
   and in ink, at the stock's own width, its range and its value now in 11 px: the behaviour over time Sterman and
   Vensim set beside a stock, placed where the eye already is. Levels only: a flow keeps its rate on its valve. The
   strip is laid under the whole drawing (nothing else hangs there: what hangs under a stock keeps its place), each
   spark at its stock's x; stocks whose x overlap (a snake's rows) take a strip row each. Drawn from the answer's own
   points (a stock's `points`, [t, v]): no query beside it. */

/** A spark's room: its line's height, the 11 px line of its range and value under it, the gap above the strip, a
 *  strip row's pitch. */
export const SPARK = { H: 26, TEXT: 14, GAP: 10, ROW: 52 };

/** A spark placed: the stock it is of, and where it is drawn. */
export interface SparkPlace { id: string; stock: string; x: number; y: number; width: number; height: number }

type Box = { id: string; x: number; y: number; width: number; height: number };

/** Each stock's spark placed under the layout: the strip's rows filled in the stocks' order (top to bottom, left to
 *  right), a spark that would overlap one already in a row going to the next. The layout's height grows by the strip. */
export function sparkPlaces(lay: { children: Box[]; height: number }, g: any): { places: SparkPlace[]; height: number } {
  const kinds: Record<string, string> = Object.fromEntries((g?.nodes || []).map((n: any) => [n.id, n.kind]));
  const stocks = lay.children.filter((c) => kinds[c.id] === "stock").sort((a, b) => a.y - b.y || a.x - b.x);
  const top = lay.height + SPARK.GAP;
  const rows: { x0: number; x1: number }[][] = [];
  const places: SparkPlace[] = [];
  for (const c of stocks) {
    let r = rows.findIndex((row) => row.every((s) => c.x + c.width + 12 <= s.x0 || c.x >= s.x1 + 12));
    if (r < 0) { rows.push([]); r = rows.length - 1; }
    rows[r].push({ x0: c.x, x1: c.x + c.width });
    places.push({ id: `spark:${c.id}`, stock: c.id, x: c.x, y: top + r * SPARK.ROW, width: c.width, height: SPARK.H + SPARK.TEXT });
  }
  return { places, height: places.length ? top + rows.length * SPARK.ROW : lay.height };
}

/** The layout with room for the sparks: each placed as a child of its own (so Fit takes it in), the height grown. */
export function withSparks<L extends { children: Box[]; height: number }>(lay: L, g: any): L {
  const { places, height } = sparkPlaces(lay, g);
  return places.length ? { ...lay, children: [...lay.children, ...places], height } : lay;
}

/** A level's stepped line in a box w × h: each reading held until the next, to the box's right edge (now). Its least
 *  and most (the scale; a level that never moved drawn at the middle) and its last. None: no point read. */
export function levelSpark(points: unknown, w: number, h: number): { d: string; lo: number; hi: number; last: number } | null {
  const ps = (Array.isArray(points) ? points : [])
    .filter((p: any) => Array.isArray(p) && p[1] != null && Number.isFinite(Number(p[0])) && Number.isFinite(Number(p[1])))
    .map((p: any) => [Number(p[0]), Number(p[1])] as [number, number]).sort((a, b) => a[0] - b[0]);
  if (!ps.length) return null;
  const vs = ps.map((p) => p[1]);
  const lo = Math.min(...vs), hi = Math.max(...vs);
  const t0 = ps[0][0], t1 = ps[ps.length - 1][0];
  const X = (t: number) => (t1 > t0 ? ((t - t0) / (t1 - t0)) * w : 0);
  const Y = (v: number) => (hi > lo ? h - 1 - ((v - lo) / (hi - lo)) * (h - 2) : h / 2);
  let d = `M${X(ps[0][0]).toFixed(1)},${Y(ps[0][1]).toFixed(1)}`;
  for (let i = 1; i < ps.length; i++) d += `H${X(ps[i][0]).toFixed(1)}V${Y(ps[i][1]).toFixed(1)}`;
  return { d: `${d}H${w}`, lo, hi, last: vs[vs.length - 1] };
}
