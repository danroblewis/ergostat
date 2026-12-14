"""The modelling_evolution_strategies template as a bench method (docs/MODELLING_EVOLUTION_STRATEGIES.md):
modelling2's pipeline (methods.modelling2) with the key search's structure chosen by evolution strategies over its
continuous relaxation (ergostat/numbers/projinfer_relax), under a wall-clock budget.

    run(events, apply_to=None, budget_s=60.0, seed=0, log=None, curve=None, chunk=5000) -> [materialization]

``curve(seconds, evaluations, best_bits)`` is told every structure scored (the anytime curve; ``best_bits`` is the best
loss so far of the search it was scored in: the sample grows from search to search, so a new search starts a new
best). With no ``curve``, the points are said through ``log`` every second or so. The budget is shared by the key
searches: each gets what is left divided by the chunks left, at least a second; the steps after the budget (drafting,
validating, folding ``apply_to``) are not counted against it. Needs ergostat importable (``uv run``)."""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def run_relax(events: list[dict], apply_to, method, key: str, cfg: dict, budget_s: float, log=None, curve=None,
              chunk: int = 5000, fitness: float = 0.95, label: str = "relax") -> list[dict]:
    for d in (str(REPO), str(HERE)):
        if d not in sys.path:
            sys.path.insert(0, d)
    import methods as base
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.library.run import relax as rl
    from ergostat.numbers.projinfer import store as st
    from ergostat.numbers.projinfer_relax import search as rs
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    t0 = time.perf_counter()
    last = [0.0]

    def point(pt):
        if curve is not None:
            curve(*pt)
        elif pt[0] - last[0] >= 1.0:
            last[0] = pt[0]
            say(f"{label}: curve {pt[0]:.1f}s {pt[1]} evaluations best {pt[2]} bits")

    cv = rs.Curve(point, t0)
    with tempfile.TemporaryDirectory(prefix="projbench-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")
        db = out / "infer.db"
        n_chunks = max(1, -(-len(events) // chunk))
        searches = 0
        for k, i in enumerate(range(0, len(events), chunk)):
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if due:
                left = budget_s - (time.perf_counter() - t0)
                share = max(1.0, left / max(1, n_chunks - k))
                cv.best = None
                got = rl.search(None, method, key, {**cfg, "budget": share}, fresh=True, path=db, curve=cv,
                                loop=True)
                m2.draft_candidates(p, db)
                m2.validate_all(p, fitness, most=1000, path=db)
                searches += 1
                r = got["relax"]
                say(f"{label}: search {searches}: {r['evaluations']} structures in {r['seconds']:.1f}s, own "
                    f"{r['own_bits']:.0f} bits, written {r['bits']:.0f}, {len(r['changed'])} choices changed")
        # the budget left: the method's steps on the last sample (improve), its structure written when it changed
        while budget_s - (time.perf_counter() - t0) > 1.0 and searches:
            cv.best = None
            left = budget_s - (time.perf_counter() - t0)
            got = rl.improve(None, method, key, {**cfg, "budget": left}, path=db, curve=cv, loop=True)
            if got is None:
                break
            if got["rewritten"]:
                m2.draft_candidates(p, db)
                m2.validate_all(p, fitness, most=1000, path=db)
            say(f"{label}: improve: {got['evaluations']} structures, written {got['bits']:.0f} bits"
                f"{' (rewritten)' if got['rewritten'] else ''}")
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
        say(f"{label}: {len(events)} events, {searches} key searches, {len(cands)} candidates, {cv.n} structures "
            f"scored ({time.perf_counter() - t0:.1f}s)")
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
        return materializations


def run(events: list[dict], apply_to=None, budget_s: float = 60.0, seed: int = 0, log=None, curve=None,
        chunk: int = 5000, **cfg) -> list[dict]:
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from ergostat.numbers.projinfer_relax import es
    return run_relax(events, apply_to, es, "relax:es", {**es.defaults(), **cfg, "seed": seed}, budget_s, log, curve,
                     chunk, label="es")
