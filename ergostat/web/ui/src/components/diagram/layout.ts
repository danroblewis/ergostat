/* The three views' layouts, with ELK (layered): plain TypeScript, no DOM. What React draws is what these return:
   { children: [{id, x, y, width, height, labels}], edges: [{id, sections}], width, height, hulls }.
   Ported in spirit from layouts.js, dynamics.js (sizes), blocks.js (bdSize) and process.js (pmLayoutKind); not the
   old page's anchors, satellites, wrapping or libavoid routing (see the README in this folder). */
// @ts-ignore: the bundled build has the API's types
import ELK from "elkjs/lib/elk.bundled.js";
import { textWidth, wrapWords, CH } from "./geom";
import { layoutChain } from "./chain";
import { dur } from "../../lib/format";

const elk = new (ELK as any)();

export interface Placed { id: string; x: number; y: number; width: number; height: number; labels?: any[]; ports?: any[] }
export interface Layout { children: Placed[]; edges: any[]; width: number; height: number; hulls: Hull[] }
export interface Hull { name: string; x: number; y: number; width: number; height: number }

const TIGHT = {
  "elk.layered.spacing.nodeNodeBetweenLayers": "56", "elk.spacing.nodeNode": "28", "elk.spacing.edgeNode": "14",
  "elk.spacing.componentComponent": "40",
};
const BASE = {
  "elk.algorithm": "layered", "elk.direction": "RIGHT", "elk.edgeRouting": "ORTHOGONAL",
  "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX", "elk.portConstraints": "FIXED_SIDE", ...TIGHT,
};

/* ---- the Dynamics view's parts (dynamics.js: sdSize, systemSize) */
export const SYS_TOP = 70, SYS_ROW = 20;
export const UPKEEP = "ergostat's upkeep of this model, not the system";
export const nameOf = (n: any): string => n?.short || n?.label || "";

export function sdValue(n: any): string {
  if (n.role === "desired" || n.role === "gap") return n.valueText || "–";
  if (n.bare || n.role === "decision") return "";
  const v = n.valueText && n.valueText !== "?" ? n.valueText : "–";
  return n.unit ? `${v} ${n.unit}` : v;
}
export const sdNoUnit = (n: any) => n.kind === "stock" && !n.bare && !(n.unit || "").trim();
export function sdAuxLines(n: any): string[] {
  if (n.role === "decision") return [nameOf(n)];
  return [nameOf(n), sdValue(n), n.exogenous ? "(exogenous)" : null].filter(Boolean) as string[];
}
/** A gap nothing acts on (an open loop): its connector out drawn and ending in a short open stub, Sterman's way, with
 *  no loop marker; never said in words at the gap (the legend says it once). The stub's room above the gap's words. */
