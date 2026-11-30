/* C9 Dynamics' default layout: the stock-and-flow chain, as Sterman and Vensim draw it (docs/MODELLING-WELL.md 1,
   DESIGN.md 8.1). Plain TypeScript, no DOM, no ELK: deterministic (the same model, the same picture) and linear or near
   it in the parts, so a model of a few hundred parts lays out at once.
     - the main chain (the longest path of stocks joined by flows) on one row, left to right, its stocks at a fixed
       pitch; a chain longer than the row wraps, each row turning back at the edge (`layout: snake`'s `per-row`);
     - side chains on rows of their own under it (short ones share a row);
     - inflows from clouds stacked on the left of the first stock they fill, the last stock's outflow on along the row,
       every other cloud flow perpendicular to the chain, under its stock (fanned out, staggered so no pipe crosses
       another's label);
     - a flow that skips stocks, or goes back, under the row; one to another row through the channel between rows;
     - information links orthogonal, outside the chain: above it going forward, below it going back, never across a
       stock; a goal's auxiliaries in a band above their stock;
     - every label placed where nothing else is (a flow's under its valve, or beside it when the pipe runs down).
   What it returns is what layoutDynamics returns (layout.ts). The open systems' rows are kept together, each framed. */
import { textWidth, type Pt } from "./geom";
import { flowOrder, hullsOf, portSide, SD_STOCK, sdLabelLines, sdSize, SYS_ROW, SYS_TOP, type Layout, type Placed } from "./layout";

export const CHAIN = {
  MARGIN: 24, GAP_MIN: 120, MAX_W: 1700, MIN_ROW: 4, STACK: 72, STACK_MAX: 3, LABEL_DY: 16, JOG: 16, JOG_STEP: 12,
  VALVE_DROP: 52, CLOUD_DROP: 112, STAGGER: 104, FAN: 64, LANE: 12, ROW_GAP: 36, GROUP_GAP: 44, STUB: 12, AUX_GAP: 18,
  VALVE: 24, CLOUD_W: 46, CLOUD_H: 30,
};
const C = CHAIN;
const VALVES = new Set(["valve", "disturbance"]);

type How = "along" | "turn" | "under" | "cross" | "stack" | "end" | "in" | "out" | "loose";
interface Flow {
  id: string; valve?: string; pipe?: any; pin?: any; pout?: any; a?: string; b?: string; aPort?: string; bPort?: string;
  how?: How; k?: number;
}
interface Row { stocks: string[]; cols: number[]; dir: 1 | -1; group: string; ry: number; h: number; below: number; above: number; aux: number }
/** a vertical flow under its stock: its slot on the stock's bottom, where its valve and cloud hang, how deep */
interface Hang { flow: Flow; slot: number; fx: number; level: number; side: -1 | 1 }
interface Box { x: number; y: number; w: number; h: number }
interface End { part: string; side: "top" | "bottom" | "left" | "right" | "port"; x?: number; port?: string }

const rectsMeet = (a: Box, b: Box, m = 2) => a.x < b.x + b.w + m && b.x < a.x + a.w + m && a.y < b.y + b.h + m && b.y < a.y + a.h + m;
const segBox = (p: Pt, q: Pt, t: number): Box => ({ x: Math.min(p.x, q.x) - t, y: Math.min(p.y, q.y) - t, w: Math.abs(p.x - q.x) + 2 * t, h: Math.abs(p.y - q.y) + 2 * t });
const section = (pts: Pt[]) => ({ sections: [{ startPoint: pts[0], endPoint: pts[pts.length - 1], bendPoints: pts.slice(1, -1) }] });

/** The points with repeats and straight-through corners taken out. */
export function simplify(pts: Pt[]): Pt[] {
  const out: Pt[] = [];
  for (const p of pts) {
    const q = { x: Math.round(p.x * 10) / 10, y: Math.round(p.y * 10) / 10 };
    const z = out[out.length - 1];
    if (z && z.x === q.x && z.y === q.y) continue;
    const y = out[out.length - 2];
    if (y && z && ((y.x === z.x && z.x === q.x) || (y.y === z.y && z.y === q.y))) out[out.length - 1] = q;
    else out.push(q);
  }
  return out;
}

/** A label's size: its lines, a flow's name in the heavier weight. */
export function labelSize(n: any): { w: number; h: number } {
  const ls = sdLabelLines(n);
  if (!ls.length) return { w: 0, h: 0 };
  return { w: Math.ceil(Math.max(...ls.map((l) => textWidth(l.text) * (l.kind === "name" ? 1.12 : 1)))) + 6, h: ls.length * 16 };
}

/** The stocks along their longest paths: the longest first (the main chain), then the longest of what is left, each
 *  path following flows forward in flow order (a flow back to an earlier stock is not a step of a chain). */
export function chainsOf(stocks: string[], succ: Record<string, string[]>, rank: Record<string, number>): string[][] {
  const left = new Set(stocks), out: string[][] = [];
  while (left.size) {
    const live = stocks.filter((s) => left.has(s));
    const len: Record<string, number> = {}, prev: Record<string, string> = {};
    for (const s of live) len[s] = 1;
    for (const s of live) for (const t of succ[s] || []) {
      if (left.has(t) && rank[t] > rank[s] && len[s] + 1 > len[t]) { len[t] = len[s] + 1; prev[t] = s; }
    }
    let end = live[0];
    for (const s of live) if (len[s] > len[end]) end = s;
    const path = [end];
    while (prev[path[0]]) path.unshift(prev[path[0]]);
    for (const s of path) left.delete(s);
    out.push(path);
  }
  return out;
}

