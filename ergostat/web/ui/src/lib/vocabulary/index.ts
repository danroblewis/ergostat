/* The vocabulary: each general component describes itself without drawing (the layout report's ARCHITECTURE.md §2).
   The page's copy of ergostat/layout/vocabulary.py, held equal to it by tests/test_layout_vocabulary.py and to the
   drawn page by tests/test_react_layout_skeleton.py (within 2 px). Read the Python's docstring for the contract; in
   short, for the Table (C1), Stat tiles (C2), Time chart (C3) and Spans (C5):

   - ladder(kind, cfg, stats, w, h): its forms, whole first and the smallest last (a strip, a pick-list, a word in its
     readers' titles), each with whether it fits this box, why in words, whether it is built or only proposed, and the
     gestures it keeps (legal: it keeps every gesture the panel declares);
   - size(kind, form, cfg, stats, w): the width and height that form needs;
   - skeleton(kind, form, cfg, stats, w, h): the boxes of its parts and its click and drag targets, by arithmetic from
     the stylesheet's numbers below. `est` names the coordinates that follow the width of words (estimates, never
     held to the page).

   Nothing here draws, measures the DOM or reads a value: only the panel's configuration and its answer's shape. */

export type Box = [x: number, y: number, w: number, h: number];
export type Kind = "table" | "stat" | "time-chart" | "spans";

export interface Column { name: string; chars?: number; key?: boolean; num?: boolean; format?: string; title?: string }

/** A panel as the vocabulary reads it: its frame and the options that change its geometry. */
export interface PanelCfg {
  title?: string; note_lines?: number; says?: boolean; size?: string; fit?: boolean; tall?: boolean; adapt?: boolean;
  repeat?: unknown; writes?: { click?: string | null; drag?: boolean };
  columns?: Column[];                                         // C1
  label?: boolean; of?: boolean; spark?: boolean;             // C2
  legend?: string; mode?: string; limits?: string; shared?: boolean;   // C3
  lane?: boolean;                                             // C5
}

/** What its answer looks like (bucketed sizes, never its values). */
export interface Stats { rows?: number; columns?: number; tiles?: number; series?: number; panes?: number; lanes?: number;
  lane_chars?: number; labels?: number; said?: number }

export interface Part { id: string; role: string; box: Box; font?: number; fg?: string; hue?: string; est?: string }
export interface Target { gesture: "click" | "drag"; what: string; box: Box; count: number; pitch: number }
export interface Skeleton { form: string; box: Box; parts: Part[]; targets: Target[]; hidden: Record<string, number> }
export interface Form { id: string; built: boolean; fits: boolean; reason: string; keeps: string[]; rank: number; legal?: boolean }
export interface Size { minW: number; natW: number; minH: number; natH: number }

// ---- the stylesheet's numbers (styles/style.css :root, panels.css, plots.css), in CSS px
const TEXT = 14, TEXT_SM = 12, TEXT_XL = 22, CANVAS_SM = 11, LEADING = 1.35;
const SP = { 0: 2, 1: 4, 2: 8, 3: 12, 4: 16, 5: 24, 6: 32, 7: 48 } as const;
const HAIR = 1;
const LINE = TEXT * LEADING, LINE_SM = TEXT_SM * LEADING;
const RULE = HAIR, HEAD = SP[1] + LINE + SP[1];
const PANEL_H = SP[7] * 6, PANEL_TALL = SP[7] * 9, BODY_PAD = SP[1];
const CHAR = 0.5;
export const TINY = 260, NARROW = 420;
export const TARGET_FINE = 24, TARGET_COARSE = 44, HEER_KNEE = 24;
const CELL_PAD_Y = SP[1] + SP[0], CELL_PAD_R = SP[4];
const ROW_H = CELL_PAD_Y + LINE + CELL_PAD_Y + HAIR, ROW_SPARK = CELL_PAD_Y + 22 + CELL_PAD_Y + HAIR, HEAD_ROW_H = CELL_PAD_Y + LINE_SM + CELL_PAD_Y + HAIR;
const NARROW_NOTE = SP[0] + LINE_SM;
const TILE_MIN_W = SP[7] * 2.6, TILE_MIN_H = SP[7] * 1.4, TILE_GAP_ROW = SP[2], TILE_GAP_COL = SP[4];
const NUM_ONE = TEXT_XL * 1.9 * 1.15, NUM_MANY = TEXT_XL * 1.15, SPARK_CELL_H = 22;
const AXIS_LEFT = 104, AXIS_RIGHT = 96, RIGHT_PLAIN = 12, RIGHT_END = 128;
const PANE_H = 120, PANE_XMR = 112, PANE_TOP = 8, PANE_FOOT = 4, PANE_HEAD = LINE_SM + SP[0], PANE_GAP = SP[1];
const XAXIS_H = 1.4 * TEXT_SM + SP[1], LEGEND_TOP = SP[1];
const SPARKS = 8, SPARK_ROW_H = 22, SPARK_GAP = SP[0], END_GAP = 12;
const LANE_H = 22, LANE_GAP = SP[1], LETTER = 6.2, SPAN_AXIS = LINE_SM + SP[2];

