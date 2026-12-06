"""The owner's picks, as evidence about the solver's term weights (stdlib only).

A pick compares two layouts of one page, each with its term values (demerits: terms.ts evaluate). The model is
Bradley-Terry over the solver's own score: the chance the owner prefers left to right is

    P(left) = sigmoid( beta * sum_t w0_t * exp(theta_t) * (x_right_t - x_left_t) )

w0 the current weights, theta_t how far his picks move term t's weight (as a factor, exp(theta_t)), beta how sharply
the weighted score separates his picks (his noise; it carries no weight of its own: the solver's choice does not
change when every weight is scaled). Prior: theta_t ~ N(0, TAU^2), so with no picks the weights stay where they are,
and a term's weight moves only as far as the picks that differ in it push it; weights stay positive (a demerit never
becomes a merit: that would change the rule, which is the owner's to decide, not a weight). "Same / can't tell" counts
as half a win each way. Fitted by maximum a posteriori (gradient ascent), its uncertainty by the Laplace approximation.
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

TAU = 0.7            # prior sd of log weight factor: a factor of 2 is about one sd
PHI_SD = 2.0         # prior sd of log beta (weak)
EPS = 1e-9


def sig(z: float) -> float:
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    e = math.exp(z)
    return e / (1 + e)


# --------------------------------------------------------------------------------------------------------------
# the pool: variants and picks

def load_pool(root: Path) -> dict:
    """Every page's variants (root/pages/*/variants.json), by page and id."""
    pages = {}
    for f in sorted((root / "pages").glob("*/variants.json")):
        m = json.loads(f.read_text())
        pages[m["id"]] = m
    return pages


def terms_of(pages: dict) -> tuple[list[str], dict[str, float]]:
    base = next(iter(pages.values()))["base_weights"]
    return list(base), base


def load_picks(path: Path) -> list[dict]:
    """The picks, undo records applied (the file is append-only: an undo is a record of its own)."""
    if not path.exists():
        return []
    out: list[dict] = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("undo"):
            out = [p for p in out if p.get("pick") != r["undo"]]
        else:
            out.append(r)
    return out


def delta(pages: dict, terms: list[str], page: str, left: str, right: str) -> list[float] | None:
    """x_right - x_left per term (positive: the right has more demerits, so the terms favour the left); None when
    either has no term values (the Query page's own arrangement)."""
    vs = {v["id"]: v for v in pages[page]["variants"]}
    a, b = vs[left].get("values"), vs[right].get("values")
    if not a or not b:
        return None
    return [float(b.get(t, 0)) - float(a.get(t, 0)) for t in terms]


def rows_of(picks: list[dict], pages: dict, terms: list[str]) -> list[tuple[list[float], float, dict]]:
    """(delta, y, pick) for each pick both sides of which have term values: y 1 left, 0 right, 0.5 same."""
    out = []
    for p in picks:
        if p.get("page") not in pages:
            continue
        d = delta(pages, terms, p["page"], p["left"], p["right"])
        if d is None:
            continue
        y = {"left": 1.0, "right": 0.0, "same": 0.5}[p["choice"]]
        out.append((d, y, p))
    return out


# --------------------------------------------------------------------------------------------------------------
# the fit

def _unpack(z: list[float]) -> tuple[float, list[float]]:
    return z[0], z[1:]


def logpost(z: list[float], X: list[list[float]], Y: list[float], w0: list[float], tau: float = TAU) -> float:
    phi, th = _unpack(z)
    c = [math.exp(phi) * w * math.exp(t) for w, t in zip(w0, th)]
    lp = -phi * phi / (2 * PHI_SD ** 2) - sum(t * t for t in th) / (2 * tau * tau)
    for d, y in zip(X, Y):
        s = sum(ci * di for ci, di in zip(c, d))
        p = min(max(sig(s), EPS), 1 - EPS)
        lp += y * math.log(p) + (1 - y) * math.log(1 - p)
    return lp


def grad(z: list[float], X: list[list[float]], Y: list[float], w0: list[float], tau: float = TAU) -> list[float]:
    phi, th = _unpack(z)
    c = [math.exp(phi) * w * math.exp(t) for w, t in zip(w0, th)]
    g = [-phi / PHI_SD ** 2] + [-t / (tau * tau) for t in th]
    for d, y in zip(X, Y):
        s = sum(ci * di for ci, di in zip(c, d))
        r = y - sig(s)
        g[0] += r * s
        for k, (ci, di) in enumerate(zip(c, d)):
            if di:
                g[k + 1] += r * ci * di
    return g


