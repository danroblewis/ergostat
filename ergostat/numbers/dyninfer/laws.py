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
    sensors), at most ``DRIVERS``, each kept only when it takes ``GAIN`` off that error. They are structure: the joint
    score (``bits``) fits a law's weights, never its terms. ``only``: these flows' drivers chosen, the others' kept.
    Then each loop's path closed where the choice missed it (``_close``)."""
    g = Grid(rec, model, step)
    n = g.ntrain
    if n - g.lo < 12:
        for f, x in model["flows"].items():
            if only is None or f in only:
                x.setdefault("drivers", [])
        return
    v = g.lo + int((n - g.lo) * (1 - VALIDATE))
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
        tr, va = range(0, v - g.lo), range(v - g.lo, n - 1 - g.lo)

        def err(keep):
            rows = [[cols[k][i] for k in keep] for i in tr]
            w = stats.fit(rows, [ty[i] for i in tr], 1e-3) if rows else [0.0]
            return sum((ty[i] - max(0.0, stats.predict(w, [cols[k][i] for k in keep]))) ** 2 for i in va)
        keep = list(base)
        cur = err(keep)
        chosen: list = []
        while len(chosen) < DRIVERS and cur > 0:
            best = (cur * (1 - GAIN), None)
            for k in others:
                if k in keep:
                    continue
                e = err(keep + [k])
                if e < best[0]:
                    best = (e, k)
            if best[1] is None:
                break
            keep.append(best[1])
            chosen.append(best[1][6:])
            cur = best[0]
        x["drivers"] = chosen
    if only is None:
        _close(g, model, v)


def reach(model: dict, valves: list[str]) -> set:
    """The stocks a loop's valves move, and every stock those move on to: through each flow's ends, from a stock to
    the flows that drain it or whose law reads it."""
    flows = model["flows"]
    by: dict = {}
    for f, x in flows.items():
        for s in [x["from"], *(x.get("drivers") or [])]:
            if s:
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


def _close(g: Grid, model: dict, v: int) -> None:
    """A loop is its path, too: one whose valves do not reach its sensor through the flows and the drivers chosen
    (service as idle agents allow, missed by a forward choice of two) has, of the flows at its sensor, the one whose law
    takes a stock its valves reach the best as a driver, unless the training record says that driver hurts it (by more
    than ``GAIN``, the share a driver must take off to be chosen)."""
    loops = model.get("loops") or {}
    n = g.ntrain
    for lp in loops.values():
        valves = list(lp.get("valves") or [])
        for inner in loops.values():
            sp = inner.get("setpoint")
            if isinstance(sp, dict) and sp.get("loop") == lp.get("name"):
                valves += inner.get("valves") or []
        sens = lp["sensor"] if isinstance(lp["sensor"], list | tuple) else [lp["sensor"]]
        sens = set(sens) | set(((lp.get("reads") or {}).get("sum_of") or {}))
        sens = {s for s in sens if isinstance(s, str) and s in model["stocks"]}
        if not valves or not sens:
            continue
        got = reach(model, valves)
        if got & sens:
            continue
        best = None
        for f, x in model["flows"].items():
            if (x["from"] not in sens and x["to"] not in sens) or x["from"] is None:
                continue
            cands = _candidates(g, model, f)
            base = [k for k in cands if k in ("own4", "daily") or k.startswith("sensor:")
                    or (x["from"] and k == f"level:{x['from']}")] + [f"level:{d}" for d in x.get("drivers") or []]
            y = g.counts[f]
            ty = [y[b + 1] for b in range(g.lo, n - 1)]
            tr, va = range(0, v - g.lo), range(v - g.lo, n - 1 - g.lo)

            def err(keep):
                cols = [[cands[k](b) for k in keep] for b in range(g.lo, n - 1)]
                w = stats.fit([cols[i] for i in tr], [ty[i] for i in tr], 1e-3)
                return sum((ty[i] - max(0.0, stats.predict(w, cols[i]))) ** 2 for i in va)
            cur = err(base)
            for st in sorted(got - sens):
                if f"level:{st}" in base or st == x["from"]:
                    continue
                e = err(base + [f"level:{st}"])
                if e <= cur * (1 + GAIN) and (best is None or e / max(cur, 1e-12) < best[0]):
                    best = (e / max(cur, 1e-12), f, st)
        if best is not None:
            model["flows"][best[1]]["drivers"] = list(model["flows"][best[1]].get("drivers") or []) + [best[2]]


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
