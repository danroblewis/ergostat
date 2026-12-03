"""The modelling_least_squares template's programs: modelling2's (projections inferred from the raw event record by
programs, no AI, in small frequent steps), with a cheap model of the validator fitted by ridge least squares from
normal equations kept as folds (``numbers/leastsq.py``, docs/MODELLING_LEAST_SQUARES.md). Its state is its own
(``<state>/modelling_least_squares/infer.db``).

    modelling_least_squares keys [--fitness F] [--ridge L] [--target E] [--screen S] [--audit A] [--seed N]
        the key finder (modelling2's search), then the onward pass with this template's validator
    modelling_least_squares validate [same]
        the validator: the folded candidates ordered by the cheap model's prediction (likeliest first); each checked by
        modelling2's validator (the expensive check), its verdict predicted before it is folded into the sums
        (prequential), unless the cheap model is sure it fails (prediction at or under --screen) and has been right
        (its error share at or under --target): then spared, rejected by the screen, unless chosen for an audit
        (--audit of them, by a hash of --seed); drafted and judged again at the next key search
    modelling_least_squares solve [--ridge L]
        the solver: the weights solved again from the sums at the current degree, when the sums moved (labels-unsolved)
    modelling_least_squares escalate [--target E] [--ridge L]
        the regulator's actuator: while screen-good is missed, the basis's degree raised (linear to quadratic) and
        solved again from the same sums; at quadratic it rests (exhausted: nothing spared)
    modelling_least_squares screen-error | basis-degree | labels-summed | labels-unsolved | checks-spared
        the sensors: the cheap model's prequential error share over its newest verdicts (-1 until it has enough), its
        degree, the labels in the sums, the labels folded since the last solve, the expensive checks spared so far
    modelling_least_squares fold | profile | keys-due | candidates | write | drift | unexplained | coverage | violations
        modelling2's, on this template's state

Each prints its reading (a sensor's) or nothing on standard output, and a line for the log on standard error. Nothing
here spends money or starts an AI."""

from __future__ import annotations

import argparse
import contextlib
import time

from . import modelling2 as m2
from .common import note, project

DIR = "modelling_least_squares"
MODEL = "least-squares"          # the store's meta key of the cheap model's state


def _store():
    from ...numbers.projinfer import store
    return store


def _lsq():
    from ...numbers import leastsq
    return leastsq


@contextlib.contextmanager
def own_state():
    """modelling2's steps on this template's own state file (``<state>/modelling_least_squares/infer.db``)."""
    st = _store()
    from pathlib import Path
    was = st.path_of

    def path_of(p):
        d = Path(p.dir) / DIR
        d.mkdir(parents=True, exist_ok=True)
        return d / "infer.db"
    st.path_of = path_of
    try:
        yield
    finally:
        st.path_of = was


def screen_of(p, path=None):
    st = _store()
    with st.opened(p, path) as c:
        return _lsq().Screen(st.meta(c, MODEL))


def keep(p, path, s) -> None:
    st = _store()
    with st.opened(p, path) as c:
        st.set_meta(c, MODEL, s.state())


def validate_all(p, fitness: float, most: int = 6, path=None, ridge: float = 1.0, target: float = 0.1,
                 screen: float = 0.15, audit: float = 0.2, seed: int = 1) -> dict:
    """modelling2's validator (``m2.validate_all``) with the screen in front: see the module's docstring."""
    import json
    lq = _lsq()
    st = _store()
    out = {"validated": 0, "rejected": 0, "spared": 0, "checked": 0}
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        evs = st.sample_events(c)
        msgs = st.miner(c).messages()
        s = lq.Screen(st.meta(c, MODEL))
    from ...numbers.projinfer import templates as tp
    tp.ACTIVE.clear()
    tp.ACTIVE.update(msgs)
    if s.stale():
        s.solve(ridge)
    sure = s.good(target)
    folded = [x for x in cands.values() if x["state"] in ("folded",)]
    pred = {x["id"]: s.predict(x) for x in folded}
    folded.sort(key=lambda x: (-(pred[x["id"]] if pred[x["id"]] is not None else 0.5), x["id"]))   # likeliest first
    todo = folded[:most]
    for x in todo:
        y_hat = pred[x["id"]]
        if sure and y_hat is not None and y_hat <= screen and \
                not lq.checked_anyway(seed, x["id"], x.get("events") or 0, audit):
            why = (f"the least-squares screen: predicted {y_hat:.2f} of passing the validator (at or under {screen}), "
                   f"its error share {s.error():.2f} at or under {target}; the check spared, it is drafted and judged "
                   f"again at the next key search")
            x.update(state="rejected", why=why, checked=time.time(), screened=round(y_hat, 4))
            m2.put(p, m2.CANDIDATE, x["item"], "rejected", {"why": why, "predicted": round(y_hat, 4),
                                                            "screened": True, "by": "screen"})
            s.bump("spared")
            out["spared"] += 1
            out["rejected"] += 1
            continue
        state, got = m2._validate_one(p, x, evs, fitness)
        s.learn(x, 1.0 if state == "validated" else 0.0)
        s.bump("checked")
        out["checked"] += 1
        sc = got.get("score") or {}
        x.update(state=state, fitness=got.get("fitness"), violations=got.get("violations"), yaml=got.get("yaml"),
                 checked=time.time(), confidence=got.get("confidence"), score=sc or None, variant=got.get("variant"),
                 posterior=got.get("posterior"), objectness=got.get("objectness"),
                 predicted=round(y_hat, 4) if y_hat is not None else None, screened=None)
        why = None if state == "validated" else got.get("why") or (
            f"fitness {got.get('fitness')} under {fitness}" if (got.get("violations") or 0) == 0 else
            f"{got.get('violations')} violations ({', '.join(f'{k} {v}' for k, v in (got.get('by') or {}).items() if v)})"
            if got.get("violations") is not None else "it does not compile: " + "; ".join(got.get("errors") or []))
        x["why"] = why
        m2.put(p, m2.CANDIDATE, x["item"], state, {
            "fitness": got.get("fitness"), "violations": got.get("violations"), "violations_by": got.get("by"),
            "variant": got.get("variant"), "objects": got.get("items"), "yaml": got.get("yaml"), "why": why,
            "confidence": got.get("confidence"), "objectness": got.get("objectness"),
            "bits_per_event": sc.get("per_event"), "saved_per_event": sc.get("saved"),
            "held_out": {k: sc.get(k) for k in ("events", "objects", "constraints")} if sc else None,
            # the screen's example, values only: its features (the sums' x) and its prediction before the verdict (y)
            "features": [round(v, 4) for v in lq.features(x)], "predicted": x["predicted"]})
        out[state] += 1
    for x in todo:                                   # modelling2's cross-candidate check: one projection twice
        if x["state"] != "validated":
            continue
        same = m2.duplicate(x, cands.values())
        if same is not None:
            x.update(state="rejected", why=f"it is candidate {same['name']} again: {same['_overlap']:.0%} of the fewer's "
                                           f"events taken by both with the same keys, and it predicts them less well")
            m2.put(p, m2.CANDIDATE, x["item"], "rejected", {"why": x["why"]})
            out["validated"] -= 1
            out["rejected"] += 1
    if s.stale():
        s.solve(ridge)
    with st.opened(p, path) as c:
        cur = st.meta(c, "candidates", {})
        for x in todo:
            cur[x["id"]] = json.loads(json.dumps(x, default=str))
        st.set_meta(c, "candidates", cur)
        st.set_meta(c, MODEL, s.state())
    out["error"] = s.error()
    out["degree"] = s.degree
    return out