export function layoutChain(g: any, perRowAsked?: number): Layout {
  const byId: Record<string, any> = {};
  for (const n of g.nodes) byId[n.id] = n;
  const kind = (id?: string): string | undefined => (id ? byId[id]?.kind : undefined);
  const order = flowOrder(g);
  const rank: Record<string, number> = {};
  order.forEach((id, i) => { rank[id] = i; });
  const open: string[] = g.open || [];
  const pipes = g.edges.filter((e: any) => e.kind === "pipe" && byId[e.source] && byId[e.target]);
  const conns = g.edges.filter((e: any) => e.kind !== "pipe" && byId[e.source] && byId[e.target]);

  // ---- the flows: each valve with its two pipes, or (Level 1) a pipe alone
  const inOf: Record<string, any> = {}, outOf: Record<string, any> = {};
  for (const e of pipes) {
    if (VALVES.has(kind(e.target)!)) inOf[e.target] ??= e;
    if (VALVES.has(kind(e.source)!)) outOf[e.source] ??= e;
  }
  const flows: Flow[] = [];
  for (const id of order) if (VALVES.has(kind(id)!)) {
    const pin = inOf[id], pout = outOf[id];
    flows.push({ id, valve: id, pin, pout, a: pin?.source, b: pout?.target, aPort: pin?.sourcePort, bPort: pout?.targetPort });
  }
  for (const e of pipes) if (!VALVES.has(kind(e.source)!) && !VALVES.has(kind(e.target)!))
    flows.push({ id: e.id, pipe: e, a: e.source, b: e.target, aPort: e.sourcePort, bPort: e.targetPort });

  // ---- the chains, each open system's together
  const stocks = order.filter((id) => kind(id) === "stock");
  const groupOf = (id: string): string[] => (byId[id]?.systems || []).filter((s: string) => open.includes(s));
  const succ: Record<string, string[]> = {};
  for (const f of flows) if (kind(f.a) === "stock" && kind(f.b) === "stock" && f.a !== f.b && groupOf(f.a!).join("/") === groupOf(f.b!).join("/")) {
    const s = (succ[f.a!] ||= []);
    if (!s.includes(f.b!)) s.push(f.b!);
  }
  const sysRank: Record<string, number> = {};
  for (const s of stocks) for (const x of groupOf(s)) sysRank[x] ??= rank[s];
  const keyOf = (s: string) => groupOf(s).join("\u0001");
  const cmpKey = (p: string, q: string) => {
    const a = p ? p.split("\u0001") : [], b = q ? q.split("\u0001") : [];
    for (let i = 0; i < Math.min(a.length, b.length); i++) {
      if (a[i] !== b[i]) return (sysRank[a[i]] ?? 0) - (sysRank[b[i]] ?? 0) || (a[i] < b[i] ? -1 : 1);
    }
    return a.length - b.length;
  };
  const keys = [...new Set(stocks.map(keyOf))].sort(cmpKey);
  const chains: Record<string, string[][]> = {};
  for (const k of keys) chains[k] = chainsOf(stocks.filter((s) => keyOf(s) === k), succ, rank);
  const pos: Record<string, { chain: string[]; i: number }> = {};
  for (const k of keys) for (const c of chains[k]) c.forEach((s, i) => { pos[s] = { chain: c, i }; });

  // ---- what each flow is, as far as the chains say (a turn is told from along once the rows are known)
  const isStock = (id?: string) => !!id && kind(id) === "stock";
  const first = (s: string) => pos[s].i === 0, last = (s: string) => pos[s].i === pos[s].chain.length - 1;
  const stackN: Record<string, number> = {}, endUsed = new Set<string>();
  for (const f of flows) {
    const { a, b } = f;
    if (isStock(a) && isStock(b)) {
      f.how = pos[a!].chain === pos[b!].chain && pos[b!].i === pos[a!].i + 1 ? "along" : "under";
    } else if (isStock(b)) {
      if (first(b!) && (stackN[b!] ?? 0) < C.STACK_MAX) { f.how = "stack"; f.k = stackN[b!] ?? 0; stackN[b!] = f.k + 1; }
      else f.how = "in";
    } else if (isStock(a)) {
      if (last(a!) && !endUsed.has(a!)) { f.how = "end"; endUsed.add(a!); } else f.how = "out";
    } else f.how = "loose";
  }

  // ---- the pitch: the widest stock and the widest label that sits between two stocks
  const size: Record<string, [number, number]> = {};
  for (const n of g.nodes) size[n.id] = VALVES.has(n.kind) ? [C.VALVE, C.VALVE] : n.kind === "terminal" ? sdSize(n) : n.kind === "cloud" ? [C.CLOUD_W, C.CLOUD_H] : sdSize(n);
  const lab: Record<string, { w: number; h: number }> = {};
  for (const n of g.nodes) lab[n.id] = labelSize(n);
  const W = Math.max(120, ...stocks.map((s) => size[s][0]));
  const gapOf = (hows: How[]) => Math.max(C.GAP_MIN, ...flows.filter((f) => f.valve && hows.includes(f.how!)).map((f) => lab[f.valve!].w + 20));
  const gapX = gapOf(["along"]), lead = Math.max(gapX, gapOf(["stack"])), endGap = Math.max(gapX, gapOf(["end"]));
  const pitch = W + gapX;
  const perRow = perRowAsked ? Math.max(2, Math.min(12, Math.round(perRowAsked))) : Math.max(C.MIN_ROW, Math.floor((C.MAX_W - C.MARGIN) / pitch));

  // ---- the rows: each group's main chain on rows of its own (wrapped, turning back), its side chains packed after
  const rows: Row[] = [];
  const rowOf: Record<string, number> = {}, colOf: Record<string, number> = {};
  const newRow = (stocks: string[], cols: number[], dir: 1 | -1, group: string) => {
    rows.push({ stocks, cols, dir, group, ry: 0, h: 0, below: 0, above: 0, aux: 0 });
    return rows[rows.length - 1];
  };
  for (const k of keys) {
    let pack: Row | null = null, used = 0;
    chains[k].forEach((c, ci) => {
      if (ci === 0 || c.length > perRow) {
        for (let s = 0; s * perRow < c.length; s++) {
          const seg = c.slice(s * perRow, (s + 1) * perRow), dir = s % 2 ? -1 : 1;
          newRow(seg, seg.map((_, i) => (dir === 1 ? i : perRow - 1 - i)), dir, k);
        }
        pack = null;
      } else if (pack && used + 1 + c.length <= perRow) {
        const p: Row = pack;
        c.forEach((s, i) => { p.stocks.push(s); p.cols.push(used + 1 + i); });
        used += 1 + c.length;
      } else {
        pack = newRow([...c], c.map((_, i) => i), 1, k);
        used = c.length;
      }
    });
  }
  rows.forEach((r, ri) => r.stocks.forEach((s, i) => { rowOf[s] = ri; colOf[s] = r.cols[i]; }));
  for (const f of flows) if (f.how === "along" && rowOf[f.a!] !== rowOf[f.b!]) f.how = "turn";
  for (const f of flows) if (f.how === "under" && rowOf[f.a!] !== rowOf[f.b!]) f.how = "cross";

  // ---- x of everything (y comes once the rows' depths are known); a stock's y is its row's, the rest relative to it
  const X: Record<string, number> = {}, Yr: Record<string, number> = {}, R: Record<string, number> = {};
  const vertical = new Set<string>(), labelSide: Record<string, -1 | 1> = {};
  const colX = (c: number) => C.MARGIN + lead + c * pitch;
  const h: Record<string, number> = {};
  for (const s of stocks) {
    const n = stackN[s] ?? 0;
    h[s] = Math.max(size[s][1], n > 1 ? SD_STOCK.H / 2 + (n - 1) * C.STACK + 26 : 0);
    X[s] = colX(colOf[s]) + (W - size[s][0]) / 2; Yr[s] = 0; R[s] = rowOf[s];
  }
  const cx = (s: string) => X[s] + size[s][0] / 2;
  const pipeY = SD_STOCK.H / 2;
  const at = (id: string, x: number, yr: number, r: number) => { X[id] = x - size[id][0] / 2; Yr[id] = yr - size[id][1] / 2; R[id] = r; };
  const dirOf = (s: string) => rows[rowOf[s]].dir;
  // the flows between two stocks along a row, and those to and from clouds beside the chain
  const routes: Record<string, () => Pt[]> = {};          // a flow's whole line, in absolute points (made in pass B)
  const valveOn: Record<string, { seg: number; at: () => Pt }> = {};
  for (const f of flows) {
    if (f.how === "along") {
      const d = dirOf(f.a!), A = f.a!, B = f.b!;
      const x1 = d === 1 ? X[A] + size[A][0] : X[A], x2 = d === 1 ? X[B] : X[B] + size[B][0];
      if (f.valve) at(f.valve, (x1 + x2) / 2, pipeY, rowOf[A]);
    } else if (f.how === "stack") {
      const B = f.b!, y = pipeY + f.k! * C.STACK, G = colOf[B] === 0 ? lead : gapX, cl = X[B] - G + 4 + C.CLOUD_W / 2;
      if (f.a && !isStock(f.a) && kind(f.a) !== "system") at(f.a, cl, y, rowOf[B]);
      if (f.valve) at(f.valve, X[B] - G / 2, y, rowOf[B]);
    } else if (f.how === "end") {
      const A = f.a!, d = dirOf(A), x1 = d === 1 ? X[A] + size[A][0] : X[A], cl = x1 + d * (endGap - 4 - C.CLOUD_W / 2);
      if (f.b && kind(f.b) !== "system") at(f.b, cl, pipeY, rowOf[A]);
      if (f.valve) at(f.valve, x1 + d * endGap / 2, pipeY, rowOf[A]);
    }
  }
  // what hangs under and over each stock: its slots for pipes on its bottom and top
  const bottom: Record<string, { f: Flow; key: [number, number]; tag?: string }[]> = {}, top: Record<string, { f: Flow; key: number }[]> = {};
  for (const f of flows) {
    if (f.how === "in") (bottom[f.b!] ||= []).push({ f, key: [0, rank[f.id] ?? 0] });
    else if (f.how === "out") (bottom[f.a!] ||= []).push({ f, key: [2, rank[f.id] ?? 0] });
    else if (f.how === "turn") { (bottom[f.a!] ||= []).push({ f, key: [1, cx(f.a!)] }); (top[f.b!] ||= []).push({ f, key: cx(f.b!) }); }
    else if (f.how === "under") {
      (bottom[f.a!] ||= []).push({ f, key: [1, cx(f.b!) + 0.1] });
      (bottom[f.b!] ||= []).push({ f, key: [1, cx(f.a!) - 0.1], tag: ">" });
    }
    else if (f.how === "cross") {
      const up = rowOf[f.a!] < rowOf[f.b!] ? f.a! : f.b!, down = up === f.a ? f.b! : f.a!;
      (bottom[up] ||= []).push({ f, key: [1, cx(down)] });
      (top[down] ||= []).push({ f, key: cx(up) });
    }
  }
  const spread = (lo: number, hi: number, n: number) => (n === 1 ? [(lo + hi) / 2] : Array.from({ length: n }, (_, i) => lo + (i * (hi - lo)) / (n - 1)));
  const slotB: Record<string, Record<string, number>> = {}, slotT: Record<string, Record<string, number>> = {};
  const hangs: Record<string, Hang[]> = {};
  const depth: Record<string, number> = {};                 // below a stock's bottom: how far what hangs reaches
  for (const s of stocks) {
    const bs = (bottom[s] || []).sort((p, q) => p.key[0] - q.key[0] || p.key[1] - q.key[1] || (p.f.id < q.f.id ? -1 : 1));
    const xs = spread(X[s] + 16, X[s] + size[s][0] - 16, bs.length);
    slotB[s] = {};
    bs.forEach((b, i) => { slotB[s][b.f.id + (b.tag || "")] = xs[i]; });
    const ts = (top[s] || []).sort((p, q) => p.key - q.key || (p.f.id < q.f.id ? -1 : 1));
    const tx = spread(X[s] + 16, X[s] + size[s][0] - 16, ts.length);
    slotT[s] = {};
    ts.forEach((t, i) => { slotT[s][t.f.id] = tx[i]; });
    // the flows to and from clouds under it: fanned out, the outermost highest, each label on its outer side
    const vs = bs.filter((b) => b.f.how === "in" || b.f.how === "out");
    const central = bs.some((b) => b.f.how !== "in" && b.f.how !== "out");
    const c0 = cx(s);
    let fx: number[];
    if (!central) fx = vs.map((_, i) => c0 + (i - (vs.length - 1) / 2) * C.FAN);
    else {
      const nl = vs.filter((b) => b.f.how === "in").length;
      fx = vs.map((_, i) => (i < nl ? c0 - C.FAN * (nl - i) : c0 + C.FAN * (i - nl + 1)));
    }
    const hs: Hang[] = vs.map((b, i) => ({ flow: b.f, slot: slotB[s][b.f.id], fx: fx[i], level: 0, side: fx[i] < c0 ? -1 : 1 }));
    const L = hs.filter((x) => x.side === -1).sort((p, q) => p.fx - q.fx), Rr = hs.filter((x) => x.side === 1).sort((p, q) => q.fx - p.fx);
    L.forEach((x, i) => { x.level = i; }); Rr.forEach((x, i) => { x.level = i; });
    hangs[s] = hs;
    let d = 0;
    for (const x of hs) {
      const f = x.flow, vy = h[s] + C.VALVE_DROP + x.level * C.STAGGER, cy = vy + C.CLOUD_DROP - C.VALVE_DROP;
      if (f.valve) { at(f.valve, x.fx, vy, rowOf[s]); vertical.add(f.valve); labelSide[f.valve] = x.side; }
      const far = f.how === "in" ? f.a : f.b;
      if (far && kind(far) !== "system" && !isStock(far)) at(far, x.fx, cy, rowOf[s]);
      d = Math.max(d, cy - h[s] + C.CLOUD_H / 2 + 20, vy - h[s] + 30);
    }
    depth[s] = d;
  }

  // the valves of flows that run in a channel: where they will be, near enough for the links' lanes
  const chanValve = new Set<string>();
  for (const f of flows) if (f.valve && (f.how === "turn" || f.how === "under" || f.how === "cross")) {
    const up = rowOf[f.a!] <= rowOf[f.b!] ? f.a! : f.b!;
    const xa = slotB[f.a!][f.id] ?? slotT[f.a!][f.id], xb = f.how === "under" ? slotB[f.b!][f.id + ">"] : slotT[f.b!][f.id] ?? slotB[f.b!][f.id];
    at(f.valve, (xa + xb) / 2, h[up] + 40, rowOf[up]);
    chanValve.add(f.valve);
  }

  // ---- the auxiliaries (and loose stubs) in a band over the row of what they are linked to
  const placedRow = (id: string) => (R[id] != null ? R[id] : undefined);
  const auxes = order.filter((id) => X[id] == null && (kind(id) === "auxiliary" || kind(id) === "terminal"));
  const nbrs: Record<string, string[]> = {};
  for (const e of conns) { (nbrs[e.source] ||= []).push(e.target); (nbrs[e.target] ||= []).push(e.source); }
  const auxAt: Record<string, { r: number; x: number }> = {};
  for (const a of auxes) {                                  // a goal's desired level and gap: over the stock they are of
    const s = byId[a].of != null ? `stock:${byId[a].of}` : "";
    if (rowOf[s] != null) auxAt[a] = { r: rowOf[s], x: cx(s) + (byId[a].role === "desired" ? -1 : 0) };
  }
  for (let pass = 0; pass < 3; pass++) {
    for (const a of auxes) {
      if (auxAt[a]) continue;
      const ns = (nbrs[a] || []).filter((n) => !auxes.includes(n) ? placedRow(n) != null : auxAt[n] != null);
      if (!ns.length) continue;
      const rowsOf = ns.map((n) => (auxAt[n] ? auxAt[n].r : placedRow(n)!));
      const r = Math.min(...rowsOf);
      const xs = ns.filter((_, i) => rowsOf[i] === r).map((n) => (auxAt[n] ? auxAt[n].x : X[n] + size[n][0] / 2));
      auxAt[a] = { r, x: xs.reduce((p, q) => p + q, 0) / xs.length };
    }
  }
  for (const a of auxes) {      // a goal on an auxiliary, in the band beside it: actual, its gap, then the desired level,
    const n = byId[a], s = n.of != null ? `stock:${n.of}` : "";   // so neither link into the gap runs through the other
    if ((n.role !== "desired" && n.role !== "gap") || rowOf[s] != null || !auxAt[s]) continue;
    auxAt[a] = { r: auxAt[s].r, x: auxAt[s].x + (n.role === "gap" ? 0.5 : 1) };
  }
  rows.forEach((row, ri) => {
    const mine = auxes.filter((a) => auxAt[a]?.r === ri).sort((p, q) => auxAt[p].x - auxAt[q].x || rank[p] - rank[q]);
    let right = -Infinity;
    for (const a of mine) {
      const x = Math.max(auxAt[a].x - size[a][0] / 2, right + C.AUX_GAP);
      X[a] = x; R[a] = ri; right = x + size[a][0];
      row.aux = Math.max(row.aux, size[a][1]);
    }
  });
  const inBand = (id: string) => auxAt[id] != null && R[id] != null;

  // ---- the information links: which channel each runs in, and where it leaves and arrives
  type Chan = string;                                       // "a:ROW" over a row, "b:ROW" under it, "rest"
  interface Conn { e: any; P: End; Q: End; chan: Chan | null; direct?: boolean }
  const zone = (id: string): "row" | "hang" | "band" | "rest" => {
    if (R[id] == null) return "rest";
    if (inBand(id)) return "band";
    if (vertical.has(id) || chanValve.has(id)) return "hang";
    return "row";
  };
  const ownerOf: Record<string, string> = {};
  for (const s of stocks) for (const x of hangs[s]) if (x.flow.valve) ownerOf[x.flow.valve] = s;
  const connsOut: Conn[] = [];
  const topConn: Record<string, Conn[]> = {}, botConn: Record<string, Conn[]> = {};
  const lastRow = rows.length - 1;
  const sideTo = (id: string, other: string): End => ({ part: id, side: (X[other] ?? 0) + (size[other]?.[0] ?? 0) / 2 < X[id] + size[id][0] / 2 ? "left" : "right" });
  for (const e of conns) {
    const s = e.source, t = e.target;
    if (s === t) continue;
    if (e.sourcePort || e.targetPort || zone(s) === "rest" || zone(t) === "rest") {
      const end = (id: string, port: string | undefined, other: string): End => port ? { part: id, side: "port", port }
        : zone(id) === "rest" ? { part: id, side: "top" } : zone(id) === "hang" ? sideTo(id, other) : { part: id, side: "bottom" };
      connsOut.push({ e, P: end(s, e.sourcePort, t), Q: end(t, e.targetPort, s), chan: "rest" });
      continue;
    }
    const zs = zone(s), zt = zone(t), rs = R[s], rt = R[t];
    if (rs === rt) {
      const r = rs;
      if (zs === "band" && zt === "band") { connsOut.push({ e, P: sideTo(s, t), Q: sideTo(t, s), chan: null, direct: true }); continue; }
      if (zs === "band" || zt === "band") {
        const end = (id: string, z: string, other: string): End => (z === "band" ? { part: id, side: "bottom" } : z === "hang" ? sideTo(id, other) : { part: id, side: "top" });
        connsOut.push({ e, P: end(s, zs, t), Q: end(t, zt, s), chan: `a:${r}` });
        continue;
      }
      if ((zs === "hang") !== (zt === "hang") && (ownerOf[zs === "hang" ? s : t] === (zs === "hang" ? t : s))) {   // a stock and a flow hanging under it: an L
        // into the flow's side away from its label (the label is on the side its fan put it)
        const hangEnd = (v: string, other: string): End => (labelSide[v] ? { part: v, side: labelSide[v] === 1 ? "left" : "right" } : sideTo(v, other));
        connsOut.push({ e, P: zs === "hang" ? hangEnd(s, t) : { part: s, side: "bottom" }, Q: zt === "hang" ? hangEnd(t, s) : { part: t, side: "bottom" }, chan: null, direct: true });
        continue;
      }
      if (zs === "hang" || zt === "hang") {                  // under the row, in its channel
        const end = (id: string, z: string, other: string): End => (z === "hang" ? sideTo(id, other) : { part: id, side: "bottom" });
        connsOut.push({ e, P: end(s, zs, t), Q: end(t, zt, s), chan: `b:${r}` });
        continue;
      }
      const fwd = X[t] + size[t][0] / 2 >= X[s] + size[s][0] / 2;
      connsOut.push({ e, P: { part: s, side: fwd ? "top" : "bottom" }, Q: { part: t, side: fwd ? "top" : "bottom" }, chan: `${fwd ? "a" : "b"}:${r}` });
      continue;
    }
    const up = rs < rt ? s : t, ch = `b:${Math.max(rs, rt) - 1}`;
    const upEnd = (id: string, other: string): End => (zone(id) === "hang" ? sideTo(id, other) : { part: id, side: "bottom" });
    const downEnd = (id: string, other: string): End => (zone(id) === "hang" ? sideTo(id, other) : { part: id, side: "top" });
    const P = up === s ? upEnd(s, t) : downEnd(s, t), Q = up === s ? downEnd(t, s) : upEnd(t, s);
    connsOut.push({ e, P, Q, chan: ch });
  }
  // a stock's links spread along its top and bottom, in the order of where they go, clear of its pipes' slots
  for (const c of connsOut) for (const end of [c.P, c.Q]) {
    if (kind(end.part) !== "stock") continue;
    if (end.side === "top") (topConn[end.part] ||= []).push(c);
    if (end.side === "bottom") (botConn[end.part] ||= []).push(c);
  }
  const otherPart = (c: Conn, me: string) => (c.P.part === me ? c.Q.part : c.P.part);
  const ex = (id: string) => (X[id] ?? 0) + (size[id]?.[0] ?? 0) / 2;
  for (const [table, side] of [[topConn, "top"], [botConn, "bottom"]] as [Record<string, Conn[]>, string][]) {
    for (const [s, cs] of Object.entries(table)) {
      const taken = Object.values(side === "top" ? slotT[s] : slotB[s]);
      cs.sort((p, q) => ex(otherPart(p, s)) - ex(otherPart(q, s)) || (p.e.id < q.e.id ? -1 : 1));
      const xs = spread(X[s] + 10, X[s] + size[s][0] - 10, cs.length + 2).slice(1, -1);
      cs.forEach((c, i) => {
        let x = xs[i];
        // the L to a flow hanging under this stock leaves beside the flow, never through its valve
        const o = otherPart(c, s);
        if (c.direct && (vertical.has(o) || chanValve.has(o))) {
          const vEnd = c.P.part === o ? c.P : c.Q, vx = ex(o);
          x = Math.max(X[s] + 10, Math.min(X[s] + size[s][0] - 10, vEnd.side === "right" ? vx + 28 : vx - 28));
        }
        for (let k = 0; k < 6 && taken.some((t) => Math.abs(t - x) < 8); k++) x += 9;
        const end = c.P.part === s && c.P.side === side ? c.P : c.Q;
        end.x = x;
      });
    }
  }
  // ---- the lanes: each channel's horizontal runs packed, none overlapping another
  const chanItems: Record<Chan, { id: string; lo: number; hi: number; pipe: boolean }[]> = {};
  const endX = (end: End): number => {
    if (end.x != null) return end.x;
    if (end.side === "port") return X[end.part] + (portSide((byId[end.part].ports || []).find((p: any) => p.id === end.port) || {}) === "west" ? 0 : size[end.part][0]);
    if (end.side === "left") return X[end.part] - C.STUB;
    if (end.side === "right") return X[end.part] + size[end.part][0] + C.STUB;
    return ex(end.part);
  };
  // the pipes that run in a channel: under a row (a skip or a flow back) or between rows (a cross or a turn)
  const pipeChan: Record<string, Chan> = {};
  for (const f of flows) {
    if (f.how === "under") pipeChan[f.id] = `b:${rowOf[f.a!]}`;
    if (f.how === "cross" || f.how === "turn") pipeChan[f.id] = `b:${Math.max(rowOf[f.a!], rowOf[f.b!]) - 1}`;
    const ch = pipeChan[f.id];
    if (!ch) continue;
    const xa = f.how === "cross" && rowOf[f.a!] > rowOf[f.b!] ? slotT[f.a!][f.id] : slotB[f.a!][f.id];
    const xb = f.how === "under" ? slotB[f.b!][f.id + ">"] : slotT[f.b!][f.id] ?? slotB[f.b!][f.id];
    (chanItems[ch] ||= []).push({ id: f.id, lo: Math.min(xa, xb), hi: Math.max(xa, xb), pipe: true });
  }
  for (const c of connsOut) if (c.chan) {
    const a = endX(c.P), b = endX(c.Q);
    (chanItems[c.chan] ||= []).push({ id: c.e.id, lo: Math.min(a, b), hi: Math.max(a, b), pipe: false });
  }
  const lane: Record<string, number> = {}, lanes: Record<Chan, number> = {};
  for (const [ch, items] of Object.entries(chanItems)) {
    items.sort((p, q) => Number(q.pipe) - Number(p.pipe) || p.lo - q.lo || p.hi - q.hi || (p.id < q.id ? -1 : 1));
    const used: { lo: number; hi: number }[][] = [];
    const free = (k: number, it: { lo: number; hi: number }) => !(used[k] || []).some((u) => it.lo - 10 < u.hi && u.lo < it.hi + 10);
    for (const it of items) {
      let k = 0;
      while (!(free(k, it) && (!it.pipe || free(k + 1, it)))) k++;
      for (const j of it.pipe ? [k, k + 1] : [k]) (used[j] ||= []).push(it);
      lane[it.id] = it.pipe ? k + 0.5 : k;
    }
    lanes[ch] = used.length;
  }

  // ---- the rows' heights, and so every y
  let y = C.MARGIN;
  rows.forEach((row, ri) => {
    if (ri > 0 && row.group !== rows[ri - 1].group) y += C.GROUP_GAP;
    if (ri === 0 && row.group) y += 30;
    row.above = (lanes[`a:${ri}`] || 0) * C.LANE;
    const band = row.aux ? row.aux + 14 : 0;
    row.ry = y + band + row.above + 18;
    row.h = Math.max(...row.stocks.map((s) => h[s]));
    const chainLabels = Math.max(0, ...flows.filter((f) => f.valve && (f.how === "along" || f.how === "stack" || f.how === "end") && R[f.valve] === ri)
      .map((f) => Yr[f.valve!] + C.LABEL_DY + lab[f.valve!].h + 4), ...flows.filter((f) => f.how === "stack" && f.a && R[f.a] === ri).map((f) => Yr[f.a!] + C.CLOUD_H / 2 + lab[f.a!].h + 4));
    row.below = Math.max(row.h + 12, chainLabels, ...row.stocks.map((s) => h[s] + depth[s]));
    y = row.ry + row.below + 14 + (lanes[`b:${ri}`] || 0) * C.LANE + C.ROW_GAP;
  });
  const rowsBottom = y - C.ROW_GAP;
  const laneY = (ch: Chan, k: number): number => {
    if (ch === "rest") return rowsBottom + 14 + k * C.LANE;
    const [side, r] = [ch[0], Number(ch.slice(2))];
    const row = rows[r];
    return side === "a" ? row.ry - 18 - k * C.LANE : row.ry + row.below + 14 + k * C.LANE;
  };
  const restTop = rowsBottom + 14 + (lanes.rest || 0) * C.LANE + 40;
  const boxes: Record<string, Box> = {};
  const place = (id: string, x: number, yy: number) => { boxes[id] = { x, y: yy, w: size[id][0], h: id in h ? h[id] : size[id][1] }; };
  for (const id of Object.keys(X)) {
    const r = R[id];
    if (r == null) continue;
    if (inBand(id)) {
      const row = rows[r];
      place(id, X[id], row.ry - 18 - row.above - 8 - row.aux / 2 - size[id][1] / 2);
    } else place(id, X[id], rows[r].ry + Yr[id]);
  }
  // ---- the rest under the rows: closed systems, pending frames, flows with no stock, what links to nothing drawn
  let rx = C.MARGIN, ry = restTop, rh = 0;
  // (as wide as a page's panel at full size, so what is left over lies in a row, not a tall stack)
  const maxX = Math.max(C.MARGIN + 1180, ...Object.values(boxes).map((b) => b.x + b.w));
  const put = (w: number, hh: number): [number, number] => {
    if (rx > C.MARGIN && rx + w > maxX) { rx = C.MARGIN; ry += rh + 56; rh = 0; }
    const p: [number, number] = [rx, ry];
    rx += w + 40; rh = Math.max(rh, hh);
    return p;
  };
  for (const f of flows) if (f.how === "loose") {
    const ends = [f.a, f.b].map((x) => (x && !boxes[x] && kind(x) !== "system" && !isStock(x) ? x : undefined));
    const vw = f.valve ? Math.max(C.VALVE, lab[f.valve].w) : 0;
    const w = (ends[0] ? C.CLOUD_W + 30 : 0) + vw + (ends[1] ? C.CLOUD_W + 30 : 0);
    const [x0, y0] = put(Math.max(w, 60), 70);
    let xx = x0;
    if (ends[0]) { place(ends[0], xx, y0 + 15 - size[ends[0]][1] / 2); xx += size[ends[0]][0] + 30; }
    if (f.valve) { place(f.valve, xx + vw / 2 - C.VALVE / 2, y0 + 15 - C.VALVE / 2); xx += vw + 30; }
    if (ends[1]) place(ends[1], xx, y0 + 15 - size[ends[1]][1] / 2);
  }
  for (const id of order) if (!boxes[id]) {
    const [x0, y0] = put(size[id][0], size[id][1] + (lab[id].h ? lab[id].h + 8 : 0));
    place(id, x0, y0);
  }

  // ---- the lines: pipes, then links, routed in their channels, never through a stock
  const stockBoxes = stocks.map((s) => boxes[s]);
  const dodge = (x: number, y1: number, y2: number, skip: Box[] = []): number => {
    const lo = Math.min(y1, y2), hi = Math.max(y1, y2);
    for (let k = 0; k < 6; k++) {
      const b = stockBoxes.find((s) => !skip.includes(s) && x > s.x - 4 && x < s.x + s.w + 4 && lo < s.y + s.h && hi > s.y);
      if (!b) return x;
      x = x - b.x < b.x + b.w - x ? b.x - 14 : b.x + b.w + 14;
    }
    return x;
  };
  const centre = (id: string): Pt => ({ x: boxes[id].x + boxes[id].w / 2, y: boxes[id].y + boxes[id].h / 2 });
  const point = (end: End): { p: Pt; d: Pt } => {
    const b = boxes[end.part];
    if (end.side === "port") {
      const ps = byId[end.part].ports || [];
      const cnt = { west: 0, east: 0 } as Record<string, number>;
      let py = b.y + SYS_TOP, west = true;
      for (const p of ps) { const sd = portSide(p); const yy = b.y + SYS_TOP + cnt[sd]++ * SYS_ROW; if (p.id === end.port) { py = yy; west = sd === "west"; } }
      return { p: { x: west ? b.x : b.x + b.w, y: py }, d: { x: west ? -1 : 1, y: 0 } };
    }
    const vh = vertical.has(end.part) ? 9 : b.w / 2;
    if (end.side === "left") return { p: { x: b.x + b.w / 2 - (vertical.has(end.part) ? 9 : b.w / 2), y: b.y + b.h / 2 }, d: { x: -1, y: 0 } };
    if (end.side === "right") return { p: { x: b.x + b.w / 2 + vh, y: b.y + b.h / 2 }, d: { x: 1, y: 0 } };
    const x = end.x ?? b.x + b.w / 2;
    const isValve = VALVES.has(kind(end.part)!);
    if (end.side === "top") return { p: { x, y: isValve ? b.y + b.h / 2 - 8 : b.y }, d: { x: 0, y: -1 } };
    return { p: { x, y: isValve ? b.y + b.h / 2 + 8 : b.y + b.h }, d: { x: 0, y: 1 } };
  };
  /** From P out along dP, to the lane, along it, and in to Q against dQ; each upright stretch clear of the stocks. */
  const route = (P: Pt, dP: Pt, Q: Pt, dQ: Pt, ly: number, skip: Box[] = []): Pt[] => {
    const p1 = { x: P.x + dP.x * C.STUB, y: P.y + dP.y * C.STUB }, q1 = { x: Q.x + dQ.x * C.STUB, y: Q.y + dQ.y * C.STUB };
    const xp = dodge(p1.x, p1.y, ly, skip), xq = dodge(q1.x, q1.y, ly, skip);
    return simplify([P, p1, { x: xp, y: p1.y }, { x: xp, y: ly }, { x: xq, y: ly }, { x: xq, y: q1.y }, q1, Q]);
  };
  const edges: any[] = [];
  const valvePts: Record<string, Pt> = {};
  const pipeTo = (f: Flow, pts: Pt[], vAt?: Pt, seg?: number) => {
    if (f.pipe) { edges.push({ id: f.pipe.id, ...section(simplify(pts)) }); return; }
    if (!f.valve) return;
    const v = vAt ?? centre(f.valve);
    let i = seg ?? -1;
    if (i < 0) {                                            // the segment the valve sits on
      i = 0;
      for (let k = 0; k < pts.length - 1; k++) {
        const a = pts[k], b = pts[k + 1];
        if (Math.abs((b.x - a.x) * (v.y - a.y) - (b.y - a.y) * (v.x - a.x)) < 1 && v.x >= Math.min(a.x, b.x) - 1 && v.x <= Math.max(a.x, b.x) + 1
          && v.y >= Math.min(a.y, b.y) - 1 && v.y <= Math.max(a.y, b.y) + 1) { i = k; break; }
      }
    }
    if (f.pin) edges.push({ id: f.pin.id, ...section(simplify([...pts.slice(0, i + 1), v])) });
    if (f.pout) edges.push({ id: f.pout.id, ...section(simplify([v, ...pts.slice(i + 1)])) });
  };
  const farEnd = (id: string | undefined, port: string | undefined, toward: Pt, d: Pt): Pt[] | null => {
    // a flow's far end on a closed system: the pipe from its connection point, through the channel under the rows
    if (!id || kind(id) !== "system") return null;
    const { p, d: dp } = point({ part: id, side: "port", port });
    return route(p, dp, toward, d, laneY("rest", lanes.rest || 0));
  };
  for (const f of flows) {
    const A = f.a, B = f.b;
    if (f.how === "along") {
      const d = dirOf(A!), y0 = boxes[A!].y + pipeY;
      pipeTo(f, [{ x: d === 1 ? boxes[A!].x + boxes[A!].w : boxes[A!].x, y: y0 }, { x: d === 1 ? boxes[B!].x : boxes[B!].x + boxes[B!].w, y: y0 }]);
    } else if (f.how === "stack" || f.how === "end") {
      const s = f.how === "stack" ? B! : A!, d = f.how === "stack" ? 1 : dirOf(s);
      const yy = boxes[s].y + pipeY + (f.how === "stack" ? f.k! * C.STACK : 0);
      const near = { x: f.how === "stack" ? boxes[s].x : d === 1 ? boxes[s].x + boxes[s].w : boxes[s].x, y: yy };
      const vx = f.valve ? centre(f.valve).x : near.x - d * 40;
      const cl = f.how === "stack" ? (A && boxes[A] && kind(A) !== "system" ? boxes[A].x + boxes[A].w - 4 : vx - 40) : (B && boxes[B] && kind(B) !== "system" ? (d === 1 ? boxes[B].x + 4 : boxes[B].x + boxes[B].w - 4) : vx + d * 40);
      const pts = f.how === "stack" ? [{ x: cl, y: yy }, near] : [near, { x: cl, y: yy }];
      const far = f.how === "stack" ? farEnd(A, f.aPort, pts[0], { x: -1, y: 0 }) : farEnd(B, f.bPort, pts[1], { x: d, y: 0 });
      if (far) pipeTo(f, f.how === "stack" ? [...far, ...pts.slice(1)] : [pts[0], ...far.slice().reverse()]);
      else pipeTo(f, pts);
    } else if (f.how === "in" || f.how === "out") {
      const s = f.how === "in" ? B! : A!, x = hangs[s].find((q) => q.flow === f)!;
      const sb = boxes[s].y + boxes[s].h, jy = sb + C.JOG + x.level * C.JOG_STEP;
      const far = f.how === "in" ? A : B;
      const cy = far && boxes[far] && kind(far) !== "system" ? boxes[far].y : sb + C.CLOUD_DROP + x.level * C.STAGGER - C.CLOUD_H / 2;
      let down = [{ x: x.slot, y: sb }, { x: x.slot, y: jy }, { x: x.fx, y: jy }, { x: x.fx, y: cy + 4 }];
      const sys = farEnd(far, f.how === "in" ? f.aPort : f.bPort, down[down.length - 1], { x: 0, y: 1 });
      if (sys) down = [...down, ...sys.slice().reverse()];
      pipeTo(f, f.how === "out" ? down : down.slice().reverse());
    } else if (f.how === "turn" || f.how === "under" || f.how === "cross") {
      const up = f.how === "cross" && rowOf[A!] > rowOf[B!] ? B! : A!;
      const ch = pipeChan[f.id], ly = laneY(ch, lane[f.id]);
      const pa = f.how === "cross" && up === B ? { x: slotT[A!][f.id], y: boxes[A!].y } : { x: slotB[A!][f.id], y: boxes[A!].y + boxes[A!].h };
      const pb = f.how === "under" ? { x: slotB[B!][f.id + ">"], y: boxes[B!].y + boxes[B!].h }
        : up === A ? { x: slotT[B!][f.id], y: boxes[B!].y } : { x: slotB[B!][f.id], y: boxes[B!].y + boxes[B!].h };
      const da = { x: 0, y: pa.y === boxes[A!].y ? -1 : 1 }, db = { x: 0, y: pb.y === boxes[B!].y ? -1 : 1 };
      const pts = Math.abs(pa.x - pb.x) < 1 && f.how !== "under" ? [pa, pb] : route(pa, da, pb, db, ly, [boxes[A!], boxes[B!]]);
      // the valve: on the longest level stretch, or halfway down a straight drop
      let best = -1, len = 0;
      for (let k = 0; k < pts.length - 1; k++) if (pts[k].y === pts[k + 1].y && Math.abs(pts[k + 1].x - pts[k].x) > len) { len = Math.abs(pts[k + 1].x - pts[k].x); best = k; }
      let v: Pt;
      if (best >= 0 && len > 40) v = { x: (pts[best].x + pts[best + 1].x) / 2, y: pts[best].y };
      else {
        best = 0; let lv = -1;
        for (let k = 0; k < pts.length - 1; k++) { const l = Math.abs(pts[k + 1].y - pts[k].y); if (pts[k].x === pts[k + 1].x && l > lv) { lv = l; best = k; } }
        v = { x: pts[best].x, y: (pts[best].y + pts[best + 1].y) / 2 };
        if (f.valve) { vertical.add(f.valve); labelSide[f.valve] = 1; }
      }
      if (f.valve) { place(f.valve, v.x - C.VALVE / 2, v.y - C.VALVE / 2); R[f.valve] = rowOf[up]; }
      pipeTo(f, pts, v, best);
    } else {                                                // loose: cloud, valve, cloud in a line, or a closed system's point
      const v = f.valve ? centre(f.valve) : null;
      const left = f.a && boxes[f.a] && kind(f.a) !== "system" ? { x: boxes[f.a].x + boxes[f.a].w - 4, y: centre(f.a).y } : null;
      const right = f.b && boxes[f.b] && kind(f.b) !== "system" ? { x: boxes[f.b].x + 4, y: centre(f.b).y } : null;
      if (!v) { if (left && right) pipeTo(f, [left, right]); continue; }
      const ina = left ? [left, v] : farEnd(f.a, f.aPort, { x: v.x - 12, y: v.y }, { x: -1, y: 0 });
      const outb = right ? [v, right] : farEnd(f.b, f.bPort, { x: v.x + 12, y: v.y }, { x: 1, y: 0 });
      if (f.pin && ina) edges.push({ id: f.pin.id, ...section(simplify(left ? ina : [...ina, v])) });
      if (f.pout && outb) edges.push({ id: f.pout.id, ...section(simplify(right ? outb : [v, ...outb.slice().reverse()])) });
    }
    if (f.valve && boxes[f.valve]) valvePts[f.valve] = centre(f.valve);
  }
  for (const c of connsOut) {
    const a = point(c.P), b = point(c.Q);
    let pts: Pt[];
    if (c.direct) {
      if (Math.abs(a.p.y - b.p.y) < 1 || (a.d.x && b.d.x && a.d.y === 0 && b.d.y === 0 && Math.abs(a.p.y - b.p.y) < 1)) pts = [a.p, b.p];
      else if (a.d.y && b.d.x) pts = simplify([a.p, { x: a.p.x, y: b.p.y }, b.p]);
      else if (a.d.x && b.d.y) pts = simplify([a.p, { x: b.p.x, y: a.p.y }, b.p]);
      else { const my = (a.p.y + b.p.y) / 2; pts = simplify([a.p, { x: a.p.x + a.d.x * C.STUB, y: a.p.y }, { x: a.p.x + a.d.x * C.STUB, y: my }, { x: b.p.x + b.d.x * C.STUB, y: my }, { x: b.p.x + b.d.x * C.STUB, y: b.p.y }, b.p]); }
    } else pts = route(a.p, a.d, b.p, b.d, laneY(c.chan!, lane[c.e.id] ?? 0));
    edges.push({ id: c.e.id, ortho: true, ...section(pts) });
  }

  // ---- the labels, each where nothing else is
  const obstacles: Box[] = [];
  for (const [id, b] of Object.entries(boxes)) {
    obstacles.push(VALVES.has(kind(id)!) ? { x: b.x + b.w / 2 - 11, y: b.y + b.h / 2 - 9, w: 22, h: 18 } : b);
  }
  for (const e of edges) {
    const s = e.sections[0], pts = [s.startPoint, ...s.bendPoints, s.endPoint];
    const t = e.ortho ? 2 : 4;
    for (let k = 0; k < pts.length - 1; k++) obstacles.push(segBox(pts[k], pts[k + 1], t));
  }
  const labels: Record<string, any> = {};
  // the obstacles in cells of 64 px, so a look for room asks only those near it
  const CELL = 64, grid = new Map<string, Box[]>();
  const cellsOf = (b: Box) => {
    const out: string[] = [];
    for (let i = Math.floor((b.x - 2) / CELL); i <= Math.floor((b.x + b.w + 2) / CELL); i++)
      for (let j = Math.floor((b.y - 2) / CELL); j <= Math.floor((b.y + b.h + 2) / CELL); j++) out.push(`${i},${j}`);
    return out;
  };
  const block = (b: Box) => { for (const k of cellsOf(b)) { const l = grid.get(k); if (l) l.push(b); else grid.set(k, [b]); } };
  for (const o of obstacles) block(o);
  const free = (b: Box) => cellsOf(b).every((k) => !(grid.get(k) || []).some((o) => rectsMeet(o, b)));
  /** The first of the places a label is drawn by convention that is free; else the free place nearest the first. */
  const choose = (cands: Box[]): Box => {
    for (const c of cands) if (free(c)) return c;
    const c0 = cands[0];
    for (let r = 8; r <= 480; r += 8) {
      for (let k = -r; k <= r; k += 8) {
        for (const [dx, dy] of [[k, r], [r, k], [k, -r], [-r, k]]) {
          const c = { ...c0, x: c0.x + dx, y: c0.y + dy };
          if (free(c)) return c;
        }
      }
    }
    return c0;
  };
  const stacked = new Set(flows.filter((f) => f.how === "stack" && f.valve).map((f) => f.valve!));
  const labelled = [
    ...flows.filter((f) => f.valve && boxes[f.valve] && !vertical.has(f.valve)).map((f) => f.valve!),
    ...flows.filter((f) => f.valve && boxes[f.valve] && vertical.has(f.valve)).map((f) => f.valve!),
    ...order.filter((id) => kind(id) === "cloud" && boxes[id]),
  ];
  for (const id of labelled) {
    const { w, h: lh } = lab[id];
    if (!w) continue;
    const c = centre(id), cands: Box[] = [];
    if (kind(id) === "cloud") {
      cands.push({ x: c.x - w / 2, y: c.y + C.CLOUD_H / 2 + 2, w, h: lh }, { x: c.x + C.CLOUD_W / 2 + 4, y: c.y - lh / 2, w, h: lh },
        { x: c.x - C.CLOUD_W / 2 - 4 - w, y: c.y - lh / 2, w, h: lh }, { x: c.x - w / 2, y: c.y - C.CLOUD_H / 2 - 2 - lh, w, h: lh });
      for (let k = 1; k <= 8; k++) cands.push({ x: c.x - w / 2, y: c.y + C.CLOUD_H / 2 + 2 + k * 10, w, h: lh });
    } else if (vertical.has(id)) {
      const s = labelSide[id] ?? 1;
      const side = (sd: number, dy: number): Box => ({ x: sd === 1 ? c.x + 16 : c.x - 16 - w, y: c.y - lh / 2 + dy, w, h: lh });
      cands.push(side(s, 0), side(-s, 0));
      for (let k = 1; k <= 24; k++) cands.push(side(s, k * 12), side(-s, k * 12), side(s, -k * 12), side(-s, -k * 12));
    } else {
      const under = (dx: number, dy: number): Box => ({ x: c.x - w / 2 + dx, y: c.y + C.LABEL_DY + dy, w, h: lh });
      const over = (dx: number, dy: number): Box => ({ x: c.x - w / 2 + dx, y: c.y - C.LABEL_DY - lh - dy, w, h: lh });
      // an inflow stacked into a chain's first stock: over its own pipe, so each label is beside the pipe it names
      // (under, it meets its cloud and the next pipe down)
      if (stacked.has(id)) { cands.push(over(0, 0)); for (let k = 1; k <= 3; k++) cands.push(over(0, k * 6)); }
      cands.push(under(0, 0));
      for (let k = 1; k <= 6; k++) cands.push(under(0, k * 8));
      // beside a link that comes up into the valve: left or right of it, lower once clear of the stocks
      for (let k = 0; k <= 10; k++) cands.push(under(-w / 2 - 6, k * 8), under(w / 2 + 6, k * 8));
      cands.push(over(0, 0));
      for (let k = 1; k <= 24; k++) cands.push(under(0, 48 + k * 12), over(0, k * 12));
    }
    const got = choose(cands);
    block(got);
    const b = boxes[id];
    // a label that found room only away from its valve says which pipe it names: a hairline from it to its valve
    // (a crowded stock's five inflows, each its own label, none read as its neighbour's)
    const gap = Math.hypot(Math.max(got.x - c.x, 0, c.x - got.x - got.w), Math.max(got.y - c.y, 0, c.y - got.y - got.h));
    const far = kind(id) !== "cloud" && gap > C.LABEL_DY + 14;
    labels[id] = { x: got.x - b.x, y: got.y - b.y, width: got.w, height: got.h, ...(vertical.has(id) ? { align: got.x > c.x ? "start" : "end" } : {}),
      ...(far ? { leader: { x: c.x - b.x, y: c.y - b.y } } : {}) };
  }

  const children: Placed[] = Object.entries(boxes).map(([id, b]) => ({
    id, x: b.x, y: b.y, width: b.w, height: b.h, labels: labels[id] ? [labels[id]] : [],
    ...(vertical.has(id) ? { vertical: true } : {}),
  } as Placed));
  children.sort((p, q) => (rank[p.id] ?? 0) - (rank[q.id] ?? 0));
  const all = [...children.map((c) => [c.x + c.width + (c.labels?.[0] ? Math.max(0, c.labels[0].x + c.labels[0].width - c.width) : 0), c.y + c.height + (c.labels?.[0] ? Math.max(0, c.labels[0].y + c.labels[0].height - c.height) : 0)]),
    ...edges.flatMap((e) => [e.sections[0].startPoint, ...e.sections[0].bendPoints, e.sections[0].endPoint].map((p: Pt) => [p.x, p.y]))];
  const width = Math.max(0, ...all.map((p) => p[0])) + C.MARGIN, height = Math.max(0, ...all.map((p) => p[1])) + C.MARGIN;
  return { children, edges, width, height, hulls: open.length ? hullsOf(g, children) : [] };
}

