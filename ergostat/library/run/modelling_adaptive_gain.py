"""The modelling_adaptive_gain template's programs (docs/MODELLING_ADAPTIVE_GAIN.md): modelling2's, with the structure
its key search writes chosen by an optimiser made of controllers, one a parameter (``numbers/projinfer_relax/gain.py``:
the sign test, Rprop with momentum, the bold driver's gain). Its state is modelling2's (one modelling template a
model), the method's own kept in the store's meta (``relax:gain``).

    modelling_adaptive_gain keys [settings]
        the key finder: modelling2's inference over the sample, then steps of the controllers over its structure's soft
        weights (and, with --thresholds 1, its thresholds); the rounded structure written when it beats the
        inference's own; then drafted, validated and written as modelling2 does
    modelling_adaptive_gain improve [settings]
        the improver: steps on the sample as it is while the search is not settled; the key search again only when the
        structure to write changed
    modelling_adaptive_gain bold [settings]
        the gain-adapter: the last run's loss rose, so its step is taken back and the gain halved
    modelling_adaptive_gain gain|step-size|loss|fall|growing|shrinking|settled|unsettled
        sensors: the gain; the parameters' step sizes (their geometric mean); the written structure's loss in bits; the
        share the loss fell over the last run; parameters whose step size is growing, shrinking, at its floor; 1 while
        the search is not settled, else 0
    modelling_adaptive_gain fold|profile|keys-due|candidates|validate|write|drift|unexplained|coverage|violations
        modelling2's own (library/run/modelling2.py)

Settings: --fitness, --seed, --samples, --steps, --step, --momentum, --sign-z, --gain, --patience, --thresholds,
--budget. Nothing here spends money or starts an AI."""

from __future__ import annotations

import argparse
import sys

from . import modelling2 as m2
from . import relax as rl
from .common import note, project

NAME = "modelling_adaptive_gain"
KEY = "relax:gain"
PARAMETER = "ag-parameter"
MOST = 200                  # parameters' changes told as events a run at most


def settings(argv: list[str]) -> tuple:
    from ...numbers.projinfer_relax import gain
    d = gain.defaults()
    ap = argparse.ArgumentParser(prog=NAME)
    ap.add_argument("--fitness", type=float, default=0.95)
    ap.add_argument("--seed", type=int, default=d["seed"])
    ap.add_argument("--samples", type=int, default=d["samples"])
    ap.add_argument("--steps", type=int, default=d["steps"])
    ap.add_argument("--step", type=float, default=d["step"])
    ap.add_argument("--momentum", type=float, default=d["momentum"])
    ap.add_argument("--sign-z", type=float, default=d["sign_z"])
    ap.add_argument("--gain", type=float, default=d["gain"])
    ap.add_argument("--patience", type=int, default=d["patience"])
    ap.add_argument("--thresholds", type=int, default=d["thresholds"])
    ap.add_argument("--budget", type=float, default=d["budget"])
    a = ap.parse_args(argv)
    cfg = {**d, "seed": a.seed, "samples": max(2, min(64, a.samples)), "steps": max(1, min(50, a.steps)),
           "step": max(0.01, min(2.0, a.step)), "momentum": max(0.0, min(0.99, a.momentum)),
           "sign_z": max(0.0, min(5.0, a.sign_z)), "gain": max(0.05, min(4.0, a.gain)),
           "patience": max(1, a.patience), "thresholds": max(0, min(4, a.thresholds)),
           "budget": max(1.0, min(240.0, a.budget))}
    return a, cfg


def _emit(p):
    put = rl.emitter(p, PARAMETER)

    def emit(changed: dict) -> None:
        for n, (d, c) in enumerate(sorted(changed.items())):
            if n >= MOST:
                break
            iid = m2.hid(d)
            put(iid, c[3], {"parameter": d, "step": round(c[0], 4), "sign": c[1], "momentum": round(c[2], 4)})
    return emit


def keys(argv: list[str]) -> int:
    from ...numbers.projinfer_relax import gain
    a, cfg = settings(argv)
    m2.drain()
    p = project()
    got = rl.search(p, gain, KEY, cfg, fresh=True, emit=_emit(p))
    note(f"keys: {got['classes']} classes, {got['keys']} keys written, {got['drafts']} drafts in {got['seconds']:.1f}s")
    rl.summary(NAME, got)
    m2.onward(p, a.fitness)
    return 0


def improve(argv: list[str]) -> int:
    from ...numbers.projinfer_relax import gain
    a, cfg = settings(argv)
    m2.drain()
    p = project()
    got = rl.improve(p, gain, KEY, cfg, emit=_emit(p))
    if got is None:
        note("improve: nothing to improve (no search yet, or the search is settled)")
        return 0
    rl.summary(NAME, got)
    if got["rewritten"]:
        m2.onward(p, a.fitness)
    return 0


def bold(argv: list[str]) -> int:
    from ...numbers.projinfer_relax import gain
    settings(argv)
    m2.drain()
    p = project()
    state = rl.load_state(p, KEY)
    said = gain.take_back(state)
    rl.save_state(p, KEY, state)
    note(f"bold: {said}")
    return 0


def _sensor(field: str, default, fmt=float):
    def read(argv: list[str]) -> int:
        print(fmt(rl.reading(KEY, field, default)))
        return 0
    return read


def _phase(name: str):
    def read(argv: list[str]) -> int:
        print(int((rl.reading(KEY, "phases", {}) or {}).get(name, 0)))
        return 0
    return read


def unsettled(argv: list[str]) -> int:
    st = rl.load_state(project(), KEY)
    print(0 if not st.get("runs") or st.get("settled") else 1)
    return 0


def main(argv: list[str]) -> int:
    from ...numbers.projinfer_relax import gain
    own = {"keys": keys, "improve": improve, "bold": bold, "unsettled": unsettled,
           "gain": _sensor("gain", gain.defaults()["gain"]), "step-size": _sensor("step_mean", gain.defaults()["step"]),
           "loss": _sensor("bits", 0.0), "fall": _sensor("fall", 0.0), "growing": _phase("growing"),
           "shrinking": _phase("shrinking"), "settled": _phase("settled")}
    if argv and argv[0] in own:
        return own[argv[0]](argv[1:])
    if argv and argv[0] in ("fold", "profile", "keys-due", "candidates", "validate", "write", "drift", "unexplained",
                            "coverage", "violations"):
        return m2.main(argv)
    print(f"usage: {NAME} {{{','.join(own)},fold,profile,keys-due,candidates,validate,write,drift,unexplained,"
          f"coverage,violations}} ...", file=sys.stderr)
    return 2