def fit(X: list[list[float]], Y: list[float], w0: list[float], tau: float = TAU, iters: int = 400) -> list[float]:
    """MAP of (log beta, theta) by gradient ascent with a backtracking step."""
    z = [0.0] * (len(w0) + 1)
    f = logpost(z, X, Y, w0, tau)
    step = 0.1
    for _ in range(iters):
        g = grad(z, X, Y, w0, tau)
        gn = math.sqrt(sum(x * x for x in g))
        if gn < 1e-6:
            break
        while step > 1e-8:
            z2 = [a + step * b for a, b in zip(z, g)]
            f2 = logpost(z2, X, Y, w0, tau)
            if f2 > f:
                z, f = z2, f2
                step *= 1.5
                break
            step *= 0.5
        else:
            break
    return z


def laplace_sd(z: list[float], X, Y, w0, tau: float = TAU) -> list[float]:
    """The posterior sd of each parameter: the diagonal of the inverse of the negative Hessian (finite differences of
    the gradient), by Gauss-Jordan."""
    n = len(z)
    h = 1e-4
    H = []
    for i in range(n):
        zp = list(z); zp[i] += h
        zm = list(z); zm[i] -= h
        gp, gm = grad(zp, X, Y, w0, tau), grad(zm, X, Y, w0, tau)
        H.append([-(a - b) / (2 * h) for a, b in zip(gp, gm)])
    H = [[(H[i][j] + H[j][i]) / 2 for j in range(n)] for i in range(n)]
    A = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(H)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(A[r][col]))
        if abs(A[piv][col]) < 1e-12:
            return [float("nan")] * n
        A[col], A[piv] = A[piv], A[col]
        pv = A[col][col]
        A[col] = [x / pv for x in A[col]]
        for r in range(n):
            if r != col and A[r][col]:
                fct = A[r][col]
                A[r] = [x - fct * y for x, y in zip(A[r], A[col])]
    return [math.sqrt(max(A[i][n + i], 0.0)) for i in range(n)]


def weights_of(z: list[float], w0: list[float]) -> list[float]:
    """The proposed weights: w0 times each term's factor, scaled so their geometric mean is w0's (scale is free)."""
    _, th = _unpack(z)
    w = [a * math.exp(t) for a, t in zip(w0, th)]
    g0 = sum(math.log(a) for a in w0) / len(w0)
    g = sum(math.log(a) for a in w) / len(w)
    return [x * math.exp(g0 - g) for x in w]


def predict(z: list[float], w0: list[float], d: list[float]) -> float:
    phi, th = _unpack(z)
    return sig(sum(math.exp(phi) * w * math.exp(t) * di for w, t, di in zip(w0, th, d)))


# --------------------------------------------------------------------------------------------------------------
# which pair next: where a pick tells most

def info(z: list[float], w0: list[float], d: list[float], tau: float = TAU) -> float:
    """The pick's expected information about the weights (a D-optimal criterion with the prior's spread): p(1-p),
    where the model is least sure, times how far the two layouts differ in the directions the weights are uncertain."""
    phi, th = _unpack(z)
    c = [math.exp(phi) * w * math.exp(t) for w, t in zip(w0, th)]
    s = sum(ci * di for ci, di in zip(c, d))
    p = sig(s)
    spread = sum((ci * di) ** 2 for ci, di in zip(c, d)) * tau * tau
    return p * (1 - p) * spread


def candidates(pages: dict) -> list[tuple[str, str, str]]:
    out = []
    for pid, m in pages.items():
        ids = [v["id"] for v in m["variants"]]
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                out.append((pid, ids[i], ids[j]))
    return out


def next_pair(pages: dict, picks: list[dict], z: list[float] | None, rnd: random.Random,
              hand_every: int = 8) -> tuple[str, str, str] | None:
    """The pair the next pick is most informative on, never one already picked, the pages taken in turn (the page
    least picked first); every `hand_every`th pick, the hand-built page against the current weights' layout, for
    reference (both carry term values on a dashboard, so they count in the fit too)."""
    terms, base = terms_of(pages)
    w0 = [base[t] for t in terms]
    z = z or [0.0] * (len(terms) + 1)
    done = {(p["page"], *sorted([p["left"], p["right"]])) for p in picks}
    per_page = {pid: 0 for pid in pages}
    for p in picks:
        if p["page"] in per_page:
            per_page[p["page"]] += 1
    order = sorted(pages, key=lambda pid: (per_page[pid], rnd.random()))
    for pid in order:
        ids = [v["id"] for v in pages[pid]["variants"]]
        if len(picks) % hand_every == hand_every - 1 and "hand" in ids:
            ref = "v00" if "v00" in ids else ids[0]
            if (pid, *sorted(["hand", ref])) not in done:
                return (pid, "hand", ref)
        best, bv = None, -1.0
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                key = (pid, *sorted([ids[i], ids[j]]))
                if key in done:
                    continue
                d = delta(pages, terms, pid, ids[i], ids[j])
                v = info(z, w0, d) if d is not None else 0.01
                v *= 1 + 0.05 * rnd.random()      # (ties broken at random)
                if v > bv:
                    best, bv = (pid, ids[i], ids[j]), v
        if best:
            return best
    return None
