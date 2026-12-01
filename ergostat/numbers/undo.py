"""Modelling undoes its own breakage (the owner, 2026-12-01: the model's YAML broken by modelling, "I hope that the AI
model improver will help fix this"): the owner never needs the AI improver to undo what modelling wrote.

When the model's files have errors the engine refuses (it runs the last good version), the changes written to the model
(its history, ``ergostat.model.changed``) are read newest first, and the first whose undoing (its edit reversed, found
where its lines are now) leaves the files with none of those errors and no new one is the change that broke it. Undoing
it is proposed as a change of its own (kind ``revert``, ``repairs``: the change it undoes, made by ergostat), the first
thing modelling asks; under ``accept: all`` it is answered by policy at once, written through ``modelwrite.write`` (it
may take errors away, never add one) and recorded as by policy, with ``ergostat.model.changed`` as every change.
Otherwise it waits for the owner, who accepts it as any change (``proposals.accept`` hands it here: a model with errors
is written only this way). When no single change's undoing mends it, nothing is proposed and the errors stay said."""

from __future__ import annotations

import time
from pathlib import Path

from . import modelwrite as mw
from . import proposals as pr
from . import yamledit as ye

KIND = "revert"
LOOK = 12                 # written changes looked at, newest first


def _moved(line: int, file: str, after: list[dict]) -> int:
    """Where a line of ``file`` is now, after the changes written since (``after``, oldest first): moved by what each
    of their hunks above it put in or took away."""
    f = str(Path(file).resolve())
    for y in after:
        for d in (y.get("edit") or {}).get("files") or []:
            if str(Path(d["file"]).resolve()) != f:
                continue
            for h in d.get("hunks") or []:
                a, m = int(h["line"]), len(h.get("old") or [])
                if a + m <= line or (not m and a <= line):
                    line += len(h.get("new") or []) - m
    return line


def reverted(x: dict, after: list[dict] | None = None) -> list[ye.Edit] | None:
    """The edits that undo a written change on the files as they are now: each hunk's place moved by the changes
    written since (``after``), its written lines found there (else their one nearest copy) and put back as they were.
    None when its lines are gone."""
    out = []
    for f in (x.get("edit") or {}).get("files") or []:
        e = ye.Edit.from_dict(f)
        try:
            ls = ye.lines_of(Path(e.file))
        except OSError:
            return None
        shift, hunks = 0, []
        for h in sorted(e.hunks, key=lambda h: h.line):
            at = _moved(h.line + shift, e.file, after or [])
            if h.new and ls[at - 1:at - 1 + len(h.new)] != list(h.new):
                n = len(h.new)
                found = [i + 1 for i in range(len(ls) - n + 1) if ls[i:i + n] == list(h.new)]
                if not found:
                    return None
                at = min(found, key=lambda i: abs(i - at))
            hunks.append(ye.Hunk(at, list(h.new), list(h.old)))
            shift += len(h.new) - len(h.old)
        out.append(ye.Edit(e.file, hunks))
    return out or None


def culprit(p, errors: list | None = None) -> dict | None:
    """The written change whose undoing mends the files (``{"change", "edit", "errors", "left"}``), newest first;
    one that takes some of the errors away and adds none when none takes them all. None when the files have no error,
    or no change's undoing helps."""
    main = Path(p.model.path)
    now = errors if errors is not None else mw.errors(main)
    if not now:
        return None
    best = None
    seen: set[str] = set()
    newer: list[dict] = []                               # the changes written after the one looked at, oldest first
    folds = pr.changes(p)
    for w in reversed(pr.accepted(p)[-LOOK * 3:]):
        cid = w.get("change") or w.get("proposal")
        if not cid or cid in seen:
            continue
        seen.add(cid)
        if len(seen) > LOOK:
            break
        got = folds.get(cid)
        if got is None or got[0] not in pr.WRITTEN:
            continue
        x = {**got[1], "id": cid}
        edits = reverted(x, newer)
        newer.insert(0, x)
        if not edits:
            continue
        try:
            texts = ye.apply_together(edits)
        except ye.EditError:
            continue
        after = mw.errors(main, texts)
        if mw.new_errors(now, after) or len(after) >= len(now):
            continue
        found = {"change": x, "edits": edits, "errors": [str(e) for e in now], "left": [str(e) for e in after]}
        if not after:
            return found
        best = best or found
    return best


