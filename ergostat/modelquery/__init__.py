"""The model query, ergostat's fourth source (NOTES.md, *Four sources*; the Design Bible D7;
docs/bible/proposals/model-query.md): a graph query over the model, written as text, that writes the PromQL, SQL and
event queries its answer needs, asks them, and answers in one of the Bible's data shapes.

- graph.py: the model's graph (5.1), built once a model load;
- parse.py: the grammar (5.3 and section 12), errors with where they are;
- select.py: the selecting steps, ``where`` on parts, the stubs a cut leaves;
- rows.py: the readings of each part in their three classes, and the expand steps;
- ask.py: what it asks of PromQL, SQL and the record, kept in ``compiled``;
- answer.py: the pipeline, and one handler a data shape (``as``).

``GET /api/query`` asks one as ``{source: "model", text, vars, params}`` (query/engine.py)."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from .parse import QueryError, parse

__all__ = ["QueryError", "parse", "from_address", "check"]


def _name(v: str) -> str:
    """A value written into a query's text: a plain word as it is, anything else quoted."""
    import re
    return v if re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.\-/:@]*", v or "") else repr(v)


def from_address(address: str, system: str | None = None, model=None) -> str:
    """A Diagrams address (``/diagrams?view=blocks&around=…``, ``/SYSTEM/diagrams``) as the model query it is
    (section 7): its ``system`` the start, ``around`` (``loop/NAME``: ``goal NAME``), ``item``, ``projection``,
    ``open`` and ``internal=hide`` steps, ``view`` its ``as``. ``model``: to name ``around``'s part by its kind."""
    u = urlsplit(address or "")
    q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
    segs = [s for s in u.path.split("/") if s]
    start = system or q.get("system") or (segs[-2] if len(segs) >= 2 and segs[-1] in ("diagrams", "diagram") else "")
    steps = [start if start and not start.startswith("$") else start or "all"]
    view = q.get("view") or "dynamics"
    if q.get("internal") == "hide":
        steps.append("drop where internal")
    around = q.get("around")
    if around:
        kind, _, name = around.rpartition("/")
        if kind == "loop":
            steps.append(f"goal {_name(name)}")
        else:
            part = name
            if model is not None:
                from .graph import graph_of
                part = graph_of(model).find(name, ("stock", "auxiliary", "flow", "valve", "sensor", "controller")) or name
            depth = q.get("depth") or "1"
            steps.append(f"around {part if '.' in part else 'stock.' + _name(part)} within {int(depth) if depth.isdigit() else 1}")
    if q.get("item"):
        steps.append(f"item {_name(q['item'])}")
    elif q.get("projection"):
        steps.append(f"projection {_name(q['projection'])}")
    if view == "process" and q.get("projections"):
        steps += [f"projection {_name(k)}" for k in q["projections"].split(",") if k][:1]
    if q.get("open") is not None and view != "process":
        opened = [x for x in q["open"].split(",") if x and x != "-"]
        steps.append("open all" if "*" in opened else f"open {', '.join(map(_name, opened))}" if opened else "fold all")
    steps.append("as " + {"blocks": "control", "process": "process"}.get(view, "dynamics"))
    return " | ".join(steps)


def check(model, text: str) -> str | None:
    """Why a model query written in a panel cannot be read, or names what the model does not have; None when it can.
    Variables are not looked up here (their values come with each request)."""
    from .graph import graph_of
    from .parse import SHAPES
    try:
        q = parse(text)
    except QueryError as e:
        return f"{e.reason} (at character {e.at[0] + 1 if e.at else 1})"
    g = graph_of(model)
    spec = getattr(model, "spec", None)
    systems = set(getattr(spec, "systems", None) or ()) | set(model.system_names())
    if q.start.kind == "word" and q.start.text != "all" and q.start.text not in systems:
        return f"{q.start.text} is not a system of the model (its systems: {', '.join(sorted(systems)) or 'none'}; or all)"
    for s in q.steps:
        for v in s.args.get("parts") or ():
            if v.kind == "word" and v.text not in g.nodes:
                return f"{v.text} is not a part of the model (at character {v.at[0] + 1})"
        v = s.args.get("name")
        if v is not None and v.kind == "word" and s.name in ("goal", "projection", "budget") \
                and f"{s.name}.{v.text}" not in g.nodes:
            return f"{v.text} is not a {s.name} of the model (at character {v.at[0] + 1})"
        if s.name == "as" and s.args["shape"] not in SHAPES:
            return f"as {s.args['shape']}: not a data shape"
    return None
