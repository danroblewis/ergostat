"""A drafted candidate offered to the owner, and written on their yes (docs/proposals/role-decomposition.md; the owner,
2026-12-01: an AI-written program "yes, with a configuration for human approval, default to human approval, `accept:
all` removes human approval").

``record`` keeps the candidate's file in the project (``drafted/ROLE.py`` or ``drafted/ROLE.rule.json``, where the owner
can read and edit it; none for a rule said as ``type: emit``, whose ``emit:`` is all of it, in the YAML) and records ``ladder.drafted`` about the role's object (``ergostat.ladder/ROLE``): what it is, its
replay, its sandbox, and who must answer (``hold``: ``ask``, or ``owner`` with ``drafted-programs: owner``).

``entry`` is its Inbox decision (kind ``ladder``, ``ladder/ROLE:draft``): the program (or the rule) and the YAML it
adds as a diff, its replay results and its sandbox as evidence. *Approve* (``accept``) writes it as one model change
(the owner's, or by policy under ``accept: all``, recorded so): the candidate a block of its own, marked ``drafted:
role-drafter``, with the role's inputs, outputs and trigger, and ``moving: {to: CANDIDATE, phase: shadow}`` on the
role; then ``ladder.moved`` (alone → shadow). *Deny* (``dismiss``) records ``ladder.dismissed``: not drafted again for
the role for ``AGAIN``."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .. import core
from .. import readings as rd

DRAFTER = "role-drafter"
AGAIN = 7 * 86400.0           # a dismissed draft: none drafted for the role again for this long
RULE_AGENT = "drafted-rule"   # the agent a drafted rule's block names (its rung: rule)
COPIED = ("in", "out", "on", "takes", "every", "cron", "system", "pool", "lease")   # the role's keys a candidate keeps
PY = '"$ERGOSTAT_PYTHON"'


class OfferError(ValueError):
    pass


def file_of(role: str, rung: str) -> str:
    return f"drafted/{role}.py" if rung == "program" else f"drafted/{role}.rule.json"


def name_for(spec, role: str, rung: str) -> str:
    base = f"{role}-{rung}"
    name, n = base, 2
    while name in spec.blocks:
        name, n = f"{base}-{n}", n + 1
    return name


def record(p, spec, role: str, rung: str, text: str, replay: dict, how: str, hold: str = "ask",
           sandbox: str | None = None, cost: float | None = None, by: str = DRAFTER, emit: dict | None = None) -> dict:
    """The candidate's file written and ``ladder.drafted`` recorded. ``emit``: a rule said as an event rule (``type:
    emit``, its ``emit:``): no file, no process."""
    rel = None if emit else file_of(role, rung)
    if rel:
        f = Path(spec.root) / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    keep = {k: replay.get(k) for k in ("agreed", "n", "share", "said", "failed")}
    keep["misses"] = [{"run": m.get("run"), "how": m.get("how")} for m in (replay.get("misses") or [])][:3]
    return core._add(p, "drafted", role, {"candidate": name_for(spec, role, rung), "rung": rung, "file": rel,
                                          "how": how, "replay": keep, "hold": hold,
                                          **({"sandbox": sandbox} if sandbox else {}), **({"emit": emit} if emit else {}),
                                          **({"cost": round(cost, 6)} if cost is not None else {})}, by=by)


def tried(p, role: str, rung: str, why: str, replay: dict | None = None, by: str = DRAFTER) -> dict:
    """A draft that did not agree well enough (or could not be made): recorded, so it is tried again only later."""
    from ..inputs import count
    return core._add(p, "tried", role, {"rung": rung, "why": why, "kept": count(p, role),
                                        **({"replay": {k: replay.get(k) for k in ("agreed", "n", "said")}}
                                           if replay else {})}, by=by)


# ---- the YAML it adds

def _role_lines(spec, role: str) -> tuple[Path, int, list[str]]:
    """The role's file, the line naming it, and its keys a candidate keeps (``COPIED``), as written, re-indented to
    four spaces under a block's name."""
    from ...numbers import yamledit as ye
    b = spec.blocks[role]
    if b.where is None:
        raise OfferError(f"{role} is not written in a file here")
    ye.own(b.where, f"block {role}")
    path = Path(b.where.file)
    at = ye.name_line(path, b.where.line, role)
    ls = ye.lines_of(path)
    end, child = ye.children(ls, at)
    out, keeping = [], False
    for i in range(at, end):
        s = ls[i]
        if child is not None and ye.indent(s) == child and not ye._blank(s):
            m = re.match(r"^\s*([A-Za-z_][\w-]*)\s*:", s)
            keeping = bool(m and m.group(1) in COPIED)
        if keeping:
            out.append("    " + s[child:] if s.strip() else s)
    return path, at, out


