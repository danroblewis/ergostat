"""The programs of modelling_gradient, modelling_spsa and modelling_kiefer_wolfowitz (``numbers/relax.py``): the
inference's structure relaxed to real numbers and improved by a gradient on the bounded sample, the rounded structure
then run as modelling2 runs its own (its fold, profiler, candidates, validator, writer, judge and healer are
modelling2's programs, called by the templates as they are).

    modelling_METHOD due [--sample N]
        the sensor of the evaluations a step still needs (folds-due, perturbations-due, probes-due): 1 when the
        schedule is due to (re)start (no state yet, or the record read grew by a quarter since it started)
    modelling_METHOD evaluate [SETTINGS] [--budget S]
        the step's evaluations, as many as S seconds allow: each a structure run on the sample and scored
        (the schedule (re)started first when it is due)
    modelling_METHOD ready
        the sensor of the steps whose evaluations are all in, waiting for their update (0 or 1)
    modelling_METHOD update [SETTINGS]
        the update: the gradient estimated from the step's losses, theta moved by the gain, the next step planned
    modelling_METHOD loss | gain | rate | steps
        readings: the best structure's bits an event, its share better than modelling2's defaults, the loop gain now
        (a_k, or the learning rate), the steps taken since the data last changed
    modelling_METHOD keys-due | keys | validate | drift
        modelling2's key search, validator and drift checker run under the best structure (its thresholds, forced
        keys and joins, its fitness): keys-due also counts a best structure not yet run

Nothing here spends money or starts an AI; each prints its reading or nothing on standard output and a line for the
log on standard error."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

from .common import note, project

LEAST = 200                 # sampled events before a schedule starts
GROW = 1.25                 # the record read grown by a quarter: the data changed, the schedule restarts


def _rx():
    from ...numbers import relax
    return relax


def _st():
    from ...numbers.projinfer import store
    return store


def state_path(p, method: str) -> Path:
    return _st().path_of(p).parent / f"relax-{method}.json"


@contextmanager
def held(p, method: str):
    """The optimiser's state, read and written under a lock (the blocks run at once)."""
    path = state_path(p, method)
    with open(str(path) + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            box = {"st": json.loads(path.read_text()) if path.exists() else None}
            before = json.dumps(box["st"], sort_keys=True)
            yield box
            if json.dumps(box["st"], sort_keys=True) != before:
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(box["st"]))
                os.replace(tmp, path)
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def read(p, method: str) -> dict | None:
    path = state_path(p, method)
    try:
        return json.loads(path.read_text()) if path.exists() else None
    except (OSError, ValueError):
        return None


def _data(p) -> int:
    st = _st()
    with st.opened(p) as c:
        got = c.execute("select coalesce(sum(n), 0) from fam").fetchone()
    return int(got[0] or 0)


def restart_due(p, s: dict | None) -> bool:
    n = _data(p)
    if n < LEAST:
        return False
    return s is None or not s.get("data") or n >= GROW * s["data"]


def sample_of(p, most: int):
    """The bounded sample of the loss: the store's sampled events, whole objects, at most ``most``."""
    from . import modelling2 as m2
    rx, st = _rx(), _st()
    with st.opened(p) as c:
        evs = st.sample_events(c)
        vc = st.value_index(c)
        profs = st.profiles(c)
        window = st.span(c)
        msgs = st.miner(c).messages()
    evs = m2.inherit([e for e in evs if not str(e.get("type") or "").startswith("ergostat.")])
    return rx.Sample(rx.Sample.bounded(evs, most), vc, profs or None, window, msgs)


def _args(method: str, argv: list[str], prog: str) -> tuple[argparse.Namespace, dict]:
    rx = _rx()
    ap = argparse.ArgumentParser(prog=f"modelling_{method} {prog}")
    for k, v in {**rx.COMMON, **rx.DEFAULTS[method]}.items():
        ap.add_argument(f"--{k}", type=type(v), default=None)
    ap.add_argument("--budget", type=float, default=20.0)
    a = ap.parse_args(argv)
    return a, rx.settings(method, {k: getattr(a, k) for k in {**rx.COMMON, **rx.DEFAULTS[method]}})


def _drain() -> None:
    from .modelling2 import drain
    drain()


# ---- the loop


def due(method: str, argv: list[str]) -> int:
    rx = _rx()
    p = project()
    s = read(p, method)
    if restart_due(p, s):
        print(1)
        return 0
    print(rx.due(s) if s else 0)
    return 0


