"""A resident as the page reads it: its readings on its block (the model query's ``resident``, ``turn state``, ``busy
since``, ``batch``, ``queued``, ``turn``, ``session``, ``state item``), what waits for its next turn (``queue``), and
``GET /api/resident/NAME`` (all of it at once, with its conversation's latest lines). The owner talks to it through
``POST /api/message`` (``about: block.NAME``, or its bare name): an ``ergostat.message`` routed to the block, which
wakes it and is first in its next turn."""

from __future__ import annotations

import time

from . import group, home, item_of, read_live
from . import batch as bt

CONVERSATION = 60           # the latest lines of its conversation GET /api/resident/NAME carries


def block_of(spec, name: str):
    b = spec.blocks.get(name) if spec is not None else None
    return b if b is not None and getattr(b, "resident", None) is not None else None


def reading(p, spec, name: str, what: str):
    """One reading of a resident block (None for a block that is not one)."""
    b = block_of(spec, name)
    if what == "resident":
        return b is not None
    if b is None:
        return None
    h = home(b)
    if what == "state item":
        return item_of(h)
    live = read_live(p.dir, h)
    if what == "turn state":
        return live.get("state") or "stopped"
    if what == "busy since":
        return live.get("since") if live.get("state") == "busy" else None
    if what == "batch":
        got = live.get("batch") if live.get("state") == "busy" else None
        return len(got.get("items") or []) + len(got.get("messages") or []) if isinstance(got, dict) else None
    if what == "turn":
        return live.get("turn") or (bt.prior(p, h).get("turn"))
    if what == "session":
        return live.get("session") or bt.prior(p, h).get("session") or None
    if what == "queued":
        return len(bt.queue(p, b))
    r = b.resident
    if r.shared:                                     # one session of its agent, filling its blocks
        if what == "sharing":
            return "agent"
        if what == "shared as":
            names = [x.name for x in group(spec, r.shared)]
            return f"one session of {r.shared}, filling {_and(names)}"
        if what in ("holding sessions", "waiting for a session"):
            return None
    if what in KNOWS:                                # what its state item says at its last handoff (one session's)
        if r.many:
            return None
        from ..spec import items as its
        it = its.one(p.events, spec, item_of(h))     # (its home's: a shared session's state is its agent's)
        got = (it.fields if it is not None else {}).get(KNOWS[what])
        return ", ".join(map(str, got)) if isinstance(got, list) else got
    if what == "sharing":
        return r.by
    if what in ("holding sessions", "waiting for a session", "shared as"):
        if not r.many:
            return None
        from ..spec import items as its
        it = its.one(p.events, spec, item_of(name))
        f = it.fields if it is not None else {}
        live = int(f.get("live") or 0)
        if what == "holding sessions":
            return live
        if what == "waiting for a session":
            return len(f.get("seats_waiting") or [])
        return f"{r.caption()} · {live} session{'s' if live != 1 else ''} hold{'' if live != 1 else 's'} items"
    return None


def _and(names: list) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else "nothing"


# what a resident of one session knows, from its state item's fields (the agent page's What it knows; owner,
# 2026-12-05: a model query, no longer SQL over item_fields)
KNOWS = {"knows": "note", "unhandled": "unhandled", "waiting on": "waiting", "turns": "turns", "handoffs": "handoffs"}
READINGS = ("resident", "turn state", "busy since", "batch", "queued", "turn", "session", "state item", "sharing",
            "holding sessions", "waiting for a session", "shared as", *KNOWS)
TYPES = {"resident": "bool", "turn state": "text", "busy since": "time", "batch": "number", "queued": "number",
         "turn": "number", "session": "text", "state item": "text", "sharing": "text", "holding sessions": "number",
         "waiting for a session": "number", "shared as": "text", "knows": "text", "unhandled": "text",
         "waiting on": "text", "turns": "number", "handoffs": "number"}
QUEUE_COLUMNS = (("arrived", "time"), ("kind", "text"), ("type", "text"), ("item", "text"), ("text", "text"),
                 ("from", "text"), ("id", "text"), ("priority", "text"), ("session", "text"))


def queue_rows(p, spec, names) -> list[dict]:
    """``queue``: what waits for the next turn of each resident named, the owner's words first, each with its block."""
    out = []
    for n in names:
        b = block_of(spec, n)
        if b is not None:
            out += [{**r, "block": n} for r in bt.queue(p, b)]
    return out


def sessions_of(p, name: str) -> list[dict]:
    """A resident's live sessions (of many), from the record: each one's item, key, what it holds, turns, cost."""
    from ..spec import items as its
    from ..spec.ir import SESSION
    _, _, got = its.in_states(p.events, p.model.spec, SESSION, ["running"], where={"role": name}, items=True)
    return [{"session": i.id, "key": i.fields.get("key"), "slot": i.fields.get("slot"),
             "holds": list(i.fields.get("holds") or []), "turns": i.fields.get("turns"),
             "cost_usd": i.fields.get("cost_usd"), "context": i.fields.get("context")}
            for i in sorted(got, key=lambda i: i.fields.get("slot") or "") if i.fields.get("slot")]


def get(p, name: str) -> tuple[int, dict]:
    """``GET /api/resident/NAME``: its live state, its queue, its object, its goals, its questions waiting, and its
    conversation's latest lines."""
    from .. import sessionlog
    from ..spec import items as its
    from . import inbox
    spec = getattr(p.model, "spec", None)
    b = block_of(spec, name)
    if b is None:
        return 404, {"error": f"no resident block {name!r} (a block of type ai with resident:)"}
    h = home(b)
    live = read_live(p.dir, h)
    it = its.one(p.events, spec, item_of(h))
    fields = dict(it.fields) if it is not None else {}
    session = live.get("session") or fields.get("session") or None
    goals = {}
    for g in sorted({b.goal} - {None} | {r.name for r in b.reads() if r.kind == "goal"}
                    | {r.name for r in getattr(b, "affects", None) or [] if getattr(r, "kind", "") == "goal"}):
        if g in spec.goals:
            goals[g] = {"keeps": f"{spec.goals[g].hold.op} {spec.goals[g].hold.value:g}", "of": str(spec.goals[g].of)}
    r = b.resident
    return 200, {
        "name": name, "item": item_of(h), "rung": "ai", "resident": True,
        **({"agent": r.shared, "blocks": [x.name for x in group(spec, r.shared)]} if r.shared else {}),
        "config": {"materialization": r.materialization, "states": list(r.states), "handoff": r.handoff, "gap": r.gap,
                   "turns_an_hour": r.turns_an_hour,
                   **({"sessions": {"by": r.by, "most": r.most, "items_each": r.items_each, "warm": r.warm,
                                    "idle": r.idle, "keep": r.keep}, "with": list(r.with_)} if r.many else {})},
        **({"sessions": sessions_of(p, name), "waiting": fields.get("seats_waiting") or [],
            "processes": live.get("sessions") or {}} if r.many else {}),
        "state": live.get("state") or "stopped", "live": live,
        "queue": bt.queue(p, b), "object": {"state": it.state if it else None, "fields": fields},
        "session": session, "goals": goals,
        "asks": [e for e in inbox.entries(p, spec, time.time()) if e.get("block") == name],
        "conversation": sessionlog.conversation(p.events, session, CONVERSATION) if session else [],
        "chat": {"post": "/api/message", "body": {"text": "...", "about": f"block.{name}"}},
    }
