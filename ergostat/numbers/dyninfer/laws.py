"""Each flow's law and the stocks run forward by them (the layered baseline's prediction).

**A law** says how much a flow moves in the next step from what is known at the end of this one: a constant, and the
features forward selection keeps (``SELECT``) by the error on the newest ``VALIDATE`` of the training steps: the level of
the stock it drains (an outflow in proportion to what is there), any other stock's level (laws across materializations:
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
        # (a cut past the record's last event trains on every step the grid has, never on steps past its end: a short
        #  record cut at the present ran the training range off the grid, IndexError)
        self.ntrain = max(0, min(self.n, int((rec.cut - rec.t0) // step)))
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
    gt = x.get("gate")
    if gt and gt.get("stock") in g.levels and x["from"] in g.levels:
        sl, gl = g.levels[x["from"]], g.levels[gt["stock"]]
        out["gate"] = lambda b, sl=sl, gl=gl, gt=gt: sl[b] * gate_value(gt, gl[b])
    for lp in model.get("loops", {}).values():
        if f in lp.get("valves", []):
            sens = lp["sensor"]
            if isinstance(sens, list | tuple):          # a sum of stocks (a stock cut in two, read whole)
                parts = [g.levels[s] for s in sens if s in g.levels]
                sv = [sum(v) for v in zip(*parts)] if parts else None
            else:
                sv = g.levels.get(sens)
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
            elif k == "gate":                          # (a gated outflow: its source while its gate is open)
                x = self.model["flows"][law.flow]
                gt = x["gate"]
                out[k] = sim["levels"].get(x["from"], 0.0) * gate_value(gt, sim["levels"].get(gt["stock"], 0.0))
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


DRIVERS = 2             # stocks a flow's law names at most beside the one it drains


def drivers(rec: Record, model: dict, step: float, only: set | None = None) -> None:
    """Each flow's drivers (``flow["drivers"]``): the stocks other than its source whose level its law needs (service
    as idle agents allow, admissions as slots free up; an input from outside has none: it is a disturbance), chosen
    forward by the error on the newest ``VALIDATE`` of the
    training steps beside what every law has (its source's level, its own recent amount, its time of day, its loops'
    sensors), at most ``DRIVERS``, each kept only when it takes ``GAIN`` off that error in both folds: trained on the
    oldest steps and judged on the newest, and trained on the newest and judged on the oldest (a driver is a causal
    claim; one that helps only one way round is chance). They are structure: the joint score (``bits``) fits a law's
    weights, never its terms. ``only``: these flows' drivers chosen, the others' kept. A loop's path is never closed
    for it here: whether its valves reach its sensor is a test of the loop (``claims.closure``), and a driver added
    because a loop needs it would make every loop pass it."""
    g = Grid(rec, model, step)
    n = g.ntrain
    if n - g.lo < 12:
        for f, x in model["flows"].items():
            if only is None or f in only:
                x.setdefault("drivers", [])
        return
    for f, x in model["flows"].items():
        if only is not None and f not in only:
            continue
        if x["from"] is None:
            x["drivers"] = []                # an input from outside: a disturbance, measured, driven by no stock
            continue
        cands = _candidates(g, model, f)
        base = [k for k in cands if k in ("own4", "daily", "gate") or k.startswith("sensor:")
                or (x["from"] and k == f"level:{x['from']}")]
        others = [k for k in cands if k.startswith("level:") and k not in base]
        y = g.counts[f]
        cols = {k: [cands[k](b) for b in range(g.lo, n - 1)] for k in base + others}
        ty = [y[b + 1] for b in range(g.lo, n - 1)]
        folds = _folds(g)

        def err(keep, tr, va):
            return _err(cols, ty, keep, tr, va)
        keep = list(base)
        cur = [err(keep, *fd) for fd in folds]
        chosen: list = []
        while len(chosen) < DRIVERS and all(c > 0 for c in cur):
            best = None
            for k in others:
                if k in keep:
                    continue
                e = [err(keep + [k], *fd) for fd in folds]
                if _helps(e, cur) and (best is None or sum(e) < sum(best[0])):
                    best = (e, k)
            if best is None:
                break
            keep.append(best[1])
            chosen.append(best[1][6:])
            cur = best[0]
        x["drivers"] = chosen


def _inputs(g: Grid, model: dict, f: str) -> dict:
    """What came in from outside (a disturbance, measured) to the stock a flow drains, over the last four steps: beside
    what a driver is judged, never a law's term. A stock that fills as the disturbance comes in (a cron's batches
    opened as orders arrive: feedforward) tracks it, and so predicts the flow as well as the disturbance does; beside
    it, it says nothing more, and is no driver."""
    src = model["flows"][f]["from"]
    out = {}
    for h, x in model["flows"].items():
        if x["from"] is None and x["to"] == src and h in g.counts:
            c = g.counts[h]
            out[f"in4:{h}"] = lambda b, c=c: sum(c[max(0, b - 3):b + 1])
    return out


def _folds(g: Grid) -> tuple:
    """The two folds a driver is judged on (indices from ``g.lo``): trained on the oldest steps and judged on the
    newest ``VALIDATE`` of them, and trained on as many of the newest and judged on the rest."""
    n = g.ntrain
    m_, c_ = n - 1 - g.lo, int((n - g.lo) * (1 - VALIDATE))
    return (range(0, c_), range(c_, m_)), (range(m_ - c_, m_), range(0, m_ - c_))


def _err(cols: dict, ty: list, keep: list, tr, va) -> float:
    rows = [[cols[k][i] for k in keep] for i in tr]
    w = stats.fit(rows, [ty[i] for i in tr], 1e-3) if rows else [0.0]
    return sum((ty[i] - max(0.0, stats.predict(w, [cols[k][i] for k in keep]))) ** 2 for i in va)


def _helps(e: list, cur: list) -> bool:
    """A driver takes ``GAIN`` off the error in every fold."""
    return all(e[i] < cur[i] * (1 - GAIN) for i in range(len(cur)))


def link(rec: Record, model: dict, step: float, sens: set, got: set) -> tuple | None:
    """A loop's path where its valves reach no stock it senses: of the flows at its sensor (an input from outside
    apart), the one whose law a stock its valves reach drives: it takes ``GAIN`` off the law's error out of sample over
    both folds together (each fold's error judged by the other's fit), beside what that law reads already;
    ``(flow, stock)``, the best, or None. A driver past the
    ``DRIVERS`` a forward choice keeps (service as idle agents allow, missed beside two others) is found here; one
    that does not help is never added (``_close`` added any that did not hurt, and every loop closed)."""
    g = Grid(rec, model, step)
    n = g.ntrain
    if n - g.lo < 12:
        return None
    folds = _folds(g)
    best = None
    for f, x in model["flows"].items():
        if (x["from"] not in sens and x["to"] not in sens) or x["from"] is None:
            continue
        cands = {**_candidates(g, model, f), **_inputs(g, model, f)}
        base = _beside(cands, x, sens)
        extra = [f"level:{st}" for st in sorted(got - sens) if f"level:{st}" in cands and f"level:{st}" not in base]
        if not extra:
            continue
        y = g.counts[f]
        ty = [y[b + 1] for b in range(g.lo, n - 1)]
        cols = {k: [cands[k](b) for b in range(g.lo, n - 1)] for k in base + extra}
        cur = [_err(cols, ty, base, *fd) for fd in folds]
        if not all(c > 0 for c in cur):
            continue
        for k in extra:
            e = [_err(cols, ty, base + [k], *fd) for fd in folds]
            if sum(e) < sum(cur) * (1 - GAIN) and (best is None or sum(e) / sum(cur) < best[0]):
                best = (sum(e) / sum(cur), f, k[6:])
    return None if best is None else (best[1], best[2], round(1 - best[0], 4))


def _beside(cands: dict, x: dict, sens: set, but: str | None = None) -> list[str]:
    """What a driver of a flow on a loop's path is judged beside: what every law has, what came in from outside, the
    flow's other drivers and the levels the loop senses (a stock that only tracks what the loop senses, as a
    feedforward controller's batches track the demand, says nothing beside it)."""
    base = [k for k in cands if k in ("own4", "daily", "gate") or k.startswith(("sensor:", "in4:"))
            or k == f"level:{x['from']}"]
    base += [f"level:{d}" for d in list(x.get("drivers") or []) + sorted(sens)
             if d != but and f"level:{d}" in cands and f"level:{d}" not in base]
    return base