export const SD_STUB = 16;
/** The rung's word, as a flow's label says who moves it ("program block ec2-feed": invariant 4, never just "agent"). */
export const RUNG_WORD: Record<string, string> = { person: "person", ai: "AI", "narrow-ai": "narrow AI", decision: "decision", program: "program", rule: "rule" };
/** One short line of a flow's label (v1's proposal 9: name; rung word and block; rate, never a " · " chain). */
export interface SdLine { text: string; kind: "name" | "block" | "value" | "muted"; rung?: string; block?: string }
const line = (text: string, kind: SdLine["kind"]): SdLine => ({ text, kind });
/** A flow's name, as an SD array's element says its field: NAME[FIELD: VALUE], or NAME[FIELD] for the whole array. */
export function sdFlowName(n: any): string {
  const s = n.subscript;
  return s ? `${nameOf(n)}[${s.value == null ? s.by : `${s.by}: ${s.value}`}]` : nameOf(n);
}
/** The lines under a part: a flow's name, its rung word and block, its rate, each a line of its own. */
export function sdLabelLines(n: any): SdLine[] {
  if (n.kind === "valve" || n.kind === "disturbance") {
    if (n.bare) return [line(sdFlowName(n), "name")];
    const b = n.block?.name ? [{ text: `${RUNG_WORD[n.block.rung] || n.block.rung || ""} block ${n.block.name}${n.block.stand_in ? " (its free stand-in)" : ""}`.trim(), kind: "block" as const,
      rung: RUNG_WORD[n.block.rung] || n.block.rung || "", block: n.block.name }] : [];
    const rate = n.subscript && n.subscript.value == null ? line(`no ${n.subscript.by} read yet`, "muted")
      : line(n.rate == null && !n.subscript ? "not measured" : n.rateText || "not measured", "value");
    // a stock's residual: inferred from the record, never declared (invariant 11), said so under its name
    // a disturbance estimated from its stock is that residual, named: "estimated from STOCK" under it
    const inf = n.inferred ? [line(n.residual ? "inferred: not explained by its flows" : n.how || "estimated", "muted")] : [];
    return [line(sdFlowName(n), "name"), ...b, ...inf, rate];
  }
  if (n.kind === "cloud" && n.beyond) return [line(`<${n.beyond}>`, "muted")];
  if (n.kind === "cloud" && n.from) return [line(`from ${n.from}`, "muted")];
  return [];
}
/** A stock's short lines under its level (at most two): its goal's setpoint. */
export function sdStockLines(n: any): string[] {
  if (n.level || n.bare) return [];
  return (n.goals || []).slice(0, 2).map((x: any) => `goal ${x.name}: ${x.setpoint}`);
}
/** A stock's level and its unit, apart (the level drawn large, the unit muted beside it). */
export function sdLevel(n: any): { v: string; unit: string } {
  return { v: n.valueText && n.valueText !== "?" ? n.valueText : "–", unit: (n.unit || "").trim() };
}
/* the readable stock (v1's proposal 9): its name 13/600, its level 22 with its unit, at most two short lines */
export const SD_STOCK = { NAME: 20, LEVEL: 46, LINE: 16, H: 58, PAD: 28 };
const W13 = CH * 13 / 12, W22 = CH * 22 / 12 * 0.95;
export const portSide = (p: any): "west" | "east" => p.at || (p.side === "in" ? "west" : "east");
export function systemSize(n: any): [number, number] {
  const ports = n.ports || [];
  const side = (d: string) => ports.filter((p: any) => portSide(p) === d);
  const lw = (ps: any[]) => Math.max(0, ...ps.map((p) => textWidth(p.label + (p.value ? "  " + p.value : ""))));
  const w = Math.max(240, textWidth(n.label) * 1.25 + 150, lw(side("west")) + lw(side("east")) + 60,
    n.remote ? textWidth(n.remote.says) + 40 : 0, n.upkeep ? textWidth(UPKEEP) + 40 : 0);
  const extra = sysLines(n);
  return [Math.max(w, ...extra.map((l) => textWidth(l.text) * 0.92 + (l.points ? SYS_SPARK + 44 : 32))),
    Math.max(96, sysLinesTop(n) + extra.length * SYS_LINE + (extra.length ? 4 : 0))];
}
/** A closed module's lines under its ports (docs/proposals/hierarchical-views.md 3.3, SPEC §4a *Drawn as parts*): the
 *  first three measures it shows (its show:, else what its goals hold; none for a remote or ergostat's upkeep), each
 *  its name and value with a sparkline of its points on its own scale, then its goals in its own words, quietly. */
export const SYS_LINE = 16, SYS_SPARK = 56;
export interface SysLine { text: string; points?: unknown; measure?: any; quiet?: boolean }
export function sysLines(n: any): SysLine[] {
  const ms = n.remote ? [] : (n.measures || []).slice(0, 3);
  const out: SysLine[] = ms.map((m: any) => ({
    text: `${m.label} ${m.value ?? "?"}${m.unit ? " " + m.unit : ""}`, points: m.points, measure: m }));
  if (n.inside) out.push({ text: n.inside, quiet: true });
  return out;
}
export function sysLinesTop(n: any): number {
  const ports = n.ports || [];
  const rows = Math.max(ports.filter((p: any) => portSide(p) === "west").length, ports.filter((p: any) => portSide(p) === "east").length);
  return SYS_TOP + rows * SYS_ROW + 6 + (n.inner?.length ? 16 : 0);
}
export function sdSize(n: any): [number, number] {
  if (n.kind === "stock") {
    const { v, unit } = sdLevel(n), lines = sdStockLines(n);
    return [Math.round(Math.max(120, nameOf(n).length * W13 + SD_STOCK.PAD, v.length * W22 + (unit || "unit ?").length * W13 + 6 + SD_STOCK.PAD,
      ...lines.map((x) => textWidth(x) + SD_STOCK.PAD))), SD_STOCK.H + lines.length * SD_STOCK.LINE];
  }
  if (n.kind === "pending") return [Math.max(textWidth(n.label) * 1.1 + textWidth(" no stocks yet") + 24, textWidth(n.says) + 24,
    n.source ? textWidth(n.source) + 24 : 0), n.source ? 74 : 58];
  if (n.kind === "auxiliary") {
    const lines = sdAuxLines(n);
    return [Math.max(...lines.map((t, i) => textWidth(t) * (i === 0 ? 1.02 : 0.92))) + 10, 6 + lines.length * 14 + (n.noFeedback ? SD_STUB : 0)];
  }
  if (n.kind === "system") return systemSize(n);
  if (n.kind === "terminal") return [textWidth(n.label) + 16, 22];
  if (n.kind === "cloud") return [46, 30];
  return [40, 40];
}
export const systemDescLines = (n: any, w: number) =>
  n.remote ? [n.remote.says] : wrapWords(n.description || "a module: open it to see its structure", Math.floor((w - 32) / CH), 2);

