"""A controller as a hybrid event process (insight wave 2, lead 3): how ``loops`` scores a sensor (``loops.HAZARD``).

A sampled, deadbanded, clamped or human controller mostly does nothing; a score charged per record lets persistence
veto it (search-3: the same HPA law -353 bits per record, +70 bits factored). So a candidate law is two parts, scored
apart and added in bits, held out (fitted on the first half of the decisions in time, scored on the second):

- **when it acts** (the hazard): a multinomial logistic for up / none / down on the error ``e = x - sp`` past a fitted
  deadband ``d``: features ``[1, relu(e - d), relu(-e - d)]`` (``sp`` and ``d`` on a small grid);
- **how much** (the size law), fitted on the *uncensored decisions*, never on rows a clamp censors (a level at its
  observed min or max, or an amount as much as a number its record carries allowed: an invite at most the waitlist,
  ``capped``); the velocity form ``pia`` on every such row, not on the moves alone (a rounded integral controller's
  moves are selected on the error: wave2-3-2): ``lin`` (``u = c + k x``, or for an amount ``y = c + k x``), ``pi`` (velocity form
  ``du = c + kp dx + ki x``; setpoint ``-c/ki``: econometrics-3) or ``ratio`` (``u = ceil(u_prev x / sp)``: the HPA);
  each move coded by a **slip mixture**, ``(1 - eps) N(pred, sigma) + eps bg``, ``bg`` the moves' own distribution
  (bayes-3): ``eps`` is the rung signal (about 0: a program; 0.3-0.5: a person).

A law is kept only when it beats, on the held-out half: **persistence** (hazard by intercepts, sizes from ``bg``),
**every single-field copy** (the decision equal to another number its record carries, scored the same way) and a
**circular shift** of the sensor within each object (the law refitted on the shifted sensor; it must beat the best of
``SHIFTS``) (judge-insight-2). A law whose held-out predictions equal some field on ``COPY`` of the rows is a copy,
whatever its gain.

Standard library only."""

from __future__ import annotations

import bisect
import math
import random

from . import stats

LN2 = math.log(2.0)
SHIFTS = 19
COPY = 0.95
DAY, DAY_JITTER = 86400.0, 3600.0        # the shift null's whole days, and how far each moves either way
NEAR = 0.6                               # a field this correlated with the decision is no setpoint of it (``lins``)
SP_GRID = 9
DEADBANDS = (0.0, 0.1, 0.25, 0.5)        # as shares of the sensor's sd
HZ_SP_KEEP = 3                           # setpoints (best without a deadband) whose deadbands are tried


def _relu(v: float) -> float:
    return v if v > 0 else 0.0


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-12:
            continue
        m[c], m[p] = m[p], m[c]
        for r in range(n):
            if r != c and m[r][c] != 0.0:
                f = m[r][c] / m[c][c]
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    return [m[i][n] / m[i][i] if abs(m[i][i]) > 1e-12 else 0.0 for i in range(n)]


def _grouped(feats: list[list[float]], cls: list[int]) -> list[tuple]:
    """The rows alike (the same features, the same class) taken once with their count: ``[(f, c, n)]``. A sensor read
    off a count of objects takes few values, so a hazard's thousand rows are a few dozen; the fit and its bits are the
    same."""
    g: dict = {}
    for f, c in zip(feats, cls):
        k = (tuple(f), c)
        g[k] = g.get(k, 0) + 1
    return [(f, c, n) for (f, c), n in g.items()]


def mlogit(feats: list[list[float]], cls: list[int], w0=None, iters: int = 8, ridge: float = 1e-2) -> list[float]:
    """Multinomial logistic, classes up (+1) and down (-1) against none (0): weights ``[wu..., wd...]``."""
    k = len(feats[0]) if feats else 1
    w = list(w0) if w0 else [0.0] * (2 * k)
    rows = _grouped(feats, cls)
    rk = range(k)
    for _ in range(iters):
        g = [0.0] * (2 * k)
        h = [[0.0] * (2 * k) for _ in range(2 * k)]
        for f, c, n in rows:
            zu = sum(w[i] * f[i] for i in rk)
            zd = sum(w[k + i] * f[i] for i in rk)
            mx = max(0.0, zu, zd)
            eu, ed, e0 = math.exp(zu - mx), math.exp(zd - mx), math.exp(-mx)
            s = eu + ed + e0
            pu, pd = eu / s, ed / s
            yu, yd = (1.0 if c > 0 else 0.0), (1.0 if c < 0 else 0.0)
            au, ad = n * (yu - pu), n * (yd - pd)
            huu, hdd, hud = n * pu * (1 - pu), n * pd * (1 - pd), n * pu * pd
            for i in rk:
                fi = f[i]
                if fi == 0.0:
                    continue
                g[i] += au * fi
                g[k + i] += ad * fi
                hi, hki = h[i], h[k + i]
                for j in rk:
                    ff = fi * f[j]
                    if ff == 0.0:
                        continue
                    hi[j] += huu * ff
                    hki[k + j] += hdd * ff
                    hi[k + j] -= hud * ff
                    hki[j] -= hud * ff
        for i in range(2 * k):
            if i % k:                                   # (ridge on slopes, not intercepts)
                g[i] -= ridge * w[i]
                h[i][i] += ridge
            h[i][i] += 1e-9
        step = _solve(h, g)
        w = [a + max(-5.0, min(5.0, b)) for a, b in zip(w, step)]
        if max(abs(b) for b in step) < 1e-6:
            break
    return w


