"""An agent's load over the window, as a production engineer reads a machine's (docs/MODELLING-WELL.md, *Placing
agents*; owner, 2026-12-05): which blocks it fills, how busy it was, what waits for it, what it cost, and whether it is
the bottleneck. A block's readings (``rows.py``): ``agent``, ``agent kind``, ``agent blocks``, ``agent at once``,
``agent busy``, ``agent waiting``, ``agent cost``, ``agent says``, ``bottleneck``, and its own ``busy`` and ``waiting``.

- **busy**: the share of the window a block's runs were running (the runs begun in it, their ``seconds``, and one still
  open, to now); several at once count each. A collector (its daemon is what it does) and a block that never runs here
  read none.
- **waiting**: the items waiting for it now (those in the states it takes from, matching its ``where:``), or, for a
  resident, what waits for its next turn; none for a block that takes no work.
- **utilisation**: an agent's blocks' busy shares together over its ``at-once`` (a block of its own: its ``pool``):
  1 is every slot busy all the window.
- **the bottleneck**: of the agents with work waiting, the one most utilised, once it is at least ``BUSY`` (half its
  time); any other agent past ``NEAR`` is near its capacity. One with nothing waiting is never the bottleneck, however
  busy: nothing is held up behind it."""

from __future__ import annotations

from ..spec.placement import agent_of, asks_at_once, groups

BUSY = 0.5            # the least utilisation the bottleneck has: below it no agent holds the work up
NEAR = 0.85           # past this an agent is near its capacity, bottleneck or not
RUN = "ergostat.run"


def _range(block: str) -> dict:
    lo = f"{RUN}/{block}/"
    return {"lo": lo, "hi": lo[:-1] + "0"}


def busy(a, block: str) -> float | None:
    """The share of the window its runs ran (module doc); None when it is a collector or nothing of it runs here."""
    span = max(1.0, a.until - a.since)
    got = a.sql("select sum(cast(f.value as real)), count(*) from item_list l join item_fields f on f.materialization = "
                "l.materialization and f.id = l.id and f.field = 'seconds' where l.materialization = :materialization and l.id >= :lo "
                "and l.id < :hi and l.first > :since and l.first <= :until", {"materialization": RUN, **_range(block)})
    total = float(got[1][0][0] or 0.0) if got and got[1] else 0.0
    opened = a.sql("select min(first) from item_list where materialization = :materialization and id >= :lo and id < :hi and "
                   "state = 'running'", {"materialization": RUN, **_range(block)})
    since = opened[1][0][0] if opened and opened[1] else None
    if since is not None:
        total += max(0.0, a.until - max(float(since), a.since))
    return total / span


def waiting(a, b) -> int | None:
    """What waits for a block now (module doc); None when it takes no work."""
    if getattr(b, "resident", None) is not None:
        from ..resident.api import reading
        try:
            v = reading(a.p, a.spec, b.name, "queued")
        except Exception:                               # (a record that cannot be read: not said)
            return None
        return int(v) if isinstance(v, int | float) else None
    if b.takes is None:
        return None
    from ..spec import items as its
    try:
        n, _, _ = its.in_states(a.p.events, a.spec, b.takes.kind, list(b.takes.at) or None, where=b.takes.where or None,
                                until=a.until if a.past else None)
    except Exception:
        return None
    return n