// ---- small helpers (rounded as the Python rounds: half up, to a hundredth)
const r2 = (x: number) => Math.floor(x * 100 + 0.5) / 100;
const n0 = (x: number) => String(Math.floor(x + 0.5));
const box = (x: number, y: number, w: number, h: number): Box => [r2(x), r2(y), r2(Math.max(0, w)), r2(Math.max(0, h))];
const int = (v: unknown, d: number) => Math.trunc(Number(v) || d);
const headH = (cfg: PanelCfg) => HEAD + LINE_SM * int(cfg.note_lines, 0);
const bodyTop = (cfg: PanelCfg) => RULE + headH(cfg);
export const fitOf = (w: number, cfg?: PanelCfg) => (cfg?.adapt === false ? "whole" : w < TINY ? "tiny" : w < NARROW ? "narrow" : "whole");

function part(id: string, role: string, b: Box, font?: number, fg = "ink", est: boolean | string = false): Part {
  const p: Part = { id, role, box: b };
  if (font !== undefined) { p.font = r2(font); p.fg = fg; }
  if (est) p.est = est === true ? "xw" : est;
  return p;
}
const target = (gesture: "click" | "drag", what: string, b: Box, count = 1, pitch?: number): Target =>
  ({ gesture, what, box: b, count: Math.trunc(count), pitch: r2(pitch ?? b[3]) });
function frame(cfg: PanelCfg, w: number): Part[] {
  const parts = [part("title", "title", box(0, RULE + SP[1], w, LINE), TEXT, "ink", true)];
  if (cfg.note_lines) parts.push(part("note", "text", box(0, RULE + SP[1] + LINE, w, LINE_SM * cfg.note_lines), TEXT_SM,
    cfg.says ? "ink-2" : "muted", true));
  return parts;
}
const writesClick = (cfg: PanelCfg) => !!cfg.writes?.click;
const writesRange = (cfg: PanelCfg) => !!cfg.writes?.drag;
const form = (id: string, built: boolean, fits: boolean, reason: string, keeps: string[], rank: number): Form =>
  ({ id, built, fits: !!fits, reason, keeps, rank });
const sk = (f: string, w: number, h: number, parts: Part[], targets: Target[], hidden: Record<string, number>): Skeleton =>
  ({ form: f, box: [0, 0, r2(w), r2(h)], parts, targets, hidden: Object.fromEntries(Object.entries(hidden).filter(([, v]) => v)) });
const ZERO: Size = { minW: 0, natW: 0, minH: 0, natH: 0 };

// ---- C1 Table
interface Col { name: string; chars: number; key: boolean; num: boolean; format: string; aside: boolean }
function tableCols(cfg: PanelCfg, stats: Stats): Col[] {
  const cols: Column[] = cfg.columns?.length ? cfg.columns
    : Array.from({ length: int(stats.columns, 1) }, (_, i) => ({ name: `c${i}`, chars: 8 }));
  return cols.map((c) => ({ name: String(c.name), chars: Math.max(1, int(c.chars, 8)), key: !!c.key, num: !!c.num,
    format: String(c.format || ""), aside: c.title === "" }));
}
/** panels/kinds/general.tsx keyColumns: the named keys, else the first, a link and a measure, at most three. */
function keyCols(cols: Col[]): Col[] {
  const named = cols.filter((c) => c.key);
  if (named.length) return named;
  const shown = cols.filter((c) => !c.aside || c.format === "link");
  if (!shown.length) return [];
  const first = shown[0];
  const links = shown.slice(1).filter((c) => c.format === "link").slice(0, 1);
  const measure = shown.slice(1).find((c) => !links.includes(c) && (c.num || ["number", "bar", "sparkline", "duration", "ago"].includes(c.format)));
  const keep = [first, ...links, ...(measure ? [measure] : [])];
  return cols.filter((c) => keep.includes(c));
}
const rowH = (cols: Col[]) => (cols.some((c) => c.format === "sparkline") ? ROW_SPARK : ROW_H);
const colW = (c: Col, last: boolean) => c.chars * TEXT * CHAR + (last ? 0 : CELL_PAD_R);
const sum = (xs: number[]) => xs.reduce((a, x) => a + x, 0);