def mlogit_bits(w: list[float], feats: list[list[float]], cls: list[int], alpha: float = 0.0) -> float:
    """Bits of ``cls`` under the fitted hazard; ``alpha``: a share mixed in uniformly (a class the training half
    never saw, a down-move before the first spike has passed, is not impossible)."""
    k = len(feats[0]) if feats else 1
    rk = range(k)
    tot = 0.0
    for f, c, n in _grouped(feats, cls):
        zu = sum(w[i] * f[i] for i in rk)
        zd = sum(w[k + i] * f[i] for i in rk)
        mx = max(0.0, zu, zd)
        eu, ed, e0 = math.exp(zu - mx), math.exp(zd - mx), math.exp(-mx)
        p = (eu if c > 0 else ed if c < 0 else e0) / (eu + ed + e0)
        tot -= n * math.log(max(1e-300, (1 - alpha) * p + alpha / 3)) / LN2
    return tot


# ---- the rows of one candidate

def rows_of(obj, t, u, x, kind: str, fields: dict | None = None, up=None, xp=None) -> dict:
    """One candidate's decisions in time order: ``obj`` the object of each, ``u`` its decision value, ``x`` the sensor
    as the controller saw it (``None``: unknown), ``kind`` ``level`` (a setting it holds: a desired count) or
    ``amount`` (what one decision moved). ``up``/``xp``: the previous decision and reading of the same object (made
    here when not given). ``fields``: the other numbers each decision record carries (the copies to beat)."""
    n = len(u)
    order = sorted(range(n), key=lambda i: t[i])
    last_u, last_x = {}, {}
    out = {"obj": [], "t": [], "u": [], "x": [], "up": [], "xp": [], "kind": kind,
           "fields": {f: [] for f in (fields or {})}}
    for i in order:
        o = obj[i]
        pu = up[i] if up is not None else last_u.get(o)
        px = xp[i] if xp is not None else last_x.get(o)
        last_u[o], last_x[o] = u[i], x[i]
        if x[i] is None or u[i] is None or (kind == "level" and pu is None):
            continue
        out["obj"].append(o)
        out["t"].append(t[i])
        out["u"].append(float(u[i]))
        out["x"].append(float(x[i]))
        out["up"].append(None if pu is None else float(pu))
        out["xp"].append(None if px is None else float(px))
        for f, v in (fields or {}).items():
            out["fields"][f].append(v[i])
    return out


def _y(r: dict, i: int) -> float:
    return r["u"][i] - r["up"][i] if r["kind"] == "level" else r["u"][i]


def _cls(v: float) -> int:
    return 1 if v > 1e-9 else -1 if v < -1e-9 else 0


def split(r: dict, frac: float = 0.5) -> tuple[list[int], list[int]]:
    n = len(r["u"])
    if not n:
        return [], []
    t0, t1 = r["t"][0], r["t"][-1]
    cut = t0 + frac * (t1 - t0)
    return [i for i in range(n) if r["t"][i] <= cut], [i for i in range(n) if r["t"][i] > cut]


# ---- the size code: a slip mixture around a law's prediction