export function hullsOf(g: any, children: Placed[]): Hull[] {
  const open: string[] = g.open || [];
  const byId = Object.fromEntries(g.nodes.map((n: any) => [n.id, n]));
  const out: Hull[] = [];
  for (const name of open) {
    const mine = children.filter((c) => (byId[c.id]?.systems || []).includes(name));
    if (!mine.length) continue;
    const pad = 16;
    // each part with its labels (an inflow's name stacked over its valve, say): the frame's name above them all
    const lbs = (c: Placed) => (c.labels || []).filter((l: any) => l.width != null && l.x != null && l.y != null);
    const left = (c: Placed) => Math.min(c.x, ...lbs(c).map((l: any) => c.x + l.x));
    const top = (c: Placed) => Math.min(c.y, ...lbs(c).map((l: any) => c.y + l.y));
    const right = (c: Placed) => Math.max(c.x + c.width, ...lbs(c).map((l: any) => c.x + l.x + l.width));
    const x0 = Math.min(...mine.map(left)) - pad, y0 = Math.min(...mine.map(top)) - pad - 14;
    const x1 = Math.max(...mine.map(right)) + pad, y1 = Math.max(...mine.map((c) => c.y + c.height + (c.labels?.length ? 30 : 0))) + pad;
    out.push({ name, x: x0, y: y0, width: x1 - x0, height: y1 - y0 });
  }
  return out;
}

async function run(graph: any, g: any): Promise<Layout> {
  const lay = await elk.layout(graph);
  const flat: Placed[] = [];
  const edges: any[] = [...(lay.edges || [])];
  const walk = (node: any, ox: number, oy: number) => {
    for (const c of node.children || []) {
      if (c.children?.length) {
        walk(c, ox + c.x, oy + c.y);
        for (const e of c.edges || []) edges.push(shift(e, ox + c.x, oy + c.y));
        flat.push({ id: c.id, x: ox + c.x, y: oy + c.y, width: c.width, height: c.height, labels: c.labels, ports: c.ports, ...{ frame: true } } as any);
      } else flat.push({ ...c, x: ox + c.x, y: oy + c.y });
    }
  };
  walk(lay, 0, 0);
  const children = flat.filter((c: any) => !c.frame);
  const frames = flat.filter((c: any) => c.frame).map((c) => ({ name: c.id.replace(/^(materialization|open):/, ""), x: c.x, y: c.y, width: c.width, height: c.height }));
  return { children, edges, width: lay.width, height: lay.height, hulls: frames.length ? frames : hullsOf(g, children) };
}
function shift(e: any, dx: number, dy: number) {
  const p = (q: any) => ({ x: q.x + dx, y: q.y + dy });
  return { ...e, sections: (e.sections || []).map((s: any) => ({ ...s, startPoint: p(s.startPoint), endPoint: p(s.endPoint), bendPoints: (s.bendPoints || []).map(p) })),
           labels: (e.labels || []).map((l: any) => ({ ...l, x: l.x + dx, y: l.y + dy })) };
}

/** The parts in the order the work flows through them, for the Dynamics view's model order: depth first along the
 *  pipes from where items arrive (a cloud or stock nothing flows into), so each stock comes after the stock that feeds
 *  it and a cycle is broken at the pipe that returns to an earlier stock (as the state graph does); the rest after,
 *  each after what drives it (connectors, in topological order), so an auxiliary sits after its stock. */
export function flowOrder(g: any): string[] {
  const pipes = g.edges.filter((e: any) => e.kind === "pipe");
  const outs: Record<string, string[]> = {}, fed = new Set<string>();
  for (const e of pipes) { (outs[e.source] ||= []).push(e.target); fed.add(e.target); }
  // depth first, its reverse postorder: each pipe goes forward but the ones that close a cycle (to a part still open)
  const seen = new Set<string>(), post: string[] = [];
  const visit = (id: string) => {
    if (seen.has(id)) return;
    seen.add(id);
    for (const t of (outs[id] || []).slice().reverse()) visit(t);
    post.push(id);
  };
  const onPipes = g.nodes.filter((n: any) => outs[n.id] || fed.has(n.id));
  // where items arrive first: inflow clouds, then the other sources (nothing flows in), then any cycle left (each
  // their trees reversed with the rest: still each pipe forward but the ones closing a cycle)
  const roots = [...onPipes.filter((n: any) => !fed.has(n.id) && n.kind === "cloud"), ...onPipes.filter((n: any) => !fed.has(n.id)), ...onPipes];
  for (const n of roots) visit(n.id);
  const order = post.reverse();
  const rest = g.nodes.filter((n: any) => !seen.has(n.id));
  const ins: Record<string, number> = Object.fromEntries(rest.map((n: any) => [n.id, 0]));
  const next: Record<string, string[]> = {};
  for (const e of g.edges) if (e.kind !== "pipe" && e.source in ins && e.target in ins) { ins[e.target]++; (next[e.source] ||= []).push(e.target); }
  const ready = rest.filter((n: any) => !ins[n.id]).map((n: any) => n.id);
  while (ready.length) {
    const id = ready.shift()!;
    if (seen.has(id)) continue;
    seen.add(id); order.push(id);
    for (const t of next[id] || []) if (--ins[t] === 0) ready.push(t);
  }
  for (const n of rest) if (!seen.has(n.id)) { seen.add(n.id); order.push(n.id); }
  return order;
}

