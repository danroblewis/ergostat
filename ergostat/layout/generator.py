"""The generator's renderings: for one candidate (a fixed query and its answer's measured characteristics), every
legal rendering R_p with all its constants (docs/solver/MODEL.md §2; docs/solver/CATALOGUE.md). No solver here, and
nothing chosen: what the page shows, where and how is the solver's.

A rendering is a component, its options and its form (the form is a function of width for most: whole from 420 px,
narrow from 260, tiny below; so each form is a rendering of its own, legal over the spans where the page draws it).
Its constants, each a fact read from the catalogue (catalogue.json, catalogue.py) and the answer (characteristics.py):

- ``wmin``, ``wmax``: the grid spans (1 to 12) over which the page draws this form;
- ``H[w]``: its height in px at span ``w`` (the size function: vocabulary.py, or the catalogue's rule);
- ``legible[w]``: 1 when no legibility floor is broken at span ``w`` (words of 10 px, a plot of 80 px a side, nothing
  cut at its edge), 0 otherwise (and ``why[w]``);
- ``conv[k]``: how well it conveys each answer kind ``k`` this answer holds (value, trend, distribution, state,
  structure, sequence, comparison), 0 to 1: the catalogue's proposal times the rules in catalogue.json ``rules``;
- ``emit[d]``, ``acc[d]``: whether it can send a selection on dimension ``d`` (time, a key column, a lane, a series,
  a node), and whether a selection on ``d`` narrows it.

``renderings(chars)`` lists them; ``instance(candidates)`` does it for a page's candidates. Pure, standard library."""

from __future__ import annotations

import itertools
import math

from . import catalogue as cat
from . import perception, vocabulary as v

KEEP_COLUMNS = ("id", "name", "state", "value", "title", "kind", "status")   # a table's key columns: never dropped
QUANTITY_COLUMNS = ("level", "latest", "now")   # a row's part's quantity: the part's value, which its line says too
LONG_TEXT = 24                                   # a text column longer than this (characters, its longest) may be dropped
ROW_STEPS = (3, 5, 8, 13, 21, 34)             # a table's or a log's height steps, in rows shown (about x1.6 each)
KINDS = ("value", "trend", "distribution", "state", "structure", "sequence", "comparison")


# ---- which answer kinds an answer holds (catalogue.json rules.present)

def _state_held(c: dict) -> bool:
    from .characteristics import STATE_COLUMNS
    if (c.get("states") or {}).get("off") or (c.get("states") or {}).get("warning"):
        return True
    if any(str(x.get("name")) in STATE_COLUMNS for x in c.get("column") or []):
        return True
    return c.get("shape") in ("dynamics", "control") and bool(c.get("loops"))


def present(c: dict) -> dict:
    """Each answer kind this answer holds (1) or not (0): facts of the answer, before any rendering."""
    if c.get("empty"):
        return {k: 0 for k in KINDS}
    shape = c.get("shape")
    t = c.get("time") or {}
    timed = (t.get("points") or 0) >= 2 and (t.get("span") or 0) > 0
    items = max(int(c.get("rows") or 0), int(c.get("series") or 0), int(c.get("nodes") or 0), int(c.get("bins") or 0),
                int(c.get("events") or 0), int(c.get("points") or 0) if shape == "points" else 0)
    values = int(c.get("n") or 0) if shape == "distribution" else max(
        int(c.get("points") or 0) if shape in ("series", "points") else 0,
        int(c.get("rows") or 0) if any(m for m in c.get("measures") or []) else 0)
    return {
        "value": 1,
        "trend": int(timed and shape in ("series", "points", "table", "log")),
        "distribution": int(values >= 2 and shape in ("distribution", "series", "points", "table", "pivot")
                            or int(c.get("counted") or 0) >= 2),
        "state": int(_state_held(c)),
        "structure": int(shape in ("graph", "dynamics", "control", "process", "response")),
        "sequence": int(timed and shape in ("log", "table", "series") or "spans" in (c.get("profiles") or [])),
        "comparison": int(items >= 2),
    }


