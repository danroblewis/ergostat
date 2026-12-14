"""Stocks and flows from the materializations and the readings (layer 2 of the joint structure search's layered baseline,
docs/proposals/joint-structure-search.md, stage 1).

**Count stocks** (``counts``): each state of a materialization that objects leave is a stock (its objects in that state); a
state no object leaves in the training record is a *sink*, the cloud (done, shipped, terminated: work that has left the
system), never a stock. Each transition between states is a flow; one from no state (an object first seen) or into a
sink has its end in the cloud. Built from the transitions, the stocks conserve by construction.

**Readings** (``readings``): every number of a family no stateful materialization takes (a gauge, a controller's decision
record) is a sampled series. One that tracks a count stock (r ``TRACK_R`` or more, a slope near 1, at the delay that
fits best: a reading delivered late) is that stock's reading: a loop may sense the stock through it (owner's decision
7, 2026-12-03). One that tracks none is either a gauge of a quantity, or nothing the model has (a decoy, an input).

**Quantity stocks** (owner's decision 6: a stock may be a sum of a field, units in minus out):

- *read off a gauge* (``gauged``): a reading's change between samples explained (``EXPLAINED`` of its square or more)
  by a few signed sums of other events' fields (``+1`` or ``-1`` each: a unit is a unit), at least one a quantity: the
  stock is those sums run forward from the reading's level (units received in, shipped and adjusted out), its flows
  those terms, and what the reading says beyond them the residual (invariant 7: measured, never dropped);
- *carried by objects* (``carried``): a numeric attribute of a materialization's objects (the same value on their events,
  varying between objects) summed over the objects in its live states (units on open purchase orders), kept when its
  units pass on into another quantity stock (its outflow's events and field are that stock's inflow: the flow between
  them, one cloud fewer).

Everything here is inferred (invariant 11): each part carries ``inferred: True`` and its evidence."""

from __future__ import annotations

import math
from bisect import bisect_right

from . import stats
from .record import fingerprint, Held, Record, Series

TRACK_R = 0.95                  # a reading tracks a stock at this correlation or more...
TRACK_SLOPE = (0.7, 1.4)        # ... one for one
DELAYS = (-60, -30, 0, 60, 120, 300, 600, 900, 1200, 1800, 2700, 3600, 7200)   # a reading's delay tried (s); a
                                # negative one is a gauge stamped before the events it already counts (clocks differ)
SKEWED = 0.9                    # ... a gauge matched only with its stamp early must match nearly as well as stamped
SKEW = (-60, -30, 0, 30, 60)    # a gauge's stamp off the events it reflects, tried when reading a quantity off it
LEAST_READINGS = 20             # samples a reading needs before anything is read from it (a stock it tracks)
LEAST_SERIES = 8                # ... and before it is a series at all (a daily controller's dozen decisions: the
                                # joint score codes them, and a loop's error may predict them)
EXPLAINED = 0.85                # a gauge's change explained this much by signed sums: a quantity stock
TERMS = 5                       # ... by at most this many sums
ATTRIBUTE = 0.8                 # an object attribute: the same value on this share of its objects' events
EPISODES = 3                    # a dormant stock filled this many times at most in the training record
TIE = 1e-3                      # (s) a level read at a record's own instant: read this much before it as well
MIN_RESIDENCE = 60.0            # a stock holds its objects a minute or more on average, else it is a flow's passing
SPREAD = 0.2                    # ... varying between objects (coefficient of variation) at least this much


def _slug(*parts) -> str:
    return ":".join(str(p) for p in parts if p not in (None, ""))


def fam_name(f: tuple) -> str:
    return "/".join(str(x) for x in f if x)


