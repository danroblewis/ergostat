"""modelling_active as a bench method (docs/MODELLING_ACTIVE.md): active learning by uncertainty sampling, with the
statistics kept as folds (ergostat/numbers/projinfer_active.py), under a wall-clock budget.

    run(events, apply_to=None, budget_s=120.0, seed=0, log=None, curve=None, ...) -> list[materialization]

The events are folded in chunks as the template's fold sensor reads them (each predicted by the candidates before it is
learned; the implausible quarantined); after each chunk, the key search runs only while a family is uncertain, and the
``budget`` most uncertain candidates are validated. Once the events are read, the rest of the time goes on the
candidates still uncertain, until none is or the budget is spent. The validated candidates are then compiled and
``apply_to`` folded by them exactly as ``methods.modelling2`` does (the same output). ``curve(seconds, evaluations,
best)`` is called after every step: the expensive checks so far (key searches and validations) and the best score so
far (the share of the sampled events the validated candidates take: a proxy the method can see, never the truth).

    uv run python bench.py run --method methods_active:run --only single,composite2
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def _taken(st, act, p, db) -> float:
    with act.opened(p, db) as c:
        cands = st.meta(c, "candidates", {})
        n = max(1, c.execute("select count(*) from sample").fetchone()[0])
    took = set()
    for x in cands.values():
        if x["state"] in ("validated", "written"):
            took |= set(x.get("target") or [])
    return min(1.0, len(took) / n)


def run(events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 120.0, seed: int = 0, log=None,
        curve=None, chunk: int = 2500, fitness: float = 0.95, budget: int = 4, uncertainty: float = 0.2,
        quarantine: float = 0.01) -> list[dict]:
    for d in (str(REPO), str(HERE)):
        if d not in sys.path:
            sys.path.insert(0, d)
    import methods as base
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.library.run import modelling_active as ma
    from ergostat.numbers import projinfer_active as act
    from ergostat.numbers.projinfer import store as st
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    t0 = time.perf_counter()
    best, evals, searches = 0.0, 0, 0

    def mark():
        nonlocal best
        best = max(best, _taken(st, act, p, db))
        if curve is not None:
            curve(round(time.perf_counter() - t0, 3), evals, round(best, 6))

    with tempfile.TemporaryDirectory(prefix="projbench-active-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")
        db = out / "infer.db"
        for i in range(0, len(events), chunk):
            if time.perf_counter() - t0 > budget_s:
                say(f"modelling_active: budget spent after {i} of {len(events)} events")
                break
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            act.fold(p, path=db, events=part, quarantine=quarantine)
            if ma.search(None, uncertainty, db) is not None:
                searches += 1
                evals += 1
                m2.draft_candidates(p, db)
            evals += ma.verify(p, fitness, budget, uncertainty, seed, db)["checked"]
            mark()
        while time.perf_counter() - t0 <= budget_s:          # the rest of the time: the still uncertain
            got = ma.verify(p, fitness, budget, uncertainty, seed, db)["checked"]
            if not got:
                break
            evals += got
            mark()
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
        with act.opened(p, db) as c:
            q = act.meta(c, "quarantined", 0)
        say(f"modelling_active: {len(events)} events, {searches} key searches, {evals} checks, {len(cands)} candidates, "
            f"{q} quarantined ({time.perf_counter() - t0:.1f}s)")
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