# ---- the options each component may be drawn with, for this answer (catalogue.json options, filtered by needs)

def _series_cell(c: dict) -> bool:
    return any(x.get("type") == "series" for x in c.get("column") or [])


def height_steps(name: str, c: dict) -> list[int]:
    """A rendering's HEIGHT RANGE, as the steps the page model chooses among (the owner, 2026-12-07: "insisting that
    component panels have a certain min/max height ... and that we try to fill it"): for a component whose height
    shows more of its answer (a table's rows, a log's events), a height in px for each count of ROW_STEPS rows it can
    show short of all of them; all of them is ``fit``, the top of its range (taller shows nothing more). Its smallest
    step is its smallest legible height (ROW_STEPS[0] rows: a heading and a few rows read as a table, fewer as a
    fragment). What each step conveys, its data-ink and density follow from the rows it shows (the vocabulary's
    skeleton at that height: the rows below its edge are hidden, a scroll away). A component whose drawing is as tall
    as its data (a chart's plot: past Heer's 24 px knee a taller plot reads no better, perception.py; a drawing: fitted
    to its width) has no range: one height."""
    kind, cfg, st = cat.inputs(name, {"height": "fit"}, c)
    if kind == "table":
        n = int(st.get("rows") or 0)
        return [int(math.ceil(v.table_height(cfg, st, k))) for k in ROW_STEPS if k < n]
    if kind == "log":
        n = v._log_shown(cfg, st)
        return [int(math.ceil(v.log_height(cfg, k))) for k in ROW_STEPS if k < n]
    return []


MAX_DROPS = 4                                    # a table's column sets: up to this many columns left out, in turn
                                                 # (besides its blank ones)


SAID_ONCE_ROWS = 2                               # a table of this many rows or more says a column of one value once


def said_once(c: dict) -> dict:
    """The columns of a table that hold one value in every row (or none in any), by name, with that value (None: no
    value): a fact of its answer. Such a column says nothing a row tells apart; drawn in every row it is the same word
    N times. The table says it once, in its caption ("every row: kind block, no system"), and draws the rest: every
    column set of the table leaves it out (column_drops). Never the column that names the rows (name, title, id), nor a
    sparkline column; and only for SAID_ONCE_ROWS rows or more (a row alone is no repeat: its cells are its values).
    The goal page's loops table of two rows said "?", "router-budget", "minor", "router-budget" twice each."""
    rows = int(c.get("rows") or 0)
    if rows < SAID_ONCE_ROWS:
        return {}
    cols = [x for x in c.get("column") or [] if x.get("name") is not None]
    out = {}
    for x in cols:
        n = str(x["name"])
        if n in ("name", "title", "id") or str(x.get("type") or "") == "series":
            continue
        if x.get("blank"):
            out[n] = None
        elif "one" in x:
            out[n] = x["one"]
    if len(out) >= len(cols):                     # (at least one column stays: the table draws its rows)
        out = dict(list(out.items())[:len(cols) - 1])
    return out


CAPTION_CHARS = 80                               # a caption's line at most (panels.css .panel-caption max-width 80ch)


def said_once_stated(c: dict, options: dict, px: float) -> list[list]:
    """Of the columns of one value a table's column set leaves out (said_once), those its caption states, each with
    its value (None: no value), ``[[name, value], ...]`` in the answer's order: as many as one caption line holds at
    the panel's width ("every row: kind block, no system"); the rest are dropped unsaid. The page writes the same
    line (SliceView captionOf), and only a column stated conveys what rests on it."""
    cols = options.get("columns")
    if not isinstance(cols, str):
        return []
    out = set(cols.removeprefix("-").split("+"))
    room = min(CAPTION_CHARS, px / (v.TEXT_SM * _char_w()))
    said, used = [], len("every row: ")
    # (the most worth first: the importance of the takeaways resting on each column alone, ``once_worth``, which the
    # page's instance gives; then the answer's order. The blocks' table stated "runs today 0, spend today 0" and left
    # "agent at once: 1 for all" (3) unsaid)
    worth = c.get("once_worth") or {}
    once = said_once(c)
    order = sorted((n for n in once if n in out), key=lambda n: -float(worth.get(n, 0)))
    for n in order:
        x = once[n]
        words = len(once_words(n, x)) + (2 if said else 0)
        if used + words > room:
            continue
        said.append([n, x])
        used += words
    return said