def counts(rec: Record) -> tuple[dict, dict]:
    """The count stocks and flows of the stateful materializations."""
    stocks: dict = {}
    flows: dict = {}
    for p in rec.materializations:
        name = p["name"]
        moves = []                    # (t, from, to, eid)
        orig = p.get("orig") or {}
        came: dict = {}               # eid of a move -> the materialization's own states it was between (a phase's)
        for xs in p["objects"].values():
            prev = prev0 = None
            for t, s, eid in xs:
                if s != prev:
                    moves.append((t, prev, s, eid))
                    if orig:
                        came[eid] = (prev0, orig.get(eid, s))
                    prev = s
                prev0 = orig.get(eid, s)
        left = {a for t, a, b, _ in moves if a is not None}           # (the record observed: an end is a state never
        entered = {b for t, a, b, _ in moves}                          #  left in all of it, a stock one left in it)
        sinks = entered - left - set(p.get("phases") or ())   # (a phase's objects act in it all along: never done)
        live = [s for s in p["states"] if s not in sinks]
        first = {}
        for t, a, b, _ in moves:
            if a is None:
                first[b] = first.get(b, 0) + 1
        for s in live:
            stocks[_slug(name, s)] = {"kind": "count", "series": Series(),
                                      "of": {"materialization": name, "states": list((p.get("phases") or {}).get(s) or [s])},
                                      "unit": name, "inferred": True}
        for t, a, b, eid in moves:
            sa = _slug(name, a) if a is not None and a not in sinks else None
            sb = _slug(name, b) if b not in sinks else None
            if sa is None and sb is None:
                continue
            if sa:
                stocks[sa]["series"].add(t, -1)
            if sb:
                stocks[sb]["series"].add(t, +1)
            fn = _slug(name, f"{a or '(new)'}->{b}")
            f = flows.setdefault(fn, {"kind": "count", "from": sa, "to": sb, "times": [], "qty": None, "fams": {},
                                      "eids": [], "materialization": name, "into": b,
                                      "sink": b if b in sinks else None, "inferred": True})
            f["times"].append(t)
            f["eids"].append(eid)
            if eid in came and (a in (p.get("phases") or {}) or b in (p.get("phases") or {})):
                # (a move into or out of a phase: the materialization's own states it was between, which a sensor reads)
                ab = f.setdefault("own", {})
                ab[came[eid]] = ab.get(came[eid], 0) + 1
            fam = rec.fam[eid]
            f["fams"][fam] = f["fams"].get(fam, 0) + 1
        p["sinks"], p["live"], p["first"] = sorted(sinks), live, first
        p["stay"] = _stays(p["objects"], rec.cut)
    return stocks, flows


def _stays(objects: dict, cut: float) -> dict:
    """Each state's mean residence (seconds) over the stays that ended in the training record: how long the state holds
    an object (the joint score's extremes ask whether work a state holds is ever sent to the cloud)."""
    tot: dict = {}
    for xs in objects.values():
        prev, since = None, None
        for t, st, _ in xs:
            if t > cut:
                break
            if st != prev:
                if prev is not None:
                    a = tot.setdefault(prev, [0.0, 0])
                    a[0] += t - since
                    a[1] += 1
                prev, since = st, t
    return {st: v / n for st, (v, n) in tot.items() if n}


def _drop(stocks: dict, flows: dict, name: str) -> None:
    del stocks[name]
    for fn in [f for f, x in flows.items() if name in (x["from"], x["to"])]:
        x = flows[fn]
        if x["from"] == name:
            x["from"] = None
        if x["to"] == name:
            x["to"] = None
        if x["from"] is None and x["to"] is None:
            del flows[fn]


def transient(stocks: dict, flows: dict, rec: Record, least: float | None = None) -> list[str]:
    """A count stock whose objects stay in it under ``least`` seconds on average (requests served in a second) is a
    flow's passing, not a stock: nothing is ever held there at any step a model would read. It is taken out and its
    flows' ends go to the cloud (a flow from the cloud to the cloud is no flow). ``least``: ``MIN_RESIDENCE`` on the
    record's own clock (``Record.scale``) unless given."""
    least = rec.secs(MIN_RESIDENCE) if least is None else least
    out = []
    for name in [n for n, x in stocks.items() if x["kind"] == "count"]:
        se = stocks[name]["series"]
        se._built()
        area, last, lv, ins = 0.0, rec.t0, se.initial, 0
        for (t, d), v in zip(se.pts, se.cum):
            if t > rec.cut:
                break
            area += lv * (t - last)
            last, lv = t, v
            ins += d > 0
        area += lv * max(0.0, rec.cut - last)
        if ins >= 10 and area / ins < least:
            _drop(stocks, flows, name)
            out.append(name)
    return out


