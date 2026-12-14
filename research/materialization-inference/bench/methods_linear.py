"""The online linear classifiers as bench methods (modelling_perceptron, modelling_passive_aggressive): modelling2 as
``methods.modelling2`` runs it (the events folded in chunks into the store; after each chunk, when a family is due, the
key search and the candidates drafted), its validator steered by the classifier (ergostat/library/run/
modelling_linear.py: the most doubtful candidates checked first, the sure rejections spared once it is trusted, every
verdict learned from). The validated candidates are compiled and fold ``apply_to`` exactly as ``methods.modelling2``.

    run(events, apply_to=None, budget_s=120.0, seed=0, log=None, curve=None, kind="perceptron", ...)

Under a wall-clock ``budget_s``: no new chunk is folded, nor candidate checked, once it is spent (what is validated
then is the answer). ``curve(seconds, evaluations, best)`` is called after every expensive check (and once at the
start and the end): ``evaluations`` the validator's checks so far, ``best`` the method's own objective so far, never
the answer key: the share of the folded events taken by a validated candidate. Needs ergostat importable (``uv run``).
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

import methods as base

REPO = base.REPO


def run(events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 120.0, seed: int = 0, log=None,
        curve=None, kind: str = "perceptron", chunk: int = 5000, fitness: float = 0.95, explore: float = 0.2,
        goal: float = 0.15, doubt: float = 0.5, C: float = 0.1) -> list[dict]:
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.library.run import modelling_linear as ml
    from ergostat.numbers import linear as lin
    from ergostat.numbers.projinfer import store as st
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.store import Project

    say = log or (lambda *a: None)
    point = curve or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    t0 = time.perf_counter()
    state = {"checks": 0, "taken": set(), "read": 0, "best": 0.0}

    def on_check(x, verdict):
        state["checks"] += 1
        if verdict == "validated":
            state["taken"] |= set(x.get("target") or ())
        state["best"] = max(state["best"], len(state["taken"]) / max(1, state["read"]))
        point(round(time.perf_counter() - t0, 3), state["checks"], round(state["best"], 6))

    with tempfile.TemporaryDirectory(prefix="projbench-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")      # (its record in the temporary folder, never ~/.ergostat)
        db = out / "infer.db"
        point(0.0, 0, 0.0)
        searches = 0
        for i in range(0, len(events), chunk):
            if time.perf_counter() - t0 > budget_s:
                say(f"{kind}: budget spent after {i} events")
                break
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            state["read"] = i + len(part)
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if due:
                m2.search(None, db)
                m2.draft_candidates(p, db)
                while time.perf_counter() - t0 <= budget_s:
                    got = ml.validate_all(p, fitness, most=25, path=db, kind=kind, seed=seed, explore=explore,
                                          goal=goal, doubt=doubt, C=C, on_check=on_check)
                    if not got["checked"] and not got["spared"]:
                        break
                ml.learn_all(p, kind, seed, epochs=3, goal=goal, C=C, path=db)
                searches += 1
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
            m = lin.Model.load(st.meta(c, ml.META), kind)
        secs = time.perf_counter() - t0
        point(round(secs, 3), state["checks"], round(state["best"], 6))
        say(f"{kind}: {state['read']} events, {searches} key searches, {len(cands)} candidates, {m.checks} checks "
            f"({m.mistakes} mistakes), {m.spared} spared, error {m.error():.2f} on {len(m.buffer)} verdicts ({secs:.1f}s)")
        ok = [x for x in cands.values() if x["state"] in ("validated", "written") and x.get("yaml")]
        spec, names = base._compile(out, ok, mdl)
        say(f"{kind}: {len(names)} of {len(ok)} validated candidates compile together")
        by_fam = base._families(apply_to)
        train_fam = by_fam if apply_to is events else base._families(events)
        materializations = []
        for x in ok:
            if x["name"] not in names:
                continue
            kd = spec.items[x["name"]]
            fams = [tuple(f) for f in x.get("families") or []]
            members = base._fold(wb, kd, base._of(by_fam, fams))
            left: set = set()
            for it in base._items(wb, kd, base._of(train_fam, fams)):
                left |= {mv["from"] for mv in it.moves if mv.get("from")}
            f = fin.finish_of(spec, x["name"], left)
            materializations.append({"name": x["name"], "members": members, "finished": [] if f["lives_on"] else f["finished"],
                                "key": x.get("key"), "attributes": x.get("fields"), "states": list(kd.states)})
        return materializations
