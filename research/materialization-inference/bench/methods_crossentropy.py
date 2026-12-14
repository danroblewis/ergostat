"""The modelling_crossentropy template's inference as a bench method (docs/MODELLING_CROSSENTROPY.md):

    run(events, apply_to=None, budget_s=60.0, seed=0, log=None, curve=None) -> list[materialization]

As ``methods.modelling2``: the events folded in chunks into the store's counters and bounded sample; after each chunk,
when a family is due, the key search with the cross-entropy method over its open choices (the distribution re-opened:
new data), the candidates drafted and validated. Then, while the wall-clock ``budget_s`` lasts, more generations on
the whole sample (the template's ``improve``), the candidates drafted and validated again whenever the structure
written changes. The output is ``methods.modelling2``'s (the validated candidates compiled as one model and every event
of ``apply_to`` folded by them).

``curve(seconds, evaluations, best_bits)`` is called after each generation (seconds since the start, structures
scored so far, the best structure's bits on the sample as it then was): the anytime curve. ``seed`` seeds the
distribution's draws; the same seed and events give the same result.

    uv run python bench.py run --method methods_crossentropy:run --only single,composite2 --conditions names
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

import methods as m

GENERATIONS = 4            # generations a step runs at most (each key search, each improvement)


def run(events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 60.0, seed: int = 0, log=None,
        curve=None, chunk: int = 5000, fitness: float = 0.95, cfg: dict | None = None) -> list[dict]:
    if str(m.REPO) not in sys.path:
        sys.path.insert(0, str(m.REPO))
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.library.run import modelling_crossentropy as mx
    from ergostat.numbers.projinfer import store as st
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    cfg = {"seed": seed, "generations": GENERATIONS, **(cfg or {})}
    t0 = time.perf_counter()
    evals = [0]

    def tick(s, n, b):
        if curve is not None:
            curve(time.perf_counter() - t0, evals[0] + n, b)

    with tempfile.TemporaryDirectory(prefix="projbench-cem-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")
        db = out / "infer.db"
        searches = 0

        def step(reopen: bool, force: bool) -> dict:
            left = max(0.0, budget_s - (time.perf_counter() - t0))
            got = mx.search(None, {**cfg, "budget": left}, reopen, path=db, curve=tick, force=force)
            c = got["cem"]
            evals[0] = c.get("evals", evals[0])
            m2.draft_candidates(p, db)
            m2.validate_all(p, fitness, most=1000, path=db)
            return c

        last = None
        for i in range(0, len(events), chunk):
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if due:
                last = step(True, False)
                searches += 1
        while last is not None and time.perf_counter() - t0 < budget_s and not last.get("settled"):
            before = last.get("changed")
            last = step(False, False)
            if last.get("ran", 0) == 0:
                break
            if last.get("changed") == before and last.get("settled"):
                break
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
            state = st.meta(c, "cem", {}) or {}
        say(f"crossentropy: {len(events)} events, {searches} key searches, {state.get('gen', 0)} generations, "
            f"{state.get('evals', 0)} structures scored, best {state.get('best_bits')} bits against the inference's "
            f"own {state.get('default_bits')}, {len(state.get('changed') or [])} choices changed, entropy "
            f"{state.get('entropy')}, {len(cands)} candidates ({time.perf_counter() - t0:.1f}s)")
        ok = [x for x in cands.values() if x["state"] in ("validated", "written") and x.get("yaml")]
        spec, names = m._compile(out, ok, mdl)
        say(f"crossentropy: {len(names)} of {len(ok)} validated candidates compile together")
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