def offer(p, spec=None, errors: list | None = None, by: str = "ergostat") -> dict | None:
    """The undoing of the change that broke the model, proposed (once for that change) and, under ``accept: all``
    (``spec``: the model running, the last good one), written by policy at once. The change recorded, or None."""
    with pr.locked(p):
        got = culprit(p, errors)
        if got is None:
            return None
        bad = got["change"]
        pid = pr._id(KIND, bad["id"])
        was = pr.changes(p).get(pid)
        if was is not None and was[0] not in ("superseded",):
            if was[0] in pr.OPEN and (spec is None or not getattr(spec.improve, "everything", False)):
                return {**was[1], "id": pid, "state": was[0]}
            if was[0] not in pr.OPEN:
                return None                              # undone already, or refused: never offered again as it is
        said = "; ".join(got["errors"][:3]) + (f"; and {len(got['errors']) - 3} more" if len(got["errors"]) > 3 else "")
        x = {"kind": KIND, "made_by": "ergostat", "repairs": bad["id"], "title": f"Undo {bad.get('title') or bad['id']}: "
             f"it left the model with errors"[:200],
             "reason": (f"the model's files have errors the engine refuses ({said}); undoing change {bad['id']} "
                        f"({bad.get('title') or bad.get('kind')}, made by {bad.get('made_by') or 'ergostat'}) "
                        + ("takes them all away" if not got["left"] else
                           f"takes {len(got['errors']) - len(got['left'])} of {len(got['errors'])} away")
                        + "; it adds none"),
             "errors": got["errors"][:12], "left": got["left"][:12], "edit": pr._joined(got["edits"]),
             "parts": list(bad.get("parts") or [])[:60], "target": bad.get("target"), "created": time.time(),
             "status": "pending", "state": "passed",        # its check is its verdict: the judge cannot run on files
             "verdict": {"verdict": "passed", "on": "check", "by": "ergostat", "at": time.time(),  # with errors
                         "why": "check: undone, the model has none of the errors it has now"
                                + (f" but {len(got['left'])}" if got["left"] else "") + ", and no new one"}}
        if spec is not None:                             # the version running: the Inbox offers it on that one
            from . import version as ver
            x.update({"version": ver.version(spec), "structure": ver.structure(spec)})
        props = pr.stored(p)
        props[pid] = {**x, "id": pid}
        pr.save(p, props)
        if spec is not None and getattr(spec.improve, "everything", False):
            from ..inbox.policy import POLICY
            try:
                return _written(p, pid, by, POLICY)
            except pr.ProposalError:
                return {**pr.stored(p)[pid], "id": pid}
        return {**pr.stored(p)[pid], "id": pid}


def accept(p, pid: str, by: str = "owner") -> dict:
    """The owner's yes to an undoing (``proposals.accept`` sends it here)."""
    with pr.locked(p):
        return _written(p, pid, by, None)


def _written(p, pid: str, by: str, policy: str | None) -> dict:
    """An undoing written (under the lock): its edit as it stands on the files now, through ``modelwrite.write``; the
    change accepted and the model's history told. ``ProposalError`` when it no longer applies or would add an error."""
    x = pr.find(p, pid)
    if x["status"] != "pending":
        raise pr.ProposalError(f"proposal {pid} is {x['status']} already")
    try:
        texts = ye.apply_together([ye.Edit.from_dict(d) for d in x["edit"]["files"]])
    except ye.EditError as e:
        pr.event(p, pid, "superseded", {"why": f"its edit no longer applies ({e})"})
        raise pr.ProposalError(str(e)) from None
    pr.written_checked(p, x, texts)                  # never an error the model did not have; some taken away
    applied = {"why": f"it undoes change {x['repairs']}, which left the model with errors",
               **({"policy": policy} if policy else {})}
    pr.event(p, pid, "accepted", {"decided": time.time(), "by": by, "applied": applied},
             source=by if not policy else "ergostat")
    pr.event(p, x["repairs"], "regressed", {"why": f"it left the model with errors; undone by {pid}", "undone_by": pid})
    y = {**pr.find(p, pid), "applied": applied}
    pr.written(p, y, by)
    try:
        from .. import model as mdl
        p.model = mdl.load(Path(p.model.path).parent)
    except Exception:                                # noqa: BLE001  (errors that were there before may stay)
        pass
    return y
