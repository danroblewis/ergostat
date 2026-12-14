"""Control loops and cascades from the stocks, the flows and the decision records (layers 4 and 5 of the layered
baseline, docs/proposals/joint-structure-search.md, stage 1).

**A controller** is a family of events no materialization takes that its valves follow: a flow whose events come within
``WINDOW`` seconds after one of the family's events (``LINKED`` of them or more, ``LIFT`` times what chance gives) is
that controller's valve. Its period is how often it decides (the shortest gap its records keep, ``period``; said, and
in its lag, as the gap its passes keep when it writes a burst of records a pass).

**Its decisions** (rule 3 of the proposal: a loop's decisions are events a valve made, or a decision event that names a
setting) are the valves' counts each period, and the numbers its records carry that are neither a reading of a stock
(``structure.readings``: those are what it sensed; nor, object by object, a count of a materialization's objects named
alike, ``counted``: a ReplicaSet's readyReplicas and the pods of its app) nor a constant (its setpoint, kept as the
loop's) nor a value another controller handed it (its setpoint, set from outside: the cascade's link; nor a number of
its own records equal to it, ``setpoint_paths``).

**A loop** is a controller whose decisions follow a stock's level at a lag (``LAGS``), out of sample. With ``HAZARD``
(the default) each sensor is scored as *when the controller acts* (a hazard on its error past a deadband) plus *how
much* (a size law fitted on its uncensored decisions, slips coded as a mixture), in bits on the later half of the
record, against persistence, every copy of a number its record carries and a circular shift of the sensor
(``hazard``, ``_fit_hazard``); only controllers with valves, or that hand one a value, are scored. Its law's setpoint
and slip rate (``evidence["slips"]``, which ``claims`` reads: a relation above its ``RELATION``) go in the loop's
evidence. Without it: fitted on one half of the training time and judged on the other, both ways round
(``oos2``), the slope's sign the same in both halves. The decisions are fitted as they are, where they were not capped by what the valve's source held (an action
is often as much as there is), and where the controller acted at all (past a deadband); beside the setpoint it is
handed, when it is handed one. Its sensor is the stock that predicts the decisions best, any stock (a quantity read off
a gauge, a stock its reading tracks: owner's decision 7, or a gauge of a sum of stocks, read as the stock of its own
unit it does not fill), with these held to:

- a stock its own valves fill that its decisions predict better after them than before *follows* them (the agents a
  staffing level calls in): what it acts on, never its sensor;
- what its own records read (a reading logged beside each decision) is taken over a sensor that fits up to ``READ``
  better: the record saying what it sensed;
- a level it sets (a desired count, a target) that an integral controller moves by the error is fitted as its change
  too, and the change is taken when nearly as good at a shorter lag (``INTEGRAL``);
- of the lags that fit nearly alike (a slow stock), the shortest (``_shortest``);
- a dormant stock's loop (the retry that empties a backlog once a failure is over) is fitted in sample when only one
  half of the record moved it (``DORMANT_R2``), and said so.

One controller is one loop, its valves together (their counts, and their net: launches less drains); a second only for
a dormant stock one of its valves empties that the first sensor does not explain. A decoy cannot pass: a gauge no
stock explains is no stock, and a series that only echoes a stock later decides nothing (no valve follows it, and no
controller is handed it).

**A cascade**: an outer controller with no valves of its own, whose decision a loop's controller is handed as its
setpoint (the inner record carries the outer's value: it names the setting), and whose decisions themselves follow a
stock (the outer loop). The outer acts on what its inner acts on.

**The loop's lag** (the bench's ``lag_s``: from a change in the sensor to the actuator's effect): half the controller's
period, the sensor's lag, and the actuation's delay (the time the valve's objects spend in states they always leave
the same way before they settle: called agents coming on, instances booting, purchases in transit); an outer loop's
adds its inner loop's.

Everything here is inferred (invariant 11): each loop carries ``inferred: True`` and its evidence (the fit, the lag, the
halves' slopes)."""

from __future__ import annotations

import math
import statistics
from bisect import bisect_left, bisect_right

from . import stats
from .record import Held, Record, Series, fingerprint, texts
from .structure import _slug, fam_name

WINDOW = 10.0          # a valve's event follows its controller's record within this many seconds
LINKED = 0.5           # ... for this share of the valve's events or more
LIFT = 5.0             # ... and this many times what chance gives
LAGS = (-60, -30, 0, 60, 120, 300, 600, 900, 1200, 1800, 2400, 3600, 5400, 7200, 10800, 14400)   # sensor lags (s);
                       # a negative one: a record stamped before the changes it already saw (clocks differ), read
                       # without the controller's own moves since its stamp
GAIN = 0.05            # a sensor beside what the valve's source holds (and a handed setpoint) adds this much at least
LEVEL = 0.8            # a decision number whose lag-one autocorrelation is this or more is a level (a setting that
                       # an integral controller moves by the error), else an amount
R2_MIN = 0.2           # a loop's decisions explained out of sample at least this much
READ = 0.8             # a sensor the controller's own records read is taken over one that fits up to this much better
DORMANT_R2 = 0.5       # a dormant stock's loop (exercised once: one half of the record never moves it) fitted in sample
EQUAL = 0.9            # a value handed from one controller to another: equal at this share of the inner's records
LEAST = 8              # decisions a loop needs at least
TIE = 1e-3             # (s) a level read at a record's instant is read this much before it: what it saw, not what it did
INTEGRAL = 0.6         # an integral law taken over a level's when it explains this share of what the level does
PHASE = 0.9            # a controller's records (or moves) this concentrated in phase keep to its period
DECISION = 0.2         # a number a controller's records carry is one of its decisions when it follows the error this
                       # much (|r| on the training record): the joint score codes it by the loop
HAZARD = True          # a sensor scored as when the controller acts plus how much (``hazard``), in bits held out, not by
                       # the R² of its level (False: the R² fit, ``_fit_one``)
HZ_SHIFTS = 39         # ... the circular shifts of the sensor its best law must beat (0: none)
HZ_P_SHIFTS = 39       # ... as many: enough for its p to stand beside the model's others (``claims.Q``)
HZ_TOP = 2             # ... put to them: each decision series' best sensors
HZ_RELATION = 0.6      # ... a law slipped from more than this share of the time is a relation (``claims.RELATION``)
HZ_NET = 1.25          # ... the net of its valves ranked as if its bits were this many times fewer
HZ_MOST = 5000         # ... a series of more decisions than this is fitted as before (a log, not a controller)
HZ_LAGS = 3            # ... each sensor scored at the lags a cheap screen likes best (and those not after its record)