def once_words(n: str, x) -> str:
    """How a caption states one column of one value (SliceView captionOf writes the same): "kind block", "no
    system" (no value), "resident" or "not resident" (a yes or no)."""
    if x is None:
        return f"no {n}"
    if isinstance(x, bool):
        return n if x else f"not {n}"
    return f"{n} {x}"


def _char_w() -> float:
    from . import elements as E
    return E.CHAR_W


def column_drops(c: dict) -> list[list[str]]:
    """The column sets a table may be drawn with, as the columns each leaves out: the columns ranked by how little
    they hold, and each set leaving out the first 1, 2, ... MAX_DROPS of them (nested: a set never leaves out a
    column while keeping one that holds less). Least first: a column with no value in any row (a column of dashes:
    droppable even when a key column, since it may still be the answer, "nothing is stuck", it is a choice, never
    forced); a column of page addresses (template ink); a column that repeats an earlier one in every row (first ==
    last); a column of one value for every row of three or more; then text longer than LONG_TEXT, longest first;
    then a column of the rows' quantity (QUANTITY_COLUMNS: a stock's level, a reading's latest), which is each row's
    part's value, said as well by any line or sparkline of that part on the page.
    The key columns (KEEP_COLUMNS) are never left out unless blank. What each set costs is what the model weighs: the
    takeaways that rest on a left-out column are not conveyed, and its ink goes.
    A column of one value in every row (said_once) is not a choice: every set leaves it out, first, and the table says
    it once in its caption (option_sets offers no set that keeps it)."""
    rows = int(c.get("rows") or 0)
    cols = [x for x in c.get("column") or [] if x.get("name") is not None]
    if len(cols) < 2:
        return []
    once = said_once(c)

    def rank(x: dict):
        n = str(x.get("name"))
        if n in once:
            return (-1, 0)
        if x.get("blank"):
            return (0, 0)
        if n in KEEP_COLUMNS and not (x.get("same_as") or rows >= 3 and int(x.get("distinct") or 0) <= 1
                                      and n not in ("name", "title", "id", "state", "status", "value")):
            return None                       # (a key column stays, unless it repeats another or is one word for all)
        if x.get("address"):
            return (1, 0)
        if x.get("same_as"):
            return (2, 0)
        if rows >= 3 and int(x.get("distinct") or 0) <= 1 and str(x.get("type") or "") != "series":
            return (3, 0)
        longest = (x.get("chars") or {}).get("max") or 0
        if str(x.get("type") or "") in cat.TEXTUAL and longest > LONG_TEXT:
            return (4, -longest)
        if n in QUANTITY_COLUMNS and str(x.get("type") or "") not in cat.TEXTUAL:
            return (5, 0)                     # (a part's quantity: its own line or sparkline says it too)
        return None
    ranked = sorted(((rank(x), i, str(x["name"])) for i, x in enumerate(cols) if rank(x) is not None))
    # (the blank ones count for nothing against the bound: a forecast's four blank columns used up its four drops and
    # its 145-character method column was never left out, the table illegible at every width)
    blank = sum(1 for r, _, _ in ranked if r in ((0, 0), (-1, 0)))
    names = [n for _, _, n in ranked][:min(MAX_DROPS + blank, len(cols) - 1)]     # (at least one column stays)
    out = [names[:k] for k in range(max(1, len(once)), len(names) + 1)]
    # (and the narrowest: the key columns alone, every other left out, so a narrow box can still show a row's name
    # beside its state: a phone's table that kept its first columns lost "stuck" in the state column)
    # (one column that names the row, its shortest of name, title and id, and the columns that say its state or value:
    # a phone's table of id, kind, name and state showed id and kind, never "stuck")
    have = {str(x["name"]): x for x in cols if not x.get("blank")}
    # (a column names the rows only when it tells them apart: the scopes table's name repeats "routed-ticket" for a
    # process and a lifecycle, so its narrowest kept the scope, view:name)
    apart = (lambda n: rows < 2 or have[n].get("distinct") is None or int(have[n].get("distinct") or 0) >= rows)  # noqa: E731
    ident = sorted((n for n in ("name", "title", "id") if n in have and apart(n)),
                   key=lambda n: ((have[n].get("chars") or {}).get("max") or 0))[:1] or \
        [n for n, x in have.items() if str(x.get("type") or "") in cat.TEXTUAL and apart(n)][:1]
    # (a column the engine marks a measure is the row's value however it is named: "count by state"'s narrowest kept
    # its state alone, the counts it was asked for left out)
    keys = ident + [n for n in ("state", "status", "value") if n in have and n not in once] + \
        [n for n, x in have.items() if x.get("role") == "measure" and n not in ident + ["state", "status", "value"]
         and n not in once]
    rest = [str(x["name"]) for x in cols if str(x["name"]) not in keys]
    if keys and rest and len(cols) > 2 and (not out or set(out[-1]) != set(rest)):
        # (the key columns alone: never one of them left out, though another set may leave it out (an id that repeats
        # an agent's name qualified): the program's blocks table drew its numbers with no row named)
        out.append([n for n in dict.fromkeys(names + rest) if n not in keys])
    return out


