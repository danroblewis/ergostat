"""When a role's move goes on, and when it goes back (docs/bible/proposals/ladder-moves.md §6): each a proposal with
its evidence, asked of the owner in the Inbox; nothing moves without their answer. An accepted move writes the YAML's
``moving:`` change as a model change the owner accepted, and records ``ladder.moved`` (or ``ladder.returned``)."""

from __future__ import annotations

import time

from . import core
from . import readings as rd
from .spec import RETIRED

MIN_N = 20                    # compared in this phase before a move is proposed
PROPOSE = 0.9                 # agreement over the last N sampled to propose the next phase
RETURN_N, RETURN = 20, 0.75   # agreement over the last RETURN_N below which the role returns a phase
WORSE = 0.05                  # outcomes: the goals met this much less of the time is worse
CHECK_MIN = 86400.0           # the retired check's least span (and MIN_N runs it would have had)
SAMPLES = (1.0, 0.5, 0.2, 0.1)   # approval's samples, in turn, before it stands alone
ALONE_MIN = CHECK_MIN         # a candidate alone is judged by its outcomes once it has stood this long (and again
                              # this long after a return the owner dismissed)


class MoveError(ValueError):
    pass


def where(mv) -> dict:
    return {"rung": None, "phase": mv.phase if mv else "alone", **({"sample": mv.sample} if mv else {})}


def one_in(s: float) -> str:
    return "every one" if s >= 1 else f"1 in {round(1 / s):g}"


def next_of(spec, role: str) -> dict | None:
    """The phase after this one: shadow or assist → approval of every action; approval → a smaller sample, then
    alone; the retired check → retired."""
    b = spec.blocks.get(role)
    mv = b.moving if b else None
    if mv is None:
        return None
    if mv.phase == "check":
        return {"phase": "retired"}
    if mv.phase in ("assist", "shadow"):
        return {"phase": "approval", "sample": 1.0}
    lower = [s for s in SAMPLES if s < mv.sample - 1e-9]
    return {"phase": "approval", "sample": lower[0]} if lower else {"phase": "alone"}


def back_of(spec, role: str) -> dict | None:
    """The phase a drop returns it to: approval → assist (a person's) or shadow; the retired check → the role alone
    as it was; none from assist or shadow (the candidate never acted)."""
    from ..claims.record import rung_of
    b = spec.blocks.get(role)
    mv = b.moving if b else None
    if mv is None or mv.phase in ("assist", "shadow"):
        return None
    if mv.phase == "check":
        return {"phase": "stays"}
    return {"phase": "assist" if rung_of(spec, role) == "person" else "shadow", "sample": 1.0}


def assess(p, spec, role: str, now: float | None = None) -> dict | None:
    """What the owner is asked about the role now: ``{"kind": "move"|"return", "to", "from", "evidence",
    "summary"}``, or None."""
    from ..claims.record import rung_of
    now = time.time() if now is None else now
    b = spec.blocks.get(role)
    mv = b.moving if b else None
    if b is not None and mv is None:
        return alone(p, spec, role, now)
    if mv is None:
        return None
    s = rd.fold(p, role)
    since = s["since"] or s["first"]
    out = rd.outcomes(p, spec, role, since, now)
    worse = out["now"] is not None and out["before"] is not None and out["now"] < out["before"] - WORSE
    frm = {"rung": rung_of(spec, role), "phase": mv.phase, "sample": mv.sample}
    cand = "retired" if mv.to == RETIRED else rung_of(spec, mv.to)
    if mv.phase == "check":
        if s["decided"] < MIN_N or since is None or now - since < CHECK_MIN:
            return None
        if worse:
            return {"kind": "return", "from": frm, "to": {"rung": frm["rung"], "phase": "stays"},
                    "evidence": out["said"], "summary": f"{role} goes back to its {frm['rung']}: with nothing "
                    f"running, {out['said']}. Stop the retired check?"}
        if out["now"] is None:
            return None                                       # nothing to judge it by: never proposed blind
        return {"kind": "move", "from": frm, "to": {"rung": "retired", "phase": "retired"},
                "evidence": f"{s['decided']} runs not run; {out['said']}",
                "summary": f"{role} ran nothing for {s['decided']} runs and {out['said']}: retire it?"}
    ag = rd.agreement(s)
    if mv.phase == "approval":
        last = rd.agreement(s, RETURN_N)
        if (last["n"] >= RETURN_N and last["share"] < RETURN) or (worse and s["compared"] >= MIN_N):
            back = back_of(spec, role)
            was = f" (it had {ag['agreed']} of {ag['n']})" if ag["n"] > last["n"] else ""
            why = (f"matched {last['agreed']} of the last {last['n']}{was}" if not worse else out["said"])
            return {"kind": "return", "from": frm, "to": {"rung": frm["rung"], **back}, "evidence": why,
                    "summary": f"{role} returns to {back['phase']}: {why}. {mv.to} stops acting on its own."}
    if s["compared"] < MIN_N or ag["share"] is None or ag["share"] < PROPOSE or worse:
        return None
    cost = {k: (v[0] / v[1] if v[1] else None) for k, v in s["cost"].items()}
    if cost["candidate"] is not None and cost["incumbent"] is not None and cost["candidate"] > cost["incumbent"]:
        return None
    nxt = next_of(spec, role)
    if s["dismissed_to"] == nxt and s["compared_all"] < (s["dismissed_at"] or 0) + rd.N:
        return None                                           # dismissed: not again for the next N
    costs = ("" if cost["candidate"] is None else f"; ${cost['candidate']:.3f} a decision"
             + ("" if cost["incumbent"] is None else f" against ${cost['incumbent']:.3f}"))
    evidence = f"{ag['said']}; {out['said']}{costs}"
    if nxt["phase"] == "approval" and mv.phase != "approval":
        ask = f"let {mv.to} ({cand}) act, approving every one?"
    elif nxt["phase"] == "approval":
        ask = f"approve {one_in(nxt['sample'])} instead of {one_in(mv.sample)}?"
    else:
        ask = f"let {mv.to} ({cand}) stand alone in {role}'s place?"
    return {"kind": "move", "from": frm, "to": {"rung": cand if nxt["phase"] == "alone" else frm["rung"], **nxt},
            "evidence": evidence, "summary": f"{role}: {ag['said']}: {ask}"}


