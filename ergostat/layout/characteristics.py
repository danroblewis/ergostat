"""The data characteristics of a model query's answer (docs/solver/MODEL.md §1.4): facts, measured, never guessed.

The page's generator (docs/solver/GENERATOR.md) asks each candidate's query and reads its answer here before anything
is chosen: which Bible shape it is, how many of each thing it holds, over what time and at what resolution, the range
and unit of each measure, whether it is empty, how many of its values are off or a warning, how long its words are,
and how fast it changes. The size functions (catalogue.py) and the legality of each rendering (generator.py) read only
these facts, so a rendering is priced on the answer it would draw.

``characteristics(answer)`` takes the JSON a model query answers (modelquery/answer.py; ``GET /api/query``'s result)
and returns a plain dict (JSON-safe: numbers, strings, lists, dicts). Pure, standard library only, cheap: one pass
over the answer. What every answer has:

- ``shape``: the Bible's shape (series, table, pivot, distribution, graph, points, response, dynamics, control,
  process, schema, log, document; ``error`` when the query failed) and ``panel`` (the kind the query named, ``as stat``);
- ``profiles``: the column profiles a table plays (Bible §2 S2: stat, spans, points, ranges, steps, actions);
- ``empty``: nothing to draw (no row, no value in any series, no node, no event, no text);
- ``states``: ``{"off": n, "warning": n}``, the values the page draws red or amber (``LEVEL``);
- ``count``: the shape's own count (rows, series, nodes, events, fields, characters), for a quick read.

and, by shape, the cardinalities (``rows``, ``columns``, ``dims`` with each one's distinct values, ``series``,
``points``, ``nodes``, ``edges``, ``layers``, ``breadth``, ``loops``, ``lanes``, ``spans``), ``time`` (``from``, ``to``,
``span`` and ``step`` in seconds, ``points``), ``measures`` (each one's ``min``, ``max``, ``unit``, ``kind``), ``text``
(each column's characters: ``max``, ``p90``, ``mean``) and ``volatility`` (each series' coefficient of variation and the
times its value changed, per hour of its span). The browser does not need these yet (the page's solver reads its own
``AnswerFacts``); when it does, a TS mirror is held equal to this by a test, as the vocabulary is."""

from __future__ import annotations

import json
import math

# The words the page draws red (bad) or amber (warn): ergostat's own (show.py STATUS_STYLE, the goal's words, SPEC §8),
# and a run's or a block's failure (modelquery/candidates.py RUN_COLS: `off: failed`). Read only from the columns that
# say a state (STATE_COLUMNS) and from a `level` column; never from free text.
LEVEL = {"stuck": "off", "off": "off", "bad": "off", "failed": "off", "failing": "off",
         "correcting": "warning", "missed": "warning", "open": "warning", "stale": "warning", "warn": "warning"}
STATE_COLUMNS = ("state", "status", "word", "level", "outcome", "health", "group")
# (a state column's "open" is an item's ordinary state, not a warning: only a goal's or a loop's words are read there)
GOAL_ONLY = {"open", "stale"}

SHAPES = ("series", "table", "pivot", "distribution", "graph", "points", "response", "dynamics", "control", "process",
          "schema", "log", "document")
DRAWINGS = ("dynamics", "control", "process")


