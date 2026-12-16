"""The Design Bible as data, and each component's size function (docs/solver/MODEL.md §1.5; docs/solver/CATALOGUE.md).

The data is one file, ``catalogue.json`` beside this one (the page can import the same file): for each component C1 to
C18 the shapes it accepts, the options the generator varies (finite domains), where its size comes from, what it
conveys (a proposal: docs/solver/proposals/conveyance.md), its legibility floors and its affordances. This module reads
it and gives the functions the generator (generator.py) calls, over an answer's measured characteristics
(characteristics.py):

- ``accepts(component, chars)``: whether it draws this answer, and how (or why not);
- ``inputs(component, options, chars)``: the vocabulary's description of the panel drawn so (``cfg``, ``stats``);
- ``forms_at(component, options, chars, px)``: the forms the page draws at ``px`` wide, each with its height there,
  its legibility, the gestures it keeps and what it hides.

The sizes are not written here: for the nine kinds the vocabulary describes they are ``vocabulary.py``'s ladder and
skeletons (held to the drawn page within 2 px for table, stat tiles, time chart and spans; the rest estimates held
within their tolerance, tests/test_react_layout_catalogue.py); for the chart families (C13 to C17), the graph (C6) and
the transcript (C18) the rules below, read from their drawing code (``FAMILY_*``, ``GRAPH_*``, ``TRANSCRIPT_*``). So a
size cannot drift from the page without a test failing."""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

from . import vocabulary as v

PATH = Path(__file__).with_name("catalogue.json")


@lru_cache(maxsize=1)
def catalogue() -> dict:
    return json.loads(PATH.read_text())


def components() -> dict:
    return catalogue()["components"]


def grid_px(span: int, band: str = "wide") -> int:
    """A span of the page's 12 columns in px (lib/layout/solve.ts pxOf). ``band`` is a band's name, or ``NAME@WIDTH``:
    that band's gaps on a grid WIDTH px wide, the page's own width (a 1440 px window's grid is 1408 px, not the band's
    1150: a 4-span drawn 455 px wide is a whole time chart, never the sparklines a 371 px span would be)."""
    name, _, wpx = str(band).partition("@")
    b = catalogue()["grid"]["bands"][name]
    width = float(wpx) if wpx else b["width"]
    return int(math.floor(span / 12 * (width + b["column_gap"]) - b["column_gap"]))


# ---- what a component draws

NUMERIC = ("number", "duration", "share")


def _has_type(chars: dict, *types: str) -> bool:
    return any(c.get("type") in types for c in chars.get("column") or [])


def accepts(name: str, chars: dict) -> tuple[bool, str]:
    """Whether component ``name`` draws this answer (DESIGN-BIBLE.md §2.15 and lib/pivot.ts ``cannot``, as data), and
    the words of how it draws it or why not."""
    shape = chars.get("shape")
    entry = components()[name]
    if shape in (None, "error", "unknown"):
        return False, "no answer"
    for a in entry["accepts"]:
        if a["shape"] != shape:
            continue
        ok, why = _condition(name, a, chars)
        if ok:
            return True, a.get("as", "as it is")
        return False, why
    return False, f"{entry['name']} does not draw a {shape} answer"