/** The Dynamics view laid out: as a stock-and-flow chain (chain.ts) when it has stocks, `snake`'s `per-row` its wrap;
 *  with none (closed systems alone), by ELK. */
export async function layoutDynamics(g: any, snake?: { perRow: number }): Promise<Layout> {
  if (g.nodes.some((n: any) => n.kind === "stock")) return layoutChain(g, snake?.perRow);
  const ids = new Set(g.nodes.map((n: any) => n.id));
  const rank = Object.fromEntries(flowOrder(g).map((id, i) => [id, i]));
  g = { ...g, nodes: [...g.nodes].sort((a: any, b: any) => rank[a.id] - rank[b.id]) };
  const children = g.nodes.map((n: any) => {
    const [w, h] = sdSize(n);
    const lines = sdLabelLines(n).map((l) => l.text);
    const node: any = { id: n.id, width: w, height: h, layoutOptions: { "elk.portConstraints": "FIXED_SIDE" } };
    if (lines.length) node.labels = [{ text: lines.join("\n"), width: Math.max(...lines.map(textWidth)) + 4, height: lines.length * 16,
      layoutOptions: { "elk.nodeLabels.placement": "OUTSIDE V_BOTTOM H_CENTER" } }];
    if (n.kind === "system") {
      const at = { west: 0, east: 0 };
      node.ports = (n.ports || []).map((p: any) => {
        const side = portSide(p);
        const y = SYS_TOP + at[side]++ * SYS_ROW;
        return { id: p.id, width: 1, height: 1, x: side === "west" ? 0 : w - 1, y, layoutOptions: { "elk.port.side": side === "west" ? "WEST" : "EAST" } };
      });
      node.layoutOptions["elk.portConstraints"] = "FIXED_POS";
    }
    return node;
  });
  const edges = g.edges.filter((e: any) => ids.has(e.source) && ids.has(e.target)).map((e: any) => ({
    id: e.id, sources: [e.sourcePort || e.source], targets: [e.targetPort || e.target],
    ...(e.kind === "connector" ? { layoutOptions: { "elk.layered.priority.direction": "0" } } : {}),
  }));
  const open: string[] = g.open || [];
  if (!open.length) return run({ id: "root", layoutOptions: { ...BASE, "elk.edgeRouting": "POLYLINE", "elk.portConstraints": "UNDEFINED", "elk.layered.cycleBreaking.strategy": "MODEL_ORDER" }, children, edges }, g);
  // each open system laid out in its own box (layouts.js's "separate"), so no two outlines overlap
  const groupOf: Record<string, string> = {};
  for (const n of g.nodes) {
    const mine = (n.systems || []).filter((x: string) => open.includes(x));
    if (mine.length) groupOf[n.id] = mine[mine.length - 1];
  }
  const groups = [...new Set(Object.values(groupOf))];
  const inner = { ...BASE, "elk.edgeRouting": "POLYLINE", "elk.portConstraints": "UNDEFINED", "elk.layered.cycleBreaking.strategy": "MODEL_ORDER", "elk.padding": "[top=30,left=16,bottom=16,right=16]" };
  const nodeById = Object.fromEntries(children.map((c: any) => [c.id, c]));
  const ownerOf = (end: string) => groupOf[end] || groupOf[g.edges.find((e: any) => e.sourcePort === end || e.targetPort === end)?.[g.edges.find((e: any) => e.sourcePort === end) ? "source" : "target"]];
  const rootEdges: any[] = [], groupEdges: Record<string, any[]> = {};
  for (const e of edges) {
    const a = ownerOf(e.sources[0]), b = ownerOf(e.targets[0]);
    if (a && a === b) (groupEdges[a] ||= []).push(e); else rootEdges.push(e);
  }
  const top = [
    ...children.filter((c: any) => !groupOf[c.id]),
    ...groups.map((name) => ({ id: "open:" + name, layoutOptions: inner, children: g.nodes.filter((n: any) => groupOf[n.id] === name).map((n: any) => nodeById[n.id]),
      edges: groupEdges[name] || [] })),
  ];
  return run({ id: "root", layoutOptions: { ...BASE, "elk.edgeRouting": "POLYLINE", "elk.portConstraints": "UNDEFINED", "elk.layered.cycleBreaking.strategy": "MODEL_ORDER", "elk.hierarchyHandling": "INCLUDE_CHILDREN" },
    children: top, edges: rootEdges }, g);
}

