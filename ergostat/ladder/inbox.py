"""The ladder's decisions in the Inbox (kind ``ladder``, docs/bible/proposals/ladder-moves.md §3, §6): each move or
return proposed, with its evidence (``ladder/ROLE``), and each action held for its incumbent or the owner
(``ladder/ROLE~ABOUT``). Answered through ``inbox/answer.py`` like every other kind."""

from __future__ import annotations

import time

from . import core
from . import moves as mv
from . import readings as rd

KIND = "ladder"


def act_outside(p, spec, role: str, dec: dict, run: str | None = None) -> None:
    """A decision taken through the role's outputs from outside the engine (an answer in the Inbox): a flow moved is
    the role's valve opened, an auxiliary set is its reading. A command to a block or a goal's setpoint is the running
    engine's to take: refused here, said."""
    from ..spec.legacy import valve_name
    b = spec.blocks[role]
    outs = {str(r): r for r in b.targets()}
    for k, amount in (dec.get("outs") or {}).items():
        r = outs.get(k)
        if r is None:
            raise mv.MoveError(f"{k} is not one of {role}'s outputs: nothing outside the role's valves is changed")
        if r.kind == "flow":
            p.events.add("valve.opened", item=valve_name(spec, role, r.name), source=role, causedby=run,
                         data={"amount": float(amount), "flow": r.name, "note": "by the ladder's approval"})
        elif r.kind == "auxiliary":
            p.measurements.add(f"sensor/{r.name}.set", float(amount))
            p.events.add("auxiliary.set", item=r.name, source=role, causedby=run, data={"value": float(amount)})
        else:
            raise mv.MoveError(f"{k}: a command to a {r.kind} is taken by the running engine, not from the Inbox")


def _person(spec, role: str) -> bool:
    from ..claims.record import rung_of
    return rung_of(spec, role) == "person"


def entries(p, spec, now: float | None = None) -> list[dict]:
    now = time.time() if now is None else now
    out = _drafts(p, spec)
    for name, b in spec.blocks.items():
        s = rd.fold(p, name)
        if getattr(b, "moving", None) is None and s["alone"] is None:
            continue                                          # (a candidate alone: its outcomes may return it)
        for h in (s["held"].values() if b.moving is not None else ()):
            inc = h.get("incumbent")
            person = _person(spec, name)
            said = (f"{b.moving.to} would do {core.said(h['decision'])} on {h['about']}"
                    + ("" if person else f"; {name} would do {core.said(inc)}"))
            out.append({"id": f"{KIND}/{name}~{h['about']}", "kind": KIND, "class": f"ladder:{name}", "block": name,
                        "time": h["time"], "seq": h.get("seq"), "link": f"/item/{core.item_of(name)}", "verbs":
                        ["approve", "deny", "done"] if person else ["approve", "deny"],
                        "summary": f"{name}: {said}", "title": f"Approve {b.moving.to}'s action for {name}?",
                        "waits": "held for you: " + ("the incumbent checks it" if person
                                                     else "the candidate and the incumbent disagree"),
                        "buttons": [{"verb": "approve", "label": f"Do what {b.moving.to} decided"},
                                    {"verb": "deny", "label": "Do it the incumbent's way" if not person
                                     else "Do nothing"}]
                        + ([{"verb": "done", "label": "Correct it: done N"}] if person else []),
                        "type": "action", "from": {"name": b.moving.to, "rung": None}})
        try:
            got = mv.assess(p, spec, name, now)
        except Exception:                                     # one role that cannot be read leaves the others
            got = None
        if got:
            ret = got["kind"] == "return"
            out.append({"id": f"{KIND}/{name}", "kind": KIND, "class": f"ladder:{name}", "block": name,
                        "time": s["last"] or now, "link": f"/item/{core.item_of(name)}", "verbs": ["approve", "deny"],
                        "summary": got["summary"], "title": f"{name} {'returns' if ret else 'moves'}: "
                        f"{got['from']['phase']} → {got['to']['phase']}", "waits": got["evidence"],
                        "buttons": [{"verb": "approve", "label": "Return it" if ret else "Move it"},
                                    {"verb": "deny", "label": "Keep it as it is"}],
                        "type": "change", "asked": got,
                        "evidence": {"why": got["evidence"], "findings": []},
                        "from": {"name": "ergostat", "rung": None}})
    return out


def _drafts(p, spec) -> list[dict]:
    """A candidate drafted for a role, waiting for the owner (ladder/draft/offer.py): one entry a role."""
    from .draft import offer
    from .inputs import eligible
    out = []
    for name in spec.blocks:
        if not eligible(spec, name):
            continue
        try:
            d = offer.pending(p, spec, name)
            if d is not None:
                out.append(offer.entry(p, spec, d))
        except Exception:                                     # one role that cannot be read leaves the others
            continue
    return out


def answer(p, spec, e: dict, verb: str, n: float | None = None, note: str | None = None, by: str = "owner") -> str:
    """The owner's (or the incumbent person's) answer to a ladder entry."""
    key = e["id"].split("/", 1)[1]
    if key.endswith(":draft"):                                # a drafted candidate: added and shadowed, or dropped
        from .draft import offer
        role = key.removesuffix(":draft")
        try:
            if verb == "approve":                             # (under accept: all, the answer is recorded by policy)
                got = offer.accept(p, role, by=by)
                return f"{role}: {got['candidate']} added, shadowing it (written to the model)"
            offer.dismiss(p, role, by=by, why=note)
            return f"{role}: the draft dropped; none drafted for it for a week"
        except offer.OfferError as x:
            raise mv.MoveError(str(x)) from None
    role, _, about = key.partition("~")
    b = spec.blocks.get(role)
    if b is None or (b.moving is None and (about or rd.fold(p, role)["alone"] is None)):
        raise mv.MoveError(f"{role} is no longer moving")
    if not about:
        asked = e.get("asked") or mv.assess(p, spec, role)
        if asked is None:
            raise mv.MoveError(f"nothing is asked of {role} now")
        if verb == "approve":
            got = mv.accept(p, role, asked, by=by)
            return f"{role}: {got['to']['phase']} (written to the model)"
        mv.dismiss(p, role, asked, by=by, why=note)
        return f"{role}: kept as it is; not asked again for the next {rd.N} compared"
    h = rd.fold(p, role)["held"].get(about)
    if h is None:
        raise mv.MoveError(f"{about} is no longer held for {role}")
    own = None
    if verb == "done":
        flows = [str(r) for r in b.targets() if r.kind == "flow"]
        own = core.decision({flows[0]: n} if flows and n else {}, note)   # (the note: their word, when it decides one)
        verb = "deny"
    elif verb == "deny" and _person(spec, role):
        own = core.decision()
    got = core.answer_held(p, role, b.moving, h, verb, lambda d: act_outside(p, spec, role, d, h.get("run")), by,
                           own=own, person=_person(spec, role), incumbent_by=role)
    return f"{role}: did {core.said(got['acted'])}"