def _condition(name: str, a: dict, chars: dict) -> tuple[bool, str]:
    shape, prof = chars.get("shape"), set(chars.get("profiles") or [])
    if a.get("profile") == "spans" and "spans" not in prof:
        return False, "needs a lane and a start and an end"
    if a.get("profile") == "actions" and "actions" not in prof:
        return False, "needs the actions profile (an id and its verbs)"
    if a.get("profile") == "transcript" and chars.get("panel") != "transcript" and chars.get("profile") != "transcript":
        return False, "needs a session's events"
    # (a datasheet, C19, is drawn where it is asked for (its panel, or its answer's profile): the solver lays it out as
    # the document of fields it was split from (critic.sheet_as_document), never a new candidate for any table)
    if a.get("profile") == "datasheet" and chars.get("panel") != "datasheet" and chars.get("profile") != "datasheet":
        return False, "needs the datasheet profile (asked as datasheet)"
    if shape == "schema" and name == "datasheet" and chars.get("panel") != "datasheet":
        return False, "a schema is drawn as a datasheet where it is asked for"
    if shape == "table":
        if name == "time-chart" and not (_has_type(chars, "time") and _has_type(chars, *NUMERIC)):
            return False, "needs a time column and a number"
        if name in ("xy", "heatmap", "distribution") and not _has_type(chars, *NUMERIC, "time"):
            return False, "needs a number"
        if name == "document" and not chars.get("rows"):
            return False, "needs a row"
        if name == "stat":                    # (general.tsx tableTiles: a tile's number is its row's LAST column)
            cols = chars.get("column") or []
            rows = int(chars.get("rows") or 0)
            last = cols[-1] if cols else {}
            if last.get("type") not in NUMERIC or rows and int(last.get("nulls") or 0) >= rows:
                return False, "needs a number in its last column (each tile's number)"
    if shape == "series":
        roles = set(chars.get("roles") or [])
        if name == "xy" and not {"input", "output"} <= roles:
            return False, "needs two signals, input and output"
        if name in ("stat", "distribution") and {"input", "output"} & roles:
            return False, "draws series with no roles"
        if name == "candlestick" and not (chars.get("candles") or chars.get("panel") == "candlestick"):
            return False, "needs open, high, low and close (asked as candles)"
    if shape == "distribution" and name == "heatmap" and not chars.get("time"):
        return False, "needs bins over time"
    return True, ""


# ---- the vocabulary's description of a panel drawn as a component, from its answer's characteristics

FLEX_MAX = 48            # style.css --cell-flex-max: a table's cut-short column, at most 48ch (C1 flex)
TEXTUAL = ("text", "list", "json", "")


def _col_chars(c: dict, flex: bool = False) -> int:
    """A column's width in characters as the page draws it: its heading or its longest cell, on one line (general.tsx:
    white-space nowrap); the flex column (general.tsx flexColumn: the textual one with the longest cell) cut at 48."""
    t = c.get("letters") or c.get("chars") or {}     # (its cells' widths in average letters, measured advances)
    n = max(len(str(c.get("name") or "")), int(math.ceil(t.get("max") or 0)), 1)
    return min(FLEX_MAX, n) if flex else n


def _col_format(c: dict) -> str:
    return {"time": "ago", "duration": "duration", "number": "number", "share": "number", "series": "sparkline"}.get(
        str(c.get("type") or ""), "")


def table_columns(chars: dict) -> list[dict]:
    """The columns a table draws of this answer: its own (a table's), a series' summary (lib/pivot.ts seriesRows), a
    graph's edges."""
    shape = chars.get("shape")
    if shape == "series":
        n = max((len(m.get("name") or "") for m in chars.get("measures") or []), default=8)
        return [{"name": "series", "chars": max(6, min(40, n))}] + [
            {"name": k, "chars": 6, "num": True, "format": "number"} for k in ("last", "avg", "min", "max")]
    if shape == "graph":
        lab = int(((chars.get("text") or {}).get("labels") or {}).get("p90") or 8)
        return [{"name": "source", "chars": max(6, lab)}, {"name": "target", "chars": max(6, lab)},
                {"name": "relation", "chars": 8}]
    cols = chars.get("column") or []
    textual = [c for c in cols if str(c.get("type") or "") in TEXTUAL]
    flex = max(textual, key=lambda c: (c.get("chars") or {}).get("max") or 0, default=None)
    rows = int(chars.get("rows") or 0)
    # (unique: its words tell every row apart, as a column naming the rows must: general.tsx keyColumns)
    return [{"name": str(c.get("name")), "chars": _col_chars(c, c is flex), "num": c.get("type") in NUMERIC,
             "format": _col_format(c), **({"unique": False} if rows > 1 and c.get("distinct") is not None
                                          and int(c.get("distinct") or 0) < rows else {})} for c in cols]


