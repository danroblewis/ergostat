"""Each flow's law and the stocks run forward by them (the layered baseline's prediction).

**A law** says how much a flow moves in the next step from what is known at the end of this one: a constant, and the
features forward selection keeps (``SELECT``) by the error on the newest ``VALIDATE`` of the training steps: the level of
the stock it drains (an outflow in proportion to what is there), any other stock's level (laws across projections:
service as idle agents allow), its own last count and recent mean, its time-of-day profile (a daily cycle of
arrivals, from the training days), and for a loop's valve the loop's sensor at the loop's lag and the setpoint handed
to it (the loop as a law). Each fitted by least squares (``leastsq.solve``) on the steps up to the cut, never after.

**The stocks run forward** (``Predictor``): each step every flow's law, an outflow never more than is there, the stocks
moved by their flows (they conserve by construction). How far the laws' forecast is trusted is calibrated per stock
and per step ahead on the newest training steps (``alpha``, 0 to 1: 0 is persistence), in each half of them, the
smaller taken: a law that does not beat holding the level in both is not used to move it. Persistence is the floor every layer must beat (the bench's skill 0).

Bounded: the steps are cut to the newest ``MOST`` before the cut; the features are sums kept per step."""

from __future__ import annotations

import math

from . import stats
from .record import Record, binned

VALIDATE = 0.3          # the newest share of the training steps that choose the features and calibrate the forecast
SELECT = 4              # features a law keeps at most, beside its constant
MOST = 4000             # training steps at most (the newest): bounded, however long the record
GAIN = 0.01             # a feature kept when it takes this share off the validation error
MARGIN = 0.02           # a forecast used only where it beats persistence by this share of its error, in both halves
DAY = 86400.0


