"""The prototype templates as bench methods (``methods_knn:run``, ``methods_lvq:run``, ``methods_nearest_centroid:run``):
modelling2's pipeline as ``methods.modelling2`` runs it, with the key search's first stage the template's learner
(ergostat/numbers/prototypes.py) and, after each validation, the validated candidates teaching it and its own steps
run (ergostat/library/run/prototyped.py). Needs ergostat importable (``uv run``).

    run(events, apply_to=None, budget_s=60.0, seed=0, log=None, curve=None, chunk=5000, fitness=0.95, **settings)

Anytime: the events are folded chunk by chunk until ``budget_s`` is spent (the rest are not learned from), each chunk
an evaluation (a search when a family is due, the candidates validated, the learner taught and stepped); ``curve`` (or
``log``) is given ``{"seconds", "evaluations", "score", "best"}`` after each, the score ergostat's own (no answer key):
the share of the sampled events the validated candidates take. Output: ``methods.modelling2``'s."""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
STEPS = {"modelling_knn": ["condense"], "modelling_lvq": ["train", "grow"],
         "modelling_nearest_centroid": ["quarantine"]}


def run_template(name: str, events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 60.0,
                 seed: int = 0, log=None, curve=None, chunk: int = 5000, fitness: float = 0.95, **settings) -> list[dict]:
    for d in (str(REPO), str(HERE)):
        if d not in sys.path:
            sys.path.insert(0, d)
    import methods as m
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.library.run import prototyped as pt
    from ergostat.numbers.projinfer import store as st
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    cfg = {"seed": seed, **{k.replace("_", "-"): float(v) for k, v in settings.items()}}
    with tempfile.TemporaryDirectory(prefix="projbench-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")      # (its record in the temporary folder, never ~/.ergostat)
        db = out / "infer.db"
        t0 = time.perf_counter()
        searches = evals = 0
        best = 0.0
        for i in range(0, len(events), chunk):
            if time.perf_counter() - t0 > budget_s:
                say(f"{name}: budget spent after {i} of {len(events)} events")
                break
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if due:
                pt.search(None, name, db, cfg)
                m2.draft_candidates(p, db)
                m2.validate_all(p, fitness, most=1000, path=db)
                pt.teach(None, db)
                searches += 1
            pt.learn(None, name, db, cfg=cfg)
            for what in STEPS[name]:
                pt.act(None, name, what, db, cfg=cfg)
            evals += 1
            with st.opened(p, db) as c:
                cands = st.meta(c, "candidates", {})
                n = c.execute("select count(*) from sample").fetchone()[0]
            took = {e for x in cands.values() if x["state"] in ("validated", "written") for e in x.get("target") or []}
            score = round(len(took) / max(1, n), 4)
            best = max(best, score)
            got = {"seconds": round(time.perf_counter() - t0, 2), "evaluations": evals, "score": score, "best": best}
            (curve or (lambda g: say(f"{name} curve: {g}")))(got)
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
        say(f"{name}: {len(events)} events, {searches} key searches, {len(cands)} candidates "
            f"({time.perf_counter() - t0:.1f}s)")
        ok = [x for x in cands.values() if x["state"] in ("validated", "written") and x.get("yaml")]
        spec, names = m._compile(out, ok, mdl)
        say(f"{name}: {len(names)} of {len(ok)} validated candidates compile together")
        by_fam = m._families(apply_to)
        train_fam = by_fam if apply_to is events else m._families(events)
        materializations = []
        for x in ok:
            if x["name"] not in names:
                continue
            kind = spec.items[x["name"]]
            fams = [tuple(f) for f in x.get("families") or []]
            members = m._fold(wb, kind, m._of(by_fam, fams))
            left: set = set()
            for it in m._items(wb, kind, m._of(train_fam, fams)):
                left |= {mv["from"] for mv in it.moves if mv.get("from")}
            f = fin.finish_of(spec, x["name"], left)
            materializations.append({"name": x["name"], "members": members, "finished": [] if f["lives_on"] else f["finished"],
                                "key": x.get("key"), "attributes": x.get("fields"), "states": list(kind.states)})
        return materializations