def table_rows(chars: dict) -> int:
    shape = chars.get("shape")
    if shape == "series":
        return int(chars.get("series") or 0)
    if shape == "graph":
        return int(chars.get("edges") or 0)
    if shape == "pivot":                              # (its leaf rows and a subtotal a group at each level above them)
        return int(chars.get("rows") or 0) + sum(chars.get("groups_per_level") or [])
    return int(chars.get("rows") or 0)


def tiles(chars: dict) -> int:
    return int(chars.get("series") or 0) if chars.get("shape") == "series" else int(chars.get("rows") or 0)


def inputs(name: str, opts: dict, chars: dict) -> tuple[str, dict, dict]:
    """The vocabulary kind, its description (``cfg``) and the answer's counts (``stats``) for component ``name`` drawn
    with ``opts`` (the generator's options), with every gesture it can make declared so the ladder says which each
    form keeps. ``kind`` is ``""`` for a component the vocabulary does not describe (its size a rule here)."""
    comp = components()[name]
    kind = comp["size"].get("vocabulary", "") if comp["size"]["from"] == "vocabulary" else ""
    h = opts.get("height", "fit")
    cfg: dict = {"title": "x", "fit": h == "fit", "tall": h == "tall"}
    if isinstance(h, int) and not isinstance(h, bool):          # (a height step in px: generator.py option_sets)
        cfg["px"] = h
    emits = comp["affordances"]["emits"]
    clicks = any(e["gesture"] == "click" for e in emits)
    drags = any(e["gesture"] == "drag" for e in emits)
    st: dict = {}
    if kind == "table":
        dropped = set(str(opts.get("columns") or "").removeprefix("-").split("+")) - {""}   # (generator: -A+B)
        cols = [c for c in table_columns(chars) if c["name"] not in dropped]
        cfg["columns"] = cols
        st = {"rows": table_rows(chars), "columns": len(cols)}
    elif kind == "stat":
        n = max(1, tiles(chars))
        cfg.update(label=n > 1 or chars.get("shape") == "series", spark=bool(opts.get("spark")))
        st = {"tiles": n}
    elif kind == "time-chart":
        s = max(1, int(chars.get("series") or (len(chars.get("measures") or []) or 1)))
        if opts.get("legend") == "end":
            cfg["legend"] = "end"
        # (a pane each kind and unit of series: levels and rates are never one chart, nor two units one axis,
        # lib/timechart.ts panes; split: series, a pane each series)
        # (a pane with no reading in the window is not drawn, TimeChartView: an empty axis says nothing; the $system
        # page's split chart of eight series, five never read, was laid out 1,179 px tall and drew 536)
        ms = chars.get("measures") or []
        read = [m for m in ms if m.get("points")] or ms
        kinds = len({(m.get("kind"), str(m.get("unit") or "")) for m in read}) \
            or len([k for k, n in (chars.get("kinds") or {}).items() if n]) or 1
        st = {"series": s, "panes": (len(read) or s) if opts.get("split") == "series" else kinds}
    elif kind == "spans":
        lanes = int(chars.get("lanes") or 1)
        # (drawn in lanes when it has several, or when the engine names its lane column, which the page is given
        # (z3page span_cols): one block's 201 items made drew one 70 px lane where a labelled row each said 3,512 px)
        laned = lanes > 1 or bool(chars.get("lane_role"))
        cfg["lane"] = laned
        st = {"lanes": lanes, "lane_chars": int(chars.get("lane_chars") or 8),
              "labels": 0 if laned else int((chars.get("spans") or {}).get("total") or 0)}
    elif kind == "document":
        if chars.get("shape") == "table":
            cols = chars.get("column") or []
            cfg["format"] = "fields"
            st = {"fields": len(cols), "chars": int(sum((c.get("chars") or {}).get("max") or 0 for c in cols)),
                  "label_chars": max((len(str(c.get("name"))) for c in cols), default=8)}
        else:
            fmt = chars.get("format") or "text"
            cfg["format"] = "fields" if fmt == "fields" else "code" if fmt in ("yaml", "json", "code", "log-tail") else "text"
            st = {"fields": int(chars.get("fields") or 0), "chars": int(chars.get("chars") or 0),
                  "label_chars": int(chars.get("label_chars") or 8), "lines": int(chars.get("lines") or 1)}
    elif kind == "diagram":
        st = {"nodes": int(chars.get("nodes") or 0), "layers": int(chars.get("layers") or 0),
              "breadth": int(chars.get("breadth") or 0)}
        dz = chars.get("drawn") or {}                   # (its drawing laid out and measured before the page: drawnSize.ts)
        st.update({k: float(dz[x]) for k, x in (("drawn_w", "w"), ("drawn_h", "h"), ("reduced_w", "rw"),
                                                 ("reduced_h", "rh")) if isinstance(dz.get(x), int | float) and dz[x] > 0})
    elif kind == "log":
        st = {"rows": int(chars.get("events") or 0)}
        # (the section's own draw options the vocabulary reads (its configuration: a slice's events `compact` and
        # `changes`, slice-view.json), drawn as the page draws them: with `changes`, one item's events as its history)
        own = chars.get("draw") or {}
        hist = chars.get("history") or {}
        cfg["compact"] = bool(own.get("compact"))
        if own.get("changes") and hist.get("drawn"):
            cfg["changes"] = True
            st["change_lines"] = int(hist.get("change_lines") or 0)
        if isinstance(own.get("page"), int) and not isinstance(own.get("page"), bool):
            cfg["page"] = own["page"]
    elif kind == "bars":
        shape = chars.get("shape")
        if shape == "series":
            n, lab = int(chars.get("series") or 0), max((len(m.get("name") or "") for m in chars.get("measures") or []), default=8)
            beside = 0
        elif shape == "distribution":
            n, lab, beside = int(chars.get("bins") or 0), 8, 0
        else:
            cols = chars.get("column") or []
            text = [c for c in cols if c.get("type") in ("text", "time")]
            nums = [c for c in cols if c.get("type") in NUMERIC]
            n = int(chars.get("rows") or 0)
            lab = _col_chars(text[0]) if text else 8
            beside = max(0, len(nums) - 1)
        cfg["beside"] = beside
        st = {"rows": n, "label_chars": lab}
    elif kind == "decisions":
        why = next((c for c in chars.get("column") or [] if c.get("name") in ("why", "says", "title")), None)
        n = int(chars.get("rows") or 0)
        st = {"entries": n, "chars": int(((why or {}).get("chars") or {}).get("mean") or 40) * max(1, n)}
    if kind:
        cfg["writes"] = {"click": "picked" if clicks else None, "drag": drags}
    return kind, cfg, st