def _num(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    return None


def _chars(v, typ: str = "") -> int:
    """The characters a value takes as plain text: a number to three decimals at most, a time as "12 min ago" (10), a
    duration as "1 h 2 min" (8 at most), a list its items joined by ", ", a series cell none (a sparkline), JSON its
    text."""
    if v is None:
        return 0
    if typ == "series" or (isinstance(v, dict) and "values" in v and typ != "json"):
        return 0
    if typ == "time":
        return 10
    if typ == "duration":
        return min(8, len(f"{_num(v) or 0:.0f}") + 2)
    if isinstance(v, bool):
        return len(str(v).lower())
    if isinstance(v, (int, float)):
        x = float(v)
        if not math.isfinite(x):
            return 1
        return len(f"{x:.3f}".rstrip("0").rstrip(".")) if x != int(x) else len(str(int(x)))
    if isinstance(v, list):
        return len(", ".join(str(x) for x in v))
    if isinstance(v, dict):
        return len(json.dumps(v, default=str))
    return len(str(v))


# (the advance of each printable ASCII letter of the page's body text, in thousandths of an em: system-ui at 14 px,
# measured in Chromium (canvas measureText, 2026-12-07). A letter outside it counts as the widest lower-case letter's
# 0.6 em. A text's width in the page's average letters (vocabulary.CHAR, 0.5 em): a column of ids such as
# "ergostat.fault/accept-all/ladder/route-ticket" is 279 px drawn, 315 counted at 7 px a letter (a phone's table of
# the open fault was judged 8 px too wide and drawn nowhere), and a column of digits is wider than counted)
ADVANCE = [int(x) for x in "271,300,467,619,619,915,701,286,371,371,461,619,286,461,286,294,619,453,593,616,633,607,626,577,628,626,286,286,619,619,619,502,907,663,646,705,716,585,562,736,731,257,527,648,557,863,731,761,625,761,643,626,623,727,663,957,668,645,651,371,294,371,619,536,489,541,604,549,604,561,351,599,578,236,236,532,242,859,573,580,600,599,379,503,353,573,531,764,514,532,528,371,248,371,619,".rstrip(",").split(",")]
OTHER_EM = 0.6


def _letters(v, typ: str = "") -> float:
    """A value's plain text (as ``_chars`` counts it) as wide as how many average letters (0.5 em)."""
    if v is None or typ == "series" or (isinstance(v, dict) and "values" in v and typ != "json"):
        return 0.0
    if typ == "time":
        text = "12 min ago"
    elif isinstance(v, bool):
        text = str(v).lower()
    elif typ == "duration" or isinstance(v, (int, float)):
        text = "8" * _chars(v, typ)               # (digits: every digit as wide as the others, a point counted as one)
    elif isinstance(v, list):
        text = ", ".join(str(x) for x in v)
    elif isinstance(v, dict):
        text = json.dumps(v, default=str)
    else:
        text = str(v)
    em = sum(ADVANCE[ord(c) - 32] / 1000 if 32 <= ord(c) < 127 else OTHER_EM for c in text)
    return round(em / 0.5, 1)


def _p90(xs: list[float]) -> float:
    if not xs:
        return 0
    s = sorted(xs)
    return s[min(len(s) - 1, int(math.ceil(0.9 * len(s))) - 1)]


def _text_stats(xs: list[int]) -> dict:
    return {"max": max(xs) if xs else 0, "p90": _p90(xs), "mean": round(sum(xs) / len(xs), 1) if xs else 0}


def _range(xs: list[float]) -> dict:
    return {"min": min(xs), "max": max(xs)} if xs else {"min": None, "max": None}


def _volatility(values: list, span_s: float) -> dict:
    """The coefficient of variation (sd over |mean|; None when the mean is 0 or fewer than two values) and the times
    the value changed between consecutive readings, also per hour of the span."""
    xs = [x for x in (_num(v) for v in values) if x is not None]
    out: dict = {"n": len(xs), "cv": None, "changes": 0, "changes_per_hour": 0.0}
    if len(xs) >= 2:
        m = sum(xs) / len(xs)
        sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))
        out["cv"] = round(sd / abs(m), 4) if m else (0.0 if sd == 0 else None)
        out["changes"] = sum(1 for a, b in zip(xs, xs[1:]) if a != b)
        if span_s > 0:
            out["changes_per_hour"] = round(out["changes"] * 3600 / span_s, 2)
    return out


def _level_of(column: str, v) -> str | None:
    if not isinstance(v, str):
        return None
    w = v.strip().lower()
    if column != "level" and column not in ("word", "status") and w in GOAL_ONLY:
        return None
    return LEVEL.get(w)


def _states_of_rows(columns: list[dict], rows: list) -> dict:
    """Rows whose state says off or warning (a row counted once, its worst)."""
    idx = [(i, str(c.get("name"))) for i, c in enumerate(columns) if str(c.get("name")) in STATE_COLUMNS]
    off = warn = 0
    for r in rows:
        if not isinstance(r, (list, tuple)):
            continue
        got = {_level_of(n, r[i]) for i, n in idx if i < len(r)}
        if "off" in got:
            off += 1
        elif "warning" in got:
            warn += 1
    return {"off": off, "warning": warn}


