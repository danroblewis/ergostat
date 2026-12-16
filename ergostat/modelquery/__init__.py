"""The model query, ergostat's fourth source (NOTES.md, *Four sources*; the Design Bible D7;
docs/bible/proposals/model-query.md): a graph query over the model, written as text, that writes the PromQL, SQL and
event queries its answer needs, asks them, and answers in one of the Bible's data shapes.

- graph.py: the model's graph (5.1), built once a model load;
- parse.py: the grammar (5.3 and section 12), errors with where they are;
- select.py: the selecting steps, ``where`` on parts, the stubs a cut leaves;
- rows.py: the readings of each part in their three classes, and the expand steps;
- ask.py: what it asks of PromQL, SQL and the record, kept in ``compiled``;
- answer.py: the pipeline, and one handler a data shape (``as``);
- complete.py: what the editor completes (the model's words) and checks as it is typed.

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
    (section 7): its ``system`` the start, ``around`` (``loop/NAME``: ``goal NAME``), ``item``, ``materialization``,
    ``open`` and ``internal=hide`` steps, ``view`` its ``as``. ``model``: to name ``around``'s part by its kind; with it,
    any other page's address is its page's slice (``/tasks/goals/X``: ``tasks | goal X``, docs/proposals/model-algebra.md
    12.6: slices.py)."""
    u = urlsplit(address or "")
    q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
    segs = [s for s in u.path.split("/") if s]
    if model is not None and not (segs and segs[-1] in ("diagrams", "diagram")) and not q.get("view"):
        from .slices import slice_of_address           # (any other page: its $slice, 12.6)
        got = slice_of_address(getattr(model, "spec", None), u.path or "/")
        if got is not None:
            return got
    start = system or q.get("system") or (segs[-2] if len(segs) >= 2 and segs[-1] in ("diagrams", "diagram") else "")
    steps = [start if start and not start.startswith("$") else start or "all"]
    view = q.get("view") or "dynamics"
    narrowed = any(q.get(k) for k in ("around", "item", "materialization", "materializations"))
    if steps[0] == "all" and q.get("internal") != "hide" and not narrowed:
        steps[0] = "(all; ergostat)"           # (the address drew ergostat's own too; all leaves them out: 2026-12-16)
    elif q.get("internal") == "hide" and steps[0] != "all":
        steps.append("drop internal")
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
    elif q.get("materialization"):
        steps.append(f"materialization {_name(q['materialization'])}")
    if view == "process" and q.get("materializations"):
        steps += [f"materialization {_name(k)}" for k in q["materializations"].split(",") if k][:1]
    if q.get("open") is not None and view != "process":
        opened = [x for x in q["open"].split(",") if x and x != "-"]
        steps.append("open all" if "*" in opened else f"open {', '.join(map(_name, opened))}" if opened else "fold all")
    steps.append("as " + {"blocks": "control", "process": "process"}.get(view, "dynamics"))
    return " | ".join(steps)


def check(model, text: str) -> str | None:
    """Why a model query written in a panel cannot be read, or names what the model does not have; None when it can.
    Variables are not looked up here (their values come with each request). The editor's check as typed (complete.py
    ``problem``), its place said in words."""
    from .complete import problem
    got = problem(model, text)
    return None if got is None else f"{got['reason']} (at character {got['at'][0] + 1})"