def _tracks(rec: Record, r: dict, se, memo: dict | None) -> list[tuple]:
    """How a reading tracks one stock's level at each delay (``readings``): ``(r, delay, slope)`` of each delay whose
    correlation is the best of this stock's so far and above 0, in the order tried (the only ones that can be a
    reading's best). ``memo`` (one record's events and cut, ``Record.memo``): kept by the reading, the stock's level
    whole (``fingerprint``) and the record's clock, so a build of other materializations reads a stock it shares with
    another build once."""
    fp = fingerprint(rec, se, memo) if memo is not None else None
    rf = fingerprint(rec, r["held"], memo) if fp is not None else None
    key = ("tracks", r["fam"], r["path"], rf, rec.cut, rec.secs(1.0), fp) if rf is not None else None
    got = memo.get(key) if key is not None else None
    if got is not None:
        return got
    out, top, at0 = [], 0.0, None
    for d in sorted((rec.secs(d_) for d_ in DELAYS), key=lambda d: (d < 0, d)):
        lv = se.at_all([t - d for t in r["times"]])
        c = stats.corr(r["values"], lv)
        if d == 0:                    # (a record that says the level it read before the moves stamped
            lv_ = se.at_all([t - TIE for t in r["times"]])  # with it: a dispatcher's)
            c_ = stats.corr(r["values"], lv_)
            if c_ > c:
                lv, c = lv_, c_
            at0 = c
        if d < 0 and (at0 or 0.0) < SKEWED:
            continue          # a value that matches a stock only after it is stamped set it, not read it
        if c > top:
            top = c
            out.append((c, d, stats.slope(lv, r["values"])))
    if key is not None:
        memo[key] = out
    return out


def readings(rec: Record, stocks: dict) -> dict:
    """Every non-constant number of the families no stateful materialization takes, as a sampled series, and the count stock
    each tracks (with its delay), if any: a series of ``LEAST_SERIES`` samples or more, read as a stock's from
    ``LEAST_READINGS``."""
    out: dict = {}
    memo = getattr(rec, "memo", None)
    for fam in rec.other_fams:
        for path, n in rec.paths(fam).items():
            pts = rec.field(fam, path)
            train = [(t, v) for t, v in pts if t <= rec.cut]
            if len(train) < LEAST_SERIES or len({v for _, v in train}) < 2:
                continue
            r = {"fam": fam, "path": path, "held": Held(pts), "n": len(train), "stock": None, "delay": None,
                 "r": None, "values": [v for _, v in train], "times": [t for t, _ in train]}
            if len(train) < LEAST_READINGS or len({v for _, v in train}) < 3:
                out[_slug(fam_name(fam), path)] = r
                continue
            best = (0.0, None, None, 0.0)
            for s, x in stocks.items():
                for c, d, sl in _tracks(rec, r, x["series"], memo):
                    if c > best[0]:
                        best = (c, s, d, sl)
            if best[0] >= TRACK_R and TRACK_SLOPE[0] <= best[3] <= TRACK_SLOPE[1]:
                r.update(stock=best[1], delay=best[2], r=round(best[0], 4))
                _summed(r, stocks)
            out[_slug(fam_name(fam), path)] = r
    return out


def _summed(r: dict, stocks: dict, better: float = 0.5) -> None:
    """A reading that tracks a stock may be a gauge of it and a stock beside it of the same materialization (agents working:
    on and called): the sum is what it reads (``r["sum"]``) when it takes ``better`` of the error the stock alone leaves
    (1 - r) away, one for one. The stock alone stays ``r["stock"]``, what a loop may sense through it."""
    x = stocks.get(r["stock"])
    if x is None or x["kind"] != "count":
        return
    p = x["of"]["materialization"]
    d = r["delay"] or 0.0
    lv = [x["series"].at(t - d) for t in r["times"]]
    best = (r["r"] + better * (1.0 - r["r"]), None)
    for o, y in stocks.items():
        if o == r["stock"] or y["kind"] != "count" or y["of"].get("materialization") != p:
            continue
        both = [a + y["series"].at(t - d) for a, t in zip(lv, r["times"])]
        c = stats.corr(r["values"], both)
        if c > best[0] and TRACK_SLOPE[0] <= stats.slope(both, r["values"]) <= TRACK_SLOPE[1]:
            best = (c, o)
    if best[1] is not None:
        r["sum"] = [r["stock"], best[1]]
        r["r_sum"] = round(best[0], 4)