/* ---- a block's mark (marks.py; docs/bible/proposals/block-symbols.md section 4): its maths tree as runs of text, each
   at its level (in ems of the mark's size, down positive: a subscript's) and scale, so one renderer draws it as tspans
   in the box, the row and Export SVG alike, with no glyph that hangs on a font (no Unicode sub- or superscripts, no
   combining hat: a hat is drawn as a path over its letter) */
export type MarkRun = { t: string; it: boolean; lvl: number; sc: number; hat?: boolean };
const SPACED: Record<string, string> = { "−": " − ", "+": " + ", "=": " = ", "∈": " ∈ ", ",": ", ", ":": ": " };
const kidsOf = (t: any[]): any[] => t.slice(1).filter((k) => !(k && typeof k === "object" && !Array.isArray(k)));
export function markRuns(t: any, lvl = 0, sc = 1, out: MarkRun[] = [], first = false): MarkRun[] {
  if (t == null) return out;
  if (typeof t === "string") { out.push({ t, it: false, lvl, sc }); return out; }
  const tag = t[0], kids = kidsOf(t);
  if (tag === "mi") { const x = kids.join(""); out.push({ t: x, it: [...x].length === 1 && /\p{L}/u.test(x), lvl, sc }); }
  else if (tag === "mn" || tag === "mtext") out.push({ t: kids.join(""), it: false, lvl, sc });
  else if (tag === "mo") { const o = kids.join(""); out.push({ t: first && o === "−" ? "−" : SPACED[o] ?? o, it: false, lvl, sc }); }
  else if (tag === "msub") { markRuns(kids[0], lvl, sc, out); markRuns(kids[1], lvl + 0.3 * sc, sc * 0.72, out, true); }
  else if (tag === "msup") { markRuns(kids[0], lvl, sc, out); markRuns(kids[1], lvl - 0.42 * sc, sc * 0.72, out, true); }
  else if (tag === "mover") { const n = out.length; markRuns(kids[0], lvl, sc, out); for (let i = n; i < out.length; i++) out[i].hat = true; }
  else if (tag === "mfrac") { markRuns(kids[0], lvl, sc, out); out.push({ t: "/", it: false, lvl, sc }); markRuns(kids[1], lvl, sc, out); }
  else kids.forEach((k, i) => markRuns(k, lvl, sc, out, i === 0));
  return out;
}
/** A mark's lines, top to bottom: a fraction's numerator and denominator (with a bar between), a two-line law's lines,
 *  else the one line. */
export function markLines(math: any): { lines: any[]; bar: boolean } {
  if (Array.isArray(math) && math[0] === "mfrac") return { lines: kidsOf(math), bar: true };
  if (Array.isArray(math) && math[0] === "mtable") return { lines: kidsOf(math).map((r: any) => kidsOf(r)[0]), bar: false };
  return { lines: [math], bar: false };
}
/** A run's width at ``size`` px (an estimate, as the layout's are): letters at CH a character at 12 px. */
export const runsWidth = (rs: MarkRun[], size: number): number =>
  rs.reduce((w, r) => w + [...r.t].length * CH * r.sc * (size / 12), 0);
/** How wide a mark is drawn at ``size`` px: its widest line, or its sketch (28 px). */
export function markWidth(m: any, size = 13): number {
  if (!m) return 0;
  if (!m.math) return m.sketch ? 30 : 0;
  return Math.max(...markLines(m.math).lines.map((l) => runsWidth(markRuns(l), size)));
}
/** A rung's mark (f, f̂, f(x, ·), Σ f(e_k)): the agent's operator, not a law (section 4: the kind is not dropped for it). */
export const RUNG_MARKS = new Set(["f", "narrow", "decision", "resident", "accumulate", "external"]);

/* ---- the Blocks view (blocks.js: bdSize, simplified: no fractions measured in their own font) */
const BD = { SUM: 24, PORT: 18, TIER: 12 };
export const BD_TIER: Record<string, string> = { person: "person", ai: "AI agent", "narrow-ai": "narrow AI", decision: "decision", program: "program", rule: "rule" };
export const symText = (fn: any) => `${fn?.sym || ""}${fn?.sub || ""}${fn?.arg ? `(${fn.arg})` : ""}`;
export function bdCaption(n: any): string {
  const fn = n.fn || {}, tier = n.tier ? BD_TIER[n.tier] || n.tier : "";
  // a block with its mark: name · rung (the mark is the kind: block-symbols section 4), never a fourth item
  if (n.mark && n.kind === "block" && !["sensor", "collector", "process", "sampler", "hold", "deadband", "delay", "subsystem"].includes(n.role))
    return [n.label, tier, n.mark.key === "resident" && n.mark.sessions ? n.mark.sessions : null].filter(Boolean).join(" · ");
  // its name, its kind where that says more than the name (a judge named judge: not twice), and its rung (invariant 4)
  if (fn.name) return [n.label, fn.kind && fn.kind !== n.label && fn.kind !== tier ? fn.kind : null, tier].filter(Boolean).join(" · ");
  return tier;
}
/** A sensor's lines under its symbol, wrapped so its box is near a golden rectangle (about 1.6 wide to 1 high), never
 *  a long thin strip: each line it reads wrapped at the width whose box comes closest, no word cut, nothing left out. */
