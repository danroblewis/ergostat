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
export type Kind = "table" | "stat" | "time-chart" | "spans" | "document" | "diagram" | "log" | "bars" | "decisions";
/** The kinds described here but not yet held to the drawn page (their words' and drawings' sizes are estimates). */
export const ESTIMATED = new Set<string>(["document", "diagram", "log", "bars", "decisions"]);

export interface Column { name: string; chars?: number; key?: boolean; num?: boolean; format?: string; title?: string }

/** A panel as the vocabulary reads it: its frame and the options that change its geometry. */
export interface PanelCfg {
  title?: string; note_lines?: number; says?: boolean; size?: string; fit?: boolean; tall?: boolean; adapt?: boolean;
  repeat?: unknown; writes?: { click?: string | null; drag?: boolean };
  columns?: Column[];                                         // C1
  label?: boolean; of?: boolean; spark?: boolean;             // C2
  legend?: string; mode?: string; limits?: string; shared?: boolean;   // C3
  lane?: boolean;                                             // C5
  format?: string; head?: boolean; lines?: number;            // C8
  compact?: boolean; changes?: boolean; page?: number;        // C7
  beside?: number;                                            // C4
  /** its words, for the data-ink (geometry ignores them): its note's characters, of them the ones a `says:` fills
   *  from the answer, and its words when it has nothing to show */
  note_chars?: number; note_data?: number; empty_chars?: number;
}

/** What its answer looks like (bucketed sizes, never its values). */
export interface Stats { rows?: number; columns?: number; tiles?: number; series?: number; panes?: number; lanes?: number;
  lane_chars?: number; labels?: number; said?: number; fields?: number; chars?: number; label_chars?: number; lines?: number;
  /** C8 fields arranged by shape (lib/fieldShape.ts arrangedStats): its lede's characters, its tables' rows, its grid's
   *  pairs, its lines of their own (sections' labels, the folded fields) */
  lede?: number; pairs?: number; heads?: number;
  nodes?: number; entries?: number;
  /** a log drawn as an item's history: the field changes its events made, a small line each */
  change_lines?: number;
  /** a drawing's layers (its longest path, the feedback edges cut) and the most parts in one layer (layeredOf) */
  layers?: number; breadth?: number;
  /** a drawing's own box at full size, laid out and measured before the page is (components/diagram/drawnSize.ts):
   *  whole, and reduced (as a narrow panel draws it) */
  drawn_w?: number; drawn_h?: number; reduced_w?: number; reduced_h?: number }

export interface Part { id: string; role: string; box: Box; font?: number; fg?: string; hue?: string; est?: string }
export interface Target { gesture: "click" | "drag"; what: string; box: Box; count: number; pitch: number }
export interface Skeleton { form: string; box: Box; parts: Part[]; targets: Target[]; hidden: Record<string, number> }
export interface Form { id: string; built: boolean; fits: boolean; reason: string; keeps: string[]; rank: number; legal?: boolean;
  /** false: what it draws is under the legibility floor (a drawing's words): legal only where nothing wider can be had,
   *  the page's full width (lib/layout/solve.ts formsAt) */
  legible?: boolean }
export interface Size { minW: number; natW: number; minH: number; natH: number }

