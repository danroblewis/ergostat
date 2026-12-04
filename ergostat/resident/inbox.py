"""A resident's questions for the owner, as Inbox entries (SPEC §12o, kind ``resident``): each ``{"ask": ...}`` its
turn said (``ergostat.resident.asked``) waits until the owner answers it, approve (yes) or deny (no), with a note
(``ergostat.resident.answered``), which its next turn is given (and which wakes it). An ask about an item that has
left the resident's states (the work went on without the answer) no longer waits: superseded."""

from __future__ import annotations

from . import ANSWERED, ASKED, item_of, residents


def entries(p, spec, now: float) -> list[dict]:
    from ..claims.record import rung_of
    from ..spec import items as its
    out = []
    for b in residents(spec):
        evs = p.events.query(n=200, item=item_of(b.name), type=f"{ASKED},{ANSWERED}")
        done = {(e.get("data") or {}).get("ask") for e in evs if e["type"] == ANSWERED}
        r = b.resident
        for e in evs:
            d = e.get("data") or {}
            if e["type"] != ASKED or d.get("ask") in done:
                continue
            item = d.get("item")
            if item and r.projection and r.states:
                it = its.one(p.events, spec, item)
                if it is not None and it.state not in r.states:
                    continue                                 # the work went on without it
            # (a session's ask links to that session, whose page says what it holds and its conversation; one of a
            # resident of one session, to the asked item, or the resident's object)
            session = d.get("session") if isinstance(d.get("session"), str) and d["session"].startswith("session/") else ""
            who = f"{b.name}'s session {session.removeprefix('session/')}" if session else b.name
            out.append({"id": f"resident/{b.name}/{d.get('ask')}", "kind": "resident", "block": b.name,
                        "seq": e["seq"], "ask": d.get("ask"), "about": item or "", "session": session,
                        "from": {"name": b.name, "rung": rung_of(spec, b.name) or "ai"}, "time": e["time"],
                        "link": f"/{session}" if session else f"/{item}" if item else f"/{item_of(b.name)}",
                        "verbs": ["approve", "deny"], "class": f"resident:{b.name}", "why": "",
                        "summary": f"{who} asks" + (f" about {item}" if item else "") + f": {d.get('question')}",
                        "waits": "approve is yes, deny is no; a note goes with either, and its next turn is given it"})
    return out


def answer(p, e: dict, verb: str, note: str | None, by: str) -> str:
    p.events.add(ANSWERED, item=item_of(e["block"]), source="ergostat",
                 data={"ask": e["ask"], "verdict": "approved" if verb == "approve" else "denied",
                       "note": note or "", "by": by, "about": e.get("about")})
    return f"answered: {e['block']} is given it in its next turn"
