"""What the model query's editor completes and checks as it is typed (docs/bible/proposals/model-query.md 5.8): the
model's words, from its graph (graph.py), as SQL's editor is given its views and their columns (query/fields.py).

- ``vocabulary(model)``: the systems a query starts from; the steps, grouped as the grammar groups them (select,
  expand, shape, as); the model's parts by kind, each with a few words beside it; what ``where`` tests and the values
  each property takes; the edge kinds ``along`` and ``drop edges`` take; and the data shapes ``as`` names.
- ``problem(model, text)``: why the text cannot be read, or names what the model does not have, with where it is
  (``at``: the first character and the one after the last), the reason the editor underlines; None when it can.
  Variables are not looked up (their values come with each request); a property a kind does not hold is said by the
  answer itself (``error_span`` from /api/query), as it depends on the parts the steps leave.
- ``follows(model, text, values)``: what may follow the text so far (GET /api/query/follows), so the editor offers
  only the steps and shapes that take the rows it gives: known from the steps alone (the kind of rows), or, where
  validity depends on the answer (``as document``: one row), from a count of the parts on the graph; otherwise the
  shape is offered with what it needs, and the step that narrows to it.

None reads the record or a store: the graph is built once a model load, so typing costs the same on a long run."""

from __future__ import annotations

from .graph import EDGE_KINDS, NODE_KINDS, graph_of
from .parse import EXPAND, PANELS, SELECT, SHAPE_STEPS, SHAPES, QueryError, parse
from .select import GOAL_STATES, PROPS

MOST_PARTS = 400               # a kind's parts offered, at most (a model of thousands still completes the first)
RUNGS = ("person", "ai", "narrow-ai", "decision", "program", "rule")
NAMED = {"goal": "goal", "projection": "projection", "budget": "budget", "loop": None, "item": None, "about": None}


def _detail(n) -> str:
    """The words beside a part in the completion list: what it is, in a few words."""
    p = n.props
    said = {"stock": p.get("unit"), "auxiliary": p.get("unit"), "parameter": p.get("unit"),
            "flow": "disturbance" if p.get("disturbance") else None, "block": p.get("rung"), "goal": p.get("hold"),
            "sensor": p.get("measures") and f"measures {p['measures']}", "valve": p.get("flow") and f"moves {p['flow']}",
            "controller": p.get("holds") and f"holds {p['holds']}"}.get(n.kind)
    return " · ".join(x for x in (n.kind, n.system, said) if x)


def systems_of(model) -> list[str]:
    spec = getattr(model, "spec", None)
    return sorted(set(getattr(spec, "systems", None) or ()) | set(model.system_names()))


def vocabulary(model) -> dict:
    g = graph_of(model)
    parts: dict[str, list[dict]] = {k: [] for k in NODE_KINDS}
    for n in sorted(g.nodes.values(), key=lambda x: x.name):
        if len(parts[n.kind]) < MOST_PARTS:
            parts[n.kind].append({"name": n.name, "detail": _detail(n)})
    systems = systems_of(model)
    values = {"kind": list(NODE_KINDS), "rung": list(RUNGS), "state": list(GOAL_STATES), "internal": [],
              "inferred": [], "in": systems, "scope": systems, "system": systems, "name": [], "id": []}
    return {"systems": systems, "steps": {"select": list(SELECT), "expand": list(EXPAND), "shape": list(SHAPE_STEPS),
                                          "as": ["as"]},
            "shapes": list(SHAPES), "panels": dict(PANELS), "edges": list(EDGE_KINDS), "kinds": list(NODE_KINDS),
            "props": {p: values.get(p, []) for p in PROPS}, "parts": {k: v for k, v in parts.items() if v}}


