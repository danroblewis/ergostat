"""Placing agents (docs/MODELLING-WELL.md, *Placing agents*; owner, 2026-12-05): which blocks an agent fills, what
context they share, and how many runs at once they ask of it, read from the model alone.

An agent declared under ``agents:`` fills every block that names it (``agent: NAME``). A block that names none is an
agent of its own. What one of its blocks sees, its **context**, is what it takes, reads and moves: the materialization it
takes items of (or a resident's), the stocks, flows, auxiliaries and goals it reads and moves (a flow's stocks with it, a
stock's materialization with it), its goal and what that goal holds, and the blocks it commands and is commanded by. Two
blocks **share context** when those sets meet. ``check``'s craft notes read it:

- ``agent-unrelated-blocks``: an AI agent (``kind: ai`` or ``narrow-ai``, or filling an ``ai`` block) one of whose
  blocks shares no context with any other block it fills. Its sessions carry what the other roles need and none of it
  helps this one: noise in its context window. Programs, rules and people are never noted (their context costs nothing
  or is theirs to keep);
- ``agent-over-capacity``: an agent whose blocks may ask for more runs at once than its ``at-once`` (each block that
  takes items its pool: each leased run holds one of the agent's), where one of them asked for several: the parallelism it
  declared can never happen, so its items queue behind the agent. Measured load (how busy it was, what waited) is the
  Agents page's roster, never guessed here.

Both are advisory notes, never errors; neither is sent to modelling (``numbers/requests.py``'s ``NOT_MODELLING``):
where an agent goes is the owner's design."""

from __future__ import annotations

AI_KINDS = ("ai", "narrow-ai")


def agent_of(b) -> str:
    """The agent a block runs on: its ``agent:``, else itself (an agent of its own)."""
    return b.agent or b.name


def groups(spec) -> dict[str, list[str]]:
    """Each agent's blocks, by name: a declared agent's (in the order written), and each block with no ``agent:`` as
    its own."""
    out: dict[str, list[str]] = {}
    for n, b in spec.blocks.items():
        out.setdefault(agent_of(b), []).append(n)
    return out


def _part(spec, kind: str, name: str) -> set[str]:
    """A part and what comes with it: a flow's stocks, a stock's materialization, a goal's part."""
    out = {f"{kind}.{name}"}
    if kind == "flow":
        f = spec.flows.get(name)
        for s in (getattr(f, "source", None), getattr(f, "target", None)):
            if s:
                out |= _part(spec, "stock", s)
    elif kind in ("stock", "auxiliary"):
        st = spec.stocks.get(name) if kind == "stock" else None
        k = (getattr(st, "items", None) or {}).get("kind") if st is not None else None
        if k:
            out.add(f"materialization.{k}")
    elif kind == "goal":
        g = spec.goals.get(name)
        if g is not None and g.of is not None:
            out |= _part(spec, g.of.kind, g.of.name)
    return out


def context(spec, b) -> set[str]:
    """What a block sees and moves, as parts (``stock.S``, ``materialization.P``, ``block.B``, ...); its own ``block.N`` among
    them, so a block and the one it commands meet."""
    out = {f"block.{b.name}"}
    if b.takes is not None:
        out.add(f"materialization.{b.takes.kind}")
    res = getattr(b, "resident", None)
    if res is not None and getattr(res, "materialization", None):
        out.add(f"materialization.{res.materialization}")
    refs = list(b.inputs.values()) + [r for rs in b.outputs.values() for r in rs]
    for r in refs:
        if r.kind == "block":
            out.add(f"block.{r.name}")
        elif r.kind in ("stock", "flow", "auxiliary", "goal"):
            out |= _part(spec, r.kind, r.name)
    g = (b.params or {}).get("goal")
    if isinstance(g, str) and g:
        out |= _part(spec, "goal", g)
    for x in getattr(b, "affects", None) or ():
        kind, _, name = str(x).partition(".")
        if kind in ("stock", "flow", "auxiliary", "goal") and name:
            out |= _part(spec, kind, name)
    for o in spec.blocks.values():                    # (the blocks that command it: adjacent in the loop)
        if any(r.kind == "block" and r.name == b.name for rs in o.outputs.values() for r in rs):
            out.add(f"block.{o.name}")
    return out


def asks_at_once(b) -> int:
    """How many runs at once a block may ask of its agent, by its own declaration: its pool when it takes items (each
    leased run takes one of the agent's ``at-once``, leases/dispatch.py); 1 otherwise. (A resident's sessions take their
    turns inside one run of its block: one of the agent's at a time, whatever its sessions' ``at-once``.)"""
    return max(1, int(b.pool or 1)) if b.takes is not None and getattr(b, "resident", None) is None else 1


def is_ai(spec, name: str, blocks: list[str]) -> bool:
    a = spec.agents.get(name)
    if a is not None and a.kind is not None:
        return a.kind in AI_KINDS
    return any(spec.blocks[n].type == "ai" or getattr(spec.blocks[n], "resident", None) is not None for n in blocks)


def notes(spec, say, made) -> None:
    """The placement notes (module doc): ``say(code, message, where, about)``; ``made(x)``: a template's part, never
    noted."""
    for name, ns in groups(spec).items():
        a = spec.agents.get(name)
        if a is None or getattr(a, "external", False):
            continue                                   # (a block of its own, or one ergostat only observes)
        mine = [n for n in ns if not made(spec.blocks[n])]
        if len(ns) >= 2 and mine and is_ai(spec, name, ns):
            ctx = {n: context(spec, spec.blocks[n]) for n in ns}
            for n in mine:
                if any(ctx[n] & ctx[m] for m in ns if m != n):
                    continue
                others = [m for m in ns if m != n]
                say("agent-unrelated-blocks",
                    f"agent {name}: its block {n} shares nothing with {', '.join(others)} (no item, stock, flow, goal "
                    f"or block in common), so what {name} keeps in context for "
                    f"{'them' if len(others) > 1 else 'it'} is noise to {n}, and theirs to it. Give {n} an agent of its "
                    f"own, or put it with blocks that work on the same items (docs/MODELLING-WELL.md, Placing agents)",
                    spec.blocks[n].where or a.where, f"block.{n}")
        if not mine:
            continue
        asks = {n: asks_at_once(spec.blocks[n]) for n in ns
                if spec.blocks[n].takes is not None and getattr(spec.blocks[n], "resident", None) is None}
        total = sum(asks.values())
        if total > a.at_once and any(v > 1 for v in asks.values()):
            said = "; ".join(f"{n}: {v}" for n, v in asks.items())
            say("agent-over-capacity",
                f"agent {name}: runs at most {a.at_once} at once (at-once: {a.at_once}), but the blocks on it that take "
                f"work may ask for {total} at once ({said}), so the parallelism they declare never happens and their "
                f"items wait behind {name}. Raise its at-once to {total} if it can do that many at once, or move a "
                f"block to an agent of its own; the Agents page's roster says how busy it has been",
                a.where, f"agent.{name}")
