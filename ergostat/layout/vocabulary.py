"""The vocabulary: each general component describes itself without drawing (the layout report's ARCHITECTURE.md §2).

For the Table (C1), Stat tiles (C2), Time chart (C3) and Spans (C5), three pure functions over a panel's description
(``cfg``: its title, note, behaviours and the options that change its geometry), what its answer looks like
(``stats``: rows, columns, series, panes, lanes, tiles, never its values) and the box it is given:

- ``ladder(kind, cfg, stats, w, h)``: its forms, whole first and the smallest last (a strip, a pick-list, a word in
  its readers' titles), each with whether it fits this box and the reason in words ("strip below 104 px: 3 lanes
  merge into one row of ticks"), whether it is built (drawn by the page today) or only proposed (a Bible addition to
  draft), and the gestures it keeps;
- ``size(kind, form, cfg, stats)``: the width and height that form needs (min, natural);
- ``skeleton(kind, form, cfg, stats, w, h)``: the boxes of its parts (title, value, marks, axis, rows, click
  targets), each with its font size and the token its text is drawn in, computed by arithmetic from the stylesheet's
  numbers below. A part whose horizontal extent depends on the width of words (a table's columns) is marked ``est``:
  its x and w are an estimate from characters, never compared to the page; everything else is held within 2 px of the
  drawn page (tests/test_react_layout_skeleton.py).

The built forms follow the page's own rules exactly (components/charts/panelSize.ts: whole from 420 px, narrow from
260, tiny below), so the skeleton describes what is drawn, not what should be. The proposed forms are chosen by
height as well as width and are drawn nowhere yet.

Boxes are ``[x, y, w, h]`` in CSS px from the panel's top left (its article, the hairline above it included).
Everything returned is plain JSON (dicts, lists, numbers, strings) so the page's copy (web/ui/src/lib/vocabulary)
can be held equal to this one."""

from __future__ import annotations

import math

# ---- the stylesheet's numbers (styles/style.css :root, panels.css, plots.css), in CSS px

TEXT, TEXT_SM, TEXT_XL = 14.0, 12.0, 22.0               # --text, --text-sm, --text-xl
CANVAS_SM, CANVAS, CANVAS_LG = 11.0, 12.0, 13.0         # --canvas-sm (ticks, span words), --canvas, --canvas-lg
LEADING = 1.35                                          # --leading
SP = {0: 2.0, 1: 4.0, 2: 8.0, 3: 12.0, 4: 16.0, 5: 24.0, 6: 32.0, 7: 48.0}
HAIR = 1.0
LINE = TEXT * LEADING                                   # 18.9: a line of body text
LINE_SM = TEXT_SM * LEADING                             # 16.2: a line of small text
# the panel as a figure on a textbook page (the owner, 2026-12-06: "less borders, less margins, less padding, no
# headers"; DESIGN.md §8.1 Page composition): no rule above it, no title row (its head is out of the flow, over its
# corner on hover), its caption under it (.panel-caption: padding-top --rhythm-half, its small lines)
RULE = 0.0                                              # .panel: no edge
HEAD = 0.0                                              # .panel-head: out of the flow
CAPTION_PAD = SP[1]                                     # .panel-caption: padding-top 4 (--rhythm-half)
PANEL_H = SP[7] * 6                                     # .panel --panel-h (288); a fit panel is as tall as it shows
PANEL_TALL = SP[7] * 9
BODY_PAD = SP[1]                                        # .panel-body: padding-bottom
GRID_GAP_ROW, GRID_GAP_COL = SP[3], SP[4]               # .panel-grid gap: 12 down, 16 across
CHAR = 0.5                                              # an average letter of system-ui, in em (an estimate: est parts)

# breakpoints of the panel's own width (components/charts/panelSize.ts, Design Bible §5.7)
TINY, NARROW, ROOMY = 260.0, 420.0, 560.0

# floors (the critic's hard rules; checked against their sources, see critic.py SOURCES)
TARGET_FINE, TARGET_COARSE = 24.0, 44.0                 # WCAG 2.2 SC 2.5.8 (verified); coarse: platform guidance (unverified)
HEER_KNEE = 24.0                                        # Heer, Kong & Agrawala 2009: error flat above 24 px (verified)

# C1 Table (style.css .general-table: padding 6 top and bottom, 16 right; a hairline under each row)
CELL_PAD_Y = SP[1] + SP[0]
CELL_PAD_R = SP[4]
ROW_H = CELL_PAD_Y + LINE + CELL_PAD_Y + HAIR           # a body row: 14 px text (31.9)
ROW_SPARK = CELL_PAD_Y + 22.0 + CELL_PAD_Y + HAIR       # a row with a sparkline cell (general.tsx Sparkline: 22 px) (35)
HEAD_ROW_H = CELL_PAD_Y + LINE_SM + CELL_PAD_Y + HAIR   # its heading row: th is 12 px (style.css th) (29.2)
NARROW_NOTE = SP[0] + LINE_SM                           # "N more columns when wider" (.table-narrow, margin-top 2)
KEY_COLUMNS = 3

# C2 Stat tiles (panels.css .panel-stats: auto-fit columns of at least 124.8 px, rows of at least 67.2)
TILE_MIN_W = SP[7] * 2.6
TILE_MIN_H = SP[7] * 1.4
TILE_GAP_ROW, TILE_GAP_COL = SP[2], SP[4]
NUM_ONE = TEXT_XL * 1.9 * 1.15                          # one tile's number (data-count=1), line-height 1.15
NUM_MANY = TEXT_XL * 1.15                               # several tiles' numbers
SPARK_CELL_H = 22.0                                     # general.tsx Sparkline: H = 22

# C3 Time chart (general.tsx TimeChartView, panels.css .tc-*)
AXIS_LEFT, AXIS_RIGHT = 104.0, 96.0                     # general.tsx AXIS (the shared gutter and margin)
RIGHT_PLAIN, RIGHT_END = 12.0, 128.0                    # its right margin: plain, or legend: end
PANE_H, PANE_XMR = 120.0, 112.0                         # a pane's svg (xmr limits: 112)
PANE_TOP, PANE_FOOT = 8.0, 4.0                          # the plot inside its svg: from 8 to H - 4
PANE_HEAD = LINE_SM + SP[0]                             # .tc-head: small, margin-bottom 2
PANE_GAP = SP[1]                                        # .tc-pane + .tc-pane: margin-top 4
XAXIS_H = 1.4 * TEXT_SM + SP[1]                         # .tc-xaxis: 1.4em + 4 (border-box)
LEGEND_TOP = SP[1]
SPARKS = 8                                              # a narrow chart's rows at most (then "and N more")
SPARK_ROW_H = 22.0                                      # .spark-row: its sparkline's height
SPARK_GAP = SP[0]
END_GAP = 12.0                                          # legend: end, a line's words apart

# C5 Spans (panels.css .general-spans)
LANE_H = 22.0                                           # --lane-h
LANE_GAP = SP[1]                                        # .spans-lane: margin-bottom 4
LETTER = 6.2                                            # general.tsx LETTER: a lane name's letter, for its gutter
SPAN_AXIS = LINE_SM + SP[2]                             # .item-timeline-axis: a small line, margin 8 under it (its 2
                                                        # above collapses into the last lane's 4)

# C8 Document (panels.css .general-fields: a grid of dt and dd, 4 down and 16 across; .general-fields-row: a wrapping
# row of "dt dd", 4 down and 24 across, its dt small; .page-head: crumbs, then the name in --text-xl; a log's tail and
# YAML in small monospace lines). Its text's width is an estimate from characters (est).
DOC_CHAR = TEXT * CHAR                                  # a letter of body text: 7 px (an estimate)
FIELD_GAP_Y, FIELD_GAP_X, ROW_GAP_X = SP[1], SP[4], SP[5]
# C8 fields arranged by shape (panels.css .fields-shape: parts 12 apart; the lede 17 px to 46em; prose to 60em; a grid
# pair at least 13rem, 24 across)
LEDE, PAIR_MIN = 17.0, 208.0
LEDE_MEASURE, PROSE_MEASURE, SHAPE_GAP = 46 * LEDE, 60 * TEXT, SP[3]
SHAPE_TABLE_W, SHAPE_MAX_W = 640.0, 1000.0                # a table of maps' width (an estimate); the widest it asks
HEAD_NAME = TEXT_XL * LEADING                           # .page-head-name: --text-xl
CRUMBS = LINE + SP[1]                                   # .page-crumbs: a line, 4 under it