def option_sets(name: str, c: dict) -> list[dict]:
    """Every combination of the component's generator options this answer allows."""
    comp = cat.components()[name]
    doms = []
    many = int(c.get("series") or 0) >= 2
    for opt, spec in comp["options"].items():
        dom = list(spec["domain"])
        if opt == "spark":
            dom = [False, True] if (c.get("shape") == "series" or _series_cell(c)) else [False]
        elif opt in ("legend", "split") and not many:
            dom = dom[:1]
        elif opt == "height" and spec.get("steps") == "rows":
            dom = ["fit"] + height_steps(name, c)       # (its height range: a few rows up to all of them, fit)
        elif opt == "height":
            kind, cfg, st = cat.inputs(name, {"height": "fit"}, c)
            whole = v.skeleton(kind, v.choose(kind, cfg, st, cat.grid_px(12), built_only=True)["id"], cfg, st,
                               cat.grid_px(12))["box"][3]
            dom = ["fit"] + (["box"] if whole > v.PANEL_H + 1 else []) + (["tall"] if whole > v.PANEL_TALL + 1 else [])
        elif opt == "columns":                    # (which columns it shows: a choice, by what each column holds)
            dom = ([] if said_once(c) else [None]) + ["-" + "+".join(d) for d in column_drops(c)]
        elif opt == "form" and name == "xy":
            ordered = c.get("order") == "time" or set(c.get("roles") or []) >= {"input", "output"}
            dom = [f for f in dom if f != "phase" or ordered]
        elif opt == "form" and name == "distribution":
            # (a box plot draws a distribution's samples or quartiles only (lib/forms.ts box: shapes distribution, form
            # samples or quartiles); offered for a series, the page drew "Box plot needs a distribution" in its place)
            dom = [f for f in dom if f != "box" or (c.get("shape") == "distribution"
                                                    and c.get("form") in ("samples", "quartiles", None))]
        elif opt == "form" and name == "frequency":
            has = set(c.get("has") or [])
            dom = [f for f in dom if (f == "pole-zero" and "system" in has) or (f != "pole-zero" and "frequency" in has)]
        doms.append([(opt, x) for x in dom])
    if not doms:
        return [{}]
    return [{k: x for k, x in combo if x is not None} for combo in itertools.product(*doms) if combo]


# ---- what a rendering conveys (catalogue.json conveys, forms_convey, rules)