def onward(p, a, path=None) -> dict:
    """modelling2's onward pass (drafted, validated, proposed, judged and written back to back) with this validator."""
    t = time.perf_counter()
    said = {"candidates": m2.draft_candidates(p, path)}
    said["validated"] = validate_all(p, a.fitness, 50, path, a.ridge, a.target, a.screen, a.audit, a.seed)
    said["write"] = m2.write_all(p, path)
    proposed = said["write"]["proposed"]
    for n in range(3):
        if not proposed:
            break
        from ...numbers import judge as jd
        said[f"judge{n or ''}"] = {k: v for k, v in jd.run(p, "judge").items() if k in ("passed", "failed", "accepted")}
        if path is None:
            p = project()
        said[f"written{n or ''}"] = got = m2.write_all(p, path)
        proposed = got["proposed"]
    note("onward: " + "; ".join(f"{k} {v}" for k, v in said.items()) + f" ({time.perf_counter() - t:.1f}s)")
    return said


def main(argv: list[str]) -> int:
    mine = ("keys", "validate", "solve", "escalate", "screen-error", "basis-degree", "labels-summed",
            "labels-unsolved", "checks-spared")
    if argv and argv[0] in mine:
        ap = argparse.ArgumentParser(prog="modelling_least_squares")
        ap.add_argument("command", choices=mine)
        ap.add_argument("--fitness", type=float, default=0.95)
        ap.add_argument("--ridge", type=float, default=1.0)
        ap.add_argument("--target", type=float, default=0.1)
        ap.add_argument("--screen", type=float, default=0.15)
        ap.add_argument("--audit", type=float, default=0.2)
        ap.add_argument("--seed", type=int, default=1)
        a = ap.parse_args(argv)
        with own_state():
            return _mine(a)
    with own_state():
        return m2.main(argv)


def _mine(a) -> int:
    p = project()
    if a.command in ("screen-error", "basis-degree", "labels-summed", "labels-unsolved", "checks-spared"):
        s = screen_of(p)
        e = s.error()
        print({"screen-error": round(e, 4) if e is not None else -1, "basis-degree": s.degree,
               "labels-summed": s.normal.n, "labels-unsolved": s.normal.n - s.solved if s.stale() else 0,
               "checks-spared": s.counts.get("spared", 0)}[a.command])
        return 0
    m2.drain()
    if a.command == "keys":
        got = m2.search(p)
        note(f"keys: {got['classes']} classes, {got['keys']} keys written, {got['drafts']} drafts in "
             f"{got['seconds']:.1f}s")
        onward(p, a)
    elif a.command == "validate":
        got = validate_all(p, a.fitness, 6, None, a.ridge, a.target, a.screen, a.audit, a.seed)
        note(f"validate: {got['validated']} validated, {got['rejected']} rejected ({got['spared']} spared by the "
             f"screen, {got['checked']} checked); error {got['error']}, degree {got['degree']}")
    elif a.command == "solve":
        s = screen_of(p)
        if s.stale() and s.solve(a.ridge):
            keep(p, None, s)
            note(f"solve: degree {s.degree} from {s.normal.n} labels, rmse {s.rmse():.3f}")
    elif a.command == "escalate":
        s = screen_of(p)
        got = s.escalate(a.target)
        if got is not None:
            s.solve(a.ridge)
            keep(p, None, s)
            note(f"escalate: {got}, degree {s.degree} ({s.normal.n} labels)")
    return 0