const GOLDEN = 1.618;
const noteW = (t: string) => textWidth(t) * 0.9;
/** The room a sampled sensor's ``T = ...`` takes at its box's right (none when it has no T). */
export const sensorTW = (m: any): number => (m?.sampled && m?.T ? noteW(`T = ${m.T}`) + 8 : 0);
function sensorWidth(n: any, lines: string[]): number {
  // a sampled sensor: its switch on the left, T = ... on the right, the mark between them (never under T's words)
  const head = n.mark?.math ? markWidth(n.mark) + (n.mark.sampled ? 44 : 0) + sensorTW(n.mark) + 8 : textWidth(n.fn?.head || n.fn?.sym || n.label);
  return Math.max(84, head + 20, ...lines.map((l) => noteW(l) + 20));
}
export function sensorLines(n: any): string[] {
  const reads: string[] = [].concat(n.fn?.reads || []).map(String);
  if (!reads.length) return reads;
  const longest = Math.max(...reads.map((r) => r.length));
  const word = Math.max(...reads.flatMap((r) => r.split(/\s+/).map((x) => x.length)));
  let best = reads, bestErr = Infinity;
  for (let room = Math.max(12, word); room <= Math.max(12, longest); room++) {
    const lines = reads.flatMap((r) => wrapWords(r, room, 99));
    const w = sensorWidth(n, lines), h = 28 + lines.length * 13;
    const err = Math.abs(Math.log(w / h / GOLDEN));
    if (err < bestErr - 1e-9) { best = lines; bestErr = err; }
  }
  return best;
}
export function bdSize(n: any): [number, number] {
  if (n.kind === "sum") return [BD.SUM, BD.SUM];
  const sideN = Math.max(n.ins?.length || 0, n.outs?.length || 0);
  if (n.kind === "mux" || n.kind === "demux") return [7, Math.max(34, (n.n || 2) * 18)];
  if (n.kind === "input" || n.kind === "output") return [Math.max(26, textWidth(symText(n.fn)) * 0.9 + 14, textWidth(n.fn?.value) + 10,
    n.valued ? BD_SIG.VAL : 0), n.fn?.value || n.valued ? 42 : 22];
  if (n.kind === "port") return [Math.max(40, textWidth(symText(n.fn)) + 22), 22];
  if (n.kind === "sampler") return [36, 24];
  if (n.role === "sampler" && n.mark?.sketch === "switch") return [Math.max(48, textWidth(n.mark.T) + 20), 34];   // its switch
  if (n.role === "sensor" || n.role === "collector") {
    const lines = sensorLines(n);
    return [sensorWidth(n, lines), Math.max(28 + lines.length * 13, (sideN + 1) * BD.PORT)];
  }
  const fn = n.fn || {};
  let w = Math.max(84, textWidth(symText(fn)) + 28), h = 46;
  if (bdBlockMark(n)) {                     // its mark on top, its function: word small beneath (the owner, 2026-12-04)
    const m = n.mark, two = markLines(m.math).lines.length > 1;
    w = Math.max(84, markWidth(m) + 28, textWidth(n.word) * 0.85 + 20, textWidth(n.label) + 16);
    h = (m.sketch && !m.math ? 52 : two ? 62 : 46) + (n.word ? 12 : 0) + (m.sketch === "cusum" ? 10 : 0);
  } else if (n.mark && n.role === "process") { w = Math.max(w, markWidth(n.mark) + 28); h = 64; }
  else if (fn.name) w = Math.max(w, textWidth(fn.name) + 28);
  else if (fn.expr) { w = Math.max(w, textWidth(fn.expr) + 24); h = 54; }
  if (n.role === "subsystem") { w += 18; h = Math.max(h, 54); }
  if (n.upkeep) { w = Math.max(w, textWidth(UPKEEP) * 0.9 + 20); h += 16; }
  if (n.role === "subsystem" && n.inside) { w = Math.max(w, textWidth(n.inside) * 0.9 + 20); h += 16; }   // its goals, quietly
  const cap = bdCaption(n);
  if (cap) w = Math.max(w, textWidth(cap) * 0.9 + 12);
  return [Math.round(w), Math.max(h, (sideN + 1) * BD.PORT) + (cap ? BD.TIER : 0)];
}
/** A block drawn by its mark (not a process, sensor or system: those keep their letter, the mark beneath it). */
export const bdBlockMark = (n: any): boolean => !!n.mark && n.kind === "block" &&
  !["sensor", "collector", "process", "subsystem"].includes(n.role) && !(n.role === "sampler" && n.mark.sketch === "switch");