def block_lines(spec, role: str, rung: str, cand: str, rel: str | None, said: str,
                emit: dict | None = None) -> tuple[Path, int, list[str]]:
    path, at, kept = _role_lines(spec, role)
    desc = f"drafted to replace {role}: {said}"
    if emit:                                  # an event rule: its rung always a rule, no agent, no process (SPEC §9.3)
        return path, at, [f"  {cand}:", "    type: emit", f"    drafted: {DRAFTER}", f"    description: {json.dumps(desc)}",
                          f"    emit: {json.dumps(emit)}", *kept]
    run = (f"{PY} -m ergostat.ladder.draft.boxed {rel}" if rung == "program"
           else f"{PY} -m ergostat.ladder.draft.rule {rel}")
    lines = [f"  {cand}:", "    type: program", *([f"    agent: {RULE_AGENT}"] if rung == "rule" else []),
             f"    drafted: {DRAFTER}", f"    description: {json.dumps(desc)}", f"    run: '{run}'", *kept]
    return path, at, lines


def edits(spec, d: dict) -> list:
    """The model change a draft makes: its block added, the rule's agent when the model has none, and the role
    moving to it in shadow."""
    from ...numbers import yamledit as ye
    role, rung, cand = d["role"], d["rung"], d["candidate"]
    if cand in spec.blocks:
        raise OfferError(f"{cand} is a block already: draft again")
    if spec.blocks[role].moving is not None:
        raise OfferError(f"{role} is moving already (to {spec.blocks[role].moving.to})")
    path, at, lines = block_lines(spec, role, rung, cand, d.get("file"), d.get("how") or "", d.get("emit"))
    out = [ye.add_entries(path, "blocks", [lines]),
           ye.set_key(path, at, "moving", f"{{to: {cand}, phase: shadow, sample: 1}}")]
    if rung == "rule" and not d.get("emit") and RULE_AGENT not in spec.agents:
        out.insert(0, ye.add_entries(path, "agents", [[f"  {RULE_AGENT}: {{kind: rule, description: \"a rule drafted "
                                                        f"by modelling from a role's kept runs\"}}"]]))
    return [ye.placed(ye.merge(out))]           # (insertions at one line go in last first: the role's key, its block,
                                                # then the agents)


def diff(p, spec, d: dict) -> str:
    """What Approve writes, as a diff: the YAML, and the candidate's own file (written already, read here)."""
    from ...numbers import trial as tr
    from ...numbers import yamledit as ye
    out = []
    try:
        es = edits(spec, d)
        for f, text in tr.texts_after(es).items():
            out.append(ye.unified(Path(f).read_text(encoding="utf-8"), text, Path(f).name))
    except Exception as e:                                    # noqa: BLE001  (said in its place)
        out.append(f"# the YAML cannot be written now: {e}\n")
    if d.get("file"):                                         # (an event rule has none: its emit: is in the YAML)
        f = Path(spec.root) / d["file"]
        try:
            out.append(ye.unified("", f.read_text(encoding="utf-8"), d["file"]))
        except OSError as e:
            out.append(f"# {d['file']}: {e}\n")
    from ...inbox.entries import MOST_DIFF
    text = "\n".join(out)
    return text if len(text) <= MOST_DIFF else text[:MOST_DIFF] + f"\n… (cut: the whole in {d.get('file') or 'the YAML'})\n"


# ---- the Inbox

def pending(p, spec, role: str) -> dict | None:
    """The role's draft waiting for an answer, or None."""
    s = rd.fold(p, role)
    d = s.get("draft")
    return {**d, "role": role} if d else None


def evidence(d: dict) -> str:
    r = d.get("replay") or {}
    words = [f"Replayed on {role_of(d)}'s kept runs: {r.get('said')}."]
    if r.get("misses"):
        words.append("Missed: " + "; ".join(f"{m.get('run', '')[:8]}: {m.get('how')}" for m in r["misses"]) + ".")
    if d.get("sandbox"):
        words.append(f"It runs {d['sandbox']}.")
    words.append(f"Approve adds it as {d['candidate']} ({d['rung']}) and shadows it beside {role_of(d)}: it decides on "
                 f"the same inputs, compared, and never acts until you move it on.")
    return " ".join(words)


