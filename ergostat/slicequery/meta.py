"""The metamodel as data (design section 2 and Appendix B): the kinds in their order, the containment schema, the timed
kinds, the relations with their signatures and sources, and the generated vocabulary (one plural noun per kind).

Every kind and relation here is derived from the stored data or the spec's declarations (store.py builds them), never
from the old engine's tables."""

from __future__ import annotations

# The kinds in the metamodel's order: the order a rendering draws its sections in, and the order nouns are offered in
KINDS = ("system", "stock", "flow", "auxiliary", "parameter", "sensor", "controller", "valve", "block", "goal",
         "materialization", "state", "field", "eventkind", "item", "event", "move")

PARTS = ("stock", "flow", "auxiliary", "parameter", "sensor", "controller", "valve", "block", "goal")
SCHEMA = ("state", "field", "eventkind")
TIMED = frozenset({"event", "move"})               # readings are timed too, but counted only, never held (question 5)
RECORD = TIMED                                     # the record's members: what `between` leaves to `through the record`

# containment schema: a kind -> the kinds that may contain it (k' < k)
CONTAINED_BY = {
    "system": ("system",), **{k: ("system",) for k in PARTS}, "materialization": ("system",),
    "state": ("materialization",), "field": ("materialization",), "eventkind": ("materialization",),
    "item": ("state", "materialization"), "event": ("item", "system"), "move": ("item",),
}

PLURAL = {"auxiliary": "auxiliaries", "system": "systems", "eventkind": "eventkinds"}

# what each relation is, as Appendix B derives it: name -> (from kinds, to kinds, source in the stores)
RELATIONS = {
    "drains": (("flow",), ("stock",), "Flow.source"),
    "feeds": (("flow",), ("stock",), "Flow.target"),
    "measures": (("sensor",), ("stock", "flow", "auxiliary"), "Sensor.measures"),
    "reads": (("controller",), ("sensor",), "Controller.reads"),
    "sets": (("controller",), ("valve",), "Controller.drives"),
    "moves": (("valve",), ("flow",), "Valve.flow"),
    "acts-for": (("controller",), ("goal",), "the controller named for its goal"),
    "fills": (("block",), ("sensor", "controller", "valve"), "the role's agent"),
    "keeps": (("goal",), ("stock", "auxiliary", "flow"), "Goal.of"),
    "outputs": (("block",), ("flow", "block", "stock", "auxiliary"), "Block.outputs"),
    "takes": (("block",), ("state",), "Block.takes"),
    "counted-by": (("state", "materialization"), ("stock", "flow"), "a sensor's items"),
    "source": (("event",), ("block",), "the event's source"),
    "caused-by": (("event",), ("event",), "the event's causedby"),
}
ASSOCIATION = "an association between items (ItemKind.relations; the item index's links)"


def noun_of(kind: str) -> str:
    return PLURAL.get(kind, kind + "s")


def kind_of_noun(word: str, extra=()) -> str | None:
    """The kind a plural noun names, from the metamodel's kinds (and ``extra``: a graph's own, as meta's), else None."""
    for k in (*KINDS, *extra):
        if noun_of(k) == word:
            return k
    return None


def order_of(kind: str) -> tuple:
    """A kind's place in the metamodel's order (kinds of another graph, meta's, after, by name)."""
    return (KINDS.index(kind), "") if kind in KINDS else (len(KINDS), kind)