const SIDE: Record<string, string> = { W: "WEST", E: "EAST", N: "NORTH", S: "SOUTH" };

export async function layoutBlocks(g0: any, values = false): Promise<Layout> {
  const g = values ? withValues(g0) : g0;
  const ids = new Set(g.nodes.map((n: any) => n.id));
  const children = g.nodes.map((n: any) => {
    const [w, h] = bdSize(n);
    const ports = [...(n.ins || []), ...(n.outs || [])].map((p: any) => ({
      id: p.id, width: 1, height: 1, layoutOptions: { "elk.port.side": SIDE[p.side] || (n.ins?.includes(p) ? "WEST" : "EAST") },
    }));
    return { id: n.id, width: w, height: h, ports, layoutOptions: { "elk.portConstraints": "FIXED_SIDE" } };
  });
  const named = bdNamedWires(g);
  const edges = g.edges.filter((e: any) => ids.has(e.source) && ids.has(e.target)).map((e: any) => {
    const sig = e.signal || {};
    const w = Math.round(BD_SIG.SYM + textWidth(sig.sub) * BD_SIG.SUB + 4);
    // with values: room for the value under the symbol, at least BD_SIG.VAL wide (a value that grows keeps its place)
    return { id: e.id, sources: [e.sourcePort || e.source], targets: [e.targetPort || e.target],
      labels: named.has(e.id) && symText(sig) ? [{ id: e.id + ":label", text: symText(sig), height: values ? 34 : 16,
        width: values ? Math.max(w, BD_SIG.VAL, Math.round(textWidth(sigValue(sig)?.text) * 0.9) + 6) : w }] : [] };
  });
  return run({ id: "root", layoutOptions: { ...BASE, "elk.layered.spacing.nodeNodeBetweenLayers": "64", "elk.spacing.nodeNode": "36",
    "elk.edgeLabels.placement": "CENTER", "elk.layered.edgeLabels.sideSelection": "ALWAYS_UP", "elk.spacing.edgeLabel": "4", "elk.layered.spacing.edgeNodeBetweenLayers": "14" }, children, edges }, { ...g, open: [] });
}

/** A signal's label's sizes: its symbol's width (12px), and its subscript's (9px) against the 6.7px a character. */
export const BD_SIG = { SYM: 9, SUB: 0.8, VAL: 48 };

/* ---- the Blocks diagram's values (on unless the panel's `values: none` or the viewer's Values says off;
   DiagramCanvas): each named wire's value now, from the answer's own signal.now (blockdiagram.py `_Diagram.reading`),
   small and grey under its symbol, as the loop strip (Blocks.tsx LoopRow) writes it: r the setpoint, e = r − yₘ, y a
   level with its unit, yₘ the last reading (when it was read in its tooltip), u runs going or the rate moved, d a rate.
   A value not known says nothing. */

/** A reading as the row says it: 9,136; −0.07; none yet. */
export function rowNum(v: unknown, signed = false): string {
  if (v == null || v === "") return "none yet";
  if (typeof v !== "number") return String(v);
  const a = Math.abs(v);
  const s = a >= 100 ? Math.round(a).toLocaleString("en-US") : Number(a.toPrecision(3)).toLocaleString("en-US");
  return v < 0 ? `−${s}` : `${signed && v > 0 ? "+" : ""}${s}`;
}
const PER_WORD: Record<string, string> = { hour: "/h", minute: "/min", second: "/s", day: "/d" };
const HOURS = ["h", "hour", "hours", "hr", "hrs"];

/** A wire's value now, written (its text) and said in full (its title); null when not known. */
export function sigValue(sig: any, now: number = Date.now() / 1000): { text: string; title: string } | null {
  const r = sig?.now;
  if (!r || r.value == null || r.value === "") return null;
  const v = r.value, unit = String(r.unit || "").trim();
  const timed = HOURS.includes(unit.toLowerCase());
  const num = (x: unknown) => (timed && typeof x === "number"
    ? (Math.abs(x) * 3600 < 0.5 ? "0" : `${x < 0 ? "−" : ""}${dur(Math.abs(x) * 3600)}`) : rowNum(x));
  const text = typeof v !== "number" ? String(v)
    : r.per ? `${rowNum(v)} ${PER_WORD[r.per] || `/${r.per}`}`
    : sig.what === "error" ? num(v)
    : `${num(v)}${unit && unit !== "1" && !timed ? ` ${unit}` : ""}`;
  const name = `${sig.sym || ""}${sig.sub ? `_${sig.sub}` : ""}`;
  const read = typeof r.at === "number" ? `, read ${dur(Math.max(0, now - r.at))} ago` : "";
  return { text, title: `${name}: ${text}${read}${r.estimated ? ", estimated from its stock" : ""}` };
}

/** The value a disturbance's input or an output writes under its symbol: its one wire's. Not a reference's: its
 *  setpoint is written there already. */