class Grid:
    """The record cut into steps of ``step`` seconds from its first event: each stock's level at each step's end and
    each flow's amount in each step."""

    def __init__(self, rec: Record, model: dict, step: float):
        self.rec, self.step, self.model = rec, step, model
        self.t0 = rec.t0
        self.n = max(1, int(math.ceil((rec.t1 - rec.t0) / step)))
        self.ntrain = max(0, int((rec.cut - rec.t0) // step))
        self.lo = max(0, self.ntrain - MOST)
        self.levels = {s: x["series"].grid(self.t0, step, self.n) for s, x in model["stocks"].items()}
        self.counts = {f: binned(x["times"], x.get("qty"), self.t0, step, self.n) for f, x in model["flows"].items()}

    def end(self, b: int) -> float:
        return self.t0 + (b + 1) * self.step

    def level(self, s: str, b: int) -> float:
        """A stock's level at the end of step ``b``, past the grid's end read off the events (the same events)."""
        if 0 <= b < self.n:
            return self.levels[s][b]
        return self.model["stocks"][s]["series"].at(self.end(b))

    def count(self, f: str, b: int) -> float:
        if 0 <= b < self.n:
            return self.counts[f][b]
        x = self.model["flows"][f]
        a, z = self.end(b) - self.step, self.end(b)
        return sum((x["qty"][i] if x.get("qty") else 1.0) for i, t in enumerate(x["times"]) if a <= t < z)


def _profile(g: Grid, f: str) -> list[float] | None:
    """A flow's mean amount by time of day (a slot a step long), from the training steps; None under 1.5 days."""
    if g.step >= DAY / 4 or (g.ntrain - g.lo) * g.step < 1.5 * DAY:
        return None
    slots = max(1, int(round(DAY / g.step)))
    tot, cnt = [0.0] * slots, [0] * slots
    for b in range(g.lo, g.ntrain):
        k = int(((g.end(b) - g.step / 2) % DAY) // g.step) % slots
        tot[k] += g.counts[f][b]
        cnt[k] += 1
    return [tot[k] / cnt[k] if cnt[k] else 0.0 for k in range(slots)]


class Law:
    """One flow's law: its features (names) and weights."""

    def __init__(self, flow: str, feats: list[str], w: list[float], sigma: float):
        self.flow, self.feats, self.w, self.sigma = flow, feats, w, sigma

    def rate(self, x: dict) -> float:
        return max(0.0, stats.predict(self.w, [x.get(k, 0.0) for k in self.feats]))


def _candidates(g: Grid, model: dict, f: str) -> dict:
    """The features a flow's law may use, each a function of a step's index (what is known at that step's end)."""
    x = model["flows"][f]
    out = {}
    c = g.counts[f]
    out["own"] = lambda b, c=c: c[b]
    out["own4"] = lambda b, c=c: sum(c[max(0, b - 3):b + 1]) / min(4, b + 1)
    prof = _profile(g, f)
    if prof:
        slots = len(prof)
        out["daily"] = lambda b, p=prof, s=slots: p[int(((g.end(b + 1) - g.step / 2) % DAY) // g.step) % s]
    for s, lv in g.levels.items():
        out[f"level:{s}"] = lambda b, lv=lv: lv[b]
    for lp in model.get("loops", {}).values():
        if f in lp.get("valves", []):
            sv = g.levels.get(lp["sensor"])
            if sv is not None:
                k = max(0, int(round(lp.get("sensor_lag", 0) / g.step)))
                out[f"sensor:{lp['name']}"] = lambda b, sv=sv, k=k: sv[max(0, b - k)]
    return out


def fit_law(g: Grid, model: dict, f: str, lo: int, hi: int, vlo: int, vhi: int) -> Law:
    """A flow's law, its features chosen forward on steps ``vlo..vhi`` with weights from ``lo..hi``, then refitted on
    ``lo..vhi``."""
    cands = _candidates(g, model, f)
    y = g.counts[f]
    names = list(cands)
    cols = {k: [cands[k](b) for b in range(lo, vhi)] for k in names}
    tr = range(0, hi - lo)
    va = range(hi - lo, vhi - lo)
    ty = [y[lo + 1 + i] if lo + 1 + i < g.n else 0.0 for i in range(vhi - lo)]   # the amount in the next step

    def err(keep):
        rows = [[cols[k][i] for k in keep] for i in tr]
        w = stats.fit(rows, [ty[i] for i in tr], 1e-3) if rows else [0.0]
        return sum((ty[i] - max(0.0, stats.predict(w, [cols[k][i] for k in keep]))) ** 2 for i in va)
    keep: list = []
    cur = err(keep)
    while len(keep) < SELECT and cur > 0:
        best = (cur * (1 - GAIN), None)
        for k in names:
            if k in keep:
                continue
            e = err(keep + [k])
            if e < best[0]:
                best = (e, k)
        if best[1] is None:
            break
        keep.append(best[1])
        cur = best[0]
    rows = [[cols[k][i] for k in keep] for i in range(vhi - lo)]
    w = stats.fit(rows, ty, 1e-3) if rows else [stats.mean(ty)]
    res = [ty[i] - max(0.0, stats.predict(w, rows[i])) for i in range(len(ty))]
    return Law(f, keep, w, math.sqrt(stats.mean([r * r for r in res])) if res else 1.0)


class Predictor:
    """The stocks run forward by the flows' laws from any moment, at the step it was fitted for."""

    def __init__(self, rec: Record, model: dict, step: float):
        self.rec, self.model, self.step = rec, model, step
        g = Grid(rec, model, step)
        self.g = g
        n = g.ntrain
        v = g.lo + int((n - g.lo) * (1 - VALIDATE))
        self.ok = n - g.lo >= 12
        flows = [f for f in model["flows"]]
        self.laws: dict = {}
        self.alpha: dict = {}
        if not self.ok:
            return
        early = {f: fit_law(g, model, f, g.lo, max(g.lo + 2, v - (n - v)), max(g.lo + 2, v - (n - v)), v - 1)
                 for f in flows}
        # calibrate on the newest steps with the laws fitted before them
        h = 6
        acc = {s: [[[0.0, 0.0, 0.0] for _ in range(h)] for _ in range(2)] for s in model["stocks"]}
        mid = (v + n - h - 1) // 2
        for b in range(v, n - h - 1):
            got = self._run(early, b, h)
            half = 0 if b < mid else 1
            for s in model["stocks"]:
                base = g.levels[s][b]
                for k in range(h):
                    d = got[s][k] - base
                    a = g.levels[s][b + 1 + k] - base
                    x = acc[s][half][k]
                    x[0] += d * a
                    x[1] += d * d
                    x[2] += a * a

        def alpha(x):
            """The share of the law's forecast taken: least squares, held to 0..1, and 0 unless it beats persistence
            by ``MARGIN`` of its error."""
            num, den, aa = x
            al = max(0.0, min(1.0, num / den)) if den > 0 else 0.0
            sse = aa - 2 * al * num + al * al * den
            return al if aa > 0 and 1 - sse / aa >= MARGIN else 0.0
        # the share each half of the newest steps would take, the smaller (a law trusted only where both agree)
        self.alpha = {s: [min(alpha(acc[s][0][k]), alpha(acc[s][1][k])) for k in range(h)] for s in acc}
        self.laws = {f: fit_law(g, model, f, g.lo, v, v, n - 1) for f in flows}

    def _feats(self, law: Law, cands: dict, b: int, sim: dict) -> dict:
        out = {}
        for k in law.feats:
            if k.startswith("level:"):
                out[k] = sim["levels"].get(k[6:], 0.0)
            elif k.startswith("sensor:"):           # the sensor as it was ``lag`` ago: seen when that is before the
                lp = self.model["loops"][k[7:]]      # origin, else as run forward (never the record after the origin)
                lag = max(0, int(round(lp.get("sensor_lag", 0) / self.step)))
                i = b - lag
                out[k] = self.g.level(lp["sensor"], i) if i <= sim["origin"] else sim["levels"].get(lp["sensor"], 0.0)
            elif k == "own":
                out[k] = sim["last"].get(law.flow, 0.0)
            elif k == "own4":
                hist = sim["hist"].get(law.flow, [])
                out[k] = sum(hist[-4:]) / max(1, len(hist[-4:]))
            else:
                out[k] = cands[law.flow][k](b)            # the time of day: a function of the step alone
        return out

    def _run(self, laws: dict, b: int, h: int, levels: dict | None = None) -> dict:
        """The stocks ``h`` steps on from the end of step ``b`` (the levels there, or ``levels`` given)."""
        g, model = self.g, self.model
        cands = {f: _candidates(g, model, f) for f in laws} if not hasattr(self, "_cands") else self._cands
        self._cands = cands
        sim = {"origin": b, "levels": dict(levels) if levels else {s: g.level(s, b) for s in model["stocks"]},
               "last": {f: g.count(f, b) for f in laws},
               "hist": {f: [g.count(f, i) for i in range(max(0, b - 3), b + 1)] for f in laws}}
        out = {s: [] for s in model["stocks"]}
        flows = model["flows"]
        for k in range(h):
            moved = {f: law.rate(self._feats(law, cands, b + k, sim)) for f, law in laws.items()}
            take: dict = {}
            for f, q in moved.items():
                a = flows[f]["from"]
                if a:
                    take[a] = take.get(a, 0.0) + q
            for f in moved:
                a = flows[f]["from"]
                if a and take[a] > max(0.0, sim["levels"].get(a, 0.0)) and take[a] > 0:
                    moved[f] *= max(0.0, sim["levels"].get(a, 0.0)) / take[a]
            for f, q in moved.items():
                a, z = flows[f]["from"], flows[f]["to"]
                if a:
                    sim["levels"][a] = sim["levels"].get(a, 0.0) - q
                if z:
                    sim["levels"][z] = sim["levels"].get(z, 0.0) + q
                sim["last"][f] = q
                sim["hist"].setdefault(f, []).append(q)
            for s in out:
                out[s].append(sim["levels"].get(s, 0.0))
        return out

    def __call__(self, t_end: float, h: int) -> dict:
        """The stocks at ``t_end + k * step`` for k in 1..h, from the levels the events say at ``t_end``."""
        model = self.model
        now = {s: x["series"].at(t_end) for s, x in model["stocks"].items()}
        if not self.ok or not self.laws:
            return {s: [v] * h for s, v in now.items()}
        b = max(0, int((t_end - self.g.t0) // self.step) - 1)     # the last whole step before t_end
        got = self._run(self.laws, b, h, now)
        out = {}
        for s, v in now.items():
            al = self.alpha.get(s) or [0.0] * h
            out[s] = [v + (al[min(k, len(al) - 1)]) * (got[s][k] - v) for k in range(h)]
        return out


def predictor(rec: Record, model: dict) -> callable:
    """``predict(t_end, h, step)`` for the bench: a ``Predictor`` fitted per step asked for (on the training record)."""
    cache: dict = {}

    def predict(t_end: float, h: int, step: float) -> dict:
        if step not in cache:
            cache[step] = Predictor(rec, model, step)
        return cache[step](t_end, h)
    return predict