def _states_of_loops(a: dict) -> dict:
    """A drawing's loops' words (stuck: off; correcting, missed: a warning) and a graph's nodes' health (bad, warn).
    Never the answer's ``attention`` list: that is the whole model's, not this drawing's parts'."""
    off = warn = 0
    loops = a.get("loops")
    if isinstance(loops, dict):
        for lp in loops.values():
            w = LEVEL.get(str((lp or {}).get("word") or "").lower()) if isinstance(lp, dict) else None
            off += w == "off"
            warn += w == "warning"
    nodes = a.get("nodes")
    if isinstance(nodes, dict):
        for h in nodes.get("health") or []:
            w = LEVEL.get(str(h or "").lower())
            off += w == "off"
            warn += w == "warning"
    return {"off": off, "warning": warn}


def _layers(ids: list, edges: list[tuple]) -> tuple[int, int]:
    """Layers and breadth of a drawing laid out left to right: each node's layer its longest path from a source,
    back edges (those closing a cycle, found depth first) left out; breadth the most nodes in one layer."""
    if not ids:
        return 0, 0
    out: dict = {i: [] for i in ids}
    for s, t in edges:
        if s in out and t in out and s != t:
            out[s].append(t)
    colour, back = {}, set()
    for root in ids:                                  # (iterative DFS: a cycle's closing edge is a back edge)
        if root in colour:
            continue
        stack = [(root, iter(out[root]))]
        colour[root] = 1
        while stack:
            n, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                colour[n] = 2
                stack.pop()
            elif colour.get(nxt) == 1:
                back.add((n, nxt))
            elif nxt not in colour:
                colour[nxt] = 1
                stack.append((nxt, iter(out[nxt])))
    indeg = {i: 0 for i in ids}
    for s, ts in out.items():
        for t in ts:
            if (s, t) not in back:
                indeg[t] += 1
    layer = {i: 0 for i in ids}
    q = [i for i in ids if indeg[i] == 0]
    while q:
        n = q.pop()
        for t in out[n]:
            if (n, t) in back:
                continue
            layer[t] = max(layer[t], layer[n] + 1)
            indeg[t] -= 1
            if indeg[t] == 0:
                q.append(t)
    per: dict = {}
    for v in layer.values():
        per[v] = per.get(v, 0) + 1
    return max(layer.values()) + 1, max(per.values())


# ---- by shape

def _series(a: dict) -> dict:
    ss = [s for s in a.get("series") or [] if isinstance(s, dict)]
    times = [t for t in (a.get("times") or []) if _num(t) is not None]
    step = _num(a.get("step"))
    span = (times[-1] - times[0]) if len(times) > 1 else 0.0
    measures, vol, kinds = [], [], {}
    for s in ss:
        vs = [x for x in (_num(v) for v in s.get("values") or []) if x is not None]
        r = _range(vs)
        k = s.get("kind") or s.get("role")
        if k:
            kinds[k] = kinds.get(k, 0) + 1
        measures.append({"name": str(s.get("name")), "unit": s.get("unit") if s.get("unit") is not None else a.get("unit"),
                         "kind": k, **r, "points": len(vs)})
        vol.append({"name": str(s.get("name")), **_volatility(s.get("values") or [], span)})
    candles = any(isinstance(s.get("close"), list) for s in ss)
    roles = sorted({str(s.get("role")) for s in ss if s.get("role") in ("input", "output", "lo", "hi")})
    filled = [m for m in measures if m["points"]]
    lo = min((m["min"] for m in filled), default=None)
    hi = max((m["max"] for m in filled), default=None)
    # (a count of rows by time that is zero in every bucket counted nothing: none of its rows is in the window, an
    #  empty answer as the same rows' list in the window is, not a line along zero)
    counted = [m for m in filled if m["kind"] != "count" or m["max"] != 0 or m["min"] != 0]
    return {"series": len(ss), "points": max((m["points"] for m in measures), default=0),
            "time": {"from": times[0] if times else None, "to": times[-1] if times else None, "span": span,
                     "step": step, "points": len(times)},
            "measures": measures, "range": {"min": lo, "max": hi}, "kinds": kinds, "roles": roles, "candles": candles,
            "units": sorted({str(m["unit"]) for m in measures if m["unit"]}),
            "volatility": vol, "empty": not counted, "count": len(ss),
            "text": {"names": _text_stats([len(str(s.get("name") or "")) for s in ss])},
            "states": {"off": 0, "warning": 0}}


