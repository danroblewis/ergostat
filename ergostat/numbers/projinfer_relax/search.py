"""The search both methods share: the sample loaded as modelling2's key search reads it, the inference run at the
method's thresholds with its join step watched, the relaxation made from it, the method's steps on it, and the
inference run again with the rounded structure when that scores better than the inference's own.

A **method** is a module with ``improve(R, theta, state, cfg, deadline, curve, rng, emit) -> theta`` (its steps on the
structure's parameters, keeping what it needs in ``state``) and ``thresholds_step(loss_at, state, cfg, rng, curve)``
(one step on the thresholds, each evaluation an inference: ``loss_at(values) -> bits``). ``state`` is plain data kept
in the store's meta between runs: ``theta`` (``{dim: logit}``), ``z`` (``{threshold: z}``), and the method's own."""

from __future__ import annotations

import random
import time

from ..projinfer import infer as _inf
from . import relax as rx

MARGIN = 0.001              # the share of the inference's own loss a structure must beat it by to be written
_INFER = _inf.infer          # (the inference itself, whatever a caller wraps it with for one call)


def load(p, path=None) -> tuple:
    """The sample as modelling2's key search reads it: ``(times, rows, vc, profiles, window)``."""
    from ...library.run import modelling2 as m2
    from ..projinfer import flat
    from ..projinfer import store as st
    from ..projinfer import templates as tp
    with st.opened(p, path) as c:
        evs = st.sample_events(c)
        vc = st.value_index(c)
        profs = st.profiles(c)
        window = st.span(c)
        msgs = st.miner(c).messages()
    evs = [e for e in evs if not str(e.get("type") or "").startswith("ergostat.")]
    evs = m2.inherit(evs)
    tp.ACTIVE.clear()
    tp.ACTIVE.update(msgs)
    rows = [tp.derive(flat.flatten(e), msgs) for e in evs]
    times = [float(e.get("time") or 0.0) for e in evs]
    return times, rows, vc, profs or None, window


class Curve:
    """The anytime curve: each evaluation's time since the start, the evaluations so far, the best loss so far."""

    def __init__(self, say=None, t0: float | None = None, evaluations: int = 0):
        self.t0 = time.perf_counter() if t0 is None else t0
        self.n = evaluations
        self.best = None
        self.points: list[tuple[float, int, float]] = []
        self.say = say

    def __call__(self, bits: float, n: int = 1) -> None:
        self.n += n
        if self.best is None or bits < self.best:
            self.best = bits
        pt = (round(time.perf_counter() - self.t0, 3), self.n, round(self.best, 1))
        self.points.append(pt)
        if self.say is not None:
            self.say(pt)


def run(method, args: tuple, state: dict, cfg: dict, curve=None, emit=None, budget: float | None = None,
        loop: bool = False) -> dict:
    """One search over the sample ``args`` (``load``'s): the method's step on the thresholds (when ``cfg['thresholds']``),
    the inference at its thresholds, the method's steps on the structure until ``budget`` seconds (``cfg['budget']``)
    are spent, and the structure to write. Returns ``{res, state, structure, own_bits, bits, changed, plan, stateless,
    evaluations, seconds}``; ``res`` is the inference's result for what is written (the module's globals as it left
    them)."""
    from ..projinfer import infer as inf
    t0 = time.perf_counter()
    deadline = t0 + float(cfg.get("budget", 20.0) if budget is None else budget)
    rng = random.Random(f"{cfg.get('seed', 0)}|{state.get('runs', 0)}")
    curve = curve or Curve()
    times, rows, vc, profs, window = args
    own_infer = _INFER
    z = dict(state.get("z") or rx.threshold_z())
    evals = 0

    def loss_at(values: dict) -> float:
        nonlocal evals
        seen: dict = {}
        with rx.thresholds(values), rx.patched(seen=seen):
            res = own_infer(times, rows, vc, profs, window)
        R = rx.Relaxation(res, seen, rows, times, list(inf.cls_of_row))
        evals += 1
        b = R.loss(R.own())
        curve(b)
        return b

    if int(cfg.get("thresholds", 0)) > 0 and rows:
        z = method.thresholds_step(loss_at, z, state, cfg, rng, curve)
    values = rx.threshold_values(z)
    seen: dict = {}
    with rx.thresholds(values), rx.patched(seen=seen):
        res = own_infer(times, rows, vc, profs, window)
    R = rx.Relaxation(res, seen, rows, times, list(inf.cls_of_row))
    theta = R.fill(state.get("theta"))
    own = R.own()
    own_bits = R.loss(own)
    curve(own_bits)
    theta = method.improve(R, theta, state, cfg, deadline, curve, rng, emit, loop=loop)
    s = R.rounded(theta)
    bits = R.loss(s)
    if bits > own_bits - float(cfg.get("margin", MARGIN)) * abs(own_bits):
        s, bits = own, own_bits                         # (the inference's own, unless clearly beaten)
    changed = R.changed(s)
    plan = R.plan(s)
    regroup = any(ch[:2] in ("k:", "j:") for ch in changed)
    if regroup:
        with rx.thresholds(values), rx.patched(structure=plan):
            res = own_infer(times, rows, vc, profs, window)
    state["theta"] = R.named(theta)
    state["z"] = {k: round(v, 4) for k, v in z.items()}
    state["thresholds"] = {k: round(v, 6) for k, v in values.items()}
    state["runs"] = int(state.get("runs", 0)) + 1
    state["own_bits"] = round(own_bits, 1)
    state["bits"] = round(bits, 1)
    state["changed"] = changed[:50]
    state["dims"] = len(R.dims)
    state["choices"] = len(R.choices)
    state["evaluations"] = int(state.get("evaluations", 0)) + R.evaluations + evals
    return {"res": res, "state": state, "structure": s, "own_bits": own_bits, "bits": bits, "changed": changed,
            "plan": plan if regroup else None, "stateless": sorted(R.stateless(s)), "values": values,
            "evaluations": R.evaluations + evals, "seconds": time.perf_counter() - t0}


def apply(args: tuple, plan: dict | None, values: dict):
    """The inference over the sample with a structure kept from a search (``plan``) at its thresholds."""
    times, rows, vc, profs, window = args
    with rx.thresholds(values), rx.patched(structure=plan):
        return _INFER(times, rows, vc, profs, window)


def drop_state(drafts: dict, stateless: list) -> int:
    """The drafts of classes whose state field the structure leaves out: their variant with a state field (``full``)
    taken out, so the validator chooses among those without. Returns how many."""
    off = set(stateless)
    n = 0
    for d in drafts.values():
        cs = set(d.get("classes") or [])
        if cs and cs <= off and "full" in (d.get("variants") or {}) and len(d["variants"]) > 1:
            d["variants"].pop("full")
            n += 1
    return n
