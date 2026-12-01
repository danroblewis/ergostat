"""The ladder's moves at run time (docs/bible/proposals/ladder-moves.md §2–5), whoever drives them (the engine, or a
simulation): a decision normalised and compared; the candidate deciding beside the incumbent (shadow), acting under
approval (sampled), and nothing running at all (the retired check). Every step is a ``ladder.*`` event about the
role's object, ``ergostat.ladder/ROLE``; the record is the only store.

A **decision** is ``{"outs": {"flow.done": 3.0}, "verdict": "urgent"}``: what a run would command through the role's
outputs (amounts of zero dropped) and the word it decided (or None)."""

from __future__ import annotations

import json
import math
import random

LADDER = "ergostat.ladder"
SOURCE = "ergostat"
SAMPLE_SEED = None          # a test's: a fixed seed for the draws (None: the system's randomness)


def item_of(role: str) -> str:
    return f"{LADDER}/{role}"


# ---- decisions

def decision(outs: dict | None = None, verdict=None) -> dict:
    """A decision, normalised: amounts as floats, zeros dropped, the verdict a trimmed word or None."""
    o = {}
    for k, v in (outs or {}).items():
        try:
            x = float(v)
        except (TypeError, ValueError):
            continue
        if x and math.isfinite(x):
            o[str(k)] = x
    w = str(verdict).strip() if verdict is not None else ""
    return {"outs": dict(sorted(o.items())), "verdict": w or None}


def of_lines(b, lines) -> dict:
    """What a block's output lines would do, never done: its commands to its outputs and its decision word. Event lines
    and anything else are left out (a candidate deciding records nothing but its decision)."""
    outs, verdict, targets = {}, None, b.targets()
    for raw in lines:
        try:
            obj = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            continue
        if not isinstance(obj, dict) or "event" in obj:
            continue
        if "decision" in obj:
            verdict = obj["decision"]
            continue
        amount = obj.get("moved", obj.get("command", obj.get("value")))
        if isinstance(amount, dict):
            amount = amount.get("amount")
        if amount is None or isinstance(amount, bool):
            continue
        name = obj.get("out")
        if name is None:
            want = "flow" if "moved" in obj else "block" if "command" in obj else None
            pick = targets if len(targets) == 1 else [r for r in targets if r.kind == want]
            r = pick[0] if len(pick) == 1 else None
        elif name in b.outputs and len(b.outputs[name]) == 1:
            r = b.outputs[name][0]
        else:
            r = next((t for t in targets if str(t) == str(name)), None)
        if r is None:
            continue
        try:
            a = float(amount)
        except (TypeError, ValueError):
            continue
        key = str(r)
        outs[key] = outs.get(key, 0.0) + a if r.kind == "flow" else a     # a flow's moves add up; a command is its last
    return decision(outs, verdict)


def agree(a: dict, b: dict, within: float = 0.0, share: bool = False) -> bool:
    """The same verdict (case aside; both none agrees) and the same outputs commanded, each amount within ``within``
    (a share of the larger, with ``share``)."""
    va, vb = (a.get("verdict") or "").lower(), (b.get("verdict") or "").lower()
    if va != vb:
        return False
    oa, ob = a.get("outs") or {}, b.get("outs") or {}
    if set(oa) != set(ob):
        return False
    for k in oa:
        x, y = float(oa[k]), float(ob[k])
        room = within * max(abs(x), abs(y)) if share else within
        if abs(x - y) > room + 1e-9:
            return False
    return True


def lean(d: dict) -> dict:
    """An incumbent's decision as ``ladder.compared`` keeps it: its events and drafts are in the record already (caused
    by its run), so only how many."""
    out = {k: v for k, v in d.items() if k not in ("events", "drafts")}
    for k in ("events", "drafts"):
        if d.get(k):
            out[k] = len(d[k])
    return out


def said(d: dict | None) -> str:
    """A decision in words: "flow.done 3, urgent"; "nothing"."""
    if not d:
        return "nothing"
    parts = [f"{k} {v:g}" for k, v in (d.get("outs") or {}).items()] + ([d["verdict"]] if d.get("verdict") else [])
    for k, word in (("events", "event"), ("drafts", "draft"), ("actions", "action")):
        n = d.get(k) if isinstance(d.get(k), int) else len(d.get(k) or [])
        if n:
            parts.append(f"{n} {word}{'s' if n != 1 else ''}")
    return ", ".join(parts) or "nothing"