def window(rec: Record, fam: tuple | None = None) -> float:
    """How soon a valve's event follows its controller's record: ``WINDOW`` on the record's own clock
    (``Record.scale``), and no more than a ``2 * LIFT``-th of the median gap between the family's records (one that
    records every 6 s cannot have its valves read within 10 s of a record: chance alone would put them there)."""
    w = rec.secs(WINDOW)
    ts = [rec.when[e] for e in rec.by_fam.get(fam, [])] if fam is not None else []
    gaps = sorted(b - a for a, b in zip(ts, ts[1:]) if b > a)
    if len(gaps) >= 5:
        w = min(w, gaps[len(gaps) // 2] / (2 * LIFT))
    return w


def link_valves(rec: Record, flows: dict) -> dict:
    """``{family: [flow names]}``: each flow that follows a family's records closely enough, to its best family."""
    out: dict = {}
    span = rec.span()
    wins: dict = {}
    times = {f: [rec.when[e] for e in rec.by_fam[f] if rec.when[e] <= rec.cut] for f in rec.other_fams}
    for fn, x in flows.items():
        ts = [t for t in x["times"] if t <= rec.cut]
        if len(ts) < 3:
            continue
        cands = []
        for fam, ds in times.items():
            if not ds or fam in x["fams"]:
                continue
            hit, gap = 0, 0.0
            win = wins.setdefault(fam, window(rec, fam))
            for t in ts:
                i = bisect_right(ds, t)
                if i and t - ds[i - 1] <= win:
                    hit += 1
                    gap += t - ds[i - 1]
            frac = hit / len(ts)
            chance = min(1.0, len(ds) * win / span)
            if frac >= LINKED and frac >= LIFT * chance:
                cands.append((frac, -gap / max(1, hit), fam))
        best = (0.0, None)
        if cands:
            top = max(c[0] for c in cands)            # of the families nearly as often just before it, the nearest
            f = max((c for c in cands if c[0] >= top - 0.05), key=lambda c: c[1])
            best = (f[0], f[2])
        if best[1] is not None:
            out.setdefault(best[1], []).append(fn)
            x["valve"] = {"by": fam_name(best[1]), "linked": round(best[0], 3)}
    return out


def _phase(ts: list[float], P: float) -> float:
    """How concentrated times are in phase modulo ``P`` (1: all at one phase of the period)."""
    if not ts:
        return 0.0
    c = sum(math.cos(2 * math.pi * (t % P) / P) for t in ts)
    s = sum(math.sin(2 * math.pi * (t % P) / P) for t in ts)
    return math.hypot(c, s) / len(ts)


def period(ts: list[float], acted: list[float] | None = None, by_passes: bool = False) -> float:
    """How often a controller decides: the longest period its records (or, when it writes few, its valves' moves) keep
    to one phase of (``PHASE``), tried among the gaps between them and their whole fractions (a controller that writes
    a record only when it acts still acts on its tick); else the shortest gap that recurs (the 2nd percentile); with
    ``by_passes``, between its passes when it writes a burst of records each pass (``passes``: the ReplicaSets one pass
    moves, seconds apart, read as 1 s without: the period its decisions are fitted at, each record one)."""
    acted = sorted(acted or [])
    gaps = [b - a for a, b in zip(ts, ts[1:]) if b - a > 1.0] + [b - a for a, b in zip(acted, acted[1:]) if b - a > 1.0]
    if not gaps:
        return 60.0
    seen: dict = {}
    for g in gaps:
        seen[round(g)] = seen.get(round(g), 0) + 1
    cands = set()
    for g, n in sorted(seen.items(), key=lambda x: -x[1])[:20]:
        if n >= 3:
            cands |= {g / k for k in range(1, 11) if g / k >= 2.0}
    on = ts if len(ts) >= LEAST else acted
    for P in sorted(cands, reverse=True):
        if _phase(on, P) >= PHASE:
            return P
    starts = passes(on) if by_passes else None
    if starts is not None:                       # a pass writes a burst of records: the gaps between its passes
        gaps = [b - a for a, b in zip(starts, starts[1:])]
    gaps.sort()
    return max(1.0, gaps[min(len(gaps) - 1, max(2, len(gaps) // 50))])


BURST = 4.0            # a gap this many times the one below it in order parts a controller's passes from within them


def passes(ts: list[float]) -> list[float] | None:
    """When a controller that writes a burst of records each pass (one for each object it acts on: two ReplicaSets
    moved in one pass, seconds apart) made its passes: the first record of each, the records within a pass the gaps
    below the first break in their order (a gap ``BURST`` times the one below it or more, gaps under a second counted
    as a second, three gaps or more on each side); None when its gaps have no such break (a record a pass)."""
    gaps = sorted(b - a for a, b in zip(ts, ts[1:]) if b > a)
    cut = next((max(gaps[i], 1.0) for i in range(2, len(gaps) - 3) if gaps[i + 1] >= BURST * max(gaps[i], 1.0)),
               None)
    if cut is None:
        return None
    out = [ts[0]]
    for a, b in zip(ts, ts[1:]):
        if b - a > cut:
            out.append(b)
    return out if len(out) >= 4 else None


def oos2(rows: list[list[float]], y: list[float]) -> dict:
    """Two-fold out-of-sample fit in time: each half fitted and judged on the other. ``r2`` against each fold's mean
    from the other half; ``signs`` the slope of the first regressor in each half (0 where it did not move there)."""
    n = len(y)
    k = n // 2
    if k < LEAST // 2:
        return {"r2": -1.0}
    halves = ((0, k), (k, n))
    e = base = 0.0
    signs = []
    for a, b in ((0, 1), (1, 0)):
        lo, hi = halves[a]
        tl, th = halves[b]
        tr, ty = rows[lo:hi], y[lo:hi]
        moved = len({r[0] for r in tr}) > 1
        w = stats.fit(tr, ty, 1e-3) if moved else [stats.mean(ty)] + [0.0] * len(rows[0])
        signs.append(0 if not moved or abs(w[1]) < 1e-12 else (1 if w[1] > 0 else -1))
        m = stats.mean(ty)
        e += stats.sse(w, rows[tl:th], y[tl:th])
        base += sum((v - m) ** 2 for v in y[tl:th])
    w = stats.fit(rows, y, 1e-3)
    r2 = 1.0 - e / base if base > 0 else -1.0
    return {"r2": r2, "signs": signs, "w": w}


def directions(counts: dict, flows: dict, firsts: set) -> tuple[dict, str | None]:
    """Each of a controller's valves' direction in its one action (+1 with it, -1 against), oriented by the valve that
    brings objects in (from the cloud, or from the state its objects start in; else the busiest). The same way: valves
    out of one stock, or into one; opposite: one fills what the other drains; else by the sign of their counts'
    correlation (a launch and a drain are never in one period)."""
    if not counts:
        return {}, None
    vs = sorted(counts, key=lambda v: -sum(counts[v]))
    lead = next((v for v in vs if flows[v]["from"] is None or flows[v]["from"] in firsts), vs[0])
    a = flows[lead]
    out = {lead: 1}
    for v in vs:
        if v == lead:
            continue
        b = flows[v]
        if (a["from"] and a["from"] == b["from"]) or (a["to"] and a["to"] == b["to"]):
            out[v] = 1
        elif (a["to"] and a["to"] == b["from"]) or (a["from"] and a["from"] == b["to"]):
            out[v] = -1
        else:
            out[v] = 1 if stats.corr(counts[lead], counts[v]) >= 0 else -1
    return out, lead


def _net(counts: dict, flows: dict, firsts: set) -> tuple | None:
    """A controller's valves as one action, each period: the ones that move the same way added, the others taken away
    (``directions``)."""
    if len(counts) < 2:
        return None
    d, lead = directions(counts, flows, firsts)
    y = [0.0] * len(counts[lead])
    for v, q in counts.items():
        y = [p + d[v] * x for p, x in zip(y, q)]
    return y, lead


def _actions(rec: Record, fam: tuple, valves: list[str], flows: dict, reads: dict, P: float,
             handed: dict, firsts: set = frozenset(), counted: dict | None = None) -> list[dict]:
    """A controller's decisions as series: each valve's count (or units) each period, and each number its records carry
    that is a decision (its level, and its change: an integral controller moves it by the error)."""
    counted = counted or {}
    ts = [rec.when[e] for e in rec.by_fam[fam] if rec.when[e] <= rec.cut]
    out = []
    on = ts if len(ts) >= LEAST else sorted(t for v in valves for t in flows[v]["times"] if t <= rec.cut)
    c = sum(math.cos(2 * math.pi * ((t - rec.t0) % P) / P) for t in on)
    sn = sum(math.sin(2 * math.pi * ((t - rec.t0) % P) / P) for t in on)
    phase = (math.atan2(sn, c) / (2 * math.pi) % 1.0) * P if on else 0.0
    start = rec.t0 + phase - 1.0 - P
    nb = int((rec.cut - start) // P)
    if nb >= LEAST:
        at = [start + k * P + 1.0 for k in range(nb)]
        counts = {}
        for fn in valves:
            x = flows[fn]
            q = [0.0] * nb
            for i, t in enumerate(x["times"]):
                k = int((t - start) // P)
                if 0 <= k < nb:
                    q[k] += x["qty"][i] if x.get("qty") else 1.0
            if any(q):
                counts[fn] = q
                out.append({"what": f"flow:{fn}", "flow": fn, "at": at, "y": q})
        net = _net(counts, flows, firsts)
        if net:
            out.append({"what": "net", "at": at, "y": net[0], "orient": net[1]})
            d, _ = directions(counts, flows, firsts)
            for a in out:
                if a.get("flow") in d:
                    a["dir"] = d[a["flow"]]     # (a valve against the net: its count falls as the net action rises)
    for path in rec.paths(fam):
        name = f"{fam_name(fam)}:{path}"
        r = reads.get(name)
        if r is not None and (r.get("stock") or r.get("aux")):
            continue                                  # a reading: what it sensed
        if (fam, path) in handed:
            continue                                  # its setpoint, handed to it
        if path in counted.get(fam, ()):
            continue                                  # a reading of a count of objects named alike (``counted``)
        pts = rec.field(fam, path, train_only=True)
        if len(pts) < LEAST or len({v for _, v in pts}) < 3:
            continue
        at = [t for t, _ in pts]
        y = [v for _, v in pts]
        lv = level(y)
        out.append({"what": f"field:{path}", "path": path, "at": at, "y": y, "level": lv})
        if lv:
            for m in (1, 3):
                dy = [(y[i] - y[i - m]) / m for i in range(m, len(y))]
                if len({round(v, 9) for v in dy}) >= 3:
                    out.append({"what": f"change{m}:{path}", "path": path, "at": at[m - 1:len(y) - 1] if m > 1
                                else at[:-1], "y": dy, "integral": True, "level": True})
    return out


def level(y: list[float]) -> bool:
    """A level (it holds between decisions: a desired count, a target), not an amount (what one decision moved)."""
    if len(y) < LEAST or sum(1 for v in y if v == 0) > len(y) / 2:
        return False
    return stats.corr(y[:-1], y[1:]) >= LEVEL


def _sample(se, own, t: float, L: float) -> float | None:
    """A stock as the controller read it ``L`` before ``t``; at a negative ``L`` (a record stamped before what it saw),
    without the controller's own moves since ``t``. A move stamped at its record's very instant is after what it read
    (a dispatcher's starts printed with its decision): read just before (``TIE``)."""
    v = se.at(t - L - TIE)
    if v is not None and L < 0 and own is not None:
        v -= own.at(t - L) - own.at(t - TIE)
    return v


def _samples(se, own, ts: list[float], L: float) -> list[float | None]:
    """``[_sample(se, own, t, L) for t in ts]``: the same numbers, the sensor read in one sweep."""
    at_all = getattr(se, "at_all", None)
    vs = at_all([t - L - TIE for t in ts]) if at_all is not None else [se.at(t - L - TIE) for t in ts]
    if L < 0 and own is not None:
        vs = [v - (own.at(t - L) - own.at(t - TIE)) if v is not None else v for v, t in zip(vs, ts)]
    return vs


def _subsets(act: dict, src_col: list[float] | None) -> list[tuple[str, list[int]]]:
    """The decisions a sensor is fitted on: all of them; for an amount (what one decision moved), those it was not
    capped by what its valve's source held (an action is often as much as there is: ``min(waitlist, 10 - trials)``),
    and those where it acted at all (a controller with a deadband acts only past it, then by the error)."""
    n = len(act["y"])
    out = [("all", list(range(n)))]
    if act.get("level"):
        return out
    ys = act["y"]
    free = [i for i in range(n) if src_col is not None and ys[i] < src_col[i] - 1e-9]
    acting = [i for i in range(n) if ys[i] != 0]
    if src_col is not None and LEAST <= len(free) < n:
        out.append(("uncapped", free))
    if LEAST <= len(acting) <= 0.7 * n:
        out.append(("acting", acting))
        both = [i for i in free if ys[i] != 0]
        if src_col is not None and LEAST <= len(both) < len(acting):
            out.append(("uncapped acting", both))
    return out


def _fit_sensor(rec: Record, act: dict, sensors: dict, lags: list[float], ctx: dict, hazard: bool | None = None
                ) -> list[dict]:
    """Each sensor (a stock, or a gauge of a sum of stocks) at each lag, for one decision series: the out-of-sample fit
    on each subset of the decisions (``_subsets``), beside the setpoint handed to the controller when it is handed one.
    A stock the controller's own valves move that the decisions predict better after them than it predicts them before
    *follows* the decisions (the agents a staffing level calls in): it is what is acted on, never the sensor."""
    hazard = HAZARD if hazard is None else hazard
    if hazard and 2 * LEAST <= len(act["y"]) <= HZ_MOST:
        got = _fit_hazard(rec, act, sensors, lags, ctx)
        if any(f["ok"] for f in got) or len(act["y"]) >= 3 * LEAST:
            return got
    # (too few decisions to hold half out for the hazard (an outer controller's dozen targets), a short series it
    #  finds no law in, or a stream too busy to be one controller's decisions (a load balancer's access log): fitted
    #  as before)
    out = []
    src, sp, own = ctx.get("src"), ctx.get("sp"), ctx.get("own", {})
    ends, P = ctx.get("ends", set()), ctx.get("period", 60.0)
    ys, at = act["y"], act["at"]
    cut = rec.cut
    src_col = _samples(sensors[src], own.get(src), at, 0.0) if src in sensors else None
    subsets = _subsets(act, src_col)
    sp_col = [sp.at(t) or 0.0 for t in at] if sp is not None else None
    base: dict = {}
    for name, idx in subsets:
        base[name] = oos2([[sp_col[i]] for i in idx], [ys[i] for i in idx])["r2"] if sp_col else 0.0
    memo = getattr(rec, "memo", None)
    shared = None
    if memo is not None:
        # (what one sensor's fits read beyond the sensor: the decisions, their times, the source's and the setpoint's
        # columns, the lags, the cut: a build of other materializations fits a controller's same decisions on a stock it
        # shares once)
        shared = ("fits", act["what"], tuple(ys), tuple(at), bool(act.get("level")), tuple(lags), cut, P,
                  tuple(src_col) if src_col is not None else None, tuple(sp_col) if sp_col is not None else None)
        shared = memo.setdefault("fit-keys", {}).setdefault(shared, len(memo["fit-keys"]) + 1)
    for s, se in sensors.items():
        key = None
        if shared is not None:
            fs, fo = fingerprint(rec, se, memo), fingerprint(rec, own.get(s), memo)
            if fs is not None and fo is not None:
                key = ("fit", shared, s, fs, fo, s in ends, s in ctx.get("dormant", set()), s in ctx.get("fills", ()),
                       s in ctx.get("drains", ()))
        got = memo.get(key) if key is not None else None
        if got is None:
            got = _fit_one(rec, act, s, se, lags, ctx, src_col, sp_col, subsets, base)
            if key is not None:
                memo[key] = got
        out += [dict(f) for f in got]
    return _shortest(out)


def _fit_one(rec: Record, act: dict, s: str, se, lags: list[float], ctx: dict, src_col, sp_col, subsets: list,
             base: dict) -> list[dict]:
    """``_fit_sensor``'s fits of one sensor (its words)."""
    out: list = []
    after: dict = {}
    own, ends, P = ctx.get("own", {}), ctx.get("ends", set()), ctx.get("period", 60.0)
    ys, at = act["y"], act["at"]
    cut = rec.cut
    for L in lags:
        col = _samples(se, own.get(s), at, L)
        if len({c for c in col if c is not None}) < 2:
            continue
        best = None
        for name, idx in subsets:
            idx = [i for i in idx if col[i] is not None and at[i] - min(0.0, L) <= cut]
            if len(idx) < LEAST:
                continue
            rows = [[col[i]] + ([sp_col[i]] if sp_col else []) for i in idx]
            f = oos2(rows, [ys[i] for i in idx])
            if f["r2"] <= -0.5:
                continue
            gain = f["r2"] - max(0.0, base[name])
            if best is None or gain > best[1]:
                best = (f, gain, name, idx)
        if s in ctx.get("dormant", set()) and (best is None or best[1] < GAIN):
            idx = list(range(len(ys)))
            w = stats.fit([[col[i]] for i in idx], ys, 1e-3)
            tot = len(ys) * stats.var(ys)
            r2 = 1.0 - stats.sse(w, [[col[i]] for i in idx], ys) / tot if tot > 0 else -1.0
            if r2 >= DORMANT_R2:
                out.append({"sensor": s, "lag": L, "r2": r2, "gain": r2, "slope": w[1], "signs": [0, 0],
                            "rows": "all, in sample (dormant)", "follows": False, "ok": True, "in_sample": True,
                            "n": len(ys)})
                continue
        if best is None:
            continue
        f, gain, name, idx = best
        ok = not (f["signs"][0] and f["signs"][1] and f["signs"][0] != f["signs"][1])
        follows = False
        if s in ends and ok and gain >= GAIN:
            if (s, name) not in after:
                late = [i for i in idx if at[i] + P <= cut]        # read after it, never after the cut
                after[(s, name)] = max(oos2([[se.at(at[i] + F)] + ([sp_col[i]] if sp_col else []) for i in late],
                                            [ys[i] for i in late])["r2"] for F in (P / 2, P))
            follows = after[(s, name)] >= f["r2"]
        # (a stock its valves fill, at once or after a delay, that its decisions rise with, or one they drain that
        # its decisions rise as it falls, echoes them: more called, more on shift. A balancing controller fills
        # what it senses the less the more there is, and drains it the more)
        if act["what"].startswith(("flow:", "field:")) and (
                (s in ctx.get("fills", ()) and f["w"][1] > 0) or (s in ctx.get("drains", ()) and f["w"][1] < 0)):
            follows = True
        out.append({"sensor": s, "lag": L, "r2": f["r2"], "gain": gain, "slope": f["w"][1], "signs": f["signs"],
                    "rows": name, "follows": follows, "ok": ok and gain >= GAIN and not follows, "n": len(idx)})
    return out


def _hz_fields(rec: Record, act: dict, ctx: dict, src_col) -> dict:
    """The other numbers each decision met (``hazard``'s copies to beat and caps to censor by): for a number its records
    carry, the record's other numbers; for its valves' counts each period, what the main valve's source held."""
    fam = ctx.get("fam")
    if act["what"].startswith("field:") and fam is not None:
        pts = rec.field(fam, act["path"], train_only=True, eids=True)
        out = {}
        for path in rec.paths(fam):
            if path == act["path"]:
                continue
            col = [rec.nums.get(e, {}).get(path) for _, _, e in pts]
            if sum(1 for v in col if v is not None) >= len(pts) // 2:
                out[f"rec:{path}"] = col
        return out
    return {"src": src_col} if src_col is not None else {}


def _fit_hazard(rec: Record, act: dict, sensors: dict, lags: list[float], ctx: dict) -> list[dict]:
    """``_fit_sensor`` by ``hazard.evaluate``: each sensor at each lag scored held out, in bits, as when the controller
    acts (a hazard on its error past a deadband) plus how much (a size law fitted on its uncensored decisions: an output
    at its clamp, or an amount as much as its source held, is censored), against persistence and every copy of a number
    its record carries; each sensor at its best lag (the shortest within a bit). The best ``HZ_TOP`` of a series are then
    put to ``HZ_SHIFTS`` circular shifts of the sensor (its timing broken, its trend kept): a law no better on the real
    timing than on a shifted one is no loop. The fit's ``r2`` is a monotone stand-in for its bits (``0.2 + 0.79 (1 -
    2^-bits/20)``) so the rest of the layer ranks by them; ``hazard`` carries the law (its form, setpoint, deadband and
    slip rate)."""
    from . import hazard as hz
    if act.get("integral"):
        return []                                     # (the velocity forms are among the laws: no change series)
    own, sp = ctx.get("own", {}), ctx.get("sp")
    ys, at = act["y"], act["at"]
    cut = rec.cut
    kind = "level" if act.get("level") else "amount"
    src = ctx.get("src")
    src_col = _samples(sensors[src], own.get(src), at, 0.0) if src in sensors else None
    fields = _hz_fields(rec, act, ctx, src_col)
    sp_col = [sp.at(t) for t in at] if sp is not None else None
    memo = getattr(rec, "memo", None)
    shared = None
    if memo is not None:
        shared = ("hz", act["what"], tuple(ys), tuple(at), kind, tuple(lags), cut,
                  tuple(src_col) if src_col is not None else None, tuple(sp_col) if sp_col is not None else None,
                  tuple(sorted(fields)))
        shared = memo.setdefault("fit-keys", {}).setdefault(shared, len(memo["fit-keys"]) + 1)
    per: dict = {}
    dormant = ctx.get("dormant", set())
    out: list = []
    for s, se in sensors.items():
        key = None
        if shared is not None:
            fs, fo = fingerprint(rec, se, memo), fingerprint(rec, own.get(s), memo)
            if fs is not None and fo is not None:
                key = ("hzfit", shared, s, fs, fo)
        got = memo.get(key) if key is not None else None
        if got is None:
            got = _hz_one(rec, act, se, own.get(s), lags, kind, fields, sp_col)
            if key is not None:
                memo[key] = got
        if got:
            per[s] = got
        elif s in dormant:
            # (a dormant stock, moved in one half of the record only, has no held-out half to judge it on: fitted in
            #  sample, as before, and said so)
            out += [dict(f) for f in _fit_one(rec, act, s, se, lags, ctx, src_col,
                                               [v or 0.0 for v in sp_col] if sp_col else None,
                                               [("all", list(range(len(ys))))], {"all": 0.0}) if f.get("in_sample")]
    def follows_(s_, ev_):
        sg = ev_["law"]["sign"] or 1
        return act["what"].startswith(("flow:", "field:")) and (
            (s_ in ctx.get("fills", ()) and sg > 0) or (s_ in ctx.get("drains", ()) and sg < 0))
    # (put to the null: the best that do not merely follow its decisions)
    top = sorted((k for k in per if not follows_(k, per[k][3])), key=lambda k: -per[k][0])[:HZ_TOP]
    # (the decisions it was fitted on, by ``_subsets``' name: its uncensored ones, those its source did not cap)
    rows = "uncapped" if kind == "amount" and src_col is not None else "all"
    for s, (g, L, r, ev) in per.items():
        ok = True
        shift = None
        pval = None
        if s in top and HZ_SHIFTS:
            n = HZ_P_SHIFTS
            key = None
            if shared is not None:
                fs, fo = fingerprint(rec, sensors[s], memo), fingerprint(rec, own.get(s), memo)
                if fs is not None and fo is not None:
                    key = ("hzshift", shared, s, fs, fo, L, n)
            got = memo.get(key) if key is not None else None
            if got is None:
                from .claims import Q             # (its p joins the model's false discovery rate: stopped once over)
                full = hz.evaluate(r, shifts=n, q=Q)
                got = (bool(full.get("ok")), full.get("shift_max"), full.get("p"))
                if key is not None:
                    memo[key] = got
            ok, shift, pval = got
        elif s not in top:
            ok = False                                # (not put to the null: never a loop's sensor on its own)
        law = ev["law"]
        sign = law["sign"] or 1
        follows = follows_(s, ev)
        # (its valves' net mixes valves that may be two loops' (a dispatch beside its retry): taken over one valve's
        #  own series only when clearly better)
        r2 = 0.2 + 0.79 * (1 - 2 ** (-(g / HZ_NET if act["what"] == "net" else g) / 20.0))
        if law["eps"] > HZ_RELATION:
            r2 = 0.2 + 0.1 * (r2 - 0.2)   # (a law it slips from more often than not ranks below any it keeps to)
        out.append({"sensor": s, "lag": L, "r2": r2, "r2_best": r2, "gain": r2, "slope": float(sign),
                    "signs": [sign, sign], "rows": rows, "follows": follows,
                    "ok": bool(ok) and not follows, "n": len(r["u"]),
                    "hazard": {"bits": round(g, 1), "form": law["form"],
                               "sp": None if law.get("sp") is None else round(float(law["sp"]), 4),
                               "eps": round(law["eps"], 3),
                               # (a line's slope on the level, ``lin``/``lina``: ``r2`` and ``slope`` above are stand-ins
                               #  for its bits and its sign, never a fit's own)
                               "k": round(float(law["law"]["w"][1]), 4) if law["form"] in ("lin", "lina") else None,
                               "deadband": round(law.get("deadband") or 0.0, 4), "exact": law.get("exact_test"),
                               "moves": law.get("moves_test"),
                               # (the moves its slip share was measured on, and how many sizes they take: ``claims``)
                               "moves_train": law.get("moves_train"), "sizes": law.get("sizes"),
                               "shift_max": None if shift is None else round(shift, 1),
                               "p": None if pval is None else round(pval, 4)}})
    return out


def _hz_one(rec: Record, act: dict, se, own, lags: list[float], kind: str, fields: dict, sp_col) -> tuple | None:
    """One sensor's best lag by ``hazard.evaluate`` (no shifts): ``(bits over persistence, lag, rows, evaluation)``,
    None when no law of it beats persistence and every copy."""
    from . import hazard as hz
    ys, at = act["y"], act["at"]
    best = None
    cands = []
    for L in lags:
        x = _samples(se, own, at, L)
        x = [None if v is None or at[i] - min(0.0, L) > rec.cut else v for i, v in enumerate(x)]
        if sp_col is not None:                        # (a handed setpoint: what it acts on is the error)
            x = [None if v is None or sp_col[i] is None else v - sp_col[i] for i, v in enumerate(x)]
        if len({v for v in x if v is not None}) < 2:
            continue
        r = hz.rows_of(["o"] * len(at), at, ys, x, kind, fields=fields)
        if len(r["u"]) < 2 * LEAST:
            continue
        same = sum(1 for a, b in zip(r["x"], r["u"]) if abs(a - b) < 1e-9)
        if same >= hz.COPY * len(r["u"]):
            continue                                  # (the decision is this stock's reading, not a law of it)
        cands.append((L, r, _hz_screen(r)))
    # (the full score at the lags a cheap screen likes best, and at the shortest: a lag is chosen by the score, never
    #  by the screen, but the screen spares the score the lags no law reads)
    keep = {c[0] for c in sorted(cands, key=lambda c: -c[2])[:HZ_LAGS]}
    keep |= {c[0] for c in cands if c[0] <= 0}   # (and every lag at or before its record: a reading its own record
    #                                              logs is read just after it, the one before it a pass stale)
    for L, r, _ in cands:
        if L not in keep:
            continue
        ev = hz.evaluate(r, shifts=0)
        if not ev.get("law") or ev["gain"] <= 0 or not ev["beats"]["copies"] or ev["copy_of"]:
            continue
        if ev["law"]["form"] in ("pi", "pia") and ev["law"].get("sp") is None:
            continue                                  # (a velocity law with no integral part holds nothing: no loop)
        if best is None or ev["gain"] > best[0] + 1.0 or (abs(ev["gain"] - best[0]) <= 1.0 and abs(L) < abs(best[1])):
            best = (ev["gain"], L, r, ev)
    return best


def _hz_screen(r: dict) -> float:
    """A cheap screen of one sensor's lag for ``_hz_one``: how strongly the decisions (a level's, and its moves) go with
    the reading, ``|r|``."""
    x, u = r["x"], r["u"]
    out = abs(stats.corr(x, u)) if len(set(u)) > 1 else 0.0
    if r["kind"] == "level":
        ii = [i for i in range(len(u)) if r["up"][i] is not None]
        dv = [u[i] - r["up"][i] for i in ii]
        if len(set(dv)) > 1:
            out = max(out, abs(stats.corr([x[i] for i in ii], dv)))
    return out if out == out else 0.0


def _shortest(fits: list[dict], tol: float = 0.1) -> list[dict]:
    """A sensor's fits across lags are often flat (a slow stock, an integral controller): of the lags whose fit is
    within reach of the sensor's best, the shortest is said, so a loop's lag is the least the record asks for. Within
    reach: ``tol`` of the best (a share of it), or, on a weak fit of few decisions, what its sampling alone moves an
    out-of-sample R² by, ``(1 - best) / sqrt(n)`` (a staffing level fitted on 47 decisions at R² 0.21 tells 0 s from
    3600 s apart by nothing the noise does not). The fit kept is the shortest lag's; its ``r2_best`` the sensor's best,
    which is its strength (``_best``)."""
    best: dict = {}
    for f in fits:
        if f["ok"] and f["r2"] > best.get(f["sensor"], (-9.0, 0))[0]:
            best[f["sensor"]] = (f["r2"], f.get("n") or 0)
    keep = {}
    for f in fits:
        if not f["ok"]:
            continue
        b, n = best[f["sensor"]]
        reach = max(tol * b, (1.0 - b) / math.sqrt(n) if n > 0 and b < 1.0 else 0.0)
        if f["r2"] < b - reach:
            continue
        k = f["sensor"]
        if k not in keep or abs(f["lag"]) < abs(keep[k]["lag"]):
            keep[k] = f
    for f in keep.values():
        f["r2_best"] = best[f["sensor"]][0]
    return [f for f in fits if not f["ok"]] + list(keep.values())


def handed_values(rec: Record, reads: dict) -> dict:
    """``{(inner family, path): (outer family, path)}``: a value one controller's records carry that another's records
    set (equal, held, at ``EQUAL`` of the inner's records or more): the setting handed down a cascade."""
    series = {}
    for fam in rec.other_fams:
        for path in rec.paths(fam):
            r = reads.get(f"{fam_name(fam)}:{path}")
            if r is not None and (r.get("stock") or r.get("aux")):
                continue                             # a reading two records share is a gauge, not a setting
            pts = rec.field(fam, path, train_only=True)
            if len(pts) >= LEAST and len({v for _, v in pts}) >= 3:
                series[(fam, path)] = pts
    from . import record as _record
    memo = getattr(rec, "memo", None) if _record.SHARED else None
    key = ("handed", rec.cut, tuple(series)) if memo is not None else None   # (a family's values: the record's alone)
    got = memo.get(key) if key is not None else None
    if got is not None:
        out = dict(got)
    else:
        out = _handed_pairs(rec, series)
        if key is not None:
            memo[key] = dict(out)
    rec.handed_keys = handed_by_object(rec, series, out)
    for k, (v, _) in rec.handed_keys.items():
        out[k] = v
    return out


def _handed_pairs(rec: Record, series: dict) -> dict:
    """``handed_values``' pairs held across objects: each series against each other family's."""
    out = {}
    helds = {k: Held(qts) for k, qts in series.items()}       # (each built once, not once a pair)
    for (fa, pa), pts in series.items():
        for (fb, pb), qts in series.items():
            if fa == fb:
                continue
            h = helds[(fb, pb)]
            hit = n = 0
            for t, v in pts:
                u = h.at(t)
                if u is None:
                    continue
                n += 1
                hit += abs(u - v) <= 1e-9 * max(1.0, abs(v))
            if n >= LEAST and hit >= EQUAL * n and qts[0][0] <= pts[-1][0]:
                # the earlier-stamped is the setter: the outer decides, the inner reads it after
                lead = stats.mean([t - (h.times[bisect_right(h.times, t) - 1]) for t, _ in pts if h.at(t) is not None])
                if lead >= 0:
                    out[(fa, pa)] = (fb, pb)
    # a pair both ways is one value: the setter is the one whose records come first more often
    for k, v in list(out.items()):
        if out.get(v) == k:
            a = rec.field(k[0], k[1], True)
            b = rec.field(v[0], v[1], True)
            if len(a) > len(b) or (len(a) == len(b) and a[0][0] > b[0][0]):
                out.pop(v, None)
            else:
                out.pop(k, None)
    return out


KEYED_LEAST = 2        # objects a value handed object by object is matched over, at least
SOON = 30.0            # (s) ... the setter's record of it stamped this soon after the inner's at most
KEYED_EQUAL = 0.8      # ... equal at this share of the inner's records (a setter's records may skip a step the inner
                       # took: a scale-up in three passes a minute apart, the Deployment's watch said only the last)


def handed_by_object(rec: Record, series: dict, found: dict) -> dict:
    """``{(inner family, path): ((outer family, path), (inner key path, outer key path))}``: a value a controller's
    records carry that another family's records set object by object, matched by the words naming the object in
    each (a ReplicaSet's records carry its Deployment's spec.replicas, each named by its app; the Deployments' own
    records set them, the HPA moving each). Four Deployments' values interleaved are no one value held across them,
    so ``handed_values`` never matches them; here each object's is held apart (``KEYED_EQUAL`` of the inner's records,
    ``LEAST`` at least, over ``KEYED_LEAST`` objects or more). The setter may be any family, a materialization's too."""
    words: dict = {}

    def words_of(fam):
        if fam not in words:
            words[fam] = rec.words(fam)
        return words[fam]
    setters = {}
    for fam in rec.by_fam:
        for path in rec.paths(fam):
            pts = rec.field(fam, path, train_only=True, eids=True)
            if len(pts) >= LEAST and len({v for _, v, _ in pts}) >= 2:
                setters[(fam, path)] = pts
    out: dict = {}
    for (fa, pa), _pts in series.items():
        if (fa, pa) in found:
            continue
        pts = rec.field(fa, pa, train_only=True, eids=True)
        va = {v for _, v, _ in pts}
        best = None
        for (fb, pb), qts in setters.items():
            if fb == fa or len(va & {v for _, v, _ in qts}) < 0.5 * len(va):
                continue
            wa, wb = words_of(fa), words_of(fb)
            for ka, ma in wa.items():
                A = set(ma.values())
                for kb, mb in wb.items():
                    B = set(mb.values())
                    if len(A & B) < max(KEYED_LEAST, 0.5 * len(A)):
                        continue
                    held: dict = {}
                    for t, v, e in qts:
                        if e in mb:
                            held.setdefault(mb[e], []).append((t, v))
                    hs = {k: Held(x) for k, x in held.items()}
                    hit = n = 0
                    keys = set()
                    for t, v, e in pts:
                        h = hs.get(ma.get(e))
                        if h is None:
                            continue
                        # (the value it held then, or the one its next record says within ``SOON``: a watch stream
                        #  stamps the object set after the one it set, its ReplicaSet, seconds later)
                        i = bisect_right(h.times, t)
                        near = h.vals[max(0, i - 1):i] + [h.vals[j] for j in range(i, len(h.times))
                                                          if h.times[j] <= t + rec.secs(SOON)][:1]
                        if not near:
                            continue
                        n += 1
                        keys.add(ma[e])
                        hit += any(abs(u - v) <= 1e-9 * max(1.0, abs(v)) for u in near)
                    if n >= LEAST and len(keys) >= KEYED_LEAST and hit >= KEYED_EQUAL * n:
                        score = (hit / n, n)
                        if best is None or score > best[0]:
                            best = (score, (fb, pb), (ka, kb))
        if best is not None:
            out[(fa, pa)] = (best[0], best[1], best[2])
    # (one value handed a family: its records' other numbers equal to it most of the time, the replicas its pods
    #  reached, are what it reached, not what it was handed)
    both = [k for k, x in out.items() if any(j[0] == x[1][0] and y[1][0] == k[0] for j, y in out.items())]
    for k in both:                                  # (both ways: the record shows neither setting the other)
        out.pop(k)
    top: dict = {}
    for (fa, pa), x in out.items():
        if fa not in top or x[0] > out[top[fa]][0]:
            top[fa] = (fa, pa)
    return {k: (out[k][1], out[k][2]) for k in top.values()}


END = 0.9              # a word an object's events carry once, as its last, in this share of the objects carrying it
                       # or more (and never its first): the object's end (a watch's DELETED, a target deregistered)


def lives(rec: Record, rp: dict) -> tuple[dict, dict]:
    """A materialization's objects' lives and names: ``({object: end time or None}, {word path: {object: value}})``. An
    object's end is the first of its events carrying a word that ends lives (``END``: once an object, its last event,
    never its first, carried by a fifth of the objects or more, three at least); its names, the first value of each
    word its events carry."""
    cache = rec.__dict__.setdefault("_lives", {})
    if rp["name"] in cache:
        return cache[rp["name"]]
    objs = rp["objects"]
    seen: dict = {}
    names: dict = {}
    for o, xs in objs.items():
        at: dict = {}
        for i, (_t, _s, e) in enumerate(xs):
            for path, v in texts(rec.data.get(e)).items():
                at.setdefault((path, v), []).append(i)
                names.setdefault(path, {}).setdefault(o, v)
        for k, ix in at.items():
            c = seen.setdefault(k, [0, 0, 0])
            c[0] += 1
            c[1] += len(ix) == 1 and ix[0] == len(xs) - 1
            c[2] += ix[0] == 0
    ends = {k for k, (n, last, first) in seen.items()
            if n >= max(3, 0.2 * len(objs)) and last >= END * n and not first}
    end: dict = {}
    for o, xs in objs.items():
        end[o] = next((t for t, _s, e in xs if ends and any(texts(rec.data.get(e)).get(a) == b for a, b in ends)),
                      None) if ends else None
    cache[rp["name"]] = (end, names)
    return end, names


def counted(rec: Record) -> dict:
    """``{family: {path: (materialization, states, name path)}}``: the numbers a controller's records carry that read, object
    by object, a count of a materialization's objects named alike (a ReplicaSet's ``status.readyReplicas`` and the pods
    with its ``app`` label, alive, in the states counted): read at each record's instant they track that count
    (``structure.TRACK_R`` and its slope, one for one, as a reading tracks a stock), over ``KEYED_LEAST`` objects or
    more. Such a number is what the controller saw, never its decision (its decision is what it moved: its valves)."""
    from .structure import TRACK_R, TRACK_SLOPE
    out: dict = {}
    for fam in rec.other_fams:
        ids = [e for e in rec.by_fam.get(fam, []) if rec.when[e] <= rec.cut]
        if len(ids) < LEAST:
            continue
        paths = [pa for pa, n in rec.paths(fam).items() if n >= LEAST]
        if not paths:
            continue
        wa = rec.words(fam)
        for rp in rec.materializations:
            end, names = lives(rec, rp)
            for ka, ma in wa.items():
                A = set(ma.values())
                for kb, mb in names.items():
                    if len(A & set(mb.values())) < max(KEYED_LEAST, 0.5 * len(A)):
                        continue
                    for combo in [(s_,) for s_ in rp["states"]] + [tuple(rp["states"])]:
                        lv: dict = {}                   # the count of each name's live objects in the states
                        for o, xs in rp["objects"].items():
                            nm = mb.get(o)
                            if nm is None or nm not in A:
                                continue
                            se = lv.setdefault(nm, Series())
                            was = False
                            stop = end.get(o)
                            for t, st, _e in xs:
                                if stop is not None and t >= stop:
                                    break
                                now = st in combo
                                if now != was:
                                    se.add(t, 1.0 if now else -1.0)
                                    was = now
                            if was and stop is not None:
                                se.add(stop, -1.0)
                        for pa in paths:
                            if pa in out.get(fam, {}):
                                continue
                            v, c, keys, prev = [], [], set(), {}
                            up = down = 0
                            for e in ids:
                                x = rec.nums.get(e, {}).get(pa)
                                nm = ma.get(e)
                                if x is None or nm not in lv:
                                    continue
                                v.append(x)
                                c.append(lv[nm].at(rec.when[e] - TIE))
                                keys.add(nm)
                                if nm in prev:
                                    up += c[-1] > prev[nm]
                                    down += c[-1] < prev[nm]
                                prev[nm] = c[-1]
                            # (a level that rises and falls: a count that only grows, of objects in a state they never
                            #  leave, tracks anything that grows with the record)
                            if len(v) < LEAST or len(keys) < KEYED_LEAST or len(set(c)) < 3 or min(up, down) < 2:
                                continue
                            if stats.corr(v, c) >= TRACK_R and TRACK_SLOPE[0] <= stats.slope(c, v) <= TRACK_SLOPE[1]:
                                out.setdefault(fam, {})[pa] = (rp["name"], list(combo), ka)
    return out


def setpoint_paths(rec: Record, handed: dict) -> dict:
    """``{family: {path}}``: the numbers a controller's records carry equal to the value it is handed on its own records
    (``KEYED_EQUAL`` of them; a ReplicaSet's ``status.replicas``, its ``spec.replicas`` once made): the setpoint again,
    never its decision."""
    out: dict = {}
    for fi, pi in handed:
        mine = {e: v for _t, v, e in rec.field(fi, pi, train_only=True, eids=True)}
        for pa in rec.paths(fi):
            if pa == pi:
                continue
            got = [(v, mine[e]) for _t, v, e in rec.field(fi, pa, train_only=True, eids=True) if e in mine]
            if len(got) >= LEAST and sum(abs(a - b) <= 1e-9 * max(1.0, abs(a)) for a, b in got) >= KEYED_EQUAL * len(got):
                out.setdefault(fi, set()).add(pa)
    return out


OWNED = 0.5            # a flow whose moves, this share of them or more, come within a pass of a record naming the same
                       # object (by the words both carry), is that controller's valve: the objects it makes and ends
OWNED_KIND = 0.8       # ... and its moves this share of their kind of event or more (a pod's ADDED: each one a pod made)
FOLDED = True          # the judge reads an owned valve's moves by folding its materialization (loopjudge._folded_moves), so a
                       # flow whose moves are a few of their kinds' events (each object's first: a pod made by a change
                       # its making was recorded after) is a valve too (off: OWNED_KIND, the judge reading its kinds)
OWNED_EARLY = 5.0      # (s) ... a move stamped this much before the record at most (the watch stamps the ReplicaSet's
                       # status after the pods it made)
OWNED_TIMING = True    # an owned controller's period and lag read off its passes (``owned_timing``), not its records
OWNED_END = True       # a pass's setpoint is its object's record up to OWNED_EARLY after the pass's last move, not its
                       # first: a ReplicaSet makes a pass's pods over several seconds and its record saying the new
                       # replicas comes as they are made (a new one's first record says 0; aws-sim's loops-act: 9 s after
                       # the first pod); off: after the first move


def _object_of(rp: dict) -> dict:
    """``{event id: object}`` of a materialization's objects' events."""
    cache = rp.setdefault("_obj_of", {})
    if not cache:
        for o, xs in rp["objects"].items():
            for _t, _s, e in xs:
                cache[e] = o
    return cache


def owned_valves(rec: Record, fam: tuple, key: str, flows: dict, taken: set, P: float) -> dict:
    """``{flow: name path}``: the flows a controller handed its setpoint object by object moves by the objects it owns
    (a ReplicaSet's pods, created and deleted: each pod carries its ReplicaSet's ``app``). A flow of a materialization whose
    objects carry the words the controller's records name theirs by (``key``, the setpoint's own key), and whose moves
    come, ``OWNED`` of them, within one pass of a record naming the same object (``P`` after it, or ``OWNED_EARLY``
    before it), is the controller's valve even where its moves are not within ``window`` of a record (a ReplicaSet's
    surplus pods end once their grace is over, seconds to half a minute after). Its decision is then those moves, record
    by pass (``owned_passes``)."""
    ma = rec.words(fam).get(key) or {}
    A = set(ma.values())
    if len(A) < KEYED_LEAST:
        return {}
    recs: dict = {}
    for e, nm in ma.items():
        if rec.when[e] <= rec.cut:
            recs.setdefault(nm, []).append(rec.when[e])
    for v in recs.values():
        v.sort()
    early = OWNED_EARLY
    out: dict = {}
    for fn, x in flows.items():
        if fn in taken or x.get("kind") != "count" or not x.get("materialization") or not x.get("eids"):
            continue
        if x.get("from") is not None and x.get("to") is not None:
            continue                     # (it moves objects between states: not one that makes or ends them)
        if not FOLDED and any(n < OWNED_KIND * len(rec.by_fam.get(f, ())) for f, n in (x.get("fams") or {}).items()):
            continue                     # (its moves are a few of their kind's events: its kind of event is no record
            #                               of what it made, and the judge reads a valve by its kinds of event)
        rp = next((p for p in rec.materializations if p["name"] == x["materialization"]), None)
        if rp is None:
            continue
        _end, names = lives(rec, rp)
        of = _object_of(rp)
        best = None
        for kb, mb in names.items():
            if len(A & set(mb.values())) < max(KEYED_LEAST, 0.5 * len(A)):
                continue
            hit = n = 0
            for t, e in zip(x["times"], x["eids"]):
                if t > rec.cut:
                    continue
                nm = mb.get(of.get(e))
                if nm is None:
                    continue
                n += 1
                rs = recs.get(nm) or []
                i = bisect_right(rs, t + early)
                hit += bool(i) and t - rs[i - 1] <= P
            if n >= LEAST and hit >= OWNED * n and (best is None or hit / n > best[0]):
                best = (hit / n, kb, hit)
        if best is not None:
            out[fn] = (best[1], best[2], x["materialization"])
    # (the objects it owns are one kind: the materialization whose moves follow its records most often)
    by: dict = {}
    for fn, (kb, hits, pj) in out.items():
        by[pj] = by.get(pj, 0) + hits
    if not by:
        return {}
    top = max(by, key=by.get)
    got = {fn: kb for fn, (kb, _h, pj) in out.items() if pj == top}
    # (the end of the objects it makes is its too, though none has ended yet in the record it learns from: a
    #  ReplicaSet scaled down ends the pods it made; named alike)
    made = {flows[fn]["to"] for fn in got if flows[fn].get("from") is None and flows[fn].get("to")}
    kb0 = next(iter(got.values()))
    for fn, x in flows.items():
        if (fn not in got and fn not in taken and x.get("materialization") == top and x.get("to") is None
                and x.get("from") in made and all(FOLDED or n >= OWNED_KIND * len(rec.by_fam.get(f, ()))
                                                  for f, n in (x.get("fams") or {}).items())):
            got[fn] = kb0
    return got


PASS_GAP = 10.0         # (s) moves of one object's own within this of each other are one pass's (one decision)


def owned_passes(rec: Record, fam: tuple, key: str, flows: dict, owned: dict, signs: dict,
                 train_only: bool = True) -> list[tuple[float, str, float, float, float]]:
    """A controller's decisions as the moves of the objects it owns, ``[(time, object, action, level before)]``: the
    moves of its owned valves (``owned_valves``) of each object its records name (an object's pods: those carrying
    its ``app``), signed by their effect (``directions``: +1 made, -1 ended), grouped into passes (moves of one object's
    within ``PASS_GAP`` of each other), each pass one decision, its action their sum; and the level it acted on, the
    object's own live count before the pass (its moves since the record began: what it made less what it ended); and the
    pass's last move."""
    names = set((rec.words(fam).get(key) or {}).values())
    moves: dict = {}
    for fn, kb in owned.items():
        x = flows[fn]
        rp = next((p for p in rec.materializations if p["name"] == x["materialization"]), None)
        if rp is None:
            continue
        mb = lives(rec, rp)[1].get(kb) or {}
        of = _object_of(rp)
        for t, e in zip(x["times"], x["eids"]):
            nm = mb.get(of.get(e))
            if nm in names:
                moves.setdefault(nm, []).append((t, float(signs.get(fn, 1))))
    gap = PASS_GAP
    out = []
    for nm, ms in moves.items():
        ms.sort()
        lv, cur = 0.0, None
        for t, sg in ms:
            if cur is not None and t - cur[4] <= gap:
                cur[2] += sg
                cur[4] = t
            else:
                if cur is not None:
                    out.append(tuple(cur))
                cur = [t, nm, sg, lv, t]
            lv += sg
        if cur is not None:
            out.append(tuple(cur))
    out.sort()
    return [d for d in out if not train_only or d[0] <= rec.cut]


def owned_rows(rec: Record, fam: tuple, info: dict, flows: dict, train_only: bool = True) -> list[tuple]:
    """Each owned decision ``(time, error, action)``: the setpoint the object's own latest record held (up to
    ``early`` after the pass's last move, ``OWNED_END``: the watch stamps the record after the pods it made) less the object's live
    count before the pass."""
    ma = rec.words(fam).get(info["key"]) or {}
    held: dict = {}
    for t, v, e in rec.field(fam, info["setpoint"], eids=True):
        if e in ma:
            held.setdefault(ma[e], []).append((t, v))
    hs = {k: Held(x) for k, x in held.items()}
    out = []
    for t, nm, y, lv, end in owned_passes(rec, fam, info["key"], flows, info["names"], info["signs"], train_only):
        h = hs.get(nm)
        sp = h.at((end if OWNED_END else t) + info["early"]) if h is not None else None
        if sp is not None:
            out.append((t, sp - lv, y))
    return out


def owned_loop(rec: Record, fam: tuple, flows: dict, valves: dict, firsts: set, P: float, keyed: dict,
               apart: dict) -> tuple[dict, dict | None]:
    """A controller whose decisions are the objects it makes and ends (``owned_valves``), fitted object by object on
    its error, ``(valves, info)``: each pass's action (``owned_passes``) against the setpoint its records hold for that
    object less the object's live count (``owned_rows``), out of sample (``oos2``: R² ``R2_MIN``, the halves' slopes
    agreeing). Its objects are named by the word its records carry that the valves' objects carry too (the key its
    handed setpoint is matched by, when it is handed one; else the word naming the most of them). The setpoint is the
    number it is handed, held object by object by its own records, or the level its records carry object by object
    (not what it read, ``counted``) that explains its passes best: a ReplicaSet's spec.replicas, before the Deployments'
    records say it. ``info["fit"]`` says the fit; None when there is no such loop."""
    if len([e for e in rec.by_fam.get(fam, []) if rec.when[e] <= rec.cut]) < LEAST:
        return {}, None
    taken = {v for f, vs in valves.items() if f != fam for v in vs}
    hk = next(((k, x) for k, x in keyed.items() if k[0] == fam), None)
    keys = list(dict.fromkeys(([hk[1][1][0]] if hk is not None else []) + list(rec.words(fam))))
    top = None
    for ka in keys:                           # (each word naming its objects tried: the one its passes follow best)
        owned = owned_valves(rec, fam, ka, flows, taken, P)
        if not owned:
            continue
        sg = owned_signs(flows, owned, firsts)
        if 1 not in sg.values():
            continue                          # (nothing it makes: what it ends alone says no level)
        sps = [hk[0][1]] if hk is not None else []
        for path, n in sorted(rec.paths(fam).items()):
            if n < LEAST or path in apart.get(fam, ()) or path in sps:
                continue
            vs = [v for t, v in handed_series(rec, fam, path, ka) if t <= rec.cut]   # (held object by object)
            if len(set(vs)) >= 3 and level(vs):
                sps.append(path)
        # (the pass and the stamp's skew are the controller's own burst, seconds on any clock: never scaled)
        info = {"key": ka, "names": owned, "signs": sg, "most": P, "early": OWNED_EARLY, "gap": PASS_GAP,
                "setpoints": sps}
        for path in sps:
            rows = owned_rows(rec, fam, {**info, "setpoint": path}, flows)
            if len(rows) < LEAST or len({r[1] for r in rows}) < 2:
                continue
            f = oos2([[r[1]] for r in rows], [r[2] for r in rows])
            if "signs" not in f:
                continue
            sg2 = f["signs"]
            ok = f["r2"] >= R2_MIN and not (sg2[0] and sg2[1] and sg2[0] != sg2[1]) and f["w"][1] > 0
            if top is None or (ok, f["r2"]) > (top[2]["ok"], top[2]["r2"]):
                top = (owned, {**info, "setpoint": path},
                       {"r2": round(f["r2"], 4), "slope": f["w"][1], "halves": sg2, "n": len(rows), "ok": ok})
    if top is None:
        return {}, None
    return top[0], {**top[1], "fit": top[2]}


IDLE = 3.0             # a gap between an owned controller's passes this many times their median or more: it had nothing
                       # to do (no change came for it to answer), not a long wait


def owned_timing(rec: Record, fam: tuple, info: dict, flows: dict) -> dict | None:
    """How often a controller that makes and ends the objects it owns decides, and how long a change waits for it,
    read off its passes, not its records (a ReplicaSet's records come in bursts a second apart as it writes each
    object's status; its passes, a minute apart or right after the HPA's): ``{period, wait, moves, passes}``. Its
    passes are its objects' passes (``owned_passes``) taken together where they come within ``PASS_GAP`` of each other
    (one pass of the controller over all its objects); ``period`` the median gap between them; ``wait`` the mean time
    from a change at a random moment to its next pass (the gaps' second moment over twice their first: half the period
    when it keeps one, more when its passes come unevenly), over the gaps it was passing (one ``IDLE`` times the median
    or longer had nothing to answer); ``moves`` the median time from a pass's start to its moves (the lag runs to them,
    not to the pass's first). None with fewer than four passes."""
    ps = owned_passes(rec, fam, info["key"], flows, info["names"], info["signs"])
    if not ps:
        return None
    merged: list = []
    for t, _nm, _y, _lv, end in sorted(ps):
        if merged and t - merged[-1][1] <= PASS_GAP:
            merged[-1][1] = max(merged[-1][1], end)
            merged[-1][2].append((t + end) / 2)
        else:
            merged.append([t, end, [(t + end) / 2]])
    if len(merged) < 4:
        return None
    gaps = [b[0] - a[0] for a, b in zip(merged, merged[1:])]
    md = statistics.median(gaps)
    busy = [g for g in gaps if g < IDLE * md] or gaps
    wait = sum(g * g for g in busy) / (2 * sum(busy)) if sum(busy) > 0 else md / 2
    moves = statistics.median([x - m[0] for m in merged for x in m[2]])
    return {"period": md, "wait": wait, "moves": moves, "passes": len(merged)}


READ_LOOPS = True      # a controller whose own records carry what it read and the level it hands on (``read_loop``)
READ_LAGS = (0, 1)     # its decision against the reading of the same record, or of the one before it (of its object)
READ_SHARE = 0.8       # ... the level it hands on, object by object, its inner loop's setpoint this often
READ_NEAR = 0.25       # ... within this share of it (a rollout's surge holds the old pods and the new a while)


class _Shape:
    """A family's records of one shape (the numbers they carry: an autoscaler's records among a catch-all's Events),
    read as the family is (``Record.words``, ``paths``, ``field``), the rest of the record as it is."""

    words = Record.words
    paths = Record.paths
    field = Record.field

    def __init__(self, rec: Record, fam: tuple, eids: list):
        self.rec, self.by_fam = rec, {fam: eids}
        self.when, self.nums, self.data, self.cut, self.t0 = rec.when, rec.nums, rec.data, rec.cut, rec.t0


def shapes(rec: Record, fam: tuple) -> list[list]:
    """A family's records by their shape (the set of numeric paths each carries), the shapes of ``2 * LEAST`` of its
    training records or more, the most first."""
    by: dict = {}
    for e in rec.by_fam.get(fam, []):
        by.setdefault(frozenset(rec.nums.get(e, {})), []).append(e)
    out = [es for k, es in by.items() if k and sum(1 for e in es if rec.when[e] <= rec.cut) >= 2 * LEAST]
    return sorted(out, key=len, reverse=True)


def _per_object(rec: Record, fam: tuple, key: str) -> dict:
    """A family's records object by object (``key``: the word naming the object), each ``[(time, numbers)]`` in time
    order, the training record's only."""
    ma = rec.words(fam).get(key) or {}
    out: dict = {}
    for e in rec.by_fam.get(fam, []):
        nm = ma.get(e)
        if nm is None or rec.when[e] > rec.cut:
            continue
        out.setdefault(nm, []).append((rec.when[e], rec.nums.get(e, {})))
    for xs in out.values():
        xs.sort(key=lambda x: x[0])
    return out


def read_loop(rec: Record, fam: tuple, apart: dict) -> dict | None:
    """A controller whose decisions are a level it holds object by object and hands on (an autoscaler's desired
    replicas, each Deployment's), moved by a reading its own records carry beside it (the CPU it read): what it senses
    is no stock but its reading, the record saying what it sensed. Of its records object by object (each word naming
    its objects tried: ``KEYED_LEAST`` of them or more), each decision is the level's change from the object's record
    before (its own units, or as a share of the level it moved from: an autoscaler moves by the ratio of its reading
    to its target), against the reading of the same record or the one before it (``READ_LAGS``), fitted out of sample
    (``oos2``: R² ``R2_MIN``, the halves' slopes agreeing, ``LEAST`` decisions that moved). A record at a bound its
    records carry for the object (a constant of each object's that the level never passes: its minimum and maximum
    replicas) says nothing of the reading (the decision was capped there) and is left out. The setpoint is a constant
    its records carry near where the line crosses no change (its target), else the crossing. None when no such loop."""
    ps = rec.paths(fam)
    n_all = len([e for e in rec.by_fam.get(fam, []) if rec.when[e] <= rec.cut])
    if n_all < 2 * LEAST:
        return None
    carried = [pth for pth, n in ps.items() if n >= 0.9 * len(rec.by_fam[fam])]
    consts = {}
    for pth in carried:
        vs = {v for _, v in rec.field(fam, pth, True)}
        if len(vs) == 1:
            consts[pth] = next(iter(vs))
    best = None
    for key, ma in rec.words(fam).items():
        objs = _per_object(rec, fam, key)
        if len(objs) < KEYED_LEAST or len(set(ma.values())) > 40:
            continue
        if max(len(xs) for xs in objs.values()) > 0.75 * sum(len(xs) for xs in objs.values()):
            continue                              # (one value holds most records: a verb, not the objects' names)
        per = {pth: {o: [x[1].get(pth) for x in xs] for o, xs in objs.items()} for pth in carried}
        # (a level it holds and moves: whole numbers, several values, changing within objects)
        levels = []
        for pth in carried:
            if pth in consts:
                continue                          # (a level that tracks a count it hands on is still its own: the
                #                                    count follows it, ``read_hands`` asks that of it)
            vals = [v for vs in per[pth].values() for v in vs if v is not None]
            moves = sum(1 for vs in per[pth].values() for a, b in zip(vs, vs[1:]) if a is not None and b is not None
                        and a != b)
            if vals and all(float(v).is_integer() for v in vals) and len(set(vals)) >= 3 and moves >= LEAST // 2:
                levels.append(pth)
        for D in levels:
            # (its bounds: a number constant for each object the level never passes, reached by some)
            bounds = []
            for pth in carried:
                if pth == D:
                    continue
                each = {o: {v for v in per[pth][o] if v is not None} for o in objs}
                if not all(len(x) == 1 for x in each.values()):
                    continue
                for side in (1, -1):
                    if all(side * (d - next(iter(each[o]))) <= 0 for o in objs for d in per[D][o] if d is not None) \
                            and any(d == next(iter(each[o])) for o in objs for d in per[D][o]):
                        bounds.append((pth, side))
            for R in carried:
                if R == D or R in consts or any(R == b for b, _ in bounds):
                    continue
                if all(len({v for v in per[R][o] if v is not None}) <= 1 for o in objs):
                    continue                      # (one value an object: an attribute of it, not what it read)
                same = all(a == b for o in objs for a, b in zip(per[R][o], per[D][o]))
                if same:
                    continue
                for k in READ_LAGS:
                    for form in ("diff", "ratio"):
                        rows = []
                        for o, xs in objs.items():
                            dv, rv = per[D][o], per[R][o]
                            bv = {b: per[b][o][0] for b, _ in bounds}
                            for i in range(max(1, k), len(xs)):
                                dp, d, r = dv[i - 1], dv[i], rv[i - k]
                                if dp is None or d is None or r is None:
                                    continue
                                if any(d == bv[b] for b in bv):
                                    continue                  # (at a bound: capped there)
                                if form == "ratio":
                                    if dp <= 0:
                                        continue
                                    y = d / dp - 1.0
                                else:
                                    y = d - dp
                                rows.append((xs[i][0], r, y, xs[i][0] - xs[i - 1][0]))
                        rows.sort()
                        if len(rows) < 2 * LEAST or sum(1 for r_ in rows if r_[2]) < LEAST:
                            continue
                        f = oos2([[r_[1]] for r_ in rows], [r_[2] for r_ in rows])
                        if "signs" not in f:
                            continue
                        sg = f["signs"]
                        ok = f["r2"] >= R2_MIN and not (sg[0] and sg[1] and sg[0] != sg[1]) and abs(f["w"][1]) > 0
                        if best is None or (ok, f["r2"]) > (best["fit"]["ok"], best["fit"]["r2"]):
                            gaps = sorted(r_[3] for r_ in rows if r_[2])
                            best = {"key": key, "decision": D, "reading": R, "lag": k, "form": form,
                                    "bounds": [b for b, _ in bounds],
                                    "fit": {"r2": round(f["r2"], 4), "slope": f["w"][1], "a": f["w"][0], "halves": sg,
                                            "n": len(rows), "ok": ok},
                                    "after": gaps[len(gaps) // 2] if gaps else 0.0}
    if best is None or not best["fit"]["ok"]:
        return None
    a, b = best["fit"]["a"], best["fit"]["slope"]
    cross = -a / b if b else None
    near = [v for pth, v in consts.items() if cross is not None and abs(v - cross) <= 0.25 * max(1.0, abs(cross))]
    best["setpoint"] = min(near, key=lambda v: abs(v - cross)) if near else cross
    # (how often it decides, object by object: its records' spacing for one object)
    gaps = sorted(b_[0] - a_[0] for xs in _per_object(rec, fam, best["key"]).values() for a_, b_ in zip(xs, xs[1:])
                  if b_[0] > a_[0])
    best["period"] = gaps[len(gaps) // 2] if gaps else 60.0
    return best


def read_hands(rec: Record, fam: tuple, info: dict, inner_fam: tuple, inner: dict, whole: Record | None = None) \
        -> str | None:
    """Whether the level a read loop holds object by object (``read_loop``) is what an owned loop's controller is
    handed as its setpoint (``owned_loop``): its objects named by a word of the inner's records that names the outer's
    (an app: a Deployment's HPA by its name, its ReplicaSets by their ``app``), the inner's setpoint summed over each
    such object's own (each ReplicaSet's replicas, held) within ``READ_NEAR`` of the outer's level held then or
    ``SOON`` after (the outer's record stamped after the inner's; a rollout's surge holds old pods and new a while),
    at ``READ_SHARE`` of the inner's records or more, ``LEAST`` at least. The word, or None."""
    outer = _per_object(rec, fam, info["key"])
    held = {o: Held([(t, x.get(info["decision"])) for t, x in xs if x.get(info["decision"]) is not None])
            for o, xs in outer.items()}
    names = set(held)
    rec = whole if whole is not None else rec        # (the inner's records: the whole record's, not one shape's)
    pts = rec.field(inner_fam, inner["setpoint"], train_only=True, eids=True)
    best = None
    for w, ma in rec.words(inner_fam).items():
        if len(names & set(ma.values())) < KEYED_LEAST:
            continue
        now: dict = {}
        hit = n = 0
        for t, v, e in pts:
            o = ma.get(e)
            own = texts(rec.data.get(e)).get(inner["key"])
            if o is None or own is None or o not in held:
                continue
            now.setdefault(o, {})[own] = v
            us = [u for u in (held[o].at(t), held[o].at(t + SOON)) if u is not None]
            if not us:
                continue
            n += 1
            tot = sum(now[o].values())
            hit += any(abs(tot - u) <= READ_NEAR * u + 1e-9 for u in us)
        if n >= LEAST and hit >= READ_SHARE * n and (best is None or hit / n > best[0]):
            best = (hit / n, w)
    return best[1] if best else None


def owned_signs(flows: dict, owned: dict, firsts: set) -> dict:
    """Each owned valve's direction in the controller's one action (``directions``: what makes objects +1, what ends
    them -1)."""
    counts = {v: [float(len(flows[v]["times"]))] * 3 for v in owned}
    return directions(counts, flows, firsts)[0] if counts else {}


def handed_series(rec: Record, fam: tuple, path: str, key: str | None = None) -> list[tuple[float, float]]:
    """The value handed down, ``(time, value)``: the family's own, or, handed object by object (``key``: the path
    naming the object in the setter's records), the sum of each object's value held (four Deployments' replicas: the
    pods their ReplicaSets hold in all)."""
    if key is None:
        return rec.field(fam, path)
    now: dict = {}
    out = []
    for t, v, e in rec.field(fam, path, eids=True):
        k = texts(rec.data.get(e)).get(key)
        if k is None:
            continue
        now[k] = v
        out.append((t, sum(now.values())))
    return out


def residence(rec: Record, model: dict) -> dict:
    """Each count stock's mean residence (s) and the share of its objects that leave it by its main way out, with that
    flow; a quantity stock's units likewise."""
    out = {}
    flows = model["flows"]
    for s, x in model["stocks"].items():
        se = x["series"]
        se._built()
        area, last, lv, ins = 0.0, rec.t0, se.initial, 0.0
        for (t, d), v in zip(se.pts, se.cum):
            if t > rec.cut:
                break
            area += lv * (t - last)
            last, lv = t, v
            ins += max(0.0, d)
        area += lv * max(0.0, rec.cut - last)
        outs = {}
        for fn, f in flows.items():
            if f["from"] == s:
                outs[fn] = sum(f["qty"][i] if f.get("qty") else 1.0 for i, t in enumerate(f["times"]) if t <= rec.cut)
        tot = sum(outs.values())
        main = max(outs, key=outs.get) if outs else None
        out[s] = {"stay": area / ins if ins else None, "main": main, "share": outs[main] / tot if tot else 0.0}
    return out


def actuation(model: dict, res: dict, flow: str, sensor: str) -> float:
    """The valve's delay to its effect: the time its objects spend in the states after it that they always leave the
    same way (and not by a valve), until they reach the sensor, the cloud or a state they settle in."""
    flows = model["flows"]
    s = flows[flow]["to"]
    total, seen = 0.0, set()
    while s is not None and s != sensor and s not in seen:
        seen.add(s)
        r = res.get(s)
        if not r or r["stay"] is None or r["share"] < 0.9 or flows.get(r["main"], {}).get("valve"):
            break
        total += r["stay"]
        s = flows[r["main"]]["to"]
    return total


LIFECYCLE = 0.5         # a materialization's events move its objects to another state at least this share of the time...
LEAVE = 0.2             # ... and this share of its objects leave their first state: else it gets no stocks, nor senses


def shares(rec: Record, proj: str) -> tuple[float, float] | None:
    """A materialization's later events that move its objects to another state, and its objects that ever leave their
    first state, as shares; None when none of its objects is in the record."""
    p = next((x for x in rec.materializations if x["name"] == proj), None)
    if p is None:
        return None
    orig = p.get("orig") or {}               # (a phase's states as the materialization's own: record.phase)
    objs = [[(t, orig.get(eid, s), eid) for t, s, eid in xs] for xs in p["objects"].values()] if orig else \
        list(p["objects"].values())
    after = sum(max(0, len(xs) - 1) for xs in objs)
    moved = sum(sum(1 for a, b in zip(xs, xs[1:]) if a[1] != b[1]) for xs in objs)
    left = sum(1 for xs in objs if any(x[1] != xs[0][1] for x in xs[1:]))
    return (moved / after if after else 0.0), (left / len(objs) if objs else 0.0)


def lifecycle(rec: Record, proj: str) -> tuple[bool, str]:
    """Whether a materialization's states are a lifecycle worth stocks: its events mostly move objects on (not an attribute
    log whose "state" is only the kind of its last event: created, then updated again and again), and a fair share of
    its objects leave their first state. ``(ok, why)``."""
    got = shares(rec, proj)
    if got is None:
        return False, "no objects of it in the events read"
    share, leave = got
    if share < LIFECYCLE:
        return False, (f"its states are mostly the kind of its last event: {share:.0%} of its objects' later events move "
                       f"them to another state (an attribute log, not a lifecycle): no stocks of it; its objects are "
                       f"counted by the materialization itself")
    if leave < LEAVE:
        return False, (f"{leave:.0%} of its objects ever leave their first state: no stock would move; no stocks of it")
    return True, f"{share:.0%} of its later events move objects on, {leave:.0%} of its objects leave their first state"


def sensed(rec: Record, stocks: dict) -> dict:
    """The stocks a loop may sense: each but a count of a materialization whose objects mostly never leave their first
    state (``LEAVE``: it gets no stocks, ``lifecycle``). Such a materialization's other states are a catch-all entered
    again and again by another controller's records (the deployment materialization's ``other``, the HPA's each minute):
    a count of them echoes that controller, and is never in the model to be sensed. (A materialization whose states are
    the kind of its last event keeps its stocks as sensors: the customers seen through their requests, the record
    re-keyed by the search.)"""
    ok: dict = {}
    for x in stocks.values():
        pj = (x.get("of") or {}).get("materialization") if x.get("kind") == "count" else None
        if pj is not None and pj not in ok:
            got = shares(rec, pj)
            ok[pj] = got is None or got[1] >= LEAVE
    return {n: x for n, x in stocks.items()
            if not (x.get("kind") == "count" and not ok.get((x.get("of") or {}).get("materialization"), True))}


def infer(rec: Record, model: dict) -> dict:
    """The loops and cascades: ``{name: loop}`` (also kept as ``model["loops"]``), and the controllers looked at."""
    flows, stocks, reads = model["flows"], model["stocks"], model["readings"]
    valves = link_valves(rec, flows)
    handed = handed_values(rec, reads)
    keyed_of = getattr(rec, "handed_keys", None) or {}
    apart = counted(rec)                  # the numbers its records carry that it read, or was handed again
    for f_, ps in setpoint_paths(rec, handed).items():
        apart[f_] = {**{p_: None for p_ in ps}, **apart.get(f_, {})}
    res = residence(rec, model)
    ctrl = {}
    prep: dict = {}                       # what each controller's sensor search saw: its null redoes it (``claims``)
    span = rec.span()
    sensors = {n: x["series"] for n, x in sensed(rec, stocks).items()}
    firsts = set()                       # the state each materialization's objects start in
    for p in rec.materializations:
        if p.get("first"):
            st = max(p["first"], key=p["first"].get)
            firsts.add(f"{p['name']}:{st}")
    for n, r in reads.items():           # a gauge of a sum of stocks (the inventory position) may be what is read
        if r.get("aux"):
            sensors[f"aux:{n}"] = r["held"]
    common: dict = {}                     # a constant every family carries (a schema number) is no one's setpoint
    for fam in rec.by_fam:
        for path in rec.paths(fam):
            vs = {v for _, v in rec.field(fam, path, True)}
            if len(vs) == 1:
                common[(path, next(iter(vs)))] = common.get((path, next(iter(vs))), 0) + 1
    outer = {fo for _, (fo, _) in handed.items()}        # (an outer controller: it hands its inner loop a value)
    for fam in rec.other_fams:
        ts = [rec.when[e] for e in rec.by_fam[fam] if rec.when[e] <= rec.cut]
        if len(ts) < LEAST:
            continue
        mine = valves.get(fam, [])
        acted = [t for v in mine for t in flows[v]["times"] if t <= rec.cut]
        P = period(ts, acted)
        said = period(ts, acted, by_passes=True)     # (how often it decides, as said: the loop's period and its lag)
        lags = sorted({rec.secs(L) for L in LAGS if rec.secs(L) <= span / 10} |
                      {k * P for k in (1, 2, 3) if k * P <= span / 10})
        acts = _actions(rec, fam, mine, flows, reads, P, handed, firsts, apart)
        owned, owned_info = owned_loop(rec, fam, flows, valves, firsts, said, keyed_of, apart)
        if not (owned_info or {}).get("fit", {}).get("ok"):
            owned, owned_info = {}, None    # (none until its fit holds: the controller read as before)
        timing = owned_timing(rec, fam, owned_info, flows) if owned_info is not None and OWNED_TIMING else None
        if timing is not None:              # (it decides once a pass, not once a record: its period and lag its passes')
            said = timing["period"]
            owned_info = {**owned_info, "timing": {k: round(v, 3) for k, v in timing.items()}}
        if not acts and owned_info is None:
            continue
        consts = {}
        for path in rec.paths(fam):
            vs = {v for _, v in rec.field(fam, path, True)}
            if len(vs) == 1 and common.get((path, next(iter(vs))), 0) < len(rec.other_fams) / 2:
                consts[path] = next(iter(vs))
        cx = {**_context(rec, fam, mine, flows, handed), "period": P, "fam": fam,
              "dormant": {n for n, x in stocks.items() if x.get("dormant")}}
        own = _own_record(flows, mine, ts[0], rec.cut)
        mine_s = {n: se for n, se in sensors.items() if n not in own}
        if HAZARD and not mine and fam not in outer:
            fits = {}       # (a family with no valve, that hands none a value, closes no loop: never scored)
        else:
            fits = {a["what"]: _fit_sensor(rec, a, mine_s, lags, cx) for a in acts}
            if HAZARD and not any(f["ok"] for fs in fits.values() for f in fs):
                # (a controller the hazard finds no law of in any of its series (a ReplicaSet's counts its records
                #  carry, each a near copy of another): fitted as before, for the claims' own tests to judge)
                fits = {a["what"]: _fit_sensor(rec, a, mine_s, lags, cx, hazard=False) for a in acts}
        prep[fam_name(fam)] = {"acts": acts, "sensors": mine_s, "lags": lags, "cx": cx, "fits": fits}
        read = {r["stock"] for r in reads.values() if r["fam"] == fam and r.get("stock")}
        read |= {f"aux:{n}" for n, r in reads.items() if r["fam"] == fam and r.get("aux")}
        ctrl[fam] = {"period": said, "wait": timing["wait"] + timing["moves"] if timing else said / 2, "acts": acts, "fits": fits, "valves": valves.get(fam, []) + [
                         v for v in owned if v not in valves.get(fam, [])], "consts": consts,
                     "records": len(ts), "read": read, "dormant": cx["dormant"], "owned": owned_info}
    loops: dict = {}
    # the controllers with valves of their own: the loops
    for fam, c in ctrl.items():
        if not c["valves"]:
            continue
        for lp in _loops_of(fam, c, flows):
            lp["sensor"], via = resolve(lp["sensor"], model, {flows[v]["to"] for v in lp["valves"]})
            if via:
                lp["reads"] = via
            lp["acts_on"] += acts_stocks(lp, flows)
            lp["lag_s"] = c["wait"] + lp["sensor_lag"] + max(
                (actuation(model, res, v, lp["sensor"]) for v in lp["valves"]), default=0.0)
            loops[lp["name"]] = lp
    # a read loop handing its level to an owned loop's controller: a cascade whose outer loop senses its reading
    if READ_LOOPS:
        for fam in rec.other_fams:
            if (ctrl.get(fam) or {}).get("owned"):
                continue                          # (a controller that makes and ends objects: its own loop)
            inner = [(f_, lp) for lp in loops.values() for f_ in rec.other_fams
                     if lp.get("owned") and lp["decides"] == fam_name(f_) and f_ != fam]
            if not inner:
                continue
            got = fi = lpi = None
            for es in shapes(rec, fam):           # (its records of one shape: a catch-all's Events apart)
                sub = _Shape(rec, fam, es)
                got = read_loop(sub, fam, apart)
                if got is None:
                    continue
                fi, lpi = next(((f_, lp) for f_, lp in inner if read_hands(sub, fam, got, f_, lp["owned"], rec)),
                               (None, None))
                if fi is not None:
                    got["hands"] = {"to": lpi["name"], "by": read_hands(sub, fam, got, fi, lpi["owned"], rec)}
                    break
            if fi is None:
                continue
            name = f"loop:{fam_name(fam)}"
            for k_ in [k_ for k_, lp in loops.items() if lp["decides"] == fam_name(fam)]:
                loops.pop(k_)                     # (read otherwise, the same records said another loop: this one is it)
            P = got["period"]
            sensor = f"read:{fam_name(fam)}:{got['reading']}"
            lpi["setpoint"] = {"loop": name}
            lpi["setpoint_from"] = {"family": fam_name(fam), "path": got["decision"], "handed_as": lpi["owned"]["setpoint"],
                                    "by": got["hands"]["by"]}
            f = got["fit"]
            loops[name] = {"name": name, "decides": fam_name(fam), "sensor": sensor, "sensor_lag": got["after"],
                           "reading": {**{k: got[k] for k in ("key", "decision", "reading", "lag", "form", "bounds")},
                                       "fit": [f["a"], f["slope"]]},
                           "setpoint": got["setpoint"], "acts_on": [f"loop:{lpi['name']}"] + list(lpi["acts_on"]),
                           "valves": [], "sign": 1 if f["slope"] > 0 else -1, "inferred": True,
                           # (its lag its own: the wait for its next pass, half its period, and from the reading to
                           #  the level it hands on; its inner loop acts on that at once, its own lag apart)
                           "lag_s": P / 2 + got["after"], "period_s": P,
                           "evidence": {"action": f"read:{got['decision']}", "r2": f["r2"], "slope": f["slope"],
                                        "halves": f["halves"], "decisions": f["n"],
                                        "on": f"its {got['decision']}'s change ({got['form']}) against the "
                                              f"{got['reading']} its records read"}}
            ctrl.setdefault(fam, {"period": P, "acts": [], "fits": {}, "valves": [], "consts": {},
                                  "records": len(rec.by_fam[fam]), "read": set(), "dormant": set(), "owned": None})
    # cascades: an outer controller (no valves) whose decision an inner loop's controller is handed
    for (fi, pi), (fo, po) in handed.items():
        inner = [lp for lp in loops.values() if lp["decides"] == fam_name(fi)]
        c = ctrl.get(fo)
        if not inner or c is None or c["valves"]:
            continue
        if (loops.get(f"loop:{fam_name(fo)}") or {}).get("reading"):
            continue                              # (its loop on the reading its records carry, found above: kept)
        if any(isinstance(lp.get("setpoint"), dict) for lp in inner):
            continue                              # (its inner loop handed its setpoint by a read loop already)
        acts = [a for a in c["acts"] if a.get("path") == po]
        acted = {x for lp in inner for x in lp["acts_on"] if not x.startswith(("flow:", "loop:"))}
        acted |= {lp["sensor"] for lp in inner} | {f"aux:{lp['reads']['gauge']}" for lp in inner if lp.get("reads")}
        acted |= downstream(model, [v for lp in inner for v in lp["valves"]])
        best = _best(acts, c["fits"], acted, c.get("read"))   # an outer loop never senses what its inner loops move
        if best is None:
            continue
        a, f = best
        sensor, via = resolve(f["sensor"], model)
        name = f"loop:{fam_name(fo)}"
        acts_on = []
        for lp in inner:
            acts_on += [x for x in lp["acts_on"] if x not in acts_on]
            lp["setpoint"] = {"loop": name}
            lp["setpoint_from"] = {"family": fam_name(fo), "path": po, "handed_as": pi}
        loops[name] = {"name": name, "decides": fam_name(fo), "sensor": sensor, "sensor_lag": f["lag"],
                       **({"reads": via} if via else {}),
                       "setpoint": None, "acts_on": [f"loop:{lp['name']}" for lp in inner] + acts_on,
                       "valves": [], "sign": 1 if f["slope"] > 0 else -1, "inferred": True,
                       "lag_s": c["period"] / 2 + f["lag"] + max(lp["lag_s"] for lp in inner),
                       "period_s": c["period"], "evidence": {"action": a["what"], "r2": round(_r2(f), 4),
                                                             "slope": f["slope"], "halves": f["signs"],
                                                             **({"hazard": f["hazard"], "slips": f["hazard"]["eps"],
                                                                 **({"p": f["hazard"]["p"]}
                                                                    if f["hazard"].get("p") is not None else {})}
                                                                if f.get("hazard") else {})}}
    model["loops"] = loops
    # (a controller with valves the hazard found no loop for is said, never silently lost (invariant 7): its best
    #  sensor and why it is not one, for ``claims`` to keep beside the loops' own verdicts)
    model["unlooped"] = {}
    if HAZARD:
        for fam, c in ctrl.items():
            name = f"loop:{fam_name(fam)}"
            if not c["valves"] or any(lp["decides"] == fam_name(fam) for lp in loops.values()) or c.get("owned"):
                continue
            fs = [f for fl in c["fits"].values() for f in fl if f.get("hazard")]
            best = max(fs, key=lambda f: f["hazard"]["bits"], default=None)
            if best is None:
                why = "no law of any sensor beats persistence and every copy of what its records carry"
            elif best.get("follows"):
                why = f"its best law reads {best['sensor']}, which its own valves fill: it follows its decisions"
            else:
                why = (f"its best law, on {best['sensor']} ({best['hazard']['form']}, {best['hazard']['bits']} bits), "
                       f"is no better than that sensor shifted in time (best shift {best['hazard']['shift_max']} bits)")
            model["unlooped"][name] = {"decides": fam_name(fam), "sensor": best and best["sensor"], "why": why}
    model["searched"] = prep
    model["controllers"] = {fam_name(f): {"period": c["period"], "valves": c["valves"], "consts": c["consts"],
                                          "records": c["records"], "lags": sensor_lags(c, model, res)}
                           for f, c in ctrl.items()}
    model["counted"] = {fam_name(f): {p_: x for p_, x in ps.items() if x} for f, ps in apart.items()}
    keyed = getattr(rec, "handed_keys", None) or {}
    model["handed"] = {f"{fam_name(a[0])}:{a[1]}": f"{fam_name(b[0])}:{b[1]}" for a, b in handed.items()
                       if a not in keyed}
    model["handed_keyed"] = {f"{fam_name(a[0])}:{a[1]}": {"from": f"{fam_name(b[0])}:{b[1]}", "keys": list(kk)}
                             for a, (b, kk) in keyed.items()}
    return loops


OWN = 0.9              # a stock its controller's own valves make this share of the moves of: a record of its actions


def _own_record(flows: dict, valves: list[str], since: float, cut: float) -> set:
    """The stocks only the controller's own valves move once it decides (``OWN`` of their moves after its first
    record, three at least): the roster its calls take agents from, read before the roster's start. Such a stock is
    the sum of its own past decisions, never what it senses."""
    tot: dict = {}
    own: dict = {}
    for n, f in flows.items():
        k = sum(1 for t in f["times"] if since < t <= cut)
        if not k:
            continue
        for s in (f["from"], f["to"]):
            if s:
                tot[s] = tot.get(s, 0) + k
                if n in valves:
                    own[s] = own.get(s, 0) + k
    return {s for s, k in own.items() if k >= 3 and k >= OWN * tot[s]}


def _context(rec: Record, fam: tuple, valves: list[str], flows: dict, handed: dict) -> dict:
    """What a controller's decisions are fitted beside: its main valve's source stock, the setpoint it is handed (the
    outer record's value, held), and its own valves' moves on each stock (to read a stock as it saw it)."""
    from .record import Series
    own: dict = {}
    for v in valves:
        x = flows[v]
        for s, sg in ((x["from"], -1), (x["to"], 1)):
            if s:
                se = own.setdefault(s, Series())
                for i, t in enumerate(x["times"]):
                    se.add(t, sg * (x["qty"][i] if x.get("qty") else 1.0))
    src = None
    by = sorted((v for v in valves if flows[v]["from"]), key=lambda v: -len(flows[v]["times"]))
    if by:
        src = flows[by[0]]["from"]
    sp = None
    keyed = getattr(rec, "handed_keys", None) or {}
    for (fi, pi), (fo, po) in handed.items():
        if fi == fam:
            sp = Held(handed_series(rec, fo, po, keyed[(fi, pi)][1][1] if (fi, pi) in keyed else None))
    # what its valves fill, and what their objects go on to (the agents it calls in come on and work: a stock that
    # fills after its calls follows its decisions as the called one does, a step later)
    ends = downstream({"flows": flows}, valves)
    # (and what its valves drain: a roster the calls take from is lower after each call, so it too may only echo the
    # decisions; the test, as for what they fill, is whether the decisions predict it better after than before)
    drains = {flows[v]["from"] for v in valves if flows[v]["from"]}
    return {"src": src, "sp": sp, "own": own, "ends": ends | drains, "fills": ends | taken(rec, flows, ends),
            "drains": drains}


TAKEN = 0.5            # the share of a flow's moves that are the work of objects in a stock its controller fills


def taken(rec: Record, flows: dict, filled: set) -> set:
    """The stocks one hop on from what a controller's valves fill: those entered by the work of the objects it fills
    (the agents it calls in come on and take the waiting items: each item's ``started`` is an act of an agent on
    shift, in that agent's phase, ``record.phase``). Such a stock rises after its decisions as the agents on shift do,
    so it echoes them; it is what is acted on, never the sensor. (Not what those moves drain: the waiting items are
    what the agents are called in for.)"""
    lent: set = set()
    for p in rec.materializations:
        for label, order in (p.get("phases") or {}).items():
            if _slug(p["name"], label) in filled:
                lent |= {eid for eid, s in (p.get("orig") or {}).items() if s in order[1:]}
    if not lent:
        return set()
    out: set = set()
    for f in flows.values():
        ids = f.get("eids") or ()
        if f.get("to") and f["to"] not in filled and ids and sum(1 for e in ids if e in lent) >= TAKEN * len(ids):
            out.add(f["to"])
    return out | (downstream({"flows": flows}, [n for n, f in flows.items() if f.get("to") in out]) - filled)


def _r2(f: dict) -> float:
    """A sensor's strength as a fit: its best lag's out-of-sample R² (``_shortest`` keeps the shortest lag near it)."""
    return f.get("r2_best", f["r2"])


def _best(acts: list[dict], fits: dict, avoid: set | None = None, read: set | None = None) -> tuple | None:
    """The decision series and sensor fit that explain a controller best. A level (a desired count, a target) that an
    integral controller moves by the error is fitted both as a level and as its change; the change is taken when it
    explains ``INTEGRAL`` of what the level does at a shorter lag (the level then follows the error late only because
    it sums it)."""
    per = {}
    # (where the hazard found a law in any of its series, the controller is read by it: a line fitted to a series it
    #  found none in is on another scale, never compared with its bits)
    lawful = HAZARD and any(f.get("hazard") and f["ok"] for a in acts for f in fits.get(a["what"], []))
    for a in acts:
        for f in fits.get(a["what"], []):
            if avoid and f["sensor"] in avoid:
                continue
            if lawful and not f.get("hazard"):
                continue
            if f["ok"] and _r2(f) >= R2_MIN and (a["what"] not in per or _r2(f) > _r2(per[a["what"]][1])):
                per[a["what"]] = (a, f)
    for w, (a, f) in list(per.items()):
        if not w.startswith("field:") or not a.get("level"):
            continue
        ch = [per[k] for k in per if k.startswith("change") and per[k][0].get("path") == a.get("path")]
        if any(_r2(cf) >= INTEGRAL * _r2(f) and cf["lag"] < f["lag"] for _, cf in ch):
            del per[w]
    best = max(per.values(), key=lambda p: _r2(p[1]), default=None)
    if best is None or not read or best[1]["sensor"] in read:
        return best
    # what its own records say it read (the reading it logs beside each decision) is the strongest evidence of its
    # sensor: taken when its fit is near the best
    near = []
    for a in acts:
        for f in fits.get(a["what"], []):
            if f["ok"] and f["sensor"] in read and _r2(f) >= READ * _r2(best[1]) and not (avoid and f["sensor"] in avoid):
                near.append((a, f))
    return max(near, key=lambda p: _r2(p[1]), default=best)


def downstream(model: dict, valves: list[str]) -> set:
    """The stocks the valves fill and every stock their objects or units go on to by the flows after them."""
    flows = model["flows"]
    out, todo = set(), [flows[v]["to"] for v in valves if flows[v]["to"]]
    while todo:
        s = todo.pop()
        if s in out:
            continue
        out.add(s)
        todo += [f["to"] for f in flows.values() if f["from"] == s and f["to"]]
    return out


def resolve(sensor: str, model: dict, fills: set | None = None) -> tuple[str, dict | None]:
    """A loop's sensor as a stock: a gauge of a sum of stocks is read as the stock that moves it most (its weight times
    its spread) among those the loop's valves do not fill (what it fills follows its decisions), with the gauge kept as
    what the controller read (owner's decision 7)."""
    if not sensor.startswith("aux:"):
        return sensor, None
    r = model["readings"][sensor[4:]]
    ts = r["times"]
    best = (-1.0, sensor)
    terms = {st: w for st, w in r["aux"]["of"].items() if st in model["stocks"] and st not in (fills or set())}
    unit = {st: w for st, w in terms.items() if abs(abs(w) - 1.0) <= 0.35}     # the gauge's own unit first
    for st, w in (unit or terms).items():
        lv = [model["stocks"][st]["series"].at(t) for t in ts]
        v = abs(w) * math.sqrt(stats.var(lv))
        if v > best[0]:
            best = (v, st)
    return best[1], {"gauge": sensor[4:], "sum_of": r["aux"]["of"]}


def _loops_of(fam: tuple, c: dict, flows: dict) -> list[dict]:
    """One loop a controller, on the sensor that explains its decisions best; a second only where one of its valves
    empties a dormant stock of its own that the first sensor does not explain (a dispatcher that books what is packed
    and releases what is held once the carrier is back: the retry loop)."""
    ow = c.get("owned") or {}
    if (ow.get("fit") or {}).get("ok"):
        # (its decisions the objects it makes and ends, on its error object by object: its one loop, on the stock
        #  they are counted in)
        made = [v for v, s_ in ow["signs"].items() if s_ > 0]
        sensor = flows[made[0]]["to"] or flows[made[0]]["from"]
        f = ow["fit"]
        return [{"name": f"loop:{fam_name(fam)}", "decides": fam_name(fam), "sensor": sensor, "sensor_lag": 0.0,
                 "setpoint": None, "acts_on": [f"flow:{v}" for v in ow["names"]], "valves": list(ow["names"]),
                 "sign": -1, "period_s": c["period"], "inferred": True, "owned": {k: v for k, v in ow.items()
                                                                                  if k != "setpoints"},
                 "evidence": {"action": "owned", "r2": f["r2"], "slope": -f["slope"],
                              "halves": [-x for x in f["halves"]], "decisions": f["n"],
                              "on": f"its error object by object: {ow['setpoint']} less the {sensor} it owns"}}]
    main = _best(c["acts"], c["fits"], read=c.get("read"))
    if main is None:
        return []
    groups: dict = {}
    ms = main[1]["sensor"]
    for a in c["acts"]:
        fs = [f for f in c["fits"].get(a["what"], []) if f["ok"]]
        if not fs:
            continue
        own = max(fs, key=_r2)
        on_main = max((f for f in fs if f["sensor"] == ms), key=_r2, default=None)
        ends = {flows[a["flow"]]["from"], flows[a["flow"]]["to"]} if a.get("flow") else set()
        if (own["sensor"] != ms and own["sensor"] in ends and own["sensor"] in c["dormant"] and _r2(own) >= R2_MIN
                and (on_main is None or _r2(on_main) < R2_MIN)):
            groups.setdefault(own["sensor"], []).append((a, own))
        elif on_main is not None and _r2(on_main) >= R2_MIN:
            groups.setdefault(ms, []).append((a, on_main))
    out = []
    for s, xs in groups.items():
        best_a, best_f = max(xs, key=lambda p: _r2(p[1]))
        vs = [a["flow"] for a, _ in xs if a.get("flow")]
        if s == main[1]["sensor"]:          # the controller's valves that follow no other sensor act with this loop
            others = {a.get("flow") for k, ys in groups.items() if k != s for a, _ in ys}
            vs = list(dict.fromkeys(vs + [v for v in c["valves"] if v not in others]))
        if not vs:
            continue
        # (the loop's sign is the controller's net action's: a valve against it, chosen alone, says it reversed)
        sign = (1 if best_f["slope"] > 0 else -1) * (best_a.get("dir") or 1)
        name = f"loop:{fam_name(fam)}" + ("" if s == main[1]["sensor"] else f":{s}")
        out.append({"name": name, "decides": fam_name(fam), "sensor": s, "sensor_lag": best_f["lag"],
                    "setpoint": _setpoint(c), "acts_on": [f"flow:{v}" for v in vs], "valves": vs, "sign": sign,
                    "period_s": c["period"], "inferred": True,
                    "evidence": {"action": best_a["what"], "r2": round(_r2(best_f), 4), "slope": best_f["slope"],
                                 "halves": best_f["signs"], "decisions": len(best_a["y"]),
                                 **({"hazard": best_f["hazard"], "slips": best_f["hazard"]["eps"],
                                     **({"p": best_f["hazard"]["p"]} if best_f["hazard"].get("p") is not None else {})}
                                    if best_f.get("hazard") else {})}})
    return out


def sensor_lags(c: dict, model: dict, res: dict) -> dict:
    """Each sensor a controller's decisions follow, the lag they follow it at (``_shortest``'s, of the decision series
    that follows it best) and how well, and the loop's lag on it (half its period, that lag, its valves' actuation):
    ``{sensor: {lag, lag_s, r2, n}}``. A loop written on one sensor has its lag refitted from this as the record grows,
    whichever sensor the newest pass prefers (``dyndraft.refit_lag``). None for a controller whose decisions are the
    objects it makes and ends (``owned``): it acts on its error as its pass reads it, at no sensor lag, its lag its
    passes' (``owned_timing``), never refitted on its other numbers' fits."""
    if ((c.get("owned") or {}).get("fit") or {}).get("ok"):
        return {}
    out: dict = {}
    for fs in (c.get("fits") or {}).values():
        for f in fs:
            if f["ok"] and _r2(f) >= R2_MIN and (f["sensor"] not in out or _r2(f) > out[f["sensor"]]["r2"]):
                out[f["sensor"]] = {"lag": f["lag"], "r2": round(_r2(f), 4), "n": f.get("n")}
    for s, x in out.items():
        s_, _ = resolve(s, model) if s.startswith("aux:") else (s, None)
        x["lag_s"] = round(c.get("wait", c["period"] / 2) + x["lag"] + max(
            (actuation(model, res, v, s_) for v in c.get("valves") or []), default=0.0), 1)
    return out


def _setpoint(c: dict) -> float | None:
    """A constant its records carry is likely its setpoint (the limit, the target); none: implied by the fit."""
    vs = [v for v in c["consts"].values() if v != 0]
    return vs[0] if len(vs) == 1 else None


def acts_stocks(loop: dict, flows: dict) -> list[str]:
    """The stocks a loop's valves move (other than its sensor), for its ``acts_on``."""
    out = []
    for v in loop["valves"]:
        for s in (flows[v]["from"], flows[v]["to"]):
            if s and s != loop["sensor"] and s not in out:
                out.append(s)
    return out


def orient(rec: Record, model: dict, step: float) -> None:
    """Each loop's actions oriented (``loop["orient"]``, ``{"flow:F" | "field:PATH": +1 | -1}``): whether the action
    rises or falls with the loop's action as its sign says it moves (``sign`` times the error: the sensor at its lag, or
    the gauge of a sum its records log, less its setpoint). Its valves by the structure (``directions``: the one that
    brings objects in leads, one that drains what it fills goes against it); a number its records carry by the training
    record, on the decisions not capped by what the valves' sources held, and only when it follows the error
    (``DECISION``): a field that counts what is drained moves against the action. Structure, as the sign is: the
    joint score holds each action's weight to it, so a loop flipped explains nothing. An orientation given is kept."""
    from .record import binned
    firsts = {f"{p['name']}:{max(p['first'], key=p['first'].get)}" for p in rec.materializations if p.get("first")}
    for lp in (model.get("loops") or {}).values():
        o = dict(lp.get("orient") or {})
        sens, lag = lp["sensor"], float(lp.get("sensor_lag") or 0.0)
        sw = (lp.get("reads") or {}).get("sum_of")
        weights = {s: float(w) for s, w in (sw or {}).items() if s in model["stocks"]}
        sp = None
        sf = lp.get("setpoint_from")
        if isinstance(lp.get("setpoint"), dict) and sf:
            r = model["readings"].get(f"{sf['family']}:{sf['path']}")
            sp = r["held"] if r else None

        def e(t):
            if weights:
                v = sum(w * _value(model, s, t - lag) for s, w in weights.items())
            else:
                v = sum(_value(model, s, t - lag) for s in (sens if isinstance(sens, list | tuple) else [sens]))
            if sp is not None:
                v -= sp.at(t) or 0.0
            return v
        sg = float(lp.get("sign") or 1)
        nb = max(1, int((rec.cut - rec.t0) // step))
        vs = [v for v in lp.get("valves") or [] if v in model["flows"]]
        counts = {v: binned(model["flows"][v]["times"], model["flows"][v].get("qty"), rec.t0, step, nb + 1)
                  for v in vs}
        for v, d in directions(counts, model["flows"], firsts)[0].items():
            o.setdefault(f"flow:{v}", d)
        srcs = [model["stocks"][model["flows"][v]["from"]]["series"] for v in vs
                if model["flows"][v]["from"] in model["stocks"]]
        for r in model.get("readings", {}).values():
            if fam_name(r["fam"]) != lp.get("decides") or r.get("stock") or r.get("aux"):
                continue
            k = f"field:{r['path']}"
            if k in o:
                continue
            pts = [(t, y) for t, y in zip(r["held"].times, r["held"].vals) if t <= rec.cut]
            free = [(t, y) for t, y in pts if all(y < se.at(t) for se in srcs)] if srcs else []
            if len(free) >= LEAST and len(free) < len(pts):
                pts = free                      # (the decisions as much as there was to act on say nothing of the error)
            c = stats.corr([y for _, y in pts], [sg * e(t) for t, _ in pts])
            if abs(c) >= DECISION:              # one of its decisions: a number the error moves
                o[k] = 1 if c >= 0 else -1
        lp["orient"] = o


def _value(model: dict, ref: str, t: float) -> float:
    if isinstance(ref, str) and ref.startswith("series:"):
        r = model["readings"].get(ref[7:])
        v = r["held"].at(t) if r else None
        return 0.0 if v is None else v
    x = model["stocks"].get(ref)
    return x["series"].at(t) if x else 0.0
