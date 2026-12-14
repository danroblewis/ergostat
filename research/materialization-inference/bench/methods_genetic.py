"""The ``modelling_genetic`` method: ergostat's projinfer inference as the modelling_genetic template runs it
(ergostat/library/run/modelling_genetic.py, docs/MODELLING_GENETIC.md): the events folded in chunks into the store's
counters and bounded sample; after each chunk, when a family is due, modelling2's key search, its drafts given more
options (the joined wholes of split groups, other passing keys), made candidates, and generations of structures bred;
then generations bred until the budget is spent or the champion settles. The validated candidates are compiled and
folded over ``apply_to`` as ``methods.modelling2`` does, and the output is the same.

    run(events, apply_to=None, budget_s=60.0, seed=0, log=None, curve=None, chunk=5000, fitness=0.95)

``curve(row)`` (or, without it, ``log``) is given a row each generation: ``{"seconds", "evaluations", "best",
"generation", "diversity", "rate"}``, ``best`` the champion's bits saved on held-out events so far (higher is better).
``bench.py --method methods_genetic:run`` runs it at the default budget."""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

import methods as base

REPO = base.REPO


def run(events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 60.0, seed: int = 0, log=None,
        curve=None, chunk: int = 5000, fitness: float = 0.95, population: int = 16, settle: int = 3,
        evals: int = 12) -> list[dict]:
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from ergostat import model as mdl
    from ergostat.library.run import modelling_genetic as mg
    from ergostat.numbers.projinfer import store as st
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    t0 = time.perf_counter()
    best = [None]

    def row(g):
        r = {"seconds": round(time.perf_counter() - t0, 3), "evaluations": g.get("evaluations", 0),
             "best": g.get("best") if best[0] is None or (g.get("best") or 0) >= best[0] else best[0],
             "generation": g.get("generation"), "diversity": g.get("diversity"), "rate": round(g.get("rate", 0), 4)}
        best[0] = r["best"]
        (curve or (lambda r: say(f"curve {r}")))(r)

    def left() -> float:
        return budget_s - (time.perf_counter() - t0)

    with tempfile.TemporaryDirectory(prefix="projbench-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")      # (its record in the temporary folder, never ~/.ergostat)
        db = out / "infer.db"
        kw = dict(population=population, seed=seed, settle=settle, evals=evals, tune_inline=True, curve=row)
        searches = 0
        n_chunks = max(1, -(-len(events) // chunk))
        for i in range(0, len(events), chunk):
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if due and left() > 0:
                mg.search_all(p, db, quiet=True)
                searches += 1
                share = max(1.0, left() * 0.5 / max(1, n_chunks - i // chunk))
                mg.evolve_all(p, fitness, db, generations=40, seconds=share, **kw)
        while left() > 0:                                # the rest of the budget: generations until it settles
            got = mg.evolve_all(p, fitness, db, generations=40, seconds=max(0.5, left()), **kw)
            if got.get("settled") or not got.get("generations"):
                break
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
            g = st.meta(c, mg.GA, {}) or {}
        if not any(x["state"] == "validated" for x in cands.values()) and g.get("champion"):
            # (the budget spent before it settled: the champion as it stands)
            with st.opened(p, db) as c:
                table = st.meta(c, mg.TABLE, {})
            mg.apply(p, g["champion"], mg.space_of(cands), table, cands, fitness)
        say(f"modelling_genetic: {len(events)} events, {searches} key searches, {len(cands)} candidates, "
            f"generation {g.get('generation')}, {g.get('evaluations')} evaluations, best {g.get('best')} "
            f"({time.perf_counter() - t0:.1f}s)")
        ok = [x for x in cands.values() if x["state"] in ("validated", "written") and x.get("yaml")]
        spec, names = base._compile(out, ok, mdl)
        say(f"modelling_genetic: {len(names)} of {len(ok)} validated candidates compile together")
        by_fam = base._families(apply_to)
        train_fam = by_fam if apply_to is events else base._families(events)
        materializations = []
        for x in ok:
            if x["name"] not in names:
                continue
            kind = spec.items[x["name"]]
            fams = [tuple(f) for f in x.get("families") or []]
            members = base._fold(wb, kind, base._of(by_fam, fams))
            gone: set = set()
            for it in base._items(wb, kind, base._of(train_fam, fams)):
                gone |= {m["from"] for m in it.moves if m.get("from")}
            f = fin.finish_of(spec, x["name"], gone)
            materializations.append({"name": x["name"], "members": members, "finished": [] if f["lives_on"] else f["finished"],
                                "key": x.get("key"), "attributes": x.get("fields"), "states": list(kind.states)})
        return materializations
