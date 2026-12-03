"""Every parameter its own controller: the optimiser as a control system (the modelling_adaptive_gain template; the
iris model it comes from: ~/chirp/iris_adaptive_gain).

Each step estimates the gradient of the expected loss of the soft structure (the structure drawn from the soft weights:
``Relaxation.sample``) by the score function: ``samples`` structures drawn, each one's loss against their mean (the
baseline) times the gradient of its log-probability. Then three kinds of controller act:

- **The sign test** (per parameter): a parameter moves only when its estimate's sign is clear, its mean at least
  ``sign_z`` standard errors from zero over the samples. A parameter the samples disagree on is left still.
- **Rprop with momentum** (per parameter): each parameter has its own **step size** ``step``. The estimate is
  smoothed by momentum (``momentum``); while its sign holds from one step to the next the step size grows by ``UP``,
  when it flips it shrinks by ``DOWN`` (it overshot), within ``STEP``. The parameter moves by its step size against
  the sign, times the gain. A step size at its floor is **settled**.
- **The bold driver** (one gain over all): after each step the rounded structure's loss is read again. Fallen: the gain
  grows by ``BOLD_UP``. Risen: the step is taken back (the parameters as they were) and the gain halves. The loop's
  measured variable is the rate the loss falls; its goal is that it never rises.

The thresholds are moved the same way, each by its own Rprop step size, their gradient estimated by one simultaneous
perturbation (SPSA: every threshold moved at once by plus or minus its step, an inference each way).

The search is **settled** when every parameter's step size is at its floor, or the loss has not fallen in
``patience`` steps; a new sample opens it again. Each parameter's controller state is kept (``state['params']``) and
told to ``emit`` when it changes (growing, shrinking, still, settled), so each is an object with a history."""

from __future__ import annotations

import math
import time

from . import relax as rx

STEP = (0.01, 2.0)          # a parameter's step size, least and most
UP, DOWN = 1.2, 0.5         # Rprop's growth while the sign holds, and its shrinking when it flips
GAIN = (0.05, 4.0)          # the bold driver's gain, least and most
BOLD_UP, BOLD_DOWN = 1.1, 0.5


def defaults() -> dict:
    return {"seed": 0, "samples": 8, "steps": 6, "step": 0.5, "momentum": 0.5, "sign_z": 1.0, "gain": 1.0,
            "patience": 5, "thresholds": 0, "threshold_step": 0.4, "budget": 20.0}


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


def bold(state: dict, risen: bool, fallen: bool) -> str:
    """The bold driver: the gain grown after a step the loss fell, halved after one it rose (the step taken back by the
    caller)."""
    g = float(state.get("gain", 1.0))
    if risen:
        g2 = max(GAIN[0], g * BOLD_DOWN)
    elif fallen:
        g2 = min(GAIN[1], g * BOLD_UP)
    else:
        return "held"
    state["gain"] = round(g2, 4)
    return f"{g:.3g} -> {g2:.3g}"