def conveys(name: str, opts: dict, form: dict, c: dict) -> dict:
    comp = cat.components()[name]
    held = present(c)
    out = {}
    over = (comp.get("forms_convey") or {}).get(form["id"], {})
    by_form = (comp.get("form_convey") or {}).get(opts.get("form", ""), {})
    for k in KINDS:
        spec = comp["conveys"].get(k)
        if not held[k] or not spec:
            out[k] = 0.0
            continue
        q = float(over.get(k, by_form.get(k, spec["q"])))
        needs = spec.get("needs", "")
        if needs == "option spark" and not opts.get("spark"):
            q = 0.0
        elif needs == "a series cell" and not _series_cell(c):
            q = 0.0
        elif needs == "option legend end" and opts.get("legend") != "end":
            q = 0.0
        elif needs.startswith("form ") and opts.get("form") not in needs[5:].split(" or "):
            q = 0.0
        elif needs == "a graph" and c.get("shape") != "graph":
            q = 0.0
        elif needs == "values on its nodes" and int(c.get("valued") or 0) < 1:
            q = float(spec.get("otherwise", 0.0))     # (a fact of what it draws: no value written on any node)
        elif needs == "counts on its nodes" and int(c.get("counted") or 0) < 2:
            q = float(spec.get("otherwise", 0.0))     # (a fact of what it draws: no counts on its nodes, none read)
        if k == "comparison" and opts.get("split") == "series" and "split_convey" in comp:
            q = min(q, comp["split_convey"]["comparison"])
        if spec.get("position") and form.get("plot") and k not in over:   # (M3: a value read off a plot at its height;
            # a form that says the value otherwise, a sparkline's number beside it, is not read off the plot)
            q *= 1 - perception.misread(form["plot"][1])
        if k == "structure" and spec.get("dense_drop"):          # (Ghoniem et al. 2004: node-link past 20 nodes)
            q *= min(1.0, 20 / max(1, int(c.get("nodes") or 0)))
        if k == "structure" and spec.get("dense_gain") and int(c.get("nodes") or 0) > 20:
            q = min(1.0, q + 0.2)
        h = form.get("hidden") or {}
        if k == "value" and name == "document" and c.get("shape") == "table":    # (a table as fields: its first row)
            q /= max(1, int(c.get("rows") or 1))
        if k in ("value", "comparison", "state", "sequence") and h.get("rows") and opts.get("height") not in (None, "fit"):
            # (rows in its box below its edge: what needs a scroll is not shown, the owner, 2026-12-06)
            rows = h["rows"] + max(1, int(c.get("rows") or c.get("events") or 1) - h["rows"])
            q *= max(0.0, 1 - h["rows"] / max(1, rows))
        # (the columns a narrow table leaves out are not discounted here: each takeaway rests on its own cells, and
        # takeaways.elements_for finds whether they are drawn; a share of columns hidden, 13 of 17, put every value
        # under CONV_MIN, though the progress table's narrow form drew the goal, its reading and its setpoint)
        out[k] = round(q, 3)
    return out


# ---- what it can send and what narrows it

def _key_column(c: dict) -> str | None:
    cols = c.get("column") or []
    for want in ("id", "name", "label"):
        if any(x.get("name") == want for x in cols):
            return want
    first = next((x for x in cols if x.get("type") == "text"), None)
    return str(first["name"]) if first else ("series" if c.get("shape") == "series" else None)


def _lane_column(c: dict) -> str | None:
    return c.get("lane") or _key_column(c)