function tableSize(f: string, cfg: PanelCfg, stats: Stats): Size {
  const cols = tableCols(cfg, stats), rows = int(stats.rows, 0), top = bodyTop(cfg);
  if (f === "tiny") return { minW: 0, natW: TILE_MIN_W, minH: top + TILE_MIN_H + BODY_PAD, natH: top + TILE_MIN_H + BODY_PAD };
  if (f === "title-word") return ZERO;
  if (f === "pick-list") return { minW: 120, natW: 200, minH: top + TARGET_FINE + BODY_PAD, natH: top + Math.min(rows, 8) * TARGET_FINE + BODY_PAD };
  const shown = f === "whole" ? cols : keyCols(cols);
  const natw = sum(shown.map((c, i) => colW(c, i === shown.length - 1)));
  const note = f === "narrow" && cols.length > shown.length ? NARROW_NOTE : 0;
  const rh = rowH(shown);
  return { minW: r2(Math.min(natw, 160)), natW: r2(natw), minH: r2(top + HEAD_ROW_H + rh + BODY_PAD + note),
    natH: r2(top + HEAD_ROW_H + rows * rh + BODY_PAD + note) };
}

function tableLadder(cfg: PanelCfg, stats: Stats, w: number, h: number | null): Form[] {
  const cols = tableCols(cfg, stats), rows = int(stats.rows, 0), fit = fitOf(w, cfg);
  const writer = writesClick(cfg), keepClick = writer ? ["click"] : [];
  const wholeH = tableSize("whole", cfg, stats).minH, natw = tableSize("whole", cfg, stats).natW;
  const whyWhole = `whole from ${n0(NARROW)} px` + (natw > w ? `; its ${cols.length} columns want about ${n0(natw)} px, the rest scrolls` : "");
  const tall = h == null || h >= wholeH;
  const out = [form("whole", true, fit === "whole" && tall, tall ? whyWhole : `below ${n0(wholeH)} px tall: no room for its heading and a row`, keepClick, 0)];
  const k = keyCols(cols).length;
  out.push(form("narrow", true, fit === "narrow" && tall,
    `narrow below ${n0(NARROW)} px: its ${k} key columns` + (cols.length > k ? `, ${cols.length - k} more when wider` : ""), keepClick, 1));
  const tinyBuilt = fit === "tiny" && rows > 1 && !cfg.repeat;
  out.push(form("tiny", true, tinyBuilt && (h == null || h >= tableSize("tiny", cfg, stats).minH),
    `tiny below ${n0(TINY)} px: its ${rows} rows said as their count` + (writer ? "; it loses the row's click, so a writer needs the pick-list instead" : ""), [], 2));
  if (writer) {
    const pickH = tableSize("pick-list", cfg, stats).minH;
    out.push(form("pick-list", false, (fit === "tiny" || (h != null && h < wholeH)) && (h == null || h >= pickH),
      `pick-list below ${n0(TINY)} px or ${n0(wholeH)} px tall: its first column's values, a ${n0(TARGET_FINE)} px row each, keeps the click (proposed)`, ["click"], 3));
    out.push(form("title-word", false, h != null && h < pickH,
      `a word in its readers' titles below ${n0(pickH)} px tall: the value it sets said as "× value" in each reader's head (proposed)`, ["click"], 4));
  }
  return out;
}