/** Where each marked loop's ↻ goes: inside the loop it names (among its parts and the lines between them), clear of
 *  every part, label, line and the other marks. ``w`` is a mark's width. */
export function loopSpots(g: any, lay: Layout, marks: { id: string; parts: string[] }[], w: (id: string) => number): Record<string, Pt> {
  const H = 16;
  const obstacles: Box[] = [];
  for (const c of lay.children) {
    obstacles.push({ x: c.x, y: c.y, w: c.width, h: c.height });
    for (const l of c.labels || []) obstacles.push({ x: c.x + l.x, y: c.y + l.y, w: l.width, h: l.height });
  }
  const ptsOf = (e: any): Pt[] => { const s = e.sections?.[0]; return s ? [s.startPoint, ...(s.bendPoints || []), s.endPoint] : []; };
  for (const e of lay.edges) { const p = ptsOf(e); for (let k = 0; k < p.length - 1; k++) obstacles.push(segBox(p[k], p[k + 1], 3)); }
  const ends: Record<string, [string, string]> = {};
  for (const e of g.edges) ends[e.id] = [e.source, e.target];
  const out: Record<string, Pt> = {};
  for (const m of marks) {
    const set = new Set(m.parts);
    const xs: number[] = [], ys: number[] = [];
    for (const c of lay.children) if (set.has(c.id)) { xs.push(c.x, c.x + c.width); ys.push(c.y, c.y + c.height); }
    for (const e of lay.edges) {
      const [s, t] = ends[e.id] || [];
      if (set.has(s) && set.has(t)) for (const p of ptsOf(e)) { xs.push(p.x); ys.push(p.y); }
    }
    if (!xs.length) continue;
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const mx = (x0 + x1) / 2, my = (y0 + y1) / 2, ww = w(m.id);
    const box = (x: number, y: number): Box => ({ x: x - ww / 2, y: y - H / 2, w: ww, h: H });
    let got: Pt | null = null;
    const R = Math.max(x1 - x0, y1 - y0) / 2 + 60;
    for (let r = 0; r <= R && !got; r += 8) {
      const n = r ? Math.max(8, Math.round(r / 4)) : 1;
      for (let i = 0; i < n; i++) {
        const a = (i / n) * Math.PI * 2;
        const x = mx + r * Math.cos(a) * 1.6, y = my + r * Math.sin(a);
        if (obstacles.some((o) => rectsMeet(o, box(x, y)))) continue;
        got = { x, y }; break;
      }
    }
    got ||= { x: mx, y: my };
    obstacles.push(box(got.x, got.y));
    out[m.id] = got;
  }
  return out;
}