def _profiles(cols: list[dict]) -> list[str]:
    """The column profiles a table plays (Bible §2 S2), from its columns' roles and names alone."""
    names = {str(c.get("name")) for c in cols}
    roles = {str(c.get("role")) for c in cols if c.get("role")}
    out = []
    if {"start", "end"} <= (roles | names) and ({"lane", "label", "id"} & (roles | names)
                                               or any(c.get("type") == "text" for c in cols)):
        out.append("spans")
    if {"lo", "hi"} <= roles or {"lo", "hi"} <= names:
        out.append("ranges")
    if "actions" in roles or "verbs" in names or ({"id", "fields"} <= names):
        out.append("actions")
    if {"n", "step", "status"} <= names:
        out.append("steps")
    if {"x", "y"} <= names:
        out.append("points")
    nums = [c for c in cols if c.get("type") in ("number", "duration", "share")]
    if nums and len(cols) <= 4:
        out.append("stat")
    return out


BLANK = ("", "-", "–", "—", "[]", "{}")   # a cell that holds no value, as an answer writes it


def _table(a: dict) -> dict:
    cols = [c if isinstance(c, dict) else {"name": str(c)} for c in a.get("columns") or []]
    rows = [r for r in a.get("rows") or [] if isinstance(r, (list, tuple))]
    out_cols, dims, measures = [], {}, []
    seen: list[list] = []
    times: list[float] = []
    for i, c in enumerate(cols):
        name, typ = str(c.get("name")), str(c.get("type") or "")
        vals = [r[i] if i < len(r) else None for r in rows]
        present = [v for v in vals if v is not None and v != ""]
        try:
            distinct = len({json.dumps(v, sort_keys=True, default=str) for v in present})
        except TypeError:
            distinct = len(present)
        info = {"name": name, "type": typ, "role": c.get("role"), "distinct": distinct, "nulls": len(vals) - len(present),
                "chars": _text_stats([_chars(v, typ) for v in vals]),
                "letters": _text_stats([_letters(v, typ) for v in vals])}
        if c.get("unit"):
            info["unit"] = c["unit"]
        if present and all(isinstance(v, str) and (v.startswith("/") or v.startswith("http://")
                                                   or v.startswith("https://")) for v in present):
            info["address"] = True            # (each value a page's address: the page's template, not data to read)
        nums = [x for x in (_num(v) for v in present) if x is not None]
        if typ in ("number", "duration", "share", "time") and nums:
            info.update(_range(nums))
        if typ == "time":
            times += nums
        if typ in ("text", "bool") or c.get("role") in ("dim", "lane", "category"):
            dims[name] = distinct
        if typ in ("number", "duration", "share") and c.get("role") not in ("dim",):
            measures.append({"name": name, "unit": c.get("unit"), "kind": typ, **_range(nums)})
        if rows and all(v is None or (isinstance(v, (list, tuple, dict)) and not v)
                        or (isinstance(v, str) and v.strip() in BLANK) for v in vals):
            info["blank"] = True              # (no value in any row: a column of dashes)
        elif rows:
            if distinct == 1 and not info["nulls"] and isinstance(present[0], (str, int, float, bool)):
                info["one"] = present[0]      # (one value in every row: said once, generator.said_once)
            same = next((o["name"] for o, ov in zip(out_cols, seen) if ov == vals), None)
            if same is not None:
                info["same_as"] = same        # (every row's value the same as an earlier column's: first == last)
            else:                             # (an earlier column that is this one qualified, "block.deploy-feed" beside
                for o, ov in zip(out_cols, seen):     # "deploy-feed": the earlier says nothing more than this one,
                    # unless its qualifier tells rows apart this one does not: "process:routed-ticket" and
                    # "lifecycle:routed-ticket" are two scopes of one name, the scopes table drew "routed-ticket" twice)
                    if not o.get("same_as") and len({str(x) for x in ov}) <= len({str(x) for x in vals}) and all(isinstance(a_, str) and isinstance(b_, str) and b_ and a_ != b_
                                                    and a_.endswith(("." + b_, ":" + b_, "/" + b_))
                                                    for a_, b_ in zip(ov, vals)):
                        o["same_as"] = name
        seen.append(vals)
        out_cols.append(info)
    prof = _profiles(cols)
    out = {"rows": len(rows), "total": a.get("total") if isinstance(a.get("total"), int) else len(rows),
           "columns": len(cols), "column": out_cols, "dims": dims, "measures": measures, "profiles": prof,
           "units": sorted({str(m["unit"]) for m in measures if m.get("unit")}),
           "states": _states_of_rows(cols, rows), "empty": not rows, "count": len(rows),
           "text": {c["name"]: c["chars"] for c in out_cols}}
    if times:
        out["time"] = {"from": min(times), "to": max(times), "span": max(times) - min(times), "step": None,
                       "points": len(times)}
    if "spans" in prof:
        names = [str(c.get("name")) for c in cols]
        lane = next((str(c.get("name")) for c in cols if c.get("role") == "lane"),
                    next((n for n in ("lane", "label", "id") if n in names),
                         next((str(c.get("name")) for c in cols if c.get("type") == "text"), None)))
        out["lane"] = lane
        # (a lane column the engine names (role lane): the page is given it (z3page span_cols) and draws its lanes)
        out["lane_role"] = any(c.get("role") == "lane" for c in cols)
        li = names.index(lane) if lane in names else None
        per: dict = {}
        for r in rows:
            k = r[li] if li is not None and li < len(r) else None
            per[str(k)] = per.get(str(k), 0) + 1
        out["lanes"] = len(per)
        out["spans"] = {"total": len(rows), "per_lane_max": max(per.values(), default=0)}
        out["lane_chars"] = max((len(k) for k in per), default=0)
    # (a table's series cells: each a short series, a sparkline: its volatility read the same way)
    vol = []
    for i, c in enumerate(cols):
        if c.get("type") == "series":
            for r in rows:
                cell = r[i] if i < len(r) else None
                if isinstance(cell, dict):
                    vs = cell.get("values") or []
                    vol.append({"name": c.get("name"), **_volatility(vs, (_num(cell.get("step")) or 0) * max(0, len(vs) - 1))})
    if vol:
        out["volatility"] = vol
    return out


