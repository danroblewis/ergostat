/* The Process map on a fixed column grid (the Design Bible's C11; v3's proposals 1 and 4; the sheet K-Process): plain
   functions, no React, from the model query's `as process` answer (its `states`, `edges`, `ladder` and `blocks`) to
   where each box, line and number goes. Process.tsx draws it.
   - One row a materialization, its declared states in order, each in a column of the grid (152 px: a 104 px box and a 48 px
     gap). A move to the next column is a straight line in the gap, its count above it, its time under it; a move that
     skips columns (a bypass) runs in a strip above the row, a move back (a return, ↺) in a strip below, never across a
     box. A finished state is double-ruled.
   - The value stream: the steps (each a state or a run of states) in a row, each with its data box (who fills it and
     its rung, in work, done, cycle p50), a queue triangle before it (the count, the oldest wait), suppliers above,
     the owner's step below, the returns below the row, and the lead-time ladder under the steps. */

export interface StateReading {
  state: string; now: number; ids: string[]; median: number | null; p90: number | null; oldest: number | null;
  entered: number; finished: boolean;
  /** the named items' short text fields, by id (a token's words) */
  fields?: Record<string, Record<string, unknown>>;
}

export interface ProcessDraw {
  node?: { wip?: boolean; median?: boolean; tokens?: boolean | string };
  tokens_most?: number;
  counts?: boolean;
  times?: "none" | "median" | "p90";
  hide_unreached?: boolean;
  grid?: number;
  value_stream?: boolean | VsDraw;
  /** which moves off the main path are drawn: those carrying at least `share` of the row's items, the `most` largest
   *  (0.02 and 3); `all`, every one. The rest are summed in one line under the row. */
  exceptions?: "all" | { share?: number; most?: number };
  empty?: string;
}

export interface VsStep { name: string; states?: string[]; queue?: string[]; who?: string; materialization?: string }
export interface VsSupplier { name: string; into?: string; who?: string; says?: string }
export interface VsDraw {
  steps?: (string | VsStep)[];
  suppliers?: (string | VsSupplier)[];
  owner?: boolean | { states?: string[]; after?: string; before?: string };
  queues?: boolean;
  bottleneck?: boolean;
  /** the lead-time ladder; `label`: a rung's words, {field}s of its item (none: its id) */
  ladder?: boolean | { label?: string };
  /** the stream's first box, left of the steps: what feeds it (the answer's `sources`: the collectors, their events) */
  sources?: boolean | VsEnd;
  /** its last box, right of the steps: what it made (the answer's `written`: the materializations, their objects) */
  written?: boolean | VsEnd;
}
export interface VsEnd { name?: string; says?: string }

/** The Process map's own options (spec/dashboards.py DRAW_DIAGRAM; a diagram's draw: holds the Blocks diagram's too). */
export const PROCESS_OPTIONS = ["node", "tokens_most", "counts", "times", "hide_unreached", "grid", "value_stream", "exceptions", "empty"];

/** The moves off a row's main path that are drawn (the common exceptions) and those summed instead (the rarer). The
 *  row's items are its arrivals in the window (the moves in from outside, `^`), else its largest move's count: a
 *  move is common when it carries at least `share` of them; at most `most` are drawn, the largest first. */
export function exceptionsOf<E extends { count?: number }>(off: E[], items: number, d: ProcessDraw): { drawn: E[]; rarer: E[] } {
  if (d.exceptions === "all") return { drawn: off, rarer: [] };
  const o = typeof d.exceptions === "object" && d.exceptions ? d.exceptions : {};
  const share = Number.isFinite(Number(o.share)) ? Number(o.share) : 0.02;
  const most = Number.isFinite(Number(o.most)) ? Math.max(0, Math.floor(Number(o.most))) : 3;
  const by = [...off].sort((a, b) => (b.count || 0) - (a.count || 0));
  const drawn = by.filter((e) => (e.count || 0) > 0 && (e.count || 0) >= share * items).slice(0, most);
  return { drawn: off.filter((e) => drawn.includes(e)), rarer: off.filter((e) => !drawn.includes(e)) };
}