def alone(p, spec, role: str, now: float | None = None) -> dict | None:
    """A candidate standing alone in a role (moved there in the Inbox) whose outcomes are worse than before it stood
    alone: a return to approval of every action proposed (section 6), the incumbent it replaced written back as the
    role and the candidate as its own block again, acting only as the incumbent approves. None while it has stood
    less than ``ALONE_MIN``, while nothing judges it, or soon after the owner kept it alone."""
    from ..claims.record import rung_of
    now = time.time() if now is None else now
    s = rd.fold(p, role)
    a = s["alone"]
    if a is None or not a.get("was") or now - a["since"] < ALONE_MIN:
        return None                                           # (a move made before its incumbent was kept: not asked)
    dt = s["dismissed_time"]
    if dt is not None and dt >= a["since"] and now - dt < ALONE_MIN:
        return None                                           # kept alone by the owner: not asked again so soon
    out = rd.outcomes(p, spec, role, a["since"], now)
    if out["now"] is None or out["before"] is None or out["now"] >= out["before"] - WORSE:
        return None
    was, cand = a["was"], a["was"]["candidate"]
    inc = (a.get("from") or {}).get("rung")
    frm = {"rung": rung_of(spec, role), "phase": "alone"}
    since = time.strftime("%Y-%m-%d %H:%M", time.localtime(a["since"]))
    return {"kind": "return", "from": frm, "to": {"rung": inc, "phase": "approval", "sample": 1.0}, "restore": was,
            "evidence": f"standing alone since {since}, {out['said']}",
            "summary": f"{role} returns to approval: since {cand} ({frm['rung']}) stood alone, {out['said']}. "
            f"Bring back its {inc or 'incumbent'} to check every action?"}


def _later(k: int, s: dict, now: float) -> str:
    """How long ``k`` more comparisons take at the role's pace since its phase began (none when it has none yet)."""
    since, n = s["since"] or s["first"], s["compared"]
    if not since or n < 2 or now - since <= 0:
        return ""
    t = k / (n / (now - since))
    return (f", about {t / 60:.0f} min at its pace" if t < 5400 else f", about {t / 3600:.1f} h at its pace"
            if t < 172800 else f", about {t / 86400:.0f} days at its pace")


