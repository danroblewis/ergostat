"""What the model query's editor completes and checks as it is typed (docs/bible/proposals/model-query.md 5.8): the
model's words, from its graph (graph.py), as SQL's editor is given its views and their columns (query/fields.py).

- ``vocabulary(model)``: the systems a query starts from; the steps, grouped as the grammar groups them (select,
  expand, shape, as); the model's parts by kind, each with a few words beside it; what ``where`` tests and the values
  each property takes; the edge kinds ``along`` and ``drop edges`` take; and the data shapes ``as`` names.
- ``problem(model, text)``: why the text cannot be read, or names what the model does not have, with where it is
  (``at``: the first character and the one after the last), the reason the editor underlines; None when it can.
  Variables are not looked up (their values come with each request); a property a kind does not hold is said by the
  answer itself (``error_span`` from /api/query), as it depends on the parts the steps leave.

Neither reads the record or a store: the graph is built once a model load, so typing costs the same on a long run."""

from __future__ import annotations

from .graph import EDGE_KINDS, NODE_KINDS, graph_of
from .parse import EXPAND, SELECT, SHAPE_STEPS, SHAPES, QueryError, parse
from .select import GOAL_STATES, PROPS

MOST_PARTS = 400               # a kind's parts offered, at most (a model of thousands still completes the first)
RUNGS = ("person", "ai", "narrow-ai", "decision", "program", "rule")
NAMED = {"goal": "goal", "projection": "projection", "budget": "budget", "loop": None, "item": None}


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
            "shapes": list(SHAPES), "edges": list(EDGE_KINDS), "kinds": list(NODE_KINDS),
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