def _pivot(a: dict) -> dict:
    t = _table(a)
    dims = [str(d.get("name")) for d in a.get("dims") or [] if isinstance(d, dict)]
    t["hierarchy"] = dims
    t["levels"] = len(dims)
    names = [str(c.get("name")) if isinstance(c, dict) else str(c) for c in a.get("columns") or []]
    at = [names.index(d) for d in dims if d in names]
    rows = [r for r in a.get("rows") or [] if isinstance(r, (list, tuple))]
    # (the groups at each level above the leaves: each a subtotal row when the pivot is drawn as a table)
    t["groups_per_level"] = [len({tuple(str(r[i]) for i in at[:k]) for r in rows}) for k in range(1, len(at))]
    return t


def _distribution(a: dict) -> dict:
    rows = a.get("rows") or []
    stats = a.get("stats") or {}
    n = int(a.get("n") or 0)
    return {"kind": a.get("kind"), "form": a.get("form"), "n": n, "nulls": int(a.get("nulls") or 0),
            "distinct": int(a.get("distinct") or 0), "bins": len(rows), "groups": len(a.get("series") or []),
            "measures": [{"name": str(a.get("of") or ""), "unit": a.get("unit") or None,
                          "min": _num(stats.get("min")), "max": _num(stats.get("max")), "kind": "distribution"}],
            "range": {"min": _num(stats.get("min")), "max": _num(stats.get("max"))},
            "empty": n == 0 and not rows, "count": n, "states": {"off": 0, "warning": 0}}


def _points(a: dict) -> dict:
    ss = [s for s in a.get("series") or [] if isinstance(s, dict)]
    xs = [x for s in ss for x in (_num(v) for v in s.get("xs") or []) if x is not None]
    ys = [y for s in ss for y in (_num(v) for v in s.get("values") or []) if y is not None]
    ts = [t for s in ss for t in (_num(v) for v in s.get("times") or []) if t is not None]
    x = a.get("x") or {}
    out = {"series": len(ss), "points": len(ys), "order": a.get("order"),
           "measures": [{"name": str(x.get("label") or "x"), "unit": x.get("unit") or None, "kind": "x", **_range(xs)},
                        {"name": "y", "unit": a.get("unit") or None, "kind": "y", **_range(ys)}],
           "empty": not ys, "count": len(ys), "states": {"off": 0, "warning": 0}}
    if ts:
        out["time"] = {"from": min(ts), "to": max(ts), "span": max(ts) - min(ts), "step": _num(a.get("step")),
                       "points": len(ts)}
    return out