def next_step(p, spec, role: str, now: float | None = None) -> dict | None:
    """A role's next step down the ladder and when, in words: ``{"step", "when"}``. For a role on the move: its next
    phase, and what it waits for (more compared, more agreeing, its goals, its cost, the owner); for a candidate standing
    alone: none, judged by its outcomes; for an AI role modelling drafts a candidate for (``ladder: draft``): its draft.
    None for a block the ladder has nothing to say of."""
    now = time.time() if now is None else now
    b = spec.blocks.get(role)
    if b is None:
        return None
    mv = b.moving
    if mv is None:
        s = rd.fold(p, role)
        if s["alone"] is not None or s["moves"]:
            back = alone(p, spec, role, now)
            return ({"step": "back to approval of every action", "when": "now: in the Inbox"} if back else
                    {"step": "none: it stands alone", "when": "judged by its goals' outcomes since it stood alone"})
        from . import inputs
        if not (inputs.on(spec) and inputs.eligible(spec, role)):
            return None
        from .draft import run as dr
        why = dr.due(p, spec, role, now)
        return {"step": "a cheaper candidate drafted for it (a rule, else a program)",
                "when": "at the role drafter's next run" if why is None else
                ("now: a draft waits in the Inbox" if why == "a draft waits for an answer" else why)}
    nxt = next_of(spec, role) or {}
    cand = "retired" if mv.to == RETIRED else mv.to
    step = ("retired" if nxt.get("phase") == "retired" else
            f"approval of {one_in(nxt['sample'])} of {cand}'s actions" if nxt.get("phase") == "approval" else
            f"{cand} alone in {role}'s place")
    if assess(p, spec, role, now) is not None:
        return {"step": step, "when": "now: in the Inbox"}
    s = rd.fold(p, role)
    if mv.phase == "check":
        since = s["since"] or s["first"]
        left = [f"{MIN_N - s['decided']} more runs"] if s["decided"] < MIN_N else []
        if since is None or now - since < CHECK_MIN:
            left.append(f"{(CHECK_MIN - (now - (since or now))) / 3600:.0f} h more")
        return {"step": step, "when": ("after " + " and ".join(left)) if left else "once its goals' outcomes can judge it"}
    ag = rd.agreement(s)
    out = rd.outcomes(p, spec, role, s["since"] or s["first"], now)
    if out["now"] is not None and out["before"] is not None and out["now"] < out["before"] - WORSE:
        return {"step": step, "when": f"held: {out['said']}"}
    if s["compared"] < MIN_N:
        k = MIN_N - s["compared"]
        return {"step": step, "when": f"after {k} more compared, if {PROPOSE:.0%} agree (now {ag['said']}){_later(k, s, now)}"}
    if ag["share"] is None or ag["share"] < PROPOSE:
        return {"step": step, "when": f"once {PROPOSE:.0%} of the last {rd.N} agree (now {ag['said']})"}
    cost = {k: (v[0] / v[1] if v[1] else None) for k, v in s["cost"].items()}
    if cost["candidate"] is not None and cost["incumbent"] is not None and cost["candidate"] > cost["incumbent"]:
        return {"step": step, "when": "held: the candidate costs more a decision than the role"}
    return {"step": step, "when": f"after {rd.N} more compared (you dismissed it)"}


def pending(p, spec, now: float | None = None) -> list[dict]:
    """Every role with something to ask, each ``{role, ...assess}``: a role moving, or a candidate standing alone."""
    out = []
    for name, b in spec.blocks.items():
        if getattr(b, "moving", None) is None and rd.fold(p, name)["alone"] is None:
            continue
        try:
            got = assess(p, spec, name, now)
        except Exception:                                     # one role that cannot be read leaves the others
            continue
        if got:
            out.append({"role": name, **got})
    return out


# ---- an answer

def kept(spec, role: str) -> dict:
    """What a move to alone takes away, kept with its ``ladder.moved`` so a return can write it back: the candidate's
    name and the incumbent's definition (the role's lines, ``moving:`` left out)."""
    from ..numbers import yamledit as ye
    b = spec.blocks[role]
    path = b.where.file
    ls = ye.lines_of(path)
    at = ye.name_line(path, b.where.line, role)
    rend, _ = ye.children(ls, at)
    k = ye.key_line(ls, at, "moving")
    kend = ye.children(ls, k)[0] if k else None
    lines = [x for i, x in enumerate(ls[at:rend], start=at + 1) if k is None or not k <= i <= kend]
    return {"candidate": b.moving.to, "lines": lines}


