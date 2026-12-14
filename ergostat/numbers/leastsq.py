"""Least squares kept as folds (the modelling_least_squares template's engine, docs/MODELLING_LEAST_SQUARES.md), after
the owner's Iris least-squares model (its normal equations XᵀX and Xᵀy kept as sums of one event each, the solve small,
a regulator on capacity raising the basis's degree only while its goal is missed, ridge λ).

**The normal equations as folds.** A linear model ``y ≈ w·φ(x)`` fitted by ridge least squares has the closed form
``(XᵀX + λI) w = Xᵀy``, and every entry of ``XᵀX`` and ``Xᵀy`` is a sum over the examples. So nothing here keeps the
examples: each one is *folded* into the sums as it arrives (``Normal.add``) and forgotten. The sums are kept for the
largest basis (``FULL``: degree 2, every product of two features); a smaller basis is a prefix of it, so its normal
equations are a corner of the same sums (``Normal.corner``) and raising the capacity never needs the data again.

**The solve** (``solve``): Gaussian elimination with partial pivoting on a matrix of a few dozen rows, in pure Python
(milliseconds). λ is added to the diagonal of every weight but the bias (the first): ridge shrinks, the bias is free.

**The fit's own error** (``Normal.sse``): ``Σ(y - w·φ)² = Σy² - 2 w·Xᵀy + wᵀ XᵀX w``, read off the same sums.

Two uses, one engine:

- stage 1 (``Screen``): a cheap model of what modelling2's validator (the expensive check: each variant compiled,
  folded over the sample and scored on held-out time) says of a candidate materialization, from what the key search already
  knows of it, values only (its objects, events, kinds, states, fields, key, families, links: never a field's name).
  The validator's verdicts are the labels; its prediction is judged before each verdict is folded in (prequential),
  and the check is spared only where the cheap model is sure and has been right (its error share at or under its goal).
- stage 2 (``numbers/lsqdynamics.py``): stocks and flows fitted from the inferred materializations' states over time.

Standard library only; deterministic (the one random choice, which screened candidates are checked anyway, is a hash of
the seed and the candidate)."""

from __future__ import annotations

import hashlib
import math

FULL = 2                    # the largest basis the sums are kept for (degree 2: every product of two features)
LEAST = 12                  # labels folded before the cheap model predicts at all
RECENT = 40                 # the prequential errors its error share is read over (the newest)
JUDGED = 10                 # ... of which this many at least before the share says anything
CLIP = (-0.5, 1.5)          # a prediction of a 0/1 label held to this range (a linear model's output is unbounded)


def basis(raw: list[float], degree: int) -> list[float]:
    """The basis of ``degree``: 1, each feature, then (degree 2) each product of two features (squares included). The
    basis of a lower degree is a prefix of a higher one's, so its sums are a corner of the higher one's."""
    phi = [1.0, *raw]
    if degree >= 2:
        k = len(raw)
        phi += [raw[i] * raw[j] for i in range(k) for j in range(i, k)]
    return phi