function tableSkeleton(f: string, cfg: PanelCfg, stats: Stats, w: number, h: number | null): Skeleton {
  const cols = tableCols(cfg, stats), rows = int(stats.rows, 0), top = bodyTop(cfg);
  const parts = frame(cfg, w), targets: Target[] = [];
  const writer = writesClick(cfg), fixed = !cfg.fit;
  let panelH: number | null = fixed ? (cfg.tall ? PANEL_TALL : PANEL_H) : null;
  if (h != null && !fixed) panelH = h;
  if (f === "tiny") {
    parts.push(part("value", "value", box(0, top, w, NUM_ONE), TEXT_XL * 1.9, "ink"));
    parts.push(part("label", "label", box(0, top + NUM_ONE, w, LINE_SM), TEXT_SM, "ink-2"));
    return sk(f, w, panelH == null ? top + TILE_MIN_H + BODY_PAD : panelH, parts, targets, { rows, cols: cols.length });
  }
  if (f === "pick-list") {
    const room = Math.floor(((panelH || 1e9) - top - BODY_PAD) / TARGET_FINE);
    const shown = Math.max(0, Math.min(rows, room));
    for (let i = 0; i < shown; i++) parts.push(part(`row${i}`, "row", box(0, top + i * TARGET_FINE, w, TARGET_FINE), TEXT, "ink"));
    if (shown) targets.push(target("click", "row", box(0, top, w, TARGET_FINE), shown, TARGET_FINE));
    return sk(f, w, panelH || top + shown * TARGET_FINE + BODY_PAD, parts, targets, { rows: rows - shown, cols: cols.length - 1 });
  }
  if (f === "title-word") return sk(f, w, 0, [], [], { rows, cols: cols.length });
  if (rows === 0) {                                  // (no rows: its empty words, "Nothing to show.", in grey)
    parts.push(part("empty", "text", box(0, top, w, LINE), TEXT, "muted", true));
    return sk(f, w, fixed ? panelH! : top + LINE + BODY_PAD, parts, [], {});
  }
  const shownCols = f === "whole" ? cols : keyCols(cols);
  const full = cfg.size === "l" || cfg.size === "full";
  const natw = sum(shownCols.map((c, i) => colW(c, i === shownCols.length - 1)));
  const tw = full ? w : natw <= w ? Math.min(natw, w) : natw;
  const scale = full && natw ? tw / natw : 1;
  let x = 0;
  shownCols.forEach((c, i) => {
    const cw = colW(c, i === shownCols.length - 1) * (full ? scale : 1);
    parts.push(part(`col:${c.name}`, "label", box(x, top, cw, HEAD_ROW_H), TEXT_SM, "muted", true));
    x += cw;
  });
  parts.push(part("header", "axis", box(0, top, Math.min(tw, w), HEAD_ROW_H), TEXT_SM, "muted", !full));
  const y = top + HEAD_ROW_H;
  const more = f === "narrow" && cols.length > shownCols.length;
  const rh = rowH(shownCols);
  const visible = fixed ? Math.max(0, Math.min(rows, Math.floor((panelH! - y - BODY_PAD - (more ? NARROW_NOTE : 0)) / rh))) : rows;
  for (let i = 0; i < rows; i++) {
    if (i >= visible && fixed) break;
    parts.push(part(`row${i}`, "row", box(0, y + i * rh, Math.min(tw, w), rh), TEXT, "ink", !full));
  }
  if (writer && visible) targets.push(target("click", "row", box(0, y, Math.min(tw, w), rh), visible, rh));
  let end = y + rows * rh;
  if (more) { parts.push(part("more", "text", box(0, end + SP[0], w, LINE_SM), TEXT_SM, "muted", true)); end += NARROW_NOTE; }
  const hidden: Record<string, number> = { rows: fixed ? rows - visible : 0, cols: cols.length - shownCols.length };
  if (tw > w + 1) hidden.overflowPx = r2(tw - w);
  return sk(f, w, fixed ? panelH! : end + BODY_PAD, parts, targets, hidden);
}

// ---- C2 Stat tiles
function statGrid(n: number, w: number): [number, number, number] {
  const per = Math.max(1, Math.floor((w + TILE_GAP_COL) / (TILE_MIN_W + TILE_GAP_COL)));
  const cols = Math.max(1, Math.min(per, n));
  return [cols, n ? Math.ceil(n / cols) : 0, (w - (cols - 1) * TILE_GAP_COL) / cols];
}
function tileH(cfg: PanelCfg, n: number, f: string): number {
  let h = (n === 1 ? NUM_ONE : NUM_MANY) + ((cfg.label ?? true) ? LINE_SM : 0) + (cfg.of ? LINE_SM : 0);
  if (cfg.spark && f === "whole") h += SP[1] + SPARK_CELL_H;
  return Math.max(TILE_MIN_H, h);
}
function statSize(f: string, cfg: PanelCfg, stats: Stats, w?: number | null): Size {
  const n = Math.max(1, int(stats.tiles, 1)), top = bodyTop(cfg);
  if (f === "title-word") return ZERO;
  if (f === "word") return { minW: 120, natW: r2(n * 90), minH: r2(top + LINE + BODY_PAD), natH: r2(top + LINE + BODY_PAD) };
  const [, rows] = statGrid(n, w ?? n * (TILE_MIN_W + TILE_GAP_COL));
  const th = tileH(cfg, n, f);
  return { minW: r2(TILE_MIN_W), natW: r2(n * TILE_MIN_W + (n - 1) * TILE_GAP_COL), minH: r2(top + th + BODY_PAD),
    natH: r2(top + rows * th + (rows - 1) * TILE_GAP_ROW + BODY_PAD) };
}
function statLadder(cfg: PanelCfg, stats: Stats, w: number, h: number | null): Form[] {
  const n = Math.max(1, int(stats.tiles, 1)), fit = fitOf(w, cfg);
  const need = statSize("whole", cfg, stats, w).natH, tall = h == null || h >= need;
  return [
    form("whole", true, fit !== "tiny" && tall, tall ? `whole from ${n0(TINY)} px: ${n} tile${n !== 1 ? "s" : ""}, ${statGrid(n, w)[0]} a row`
      : `below ${n0(need)} px tall: its tiles' rows do not fit`, [], 0),
    form("tiny", true, fit === "tiny" && tall, cfg.spark ? `tiny below ${n0(TINY)} px: each tile its number and words, no sparkline`
      : `tiny below ${n0(TINY)} px: as whole (it has no sparkline to drop)`, [], 1),
    form("word", false, h != null && h >= statSize("word", cfg, stats).minH && h < need, `one line below ${n0(need)} px tall: "${n} values: a 4, b 5 ..." said in a line of text (proposed)`, [], 2),
  ];
}
function statSkeleton(f: string, cfg: PanelCfg, stats: Stats, w: number): Skeleton {
  const n = Math.max(1, int(stats.tiles, 1)), top = bodyTop(cfg), parts = frame(cfg, w), targets: Target[] = [];
  if (f === "word") {
    parts.push(part("line", "text", box(0, top, w, LINE), TEXT, "ink", true));
    return sk(f, w, top + LINE + BODY_PAD, parts, [], { tiles: 0 });
  }
  const [cols, rows, cw] = statGrid(n, w), th = tileH(cfg, n, f), num = n === 1 ? NUM_ONE : NUM_MANY;
  for (let i = 0; i < n; i++) {
    const r = Math.floor(i / cols), c = i % cols, x = c * (cw + TILE_GAP_COL), y = top + r * (th + TILE_GAP_ROW);
    parts.push(part(`tile${i}`, "value", box(x, y, cw, th)));
    parts.push(part(`num${i}`, "number", box(x, y, cw, num), TEXT_XL * (n === 1 ? 1.9 : 1.0), "ink"));
    let yy = y + num;
    if (cfg.label ?? true) { parts.push(part(`label${i}`, "label", box(x, yy, cw, LINE_SM), TEXT_SM, "ink-2")); yy += LINE_SM; }
    if (cfg.of) { parts.push(part(`of${i}`, "text", box(x, yy, cw, LINE_SM), TEXT_SM, "muted")); yy += LINE_SM; }
    if (cfg.spark && f === "whole") parts.push(part(`spark${i}`, "marks", box(x, yy + SP[1], 120, SPARK_CELL_H)));
  }
  if (writesClick(cfg)) targets.push(target("click", "tile", box(0, top, cw, th), n, th));
  return sk(f, w, top + rows * th + (rows - 1) * TILE_GAP_ROW + BODY_PAD, parts, targets, {});
}

