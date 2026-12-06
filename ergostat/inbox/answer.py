"""The answer to an entry of the inbox (SPEC §12o), whatever its kind, through the path that kind has always had: a
gated action's ``gate.approve`` / ``deny``; a person's report (``agent.ran``, and what they moved); an advised
command's ``block.approved`` or ``block.denied``; a step test's or a loop's process or gain's ``accept`` / ``dismiss``
(``control.proposals``); a change to the model's ``accept`` / ``dismiss`` (``numbers.proposals``); a held modelling
request's ``reopened`` (back to the modelling loop) or ``dismissed`` (with why: ``numbers.requests.answer``), or, for a
held group of events whose latest draft the judge passed, ``accept``: that draft written as drafted, the owner
overruling the reviewer (``numbers.requests.accept_draft``). Each is an event from whoever answered, as before."""

from __future__ import annotations

import time

from . import entries as en


class AnswerError(ValueError):
    pass


def person_done(p, spec, b, n: float, note: str | None = None, ask: int | None = None, by: str = "owner") -> str:
    """A person block's report: they moved ``n`` along its flow (``ergostat block NAME --done N``). A role in a move
    (``moving:``) whose candidate decided about this ask has the two compared (``ladder.compared``), first."""
    from ..spec.legacy import valve_name
    if getattr(b, "moving", None) is not None:
        from .. import assist
        assist.compare(p, spec, b, ask, float(n), by=by)
    flows = [t.name for t in b.targets() if t.kind == "flow"]
    run = p.events.add("agent.ran", item=b.name, source="person", data={"done": n, "note": note or "", **({"ask": ask} if ask else {})})
    if flows and n > 0:
        p.events.add("valve.opened", item=valve_name(spec, b.name, flows[0]), source=b.name, causedby=run["id"],
                     data={"amount": float(n), "flow": flows[0], **({"note": note} if note else {})})
    return f"recorded: {b.name} moved {n:g}" + (f" along flow.{flows[0]}" if flows else "")


def answer(p, spec, eid: str, verb: str, n: float | None = None, note: str | None = None, by: str = "owner",
           expect: str | None = None) -> dict:
    """``verb``: approve, deny, done (with ``n``) or accept (a held request's draft). Returns the entry answered and
    what became of it. ``expect``: a model change's diff as the owner was shown it (its hash: ``review.diff_of``),
    approved only if that is exactly what would be written."""
    from ..actions import gate
    from ..control import proposals as cp
    from ..numbers import proposals as pr
    from ..numbers import requests as rq
    e = en.find(p, spec, eid)
    if e is None:
        raise AnswerError(f"nothing waiting is {eid!r} (or it is the start of several): ergostat inbox lists them")
    if not e["verbs"]:
        raise AnswerError(f"{e['id']} is not answered from the inbox: {e['link']}")
    if verb not in e["verbs"]:
        raise AnswerError(f"{e['id']} is answered with " + " or ".join(f"--{v}" + (" N" if v == "done" else "")
                                                                      for v in e["verbs"]))
    kind, key, yes = e["kind"], e["id"].split("/", 1)[1], verb == "approve"
    item = None                                           # an action's: the item it is for, shown with the answer
    try:
        if kind == "action":
            a = gate.approve(p, spec, key, by=by, note=note) if yes else gate.deny(p, key, by=by, note=note)
            said, item = a["state"], a.get("item")
        elif kind == "person":
            if n is None:
                raise AnswerError("--done N: how much they moved")
            said = person_done(p, spec, spec.blocks[e["block"]], float(n), note, ask=e["seq"], by=by)
        elif kind == "advise":                            # exactly the ask shown: a newer one is another entry
            p.events.add("block.approved" if yes else "block.denied", item=e["block"], source=by,
                         data={"note": note or "", "ask": e["seq"]})
            said = "approved: it runs with its latest command" if yes else "denied: its command is not run"
        elif kind == "ladder":                           # a move down the ladder, or an action held (ladder/inbox.py)
            from ..ladder import inbox as ladder
            from ..ladder.moves import MoveError
            try:
                said = ladder.answer(p, spec, e, verb, n, note, by=by)
            except MoveError as x:
                raise AnswerError(str(x)) from None
        elif kind == "ask":                              # what modelling could not settle (numbers/assumptions.py)
            from ..numbers import assumptions as asm
            try:
                said = asm.answer(p, spec, key, verb, n, note, by=by)
            except asm.AskError as x:
                raise AnswerError(str(x)) from None
        elif kind == "resident":                         # a resident agent's question (resident/inbox.py)
            from ..resident import inbox as resident
            said = resident.answer(p, e, verb, note, by)
        elif kind == "setpoint":                         # an assumed setpoint, kept or said (numbers/assumed.py)
            from ..numbers import assumed
            if verb == "done" and n is None:
                raise AnswerError("--done N: the level it holds")
            said = assumed.answer(p, spec if spec is not None else p.model.spec, key, verb, n, by=by)
        elif kind == "breaker":                          # a block started by events, reset (SPEC §9.3)
            p.events.add("trigger.reset", item=e["block"], source=by, data={"note": note or "", "tripped": e["seq"]})
            said = "reset: its events start it again"
        elif kind == "ai":                               # the AI hold, lifted now (aihold.py)
            from .. import aihold
            was = aihold.resume(p.dir, p.events, by=by, why="resumed by the owner" + (f": {note}" if note else ""))
            said = ("resumed: the next AI call tests it" if was else "the AI was no longer held")
        elif kind == "request" and verb == "accept":
            said = rq.accept_draft(p, spec if spec is not None else p.model.spec, key, by=by)
        elif kind == "request":
            said = rq.answer(p, spec if spec is not None else p.model.spec, key, yes, note, by=by)
        elif kind == "steptest" or e.get("control"):
            x = {k: v for k, v in en.offers(p)[key].items() if k != "time"} if kind == "steptest" else None
            said = (cp.accept(p, key, by=by, expect=expect, offer=x) if yes
                    else cp.dismiss(p, key, note, offer=x, by=by))["status"]
        else:
            snap = {"at": time.time(), "window": 3600.0, "starts": p.events.first_time()}
            said = (pr.accept(p, key, snap, by=by, expect=expect) if yes else pr.dismiss(p, key, note, by=by))["status"]
    except (gate.GateError, cp.ProposalError, pr.ProposalError, rq.RequestError, KeyError) as x:
        raise AnswerError(str(x)) from None
    from . import history
    history.answered(p, spec, e["id"], verb, by, note, n)  # its history: by whom, and what they said
    return {"id": e["id"], "kind": kind, "verb": verb, "said": said, "summary": e["summary"], "link": e["link"],
            "item": item}