# ---- the rules for the components the vocabulary does not describe, read from their drawing code

# C13-C17 (components/panels/kinds/general.tsx FamilyFrame: "the grid's height: its canvas follows its box"): the panel
# is the page's box (style.css .panel --panel-h, 288 px; the tall box 432), its figure (charts/forms/FormView.tsx) a
# readout line over the plot and its legend beside it (plots.css .plot-form-body > .plot-legend: max-width 14rem, a
# gap of 8), the plot's own margins from charts/forms/frame.ts layout (a tick's words + 8 left, 18 under, 10 right,
# 6 above) and the figure's margin under it (style.css figure.plot-fig: 12).
FAMILY_LEGEND_MAX, FAMILY_GAP, FAMILY_FIG_FOOT = 14 * 16.0, v.SP[2], v.SP[3]
FAMILY_AXIS_L, FAMILY_AXIS_B, FAMILY_AXIS_R, FAMILY_AXIS_T = 48.0, 18.0, 10.0, 6.0
# C6 (components/general.tsx GraphView draws components/StateGraph.tsx: chips laid out by rank, left to right): a chip
# a node 24 px tall, 8 apart in a column, columns 56 apart, an entry of 30 from the left; a move back drawn under the
# chips (16 + 12); top to bottom (layout down) a rank a row, 40 apart. A chip as wide as its count and name in the
# page's 600 14 px type (measured on the page; here about 7.6 px a letter, an ESTIMATE) and 22 px of padding. The
# panel as tall as its canvas (GraphFrame: fit by default); wider than its box, the canvas scrolls sideways ("more").
GRAPH_ROW, GRAPH_ROW_GAP, GRAPH_COL_GAP, GRAPH_RANK_GAP, GRAPH_ENTRY = 24.0, 8.0, 56.0, 40.0, 30.0
GRAPH_BACK, GRAPH_PAD, GRAPH_LETTER, GRAPH_COUNTS = 28.0, 22.0, 7.6, 8.0
# C18 (panels.css .transcript-scroll: height var(--chat-h, 560px))
TRANSCRIPT_SCROLL = 560.0


