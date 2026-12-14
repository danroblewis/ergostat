"""Small random models and their records, for the laws (docs/proposals/model-algebra.md 8.2). Seeded ``random``, the
standard library only. ``draw(seed)`` gives a ``Drawn``: the model's YAML, the internal template beside it, and the
facts the query generator picks names from. ``build(drawn, dest, now)`` writes it, loads it through the ordinary
loader (a model that does not load is redrawn by ``world(seed)``, never tested) and writes its record:

- 2 to 4 systems, nested at random to depth 3, and one internal system (a use of a local template marked
  ``internal: true``, as modelling is);
- 3 to 12 stocks spread over them, chained by flows, some flows across systems;
- 0 to 4 goals, each on a stock with a valve block; sometimes a second goal shares the stock (the case that broke
  control drawings in 2026-12);
- 0 to 3 materializations, each counting one or two stocks by state; two sometimes take the same events (for overlap);
- 200 to 2,000 events from two feed blocks over two hours, folding items through the materializations' states; a tenth of
  a type no materialization takes (the complement); a few runs of the valve blocks.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

STATES = ("a", "b", "c", "d")
KEEPER = """\
template: keeper
internal: true
description: a tiny stand-in for ergostat's own upkeep, marked internal as modelling is (tests/model_algebra)
stocks:
  backlog:
    unit: things
flows:
  cleared:
    from: backlog
goals:
  backlog-low:
    stock: backlog
    hold: "<= 3"
blocks:
  clearer:
    type: program
    goal: backlog-low
    run: echo 1
    every: 1m
    out: flow.cleared
