"""Proposals: each a concrete change to the model, with its reason, the fit before and after, and the
smallest edit to the YAML that makes it. Nothing here changes the model by itself: a proposal is
listed until the owner accepts it (the edit is applied, ``ergostat check`` must still pass, and the
model's history records the change and its fit before and after) or dismisses it (it is not made
again for this structure).

Two kinds so far:

- **parameter**: a parameter marked ``estimate: true`` set to its estimate, only when the record
  supports it (``estimate.judged``): enough record for the slowest time constant it touches, not at
  its bound, identifiable, more than two standard errors from the value written, and better on the
  record held out. Its reason and its numbers are of the objective that was minimised;
- **equation**: a flow with declared causes and no equation given one, a coefficient for each
  cause, fitted by least squares on what was measured. An outflow is first-order in its stock
  (``stock.x / time-in-x``, with its stock empty it stops) and is proposed only when it names its
  stock as a cause; a one-way flow never runs backwards (``MAX(0, ...)``, its constant term not
  below 0); a flow and a cause inside a loop a controller closes carry the warning that a
  regression there is biased (Ljung ch. 13).

A third, the owner's what-if (``propose_values``); and the structural proposals (``structural.py``) are
kept here too, so they are accepted and dismissed the same way. All are read as one review queue
(``review.py``). Each step of each is an event of its ``ergostat.model-change`` item (``event``), the record the only
store: the changes are that materialization's items, folded (``changes``)."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import math
import os
import time
from pathlib import Path

from .. import series
from ..spec import equation as eq
from ..spec.ir import MODEL_CHANGE, Equation, Spec
from . import estimate as es
from . import fit as ft
from . import observe as ob
from . import simulate as sim
from . import version as ver
from . import yamledit as ye

EQUATION_R2 = 0.5        # an equation is proposed when it explains this much of its flow's readings (1 − SSE/SST)
OPEN = ("checked", "testing", "reviewing", "passed")    # waiting: in the review queue
JUDGED = ("reviewing", "passed")                         # the judge passed it (reviewing: a reviewed kind, the reviewer's)
WRITTEN = ("accepted", "verified", "regressed")          # written into the model (then scored again, verify.py)
STATUS = {"made": "made", "checked": "pending", "testing": "pending", "reviewing": "pending", "passed": "pending",
          "accepted": "accepted", "refused": "refused", "failed": "failed", "dismissed": "dismissed",
          "superseded": "superseded", "sent-back": "sent-back", "rejected": "rejected",   # the reviewer's (reviewer.py)
          "verified": "verified", "regressed": "regressed",           # scored again after it was written (verify.py)
          "inconclusive": "inconclusive"}                              # the judge could not tell: it needs more record


class ProposalError(Exception):
    pass


def item_of(pid: str) -> str:
    return f"{MODEL_CHANGE}/{pid}"


def changes(p) -> dict[str, tuple[str, dict]]:
    """Every change to the model in the record, folded (``ergostat.model-change`` items) as every item is
    (SPEC §5a: each event's changeset in turn, by the built-in kind's rules): its id, its state and its fields.
    The record is the only store; they are read from the item index's table (``materializations.stored``)."""
    from ..spec import materializations
    return materializations.stored(p, "change")


def stored(p) -> dict[str, dict]:
    """The changes to the model, as the review queue reads them: each with its ``status`` (pending while it is
    checked, testing, reviewing or passed; else what became of it) and its ``state``. One superseded (replaced by a
    newer one, or by the model moving, with no verdict) is as if never made: it may be made again. One the reviewer sent
    back (``sent-back``) or rejected is kept, as every decided change is."""
    return {pid: {**f, "id": pid, "state": st, "status": STATUS[st]} for pid, (st, f) in changes(p).items()
            if st != "superseded"}


def batched_into(p, pid: str, folds: dict | None = None) -> str | None:
    """The change ``pid`` was batched into (``improve._batch``: several small changes to one materialization made one),
    followed to the last; None when it was not batched."""
    folds = changes(p) if folds is None else folds
    cur, seen = pid, {pid}
    while True:
        st, f = folds.get(cur) or (None, {})
        nxt = (f or {}).get("batched_into")
        if st != "superseded" or not nxt or nxt in seen:
            break
        seen.add(nxt)
        cur = nxt
    return cur if cur != pid else None


