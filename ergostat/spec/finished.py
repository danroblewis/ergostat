"""Which of a materialization's states are finished (SPEC §5a, *Items*): one rule for the Items listing, the relations
(``precedence.py``), the estimates (``numbers/etamodel.py``), the state counts over time (``series.py``) and, with
``dead`` (``ends_of``), the process map's end (``process.py``). Message routing keeps its own on purpose
(``messages/route.py`` ``route_done_states``).

- **Declared**: the states ``messages: {done:}`` names for the materialization, else those its own ``finished:`` names.
- **Inferred** (nothing declared): the states after the first that no item has left yet (``left``), except one the
  model itself says items move out of (``moved_on``): a ``moves-from:`` naming it, a flow's sensor counting moves
  ``from:`` it, or a stock whose sensor counts it and that a flow drains. A sendback state no item has left yet (a
  claim rejected, back to be done again) is waiting, not done.
- Either way never a state an item waits in to be taken (the first, or one a block takes from), ``leased``, ``dead``
  or a state declared paused (``messages: {paused:}``): paused is its own list.
- **Lives on**: a materialization with one state, or with nothing declared and nothing inferable, has no finished state (a pool
  is held, never done). ``dead`` says whether a dead letter ends its items (the materialization is taken, so it has ``dead``).

The older rule (``itemindex.done_states``, the last state when every one has been left) stays for ``spec/about.py``
and the index's own unfinished count."""

from __future__ import annotations

import ast

from .ir import DEAD, LEASED


def _states_of(q) -> list[str]:
    st = q.get("state") if isinstance(q, dict) else None
    return [st] if isinstance(st, str) else [x for x in st or () if isinstance(x, str)]


def _sets(ek) -> str | None:
    """The state a kind of event sets, when it sets a constant one (``state: done`` or ``set('done')``)."""
    v = (getattr(ek, "fields", None) or {}).get("state")
    if isinstance(getattr(v, "literal", None), str):
        return v.literal
    t = getattr(v, "tree", None)
    if isinstance(t, ast.Call) and isinstance(t.func, ast.Name) and t.func.id == "set" and len(t.args) == 1 \
            and isinstance(t.args[0], ast.Constant) and isinstance(t.args[0].value, str):
        return t.args[0].value
    return None


def declared_next(spec, kind: str | None, state: str) -> list[str]:
    """The states the model says an item of ``kind`` in ``state`` moves on to, whatever the record has seen: a
    ``moves-from:`` naming it (the state its kind of event sets), a flow whose sensor counts moves ``from:`` it (the state
    entered), and a flow draining a stock whose sensor counts it (the state that flow's sensor counts entering)."""
    k = (getattr(spec, "items", None) or {}).get(kind or "")
    if k is None:
        return []
    out = []
    kinds = {ek.name: ek for ek in getattr(k, "kinds", None) or ()}
    for kn, states in (getattr(k, "moves_from", None) or {}).items():
        if state in states and (to := _sets(kinds.get(kn))):
            out.append(to)
    holding = {name for name, st in (getattr(spec, "stocks", None) or {}).items()
               for sn in (getattr(st, "sensors", None) or {}).values()
               if (getattr(sn, "items", None) or {}).get("kind") == kind and state in _states_of(sn.items)}
    for f in (getattr(spec, "flows", None) or {}).values():
        for sn in (getattr(f, "sensors", None) or {}).values():
            q = getattr(sn, "items", None) or {}
            if q.get("kind") != kind or not isinstance(q.get("entering"), str):
                continue
            if q.get("from") == state or ("from" not in q and getattr(f, "source", None) in holding):
                out.append(q["entering"])
    return [s for s in dict.fromkeys(out) if s != state and s not in (LEASED, DEAD)]


def moved_on(spec, kind: str | None) -> set[str]:
    """The states of materialization ``kind`` the model says its items move out of, whatever the record has seen yet: those a
    ``moves-from:`` names, a flow's sensor's ``from:`` (entering S from it), and those a stock's sensor counts when a
    flow drains that stock."""
    k = (getattr(spec, "items", None) or {}).get(kind or "")
    if k is None:
        return set()
    out = {s for states in (getattr(k, "moves_from", None) or {}).values() for s in states}
    flows = (getattr(spec, "flows", None) or {}).values()
    drained = {f.source for f in flows if getattr(f, "source", None)}
    for f in flows:
        for sn in (getattr(f, "sensors", None) or {}).values():
            q = getattr(sn, "items", None) or {}
            if q.get("kind") == kind and isinstance(q.get("from"), str):
                out.add(q["from"])
    for name, st in (getattr(spec, "stocks", None) or {}).items():
        if name in drained:
            for sn in (getattr(st, "sensors", None) or {}).values():
                q = getattr(sn, "items", None) or {}
                if q.get("kind") == kind:
                    out.update(_states_of(q))
    return out


def finish_of(spec, kind: str | None, left: set[str]) -> dict:
    """``{finished, paused, dead, from: declared|inferred|none, lives_on, queue}`` for the materialization named ``kind``."""
    k = (getattr(spec, "items", None) or {}).get(kind or "")
    states = list(k.states) if k is not None else []
    msgs = getattr(spec, "messages", None)
    paused = list((getattr(msgs, "paused", None) or {}).get(kind) or [])
    queue = list(dict.fromkeys(states[:1] + [s for b in getattr(spec, "blocks", {}).values()
                                             if b.takes and b.takes.kind == kind for s in b.takes.at]))
    never = set(queue) | {LEASED, DEAD} | set(paused)
    declared = list((getattr(msgs, "done", None) or {}).get(kind) or getattr(k, "finished", None) or [])
    if declared:
        finished, how = [s for s in declared if s not in never], "declared"
    else:
        on = moved_on(spec, kind)
        finished, how = ([s for s in states[1:] if s not in left and s not in never and s not in on]
                         if len(states) > 1 else []), "inferred"
    if not finished and how == "inferred":
        how = "none"
    return {"finished": finished, "paused": paused, "dead": DEAD in states, "from": how,
            "lives_on": not finished, "queue": queue}


def ends_of(spec, kind: str | None, left: set[str]) -> list[str]:
    """Where an item's life ends: the materialization's finished states and, a taken materialization, ``dead``; none when it lives on. The
    states the Items list hides, and the process map's end."""
    f = finish_of(spec, kind, left)
    return [] if f["lives_on"] else [*f["finished"], *([DEAD] if f["dead"] else [])]
