"""The modelling_annealing template's inference as a bench method (methods.py's interface, plus a wall-clock budget
and a seed):

    run(events, apply_to=None, budget_s=60.0, seed=0, log=None, curve=None) -> list[materialization]

As ``methods.modelling2`` drives modelling2 (the events folded in chunks into the store; after each chunk, when a
family is due, the key search, the candidates drafted and validated), with the key search's ``infer`` replaced by
infer's pass followed by the annealing walk (ergostat/numbers/projinfer_annealing/anneal.py): a short walk at each
due chunk (new data reheats it), then the rest of the budget walking on the whole sample, and the best structure
drafted, validated and folded over ``apply_to`` as ``methods.modelling2`` does. ``curve(seconds, evaluations,
best_energy)`` is called at each new best (energy: bits an event of the sample, fewer is better), the anytime curve;
``log`` gets the lines a run says.

    uv run python bench.py run --only single-101 --conditions names --splits all --method methods_annealing:run
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

import methods as base

REPO = Path(__file__).resolve().parents[3]
RESERVE = 0.25            # the share of the budget kept for drafting, validating and folding at the end


def run(events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 60.0, seed: int = 0, log=None,
        curve=None, chunk: int = 5000, fitness: float = 0.95, per_chunk_s: float | None = None) -> list[dict]:
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.numbers.projinfer import store as st
    from ergostat.numbers.projinfer_annealing import anneal as an
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    t0 = time.perf_counter()
    walking = budget_s * (1 - RESERVE)
    chunks = max(1, -(-len(events) // chunk))
    per_chunk_s = per_chunk_s if per_chunk_s is not None else walking / (2 * chunks)
    state: dict = {}
    points = []

    def seen(secs, evals, e):
        points.append((round(time.perf_counter() - t0, 3), evals, e))
        if curve:
            curve(time.perf_counter() - t0, evals, e)

    with tempfile.TemporaryDirectory(prefix="projbench-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")
        db = out / "infer.db"
        searches = 0
        for i in range(0, len(events), chunk):
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if due:
                if state:
                    an.heat(state, an.REHEAT)
                left = max(0.0, walking - (time.perf_counter() - t0))
                m2.search(None, db, infer_=an.searcher(state, steps=10 ** 9, seconds=min(per_chunk_s, left), seed=seed,
                                                       curve=seen, log=say, started=t0))
                searches += 1
        # the rest of the budget: walking on the whole sample, reheated each time it comes to rest (re-annealing from
        # the structure it rested in; the best kept throughout)
        while searches and walking - (time.perf_counter() - t0) > 2.0:
            if state.get("T", 0) <= an.T_MIN:
                an.heat(state, an.REHEAT)
            m2.search(None, db, infer_=an.searcher(state, steps=10 ** 9, seconds=walking - (time.perf_counter() - t0),
                                                   seed=seed, curve=seen, log=say, started=t0))
        if searches:
            m2.draft_candidates(p, db)
            m2.validate_all(p, fitness, most=1000, path=db)
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
        say(f"annealing: {len(events)} events, {searches} key searches, {state.get('steps', 0)} steps "
            f"({state.get('accepted', 0)} accepted), {state.get('evals', 0)} evaluations, best "
            f"{state.get('best_energy')} vs seed {state.get('seed_energy')} bits an event, T {state.get('T', 0):.4f}, "
            f"{len(cands)} candidates ({time.perf_counter() - t0:.1f}s)")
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
            left_: set = set()
            for it in base._items(wb, kind, base._of(train_fam, fams)):
                left_ |= {m["from"] for m in it.moves if m.get("from")}
            f = fin.finish_of(spec, x["name"], left_)
            materializations.append({"name": x["name"], "members": members, "finished": [] if f["lives_on"] else f["finished"],
                                "key": x.get("key"), "attributes": x.get("fields"), "states": list(kind.states)})
        run.curve = points                            # (the last run's anytime curve, for a caller without a callback)
        return materializations
