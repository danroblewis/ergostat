"""The layered baseline of the joint structure search (docs/proposals/joint-structure-search.md, stage 1) as a
benchmark method: modelling2's materializations, then ``ergostat/numbers/dyninfer`` on them (stocks of states and of
quantities, flows with laws across materializations, loops from the decision records and the valves, cascades from a value
one controller hands another), scored by ``dynscore.py`` on the dynamics datasets:

    uv run python compare.py run --methods methods_dynamics:run --suites dyn-tuning --budget 60

``run(events, apply_to=None, log=None)``: modelling2 (``methods.modelling2``) infers the materializations from ``events``
(the training record) and folds them over every event the method was given (train and ``apply_to``: observing is not
inferring); dyninfer infers the dynamics from those materializations with everything it fits cut at the last training event
(``cut``), and sets ``DYNAMICS`` (the bench's format, with ``bits``: the joint score of what it inferred). The
materializations returned are modelling2's, labelling ``apply_to`` (or ``events``). It reads no answer key: no
``truth.jsonl``, no ``key.json``, no ``dynamics.json``. Needs ergostat importable (``uv run``)."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DYNAMICS = None
MODEL = None                    # the last run's dyninfer model (for a caller that wants its evidence)


def run(events: list[dict], apply_to: list[dict] | None = None, log=None) -> list[dict]:
    for d in (str(REPO), str(HERE)):
        if d not in sys.path:
            sys.path.insert(0, d)
    import methods as base
    from ergostat.numbers import dyninfer

    global DYNAMICS, MODEL
    say = log or (lambda *a: None)
    if apply_to is None:
        seen, cut = events, None
    else:
        ids = {e["id"] for e in events}
        seen = events + [e for e in apply_to if e["id"] not in ids]
        cut = max(float(e["time"]) for e in events) if events else None
    materializations = base.modelling2(events, seen, log=log)
    m = dyninfer.infer(seen, materializations, cut)
    DYNAMICS = dyninfer.bench(m)
    MODEL = m
    say(f"dynamics: {len(m['stocks'])} stocks, {len(m['flows'])} flows, {len(m['loops'])} loops, "
        f"{(m.get('bits') or {}).get('total')} bits")
    target = {e["id"] for e in (events if apply_to is None else apply_to)}
    return [{**p, "members": {e: o for e, o in p["members"].items() if e in target}} for p in materializations]


METHODS = {"dynamics": run}
