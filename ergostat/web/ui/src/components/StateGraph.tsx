import { useEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { materializationHref } from "../lib/hrefs";
import { AppLink } from "./ui";

/* A materialization's graph of states (SPEC §5a, *The materialization's page*): its states as chips with how many items are in
   each now, and an arrow only for a move its items have made (from the listing's `moves`, which the item index counts
   as it folds them), with how many times; never the declared list with an arrow between neighbours. Laid out left to
   right in the order items pass through (each state after the states that lead into it, a side exit branching off
   where it leaves), a move back to an earlier state drawn under the chips as a back edge; the moves into a state from
   nowhere (its arrivals) as an entry from the left; a finishing state boxed double. A state no item has reached yet is
   drawn faded where it belongs, with no arrow: a finishing state in the last column, any other after the states
   declared before it. Small and plain: chips are HTML (each filters the list, as before), the lines an SVG under
   them. */

export type Move = { from: string | null; to: string; n: number; /** its place in what was drawn (C6: an edge's words) */ i?: number };

const COL_GAP = 56, ROW_H = 24, ROW_GAP = 8, ENTRY = 30, CH = 8.4, PAD = 22, BACK = 16;
const ROW_G = ROW_GAP;
/** A box's line of words under its name (C6's `node.lines`), and the room a group's name takes over its boxes. */
const LINE_H = 17, GROUP_PAD = 12;
/** An edge's count: its words this tall, and this wide a character (the canvas's small type, --canvas-sm). */
const LABEL_H = 12, LABEL_CH = 6.6, LANE = 14;

let measurer: CanvasRenderingContext2D | null | undefined;
/** How wide a chip's words are drawn (the page's type, its count bold): measured, so a chip is never narrower than its
 *  name (UPPER CASE is wider than an estimate); an estimate where nothing can measure. */
function wordsWidth(s: string): number {
  if (measurer === undefined) {
    try {
      measurer = document.createElement("canvas").getContext("2d");
      if (measurer) {
        const css = getComputedStyle(document.body);
        measurer.font = `600 ${css.getPropertyValue("--text").trim() || "14px"} ${css.getPropertyValue("--font").trim() || "system-ui, sans-serif"}`;
      }
    } catch { measurer = null; }
  }
  return measurer ? measurer.measureText(s).width : s.length * CH;
}

export type Layout = {
  nodes: { st: string; x: number; y: number; w: number; rank: number; reached: boolean }[];
  edges: { from: string; to: string; n: number; back: boolean; i?: number }[];
  entries: { to: string; n: number }[];
  unreached: string[];
  width: number; height: number;
  /** laid out top to bottom (a rank a row), not left to right (a rank a column) */
  down?: boolean;
};

/** How a graph is laid out beyond its states and moves: `down` (top to bottom), each node's words (`label`, its width
 *  taken from them), and the nodes reached besides those a move or a count names (`reached`). */
export interface LayoutHow {
  down?: boolean; label?: (s: string) => string; reached?: Set<string>;
  /** boxes (C6's `node.lines`): every node this tall, this far apart in a column, columns this far apart */
  height?: number; rowGap?: number; colGap?: number;
  /** a node's width of its own (its widest line), in place of its count and label's */
  width?: (s: string) => number;
  /** a node's group (C6's `group`): a column's nodes of one group kept together */
  group?: (s: string) => string;
  /** whether a move decides the layers (C6's `edge.orders`: a one-to-one does not): one that does not is drawn where
   *  its ends fall, a move back when its source is in a later layer */
  orders?: (m: Move) => boolean;
}
const RANK_GAP = 40;

/** Where each state goes: its rank (the longest way into it, back edges left out) and its row in that rank. */
export function layoutStates(states: string[], counts: Record<string, number>, moves: Move[], ends: Set<string> = new Set(),
  how: LayoutHow = {}): Layout {
  const order = [...states];
  for (const m of moves) for (const s of [m.from, m.to]) if (s && !order.includes(s)) order.push(s);
  for (const s of Object.keys(counts)) if (s && counts[s] && !order.includes(s)) order.push(s);
  const idx = (s: string) => order.indexOf(s);
  const RH = how.height ?? ROW_H, RG = how.rowGap ?? ROW_G, CG = how.colGap ?? COL_GAP;
  const grp = (s: string) => (how.group ? how.group(s) : "");
  const moved = moves.filter((m) => m.from && m.from !== m.to) as { from: string; to: string; n: number; i?: number }[];
  const entries = moves.filter((m) => !m.from).map((m) => ({ to: m.to, n: m.n }));
  const active = new Set<string>([...moved.flatMap((m) => [m.from, m.to]), ...entries.map((e) => e.to),
    ...order.filter((s) => counts[s]), ...order.filter((s) => how.reached?.has(s))]);
  const nodes = order.filter((s) => active.has(s));
  const out = new Map<string, string[]>(nodes.map((s) => [s, []]));
  const orders = (m: Move) => !how.orders || how.orders(m);
  const ordering = moved.filter(orders);
  for (const m of ordering) out.get(m.from)!.push(m.to);
  for (const v of out.values()) v.sort((a, b) => idx(a) - idx(b));
  // back edges: a move to a state still on the way (a depth-first walk from the entries, then the rest, in order)
  const back = new Set<string>(), seen = new Set<string>(), on = new Set<string>();
  const walk = (s: string) => {
    seen.add(s); on.add(s);
    for (const t of out.get(s)!) {
      if (on.has(t)) back.add(`${s}\u0000${t}`);
      else if (!seen.has(t)) walk(t);
    }
    on.delete(s);
  };
  for (const s of [...entries.map((e) => e.to).sort((a, b) => idx(a) - idx(b)), ...nodes]) if (!seen.has(s)) walk(s);
  const fwd = ordering.filter((m) => !back.has(`${m.from}\u0000${m.to}`));
  const rank = new Map<string, number>(nodes.map((s) => [s, 0]));
  for (let i = 0; i < nodes.length; i++) {             // longest path, relaxed (a DAG once back edges are out)
    let changed = false;
    for (const m of fwd) {
      const r = rank.get(m.from)! + 1;
      if (r > rank.get(m.to)!) { rank.set(m.to, r); changed = true; }
    }
    if (!changed) break;
  }
  // the states not reached yet, placed where they belong (no move says where, the model does): a finishing one in the
  // last column, any other one column after the reached states declared before it
  const unreached = order.filter((s) => !active.has(s));
  const top = Math.max(0, ...nodes.map((s) => rank.get(s)!));
  for (const s of unreached) {
    const before = nodes.filter((r) => idx(r) < idx(s)).map((r) => rank.get(r)!);
    rank.set(s, ends.has(s) ? Math.max(top, before.length ? Math.max(...before) + 1 : 0) : before.length ? Math.min(Math.max(...before) + 1, top) : 0);
  }
  const all = [...nodes, ...unreached];
  const ranks: string[][] = [];
  for (const s of all) (ranks[rank.get(s)!] ||= []).push(s);
  const row = new Map<string, number>();
  ranks.forEach((col, r) => {                          // each column ordered by where its sources sit, then in order
    const bary = (s: string) => {
      const ins = fwd.filter((m) => m.to === s && row.has(m.from)).map((m) => row.get(m.from)!);
      return ins.length ? ins.reduce((a, b) => a + b, 0) / ins.length : Infinity;
    };
    if (r > 0) col.sort((a, b) => Number(!active.has(a)) - Number(!active.has(b)) || bary(a) - bary(b) || idx(a) - idx(b));
    if (how.group) col.sort((a, b) => grp(a).localeCompare(grp(b)));   // (stable: a group's nodes together, in order)
    col.forEach((s, i) => row.set(s, i));
  });
  // (groups: each a band of rows across every column, as tall as its tallest column, so no two groups' frames meet)
  if (how.group) {
    let start = 0;
    for (const g of [...new Set(all.map(grp))].sort()) {
      const of = ranks.map((col) => (col || []).filter((s) => grp(s) === g));
      of.forEach((ss) => ss.forEach((s, i) => row.set(s, start + i)));
      start += Math.max(0, ...of.map((ss) => ss.length));
    }
  }
  const wOf = (s: string) => (how.width ? how.width(s) : Math.ceil(wordsWidth(`${counts[s] || 0} ${how.label ? how.label(s) : s}`) + PAD));
  // (a move that orders nothing: back only when its source is in a later layer than its target)
  const isBack = (m: { from: string; to: string }) => (orders(m as Move) ? back.has(`${m.from}\u0000${m.to}`) : rank.get(m.from)! > rank.get(m.to)!);
  const hasBack = moved.some(isBack);
  if (how.down) {                                      // a rank a row, top to bottom; a move back drawn at the right
    const y0 = entries.length ? ENTRY : 0;
    const rowW = ranks.map((col) => (col || []).reduce((w, s) => w + wOf(s) + CG / 2, 0) - CG / 2);
    const wide = Math.max(0, ...rowW);
    const down = ranks.flatMap((col, r) => {
      let x = (wide - rowW[r]) / 2;
      return (col || []).map((s) => {
        const n = { st: s, rank: r, x, y: y0 + r * (RH + RANK_GAP + (how.height ? CG / 2 : 0)), w: wOf(s), reached: active.has(s) };
        x += n.w + CG / 2;
        return n;
      });
    });
    return {
      nodes: down, edges: moved.map((m) => ({ ...m, back: isBack(m) })), entries, unreached,
      width: all.length ? wide + (hasBack ? BACK + 24 : 0) : 0,
      height: all.length ? y0 + ranks.length * (RH + RANK_GAP + (how.height ? CG / 2 : 0)) - RANK_GAP - (how.height ? CG / 2 : 0) : 0, down: true,
    };
  }
  const colW = ranks.map((col) => Math.max(...(col || []).map(wOf), 0));
  const x0 = entries.length ? ENTRY : 0;
  const colX: number[] = [];
  colW.reduce((x, w, i) => { colX[i] = x; return x + w + CG; }, x0);
  const tall = Math.max(1, ...ranks.map((c) => (c || []).length), ...[...row.values()].map((r) => r + 1));
  const placed = all.map((s) => ({ st: s, rank: rank.get(s)!, x: colX[rank.get(s)!], y: row.get(s)! * (RH + RG) + (how.group ? RG / 2 : 0), w: colW[rank.get(s)!], reached: active.has(s) }));
  return {
    nodes: placed,
    edges: moved.map((m) => ({ ...m, back: isBack(m) })),
    entries,
    unreached,
    width: all.length ? colX[colX.length - 1] + colW[colW.length - 1] : 0,
    height: all.length ? tall * (RH + RG) - RG + (how.group ? RG : 0) + (hasBack ? BACK + 12 : 0) : 0,
  };
}

/** Points along a path this component wrote (absolute M, L, H, V, C, Q), every `step` along its length, each with which
 *  way the line runs there: where an edge's words may sit on it. */
function along(d: string, step = 6): { x: number; y: number; flat: boolean; t: number }[] {
  const toks = d.match(/[MLHVCQ]|-?\d*\.?\d+(?:e-?\d+)?/g) || [];
  const pts: [number, number][] = [];
  let i = 0, x = 0, y = 0, cmd = "M";
  const num = () => Number(toks[i++]);
  while (i < toks.length) {
    if (/[MLHVCQ]/.test(toks[i])) cmd = toks[i++];
    if (cmd === "M" || cmd === "L") { x = num(); y = num(); pts.push([x, y]); }
    else if (cmd === "H") { x = num(); pts.push([x, y]); }
    else if (cmd === "V") { y = num(); pts.push([x, y]); }
    else if (cmd === "C" || cmd === "Q") {
      const c = cmd === "C" ? [num(), num(), num(), num()] : [num(), num()];
      const x3 = num(), y3 = num(), x0 = x, y0 = y;
      for (let k = 1; k <= 12; k++) {
        const t = k / 12, u = 1 - t;
        pts.push(cmd === "C"
          ? [u * u * u * x0 + 3 * u * u * t * c[0] + 3 * u * t * t * c[2] + t * t * t * x3, u * u * u * y0 + 3 * u * u * t * c[1] + 3 * u * t * t * c[3] + t * t * t * y3]
          : [u * u * x0 + 2 * u * t * c[0] + t * t * x3, u * u * y0 + 2 * u * t * c[1] + t * t * y3]);
      }
      x = x3; y = y3;
    } else i++;
  }
  const seg = pts.slice(1).map((p, k) => Math.hypot(p[0] - pts[k][0], p[1] - pts[k][1]));
  const total = seg.reduce((a, b) => a + b, 0);
  const out: { x: number; y: number; flat: boolean; t: number }[] = [];
  let k = 0, run = 0;
  for (let s = step; s < total - step; s += step) {
    while (k < seg.length - 1 && run + seg[k] < s) run += seg[k++];
    const f = seg[k] ? (s - run) / seg[k] : 0, [ax, ay] = pts[k], [bx, by] = pts[k + 1];
    out.push({ x: ax + (bx - ax) * f, y: ay + (by - ay) * f, flat: Math.abs(bx - ax) >= Math.abs(by - ay), t: s / total });
  }
  return out;
}

type Box = { x0: number; x1: number; y0: number; y1: number };
const hits = (a: Box, b: Box) => a.x0 < b.x1 && a.x1 > b.x0 && a.y0 < b.y1 && a.y1 > b.y0;

// the room an edge's words take, a line each as `lines` draws them (the first over the line, the rest under it;
// down: each under the last), from where they are anchored
function room(lx: number, ly: number, anchor: string, words: string[], down: boolean): Box {
  const w = Math.max(0, ...words.map((x) => x.length * LABEL_CH));
  const x0 = anchor === "middle" ? lx - w / 2 : anchor === "end" ? lx - w : lx;
  const above = down ? 1 : Math.ceil(words.length / 2), below = words.length - above;
  return { x0: x0 - 2, x1: x0 + w + 2, y0: ly - above * LABEL_H + 2,
    y1: down ? ly + (words.length - 1) * LABEL_H + 3 : below ? ly + 16 + (below - 1) * LABEL_H + 3 : ly + 3 };
}

const placedCache = new Map<string, { lx: number; ly: number; anchor: string }[]>();
/** Where each edge's words go: on its own line, never over a box, another edge's words or the words at an edge's end
 *  (`taken`), and over as little of the other lines as can be. Its place as drawn first (the middle of its run, the top of
 *  its lane); else the nearest place along its line that is better (over or under a run along the rows, either side of a
 *  run across them). A label-placement search over candidates along each line, as cartography places a road's name. */
function placeWords(es: { d: string; lx: number; ly: number; anchor: string; words: string[] }[], fixed: Box[], down: boolean) {
  const key = JSON.stringify([es, fixed, down]);
  const hit = placedCache.get(key);
  if (hit) return hit;
  const taken = [...fixed];
  const lines = es.map((x) => along(x.d, 4));
  const out = es.map((x, j) => {
    const tries = [{ lx: x.lx, ly: x.ly, anchor: x.anchor },
      ...along(x.d).sort((p, q) => Math.abs(p.t - 0.5) - Math.abs(q.t - 0.5))
        .flatMap((p) => (p.flat ? [{ lx: p.x, ly: p.y - 4, anchor: "middle" }, { lx: p.x, ly: p.y + LABEL_H, anchor: "middle" }]
          : [{ lx: p.x + 5, ly: p.y + 4, anchor: "start" }, { lx: p.x - 5, ly: p.y + 4, anchor: "end" }]))];
    let best = tries[0], least = Infinity;
    for (const c of tries) {
      const r = room(c.lx, c.ly, c.anchor, x.words, down);
      let score = 1000 * taken.filter((t) => hits(r, t)).length;
      if (score >= least) continue;
      for (let k = 0; k < lines.length && score < least; k++)
        if (k !== j) for (const p of lines[k]) if (p.x > r.x0 && p.x < r.x1 && p.y > r.y0 && p.y < r.y1) score++;
      if (score < least) { best = c; least = score; }
      if (!least) break;
    }
    taken.push(room(best.lx, best.ly, best.anchor, x.words, down));
    return best;
  });
  if (placedCache.size > 64) placedCache.clear();
  placedCache.set(key, out);
  return out;
}

/** A graph wider than its box scrolls sideways, and says so: a fade at the edge with more past it, and "more →".
 *  Never cut off unseen. */
function Scrolled({ children, moves, onWidth }: { children: ReactNode; moves: number; onWidth?: (w: number) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState<{ left: boolean; right: boolean }>({ left: false, right: false });
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const look = () => {
      const left = el.scrollLeft > 1, right = el.scrollLeft + el.clientWidth < el.scrollWidth - 1;
      setMore((m) => (m.left === left && m.right === right ? m : { left, right }));
      onWidth?.(el.clientWidth);
    };
    look();
    const ro = new ResizeObserver(look);
    ro.observe(el);
    if (el.firstElementChild) ro.observe(el.firstElementChild);
    el.addEventListener("scroll", look, { passive: true });
    return () => { ro.disconnect(); el.removeEventListener("scroll", look); };
  }, []);
  return (
    <div className={`sg-scroll${more.left ? " more-left" : ""}${more.right ? " more-right" : ""}`} data-overflows={more.left || more.right ? 1 : 0}>
      <div ref={box} className="state-graph" data-moves={moves} tabIndex={more.left || more.right ? 0 : undefined}>{children}</div>
      {more.right && <button type="button" className="sg-more" aria-label="Scroll to see more of the graph"
        onClick={() => box.current?.scrollBy({ left: box.current.clientWidth * 0.8, behavior: "smooth" })}>more →</button>}
    </div>
  );
}