def _legend_w(chars: dict) -> float:
    n = max(int(chars.get("series") or 0), int(chars.get("groups") or 0))
    if n <= 1:
        return 0.0
    names = (chars.get("text") or {}).get("names") or {}
    w = 22 + 4 + int(names.get("max") or 10) * v.CANVAS_SM * v.CHAR
    return min(FAMILY_LEGEND_MAX, w) + FAMILY_GAP


def family_form(opts: dict, chars: dict, px: float) -> dict:
    h = v.PANEL_TALL if opts.get("height") == "tall" else v.PANEL_H
    top = v.body_top({})
    plot_w = px - _legend_w(chars) - FAMILY_AXIS_L - FAMILY_AXIS_R
    plot_h = h - top - v.LINE_SM - FAMILY_FIG_FOOT - v.BODY_PAD - FAMILY_AXIS_T - FAMILY_AXIS_B
    return {"id": "whole", "height": float(h), "plot": [round(plot_w, 1), round(plot_h, 1)], "keeps": [], "hidden": {}}


def graph_drawing(chars: dict, layout: str = "right") -> tuple[float, float]:
    """The state graph's canvas (StateGraph.tsx layoutStates, without groups or node lines): its width and height."""
    layers, breadth = max(1, int(chars.get("layers") or 1)), max(1, int(chars.get("breadth") or 1))
    lab = int(((chars.get("text") or {}).get("labels") or {}).get("max") or 8)
    chip = (lab + 3) * GRAPH_LETTER + GRAPH_PAD
    if layout == "down":
        return breadth * chip + (breadth - 1) * GRAPH_COL_GAP / 2, layers * (GRAPH_ROW + GRAPH_RANK_GAP) - GRAPH_RANK_GAP + GRAPH_COUNTS
    back = GRAPH_BACK if int(chars.get("edges") or 0) >= int(chars.get("nodes") or 0) else 0.0   # (a cycle: a move back)
    return (GRAPH_ENTRY + layers * chip + (layers - 1) * GRAPH_COL_GAP,
            breadth * (GRAPH_ROW + GRAPH_ROW_GAP) - GRAPH_ROW_GAP + back + GRAPH_COUNTS)


def graph_form(opts: dict, chars: dict, px: float) -> dict:
    dw, dh = graph_drawing(chars, opts.get("layout") or "right")
    over = max(0.0, dw - px)
    return {"id": "whole", "height": round(v.body_top({}) + dh + v.BODY_PAD, 2), "keeps": ["click"],
            "hidden": {"overflowPx": round(over, 1)} if over > 1 else {}}


def transcript_form(opts: dict, chars: dict, px: float) -> dict:
    return {"id": "whole", "height": round(v.body_top({}) + TRANSCRIPT_SCROLL + v.BODY_PAD, 2), "keeps": [], "hidden": {}}


RULES = {"family": family_form, "graph": graph_form, "transcript": transcript_form}