def _response(a: dict) -> dict:
    f = a.get("frequency") or {}
    hz = [x for x in (_num(v) for v in f.get("hz") or []) if x is not None]
    poles, zeros = a.get("poles") or [], a.get("zeros") or []
    return {"has": list(a.get("has") or []), "points": len(hz), "range": _range(hz), "poles": len(poles),
            "zeros": len(zeros), "supported": a.get("supported", True) is not False,
            "empty": not hz and not poles and not zeros, "count": len(hz), "states": {"off": 0, "warning": 0}}


def _graph(a: dict) -> dict:
    n, e = a.get("nodes") or {}, a.get("edges") or {}
    ids = [str(x) for x in n.get("id") or []] if isinstance(n, dict) else []
    src = e.get("source") or [] if isinstance(e, dict) else []
    tgt = e.get("target") or [] if isinstance(e, dict) else []
    pairs = list(zip(map(str, src), map(str, tgt)))
    layers, breadth = _layers(ids, pairs)
    labels = n.get("label") or ids if isinstance(n, dict) else []
    nn = len(ids)
    return {"kind": a.get("kind"), "nodes": nn, "edges": len(pairs), "layers": layers, "breadth": breadth,
            "density": round(len(pairs) / (nn * (nn - 1)), 4) if nn > 1 else 0.0,
            "text": {"labels": _text_stats([len(str(x)) for x in labels])},
            "empty": nn == 0, "count": nn, "states": _states_of_loops(a)}


def _drawing(a: dict, shape: str) -> dict:
    nodes = [x for x in a.get("nodes") or [] if isinstance(x, dict)]
    edges = [x for x in a.get("edges") or [] if isinstance(x, dict)]
    ids = [str(x.get("id")) for x in nodes]
    pairs = [(str(x.get("source")), str(x.get("target"))) for x in edges]
    layers, breadth = _layers(ids, pairs)
    kinds: dict = {}
    for x in nodes:
        k = str(x.get("kind") or "")
        kinds[k] = kinds.get(k, 0) + 1
    loops = a.get("loops")
    # (the nodes whose count the drawing writes on them: a process map's "now N · N×", web/ui diagram/layout.ts)
    counted = sum(1 for x in nodes if _num(x.get("now")) is not None or _num(x.get("count")) is not None)
    # (the nodes whose value the drawing writes on them: a reference's setpoint (its fn's value, "unsolved-held <= 40"),
    # an output's and a stock's reading, which the page draws beside the symbol: a goal's value against its setpoint)
    valued = sum(1 for x in nodes if (x.get("fn") or {}).get("value") not in (None, "")
                 or str(x.get("kind") or "") in ("output", "stock") or _num(x.get("value")) is not None)
    out = {"nodes": len(nodes), "edges": len(edges), "layers": layers, "breadth": breadth, "node_kinds": kinds,
           "counted": counted, "valued": valued,
           "node_kind": {str(x.get("id")): str(x.get("kind") or "") for x in nodes},
           "loops": len(loops) if isinstance(loops, (dict, list)) else 0,
           "text": {"labels": _text_stats([len(str(x.get("label") or "")) for x in nodes])},
           "empty": not nodes, "count": len(nodes), "states": _states_of_loops(a)}
    if shape == "dynamics":
        out["causal_loops"] = len(a.get("causalLoops") or [])
    if shape == "control":
        out["rows"] = len(a.get("rows") or []) if isinstance(a.get("rows"), list) else 0
    if shape == "process":
        out["materializations"] = len(a.get("materializations") or [])
    if isinstance(a.get("drawn"), dict):                  # (its drawing as the page laid it out: drawnSize.ts w h rw rh)
        out["drawn"] = {k: a["drawn"][k] for k in ("w", "h", "rw", "rh") if isinstance(a["drawn"].get(k), int | float)}
    return out


def _log(a: dict) -> dict:
    ev = [x for x in a.get("events") or [] if isinstance(x, dict)]
    ts = [t for t in (_num(x.get("time")) for x in ev) if t is not None]
    types = {str(x.get("type")) for x in ev}
    items = {str(x.get("item")) for x in ev if x.get("item")}
    span = (max(ts) - min(ts)) if len(ts) > 1 else 0.0
    out = {"events": len(ev), "total": int(a.get("total") or len(ev)), "types": len(types), "items": len(items),
           "dims": {"type": len(types), "item": len(items), "source": len({str(x.get("source")) for x in ev})},
           "time": {"from": min(ts) if ts else None, "to": max(ts) if ts else None, "span": span, "step": None,
                    "points": len(ts)},
           "volatility": [{"name": "events", "n": len(ev), "cv": None, "changes": len(ev),
                           "changes_per_hour": round(len(ev) * 3600 / span, 2) if span > 0 else 0.0}],
           "text": {"type": _text_stats([len(str(x.get("type") or "")) for x in ev]),
                    "data": _text_stats([_chars(x.get("data")) for x in ev])},
           "profile": a.get("profile"), "empty": not ev, "count": len(ev),
           "states": {"off": sum(1 for x in ev if x.get("refused")), "warning": 0},
           "history": history_of(ev)}
    return out


