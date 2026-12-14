"""modelling_kalman's stage 2 (docs/MODELLING_KALMAN.md, *Stocks and flows*): the stocks and flows the inferred
materializations hold, found from their objects' states over time by the structure finder (sdlab's kalman_lna, vendored as a
program of its own: ``library/templates/modelling/discover/``, run through ``numbers/discovery.py``; it needs the
optional extra ``ergostat[discover]``, never imported here).

A written materialization's objects, folded over the bounded sample's events of its families, give each state's count on a
grid of ``points`` steps over the sample's span (``levels``): each state a stock (how many objects are in it). The four
fullest states are searched together (kalman_lna's filter, and with it its hidden stocks, runs on four at most), the
boundary left to the search. What it finds (flows between states, a hidden stock between two, a drift) is recorded as
items of ``ergostat.discovery`` (inferred: invariant 11), and a strong, stable flow is proposed to the judge as a
change adding the two states' stocks (each measured from the materialization) and the flow between them (measured as the
objects entering its target state), never written any other way. The judge replays it on the record after it against
persistence (``judge.baseline``: the new stocks with no flow) and its policy writes a passed one (``accept: all``).

Standard library only."""

from __future__ import annotations

import re

MOST = 4                     # states a search (kalman_lna's filter runs on four stocks or fewer)
LEAST_OBJECTS = 6            # objects a materialization's sample needs before its states are searched


def stock_id(name: str, state: str) -> str:
    """The stock a materialization's state is: ``NAME-STATE``, in the model's name characters."""
    s = re.sub(r"[^a-z0-9-]+", "-", f"{name}-{state}".lower()).strip("-")
    return s if re.match(r"^[a-z]", s) else f"s-{s}"


def levels(items: list, points: int) -> dict | None:
    """Each state's count of objects on a grid of ``points`` steps over the span of the objects' moves: ``{since,
    until, width, levels: {state: [count per step]}}``; None when the span is empty. An object is in no state before
    its first move, and in its newest state after (a finished state accumulates its objects)."""
    moves = [sorted((m for m in it.moves if m.get("to") is not None and m.get("time") is not None),
                    key=lambda m: float(m["time"])) for it in items]
    moves = [m for m in moves if m]
    if len(moves) < LEAST_OBJECTS:
        return None
    since = min(float(m[0]["time"]) for m in moves)
    until = max(float(m[-1]["time"]) for m in moves)
    if until <= since or points < 2:
        return None
    w = (until - since) / points
    grid = [since + w * (i + 1) for i in range(points)]
    out: dict[str, list[int]] = {}
    for mv in moves:
        j, cur = 0, None
        for i, t in enumerate(grid):
            while j < len(mv) and float(mv[j]["time"]) <= t:
                cur = mv[j]["to"]
                j += 1
            if cur is not None:
                out.setdefault(str(cur), [0] * points)[i] += 1
    return {"since": since, "until": until, "width": w, "levels": out}


def request(name: str, lv: dict, points: int, budget: float) -> tuple[dict, dict] | None:
    """The structure finder's request for one materialization's states (the ``MOST`` fullest that move), and its ``info``
    as ``discovery.findings`` reads it; None when fewer than two states move."""
    moving = {s: v for s, v in lv["levels"].items() if max(v) > min(v)}
    chosen = sorted(moving, key=lambda s: (-sum(moving[s]), s))[:MOST]
    if len(chosen) < 2:
        return None
    ids = {s: stock_id(name, s) for s in chosen}
    req = {"stocks": [{"id": ids[s], "unit": "objects"} for s in chosen],
           "run": {"t": list(range(points)), "levels": {ids[s]: [float(x) for x in lv["levels"][s]] for s in chosen}},
           "budget": budget}
    info = {"stocks": [ids[s] for s in chosen], "states": {ids[s]: s for s in chosen}, "materialization": name,
            "width": lv["width"], "since": lv["since"], "until": lv["until"], "points": points, "steps": points,
            "free": {}}
    return req, info


def proposal(x: dict, info: dict, spec) -> dict | None:
    """A strong, stable flow between two of a materialization's states as a structure change: each state's stock (measured
    from the materialization) where the model lacks it, and the flow between them (measured as its objects entering the
    target state); None when the model has the flow, or it is not between two states searched."""
    about = [s.removeprefix("stock.") for s in x.get("about") or []]
    if x.get("what") != "flow" or len(about) != 2:
        return None
    a, b = about
    states, name = info.get("states") or {}, info.get("materialization")
    if a not in states or b not in states or not name:
        return None
    flow = f"{a}-to-{b}"
    if flow in spec.flows:
        return None
    edit = []
    new = [{"name": sid, "set": {
        "unit": "objects", "description": f"{name}'s objects in {states[sid]} (inferred by modelling_kalman's flow "
                                          f"finder from the materialization's states over time)",
        "sensor": {"materialization": name, "state": states[sid]}}} for sid in (a, b) if sid not in spec.stocks]
    if new:                                      # (one edit: two would each start a stocks section of their own)
        edit.append({"add": "stocks", **new[0], **({"more": new[1:]} if new[1:] else {})})
    edit.append({"add": "flows", "name": flow, "set": {
        "from": a, "to": b, "description": f"{name}'s objects moving from {states[a]} to {states[b]}, found in their "
                                           f"counts over time by the structure finder",
        "sensor": {"materialization": name, "entering": states[b], "over": "10m"}}})
    return {"kind": "structure", "parts": [f"stock.{a}", f"stock.{b}"], "title": f"a flow from {a} to {b}",
            "edit": edit, "reasons": [{"says": x.get("says") or f"a flow from {a} to {b}",
                                       "evidence": f"discovery:{x.get('id')}"}], "confidence": 0.5,
            # drafted stocks and flows: the judge replays them against persistence (judge.baseline) on the record
            # after, and its policy writes a passed one (accept: all; or structure: auto when its stocks are new)
            "dynamics": {"by": "modelling_kalman", "materialization": name, "finding": x.get("id")}}