def affordances(name: str, opts: dict, form: dict, c: dict) -> tuple[dict, dict]:
    comp = cat.components()[name]
    emit: dict = {}
    keeps = set(form.get("keeps") or [])
    for e in comp["affordances"]["emits"]:
        d = {"key": _key_column(c), "lane": _lane_column(c)}.get(e["dim"], e["dim"])
        if not d:
            continue
        ok = e["gesture"] in keeps if form.get("keeps") is not None else True
        if e.get("needs") == "option legend end":
            ok = ok and opts.get("legend") == "end"
        if e.get("needs") == "form whole":
            ok = ok and form["id"] == "whole"
        if name == "time-chart" and e["gesture"] == "drag":
            ok = form["id"] == "whole"                         # (only the whole chart has an axis to drag across)
        emit[d] = int(bool(ok))
    acc: dict = {}
    if "time" in comp["affordances"]["accepts"]:
        acc["time"] = 1
    if "attribute" in comp["affordances"]["accepts"]:
        for x in c.get("column") or []:
            acc[str(x.get("name"))] = 1
        for d in (c.get("dims") or {}):
            acc[str(d)] = 1
        if c.get("shape") == "series":
            acc["series"] = 1
        if c.get("shape") in ("graph",):
            acc["node"] = 1
    return emit, acc


# ---- the renderings

def _rid(name: str, opts: dict, form: str) -> str:
    o = ",".join(f"{k}={str(x).lower()}" for k, x in sorted(opts.items()))
    return f"{name}{'[' + o + ']' if o else ''}:{form}"


def _empty(c: dict, named: str | None, band: str) -> list[dict]:
    """An empty answer: one rendering, its component's words for nothing (the one the query named, else the first that
    draws its shape), conveying nothing."""
    names = [n for n in cat.components() if cat.accepts(n, {**c, "empty": False})[0]]
    name = named if named in cat.components() else (names[0] if names else "document")
    h = round(v.body_top({}) + v.LINE + v.BODY_PAD, 2)
    spans = list(range(1, 13))
    return [{"id": _rid(name, {}, "empty"), "component": name, "options": {}, "form": "empty", "wmin": 1, "wmax": 12,
             "H": {w: h for w in spans}, "legible": {w: 1 for w in spans}, "why": {}, "conv": {k: 0.0 for k in KINDS},
             "emit": {}, "acc": {}, "sized": "exact", "said": "nothing to draw: its words for nothing, in grey"}]


def renderings(c: dict, named: str | None = None, band: str = "wide", built_only: bool = True) -> list[dict]:
    """Every legal rendering of an answer with characteristics ``c`` (MODEL.md §2 ``R_p``), each with its constants.
    ``named``: the component the candidate's query named (``as stat``), used only for an empty answer's words."""
    if c.get("shape") in ("error", "unknown", None):
        return []
    if c.get("empty"):
        return _empty(c, named or c.get("panel"), band)
    out: list[dict] = []
    spans = range(1, cat.catalogue()["grid"]["columns"] + 1)
    for name, comp in cat.components().items():
        if not cat.accepts(name, c)[0]:
            continue
        tol = comp["size"].get("tolerance")
        for opts in option_sets(name, c):
            by: dict = {}
            for w in spans:
                px = cat.grid_px(w, band)
                if px <= 0:
                    continue
                for f in cat.forms_at(name, opts, c, px, built_only):
                    by.setdefault(f["id"], []).append((w, f))
            for fid, at in by.items():
                ws = [w for w, _ in at]
                f0 = at[-1][1]
                emit, acc = affordances(name, opts, f0, c)
                out.append({
                    "id": _rid(name, opts, fid), "component": name, "options": opts, "form": fid,
                    "wmin": min(ws), "wmax": max(ws),
                    "H": {w: f["height"] for w, f in at},
                    "legible": {w: int(f["legible"]) for w, f in at},
                    "why": {w: f["why"] for w, f in at if f["why"]},
                    "conv": conveys(name, opts, f0, c),
                    "emit": emit, "acc": acc,
                    "sized": "exact" if tol is not None and tol <= 2 else "estimate",
                    "said": f0.get("said", ""),
                })
    return out


def instance(candidates: list[dict], band: str = "wide", built_only: bool = True) -> list[dict]:
    """A page's candidates (each ``{id, query, chars}``, ``named`` optional) with their renderings: the generator's
    half of the instance MODEL.md §2 describes (the groups, scopes and page constants are step 3's)."""
    return [{**p, "renderings": renderings(p["chars"], p.get("named"), band, built_only)} for p in candidates]