"""


@dataclass
class Drawn:
    seed: int
    yaml: str
    systems: list[str] = field(default_factory=list)          # the declared ones (not the internal use)
    internal: str = "keeper"
    stocks: list[str] = field(default_factory=list)
    flows: list[str] = field(default_factory=list)
    goals: list[str] = field(default_factory=list)
    blocks: list[str] = field(default_factory=list)
    feeds: list[str] = field(default_factory=list)
    materializations: dict[str, list[str]] = field(default_factory=dict)   # name -> the item prefixes it takes
    counted: dict[str, tuple[str, str]] = field(default_factory=dict)  # stock -> (materialization, state)


def draw(seed: int) -> Drawn:
    r = random.Random(seed)
    n_sys = r.randint(2, 4)
    systems: dict[str, dict] = {}
    depth: dict[str, int] = {}
    for i in range(n_sys):
        name = f"s{i}"
        parents = [s for s in systems if depth[s] < 3]
        if i and parents and r.random() < 0.7:
            par = r.choice(parents)
            systems[name] = {"within": par, "description": f"system {name}"}
            depth[name] = depth[par] + 1
        else:
            systems[name] = {"description": f"system {name}"}
            depth[name] = 1
    names = list(systems)
    stocks = [f"k{i}" for i in range(r.randint(3, 12))]
    st_sys = {k: r.choice(names) for k in stocks}

    n_proj = r.randint(0, 3)
    materializations: dict[str, list[str]] = {f"p{i}": [f"p{i}"] for i in range(n_proj)}
    if n_proj >= 2 and r.random() < 0.5:                   # two materializations taking the same events (overlap)
        materializations["p1"].append("p0")
    counted: dict[str, tuple[str, str]] = {}
    free = list(stocks)
    r.shuffle(free)
    for pj in materializations:
        for st in STATES[:r.randint(1, 2)]:
            if free:
                counted[free.pop()] = (pj, st)

    doc: dict = {"name": f"gen-{seed}", "library": ["lib"], "systems": systems,
                 "uses": {"keeper": {"use": "keeper"}}, "stocks": {}, "flows": {}, "goals": {}, "blocks": {}}
    if materializations:
        doc["materializations"] = {}
    for pj, prefixes in materializations.items():
        q = " or ".join(f"key.startswith('{x}/')" for x in prefixes)
        doc["materializations"][pj] = {"query": q, "fields": {"state": {"values": list(STATES)}},
                                  "events": {"moved": {"when": f"type == '{prefixes[0]}.moved'", "...": "data"}}}
    for k in stocks:
        s = {"system": st_sys[k], "unit": "things"}
        if k in counted:
            s["sensor"] = {"materialization": counted[k][0], "state": counted[k][1]}
        doc["stocks"][k] = s
    flows: list[str] = []
    out_of: dict[str, str] = {}
    first, last = stocks[0], stocks[-1]
    for f, k in (("f-in-a", first), ("f-in-b", r.choice(stocks))):     # one inflow a feed: one block sets a flow
        doc["flows"][f] = {"system": st_sys[k], "to": k}
        flows.append(f)
    for a, b in zip(stocks, stocks[1:]):
        f = f"f-{a}-{b}"
        doc["flows"][f] = {"system": st_sys[a], "from": a, "to": b}
        flows.append(f)
        out_of[a] = f
    doc["flows"]["f-out"] = {"system": st_sys[last], "from": last}
    flows.append("f-out")
    out_of[last] = "f-out"

    goals: list[str] = []
    blocks: list[str] = []
    for i in range(r.randint(0, 4)):
        k = r.choice(stocks)
        if goals and r.random() < 0.3:                      # a second goal on a stock another goal holds
            k = doc["goals"][goals[0]]["stock"]
        g = f"g{i}"
        doc["goals"][g] = {"system": st_sys[k], "stock": k, "hold": f"<= {r.randint(1, 20)}"}
        goals.append(g)
        b, out = f"v{i}", out_of.pop(k, None)
        if out is None:                                     # (its outflow set already: one block sets a flow)
            out = f"f-{g}"
            nxt = stocks[stocks.index(k) + 1] if k != last else None
            doc["flows"][out] = {"system": st_sys[k], "from": k, **({"to": nxt} if nxt else {})}
            flows.append(out)
        if r.random() < 0.3:
            doc["blocks"][b] = {"type": "ai", "system": st_sys[k], "goal": g, "prompt": "keep it down",
                                "out": f"flow.{out}"}
        else:
            doc["blocks"][b] = {"type": "program", "system": st_sys[k], "goal": g, "run": "echo 1",
                                "out": f"flow.{out}"}
        blocks.append(b)
    feeds = ["feed-a", "feed-b"]
    for f, out in zip(feeds, ("f-in-a", "f-in-b")):
        doc["blocks"][f] = {"type": "program", "system": names[0], "run": "echo 1", "every": "1m", "out": f"flow.{out}"}
    for sec in ("goals", "blocks"):
        if not doc[sec]:
            del doc[sec]
    return Drawn(seed=seed, yaml=_yaml(doc), systems=names, stocks=stocks, flows=flows, goals=goals,
                 blocks=blocks + feeds, feeds=feeds, materializations=materializations, counted=counted)


def _yaml(doc: dict) -> str:
    """JSON is YAML: written so, with no YAML writer needed at runtime."""
    return json.dumps(doc, indent=1) + "\n"


def write(d: Drawn, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "lib").mkdir(exist_ok=True)
    (dest / "lib" / "keeper.yaml").write_text(KEEPER)
    (dest / "ergostat.yaml").write_text(d.yaml)
    return dest


def record(p, d: Drawn, now: float) -> int:
    """The record: items folded through their materialization's states by the feeds over two hours, a tenth of the events a
    type no materialization takes, and a few runs of the valve blocks. Returns how many events it wrote."""
    r = random.Random(d.seed * 7919 + 1)
    n = r.randint(200, 2000)
    t0 = now - 2 * 3600
    evs: list[dict] = []
    prefixes = sorted({x for v in d.materializations.values() for x in v}) or ["p-none"]
    live: dict[str, int] = {}
    for i in range(n):
        at = t0 + (i + r.random()) * (2 * 3600 - 60) / n
        src = r.choice(d.feeds)
        if r.random() < 0.1 or not d.materializations:
            evs.append({"type": "noise.ping", "item": f"noise/{r.randint(1, 30)}", "source": src,
                        "data": {"n": i}, "at": at})
            continue
        pre = r.choice(prefixes)
        if live and r.random() < 0.6:
            key = r.choice(sorted(live))
            step = live[key] + 1
        else:
            key, step = f"{pre}/{i}", 0
        if step >= len(STATES):
            live.pop(key, None)
            key, step = f"{pre}/{i}", 0
        live[key] = step
        evs.append({"type": f"{key.split('/')[0]}.moved", "item": key, "source": src,
                    "data": {"state": STATES[step]}, "at": at})
    for e in evs:
        p.events.add(e["type"], item=e["item"], source=e["source"], data=e["data"], at=e["at"])
    valves = [b for b in d.blocks if b not in d.feeds]
    for j, b in enumerate(valves[:3]):
        at = now - 600 - 60 * j
        run = p.events.add("agent.started", item=b, source="ergostat", at=at, data={"trigger": "schedule"})["id"]
        p.events.add("agent.ran", item=b, source="ergostat", causedby=run, at=at + 2, data={})
    return len(evs) + 2 * min(3, len(valves))