# C9–C11 the drawings (components/diagram: DiagramCanvas shows the whole drawing in its box, always, the canvas grown to
# the drawing at the scale its width allows, at most GROW tall, then fitted to that height too). The drawing's own size
# is laid out in the browser and measured before the page is (drawnSize.ts: drawn_w, drawn_h, reduced_w, reduced_h);
# without that, an ESTIMATE from its layers and breadth or its parts.
DRAW_SIDES, DRAW_FOOT, DRAW_TOP = 40.0, 12.0, 12.0      # DiagramCanvas SIDES, STILL_FOOT (a figure: no zoom box); fitTop 12
DRAW_GROW = 900.0                                       # DiagramPanel GROW
DRAW_LABEL = CANVAS_SM                                  # a drawing's smallest words (11 px at full size)
LABEL_FLOOR = 10.0                                      # the critic's label floor (critic.py LABEL_FLOOR)
DRAW_MAX_W, DRAW_MAX_H = 3000.0, 1200.0                 # (the estimate's caps: see drawing_size_of)

# C7 Log (events.tsx EventsTable: a table, compact rows 4 above and below; style.css table.compact)
LOG_ROW = SP[1] + LINE + SP[1] + HAIR
LOG_ROW_FULL = ROW_H
LOG_CHANGES_ROW = LINE + LINE_SM + SP[2]                # an item's history row: its line and its changes' small line
LOG_NAT_CHARS = 84                                      # time, type, item and what it says: about 84 letters wide

# C4 Bars (plots.css .bars: small text, no padding: a row a small line; 4 above and below the table)
BAR_ROW = LINE_SM
BAR_LABEL_MAX = 16 * TEXT_SM                            # .bars th: max-width 16em
BAR_NUM_W = 4 * TEXT_SM                                 # .bars-n: 4em

# C12 Decisions (style.css .wait-card: 12 above and below, a hairline between; head small, title, why small, actions)
WAIT_PAD = SP[3]
WAIT_BUTTON = 28.0                                      # a button's height (an estimate: ui.tsx Button)
WAIT_CHAR = TEXT_SM * CHAR

KINDS = ("table", "stat", "time-chart", "spans", "document", "diagram", "log", "bars", "decisions")
ESTIMATED = ("document", "diagram", "log", "bars", "decisions")   # (described here, not yet held to the drawn page)


# ---- small helpers

def _r(x: float) -> float:
    """To a hundredth of a pixel, as the page's copy rounds (Math.round: half up)."""
    return math.floor(float(x) * 100 + 0.5) / 100


def _n(x: float) -> str:
    """A whole number of pixels in words, rounded as the page's copy rounds."""
    return str(int(math.floor(float(x) + 0.5)))


def _box(x, y, w, h) -> list:
    return [_r(x), _r(y), _r(max(0.0, w)), _r(max(0.0, h))]


def head_h(cfg: dict) -> float:
    """What the panel draws beside its rendering: no head now, and its caption's lines (its `says:` sentence) under it,
    counted here (the room it takes from the body) and placed at its foot by ``skeleton``."""
    n = int(cfg.get("note_lines", 0) or 0)
    return HEAD + (CAPTION_PAD + LINE_SM * n if n else 0.0)


def body_top(cfg: dict) -> float:
    return RULE + head_h(cfg)


def fit_of(w: float, cfg: dict | None = None) -> str:
    """The page's own fit by the panel's width (panelSize.ts fitOf): whole, narrow or tiny."""
    if (cfg or {}).get("adapt") is False:
        return "whole"
    return "tiny" if w < TINY else "narrow" if w < NARROW else "whole"


# the sizes a table is drawn the panel's whole width at (style.css): the YAML's l and full, and the page solver's spans
# as wide or wider (8, 9 and 12 of 12 columns)
FULL_TABLE = ("l", "full", "c8", "c9", "c12")

def _part(pid, role, box, font=None, fg="ink", est: bool | str = False, hue="none") -> dict:
    """A part: its role, its box, its text's size and token; ``est``: which of x, y, w, h are estimates from the
    width of words (True: x and w), never held to the page."""
    p = {"id": pid, "role": role, "box": box}
    if font is not None:
        p["font"] = _r(font)
        p["fg"] = fg
    if hue != "none":
        p["hue"] = hue
    if est:
        p["est"] = "xw" if est is True else est
    return p


def _target(gesture, what, box, count=1, pitch=None) -> dict:
    return {"gesture": gesture, "what": what, "box": box, "count": int(count),
            "pitch": _r(pitch if pitch is not None else box[3])}


def _frame(cfg: dict, w: float) -> list:
    """The frame's own parts: none above the rendering (no title); its caption is placed at its foot (``skeleton``)."""
    return []


def _captioned(sk: dict, cfg: dict, w: float) -> dict:
    """A skeleton with its caption at its foot: the rendering's parts up by the caption's height (counted in its top,
    head_h), the caption's lines under them."""
    n = int(cfg.get("note_lines", 0) or 0)
    if not n or not sk["box"][3]:
        return sk
    cap = head_h(cfg) - HEAD
    up = lambda b: _box(b[0], b[1] - cap, b[2], b[3])            # noqa: E731
    for p in sk["parts"]:
        p["box"] = up(p["box"])
    for t in sk["targets"]:
        t["box"] = up(t["box"])
    h = sk["box"][3]
    sk["parts"].append(_part("note", "text", _box(0, h - cap + CAPTION_PAD, w, LINE_SM * n), TEXT_SM, "muted", est=True))
    return sk


def _writes_click(cfg) -> bool:
    return bool((cfg.get("writes") or {}).get("click"))


def _writes_range(cfg) -> bool:
    return bool((cfg.get("writes") or {}).get("drag"))


def _form(fid, built, fits, reason, keeps, rank) -> dict:
    return {"id": fid, "built": built, "fits": bool(fits), "reason": reason, "keeps": keeps, "rank": rank}


# ---- C1 Table

def _table_cols(cfg: dict, stats: dict) -> list:
    cols = cfg.get("columns") or [{"name": f"c{i}", "chars": 8} for i in range(int(stats.get("columns", 1) or 1))]
    return [{"name": str(c.get("name")), "chars": max(1, int(c.get("chars", 8) or 8)), "key": bool(c.get("key")),
             "num": bool(c.get("num")), "format": str(c.get("format") or ""), "aside": c.get("title") == "",
             "unique": c.get("unique", True) is not False}
            for c in cols]


STATE_KEYS = ("state", "status", "health", "outcome")    # a column of a row's state word (general.tsx STATE_KEYS)


NAMING = ("name", "title")             # the columns that name a table's row (general.tsx keyColumns)
# a column of what a row's measure is held to (a goal's setpoint): kept beside the measure, which alone says no gap
# (general.tsx REFERENCE_KEYS; a phone's progress table drew "unsolved-held stuck 86" and never "<= 40")
REFERENCE_KEYS = ("setpoint", "keeps")


def _key_cols(cols: list) -> list:
    """panels/kinds/general.tsx keyColumns: the named keys, else the first, a link, its state and a measure, at most
    four, and what the measure is held to (REFERENCE_KEYS) beside it."""
    named = [c for c in cols if c["key"]]
    if named:
        return named
    shown = [c for c in cols if not c["aside"] or c["format"] == "link"]
    if not shown:
        return []
    # (the column that names the row, when it has one, else its first: the program page's parts table, narrow, drew
    # "kind" alone, "block" ten times, its names "when wider")
    # (a name that two rows share names neither: the scopes table's two "routed-ticket", a process and a lifecycle)
    first = next((c for c in shown if c["name"] in NAMING and c.get("unique", True)), shown[0])
    links = [c for c in shown if c is not first and c["format"] == "link"][:1]
    measure = next((c for c in shown if c is not first and c not in links and (c["num"] or c["format"] in
                    ("number", "bar", "sparkline", "duration", "ago"))), None)
    state = next((c for c in shown if c is not first and c["name"] in STATE_KEYS), None)     # (its rows' state word)
    ref = next((c for c in shown if c is not first and c["name"] in REFERENCE_KEYS), None) if measure else None
    keep = [first, *links, *([state] if state else []), *([measure] if measure else []), *([ref] if ref else [])]
    return [c for c in cols if any(c is k for k in keep)]


def _row_h(cols: list) -> float:
    return ROW_SPARK if any(c["format"] == "sparkline" for c in cols) else ROW_H


def _col_w(c: dict, last: bool) -> float:
    return c["chars"] * TEXT * CHAR + (0 if last else CELL_PAD_R)


