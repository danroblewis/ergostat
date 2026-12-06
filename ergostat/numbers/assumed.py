"""A goal whose setpoint is assumed (SPEC §8, *An assumed setpoint*): a loop modelling3 found whose records say no
setpoint (none they carry, none handed to it, its action crossing 0 outside the levels it kept) is written held at the
median level it kept, ``assumed:`` saying so, and asked of the owner in the Inbox (the owner, 2026-12-06: the
insight hunt's "no setpoint gate: use the median and ask", approved as "yes sure").

The question is a decision answered on the page (``setpoint/GOAL``): **keep** the assumed setpoint (``assumed:``
taken off: it is the owner's now), or **say** the level it holds (``hold:`` set to it, ``assumed:`` taken off). Either
is written as the owner's own change, accepted at once, as a goal saved from the Query page is
(``goalfrom.save``). Nothing waits on the answer: the loop is in the model, judged and verified as any other."""

from __future__ import annotations

import time

KIND = "setpoint"
OPS = {"<=": "≤", ">=": "≥", "==": "=", "<": "<", ">": ">"}


def assumed_goals(spec) -> list:
    return [g for g in (spec.goals or {}).values() if getattr(g, "assumed", None)]


def _controllers(spec, g) -> list[str]:
    try:
        return list(spec.loop(g.name).controllers)
    except Exception:                                   # noqa: BLE001  (a goal no block serves: none named)
        return []


def _value(v: float) -> str:
    from .yamledit import number
    return number(float(v))


def _since(p, g, now: float) -> float:
    """When the goal was written: the model change that added it (``inferred:``), else now."""
    ref = str(getattr(g, "inferred", "") or "")
    if "/" in ref:
        from . import proposals as pr
        x = pr.stored(p).get(ref.split("/", 1)[1]) or {}
        for k in ("decided", "made", "created"):
            if x.get(k):
                return float(x[k])
    return now


def entries(p, spec, now: float) -> list[dict]:
    """Each goal with an assumed setpoint, as a question for the owner (the Inbox, SPEC §12o)."""
    out = []
    for g in assumed_goals(spec):
        who = _controllers(spec, g)
        ctl = who[0] if who else "its controller"
        st = spec.stocks.get(g.of.name) if g.of.kind == "stock" else None
        unit = (st.unit if st is not None else "") or ""
        said = f"{OPS.get(g.hold.op, g.hold.op)} {_value(g.hold.value)}"
        out.append({"id": f"{KIND}/{g.name}", "kind": KIND, "time": _since(p, g, now), "class": f"{KIND}:{g.name}",
                    "link": f"/goals/{g.name}", "verbs": ["approve", "done"], "why": "", "unit": unit,
                    "type": "question", "subject": f"goal.{g.name}",
                    "from": {"name": "modelling3", "rung": "program"},
                    "summary": f"Is {_value(g.hold.value)} the level {ctl} holds {g.of.name} at?",
                    "title": f"{ctl}: is {g.of.name} {said} what it holds?",
                    "waits": f"its setpoint is assumed: {g.assumed}",
                    "details": [{"check": "assumed", "part": f"goal.{g.name}", "says": g.assumed},
                                *([{"check": "found", "part": f"goal.{g.name}", "says": g.description}]
                                  if g.description else [])],
                    "links": [{"label": f"goal {g.name}", "link": f"/goals/{g.name}"},
                              *({"label": f"{ctl} on the Blocks diagram",
                                 "link": f"/diagram?view=blocks&around=block/{ctl}"} for _ in who[:1])],
                    "buttons": [{"verb": "approve", "label": f"Yes, {_value(g.hold.value)}"},
                                {"verb": "done", "label": "Set it"}]})
    return out


def answer(p, spec, goal: str, verb: str, n: float | None = None, by: str = "owner") -> str:
    """The owner's answer: ``approve`` keeps the assumed setpoint, ``done`` with ``n`` says the level it holds. Written
    as the owner's change, accepted at once. Raises ``proposals.ProposalError`` when it cannot be written."""
    from . import improve as imp
    from . import proposals as pr
    from . import trial as tr
    from . import version as ver
    from . import yamledit as ye
    g = spec.goals.get(goal)
    if g is None or not getattr(g, "assumed", None):
        raise pr.ProposalError(f"goal {goal}: no assumed setpoint to answer")
    if verb == "done" and n is None:
        raise pr.ProposalError("--done N: the level it holds")
    _, path, at = imp._part(spec, f"goal.{goal}")
    edits = []
    hold = f"{g.hold.op} {_value(n)}" if verb == "done" else None
    if hold is not None:
        edits += imp.edits(spec, [{"part": f"goal.{goal}", "set": {"hold": hold}}])
    rm = ye.remove_key(path, at, "assumed")
    if rm is not None:
        edits.append(rm)
    if not edits:
        raise pr.ProposalError(f"goal {goal}: nothing to write")
    try:
        texts = tr.texts_after(edits)
    except (ye.EditError, tr.TrialError) as e:
        raise pr.ProposalError(f"not written: {e}") from None
    _, problems = tr.compiled(p.model.path, texts, findings=True)
    errors = [str(x) for x in problems if x.level == "error"]
    if errors:
        raise pr.ProposalError("not written: it does not pass check: " + "; ".join(errors[:3]))
    v = ver.version(spec)
    words = (f"its setpoint said by the owner: {hold}" if hold else
             f"its assumed setpoint kept by the owner: {g.hold.op} {_value(g.hold.value)}")
    x = {"kind": "control", "made_by": by, "scope": "answer", "scope_words": "answered in the Inbox",
         "title": f"Goal {goal}: {hold or 'setpoint kept'}", "target": f"goal.{goal}", "parts": [f"goal.{goal}"],
         "touched": [], "reason": f"the owner answered whether {goal}'s assumed setpoint is the level it holds",
         "change": words, "findings": {"answered": [], "new": [], "notes_answered": [], "notes_new": []},
         "edit": pr._joined(edits), "status": "pending", "created": time.time(), "structure": ver.structure(spec),
         "version": v}
    with pr.locked(p):
        props = pr.stored(p)
        pid = pr._id("goal", goal, v, words, time.time())
        props[pid] = x = {**x, "id": pid}
        pr.save(p, props)
    snap = {"at": time.time(), "window": 3600.0, "starts": p.events.first_time()}
    pr.accept(p, x["id"], snap, by=by)
    return words