def dim(k: int, degree: int) -> int:
    return 1 + k + (k * (k + 1) // 2 if degree >= 2 else 0)


class Normal:
    """The normal equations' sums for a basis of ``k`` features at degree ``FULL``: ``n``, ``XᵀX`` (upper triangle
    kept full for simplicity), ``Xᵀy``, ``Σy²``. Plain lists, so the state is JSON."""

    def __init__(self, k: int, state: dict | None = None):
        self.k = k
        d = dim(k, FULL)
        s = state or {}
        self.n = int(s.get("n", 0))
        self.xtx = s.get("xtx") or [[0.0] * d for _ in range(d)]
        self.xty = s.get("xty") or [0.0] * d
        self.yy = float(s.get("yy", 0.0))

    def state(self) -> dict:
        return {"n": self.n, "xtx": self.xtx, "xty": self.xty, "yy": self.yy}

    def add(self, raw: list[float], y: float, w: float = 1.0) -> None:
        """One example folded into the sums (and forgotten): the whole of a training pass is this."""
        phi = basis(raw, FULL)
        for i, a in enumerate(phi):
            if a == 0.0:
                continue
            row = self.xtx[i]
            wa = w * a
            for j, b in enumerate(phi):
                row[j] += wa * b
            self.xty[i] += wa * y
        self.yy += w * y * y
        self.n += 1

    def corner(self, degree: int) -> tuple[list[list[float]], list[float]]:
        d = dim(self.k, degree)
        return [r[:d] for r in self.xtx[:d]], self.xty[:d]

    def sse(self, w: list[float], degree: int) -> float:
        a, b = self.corner(degree)
        quad = sum(w[i] * sum(a[i][j] * w[j] for j in range(len(w))) for i in range(len(w)))
        return max(0.0, self.yy - 2 * sum(x * y for x, y in zip(w, b)) + quad)


def solve(a: list[list[float]], b: list[float], ridge: float = 0.0, free: int = 1) -> list[float]:
    """``(A + λI) w = b``, λ on every diagonal entry but the first ``free`` (the bias): Gaussian elimination with
    partial pivoting. A singular direction (a feature never seen) gets weight 0."""
    n = len(b)
    m = [list(map(float, a[i])) + [float(b[i])] for i in range(n)]
    for i in range(free, n):
        m[i][i] += ridge
    scale = max((abs(m[i][i]) for i in range(n)), default=1.0) or 1.0
    piv = []
    for col in range(n):
        r = max(range(col, n), key=lambda i: abs(m[i][col]))
        if abs(m[r][col]) <= 1e-12 * scale:
            piv.append(False)
            continue
        m[col], m[r] = m[r], m[col]
        piv.append(True)
        p = m[col][col]
        for i in range(col + 1, n):
            f = m[i][col] / p
            if f:
                mi, mc = m[i], m[col]
                for j in range(col, n + 1):
                    mi[j] -= f * mc[j]
    w = [0.0] * n
    for i in range(n - 1, -1, -1):
        if not piv[i]:
            continue
        w[i] = (m[i][n] - sum(m[i][j] * w[j] for j in range(i + 1, n))) / m[i][i]
    return w


def dot(w: list[float], phi: list[float]) -> float:
    return sum(a * b for a, b in zip(w, phi))


# ---- stage 1: the screen, a cheap model of the validator's verdict

RAW = ("objects", "events", "per-object", "kinds", "states", "fields", "key-fields", "families", "links", "state-field")


def features(x: dict) -> list[float]:
    """A candidate's features, values only (counts the key search found; never a field's or a type's name): log2 of
    its objects and events and of events an object, its kinds of event, states, fields, key fields, families (source
    and type), links to other kinds, and whether a field holds its state."""
    items = max(0, int(x.get("items") or 0))
    events = max(0, int(x.get("events") or 0))
    lg = lambda v: math.log2(1 + max(0.0, float(v)))      # noqa: E731
    return [lg(items), lg(events), lg(events / max(1, items)), lg(len(x.get("kinds") or [])),
            lg(len(x.get("states") or [])), lg(len(x.get("fields") or [])), float(len(x.get("key") or [])),
            float(len(x.get("families") or [])), float(len(x.get("links") or [])), 1.0 if x.get("state_path") else 0.0]


class Screen:
    """The cheap model and its regulator, as one JSON state: the sums, the degree (the capacity the regulator raises),
    the weights solved from the sums at that degree and the label count they were solved at, the newest prequential
    errors (each verdict predicted before it was folded in), and the counts the template's sensors read."""

    def __init__(self, state: dict | None = None):
        s = state or {}
        self.normal = Normal(len(RAW), s.get("normal"))
        self.degree = int(s.get("degree", 1))
        self.weights = s.get("weights")
        self.solved = int(s.get("solved", 0))
        self.recent = list(s.get("recent") or [])
        self.counts = dict(s.get("counts") or {})
        self.history = list(s.get("history") or [])

    def state(self) -> dict:
        return {"normal": self.normal.state(), "degree": self.degree, "weights": self.weights, "solved": self.solved,
                "recent": self.recent[-RECENT:], "counts": self.counts, "history": self.history[-50:]}

    def bump(self, k: str, by: int = 1) -> None:
        self.counts[k] = self.counts.get(k, 0) + by

    def stale(self) -> bool:
        """The sums moved past the ones the weights were solved from (the data-version gate)."""
        return self.normal.n >= LEAST and (self.weights is None or self.solved != self.normal.n
                                           or len(self.weights) != dim(len(RAW), self.degree))

    def solve(self, ridge: float) -> bool:
        if self.normal.n < LEAST:
            return False
        a, b = self.normal.corner(self.degree)
        self.weights = solve(a, b, ridge)
        self.solved = self.normal.n
        return True

    def predict(self, x: dict) -> float | None:
        if not self.weights or len(self.weights) != dim(len(RAW), self.degree):
            return None
        y = dot(self.weights, basis(features(x), self.degree))
        return max(CLIP[0], min(CLIP[1], y))

    def learn(self, x: dict, y: float) -> float | None:
        """One verdict: predicted first (its error kept, prequential), then folded into the sums."""
        got = self.predict(x)
        if got is not None:
            self.recent.append(int((got >= 0.5) != (y >= 0.5)))
            self.recent = self.recent[-RECENT:]
        self.normal.add(features(x), y)
        self.bump("labels")
        return got

    def error(self) -> float | None:
        """The share of the newest verdicts the cheap model got wrong before it saw them (None: too few yet)."""
        if len(self.recent) < JUDGED:
            return None
        return sum(self.recent) / len(self.recent)

    def good(self, target: float) -> bool:
        e = self.error()
        return e is not None and e <= target

    def rmse(self) -> float | None:
        if not self.weights or self.solved < LEAST:
            return None
        return math.sqrt(self.normal.sse(self.weights, self.degree) / max(1, self.normal.n))

    def escalate(self, target: float, top: int = FULL) -> str | None:
        """The regulator: while the goal is missed (the error share over ``target``), the basis's degree raised one
        step and solved again from the same sums (the newest errors cleared: the new capacity is judged afresh); at the
        top degree it rests, exhausted, sparing nothing (every candidate checked). None: nothing to do."""
        e = self.error()
        if e is None or e <= target:
            return None
        if self.degree >= top:
            if self.counts.get("exhausted") != self.normal.n:
                self.counts["exhausted"] = self.normal.n
                self.history.append({"at": self.normal.n, "degree": self.degree, "error": round(e, 4), "to": "exhausted"})
            return "exhausted"
        self.degree += 1
        self.recent = []
        self.weights = None
        self.history.append({"at": self.normal.n, "degree": self.degree, "error": round(e, 4), "to": "raised"})
        return "raised"


def checked_anyway(seed: int, ident: str, events: int, rate: float) -> bool:
    """Whether a candidate the cheap model would spare is checked anyway (an audit, so labels keep coming where it is
    sure): a hash of the seed, the candidate and its evidence under ``rate``; deterministic given the seed."""
    if rate <= 0:
        return False
    h = hashlib.sha256(f"{seed}|{ident}|{events}".encode()).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF < rate