export function endValue(g: any, n: any): { text: string; title: string } | null {
  if (n.kind === "input" && n.role !== "reference") {
    const e = g.edges.find((x: any) => x.source === n.id);
    return e ? sigValue(e.signal) : null;
  }
  if (n.kind === "output") {
    const e = g.edges.find((x: any) => x.target === n.id);
    return e ? sigValue(e.signal) : null;
  }
  return null;
}

/** The graph laid out with room for its values: a disturbance's input and an output each a line under its symbol. */
export function withValues(g: any): any {
  if (!g?.nodes) return g;
  return { ...g, nodes: g.nodes.map((n: any) => ((n.kind === "input" && n.role !== "reference") || n.kind === "output"
    ? { ...n, valued: true } : n)) };
}

/** The wires whose signal is written on them: each signal once. Not a wire from an input (its open end names it) or
 *  into an output (named there), nor a branch of a signal named elsewhere: of the wires leaving one port, only the
 *  first is named, and none when one of them ends at an output (the output names the signal). */
export function bdNamedWires(g: any): Set<string> {
  const kind = Object.fromEntries(g.nodes.map((n: any) => [n.id, n.kind]));
  const out = new Set<string>(), byPort: Record<string, any[]> = {};
  for (const e of g.edges) (byPort[e.sourcePort || e.source] ||= []).push(e);
  for (const ws of Object.values(byPort)) {
    if (ws.some((e: any) => kind[e.target] === "output")) continue;
    const e = ws.find((x: any) => kind[x.source] !== "input" && (x.signal?.sym || x.signal?.sub));
    if (e) out.add(e.id);
  }
  return out;
}

/* ---- the Process view (process.js: each materialization's map in its frame, activities left to right in time order) */
export const PM = { PAD: 22, TITLE: 26, H: 44, PILL: 28 };
export const pmNodeSub = (n: any) =>
  (n.now != null ? `now ${n.now} · ` : "") + `${n.count}×` + (n.items !== n.count ? ` · ${n.items} item${n.items === 1 ? "" : "s"}` : "");
export function pmNodeSize(n: any): [number, number] {
  if (n.kind !== "activity") return [Math.max(76, textWidth(`${n.label} ${n.count}`) + 40), PM.PILL];
  return [Math.round(Math.max(96, textWidth(n.label) * 1.08 + 28, textWidth(pmNodeSub(n)) * 0.95 + 24)), PM.H];
}
export async function layoutProcess(g: any, label: (e: any) => string): Promise<Layout> {
  const materializations: string[] = [...new Set<string>(g.nodes.map((n: any) => n.materialization))];
  const materializationOf = Object.fromEntries(g.nodes.map((n: any) => [n.id, n.materialization]));
  const opts = {
    "elk.algorithm": "layered", "elk.direction": "RIGHT", "elk.edgeRouting": "ORTHOGONAL",
    "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES", "elk.layered.cycleBreaking.strategy": "MODEL_ORDER",
    "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX", "elk.layered.spacing.nodeNodeBetweenLayers": "56",
    "elk.spacing.nodeNode": "30", "elk.spacing.edgeNode": "16", "elk.edgeLabels.placement": "CENTER",
    "elk.padding": `[top=${PM.PAD + PM.TITLE},left=${PM.PAD},bottom=${PM.PAD},right=${PM.PAD}]`,
  };
  // each materialization's map laid out alone, then stacked, one under another (process.js lays them out alone too)
  const out: Layout = { children: [], edges: [], width: 0, height: 0, hulls: [] };
  let y = 0;
  for (const k of materializations) {
    const graph = {
      id: "materialization:" + k, layoutOptions: opts,
      children: g.nodes.filter((n: any) => n.materialization === k).map((n: any) => { const [w, h] = pmNodeSize(n); return { id: n.id, width: w, height: h }; }),
      edges: g.edges.filter((e: any) => materializationOf[e.source] === k && materializationOf[e.target] === k).map((e: any) => {
        const t = label(e);
        return { id: e.id, sources: [e.source], targets: [e.target], labels: t ? [{ text: t, width: textWidth(t) + 8, height: 14 }] : [] };
      }),
    };
    const lay = await elk.layout(graph);
    for (const c of lay.children || []) out.children.push({ ...c, y: c.y + y });
    for (const e of lay.edges || []) out.edges.push(shift(e, 0, y));
    out.hulls.push({ name: k, x: 0, y, width: lay.width, height: lay.height });
    out.width = Math.max(out.width, lay.width);
    y += lay.height + 40;
  }
  out.height = y;
  return out;
}

/** What the layout depends on: a new answer whose structure is the same keeps its positions. */
export function structureKey(g: any): string {
  return JSON.stringify([g.kind, g.open, g.nodes.map((n: any) => [n.id, (n.ports || []).length, (n.ins || []).length, (n.outs || []).length, n.kind === "process" ? 0 : n.label]),
    g.edges.map((e: any) => e.id)]);
}