/** A node's kind as a datasheet in its box (C6's `node.datasheet`, an ERD: modelquery/associations.py node_sheet): what
 *  it is, its facts (its items, its key), and its fields, each its type's word and what its items hold. */
export interface SheetBox {
  description?: string | null; facts?: string[];
  fields: { name: string; word?: string | null; held?: string | null; fill?: string | null; inferred?: boolean; description?: string | null }[];
  /** its fields in all (the rest past `fields` not sent) and the ones a box shows before "N more fields" */
  count?: number; shown?: number;
}
/** A datasheet box: this wide; its name's line, its description's two lines, a field's line. */
const SHEET_W = 300, SHEET_MIN = 220, SHEET_HEAD = 26, SHEET_DESC = 34, SHEET_ROW = 18, SHEET_SHOWN = 6;

/** What a node is beyond the materialization listing's states: its words, where a click on it goes, the nodes reached
 *  besides those a move names, and what an edge says (none: its count). The Graph component (C6) draws any graph so. */
export interface GraphHow {
  /** the nodes hold no measure (a production chain, a lineage): their boxes unnumbered, the edges' counts still said */
  bare?: boolean;
  label?: (st: string) => string;
  href?: (st: string) => string | null;
  reached?: Set<string>;
  edgeLabel?: (from: string, to: string, n: number) => string;
  down?: boolean;
  /** what a click on a node is for (its title) */
  says?: string;
  /** boxes: a few lines of words under each node's name (C6's `node.lines`) */
  lines?: (st: string) => string[];
  /** each edge's words, a line each, by its place in `k.moves` (C6's `edge.text`); drawn whether counts are or not */
  edgeText?: (i: number) => string[];
  /** words at each end of an edge, beside the node they count (C6's `edge.ends`) */
  ends?: (i: number) => { from?: string; to?: string };
  /** an edge drawn dashed (C6's `edge.dashed`: inferred) */
  dashed?: (i: number) => boolean;
  /** where a click on an edge goes (C6's `edge.link`) */
  edgeHref?: (i: number) => string | null;
  /** a node's group (C6's `group`): a group's nodes boxed together under its name; "" none */
  group?: (st: string) => string;
  /** a node that is an agent's block (C6's `node.rung`): its rung's word, drawn small in it, the box in the Blocks
   *  diagram's ink; null a thing (a kind of thing, a state): a plain box */
  rung?: (st: string) => string | null;
  /** a node's kind as a datasheet (C6's `node.datasheet`: an ERD's box); its first `sheetFields` fields shown (6), the
   *  rest opened in place over the graph, never growing it (the page's solver sized the panel for the box shut) */
  sheet?: (st: string) => SheetBox | null;
  sheetFields?: number;
  /** whether an edge decides the layers (C6's `edge.orders`), by its place in `k.moves` */
  orders?: (i: number) => boolean;
}

