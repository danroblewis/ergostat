/* C9 Dynamics' `layout: snake` (v2's proposal 3; the component sheet's chirp render): a chain longer than the width
   laid out in rows of `per-row` stocks, each row turning back, the turn at the edge (the pipe drops from the row's
   last stock into the next row's first, in the same column); a flow that skips stocks drops between the rows; an
   inflow from outside comes in from before the first stock or from above, an outflow leaves after the last or below.
   What is not on the chain (auxiliaries, closed systems, stubs, pending frames) is laid out by ELK under it, its links
   to the chain straight. Plain TypeScript, no DOM: it returns what layoutDynamics returns. */
// @ts-ignore: the bundled build has the API's types
import ELK from "elkjs/lib/elk.bundled.js";
import { textWidth, type Pt } from "./geom";
import { flowOrder, SD_STOCK, sdLabelLines, sdSize, type Layout, type Placed } from "./layout";

const elk = new (ELK as any)();
const VALVES = new Set(["valve", "disturbance"]);
const ROW_GAP = 150, CLOUD: [number, number] = [46, 30], LANE = 14;

interface Box extends Placed { vertical?: boolean }
const centre = (b: Box): Pt => ({ x: b.x + b.width / 2, y: b.y + b.height / 2 });
/** Where a pipe meets a stock along its row: at the middle of its name and level, whatever lines are under them. */
const pipeY = (b: Box) => b.y + SD_STOCK.H / 2;

/** Where the line from a box's centre toward ``to`` leaves the box. */
function border(b: Box, to: Pt): Pt {
  const c = centre(b), dx = to.x - c.x, dy = to.y - c.y;
  if (!dx && !dy) return c;
  const k = Math.min(dx ? (b.width / 2) / Math.abs(dx) : Infinity, dy ? (b.height / 2) / Math.abs(dy) : Infinity);
  return { x: c.x + dx * k, y: c.y + dy * k };
}
const section = (pts: Pt[]) => ({ sections: [{ startPoint: pts[0], endPoint: pts[pts.length - 1], bendPoints: pts.slice(1, -1) }] });

/** The stocks in chain order: from where items first arrive, each followed by the stock its flow fills next. */
export function chainOf(g: any): string[] {
  const kind = Object.fromEntries(g.nodes.map((n: any) => [n.id, n.kind]));
  const from: Record<string, string> = {}, to: Record<string, string> = {};
  for (const e of g.edges) if (e.kind === "pipe") { if (VALVES.has(kind[e.target])) from[e.target] = e.source; if (VALVES.has(kind[e.source])) to[e.source] = e.target; }
  const order = flowOrder(g).filter((id) => kind[id] === "stock");
  const rank = Object.fromEntries(order.map((id, i) => [id, i]));
  const next: Record<string, string[]> = {}, fed = new Set<string>();
  const pairs = [...Object.keys(from).map((v) => [from[v], to[v]]),     // through a valve, or (Level 1) one pipe
    ...g.edges.filter((e: any) => e.kind === "pipe").map((e: any) => [e.source, e.target])];
  for (const [a, b] of pairs) if (kind[a] === "stock" && kind[b] === "stock") { (next[a] ||= []).push(b); fed.add(b); }
  const seen = new Set<string>(), chain: string[] = [];
  for (const s0 of [...order.filter((s) => !fed.has(s)), ...order]) {
    let s: string | undefined = s0;
    while (s && !seen.has(s)) {
      seen.add(s); chain.push(s);
      s = (next[s] || []).filter((t) => !seen.has(t)).sort((x, y) => rank[x] - rank[y])[0];
    }
  }
  return chain;
}

