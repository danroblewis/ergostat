"""The modelling_least_squares template's programs: modelling2's (materializations inferred from the raw event record by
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
    modelling_least_squares dynamics
        the dynamics fitter (stage 2): each validated or written candidate of two states or more, new or grown by a
        quarter, its states as stocks and transitions as flows, each flow's law fitted by least squares (first-order:
        an outflow in proportion to its source stock; arrivals measured), tested on held-out time against persistence
        (numbers/lsqdynamics.py); said on the candidate (dynamics, and dynamics_yaml: a draft of its stocks and flows)
    modelling_least_squares dynamics-due | dynamics-skill
        the sensors: the candidates whose dynamics are due; the median held-out skill of the fitted ones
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
    with _store().folder(DIR):
        yield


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
    for x in todo:                                   # modelling2's cross-candidate check: one materialization twice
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


# ---- stage 2: the inferred materializations' stocks and flows, fitted by least squares (numbers/lsqdynamics.py)

LIVE = ("validated", "written", "drifting", "healed")


def dynamics_due(cands: dict) -> list[dict]:
    """The validated or written candidates of two states or more whose dynamics were never fitted, or whose evidence grew
    by a quarter since."""
    return [x for x in cands.values() if x["state"] in LIVE and x.get("yaml") and len(x.get("states") or []) >= 2
            and (x.get("dynamics_at") is None or (x.get("events") or 0) >= m2.GROW * max(1, x["dynamics_at"]))]


def skill_of(cands: dict) -> float:
    """The median held-out skill of the fitted dynamics (0, no better than persistence, with none fitted)."""
    xs = sorted(x["dynamics"]["held_out"]["skill"] for x in cands.values() if x["state"] in LIVE
                and ((x.get("dynamics") or {}).get("held_out") or {}).get("skill") is not None)
    return round(xs[len(xs) // 2], 4) if xs else 0.0


def fit_dynamics(p, path=None, most: int = 4) -> dict:
    """Each due candidate's stocks and flows fitted on the sample's events of its families (``lsqdynamics.dynamics``:
    its states as stocks, its transitions as flows, first-order laws by least squares, held out), said on the candidate
    (its ``dynamics`` and a draft of them as the owner would write them, ``dynamics_yaml``)."""
    from ...numbers import lsqdynamics as ld
    from ...spec import trying
    from ...spec import workbench as wb
    st = _store()
    out = {"fitted": 0, "none": 0}
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        evs = st.sample_events(c)
    before = m2.snapshot(cands)
    spec = p.model.spec if p is not None else None
    for x in dynamics_due(cands)[:most]:
        kind = (spec.items or {}).get(x["name"]) if spec is not None and x["state"] != "validated" else None
        if kind is None:
            after, _, errors = trying.compiled(p, x["name"], x["yaml"])
            kind = None if errors or after is None else after.items.get(x["name"])
        d = None
        if kind is not None:
            mine = [e for e in evs if [e.get("source"), e.get("type")] in x["families"]]
            try:
                items, *_ = wb.fold_all(kind, mine)
                d = ld.dynamics([it.moves for it in items.values()])
            except Exception as err:                        # noqa: BLE001  (a draft that cannot fold: nothing fitted)
                note(f"dynamics: {x['name']} not folded: {err}")
        x["dynamics_at"] = x.get("events") or 0
        if d is None:
            x["dynamics"] = None
            out["none"] += 1
            continue
        x["dynamics"] = d
        x["dynamics_yaml"] = ld.yaml_of(x["name"], d)
        h = d["held_out"]
        m2.put(p, m2.CANDIDATE, x["item"], x["state"], {
            "dynamics": {"skill": h["skill"], "one_step_skill": h["one_step_skill"], "nrmse": h["nrmse"],
                         "persistence_nrmse": h["persistence_nrmse"], "order": d["order"], "bin_s": d["bin_s"],
                         "flows": [{k: f[k] for k in ("from", "to", "moves", "per_hour", "k_per_hour")}
                                   for f in d["flows"]],
                         "balance_r2": {s: b["r2"] for s, b in d["balance"].items()}},
            "dynamics_yaml": x["dynamics_yaml"]})
        out["fitted"] += 1
        if propose_dynamics(p, x, d, spec):
            out["proposed"] = out.get("proposed", 0) + 1
    m2.saved(p, path, cands, before)
    out["skill"] = skill_of(cands)
    return out


PROPOSED_AGAIN = ("failed", "inconclusive", "rejected", "dismissed", "refused", "regressed")   # a proposal's ends after
#                                                                       which a refit (its evidence grown) proposes again


def propose_dynamics(p, x: dict, d: dict, spec) -> bool:
    """A written candidate's fitted stocks and flows, better than persistence held out, proposed to the judge as a
    structure change (``lsqdynamics.proposal``): replayed there against persistence on the record after it, written by
    its policy when it passes (``accept: all``). One a candidate at a time: proposed again only after a refit (its
    evidence grown by a quarter) once the last one ended without being written; never while one waits or was written."""
    import os

    from ...numbers import improve as im
    from ...numbers import lsqdynamics as ld
    from ...numbers import proposals as pr
    if p is None or spec is None or x["state"] == "validated" or x["name"] not in (spec.items or {}):
        return False
    last = x.get("dynamics_proposed")
    if last:
        st = (pr.stored(p).get(last) or {}).get("state")
        if st is not None and st not in PROPOSED_AGAIN:
            return False                         # waiting, or written: nothing more until it ends
    raw = ld.proposal(x["name"], d, spec, f"{m2.CANDIDATE}/{x['item']}")
    if raw is None:
        return False
    got = im.submit(p, os.environ.get("ERGOSTAT_BLOCK") or "dynamics-fitter", raw,
                    run=os.environ.get("ERGOSTAT_RUN") or None)
    if got.get("status") != "proposed":
        note(f"dynamics: {x['name']}: not proposed: {got.get('why')}")
        return False
    x["dynamics_proposed"] = got.get("id")
    return True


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
            "labels-unsolved", "checks-spared", "dynamics", "dynamics-due", "dynamics-skill")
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
    if a.command in ("dynamics-due", "dynamics-skill"):
        with _store().opened(p) as c:
            cands = _store().meta(c, "candidates", {})
        print(len(dynamics_due(cands)) if a.command == "dynamics-due" else skill_of(cands))
        return 0
    if a.command in ("screen-error", "basis-degree", "labels-summed", "labels-unsolved", "checks-spared"):
        s = screen_of(p)
        e = s.error()
        print({"screen-error": round(e, 4) if e is not None else -1, "basis-degree": s.degree,
               "labels-summed": s.normal.n, "labels-unsolved": s.normal.n - s.solved if s.stale() else 0,
               "checks-spared": s.counts.get("spared", 0)}[a.command])
        return 0
    m2.drain()
    if a.command == "keys":
        got = m2.search(p, front="infer")
        note(f"keys: {got['classes']} classes, {got['keys']} keys written, {got['drafts']} drafts in "
             f"{got['seconds']:.1f}s")
        onward(p, a)
    elif a.command == "validate":
        got = validate_all(p, a.fitness, 6, None, a.ridge, a.target, a.screen, a.audit, a.seed)
        note(f"validate: {got['validated']} validated, {got['rejected']} rejected ({got['spared']} spared by the "
             f"screen, {got['checked']} checked); error {got['error']}, degree {got['degree']}")
    elif a.command == "dynamics":
        got = fit_dynamics(p)
        note(f"dynamics: {got['fitted']} fitted, {got['none']} with none to fit; median held-out skill {got['skill']}")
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
