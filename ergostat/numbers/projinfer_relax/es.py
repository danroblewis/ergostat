"""Evolution strategies on the relaxed structure (the modelling_evolution_strategies template; the iris model it
comes from: ~/chirp/iris_evolution_strategies).

OpenAI-style, with **mirrored pairs**: each generation draws ``pairs`` directions ``e`` (one standard normal number per
parameter) and scores the structure ``theta + sigma e`` rounds to and the one ``theta - sigma e`` rounds to (their
fitness: minus their loss). The parameters move along each direction by how much better its plus side did than its
minus side::

    theta += alpha / (2 sigma n) * sum_i (F+_i - F-_i) e_i

with the fitnesses shaped to centred ranks first (the generation's 2n fitnesses ranked, in -0.5 .. 0.5), so a step
does not depend on how many bits the sample holds. A pair whose two sides round to structures of one score tells
nothing (``F+ = F-``): the **informative share** is the share of pairs that differ. The **step size** ``sigma`` is held
by a loop (``hold``): while the informative share is under its goal, the perturbations are too small to change the
rounded structure, and ``sigma`` grows by ``GROW``; when nearly every pair differs (over ``CROWDED``) it shrinks by
``SHRINK``. Within bounds, always.

The best rounded structure seen is kept (``best``), and the search is **settled** after ``patience`` generations without
a better one; a new sample (the key search's run on new data) opens it again. Each generation's members and its update
are told to ``emit`` (the template writes them as events of its generation materialization, whose folds give the
generation's mean and standard deviation of fitness).

The thresholds take one mirrored pair a step (``thresholds_step``), each side an inference at those thresholds."""

from __future__ import annotations

import math
import time

from . import relax as rx

SIGMA = (0.05, 6.0)         # the step size's bounds
GROW = 1.3                  # the step size's growth while too few pairs are informative
SHRINK = 0.85               # ... and its shrinking while nearly all are
CROWDED = 0.9               # the informative share over which the step size shrinks


def defaults() -> dict:
    return {"seed": 0, "pairs": 6, "sigma": 1.5, "alpha": 1.0, "generations": 3, "patience": 5, "informative": 0.5,
            "thresholds": 0, "threshold_sigma": 0.5, "threshold_alpha": 0.4, "budget": 20.0}


def _ranks(xs: list[float]) -> list[float]:
    """Centred ranks: the smallest -0.5, the largest 0.5, ties sharing their mean rank."""
    n = len(xs)
    if n < 2:
        return [0.0] * n
    order = sorted(range(n), key=lambda i: xs[i])
    r = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2
        i = j + 1
    return [x / (n - 1) - 0.5 for x in r]


def hold(state: dict, cfg: dict) -> str:
    """The step-size loop: ``sigma`` grown while the informative share is under its goal, shrunk while nearly every pair
    differs. Returns what it did."""
    share = state.get("informative")
    if share is None:
        return "nothing measured"
    s = float(state.get("sigma", cfg["sigma"]))
    if share < cfg["informative"]:
        s2 = min(SIGMA[1], s * GROW)
    elif share > CROWDED:
        s2 = max(SIGMA[0], s * SHRINK)
    else:
        return "held"
    state["sigma"] = round(s2, 4)
    return f"{s:.3g} -> {s2:.3g}"


