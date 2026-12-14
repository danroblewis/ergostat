"""The generative templates (modelling_naive_bayes, modelling_lda; ergostat/numbers/projgen) as benchmark methods:

    uv run python bench.py run --method methods_naive_bayes:run --only single,numeric --conditions names --splits all
    uv run python bench.py run --method methods_lda:run ...

``run(events, apply_to=None, budget_s=60.0, seed=1, log=None, curve=None, chunk=5000)``: the events folded into
projinfer's store in chunks, as the template's sensor folds the record; after each chunk the learner steps (each new
sampled event scored before it is learned, labelled by the key search's drafts and the validator's verdicts, learned,
quarantined or readmitted), naive Bayes reweights while its error goal is missed and sends kinds with too much
quarantined to the key search again, discriminant analysis climbs its rungs while its error goal is missed; then the
due families' key search is spent only where the model is unsure of them (``learner.gate``), else spared; a search
drafts and validates as modelling2's method does. Until ``budget_s`` seconds have passed (the chunks left unread then:
anytime). ``curve`` (when given) is called after every chunk with ``{"seconds", "evaluations", "best", "searches",
"spared", "arrival_error", "train_error", "quarantined", "rung"}``: ``evaluations`` the expensive checks spent (key
searches), ``best`` the lowest train error so far (%; the live measure, prequential error beside it). The materializations
are the validated candidates compiled and folded over ``apply_to`` (methods.modelling2's format). Needs ergostat
importable (``uv run``)."""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def run(events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 60.0, seed: int = 1, log=None,
        curve=None, chunk: int = 5000, method: str = "nb", fitness: float = 0.95, **settings) -> list[dict]:
    for d in (str(REPO), str(HERE)):
        if d not in sys.path:
            sys.path.insert(0, d)
    import methods as base
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.numbers.projgen import learner as ln
    from ergostat.numbers.projinfer import store as st
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    s = ln.Settings(method=method, seed=seed, **settings)
    t0 = time.perf_counter()
    best = None
    with tempfile.TemporaryDirectory(prefix=f"projbench-{method}-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")
        db = out / "infer.db"
        read = 0
        for i in range(0, len(events), chunk):
            if time.perf_counter() - t0 > budget_s:
                break
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            read += len(part)
            got = _learn(p, db, s, ln, st)
            with st.opened(p, db) as c:
                spend, spare = ln.gate(c, s, st.families_due(c))
                if spare and not spend:
                    ln.searched(c, spare, spared=True)
            if spend:
                m2.search(None, db)
                m2.draft_candidates(p, db)
                m2.validate_all(p, fitness, most=1000, path=db)
                with st.opened(p, db) as c:
                    ln.searched(c, [], spared=False)
                got = _learn(p, db, s, ln, st)
            with st.opened(p, db) as c:
                r = {k: ln.reading(c, s, k) for k in ("arrival-error", "train-error", "quarantined", "rung")}
                g = ln._meta(c, "gen", {}) or {}
            best = r["train-error"] if best is None else min(best, r["train-error"])
            if curve is not None:
                curve({"seconds": round(time.perf_counter() - t0, 3), "evaluations": int(g.get("searches") or 0),
                       "best": best, "searches": int(g.get("searches") or 0), "spared": int(g.get("spared") or 0),
                       "arrival_error": r["arrival-error"], "train_error": r["train-error"],
                       "read": read, **got, "quarantined": r["quarantined"], "rung": r["rung"]})
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
            r = {k: ln.reading(c, s, k) for k in ("arrival-error", "train-error", "quarantined", "learned", "rung")}
            g = ln._meta(c, "gen", {}) or {}
        say(f"{method}: {read} of {len(events)} events read, {g.get('searches') or 0} key searches, "
            f"{g.get('spared') or 0} spared; arrival error {r['arrival-error']}%, train error {r['train-error']}%, "
            f"{r['learned']:.0f} learned, {r['quarantined']:.0f} quarantined, rung {r['rung']:.0f}; "
            f"{len(cands)} candidates ({time.perf_counter() - t0:.1f}s)")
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


def _learn(p, db, s, ln, st, most: int = 20) -> dict:
    """The learner stepped until nothing waits (``most`` steps at most), then the method's own loop: naive Bayes
    reweights while its error goal is missed and sends its quarantined to review; discriminant analysis evaluates."""
    with st.opened(p, db) as c:
        msgs = st.miner(c).messages()
    tot: dict = {}
    for _ in range(most):
        with st.opened(p, db) as c:
            got = ln.step(c, s, msgs)
            for k, v in got.items():
                if k != "version":
                    tot[k] = tot.get(k, 0) + v
            if ln.reading(c, s, "waiting") <= 0:
                break
    with st.opened(p, db) as c:
        if s.method == "nb":
            if ln.reading(c, s, "train-error") > s.error:
                tot["reweighted"] = ln.reweight(c, s)["reweighted"]
            if ln.reading(c, s, "residual") > s.residual:
                tot["sent"] = len(ln.review(c, s)["sent"])
        else:
            for _ in range(6):
                e = ln.evaluate(c, s)
                if e is None or e["result"] != "failed":
                    break
                tot["evaluated"] = tot.get("evaluated", 0) + 1
    return tot


METHODS = {"naive_bayes": run}