def history_of(ev: list) -> dict:
    """Whether a log drawn with ``changes`` draws as an item's history (general.tsx LogBody: a work log, or one item's
    events some of which moved it or changed its fields; several items' events stay the table), and the field changes
    its events made, a small line each (itemParts.tsx ItemHistory; the page's lib/layout/facts.ts historyOf)."""
    work = any(x.get("row") for x in ev)
    one = len({x.get("item") for x in ev}) <= 1
    drawn = work or one and any("changes" in x or "move" in x for x in ev)
    return {"drawn": bool(drawn), "change_lines": sum(len(x.get("changes") or []) for x in ev) if drawn else 0}


def _document(a: dict) -> dict:
    fmt = a.get("format") or "text"
    if fmt == "fields":
        v = a.get("value") if isinstance(a.get("value"), dict) else {}
        if not v and a.get("rows"):                   # (a fields document of rows: its first row's)
            cols = [str(c.get("name")) for c in a.get("columns") or [] if isinstance(c, dict)]
            v = dict(zip(cols, a["rows"][0]))
        vals = [_chars(x) for x in v.values()]
        labels = [len(str(k)) for k in v]
        states = {"off": 0, "warning": 0}
        for k, x in v.items():
            lv = _level_of(str(k), x) if str(k) in STATE_COLUMNS else None
            if lv:
                states[lv] += 1
        return {"format": fmt, "fields": len(v), "chars": sum(vals), "label_chars": max(labels, default=0),
                "lines": len(v), "text": {"values": _text_stats(vals), "labels": _text_stats(labels)},
                "empty": not any(x is not None and x != "" for x in v.values()), "count": len(v), "states": states}
    text = str(a.get("text") or "")
    lines = text.splitlines()
    return {"format": fmt, "fields": 0, "chars": len(text), "lines": len(lines),
            "text": {"lines": _text_stats([len(x) for x in lines])}, "label_chars": 0,
            "empty": not text.strip(), "count": len(text), "states": {"off": 0, "warning": 0}}


def _schema(a: dict) -> dict:
    t = _table(a)
    t.update({"states_declared": len(a.get("states") or []), "fields": len(a.get("fields") or []),
              "items": int(a.get("items") or 0)})
    return t


def characteristics(answer: dict) -> dict:
    """The facts of one model query's answer (module doc). Never raises on a well-formed answer of any shape; an
    answer that is an error is ``{"shape": "error", "empty": True, "error": ...}``."""
    a = answer or {}
    if a.get("error"):
        return {"shape": "error", "error": str(a["error"]), "empty": True, "count": 0, "states": {"off": 0, "warning": 0},
                "profiles": []}
    shape = str(a.get("shape") or "")
    if shape == "" and a.get("kind") in ("dynamics", "blocks", "process") and isinstance(a.get("nodes"), list):
        shape = {"blocks": "control"}.get(a["kind"], a["kind"])
    if shape in ("series",):
        got = _series(a)
    elif shape == "table":
        got = _table(a)
    elif shape == "pivot":
        got = _pivot(a)
    elif shape == "schema":
        got = _schema(a)
    elif shape == "distribution":
        got = _distribution(a)
    elif shape == "points":
        got = _points(a)
    elif shape == "response":
        got = _response(a)
    elif shape == "graph":
        got = _graph(a)
    elif shape in DRAWINGS:
        got = _drawing(a, shape)
    elif shape == "log":
        got = _log(a)
    elif shape == "document":
        got = _document(a)
    else:
        return {"shape": shape or "unknown", "empty": True, "count": 0, "states": {"off": 0, "warning": 0},
                "profiles": [], "unknown": True}
    got.setdefault("profiles", [])
    out = {"shape": shape, **({"panel": a["panel"]} if a.get("panel") else {}), **got}
    return out