def table(a) -> dict:
    """Every agent's load (module doc), once a query: ``{"agents": {name: {...}}, "blocks": {block: {busy,
    waiting}}}``."""
    if "placement" in a.memo:
        return a.memo["placement"]
    spec = a.spec
    out: dict = {"agents": {}, "blocks": {}}
    a.memo["placement"] = out
    if spec is None or a.dry:
        return out
    a.computed_reading("blocks", "load")
    from .rows import _collects, _cost
    from .graph import graph_of
    g = graph_of(a.model)
    for name, ns in groups(spec).items():
        busies, waits, costs, rungs, daemons = [], [], [], [], 0
        for n in ns:
            node = g.nodes.get(f"block.{n}")
            if node is None:
                continue
            col = _collects(a, node)
            bz = None if col else busy(a, n)
            daemons += 1 if col else 0
            w = waiting(a, spec.blocks[n])
            out["blocks"][n] = {"busy": bz, "waiting": w}
            busies.append(bz or 0.0)
            if w is not None:
                waits.append(w)
            c = _cost(a, node)
            if c is not None:
                costs.append(c)
            rungs.append(node.props.get("rung"))
        decl = spec.agents.get(name)
        at_once = decl.at_once if decl is not None else asks_at_once(spec.blocks[ns[0]])   # (one of its own: its pool)
        kind = (decl.kind if decl is not None and decl.kind else None) or next((r for r in rungs if r), None)
        out["agents"][name] = {"blocks": list(ns), "declared": decl is not None, "kind": kind, "at once": at_once,
                               "busy": sum(busies) / max(1, at_once), "waiting": sum(waits) if waits else None,
                               "cost": sum(costs) if costs else None, "daemons only": bool(ns) and daemons == len(ns),
                               "model": getattr(decl, "model", None) if decl is not None else None}
    held = [(x["busy"], n) for n, x in out["agents"].items() if (x["waiting"] or 0) > 0 and x["busy"] >= BUSY]
    top = max(held)[1] if held else None
    for n, x in out["agents"].items():
        x["bottleneck"] = "the bottleneck" if n == top else "near its capacity" if x["busy"] >= NEAR else None
        x["says"] = says(n, x)
    return out


KIND_WORDS = {"person": "a person", "ai": "an AI agent", "narrow-ai": "a narrow AI agent", "decision": "a decision",
              "program": "a program", "rule": "a rule"}


def says(name: str, x: dict) -> str:
    """An agent's load in a line: "an AI agent (sonnet) filling 3 blocks, one at a time; busy 92% of the window, 14
    waiting, $1.20: the bottleneck, the busiest agent with work waiting for it"."""
    who = KIND_WORDS.get(x.get("kind") or "", "an agent")
    if x.get("model"):
        who += f" ({x['model']})"
    k = len(x["blocks"])
    parts = [f"{who} filling {k} block{'s' if k != 1 else ''}" if x.get("declared") else f"{who} of its own",
             f"{x['at once']} at a time" if x["at once"] > 1 else "one at a time"][:1 if x.get("daemons only") else 2]
    load = (["its daemon collects"] if x.get("daemons only")       # (a collector: no runs to be busy with)
            else [f"busy {round(100 * x['busy'])}% of the window"])
    if x.get("waiting") is not None:
        load.append(f"{x['waiting']} waiting")
    if x.get("cost"):
        load.append(f"${x['cost']:.2f}")
    s = ", ".join(parts) + "; " + ", ".join(load)
    if x.get("bottleneck") == "the bottleneck":
        return s + ": the bottleneck, the busiest agent with work waiting for it"
    return s + (f": {x['bottleneck']}" if x.get("bottleneck") else "")


def reading(a, n, what: str):
    """A block's placement reading (module doc)."""
    spec = a.spec
    b = spec.blocks.get(n.name) if spec is not None else None
    if b is None:
        return None
    t = table(a)
    ag = t["agents"].get(agent_of(b)) or {}
    mine = t["blocks"].get(n.name) or {}
    if what == "agent":
        return agent_of(b)
    if what == "agent blocks":
        return list(ag.get("blocks") or [])
    if what == "shares its agent with":
        return [m for m in ag.get("blocks") or [] if m != n.name]
    if what in ("busy", "waiting"):
        return mine.get(what)
    key = {"agent kind": "kind", "agent at once": "at once", "agent busy": "busy", "agent waiting": "waiting",
           "agent cost": "cost", "agent says": "says", "bottleneck": "bottleneck"}[what]
    return ag.get(key)


TYPES = {"agent": "text", "agent kind": "text", "agent blocks": "list", "shares its agent with": "list",
         "agent at once": "number", "agent busy": "number", "agent waiting": "number", "agent cost": "number",
         "agent says": "text", "bottleneck": "text", "busy": "number", "waiting": "number"}