def improve(R, theta: list[float], state: dict, cfg: dict, deadline: float, curve, rng, emit=None,
            loop: bool = False) -> list[float]:
    """Generations of the method on ``theta`` until ``cfg['generations']`` are run or ``deadline`` passes (at least
    one). ``loop``: the step-size loop run after each generation here (the bench; the template runs it as its own
    block). Keeps ``sigma``, ``informative``, ``gen``, ``best`` and ``stale`` in ``state``."""
    D = len(theta)
    sigma = float(state.get("sigma", cfg["sigma"]))
    n = max(1, int(cfg["pairs"]))
    a = float(cfg["alpha"])
    own_loss = R.loss(R.rounded(theta))
    best = state.get("best_bits")
    if state.get("fresh") or best is None or best_theta_missing(state, R):
        best, state["best_theta"] = own_loss, R.named(theta)
        state["best_bits"], state["stale"] = round(best, 1), 0
    best_theta = R.fill(state["best_theta"])
    if own_loss < best:
        best, best_theta = own_loss, list(theta)
    state.pop("fresh", None)
    ran = 0
    while ran < max(1, int(cfg["generations"])) and (ran == 0 or time.perf_counter() < deadline) and D:
        gen = int(state.get("gen", 0)) + 1
        eps = [[rng.gauss(0.0, 1.0) for _ in range(D)] for _ in range(n)]
        fit = []
        for e in eps:
            plus = R.loss(R.rounded([t + sigma * x for t, x in zip(theta, e)]))
            curve(plus)
            minus = R.loss(R.rounded([t - sigma * x for t, x in zip(theta, e)]))
            curve(minus)
            fit.append((-plus, -minus))
        flat = [f for pm in fit for f in pm]
        shaped = _ranks(flat)
        step = [0.0] * D
        for i, e in enumerate(eps):
            d = shaped[2 * i] - shaped[2 * i + 1]
            if d:
                for j in range(D):
                    step[j] += d * e[j]
        k = a / (2 * sigma * n)
        before = theta
        theta = [rx.clip(t + k * s) for t, s in zip(theta, step)]
        now = R.loss(R.rounded(theta))
        curve(now)
        informative = sum(1 for fp, fm in fit if fp != fm) / n
        mean = sum(flat) / len(flat)
        sd = math.sqrt(sum((f - mean) ** 2 for f in flat) / max(1, len(flat) - 1))
        top = max(flat)
        if -top < best:                                 # (a member better than the mean: kept as the best)
            i = flat.index(top)
            e, sign = eps[i // 2], (1 if i % 2 == 0 else -1)
            cand = [rx.clip(t + sign * sigma * x) for t, x in zip(before, e)]
            if R.loss(R.rounded(cand)) == -top:
                best, best_theta = -top, cand
        if now < best:
            best, best_theta = now, list(theta)
        improved = best < float(state.get("best_bits", math.inf)) - 1e-9
        state["stale"] = 0 if improved else int(state.get("stale", 0)) + 1
        state.update({"gen": gen, "informative": round(informative, 3), "best_bits": round(best, 1),
                      "best_theta": R.named(best_theta), "fitness_mean": round(mean, 1), "fitness_sd": round(sd, 1),
                      "loss": round(now, 1), "step_norm": round(math.sqrt(sum((k * s) ** 2 for s in step)), 4)})
        if emit is not None:
            emit(gen, [{"pair": i, "side": side, "fitness": round(f, 1)} for i, pm in enumerate(fit)
                       for side, f in zip(("plus", "minus"), pm)],
                 {"sigma": round(sigma, 4), "alpha": a, "pairs": n, "informative": round(informative, 3),
                  "fitness_mean": round(mean, 1), "fitness_sd": round(sd, 1), "best": round(-best, 1),
                  "loss": round(now, 1), "step_norm": state["step_norm"], "dims": D})
        if loop:
            hold(state, cfg)
            sigma = float(state.get("sigma", sigma))
        ran += 1
    state["settled"] = int(state.get("stale", 0)) >= int(cfg["patience"])
    return best_theta


def best_theta_missing(state: dict, R) -> bool:
    return not isinstance(state.get("best_theta"), dict)


def thresholds_step(loss_at, z: dict, state: dict, cfg: dict, rng, curve) -> dict:
    """One mirrored pair on the thresholds: each side an inference at ``z +- sigma e``, scored by the loss of the
    structure it chooses; ``z`` moved toward the better side."""
    s = float(cfg["threshold_sigma"])
    names = sorted(z)
    e = {k: rng.gauss(0.0, 1.0) for k in names}
    plus = {k: z[k] + s * e[k] for k in names}
    minus = {k: z[k] - s * e[k] for k in names}
    fp = -loss_at(rx.threshold_values(plus))
    fm = -loss_at(rx.threshold_values(minus))
    d = 0.0 if fp == fm else (1.0 if fp > fm else -1.0)     # (the two members' centred ranks: their difference)
    a = float(cfg["threshold_alpha"])
    out = {k: max(-6.0, min(6.0, z[k] + a / (2 * s) * d * e[k])) for k in names}
    state["threshold_pair"] = {"plus": round(-fp, 1), "minus": round(-fm, 1)}
    return out
