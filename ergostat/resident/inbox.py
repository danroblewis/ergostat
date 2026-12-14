"""A resident's questions for the owner, as Inbox entries (SPEC §12o, kind ``resident``): each ``{"ask": ...}`` its
turn said (``ergostat.resident.asked``) waits until the owner answers it, approve (yes) or deny (no), with a note
(``ergostat.resident.answered``), which its next turn is given (and which wakes it). An ask about an item that has
left the resident's states (the work went on without the answer) no longer waits: superseded. A question asked again
while the same one waits (``same``) is not opened again (``sort``), and each turn is told which of its questions still
wait (``waiting``), so the Inbox holds one entry for it however many turns pass before the owner answers."""

from __future__ import annotations

import re

from . import ANSWERED, ASKED, home, item_of, residents


def _open(p, spec, b) -> list[tuple[dict, dict]]:
    """Its asks still waiting for the owner, as (event, data): unanswered, not superseded (an ask about an item that
    has left its states)."""
    from ..spec import items as its
    evs = p.events.query(n=200, item=item_of(home(b)), type=f"{ASKED},{ANSWERED}")
    done = {(e.get("data") or {}).get("ask") for e in evs if e["type"] == ANSWERED}
    r = b.resident
    shared = home(b) != b.name                      # (a session its agent shares: each ask is one block's)
    out = []
    for e in evs:
        d = e.get("data") or {}
        if e["type"] != ASKED or d.get("ask") in done:
            continue
        if shared and (d.get("block") or b.name) != b.name:
            continue
        item = d.get("item")
        if item and r.materialization and r.states:
            it = its.one(p.events, spec, item)
            if it is not None and it.state not in r.states:
                continue                                     # the work went on without it
        out.append((e, d))
    return out


def waiting(p, spec, b) -> list[dict]:
    """Its questions the owner has not answered yet: ``ask``, ``item``, ``question``, ``session``, ``turn``, ``time``."""
    return [{"ask": d.get("ask"), "item": d.get("item"), "question": d.get("question"), "session": d.get("session"),
             "turn": d.get("turn"), "time": e.get("time")} for e, d in _open(p, spec, b)]


def _words(q) -> str:
    return " ".join(re.findall(r"\w+", str(q or "").lower()))


def same(a: dict, w: dict) -> bool:
    """An ask the same as a waiting one: about the same item (one question about an item waits at a time, however it
    is worded), or, about none, the same words (case, spacing and punctuation aside)."""
    if a.get("item") or w.get("item"):
        return a.get("item") == w.get("item")
    return _words(a.get("question")) == _words(w.get("question"))


def sort(p, spec, b, asks: list[dict]) -> list[tuple[dict, str | None]]:
    """A turn's asks, each with the id of the waiting ask it repeats (None: a new question for the Inbox). An ask
    the same as one already waiting (from any of its sessions) is not opened again: its turn's ``asked_again`` links
    it to the waiting one, and its next turn is told that one still waits; two the same in one turn are opened once."""
    try:
        open_ = waiting(p, spec, b)
    except Exception:                                    # (never a reason to lose a question)
        open_ = []
    out = []
    for a in asks:
        was = next((w for w in open_ if same(a, w)), None)
        out.append((a, was["ask"] if was else None))
        if was is None:
            open_.append({**a, "ask": None})
    return out


def entries(p, spec, now: float) -> list[dict]:
    from ..claims.record import rung_of
    out = []
    for b in residents(spec):
        for e, d in _open(p, spec, b):
            item = d.get("item")
            # (a session's ask links to that session, whose page says what it holds and its conversation; one of a
            # resident of one session, to the asked item, or the resident's object)
            session = d.get("session") if isinstance(d.get("session"), str) and d["session"].startswith("session/") else ""
            who = f"{b.name}'s session {session.removeprefix('session/')}" if session else b.name
            out.append({"id": f"resident/{b.name}/{d.get('ask')}", "kind": "resident", "block": b.name,
                        "seq": e["seq"], "ask": d.get("ask"), "about": item or "", "session": session,
                        "from": {"name": b.name, "rung": rung_of(spec, b.name) or "ai"}, "time": e["time"],
                        "link": f"/{session}" if session else f"/{item}" if item else f"/{item_of(home(b))}",
                        "verbs": ["approve", "deny"], "class": f"resident:{b.name}", "why": "",
                        "summary": f"{who} asks" + (f" about {item}" if item else "") + f": {d.get('question')}",
                        "waits": "approve is yes, deny is no; a note goes with either, and its next turn is given it"})
    return out


def answer(p, e: dict, verb: str, note: str | None, by: str) -> str:
    spec = getattr(p.model, "spec", None)
    b = spec.blocks.get(e["block"]) if spec is not None else None
    name = home(b) if b is not None and getattr(b, "resident", None) is not None else e["block"]
    p.events.add(ANSWERED, item=item_of(name), source="ergostat",
                 data={"ask": e["ask"], "verdict": "approved" if verb == "approve" else "denied",
                       "note": note or "", "by": by, "about": e.get("about"),
                       **({"block": e["block"]} if name != e["block"] else {})})
    return f"answered: {e['block']} is given it in its next turn"
