"""The ensemble methods' shared run (methods_adaboost.py, methods_random_forest.py): modelling2 as methods.modelling2
drives it (the events folded in chunks into the store's counters and bounded sample; after each chunk, when a family is
due, the key search, the candidates drafted and validated), with the key search voted on by an ensemble of weak rules
(ergostat/numbers/ensemble.py, through ergostat/library/run/ensembles.py: the steps the templates run), its teacher
(ergostat's own object-ness evidence) spent where the ensemble is unsure, and the ensemble fitted between searches.

Under a wall-clock budget (``budget_s``): the record is always folded and searched once whole; while time is left
after that, the teacher labels, the ensemble fits, and each family whose key it would now choose otherwise is searched
again. ``curve(seconds, evaluations, best)`` is called after each step: evaluations are the teacher's (the expensive
check), best the highest so far of the validated candidates' summed confidence (the expected number of real kinds of
object they are, by ergostat's own score: no answer key). Deterministic given ``seed``.
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def run(method: str, events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 120.0, seed: int = 0,
        log=None, curve=None, chunk: int = 5000, fitness: float = 0.95, margin: float = 0.3, teach: int = 6,
        knobs: dict | None = None) -> list[dict]:
    for d in (str(REPO), str(HERE)):
        if d not in sys.path:
            sys.path.insert(0, d)
    import methods as mt
    from ergostat import model as mdl
    from ergostat.library.run import ensembles as ens
    from ergostat.library.run import modelling2 as m2
    from ergostat.numbers.projinfer import store as st
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    knobs = knobs or {}
    t0 = time.perf_counter()
    evals = 0
    best = 0.0

    def point(db):
        nonlocal best
        with st.opened(None, db) as c:
            cands = st.meta(c, "candidates", {}) or {}
        got = sum(float(x.get("confidence") or 0.0) for x in cands.values() if x.get("state") in ("validated", "written"))
        best = max(best, got)
        if curve is not None:
            curve(round(time.perf_counter() - t0, 3), evals, round(best, 4))

    with tempfile.TemporaryDirectory(prefix=f"projbench-{method}-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")
        db = out / "infer.db"
        searches = swapped = 0

        def searched():
            nonlocal evals, searches, swapped
            got = ens.search(None, method, margin, teach, seed, path=db)
            evals += got["taught"]
            swapped += got["swapped"]
            m2.draft_candidates(p, db)
            m2.validate_all(p, fitness, most=1000, path=db)
            searches += 1

        def learned() -> list:
            nonlocal evals
            if time.perf_counter() - t0 < budget_s:
                evals += ens.teach_some(None, method, margin, teach, seed, path=db)["taught"]
            return ens.fit_step(None, method, knobs, margin, seed, path=db)["due"]

        for i in range(0, len(events), chunk):
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if due:
                searched()
                learned()
                point(db)
        while time.perf_counter() - t0 < budget_s:          # anytime: teach, fit, search again what it would change
            due = learned()
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if not due:
                if not ens.teach_some(None, method, margin, 0, seed, path=db)["left"]:
                    break
                continue
            searched()
            point(db)
        point(db)
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
            model = st.meta(c, f"ens.{method}", {}) or {}
        size = len(model.get("stumps") or model.get("trees") or [])
        say(f"{method}: {len(events)} events, {searches} key searches, {evals} taught, {swapped} keys changed, "
            f"{size} in the ensemble ({model.get('state')}), {len(cands)} candidates ({time.perf_counter() - t0:.1f}s)")
        ok = [x for x in cands.values() if x["state"] in ("validated", "written") and x.get("yaml")]
        return project_out(mt, mdl, out, ok, events, apply_to, say, method)


def project_out(mt, mdl, out: Path, ok: list, events: list, apply_to: list, say, method: str) -> list[dict]:
    """The validated candidates compiled as one model and every event of ``apply_to`` folded by them, as
    methods.modelling2 does."""
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    spec, names = mt._compile(out, ok, mdl)
    say(f"{method}: {len(names)} of {len(ok)} validated candidates compile together")
    by_fam = mt._families(apply_to)
    train_fam = by_fam if apply_to is events else mt._families(events)
    materializations = []
    for x in ok:
        if x["name"] not in names:
            continue
        kind = spec.items[x["name"]]
        fams = [tuple(f) for f in x.get("families") or []]
        members = mt._fold(wb, kind, mt._of(by_fam, fams))
        left: set = set()
        for it in mt._items(wb, kind, mt._of(train_fam, fams)):
            left |= {m["from"] for m in it.moves if m.get("from")}
        f = fin.finish_of(spec, x["name"], left)
        materializations.append({"name": x["name"], "members": members, "finished": [] if f["lives_on"] else f["finished"],
                            "key": x.get("key"), "attributes": x.get("fields"), "states": list(kind.states)})
    return materializations
