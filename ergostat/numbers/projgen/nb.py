"""Naive Bayes over event signatures, held as sufficient statistics and learned by folding.

Each kind (a class: a candidate kind of object, or ``none``: the events of no object) keeps its weight ``n``, each
token's weight (multinomial over the tokens an event holds, Laplace-smoothed by ``ALPHA``), the total of its tokens,
and per dense feature Σw, Σw·x and Σw·x² over the events that have it (a Gaussian, its variance floored by ``floor``,
as sklearn's var_smoothing; a feature an event lacks, the time since its object's last event when it is the first,
is left out of both learning and scoring). Learning is ``fold(tokens, dense, kind, w)``; a negative ``w`` takes an
event back out exactly (unlearning), and a fraction learns it again harder (reweighting). The features are
independent given the kind: the naive assumption.

``plausible``: an event's squared distance from its own kind's Gaussian (d2 = Σ (x − mean)² / var) under ``limit``
(iris_naive_bayes's test, on the dense features only). A kind is many kinds of event, so it warms up for each: an
event of a family the kind has learned fewer than ``WARM`` of is plausible whatever its distance."""

from __future__ import annotations

import math

ALPHA = 0.5                 # Laplace smoothing of a token's count
WARM = 5                    # events of its family a kind has learned under this: any event of it is plausible
TOKENS = 4000               # tokens kept a kind at most (past this, the lightest are dropped)


class NB:
    def __init__(self, dim: int, floor: float = 0.05, state: dict | None = None):
        self.dim, self.floor = dim, floor
        s = state or {}
        self.k: dict = s.get("k") or {}           # kind -> {"n", "tok": {t: w}, "T", "s0", "s1", "s2": [dim]}
        self.seen: set = {t for c in self.k.values() for t in c["tok"]}

    def state(self) -> dict:
        return {"k": self.k}

    def fold(self, toks: list[str], x: list, kind: str, w: float = 1.0) -> None:
        d = self.dim
        c = self.k.setdefault(kind, {"n": 0.0, "tok": {}, "T": 0.0, "s0": [0.0] * d, "s1": [0.0] * d,
                                     "s2": [0.0] * d})
        c["n"] = round(c["n"] + w, 9)
        c["T"] = round(c["T"] + w * len(toks), 9)
        for t in toks:
            v = round(c["tok"].get(t, 0.0) + w, 9)
            if v <= 1e-9:
                c["tok"].pop(t, None)
            else:
                c["tok"][t] = v
                self.seen.add(t)
        for i, xi in enumerate(x):
            if xi is None:
                continue
            c["s0"][i] = round(c["s0"][i] + w, 9)
            c["s1"][i] += w * xi
            c["s2"][i] += w * xi * xi
        if len(c["tok"]) > TOKENS:
            for t, _ in sorted(c["tok"].items(), key=lambda kv: kv[1])[:len(c["tok"]) - TOKENS]:
                c["tok"].pop(t)
        if c["n"] <= 1e-9:
            self.k.pop(kind)

    def kinds(self) -> list[str]:
        return sorted(k for k, c in self.k.items() if c["n"] > 1e-9)

    def gauss(self, c: dict) -> tuple[list, list]:
        mean, var = [], []
        for s0, s1, s2 in zip(c["s0"], c["s1"], c["s2"], strict=True):
            if s0 <= 1e-9:
                mean.append(None)
                var.append(None)
                continue
            m = s1 / s0
            mean.append(m)
            var.append(max(0.0, s2 / s0 - m * m) + self.floor)
        return mean, var

    def loglik(self, toks: list[str], x: list, kind: str) -> float:
        c = self.k[kind]
        den = math.log(c["T"] + ALPHA * max(1, len(self.seen)))
        ll = sum(math.log(c["tok"].get(t, 0.0) + ALPHA) - den for t in toks)
        mean, var = self.gauss(c)
        for xi, m, v in zip(x, mean, var, strict=True):
            if xi is None:
                continue
            if m is None:                              # (never seen with this feature: the floor's width about 0)
                m, v = 0.0, 1.0
            ll += -0.5 * (math.log(2 * math.pi * v) + (xi - m) ** 2 / v)
        return ll

    def posterior(self, toks: list[str], x: list) -> dict:
        ks = self.kinds()
        if not ks:
            return {}
        total = sum(self.k[k]["n"] for k in ks)
        lp = {k: math.log((self.k[k]["n"] + 1) / (total + len(ks))) + self.loglik(toks, x, k) for k in ks}
        top = max(lp.values())
        z = sum(math.exp(v - top) for v in lp.values())
        return {k: math.exp(v - top) / z for k, v in lp.items()}

    def d2(self, x: list, kind: str) -> float:
        """The event's squared distance from the kind's Gaussian, over the features both have."""
        c = self.k.get(kind)
        if c is None:
            return float("inf")
        mean, var = self.gauss(c)
        return sum((xi - m) ** 2 / v for xi, m, v in zip(x, mean, var, strict=True) if xi is not None and m is not None)

    def plausible(self, toks: list[str], x: list, kind: str, limit: float) -> tuple[bool, float]:
        c = self.k.get(kind)
        fam = next((t for t in toks if t.startswith("f=")), None)
        if c is None or (c["tok"].get(fam, 0.0) if fam else c["n"]) < WARM:
            return True, 0.0
        d = self.d2(x, kind)
        return d <= limit, d