def table_size(form: str, cfg: dict, stats: dict) -> dict:
    cols = _table_cols(cfg, stats)
    rows = int(stats.get("rows", 0) or 0)
    top = body_top(cfg)
    if form in ("tiny",):
        return {"minW": 0, "natW": TILE_MIN_W, "minH": top + TILE_MIN_H + BODY_PAD, "natH": top + TILE_MIN_H + BODY_PAD}
    if form == "title-word":
        return {"minW": 0, "natW": 0, "minH": 0, "natH": 0}
    if form == "pick-list":
        n = min(rows, 8)
        return {"minW": 120, "natW": 200, "minH": top + TARGET_FINE + BODY_PAD, "natH": top + n * TARGET_FINE + BODY_PAD}
    shown = cols if form == "whole" else _key_cols(cols)
    natw = sum(_col_w(c, i == len(shown) - 1) for i, c in enumerate(shown))
    rh = _row_h(shown)
    minh = top + HEAD_ROW_H + rh + BODY_PAD + (NARROW_NOTE if form == "narrow" and len(cols) > len(shown) else 0)
    nath = top + HEAD_ROW_H + rows * rh + BODY_PAD + (NARROW_NOTE if form == "narrow" and len(cols) > len(shown) else 0)
    return {"minW": _r(min(natw, 160)), "natW": _r(natw), "minH": _r(minh), "natH": _r(nath)}


def table_ladder(cfg: dict, stats: dict, w: float, h: float | None) -> list:
    cols = _table_cols(cfg, stats)
    rows = int(stats.get("rows", 0) or 0)
    fit = fit_of(w, cfg)
    writer = _writes_click(cfg)
    keep_click = ["click"] if writer else []
    whole_h = table_size("whole", cfg, stats)["minH"]
    out = []
    natw = table_size("whole", cfg, stats)["natW"]
    why_whole = (f"whole from {_n(NARROW)} px" + (f"; its {len(cols)} columns want about {_n(natw)} px, the rest scrolls"
                                                  if natw > w else ""))
    tall = h is None or h >= whole_h
    out.append(_form("whole", True, fit == "whole" and tall, why_whole if tall else
                     f"below {_n(whole_h)} px tall: no room for its heading and a row", keep_click, 0))
    k = len(_key_cols(cols))
    out.append(_form("narrow", True, fit == "narrow" and tall,
                     f"narrow below {_n(NARROW)} px: its {k} key columns" + (f", {len(cols) - k} more when wider"
                                                                              if len(cols) > k else ""), keep_click, 1))
    tiny_built = fit == "tiny" and rows > 1 and not cfg.get("repeat")
    out.append(_form("tiny", True, tiny_built and (h is None or h >= table_size("tiny", cfg, stats)["minH"]),
                     f"tiny below {_n(TINY)} px: its {rows} rows said as their count"
                     + ("; it loses the row's click, so a writer needs the pick-list instead" if writer else ""), [], 2))
    if writer:
        pick_h = table_size("pick-list", cfg, stats)["minH"]
        out.append(_form("pick-list", False, (fit == "tiny" or (h is not None and h < whole_h)) and (h is None or h >= pick_h),
                         f"pick-list below {_n(TINY)} px or {_n(whole_h)} px tall: its first column's values, a "
                         f"{_n(TARGET_FINE)} px row each, keeps the click (proposed)", ["click"], 3))
        out.append(_form("title-word", False, h is not None and h < table_size("pick-list", cfg, stats)["minH"],
                         f"a word in its readers' titles below {_n(table_size('pick-list', cfg, stats)['minH'])} px tall: "
                         "the value it sets said as \"× value\" in each reader's head (proposed)", ["click"], 4))
    return out