class _Term:
    """A signed sum the gauge's change may be explained by: a family's events counted, or a field of them summed."""

    def __init__(self, fam: tuple, path: str | None, pts: list[tuple]):
        self.fam, self.path = fam, path
        pts = sorted(pts, key=lambda p: p[0])
        self.times = [p[0] for p in pts]
        self.vals = [p[1] for p in pts]
        self.eids = [p[2] if len(p) > 2 else None for p in pts]
        c, acc = [], 0.0
        for v in self.vals:
            acc += v
            c.append(acc)
        self.cum = c

    def upto(self, t: float) -> float:
        i = bisect_right(self.times, t)
        return self.cum[i - 1] if i else 0.0

    def between(self, a: float, b: float) -> float:
        return self.upto(b) - self.upto(a)

    def steps(self, at: list[float]) -> list[float]:
        """``[self.between(at[i - 1], at[i]) for i in 1..]``, the same numbers, each ``upto`` read once."""
        times, cum = self.times, self.cum
        up = []
        for t in at:
            i = bisect_right(times, t)
            up.append(cum[i - 1] if i else 0.0)
        return [up[i] - up[i - 1] for i in range(1, len(up))]


def _terms(rec: Record, exclude: tuple) -> list[_Term]:
    out = []
    for fam, ids in rec.by_fam.items():
        if fam == exclude:
            continue
        for path, n in rec.paths(fam).items():
            if n < 3:
                continue
            pts = rec.field(fam, path, eids=True)
            if len({p[1] for p in pts}) < 2:
                continue
            out.append(_Term(fam, path, pts))
    return out


def _select(dv: list[float], cand: list, cols: dict, tot: float) -> list[tuple]:
    """Forward selection of the terms (sums of a field: a gauge a count of events explains is a count stock's, read
    by ``readings``) by least squares with free weights (a term may only pay off beside another:
    units received are shipped out the same hour), then each weight rounded to +1 or -1 (a unit is a unit); a weight
    not near either ends the stock (no quantity is read)."""
    chosen: list = []
    r2 = 0.0
    for _ in range(TERMS):
        best = (r2 + 0.01, None)
        for x in cand:
            if x in chosen:
                continue
            xs = [cols[id(c)] for c in chosen] + [cols[id(x)]]
            rows = list(zip(*xs))          # (each row the terms' values at one interval, as tuples: the same numbers)
            w = stats.fit(rows, dv)
            r = 1.0 - stats.sse(w, rows, dv) / tot
            if r > best[0]:
                best = (r, x)
        if best[1] is None:
            break
        chosen.append(best[1])
        r2 = best[0]
    if not chosen:
        return []
    while chosen:
        rows = [[cols[id(c)][i] for c in chosen] for i in range(len(dv))]
        w = stats.fit(rows, dv)
        off = [abs(abs(wi) - 1.0) for wi in w[1:]]
        worst = max(range(len(off)), key=lambda i: off[i])
        if off[worst] <= 0.25:
            return [(x, 1 if wi > 0 else -1) for x, wi in zip(chosen, w[1:])]
        chosen.pop(worst)
    return []


def _level_sse(chosen: list, ts: list[float], vs: list[float]) -> float:
    lv = [sum(sg * x.upto(t) for x, sg in chosen) for t in ts]
    off = stats.mean([v - b for v, b in zip(vs, lv)])
    return sum((v - b - off) ** 2 for v, b in zip(vs, lv))


def _drift(chosen: list, cand: list, ts: list[float], vs: list[float], least: float = 0.2) -> list:
    """Terms too small to matter in any one interval but that add up (two units a day lost): each kept that takes
    ``least`` or more off the level's error once the terms are run forward."""
    chosen = list(chosen)
    e = _level_sse(chosen, ts, vs)
    while len(chosen) < TERMS and e > 0:
        best = (e * (1 - least), None)
        for x in cand:
            if any(x is c for c, _ in chosen):
                continue
            for sg in (1, -1):
                v = _level_sse(chosen + [(x, sg)], ts, vs)
                if v < best[0]:
                    best = (v, (x, sg))
        if best[1] is None:
            break
        chosen.append(best[1])
        e = best[0]
    return chosen


