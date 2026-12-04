"""The role drafter: the modelling template's ``role-drafter`` block (``ladder: draft``; off by default, invariant 12).

Each run, for each role a candidate may be drafted for (``inputs.eligible``: an AI block the owner wrote, standing
alone) with at least ``MIN_KEPT`` runs kept, no draft waiting, none dismissed in the last week and none tried in the
last ``RETRY`` (unless ``MIN_KEPT`` more runs were kept since):

1. **a rule** (no AI, no money): distilled from the kept runs (``rule.py``); offered when it reproduces at least 95%,
   as ``type: emit`` (an event rule) when one can say it as well, else as a program running its ``.rule.json``;
2. else, for a **decision-like** role (``program.decision_like``) and with AI on, **a program** written by the AI
   tier and replayed sandboxed on every kept input (``program.py``); offered when it agrees on at least 90%. At most
   ``most`` programs a run, each call within ``ai-daily``.

What it offers waits in the Inbox (``offer.py``), or is answered by policy under ``accept: all`` unless
``drafted-programs: owner``; a draft that did not agree well enough is recorded as tried (``ladder.tried``)."""

from __future__ import annotations

import json
import time

from .. import inputs
from .. import readings as rd
from . import boxed, offer, program, rule

MIN_KEPT = 20                 # kept runs before a role is drafted for
RETRY = 86400.0               # a role tried and not drafted: tried again after this long


def due(p, spec, role: str, now: float) -> str | None:
    """Why the role is not drafted for now (None: it is due)."""
    if not inputs.eligible(spec, role):
        return "not a role a candidate is drafted for"
    if spec.blocks[role].moving is not None:
        return "moving already"
    s = rd.fold(p, role)
    if s.get("draft"):
        return "a draft waits for an answer"
    if s.get("draft_dismissed") and now - s["draft_dismissed"] < offer.AGAIN:
        return "its last draft was dismissed this week"
    n = inputs.count(p, role)
    if s.get("tried") and now - s["tried"]["time"] < RETRY and n < int(s["tried"].get("kept") or 0) + MIN_KEPT:
        return "tried within the day"                         # (again sooner once as many new runs are kept)
    if n < MIN_KEPT:
        return f"{n} runs kept of the {MIN_KEPT} a draft needs"
    return None


def run(p, ai: bool = False, model: str = "haiku", daily: float = 10.0, programs: str = "ask", most: int = 1,
        now: float | None = None, on_call=None, by: str = offer.DRAFTER) -> dict:
    """One pass: ``{"drafted": [{role, rung, candidate, said}], "tried": [...], "said": [...]}``."""
    now = time.time() if now is None else now
    spec = p.model.spec
    out: dict = {"drafted": [], "tried": [], "said": []}
    left = most
    for role in sorted(spec.blocks):
        why = due(p, spec, role, now)
        if why is not None:
            if inputs.eligible(spec, role) and spec.blocks[role].moving is None:
                out["said"].append(f"{role}: {why}")
            continue
        b = spec.blocks[role]
        kept = inputs.kept(p, role)
        r = rule.distill(kept)
        if r is not None and r["reproduced"][1] and r["reproduced"][0] / r["reproduced"][1] >= rule.SHARE:
            from .replay import replay
            rp = replay(b, kept, lambda ctx, r=r: rule.lines(rule.decide(r, ctx), rule.item_of(ctx), rule.fields(ctx)))
            if rp["share"] is not None and rp["share"] >= rule.SHARE:
                text = json.dumps({k: v for k, v in r.items() if k != "reproduced"}, indent=1, sort_keys=True) + "\n"
                em = as_emit(b, kept, r, rp)
                d = offer.record(p, spec, role, "rule", text, em[1] if em else rp, rule.said(r), by=by,
                                 emit=em[0] if em else None)
                out["drafted"].append({"role": role, "rung": "rule", "candidate": d["data"]["candidate"],
                                       "said": rp["said"]})
                continue
        not_dl = program.decision_like(kept)
        if not_dl is not None:
            offer.tried(p, role, "rule", f"no rule reproduces it ({_share(r)}); {not_dl}", by=by)
            out["tried"].append({"role": role, "why": not_dl})
            continue
        if not ai:
            offer.tried(p, role, "rule", f"no rule reproduces it ({_share(r)}); a program needs ai: true", by=by)
            out["tried"].append({"role": role, "why": "ai is off"})
            continue
        if left <= 0:
            out["said"].append(f"{role}: due; {most} program(s) drafted this run already")
            continue
        left -= 1
        got = program.draft(p, spec, b, kept, model, daily, by, on_call=on_call)
        if got.get("capped"):
            out["said"].append(f"{role}: not drafted: {got['capped']}")
            break
        if got.get("code"):
            d = offer.record(p, spec, role, "program", got["code"], got["replay"],
                             f"a program written by the AI tier ({model}), {got['tries']} call(s)",
                             hold="owner" if programs == "owner" else "ask", sandbox=boxed.WORDS, cost=got["cost"],
                             by=by)
            out["drafted"].append({"role": role, "rung": "program", "candidate": d["data"]["candidate"],
                                   "said": got["replay"]["said"]})
        else:
            offer.tried(p, role, "program", got.get("why") or "no program agreed well enough", got.get("replay"), by=by)
            out["tried"].append({"role": role, "why": got.get("why")})
    return out


def as_emit(b, kept: list[dict], r: dict, rp: dict) -> tuple[dict, dict] | None:
    """The rule as an event rule (``type: emit``) and its replay, when an emit block can say it and it reproduces the
    kept runs as well as the JSON rule (docs/proposals/block-type-names.md §3); else None (a ``program`` running it)."""
    from .replay import replay
    em = rule.as_emit(r)
    if em is None:
        return None
    try:
        compiled = rule.emitter(em)
    except ValueError:
        return None
    ep = replay(b, kept, lambda ctx: rule.emit_lines(compiled, ctx))
    return (em, ep) if ep["agreed"] >= rp["agreed"] and not ep["failed"] else None


def _share(r: dict | None) -> str:
    if not r:
        return "nothing to distil"
    k, n = r["reproduced"]
    return f"the best, {rule.said(r)}, reproduces {k} of {n}"
