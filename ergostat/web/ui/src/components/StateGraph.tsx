import { useEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { projectionHref } from "../lib/hrefs";

/* A projection's graph of states (SPEC §5a, *The projection's page*): its states as chips with how many items are in
   each now, and an arrow only for a move its items have made (from the listing's `moves`, which the item index counts
   as it folds them), with how many times; never the declared list with an arrow between neighbours. Laid out left to
   right in the order items pass through (each state after the states that lead into it, a side exit branching off
   where it leaves), a move back to an earlier state drawn under the chips as a back edge; the moves into a state from
   nowhere (its arrivals) as an entry from the left; a finishing state boxed double. A state no item has reached yet is
   drawn faded where it belongs, with no arrow: a finishing state in the last column, any other after the states
   declared before it. Small and plain: chips are HTML (each filters the list, as before), the lines an SVG under
   them. */

export type Move = { from: string | null; to: string; n: number };

const COL_GAP = 56, ROW_H = 24, ROW_GAP = 8, ENTRY = 30, CH = 8.4, PAD = 22, BACK = 16;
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
  edges: { from: string; to: string; n: number; back: boolean }[];
  entries: { to: string; n: number }[];
  unreached: string[];
  width: number; height: number;
  /** laid out top to bottom (a rank a row), not left to right (a rank a column) */
  down?: boolean;
};

/** How a graph is laid out beyond its states and moves: `down` (top to bottom), each node's words (`label`, its width
 *  taken from them), and the nodes reached besides those a move or a count names (`reached`). */
export interface LayoutHow { down?: boolean; label?: (s: string) => string; reached?: Set<string> }
const RANK_GAP = 40;

/** Where each state goes: its rank (the longest way into it, back edges left out) and its row in that rank. */
export function layoutStates(states: string[], counts: Record<string, number>, moves: Move[], ends: Set<string> = new Set(),
  how: LayoutHow = {}): Layout {
  const order = [...states];
  for (const m of moves) for (const s of [m.from, m.to]) if (s && !order.includes(s)) order.push(s);
  for (const s of Object.keys(counts)) if (s && counts[s] && !order.includes(s)) order.push(s);
  const idx = (s: string) => order.indexOf(s);
  const moved = moves.filter((m) => m.from && m.from !== m.to) as { from: string; to: string; n: number }[];
  const entries = moves.filter((m) => !m.from).map((m) => ({ to: m.to, n: m.n }));
  const active = new Set<string>([...moved.flatMap((m) => [m.from, m.to]), ...entries.map((e) => e.to),
    ...order.filter((s) => counts[s]), ...order.filter((s) => how.reached?.has(s))]);
  const nodes = order.filter((s) => active.has(s));
  const out = new Map<string, string[]>(nodes.map((s) => [s, []]));
  for (const m of moved) out.get(m.from)!.push(m.to);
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
  const fwd = moved.filter((m) => !back.has(`${m.from}\u0000${m.to}`));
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
    col.forEach((s, i) => row.set(s, i));
  });
  const wOf = (s: string) => Math.ceil(wordsWidth(`${counts[s] || 0} ${how.label ? how.label(s) : s}`) + PAD);
  const hasBack = moved.some((m) => back.has(`${m.from}\u0000${m.to}`));
  if (how.down) {                                      // a rank a row, top to bottom; a move back drawn at the right
    const y0 = entries.length ? ENTRY : 0;
    const rowW = ranks.map((col) => (col || []).reduce((w, s) => w + wOf(s) + COL_GAP / 2, 0) - COL_GAP / 2);
    const wide = Math.max(0, ...rowW);
    const down = ranks.flatMap((col, r) => {
      let x = (wide - rowW[r]) / 2;
      return (col || []).map((s) => {
        const n = { st: s, rank: r, x, y: y0 + r * (ROW_H + RANK_GAP), w: wOf(s), reached: active.has(s) };
        x += n.w + COL_GAP / 2;
        return n;
      });
    });
    return {
      nodes: down, edges: moved.map((m) => ({ ...m, back: back.has(`${m.from}\u0000${m.to}`) })), entries, unreached,
      width: all.length ? wide + (hasBack ? BACK + 24 : 0) : 0,
      height: all.length ? y0 + ranks.length * (ROW_H + RANK_GAP) - RANK_GAP : 0, down: true,
    };
  }
  const colW = ranks.map((col) => Math.max(...(col || []).map(wOf), 0));
  const x0 = entries.length ? ENTRY : 0;
  const colX: number[] = [];
  colW.reduce((x, w, i) => { colX[i] = x; return x + w + COL_GAP; }, x0);
  const tall = Math.max(1, ...ranks.map((c) => (c || []).length));
  const placed = all.map((s) => ({ st: s, rank: rank.get(s)!, x: colX[rank.get(s)!], y: row.get(s)! * (ROW_H + ROW_GAP), w: colW[rank.get(s)!], reached: active.has(s) }));
  return {
    nodes: placed,
    edges: moved.map((m) => ({ ...m, back: back.has(`${m.from}\u0000${m.to}`) })),
    entries,
    unreached,
    width: all.length ? colX[colX.length - 1] + colW[colW.length - 1] : 0,
    height: all.length ? tall * (ROW_H + ROW_GAP) - ROW_GAP + (hasBack ? BACK + 12 : 0) : 0,
  };
}