def edit_for(spec, role: str, to: dict, restore: dict | None = None):
    """The YAML edit a move makes: ``moving:`` set; for alone, the candidate's definition in the role's place (its own
    entry removed); for retired, the role's block removed; for ``stays``, ``moving:`` removed. A candidate alone
    returned to approval (``restore``: what ``kept`` kept): the incumbent's definition written back in the role's place
    with ``moving:`` to the candidate, and the candidate's (the role's lines now) as its own block after it."""
    from ..numbers import yamledit as ye
    b = spec.blocks[role]
    mv = b.moving
    if b.where is None:
        raise MoveError(f"{role} is not written in a file here")
    ye.own(b.where, f"block {role}")
    path = b.where.file
    at = ye.name_line(path, b.where.line, role)
    ph = to["phase"]
    if mv is None:
        if not restore or ph != "approval":
            raise MoveError(f"{role} is not moving, and what it stood alone in place of was not kept")
        ls = ye.lines_of(path)
        rend, child = ye.children(ls, at)
        pad, cand = " " * (child if child is not None else ye.indent(ls[at - 1]) + 2), restore["candidate"]
        body = ([f"{pad}moving: {{to: {cand}, phase: approval, sample: {to.get('sample', 1.0):g}}}"]
                + list(restore["lines"]) + [f"{' ' * ye.indent(ls[at - 1])}{cand}:"] + ls[at:rend])
        return [ye.Edit(str(path), [ye.Hunk(at + 1, ls[at:rend], body)])]
    if ph == "stays":
        e = ye.remove_key(path, at, "moving")
        if e is None:
            raise MoveError(f"{role} has no moving: to remove")
        return [e]
    if ph == "retired":
        return [ye.remove_entry(path, at)]
    if ph == "alone":
        c = spec.blocks[mv.to]
        if c.where is None or c.where.file != path:
            raise MoveError(f"{mv.to} is written in another file than {role}: put its definition in {role}'s place by "
                            f"hand")
        ye.own(c.where, f"block {mv.to}")
        ls = ye.lines_of(path)
        cat = ye.name_line(path, c.where.line, mv.to)
        cend, _ = ye.children(ls, cat)
        rend, _ = ye.children(ls, at)
        shift = ye.indent(ls[at - 1]) - ye.indent(ls[cat - 1])
        body = [(" " * shift + x) if shift >= 0 else x[-shift:] for x in ls[cat:cend]]
        return [ye.Edit(str(path), sorted([ye.Hunk(at + 1, ls[at:rend], body), ye.Hunk(cat, ls[cat - 1:cend], [])],
                                          key=lambda h: h.line))]
    keep = {"to": mv.to, "phase": ph, "sample": to.get("sample", mv.sample)}
    within = mv.plain().get("within")
    text = "{" + ", ".join(f"{k}: {v:g}" if isinstance(v, float) else f"{k}: {v}" for k, v in keep.items()) \
        + (f", within: {within}" if within is not None else "") + "}"
    return [ye.set_key(path, at, "moving", text)]


def accept(p, role: str, asked: dict, by: str = "owner", now: float | None = None) -> dict:
    """The owner's yes: the move written as their own model change, accepted at once (as a goal made on the Query
    page is: ``numbers/goalfrom.save``), then ``ladder.moved`` or ``ladder.returned``. Refused (MoveError) when the
    model it leaves does not pass ``check``."""
    from ..numbers import proposals as pr
    from ..numbers import trial as tr
    from ..numbers import version as ver
    from ..numbers import yamledit as ye
    from ..numbers.improve import kind_of
    spec = p.model.spec
    b = spec.blocks.get(role)
    try:
        was = kept(spec, role) if asked["to"].get("phase") == "alone" and b is not None and b.moving else None
        edits = edit_for(spec, role, asked["to"], asked.get("restore"))
        texts = tr.texts_after(edits)
    except (ye.EditError, tr.TrialError, KeyError) as e:
        raise MoveError(f"not moved: {e}") from None
    after, problems = tr.compiled(p.model.path, texts, findings=False)
    errors = [str(x) for x in problems if x.level == "error"]
    if errors:
        raise MoveError("not moved: the model would not pass check: " + "; ".join(errors[:3]))
    v = ver.version(spec)
    returned = asked["kind"] == "return"
    title = f"{role}: {'returns to' if returned else 'moves to'} {asked['to']['phase']}"
    x = {"kind": kind_of(spec, after, "control"), "made_by": by, "scope": "ladder",
         "scope_words": "a move down the ladder, accepted in the Inbox", "title": title, "target": f"block.{role}",
         "parts": [f"block.{role}"], "touched": [], "reason": asked["evidence"], "change": asked["summary"],
         "findings": {"answered": [], "new": [], "notes_answered": [], "notes_new": []},
         "edit": pr._joined(edits), "status": "pending", "created": time.time(), "structure": ver.structure(spec),
         "version": v}
    with pr.locked(p):
        props = pr.stored(p)
        pid = pr._id("ladder", role, v, title, time.time())
        props[pid] = x = {**x, "id": pid}
        pr.save(p, props)
    snap = {"at": time.time(), "window": 3600.0, "starts": p.events.first_time()}
    try:
        got = pr.accept(p, pid, snap, by=by)
    except pr.ProposalError as e:
        raise MoveError(f"not moved: {e}") from None
    core.moved(p, role, asked["from"], asked["to"], asked["evidence"], by, returned=returned, at=now, was=was)
    return {**got, "role": role, "to": asked["to"]}


def dismiss(p, role: str, asked: dict, by: str = "owner", why: str | None = None, now: float | None = None) -> dict:
    """The owner's no: not asked again for the next N compared."""
    return core.dismissed(p, role, {k: v for k, v in asked["to"].items() if k != "rung"},
                          why or "dismissed by the owner", by, at=now)
