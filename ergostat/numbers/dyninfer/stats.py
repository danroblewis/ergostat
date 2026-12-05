"""Small statistics dyninfer needs: correlation, a least-squares fit (``leastsq.solve``, ridge on all but the bias),
its out-of-sample R², and code lengths in bits. Standard library only."""

from __future__ import annotations

import math
from functools import reduce
from operator import add, mul

from ..leastsq import solve

LN2 = math.log(2.0)


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def var(xs: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / len(xs)


def corr(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    if n < 3:
        return 0.0
    a, b = (a if len(a) == n else a[:n]), (b if len(b) == n else b[:n])
    ma, mb = sum(a) / n, sum(b) / n
    da = [x - ma for x in a]
    db = [x - mb for x in b]
    sab = sum(map(mul, da, db))
    sa = sum([x ** 2 for x in da])
    sb = sum([x ** 2 for x in db])
    return sab / math.sqrt(sa * sb) if sa > 0 and sb > 0 else 0.0


def slope(x: list[float], y: list[float]) -> float:
    n = min(len(x), len(y))
    if n < 2:
        return 0.0
    mx, my = sum(x[:n]) / n, sum(y[:n]) / n
    sxx = sum((x[i] - mx) ** 2 for i in range(n))
    return sum((x[i] - mx) * (y[i] - my) for i in range(n)) / sxx if sxx > 0 else 0.0


def fit(rows: list[list[float]], y: list[float], ridge: float = 1e-6) -> list[float]:
    """Least squares ``y ≈ w·[1, row]`` (the bias free of the ridge)."""
    k = 1 + (len(rows[0]) if rows else 0)
    if rows and len(rows) == len(y):
        # (the normal equations by column: each entry the same products added in the same order, row by row, as the
        # loop below adds them, so the same numbers; a product never made there, of a 0, adds nothing here)
        cols = [[1.0] * len(rows)] + [list(c) for c in zip(*rows)]
        a = [[0.0] * k for _ in range(k)]
        for i in range(k):
            for j in range(i, k):
                a[i][j] = a[j][i] = reduce(add, map(mul, cols[i], cols[j]), 0.0)
        b = [reduce(add, map(mul, c, y), 0.0) for c in cols]
        if all(math.isfinite(v) for v in b) and all(math.isfinite(v) for r in a for v in r):
            return solve(a, b, ridge=ridge * len(y), free=1)
    a = [[0.0] * k for _ in range(k)]
    b = [0.0] * k
    for r, v in zip(rows, y):
        x = [1.0, *r]
        for i in range(k):
            xi = x[i]
            if xi == 0.0:
                continue
            ai = a[i]
            for j in range(k):
                ai[j] += xi * x[j]
            b[i] += xi * v
    n = max(1, len(y))
    return solve(a, b, ridge=ridge * n, free=1)


def predict(w: list[float], row: list[float]) -> float:
    return w[0] + sum(map(mul, w[1:], row))


def sse(w: list[float], rows: list[list[float]], y: list[float]) -> float:
    # (``predict`` inlined: the same terms summed in the same order, so the same number, a third of the time)
    w0, ws = w[0], w[1:]
    return sum([(v - (w0 + sum(map(mul, ws, r)))) ** 2 for r, v in zip(rows, y)])


def oos(rows: list[list[float]], y: list[float], split: float = 0.5, ridge: float = 1e-3) -> dict:
    """Fitted on the first ``split`` of the rows (time order), judged on the rest: the out-of-sample R² against the
    training mean, the weights each half gives (for a sign that holds), and the whole fit's t of each weight."""
    n = len(y)
    k = int(n * split)
    if k < 4 or n - k < 4:
        return {"r2": -1.0, "w": None}
    w1 = fit(rows[:k], y[:k], ridge)
    w2 = fit(rows[k:], y[k:], ridge)
    m = mean(y[:k])
    base = sum((v - m) ** 2 for v in y[k:])
    e = sse(w1, rows[k:], y[k:])
    r2 = 1.0 - e / base if base > 0 else -1.0
    return {"r2": r2, "w1": w1, "w2": w2, "w": fit(rows, y, ridge), "sse": e, "base": base, "n": n - k}


def gauss_bits(err: float, sigma: float, quantum: float = 1.0) -> float:
    """The bits to code a value ``err`` off its prediction, Gaussian of ``sigma``, at resolution ``quantum``."""
    s = max(sigma, quantum / 2.0)
    p = quantum / (s * math.sqrt(2 * math.pi)) * math.exp(-0.5 * (err / s) ** 2)
    return -math.log(max(p, 1e-300)) / LN2 if p < 1.0 else 0.0


def poisson_bits(k: float, mu: float) -> float:
    """The bits to code a count ``k`` by a Poisson of mean ``mu`` (floored: a rate never quite 0)."""
    mu = max(mu, 0.02)
    k = max(0, int(round(k)))
    return -(k * math.log(mu) - mu - math.lgamma(k + 1)) / LN2
