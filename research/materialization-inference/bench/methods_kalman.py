"""The benchmark's method for modelling_kalman (docs/MODELLING_KALMAN.md): modelling2's inference (methods.modelling2),
each candidate decided by the Kalman estimator (ergostat/library/run/modelling_kalman.py) instead of modelling2's
one-shot validator.

    run(events, apply_to=None, budget_s=60.0, seed=0, log=None, curve=None, chunk=5000, **settings)

The events are folded in chunks into the store's counters and bounded sample, as the template folds the record; after
each chunk, when a family is due, the key search and the candidates drafted; then, every chunk, the estimator: each
folded candidate's filter updated on its batch of newly sampled events, decided once its uncertainty is under the goal.
At the end of the events (or of ``budget_s`` of wall clock, whichever is first) the candidates still unsettled are
decided on their estimate as it is (``settle``: the record will bring no more evidence; the template instead waits for
more). The output is methods.modelling2's.

The anytime curve: after each chunk, ``curve({"seconds", "evaluations", "best"})`` (and a JSON line to the file
``$PROJBENCH_CURVE`` when that is set), ``best`` the score so far: the bits the validated candidates save on their
sampled events (each one's estimated bits an event saved, times its events), ``evaluations`` the filter's batch
updates so far. Nothing is random: ``seed`` is accepted for the common signature and recorded on the curve.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def _score(cands: dict) -> float:
    s = 0.0
    for x in cands.values():
        if x.get("state") in ("validated", "written"):
            est = (x.get("kalman") or {}).get("estimate") or {}
            s += max(0.0, float(est.get("saved") or 0.0)) * int(x.get("events") or 0)
    return round(s, 3)


def run(events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 60.0, seed: int = 0, log=None,
        curve=None, chunk: int = 5000, settle: bool = True, **settings) -> list[dict]:
    for p_ in (str(REPO), str(HERE)):
        if p_ not in sys.path:
            sys.path.insert(0, p_)
    import methods as base
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.library.run import modelling_kalman as mk
    from ergostat.numbers import projinfer_kalman as kf
    from ergostat.numbers.projinfer import store as st
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.store import Project

    cfg = {**mk.DEFAULTS, **{k.replace("-", "_"): v for k, v in settings.items()}}
    say = log or (lambda *a: None)
    sink = os.environ.get("PROJBENCH_CURVE")
    apply_to = events if apply_to is None else apply_to
    t0 = time.perf_counter()
    evals = 0
    best = 0.0

    def point(db, p):
        nonlocal best
        with st.opened(p, db) as c:
            best = max(best, _score(st.meta(c, "candidates", {})))
        pt = {"method": "kalman", "seed": seed, "seconds": round(time.perf_counter() - t0, 3), "evaluations": evals,
              "best": best}
        if curve:
            curve(pt)
        if sink:
            with open(sink, "a") as fh:
                fh.write(json.dumps(pt) + "\n")

    with tempfile.TemporaryDirectory(prefix="projbench-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")      # (its record in the temporary folder, never ~/.ergostat)
        db = out / "infer.db"
        searches = 0
        for i in range(0, len(events), chunk):
            if time.perf_counter() - t0 > budget_s:
                say(f"kalman: budget spent after {i} events")
                break
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if due:
                m2.search(None, db)
                m2.draft_candidates(p, db)
                searches += 1
            got = mk.estimate_all(p, cfg, most=1000, path=db)
            evals += got["evaluations"]
            point(db, p)
        if settle:                                      # the end of the record: unsettled ones decided as they stand
            with st.opened(p, db) as c:
                cands = st.meta(c, "candidates", {})
                filters = st.meta(c, "kalman", {})
            for x in cands.values():
                f = filters.get(x["id"])
                if x["state"] == "folded" and f is not None and f.get("n"):
                    ok, why = kf.passes(f, cfg["fitness"])
                    x["state"], x["why"] = ("validated", None) if ok else ("rejected", why)
            with st.opened(p, db) as c:
                st.set_meta(c, "candidates", cands)
            point(db, p)
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
        say(f"kalman: {len(events)} events, {searches} key searches, {evals} filter updates, {len(cands)} candidates "
            f"({time.perf_counter() - t0:.1f}s)")
        ok = [x for x in cands.values() if x["state"] in ("validated", "written") and x.get("yaml")]
        spec, names = base._compile(out, ok, mdl)
        say(f"kalman: {len(names)} of {len(ok)} validated candidates compile together")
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