// ---- the stylesheet's numbers (styles/style.css :root, panels.css, plots.css), in CSS px
const TEXT = 14, TEXT_SM = 12, TEXT_XL = 22, CANVAS_SM = 11, LEADING = 1.35;
const SP = { 0: 2, 1: 4, 2: 8, 3: 12, 4: 16, 5: 24, 6: 32, 7: 48 } as const;
const HAIR = 1;
const LINE = TEXT * LEADING, LINE_SM = TEXT_SM * LEADING;
// (the panel as a figure, 2026-12-06: no rule, no title row (its head out of the flow), its caption at its foot)
const RULE = 0, HEAD = 0, CAPTION_PAD = SP[1];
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
const ROOMY = 560;
// C8 Document, C9–C11 drawings, C7 Log, C4 Bars, C12 Decisions (the Python's comments say where each number is from)
const DOC_CHAR = TEXT * CHAR, FIELD_GAP_Y = SP[1], FIELD_GAP_X = SP[4], ROW_GAP_X = SP[5], HEAD_NAME = TEXT_XL * LEADING, CRUMBS = LINE + SP[1];
const DRAW_SIDES = 40, DRAW_FOOT = 12, DRAW_TOP = 12, DRAW_GROW = 900, DRAW_LABEL = CANVAS_SM, LABEL_FLOOR = 10;
const DRAW_MAX_W = 3000, DRAW_MAX_H = 1200;
// C8 fields arranged by shape (panels.css .fields-shape: parts 12 apart; the lede 17 px to 46em; prose to 60em; a grid
// pair at least 13rem, 24 across)
const LEDE = 17, LEDE_MEASURE = 46 * LEDE, PROSE_MEASURE = 60 * TEXT, PAIR_MIN = 208, SHAPE_GAP = SP[3];
const SHAPE_TABLE_W = 640, SHAPE_MAX_W = 1000;     // a table of maps' width (an estimate); the widest it asks
const LOG_ROW = SP[1] + LINE + SP[1] + HAIR, LOG_ROW_FULL = ROW_H, LOG_CHANGES_ROW = LINE + LINE_SM + SP[2], LOG_NAT_CHARS = 84;
const BAR_ROW = LINE_SM, BAR_LABEL_MAX = 16 * TEXT_SM, BAR_NUM_W = 4 * TEXT_SM;
const WAIT_PAD = SP[3], WAIT_BUTTON = 28, WAIT_CHAR = TEXT_SM * CHAR;

// ---- small helpers (rounded as the Python rounds: half up, to a hundredth)
const r2 = (x: number) => Math.floor(x * 100 + 0.5) / 100;
const n0 = (x: number) => String(Math.floor(x + 0.5));
const box = (x: number, y: number, w: number, h: number): Box => [r2(x), r2(y), r2(Math.max(0, w)), r2(Math.max(0, h))];
const int = (v: unknown, d: number) => Math.trunc(Number(v) || d);
const headH = (cfg: PanelCfg) => { const n = int(cfg.note_lines, 0); return HEAD + (n ? CAPTION_PAD + LINE_SM * n : 0); };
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
/** The frame's own parts: none above the rendering (no title); its caption is placed at its foot (captioned). */
function frame(_cfg: PanelCfg, _w: number): Part[] {
  return [];
}
/** A skeleton with its caption at its foot: the rendering's parts up by the caption's height (counted in its top), the
 *  caption's lines under them (vocabulary.py _captioned). */
