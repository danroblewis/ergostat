"""modelling_kalman's improvement strategy (docs/MODELLING_KALMAN.md): a candidate materialization's structure judged as state
estimation, not once. Everything else (the fold, profiles, keys, joins, drafting, the score, the judge) is projinfer's,
as modelling2 runs it; only how a candidate is decided differs.

Each candidate carries a state vector of four structural parameters, each estimated with its variance (a diagonal
covariance P, the parameters measured independently on each batch):

    fit     the share of the events it reads that it takes with a key (its key's consistency on new events)
    clean   one less the share of those events that are violations (refused, split, merged, rare moves)
    whole   one less the share of its objects breaking a lifecycle constraint (born twice, mid-life, ...)
    saved   the bits an event its fold saves over leaving the event unexplained, scored on held-out time

On every batch of newly sampled events of its families, the candidate's materialization is folded over the batch and the four
measured (``observe``); the measurement's noise R from the batch's size (a share's binomial variance, the bits' 4/n). The
filter is a random walk: predict adds the process noise Q to P (so the estimate can follow slow drift), update moves the
estimate by the gain K = P / (P + R) times the innovation (measured less estimated). The innovation is gated: its
normalised square (NIS, chi-square with as many degrees as parts measured) over the gate's quantile is an outlier batch
and is not learned from; ``drift_after`` outliers in a row is a sustained innovation (drift): P is reset to the prior
and the batch learned from, so the estimate re-acquires the new level at once.

The uncertainty of a candidate is trace(P) over its three shares (dimensionless; the bits are reported, not summed in).
A candidate is decided when its uncertainty is at or under the goal: validated when its estimate passes (fit at least
``fitness``, clean at least ``CLEAN``, whole over ``1 - TOLERANCE``), rejected when it does not. A written one whose
settled estimate stops passing is drifting. Deterministic: nothing here is random.

Standard library only."""

from __future__ import annotations

import math
from statistics import NormalDist

PARTS = ("fit", "clean", "whole", "saved")
SHARES = ("fit", "clean", "whole")
PRIOR = {"fit": (0.5, 0.25), "clean": (0.5, 0.25), "whole": (0.5, 0.25), "saved": (0.0, 16.0)}   # mean, variance
CLEAN = 0.99                 # the least estimated clean share that passes (modelling2: no violation at all)
TOLERANCE = 0.5              # the share of objects breaking a constraint that breaks it (modelling2's TOLERANCE)
BITS_VAR = 4.0               # an event's held-out bits' variance (bits^2): the saved measurement's R is this over n
WARMUP = 1                   # updates before the gate applies (the first batch is always learned from)
WHITE = 0.5                  # |lag-1 autocorrelation| of the normalised innovations under which they are white
KEEP = 8                     # normalised innovations kept a candidate for the whiteness test


def chi2_quantile(p: float, dof: int) -> float:
    """The chi-square quantile (Wilson-Hilferty), dof degrees of freedom."""
    z = NormalDist().inv_cdf(min(max(p, 1e-9), 1 - 1e-12))
    k = max(1, dof)
    return k * (1 - 2 / (9 * k) + z * math.sqrt(2 / (9 * k))) ** 3


def prior() -> dict:
    """A new filter: the prior of each part, no updates yet."""
    return {"x": {k: PRIOR[k][0] for k in PARTS}, "P": {k: PRIOR[k][1] for k in PARTS}, "n": 0, "outliers": 0,
            "run": 0, "drifts": 0, "seen": 0, "nu": [], "nis": None}


def _share(k: float, n: int) -> tuple[float, float]:
    """A share measured as k of n, and its variance (binomial, Jeffreys-smoothed so a perfect batch is not certain)."""
    q = (k + 0.5) / (n + 1)
    return k / n, q * (1 - q) / n


def observe(got: dict) -> tuple[dict, dict]:
    """The measurement ``z`` and its noise ``R`` from a fold of the candidate over a batch (``draft.validate`` with
    ``held``, its ``target`` the batch's events it reads): only the parts the batch could measure."""
    z, R = {}, {}
    n = int(got.get("target") or 0)
    if n > 0:
        z["fit"], R["fit"] = _share(round((got.get("fitness") or 0.0) * n), n)
        if got.get("violations") is not None:
            z["clean"], R["clean"] = _share(max(0, n - int(got["violations"])), n)
    s = got.get("score") or {}
    objs = int(s.get("objects") or 0)
    if objs > 0:
        worst = max((int(v) for v in (s.get("constraints") or {}).values()), default=0)
        z["whole"], R["whole"] = _share(max(0, objs - worst), objs)
    if s.get("events") and s.get("saved") is not None:
        z["saved"], R["saved"] = float(s["saved"]), BITS_VAR / max(1, int(s["events"]))
    return z, R


