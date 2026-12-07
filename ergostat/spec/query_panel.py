"""The ``query`` panel kind, folded into the Design Bible's components (2026-11-30, D9, for the owner's review): a
chart family (``form:``) is a component kind now, its queries the component's ``query:`` and its options the
component's ``draw:``. A dashboard that still names ``panel: query`` is a model error that says the panel to write
(``as_component``, written as YAML by ``flow``); a draft the page kept with its queries is kept as that component
(numbers/display.py)."""

from __future__ import annotations

import json
import re

# each chart family (the old FORMS, and the old area, stacked, step, bars and hbar) → the component that draws it now,
# and its ``draw.form`` where the component draws several (xy: scatter, phase portrait, a line over a number;
# frequency: Bode, Nyquist, pole-zero; distribution: histogram, box)
FAMILY_KIND: dict[str, tuple[str, str | None]] = {
    "line": ("time-chart", None), "area": ("time-chart", None), "stacked": ("time-chart", None),
    "step": ("time-chart", None), "bar": ("bars", None), "bars": ("bars", None), "hbar": ("bars", None),
    "stat": ("stat", None), "table": ("table", None), "graph": ("graph", None),
    "scatter": ("xy", "scatter"), "phase": ("xy", "phase"),
    "histogram": ("distribution", "histogram"), "box": ("distribution", "box"),
    "heatmap": ("heatmap", None), "candlestick": ("candlestick", None),
    "bode": ("frequency", "bode"), "nyquist": ("frequency", "nyquist"), "pole-zero": ("frequency", "pole-zero"),
}
_TEXT = {"promql": "promql", "ergostat": "promql", "sql": "sql", "model": "model"}
_OWN = ("id", "label", "hidden")


def _over_time(queries: list) -> bool:
    """Whether a chart's queries answer values over time (a time chart draws them), not by a category or a number
    (bars, or a line over a number)."""
    for q in queries:
        if not isinstance(q, dict):
            continue
        x = q.get("x")
        if isinstance(x, dict) and x.get("type") not in (None, "time"):
            return False
        src, text = _TEXT.get(str(q.get("source"))), str(q.get("text") or "")
        if src == "sql" and not re.search(r"\bas\s+time\b|^\s*select\s+time\b", text, re.I):
            return False
        if src == "model" and not re.search(r"\|\s*as\s+series\b", text):
            return False
    return True


def _entry(q: dict, unit: str | None, kind: str) -> dict:
    """One of a query panel's queries as an entry of a component's ``query:``: text in its source's language under
    that source's name (a SQL query's page words read by its :WORDs, never written beside it), a generator's keys as
    written; its label the series' name, its unit the panel's."""
    src = _TEXT.get(str(q.get("source")))
    out: dict = {"id": str(q["id"])} if q.get("id") is not None else {}
    if src and isinstance(q.get("text"), str):
        out[src] = q["text"]
        params = q.get("params") if isinstance(q.get("params"), dict) else {}
        kept = {k: v for k, v in params.items() if not (src == "sql" and isinstance(v, str) and v.startswith("$"))}
        if kept:
            out["params"] = kept
        if src == "model" and q.get("agg") is not None:
            out["agg"] = q["agg"]
    else:
        out.update({k: v for k, v in q.items() if k not in _OWN})
    if q.get("hidden"):
        out["hidden"] = True
    if q.get("label"):
        out["name"] = q["label"]
    if unit and kind == "time-chart":
        out["unit"] = unit
    return out


# a family's option → the time chart's (its style words: a line's style, fill and points)
_LINE_STYLE = {"linear": "line", "smooth": "smooth", "step-after": "step", "step-before": "step", "step-middle": "step"}