def evaluate(method: str, argv: list[str]) -> int:
    a, opts = _args(method, argv, "evaluate")
    _drain()
    rx = _rx()
    p = project()
    t0 = time.perf_counter()
    s = read(p, method)
    sample = sample_of(p, opts["sample"])
    if restart_due(p, s):
        new = rx.start(method, sample, opts, old=s, data=_data(p))
        new["opts"], new["applied"] = opts, (s or {}).get("applied")
        with held(p, method) as box:
            box["st"] = new
        note(f"{method}: schedule (re)started on {sample.n} sampled events: {new['dim']} coordinates, anchor "
             f"{new['anchor']:.3f} bits an event")
        s = new
    if s is None:
        note(f"{method}: too few events yet ({_data(p)} read, {LEAST} needed)")
        return 0
    work = json.loads(json.dumps(s))
    n = rx.evaluate(work, sample, budget_s=max(1.0, a.budget - (time.perf_counter() - t0)))
    with held(p, method) as box:                    # merged only into the same step (an update may have moved on)
        cur = box["st"]
        if cur and cur["restarts"] == work["restarts"] and cur["epoch"] == work["epoch"]:
            for i, x in enumerate(work["pending"]):
                if x["loss"] is not None and cur["pending"][i]["loss"] is None:
                    rx.record(cur, i, {"bits": x["loss"]})
            if work["best"]["loss"] <= cur["best"]["loss"]:
                cur["best"] = work["best"]
            cur["opts"] = opts
    note(f"{method}: {n} evaluations in {time.perf_counter() - t0:.1f}s; {rx.due(work)} due; best "
         f"{work['best']['loss']:.3f} bits an event (anchor {work['anchor']:.3f})")
    return 0


def ready(method: str, argv: list[str]) -> int:
    rx = _rx()
    s = read(project(), method)
    print(1 if s and s["pending"] and not rx.due(s) else 0)
    return 0


def update(method: str, argv: list[str]) -> int:
    _, opts = _args(method, argv, "update")
    _drain()
    rx = _rx()
    p = project()
    with held(p, method) as box:
        said = rx.update(box["st"], opts) if box["st"] else None
        if box["st"]:
            box["st"]["opts"] = opts
    note(f"{method}: " + (f"step {said['k']}: gradient {said['gradient']:.4g}, move {said['move']:.3g}, best "
                          f"{said['best']:.3f}, {said['evals']} evaluations" if said else "nothing to update"))
    return 0


def reading(method: str, what: str) -> int:
    rx = _rx()
    s = read(project(), method)
    if not s:
        print(0)
        return 0
    opts = rx.settings(method, s.get("opts"))
    if what == "loss":
        print(round(s["best"]["loss"], 4))
    elif what == "gain":
        print(round(max(0.0, (s["anchor"] - s["best"]["loss"]) / (s["anchor"] or 1.0)), 6))
    elif what == "rate":
        print(rx.gain_now(s, opts))
    else:
        print(s["k"])
    return 0


# ---- modelling2's steps under the best structure


def best(p, method: str) -> dict:
    rx = _rx()
    s = read(p, method)
    return rx.written(s, rx.settings(method, s.get("opts"))) if s else rx.defaults()


def keys_due(method: str, argv: list[str]) -> int:
    rx, st = _rx(), _st()
    p = project()
    with st.opened(p) as c:
        n = len(st.families_due(c))
    s = read(p, method)
    if s and s.get("applied") != rx.key_of(best(p, method)):
        n += 1
    print(n)
    return 0


def keys(method: str, argv: list[str]) -> int:
    from . import modelling2 as m2
    _drain()
    rx = _rx()
    p = project()
    cfg = best(p, method)
    with rx.applied(cfg):
        got = m2.search(p, front="infer")       # (its relaxed structure is the key search's: the object front end reads none of it)
    with held(p, method) as box:
        if box["st"]:
            box["st"]["applied"] = rx.key_of(cfg)
    note(f"keys ({method}'s structure: {json.dumps(cfg)[:300]}): {got['classes']} classes, {got['keys']} keys written, "
         f"{got['drafts']} drafts in {got['seconds']:.1f}s")
    m2.onward(p, cfg["thresholds"]["fitness"])
    return 0


def validate(method: str, argv: list[str]) -> int:
    from . import modelling2 as m2
    _drain()
    p = project()
    got = m2.validate_all(p, best(p, method)["thresholds"]["fitness"], 6)
    note(f"validate: {got['validated']} validated, {got['rejected']} rejected")
    return 0


def drift(method: str, argv: list[str]) -> int:
    from . import modelling2 as m2
    _drain()
    p = project()
    got = m2.drift_all(p, best(p, method)["thresholds"]["fitness"])
    note(f"drift: {got['checked']} checked, {got['drifting']} drifting, {got['violations']} violations")
    return 0


def main(method: str, argv: list[str]) -> int:
    import sys
    cmds = {"due": due, "evaluate": evaluate, "ready": ready, "update": update, "keys-due": keys_due, "keys": keys,
            "validate": validate, "drift": drift}
    reads = ("loss", "gain", "rate", "steps")
    if not argv or (argv[0] not in cmds and argv[0] not in reads):
        print(f"usage: modelling_{method} {{{','.join([*cmds, *reads])}}} ...", file=sys.stderr)
        return 2
    if argv[0] in reads:
        return reading(method, argv[0])
    return cmds[argv[0]](method, argv[1:])


PROGRAMS = {f"modelling_{m}": (lambda argv, m=m: main(m, argv)) for m in ("gradient", "spsa", "kiefer_wolfowitz")}
