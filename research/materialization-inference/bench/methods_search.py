"""Stage 3 of the joint structure search (docs/proposals/joint-structure-search.md section 16) as a benchmark method:
modelling2's materializations (as ``methods_dynamics.py``, stage 1, takes them), then ``ergostat/numbers/dyninfer/search``
improves the whole structure by the joint score, scored by ``dynscore.py`` on the dynamics datasets:

    uv run python compare.py run --methods methods_search:run --suites dyn-tuning --budget 60

``run(events, apply_to=None, log=None, budget_s=60, seed=0)``: modelling2 infers the materializations from ``events`` (the
training record) and folds them over every event the method was given (observing is not inferring); the search reads
only the training events (``events``), its moves judged on their newest 30% (``system.HOLD_OUT``), never on
``apply_to``; the accepted changes are then made over every event, everything learnt up to the last training event
(``realise``), and ``DYNAMICS`` set from that (the bench's format, ``bits`` the joint score of what it inferred, as
stage 1's column). The materializations returned are the search's (modelling2's, re-keyed or added to), labelling
``apply_to`` (or ``events``). The budget is the unit's: modelling2's time and the final build are taken off it before
the search gets the rest. It reads no answer key: no ``truth.jsonl``, no ``key.json``, no ``dynamics.json``.

``MODE`` (``anneal``, ``greedy`` or ``population``) and ``CHALLENGERS`` choose the scheduler (``run_greedy``,
``run_population`` are the same with another mode). ``SEARCH`` keeps the last run's search record (its accepted moves,
every judged move, the score before and after, the cost); ``CHANGES`` reports the moves as the change pipeline would
count them (proposed: judged; simulated: accepted in shadow or written; dry_run, verified, reverted: 0, nothing is
written here). ``ERGOSTAT_SEARCH_LOG`` (a file) gets one JSON line a run: the accepted changes, the score before and
after, each step's and each judged move's seconds, the challengers and the shadow branches. Needs ergostat importable
(``uv run``)."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DYNAMICS = None
MODEL = None
SEARCH = None
CHANGES = None
MODE = "anneal"
CHALLENGERS = True
FINAL_S = 6.0                   # seconds kept back from the budget for the final build


def run(events: list[dict], apply_to: list[dict] | None = None, log=None, budget_s: float = 60.0, seed: int = 0,
        mode: str | None = None) -> list[dict]:
    for d in (str(REPO), str(HERE)):
        if d not in sys.path:
            sys.path.insert(0, d)
    import methods as base
    from ergostat.numbers import dyninfer
    from ergostat.numbers.dyninfer import search as sr

    global DYNAMICS, MODEL, SEARCH, CHANGES
    t0 = time.perf_counter()
    say = log or (lambda *a: None)
    if apply_to is None:
        seen, cut = events, None
    else:
        ids = {e["id"] for e in events}
        seen = events + [e for e in apply_to if e["id"] not in ids]
        cut = max(float(e["time"]) for e in events) if events else None
    materializations = base.modelling2(events, seen, log=log)
    left = None if budget_s is None else max(1.0, budget_s - (time.perf_counter() - t0) - FINAL_S)
    got = sr.search(seen, materializations, cut if cut is not None else max(float(e["time"]) for e in seen),
                    budget_s=left, mode=mode or MODE, seed=seed, log=say, challengers=CHALLENGERS)
    ctx = got.pop("context")
    m = sr.realise(seen, materializations, cut, got["changes"] + [got["pinned"]])
    DYNAMICS = dyninfer.bench(m)
    MODEL = m
    hist = got.get("history") or []
    SEARCH = {**{k: v for k, v in got.items() if k not in ("changes", "pinned")}, "pinned": got["pinned"].label(), "changes": [c.to_dict() for c in got["changes"]],
              "labels": [c.label() for c in got["changes"]], "saved": round(got["start"] - got["score"], 3),
              "cost": ctx.stats, "materializations_bits": m.get("materialization_bits")}
    CHANGES = {"proposed": len(hist), "simulated": len(got["changes"]), "dry_run": 0, "verified": 0, "reverted": 0}
    side = os.environ.get("ERGOSTAT_SEARCH_LOG")
    if side:                                    # (one line a run: what was accepted and what it cost, for the README)
        steps = got.get("steps") or []
        with open(side, "a") as fh:
            fh.write(json.dumps({"first": events[0]["id"] if events else None, "fields": sorted((events[0].get("data")
                                 or {}).keys()) if events else [], "train": len(events),
                                 "split": "all" if apply_to is None else "time", "mode": mode or MODE,
                                 "labels": SEARCH["labels"], "start": got["start"], "score": got["score"],
                                 "saved": SEARCH["saved"], "steps": len(steps), "judged": len(hist),
                                 "step_seconds": [x.get("seconds") for x in steps], "converged": got.get("converged"),
                                 "branches": got.get("branches"), "winner": got.get("winner"),
                                 "challengers": got.get("challengers"), "search_s": got.get("seconds"),
                                 "total_s": round(time.perf_counter() - t0, 3), "cost": ctx.stats,
                                 "move_seconds": [h.get("seconds") for h in hist if h.get("seconds") is not None],
                                 "pinned": SEARCH["pinned"]}, default=str) + "\n")
    say(f"search: {len(got['changes'])} changes, {got['start']:.1f} -> {got['score']:.1f} bits held out "
        f"({len(got.get('steps') or [])} steps, {len(hist)} moves judged, {got['seconds']:.1f}s)")
    for c in got["changes"]:
        say(f"  {c.label()[:160]}")
    target = {e["id"] for e in (events if apply_to is None else apply_to)}
    ev = sr.materializations.Events(seen)
    out = []
    for p in m["materializations"]:            # (the realised materializations hold every event: the given ones' members too)
        mem = sr.materializations.members(p, ev)
        out.append({"name": p["name"], "members": {e: {o: s for o, s in of.items() if s is not None}
                                                   for e, of in mem.items() if e in target}})
    return out


def run_greedy(events, apply_to=None, log=None, budget_s: float = 60.0, seed: int = 0):
    return run(events, apply_to, log, budget_s, seed, mode="greedy")


def run_population(events, apply_to=None, log=None, budget_s: float = 60.0, seed: int = 0):
    return run(events, apply_to, log, budget_s, seed, mode="population")


METHODS = {"search": run, "search-greedy": run_greedy, "search-population": run_population}