def role_of(d: dict) -> str:
    return str(d.get("role"))


def entry(p, spec, d: dict) -> dict:
    role, rung = d["role"], d["rung"]
    owner = d.get("hold") == "owner"
    return {"id": f"ladder/{role}:draft", "kind": "ladder", "class": f"ladder:{role}", "block": role,
            "time": d.get("time") or time.time(), "seq": d.get("seq"), "link": f"/item/{core.item_of(role)}",
            "verbs": ["approve", "deny"], "type": "change",
            "title": f"Shadow a drafted {rung} beside {role}?",
            "summary": f"{role}: a {rung} drafted to replace it, {d['how']}; {(d.get('replay') or {}).get('said')}",
            "waits": "a drafted program waits for you (drafted-programs: ask)" if rung == "program" and not owner
            else "drafted-programs: owner: a drafted program is yours to approve" if owner else "drafted for you",
            "buttons": [{"verb": "approve", "label": f"Add it and shadow it beside {role}"},
                        {"verb": "deny", "label": "Drop it"}],
            "change": {"summary": f"add {d['candidate']} ({rung}, {d.get('file') or 'type: emit'}) and shadow it beside {role}",
                       "diff": diff(p, spec, d)},
            "evidence": {"why": evidence(d), "findings": []},
            "from": {"name": DRAFTER, "rung": "program"},
            **({"owners": "drafted-programs: owner leaves a drafted program to you, whatever accept says"}
               if owner else {})}


def accept(p, role: str, by: str = "owner") -> dict:
    """The owner's yes (or the policy's): the candidate added and shadowed, as one model change, then
    ``ladder.moved``."""
    from ...claims.record import rung_of
    from ...numbers import proposals as pr
    from ...numbers import trial as tr
    from ...numbers import version as ver
    from ...numbers.improve import kind_of
    spec = p.model.spec
    d = pending(p, spec, role)
    if d is None:
        raise OfferError(f"no draft waits for {role}")
    try:
        es = edits(spec, d)
        texts = tr.texts_after(es)
    except Exception as e:                                    # noqa: BLE001
        raise OfferError(f"not added: {e}") from None
    after, problems = tr.compiled(p.model.path, texts, findings=False)
    errors = [str(x) for x in problems if x.level == "error"]
    if errors:
        raise OfferError("not added: the model would not pass check: " + "; ".join(errors[:3]))
    v = ver.version(spec)
    title = f"{role}: a drafted {d['rung']} ({d['candidate']}) shadows it"
    x = {"kind": kind_of(spec, after, "control"), "made_by": DRAFTER, "scope": "ladder",
         "scope_words": "a candidate drafted for a role, added to shadow it", "title": title,
         "target": f"block.{role}", "parts": [f"block.{role}", f"block.{d['candidate']}"], "touched": [],
         "reason": evidence(d), "change": title,
         "findings": {"answered": [], "new": [], "notes_answered": [], "notes_new": []},
         "edit": pr._joined(es), "status": "pending", "created": time.time(), "structure": ver.structure(spec),
         "version": v}
    with pr.locked(p):
        props = pr.stored(p)
        pid = pr._id("ladder-draft", role, v, title, time.time())
        props[pid] = x = {**x, "id": pid}
        pr.save(p, props)
    snap = {"at": time.time(), "window": 3600.0, "starts": p.events.first_time()}
    try:
        got = pr.accept(p, pid, snap, by=by)
    except pr.ProposalError as e:
        raise OfferError(f"not added: {e}") from None
    core.moved(p, role, {"rung": rung_of(spec, role), "phase": "alone"},
               {"rung": rung_of(spec, role), "phase": "shadow", "candidate": d["candidate"]},
               f"a drafted {d['rung']} added to shadow it: {(d.get('replay') or {}).get('said')}", by)
    return {**got, "role": role, "candidate": d["candidate"]}


def dismiss(p, role: str, by: str = "owner", why: str | None = None) -> dict:
    d = pending(p, p.model.spec, role)
    if d is None:
        raise OfferError(f"no draft waits for {role}")
    return core.dismissed(p, role, {"draft": d["candidate"], "rung": d["rung"]}, why or "dismissed by the owner", by)