# ---- the draw (the owner, 2026-11-30: "choose a few instances to do randomly")

_rng = random.Random(SAMPLE_SEED)


def seed(n) -> None:
    """A test's: the draws from here on repeat."""
    _rng.seed(n)


def draw(share: float, rng=None) -> dict:
    """One draw for the sample: ``{draw, share, chosen}``, recorded with the decision so the sample is honest."""
    x = (rng or _rng).random()
    return {"draw": round(x, 6), "share": share, "chosen": x < share}


# ---- the events (the contract's, docs/bible/proposals/ladder-moves.md §1)

def _add(p, what: str, role: str, data: dict, by: str = SOURCE, causedby: str | None = None, at=None) -> dict:
    return p.events.add(f"ladder.{what}", item=item_of(role), source=by, causedby=causedby, at=at,
                        data={"role": role, **data})


def decided(p, role, by, phase, about, dec, run=None, cost=None, sampled=None, held=False, at=None,
            own_run=None) -> dict:
    """``run``: the incumbent's run it decided beside (or, acting, its own); ``own_run``: the candidate's own run that
    decided, when it ran as one (``ergostat.run/CANDIDATE/RUN``), so a comparison links to both."""
    return _add(p, "decided", role, {"by": by, "phase": phase, "about": about, "decision": dec, "run": run,
                                     **({"own_run": own_run} if own_run else {}),
                                     **({"cost": cost} if cost is not None else {}),
                                     **({"sampled": sampled} if sampled is not None else {}),
                                     **({"held": True} if held else {})}, causedby=run, at=at)


def skipped(p, role, about, phase, why, sampled=None, at=None) -> dict:
    return _add(p, "skipped", role, {"about": about, "phase": phase, "why": why,
                                     **({"sampled": sampled} if sampled is not None else {})}, at=at)


def compared(p, role, about, ok: bool, incumbent: dict, at=None, effects: dict | None = None) -> dict:
    return _add(p, "compared", role, {"about": about, "agree": bool(ok), "incumbent": incumbent,
                                      **({"effects": effects} if effects else {})}, at=at)


def approved(p, role, about, action, by, at=None) -> dict:
    return _add(p, "approved", role, {"about": about, "action": action}, by=by, at=at)


def corrected(p, role, about, action, by, at=None) -> dict:
    return _add(p, "corrected", role, {"about": about, "action": action}, by=by, at=at)


def moved(p, role, frm: dict, to: dict, why: str, by: str, returned: bool = False, at=None, was=None) -> dict:
    """``was``: a move to alone's, what it takes away (``moves.kept``), so a return can write it back."""
    return _add(p, "returned" if returned else "moved", role, {"from": frm, "to": to, "why": why,
                                                                **({"was": was} if was else {})}, by=by, at=at)


def dismissed(p, role, to: dict, why: str, by: str, at=None) -> dict:
    return _add(p, "dismissed", role, {"to": to, "why": why}, by=by, at=at)


# ---- the phases

