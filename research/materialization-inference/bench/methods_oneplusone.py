"""The (1+1) evolution strategy with Rechenberg's 1/5 success rule (the modelling_oneplusone template's engine,
ergostat/numbers/projinfer_oneplusone) as a benchmark method:

    uv run python bench.py run --method methods_oneplusone:run --only single,composite2 --conditions names --splits all

``run(events, apply_to=None, budget_s=30.0, seed=0, log=None, curve=None)``: the events folded into projinfer's store
in chunks (as modelling2's method does), projinfer's search run once over the sample to seed the parent, then
generations until ``budget_s`` seconds have passed since the start (the seed's time counted): one child a generation,
kept when its bits and its blunt share are no worse, the step-size controller stepping ln sigma after each. ``curve``
(when given) is called with ``{"seconds", "evaluations", "best", "blunt", "sigma", "generation"}`` at the start and
after every generation whose parent changed (and at the end): the anytime curve, the best (the parent's) bits on the
evaluation set so far. The materializations are the parent's kinds folded over ``apply_to`` (methods.modelling2's format).
Needs ergostat importable (``uv run``)."""

from __future__ import annotations

import math
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def run(events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 30.0, seed: int = 0, log=None,
        curve=None, chunk: int = 5000) -> list[dict]:
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.numbers.projinfer import store as st
    from ergostat.numbers.projinfer_oneplusone import emit as em
    from ergostat.numbers.projinfer_oneplusone import evolve as ev
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="projbench-1p1-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")
        db = out / "infer.db"
        for i in range(0, len(events), chunk):
            st.fold(p, events=[{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])], path=db)
        got = m2.search(None, db)
        with st.opened(p, db) as c:
            drafts = st.meta(c, "drafts", {})
    s = ev.fresh(seed)
    added = ev.seed(s, drafts, got["result"])
    ctx = ev.Ctx(events, s["readings"], lives=s.get("lives"))
    ctx.once = ev.once_fams(ctx, s["parent"]["kinds"])
    scorer = ev.Scorer(ctx)
    first = scorer.total(s["parent"])
    say(f"oneplusone: seeded {added} kinds from projinfer's search in {time.perf_counter() - t0:.1f}s; "
        f"{ctx.N} events evaluated; parent {first['bits']:.0f} bits, blunt {first['blunt']:.3f}")

    def point(extra=None):
        if curve is not None:
            sc_ = s["parent_score"] or first
            curve({"seconds": round(time.perf_counter() - t0, 3), "evaluations": scorer.evals, "best": sc_["bits"],
                   "blunt": sc_["blunt"], "sigma": round(math.exp(s["log_sigma"]), 4), "generation": s["generation"],
                   **(extra or {})})

    point()
    fails = 0
    while time.perf_counter() - t0 < budget_s and fails < 50:
        r = ev.generation(s, ctx, scorer)
        if r is None:
            fails += 1
            continue
        fails = 0
        ev.control(s)
        if r["kept"] and r["child"]["bits"] < r["parent"]["bits"]:
            point()
    point({"end": True})
    sc_ = s["parent_score"] or first
    say(f"oneplusone: {s['generation']} generations, {s['children']} children ({s['kept']} kept, {s['refused']} "
        f"refused by the blunt measure), {scorer.evals} evaluations; parent {sc_['bits']:.0f} bits "
        f"(from {first['bits']:.0f}), blunt {sc_['blunt']:.3f} (from {first['blunt']:.3f}), "
        f"sigma {math.exp(s['log_sigma']):.2f}, {len(s['parent']['kinds'])} kinds")
    train = ev.Ctx(events, s["readings"], most=None, paths=False)
    target = train if apply_to is events else ev.Ctx(apply_to, s["readings"], most=None, paths=False)
    return em.materializations(s["parent"], train, target, scorer)


METHODS = {"oneplusone": run}
