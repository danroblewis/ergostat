"""Gaussian discriminant analysis over event signatures, as a ladder of rungs (iris_lda's), held as sufficient
statistics and learned by folding.

Each kind keeps its weight n, Σw·x and Σw·xxᵀ over the event's vector: the dense features (``features.DIM``) and a
seeded random code of its categorical tokens (its family, the kinds of object it names: each token a fixed ±1 vector
of ``CODE`` numbers, so that a categorical value becomes a direction a linear boundary can use). The rungs:

| rung | model | covariance used for kind k |
|---|---|---|
| 0 | nearest mean | the pooled covariance's mean variance × I (shared and spherical) |
| 1 | LDA | the pooled within-kind covariance W (shared) |
| 2, 3, 4 | RDA (Friedman), α = 0.25, 0.5, 0.75 | α·Σ_k + (1 − α)·W |
| 5 | QDA | Σ_k, the kind's own |

Every covariance gets ``ridge``·I (regularisation). A kind scores log prior − ½ log|Σ| − ½ Mahalanobis² (a Cholesky
factor each, made once a model version); the posterior is their softmax."""

from __future__ import annotations

import hashlib
import math

from .features import DIM

CODE = 6                    # numbers of each token's random code
ALPHAS = {0: None, 1: 0.0, 2: 0.25, 3: 0.5, 4: 0.75, 5: 1.0}
TOP = 5
METHOD = {0: "nearest mean", 1: "LDA", 2: "RDA 0.25", 3: "RDA 0.5", 4: "RDA 0.75", 5: "QDA"}


def code(token: str, seed: int) -> list[float]:
    h = hashlib.sha256(f"{seed}\x1f{token}".encode()).digest()
    return [1.0 if h[i] & 1 else -1.0 for i in range(CODE)]


def vector(toks: list[str], dense: list[float], seed: int) -> list[float]:
    v = [0.0] * CODE
    cat = [t for t in toks if t.startswith(("f=", "o="))]
    for t in cat:
        for i, x in enumerate(code(t, seed)):
            v[i] += x
    s = math.sqrt(len(cat)) if cat else 1.0
    return [0.0 if x is None else x for x in dense] + [x / s for x in v]


def cholesky(a: list[list[float]]) -> list[list[float]] | None:
    n = len(a)
    L = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            s = a[i][j] - sum(L[i][k] * L[j][k] for k in range(j))
            if i == j:
                if s <= 0:
                    return None
                L[i][i] = math.sqrt(s)
            else:
                L[i][j] = s / L[j][j]
    return L


def maha(L: list[list[float]], d: list[float]) -> float:
    n = len(d)
    y = [0.0] * n
    for i in range(n):
        y[i] = (d[i] - sum(L[i][k] * y[k] for k in range(i))) / L[i][i]
    return sum(v * v for v in y)


class DA:
    def __init__(self, seed: int = 1, ridge: float = 0.01, state: dict | None = None):
        self.seed, self.ridge = seed, ridge
        self.D = DIM + CODE
        s = state or {}
        self.k: dict = s.get("k") or {}            # kind -> {"n", "s1": [D], "s2": [D*D]}
        self.rung: int = int(s.get("rung") or 0)
        self._fit = None

    def state(self) -> dict:
        return {"k": self.k, "rung": self.rung}

    def fold(self, toks: list[str], dense: list[float], kind: str, w: float = 1.0) -> None:
        x = vector(toks, dense, self.seed)
        D = self.D
        c = self.k.setdefault(kind, {"n": 0.0, "s1": [0.0] * D, "s2": [0.0] * (D * D)})
        c["n"] = round(c["n"] + w, 9)
        for i in range(D):
            c["s1"][i] += w * x[i]
            wi = w * x[i]
            row = i * D
            for j in range(D):
                c["s2"][row + j] += wi * x[j]
        if c["n"] <= 1e-9:
            self.k.pop(kind)
        self._fit = None

    def kinds(self) -> list[str]:
        return sorted(k for k, c in self.k.items() if c["n"] > 1e-9)

    def _scatter(self, c: dict) -> tuple[list[float], list[list[float]]]:
        """The kind's mean and its scatter (Σ(x − mean)(x − mean)ᵀ)."""
        D, n = self.D, c["n"]
        mean = [s / n for s in c["s1"]]
        S = [[c["s2"][i * D + j] - n * mean[i] * mean[j] for j in range(D)] for i in range(D)]
        return mean, S

    def fit(self, rung: int | None = None) -> dict:
        """Each kind's mean, Cholesky factor and log-determinant at the rung (the model's own when None)."""
        rung = self.rung if rung is None else rung
        if self._fit is not None and self._fit[0] == rung:
            return self._fit[1]
        D = self.D
        ks = self.kinds()
        sc = {k: self._scatter(self.k[k]) for k in ks}
        N = sum(self.k[k]["n"] for k in ks)
        W = [[0.0] * D for _ in range(D)]
        for k in ks:
            S = sc[k][1]
            for i in range(D):
                for j in range(D):
                    W[i][j] += S[i][j]
        dof = max(1.0, N - len(ks))
        W = [[W[i][j] / dof for j in range(D)] for i in range(D)]
        out = {}
        total = N + len(ks)
        for k in ks:
            n = self.k[k]["n"]
            mean, S = sc[k]
            if rung == 0:
                s2 = sum(W[i][i] for i in range(D)) / D
                C = [[(s2 if i == j else 0.0) for j in range(D)] for i in range(D)]
            else:
                a = ALPHAS[rung] if n >= 2 else 0.0
                own = [[S[i][j] / max(1.0, n - 1) for j in range(D)] for i in range(D)]
                C = [[a * own[i][j] + (1 - a) * W[i][j] for j in range(D)] for i in range(D)]
            for i in range(D):
                C[i][i] += self.ridge
            L = cholesky(C)
            r = self.ridge
            while L is None and r < 1e6:
                r *= 10
                L = cholesky([[C[i][j] + (r if i == j else 0.0) for j in range(D)] for i in range(D)])
            if L is None:
                continue
            out[k] = {"mean": mean, "L": L, "logdet": 2 * sum(math.log(L[i][i]) for i in range(D)),
                      "prior": math.log((n + 1) / total)}
        self._fit = (rung, out)
        return out

    def scores(self, toks: list[str], dense: list[float], rung: int | None = None) -> dict:
        x = vector(toks, dense, self.seed)
        f = self.fit(rung)
        return {k: g["prior"] - 0.5 * g["logdet"] - 0.5 * maha(g["L"], [a - b for a, b in zip(x, g["mean"], strict=True)])
                for k, g in f.items()}

    def posterior(self, toks: list[str], dense: list[float], rung: int | None = None) -> dict:
        s = self.scores(toks, dense, rung)
        if not s:
            return {}
        top = max(s.values())
        z = sum(math.exp(v - top) for v in s.values())
        return {k: math.exp(v - top) / z for k, v in s.items()}

    def d2(self, toks: list[str], dense: list[float], kind: str) -> float:
        g = self.fit().get(kind)
        if g is None:
            return float("inf")
        x = vector(toks, dense, self.seed)
        return maha(g["L"], [a - b for a, b in zip(x, g["mean"], strict=True)])