def problem(model, text: str) -> dict | None:
    """``{"reason", "at"}``: the first thing wrong with the text, where it is; None when the model has all it names."""
    try:
        q = parse(text)
    except QueryError as e:
        return {"reason": e.reason, "at": list(e.at or (0, 0))}
    g = graph_of(model)
    systems = set(systems_of(model))
    if q.start.kind == "word" and q.start.text != "all" and q.start.text not in systems:
        return {"reason": f"{q.start.text} is not a system of the model (its systems: "
                          f"{', '.join(sorted(systems)) or 'none'}; or all)", "at": list(q.start.at)}
    for s in q.steps:
        for v in s.args.get("parts") or ():
            if v.kind == "word" and v.text not in g.nodes:
                return {"reason": f"{v.text} is not a part of the model", "at": list(v.at)}
        v = s.args.get("name")
        kind = NAMED.get(s.name)
        if v is not None and v.kind == "word" and kind and f"{kind}.{v.text}" not in g.nodes:
            return {"reason": f"{v.text} is not a {kind} of the model", "at": list(v.at)}
        named = s.args.get("systems")
        if isinstance(named, list):
            for v in named:
                if v.kind == "word" and v.text not in systems:
                    return {"reason": f"{v.text} is not a system of the model", "at": list(v.at)}
    return None


# ---- what may follow the text so far (the owner's 2026-11-30: "would not suggest things that are invalid")
# Each expand step: the rows it follows (None: the parts, before any rows) and the kind of rows it makes, as
# answer._expand reads them.
_PARTS = frozenset({None})
_ITEMS = frozenset({"items"})
EXPANDS: dict[str, tuple[frozenset, str]] = {
    **{s: (_PARTS, s) for s in ("states", "moves", "items", "kinds", "counted", "funnel", "parts", "decisions",
                                "crossings", "alarms", "proposals", "costs", "loops", "runs", "made", "compared", "definition", "attention",
                                "inbox",
                                "assist", "questions")},   # (assist, questions: an Inbox entry's, item $item)
    "fields": (frozenset({None, "items"}), "fields"), "steps": (frozenset({None, "items"}), "steps"),
    "sessions": (frozenset({None, "items"}), "sessions"),
    "events": (frozenset({None, "items", "sessions", "runs", "made"}), "events"),
    "follow": (_ITEMS, "items"), "with": (_ITEMS, "items"), "field": (_ITEMS, "field"), "stays": (_ITEMS, "stays"),
    **{s: (_ITEMS, s) for s in ("refused", "spans", "relations", "compare", "placed", "numbers", "buckets", "next",
                                "lineage", "causes", "caused", "neighbours")},
    "writers": (frozenset({None, "items"}), "writers"), "readers": (frozenset({None, "items"}), "readers"),
    "associations": (frozenset({None, "items"}), "associations"),
}
# each data shape: the rows it draws (None: the parts; ANY: whatever rows), as answer.py's handlers take them
ANY = "*"
SHAPE_FOLLOWS: dict[str, frozenset] = {
    "dynamics": _PARTS, "control": _PARTS, "process": _PARTS, "response": _PARTS,
    "graph": frozenset({None, "moves", "neighbours", "associations"}), "schema": frozenset({None, "fields"}), "log": frozenset({"events"}),
    "series": frozenset({None, "states", "events", "numbers", "buckets", "costs"}), "distribution": frozenset({ANY}),
    "table": frozenset({None, ANY}), "pivot": frozenset({None, ANY}), "points": frozenset({None, ANY}),
    "document": frozenset({None, ANY}),
}
ONE_ROW = ("definition", "fields")      # rows that are one row (or a definition) whatever the model holds


def _takes(follows_: frozenset, rows: str | None) -> bool:
    return rows in follows_ or (rows is not None and ANY in follows_)


def narrow(rows: str | None) -> str:
    """The step that narrows these rows to one, as a fix says it: parts by their name, rows by their id."""
    return "| where name = '…'" if rows in (None, "parts") else "| where id = '…'"


class _Unread(Exception):
    """A count that needs more than the model's graph (the snapshot, a store): not counted here."""


class _GraphOnly:
    """An asker holding the model and nothing else: whatever a step would ask of a store or the snapshot stops it."""

    def __init__(self, model):
        self.model = model
        self.spec = getattr(model, "spec", None)

    def __getattr__(self, name):
        raise _Unread(name)