def gauged(rec: Record, reads: dict, taken: set, memo: dict | None = None) -> dict:
    """Quantity stocks read off gauges no count stock explains: ``{name: stock}``, each with its signed terms.
    ``memo`` (the search's, one record: the same events, families and cut): each family's terms, and each reading's
    selection by the candidates it had, kept across builds; a build of other materializations reads the same gauges against
    the same sums, so only what a move changes is selected again (aws-sim: two thirds of a build's time)."""
    out: dict = {}
    order = sorted((r for r in reads.values() if r["stock"] is None and r["n"] >= LEAST_READINGS
                    and len(set(r["values"])) >= 3), key=lambda r: -r["n"])
    cache: dict = memo.setdefault("terms", {}) if memo is not None else {}
    picks: dict = memo.setdefault("picks", {}) if memo is not None else {}
    for r in order:
        ts, vs = r["times"], r["values"]
        dv = [vs[i] - vs[i - 1] for i in range(1, len(vs))]
        tot = sum(x * x for x in dv)
        if tot <= 0:
            continue
        if r["fam"] not in cache:
            cache[r["fam"]] = _terms(rec, r["fam"])
        cand = [x for x in cache[r["fam"]] if (x.fam, x.path) not in taken]
        key = (r["fam"], r["path"], len(ts), frozenset((x.fam, x.path) for x in cand))
        if key in picks:
            explained, chosen, skew = picks[key]
        else:
            best = (-1.0, [], 0)
            for sk in (rec.secs(s_) for s_ in SKEW):
                at = [t - sk for t in ts]
                cols = {id(x): x.steps(at) for x in cand}
                chosen = _select(dv, cand, cols, tot)
                res = dv[:]
                for x, sg in chosen:
                    col = cols[id(x)]
                    res = [res[i] - sg * col[i] for i in range(len(res))]
                ex = 1.0 - sum(e * e for e in res) / tot
                if chosen and ex > best[0]:
                    best = (ex, chosen, sk)
            explained, chosen, skew = best
            if memo is not None:
                picks[key] = best
        if not chosen:
            continue
        ts = [t - skew for t in ts]
        if explained < EXPLAINED or not any(x.path is not None for x, _ in chosen):
            continue
        dk = ("drift", key, tuple((x.fam, x.path, sg) for x, sg in chosen))
        if memo is not None and dk in picks:
            chosen = picks[dk]
        else:
            chosen = _drift(chosen, cand, ts, vs)
            if memo is not None:
                picks[dk] = chosen
        # the level: the terms run forward, from where the reading puts it
        def built(t, chosen=chosen):
            return sum(sg * x.upto(t) for x, sg in chosen)
        off = stats.mean([v - built(t) for t, v in zip(ts, vs)])
        se = Series(off)
        for x, sg in chosen:
            for t, v in zip(x.times, x.vals):
                se.add(t, sg * v)
        resid = [v - se.at(t) for t, v in zip(ts, vs)]
        name = _slug("q", fam_name(r["fam"]), r["path"])
        out[name] = {"kind": "quantity", "series": se, "unit": r["path"], "inferred": True,
                     "of": {"reading": _slug(fam_name(r["fam"]), r["path"]),
                            "terms": [{"fam": list(x.fam), "path": x.path, "sign": sg} for x, sg in chosen]},
                     "terms": chosen,
                     "evidence": {"explained": round(explained, 4), "readings": len(vs),
                                  "residual_rms": round(math.sqrt(stats.mean([e * e for e in resid])), 4),
                                  "residual_share": round(sum(abs(e) for e in resid) /
                                                          max(1e-9, sum(abs(v) for v in vs)), 4), "skew_s": skew}}
        r["stock"], r["delay"], r["r"] = name, 0, round(stats.corr(vs, [se.at(t) for t in ts]), 4)
        for x, _ in chosen:
            taken.add((x.fam, x.path))
    return out


def attributes(rec: Record, p: dict) -> list[str]:
    """The numeric attributes of a materialization's objects: the same value on the events of an object that carry it
    (``ATTRIBUTE`` of its objects with two such events or more), varying between objects (``SPREAD``)."""
    seen: dict = {}
    for xs in p["objects"].values():
        vals: dict = {}
        for t, _, eid in xs:
            if t > rec.cut:
                break
            for path, v in rec.nums.get(eid, {}).items():
                vals.setdefault(path, []).append(v)
        for path, vs in vals.items():
            s = seen.setdefault(path, [0, 0, []])
            if len(vs) >= 2:
                s[0] += 1
                s[1] += int(max(vs) - min(vs) <= 1e-9)
            s[2].append(vs[0])
    out = []
    for path, (multi, same, firsts) in seen.items():
        if multi < 5 or same < ATTRIBUTE * multi:
            continue
        m = stats.mean(firsts)
        if m == 0 or math.sqrt(stats.var(firsts)) / abs(m) < SPREAD:
            continue
        out.append(path)
    return out