function captioned(s: Skeleton, cfg: PanelCfg, w: number): Skeleton {
  const n = int(cfg.note_lines, 0);
  if (!n || !s.box[3]) return s;
  const cap = headH(cfg) - HEAD;
  const up = (b: Box): Box => box(b[0], b[1] - cap, b[2], b[3]);
  for (const p of s.parts) p.box = up(p.box);
  for (const t of s.targets) t.box = up(t.box);
  s.parts.push(part("note", "text", box(0, s.box[3] - cap + CAPTION_PAD, w, LINE_SM * n), TEXT_SM, "muted", true));
  return s;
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
/** panels/kinds/general.tsx keyColumns: the named keys, else the first, a link, its rows' state and a measure, at most
 *  four. */
const NAMING = ["name", "title"];     // the columns that name a table's row (general.tsx keyColumns)
function keyCols(cols: Col[]): Col[] {
  const named = cols.filter((c) => c.key);
  if (named.length) return named;
  const shown = cols.filter((c) => !c.aside || c.format === "link");
  if (!shown.length) return [];
  // (the column that names the row, when it has one, else its first; vocabulary.py _key_cols)
  const first = shown.find((c) => NAMING.includes(c.name)) ?? shown[0];
  const links = shown.filter((c) => c !== first && c.format === "link").slice(0, 1);
  const measure = shown.find((c) => c !== first && !links.includes(c) && (c.num || ["number", "bar", "sparkline", "duration", "ago"].includes(c.format)));
  const state = shown.find((c) => c !== first && ["state", "status", "health", "outcome"].includes(c.name));
  const ref = measure ? shown.find((c) => c !== first && ["setpoint", "keeps"].includes(c.name)) : undefined;   // (REFERENCE_KEYS)
  const keep = [first, ...links, ...(state ? [state] : []), ...(measure ? [measure] : []), ...(ref ? [ref] : [])];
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
  // (the sizes a table is drawn the panel's whole width at, style.css: the YAML's l and full, the solver's 8, 9 and 12)
  const full = ["l", "full", "c8", "c9", "c12"].includes(String(cfg.size));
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

// ---- C8 Document
type DocLine = [string, string, number, number, string];
function docBody(cfg: PanelCfg, stats: Stats, w: number): [number, DocLine[]] {
  const fmt = cfg.format || "text", n = Math.max(0, int(stats.fields, 0)), chars = Math.max(0, int(stats.chars, 0));
  const lines: DocLine[] = [];
  if (cfg.head) { lines.push(["crumbs", "text", CRUMBS, TEXT, "muted"]); lines.push(["name", "value", HEAD_NAME, TEXT_XL, "ink"]); }
  if (fmt === "fields" && n) {
    const dt = Math.max(1, int(stats.label_chars, 8) || 8) * DOC_CHAR, dd = Math.max(40, w - dt - FIELD_GAP_X);
    const each = Math.max(1, Math.ceil(((chars / n) * DOC_CHAR) / dd));
    for (let i = 0; i < n; i++) lines.push([`field${i}`, "value", each * LINE + (i ? FIELD_GAP_Y : 0), TEXT, "ink"]);
  } else if (fmt === "shape") {
    // (arranged by its values' shapes, lib/fieldShape.ts: the lede larger, the prose to a measure, the tables' rows, the
    //  grid's pairs four across at most, and the sections' labels and the folded line, each a part SHAPE_GAP apart)
    const lede = int(stats.lede, 0), rows = int(stats.rows, 0), pairs = int(stats.pairs, 0), heads = int(stats.heads, 0);
    let first = true;
    const add = (id: string, role: string, h: number, font: number, fg: string) => { lines.push([id, role, h + (first ? 0 : SHAPE_GAP), font, fg]); first = false; };
    if (lede) add("lede", "value", Math.ceil((lede * LEDE * CHAR) / Math.max(40, Math.min(w, LEDE_MEASURE))) * LEDE * LEADING, LEDE, "ink");
    if (chars) add("prose", "text", Math.ceil((chars * DOC_CHAR) / Math.max(40, Math.min(w, PROSE_MEASURE))) * LINE, TEXT, "ink");
    if (rows) add("table", "value", rows * LOG_ROW, TEXT, "ink");
    if (pairs) {
      const per = Math.max(1, Math.min(4, Math.floor((w + SP[5]) / (PAIR_MIN + SP[5])))), k = Math.ceil(pairs / per);
      add("grid", "value", k * LINE + (k - 1) * SP[1], TEXT, "ink");
    }
    for (let i = 0; i < heads; i++) add(`head${i}`, "text", LINE_SM + SP[0], TEXT_SM, "muted");
  } else if (fmt === "row" && n) {
    const one = Math.max(1, int(stats.label_chars, 8) || 8) * TEXT_SM * CHAR + SP[2] + (chars / n) * DOC_CHAR;
    const per = Math.max(1, Math.floor((w + ROW_GAP_X) / (one + ROW_GAP_X)));
    for (let i = 0; i < Math.ceil(n / per); i++) lines.push([`fields${i}`, "value", LINE + (i ? SP[1] : 0), TEXT, "ink"]);
  } else if (fmt === "code") {
    let k = Math.max(1, int(stats.lines, 1) || 1);
    if (cfg.lines) k = Math.min(k, Math.trunc(cfg.lines));
    lines.push(["code", "text", k * LINE_SM, TEXT_SM, "ink"]);
  } else {
    let k = Math.max(1, Math.ceil((chars * DOC_CHAR) / Math.max(40, w)));
    if (cfg.lines) k = Math.min(k, Math.trunc(cfg.lines));
    lines.push(["text", "text", k * LINE, TEXT, "ink"]);
  }
  return [sum(lines.map((x) => x[2])), lines];
}
function docSize(f: string, cfg: PanelCfg, stats: Stats, w?: number | null): Size {
  const top = bodyTop(cfg);
  if (f === "lead") return { minW: 160, natW: 480, minH: r2(top + LINE + BODY_PAD), natH: r2(top + LINE + BODY_PAD) };
  const [body] = docBody(cfg, stats, w || 640);
  const nat = Math.max(1, int(stats.chars, 0)) * DOC_CHAR;
  if (cfg.format === "shape") {
    // (arranged: as wide as its lede and prose to their measures, its grid four pairs across, its tables; at least two
    //  pairs across, so its grid is never a column of one)
    const pairs = Math.min(4, int(stats.pairs, 0));
    const natW = Math.min(SHAPE_MAX_W, Math.max(int(stats.chars, 0) ? Math.min(PROSE_MEASURE, 40 + nat) : 0,
      Math.min(LEDE_MEASURE, int(stats.lede, 0) * LEDE * CHAR), pairs ? pairs * (PAIR_MIN + SP[5]) - SP[5] : 0,
      int(stats.rows, 0) ? SHAPE_TABLE_W : 0, 160));
    return { minW: r2(Math.min(natW, 2 * PAIR_MIN + SP[5])), natW: r2(natW), minH: r2(top + Math.min(body, LINE) + BODY_PAD), natH: r2(top + body + BODY_PAD) };
  }
  return { minW: 160, natW: r2(Math.min(760, 40 + nat)), minH: r2(top + Math.min(body, LINE) + BODY_PAD), natH: r2(top + body + BODY_PAD) };
}
function docLadder(cfg: PanelCfg, stats: Stats, w: number, h: number | null): Form[] {
  const need = docSize("whole", cfg, stats, w).natH, tall = h == null || h >= need, k = docBody(cfg, stats, w)[1].length;
  return [form("whole", true, tall, tall ? `whole: its ${k} line${k !== 1 ? "s" : ""} wrapped to ${n0(w)} px, as tall as it says (${n0(need)} px)`
    : `below ${n0(need)} px tall: what it says does not fit`, [], 0),
  form("lead", false, !tall && (h == null || h >= docSize("lead", cfg, stats).minH), `its first line below ${n0(need)} px tall, the rest one gesture away (proposed)`, [], 1)];
}
function docSkeleton(f: string, cfg: PanelCfg, stats: Stats, w: number): Skeleton {
  const top = bodyTop(cfg), parts = frame(cfg, w);
  if (f === "lead") {
    parts.push(part("lead", "text", box(0, top, w, LINE), TEXT, "ink", true));
    return sk(f, w, top + LINE + BODY_PAD, parts, [], { lines: Math.max(0, docBody(cfg, stats, w)[1].length - 1) });
  }
  const [body, lines] = docBody(cfg, stats, w);
  let y = top;
  for (const [id, role, lh, font, fg] of lines) { parts.push(part(id, role, box(0, y, w, lh), font, fg, "xwh")); y += lh; }
  return sk(f, w, top + body + BODY_PAD, parts, [], {});
}

// ---- C9–C11 the drawings
/** A drawing's own width and height at full size, as a panel of width ``w`` draws it (reduced below ROOMY): measured
 *  when it was laid out before the page (drawn_w, reduced_w ...), else an ESTIMATE from its layers (its longest path)
 *  and breadth, or its count of parts, fitted to the drawings measured on the Story 1 pages (2026-12-06: about 130 px
 *  a layer). */
export function drawingSizeOf(stats: Stats, w?: number | null): [number, number] {
  const n = Math.max(0, int(stats.nodes, 0));
  const small = w != null && w < ROOMY;
  const mw = small ? (stats.reduced_w ?? stats.drawn_w) : stats.drawn_w, mh = small ? (stats.reduced_h ?? stats.drawn_h) : stats.drawn_h;
  if (mw && mh && mw > 0 && mh > 0) return [r2(mw), r2(mh)];
  if (!n) return [0, 0];
  const layers = int(stats.layers, 0), breadth = int(stats.breadth, 0);
  if (layers > 0 && breadth > 0) return [Math.min(DRAW_MAX_W, 100 + 130 * layers), Math.min(DRAW_MAX_H, 40 + 80 * breadth)];
  const cols = Math.ceil(Math.sqrt(n));
  return [Math.min(DRAW_MAX_W, 260 + 180 * cols), Math.min(DRAW_MAX_H, 30 + 150 * Math.ceil(n / cols))];
}
/** The scale a drawing is drawn at in a panel ``w`` wide: the whole of it in its box (the canvas as tall as the drawing
 *  at the scale its width allows, at most DRAW_GROW, then that height too), never above full size. */
function drawingScale(stats: Stats, w: number): number {
  const [natW, natH] = drawingSizeOf(stats, w);
  if (!natW) return 1;
  return Math.max(0, Math.min(1, (w - DRAW_SIDES) / natW, (DRAW_GROW - DRAW_TOP - DRAW_FOOT) / Math.max(1, natH)));
}
const drawingCanvas = (natH: number, k: number) => Math.min(DRAW_GROW, Math.max(DRAW_TOP + DRAW_FOOT + 48, natH * k + DRAW_TOP + DRAW_FOOT));
function diagramSize(f: string, cfg: PanelCfg, stats: Stats, w?: number | null): Size {
  const top = bodyTop(cfg), [natW, natH] = drawingSizeOf(stats, w);
  const k = drawingScale(stats, w || natW + DRAW_SIDES);
  // (the least width that draws it whole with its words over the floor)
  const legible = natW * (LABEL_FLOOR / DRAW_LABEL) + DRAW_SIDES;
  return { minW: r2(natW ? legible : 300), natW: r2(natW + DRAW_SIDES), minH: r2(top + DRAW_TOP + DRAW_FOOT + 48 + BODY_PAD), natH: r2(top + drawingCanvas(natH, k) + BODY_PAD) };
}
function diagramLadder(cfg: PanelCfg, stats: Stats, w: number): Form[] {
  const k = drawingScale(stats, w), [natW, natH] = drawingSizeOf(stats, w), n = int(stats.nodes, 0);
  const legible = LABEL_FLOOR / DRAW_LABEL, small = (Math.floor(DRAW_LABEL * k * 10 + 0.5) / 10).toFixed(1);
  const sized = stats.drawn_w ? "measured" : "estimated";
  const wires = w >= ROOMY ? "" : `; below ${n0(ROOMY)} px it is drawn reduced: no names or values on its wires`;
  // (never a form that cuts it: the canvas always shows the whole drawing, so what a narrow box costs is its words'
  // size, and under the floor it is legal only where nothing wider can be had)
  return [
    form("whole", true, k >= 1, `whole: its ${n} parts ${n0(natW)} x ${n0(natH)} px (${sized}), at full size` + wires, [], 0),
    form("fit", true, legible <= k && k < 1, `fitted whole into its box at ${n0(k * 100)}%: its smallest words ${small} px, over the ${n0(LABEL_FLOOR)} px floor` + wires, [], 1),
    { ...form("small", true, k < legible, `fitted whole into its box at ${n0(k * 100)}%: its smallest words ${small} px, under the ${n0(LABEL_FLOOR)} px floor (it wants ${n0(natW * legible + DRAW_SIDES)} px)` + wires, [], 2), legible: false },
  ];
}
function diagramSkeleton(f: string, cfg: PanelCfg, stats: Stats, w: number): Skeleton {
  const top = bodyTop(cfg), parts = frame(cfg, w), [natW, natH] = drawingSizeOf(stats, w), k = drawingScale(stats, w);
  const canvas = drawingCanvas(natH, k);
  const dw = natW * k, dh = natH * k;
  const x = DRAW_SIDES / 2 + Math.max(0, (w - DRAW_SIDES - dw) / 2), y = top + DRAW_TOP + Math.max(0, (canvas - DRAW_TOP - DRAW_FOOT - dh) / 2);
  parts.push(part("drawing", "marks", box(x, y, dw, dh), undefined, "ink", "xywh"));
  parts.push(part("words", "label", box(x, y, dw, dh), DRAW_LABEL * k, "ink", "xywh"));
  const small = natW && k < LABEL_FLOOR / DRAW_LABEL ? 1 : 0;
  return sk(f, w, top + canvas + BODY_PAD, parts, [], { small, wires: w < ROOMY ? 1 : 0 });
}

// ---- C7 Log
// (an item's history entry (changes): its line, its raw event's small line and a small line each field it changed,
//  `change_lines` the changes its events made, said once a row on average; vocabulary.py _log_row)
const logRow = (cfg: PanelCfg, stats?: Stats) => (cfg.changes
  ? LOG_CHANGES_ROW + LINE_SM * Math.max(0, Number(stats?.change_lines ?? 0) || 0) / Math.max(1, int(stats?.rows, 0))
  : cfg.compact ? LOG_ROW : LOG_ROW_FULL);
// (a page of its events when given one, else every event its answer holds: general.tsx LogBody draws them all)
const logShown = (cfg: PanelCfg, stats: Stats) => (cfg.page ? Math.min(Math.max(0, int(stats.rows, 0)), Math.trunc(cfg.page)) : Math.max(0, int(stats.rows, 0)));
function logSize(f: string, cfg: PanelCfg, stats: Stats): Size {
  const top = bodyTop(cfg), rows = Math.max(0, int(stats.rows, 0)), shown = logShown(cfg, stats);
  const pager = rows > shown ? LINE_SM + SP[1] : 0, head = cfg.changes ? 0 : HEAD_ROW_H;
  return { minW: 280, natW: r2(LOG_NAT_CHARS * DOC_CHAR), minH: r2(top + head + logRow(cfg, stats) + BODY_PAD), natH: r2(top + head + shown * logRow(cfg, stats) + pager + BODY_PAD) };
}
function logLadder(cfg: PanelCfg, stats: Stats, w: number, h: number | null): Form[] {
  const sz = logSize("whole", cfg, stats), tall = h == null || h >= sz.minH, over = sz.natW > w;
  return [form("whole", true, tall, tall ? `whole: the newest ${logShown(cfg, stats)} events` + (over ? `; its columns want about ${n0(sz.natW)} px, the rest scrolls sideways` : "")
    : `below ${n0(sz.minH)} px tall: no room for a row`, [], 0)];
}
function logSkeleton(f: string, cfg: PanelCfg, stats: Stats, w: number): Skeleton {
  const top = bodyTop(cfg), parts = frame(cfg, w), rows = Math.max(0, int(stats.rows, 0)), shown = logShown(cfg, stats), rh = logRow(cfg, stats);
  const fixed = !cfg.fit, panelH = fixed ? (cfg.tall ? PANEL_TALL : PANEL_H) : null;
  let y = top;
  if (!cfg.changes) { parts.push(part("header", "axis", box(0, y, w, HEAD_ROW_H), TEXT_SM, "muted")); y += HEAD_ROW_H; }
  const visible = !fixed ? shown : Math.max(0, Math.min(shown, Math.floor((panelH! - y - BODY_PAD) / rh)));
  for (let i = 0; i < visible; i++) parts.push(part(`row${i}`, "row", box(0, y + i * rh, w, rh), cfg.compact ? TEXT_SM : TEXT, "ink"));
  let end = y + shown * rh;
  if (rows > shown) { parts.push(part("pager", "text", box(0, end, w, LINE_SM), TEXT_SM, "muted", true)); end += LINE_SM + SP[1]; }
  const nat = LOG_NAT_CHARS * DOC_CHAR;
  return sk(f, w, fixed ? panelH! : end + BODY_PAD, parts, [], { rows: (shown - visible) + (rows - shown), overflowPx: nat > w + 1 ? r2(nat - w) : 0 });
}

// ---- C4 Bars
const besideOf = (cfg: PanelCfg) => Math.max(0, Math.trunc(cfg.beside || 0));
function barsSize(f: string, cfg: PanelCfg, stats: Stats): Size {
  const top = bodyTop(cfg), rows = Math.max(0, int(stats.rows, 0));
  const label = Math.min(BAR_LABEL_MAX, Math.max(1, int(stats.label_chars, 8) || 8) * TEXT_SM * CHAR), beside = f === "whole" ? besideOf(cfg) : 0;
  return { minW: 200, natW: r2(label + 240 + BAR_NUM_W * (1 + beside)), minH: r2(top + 2 * SP[1] + BAR_ROW + BODY_PAD), natH: r2(top + 2 * SP[1] + rows * BAR_ROW + BODY_PAD) };
}
function barsLadder(cfg: PanelCfg, stats: Stats, w: number, h: number | null): Form[] {
  const fit = fitOf(w, cfg), need = barsSize("whole", cfg, stats).natH, tall = h == null || h >= need;
  const keep = writesClick(cfg) ? ["click"] : [], b = besideOf(cfg);
  return [form("whole", true, fit === "whole" && tall, tall ? `whole from ${n0(NARROW)} px: a bar a row` + (b ? `, its ${b} numbers beside it` : "") : `below ${n0(need)} px tall: its bars do not fit`, keep, 0),
    form("narrow", true, fit !== "whole" && tall, `below ${n0(NARROW)} px: each bar its length alone` + (b ? `, its ${b} numbers a wider panel's` : ""), keep, 1)];
}
function barsSkeleton(f: string, cfg: PanelCfg, stats: Stats, w: number): Skeleton {
  const top = bodyTop(cfg), parts = frame(cfg, w), targets: Target[] = [], rows = Math.max(0, int(stats.rows, 0)), y = top + SP[1];
  for (let i = 0; i < rows; i++) parts.push(part(`row${i}`, "row", box(0, y + i * BAR_ROW, w, BAR_ROW), TEXT_SM, "ink"));
  if (writesClick(cfg) && rows) targets.push(target("click", "bar", box(0, y, w, BAR_ROW), rows, BAR_ROW));
  return sk(f, w, y + rows * BAR_ROW + SP[1] + BODY_PAD, parts, targets, { cols: f === "narrow" ? besideOf(cfg) : 0 });
}

// ---- C12 Decisions
function waitH(stats: Stats, w: number, i: number): number {
  const n = Math.max(1, int(stats.entries, 1) || 1), said = Math.max(0, int(stats.chars, 0)) / n;
  const lines = Math.max(1, Math.ceil((said * WAIT_CHAR) / Math.max(80, w - SP[4])));
  return (i === 0 ? SP[1] : WAIT_PAD + HAIR) + LINE_SM + SP[1] + LINE + SP[1] + lines * LINE_SM + SP[2] + WAIT_BUTTON + WAIT_PAD;
}
function decisionsSize(f: string, cfg: PanelCfg, stats: Stats, w?: number | null): Size {
  const top = bodyTop(cfg), n = Math.max(0, int(stats.entries, 0));
  if (f === "list") return { minW: 200, natW: 640, minH: r2(top + TARGET_FINE + BODY_PAD), natH: r2(top + n * TARGET_FINE + BODY_PAD) };
  const ww = w || 640;
  let body = 0;
  for (let i = 0; i < n; i++) body += waitH(stats, ww, i);
  if (!n) body = LINE;
  return { minW: 280, natW: 640, minH: r2(top + (n ? waitH(stats, ww, 0) : LINE) + BODY_PAD), natH: r2(top + body + BODY_PAD) };
}
function decisionsLadder(cfg: PanelCfg, stats: Stats, w: number, h: number | null): Form[] {
  const n = Math.max(0, int(stats.entries, 0)), need = decisionsSize("whole", cfg, stats, w).natH, tall = h == null || h >= need;
  return [form("whole", true, tall, tall ? `whole: ${n} decision${n !== 1 ? "s" : ""}, each answered in place` : `below ${n0(need)} px tall: its decisions do not fit`, ["click"], 0),
    form("list", false, !tall && (h == null || h >= decisionsSize("list", cfg, stats).minH), `a line a decision below ${n0(need)} px tall, each answered on its own page (proposed)`, ["click"], 1)];
}
function decisionsSkeleton(f: string, cfg: PanelCfg, stats: Stats, w: number): Skeleton {
  const top = bodyTop(cfg), parts = frame(cfg, w), targets: Target[] = [], n = Math.max(0, int(stats.entries, 0));
  if (f === "list") {
    for (let i = 0; i < n; i++) parts.push(part(`entry${i}`, "row", box(0, top + i * TARGET_FINE, w, TARGET_FINE), TEXT, "ink", true));
    if (n) targets.push(target("click", "entry", box(0, top, w, TARGET_FINE), n, TARGET_FINE));
    return sk(f, w, top + n * TARGET_FINE + BODY_PAD, parts, targets, { said: n });
  }
  let y = top;
  for (let i = 0; i < n; i++) {
    const eh = waitH(stats, w, i);
    parts.push(part(`entry${i}`, "row", box(0, y, w, eh), TEXT, "ink", "xwh"));
    targets.push(target("click", "answer", box(0, y + eh - WAIT_PAD - WAIT_BUTTON, 80, WAIT_BUTTON), 2, WAIT_BUTTON));
    y += eh;
  }
  if (!n) { parts.push(part("empty", "text", box(0, top, w, LINE), TEXT, "muted", true)); y += LINE; }
  return sk(f, w, y + BODY_PAD, parts, targets, {});
}

// ---- the contract
const LADDERS: Record<Kind, (cfg: PanelCfg, stats: Stats, w: number, h: number | null) => Form[]> = { table: tableLadder, stat: statLadder,
  "time-chart": tcLadder, spans: spansLadder, document: docLadder, diagram: diagramLadder, log: logLadder, bars: barsLadder, decisions: decisionsLadder };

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
    : kind === "time-chart" ? tcSize(f, cfg, stats, w) : kind === "document" ? docSize(f, cfg, stats, w)
    : kind === "diagram" ? diagramSize(f, cfg, stats, w) : kind === "log" ? logSize(f, cfg, stats)
    : kind === "bars" ? barsSize(f, cfg, stats) : kind === "decisions" ? decisionsSize(f, cfg, stats, w) : spansSize(f, cfg, stats);
}

export function skeleton(kind: Kind, f: string, cfg: PanelCfg, stats: Stats, w: number, h: number | null = null): Skeleton {
  return captioned(skeleton0(kind, f, cfg, stats, w, h), cfg, w);
}

function skeleton0(kind: Kind, f: string, cfg: PanelCfg, stats: Stats, w: number, h: number | null = null): Skeleton {
  return kind === "table" ? tableSkeleton(f, cfg, stats, w, h) : kind === "stat" ? statSkeleton(f, cfg, stats, w)
    : kind === "time-chart" ? tcSkeleton(f, cfg, stats, w) : kind === "document" ? docSkeleton(f, cfg, stats, w)
    : kind === "diagram" ? diagramSkeleton(f, cfg, stats, w) : kind === "log" ? logSkeleton(f, cfg, stats, w)
    : kind === "bars" ? barsSkeleton(f, cfg, stats, w) : kind === "decisions" ? decisionsSkeleton(f, cfg, stats, w) : spansSkeleton(f, cfg, stats, w);
}

/** The stylesheet's numbers the element predictor (lib/layout/elements/predict.ts) reads to place what a part holds. */
export const GEOMETRY = { TEXT, TEXT_SM, TEXT_XL, CANVAS_SM, LINE, LINE_SM, HEAD_ROW_H, ROW_H, ROW_SPARK, CELL_PAD_Y, CELL_PAD_R, CHAR,
  AXIS_LEFT, AXIS_RIGHT, RIGHT_END, RIGHT_PLAIN, PANE_TOP, PANE_FOOT, PANE_HEAD, XAXIS_H, LANE_H, LANE_GAP, BAR_ROW, BAR_LABEL_MAX,
  BAR_NUM_W, SP, DRAW_SIDES, DRAW_TOP, LETTER, NUM_ONE, NUM_MANY, SPARK_ROW_H } as const;