// ---- C3 Time chart
const paneHeights = (cfg: PanelCfg, stats: Stats): number[] => (cfg.mode === "response" ? [96, 64, 52]
  : Array(Math.max(1, int(stats.panes, 1))).fill(cfg.limits === "xmr" ? PANE_XMR : PANE_H));
function legendLines(cfg: PanelCfg, stats: Stats, w: number): number {
  const s = int(stats.series, 1), leg = cfg.legend;
  if (cfg.mode === "response" || leg === "end" || leg === "none" || !(s > 1 || (leg === "below" && s === 1))) return 0;
  const per = 22 + 4 + 12 * TEXT_SM * CHAR + 4 * TEXT_SM * CHAR + SP[3];
  return Math.max(1, Math.ceil((s * per) / Math.max(1, w - 88)));
}
function tcSize(f: string, cfg: PanelCfg, stats: Stats, w?: number | null): Size {
  const top = bodyTop(cfg), s = Math.max(1, int(stats.series, 1));
  if (f === "whole") {
    const hs = paneHeights(cfg, stats), resp = cfg.mode === "response";
    const body = sum(hs) + (resp ? 0 : PANE_HEAD * hs.length) + PANE_GAP * (hs.length - 1) + XAXIS_H;
    const ll = legendLines(cfg, stats, w || 800), said = int(stats.said, 0);
    return { minW: r2(AXIS_LEFT + 120), natW: 720, minH: r2(top + hs[0] + (resp ? 0 : PANE_HEAD) + XAXIS_H + BODY_PAD),
      natH: r2(top + body + ll * LINE_SM + (ll ? LEGEND_TOP : 0) + said * LINE_SM + (said ? LEGEND_TOP : 0) + BODY_PAD) };
  }
  if (f === "sparks") {
    const k = Math.min(s, SPARKS);
    return { minW: 160, natW: 400, minH: r2(top + SPARK_ROW_H + BODY_PAD),
      natH: r2(top + k * SPARK_ROW_H + (k - 1) * SPARK_GAP + (s > SPARKS ? LINE_SM : 0) + BODY_PAD) };
  }
  if (f === "strip") return { minW: 160, natW: 720, minH: r2(top + TARGET_FINE + XAXIS_H + BODY_PAD), natH: r2(top + TARGET_FINE + XAXIS_H + BODY_PAD) };
  if (f === "word") return { minW: 100, natW: 220, minH: r2(top + LINE + BODY_PAD), natH: r2(top + LINE + BODY_PAD) };
  return ZERO;
}
function tcLadder(cfg: PanelCfg, stats: Stats, w: number, h: number | null): Form[] {
  const fit = fitOf(w, cfg), s = Math.max(1, int(stats.series, 1)), rng = writesRange(cfg);
  const whole = tcSize("whole", cfg, stats, w), sparks = tcSize("sparks", cfg, stats, w), strip = tcSize("strip", cfg, stats, w);
  const hs = paneHeights(cfg, stats), tall = h == null || h >= whole.minH, stall = h == null || h >= sparks.minH;
  const out = [form("whole", true, fit === "whole" && tall, tall
    ? `whole from ${n0(NARROW)} px: ${hs.length} pane(s) of ${n0(hs[0] - PANE_TOP - PANE_FOOT)} px plot, above Heer's ${n0(HEER_KNEE)} px knee`
    : `below ${n0(whole.minH)} px tall: no room for one pane and its axis`, rng ? ["drag"] : [], 0)];
  out.push(form("sparks", true, fit !== "whole" && stall,
    `a sparkline a series below ${n0(NARROW)} px: ${Math.min(s, SPARKS)} rows of ${n0(SPARK_ROW_H)} px, no axes`
    + (s > SPARKS ? `, ${s - SPARKS} more when wider` : "")
    + (SPARK_ROW_H < HEER_KNEE ? `; ${n0(SPARK_ROW_H)} px is under Heer's ${n0(HEER_KNEE)} px knee, so values are read from the number beside it` : "")
    + (rng ? "; it loses the drag that sets the window" : ""), [], 1));
  if (rng) out.push(form("strip", false, h != null && h < whole.minH && h >= strip.minH,
    `strip below ${n0(whole.minH)} px tall: the panes merge into one ${n0(TARGET_FINE)} px band of the window, no values, the drag kept (proposed)`, ["drag"], 2));
  out.push(form("word", false, h != null && h >= tcSize("word", cfg, stats).minH && h < Math.min(sparks.minH, rng ? strip.minH : 1e9),
    `one line below ${n0(sparks.minH)} px tall: its last value, unit and trend word (proposed)`, [], 3));
  return out;
}
function tcSkeleton(f: string, cfg: PanelCfg, stats: Stats, w: number): Skeleton {
  const top = bodyTop(cfg), parts = frame(cfg, w), targets: Target[] = [], s = Math.max(1, int(stats.series, 1));
  if (f === "sparks") {
    const k = Math.min(s, SPARKS), sw = Math.max(48, Math.min(220, w - 170));
    for (let i = 0; i < k; i++) {
      const y = top + i * (SPARK_ROW_H + SPARK_GAP);
      parts.push(part(`spark${i}`, "row", box(0, y, w, SPARK_ROW_H), TEXT_SM, "ink-2"));
      parts.push(part(`sparkline${i}`, "marks", box(0, y, sw, SPARK_ROW_H), undefined, "ink", true));
    }
    let end = top + k * SPARK_ROW_H + (k - 1) * SPARK_GAP;
    if (s > SPARKS) { parts.push(part("more", "text", box(0, end, w, LINE_SM), TEXT_SM, "muted", true)); end += LINE_SM; }
    return sk(f, w, end + BODY_PAD, parts, [], { series: Math.max(0, s - SPARKS), axes: 1 });
  }
  if (f === "strip") {
    const bw = w - AXIS_LEFT - RIGHT_PLAIN;
    parts.push(part("band", "marks", box(AXIS_LEFT, top, bw, TARGET_FINE)));
    parts.push(part("xaxis", "axis", box(AXIS_LEFT, top + TARGET_FINE, bw, XAXIS_H), TEXT_SM, "muted"));
    targets.push(target("drag", "range", box(AXIS_LEFT, top, bw, TARGET_FINE)));
    return sk(f, w, top + TARGET_FINE + XAXIS_H + BODY_PAD, parts, targets, { series: s, values: 1 });
  }
  if (f === "word") {
    parts.push(part("line", "text", box(0, top, w, LINE), TEXT, "ink", true));
    return sk(f, w, top + LINE + BODY_PAD, parts, [], { series: s - 1, values: 1 });
  }
  const right = cfg.shared ? AXIS_RIGHT : cfg.legend === "end" ? RIGHT_END : RIGHT_PLAIN;
  const plotW = Math.max(40, w - AXIS_LEFT - right), response = cfg.mode === "response";
  let y = top;
  paneHeights(cfg, stats).forEach((ph, i) => {
    if (i) y += PANE_GAP;
    if (!response) { parts.push(part(`pane${i}:head`, "label", box(88, y, w - 88, LINE_SM), TEXT_SM, "muted", true)); y += PANE_HEAD; }
    parts.push(part(`pane${i}`, "marks", box(0, y, w, ph)));
    parts.push(part(`pane${i}:plot`, "marks", box(AXIS_LEFT, y + PANE_TOP, plotW, ph - PANE_TOP - PANE_FOOT)));
    parts.push(part(`pane${i}:ticks`, "tick", box(0, y + PANE_TOP, AXIS_LEFT, ph - PANE_TOP - PANE_FOOT), CANVAS_SM, "muted", true));
    if (cfg.legend === "end") {
      parts.push(part(`pane${i}:ends`, "label", box(AXIS_LEFT + plotW, y + PANE_TOP, right, ph - PANE_TOP), CANVAS_SM, "ink", true));
      if (writesClick(cfg)) targets.push(target("click", "series", box(AXIS_LEFT + plotW, y + PANE_TOP, right, END_GAP),
        Math.min(s, Math.floor((ph - PANE_TOP - PANE_FOOT - 8) / END_GAP) + 1), END_GAP));
    }
    y += ph;
  });
  const first = top + (response ? 0 : PANE_HEAD);
  if (writesRange(cfg)) targets.push(target("drag", "range", box(AXIS_LEFT, first, plotW, y - first)));
  parts.push(part("xaxis", "axis", box(AXIS_LEFT, y, plotW, XAXIS_H), TEXT_SM, "muted"));
  y += XAXIS_H;
  const lines = legendLines(cfg, stats, w);
  if (lines) {
    parts.push(part("legend", "legend", box(88, y + LEGEND_TOP, w - 88, lines * LINE_SM), TEXT_SM, "ink", true));
    if (writesClick(cfg)) targets.push(target("click", "series", box(88, y + LEGEND_TOP, 80, LINE_SM), s, LINE_SM));
    y += LEGEND_TOP + lines * LINE_SM;
  }
  const said = int(stats.said, 0);                 // lines said under it (a series off the scale, a pane unread)
  if (said) {
    parts.push(part("said", "text", box(88, y + LEGEND_TOP, w - 88, said * LINE_SM), TEXT_SM, "ink-2", true));
    y += LEGEND_TOP + said * LINE_SM;
  }
  return sk(f, w, y + BODY_PAD, parts, targets, {});
}