def shadow(p, role: str, mv, about, incumbent: dict, incumbent_by: str, decide, budget_why=None, run=None,
           incumbent_cost=None, rng=None, at=None, compare=None) -> dict:
    """The incumbent acted (``incumbent``, its decision); the candidate decides on the same input, sampled, never
    acting. ``decide()`` → (decision, cost); ``budget_why``: why the day's budget leaves no room (then skipped, never
    queued); ``compare(candidate's, incumbent's)`` → (agree, how): what each made compared (``effects.py``; by default
    the decisions alone). ``decide()`` may also give the candidate's own run's id, third. Returns what happened:
    ``{"skipped": why}`` or ``{"decision", "agree"}``."""
    s = draw(mv.sample, rng)
    if not s["chosen"]:
        skipped(p, role, about, mv.phase, "sample", s, at=at)
        return {"skipped": "sample"}
    if budget_why:
        skipped(p, role, about, mv.phase, f"budget: {budget_why}", s, at=at)
        return {"skipped": "budget"}
    try:
        got = decide()
    except Exception as e:                                  # a candidate that cannot decide: said, never fatal
        skipped(p, role, about, mv.phase, f"the candidate failed: {type(e).__name__}: {e}", s, at=at)
        return {"skipped": "failed"}
    dec, cost, own = got[0], got[1], (got[2] if len(got) > 2 else None)
    decided(p, role, mv.to, mv.phase, about, dec, run=run, cost=cost, sampled=s, at=at, own_run=own)
    how = None
    if compare is not None:
        ok, how = compare(dec, incumbent)
    else:
        ok = agree(dec, incumbent, mv.within, mv.share)
    compared(p, role, about, ok, {"decision": lean(incumbent), "by": incumbent_by,
                                  **({"cost": incumbent_cost} if incumbent_cost is not None else {})}, at=at,
             effects=how if how and set(how) - {"decision"} else None)
    return {"decision": dec, "agree": ok, **({"effects": how} if how else {})}


def approval(p, role: str, mv, about, decide, act, person: bool, incumbent_by: str, decide_incumbent=None,
             run=None, all_checked: bool = False, rng=None, at=None) -> dict:
    """The candidate acts, its action (or a sample of them) checked by the incumbent. ``decide()`` → (decision,
    cost); ``act(decision)`` takes it through the role's outputs. Not drawn for checking: acted on at once (approved
    ``by: sample``). Drawn, a person's: held in the Inbox; a machine's: ``decide_incumbent()`` → (decision, cost),
    agreeing acted on, a mismatch held for the owner. ``all_checked``: a return is waiting, so every action is
    checked. Returns ``{"acted"|"held", "decision", "agree"?}``."""
    dec, cost = decide()
    s = draw(1.0 if all_checked else mv.sample, rng)
    if not s["chosen"]:
        decided(p, role, mv.to, mv.phase, about, dec, run=run, cost=cost, sampled=s, at=at)
        act(dec)
        approved(p, role, about, dec, "sample", at=at)
        return {"acted": True, "decision": dec}
    if person:
        decided(p, role, mv.to, mv.phase, about, dec, run=run, cost=cost, sampled=s, held=True, at=at)
        return {"held": True, "decision": dec}
    mine, icost = decide_incumbent()
    ok = agree(dec, mine, mv.within, mv.share)
    decided(p, role, mv.to, mv.phase, about, dec, run=run, cost=cost, sampled=s, held=not ok, at=at)
    compared(p, role, about, ok, {"decision": mine, "by": incumbent_by,
                                  **({"cost": icost} if icost is not None else {})}, at=at)
    if ok:
        act(dec)
        approved(p, role, about, dec, incumbent_by, at=at)
        return {"acted": True, "decision": dec, "agree": True}
    return {"held": True, "decision": dec, "incumbent": mine, "agree": False}


def answer_held(p, role: str, mv, held: dict, verb: str, act, by: str, own: dict | None = None,
                person: bool = True, incumbent_by: str = "person", at=None) -> dict:
    """The answer to a held action (``held``: the fold's, ``{about, decision, incumbent?}``): ``approve`` takes the
    candidate's decision; ``deny`` takes ``own`` (the person's correction) or, for a machine's mismatch, the
    incumbent's decision. A person's answer is compared here (their approval is their agreeing)."""
    about, dec = held["about"], held["decision"]
    if verb == "approve":
        act(dec)
        if person:
            compared(p, role, about, True, {"decision": dec, "by": incumbent_by}, at=at)
        approved(p, role, about, dec, by, at=at)
        return {"acted": dec}
    instead = own if own is not None else held.get("incumbent") or decision()
    act(instead)
    if person:
        compared(p, role, about, agree(dec, instead, mv.within, mv.share), {"decision": instead, "by": incumbent_by},
                 at=at)
    corrected(p, role, about, instead, by, at=at)
    return {"acted": instead}


def retired_check(p, role: str, about, at=None) -> dict:
    """A run the role would have had: nothing runs (its decision is nothing, by ``retired``)."""
    return decided(p, role, "retired", "check", about, decision(), at=at)