/** `onState`: a chip chosen filters the page's list (none: it leads to the materialization's list in that state); `counts`
 *  false: the chips and arrows without their numbers; `reached`: only the states its items have been in (a card's
 *  small graph: none faded in waiting). `how`: a graph of other nodes than one materialization's states (C6). */
export function StateGraph({ k, state, onState, counts: numbered = true, reached = false, how = {} }: {
  k: any; state?: string | null; onState?: (st: string | null) => void; counts?: boolean; reached?: boolean; how?: GraphHow;
}) {
  const go = useNavigate();
  // what the pointer is on: a node (it, its edges and its neighbours lit) or an edge (it and its two ends); the rest fades
  const [hov, setHov] = useState<{ node?: string; edge?: string } | null>(null);
  const [opened, setOpened] = useState<string | null>(null);     // (a datasheet box opened to all its fields)
  const counts: Record<string, number> = k.counts || {};
  const moves: Move[] = k.moves || [];
  const ends = new Set<string>(k.lives_on ? [] : [...(k.finished || []), ...(k.final || [])]);
  const states: string[] = (k.states || []).filter((s: string) => !reached || counts[s] || moves.some((m) => m.from === s || m.to === s));
  const said = (st: string) => (how.label ? how.label(st) : st);
  const rungOf = (st: string) => (how.rung ? how.rung(st) : null);
  const edgeKey = (m: { from: string | null; to: string; i?: number }) => `${m.from}>${m.to}>${m.i ?? ""}`;
  let litNodes: Set<string> | null = null, litEdges: Set<string> | null = null;
  if (hov?.node) {
    const mine = moves.filter((m) => m.from === hov.node || m.to === hov.node);
    litEdges = new Set(mine.map(edgeKey));
    litNodes = new Set([hov.node, ...mine.flatMap((m) => [m.from, m.to]).filter((x): x is string => !!x)]);
  } else if (hov?.edge) {
    const m = moves.find((x) => edgeKey(x) === hov.edge);
    litEdges = new Set([hov.edge]);
    litNodes = new Set(m ? [m.from, m.to].filter((x): x is string => !!x) : []);
  }
  // boxes (C6's node.lines): each node its name and a few lines under it, all as tall as the one with most lines; the
  // columns as far apart as the widest edge's words and its ends need
  const sheetOf = (st: string) => (how.sheet ? how.sheet(st) : null);
  const sheeted = !!how.sheet && states.some((s) => !!sheetOf(s));
  const boxed = !!how.lines || sheeted;
  const linesOf = (st: string) => (how.lines && !sheeted ? how.lines(st) : []);
  const most = boxed ? Math.max(0, ...states.map((s) => linesOf(s).length)) : 0;
  const shownOf = (b: SheetBox) => Math.min(b.fields.length, how.sheetFields ?? b.shown ?? SHEET_SHOWN);
  const moreOf = (b: SheetBox) => Math.max(0, (b.count ?? b.fields.length) - shownOf(b));
  // (a datasheet box: as tall as the one with most fields shown, and its "N more fields" line when any has more)
  const sheetH = sheeted ? SHEET_HEAD + SHEET_DESC + SHEET_ROW * Math.max(0, ...states.map((s) => { const b = sheetOf(s); return b ? shownOf(b) : 0; }))
    + (states.some((s) => { const b = sheetOf(s); return !!b && moreOf(b) > 0; }) ? SHEET_ROW : 0) + 10 : 0;
  const H = sheeted ? sheetH : boxed ? ROW_H + most * LINE_H + 8 : ROW_H;
  const textOf = (m: { n: number; i?: number }) => (how.edgeText && m.i != null ? how.edgeText(m.i).filter((x) => x) : []);
  const endsOf = (m: { i?: number }) => (how.ends && m.i != null ? how.ends(m.i) : {});
  const wideText = Math.max(0, ...moves.map((m) => Math.max(0, ...textOf(m).map((x) => x.length * LABEL_CH))));
  const wideEnds = Math.max(0, ...moves.map((m) => { const e = endsOf(m); return ((e.from || "").length + (e.to || "").length) * LABEL_CH; }));
  const colGap = boxed ? Math.max(COL_GAP, Math.ceil(wideText + 56), Math.ceil(wideEnds + 60)) : undefined;
  const grouped = !!how.group && states.some((s) => how.group!(s));
  const ordersOf = how.orders ? (m: Move) => m.i == null || how.orders!(m.i) : undefined;
  // (a move that orders nothing between two boxes of one layer runs down between them: room for its words there)
  const sameRank = sheeted && moves.some((m) => m.from && ordersOf && !ordersOf(m));
  const rowGapOf = Math.max(grouped ? 2 * GROUP_PAD + 22 : 26, sameRank ? Math.max(0, ...moves.map((m) => textOf(m).length)) * LABEL_H + 34 : 0);
  const lay = (sheetW: number) => layoutStates(states, counts, moves, ends, { orders: ordersOf,
    down: how.down, label: how.rung ? (s: string) => [rungOf(s), said(s)].filter(Boolean).join("  ") : how.label, reached: how.reached, ...(boxed ? {
      height: H, rowGap: rowGapOf, colGap,
      width: (s: string) => sheetOf(s) ? sheetW : Math.ceil(Math.max(wordsWidth([rungOf(s), said(s)].filter(Boolean).join("  ")), ...linesOf(s).map((x) => wordsWidth(x) * 0.93)) + PAD),
    } : how.edgeText && wideText > 0 && !how.down ? {
      // (an edge's own words on unboxed chips: the columns as far apart as its widest words, the rows apart enough
      //  that words fanning from one chip do not fall on each other)
      colGap: Math.max(COL_GAP, Math.ceil(wideText + 48)), rowGap: 18,
    } : {}), ...(grouped ? { group: how.group } : {}),
  });
  // (datasheet boxes fit the panel's width: each column's box narrowed by its share of the overflow, down to
  //  SHEET_MIN; past that the graph scrolls)
  const [panelW, setPanelW] = useState(0);
  let L = lay(SHEET_W);
  if (sheeted && panelW > 0) {
    const cols = new Set(L.nodes.filter((n) => sheetOf(n.st)).map((n) => n.rank)).size;
    const over = L.width + (grouped ? 4 * GROUP_PAD + 4 : 0) + 8 - panelW;
    if (over > 0 && cols > 0) L = lay(Math.max(SHEET_MIN, SHEET_W - Math.ceil(over / cols)));
  }
  const at = new Map(L.nodes.map((n) => [n.st, n]));
  const hrefOf = (st: string) => (how.href ? how.href(st) : materializationHref(k.name, `state=${encodeURIComponent(st)}`));
  const edgeSaid = (e: { from: string; to: string; n: number }) => (how.edgeLabel ? how.edgeLabel(e.from, e.to, e.n) : String(e.n));
  const chip = (st: string, style?: React.CSSProperties, unreached = false) => {
    const to = hrefOf(st);
    const title = (ends.has(st) ? `${said(st)}: finishes (an end, boxed double)` : said(st)) + (unreached ? " (no item has reached it yet)" : "")
      + (how.says ? `: ${how.says}` : "");
    const rung = rungOf(st);
    const cls = `stbox${counts[st] ? " some" : ""}${state === st ? " on" : ""}${ends.has(st) ? " final" : ""}${unreached ? " unreached" : ""}${boxed ? " box" : ""}${rung ? " block" : ""}${litNodes?.has(st) ? " lit" : ""}`;
    const rungWord = rung ? <span className="sg-rung">{rung}</span> : null;
    const body = boxed
      ? <><span className="sg-name">{rungWord}{said(st)}</span>{linesOf(st).map((x, i) => <span key={i} className="sg-line">{x}</span>)}</>
      : <>{numbered && !how.bare && <span className="n">{String(counts[st] || 0)}</span>}{rungWord}{said(st)}</>;
    const point = style ? { onMouseEnter: () => setHov({ node: st }), onMouseLeave: () => setHov(null) } : {};
    const sheet = sheetOf(st);
    if (sheet) return <SheetBoxView key={st} st={st} name={said(st)} b={sheet} to={to} cls={cls} style={style} title={title}
      shown={shownOf(sheet)} more={moreOf(sheet)} open={opened === st} onOpen={(x) => setOpened(x ? st : null)} point={point} />;
    if (!to && !onState) return <span key={st} style={style} data-state={st} data-rung={rung || undefined} className={cls} title={title} {...point}>{body}</span>;
    return (
      <a key={st} href={to || "#"} style={style} data-state={st} data-rung={rung || undefined} className={cls} aria-pressed={state === st} title={title} {...point}
        onClick={(ev) => {
          if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.button) return;
          ev.preventDefault();
          if (onState) onState(state === st ? null : st);
          else if (to) go(to);
        }}>
        {body}
      </a>
    );
  };
  const selfs = boxed ? moves.filter((m) => m.from && m.from === m.to && at.has(m.to)) : [];
  if (!moves.length || (boxed && !L.edges.length && !selfs.length && !L.nodes.length)) {
    // no move known (a draft, a record kept nowhere): the chips alone; boxes with no line between them in a row
    return <div className={`state-graph states${boxed ? " boxes" : ""}`} data-moves={0}>{[...states, ...L.unreached.filter((s) => !states.includes(s))]
      .filter((s, i, a) => a.indexOf(s) === i).map((st: string) => chip(st, boxed ? { height: H } : undefined))}</div>;
  }
  const mid = (n: { y: number }) => n.y + H / 2;
  const bottom = L.height - (L.edges.some((e) => e.back) ? 4 : 0);
  const entry = (n: { x: number; y: number; w: number }) => (L.down
    ? { d: `M${n.x + n.w / 2},${n.y - ENTRY + 2} L${n.x + n.w / 2},${n.y - 1}`, x: n.x + n.w / 2 + 6, y: n.y - ENTRY / 2 + 4, anchor: "start" }
    : { d: `M${n.x - ENTRY + 2},${mid(n)} L${n.x - 1},${mid(n)}`, x: n.x - ENTRY / 2, y: mid(n) - 4, anchor: "middle" });
  // a move that skips columns: an arc over the chips on a lane of its own (no two arcs that overlap on one lane), its
  // count at the arc's top, leaving the right half of its source's top and coming down into the left half of its
  // target's, each at its own place there
  const skipping = L.down ? [] : L.edges.filter((e) => !e.back && at.get(e.to)!.rank - at.get(e.from)!.rank > 1)
    .sort((x, y) => (at.get(x.to)!.rank - at.get(x.from)!.rank) - (at.get(y.to)!.rank - at.get(y.from)!.rank)
      || at.get(x.from)!.rank - at.get(y.from)!.rank);
  const lane = new Map<object, number>(), lanes: [number, number][][] = [];
  // boxes: a skipping line goes over them only where nothing stands above either end in its column; else under them,
  // where nothing stands below either end (never through a box)
  const clear = (n: { st: string; rank: number; y: number }, up: boolean) =>
    !L.nodes.some((m) => m.rank === n.rank && m.st !== n.st && (up ? m.y < n.y : m.y > n.y));
  const under = new Map<object, number>(), unders: [number, number][][] = [];
  for (const e of skipping) {
    const a = at.get(e.from)!, b = at.get(e.to)!;
    const r0 = a.rank, r1 = b.rank;
    const below = boxed && !(clear(a, true) && clear(b, true)) && clear(a, false) && clear(b, false);
    const ls = below ? unders : lanes;
    let i = ls.findIndex((l) => l.every(([s, t]) => r1 <= s || t <= r0));
    if (i < 0) { i = ls.length; ls.push([]); }
    ls[i].push([r0, r1]);
    (below ? under : lane).set(e, i);
  }
  const outs = new Map<string, number>(), ins = new Map<string, number>();
  const nth = (m: Map<string, number>, k: string) => { const n = m.get(k) || 0; m.set(k, n + 1); return n; };
  const selfRoom = selfs.length ? 34 : 0;
  const oy = (lanes.length ? (lanes.length + 1) * LANE : 0) + selfRoom;   // the room the arcs take over the chips
  const shown = numbered || !!how.edgeText;
  // boxes: each line leaves its source's right side and enters its target's left side at a place of its own (a box's
  // lines spread down its side in the order of the boxes at their other ends), so no two ends' words fall together
  const side = (key: "from" | "to", other: "from" | "to") => {
    const by = new Map<string, typeof L.edges>();
    for (const e of L.edges) if (!e.back) by.set(e[key], [...(by.get(e[key]) || []), e]);
    const out = new Map<object, number>();
    for (const [n, es] of by) {
      const box = at.get(n)!;
      es.sort((x, y) => at.get(x[other])!.y - at.get(y[other])!.y || at.get(x[other])!.x - at.get(y[other])!.x);
      es.forEach((e, j) => out.set(e, box.y + (H * (j + 1)) / (es.length + 1)));
    }
    return out;
  };
  const leave = boxed && !L.down ? side("from", "to") : null, enter = boxed && !L.down ? side("to", "from") : null;
  const drawn = L.edges.map((e) => {
    const a = at.get(e.from)!, b = at.get(e.to)!;
    let d: string, lx: number, ly: number, anchor = "middle";
    let fx: number, fy: number, tx: number, ty: number, fa = "start", ta = "end";      // (each end's words: C6's ends)
    if (!L.down && a.rank === b.rank) {         // two boxes of one layer (a move that orders nothing): down between them
      const top = a.y < b.y, x = Math.min(a.x, b.x) + 48;
      const y1 = top ? a.y + H : a.y, y2 = top ? b.y - 1 : b.y + H + 1;
      d = `M${x},${y1} V${y2}`;
      lx = x + 10; ly = (y1 + y2) / 2 - ((textOf(e).length || 1) - 1) * LABEL_H / 2 + 4; anchor = "start";
      [fx, fy, tx, ty] = [x - 5, y1 + (top ? 13 : -4), x - 5, y2 + (top ? -4 : 13)]; fa = "end"; ta = "end";
    } else if (L.down && e.back) {                     // at the right, bottom to top
      const x1 = a.x + a.w, x2 = b.x + b.w, y1 = mid(a), y2 = mid(b), r = L.width - 4;
      d = `M${x1},${y1} C${r},${y1} ${r},${y2} ${x2 + 1},${y2}`;
      lx = r - 2; ly = (y1 + y2) / 2; anchor = "end";
      [fx, fy, tx, ty] = [x1 + 4, y1 - 4, x2 + 4, y2 - 4]; ta = "start";
    } else if (L.down) {
      const x1 = a.x + a.w / 2, x2 = b.x + b.w / 2, y1 = a.y + H, y2 = b.y - 1, c = (y2 - y1) / 2;
      d = `M${x1},${y1} C${x1},${y1 + c} ${x2},${y2 - c} ${x2},${y2}`;
      lx = (x1 + x2) / 2 + 6; ly = (y1 + y2) / 2 + 4; anchor = "start";
      [fx, fy, tx, ty] = [x1 - 5, y1 + 13, x2 - 5, y2 - 5]; fa = "end";
    } else if (e.back) {                        // under the chips, right to left
      const x1 = a.x + a.w / 2, x2 = b.x + b.w / 2, y1 = a.y + H, y2 = b.y + H;
      d = `M${x1},${y1} C${x1},${bottom} ${x2},${bottom} ${x2},${y2 + 1}`;
      lx = (x1 + x2) / 2; ly = bottom - 2;
      [fx, fy, tx, ty] = [x1 + 4, y1 + 13, x2 + 4, y2 + 13]; ta = "start";
    } else if (under.has(e)) {                  // under the boxes, on its lane there
      const x1 = a.x + a.w * 0.55 + nth(outs, e.from) * 7, x2 = b.x + b.w * 0.45 - nth(ins, e.to) * 7;
      const yl = L.height + 22 + under.get(e)! * 2 * LANE, y1 = a.y + H, y2 = b.y + H + 1, r = 4;
      d = `M${x1},${y1} V${yl - r} Q${x1},${yl} ${x1 + r},${yl} H${x2 - r} Q${x2},${yl} ${x2},${yl - r} V${y2}`;
      lx = (x1 + x2) / 2; ly = yl - 3;
      [fx, fy, tx, ty] = [x1 + 4, y1 + 13, x2 + 4, y2 + 13]; ta = "start";
    } else if (lane.has(e)) {                   // over the chips, on its lane
      const x1 = a.x + a.w * 0.55 + nth(outs, e.from) * 7, x2 = b.x + b.w * 0.45 - nth(ins, e.to) * 7;
      const yl = -(lane.get(e)! + 1) * LANE, y1 = a.y, y2 = b.y - 1, r = 4;
      d = `M${x1},${y1} V${yl + r} Q${x1},${yl} ${x1 + r},${yl} H${x2 - r} Q${x2},${yl} ${x2},${yl + r} V${y2}`;
      lx = (x1 + x2) / 2; ly = yl - 2;
      [fx, fy, tx, ty] = [x1 + 4, y1 - 4, x2 - 4, y2 - 4];
    } else if (leave && enter) {               // boxes: square, along the rows, its words over and under its run
      const x1 = a.x + a.w, x2 = b.x - 1, y1 = leave.get(e)!, y2 = enter.get(e)!, r = 5;
      const xm = x1 + 34, dy = Math.sign(y2 - y1);
      d = Math.abs(y2 - y1) < 1 ? `M${x1},${y1} H${x2}`
        : `M${x1},${y1} H${xm - r} Q${xm},${y1} ${xm},${y1 + dy * r} V${y2 - dy * r} Q${xm},${y2} ${xm + r},${y2} H${x2}`;
      lx = (xm + x2) / 2; ly = y2 - 4;
      [fx, fy, tx, ty] = [x1 + 3, y1 - 4, x2 - 3, y2 - 4];

    } else {
      const x1 = a.x + a.w, x2 = b.x - 1, y1 = mid(a), y2 = mid(b), c = (x2 - x1) / 2;
      d = `M${x1},${y1} C${x1 + c},${y1} ${x2 - c},${y2} ${x2},${y2}`;
      lx = (x1 + x2) / 2; ly = (y1 + y2) / 2 - 4;
      [fx, fy, tx, ty] = [x1 + 4, y1 - 4, x2 - 8, y2 - 4];
    }
    return { e, d, lx, ly, anchor, text: textOf(e), end: endsOf(e), fx, fy, tx, ty, fa, ta };
  });
  // where each edge's words go (placed once for what is drawn, not again as the pointer moves over it)
  if (shown) {
    const placed = placeWords(drawn.map((x) => ({ d: x.d, lx: x.lx, ly: x.ly, anchor: x.anchor, words: x.text.length ? x.text : [edgeSaid(x.e)] })),
      [...L.nodes.map((n) => ({ x0: n.x - 2, x1: n.x + n.w + 2, y0: n.y - 2, y1: n.y + H + 2 })),
        ...drawn.flatMap((x) => [x.end.from ? room(x.fx, x.fy, x.fa, [x.end.from], true) : null, x.end.to ? room(x.tx, x.ty, x.ta, [x.end.to], true) : null])
          .filter((b): b is Box => !!b)], !!L.down);
    drawn.forEach((x, j) => Object.assign(x, placed[j]));
  }
  // a group's boxes (C6's group): one rectangle round them, its name at its top left, under the lines and boxes
  const groups: { name: string; x: number; y: number; w: number; h: number }[] = [];
  if (grouped) {
    const by = new Map<string, typeof L.nodes>();
    for (const n of L.nodes) { const g = how.group!(n.st); if (g) by.set(g, [...(by.get(g) || []), n]); }
    for (const [name, ns] of by) {
      const x0 = Math.min(...ns.map((n) => n.x)), x1 = Math.max(...ns.map((n) => n.x + n.w));
      const y0 = Math.min(...ns.map((n) => n.y)), y1 = Math.max(...ns.map((n) => n.y + H));
      groups.push({ name, x: x0 - GROUP_PAD, y: y0 - GROUP_PAD - 14, w: x1 - x0 + 2 * GROUP_PAD, h: y1 - y0 + 2 * GROUP_PAD + 14 });
    }
  }
  const gx = groups.length ? GROUP_PAD + 2 : 0, gy = groups.length ? Math.max(0, -Math.min(...groups.map((g) => g.y))) : 0;
  const tall = Math.max(L.height, ...drawn.map((x) => x.ly + 4 + Math.max(0, x.text.length - 1) * LABEL_H + 16),
    ...groups.map((g) => g.y + g.h));
  const wide = Math.max(L.width, ...groups.map((g) => g.x + g.w), ...selfs.map((m) => { const n = at.get(m.to)!; return n.x + n.w + 24 + textOf(m).reduce((w, x) => Math.max(w, x.length * LABEL_CH), 0); }));
  const follow = (to: string | null) => (ev: React.MouseEvent) => {
    if (!to || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.button) return;
    ev.preventDefault();
    go(to);
  };
  // the words of an edge, a line each: the first over the line, the rest under it (down: each under the last)
  const lines = (text: string[], lx: number, ly: number, anchor: string, down: boolean) => text.map((x, j) => {
    const above = down ? 1 : Math.ceil(text.length / 2);
    const y = j < above ? ly - (above - 1 - j) * LABEL_H : ly + 16 + (j - above) * LABEL_H;
    return <text key={j} x={lx} y={down ? ly + j * LABEL_H : y} textAnchor={anchor}>{x}</text>;
  });
  return (
    <Scrolled moves={moves.length} onWidth={sheeted ? setPanelW : undefined}>
      {L.nodes.length > 0 && (
        <div className={`sg-canvas${boxed ? " boxes" : ""}${litNodes ? " sg-tracing" : ""}`} style={{ width: wide + 2 * gx, height: tall + oy + gy + gx }} data-layout={L.down ? "down" : "right"}>
          <div className="sg-under" style={{ position: "absolute", left: gx, top: oy + gy, width: wide, height: tall }}>
          {groups.map((g) => (
            <div key={`g-${g.name}`} className="sg-group" data-group={g.name} style={{ left: g.x, top: g.y, width: g.w, height: g.h }}>
              <span className="sg-group-name">{g.name.split("/").pop()}</span>
            </div>
          ))}
          <svg width={wide} height={tall} aria-hidden={how.edgeHref ? undefined : "true"}>
            <defs>
              <marker id="sg-head" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="sg-head" />
              </marker>
              <marker id="sg-head-lit" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="sg-head lit" />
              </marker>
            </defs>
            {L.entries.map((e) => {
              const n = at.get(e.to)!, p = entry(n);
              return (
                <g key={`in-${e.to}`} className={`sg-entry${litEdges?.has(edgeKey({ from: null, to: e.to })) ? " lit" : ""}`} data-to={e.to}>
                  <path d={p.d} markerEnd={`url(#sg-head${litEdges?.has(edgeKey({ from: null, to: e.to })) ? "-lit" : ""})`} />
                  {numbered && <text x={p.x} y={p.y} textAnchor={p.anchor}>{e.n}</text>}
                </g>
              );
            })}
            {drawn.map(({ e, d, lx, ly, anchor, text, end, fx, fy, tx, ty, fa, ta }, j) => {
              const i = (e as Move).i;
              const to = how.edgeHref && i != null ? how.edgeHref(i) : null;
              const dashed = how.dashed && i != null ? how.dashed(i) : false;
              const key = edgeKey(e), lit = !!litEdges?.has(key);
              return (
                <g key={`${e.from}>${e.to}:${i ?? j}`} className={`sg-edge${e.back ? " back" : ""}${dashed ? " dashed" : ""}${to ? " linked" : ""}${lit ? " lit" : ""}`}
                  data-from={e.from} data-to={e.to} data-n={e.n} data-dashed={dashed ? 1 : undefined} data-href={to || undefined}
                  onClick={to ? follow(to) : undefined} role={to ? "link" : undefined}
                  onMouseEnter={() => setHov({ edge: key })} onMouseLeave={() => setHov(null)}>
                  <title>{`${said(e.from)} → ${said(e.to)}: ${text.length ? text.join(" · ") : edgeSaid(e)}${how.edgeLabel || text.length ? "" : ` time${e.n === 1 ? "" : "s"}`}`}</title>
                  <path d={d} className="sg-hit" />
                  <path d={d} markerEnd={boxed ? undefined : `url(#sg-head${lit ? "-lit" : ""})`} />
                  {shown && (text.length ? lines(text, lx, ly, anchor, !!L.down) : <text x={lx} y={ly} textAnchor={anchor}>{edgeSaid(e)}</text>)}
                  {end.from && <text className="sg-end" x={fx} y={fy} textAnchor={fa}>{end.from}</text>}
                  {end.to && <text className="sg-end" x={tx} y={ty} textAnchor={ta}>{end.to}</text>}
                </g>
              );
            })}
            {selfs.map((m, j) => {                   // (an association of a kind to itself: a loop over its box)
              const n = at.get(m.to)!, x = n.x + n.w, y = n.y, i = m.i;
              const to = how.edgeHref && i != null ? how.edgeHref(i) : null;
              const dashed = how.dashed && i != null ? how.dashed(i) : false;
              const text = textOf(m), end = endsOf(m);
              const key = edgeKey(m);
              return (
                <g key={`self-${m.to}:${i ?? j}`} className={`sg-edge self${dashed ? " dashed" : ""}${to ? " linked" : ""}${litEdges?.has(key) ? " lit" : ""}`} data-from={m.to}
                  data-to={m.to} data-dashed={dashed ? 1 : undefined} data-href={to || undefined} onClick={to ? follow(to) : undefined}
                  onMouseEnter={() => setHov({ edge: key })} onMouseLeave={() => setHov(null)}>
                  <title>{`${said(m.to)} → ${said(m.to)}: ${text.join(" · ")}`}</title>
                  <path d={`M${x - 30},${y} C${x - 30},${y - 30} ${x + 18},${y - 30} ${x},${y + 12}`} className="sg-hit" />
                  <path d={`M${x - 30},${y} C${x - 30},${y - 30} ${x + 18},${y - 30} ${x},${y + 12}`} />
                  {text.length > 0 && <text x={x + 14} y={y - 20} textAnchor="start">{text.join(" · ")}</text>}
                  {end.to && <text className="sg-end" x={x + 4} y={y + 24} textAnchor="start">{end.to}</text>}
                </g>
              );
            })}
          </svg>
          {L.nodes.map((n) => chip(n.st, { left: n.x, top: n.y, width: n.w, height: H }, !n.reached))}
          </div>
        </div>
      )}
    </Scrolled>
  );
}