def improve(R, theta: list[float], state: dict, cfg: dict, deadline: float, curve, rng, emit=None,
            loop: bool = True) -> list[float]:
    """Steps of the method on ``theta`` until ``cfg['steps']`` are taken or ``deadline`` passes (at least one).
    Keeps each parameter's controller (``params``: ``{dim: [step, last sign, momentum, phase]}``), the gain, the loss
    and its fall in ``state``."""
    D = len(theta)
    if state.get("fresh"):
        state["stale"] = 0
    state.pop("fresh", None)
    if "gain" not in state:
        state["gain"] = float(cfg["gain"])
    kept = state.get("params") or {}
    ctl = {}
    for d in R.dims:
        x = kept.get(d)
        ctl[d] = list(x) if isinstance(x, list) and len(x) == 4 else [float(cfg["step"]), 0, 0.0, "still"]
    K = max(2, int(cfg["samples"]))
    beta = float(cfg["momentum"])
    zcut = float(cfg["sign_z"])
    loss = R.loss(R.rounded(theta))
    curve(loss)
    start = loss
    state["theta_prev"] = R.named(theta)
    changed: dict = {}
    ran = 0
    while ran < max(1, int(cfg["steps"])) and (ran == 0 or time.perf_counter() < deadline) and D:
        draws = [R.sample(theta, rng) for _ in range(K)]
        ls = []
        for s, _ in draws:
            ls.append(R.loss(s))
            curve(ls[-1])
        b = sum(ls) / K
        before = list(theta)
        moved = 0
        for j, d in enumerate(R.dims):
            terms = [(ls[k] - b) * draws[k][1][j] for k in range(K)]
            g = sum(terms) / K
            sd = math.sqrt(sum((t - g) ** 2 for t in terms) / (K - 1))
            c = ctl[d]
            c[2] = beta * c[2] + (1 - beta) * g
            sg = _sign(c[2])
            clear = g != 0 and (sd == 0 or abs(g) / (sd / math.sqrt(K)) >= zcut)
            if not clear or sg == 0:
                phase = "settled" if c[0] <= STEP[0] + 1e-12 else "still"
            elif sg == c[1]:
                c[0] = min(STEP[1], c[0] * UP)
                phase = "growing"
            elif c[1] != 0:
                c[0] = max(STEP[0], c[0] * DOWN)
                phase = "settled" if c[0] <= STEP[0] + 1e-12 else "shrinking"
            else:
                phase = "growing"
            if clear and sg:
                c[1] = sg
                theta[j] = rx.clip(theta[j] - state["gain"] * c[0] * sg)
                moved += 1
            if phase != c[3]:
                c[3] = phase
                changed[d] = c
        now = R.loss(R.rounded(theta))
        curve(now)
        risen, fallen = now > loss, now < loss
        if loop:
            said = bold(state, risen, fallen)
        else:
            said = "held"
        if risen and loop:
            theta = before                              # (the bold driver takes the step back)
            now = loss
        state["stale"] = 0 if fallen else int(state.get("stale", 0)) + 1
        state["last_bold"] = said
        loss = now
        ran += 1
        state["moved"] = moved
    state["params"] = {d: [round(c[0], 4), c[1], round(c[2], 4), c[3]] for d, c in ctl.items()}
    state["loss"] = round(loss, 1)
    state["fall"] = round((start - loss) / max(1.0, abs(start)), 6)
    if not loop and loss < start:                       # (the bold driver's other half: fallen over the run, the gain
        state["last_bold"] = bold(state, False, True)  # grows; risen, its own block takes the run back: take_back)
    steps = [c[0] for c in ctl.values()]
    state["step_mean"] = round(math.exp(sum(math.log(x) for x in steps) / len(steps)), 4) if steps else 0.0
    phases = [c[3] for c in ctl.values()]
    state["phases"] = {p: phases.count(p) for p in ("growing", "shrinking", "still", "settled")}
    state["settled"] = (bool(steps) and all(x <= STEP[0] + 1e-12 for x in steps)) or \
        int(state.get("stale", 0)) >= int(cfg["patience"])
    if emit is not None and changed:
        emit(changed)
    return theta


def take_back(state: dict) -> str:
    """The bold driver as its own block: the last run's loss rose, so its step is taken back (the parameters as they
    were before it) and the gain halved."""
    if float(state.get("fall", 0.0)) >= 0 or not isinstance(state.get("theta_prev"), dict):
        return "nothing to take back"
    state["theta"] = state["theta_prev"]
    said = bold(state, True, False)
    state["fall"] = 0.0
    state["written"] = None
    return f"taken back; gain {said}"


def thresholds_step(loss_at, z: dict, state: dict, cfg: dict, rng, curve) -> dict:
    """One simultaneous perturbation of the thresholds (each moved by plus or minus its own step at once, an inference
    each way), and each threshold's own Rprop step on the sign of its estimate."""
    names = sorted(z)
    ctl = state.get("tparams") or {}
    c = {k: list(ctl[k]) if isinstance(ctl.get(k), list) else [float(cfg["threshold_step"]), 0] for k in names}
    delta = {k: (1 if rng.random() < 0.5 else -1) for k in names}
    plus = {k: z[k] + c[k][0] * delta[k] for k in names}
    minus = {k: z[k] - c[k][0] * delta[k] for k in names}
    lp, lm = loss_at(rx.threshold_values(plus)), loss_at(rx.threshold_values(minus))
    out = dict(z)
    for k in names:
        sg = _sign((lp - lm) * delta[k])
        if sg == 0:
            continue
        if sg == c[k][1]:
            c[k][0] = min(STEP[1], c[k][0] * UP)
        elif c[k][1] != 0:
            c[k][0] = max(STEP[0], c[k][0] * DOWN)
        c[k][1] = sg
        out[k] = max(-6.0, min(6.0, z[k] - c[k][0] * sg))
    state["tparams"] = {k: [round(v[0], 4), v[1]] for k, v in c.items()}
    state["threshold_pair"] = {"plus": round(lp, 1), "minus": round(lm, 1)}
    return out