def holds(rec: Record, model: dict, step: float, f: str, st: str, sens: set, g: Grid | None = None) -> bool:
    """A driver ``st`` of flow ``f`` on a loop's path still takes ``GAIN`` off the law's error in both folds, as it was
    chosen, beside the levels the loop senses (``_beside``)."""
    g = g or Grid(rec, model, step)
    n = g.ntrain
    if n - g.lo < 12:
        return True
    x = model["flows"][f]
    cands = {**_candidates(g, model, f), **_inputs(g, model, f)}
    k = f"level:{st}"
    if k not in cands:
        return True
    base = _beside(cands, x, sens, but=st)
    y = g.counts[f]
    ty = [y[b + 1] for b in range(g.lo, n - 1)]
    cols = {c: [cands[c](b) for b in range(g.lo, n - 1)] for c in base + [k]}
    folds = _folds(g)
    cur = [_err(cols, ty, base, *fd) for fd in folds]
    e = [_err(cols, ty, base + [k], *fd) for fd in folds]
    return _helps(e, cur)


def reach(model: dict, valves: list[str], edge=None) -> set:
    """The stocks a loop's valves move, and every stock those move on to: through each flow's ends, from a stock to
    the flows that drain it or whose law reads it (``edge(flow, driver)``: a driver's link kept only when it holds)."""
    flows = model["flows"]
    by: dict = {}
    for f, x in flows.items():
        for s in [x["from"], *(x.get("drivers") or [])]:
            if s and (edge is None or s == x["from"] or edge(f, s)):
                by.setdefault(s, []).append(f)
    out: set = set()
    todo = [s for v in valves if v in flows for s in (flows[v]["from"], flows[v]["to"]) if s]
    while todo:
        s = todo.pop()
        if s in out:
            continue
        out.add(s)
        for f in by.get(s, []):
            todo += [e for e in (flows[f]["from"], flows[f]["to"]) if e]
    return out


