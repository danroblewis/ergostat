"""The three diagrams of ``as`` (design section 6), each a sub-model the existing diagram components draw:

- ``dynamics`` (S6): the held stocks, flows, auxiliaries and parameters, and their relations, drawn by the server's
  diagram drawing (the same code GET /api/graph draws with: web/server.drawn), given the held parts alone;
- ``control`` (S7): the held roles and parts and the signal relations, the Blocks view given the held parts alone
  (``only``: never a loop the slice does not hold);
- ``process`` (S8): built here from the slice, exactly: the states of the held materializations, the held items'
  counts on them, and the held moves between them (from, to, count, the times between).

Without the server (a graph given alone, as the tests give it) dynamics and control are drawn as the graph of the held
parts and their relations (S5), said so: a rendering never refuses (L8)."""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict

from . import meta

PART_KINDS = {"dynamics": ("stock", "flow", "auxiliary", "parameter"),
              "control": ("sensor", "controller", "valve", "block", "goal", "stock", "flow")}
VIEW = {"dynamics": "dynamics", "control": "blocks", "process": "process"}
START = "start"                    # (where a move with no state before it comes from: the item made)


def submodel(ans, name: str, notes: list, live=None, p=None, snap=None) -> dict:
    if name == "process":
        return process(ans, notes)
    g, H = ans.g, ans.slice.H
    kinds = PART_KINDS[name]
    held = [x for x in sorted(H, key=lambda x: g.key[x]) if g.kind[x] in kinds]
    if not held:
        lost = [f"{meta.noun_of(k)} (lost at `{t}`)" for k in kinds if (t := _lost(ans, k))]
        notes.append(f"as {name} draws the held {', '.join(meta.noun_of(k) for k in kinds)}: this slice holds none"
                     + (f"; {', '.join(lost)}" if lost else ""))
    if live is not None and p is not None and snap is not None:
        from ..web.server import drawn
        if name == "dynamics":
            parts = {g.name[x] for x in held}
            got = drawn(live, p, snap, None, "dynamics", parts=parts, whole=False)
        else:
            known = {g.key[x] for x in range(g.n) if g.kind[x] in meta.PARTS}
            keys = {g.key[x] for x in held}
            goals = {g.name[x] for x in held if g.kind[x] == "goal"}
            got = drawn(live, p, snap, None, "blocks", only=(keys, goals, known, keys >= known))
        got = {k: v for k, v in got.items() if k != "opens"}
        for n in got.get("nodes") or ():
            n.pop("opens", None)
        return {**got, "shape": name, "panel": "diagram", "view": VIEW[name], "notes": notes, "marks": set(held)}
    from .render import graph
    notes.append(f"as {name}: drawn as the graph of the held parts (the diagram needs the running model)")
    from .parse import Rendering
    out = graph(ans, Rendering(f"as {name}", "graph"), notes)
    out["marks"] = set(held)
    return out


def _lost(ans, k):
    from .render import lost_at
    return lost_at(ans, k)


def process(ans, notes: list) -> dict:
    """The process map of the held items: a node a state of each materialization holding held items (its count the held
    items in it now), and start, where an item's first move comes from; an edge a pair of states the held moves join (its count, its items, the median and 90th
    percentile of the time from each move to the item's next)."""
    g, H = ans.g, ans.slice.H
    lo, hi = ans.slice.W
    mats = sorted({g.top(x) for x in H if g.kind[x] in ("item", "move", "state")
                   and g.kind[g.top(x)] == "materialization"}, key=lambda m: g.key[m])
    nodes, edges, info = [], {}, []
    for m in mats:
        mname = g.name[m]
        states = [c for c in g.children[m] if g.kind[c] == "state"]
        order = {g.name[s]: i for i, s in enumerate(states)}
        here = Counter()
        items_in = defaultdict(set)
        for s in states:
            for it in g.children[s]:
                if it in H and g.kind[it] == "item":
                    here[g.name[s]] += 1
                    items_in[g.name[s]].add(it)
        moves_by_item = defaultdict(list)
        for x in range(m, g.end[m]):
            if x in H and g.kind[x] == "move":
                moves_by_item[g.parent[x]].append(x)
        seen_states = set(here)
        for it, ms in moves_by_item.items():
            ms.sort(key=lambda x: (g.time[x], g.key[x]))
            for j, x in enumerate(ms):
                a, b = g.attrs[x].get("from") or START, g.attrs[x].get("to")
                if not b:
                    continue
                seen_states.update((a, b))
                key = f"f:{mname}:{a}>{b}"
                e = edges.setdefault(key, {"id": key, "kind": "follows", "source": f"p:{mname}:{a}",
                                           "target": f"p:{mname}:{b}", "materialization": mname, "from": a, "to": b,
                                           "count": 0, "returns": 0, "_items": set(), "_times": []})
                e["count"] += 1
                e["_items"].add(it)
                if j + 1 < len(ms):
                    e["_times"].append(max(0.0, g.time[ms[j + 1]] - g.time[x]))
        here[START] = len({it for e in edges.values() if e["materialization"] == mname and e["from"] == START
                           for it in e["_items"]})        # (start: the held items whose first move is held)
        for s in sorted(seen_states, key=lambda s: (s != START, order.get(s, 1e9), s)):
            nodes.append({"id": f"p:{mname}:{s}", "kind": "start" if s == START else "activity", "materialization": mname, "activity": s,
                          "label": s, "count": here.get(s, 0), "items": here.get(s, 0), "order": float(order.get(s, 1e9)),
                          "step": None if s == START else f"states {mname}.{s}"})
        info.append({"name": mname, "states": [g.name[s] for s in states], "drawn": True, "by": "states",
                     "items": sum(here.values()), "returns": 0, "step": f"materializations {mname}"})
    out_edges = []
    for e in sorted(edges.values(), key=lambda e: (-e["count"], e["id"])):
        ts = sorted(e.pop("_times"))
        its = e.pop("_items")
        out_edges.append({**e, "items": len(its), "median": statistics.median(ts) if ts else None,
                          "p90": ts[max(0, -(-9 * len(ts) // 10) - 1)] if ts else None, "timed": len(ts),
                          "rework": False, "self": e["source"] == e["target"]})
    if not mats:
        from .render import lost_at
        t = lost_at(ans, "item")
        notes.append("as process draws the held materializations' items and moves: this slice holds none"
                     + (f" (items lost at `{t}`)" if t else ""))
    return {"kind": "process", "shape": "process", "panel": "diagram", "view": "process", "by": "states", "paths": 0,
            "materializations": info, "nodes": nodes, "edges": out_edges, "known": [], "since": lo, "until": hi,
            "events": sum(1 for x in H if g.kind[x] == "event"), "capped": {}, "total": {"nodes": len(nodes),
            "edges": len(out_edges)}, "hidden": {"nodes": 0, "edges": 0}, "most": {}, "remote_links": [],
            "notes": notes, "marks": {f"p:{n['materialization']}:{n['activity']}" for n in nodes}}