def carried(rec: Record, stocks: dict, flows: dict, quantities: dict) -> tuple[dict, dict]:
    """Quantity stocks carried by objects whose units pass into a gauged quantity stock; the flow between the two
    replaces that stock's term (one cloud fewer)."""
    new_s, new_f = {}, {}
    inflow_terms = {}
    for qn, q in quantities.items():
        for x, sg in q["terms"]:
            if x.path is not None:
                inflow_terms[(x.fam, x.path, sg)] = qn
    for p in rec.materializations:
        if not p["live"]:
            continue
        for path in attributes(rec, p):
            se = Series()
            ins, outs = [], []                         # (t, qty, eid)
            for xs in p["objects"].values():
                val = None
                for t, s, eid in xs:
                    v = rec.nums.get(eid, {}).get(path)
                    if v is not None:
                        val = v
                        break
                if val is None:
                    continue
                inside = False
                for t, s, eid in xs:
                    now = s in p["live"]
                    if now and not inside:
                        ins.append((t, val, eid))
                    elif inside and not now:
                        outs.append((t, val, eid))
                    inside = now
            if not outs:
                continue
            out_fams = {rec.fam[e] for _, _, e in outs}
            target = None
            for f in out_fams:
                target = target or inflow_terms.get((f, path, 1))
            if target is None:
                continue
            name = _slug("q", p["name"], path)
            for t, v, _ in ins:
                se.add(t, v)
            for t, v, _ in outs:
                se.add(t, -v)
            new_s[name] = {"kind": "quantity", "series": se, "unit": path, "inferred": True,
                           "of": {"materialization": p["name"], "states": list(p["live"]), "sum": path}}
            new_f[_slug(name, "in")] = {"kind": "quantity", "from": None, "to": name, "times": [t for t, _, _ in ins],
                                        "qty": [v for _, v, _ in ins], "fams": _fams(rec, ins),
                                        "eids": [e for _, _, e in ins], "inferred": True}
            new_f[_slug(name, "->", target)] = {"kind": "quantity", "from": name, "to": target,
                                                "times": [t for t, _, _ in outs], "qty": [v for _, v, _ in outs],
                                                "fams": _fams(rec, outs), "eids": [e for _, _, e in outs],
                                                "inferred": True}
            q = quantities[target]
            q["linked"] = q.get("linked", set()) | {(f, path, 1) for f in out_fams}
    return new_s, new_f


def _fams(rec: Record, xs) -> dict:
    out: dict = {}
    for _, _, e in xs:
        out[rec.fam[e]] = out.get(rec.fam[e], 0) + 1
    return out


def term_flows(quantities: dict) -> dict:
    """Each gauged stock's terms as flows to or from the cloud (a term another stock's flow already carries left out)."""
    out = {}
    for qn, q in quantities.items():
        for x, sg in q["terms"]:
            if (x.fam, x.path, sg) in q.get("linked", set()):
                continue
            pos = sum(1 for v in x.vals if sg * v > 0)
            inflow = pos >= len(x.vals) / 2
            name = _slug(qn, ("+" if sg > 0 else "-") + fam_name(x.fam), x.path or "count")
            out[name] = {"kind": "quantity", "from": None if inflow else qn, "to": qn if inflow else None,
                         "times": list(x.times), "qty": [abs(v) for v in x.vals] if x.path else None,
                         "fams": {x.fam: len(x.times)}, "eids": list(x.eids), "inferred": True}
    return out