/** What the rarer moves left off a row are summed as: "and 22 rarer moves, 31 items". */
export function rarerSaid(rarer: { count?: number }[]): string {
  if (!rarer.length) return "";
  const n = rarer.reduce((a, e) => a + (e.count || 0), 0);
  return `and ${rarer.length} rarer move${rarer.length === 1 ? "" : "s"}, ${n.toLocaleString("en")} item${n === 1 ? "" : "s"}`;
}

/** The moves off a row's main path in words, when the map draws none of them (`exceptions: {most: 0}`): the two
 *  largest named, the rest summed: "off the main path: 208 provisioning → activating, 164 stopping → stopped; and 18
 *  more moves, 569 items". */
export function offPath<E extends { count?: number }>(off: E[], name: (e: E) => string): string {
  if (!off.length) return "";
  const by = [...off].sort((a, b) => (b.count || 0) - (a.count || 0));
  const rest = by.slice(2), n = rest.reduce((a, e) => a + (e.count || 0), 0);
  return `off the main path: ${by.slice(0, 2).map(name).join(", ")}`
    + (rest.length ? `; and ${rest.length} more move${rest.length === 1 ? "" : "s"}, ${n.toLocaleString("en")} item${n === 1 ? "" : "s"}` : "");
}

/** Any option of the map: drawn on the grid, not laid out by ELK. */
export const onGrid = (d: ProcessDraw | undefined | null): boolean => !!d && PROCESS_OPTIONS.some((k) => k in d);