def step(f: dict, z: dict, R: dict, q: float, gate: float, drift_after: int, rscale: float = 1.0) -> dict:
    """One predict and gated update of filter ``f`` (in place) by measurement ``z`` with noise ``R`` (scaled by
    ``rscale``); process noise ``q`` a share's variance per batch (the bits' sixteen times it). Returns what happened:
    ``learned``, ``gated`` (an outlier batch, not learned from) or ``drift`` (a sustained innovation: P reset, learned)."""
    parts = [k for k in PARTS if k in z]
    if not parts:
        return {"event": "empty", "nis": None}
    for k in PARTS:                                   # predict: a random walk
        f["P"][k] += q * (16.0 if k == "saved" else 1.0)
    S = {k: f["P"][k] + rscale * R[k] for k in parts}
    nu = {k: z[k] - f["x"][k] for k in parts}
    nis = sum(nu[k] ** 2 / S[k] for k in parts)
    limit = chi2_quantile(gate, len(parts))
    event = "learned"
    if f["n"] >= WARMUP and nis > limit:
        f["run"] += 1
        f["outliers"] += 1
        if f["run"] < drift_after:
            f["nis"] = round(nis / len(parts), 4)
            return {"event": "gated", "nis": nis, "limit": limit}
        event = "drift"                               # a sustained innovation: the level moved, re-acquired
        f["drifts"] += 1
        for k in PARTS:
            f["P"][k] = PRIOR[k][1]
        S = {k: f["P"][k] + rscale * R[k] for k in parts}
    f["run"] = 0
    for k in parts:
        K = f["P"][k] / S[k]
        f["x"][k] += K * nu[k]
        f["P"][k] *= (1 - K)
    f["n"] += 1
    f["nis"] = round(nis / len(parts), 4)
    if "fit" in nu:
        f["nu"] = (f["nu"] + [round(nu["fit"] / math.sqrt(S["fit"]), 4)])[-KEEP:]
    return {"event": event, "nis": nis, "limit": limit}


def uncertainty(f: dict) -> float:
    """trace(P) over the shares: the candidate's uncertainty, the stock the diagrams show."""
    return sum(f["P"][k] for k in SHARES)


def white(f: dict) -> bool:
    """Whether its normalised innovations look white: too few to tell, or lag-1 autocorrelation under ``WHITE``."""
    v = f.get("nu") or []
    if len(v) < 4:
        return True
    m = sum(v) / len(v)
    den = sum((a - m) ** 2 for a in v)
    if den <= 1e-12:
        return True
    return abs(sum((v[i] - m) * (v[i + 1] - m) for i in range(len(v) - 1)) / den) < WHITE


def passes(f: dict, fitness: float) -> tuple[bool, str | None]:
    """Whether the estimate passes, and why not."""
    x = f["x"]
    if x["fit"] < fitness:
        return False, f"its estimated fitness {x['fit']:.3f} is under {fitness}"
    if x["clean"] < CLEAN:
        return False, f"its estimated violation share {1 - x['clean']:.3f} is over {1 - CLEAN:.2f}"
    if x["whole"] <= 1 - TOLERANCE:
        return False, f"an estimated {1 - x['whole']:.0%} of its objects break a lifecycle constraint"
    return True, None


def decide(f: dict, fitness: float, goal: float) -> tuple[str | None, str | None]:
    """``validated``, ``rejected`` or None (still estimating: its uncertainty over ``goal``), and why."""
    if uncertainty(f) > goal:
        return None, None
    ok, why = passes(f, fitness)
    return ("validated", None) if ok else ("rejected", why)


def summary(f: dict) -> dict:
    """What a candidate's event says of its filter."""
    return {"estimate": {k: round(v, 4) for k, v in f["x"].items()},
            "variance": {k: round(v, 6) for k, v in f["P"].items()},
            "uncertainty": round(uncertainty(f), 6), "updates": f["n"], "outliers": f["outliers"],
            "drifts": f["drifts"], "nis": f.get("nis"), "white": white(f)}