def _draw(kind: str, form: str, family: str | None, options: dict, over_time: bool) -> dict:
    """A query panel's ``options`` as the component's ``draw:``: those it takes, by the same name, its style words
    the time chart's."""
    from .dashboards import DRAW
    o = dict(options)
    if form == "area" or form == "stacked":
        o.setdefault("fill", "area")
    if form == "stacked" or form == "bars":
        o.setdefault("stack", "stacked")
    if form == "step":
        o.setdefault("style", "step-after")
    if kind == "time-chart":
        style = "bars" if form in ("bar", "bars") else "area" if o.get("fill") in ("area", "gradient") \
            else _LINE_STYLE.get(str(o.get("style") or "linear"), "line")
        out = {"style": style} if style != "line" or o.get("style") else {}
        if o.get("points") == "always" and style != "bars":
            out["points"] = "always"
        for k in ("stack", "nulls", "width"):
            if o.get(k) not in (None, "none", "gap"):
                out[k] = o[k]
        return out
    out = {"form": family} if family else {}
    taken = {} if kind in ("stat", "table") else DRAW.get(kind, {})   # (theirs: _shown, by their own words)
    # (a family's on and off: the component's flags, as YAML reads true and false)
    out.update({k: {"on": True, "off": False}.get(v, v) if taken[k][0] == "flag" else v
                for k, v in o.items() if k in taken and k != "form"})
    return out


def _shown(kind: str, display: dict, options: dict) -> dict:
    """A query panel's ``display`` (and a stat's or a table's own options) as the component's: a threshold the time
    chart's band (its words the threshold's label), its scale and legend; a stat's value over the window its reduce;
    a table's columns of each series."""
    out: dict = {}
    if kind == "time-chart":
        th = [t for t in display.get("thresholds") or [] if isinstance(t, dict) and t.get("value") is not None]
        if th:
            out["band"] = {"value": th[0]["value"], **({"label": th[0]["label"]} if th[0].get("label") else {})}
        y = display.get("y") if isinstance(display.get("y"), dict) else {}
        if {k: y[k] for k in ("min", "max") if y.get(k) is not None}:
            out["y"] = {k: y[k] for k in ("min", "max") if y.get(k) is not None}
        if display.get("legend") is True:
            out["legend"] = "below"
    if kind == "stat" and options.get("value") in ("avg", "min", "max", "sum"):
        out["reduce"] = options["value"]
    if kind == "table" and isinstance(options.get("columns"), list):
        out["columns"] = ["series", *[c for c in options["columns"] if c in ("last", "avg", "min", "max")]]
    return out


def as_component(x: dict) -> dict:
    """A query panel (``{panel: query, form, options, queries, display}``) as the component that draws it now."""
    form = str(x.get("form") or "line")
    queries = [q for q in x.get("queries") or [] if isinstance(q, dict)]
    over = _over_time(queries)
    kind, family = FAMILY_KIND.get(form, ("time-chart", None))
    if kind == "bars" and over:                      # (bars over time: the time chart's bars)
        kind = "time-chart"
    if kind == "time-chart" and form == "line" and not over:   # (a line over a number: the XY's line)
        kind, family = "xy", "line"
    display = x.get("display") if isinstance(x.get("display"), dict) else {}
    unit = display.get("unit") if isinstance(display.get("unit"), str) and display.get("unit") else None
    out: dict = {"panel": kind}
    for k in ("title", "note", "size", "fit", "quiet", "none_is_answer", "tall", "on", "axis", "repeat"):
        if x.get(k) not in (None, "", False):
            out[k] = x[k]
    entries = [_entry(q, unit, kind) for q in queries]
    out["query"] = entries[0] if len(entries) == 1 and "id" not in queries[0] else entries
    draw = _draw(kind, form, family, x.get("options") if isinstance(x.get("options"), dict) else {}, over)
    from .dashboards import DRAW
    if unit and kind != "time-chart" and "unit" in DRAW.get(kind, {}):
        draw["unit"] = unit
    draw.update(_shown(kind, display, x.get("options") if isinstance(x.get("options"), dict) else {}))
    if draw:
        out["draw"] = draw
    return out


_BARE = re.compile(r"^[A-Za-z_$][\w.$/-]*$")


def flow(v) -> str:
    """A value as YAML in flow style, as the model's errors write a panel: {panel: bars, query: {sql: "..."}}."""
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k}: {flow(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(flow(x) for x in v) + "]"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return v if _BARE.match(v) and v not in ("true", "false", "null", "yes", "no") else json.dumps(v)
    return json.dumps(v)