def _named(y: list[float], cols: dict, others: list[str], tot: float) -> tuple[list[str], list[float]]:
    """The fewest stocks that say what a gauge of a sum is: forward by R², then, when the stocks of its own unit (weight
    near +1 or -1: units are units) still say most of it (R² 0.8), only those."""
    chosen, r2, w = [], 0.0, [0.0]
    while len(chosen) < 4:
        best = (r2 + 0.01, None, None)
        for o in others:
            if o in chosen:
                continue
            rows = [[cols[c][i] for c in chosen + [o]] for i in range(len(y))]
            wo = stats.fit(rows, y, ridge=1e-4)
            v = 1.0 - stats.sse(wo, rows, y) / tot
            if v > best[0]:
                best = (v, o, wo)
        if best[1] is None:
            break
        chosen.append(best[1])
        r2, w = best[0], best[2]
    unit = [c for c, wi in zip(chosen, w[1:]) if abs(abs(wi) - 1.0) <= 0.35]
    if unit and len(unit) < len(chosen):
        rows = [[cols[c][i] for c in unit] for i in range(len(y))]
        wu = stats.fit(rows, y, ridge=1e-4)
        if 1.0 - stats.sse(wu, rows, y) / tot >= 0.8:
            return unit, wu
    return chosen, w


def auxiliaries(stocks: dict, flows: dict, reads: dict, rec: Record, least: float = 0.97) -> None:
    """A gauged stock whose level the other stocks already make (a linear sum of them, R² ``least`` or more: the
    controller's inventory position, on hand plus on order less what is owed) is an auxiliary, not a stock: it is
    taken out, with its flows, and its reading kept as a reading of that sum."""
    gauges = [n for n, x in stocks.items() if x["kind"] == "quantity" and x["of"].get("reading")]
    for k, name in enumerate(gauges):          # in the order they were read (the most read first)
        r = next((r for r in reads.values() if r["stock"] == name), None)
        if r is None:
            continue
        carried_by = {x["of"].get("materialization") for x in stocks.values() if x["kind"] == "quantity" and x["of"].get("sum")}
        # a materialization whose units are summed is in units: its count stocks are not a gauge's terms beside it
        others = [n for n in stocks if n != name and n not in gauges[k + 1:]
                  and not (stocks[n]["kind"] == "count" and stocks[n]["of"].get("materialization") in carried_by)]
        if not others:
            continue
        ts = r["times"]
        y = [stocks[name]["series"].at(t) for t in ts]
        cols = {o: [stocks[o]["series"].at(t) for t in ts] for o in others}
        tot = len(y) * stats.var(y)
        if tot <= 0:
            continue
        rows = [[cols[o][i] for o in others] for i in range(len(y))]
        r2 = 1.0 - stats.sse(stats.fit(rows, y, ridge=1e-4), rows, y) / tot
        if r2 < least:
            continue
        chosen, w = _named(y, cols, others, tot)
        others = chosen
        _drop(stocks, flows, name)
        r["stock"] = None
        r["aux"] = {"of": {o: round(wi, 3) for o, wi in zip(others, w[1:]) if abs(wi) > 0.05}, "r2": round(r2, 4)}


def dormant(stocks: dict, rec: Record, share: float = 0.9) -> None:
    """A stock at 0 in ``share`` of its training time or more that filled only a few times (``EPISODES``: it fills when
    something fails, not on every action) is dormant: kept, never removed for not varying (``numbers/exercised.py``),
    not charged its description while it sits there."""
    span = rec.span()
    for s in stocks.values():
        se = s["series"]
        se._built()
        zero, last, lv, episodes = 0.0, rec.t0, se.initial, 0
        for t, v in zip(se.times, se.cum):
            if t > rec.cut:
                break
            if abs(lv) < 1e-9:
                zero += t - last
                if abs(v) >= 1e-9:
                    episodes += 1
            last, lv = t, v
        if abs(lv) < 1e-9:
            zero += rec.cut - last
        moved = any(t <= rec.cut for t in se.times)
        s["dormant"] = bool(moved and zero / span >= share and episodes <= EPISODES)
        s["zero_share"] = round(zero / span, 4)


def build(rec: Record, memo: dict | None = None) -> dict:
    stocks, flows = counts(rec)
    passing = transient(stocks, flows, rec)
    reads = readings(rec, stocks)
    taken: set = set()
    quantities = gauged(rec, reads, taken, memo)
    cs, cf = carried(rec, stocks, flows, quantities)
    stocks.update(quantities)
    stocks.update(cs)
    flows.update(cf)
    flows.update(term_flows(quantities))
    auxiliaries(stocks, flows, reads, rec)
    dormant(stocks, rec)
    return {"stocks": stocks, "flows": flows, "readings": reads, "transient": passing}
