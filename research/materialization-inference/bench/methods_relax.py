"""The relaxed-structure methods (ergostat/numbers/relax.py) as benchmark methods, the same signature as
``methods.modelling2`` plus ``budget_s`` and ``seed``:

    run(events, apply_to=None, budget_s=60.0, seed=0, log=None, curve=None) -> list[materialization]

as ``methods_gradient.run``, ``methods_spsa.run`` and ``methods_kiefer_wolfowitz.run``. Each does what its template
does: the events folded into the store in chunks (its counters and bounded sample, as modelling2's fold); the
schedule started on the bounded sample (the space, the anchor: modelling2's defaults); steps (evaluations, then the
update) until the budget is spent or the method rests; then modelling2's key search under the best structure (its
thresholds, forced keys and joins), its candidates drafted and validated at its fitness, and the record labelled by
the validated candidates exactly as ``methods.modelling2`` labels it.

**The anytime curve**: after every loss evaluation, ``curve({"seconds", "evaluations", "best", "anchor", "step"})``
(``seconds`` since the method started; ``best`` the best structure's bits an event on the bounded sample; ``anchor``
modelling2's on the same sample). The last run's curve is also kept as ``CURVE``. ``log`` gets a line a step.
Needs ergostat importable (``uv run``)."""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
CURVE: list = []
RESERVE = 0.15             # the share of the budget kept for the search under the best structure and the labelling


def run(events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 60.0, seed: int = 0,
        method: str = "spsa", chunk: int = 5000, log=None, curve=None, **knobs) -> list[dict]:
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    import methods as base
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.numbers import relax as rx
    from ergostat.numbers.projinfer import store as st
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    t0 = time.perf_counter()
    CURVE.clear()
    opts = rx.settings(method, {"seed": seed, **knobs})
    with tempfile.TemporaryDirectory(prefix="projbench-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")      # (its record in the temporary folder, never ~/.ergostat)
        db = out / "infer.db"
        for i in range(0, len(events), chunk):
            st.fold(p, events=[{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])], path=db)
        with st.opened(p, db) as c:
            evs = st.sample_events(c)
            vc, profs, window, msgs = st.value_index(c), st.profiles(c), st.span(c), st.miner(c).messages()
        evs = m2.inherit([e for e in evs if not str(e.get("type") or "").startswith("ergostat.")])
        sample = rx.Sample(rx.Sample.bounded(evs, opts["sample"]), vc, profs or None, window, msgs)
        s = rx.start(method, sample, opts)
        point = lambda: {"seconds": round(time.perf_counter() - t0, 3), "evaluations": s["evals"],   # noqa: E731
                         "best": s["best"]["loss"], "anchor": s["anchor"], "step": s["k"]}
        CURVE.append(point())
        if curve:
            curve(CURVE[-1])
        stop = t0 + budget_s * (1 - RESERVE)
        while not s["done"] and time.perf_counter() < stop:
            if rx.due(s):
                rx.evaluate(s, sample, most=1)
                CURVE.append(point())
                if curve:
                    curve(CURVE[-1])
                continue
            said = rx.update(s, opts)
            if said:
                say(f"{method} step {said['k']}: best {said['best']:.4f} (anchor {s['anchor']:.4f}), "
                    f"{said['evals']} evaluations, move {said['move']:.3g}")
        cfg = rx.written(s, opts)
        say(f"{method}: {s['k']} steps, {s['evals']} evaluations, best {s['best']['loss']:.4f} against "
            f"{s['anchor']:.4f} ({time.perf_counter() - t0:.1f}s); written {cfg}")
        with rx.applied(cfg):
            m2.search(None, db)
        m2.draft_candidates(p, db)
        m2.validate_all(p, cfg["thresholds"]["fitness"], most=1000, path=db)
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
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
        return materializations