def gate_value(gt: dict, level: float) -> float:
    """1 when a gate is open at this level of its stock, else 0: ``empty``, the stock holds less than one ``unit``
    (what one of its outflows takes, typically: an order's units); ``stocked``, it holds that or more (a flow that
    takes as much as is there)."""
    empty = level < float(gt.get("unit") or 1.0)
    return 1.0 if empty == (gt["when"] == "empty") else 0.0


def unit_of(model: dict, stock: str, cut: float) -> float:
    """What one of a stock's outflows takes, typically (the median amount of its outflow events on the training record;
    1 for a count): the stock is *empty* below it."""
    qs = sorted(q for x in model["flows"].values() if x["from"] == stock and x.get("qty")
                for t, q in zip(x["times"], x["qty"]) if t <= cut and q > 0)
    return float(qs[len(qs) // 2]) if qs else 1.0


GATE_GAIN = 0.1         # a gate takes this share off a law's error on the training steps (and no worse out of sample)


def gate_stocks(model: dict, f: str) -> list[str]:
    """The stocks a flow may be gated by: those whose units the same events take (a stock drained by a flow that
    shares a kind of event with this flow or with another flow out of its source: the shelf the orders ship from)."""
    flows = model["flows"]
    x = flows[f]
    fams = set(x.get("fams") or {})
    for y in flows.values():
        if y["from"] and y["from"] == x["from"]:
            fams |= set(y.get("fams") or {})
    out = []
    for y in flows.values():
        d = y["from"]
        if d and d not in (x["from"], x["to"]) and d in model["stocks"] and fams & set(y.get("fams") or {}) \
                and d not in out:
            out.append(d)
    return out


def gates(rec: Record, model: dict, step: float, only: set | None = None) -> dict:
    """A law's form (stage 3 of the joint structure search): an outflow of a stock (not a loop's valve: its law is its
    controller's) gated by a stock whose units the same events take (``gate_stocks``), when the training record says it
    moves only while that stock is empty (backorders while the shelf is empty) or only while it is stocked (a flow as
    much as is there): its source's level times the gate in place of its source's level beside what the law has (its
    drivers, its own recent amount, its time of day), kept when it takes ``GATE_GAIN`` off the error on the training steps and is no worse out
    of sample in each half of them where its gate both opens and shuts (fitted on one half, judged on the other). Sets ``flow["gate"]``
    (``{"stock", "when", "unit", "inferred", "evidence"}``) and returns ``{flow: gate}``. ``only``: these flows."""
    g = Grid(rec, model, step)
    n = g.ntrain
    out: dict = {}
    if n - g.lo < 24:
        return out
    valves = {f for lp in (model.get("loops") or {}).values() for f in lp.get("valves") or []}
    dormant = {s for s, x in model["stocks"].items() if x.get("dormant")}
    units = {s: unit_of(model, s, rec.cut) for s in model["stocks"]}
    k = (n - 1 - g.lo) // 2
    halves = ((range(0, k), range(k, n - 1 - g.lo)), (range(k, n - 1 - g.lo), range(0, k)))
    for f, x in model["flows"].items():
        if (only is not None and f not in only) or f in valves or not x["from"] or x["from"] not in g.levels:
            continue
        if x.get("from") in dormant:
            continue
        ds = [d for d in gate_stocks(model, f) if d in g.levels and d not in dormant]
        if not ds:
            continue
        cands = _candidates(g, model, f)
        base = [k_ for k_ in cands if k_ in ("own4", "daily") or k_.startswith("sensor:")]
        base += [f"level:{d}" for d in x.get("drivers") or () if f"level:{d}" in cands]
        src = g.levels[x["from"]]
        y = g.counts[f]
        ty = [y[b + 1] for b in range(g.lo, n - 1)]
        cols = {k_: [cands[k_](b) for b in range(g.lo, n - 1)] for k_ in base}

        allr = range(0, n - 1 - g.lo)

        def errs(extra: list[float], parts) -> list[float]:
            mat = [[cols[c][i] for c in base] + [extra[i]] for i in range(n - 1 - g.lo)]
            got = []
            for tr, va in parts:
                w = stats.fit([mat[i] for i in tr], [ty[i] for i in tr], 1e-3)
                got.append(sum((ty[i] - max(0.0, stats.predict(w, mat[i]))) ** 2 for i in va))
            return got
        plain = [src[b] for b in range(g.lo, n - 1)]
        cur = errs(plain, [(allr, allr)])[0]
        best = (0.0, None, None)
        for d in ds:
            lv = g.levels[d]
            for when in ("empty", "stocked"):
                gt = {"stock": d, "when": when, "unit": units[d]}
                opened = [gate_value(gt, lv[b]) for b in range(g.lo, n - 1)]
                if not any(opened) or all(opened):
                    continue                     # (a gate never open, or always: no form)
                col = [a * o for a, o in zip(plain, opened)]
                gain = 1.0 - errs(col, [(allr, allr)])[0] / cur if cur > 0 else 0.0
                if gain < GATE_GAIN or gain <= best[0]:
                    continue
                # (out of sample, in each half whose gate both opens and shuts: never worse than without it; a regime
                # the record shows once, a promotion that emptied the shelf, is judged where it can be)
                seen = [(tr, va) for tr, va in halves if 0 < sum(opened[i] for i in tr) < len(tr)]
                if seen and any(a > b for a, b in zip(errs(col, seen), errs(plain, seen))):
                    continue
                best = (gain, gt, None)
        if best[1] is not None:
            gt = dict(best[1], inferred=True, evidence={"gain": round(best[0], 4)})
            x["gate"] = gt
            out[f] = gt
    return out