@contextlib.contextmanager
def locked(p, name: str = "proposals"):
    """Held while the changes are read, changed and recorded back, so a block's proposal arriving in the engine and
    the judge in its own thread never record over each other. ``name``: another record's lock (``requests``), never
    taken inside this one, nor this one inside it."""
    p.dir.mkdir(parents=True, exist_ok=True)
    with open(p.dir / f"{name}.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def candidate(x: dict) -> bool:
    """A change ergostat's own finders never let go when they look again: one a block made, or one under test or
    passed by the judge."""
    return bool(x.get("made_by") and x["made_by"] not in ("ergostat", "owner")) or x.get("state") in ("testing", *JUDGED)


def event(p, pid: str, state: str, data: dict | None = None, source: str = "ergostat", causedby: str | None = None) -> dict:
    """One step of a change to the model, recorded: ``ergostat.model-change.<state>`` about its item."""
    return p.events.add(f"{MODEL_CHANGE}.{state}", item=item_of(pid), source=source, causedby=causedby, data=data or {})


DECIDED = {"accepted", "dismissed", "refused", "failed", "superseded", "sent-back", "rejected", "inconclusive"}
LOCAL = ("id", "status", "state")


def save(p, props: dict[str, dict], why: str = "no longer found by the finder that made it") -> None:
    """What changed in ``props`` since ``stored``, recorded as events: a new change made (by its ``made_by``, else
    ergostat) and checked; one left out superseded; one found again with new numbers ``revised`` (its ``revisions``
    counted); a status or state moved, with the fields that changed; fields alone changed, as its state again."""
    now, folds = stored(p), changes(p)
    for pid, x in props.items():
        was = now.get(pid)
        body = {k: v for k, v in x.items() if k not in LOCAL}
        if was is None:
            body.setdefault("made_by", "owner" if x.get("scope") == "what-if" else "ergostat")
            old = (folds.get(pid) or (None, {}))[1]          # made again on a superseded id: nothing of the old one kept
            body = {**{k: None for k in old if k not in body and k not in LOCAL}, **body}
            event(p, pid, "made", body, source=body["made_by"], causedby=x.get("run"))
            st = x.get("state") if x.get("state") not in (None, "made") else \
                {"pending": "checked", "made": None}.get(x.get("status", "pending"), x.get("status"))
            if st and st != "made":
                event(p, pid, st, {}, source=_decider(x, st))
            continue
        changed = {k: v for k, v in body.items() if json.dumps(v, sort_keys=True, default=str) !=
                   json.dumps(was.get(k), sort_keys=True, default=str)}
        target = x.get("state") if x.get("state") and x.get("state") != was["state"] else \
            (x["status"] if x.get("status") in DECIDED and x["status"] != was["status"] else None)
        if (x.get("revisions") or 0) != (was.get("revisions") or 0):
            event(p, pid, "revised", changed)        # the same change, its numbers and evidence as found now
            changed = {}
        if target:
            event(p, pid, target, changed, source=_decider(x, target))
        elif changed:
            event(p, pid, was["state"], changed, source="ergostat")
    for pid in set(now) - set(props):
        event(p, pid, "superseded", {"why": why})


def _decider(x: dict, state: str) -> str:
    """Who an event of this state is from: who decided (the owner, or the policy, named) for accepted or dismissed;
    ergostat for the rest."""
    if state == "accepted":
        return x.get("by") or "owner"
    if state == "dismissed":
        return x.get("dismissed_by") or "owner"
    return "ergostat"


def supersede(p, spec: Spec, why: str = "the model changed since it was made") -> list[str]:
    """``_supersede`` under the proposals' lock: a carry never reopens an item being accepted or judged."""
    with locked(p):
        return _supersede(p, spec, why)


def current_now(p, spec: Spec) -> bool:
    """Whether the files as they are now compile to ``spec``'s version: a pass that read ``spec`` before the lock
    writes only when this holds, under the lock (else the next pass redoes it)."""
    now = files_now(p)
    return now is not None and ver.version(now) == ver.version(spec)


def files_now(p) -> Spec | None:
    """The model compiled from its files as they are now (not as last loaded), or None when it has errors: every
    carry and every judging is decided on this, under the lock."""
    from . import trial as tr
    try:
        spec, errors = tr.compiled(p.model.path, {})
    except Exception:                                # unreadable: nothing is decided on it
        return None
    return None if errors else spec


def _supersede(p, spec: Spec, why: str = "the model changed since it was made", found: list[dict] | None = None) -> list[str]:
    """Every change still open that was made against a model version that has since changed: carried to the version
    now, keeping its history, or superseded saying why. A change of words or a redesign, whoever made it, is carried
    when its edit still applies (``_carried``); any other (a value, an equation, the structure, whoever made it and
    under test or not) when its subject is unchanged and its edit applies as it stands, moved by ``rebase``, or made
    again (``_carry``). ``found``: the structural finder's findings on this version, whose edits a structural change of
    ergostat's own takes when its lines moved. Decided on the files as they are: when they do not compile, or are not
    ``spec``'s version (the caller's model is stale), nothing is done and the next pass decides. A text for a remote's
    owner is superseded when that remote's model has moved (``remote_text.moved``), whatever the files here."""
    from . import remote_text as rt
    out = rt.moved(p, spec)
    now = files_now(p)
    if now is None or ver.version(now) != ver.version(spec):
        return out
    spec, v = now, ver.version(now)
    finds = None if found is None else {f["id"]: f for f in found}
    for pid, x in stored(p).items():
        if not (x["state"] in OPEN and x.get("version") and x["version"] != v and x.get("kind") not in ("process", "tuning")):
            continue
        said = done_already(spec, x) or (_carried(p, spec, x) if x.get("kind") in CARRIED else _carry(p, spec, x, finds))
        if said is None:                             # carried (or left for the structural pass)
            continue
        event(p, pid, "superseded", {"why": said, "version_now": v})
        out.append(pid)
    return out + _vet(p, spec)                       # and what waits on it, tried as Accept would write it


def _carry(p, spec: Spec, x: dict, found: dict | None) -> str | None:
    """A value, an equation or the structure, carried to ``spec`` (the files as they are) when its subject is unchanged
    and its edit applies: the carry one event (``revised``; a passed change back to ``testing``), its last verdict and
    look cleared so the judge judges it again, and what makes it the owner's worked out again. None when carried, or
    when it is a structural change of ergostat's own whose lines moved and no finding is at hand; else why not."""
    from . import improve as im
    from . import structural as stc
    from . import trial as tr
    sub = x.get("subject") or {}
    if not sub.get("refs"):
        return "it was recorded without what it is about, so it cannot be held to the model as it is"
    wide = None
    if subject(spec, sub["refs"])["sig"] != sub["sig"] and not (wide := widened(spec, sub)):
        new = set(sub.get("new") or ())
        gone = [r for r in sub["refs"] if r not in new and _part(spec, r) is None]
        added = [r for r in sub["refs"] if r in new and _part(spec, r) is not None]
        return f"what it is about changed: {', '.join(gone)} removed" if gone else \
            f"what it is about changed: {', '.join(added)} added by another change since it was made" if added else \
            f"what it is about changed: {', '.join(r for r in sub['refs'] if r not in new)} edited since it was made"
    edit = x["edit"]
    try:
        try:
            after = tr.spec_after(p, tr.edits_of(x))
        except tr.TrialError:                        # its lines moved: its edit found again, or made again
            if x.get("kind") == "structure" and x.get("made_by") == "ergostat":
                if found is None:
                    return None                      # the structural pass decides it, with its finder
                if x["id"] not in found:
                    return "no longer found by the finder that made it"
                edit = found[x["id"]]["edit"]
            else:
                edit = _edit_now(spec, x)
                if edit is None:
                    raise
            after = tr.spec_after(p, tr.edits_of({"edit": edit}))
    except (tr.TrialError, ye.EditError, KeyError) as e:
        return f"its edit no longer applies ({e})"
    if im.kind_of(spec, after, x["kind"]) != x["kind"]:
        return f"it is no longer a {x['kind']} change on the model as it is"
    who = im.governs(spec, after)
    if who:
        return f"on the model as it is, it would change who decides ({', '.join(who)})"
    v = ver.version(spec)
    moved = {"subject": subject(spec, sub["refs"], sub.get("reads") or ()), "widened": wide} if wide else {}
    event(p, x["id"], "testing" if x["state"] in JUDGED else "revised",
          {"version": v, "structure": ver.structure(spec), "edit": edit, "rebased": {"from": x["version"], "to": v}, **moved,
           "rewires": stc.rewired(spec, after), **dict.fromkeys(("verdict", "undecided", "more", "not_exercised", "looked"))})
    return None


def _edit_now(spec: Spec, x: dict) -> dict | None:
    """A value's or an equation's edit, made again on the files as they are now."""
    if x.get("kind") == "parameter" and x.get("parameters"):
        return _joined([_value_edit(spec.parameters[n], v) for n, v in x["parameters"].items()])
    if x.get("kind") == "equation" and x.get("equation") and x.get("parameters") is not None:
        params = {k: (v["value"], v["unit"]) for k, v in x["parameters"].items()}
        return _equation_edit(spec, spec.flows[x["target"][5:]], x["equation"], params, x["id"])
    return None


PART_KINDS = ("stock", "flow", "auxiliary", "parameter", "goal", "block", "items", "agent")


def _part(spec: Spec, ref: str):
    kind, _, name = ref.partition(".")
    table = {"parameter": spec.parameters, "goal": spec.goals, "block": spec.blocks, "items": spec.items,
             "agent": spec.agents}.get(kind)
    return (table if table is not None else spec.measured(kind) or {}).get(name)


def kind_known(ref) -> bool:
    """A reference to a part a subject can hold (``stock.x``, ``items.job``, ...), whether or not the model has it."""
    kind, _, name = str(ref or "").partition(".")
    return kind in PART_KINDS and bool(name)


def subject(spec: Spec, refs, reads=()) -> dict:
    """What a change is about, as the model has it now: its parts' references and a hash of each as written (a value,
    an equation, what it connects; not where it is written, nor its words). A part it adds is absent as it is made
    (``new``): another change adding it first moves the subject. Found again for the same subject, a change is the
    same change whatever its numbers; one whose subject an edit changed, added or removed is let go, but for a
    materialization it only ``reads`` (its stocks count its states; its edit leaves it as it is): each part's own hash
    (``parts``) and each such materialization's ``shape`` are kept, so another change that only widens it (a kind of event
    or a state added by a heal, its key and every state and event it had kept) carries the change (``widened``)."""
    refs = sorted({r for r in refs if r})
    new = [r for r in refs if _part(spec, r) is None]
    out = {"refs": refs, "sig": ver._hash([ver._plain(_part(spec, r)) for r in refs]), **({"new": new} if new else {})}
    reads = sorted({r for r in reads or () if r in refs and r.startswith("items.") and _part(spec, r) is not None})
    if reads:
        out["parts"] = {r: ver._hash(ver._plain(_part(spec, r))) for r in refs}
        out["reads"] = {r: _shape(_part(spec, r)) for r in reads}
    return out


def _shape(kind) -> dict:
    """What a change that only reads a materialization holds it to: its objects (``id``, ``key``), its states, and which
    kind of event moves an object to which state."""
    return {"id": str(getattr(kind, "id", None)), "key": [str(k) for k in getattr(kind, "key", None) or []],
            "states": [str(s) for s in getattr(kind, "states", None) or []],
            "on": {str(k): str(v) for k, v in (getattr(kind, "on", None) or {}).items()}}


def widened(spec: Spec, sub: dict) -> list[str] | None:
    """The materializations a change only reads that another change has since widened, when that is all that moved its
    subject (``subject``): each kept its objects and key, every state, and every kind of event to the same state, and
    only gained. None when anything else moved (a part it touches edited, added or removed), or it kept no shapes."""
    parts, reads = sub.get("parts"), sub.get("reads") or {}
    if not parts or not reads:
        return None
    moved = [r for r in sub["refs"] if (_part(spec, r) is None) != (r in set(sub.get("new") or ()))
             or (_part(spec, r) is not None and ver._hash(ver._plain(_part(spec, r))) != parts.get(r))]
    if not moved or any(r not in reads for r in moved):
        return None
    for r in moved:
        was, now = reads[r], _shape(_part(spec, r))
        if was["id"] != now["id"] or was["key"] != now["key"] or not set(was["states"]) <= set(now["states"]) or \
                any(now["on"].get(k) != v for k, v in was["on"].items()):
            return None
    return moved


def masked(text: str) -> str:
    """A text with its numbers taken out: what an edit does, not the values it writes."""
    import re
    return re.sub(r"(?<![\w.-])-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", "#", text)


def current(x: dict, spec: Spec) -> bool:
    """A parameter proposal still changes the value written as it was when it was proposed (another
    proposal for the same parameter, accepted since, has made it stale)."""
    for n, was in (x.get("previous") or {}).items():
        prm = spec.parameters.get(n)
        if prm is None or (prm.value is None) != (was is None) or (was is not None and abs(prm.value - was) > 1e-12 * max(1.0, abs(was))):
            return False
    return True


def pending(p, spec: Spec | None = None) -> list[dict]:
    """The changes waiting (checked, under test, or passed), made against the model's version as it is now, whose edit
    applies to the files as they are and leaves the model without errors (``fails``): nothing is offered, judged or
    written that Accept would refuse. One that fails is remade or superseded by the next pass (``_vet``). A loop's
    process or gain is offered by its analysis (``review.control_pending``), not here."""
    spec = spec or p.model.spec
    v = ver.version(spec)
    return sorted((x for x in stored(p).values() if x["status"] == "pending" and x.get("kind") not in ("process", "tuning")
                   and not x.get("for_remote") and x.get("version") == v and current(x, spec) and fails(p, x) is None),
                  key=lambda x: x.get("created") or 0)


_TRIED: dict[tuple, str | None] = {}     # (the files as they are, the change, its edit) → why it fails, or None
_TRIED_MOST = 4096


def _files_key(p, x: dict) -> tuple:
    """The files a change's trial reads, as they are now (each one's size and time written): its cache's key, so a
    listing reads no file's text, and nothing of the record, while nothing was written."""
    files = {str(Path(p.model.path).resolve())}
    files |= {str(Path(f).resolve()) for f in getattr(p.model.spec, "files", None) or ()}
    files |= {str(Path(d["file"]).resolve()) for d in (x.get("edit") or {}).get("files") or [] if d.get("file")}
    out = []
    for f in sorted(files):
        try:
            st = os.stat(f)
            out.append((f, st.st_mtime_ns, st.st_size))
        except OSError:
            out.append((f, None, None))
    return tuple(out)


def fails(p, x: dict) -> str | None:
    """Why the change's edit, tried on the files as they are now in memory (as Accept writes it: ``yamledit.placed``,
    every file together), would not be written: it no longer applies, or the model it leaves has errors (Accept's own
    check, ``trial.errors_after``). None when it would be written. An edit ergostat cannot make (written by hand) is
    not tried. Kept by the files' state and the edit, so asking again costs no compile until a file is written."""
    from . import trial as tr
    e = x.get("edit") or {}
    if "error" in e or not e.get("files"):
        return None
    key = (_files_key(p, x), x.get("id"), json.dumps(e.get("files"), sort_keys=True, default=str))
    if key in _TRIED:
        return _TRIED[key]
    try:
        edits = tr.edits_of(x)
        texts = ye.apply_together(edits)
        errors = tr.errors_after(p.model.path, texts)
        why = None if not errors else "the model it leaves would have errors: " + "; ".join(errors[:4]) + \
            (f"; and {len(errors) - 4} more" if len(errors) > 4 else "")
    except (ye.EditError, tr.TrialError) as err:
        why = f"its edit no longer applies to the files as they are ({err})"
    except Exception as err:                         # a file unreadable, a compiler fault: not offered, said why
        why = f"its edit could not be tried on the files as they are ({type(err).__name__}: {err})"
    if len(_TRIED) >= _TRIED_MOST:
        _TRIED.clear()
    _TRIED[key] = why
    return why


def done_already(spec: Spec, x: dict) -> str | None:
    """Why a change is done already in the model as it is, or None: the chain it drafts is there (a stock counts its
    materialization's states), the part its suggested goal holds is held by a goal, or every part it adds is there."""
    ch = x.get("chain") or {}
    if ch.get("materialization") and x.get("kind") == "structure":
        from ..spec import chains as chn
        c = chn._kinds(spec).get(ch["materialization"])
        if c is not None:
            return (f"done already: the model has the chain of {ch['materialization']} now "
                    f"({', '.join(sorted(set(c.stock_of.values()))[:6])})")
    g = x.get("goal") or {}
    if g.get("part") and x.get("kind") == "control":
        held = sorted(n for n, y in spec.goals.items() if f"{y.of.kind}.{y.of.name}" == g["part"])
        if held:
            return f"done already: goal {', '.join(held)} holds {g['part']} in the model now"
    new = [r for r in x.get("new_parts") or [] if "." in r]
    if new and all(_added(spec, r) for r in new):
        return f"done already: what it adds is in the model now ({', '.join(new[:6])})"
    return None


def _added(spec: Spec, ref: str) -> bool:
    kind, _, name = ref.partition(".")
    table = {"stock": spec.stocks, "flow": spec.flows, "auxiliary": spec.auxiliaries, "parameter": spec.parameters,
             "goal": spec.goals, "block": spec.blocks, "items": spec.items, "agent": spec.agents}.get(kind)
    return table is not None and name in table


def _vet(p, spec: Spec) -> list[str]:
    """Every change waiting on the model as it is (``spec``, the files as they are, under the lock), tried as Accept
    would write it (``fails``): one done already superseded saying so; one that fails remade on the files as they are
    (a value's or an equation's edit made again, ``_edit_now``; a drafted chain's or goal's entries put again into the
    sections they belong to, ``_replaced``) and, when that applies cleanly, carried as ``_carry`` carries a change
    (judged again); else superseded with why, in plain words, for the tier that made it to make again if it is still
    needed. Returns the ids superseded."""
    v = ver.version(spec)
    out = []
    for pid, x in stored(p).items():
        if not (x["state"] in OPEN and x.get("version") == v and x.get("kind") not in ("process", "tuning")
                and not x.get("for_remote")):
            continue
        done = done_already(spec, x)
        if done:
            event(p, pid, "superseded", {"why": done, "version_now": v})
            out.append(pid)
            continue
        why = fails(p, x)
        if why is None:
            continue
        edit = None
        try:
            edit = _edit_now(spec, x) or _replaced(spec, x)
        except (ye.EditError, KeyError, ValueError, TypeError):
            edit = None
        if edit is not None and fails(p, {**x, "edit": edit}) is None:
            event(p, pid, "testing" if x["state"] in JUDGED else "revised",
                  {"edit": edit, "remade": {"why": why, "at": time.time()},
                   **dict.fromkeys(("verdict", "undecided", "more", "not_exercised", "looked"))})
            continue
        event(p, pid, "superseded", {"why": f"not offered: {why}. It was made on the files as they were; whoever made "
                                            f"it makes it again on the model as it is, if it is still needed",
                                     "version_now": v})
        out.append(pid)
    return out


def _replaced(spec: Spec, x: dict) -> dict | None:
    """A drafted chain's or goal's edit (only lines it adds) made again on the files as they are: each entry it adds
    put at the end of the section it belongs to (from the section it was written under, else the part it names: its
    ``new_parts``, or its chain's system), the sections the file lacks written at its end (``chaindraft``'s own way).
    None when it is not such an edit, or an entry's section cannot be told."""
    if not (x.get("chain") or x.get("goal")):
        return None
    from . import chaindraft as cd
    from .improve import SECTIONS
    files = (x.get("edit") or {}).get("files") or []
    if len(files) != 1 or any(h.get("old") for h in files[0].get("hunks") or []):
        return None
    of = {r.split(".", 1)[1]: SECTIONS.get(r.split(".", 1)[0]) for r in x.get("new_parts") or [] if "." in r}
    if (x.get("chain") or {}).get("system"):
        of.setdefault(x["chain"]["system"], "systems")
    if (x.get("goal") or {}).get("name"):
        of.setdefault(x["goal"]["name"], "goals")
    if ((x.get("goal") or {}).get("auxiliary") or {}).get("name"):
        of.setdefault(x["goal"]["auxiliary"]["name"], "auxiliaries")
    sections: dict[str, list[list[str]]] = {}
    for h in files[0]["hunks"]:
        under, entry = None, None
        for line in h.get("new") or []:
            if not line.strip():
                continue
            m = ye._HEADER.match(line)
            if m:
                under, entry = m.group(1), None
                continue
            if ye.indent(line) == 2 and line.rstrip().endswith(":"):
                name = line.strip()[:-1]
                sec = under or of.get(name)
                if not sec:
                    return None
                entry = [line]
                sections.setdefault(sec, []).append(entry)
                continue
            if entry is None:
                return None
            entry.append(line)
    if not sections:
        return None
    edits = cd._section_edits(Path(files[0]["file"]), sections, quote=False)
    return _joined([ye.merge(edits)]) if edits else None


def _id(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()[:8]


def _total(spec: Spec, data: ob.Data, pl: sim.Plan) -> dict:
    run = sim.replay(spec, data, pl)
    partial = sim.replay(spec, data, sim.plan(spec, pl.params, None, None, set()))
    got = ft.compare(spec, data, run, partial)
    return {"total": ft._slim(got["total"]), "stocks": {r: ft._slim(s) for r, s in got["stocks"].items()},
            "equations": {r: ft._slim(s) for r, s in got["partial"].items()}}


def _with_extra(spec: Spec, data: ob.Data, extra: dict, params: dict) -> dict:
    pl = sim.plan(spec, extra=extra, extra_params=params)
    run = sim.replay(spec, data, pl)
    partial = sim.replay(spec, data, sim.plan(spec, extra=extra, extra_params=params, integrate=set()))
    got = ft.compare(spec, data, run, partial)
    return {"total": ft._slim(got["total"]), "stocks": {r: ft._slim(s) for r, s in got["stocks"].items()},
            "equations": {r: ft._slim(s) for r, s in got["partial"].items()}}


def users_of(spec: Spec, parameter: str) -> list[str]:
    """The parts whose equations name a parameter."""
    return [f"{k}.{x.name}" for k, t in (("flow", spec.flows), ("auxiliary", spec.auxiliaries)) for x in t.values()
            if x.equation and parameter in x.equation.parameters]


def unit_words(u: dict | None) -> str:
    """A unit as the YAML writes it: ramps/h, 1/h, alerts/ramp; empty for none."""
    if u is None or not u:
        return ""
    top = "·".join(w if p == 1 else f"{w}^{p}" for w, p in sorted(u.items()) if p > 0) or "1"
    bottom = "/".join(w if p == -1 else f"{w}^{-p}" for w, p in sorted(u.items()) if p < 0)
    return top + (f"/{bottom}" if bottom else "")


def make(p, snap: dict | None = None, n: int | None = None, which: str = "parts") -> list[dict]:
    """Estimate, then propose: every change the record supports, for the model as it is now, on the
    reference window (never the page's), by the calibration ``which`` asks for (``estimate.SCOPES``:
    each part alone, with the equations proposed for flows that have none; each system alone, driven by
    its measured inputs; the whole model). Pending proposals of the same calibration, or for an older
    structure, are let go; accepted and dismissed ones are kept. An estimate the record does not support
    is kept with why (``estimate.judged``), shown beside its parameter, and proposes nothing."""
    spec: Spec = p.model.spec
    supersede(p, spec)                               # made against another version: carried, or let go if its subject went
    data = ob.measured(p, ob.reference(p, (snap or {}).get("at"), n))
    estimates = es.estimate(p, snap, n, which)
    base = sim.plan(spec)
    before = _total(spec, data, base)
    now = time.time()
    found: list[dict] = []
    groups: dict[tuple, list[str]] = {}
    for key, e in sorted(estimates.items()):            # parameters fitted together are proposed together
        name = e.get("parameter", key)
        prm = spec.parameters.get(name)
        if prm is None or not prm.estimate:
            continue
        e["refused"] = es.judged(e, prm.value)
        groups.setdefault((e.get("scope", "parts"), *sorted([name, *e.get("with", [])])), []).append(key)
    _keep_judgements(p, spec, estimates, which)
    for keys in groups.values():
        if any(estimates[k].get("value") is None for k in keys):
            continue
        e = estimates[keys[0]]
        scope = e.get("scope", "parts")
        sure_keys = [k for k in keys if estimates[k]["refused"] is None]
        if not sure_keys:
            continue
        name_of = {k: estimates[k].get("parameter", k) for k in keys}
        group = [name_of[k] for k in keys]
        sure = [name_of[k] for k in sure_keys]
        estimates_by = {name_of[k]: estimates[k] for k in keys}
        moved = {name_of[k]: float(ye.number(estimates[k]["value"])) for k in sure_keys}
        after = _total(spec, data, sim.plan(spec, moved))
        edits, errors = [], []
        for name, new in moved.items():
            try:
                edits.append(_value_edit(spec.parameters[name], new))
            except ye.EditError as err:
                errors.append(str(err))

        def said(name, v, se=None):
            x = spec.parameters[name]
            if v is None:
                return "no value"
            num = ye.duration(v) if x.duration else f"{ye.number(v)}{' ' + x.unit if x.unit else ''}"
            return num if se is None else f"{num} ± {ye.duration(se) if x.duration else ye.number(se)}"
        corr = [(a, b, c) for a in sure for b, c in (estimates_by[a].get("corr") or {}).items() if a < b and c is not None]
        objective = {"before": e["before"], "after": e["after"], "held_before": e.get("held_before"),
                     "held_after": e.get("held_after")}
        fall = 1 - e["after"] / e["before"] if e["before"] > 0 else None
        weights = ", ".join(f"{r} {ye.number(w)}" for r, w in sorted((e.get("weights") or {}).items()))
        held = (1 - e["held_after"] / e["held_before"] if e.get("held_before") and e.get("held_after") is not None else None)
        left = es.open_loops(spec) if scope == "whole" else []
        how = ({"parts": "",
                "whole": (f"calibrated on the model's replay, every stock integrated from its flows and what the decisions set "
                          f"taken as measured, so {es.open_said(left)} {'stay' if len(left) > 1 else 'stays'} open, "
                          if left else "calibrated on the whole model's replay (every stock integrated from its flows), ")}
               .get(scope, f"calibrated on {e.get('scope_words') or scope}, its stocks integrated from its flows, "))
        found.append({
            "id": _id("parameter", scope, subject(spec, [f"parameter.{n}" for n in moved])),
            "kind": "parameter", "scope": scope, "scope_words": e.get("scope_words") or es.SCOPE_WORDS["parts"],
            "target": ", ".join(f"parameter.{n}" for n in moved), "parameters": moved,
            "previous": {n: spec.parameters[n].value for n in moved},
            "uncertainty": {n: es.said_se(estimates_by[n], moved[n]) for n in moved},
            "parts": sorted({r for n in moved for r in users_of(spec, n)}), "touched": e.get("fitted_to", []),
            "title": "; ".join(f"{n}: {said(n, spec.parameters[n].value)} → {said(n, v, es.said_se(estimates_by[n], v))}"
                               for n, v in moved.items()),
            "reason": (f"{how}estimated {'together ' if len(group) > 1 else ''}from {e['n']} points over the last "
                       f"{series.dur(e['window'])}, the last fifth held out, by weighted least squares on "
                       f"{', '.join(e['fitted_to'])}: " +
                       (f"their weighted error falls by {fall:.0%} on the record fitted" if fall is not None else "it fits better") +
                       (f" and by {held:.0%} on the record held out" if held is not None else "") +
                       "".join(f"; {a} and {b} are correlated {c:+.2f}" for a, b, c in corr if abs(c) > 0.5) +
                       (f"; each series weighted by its spread ({weights})" if weights else "") +
                       (f" (±: one standard error; {', '.join(sorted(set(group) - set(sure)))} not proposed: "
                        f"{'; '.join(estimates_by[x]['refused'] for x in sorted(set(group) - set(sure)))})" if set(group) - set(sure)
                        else " (±: one standard error)")),
            "objective": objective,
            "estimate": {n: estimates_by[n] for n in group}, "fit_before": before, "fit_after": after,
            "edit": _joined(edits) if not errors else {"error": "; ".join(errors)}})
    if which == "parts":
        found += _equations(spec, data, before)
    from . import remote_text as rt
    found, texts = rt.split(spec, found, data.grid.until - data.grid.since)   # a remote's part: text for its owner
    with locked(p):                                   # read, decided and recorded as one; only on the files estimated
        if not current_now(p, spec):
            return []
        props = stored(p)
        mine = {x["id"] for x in found} | set(texts)
        for k in [k for k, x in props.items() if x["status"] == "pending" and not candidate(x) and k not in mine
                  and x.get("kind") in ("parameter", "equation") and x.get("scope") != "what-if" and _calibration(x) == which
                  and not x.get("for_remote")]:
            del props[k]                              # its own, no longer found; a loop's or a structural change is not its
        for x in found:                               # a text for a remote's owner, found again as this model's own
            if (props.get(x["id"]) or {}).get("for_remote"):
                event(p, x["id"], "superseded", {"why": "its part is now this model's own: proposed here, as an edit"})
                del props[x["id"]]                    # (made again: save clears every old field)
        admit(p, spec, props, found, now, data.grid.until - data.grid.since)
        save(p, props)
        rt._record(p, spec, [r for r in texts.values() if r])   # the proposals' lock held already
    return pending(p, spec)


def admit(p, spec: Spec, props: dict, found: list[dict], now: float, window: float) -> None:
    """ergostat's own finders' changes, into ``props``: each not made already (dismissed, accepted or waiting), and
    not held back (``memory``: the same target turned away on this version while the record has not grown enough
    since, counted on the item turned away); refused at the gate (``gate``) when it worsens the fit of the whole
    model or near what it touches, with both numbers; else pending."""
    from . import gate as gt
    from . import memory as mem
    st, v = ver.structure(spec), ver.version(spec)
    for x in found:
        was = props.get(x["id"])
        if was is not None and ((was["status"] in (*WRITTEN, "dismissed")) or candidate(was) or
                                (was["state"] == "checked" and _said(x) == _said(was))):
            continue                               # decided, under the judge, or found again as it was: left as it is
        x = {**x, "made_by": x.get("made_by") or "ergostat", "window": window}
        x["key"] = mem.key(x)
        h = mem.held(p, spec, x["key"], now)
        if h is not None:
            props[h["prior"]["id"]] = mem.repeat(p, h, x.get("title") or "", x.get("title") or "")
            continue
        refs = [r for r in [*(x.get("parts") or []), *(x.get("touched") or []), *str(x.get("target") or "").split(", ")] if r]
        g = gt.check(spec, x.get("fit_before"), x.pop("gate_fit", None) or x.get("fit_after"), refs)
        x["gate"] = {"whole": g["whole"], "local": g["local"], "said": gt.summary(g)}
        x["neighbourhood"] = g["neighbourhood"]
        x["subject"] = subject(spec, [r for r in refs if _part(spec, r) is not None])
        state = {"status": "pending", "created": now}
        if was is not None:                        # found again with new numbers: the same change, revised in place
            state = {"status": "pending", "created": was.get("created") or now, "revisions": (was.get("revisions") or 0) + 1,
                     **({} if was["state"] == "checked" else {"state": "checked"})}
        if g["worse"]:
            fitted = _fitted_said(x)
            state.update(status="refused", state="refused", gated=True, decided=now,
                         why=f"it clearly worsens the fit: {g['worse']}" + (f", though {fitted}" if fitted else ""))
        props[x["id"]] = {**x, **state, "made": now, "structure": st, "version": v}


def _said(x: dict) -> str:
    """What a change says, less the fit around it: found again saying the same, it is not revised."""
    return json.dumps([x.get(k) for k in ("title", "edit", "parameters", "equation")], sort_keys=True, default=str)


def _fitted_said(x: dict) -> str | None:
    """What the estimate itself improved, on what it was fitted to: the other number beside the gate's."""
    o = x.get("objective") or {}
    if not o.get("before"):
        return None
    on = ", ".join((next(iter((x.get("estimate") or {}).values()), {}) or {}).get("fitted_to") or []) or "what it was fitted to"
    return (f"fitted {x.get('scope_words') or 'each part alone'}, its weighted error on {on} falls by "
            f"{1 - o['after'] / o['before']:.0%} ({o['before']:.3g} → {o['after']:.3g})")


def _calibration(x: dict) -> str:
    """Which calibration made a proposal (``estimate.SCOPES``; a what-if is the owner's own)."""
    if x.get("kind") == "structure":
        return "structure"
    sc = x.get("scope", "parts")
    return "systems" if sc.startswith("system:") else sc


def _keep_judgements(p, spec: Spec, estimates: dict, which: str = "parts") -> None:
    f = es.path(p, ver.structure(spec), which)
    try:
        f.write_text(json.dumps(estimates, indent=1))
    except OSError:
        pass


def _value_edit(prm, value: float) -> ye.Edit:
    ye.own(prm.defined, f"parameter {prm.name}")
    if prm.value_at is None or prm.where is None:
        if prm.defined is None:
            raise ye.EditError(f"parameter {prm.name}: where it is written is not known")
        return ye.add_key(prm.defined.file, prm.defined.line, "value", ye.number(value))
    key = "value" if prm.value_at != prm.defined else prm.name           # the short form, k: 0.45
    return ye.set_value(prm.value_at.file, prm.value_at.line, key, ye.duration(value) if prm.duration else ye.number(value))


def _joined(edits: list) -> dict:
    """Edits to one or more files, as one: each file's hunks together, and one diff to read."""
    by: dict[str, list] = {}
    for e in edits:
        by.setdefault(e.file, []).append(e)
    files = [ye.merge(es_) for es_ in by.values()]
    return {"files": [f.as_dict() for f in files], "diff": "\n".join(f.diff() for f in files)}


def _equations(spec: Spec, data: ob.Data, before: dict) -> list[dict]:
    out = []
    loops = sim.controlled(spec)
    for f in spec.flows.values():
        if f.equation or f.rate is not None or not f.driven_by or spec.actuator_of(f.name) is not None:
            continue
        target = f"flow.{f.name}"
        if not any(x is not None for x in data.values.get(target) or []) or ob.from_its_stock(spec, target):
            continue
        causes = [f"{r.kind}.{r.name}" for r in f.driven_by]
        if any(not any(x is not None for x in data.values.get(c) or []) for c in causes):
            continue
        own = f"stock.{f.source}" if f.source else None
        if own and own not in causes:
            continue                                  # an outflow that ignores its stock: a structural question first
        got = es.linear(data, target, causes, intercept=not own, times=own)
        if got is None or got["r2"] is None or got["r2"] < EQUATION_R2:
            continue
        coef = list(got["coef"])
        others = [r for r in f.driven_by if f"{r.kind}.{r.name}" != own]
        if own:
            share, per = coef[0], coef[1:]
            if share <= 0:
                continue                              # it would drain faster with less there: the structure is wrong
        else:
            base, per = (coef[0], coef[1:]) if got["intercept"] else (0.0, coef)
            if base < 0 and not f.two_way:            # a one-way flow's own rate is never below 0: fit it through 0
                got = es.linear(data, target, causes, intercept=False)
                if got is None or got["r2"] is None or got["r2"] < EQUATION_R2:
                    continue
                base, per = 0.0, list(got["coef"])
        signs = [f.polarity.get(f"{r.kind}.{r.name}") for r in others]
        if any(s is not None and c * s < 0 for c, s in zip(per, signs, strict=True)):
            continue                                  # a declared sign the record contradicts: a structural question, not a size
        taken = set(spec.parameters)
        terms, params, roles = [], {}, {}             # roles: what each new parameter is of (remote_text names it there)
        want = eq.unit(f"{_unit(spec, f)}/h") if _unit(spec, f) else None
        for r, c in zip(others, per, strict=True):
            nm = _free(f"{f.name}-per-{r.name}", taken)
            taken.add(nm)
            cu = eq.unit(_ref_unit(spec, r))
            if own:                                   # a fraction of the stock an hour, per unit of the cause
                unit = unit_words(eq._mul({"h": -1}, cu, -1)) if cu is not None else ""
            else:
                unit = unit_words(eq._mul(want, cu, -1)) if want is not None and cu is not None else ""
            params[nm] = (c, unit)
            roles[nm] = ["per", f"{r.kind}.{r.name}"]
            terms.append(f"{nm} * {r.kind}.{r.name}")
        if own:
            tn = _free(f"time-in-{f.source}", taken)
            params[tn] = (1.0 / share, "h")
            roles[tn] = ["time-in", own]
            inner = " + ".join([f"1 / {tn}", *terms])
            text = f"{own} / {tn}" if not terms else f"MAX(0, {own} * ({inner}))"
        else:
            if got["intercept"] and base:
                nm = _free(f"{f.name}-base", taken)
                params[nm] = (base, unit_words(want) if want is not None else "")
                roles[nm] = ["base", target]
                terms.insert(0, nm)
            text = " + ".join(terms) if terms else "0"
            negative = any(c < 0 for c in per) or any(x is not None and x < 0 for c in causes for x in data.values.get(c) or [])
            if not f.two_way and negative:            # a one-way flow never runs backwards, whatever its causes do
                text = f"MAX(0, {text})"
        tree = eq.parse(text, spec.parameters)
        e = Equation(text, tree, eq.refs(tree), eq.names(tree))
        after = _with_extra(spec, data, {target: e}, {k: (v, u) for k, (v, u) in params.items()})
        pid = _id("equation", f.name, subject(spec, [target]))
        try:
            edit = _equation_edit(spec, f, text, params, pid)
        except ye.EditError as err:
            edit = {"error": str(err)}
        inside = [c for c in causes if c != own and target in loops and c in loops]
        out.append({
            "id": pid, "kind": "equation", "target": target, "parts": [target],
            "touched": [target] + [f"stock.{x}" for x in (f.source, f.target) if x],
            "equation": text, "parameters": {k: {"value": float(ye.number(v)), "unit": u} for k, (v, u) in params.items()},
            "title": f"{f.name} = {text}",
            "reason": (f"its declared causes explain {got['r2']:.0%} of the variation in its readings (R² = 1 − SSE/SST, "
                       f"{got['n']} points), a coefficient for each fitted by least squares" +
                       ("; first-order in its stock (what is there over the time it stays), so with its stock empty it "
                        "stops" if own else "") +
                       ("; it never runs backwards (MAX(0, …))" if text.startswith("MAX(0") else "") +
                       (f"; {target} and {', '.join(inside)} lie in a loop a controller closes, where a regression is "
                        f"biased (the controller makes the cause follow the flow): read the coefficients as a start, not "
                        f"a measurement" if inside else "")),
            "fit_before": before, "fit_after": after, "edit": edit, "for_text": {"roles": roles, "points": got["n"]}})
    return out


def _unit(spec: Spec, f) -> str:
    from ..spec.findings import unit_of
    from ..spec.ir import Ref
    return unit_of(spec, Ref("flow", f.name))


def _ref_unit(spec: Spec, r) -> str | None:
    from ..spec.equation_checks import expected_unit
    return expected_unit(spec, r.kind, r.name)


def _free(name: str, taken: set[str]) -> str:
    out, i = name, 2
    while out in taken:
        out, i = f"{name}-{i}", i + 1
    return out


def _equation_edit(spec: Spec, f, text: str, params: dict, pid: str) -> dict:
    """The equation written on its flow, and each parameter it adds, marked ``inferred:`` with this change's item."""
    if f.defined is None:
        raise ye.EditError(f"flow {f.name}: where it is written is not known")
    ye.own(f.defined, f"flow {f.name}")
    path = f.defined.file
    first = ye.add_key(path, f.defined.line, "equation", text)
    entries = []
    for nm, (v, u) in params.items():
        value = ye.duration(v) if u == "h" else ye.number(v)          # a time, written as one (read in hours)
        entries.append([f"  {nm}:", f"    value: {value}"] + ([f"    unit: {u}"] if u and u != "h" else []) +
                       ["    estimate: true          # fitted by least squares; refitted as the record grows",
                        f"    inferred: {item_of(pid)}"])
    second = ye.add_entries(path, "parameters", entries)
    return _joined([first, second])


def is_time(prm) -> bool:
    """A parameter that is a time: written as a duration, or in hours."""
    return bool(prm.duration) or (prm.unit or "").strip() in ("h", "hour", "hours")


def parse_value(prm, raw) -> float:
    """A value the owner typed for a parameter: a number in its unit; for a time written as a duration, a
    duration with its unit (``20s``, ``5m``, ``2h``: a bare number is refused, since the panel shows it in
    seconds and the model counts hours). A time is above 0 unless its range says it may be less."""
    import re

    from ..durations import UNITS
    text = str(raw).strip().replace("\u2212", "-")
    m = re.fullmatch(r"([+-]?)\s*(\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)\s*(ms|s|m|h|d|w)?", text)
    if not m:
        raise ProposalError(f"parameter {prm.name}: {text!r} is not a number{' or a duration' if prm.duration else ''}")
    v = float(m.group(2)) * (-1 if m.group(1) == "-" else 1)
    if m.group(3):
        if not is_time(prm):
            raise ProposalError(f"parameter {prm.name}: {text!r} is a duration, and {prm.name} is not a time"
                                f"{f' (its unit is {prm.unit})' if prm.unit else ''}: write a number")
        v *= UNITS[m.group(3)] / 3600.0
    elif prm.duration:
        raise ProposalError(f"parameter {prm.name} is a duration: write it with its unit, like {m.group(2)}s, {m.group(2)}m "
                            f"or {m.group(2)}h")
    if not math.isfinite(v):
        raise ProposalError(f"parameter {prm.name}: {text!r} is not a number")
    if is_time(prm) and v <= 0 and not (prm.range and prm.range[0] < 0):
        raise ProposalError(f"parameter {prm.name} is a time: it must be more than 0 (its range would have to say it may be less)")
    return v


def what_if(spec: Spec, raw: dict[str, str]) -> dict[str, float]:
    """The values a what-if tries, checked: each names a parameter with a value (not a lookup)."""
    out = {}
    for name, v in raw.items():
        prm = spec.parameters.get(name)
        if prm is None or prm.table:
            raise ProposalError(f"no parameter {name} with a value to try")
        out[name] = parse_value(prm, v)
    return out


def _said_value(prm, x) -> str:
    if x is None:
        return "no value"
    return ye.duration(x) if prm.duration else f"{ye.number(x)}{' ' + prm.unit if prm.unit else ''}"


def faults_said(faults: dict[str, dict[str, int]]) -> list[str]:
    """A run's equation faults, in words: each part, what it did and how often (each was taken as 0)."""
    from .extremes import FAULT_WORDS
    out = []
    for r, got in sorted(faults.items()):
        said = "; ".join(f"{FAULT_WORDS.get(w, w)} {n} time" + ("s" if n > 1 else "") for w, n in sorted(got.items()))
        out.append(f"{r} {said}")
    return out


def judge_what_if(p, spec: Spec, moved: dict[str, float], data: ob.Data | None = None, extremes: bool = True) -> dict:
    """What a what-if does to the model before it is proposed (Sterman ch. 21, parameter assessment and the
    extreme-conditions test): the fit before and after on the reference window, per stock and its payoff;
    what refuses it (a run that blows up, an equation that faults where the model as written does not); and
    what is said with it (a value outside the parameter's range, an extreme condition the model as written
    passes and this one fails)."""
    from . import extremes as ex
    base_pl, pl = sim.plan(spec), sim.plan(spec, moved)
    base_run, run = sim.replay(spec, data, base_pl), sim.replay(spec, data, pl)
    refused, warnings = [], []
    if not run.valid:
        refused.append(f"with it the replay blows up ({'; '.join(run.invalid)})")
    new = {r: {w: n for w, n in got.items() if n > (base_run.faults.get(r) or {}).get(w, 0)} for r, got in run.faults.items()}
    new = {r: got for r, got in new.items() if got}
    if new:
        refused.append(f"with it {'; '.join(faults_said(new))}, each taken as 0: a value the model cannot run")
    for n, v in moved.items():
        prm = spec.parameters[n]
        if prm.value is not None and abs(v - prm.value) <= 1e-12 * max(1.0, abs(prm.value)):
            refused.append(f"{n} is {_said_value(prm, v)} already")
        if prm.range and not prm.range[0] <= v <= prm.range[1]:
            warnings.append(f"{n} {_said_value(prm, v)} is outside its range ({_said_value(prm, prm.range[0])} to "
                            f"{_said_value(prm, prm.range[1])}): what the model says it might be")
    if extremes and not refused:
        scales = ex.scales_of(data, spec)
        was, now = ex.failures(spec, None, scales), ex.failures(spec, moved, scales)
        for (ref, what), x in sorted(now.items()):
            if (ref, what) not in was:
                warnings.append("it fails an extreme-conditions test the model as written passes: " + ex.message(spec, pl, ref, what, x))
    before = _total(spec, data, base_pl)
    after = _total(spec, data, pl) if run.valid else {"total": None, "stocks": {}, "equations": {}}
    return {"refused": refused, "warnings": warnings, "fit_before": before, "fit_after": after,
            "window": data.grid.until - data.grid.since}


def whatif_fit(p, raw: dict[str, str], snap: dict | None = None, n: int | None = None) -> dict:
    """A what-if's fit, shown beside the charts before anything is stored: the payoff and each stock's fit
    before and after on the reference window, and what would refuse it or be said with it."""
    spec: Spec = p.model.spec
    moved = what_if(spec, raw)
    data = ob.measured(p, ob.reference(p, (snap or {}).get("at"), n))
    got = judge_what_if(p, spec, moved, data, extremes=False)
    touched = sorted({r for k in moved for u in users_of(spec, k) for r in (u, *_stocks_of(spec, u))})
    return {**got, "parameters": moved, "touched": touched}


def propose_value(p, name: str, raw, snap: dict | None = None, n: int | None = None) -> dict:
    """One what-if value made a proposal (``propose_values``)."""
    return propose_values(p, {name: raw}, snap, n)


def propose_values(p, raw: dict[str, str], snap: dict | None = None, n: int | None = None) -> dict:
    """The owner's own what-if, made one proposal for every value tried together (what the charts drew):
    with the fit before and after on the reference window and its edit. Refused when the values make the
    model fault or blow up, or are what is written already; a value outside its range, or one that fails an
    extreme condition the model passes, is said in its reason. Like any proposal it changes nothing until
    accepted. An accepted what-if is never overwritten: asking again makes another."""
    spec: Spec = p.model.spec
    if not raw:
        raise ProposalError("no value to propose")
    moved = what_if(spec, raw)
    data = ob.measured(p, ob.reference(p, (snap or {}).get("at"), n))
    judged = judge_what_if(p, spec, moved, data)
    if judged["refused"]:
        raise ProposalError("not proposed: " + "; ".join(judged["refused"]))
    st, v = ver.structure(spec), ver.version(spec)
    try:
        edit = _joined([_value_edit(spec.parameters[k], x) for k, x in moved.items()])
    except ye.EditError as err:
        edit = {"error": str(err)}
    before, after = judged["fit_before"], judged["fit_after"]
    b, a = before.get("total") or {}, after.get("total") or {}
    props = stored(p)
    pid = _id("parameter", st, "what-if", sorted(moved.items()))
    if (props.get(pid) or {}).get("status") in WRITTEN:
        pid = _id("parameter", st, "what-if", sorted(moved.items()), time.time())
    names = sorted(moved)
    parts = sorted({u for k in names for u in users_of(spec, k)})
    x = {"id": pid, "kind": "parameter", "scope": "what-if", "scope_words": "the owner's what-if",
         "target": ", ".join(f"parameter.{k}" for k in names), "parameters": moved,
         "previous": {k: spec.parameters[k].value for k in names}, "uncertainty": dict.fromkeys(names),
         "parts": parts, "touched": sorted({r for u in parts for r in (u, *_stocks_of(spec, u))}),
         "title": "; ".join(f"{k}: {_said_value(spec.parameters[k], spec.parameters[k].value)} → "
                            f"{_said_value(spec.parameters[k], moved[k])}" for k in names),
         "reason": ("tried by the owner as a what-if, not estimated" +
                    (" (the values together, as the charts drew them)" if len(names) > 1 else "") +
                    ": " + (f"the model's scaled error on the last {series.dur(judged['window'])} of record goes from "
                            f"{_sig(b.get('nmse'))} to {_sig(a.get('nmse'))} (lower is better)" if b or a
                            else "nothing it moves is fitted yet") +
                    "".join(f"; {w}" for w in judged["warnings"])),
         "warnings": judged["warnings"],
         "fit_before": before, "fit_after": after, "edit": edit,
         "status": "pending", "created": time.time(), "structure": st, "version": v,
         "window": judged["window"]}
    props[pid] = x                                  # the owner asked again: proposed again, even if let go before
    save(p, props)
    return x


def _sig(x) -> str:
    return "–" if x is None else f"{x:.3g}"


def _two(x) -> str:
    return "–" if x is None else f"{x:.2f}"


def _stocks_of(spec: Spec, ref: str) -> list[str]:
    kind, _, name = ref.partition(".")
    f = spec.flows.get(name) if kind == "flow" else None
    return [f"stock.{s}" for s in (f.source, f.target) if s] if f else []


def find(p, pid: str) -> dict:
    props = stored(p)
    hits = [x for k, x in props.items() if k.startswith(pid)] if pid else []
    if len(hits) != 1:
        raise ProposalError(f"no proposal {pid}" if not hits else f"{pid} is the start of {len(hits)} proposals: give more of it")
    return hits[0]


def dismiss(p, pid: str, reason: str | None = None, by: str = "owner") -> dict:
    """Let a proposal go, with the owner's reason when they give one: kept, so the same change is not
    proposed again (a changed one, another value or another edit, is a new proposal)."""
    with locked(p):
        props = stored(p)
        x = find(p, pid)
        if x["status"] != "pending":
            raise ProposalError(f"proposal {x['id']} is {x['status']} already")
        x["status"], x["decided"] = "dismissed", time.time()
        if reason:
            x["dismissed_because"] = reason.strip()[:500]
        x["dismissed_by"] = by
        props[x["id"]] = x
        save(p, props)                              # ergostat.model-change.dismissed, from the owner, with the reason
    return x


def accept(p, pid: str, snap: dict, by: str = "owner", expect: str | None = None, why: str | None = None,
           policy: str | None = None) -> dict:
    """``_accept`` under the proposals' lock: what is written, and what is carried or superseded after it, as one."""
    with locked(p):
        return _accept(p, pid, snap, by, expect, why, policy)


def _accept(p, pid: str, snap: dict, by: str = "owner", expect: str | None = None, why: str | None = None,
            policy: str | None = None) -> dict:
    """Apply the proposal's edit, check the model still compiles (else put the file back), record the
    change with the fit before and after, and return what was done. ``expect`` is the hash of the diff the
    owner was shown (``review.diff_of``): refused unless what would be written is exactly that."""
    from .. import model as mdl
    props = stored(p)
    x = find(p, pid)
    if x.get("for_remote"):                          # first, before any other check: whoever asks, by whatever path
        name = (x["for_remote"] or {}).get("remote")
        raise ProposalError(f"proposal {x['id']} is text for remote {name}'s owner: it is never applied here; "
                            f"ergostat remote proposals {name} prints it")
    if x["status"] != "pending":
        raise ProposalError(f"proposal {x['id']} is {x['status']} already")
    if "error" in (x.get("edit") or {"error": "none"}):
        raise ProposalError(f"its edit cannot be made by ergostat ({(x.get('edit') or {}).get('error')}); write it by hand")
    if x.get("repairs"):                             # the undoing of a change that broke the model: written on the
        from .undo import _written                   # files with their errors, taking them away (undo.py)
        return _written(p, pid, by, policy)
    now = files_now(p)                              # the files as they are, not the model as last loaded
    if now is None or ver.version(now) != ver.version(p.model.spec) or x["structure"] != ver.structure(now) or \
            (x.get("version") and x["version"] != ver.version(now)):
        raise ProposalError("the model has changed since it was proposed: ask for proposals again")
    if policy and x["state"] != "passed" and x.get("kind") != "display":   # the judge writes only what is passed as it
        #                                                is now (a display change is never judged: check passed it)
        raise ProposalError(f"proposal {x['id']} is {x['state']}, not passed, on the model as it is")
    if not current(x, p.model.spec):
        raise ProposalError("the value it changes has been changed since it was proposed: ask for proposals again")
    edits = [ye.placed(ye.Edit.from_dict(d)) for d in x["edit"]["files"]]   # a section written since: added to
    old_text = {e.file: Path(e.file).read_text(encoding="utf-8") for e in edits}
    _, _, fit_before = ft.compute(p, snap)
    v_before = ver.version(p.model.spec)
    try:
        new_text = ye.apply_together(edits)                       # every file checked before any is written
    except ye.EditError as e:
        raise ProposalError(str(e)) from None
    if expect is not None:
        from .review import diff_of
        shown = diff_of(x, p.model.path.parent)
        if shown.get("hash") != expect:
            raise ProposalError("the files have changed since the diff was shown: look at it again before accepting")
    if x.get("kind") in ("parameter", "equation", "structure"):     # what it predicts, held against what happens (predict.py)
        try:
            from .predict import of_change
            x["predicted"] = of_change(p, p.model.spec, x, snap.get("at"))
        except Exception:                                            # a prediction is a help, never a reason to refuse
            x["predicted"] = None
    ft.record(p, fit_before, snap["window"], force=True)             # the version it leaves, as it fitted at the end
    written_checked(p, x, new_text)                 # every file written, or none: never an error check did not have
    try:
        p.model = mdl.load(p.model.path.parent)
    except BaseException:
        from .modelwrite import _restore
        _restore(old_text)
        raise
    history = keep_history(p, x["renames"], v_before) if x.get("renames") else None   # before the fit after: a renamed
    _, _, fit_after = ft.compute(p, snap)           # part is read under its new name, with its history
    ft.record(p, fit_after, snap["window"], force=True)
    x["status"], x["state"], x["decided"], x["by"] = "accepted", "accepted", time.time(), by
    x["applied"] = {"version_before": v_before, "version_after": ver.version(p.model.spec),
                    "fit_before": ft._slim(fit_before["total"]), "fit_after": ft._slim(fit_after["total"])}
    b, a = (fit_before.get("total") or {}).get("nmse"), (fit_after.get("total") or {}).get("nmse")
    if b is not None and a is not None:             # what it took off the error: model-mended sums it (modelling template)
        x["fit_gained"] = round(b - a, 6)
    if why:
        x["applied"]["why"] = why
    if policy:
        x["applied"]["policy"] = policy
    if history is not None:                         # what the renamed parts' history became, kept with it
        x["applied"]["history"] = history
    props[x["id"]] = x
    save(p, props)                                  # ergostat.model-change.accepted, from whoever decided
    written(p, x, by)
    rebase(p, edits, x["id"])                        # the lines of the others waiting move with what was written
    _supersede(p, p.model.spec)                     # what was made against the version before is carried, or let go
    return x


def written_checked(p, x: dict, texts: dict[str, str]) -> None:
    """A change's files written through ``modelwrite.write``: when the model they leave has an error it did not have,
    nothing is written, the change is refused saying which error (``write_refused``: never made again as it is,
    ``improve.submit``), and ``ProposalError`` says why."""
    from . import modelwrite as mw
    try:
        mw.write(p, texts, f"change {x['id']} ({x.get('title') or x.get('kind')}, made by {x.get('made_by') or 'ergostat'})")
    except mw.Refused as e:
        event(p, x["id"], "refused", {"why": str(e), "write_refused": True, "errors": e.errors[:12],
                                      "decided": time.time()})
        raise ProposalError(str(e)) from None


CARRIED = ("description", "unit", "display", "redesign")        # kept across a change to the model, if its edit still applies


def _carried(p, spec: Spec, x: dict) -> str | None:
    """A change of words (a description, a unit) or a redesign, made by anyone against the version before: carried to the
    version now when its edit applies to the files as they are (its lines moved, ``rebase``) and a change of words is
    still one; a redesign goes back to checked, for the judge to score again, held to who-decides and its owner flags
    again. None when carried, else why not."""
    from . import improve as im
    from . import trial as tr
    try:
        after = tr.spec_after(p, tr.edits_of(x))
    except tr.TrialError as e:
        return f"its edit no longer applies ({e})"
    if x["kind"] != "redesign" and im.kind_of(spec, after, x["kind"]) != x["kind"]:
        return f"it is no longer a {x['kind']} change on the model as it is"
    more = {}
    if x["kind"] == "redesign":
        if im.governs(spec, after):
            return "on the model as it is, it would change who decides"
        from . import redesign as rd
        from .changeset import parts_changed
        parts = parts_changed(spec, after)            # its scope again, on the model as it is
        beyond = rd.outside(spec, after, x.get("system") or "model", parts)
        if beyond:
            return f"on the model as it is, it changes parts outside system {x.get('system')}: {', '.join(beyond[:6])}"
        more = {"rewires": False, "control": False, **rd.owners(spec, after), "rescoring": True,
                "new_parts": parts["added"], "gone_parts": parts["removed"],
                "parts": [*parts["added"], *parts["changed"], *(r.split(" → ")[1] for r in parts["renamed"])][:60]}
    v = ver.version(spec)
    event(p, x["id"], "checked",                     # words and redesigns alike: judged again on the model as it is
          {"version": v, "structure": ver.structure(spec), "carried": {"from": x.get("version"), "to": v}, **more})
    return None


def rebase(p, written_edits: list, pid: str) -> list[str]:
    """Every change still waiting whose edit is to a file just written, its hunks moved by the lines the written edit
    added or took away above them (``ergostat.model-change.<its state>`` with the edit as it now stands); one whose
    lines the written edit changed is left as it is (Accept refuses it, and it is made again)."""
    shifts: dict[str, list[tuple[int, int, int, int | None]]] = {}
    for e in written_edits:
        for h in e.hunks:
            shifts.setdefault(str(Path(e.file).resolve()), []).append((h.line, len(h.old), len(h.new) - len(h.old),
                                                                        _depth(h.new)))
    out = []
    for qid, y in stored(p).items():
        if qid == pid or y["state"] not in OPEN or "error" in (y.get("edit") or {"error": 1}):
            continue
        files = []
        moved = False
        for d in y["edit"].get("files") or []:
            f = str(Path(d["file"]).resolve())
            mine = shifts.get(f)
            if not mine:
                files.append(d)
                continue
            hunks = []
            for h in d["hunks"]:
                line, n = int(h["line"]), len(h.get("old") or [])
                how = [_relation(a, m, line, n, dp, _depth(h.get("new") or [])) for a, m, _, dp in mine]
                if "clash" in how:
                    hunks = None                         # the same lines: it cannot be moved
                    break
                delta = sum(dl for (a, m, dl, _), r in zip(mine, how, strict=True) if r == "shift")
                hunks.append({**h, "line": line + delta})
                moved = moved or bool(delta)
            if hunks is None:
                moved = False
                files = None
                break
            e = ye.Edit(d["file"], [ye.Hunk(int(h["line"]), list(h.get("old") or []), list(h.get("new") or [])) for h in hunks])
            files.append(e.as_dict())
        if not files or not moved:
            continue
        edit = {**y["edit"], "files": files, "diff": "\n".join(ye.Edit.from_dict({k: v for k, v in f_.items() if k != "diff"}).diff()
                                                             for f_ in files)}
        event(p, qid, y["state"], {"edit": edit})
        out.append(qid)
    return out


def _depth(lines: list[str]) -> int | None:
    """How deep the first line a hunk writes is indented: a key of the entry above (deeper) or an entry of its own."""
    return next((ye.indent(x) for x in lines if x.strip() and not x.lstrip().startswith("#")), None)


def _relation(a: int, m: int, line: int, n: int, deep: int | None = None, mine: int | None = None) -> str:
    """How a hunk written at ``a`` (replacing ``m`` lines) stands to one waiting at ``line`` (replacing ``n``; 0: put
    in before it): ``shift`` (it is above: the waiting one moves by what it added), ``keep`` (below) or ``clash``.
    Two put in at one place: the waiting one goes after what was written, unless it is a key of the entry above
    (indented deeper, ``mine``, than what was written, ``deep``: ``description:`` added to the section's last part,
    where a chain's new entries went in after it), which stays with that entry, before them."""
    if m == 0:
        if a == line and not n and deep is not None and mine is not None and mine > deep:
            return "keep"
        if a <= line:
            return "shift"
        return "clash" if n and line < a < line + n else "keep"
    if a + m <= line:
        return "shift"
    if (n and line + n <= a) or (not n and line <= a):
        return "keep"
    return "clash"


def keep_history(p, renames: dict[str, str], version_before: str) -> dict:
    """A part renamed keeps its history: each of its old sensors' readings written again under the new name's series
    (the old series stay as they were: the record is never edited). Returns the readings copied, by series."""
    spec = p.model.spec
    out = {}
    for old, new in renames.items():
        kind, _, oname = old.partition(".")
        _, _, nname = new.partition(".")
        x = spec.measured(kind).get(nname)
        if x is None:
            continue
        for s in x.sensors.values():
            was = f"sensor/{oname}.{s.name}"
            pts = p.measurements.range(was, 0.0)
            have = {t for t, _ in p.measurements.range(s.series, 0.0)}
            rows = [(s.series, t, v) for t, v in pts if t not in have]
            if rows:
                p.measurements.add_many(rows)
            out[s.series] = {"from": was, "readings": len(rows)}
    return out


def written(p, x: dict, by: str) -> dict:
    """``ergostat.model.changed``: an accepted edit written, with its diff, the model's version before and after and
    the fit before and after: the model's history."""
    return p.events.add("ergostat.model.changed", item=p.model.name, source="ergostat",
                        data={"change": x["id"], "item": item_of(x["id"]), "kind": x["kind"], "title": x["title"],
                              "target": x.get("target"), "reason": x.get("reason"), "accepted_by": by,
                              **({"made_by": x["made_by"]} if x.get("made_by") else {}),
                              "diff": x["edit"]["diff"], **x.get("applied", {})})


def accepted(p, since: float | None = None) -> list[dict]:
    """The changes accepted, oldest first: the model's history of what the record taught it."""
    return [{"time": e["time"], "proposal": e["data"].get("change"), **e["data"]}
            for e in p.events.query(n=None, type="ergostat.model.changed", since=since)]