/** A time as the map says it: 34s, 5m08s, 1h05m, 2d3h. */
export function stay(x: number | null | undefined): string {
  if (x == null || !isFinite(x)) return "";
  const s = Math.max(0, Math.round(x));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m${String(s % 60).padStart(2, "0")}s`;
  if (s < 86400) return `${Math.floor(s / 3600)}h${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
  return `${Math.floor(s / 86400)}d${Math.floor((s % 86400) / 3600)}h`;
}

export const BOX_W = 104, GRID = 152, ROW_H = 64, STRIP = 12, CHARS = 13;
/** a sub line's character, about, in px at the drawings' small size (11 px) */
const SUB_CHAR_W = 6.2;
const LANE = 20;            // a drawn exception's strip on the map: room for its words over (or under) its line

/** A state's short name for its box (proposal 4): its words after the materialization's own name (task-pending in task:
 *  pending), cut to fit with an ellipsis; the full name is the box's hover. */
export function shortName(state: string, materialization: string, chars = CHARS): string {
  const own = materialization.split(".").pop() || materialization;
  let s = state.startsWith(own + "-") && state.length > own.length + 1 ? state.slice(own.length + 1) : state;
  if (s.length > chars) s = s.slice(0, chars - 1) + "…";
  return s;
}

/** An item's id as a token says it: its last part (ergostat.unexplained/rds-feed… : rds-feed…). */
export function shortId(id: string, chars = 16): string {
  const s = id.includes("/") ? id.slice(id.indexOf("/") + 1) : id;
  return s.length > chars ? s.slice(0, chars - 1) + "…" : s;
}

export interface GridBox {
  id: string; materialization: string; state: string; short: string; x: number; y: number; w: number; h: number;
  r: StateReading; lines: string[]; tokens: string[]; labels: string[]; more: number;
  /** with an item's path (the answer's `path`, `item I | as process`): on its path (ink), where it is now (ringed) */
  path?: "on" | "off"; now?: boolean;
}

/** One item's own path on its materialization's map (the answer's `path`: docs/stories/05, G1): the states it entered, its
 *  moves (`^` its arrival), where it is now. */
export interface ItemPath { materialization: string; item: string; states: string[]; moves: [string, string][]; now: string; finished?: boolean }
export interface GridLine {
  id: string; from: string; to: string; kind: "next" | "bypass" | "return" | "self" | "arrive";
  d: string; count: number; median: number | null; p90: number | null; label: string; time: string;
  lx: number; ly: number; tx?: number; ty?: number; dashed: boolean;
  /** with an item's path: whether it made this move (ink) or not (lighter) */
  path?: "on" | "off";
  /** a move the materialization is known to make that the window has none of (the answer's `known`): drawn faint, never
   *  counted; `n` its moves all time (`how` record), or none yet, read from its declared states' order (declared) */
  known?: { n: number; how: "record" | "declared" };
}
export interface GridRow { materialization: string; y: number; boxes: GridBox[]; lines: GridLine[]; hidden: string[]; rarer: string; h: number;
  /** the item whose path this row draws, when it draws one */
  item?: string }
export interface GridMap { rows: GridRow[]; width: number; height: number }

const say = (d: ProcessDraw) => ({
  wip: d.node?.wip ?? true, median: d.node?.median ?? true, tokens: !!d.node?.tokens,
  most: Math.max(1, Math.min(10, Number(d.tokens_most) || 5)),
});

/** A token's words: `node.tokens` a template of its item's fields ("{source} · {type}"), said when the item has each
 *  of them; else its id, cut short. */
export function tokenLabel(id: string, r: StateReading, d: ProcessDraw): string {
  const t = typeof d.node?.tokens === "string" ? d.node.tokens : "";
  const fields = r.fields?.[id] || {};
  const filled = t ? t.replace(/\{([A-Za-z_][A-Za-z0-9_]*)\}/g, (_m, f: string) => (f in fields ? String(fields[f]) : "\u0000")) : "";
  return filled && !filled.includes("\u0000") ? filled : shortId(id);
}

/** The lines a state's box says under its name (the count now, the median stay), and the items named in it. */
function boxLines(r: StateReading, d: ProcessDraw, compact: boolean): { lines: string[]; tokens: string[]; labels: string[]; more: number } {
  const s = say(d);
  const tokens = s.tokens && r.now > 0 && r.now <= s.most ? r.ids.slice(0, s.most) : [];
  const labels = tokens.map((id) => tokenLabel(id, r, d));
  const parts: string[] = [];
  if (r.finished && !s.tokens) parts.push(`${r.now} ended`);
  else {
    if (s.wip) parts.push(`now ${r.now}`);
    if (s.median && r.median != null && !compact) parts.push(stay(r.median));
  }
  return { lines: parts.length ? [parts.join(" · ")] : [], tokens, labels, more: 0 };
}

/** Each materialization drawn by its states as one row on the grid. */
export function gridMap(g: any, d: ProcessDraw, compact = false): GridMap {
  const col = Math.max(120, Number(d.grid) || GRID), w = BOX_W + Math.max(0, col - GRID) * 0.6;
  const states: Record<string, StateReading[]> = g?.states || {};
  const rows: GridRow[] = [];
  let y = 0, width = 0;
  for (const k of g?.materializations || []) {
    const all = states[k.name];
    if (!all) continue;
    const moved = new Set<string>();
    const edges = (g.edges || []).filter((e: any) => e.kind === "follows" && e.materialization === k.name);
    for (const e of edges) { moved.add(e.from); moved.add(e.to); }
    const reached = (r: StateReading) => r.entered > 0 || r.now > 0 || moved.has(r.state);
    const shown = d.hide_unreached ? all.filter(reached) : all;
    const hidden = d.hide_unreached ? all.filter((r) => !reached(r)).map((r) => r.state) : [];
    const at: Record<string, number> = {};
    shown.forEach((r, i) => { at[r.state] = i; });
    const inside = edges.filter((e: any) => e.from in at && e.to in at);
    const main = inside.filter((e: any) => at[e.to] === at[e.from] + 1);
    const arrived = edges.filter((e: any) => e.from === "^").reduce((a: number, e: any) => a + (e.count || 0), 0);
    const items = arrived || Math.max(0, ...inside.map((e: any) => e.count || 0));
    const path: ItemPath | null = g.path && g.path.materialization === k.name ? g.path : null;
    const took = (e: any) => !!path && path.moves.some(([a, b]) => a === e.from && b === e.to);
    const { drawn: common, rarer: notDrawn } = exceptionsOf(inside.filter((e: any) => !main.includes(e)), items, d);
    const rarer = notDrawn.filter((e: any) => !took(e));                // (a move the item made is always drawn)
    // (the moves it is known to make, all time or from its declared states' order (the answer's `known`), that the
    // window has none of: drawn faint and dashed, never counted, so related states are never drawn unconnected)
    const counted = new Set(edges.map((e: any) => `${e.from}>${e.to}`));
    const known = (g.known || []).filter((e: any) => e.materialization === k.name && e.from in at && e.to in at
      && e.from !== e.to && !counted.has(`${e.from}>${e.to}`))
      .map((e: any) => ({ ...e, id: `k:${k.name}:${e.from}>${e.to}`, kind: "follows", count: 0, median: null, p90: null, known: true }));
    const real = [...main, ...common, ...notDrawn.filter(took), ...known];
    const span = (e: any) => Math.abs(at[e.to] - at[e.from]);             // (the shortest nearest the row)
    const ups = real.filter((e: any) => at[e.to] > at[e.from] + 1).sort((a: any, b: any) => span(a) - span(b));
    const downs = real.filter((e: any) => at[e.to] <= at[e.from]).sort((a: any, b: any) => span(a) - span(b));
    // (exceptions: {most: 0}, a small map: the main path alone, the moves off it named in words under the row)
    const none = typeof d.exceptions === "object" && d.exceptions && Number(d.exceptions.most) === 0;
    const said = none ? offPath(rarer, (e: any) => `${e.count ?? ""} ${shortName(e.from, k.name)} → ${shortName(e.to, k.name)}`)
      : rarerSaid(rarer);
    const top = y + 18 + (ups.length ? ups.length * LANE + 8 : 0);       // the row's caption, then the bypasses' strip
    const boxes: GridBox[] = shown.map((r, i) => {
      const got = boxLines(r, d, compact);
      // (a line wider than its box, at the drawing's small size, a part a line: never touching the box's border)
      const bl = { ...got, lines: got.lines.flatMap((l) => (l.length * SUB_CHAR_W > w - 10 ? l.split(" · ") : [l])) };
      const h = ROW_H + Math.max(0, bl.lines.length + bl.tokens.length - 2) * 14;
      return { id: `${k.name}:${r.state}`, materialization: k.name, state: r.state, short: shortName(r.state, k.name),
               x: i * col, y: top, w, h, r, ...bl,
               ...(path ? { path: path.states.includes(r.state) ? "on" as const : "off" as const, now: path.now === r.state } : {}) };
    });
    const rowH = Math.max(ROW_H, ...boxes.map((b) => b.h));
    const mid = top + 32, bottom = top + rowH;
    const lines: GridLine[] = [];
    const x0 = (i: number) => i * col, x1 = (i: number) => i * col + w;
    const t = (e: any) => (d.times === "p90" ? (e.median != null ? `${stay(e.median)} · p90 ${stay(e.p90)}` : "")
      : d.times === "median" ? stay(e.median) : "");
    const label = (e: any) => (d.counts ? String(e.count ?? "") : "");
    const named = (e: any) => `${d.counts ? `${e.count ?? ""} ` : ""}${shortName(e.from, k.name)} → ${shortName(e.to, k.name)}`;
    for (const e of real) {
      const a = at[e.from], b = at[e.to];
      const base = { id: e.id, from: e.from, to: e.to, count: e.count, median: e.median, p90: e.p90 ?? null,
                     label: e.known ? "" : label(e), time: e.known ? "" : t(e), dashed: !e.count,
                     ...(e.known ? { known: { n: e.n || 0, how: e.how === "declared" ? "declared" as const : "record" as const } } : {}),
                     ...(path ? { path: took(e) ? "on" as const : "off" as const } : {}) };
      if (b === a + 1) {
        lines.push({ ...base, kind: "next", d: `M${x1(a)},${mid} L${x0(b) - 2},${mid}`, lx: (x1(a) + x0(b)) / 2, ly: mid - 6,
                     tx: (x1(a) + x0(b)) / 2, ty: mid + 14 });
      } else if (b > a + 1) {
        const lane = ups.indexOf(e), ly = top - 10 - lane * LANE, xa = x0(a) + w * 0.62, xb = x0(b) + w * 0.38;
        lines.push({ ...base, kind: "bypass", d: `M${xa},${top} L${xa},${ly} L${xb},${ly} L${xb},${top - 2}`,
                     label: e.known ? "" : named(e), lx: (xa + xb) / 2, ly: ly - 4 });
      } else {
        const lane = downs.indexOf(e), ly = bottom + 14 + lane * LANE, xa = x0(a) + w * 0.62, xb = x0(b) + w * 0.38;
        const self = a === b;
        lines.push({ ...base, kind: self ? "self" : "return",
                     d: self ? `M${xa},${bottom} L${xa},${ly} L${xb - 10},${ly} L${xb - 10},${bottom + 2}`
                       : `M${xa},${bottom} L${xa},${ly} L${xb},${ly} L${xb},${bottom + 2}`,
                     label: e.known ? "" : `↺ ${named(e)}`, lx: (xa + xb) / 2, ly: ly + 12 });
      }
    }
    const arrive = (g.edges || []).find((e: any) => e.kind === "follows" && e.materialization === k.name && e.from === "^" && e.to in at);
    if (arrive && at[arrive.to] === 0 && d.counts) {
      lines.push({ id: arrive.id, from: "^", to: arrive.to, kind: "arrive", d: "", count: arrive.count, median: null, p90: null,
                   label: `${arrive.count} in`, time: "", lx: 0, ly: top - 4, dashed: false, ...(path ? { path: took(arrive) ? "on" as const : "off" as const } : {}) });
    }
    const h = bottom - y + (downs.length ? 14 + downs.length * LANE + 4 : 0) + (hidden.length ? 18 : 0) + (said ? 18 : 0) + 8;
    rows.push({ materialization: k.name, y, boxes, lines, hidden, rarer: said, h, ...(path ? { item: path.item } : {}) });
    width = Math.max(width, shown.length ? (shown.length - 1) * col + w : 0);
    y += h + 16;
  }
  return { rows, width, height: Math.max(0, y - 16) };
}

// ---- the value stream

export interface VsBox {
  name: string; x: number; y: number; w: number; h: number; who: string; rung: string;
  inWork: number; done: number; cycle: number | null; states: string[]; materialization: string | null;
  queue: { states: string[]; now: number; oldest: number | null } | null; bottleneck: boolean;
}
export interface VsLadderRow {
  id: string; materialization: string; y: number; open: boolean; lead: number; work: number;
  cells: { step: number; wait: number; work: number; open: boolean }[]; last: string | null;
  /** its words (the ladder's label, else its id), and under them its last state and when it finished */
  label: string; sub: string; end: number;
  /** the last step it reached (its cells after it not yet taken: dashed), and whether it waits or works there now */
  reach: number; now: "wait" | "work" | null;
}
export interface VsEndBox { name: string; lines: string[]; x: number; y: number; w: number; h: number }
export interface ValueStream {
  steps: VsBox[]; returns: { from: number; to: number; count: number; label: string; lane: number }[];
  suppliers: { name: string; who: string; rung: string; says: string; into: number; x: number; y: number; w: number; h: number }[];
  owner: { x: number; y: number; w: number; h: number; now: number; after: number; before: number; used: boolean } | null;
  ladder: VsLadderRow[]; width: number; height: number; rowY: number; col: number; gap: number;
  sources: VsEndBox | null; written: VsEndBox | null;
}

const stepOf = (s: string | VsStep): VsStep => (typeof s === "string" ? { name: s, states: [s] } : { ...s, states: s.states || [s.name] });

function rungText(blocks: Record<string, any>, who: string | undefined): string {
  const b = who ? blocks[who] : null;
  if (!b) return "";
  const r = b.rung === "ai" ? "AI" : b.rung === "narrow-ai" ? "narrow AI" : b.rung || "";
  return b.model ? `${r} · ${b.model}` : r;
}

export function valueStream(g: any, d: ProcessDraw): ValueStream {
  const vs: VsDraw = typeof d.value_stream === "object" && d.value_stream ? d.value_stream : {};
  const states: Record<string, StateReading[]> = g?.states || {};
  const materializations = Object.keys(states);
  const blocks = g?.blocks || {};
  // the steps: the draw's own, else those the model declares (the answer's `steps`, a materialization's: spec/steps.py),
  // the owner's among them drawn as the owner's step; else each unfinished state its own step
  const declared: VsStep[] = materializations.flatMap((p) => ((g?.steps || {})[p] || []) as VsStep[]);
  const own = !(vs.steps && vs.steps.length) && declared.length > 0;
  const ownerStep = own ? declared.find((s) => s.who === "owner") : undefined;
  const raw = (vs.steps && vs.steps.length ? vs.steps : own ? declared.filter((s) => s !== ownerStep)
    : (materializations[0] ? states[materializations[0]].filter((r) => !r.finished).map((r) => r.state) : []))
    .map(stepOf);
  const find = (s: string, k?: string | null): [string, StateReading] | null => {
    for (const p of k ? [k] : materializations) {
      const r = (states[p] || []).find((x) => x.state === s);
      if (r) return [p, r];
    }
    return null;
  };
  const sum = (xs: (number | null | undefined)[]) => xs.reduce<number>((a, b) => a + (b || 0), 0);
  const col = Math.max(160, Number(d.grid) || 192), w = col - 56, gap = col - w;
  const supH = (vs.suppliers || []).length ? 64 : 0;
  const rowY = supH ? supH + 28 : 4;
  const edges = (g?.edges || []).filter((e: any) => e.kind === "follows");
  const lead = vs.sources ? col : 0;                       // (the sources' box takes the first column)
  const steps: VsBox[] = raw.map((s, i) => {
    const got = (s.states || []).map((x) => find(x, s.materialization)).filter(Boolean) as [string, StateReading][];
    const k = got[0]?.[0] ?? s.materialization ?? null;
    const mine = new Set(s.states || []);
    const ended = new Set(got.filter(([, r]) => r.finished).map(([, r]) => r.state));   // a finished state: work done, not in work
    const done = sum(edges.filter((e: any) => e.materialization === k && ((mine.has(e.from) && !mine.has(e.to) && e.to !== "$")
      || (ended.has(e.to) && !mine.has(e.from)))).map((e: any) => e.count));
    const working = got.filter(([, r]) => !r.finished);
    const meds = working.map(([, r]) => r.median).filter((x): x is number => x != null);
    const q = vs.queues === false ? null : (s.queue || []).map((x) => find(x, s.materialization)).filter(Boolean) as [string, StateReading][];
    const queue = q && (s.queue || []).length ? { states: s.queue || [], now: sum(q.map(([, r]) => r.now)),
      oldest: q.map(([, r]) => r.oldest).filter((x): x is number => x != null).reduce<number | null>((a, b) => (a == null || b > a ? b : a), null) } : null;
    return { name: s.name, x: lead + i * col + gap, y: rowY, w, h: 96, who: s.who || "", rung: rungText(blocks, s.who), inWork: sum(working.map(([, r]) => r.now)),
             done, cycle: meds.length ? sum(meds) : null, states: s.states || [], materialization: k, queue, bottleneck: false };
  });
  if (vs.bottleneck !== false) {
    const worst = steps.reduce<VsBox | null>((a, b) => ((b.queue?.oldest || 0) > (a?.queue?.oldest || 0) ? b : a), null);
    if (worst && (worst.queue?.oldest || 0) > 0) worst.bottleneck = true;
  }
  const idx = (state: string, k: string) => steps.findIndex((s) => s.materialization === k && s.states.includes(state));
  const backs: Record<string, { from: number; to: number; count: number; label: string; lane: number }> = {};
  for (const e of edges) {
    const a = idx(e.from, e.materialization), b = idx(e.to, e.materialization);
    const qb = steps.findIndex((s) => s.materialization === e.materialization && (s.queue || null)?.states.includes(e.to));
    const to = b >= 0 ? b : qb;
    if (a < 0 || to < 0 || to > a || (to === a && b === a)) continue;
    const key = `${a}>${to}`;
    backs[key] = backs[key] || { from: a, to, count: 0, label: e.to, lane: 0 };
    backs[key].count += e.count || 0;
  }
  const returns = Object.values(backs).map((r, i) => ({ ...r, lane: i }));
  const suppliers = (vs.suppliers || []).map((x) => (typeof x === "string" ? { name: x } : x)).map((x, i) => {
    const into = Math.max(0, steps.findIndex((s) => s.name === x.into));
    const s = steps[into];
    return { name: x.name, who: x.who || x.name, rung: rungText(blocks, x.who || x.name), says: x.says || "", into,
             x: s ? s.x + (i % 2) * 8 : gap, y: 0, w: s ? s.w : w, h: 52 };
  });
  const below = rowY + 96 + 16 + (returns.length ? returns.length * STRIP + 16 : 0);
  let owner: ValueStream["owner"] = null;
  if (vs.owner) {
    const given = typeof vs.owner === "object" ? vs.owner : {};
    // (the model's owner's step: its states, between the steps declared either side of it)
    const at = ownerStep ? declared.indexOf(ownerStep) : -1;
    const o = { states: given.states ?? ownerStep?.states, after: given.after ?? (at > 0 ? declared[at - 1].name : undefined),
                before: given.before ?? (at >= 0 && at + 1 < declared.length ? declared[at + 1].name : undefined) };
    const after = o.after ? steps.findIndex((s) => s.name === o.after) : Math.max(0, steps.length - 2);
    const before = o.before ? steps.findIndex((s) => s.name === o.before) : steps.length - 1;
    const now = sum((o.states || []).map((x) => find(x)?.[1].now));
    const used = now > 0 || edges.some((e: any) => (o.states || []).includes(e.to) && e.count > 0);
    const a = steps[Math.max(0, after)], b = steps[Math.max(0, before)];
    owner = a && b ? { x: (a.x + b.x) / 2, y: below, w, h: 52, now, after, before, used } : null;
  }
  const ladderTop = (owner ? owner.y + owner.h + 24 : below) + 40;
  const ladder: VsLadderRow[] = [];
  if (vs.ladder !== false) {
    const by: Record<string, any[]> = {};
    for (const r of g?.ladder || []) (by[r.id] = by[r.id] || []).push(r);
    const until = Number(g?.until) || Date.now() / 1000;
    const isEnd = (k: string, st: string) => !!(states[k] || []).find((r) => r.state === st)?.finished;
    for (const [id, stays] of Object.entries(by)) {
      // its lead runs from its first stay to its entry into a finished state (or now, open); in work, its stays in a
      // step's states; waiting, its stays in a step's queue
      const cells = steps.map((_, i) => ({ step: i, wait: 0, work: 0, open: false }));
      const k = stays[0].materialization, start = stays[0].entered;
      const fin = stays.find((s) => isEnd(k, s.state));
      const end = fin ? fin.entered : until;
      let work = 0, any = false;
      for (const s of stays) {
        if (isEnd(k, s.state)) break;
        const t = Math.max(0, Math.min(s.left ?? until, end) - s.entered);
        const si = steps.findIndex((x) => x.materialization === k && x.states.includes(s.state));
        const qi = steps.findIndex((x) => x.materialization === k && (x.queue?.states || []).includes(s.state));
        if (si >= 0) { cells[si].work += t; work += t; any = true; if (s.left == null) cells[si].open = true; }
        else if (qi >= 0) { cells[qi].wait += t; any = true; if (s.left == null) cells[qi].open = true; }
      }
      if (!any) continue;
      // the step it reached: a finished item every step; an open one the step it is in now (its open cell), else the
      // last it spent time in
      const openAt = cells.findIndex((c) => c.open);
      const spent = cells.map((c, i) => (c.wait > 0 || c.work > 0 ? i : -1)).filter((i) => i >= 0);
      const reach = fin ? steps.length - 1 : openAt >= 0 ? openAt : spent.length ? spent[spent.length - 1] : 0;
      const nowAt = !fin && openAt >= 0 ? (cells[openAt].work > 0 || steps[openAt].states.includes(stays[stays.length - 1]?.state) ? "work" : "wait") : null;
      const fields = stays[0].fields || {};
      const template = typeof vs.ladder === "object" && vs.ladder?.label ? vs.ladder.label : "";
      const filled = template ? template.replace(/\{([A-Za-z_][A-Za-z0-9_]*)\}/g, (m, f: string) => (f in fields ? String(fields[f]) : "\u0000")) : "";
      const last = stays[stays.length - 1]?.state ?? null;
      ladder.push({ id, materialization: k, y: 0, open: !fin, lead: Math.max(0, end - start), work, cells, last,
                    label: filled && !filled.includes("\u0000") ? filled : shortId(id, 28), sub: last || "", end,
                    reach, now: nowAt });
    }
    ladder.forEach((r, i) => { r.y = ladderTop + i * 64; });
  }
  const sum0 = (xs: unknown[]) => xs.reduce<number>((a, b) => a + (Number(b) || 0), 0);
  const n = (x: number) => Math.round(x).toLocaleString("en");
  const endOf = (v: boolean | VsEnd | undefined, fallback: string): VsEnd | null => (v ? { name: fallback, ...(typeof v === "object" ? v : {}) } : null);
  const boxH = (lines: string[]) => Math.max(96, 30 + lines.length * 14);
  let sources: VsEndBox | null = null, written: VsEndBox | null = null;
  const se = endOf(vs.sources, "Sources");
  if (se) {
    const cs: any[] = Array.isArray(g?.sources) ? g.sources : [];
    const rungs = [...new Set(cs.map((c) => (c.rung === "ai" ? "AI" : String(c.rung || ""))).filter(Boolean))];
    const lines = cs.length ? [`${cs.length} collector${cs.length === 1 ? "" : "s"}`, rungs.join(", "), "",
      `${n(sum0(cs.map((c) => c.recorded)))} events`, `${n(sum0(cs.map((c) => c["a minute"])))} a minute`] : ["no collector yet"];
    if (se.says) lines.push(se.says);
    sources = { name: se.name || "Sources", lines, x: gap, y: rowY, w, h: boxH(lines) };
  }
  const we = endOf(vs.written, "Materializations");
  const last = steps[steps.length - 1];
  if (we && last) {
    const ks: any[] = Array.isArray(g?.written) ? g.written : [];
    const lines = ["written", ""];
    for (const k of ks.slice(0, 3)) lines.push(k.name, `${n(Number(k.objects) || 0)} objects`, `${n(Number(k.taken) || 0)} events taken`);
    if (ks.length > 3) lines.push(`and ${ks.length - 3} more`);
    if (!ks.length) lines.push("none yet");
    if (we.says) lines.push(we.says);
    written = { name: we.name || "Materializations", lines, x: last.x + col, y: rowY, w, h: boxH(lines) };
  }
  const right = written ? written.x + w : steps.length ? steps[steps.length - 1].x + w : 0;
  // (the ladder's lead and in-work words start at the written box, else just after the last step: room for them)
  const width = steps.length ? Math.max(right + 40, ladder.length ? (written ? written.x : right + 10) + 240 : 0) : 0;
  const tall = Math.max(sources?.h || 0, written?.h || 0) - 96;   // (an end's box taller than the steps' row)
  const height = (ladder.length ? ladder[ladder.length - 1].y + 52 : ladderTop) + Math.max(0, tall);
  if (tall > 0) ladder.forEach((r) => { r.y += tall; });
  return { steps, returns, suppliers, owner, ladder, width, height, rowY, col, gap, sources, written };
}