def forms_at(name: str, opts: dict, chars: dict, px: float, built_only: bool = True) -> list[dict]:
    """Every form component ``name`` with ``opts`` takes at ``px`` wide for this answer: each ``{id, height, legible,
    why, keeps, hidden, plot}``. A form chosen by width is the page's (the vocabulary's ladder, built forms only unless
    ``built_only`` is False); one chosen by height (the spans strip) is offered beside it when it fits at its own
    height. ``legible`` is False below a floor (floors()), with ``why``."""
    comp = components()[name]
    size = comp["size"]
    if size["from"] == "rule":
        f = RULES[size["rule"]](opts, chars, px)
        return [_floors(name, comp, f, chars, px)]
    kind, cfg, st = inputs(name, opts, chars)
    out = []
    by_width = [f for f in v.ladder(kind, cfg, st, px, None) if f["fits"] and (f["built"] or not built_only)]
    seen = {f["id"] for f in by_width}
    for f in v.ladder(kind, cfg, st, px, None):
        if f["id"] in seen or (built_only and not f["built"]):
            continue
        need = v.size(kind, f["id"], cfg, st, px)["natH"]
        g = next((x for x in v.ladder(kind, cfg, st, px, need) if x["id"] == f["id"]), None)
        if g and g["fits"] and need > 0:
            by_width.append(g)
    for f in by_width:
        sk = v.skeleton(kind, f["id"], cfg, st, px)
        form = {"id": f["id"], "height": sk["box"][3], "keeps": _kept(f["keeps"], sk["targets"]),
                "targets": {t["gesture"]: min(t["box"][2], t["box"][3]) for t in sk["targets"]},
                "hidden": dict(sk["hidden"]), "said": f["reason"]}
        if kind == "time-chart" and f["id"] == "whole":
            form["plot"] = [round(px - v.AXIS_LEFT - (v.RIGHT_END if cfg.get("legend") == "end" else v.RIGHT_PLAIN), 1),
                            v.PANE_H - v.PANE_TOP - v.PANE_FOOT]
        if kind == "time-chart" and f["id"] == "sparks":
            form["plot"] = [max(48.0, min(220.0, px - 170)), v.SPARK_ROW_H]
        if kind == "diagram":
            form["words"] = round(v.DRAW_LABEL * v._drawing_scale(st, px), 2)
        out.append(_floors(name, comp, form, chars, px))
    return out


def _kept(keeps: list, targets: list) -> list:
    """The gestures a form keeps: the ladder's and those its skeleton gives a target, each only when every target of it
    is at least the 24 px floor (WCAG 2.2 SC 2.5.8: catalogue.json floors.target), so a 22 px lane's click or a 16 px
    bar's is not offered as a selection. The floor is a click's (a target to hit); a drag across a band is a motor
    task of its own (M6), not held to it."""
    floor = catalogue()["floors"]["target"]["px"]
    out = []
    for gst in sorted(set(keeps) | {t["gesture"] for t in targets}):
        ts = [t for t in targets if t["gesture"] == gst and gst == "click"]
        if all(min(t["box"][2], t["box"][3]) >= floor for t in ts):
            out.append(gst)
    return out


def _floors(name: str, comp: dict, form: dict, chars: dict, px: float) -> dict:
    """A form's legibility at a width: each floor the component names (catalogue.json floors), checked."""
    fl = catalogue()["floors"]
    why = []
    for f in comp.get("legibility") or []:
        if f == "label" and form.get("words") is not None and form["words"] < fl["label"]["px"] - 1e-9:
            why.append(f"its words {form['words']:.1f} px, under the {fl['label']['px']} px floor")
        elif f == "plot_side" and form.get("plot") and min(form["plot"]) < fl["plot_side"]["px"]:
            why.append(f"its plot {form['plot'][0]:.0f} x {form['plot'][1]:.0f} px, under {fl['plot_side']['px']} px a side")
        elif f == "sideways" and (form.get("hidden", {}).get("overflowPx") or form.get("hidden", {}).get("cut")):
            h = form["hidden"]
            why.append(f"{h['overflowPx']:.0f} px of its columns past its edge" if h.get("overflowPx")
                       else f"{h['cut']}% of its drawing cut at its edge")
    if name == "diagram" and form["id"] in ("small", "clipped") and not why:
        why.append(form.get("said") or form["id"])
    return {**form, "legible": not why, "why": "; ".join(why)}