def _count_parts(model, q, values: dict, own: list | None = None) -> int | None:
    """How many parts the selecting steps (and the ``where`` steps on parts) leave, on the model's graph alone: never a
    store, the snapshot or the record. None when a step would need one (``item``, ``projection``, a ``where`` on a
    reading or a goal's state), or a variable has no value here."""
    from .answer import State, _goal_itself, _select, _start, _unfiltered_steps, _where
    from .select import Binding, Selection, start_parts, stuck_of
    try:
        g = graph_of(model)
        a = _GraphOnly(model)
        b = Binding(values)
        start = _start(q, g, a, b)
        from .answer import _top
        top = _top(q, b, start)
        st = State(a, g, b, Selection(start, start_parts(g, a.spec, start, top, stuck_of(a)), top=top))
        n = None
        for s in _unfiltered_steps(list(q.steps), b):
            if s.name in SELECT and n is None:
                _select(st, s)
            elif s.name == "where" and n is None:
                _where(st, s)
            elif s.name == "first":
                n = s.args["n"] if n is None else min(n, s.args["n"])
            elif s.name not in ("show", "sort"):
                return None
        if own is not None and n is None and _goal_itself(st) is not None:     # (goal NAME | as document: the goal's row)
            own.append(_goal_itself(st))
        return len(st.sel.parts) if n is None else min(n, len(st.sel.parts))
    except (_Unread, QueryError, KeyError, AttributeError, TypeError):
        return None


def follows(model, text: str, values: dict | None = None) -> dict | None:
    """What may follow ``text`` (the query up to a ``|`` still to be written), for the editor to offer only what is
    valid there: the rows it gives (``rows``: None for the model's parts, else their kind), the steps that take them,
    the data shapes ``as`` may name for them (each ``ok``: True; False, said in its ``hint`` with the fix; None when only
    the answer can say, its hint what it needs), how many rows there are when the model alone says (``count``: parts
    counted on the graph; one item's row), and the step that narrows them to one (``narrow``). None when the text
    cannot be read or ends in ``as``. Takes the model only: it never reads the record, a store or the snapshot."""
    try:
        q = parse(text)
    except QueryError:
        return None
    rows: str | None = None
    one = item = False
    for s in q.steps:
        if s.name == "as":
            return None
        if s.name in SELECT:
            if rows is not None:
                return None
            item = item or s.name == "item"
        elif s.name in EXPANDS:
            after, makes = EXPANDS[s.name]
            if rows not in after:
                return None
            one = makes in ONE_ROW or (s.name == "items" and item and rows is None)
            rows = makes
        elif s.name in ("sort", "first"):
            rows = "parts" if rows is None else rows
            one = one or (s.name == "first" and s.args["n"] <= 1)
        elif s.name == "where" and rows is not None:
            c = s.args["where"]
            one = one or (c.op == "cmp" and c.prop == "id" and c.value[0] == "=")
    count = 1 if one and rows != "definition" else None
    own: list[str] = []
    if count is None and rows in (None, "parts"):
        count = _count_parts(model, q, values or {}, own if rows is None else None)
    steps = [*(SELECT if rows is None else ()), *(x for x in EXPAND if rows in EXPANDS[x][0]), *SHAPE_STEPS, "as"]
    shapes = []
    for sh in SHAPES:
        if not _takes(SHAPE_FOLLOWS[sh], rows):
            continue
        ok, hint = True, ""
        if sh == "document" and own:
            hint = f"the goal's own row ({own[0]}; its loop is drawn as control)"
        elif sh == "document" and rows not in ONE_ROW:
            if count is None:
                ok, hint = None, f"one row: narrow it first ({narrow(rows)})"
            elif count > 1:
                ok, hint = False, f"one row; these are {count}: narrow them first ({narrow(rows)})"
        shapes.append({"name": sh, "ok": ok, **({"hint": hint} if hint else {})})
    # a kind of panel's name, where it draws one shape plainly (as stat: a table, Stat tiles chosen): as its shape is
    ok_ = {x["name"]: x for x in shapes}
    shapes += [{"name": pn, "ok": ok_[sh]["ok"], "panel": True,
                "hint": ok_[sh].get("hint") or f"as {sh}, drawn by this kind of panel"}
               for pn, sh in PANELS.items() if sh in ok_]
    return {"rows": rows, "steps": steps, "shapes": shapes, "count": count, "narrow": narrow(rows)}
