"""The modelling_halving template's inference as a benchmark method (docs/MODELLING_HALVING.md): modelling2's, the
record folded in chunks into the store, with the inference's setting chosen by successive halving
(ergostat/numbers/projhalving.py) before each key search, under a wall-clock budget.

    uv run python bench.py run --method methods_halving:run --only single,composite2

``run(events, apply_to=None, budget_s=120.0, seed=1, log=None, curve=None, chunk=5000, ...)``: the same output as
``methods.modelling2``. ``curve(seconds, evaluations, best_per_event)`` is called after every trial evaluated (the
anytime curve: bits an event of the best trial of the highest rung reached, on that rung's slice; lower is better).
The budget bounds the brackets: once it is spent, an open bracket is crowned on the rung it reached (its best so far
meets the incumbent on that rung's slice) and the remaining chunks are searched with the incumbent alone, as
modelling2 runs; the folds, the crowned setting's search, the validation and the final labelling are not cut."""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import methods as base  # noqa: E402

REPO = base.REPO


def run(events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 120.0, seed: int = 1, log=None,
        curve=None, chunk: int = 5000, fitness: float = 0.95, eta: int = 3, trials: int = 27, slice_: int = 250,
        margin: float = 0.02) -> list[dict]:
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from argparse import Namespace

    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.library.run import modelling_halving as mh
    from ergostat.numbers import projhalving as ph
    from ergostat.numbers.projinfer import store as st
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    t0 = time.perf_counter()
    deadline = t0 + budget_s
    evals = [0]
    best = [None, -1]                                   # (best per event, its rung)

    def on_trial(n, per_event, rung):
        evals[0] += 1                                   # (per_event: the best of the rung so far, on its slice)
        if rung >= best[1]:
            best[0], best[1] = per_event, rung
        if curve:
            curve(round(time.perf_counter() - t0, 3), evals[0], best[0])

    with tempfile.TemporaryDirectory(prefix="projbench-h-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")
        db = out / "infer.db"
        crowns = []
        for i in range(0, len(events), chunk):
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if not due:
                continue
            spent = time.perf_counter() >= deadline
            a = Namespace(fitness=fitness, eta=eta, trials=0 if spent else trials, slice=slice_, seed=seed,
                          margin=margin)
            got = mh.bracket(None, a, db, deadline=deadline, curve=on_trial, log=say, hard=True)
            if got is not None:
                crowns.append(got["crowned"])
            m2.draft_candidates(p, db)
            with mh.halved_validation(p, eta, slice_):
                m2.validate_all(p, fitness, most=1000, path=db)
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
            state = st.meta(c, mh.STATE, {})
        say(f"halving: {len(events)} events, {len(crowns)} brackets, {evals[0]} trials, "
            f"{sum(1 for x in crowns if x['challenger'])} challengers crowned, setting "
            f"{ph.diff(state.get('incumbent') or {}) or 'modelling2s'} ({time.perf_counter() - t0:.1f}s)")
        ok = [x for x in cands.values() if x["state"] in ("validated", "written") and x.get("yaml")]
        spec, names = base._compile(out, ok, mdl)
        by_fam = base._families(apply_to)
        train_fam = by_fam if apply_to is events else base._families(events)
        materializations = []
        for x in ok:
            if x["name"] not in names:
                continue
            kind = spec.items[x["name"]]
            fams = [tuple(f) for f in x.get("families") or []]
            members = base._fold(wb, kind, base._of(by_fam, fams))
            left: set = set()
            for it in base._items(wb, kind, base._of(train_fam, fams)):
                left |= {m["from"] for m in it.moves if m.get("from")}
            f = fin.finish_of(spec, x["name"], left)
            materializations.append({"name": x["name"], "members": members, "finished": [] if f["lives_on"] else f["finished"],
                                "key": x.get("key"), "attributes": x.get("fields"), "states": list(kind.states)})
        return materializations
