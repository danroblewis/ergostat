"""A candidate replayed on a role's kept inputs (docs/proposals/role-decomposition.md §2, *How it is tried*: "Replay
first ... A candidate that fails replay is never shadowed").

Each kept run's input is given to the candidate (``decide(ctx)`` → its output lines), and what it would make is
compared with what the role made on it, as a shadow compares them (``effects.compare``; with no record to fold onto,
each item's events are folded alone, ``effects.plain_fold``). Free and exact for a rule or a program."""

from __future__ import annotations

import json

from .. import effects
from .rule import item_of

MISSES = 5                    # the kept runs it got wrong, said with the replay


def replay(b, kept: list[dict], decide) -> dict:
    """``{"agreed", "n", "share", "said", "misses": [{run, input, role, candidate, how}], "failed"}``. ``b``: the role's
    block (the outputs its lines name)."""
    agreed, misses, failed = 0, [], 0
    for k in kept:
        ctx = k.get("input") or {}
        try:
            got = decide(ctx)
        except Exception as e:                                # noqa: BLE001  (a run that cannot decide: a miss)
            failed += 1
            got, why = [], f"it failed: {type(e).__name__}: {e}"[:200]
        else:
            why = None
        theirs = effects.of_lines(b, got, item_of(ctx))
        mine = k.get("made") or {}
        ok, how = effects.compare(mine, theirs)
        if ok and why is None:
            agreed += 1
        elif len(misses) < MISSES:
            misses.append({"run": k.get("run"), "input": ctx, "role": mine, "candidate": theirs,
                           "how": why or effects.said(how) or "the decision differs"})
    n = len(kept)
    share = agreed / n if n else None
    return {"agreed": agreed, "n": n, "share": share, "failed": failed, "misses": misses,
            "said": f"agreed on {agreed} of the {n} kept runs" + (f" ({failed} failed)" if failed else "")}


def parsed(out: str) -> list[dict]:
    """A program's output as lines (JSON objects only)."""
    got = []
    for ln in (out or "").splitlines():
        ln = ln.strip()
        if ln.startswith("{"):
            try:
                x = json.loads(ln)
            except ValueError:
                continue
            if isinstance(x, dict):
                got.append(x)
    return got