// ---- C5 Spans
function gutter(cfg: PanelCfg, stats: Stats, w: number): number {
  if (cfg.shared) return AXIS_LEFT;
  if (!cfg.lane) return 0;
  return Math.floor(Math.max(AXIS_LEFT, Math.min(w / 3, int(stats.lane_chars, 8) * LETTER + 12)) + 0.5);
}
const laneCount = (cfg: PanelCfg, stats: Stats) => (cfg.lane ? Math.max(1, int(stats.lanes, 1)) : 1);
function spansSize(f: string, cfg: PanelCfg, stats: Stats): Size {
  const top = bodyTop(cfg), lanes = laneCount(cfg, stats), spent = cfg.lane ? 0 : int(stats.labels, 0) * (LINE_SM + HAIR);
  if (f === "whole") return { minW: 280, natW: 720, minH: r2(top + 2 * (LANE_H + LANE_GAP) + SPAN_AXIS + BODY_PAD),
    natH: r2(top + lanes * (LANE_H + LANE_GAP) + SPAN_AXIS + spent + BODY_PAD) };
  if (f === "strip") return { minW: 200, natW: 720, minH: r2(top + LANE_H + LANE_GAP + SPAN_AXIS + BODY_PAD),
    natH: r2(top + LANE_H + LANE_GAP + SPAN_AXIS + BODY_PAD) };
  return ZERO;
}
function spansLadder(cfg: PanelCfg, stats: Stats, w: number, h: number | null): Form[] {
  const lanes = laneCount(cfg, stats), whole = spansSize("whole", cfg, stats), strip = spansSize("strip", cfg, stats);
  const rng = writesRange(cfg), click = writesClick(cfg), laneOk = LANE_H >= TARGET_FINE;
  const keeps = [...(rng ? ["drag"] : []), ...(click && laneOk ? ["click"] : [])];
  const tall = h == null || h >= whole.natH || lanes === 1;
  const out = [form("whole", true, tall, tall ? `whole: ${lanes} lane${lanes !== 1 ? "s" : ""} of ${n0(LANE_H)} px`
    + (click && !laneOk ? `; a lane is under the ${n0(TARGET_FINE)} px target floor, so a span's click is too small` : "")
    : `below ${n0(whole.natH)} px tall: its ${lanes} lanes do not fit`, keeps, 0)];
  // (built: the spans component draws its strip when its panel is given a short height, design round 3)
  if (lanes > 1) out.push(form("strip", true, !tall && (h == null || h >= strip.minH),
    `strip below ${n0(whole.natH)} px: ${lanes} lanes merge into one row of ticks` + (rng ? ", the drag kept" : "")
    + (click ? ", the lane's click lost" : ""), rng ? ["drag"] : [], 1));
  if (rng) out.push(form("title-word", false, h != null && h < strip.minH,
    `below ${n0(strip.minH)} px tall: the window it sets said as "from–to" in its readers' titles (proposed)`, ["drag"], 2));
  return out;
}
function spansSkeleton(f: string, cfg: PanelCfg, stats: Stats, w: number): Skeleton {
  const top = bodyTop(cfg), parts = frame(cfg, w), targets: Target[] = [], lanes = laneCount(cfg, stats), fixed = !cfg.fit;
  if (f === "title-word") return sk(f, w, 0, [], [], { lanes });
  const n = f === "strip" ? 1 : lanes;
  const g = f === "whole" ? gutter(cfg, stats, w) : cfg.shared ? AXIS_LEFT : 0;
  const bw = Math.max(40, w - g - (cfg.shared ? AXIS_RIGHT : 0));
  let y = top;
  for (let i = 0; i < n; i++) {
    if (g) parts.push(part(`lane${i}:name`, "label", box(0, y, g, LANE_H), TEXT_SM, "ink"));
    parts.push(part(`lane${i}`, n > 1 ? "row" : "marks", box(g, y, bw, LANE_H), CANVAS_SM, "ink"));
    y += LANE_H + LANE_GAP;
  }
  if (writesClick(cfg) && f === "whole") targets.push(target("click", "span", box(g, top + SP[0], bw, LANE_H - 2 * SP[0]), n, LANE_H + LANE_GAP));
  if (writesRange(cfg)) targets.push(target("drag", "range", box(g, top, bw, n * (LANE_H + LANE_GAP) - LANE_GAP)));
  const wraps = (23 + 3 * 8) * LETTER + 3 * SP[2] > bw;     // (its four times wrap: its height then an estimate)
  parts.push(part("axis", "axis", box(g, y, bw, LINE_SM), TEXT_SM, "muted", wraps ? "xwh" : "xw"));
  y += SPAN_AXIS;
  const labels = int(stats.labels, 0);
  if (!cfg.lane && labels) {
    parts.push(part("spent", "row", box(0, y, w, labels * (LINE_SM + HAIR)), TEXT_SM, "ink", wraps ? "xywh" : "xw"));
    y += labels * (LINE_SM + HAIR);
  }
  return sk(f, w, fixed ? PANEL_H : y + BODY_PAD, parts, targets, n < lanes ? { lanes: lanes - n } : {});
}