class SizeCode:
    """Codes a move ``y`` (and a clamped one as censored) given a prediction: ``(1 - eps) N(pred, sigma) + eps bg``."""

    def __init__(self, ys: list[float], integer: bool, lo: float, hi: float, kind: str):
        self.integer, self.lo, self.hi, self.kind = integer, lo, hi, kind
        self.q = 1.0 if integer else max(1e-6, _resolution(ys))
        if integer:
            sup = {}
            for v in ys:
                sup[round(v)] = sup.get(round(v), 0) + 1
            # (each whole move from the least seen less 5 to the most seen plus 5, its count plus a half: held as the
            #  counts seen and the span's ends, never one entry a value of the span (an id's moves, GitHub's, span
            #  billions: the dict held tens of GB))
            self.bg_lo, self.bg_hi = int(min(ys or [0])) - 5, int(max(ys or [0])) + 5
            tot = len(ys) + 0.5 * (self.bg_hi - self.bg_lo + 1)
            self.bg = {v: (n + 0.5) / tot for v, n in sup.items()}
            self.bg_half = 0.5 / tot
            self.bg_floor = 0.5 / tot / 10
        else:
            self.m = stats.mean(ys) if ys else 0.0
            self.s = max(math.sqrt(stats.var(ys)) if len(ys) > 1 else 1.0, self.q)

    def bgp(self, y: float) -> float:
        if self.integer:
            v = round(y)
            return self.bg.get(v, self.bg_half if self.bg_lo <= v <= self.bg_hi else self.bg_floor)
        return max(1e-300, self.q / (self.s * math.sqrt(2 * math.pi)) * math.exp(-0.5 * ((y - self.m) / self.s) ** 2))

    def lawp(self, y: float, pred: float, sigma: float, cens: int = 0) -> float:
        s = max(sigma, self.q / 2)
        if cens > 0:                                        # the output at its ceiling: the law asked for at least it
            return 0.5 * math.erfc((y - self.q / 2 - pred) / (s * math.sqrt(2)))
        if cens < 0:
            return 0.5 * math.erfc((pred - y - self.q / 2) / (s * math.sqrt(2)))
        if self.integer:
            a, b = (y - 0.5 - pred) / (s * math.sqrt(2)), (y + 0.5 - pred) / (s * math.sqrt(2))
            return max(0.0, 0.5 * (math.erf(b) - math.erf(a)))
        return self.q / (s * math.sqrt(2 * math.pi)) * math.exp(-0.5 * ((y - pred) / s) ** 2)


def _resolution(ys: list[float]) -> float:
    vs = sorted({round(v, 9) for v in ys})
    d = [b - a for a, b in zip(vs, vs[1:]) if b - a > 1e-9]
    return min(d) if d else 1.0