/** A node's kind as a datasheet (C6's `node.datasheet`: an ERD's box): its name (a link to its page) and its facts on
 *  one line, its description in two lines (all of it on hover), then its first fields, each its name, its type's word
 *  and what its items hold (a cut value in full on hover; its fill, when not full, grey after it), and "▸ N more fields":
 *  the box opened in place over the graph, never growing the panel the page's solver sized for it shut. */
function SheetBoxView({ st, name, b, to, cls, style, title, shown, more, open, onOpen, point }: {
  st: string; name: string; b: SheetBox; to: string | null; cls: string; style?: React.CSSProperties; title: string;
  shown: number; more: number; open: boolean; onOpen: (open: boolean) => void; point: Record<string, unknown>;
}) {
  const fields = open ? b.fields : b.fields.slice(0, shown);
  return (
    <div style={{ ...style, ...(open ? { height: "auto", zIndex: 3 } : {}) }} data-state={st} data-sheet={b.count ?? b.fields.length}
      className={`${cls} sheet${open ? " open" : ""}`} {...point}>
      <div className="sg-sheet-head">
        {to ? <AppLink to={to} title={title} className="sg-sheet-name">{name}</AppLink> : <span className="sg-sheet-name" title={title}>{name}</span>}
        {!!b.facts?.length && <span className="sg-sheet-facts">{b.facts.join(" · ")}</span>}
      </div>
      <div className="sg-sheet-desc" title={b.description || undefined}>{b.description || ""}</div>
      <div className="sg-sheet-fields" data-shown={fields.length}>
        {fields.map((f) => (
          <div key={f.name} className="sg-sheet-field" data-field={f.name} title={f.description || undefined}>
            <span className="sg-sheet-fname">{f.name}</span>
            <span className="sg-sheet-word">{f.word}{f.inferred ? ", inferred" : ""}</span>
            <span className="sg-sheet-held" title={[f.held, f.fill].filter(Boolean).join(" · ") || undefined}>{f.held}
              {f.fill && <span className="sg-sheet-fill"> {f.fill}</span>}</span>
          </div>
        ))}
      </div>
      {(more > 0 || open) && (b.count ?? b.fields.length) > shown && (
        <button type="button" className="sg-sheet-more" aria-expanded={open} onClick={() => onOpen(!open)}>
          {open ? "▾ fewer fields" : `▸ ${more} more field${more === 1 ? "" : "s"}`}</button>
      )}
    </div>
  );
}