// ---- the contract
const LADDERS = { table: tableLadder, stat: statLadder, "time-chart": tcLadder, spans: spansLadder };

/** The gestures a panel declares: a click that sets a variable, a drag that sets the window. */
export const declaredGestures = (cfg: PanelCfg) => [...(writesClick(cfg) ? ["click"] : []), ...(writesRange(cfg) ? ["drag"] : [])];

/** Every form, whole first: whether it fits this box, why, whether it is built, and whether it keeps what the panel declares. */
export function ladder(kind: Kind, cfg: PanelCfg, stats: Stats, w: number, h: number | null = null): Form[] {
  const declared = declaredGestures(cfg);
  return LADDERS[kind](cfg, stats, w, h).map((f) => ({ ...f, legal: declared.every((g) => f.keeps.includes(g)) }));
}

/** The form taken in a box: the first that fits and is legal, else the first that fits, else the smallest;
 *  `builtOnly`: the form the page draws today. */
export function choose(kind: Kind, cfg: PanelCfg, stats: Stats, w: number, h: number | null = null, builtOnly = false): Form {
  const forms = ladder(kind, cfg, stats, w, h).filter((f) => f.built || !builtOnly);
  if (!builtOnly) { const legal = forms.find((f) => f.fits && f.legal); if (legal) return legal; }
  return forms.find((f) => f.fits) ?? forms[forms.length - 1];
}

export function size(kind: Kind, f: string, cfg: PanelCfg, stats: Stats, w: number | null = null): Size {
  return kind === "table" ? tableSize(f, cfg, stats) : kind === "stat" ? statSize(f, cfg, stats, w)
    : kind === "time-chart" ? tcSize(f, cfg, stats, w) : spansSize(f, cfg, stats);
}

export function skeleton(kind: Kind, f: string, cfg: PanelCfg, stats: Stats, w: number, h: number | null = null): Skeleton {
  return kind === "table" ? tableSkeleton(f, cfg, stats, w, h) : kind === "stat" ? statSkeleton(f, cfg, stats, w)
    : kind === "time-chart" ? tcSkeleton(f, cfg, stats, w) : spansSkeleton(f, cfg, stats, w);
}
