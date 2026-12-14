"""modelling_least_squares as a benchmark method (ergostat/library/run/modelling_least_squares.py, numbers/leastsq.py):

    uv run python bench.py run --method methods_least_squares:run --only single,composite2 --conditions names

``run(events, apply_to=None, budget_s=60.0, seed=1, log=None, curve=None)``: as ``methods.modelling2``, the events
folded into projinfer's store in chunks and, after each chunk whose families are due, the key search, the candidates
drafted and validated, but by this template's validator: the folded candidates likeliest first by the cheap
least-squares model of the validator's verdict, its prediction of each verdict judged before the verdict is folded into
the normal equations' sums, the check spared where it is sure and on target, the degree raised while it is not. Stops
folding when ``budget_s`` seconds have passed (what was validated by then is the answer). ``curve`` (when given) is
called after each validation pass and at the end with ``{"seconds", "evaluations", "best", "validated", "spared",
"degree", "error"}``: ``evaluations`` the expensive checks spent so far, ``best`` the held-out bits the validated
candidates save over leaving their events unexplained (higher is better: the validator's own measure, no answer key).
Stage 2 (``dynamics``): at the end each validated candidate of two states or more has its stocks and flows fitted
(``fit_dynamics``) and its held-out skill logged (the end point's ``dynamics_skill``, their median). The materializations
are folded over ``apply_to`` as ``methods.modelling2`` does. Needs ergostat importable (``uv run``).

``DYNAMICS`` (after a run, with ``dynamics``): stage 2 as dynamics the bench scores (``dynscore.py``, on ``dyngen``'s
datasets): the validated candidates folded over every event the method was given (train and apply_to), each one's states
as stocks and transitions as flows, laws fitted by ``lsqdynamics`` on the training events (``dynbase.layered``); no
loops."""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DYNAMICS = None


def run(events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 60.0, seed: int = 1, log=None,
        curve=None, chunk: int = 5000, fitness: float = 0.95, ridge: float = 1.0, target: float = 0.1,
        screen: float = 0.15, audit: float = 0.2, dynamics: bool = True) -> list[dict]:
    for d in (str(REPO), str(HERE)):
        if d not in sys.path:
            sys.path.insert(0, d)
    import methods as base
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.library.run import modelling_least_squares as mls
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.numbers.projinfer import store as st
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    t0 = time.perf_counter()
    evals = spared = 0

    def point(cands: dict, s, extra=None):
        if curve is None:
            return
        ok = [x for x in cands.values() if x["state"] in ("validated", "written")]
        saved = sum(float((x.get("score") or {}).get("saved") or 0.0) * float((x.get("score") or {}).get("events") or 0)
                    for x in ok)
        curve({"seconds": round(time.perf_counter() - t0, 3), "evaluations": evals, "best": round(saved, 1),
               "validated": len(ok), "spared": spared, "degree": s.degree, "error": s.error(), **(extra or {})})

    with tempfile.TemporaryDirectory(prefix="projbench-lsq-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")
        db = out / "infer.db"
        searches = 0
        for i in range(0, len(events), chunk):
            if time.perf_counter() - t0 > budget_s:
                say(f"least_squares: budget of {budget_s}s spent after {i} events")
                break
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if due:
                m2.search(None, db)
                m2.draft_candidates(p, db)
                got = mls.validate_all(p, fitness, 1000, db, ridge, target, screen, audit, seed)
                evals += got["checked"]
                spared += got["spared"]
                searches += 1
                with st.opened(p, db) as c:
                    s = mls._lsq().Screen(st.meta(c, mls.MODEL))
                    if s.escalate(target) == "raised":
                        s.solve(ridge)
                    st.set_meta(c, mls.MODEL, s.state())
                    cands = st.meta(c, "candidates", {})
                point(cands, s)
        dyn = mls.fit_dynamics(p, db, most=1000) if dynamics else {"skill": None}
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
            s = mls._lsq().Screen(st.meta(c, mls.MODEL))
        for x in sorted(cands.values(), key=lambda x: x["name"]):
            d = x.get("dynamics") if x["state"] in mls.LIVE else None
            if d:
                h = d["held_out"]
                say(f"least_squares dynamics {x['name']}: {len(d['states'])} stocks, {len(d['flows'])} flows, order "
                    f"{d['order']}, bin {d['bin_s']}s; held out {h['bins']} bins: skill {h['skill']} (one step "
                    f"{h['one_step_skill']}), nrmse {h['nrmse']} vs persistence {h['persistence_nrmse']}")
        point(cands, s, {"end": True, "dynamics_skill": dyn["skill"]})
        say(f"least_squares: {len(events)} events, {searches} key searches, {len(cands)} candidates, {evals} checked, "
            f"{spared} spared, degree {s.degree}, error {s.error()} ({time.perf_counter() - t0:.1f}s)")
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
        if dynamics:
            import dynbase
            global DYNAMICS
            seen = events if apply_to is events else events + [e for e in apply_to if e["id"] not in
                                                                 {x["id"] for x in events}]
            whole = base._families(seen)
            full = [{"name": x["name"], "members": base._fold(wb, spec.items[x["name"]],
                                                              base._of(whole, [tuple(f) for f in x.get("families") or []]))}
                    for x in ok if x["name"] in names]
            DYNAMICS = dynbase.layered(full, seen, cut=max(float(e["time"]) for e in events) if events else None)
        return materializations


METHODS = {"least_squares": run}