def fit_mixture(code: SizeCode, ys: list[float], preds: list[float], cens: list[int]) -> tuple[float, float]:
    """``(sigma, eps)`` by a few EM steps on the training moves."""
    res = sorted(abs(y - p) for y, p, c in zip(ys, preds, cens) if not c)
    sigma = max(code.q / 2, 1.4826 * res[len(res) // 2]) if res else code.q
    eps = 0.2
    for _ in range(25):
        w, num, den = [], 0.0, 0.0
        for y, p, c in zip(ys, preds, cens):
            a = (1 - eps) * code.lawp(y, p, sigma, c)
            b = eps * code.bgp(y)
            r = a / (a + b) if a + b > 0 else 0.0
            w.append(r)
            if not c:
                num += r * (y - p) ** 2
                den += r
        e2 = min(0.95, max(0.005, 1 - sum(w) / max(1, len(w))))
        s2 = max(code.q / 2, math.sqrt(num / den) if den > 0 else sigma)
        done = abs(e2 - eps) < 1e-4 and abs(s2 - sigma) <= 1e-4 * sigma
        eps, sigma = e2, s2
        if done:
            break
    return sigma, eps


def size_bits(code: SizeCode, ys, preds, cens, sigma: float, eps: float) -> float:
    tot = 0.0
    for y, p, c in zip(ys, preds, cens):
        v = (1 - eps) * code.lawp(y, p, sigma, c) + eps * code.bgp(y)
        tot -= math.log(max(v, 1e-300)) / LN2
    return tot


# ---- the size laws

def capped(r: dict) -> list[bool]:
    """Each row whose amount is as much as some number its record carries allowed (an invite is at most the
    waitlist, an admission at most the backlog): censored from above, the law asked for at least that much. A cap is
    a field the amount never exceeds (``COPY`` of the rows) and meets on some of them; an alias is no cap."""
    if "_capped" in r:
        return r["_capped"]
    n = len(r["u"])
    out = [False] * n
    if r["kind"] == "amount":
        for f, vals in r["fields"].items():
            both = [i for i in range(n) if vals[i] is not None]
            if len(both) < 8:
                continue
            under = sum(1 for i in both if r["u"][i] <= vals[i] + 1e-9)
            meet = [i for i in both if abs(r["u"][i] - vals[i]) < 1e-9]
            if under >= COPY * len(both) and 0.05 * len(both) <= len(meet) < COPY * len(both):
                for i in meet:
                    out[i] = True
    r["_capped"] = out
    return out


def _clamp_flags(r: dict, idx: list[int], lo: float, hi: float) -> list[int]:
    if r["kind"] != "level":
        cp = capped(r)
        return [1 if cp[i] and r["u"][i] > 0 else 0 for i in idx]
    return [1 if r["u"][i] >= hi - 1e-9 else -1 if r["u"][i] <= lo + 1e-9 else 0 for i in idx]


def law_fit(r: dict, form: str, train: list[int]) -> dict | None:
    """A size law's parameters from the training decisions that are not censored (the moves, or every one: ``lina``,
    ``pia``)."""
    lo, hi = min(r["u"][i] for i in train), max(r["u"][i] for i in train)
    mv = [i for i in train if _cls(_y(r, i))]
    cp = capped(r)
    free = [i for i in mv if not cp[i]] if r["kind"] != "level" else [i for i in mv if lo + 1e-9 < r["u"][i] < hi - 1e-9]
    if len(free) < 4 and form != "lina":
        return None
    if form in ("lin", "lina"):
        # (lin: on the unclamped moves; lina: on every uncensored decision, a no-move included: an amount the law asked
        #  to be 0, a level it held; the same law, not selected on the error)
        on = free
        if form == "lina":
            on = [i for i in train if not cp[i]] if r["kind"] != "level" else \
                [i for i in train if lo + 1e-9 < r["u"][i] < hi - 1e-9]
            if len(on) < 4:
                return None
        rows = [[r["x"][i]] for i in on]
        ys = [r["u"][i] for i in on] if r["kind"] == "level" else [_y(r, i) for i in on]
        if len({row[0] for row in rows}) < 2:
            return None
        w = stats.fit(rows, ys, 1e-6)
        k = w[1]
        if abs(k) < 1e-12:
            return None
        sp = (lo - w[0]) / k if r["kind"] == "level" else -w[0] / k
        return {"form": form, "w": w, "sp": sp, "sign": 1 if k > 0 else -1}
    if form == "lins":
        # (a setpoint its record carries, moving: a reorder review's target, handed to it by a planner: the law on the
        #  error from it, ``u = c + k (x - f)``, the field the training moves fit best)
        skip = aliases(r) | stale(r)
        best = None
        for f, vals in r["fields"].items():
            if f in skip:
                continue
            on = [i for i in free if vals[i] is not None]
            if len(on) < 4 or len({vals[i] for i in on}) < 2:
                continue
            ys_ = [r["u"][i] if r["kind"] == "level" else _y(r, i) for i in on]
            if len(set(ys_)) > 1 and abs(stats.corr([vals[i] for i in on], ys_)) >= NEAR:
                continue        # (a number that goes with the decision itself is its echo, never its setpoint)
            rows = [[r["x"][i] - vals[i]] for i in on]
            ys = [r["u"][i] for i in on] if r["kind"] == "level" else [_y(r, i) for i in on]
            if len({row[0] for row in rows}) < 2:
                continue
            w = stats.fit(rows, ys, 1e-6)
            if abs(w[1]) < 1e-12:
                continue
            sse = stats.sse(w, rows, ys)
            if best is None or sse < best[0]:
                best = (sse, f, w)
        if best is None:
            return None
        _, f, w = best
        mid = sorted(r["fields"][f][i] for i in train if r["fields"][f][i] is not None)
        mid = mid[len(mid) // 2]
        off = (lo - w[0]) / w[1] if r["kind"] == "level" else -w[0] / w[1]
        return {"form": form, "w": w, "field": f, "sp": mid + off, "sign": 1 if w[1] > 0 else -1}
    if form in ("pi", "pia"):
        if r["kind"] != "level":
            return None
        # (pi: on the unclamped moves; pia: on every row whose decision and previous decision are both unclamped,
        #  econometrics-3's error-correction fit: a rounded controller's moves alone are selected on the error)
        on = free if form == "pi" else [i for i in train if lo + 1e-9 < r["u"][i] < hi - 1e-9
                                         and lo + 1e-9 < r["up"][i] < hi - 1e-9]
        rows = [[r["x"][i] - r["xp"][i], r["x"][i]] for i in on if r["xp"][i] is not None]
        ys = [_y(r, i) for i in on if r["xp"][i] is not None]
        if len(rows) < 5:
            return None
        w = stats.fit(rows, ys, 1e-6)
        ki, kp = w[2], w[1]
        sp = -w[0] / ki if abs(ki) > 1e-9 else None
        s = ki if abs(ki) > 1e-9 else kp
        return {"form": form, "w": w, "sp": sp, "sign": 1 if s > 0 else -1}
    if form == "mult":
        # (a proportional law scaled by what it already has: du = k u_prev (x - sp), the HPA's ratio linearised)
        if r["kind"] != "level":
            return None
        rows = [[r["up"][i] * r["x"][i], r["up"][i]] for i in free]
        ys = [_y(r, i) for i in free]
        if len({round(a, 9) for a, _ in rows}) < 3:
            return None
        w = stats.fit(rows, ys, 1e-6)
        if abs(w[1]) < 1e-12:
            return None
        return {"form": form, "w": w, "sp": -w[2] / w[1], "sign": 1 if w[1] > 0 else -1}
    if form == "ratio":
        if r["kind"] != "level":
            return None
        xs = sorted(r["x"][i] for i in train)
        if xs[0] <= 0 and xs[-1] <= 0:
            return None
        best = None
        cands = sorted({xs[int(q * (len(xs) - 1))] for q in [j / 40 for j in range(1, 40)]} - {0.0})
        for sp in cands:
            hit = sum(1 for i in free if math.ceil(r["up"][i] * r["x"][i] / sp - 1e-9) == r["u"][i])
            if best is None or hit > best[0]:
                best = (hit, sp)
        if best is None or best[0] == 0:
            return None
        return {"form": form, "sp": best[1], "sign": 1, "hits": best[0], "of": len(free)}
    raise ValueError(form)


def law_pred(r: dict, law: dict, i: int) -> float | None:
    """A law's prediction of the move ``y`` at row ``i`` (``None``: it cannot say)."""
    f = law["form"]
    if f == "lins":
        sp = r["fields"][law["field"]][i]
        if sp is None:
            return None
        v = law["w"][0] + law["w"][1] * (r["x"][i] - sp)
        return v - r["up"][i] if r["kind"] == "level" else v
    if f in ("lin", "lina"):
        v = law["w"][0] + law["w"][1] * r["x"][i]
        return v - r["up"][i] if r["kind"] == "level" else v
    if f in ("pi", "pia"):
        if r["xp"][i] is None:
            return None
        return law["w"][0] + law["w"][1] * (r["x"][i] - r["xp"][i]) + law["w"][2] * r["x"][i]
    if f == "mult":
        return law["w"][0] + law["w"][1] * r["up"][i] * r["x"][i] + law["w"][2] * r["up"][i]
    if f == "ratio":
        return math.ceil(r["up"][i] * r["x"][i] / law["sp"] - 1e-9) - r["up"][i]
    raise ValueError(f)


# ---- the hazard

def _hfeats(r: dict, idx: list[int], sp: float, d: float, scale: float) -> list[list[float]]:
    out = []
    for i in idx:
        e = (r["x"][i] - sp) / scale
        out.append([1.0, _relu(e - d), _relu(-e - d)])
    return out


def hazard_fit(r: dict, train: list[int], sp_hint=None) -> dict:
    xs = sorted(r["x"][i] for i in train)
    scale = max(1e-9, math.sqrt(stats.var(xs))) if len(xs) > 1 else 1.0
    sps = {xs[int(q * (len(xs) - 1))] for q in [(j + 0.5) / SP_GRID for j in range(SP_GRID)]}
    for h in ([sp_hint] if isinstance(sp_hint, int | float) else list(sp_hint or [])):
        if h is not None and xs[0] - scale <= h <= xs[-1] + scale:
            sps.add(h)
    cls = [_cls(_y(r, i)) for i in train]
    alpha = 1.0 / (len(train) + 3)
    tried: dict = {}

    def one(sp, d, w0=None):
        if (sp, d) not in tried:
            f = _hfeats(r, train, sp, d, scale)
            w = mlogit(f, cls, w0=w0)
            tried[(sp, d)] = {"sp": sp, "d": d, "w": w, "bits": mlogit_bits(w, f, cls, alpha), "scale": scale,
                              "alpha": alpha}
        return tried[(sp, d)]
    # (the setpoint on its grid with no deadband first, warm-started point to point; then the deadbands at the best
    #  few setpoints: a third of the fits of the whole grid, the same choice nearly always)
    w = None
    for sp in sorted(sps):
        w = one(sp, DEADBANDS[0], w)["w"]
    for x in sorted(tried.values(), key=lambda h: h["bits"])[:HZ_SP_KEEP]:
        for d in DEADBANDS[1:]:
            one(x["sp"], d, x["w"])
    return min(tried.values(), key=lambda h: h["bits"])


def hazard_bits(r: dict, h: dict, idx: list[int]) -> float:
    return mlogit_bits(h["w"], _hfeats(r, idx, h["sp"], h["d"], h["scale"]), [_cls(_y(r, i)) for i in idx],
                       h["alpha"])


def _null_hazard(r: dict, train: list[int]) -> list[float]:
    f = [[1.0] for _ in train]
    return mlogit(f, [_cls(_y(r, i)) for i in train], iters=20, ridge=0.0)


# ---- one candidate, scored

def _code(r: dict, train: list[int]) -> SizeCode:
    ys = [_y(r, i) for i in train if _cls(_y(r, i))]
    integer = all(abs(v - round(v)) < 1e-9 for v in r["u"])
    lo, hi = min(r["u"][i] for i in train), max(r["u"][i] for i in train)
    return SizeCode(ys or [1.0], integer, lo, hi, r["kind"])


def persistence(r: dict, train: list[int], test: list[int]) -> dict:
    code = _code(r, train)
    w = _null_hazard(r, train)
    hb = mlogit_bits(w, [[1.0] for _ in test], [_cls(_y(r, i)) for i in test], 1.0 / (len(train) + 3))
    sb = sum(-math.log(max(code.bgp(_y(r, i)), 1e-300)) / LN2 for i in test if _cls(_y(r, i)))
    return {"bits": hb + sb, "hazard": hb, "size": sb}


def momentum(r: dict, train: list[int], test: list[int]) -> dict | None:
    """The decisions' own momentum, no sensor: each move a line in the object's previous move (a smooth level, a
    schedule's sine, moves much as it last moved), its hazard by intercepts as persistence's. A law of a sensor must
    beat this too, or the sensor only rides the decisions' own pattern (wave2-3-4's clean schedule)."""
    prev, last = [None] * len(r["u"]), {}
    for i, o in enumerate(r["obj"]):
        prev[i] = last.get(o)
        last[o] = _y(r, i)
    tr = [i for i in train if prev[i] is not None and _cls(_y(r, i))]
    if len(tr) < 8:
        return None
    w = stats.fit([[prev[i]] for i in tr], [_y(r, i) for i in tr], 1e-6)
    code = _code(r, train)
    lo, hi = code.lo, code.hi
    sigma, eps = fit_mixture(code, [_y(r, i) for i in tr], [w[0] + w[1] * prev[i] for i in tr],
                             _clamp_flags(r, tr, lo, hi))
    wn = _null_hazard(r, train)
    hb = mlogit_bits(wn, [[1.0] for _ in test], [_cls(_y(r, i)) for i in test], 1.0 / (len(train) + 3))
    te = [i for i in test if _cls(_y(r, i))]
    sb = 0.0
    for i in te:
        if prev[i] is None:
            sb -= math.log(max(code.bgp(_y(r, i)), 1e-300)) / LN2
        else:
            c = _clamp_flags(r, [i], lo, hi)[0]
            v = (1 - eps) * code.lawp(_y(r, i), w[0] + w[1] * prev[i], sigma, c) + eps * code.bgp(_y(r, i))
            sb -= math.log(max(v, 1e-300)) / LN2
    return {"bits": hb + sb, "hazard": hb, "size": sb}


def score_law(r: dict, form: str, train: list[int], test: list[int], h: dict | None = None,
              law: dict | None = None) -> dict | None:
    """A law (form) on this candidate: fitted on ``train``, its held-out bits on ``test`` (hazard + size); ``h``: the
    hazard already fitted (else fitted here, the law's setpoint among its grid)."""
    law = law or law_fit(r, form, train)
    if law is None:
        return None
    code = _code(r, train)
    lo, hi = code.lo, code.hi

    def moves(idx):
        ii = [i for i in idx if _cls(_y(r, i))]
        p = [law_pred(r, law, i) for i in ii]
        keep = [(i, v) for i, v in zip(ii, p) if v is not None]
        return [i for i, _ in keep], [v for _, v in keep]
    tri, trp = moves(train)
    if len(tri) < 4:
        return None
    sigma, eps = fit_mixture(code, [_y(r, i) for i in tri], trp, _clamp_flags(r, tri, lo, hi))
    hr = r
    if law.get("field"):
        # (a setpoint its record carries: when it acts is read off the error from it too, never the level alone)
        f = r["fields"][law["field"]]
        hr = {**r, "x": [x - (f[i] if f[i] is not None else 0.0) for i, x in enumerate(r["x"])]}
        h = hazard_fit(hr, train, 0.0)
    h = h or hazard_fit(r, train, law.get("sp"))
    tei, tep = moves(test)
    missing = [i for i in test if _cls(_y(r, i)) and i not in set(tei)]
    sb = size_bits(code, [_y(r, i) for i in tei], tep, _clamp_flags(r, tei, lo, hi), sigma, eps)
    sb += sum(-math.log(max(code.bgp(_y(r, i)), 1e-300)) / LN2 for i in missing)
    hb = hazard_bits(hr, h, test)
    exact = sum(1 for i, p in zip(tei, tep) if abs(p - _y(r, i)) < 0.5 * code.q) if tei else 0
    return {"form": form, "law": law, "sigma": sigma, "eps": eps, "hazard_sp": h["sp"], "deadband": h["d"] * h["scale"],
            "bits": hb + sb, "hazard": hb, "size": sb, "moves_test": len(tei), "exact_test": exact,
            "moves_train": len(tri), "sizes": len({round(abs(_y(r, i)) / code.q) for i in tri}),
            "sp": law.get("sp"), "sign": law.get("sign")}


def copy_bits(r: dict, f: str, train: list[int], test: list[int]) -> dict | None:
    """The decision as a copy of field ``f`` of its record: the move it predicts is ``f - u_prev`` (a level) or ``f``
    (an amount); hazard: whether that move is nonzero, with a fitted miss rate; size: the slip mixture."""
    vals = r["fields"][f]
    if sum(1 for i in train if vals[i] is not None) < 4:
        return None

    def pred(i):
        v = vals[i]
        if v is None:
            return None
        return v - r["up"][i] if r["kind"] == "level" else v
    code = _code(r, train)
    tr = [(i, pred(i)) for i in train if pred(i) is not None]
    agree = sum(1 for i, p in tr if _cls(p) == _cls(_y(r, i)))
    eta = min(0.99, max(1.0 / (len(tr) + 3), 1 - (agree + 0.5) / (len(tr) + 1)))
    tri = [(i, p) for i, p in tr if _cls(_y(r, i))]
    if len(tri) < 3:
        return None
    lo, hi = code.lo, code.hi
    sigma, eps = fit_mixture(code, [_y(r, i) for i, _ in tri], [p for _, p in tri],
                             _clamp_flags(r, [i for i, _ in tri], lo, hi))
    hb = sb = 0.0
    for i in test:
        p = pred(i)
        y = _y(r, i)
        if p is None:
            hb += 1.6
            if _cls(y):
                sb -= math.log(max(code.bgp(y), 1e-300)) / LN2
            continue
        hb -= math.log((1 - eta) if _cls(p) == _cls(y) else eta / 2) / LN2
        if _cls(y):
            c = _clamp_flags(r, [i], lo, hi)[0]
            v = (1 - eps) * code.lawp(y, p, sigma, c) + eps * code.bgp(y)
            sb -= math.log(max(v, 1e-300)) / LN2
    return {"field": f, "bits": hb + sb, "hazard": hb, "size": sb}


def aliases(r: dict) -> set:
    """Fields equal to the decision itself on ``COPY`` of its rows: the same number written twice in the record (an
    HPA's currentReplicas beside its desiredReplicas, written after it acted). An alias is the decision, so it is
    neither a rival to beat nor an input a law may read (judge-insight-2's clamp read one)."""
    out = set()
    n = len(r["u"])
    for f, vals in r["fields"].items():
        same = sum(1 for i in range(n) if vals[i] is not None and abs(vals[i] - r["u"][i]) < 1e-9)
        if n and same >= COPY * n:
            out.add(f)
    return out


def stale(r: dict) -> set:
    """Fields equal to the previous decision on ``COPY`` of the rows: persistence itself, already the null."""
    out = set()
    rows = [i for i in range(len(r["u"])) if r["up"][i] is not None]
    for f, vals in r["fields"].items():
        same = sum(1 for i in rows if vals[i] is not None and abs(vals[i] - r["up"][i]) < 1e-9)
        if rows and same >= COPY * len(rows):
            out.add(f)
    return out


def is_copy(r: dict, law: dict, test: list[int]) -> str | None:
    """A field the law's held-out predictions (the new value) equal on ``COPY`` of the rows: a copy dressed as a law."""
    pv = []
    for i in test:
        p = law_pred(r, law, i)
        if p is None:
            continue
        pv.append((i, round(p + (r["up"][i] if r["kind"] == "level" else 0.0))))
    if len(pv) < 5:
        return None
    al = aliases(r)
    for f, vals in r["fields"].items():
        if f in al:
            continue
        same = sum(1 for i, p in pv if vals[i] is not None and round(vals[i]) == p)
        if same >= COPY * len(pv):
            return f
    return None


def shifted(r: dict, k_of: dict) -> dict:
    """The sensor rotated by ``k_of[obj]`` places within each object (its own trend kept, its timing broken)."""
    by: dict = {}
    for i, o in enumerate(r["obj"]):
        by.setdefault(o, []).append(i)
    x, xp = list(r["x"]), list(r["xp"])
    for o, ii in by.items():
        k = k_of.get(o, 0) % max(1, len(ii))
        xs = [r["x"][i] for i in ii]
        rot = xs[-k:] + xs[:-k] if k else xs
        for j, i in enumerate(ii):
            x[i] = rot[j]
            xp[i] = rot[j - 1] if j > 0 else None
    return {**r, "x": x, "xp": xp}


FORMS = ("lin", "lina", "lins", "pi", "pia", "mult", "ratio")


def _laws(r: dict, forms, train: list[int], test: list[int]) -> list[dict]:
    fitted = [x for x in (law_fit(r, f, train) for f in forms) if x is not None]
    if not fitted:
        return []
    h = hazard_fit(r, train, [x.get("sp") for x in fitted])
    return [s for s in (score_law(r, x["form"], train, test, h=h, law=x) for x in fitted) if s is not None]


def evaluate(r: dict, forms=FORMS, shifts: int = SHIFTS, seed: int = 0, frac: float = 0.5,
             q: float | None = None) -> dict:
    """Every form on this candidate, held out; the best against persistence, every copy, and the shift null. With ``q``
    (the false discovery rate its p joins) the shifts stop once its p cannot come under ``q`` whatever the rest give
    (Besag and Clifford's sequential stop: ``h`` shifts as strong, the least with ``(1 + h) / (shifts + 1) > q``; its
    p then ``max(h / l, (1 + h) / (shifts + 1))`` after ``l``): it has failed the null already (one shift as strong
    fails it), so more draws change nothing it is judged by."""
    train, test = split(r, frac)
    if len(train) < 8 or len(test) < 8:
        return {"ok": False, "why": "too few decisions", "n": len(r["u"])}
    if not any(law_fit(r, f, train) for f in forms) and any(law_fit(r, f, test) for f in forms):
        # (no law can be fitted on the first half (every decision capped: the waitlist empty all along) but one can on
        #  the second: fitted there, scored on the first, as held out the other way round)
        train, test = test, train
    moves_tr = sum(1 for i in train if _cls(_y(r, i)))
    if moves_tr < 4:
        return {"ok": False, "why": "too few moves", "n": len(r["u"])}
    base = persistence(r, train, test)
    mo = momentum(r, train, test)
    if mo is not None and mo["bits"] < base["bits"]:
        base = mo                                       # (the decisions' own momentum, the stronger null)
    laws = _laws(r, forms, train, test)
    if not laws:
        return {"ok": False, "why": "no law fits", "persistence": base["bits"]}
    best = min(laws, key=lambda s: s["bits"])
    al = aliases(r) | stale(r)
    copies = [c for c in (copy_bits(r, f, train, test) for f in r["fields"] if f not in al) if c is not None]
    bc = min(copies, key=lambda c: c["bits"]) if copies else None
    out = {"n": len(r["u"]), "test": len(test), "moves_test": best["moves_test"], "persistence": base["bits"],
           "law": best, "gain": base["bits"] - best["bits"], "laws": {s["form"]: base["bits"] - s["bits"] for s in laws},
           "copy": bc and {"field": bc["field"], "gain": base["bits"] - bc["bits"]},
           "copy_of": is_copy(r, best["law"], test)}
    rng = random.Random(seed)
    objs = sorted(set(r["obj"]))
    cnt = {o: r["obj"].count(o) for o in objs}
    sg = []
    times: dict = {}
    for o, t in zip(r["obj"], r["t"]):
        times.setdefault(o, []).append(t)
    span = (r["t"][-1] - r["t"][0]) if r["t"] else 0.0
    days = int(span // DAY)
    h_stop = max(1, math.floor(q * (shifts + 1))) if q else None
    stopped = None
    for j in range(shifts):
        if days >= 2 and j % 2:
            # (every other shift by whole days, give or take an hour: a controller and a sensor that only share the
            #  time of day (a schedule that follows the daily cycle demand follows) are no stronger than shifted)
            d = rng.randint(1, days - 1) * DAY + rng.uniform(-DAY_JITTER, DAY_JITTER)
            k_of = {o: max(1, bisect.bisect_left(ts, ts[0] + d % max(1e-9, ts[-1] - ts[0])))
                    for o, ts in times.items()}
        else:
            k_of = {o: rng.randint(max(1, cnt[o] // 5), max(1, 4 * cnt[o] // 5)) for o in objs}
        rs = shifted(r, k_of)
        ss = _laws(rs, forms, train, test)
        sg.append(base["bits"] - min(s["bits"] for s in ss) if ss else -1e9)
        if h_stop is not None and j + 1 < shifts and sum(1 for g in sg if g >= out["gain"]) >= h_stop:
            stopped = j + 1
            break
    out["shift_max"] = max(sg) if sg else None
    out["p"] = (1 + sum(1 for g in sg if g >= out["gain"])) / (len(sg) + 1) if sg else None
    if stopped is not None:
        out["p"] = max(h_stop / stopped, (1 + h_stop) / (shifts + 1))
        out["shifts_run"] = stopped
    out["beats"] = {"persistence": out["gain"] > 0,
                    "copies": bc is None or out["gain"] > base["bits"] - bc["bits"],
                    "shift": not sg or out["gain"] > max(sg),
                    "not_copy": out["copy_of"] is None}
    out["ok"] = all(out["beats"].values())
    return out