/** A graph wider than its box scrolls sideways, and says so: a fade at the edge with more past it, and "more →".
 *  Never cut off unseen. */
function Scrolled({ children, moves }: { children: ReactNode; moves: number }) {
  const box = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState<{ left: boolean; right: boolean }>({ left: false, right: false });
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const look = () => {
      const left = el.scrollLeft > 1, right = el.scrollLeft + el.clientWidth < el.scrollWidth - 1;
      setMore((m) => (m.left === left && m.right === right ? m : { left, right }));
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

/** What a node is beyond the projection listing's states: its words, where a click on it goes, the nodes reached
 *  besides those a move names, and what an edge says (none: its count). The Graph component (C6) draws any graph so. */
export interface GraphHow {
  label?: (st: string) => string;
  href?: (st: string) => string | null;
  reached?: Set<string>;
  edgeLabel?: (from: string, to: string, n: number) => string;
  down?: boolean;
  /** what a click on a node is for (its title) */
  says?: string;
}

/** `onState`: a chip chosen filters the page's list (none: it leads to the projection's list in that state); `counts`
 *  false: the chips and arrows without their numbers; `reached`: only the states its items have been in (a card's
 *  small graph: none faded in waiting). `how`: a graph of other nodes than one projection's states (C6). */
export function StateGraph({ k, state, onState, counts: numbered = true, reached = false, how = {} }: {
  k: any; state?: string | null; onState?: (st: string | null) => void; counts?: boolean; reached?: boolean; how?: GraphHow;
}) {
  const go = useNavigate();
  const counts: Record<string, number> = k.counts || {};
  const moves: Move[] = k.moves || [];
  const ends = new Set<string>(k.lives_on ? [] : [...(k.finished || []), ...(k.final || [])]);
  const states: string[] = (k.states || []).filter((s: string) => !reached || counts[s] || moves.some((m) => m.from === s || m.to === s));
  const L = layoutStates(states, counts, moves, ends, { down: how.down, label: how.label, reached: how.reached });
  const at = new Map(L.nodes.map((n) => [n.st, n]));
  const hrefOf = (st: string) => (how.href ? how.href(st) : projectionHref(k.name, `state=${encodeURIComponent(st)}`));
  const said = (st: string) => (how.label ? how.label(st) : st);
  const edgeSaid = (e: { from: string; to: string; n: number }) => (how.edgeLabel ? how.edgeLabel(e.from, e.to, e.n) : String(e.n));
  const chip = (st: string, style?: React.CSSProperties, unreached = false) => {
    const to = hrefOf(st);
    const title = (ends.has(st) ? `${said(st)}: finishes (an end, boxed double)` : said(st)) + (unreached ? " (no item has reached it yet)" : "")
      + (how.says ? `: ${how.says}` : "");
    const cls = `stbox${counts[st] ? " some" : ""}${state === st ? " on" : ""}${ends.has(st) ? " final" : ""}${unreached ? " unreached" : ""}`;
    const body = <>{numbered && <span className="n">{String(counts[st] || 0)}</span>}{said(st)}</>;
    if (!to && !onState) return <span key={st} style={style} data-state={st} className={cls} title={title}>{body}</span>;
    return (
      <a key={st} href={to || "#"} style={style} data-state={st} className={cls} aria-pressed={state === st} title={title}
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
  if (!moves.length) {                                // no move known (a draft, a record kept nowhere): the chips alone
    return <div className="state-graph states" data-moves={0}>{[...states, ...L.unreached.filter((s) => !states.includes(s))]
      .filter((s, i, a) => a.indexOf(s) === i).map((st: string) => chip(st))}</div>;
  }
  const mid = (n: { y: number }) => n.y + ROW_H / 2;
  const bottom = L.height - (L.edges.some((e) => e.back) ? 4 : 0);
  const entry = (n: { x: number; y: number; w: number }) => (L.down
    ? { d: `M${n.x + n.w / 2},${n.y - ENTRY + 2} L${n.x + n.w / 2},${n.y - 1}`, x: n.x + n.w / 2 + 6, y: n.y - ENTRY / 2 + 4, anchor: "start" }
    : { d: `M${n.x - ENTRY + 2},${mid(n)} L${n.x - 1},${mid(n)}`, x: n.x - ENTRY / 2, y: mid(n) - 4, anchor: "middle" });
  // each move's path and where its count goes: in the gap just after its source (a move that skips columns too, never
  // over a chip), then moved down a line at a time until it overlaps no count already placed
  const taken: { x0: number; x1: number; y0: number; y1: number }[] = [];
  const place = (lx: number, ly: number, anchor: string, words: string) => {
    const w = words.length * LABEL_CH;
    const x0 = anchor === "middle" ? lx - w / 2 : anchor === "end" ? lx - w : lx;
    let y = ly;
    for (let i = 0; i < 12 && taken.some((t) => x0 < t.x1 + 3 && x0 + w > t.x0 - 3 && y - LABEL_H < t.y1 && y > t.y0); i++) y += LABEL_H;
    taken.push({ x0, x1: x0 + w, y0: y - LABEL_H, y1: y });
    return y;
  };
  // a move that skips columns: an arc over the chips on a lane of its own (no two arcs that overlap on one lane), its
  // count at the arc's top, leaving the right half of its source's top and coming down into the left half of its
  // target's, each at its own place there
  const skipping = L.down ? [] : L.edges.filter((e) => !e.back && at.get(e.to)!.rank - at.get(e.from)!.rank > 1)
    .sort((x, y) => (at.get(x.to)!.rank - at.get(x.from)!.rank) - (at.get(y.to)!.rank - at.get(y.from)!.rank)
      || at.get(x.from)!.rank - at.get(y.from)!.rank);
  const lane = new Map<object, number>(), lanes: [number, number][][] = [];
  for (const e of skipping) {
    const r0 = at.get(e.from)!.rank, r1 = at.get(e.to)!.rank;
    let i = lanes.findIndex((l) => l.every(([s, t]) => r1 <= s || t <= r0));
    if (i < 0) { i = lanes.length; lanes.push([]); }
    lanes[i].push([r0, r1]);
    lane.set(e, i);
  }
  const outs = new Map<string, number>(), ins = new Map<string, number>();
  const nth = (m: Map<string, number>, k: string) => { const n = m.get(k) || 0; m.set(k, n + 1); return n; };
  const oy = lanes.length ? (lanes.length + 1) * LANE : 0;      // the room the arcs take over the chips
  const drawn = L.edges.map((e) => {
    const a = at.get(e.from)!, b = at.get(e.to)!;
    let d: string, lx: number, ly: number, anchor = "middle";
    if (L.down && e.back) {                     // at the right, bottom to top
      const x1 = a.x + a.w, x2 = b.x + b.w, y1 = mid(a), y2 = mid(b), r = L.width - 4;
      d = `M${x1},${y1} C${r},${y1} ${r},${y2} ${x2 + 1},${y2}`;
      lx = r - 2; ly = (y1 + y2) / 2; anchor = "end";
    } else if (L.down) {
      const x1 = a.x + a.w / 2, x2 = b.x + b.w / 2, y1 = a.y + ROW_H, y2 = b.y - 1, c = (y2 - y1) / 2;
      d = `M${x1},${y1} C${x1},${y1 + c} ${x2},${y2 - c} ${x2},${y2}`;
      lx = (x1 + x2) / 2 + 6; ly = (y1 + y2) / 2 + 4; anchor = "start";
    } else if (e.back) {                        // under the chips, right to left
      const x1 = a.x + a.w / 2, x2 = b.x + b.w / 2, y1 = a.y + ROW_H, y2 = b.y + ROW_H;
      d = `M${x1},${y1} C${x1},${bottom} ${x2},${bottom} ${x2},${y2 + 1}`;
      lx = (x1 + x2) / 2; ly = bottom - 2;
    } else if (lane.has(e)) {                   // over the chips, on its lane
      const x1 = a.x + a.w * 0.55 + nth(outs, e.from) * 7, x2 = b.x + b.w * 0.45 - nth(ins, e.to) * 7;
      const yl = -(lane.get(e)! + 1) * LANE, y1 = a.y, y2 = b.y - 1, r = 4;
      d = `M${x1},${y1} V${yl + r} Q${x1},${yl} ${x1 + r},${yl} H${x2 - r} Q${x2},${yl} ${x2},${yl + r} V${y2}`;
      lx = (x1 + x2) / 2; ly = yl - 2;
    } else {
      const x1 = a.x + a.w, x2 = b.x - 1, y1 = mid(a), y2 = mid(b), c = (x2 - x1) / 2;
      d = `M${x1},${y1} C${x1 + c},${y1} ${x2 - c},${y2} ${x2},${y2}`;
      lx = (x1 + x2) / 2; ly = (y1 + y2) / 2 - 4;
    }
    return { e, d, lx, ly: numbered ? place(lx, ly, anchor, edgeSaid(e)) : ly, anchor };
  });
  const tall = Math.max(L.height, ...drawn.map((x) => x.ly + 4));
  return (
    <Scrolled moves={moves.length}>
      {L.nodes.length > 0 && (
        <div className="sg-canvas" style={{ width: L.width, height: tall + oy }} data-layout={L.down ? "down" : "right"}>
          <div className="sg-under" style={{ position: "absolute", left: 0, top: oy, width: L.width, height: tall }}>
          <svg width={L.width} height={tall} aria-hidden="true">
            <defs>
              <marker id="sg-head" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="sg-head" />
              </marker>
            </defs>
            {L.entries.map((e) => {
              const n = at.get(e.to)!, p = entry(n);
              return (
                <g key={`in-${e.to}`} className="sg-entry" data-to={e.to}>
                  <path d={p.d} markerEnd="url(#sg-head)" />
                  {numbered && <text x={p.x} y={p.y} textAnchor={p.anchor}>{e.n}</text>}
                </g>
              );
            })}
            {drawn.map(({ e, d, lx, ly, anchor }) => (
              <g key={`${e.from}>${e.to}`} className={`sg-edge${e.back ? " back" : ""}`} data-from={e.from} data-to={e.to} data-n={e.n}>
                <title>{`${said(e.from)} → ${said(e.to)}: ${edgeSaid(e)}${how.edgeLabel ? "" : ` time${e.n === 1 ? "" : "s"}`}`}</title>
                <path d={d} markerEnd="url(#sg-head)" />
                {numbered && <text x={lx} y={ly} textAnchor={anchor}>{edgeSaid(e)}</text>}
              </g>
            ))}
          </svg>
          {L.nodes.map((n) => chip(n.st, { left: n.x, top: n.y, width: n.w, height: ROW_H }, !n.reached))}
          </div>
        </div>
      )}
    </Scrolled>
  );
}