def table_skeleton(form: str, cfg: dict, stats: dict, w: float, h: float | None) -> dict:
    cols = _table_cols(cfg, stats)
    rows = int(stats.get("rows", 0) or 0)
    top = body_top(cfg)
    parts = _frame(cfg, w)
    targets, hidden = [], {}
    writer = _writes_click(cfg)
    fixed = not cfg.get("fit")
    panel_h = _panel_h(cfg) if fixed else None
    if h is not None and not fixed:
        panel_h = h
    if form == "tiny":
        parts.append(_part("value", "value", _box(0, top, w, NUM_ONE), TEXT_XL * 1.9, "ink"))
        parts.append(_part("label", "label", _box(0, top + NUM_ONE, w, LINE_SM), TEXT_SM, "ink-2"))
        hidden = {"rows": rows, "cols": len(cols)}
        return _sk(form, w, top + TILE_MIN_H + BODY_PAD if panel_h is None else panel_h, parts, targets, hidden)
    if form == "pick-list":
        n = rows
        room = int(((panel_h or 1e9) - top - BODY_PAD) // TARGET_FINE)
        shown = max(0, min(n, room))
        for i in range(shown):
            parts.append(_part(f"row{i}", "row", _box(0, top + i * TARGET_FINE, w, TARGET_FINE), TEXT, "ink"))
        if shown:
            targets.append(_target("click", "row", _box(0, top, w, TARGET_FINE), shown, TARGET_FINE))
        hidden = {"rows": n - shown, "cols": len(cols) - 1}
        return _sk(form, w, panel_h or top + shown * TARGET_FINE + BODY_PAD, parts, targets, hidden)
    if form == "title-word":
        return _sk(form, w, 0, [], [], {"rows": rows, "cols": len(cols)})
    if rows == 0:                                     # (no rows: its empty words, "Nothing to show.", in grey)
        parts.append(_part("empty", "text", _box(0, top, w, LINE), TEXT, "muted", est=True))
        return _sk(form, w, panel_h if fixed else top + LINE + BODY_PAD, parts, [], {})
    shown_cols = cols if form == "whole" else _key_cols(cols)
    full = cfg.get("size") in FULL_TABLE
    natw = sum(_col_w(c, i == len(shown_cols) - 1) for i, c in enumerate(shown_cols))
    tw = w if full else min(natw, w) if natw <= w else natw
    x = 0.0
    scale = tw / natw if full and natw else 1.0
    for i, c in enumerate(shown_cols):
        cw = _col_w(c, i == len(shown_cols) - 1) * (scale if full else 1.0)
        parts.append(_part(f"col:{c['name']}", "label", _box(x, top, cw, HEAD_ROW_H), TEXT_SM, "muted", est=True))
        x += cw
    parts.append(_part("header", "axis", _box(0, top, min(tw, w), HEAD_ROW_H), TEXT_SM, "muted", est=not full))
    y = top + HEAD_ROW_H
    rh = _row_h(shown_cols)
    if fixed:
        room = panel_h - y - BODY_PAD - (NARROW_NOTE if form == "narrow" and len(cols) > len(shown_cols) else 0)
        visible = max(0, min(rows, int(room // rh)))
    else:
        visible = rows
    for i in range(rows):
        if i >= visible and fixed:
            break
        parts.append(_part(f"row{i}", "row", _box(0, y + i * rh, min(tw, w), rh), TEXT, "ink", est=not full))
    if writer and visible:
        targets.append(_target("click", "row", _box(0, y, min(tw, w), rh), visible, rh))
    end = y + rows * rh
    if form == "narrow" and len(cols) > len(shown_cols):
        parts.append(_part("more", "text", _box(0, end + SP[0], w, LINE_SM), TEXT_SM, "muted", est=True))
        end += NARROW_NOTE
    hidden = {"rows": rows - visible if fixed else 0, "cols": len(cols) - len(shown_cols)}
    if tw > w + 1:
        hidden["overflowPx"] = _r(tw - w)
    return _sk(form, w, panel_h if fixed else end + BODY_PAD, parts, targets, hidden)


# ---- C2 Stat tiles

def _stat_grid(n: int, w: float) -> tuple[int, int, float]:
    per = max(1, int((w + TILE_GAP_COL) // (TILE_MIN_W + TILE_GAP_COL)))
    cols = max(1, min(per, n))
    rows = math.ceil(n / cols) if n else 0
    cw = (w - (cols - 1) * TILE_GAP_COL) / cols
    return cols, rows, cw


def _tile_h(cfg: dict, n: int, form: str) -> float:
    h = (NUM_ONE if n == 1 else NUM_MANY) + (LINE_SM if cfg.get("label", True) else 0) + (LINE_SM if cfg.get("of") else 0)
    if cfg.get("spark") and form == "whole":
        h += SP[1] + SPARK_CELL_H
    return max(TILE_MIN_H, h)


def stat_size(form: str, cfg: dict, stats: dict, w: float | None = None) -> dict:
    n = max(1, int(stats.get("tiles", 1) or 1))
    top = body_top(cfg)
    if form == "title-word":
        return {"minW": 0, "natW": 0, "minH": 0, "natH": 0}
    if form == "word":
        return {"minW": 120, "natW": _r(n * 90), "minH": _r(top + LINE + BODY_PAD), "natH": _r(top + LINE + BODY_PAD)}
    ww = w if w is not None else n * (TILE_MIN_W + TILE_GAP_COL)
    cols, rows, _ = _stat_grid(n, ww)
    th = _tile_h(cfg, n, form)
    nat = top + rows * th + (rows - 1) * TILE_GAP_ROW + BODY_PAD
    return {"minW": _r(TILE_MIN_W), "natW": _r(n * TILE_MIN_W + (n - 1) * TILE_GAP_COL), "minH": _r(top + th + BODY_PAD),
            "natH": _r(nat)}


def stat_ladder(cfg: dict, stats: dict, w: float, h: float | None) -> list:
    n = max(1, int(stats.get("tiles", 1) or 1))
    fit = fit_of(w, cfg)
    need = stat_size("whole", cfg, stats, w)["natH"]
    tall = h is None or h >= need
    out = [_form("whole", True, fit != "tiny" and tall, f"whole from {_n(TINY)} px: {n} tile{'s' if n != 1 else ''}, "
                 f"{_stat_grid(n, w)[0]} a row" if tall else f"below {_n(need)} px tall: its tiles' rows do not fit", [], 0)]
    out.append(_form("tiny", True, fit == "tiny" and tall,
                     f"tiny below {_n(TINY)} px: each tile its number and words, no sparkline" if cfg.get("spark")
                     else f"tiny below {_n(TINY)} px: as whole (it has no sparkline to drop)", [], 1))
    out.append(_form("word", False, h is not None and stat_size("word", cfg, stats)["minH"] <= h < need,
                     f"one line below {_n(need)} px tall: \"{n} values: a 4, b 5 ...\" said in a line of text (proposed)",
                     [], 2))
    return out


def stat_skeleton(form: str, cfg: dict, stats: dict, w: float, h: float | None) -> dict:
    n = max(1, int(stats.get("tiles", 1) or 1))
    top = body_top(cfg)
    parts = _frame(cfg, w)
    targets = []
    if form == "word":
        parts.append(_part("line", "text", _box(0, top, w, LINE), TEXT, "ink", est=True))
        return _sk(form, w, top + LINE + BODY_PAD, parts, [], {"tiles": 0})
    cols, rows, cw = _stat_grid(n, w)
    th = _tile_h(cfg, n, form)
    num = NUM_ONE if n == 1 else NUM_MANY
    for i in range(n):
        r, c = divmod(i, cols)
        x, y = c * (cw + TILE_GAP_COL), top + r * (th + TILE_GAP_ROW)
        parts.append(_part(f"tile{i}", "value", _box(x, y, cw, th)))
        parts.append(_part(f"num{i}", "number", _box(x, y, cw, num), TEXT_XL * (1.9 if n == 1 else 1.0), "ink"))
        yy = y + num
        if cfg.get("label", True):
            parts.append(_part(f"label{i}", "label", _box(x, yy, cw, LINE_SM), TEXT_SM, "ink-2"))
            yy += LINE_SM
        if cfg.get("of"):
            parts.append(_part(f"of{i}", "text", _box(x, yy, cw, LINE_SM), TEXT_SM, "muted"))
            yy += LINE_SM
        if cfg.get("spark") and form == "whole":
            parts.append(_part(f"spark{i}", "marks", _box(x, yy + SP[1], 120, SPARK_CELL_H)))
    if _writes_click(cfg):
        targets.append(_target("click", "tile", _box(0, top, cw, th), n, th))
    end = top + rows * th + (rows - 1) * TILE_GAP_ROW + BODY_PAD
    return _sk(form, w, end, parts, targets, {})


# ---- C3 Time chart

def _panes(cfg: dict, stats: dict) -> int:
    if cfg.get("mode") == "response":
        return 3
    return max(1, int(stats.get("panes", 1) or 1))


def _pane_heights(cfg: dict, stats: dict) -> list:
    if cfg.get("mode") == "response":
        return [96.0, 64.0, 52.0]
    return [PANE_XMR if cfg.get("limits") == "xmr" else PANE_H] * _panes(cfg, stats)


def _legend_lines(cfg: dict, stats: dict, w: float) -> int:
    s = int(stats.get("series", 1) or 1)
    leg = cfg.get("legend")
    if cfg.get("mode") == "response" or leg in ("end", "none") or not (s > 1 or (leg == "below" and s == 1)):
        return 0
    per = 22 + 4 + 12 * TEXT_SM * CHAR + 4 * TEXT_SM * CHAR + SP[3]      # a key: its swatch, a name, a value (est)
    room = max(1.0, w - 88)
    return max(1, math.ceil(s * per / room))


def tc_size(form: str, cfg: dict, stats: dict, w: float | None = None) -> dict:
    top = body_top(cfg)
    s = max(1, int(stats.get("series", 1) or 1))
    if form == "whole":
        hs = _pane_heights(cfg, stats)
        heads = 0 if cfg.get("mode") == "response" else PANE_HEAD * len(hs)
        body = sum(hs) + heads + PANE_GAP * (len(hs) - 1) + XAXIS_H
        leg = _legend_lines(cfg, stats, w or 800) * LINE_SM + (LEGEND_TOP if _legend_lines(cfg, stats, w or 800) else 0)
        said = int(stats.get("said", 0) or 0)
        leg += said * LINE_SM + (LEGEND_TOP if said else 0)
        one = (hs[0] + (0 if cfg.get("mode") == "response" else PANE_HEAD) + XAXIS_H)
        return {"minW": _r(AXIS_LEFT + 120), "natW": 720, "minH": _r(top + one + BODY_PAD), "natH": _r(top + body + leg + BODY_PAD)}
    if form == "sparks":
        k = min(s, SPARKS)
        more = LINE_SM if s > SPARKS else 0
        return {"minW": 160, "natW": 400, "minH": _r(top + SPARK_ROW_H + BODY_PAD),
                "natH": _r(top + k * SPARK_ROW_H + (k - 1) * SPARK_GAP + more + BODY_PAD)}
    if form == "strip":
        return {"minW": 160, "natW": 720, "minH": _r(top + TARGET_FINE + XAXIS_H + BODY_PAD),
                "natH": _r(top + TARGET_FINE + XAXIS_H + BODY_PAD)}
    if form == "word":
        return {"minW": 100, "natW": 220, "minH": _r(top + LINE + BODY_PAD), "natH": _r(top + LINE + BODY_PAD)}
    return {"minW": 0, "natW": 0, "minH": 0, "natH": 0}


def tc_ladder(cfg: dict, stats: dict, w: float, h: float | None) -> list:
    fit = fit_of(w, cfg)
    s = max(1, int(stats.get("series", 1) or 1))
    rng = _writes_range(cfg)
    whole = tc_size("whole", cfg, stats, w)
    sparks = tc_size("sparks", cfg, stats, w)
    strip = tc_size("strip", cfg, stats, w)
    out = []
    tall = h is None or h >= whole["minH"]
    out.append(_form("whole", True, fit == "whole" and tall,
                     f"whole from {_n(NARROW)} px: {len(_pane_heights(cfg, stats))} pane(s) of "
                     f"{_n(_pane_heights(cfg, stats)[0] - PANE_TOP - PANE_FOOT)} px plot, above Heer's {_n(HEER_KNEE)} px knee"
                     if tall else f"below {_n(whole['minH'])} px tall: no room for one pane and its axis",
                     ["drag"] if rng else [], 0))
    stall = h is None or h >= sparks["minH"]
    out.append(_form("sparks", True, fit != "whole" and stall,
                     f"a sparkline a series below {_n(NARROW)} px: {min(s, SPARKS)} rows of {_n(SPARK_ROW_H)} px, no axes"
                     + (f", {s - SPARKS} more when wider" if s > SPARKS else "")
                     + (f"; {_n(SPARK_ROW_H)} px is under Heer's {_n(HEER_KNEE)} px knee, so values are read from the "
                        "number beside it" if SPARK_ROW_H < HEER_KNEE else "")
                     + ("; it loses the drag that sets the window" if rng else ""), [], 1))
    if rng:
        out.append(_form("strip", False, h is not None and h < whole["minH"] and h >= strip["minH"],
                         f"strip below {_n(whole['minH'])} px tall: the panes merge into one {_n(TARGET_FINE)} px band "
                         "of the window, no values, the drag kept (proposed)", ["drag"], 2))
    out.append(_form("word", False, h is not None and tc_size("word", cfg, stats)["minH"] <= h < min(
        sparks["minH"], strip["minH"] if rng else 1e9),
                     f"one line below {_n(sparks['minH'])} px tall: its last value, unit and trend word (proposed)", [], 3))
    return out


def tc_skeleton(form: str, cfg: dict, stats: dict, w: float, h: float | None) -> dict:
    top = body_top(cfg)
    parts = _frame(cfg, w)
    targets = []
    s = max(1, int(stats.get("series", 1) or 1))
    if form == "sparks":
        k = min(s, SPARKS)
        sw = max(48.0, min(220.0, w - 170))
        for i in range(k):
            y = top + i * (SPARK_ROW_H + SPARK_GAP)
            parts.append(_part(f"spark{i}", "row", _box(0, y, w, SPARK_ROW_H), TEXT_SM, "ink-2"))
            parts.append(_part(f"sparkline{i}", "marks", _box(0, y, sw, SPARK_ROW_H), est=True))
        end = top + k * SPARK_ROW_H + (k - 1) * SPARK_GAP
        if s > SPARKS:
            parts.append(_part("more", "text", _box(0, end, w, LINE_SM), TEXT_SM, "muted", est=True))
            end += LINE_SM
        return _sk(form, w, end + BODY_PAD, parts, [], {"series": max(0, s - SPARKS), "axes": 1})
    if form == "strip":
        parts.append(_part("band", "marks", _box(AXIS_LEFT, top, w - AXIS_LEFT - RIGHT_PLAIN, TARGET_FINE)))
        parts.append(_part("xaxis", "axis", _box(AXIS_LEFT, top + TARGET_FINE, w - AXIS_LEFT - RIGHT_PLAIN, XAXIS_H),
                           TEXT_SM, "muted"))
        targets.append(_target("drag", "range", _box(AXIS_LEFT, top, w - AXIS_LEFT - RIGHT_PLAIN, TARGET_FINE)))
        return _sk(form, w, top + TARGET_FINE + XAXIS_H + BODY_PAD, parts, targets, {"series": s, "values": 1})
    if form == "word":
        parts.append(_part("line", "text", _box(0, top, w, LINE), TEXT, "ink", est=True))
        return _sk(form, w, top + LINE + BODY_PAD, parts, [], {"series": s - 1, "values": 1})
    right = AXIS_RIGHT if cfg.get("shared") else RIGHT_END if cfg.get("legend") == "end" else RIGHT_PLAIN
    plot_w = max(40.0, w - AXIS_LEFT - right)
    y = top
    response = cfg.get("mode") == "response"
    for i, ph in enumerate(_pane_heights(cfg, stats)):
        if i:
            y += PANE_GAP
        if not response:
            parts.append(_part(f"pane{i}:head", "label", _box(88, y, w - 88, LINE_SM), TEXT_SM, "muted", est=True))
            y += PANE_HEAD
        parts.append(_part(f"pane{i}", "marks", _box(0, y, w, ph)))
        parts.append(_part(f"pane{i}:plot", "marks", _box(AXIS_LEFT, y + PANE_TOP, plot_w, ph - PANE_TOP - PANE_FOOT)))
        parts.append(_part(f"pane{i}:ticks", "tick", _box(0, y + PANE_TOP, AXIS_LEFT, ph - PANE_TOP - PANE_FOOT),
                           CANVAS_SM, "muted", est=True))
        if cfg.get("legend") == "end":
            parts.append(_part(f"pane{i}:ends", "label", _box(AXIS_LEFT + plot_w, y + PANE_TOP, right, ph - PANE_TOP),
                               CANVAS_SM, "ink", est=True))
            if _writes_click(cfg):
                targets.append(_target("click", "series", _box(AXIS_LEFT + plot_w, y + PANE_TOP, right, END_GAP),
                                       min(s, int((ph - PANE_TOP - PANE_FOOT - 8) // END_GAP) + 1), END_GAP))
        y += ph
    first = top + (0 if response else PANE_HEAD)
    if _writes_range(cfg):
        targets.append(_target("drag", "range", _box(AXIS_LEFT, first, plot_w, y - first)))
    parts.append(_part("xaxis", "axis", _box(AXIS_LEFT, y, plot_w, XAXIS_H), TEXT_SM, "muted"))
    y += XAXIS_H
    lines = _legend_lines(cfg, stats, w)
    if lines:
        parts.append(_part("legend", "legend", _box(88, y + LEGEND_TOP, w - 88, lines * LINE_SM), TEXT_SM, "ink",
                           est=True))
        if _writes_click(cfg):
            targets.append(_target("click", "series", _box(88, y + LEGEND_TOP, 80, LINE_SM), s, LINE_SM))
        y += LEGEND_TOP + lines * LINE_SM
    said = int(stats.get("said", 0) or 0)            # lines said under it (a series off the scale, a pane unread)
    if said:
        parts.append(_part("said", "text", _box(88, y + LEGEND_TOP, w - 88, said * LINE_SM), TEXT_SM, "ink-2", est=True))
        y += LEGEND_TOP + said * LINE_SM
    return _sk(form, w, y + BODY_PAD, parts, targets, {})


# ---- C5 Spans

def _gutter(cfg: dict, stats: dict, w: float) -> float:
    if cfg.get("shared"):
        return AXIS_LEFT
    if not cfg.get("lane"):
        return 0.0
    chars = int(stats.get("lane_chars", 8) or 8)
    return float(math.floor(max(AXIS_LEFT, min(w / 3, chars * LETTER + 12)) + 0.5))    # (the page's Math.round)


def spans_size(form: str, cfg: dict, stats: dict, w: float | None = None) -> dict:
    top = body_top(cfg)
    lanes = max(1, int(stats.get("lanes", 1) or 1)) if cfg.get("lane") else 1
    spent = 0.0 if cfg.get("lane") else int(stats.get("labels", 0) or 0) * (LINE_SM + HAIR)
    if form == "whole":
        return {"minW": 280, "natW": 720, "minH": _r(top + 2 * (LANE_H + LANE_GAP) + SPAN_AXIS + BODY_PAD),
                "natH": _r(top + lanes * (LANE_H + LANE_GAP) + SPAN_AXIS + spent + BODY_PAD)}
    if form == "strip":
        return {"minW": 200, "natW": 720, "minH": _r(top + LANE_H + LANE_GAP + SPAN_AXIS + BODY_PAD),
                "natH": _r(top + LANE_H + LANE_GAP + SPAN_AXIS + BODY_PAD)}
    return {"minW": 0, "natW": 0, "minH": 0, "natH": 0}


def spans_ladder(cfg: dict, stats: dict, w: float, h: float | None) -> list:
    lanes = max(1, int(stats.get("lanes", 1) or 1)) if cfg.get("lane") else 1
    whole = spans_size("whole", cfg, stats, w)
    strip = spans_size("strip", cfg, stats, w)
    rng, click = _writes_range(cfg), _writes_click(cfg)
    lane_ok = LANE_H >= TARGET_FINE
    keeps = (["drag"] if rng else []) + (["click"] if click and lane_ok else [])
    tall = h is None or h >= whole["natH"] or lanes == 1
    out = [_form("whole", True, tall,
                 f"whole: {lanes} lane{'s' if lanes != 1 else ''} of {_n(LANE_H)} px"
                 + (f"; a lane is under the {_n(TARGET_FINE)} px target floor, so a span's click is too small"
                    if click and not lane_ok else "")
                 if tall else f"below {_n(whole['natH'])} px tall: its {lanes} lanes do not fit", keeps, 0)]
    if lanes > 1:
        # (built: the spans component draws its strip when its panel is given a short height, design round 3)
        out.append(_form("strip", True, not tall and (h is None or h >= strip["minH"]),
                         f"strip below {_n(whole['natH'])} px: {lanes} lanes merge into one row of ticks"
                         + (", the drag kept" if rng else "") + (", the lane's click lost" if click else ""),
                         ["drag"] if rng else [], 1))
    if rng:
        out.append(_form("title-word", False, h is not None and h < strip["minH"],
                         f"below {_n(strip['minH'])} px tall: the window it sets said as \"from–to\" in its readers' "
                         "titles (proposed)", ["drag"], 2))
    return out


def spans_skeleton(form: str, cfg: dict, stats: dict, w: float, h: float | None) -> dict:
    top = body_top(cfg)
    parts = _frame(cfg, w)
    targets = []
    lanes = max(1, int(stats.get("lanes", 1) or 1)) if cfg.get("lane") else 1
    fixed = not cfg.get("fit")
    if form == "title-word":
        return _sk(form, w, 0, [], [], {"lanes": lanes})
    n = 1 if form == "strip" else lanes
    g = _gutter(cfg, stats, w) if form == "whole" else (AXIS_LEFT if cfg.get("shared") else 0.0)
    right = AXIS_RIGHT if cfg.get("shared") else 0.0
    bw = max(40.0, w - g - right)
    y = top
    for i in range(n):
        if g:
            parts.append(_part(f"lane{i}:name", "label", _box(0, y, g, LANE_H), TEXT_SM, "ink"))
        parts.append(_part(f"lane{i}", "row" if n > 1 else "marks", _box(g, y, bw, LANE_H), CANVAS_SM, "ink"))
        y += LANE_H + LANE_GAP
    if _writes_click(cfg) and form == "whole":
        targets.append(_target("click", "span", _box(g, top + SP[0], bw, LANE_H - 2 * SP[0]), n, LANE_H + LANE_GAP))
    if _writes_range(cfg):
        targets.append(_target("drag", "range", _box(g, top, bw, n * (LANE_H + LANE_GAP) - LANE_GAP)))
    # (its four times wrap when the band is narrower than their words: its height then an estimate)
    wraps = (23 + 3 * 8) * LETTER + 3 * SP[2] > bw          # (the first a whole stamp, 2025-12-05 19:00:00 PST)
    parts.append(_part("axis", "axis", _box(g, y, bw, LINE_SM), TEXT_SM, "muted", est="xwh" if wraps else "xw"))
    y += SPAN_AXIS
    labels = int(stats.get("labels", 0) or 0)
    if not cfg.get("lane") and labels:
        parts.append(_part("spent", "row", _box(0, y, w, labels * (LINE_SM + HAIR)), TEXT_SM, "ink",
                           est="xywh" if wraps else "xw"))
        y += labels * (LINE_SM + HAIR)
    hidden = {"lanes": lanes - n} if n < lanes else {}
    return _sk(form, w, (PANEL_H if fixed else y + BODY_PAD), parts, targets, hidden)


# ---- C8 Document

def _doc_body(cfg: dict, stats: dict, w: float) -> tuple[float, list]:
    """Its body's height and its lines (each: id, role, height, font, fg): fields, a row of fields (a page's head),
    text (markdown) or code (a log's tail, YAML)."""
    fmt = cfg.get("format") or "text"
    n = max(0, int(stats.get("fields", 0) or 0))
    chars = max(0, int(stats.get("chars", 0) or 0))
    lines: list = []
    if cfg.get("head"):
        lines.append(("crumbs", "text", CRUMBS, TEXT, "muted"))
        lines.append(("name", "value", HEAD_NAME, TEXT_XL, "ink"))
    if fmt == "fields" and n:
        dt = max(1, int(stats.get("label_chars", 8) or 8)) * DOC_CHAR
        dd = max(40.0, w - dt - FIELD_GAP_X)
        each = max(1, math.ceil((chars / n) * DOC_CHAR / dd))
        for i in range(n):
            lines.append((f"field{i}", "value", each * LINE + (FIELD_GAP_Y if i else 0), TEXT, "ink"))
    elif fmt == "shape":
        # (arranged by its values' shapes, lib/fieldShape.ts: the lede larger, the prose to a measure, the tables' rows,
        #  the grid's pairs four across at most, the sections' labels and the folded line, each a part SHAPE_GAP apart)
        g = lambda k: max(0, int(stats.get(k, 0) or 0))
        lede, rows, pairs, heads = g("lede"), g("rows"), g("pairs"), g("heads")

        start = len(lines)

        def add(id_, role, h, font, fg):
            lines.append((id_, role, h + (SHAPE_GAP if len(lines) > start else 0), font, fg))
        if lede:
            add("lede", "value", math.ceil(lede * LEDE * CHAR / max(40.0, min(w, LEDE_MEASURE))) * LEDE * LEADING,
                LEDE, "ink")
        if chars:
            add("prose", "text", math.ceil(chars * DOC_CHAR / max(40.0, min(w, PROSE_MEASURE))) * LINE, TEXT, "ink")
        if rows:
            add("table", "value", rows * LOG_ROW, TEXT, "ink")
        if pairs:
            per = max(1, min(4, int((w + SP[5]) // (PAIR_MIN + SP[5]))))
            k = math.ceil(pairs / per)
            add("grid", "value", k * LINE + (k - 1) * SP[1], TEXT, "ink")
        for i in range(heads):
            add(f"head{i}", "text", LINE_SM + SP[0], TEXT_SM, "muted")
    elif fmt == "row" and n:
        one = max(1, int(stats.get("label_chars", 8) or 8)) * TEXT_SM * CHAR + SP[2] + (chars / n) * DOC_CHAR
        per = max(1, int((w + ROW_GAP_X) // (one + ROW_GAP_X)))
        for i in range(math.ceil(n / per)):
            lines.append((f"fields{i}", "value", LINE + (SP[1] if i else 0), TEXT, "ink"))
    elif fmt == "code":
        k = max(1, int(stats.get("lines", 1) or 1))
        if cfg.get("lines"):
            k = min(k, int(cfg["lines"]))
        lines.append(("code", "text", k * LINE_SM, TEXT_SM, "ink"))
    else:
        k = max(1, math.ceil(chars * DOC_CHAR / max(40.0, w)))
        if cfg.get("lines"):
            k = min(k, int(cfg["lines"]))
        lines.append(("text", "text", k * LINE, TEXT, "ink"))
    return sum(x[2] for x in lines), lines


def document_size(form: str, cfg: dict, stats: dict, w: float | None = None) -> dict:
    top = body_top(cfg)
    if form == "lead":
        return {"minW": 160.0, "natW": 480.0, "minH": _r(top + LINE + BODY_PAD), "natH": _r(top + LINE + BODY_PAD)}
    body, _ = _doc_body(cfg, stats, w or 640.0)
    nat = max(1, int(stats.get("chars", 0) or 0)) * DOC_CHAR
    if cfg.get("format") == "shape":
        # (arranged: as wide as its lede and prose to their measures, its grid four pairs across, its tables; at least
        #  two pairs across, so its grid is never a column of one)
        g = lambda k: max(0, int(stats.get(k, 0) or 0))
        pairs = min(4, g("pairs"))
        natw = max(min(PROSE_MEASURE, 40 + nat if g("chars") else 0), min(LEDE_MEASURE, g("lede") * LEDE * CHAR),
                   pairs * (PAIR_MIN + SP[5]) - SP[5] if pairs else 0, SHAPE_TABLE_W if g("rows") else 0, 160.0)
        natw = min(SHAPE_MAX_W, natw)
        return {"minW": _r(min(natw, 2 * PAIR_MIN + SP[5])), "natW": _r(natw), "minH": _r(top + min(body, LINE) + BODY_PAD),
                "natH": _r(top + body + BODY_PAD)}
    return {"minW": 160.0, "natW": _r(min(760.0, 40 + nat)), "minH": _r(top + min(body, LINE) + BODY_PAD),
            "natH": _r(top + body + BODY_PAD)}


def document_ladder(cfg: dict, stats: dict, w: float, h: float | None) -> list:
    need = document_size("whole", cfg, stats, w)["natH"]
    tall = h is None or h >= need
    k = len(_doc_body(cfg, stats, w)[1])
    return [_form("whole", True, tall, f"whole: its {k} line{'s' if k != 1 else ''} wrapped to {_n(w)} px, as tall as "
                  f"it says ({_n(need)} px)" if tall else f"below {_n(need)} px tall: what it says does not fit", [], 0),
            _form("lead", False, not tall and (h is None or h >= document_size("lead", cfg, stats)["minH"]),
                  f"its first line below {_n(need)} px tall, the rest one gesture away (proposed)", [], 1)]


def document_skeleton(form: str, cfg: dict, stats: dict, w: float, h: float | None) -> dict:
    top, parts = body_top(cfg), _frame(cfg, w)
    if form == "lead":
        parts.append(_part("lead", "text", _box(0, top, w, LINE), TEXT, "ink", est=True))
        _, lines = _doc_body(cfg, stats, w)
        return _sk(form, w, top + LINE + BODY_PAD, parts, [], {"lines": max(0, len(lines) - 1)})
    body, lines = _doc_body(cfg, stats, w)
    y = top
    for lid, role, lh, font, fg in lines:
        parts.append(_part(lid, role, _box(0, y, w, lh), font, fg, est="xwh"))
        y += lh
    return _sk(form, w, top + body + BODY_PAD, parts, [], {})


# ---- C9–C11 the drawings

def drawing_size_of(stats: dict, w: float | None = None) -> tuple[float, float]:
    """The drawing's own width and height at full size, as a panel ``w`` wide draws it (reduced below ROOMY): measured
    when the page laid it out before solving (drawn_w ... reduced_h), else an ESTIMATE from its layers (its longest
    path) and breadth, or its count of parts, fitted to the drawings measured on the Story 1 pages (2026-12-06: about
    130 px a layer; 2026-12-07: 80 px a row of breadth over 40, not 100: the fixture's two-row drawing measured 184 px
    tall where 260 was estimated, 76 px over, past the component's tolerance)."""
    n = max(0, int(stats.get("nodes", 0) or 0))
    small = w is not None and w < ROOMY
    mw = (stats.get("reduced_w") or stats.get("drawn_w")) if small else stats.get("drawn_w")
    mh = (stats.get("reduced_h") or stats.get("drawn_h")) if small else stats.get("drawn_h")
    if mw and mh and mw > 0 and mh > 0:
        return _r(mw), _r(mh)
    if not n:
        return 0.0, 0.0
    layers, breadth = int(stats.get("layers", 0) or 0), int(stats.get("breadth", 0) or 0)
    if layers > 0 and breadth > 0:
        return min(DRAW_MAX_W, 100.0 + 130.0 * layers), min(DRAW_MAX_H, 40.0 + 80.0 * breadth)
    cols = math.ceil(math.sqrt(n))
    return min(DRAW_MAX_W, 260.0 + 180.0 * cols), min(DRAW_MAX_H, 30.0 + 150.0 * math.ceil(n / cols))


def _drawing_scale(stats: dict, w: float) -> float:
    """The scale it is drawn at in a panel ``w`` wide: the whole of it in its box, never above full size."""
    nat_w, nat_h = drawing_size_of(stats, w)
    if not nat_w:
        return 1.0
    return max(0.0, min(1.0, (w - DRAW_SIDES) / nat_w, (DRAW_GROW - DRAW_TOP - DRAW_FOOT) / max(1.0, nat_h)))


def _drawing_canvas(nat_h: float, k: float) -> float:
    return min(DRAW_GROW, max(DRAW_TOP + DRAW_FOOT + 48, nat_h * k + DRAW_TOP + DRAW_FOOT))


def diagram_size(form: str, cfg: dict, stats: dict, w: float | None = None) -> dict:
    top = body_top(cfg)
    nat_w, nat_h = drawing_size_of(stats, w)
    k = _drawing_scale(stats, w or nat_w + DRAW_SIDES)
    legible = nat_w * (LABEL_FLOOR / DRAW_LABEL) + DRAW_SIDES      # (the least width that draws it whole and legible)
    return {"minW": _r(legible if nat_w else 300.0), "natW": _r(nat_w + DRAW_SIDES),
            "minH": _r(top + DRAW_TOP + DRAW_FOOT + 48 + BODY_PAD), "natH": _r(top + _drawing_canvas(nat_h, k) + BODY_PAD)}


def diagram_ladder(cfg: dict, stats: dict, w: float, h: float | None) -> list:
    k = _drawing_scale(stats, w)
    nat_w, nat_h = drawing_size_of(stats, w)
    n = int(stats.get("nodes", 0) or 0)
    legible = LABEL_FLOOR / DRAW_LABEL
    small = f"{math.floor(DRAW_LABEL * k * 10 + 0.5) / 10:.1f}"
    sized = "measured" if stats.get("drawn_w") else "estimated"
    wires = "" if w >= ROOMY else f"; below {_n(ROOMY)} px it is drawn reduced: no names or values on its wires"
    # (never a form that cuts it: the canvas always shows the whole drawing, so a narrow box costs its words' size, and
    # under the floor it is legal only where nothing wider can be had: the page's full width)
    return [
        _form("whole", True, k >= 1.0, f"whole: its {n} parts {_n(nat_w)} x {_n(nat_h)} px ({sized}), at full size" + wires,
              [], 0),
        _form("fit", True, legible <= k < 1.0, f"fitted whole into its box at {_n(k * 100)}%: its smallest words {small} px, "
              f"over the {_n(LABEL_FLOOR)} px floor" + wires, [], 1),
        {**_form("small", True, k < legible, f"fitted whole into its box at {_n(k * 100)}%: its smallest words {small} px, "
                 f"under the {_n(LABEL_FLOOR)} px floor (it wants {_n(nat_w * legible + DRAW_SIDES)} px)" + wires, [], 2),
         "legible": False},
    ]


def diagram_skeleton(form: str, cfg: dict, stats: dict, w: float, h: float | None) -> dict:
    top, parts = body_top(cfg), _frame(cfg, w)
    nat_w, nat_h = drawing_size_of(stats, w)
    k = _drawing_scale(stats, w)
    canvas = _drawing_canvas(nat_h, k)
    dw, dh = nat_w * k, nat_h * k
    x = DRAW_SIDES / 2 + max(0.0, (w - DRAW_SIDES - dw) / 2)
    y = top + DRAW_TOP + max(0.0, (canvas - DRAW_TOP - DRAW_FOOT - dh) / 2)
    parts.append(_part("drawing", "marks", _box(x, y, dw, dh), est="xywh"))
    parts.append(_part("words", "label", _box(x, y, dw, dh), DRAW_LABEL * k, "ink", est="xywh"))
    small = 1 if nat_w and k < LABEL_FLOOR / DRAW_LABEL else 0
    return _sk(form, w, top + canvas + BODY_PAD, parts, [], {"small": small, "wires": 1 if w < ROOMY else 0})


# ---- C7 Log

def _log_row(cfg: dict, stats: dict | None = None) -> float:
    """An event's row; an item's history entry (changes) is its line, its raw event's small line and a small line each
    field it changed (itemParts.tsx ItemHistory: ``change_lines``, the changes its events made, said once a row on
    average: the open fault's three events changed 2, 1 and 9 fields, drawn 336 px where one line each said 129)."""
    if not cfg.get("changes"):
        return LOG_ROW if cfg.get("compact") else LOG_ROW_FULL
    rows = max(1, int((stats or {}).get("rows", 0) or 0))
    return LOG_CHANGES_ROW + LINE_SM * max(0.0, float((stats or {}).get("change_lines", 0) or 0)) / rows


def _log_shown(cfg: dict, stats: dict) -> int:
    """The events a log draws: a page of them when it is given one (draw.page), else every event its answer holds
    (general.tsx LogBody: no page, no pager; a query's `first 200` drew 200 rows, 5,648 px, where 50 were assumed)."""
    rows = max(0, int(stats.get("rows", 0) or 0))
    return min(rows, int(cfg["page"])) if cfg.get("page") else rows


def log_size(form: str, cfg: dict, stats: dict, w: float | None = None) -> dict:
    top, rows = body_top(cfg), max(0, int(stats.get("rows", 0) or 0))
    shown = _log_shown(cfg, stats)
    pager = LINE_SM + SP[1] if rows > shown else 0.0
    head = 0.0 if cfg.get("changes") else HEAD_ROW_H
    return {"minW": 280.0, "natW": _r(LOG_NAT_CHARS * DOC_CHAR), "minH": _r(top + head + _log_row(cfg, stats) + BODY_PAD),
            "natH": _r(top + head + shown * _log_row(cfg, stats) + pager + BODY_PAD)}


def log_ladder(cfg: dict, stats: dict, w: float, h: float | None) -> list:
    sz = log_size("whole", cfg, stats, w)
    tall = h is None or h >= sz["minH"]
    over = sz["natW"] > w
    return [_form("whole", True, tall, f"whole: the newest {_log_shown(cfg, stats)} events" + (
        f"; its columns want about {_n(sz['natW'])} px, the rest scrolls sideways" if over else "")
        if tall else f"below {_n(sz['minH'])} px tall: no room for a row", [], 0)]


def log_skeleton(form: str, cfg: dict, stats: dict, w: float, h: float | None) -> dict:
    top, parts = body_top(cfg), _frame(cfg, w)
    rows, shown, rh = max(0, int(stats.get("rows", 0) or 0)), _log_shown(cfg, stats), _log_row(cfg, stats)
    fixed = not cfg.get("fit")
    panel_h = _panel_h(cfg) if fixed else None
    y = top
    if not cfg.get("changes"):
        parts.append(_part("header", "axis", _box(0, y, w, HEAD_ROW_H), TEXT_SM, "muted"))
        y += HEAD_ROW_H
    visible = shown if not fixed else max(0, min(shown, int((panel_h - y - BODY_PAD) // rh)))
    for i in range(visible):
        parts.append(_part(f"row{i}", "row", _box(0, y + i * rh, w, rh), TEXT_SM if cfg.get("compact") else TEXT, "ink"))
    end = y + shown * rh
    if rows > shown:
        parts.append(_part("pager", "text", _box(0, end, w, LINE_SM), TEXT_SM, "muted", est=True))
        end += LINE_SM + SP[1]
    nat = LOG_NAT_CHARS * DOC_CHAR
    hidden = {"rows": (shown - visible) + (rows - shown), "overflowPx": _r(nat - w) if nat > w + 1 else 0}
    return _sk(form, w, panel_h if fixed else end + BODY_PAD, parts, [], hidden)


# ---- C4 Bars

def _bars_beside(cfg: dict) -> int:
    return max(0, int(cfg.get("beside", 0) or 0))


def bars_size(form: str, cfg: dict, stats: dict, w: float | None = None) -> dict:
    top, rows = body_top(cfg), max(0, int(stats.get("rows", 0) or 0))
    label = min(BAR_LABEL_MAX, max(1, int(stats.get("label_chars", 8) or 8)) * TEXT_SM * CHAR)
    beside = _bars_beside(cfg) if form == "whole" else 0
    return {"minW": 200.0, "natW": _r(label + 240 + BAR_NUM_W * (1 + beside)), "minH": _r(top + 2 * SP[1] + BAR_ROW + BODY_PAD),
            "natH": _r(top + 2 * SP[1] + rows * BAR_ROW + BODY_PAD)}


def bars_ladder(cfg: dict, stats: dict, w: float, h: float | None) -> list:
    fit = fit_of(w, cfg)
    need = bars_size("whole", cfg, stats, w)["natH"]
    tall = h is None or h >= need
    keep = ["click"] if _writes_click(cfg) else []
    b = _bars_beside(cfg)
    return [_form("whole", True, fit == "whole" and tall, f"whole from {_n(NARROW)} px: a bar a row" + (
                  f", its {b} numbers beside it" if b else "") if tall else f"below {_n(need)} px tall: its bars do not fit",
                  keep, 0),
            _form("narrow", True, fit != "whole" and tall, f"below {_n(NARROW)} px: each bar its length alone"
                  + (f", its {b} numbers a wider panel's" if b else ""), keep, 1)]


def bars_skeleton(form: str, cfg: dict, stats: dict, w: float, h: float | None) -> dict:
    top, parts, targets = body_top(cfg), _frame(cfg, w), []
    rows = max(0, int(stats.get("rows", 0) or 0))
    y = top + SP[1]
    for i in range(rows):
        parts.append(_part(f"row{i}", "row", _box(0, y + i * BAR_ROW, w, BAR_ROW), TEXT_SM, "ink"))
    if _writes_click(cfg) and rows:
        targets.append(_target("click", "bar", _box(0, y, w, BAR_ROW), rows, BAR_ROW))
    return _sk(form, w, y + rows * BAR_ROW + SP[1] + BODY_PAD, parts, targets,
               {"cols": _bars_beside(cfg) if form == "narrow" else 0})


# ---- C12 Decisions

def _wait_h(stats: dict, w: float, i: int) -> float:
    n = max(1, int(stats.get("entries", 1) or 1))
    said = max(0, int(stats.get("chars", 0) or 0)) / n
    lines = max(1, math.ceil(said * WAIT_CHAR / max(80.0, w - SP[4])))
    return (SP[1] if i == 0 else WAIT_PAD + HAIR) + LINE_SM + SP[1] + LINE + SP[1] + lines * LINE_SM + SP[2] + WAIT_BUTTON + WAIT_PAD


def decisions_size(form: str, cfg: dict, stats: dict, w: float | None = None) -> dict:
    top, n = body_top(cfg), max(0, int(stats.get("entries", 0) or 0))
    if form == "list":
        return {"minW": 200.0, "natW": 640.0, "minH": _r(top + TARGET_FINE + BODY_PAD), "natH": _r(top + n * TARGET_FINE + BODY_PAD)}
    ww = w or 640.0
    body = sum(_wait_h(stats, ww, i) for i in range(n)) if n else LINE
    return {"minW": 280.0, "natW": 640.0, "minH": _r(top + (_wait_h(stats, ww, 0) if n else LINE) + BODY_PAD),
            "natH": _r(top + body + BODY_PAD)}


def decisions_ladder(cfg: dict, stats: dict, w: float, h: float | None) -> list:
    n = max(0, int(stats.get("entries", 0) or 0))
    need = decisions_size("whole", cfg, stats, w)["natH"]
    tall = h is None or h >= need
    return [_form("whole", True, tall, f"whole: {n} decision{'s' if n != 1 else ''}, each answered in place"
                  if tall else f"below {_n(need)} px tall: its decisions do not fit", ["click"], 0),
            _form("list", False, not tall and (h is None or h >= decisions_size("list", cfg, stats)["minH"]),
                  f"a line a decision below {_n(need)} px tall, each answered on its own page (proposed)", ["click"], 1)]


def decisions_skeleton(form: str, cfg: dict, stats: dict, w: float, h: float | None) -> dict:
    top, parts, targets = body_top(cfg), _frame(cfg, w), []
    n = max(0, int(stats.get("entries", 0) or 0))
    if form == "list":
        for i in range(n):
            parts.append(_part(f"entry{i}", "row", _box(0, top + i * TARGET_FINE, w, TARGET_FINE), TEXT, "ink", est=True))
        if n:
            targets.append(_target("click", "entry", _box(0, top, w, TARGET_FINE), n, TARGET_FINE))
        return _sk(form, w, top + n * TARGET_FINE + BODY_PAD, parts, targets, {"said": n})
    y = top
    for i in range(n):
        eh = _wait_h(stats, w, i)
        parts.append(_part(f"entry{i}", "row", _box(0, y, w, eh), TEXT, "ink", est="xwh"))
        targets.append(_target("click", "answer", _box(0, y + eh - WAIT_PAD - WAIT_BUTTON, 80, WAIT_BUTTON), 2, WAIT_BUTTON))
        y += eh
    if not n:
        parts.append(_part("empty", "text", _box(0, top, w, LINE), TEXT, "muted", est=True))
        y += LINE
    return _sk(form, w, y + BODY_PAD, parts, targets, {})


# ---- the contract

def _panel_h(cfg: dict) -> float:
    """The height of a panel the page sets: the box, the tall box, or a height in px the page model chose within the
    rendering's range (``px``: generator.py height steps, drawn as the panel's height)."""
    if isinstance(cfg.get("px"), int | float) and cfg["px"] > 0:
        return float(cfg["px"])
    return PANEL_TALL if cfg.get("tall") else PANEL_H


def table_height(cfg: dict, stats: dict, rows: int, form: str = "whole") -> float:
    """The height of a table drawn showing ``rows`` of its rows (its heading row, those rows, its padding): a height
    step of its range (generator.py), the rest of its rows a scroll away."""
    cols = _table_cols(cfg, stats)
    shown = cols if form == "whole" else _key_cols(cols)
    note = NARROW_NOTE if form == "narrow" and len(cols) > len(shown) else 0
    return _r(body_top(cfg) + HEAD_ROW_H + rows * _row_h(shown) + note + BODY_PAD)


def log_height(cfg: dict, rows: int) -> float:
    """The height of a log drawn showing ``rows`` of its events (a height step of its range, generator.py)."""
    return _r(body_top(cfg) + (0.0 if cfg.get("changes") else HEAD_ROW_H) + rows * _log_row(cfg) + BODY_PAD)


def _sk(form, w, h, parts, targets, hidden) -> dict:
    hidden = {k: v for k, v in hidden.items() if v}
    return {"form": form, "box": [0, 0, _r(w), _r(h)], "parts": parts, "targets": targets, "hidden": hidden}


_LADDER = {"table": table_ladder, "stat": stat_ladder, "time-chart": tc_ladder, "spans": spans_ladder,
           "document": document_ladder, "diagram": diagram_ladder, "log": log_ladder, "bars": bars_ladder,
           "decisions": decisions_ladder}
_SKELETON = {"table": table_skeleton, "stat": stat_skeleton, "time-chart": tc_skeleton, "spans": spans_skeleton,
             "document": document_skeleton, "diagram": diagram_skeleton, "log": log_skeleton, "bars": bars_skeleton,
             "decisions": decisions_skeleton}


def ladder(kind: str, cfg: dict, stats: dict, w: float, h: float | None = None) -> list:
    """Every form of the component, whole first, each with whether it fits a box ``w`` wide (and ``h`` tall: none, as
    tall as it needs), its reason, whether it is built, and the gestures it keeps."""
    forms = _LADDER[kind](cfg, stats, float(w), None if h is None else float(h))
    declared = declared_gestures(cfg)
    for f in forms:                       # (a form that cannot do what the panel declares is not legal: rule 3)
        f["legal"] = all(g in f["keeps"] for g in declared)
    return forms


def declared_gestures(cfg: dict) -> list:
    """The gestures a panel's configuration declares: a click that sets a variable, a drag that sets the window."""
    return (["click"] if _writes_click(cfg) else []) + (["drag"] if _writes_range(cfg) else [])


def choose(kind: str, cfg: dict, stats: dict, w: float, h: float | None = None, built_only: bool = False) -> dict:
    """The form the component takes in a box: the first that fits and keeps what the panel declares (whole is
    cheapest), else the first that fits, else its smallest; ``built_only``: the form the page draws today."""
    forms = [f for f in ladder(kind, cfg, stats, w, h) if f["built"] or not built_only]
    if not built_only:
        legal = next((f for f in forms if f["fits"] and f["legal"]), None)
        if legal:
            return legal
    return next((f for f in forms if f["fits"]), forms[-1])


def size(kind: str, form: str, cfg: dict, stats: dict, w: float | None = None) -> dict:
    """The width and height a form needs (min and natural; natural: as tall as it shows all)."""
    if kind == "table":
        return table_size(form, cfg, stats)
    return {"stat": stat_size, "time-chart": tc_size, "spans": spans_size, "document": document_size,
            "diagram": diagram_size, "log": log_size, "bars": bars_size, "decisions": decisions_size}[kind](form, cfg, stats, w)


def skeleton(kind: str, form: str, cfg: dict, stats: dict, w: float, h: float | None = None) -> dict:
    """The boxes of a form's parts in a box ``w`` wide (``h``: the panel's height when the page sets it)."""
    return _captioned(_SKELETON[kind](form, cfg, stats, float(w), None if h is None else float(h)), cfg, float(w))