export async function layoutSnake(g: any, perRow = 4): Promise<Layout> {
  perRow = Math.max(2, Math.min(12, Math.round(perRow) || 4));
  const byId: Record<string, any> = Object.fromEntries(g.nodes.map((n: any) => [n.id, n]));
  const size = (id: string) => sdSize(byId[id]);
  const labelW = (id: string) => Math.max(0, ...sdLabelLines(byId[id]).map((l) => textWidth(l.text))) + 4;
  const chain = chainOf(g);
  const slot = Object.fromEntries(chain.map((id, i) => [id, i]));
  const W = Math.max(120, ...chain.map((id) => size(id)[0])), H = Math.max(58, ...chain.map((id) => size(id)[1]));
  const valves = g.nodes.filter((n: any) => VALVES.has(n.kind)).map((n: any) => n.id);
  const gapX = Math.max(120, ...valves.map((v: string) => labelW(v) + 16));
  const pitch = W + gapX, x0 = gapX, y0 = 70;
  const rowOf = (i: number) => Math.floor(i / perRow);
  const colOf = (i: number) => (rowOf(i) % 2 === 0 ? i % perRow : perRow - 1 - (i % perRow));
  const leftward = (i: number) => rowOf(i) % 2 === 1;
  const placed: Record<string, Box> = {};
  for (const [i, id] of chain.entries()) {
    const [w, h] = size(id);
    placed[id] = { id, x: x0 + colOf(i) * pitch + (W - w) / 2, y: y0 + rowOf(i) * (H + ROW_GAP), width: w, height: h };
  }
  const rows = chain.length ? rowOf(chain.length - 1) + 1 : 0;
  const rowBottom = (r: number) => y0 + r * (H + ROW_GAP) + H;
  const edges: any[] = [];
  const pipeOf: Record<string, any[]> = {};
  for (const e of g.edges) if (e.kind === "pipe") { (pipeOf[e.source] ||= []).push(e); (pipeOf[e.target] ||= []).push(e); }
  const into = (v: string) => (pipeOf[v] || []).find((e) => e.target === v);
  const out = (v: string) => (pipeOf[v] || []).find((e) => e.source === v);
  const putValve = (v: string, at: Pt, vertical: boolean) => {
    const [w, h] = size(v), lw = labelW(v), lh = sdLabelLines(byId[v]).length * 16;
    placed[v] = { id: v, x: at.x - w / 2, y: at.y - h / 2, width: w, height: h, vertical,
      labels: lh ? [vertical ? { x: w + 6, y: (h - lh) / 2, width: lw, height: lh, align: "start" } : { x: (w - lw) / 2, y: h + 2, width: lw, height: lh }] : [] };
  };
  const putCloud = (c: string, at: Pt) => { placed[c] = { id: c, x: at.x - CLOUD[0] / 2, y: at.y - CLOUD[1] / 2, width: CLOUD[0], height: CLOUD[1] }; };
  // the route of each pipe pair (in → valve → out), its points, and where on it the valve sits
  const valveRoute = (v: string, pts: Pt[], at: Pt, vertical: boolean, seg = 1) => {   // (the valve on pts[seg-1] → pts[seg])
    putValve(v, at, vertical);
    const a = into(v), b = out(v);
    if (a) edges.push({ id: a.id, ...section([...pts.slice(0, seg), at]) });
    if (b) edges.push({ id: b.id, ...section([at, ...pts.slice(seg)]) });
  };
  // each flow: a valve between its two pipes, or (Level 1, its valve left out) one pipe
  const links: { v: string; a?: string; b?: string; pipe?: any }[] = [
    ...valves.map((v: string) => ({ v, a: into(v)?.source, b: out(v)?.target })),
    ...g.edges.filter((e: any) => e.kind === "pipe" && !VALVES.has(byId[e.source]?.kind) && !VALVES.has(byId[e.target]?.kind))
      .map((e: any) => ({ v: e.id, a: e.source, b: e.target, pipe: e }))];
  const ins: Record<string, number> = {}, outs: Record<string, number> = {};
  let lane = 0;
  for (const L of links) {
    const { a, b } = L;
    const route = (_v: string, pts: Pt[], at: Pt, vertical: boolean, seg = 1) =>
      (L.pipe ? edges.push({ id: L.pipe.id, ...section(pts) }) : valveRoute(L.v, pts, at, vertical, seg));
    const v = L.v;
    const A = a ? placed[a] : undefined, B = b ? placed[b] : undefined;
    const isStock = (id?: string) => id != null && slot[id] != null;
    if (isStock(a) && isStock(b)) {
      const i = slot[a!], j = slot[b!];
      if (j === i + 1 && rowOf(i) === rowOf(j)) {             // along the row
        const back = leftward(i), y = pipeY(A!);
        const p = { x: back ? A!.x : A!.x + A!.width, y }, q = { x: back ? B!.x + B!.width : B!.x, y };
        route(v, [p, q], { x: (p.x + q.x) / 2, y }, false);
      } else if (colOf(i) === colOf(j)) {                     // the turn, or a drop in one column
        const down = rowOf(j) > rowOf(i), x = centre(A!).x;
        const p = { x, y: down ? A!.y + A!.height : A!.y }, q = { x, y: down ? B!.y : B!.y + B!.height };
        route(v, [p, q], { x, y: (p.y + q.y) / 2 }, true);
      } else {                                                // a flow that skips stocks: dropping between the rows
        const r = Math.min(rowOf(i), rowOf(j)), y = rowBottom(r) + ROW_GAP / 2 + (lane++ % 3 - 1) * LANE;
        const down = rowOf(j) > rowOf(i), same = rowOf(j) === rowOf(i);
        const ax = centre(A!).x + W / 4, bx = centre(B!).x - W / 4;
        const p = { x: ax, y: A!.y + A!.height }, q = { x: bx, y: same || !down ? B!.y + B!.height : B!.y };
        const pts = [p, { x: ax, y }, { x: bx, y }, q];
        route(v, pts, { x: (ax + bx) / 2, y }, false, 2);
      }
    } else if (isStock(b)) {                                  // from outside: before the first stock, or from above
      const j = slot[b!], n = ins[b!] = (ins[b!] ?? -1) + 1;
      if (j === 0) {
        const y = pipeY(B!) + n * 50, x = B!.x - gapX + CLOUD[0] / 2 - 30;
        if (a) putCloud(a, { x, y });
        route(v, [{ x: x + CLOUD[0] / 2, y }, { x: B!.x, y: pipeY(B!) + n * 12 }], { x: (x + B!.x) / 2 + 6, y }, false);
      } else {
        const x = centre(B!).x - n * 54, y = B!.y - 96;
        if (a) putCloud(a, { x, y });
        route(v, [{ x, y: y + CLOUD[1] / 2 }, { x, y: B!.y }], { x, y: (y + B!.y) / 2 + 6 }, true);
      }
    } else if (isStock(a)) {                                  // to outside: after the last stock, or below
      const i = slot[a!], n = outs[a!] = (outs[a!] ?? -1) + 1;
      if (i === chain.length - 1 && n === 0) {
        const back = leftward(i), y = pipeY(A!), p = { x: back ? A!.x : A!.x + A!.width, y };
        const x = back ? p.x - gapX + 10 : p.x + gapX - 10;
        if (b) putCloud(b, { x, y });
        route(v, [p, { x: back ? x + CLOUD[0] / 2 : x - CLOUD[0] / 2, y }], { x: (p.x + x) / 2, y }, false);
      } else {
        const x = centre(A!).x + (n - (i === chain.length - 1 ? 1 : 0)) * 54 + W / 4, y = A!.y + A!.height + 90;
        if (b) putCloud(b, { x, y });
        route(v, [{ x, y: A!.y + A!.height }, { x, y: y - CLOUD[1] / 2 }], { x, y: (A!.y + A!.height + y) / 2 - 6 }, true);
      }
    }
  }
  // the rest, laid out under the chain
  const rest = g.nodes.filter((n: any) => !placed[n.id]);
  const bottom = Math.max(y0, ...Object.values(placed).map((b) => b.y + b.height + (b.labels?.[0] ? b.labels[0].height + 4 : 0)));
  if (rest.length) {
    const ids = new Set(rest.map((n: any) => n.id));
    const lay = await elk.layout({ id: "rest", layoutOptions: { "elk.algorithm": "layered", "elk.direction": "RIGHT", "elk.edgeRouting": "POLYLINE",
      "elk.spacing.nodeNode": "28", "elk.layered.spacing.nodeNodeBetweenLayers": "56", "elk.spacing.componentComponent": "40" },
      children: rest.map((n: any) => { const [w, h] = sdSize(n); return { id: n.id, width: w, height: h }; }),
      edges: g.edges.filter((e: any) => ids.has(e.source) && ids.has(e.target)).map((e: any) => ({ id: e.id, sources: [e.source], targets: [e.target] })) });
    const dy = (rows ? bottom : 0) + 56;
    for (const c of lay.children || []) {
      const lines = sdLabelLines(byId[c.id]), lw = Math.max(0, ...lines.map((l) => textWidth(l.text))) + 4;
      placed[c.id] = { id: c.id, x: c.x + x0, y: c.y + dy, width: c.width, height: c.height,
        labels: lines.length ? [{ x: (c.width - lw) / 2, y: c.height + 2, width: lw, height: lines.length * 16 }] : [] };
    }
    for (const e of lay.edges || []) {
      const s = e.sections?.[0];
      if (s) edges.push({ id: e.id, ...section([s.startPoint, ...(s.bendPoints || []), s.endPoint].map((p: Pt) => ({ x: p.x + x0, y: p.y + dy }))) });
    }
  }
  const routed = new Set(edges.map((e) => e.id));
  for (const e of g.edges) {                                  // the links left: straight, box to box
    if (routed.has(e.id)) continue;
    const A = placed[e.source], B = placed[e.target];
    if (!A || !B) continue;
    edges.push({ id: e.id, ...section([border(A, centre(B)), border(B, centre(A))]) });
  }
  const children = Object.values(placed);
  const width = Math.max(0, ...children.map((c) => c.x + c.width)) + x0, height = Math.max(0, ...children.map((c) => c.y + c.height)) + 40;
  return { children, edges, width, height, hulls: [] };
}
