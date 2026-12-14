"""A loop is a claim that can be wrong. Before a loop found by the sensor search is said, it is put to two tests, each
catching what the other cannot (the insight hunt's lead 4: on decoy streams, 28 false loops to none, 107 of 108 true
controllers kept):

- **closure** (structure): what its valves move reaches what it is said to sense, through the flows and each flow law's
  drivers (``laws.reach``), each driver on the way holding beside the levels the loop senses (``laws.holds``: a stock
  that only tracks the sensor, as a feedforward controller's batches track the demand, is no way back to it). Nothing
  is added to make it so: a driver a forward choice missed is found only when the flow's law is better with it, out
  of sample (``laws.link``). A controller that reads a disturbance and acts on something that never reaches it
  (feedforward) is open: a controller, not a loop.
- **a timing null**: the whole selection the loop came from (its decisions x every sensor x every lag x every subset
  of the decisions, as ``loops._fit_sensor`` searches them) redone on surrogates in which the decisions are shifted in
  time against the sensors, circularly: their own pattern kept, their timing against the world broken. Half the
  surrogates are shifted by a quarter to three quarters of the record; when the record spans two days or more, the
  other half by whole days (give or take an hour), so a controller and a sensor that only share the time of day (a
  cron that follows the daily cycle demand follows) are no stronger than shifted. The statistic is the best
  out-of-sample R² the search admits (its sign the same in both halves, gaining ``loops.GAIN`` over the handed
  setpoint); ``p`` the share of surrogates as strong (Besag and Clifford's sequential stop: ``STOP`` surrogates as
  strong and it stops). The loops of one model are kept at a false discovery rate ``Q`` (Benjamini and Hochberg).
  A loop's sensors must also add ``FLOOR`` at least to what its decisions' own last two values explain (a stock that
  only echoes the decisions, sampled after them, beats any shift of them), and its sensor ``FLOOR`` at least to what
  came in from outside to the stocks it senses (a controller that reads only the disturbance, feedforward, is
  explained as well without it: ``feedforward``). ``FLOOR`` is an effect size (half a percent of the decisions'
  variance), not a test, and stays one: the same shifts are no null for an echo (shifting the decisions shifts away
  the echo they cause, so an echo of its own batches beats its shifts, p 0.01), and a shift null on that gain
  dropped true loops (the inventory planner's, whose sensor's information is in its own past) while keeping the
  ``sched`` decoy's echo (round 14). The held-out loop at 0.0044 it refused was a ticket's resolution, no controller.

A loop that fails is dropped from ``model["loops"]`` and its verdict kept in ``model["claims"]``, with why in words
(evidence, never silently lost: the drafts say it, ``dyndraft.loop_drafts``). A loop found object by object (``owned``)
or on the reading its records carry (``reading``) has its own test where it is found; closure still applies to it. A
finder that tests a loop against a null of its own (a shape found object by object, against its triggers shuffled
within each object) says it as ``evidence["p"]``: that p joins the model's false discovery rate with the others.

A loop whose finder says how often its decisions slip from its law (``slips``: the share its slip mixture gives the
background, ``evidence["slips"]``) is kept as **a relation** only when that share is shown above ``RELATION``: measured
on ``L.LEAST`` moves at least, of more than one size (moves all of one size, a threshold's step, are coded exactly by
their own distribution, so the mixture's share says the law's size is no better than a constant step, not that it
slips), and above ``RELATION`` by two of its standard errors (a share from a handful of moves is no evidence). A
share above ``RELATION`` not measured so is neither: the loop is held (``held``), said and not written. Else the slip
rate is the rung's signal (about 0: a program could do this; 0.2 to 0.5: a person, or a rule followed
mostly), or unmeasured.

**Closure untested, never refused, where the model is incomplete.** A way back the model does not hold cannot be
shown missing: when the record holds the lives of objects no materialization takes (a family no materialization reads whose
records name objects, a value new on half its records or more that other families' records name too: the tickets of
a support desk the front end found no states for) that name objects of the materializations the loop acts on or senses
(``touches``), a loop not shown closed is ``untested``, and its other tests decide.

Standard library only."""

from __future__ import annotations

import bisect
import math
import operator
import random

from . import laws
from . import loops as L
from .structure import fam_name

Q = 0.05                # the false discovery rate the loops of one model are kept at
SHIFTS = 99             # surrogates at most for one loop's null
STOP = 20               # ... stopped once this many are as strong as the loop
FLOOR = 0.005           # a loop's sensors add this much R² at least to what its decisions' own last AR values explain,
                        # and beside what came in from outside (``feedforward``): an effect size, not a test
AR = 2                  # ... its decisions' own last values, the baseline a sensor must beat
OBJECTS = 0.5           # a text field new on this share of a family's records (and named elsewhere) names objects
RELATION = 0.6          # a loop whose decisions slip from its law more than this share of the time is a relation
DAY = 86400.0
DAY_JITTER = 3600.0     # (s) a whole-day shift moved this much either way at most


# ---- closure

def closure(m: dict, lp: dict, step: float | None = None) -> str:
    """``closed``, ``open``, or ``untested: why``: its valves (an outer loop's: its inner loops') reach its sensor,
    through the drivers chosen, or through one found for it that passes the drivers' own test (``laws.link``: a stock
    its valves reach drives a flow at its sensor, in both folds), then kept as that flow's driver, said as tested."""
    loops = m.get("loops") or {}
    valves = list(lp.get("valves") or [])
    for inner in loops.values():
        sp = inner.get("setpoint")
        if isinstance(sp, dict) and sp.get("loop") == lp.get("name"):
            valves += inner.get("valves") or []
    sens = lp["sensor"] if isinstance(lp["sensor"], list | tuple) else [lp["sensor"]]
    sens = set(sens) | set(((lp.get("reads") or {}).get("sum_of") or {}))
    sens = {s for s in sens if isinstance(s, str) and s in m["stocks"]}
    if not valves:
        return "untested: no valves"
    if not sens:
        return "untested: its sensor is no stock"
    got = laws.reach(m, valves)
    rec = m.get("record")
    if got & sens:
        if rec is None or step is None:
            return "closed"
        g = laws.Grid(rec, m, step)
        memo: dict = {}

        def edge(f, st):
            if (f, st) not in memo:
                memo[(f, st)] = laws.holds(rec, m, step, f, st, sens, g)
            return memo[(f, st)]
        got = laws.reach(m, valves, edge)
        if got & sens:
            return "closed"
    if rec is None or step is None:
        return "open"
    found = laws.link(rec, m, step, sens, got)
    if found is None:
        miss = [f for f in unmodelled(rec) if fam_name(f) != lp.get("decides")   # (never its own records)
                and touches(rec, m, f, valves, sens)]
        if miss:
            return (f"untested: the record holds the lives of objects no materialization takes ({len(miss)} kind(s) of "
                    f"event, as {fam_name(miss[0])}): the way back may run through them")
        return "open"
    f, st, gain = found
    x = m["flows"][f]
    x["drivers"] = list(x.get("drivers") or []) + [st]
    x.setdefault("linked", []).append({"driver": st, "for": lp.get("name"), "gain": gain,
                                       "tested": "out of sample, two folds"})
    return f"closed: {st} drives {f} (out of sample, {gain:.0%} off its law's error)"


def unmodelled(rec) -> list[tuple]:
    """The families no materialization takes whose records name objects other records name too: a text field carried by
    nine records of ten, a value new on ``OBJECTS`` of them or more (an object's id, not a setting's), half its values
    or more seen in another family's records. The lives of objects the model does not hold."""
    cache = rec.__dict__.setdefault("_unmodelled", {})
    if "v" in cache:
        return cache["v"]
    from .record import texts
    cands: dict = {}
    for f in rec.other_fams:
        ids = rec.by_fam.get(f) or []
        if len(ids) < L.LEAST:
            continue
        got: dict = {}
        for eid in ids:
            for p_, v in texts(rec.data.get(eid)).items():
                got.setdefault(p_, []).append(v)
        for p_, vs in got.items():
            if len(vs) >= 0.9 * len(ids) and len(set(vs)) >= OBJECTS * len(vs):
                cands.setdefault(f, []).append(set(vs))
    out = []
    if cands:
        where: dict = {}
        want = set().union(*(v for vs in cands.values() for v in vs))
        for f, ids in rec.by_fam.items():
            for eid in ids:
                for v in texts(rec.data.get(eid)).values():
                    if v in want:
                        fs = where.setdefault(v, set())
                        if len(fs) < 2:
                            fs.add(f[:2])
        for f, sets in cands.items():
            if any(sum(1 for v in vs if len(where.get(v, ())) > 1) >= OBJECTS * len(vs) for vs in sets):
                out.append(f)
    cache["v"] = sorted(out, key=str)
    return cache["v"]


def touches(rec, m: dict, fam: tuple, valves: list[str], sens: set) -> bool:
    """Whether a family the model does not hold names objects of the materializations the loop acts on or senses (``LEAST``
    of its records at least): only there can the way back run through it. A backorder no materialization takes says
    nothing of a scheduler's batches; a ticket's assignment naming the agents a supervisor calls does."""
    from .record import texts
    projs = {((m["stocks"].get(s) or {}).get("of") or {}).get("materialization") for s in sens}
    projs |= {(m["flows"].get(v) or {}).get("materialization") for v in valves}
    ids: set = set()
    for p in rec.materializations:
        if p["name"] in projs:
            ids |= set(p["objects"])
    if not ids:
        return False
    n = 0
    for eid in rec.by_fam.get(fam) or []:
        if any(v in ids for v in texts(rec.data.get(eid)).values()):
            n += 1
            if n >= L.LEAST:
                return True
    return False


# ---- the null

def _solve(A, b):
    """A small linear system (Gaussian elimination, partial pivoting); None when singular."""
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        if abs(M[p][c]) < 1e-12:
            return None
        M[c], M[p] = M[p], M[c]
        for r in range(c + 1, n):
            f = M[r][c] / M[c][c]
            if f:
                for k in range(c, n + 1):
                    M[r][k] -= f * M[c][k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (M[r][n] - sum(M[r][k] * x[k] for k in range(r + 1, n))) / M[r][r]
    return x


def _dot(a, b):
    return sum(map(operator.mul, a, b))


def oos2(X: list[list[float]], ys: list[float]) -> tuple[float, list[int]]:
    """``loops.oos2`` on regressors ``X`` (columns; the first is the one whose sign is said), from raw sums: two-fold
    in time, each half fitted (ridge 1e-3, a constant unpenalised) and judged on the other against the fitted half's
    mean. ``(r2, signs of the first regressor in each half)``."""
    n = len(ys)
    k = n // 2
    if k < L.LEAST // 2:
        return -1.0, [0, 0]
    p = len(X)
    H = []
    for lo, hi in ((0, k), (k, n)):
        Y = ys[lo:hi]
        C = [c[lo:hi] for c in X]
        S = [sum(c) for c in C]
        SS = [[_dot(C[i], C[j]) for j in range(p)] for i in range(p)]
        SY = [_dot(C[i], Y) for i in range(p)]
        H.append((hi - lo, S, SS, SY, sum(Y), _dot(Y, Y)))
    e = base = 0.0
    signs = []
    for a, b in ((0, 1), (1, 0)):
        m, S, SS, SY, Sy, _ = H[a]
        my = Sy / m
        mx = [v / m for v in S]
        live = [j for j in range(p) if SS[j][j] - S[j] * mx[j] > 1e-9 * max(1.0, SS[j][j])]
        w = [0.0] * p
        if live:
            A = [[SS[i][j] - S[i] * mx[j] + (1e-3 if i == j else 0.0) for j in live] for i in live]
            sol = _solve(A, [SY[i] - S[i] * my for i in live])
            if sol is not None:
                for i, j in enumerate(live):
                    w[j] = sol[i]
        w0 = my - sum(w[j] * mx[j] for j in range(p))
        signs.append(0 if 0 not in live or abs(w[0]) < 1e-12 else (1 if w[0] > 0 else -1))
        mt, St, SSt, SYt, Syt, Syyt = H[b]
        ww = sum(w[i] * w[j] * SSt[i][j] for i in range(p) for j in range(p))
        e += (Syyt + mt * w0 * w0 + ww + 2 * w0 * sum(w[j] * St[j] for j in range(p))
              - 2 * w0 * Syt - 2 * sum(w[j] * SYt[j] for j in range(p)))
        base += Syyt - 2 * my * Syt + mt * my * my
    return (1.0 - e / base if base > 1e-12 else -1.0), signs


class Search:
    """One controller's sensor search (``loops._fit_sensor``'s), its columns read once, redone on shifted decisions.
    ``only``: the decision series the loop was chosen on (else all of its controller's)."""

    def __init__(self, rec, prep: dict, only: str | None = None):
        self.acts = []
        cx = prep["cx"]
        src, sp, own = cx.get("src"), cx.get("sp"), cx.get("own", {})
        sensors, cut = prep["sensors"], rec.cut
        acts = [a for a in prep["acts"] if only is None or a["what"] == only] or prep["acts"]
        for a in acts:
            at = a["at"]
            excl = {(f["sensor"], f["lag"]) for f in prep["fits"].get(a["what"], []) if f.get("follows")}
            src_col = L._samples(sensors[src], own.get(src), at, 0.0) if src in sensors else None
            sp_col = [sp.at(t) or 0.0 for t in at] if sp is not None else None
            cols, vids = [], {}
            for s, se in sensors.items():
                if s in cx.get("dormant", set()):
                    continue
                for lag in prep["lags"]:
                    if (s, lag) in excl:
                        continue        # (a stock that follows the decisions: what is acted on, never the sensor)
                    col = L._samples(se, own.get(s), at, lag)
                    if len({c for c in col if c is not None}) < 2:
                        continue
                    valid = tuple(i for i, c in enumerate(col) if c is not None and at[i] - min(0.0, lag) <= cut)
                    v = vids.setdefault(valid, (len(vids), frozenset(valid)))
                    cols.append((s, lag, col, v))
            self.acts.append({"what": a["what"], "level": a.get("level"), "y": list(a["y"]), "at": list(at),
                              "src": src_col, "sp": sp_col, "cols": cols})

    def span(self) -> float:
        return max((a["at"][-1] - a["at"][0] for a in self.acts if a["at"]), default=0.0)

    def stat(self, shift_s: float = 0.0, persist: bool = False) -> float:
        """The search's best: each sensor's best subset by its gain over the handed setpoint (``persist``: over the
        setpoint and the decisions' own last ``AR`` values), its sign the same in both halves; the best R² of those
        gaining ``loops.GAIN`` (``persist``: the best gain). ``shift_s``: the decisions shifted this many seconds
        against the sensors, circularly."""
        best = -9.0
        for a in self.acts:
            y, at = a["y"], a["at"]
            if shift_s and len(y) > 1:
                h = bisect.bisect_left(at, at[0] + shift_s % max(1e-9, at[-1] - at[0])) % len(y)
                y = y[h:] + y[:h]
            lagsy = [[y[0]] * k + y[:-k] for k in range(1, AR + 1)] if persist else []
            subsets = L._subsets({"y": y, "level": a["level"]}, a["src"])
            sp = a["sp"]
            per: dict = {}
            for s, lag, col, (vid, vset) in a["cols"]:
                g = None
                for name, idx in subsets:
                    key = (name, vid)
                    if key not in per:
                        ii = [i for i in idx if i in vset and (i >= AR or not persist)]
                        if len(ii) < L.LEAST:
                            per[key] = None
                        else:
                            ig = operator.itemgetter(*ii)
                            Z = [list(ig(yl)) for yl in lagsy] + ([list(ig(sp))] if sp else [])
                            ys = list(ig(y))
                            per[key] = (ig, ys, Z, oos2(Z, ys)[0] if Z else 0.0)
                    pk = per[key]
                    if pk is None:
                        continue
                    ig, ys, Z, b0 = pk
                    r2, signs = oos2([list(ig(col))] + Z, ys)
                    if r2 <= -0.5:
                        continue
                    gain = r2 - max(0.0, b0)
                    if g is None or gain > g[1]:
                        g = (r2, gain, signs)
                if g is None:
                    continue
                r2, gain, signs = g
                if signs[0] and signs[1] and signs[0] != signs[1]:
                    continue
                if persist:
                    best = max(best, gain)
                elif gain >= L.GAIN and r2 > best:
                    best = r2
        return best


def shifts(span: float, n: int, seed) -> list[float]:
    """``n`` surrogate shifts (s): alternately a quarter to three quarters of the span, and, when it spans two days or
    more, whole days give or take ``DAY_JITTER`` (the time of day kept)."""
    rng = random.Random(f"null/{seed}")
    days = int(span // DAY)
    out = []
    for i in range(n):
        if days >= 2 and i % 2:
            out.append(rng.randint(1, days - 1) * DAY + rng.uniform(-DAY_JITTER, DAY_JITTER))
        else:
            out.append(span * rng.uniform(0.25, 0.75))
    return out


def null_p(rec, prep: dict, n: int = SHIFTS, seed=0, only: str | None = None, floor: float | None = None) -> dict:
    """The loop's search against ``n`` shifted surrogates: ``{p, stat, persist, shifts, size}``. ``floor``: none
    shifted when what its sensors add to its own last decisions (``persist``) is under it (it fails anyway)."""
    s = Search(rec, prep, only)
    t0 = s.stat()
    out = {"stat": round(t0, 4), "persist": round(s.stat(persist=True), 4), "size": [len(a["y"]) for a in s.acts]}
    if t0 <= -9.0:                       # (the search that found it cannot be redone here: its decisions or sensors
        return {**out, "p": None, "shifts": 0,   #  are not those it was chosen on: untested, never refused for that)
                "null": "untested: its search could not be redone on what the model keeps"}
    if floor is not None and -9.0 < out["persist"] < floor:
        return {**out, "p": None, "shifts": 0}
    ge = k = 0
    for k, d in enumerate(shifts(s.span(), n, seed), 1):
        if s.stat(d) >= t0:
            ge += 1
            if ge >= STOP:
                break
    p = ge / k if ge >= STOP else (ge + 1) / (k + 1)
    return {**out, "p": p, "shifts": k}


# ---- feedforward: the sensor beside what came in

def feedforward(m: dict, lp: dict, prep: dict) -> dict | None:
    """What the loop's sensor adds to its decisions (out of sample, two folds) beside what came in from outside to the
    stocks it senses, or to those that flow on into them (the disturbance, measured: its count over one and over four of the controller's periods before
    each decision, at the loop's lag) and the handed setpoint. A controller that only reads what comes in (feedforward)
    is explained as well without its sensor: ``{"gain", "base"}``; None when nothing comes in from outside there."""
    rec = m["record"]
    act = next((a for a in prep["acts"] if a["what"] == (lp.get("evidence") or {}).get("action")), None)
    fits = [f for f in prep["fits"].get(act["what"], []) if f.get("ok")] if act else []
    if not fits:
        return None
    f = max(fits, key=lambda x: x["r2"])
    s, lag = f["sensor"], f["lag"]
    sens = {lp["sensor"]} if isinstance(lp["sensor"], str) else set(lp["sensor"])
    sens |= set(((lp.get("reads") or {}).get("sum_of") or {}))
    up, todo = set(), list(sens)                    # (the stocks that flow into what it senses, on and on: what
    while todo:                                     #  comes in there from outside comes on to it)
        st = todo.pop()
        if st in up:
            continue
        up.add(st)
        todo += [x["from"] for x in m["flows"].values() if x["to"] == st and x["from"]]
    acted = set(lp.get("valves") or [])
    for x in (m.get("loops") or {}).values():
        acted |= set(x.get("valves") or [])
    ins = [sorted(x["times"]) for f_, x in m["flows"].items() if x["from"] is None and x["to"] in up
           and f_ not in acted and not x.get("valve")]   # (an input a controller makes is no disturbance)
    if not ins or s not in prep["sensors"]:
        return None
    cx = prep["cx"]
    P = float(cx.get("period") or 60.0)
    at, ys = act["at"], act["y"]
    col = L._samples(prep["sensors"][s], cx.get("own", {}).get(s), at, lag)
    sp = cx.get("sp")
    D = []
    for W in (P, 4 * P):
        D.append([float(sum(bisect.bisect_right(ts, t - lag) - bisect.bisect_right(ts, t - lag - W) for ts in ins))
                  for t in at])
    if sp is not None:
        D.append([sp.at(t) or 0.0 for t in at])
    src = cx.get("src")
    src_col = L._samples(prep["sensors"][src], cx.get("own", {}).get(src), at, 0.0) if src in prep["sensors"] else None
    hz_ = _feedforward_hazard(rec, act, col, D, src_col, cx, f) if f.get("hazard") else None
    rows = dict(L._subsets(act, src_col)).get(f.get("rows")) or list(range(len(ys)))   # (the decisions it was fitted on)
    if act.get("level") and (f.get("hazard") or {}).get("form") in ("pi", "pia"):
        # (a level its law moves by the error, a velocity form: what it decides each time is the move)
        ys = [0.0] + [ys[i] - ys[i - 1] for i in range(1, len(ys))]
        rows = [i for i in rows if i > 0]
    elif not act.get("level") and (f.get("hazard") or {}).get("deadband"):
        # (an amount past a deadband: when it acts is its hazard's; how much is read on the decisions it acted on)
        moved = [i for i in rows if ys[i] != 0]
        rows = moved if len(moved) >= L.LEAST else rows
    ii = [i for i in rows if col[i] is not None and at[i] - min(0.0, lag) <= rec.cut]
    if len(ii) < L.LEAST:
        return hz_
    ig = operator.itemgetter(*ii)
    Z, y, x = [list(ig(d)) for d in D], list(ig(ys)), list(ig(col))
    b0 = oos2(Z, y)[0]
    r2 = max(oos2([x] + Z, y)[0], oos2([x] + Z[2:], y)[0])    # (with what came in, or beside the setpoint alone)
    got = {"gain": round(r2 - max(0.0, b0), 4), "base": round(b0, 4)}
    # (a loop the hazard found: feedforward only when neither its law nor the line says the sensor adds anything: a
    #  sensor beside what came in (one variable at a time, the hazard; jointly, the line) each sees what the other
    #  cannot)
    return max(got, hz_, key=lambda g: g["gain"]) if hz_ is not None else got


def _feedforward_hazard(rec, act: dict, col: list, D: list, src_col, cx: dict, f: dict) -> dict:
    """``feedforward`` for a loop the hazard found (``loops.HAZARD``), on the hazard's own score: its law on the
    sensor against the best law on what came in (the inputs' count over one, and four, of its periods), each in bits
    over persistence held out. A controller that only reads what comes in does as well on it as on its sensor:
    ``{"gain": the sensor's edge as a share of its bits, "base": the inputs' bits}``."""
    from . import hazard as hz
    at, ys = act["at"], act["y"]
    kind = "level" if act.get("level") else "amount"
    fields = L._hz_fields(rec, act, cx, src_col)

    def bits(x):
        x = [v if v is not None and at[i] <= rec.cut else None for i, v in enumerate(x)]
        r = hz.rows_of(["o"] * len(at), at, ys, x, kind, fields=fields)
        if len(r["u"]) < 2 * L.LEAST:
            return 0.0
        ev = hz.evaluate(r, shifts=0)
        return max(0.0, ev.get("gain") or 0.0) if ev.get("law") else 0.0
    g_s = bits(col)
    g_d = max((bits(d) for d in D[:2]), default=0.0)
    return {"gain": round((g_s - g_d) / max(1.0, g_s), 4), "base": round(g_d, 1)}


# ---- the verdicts

def drains_only(m: dict, lp: dict) -> bool:
    """A loop whose only evidence is its valves' counts against a level (the search's screen, ``surrogate_r``: no fit
    of decisions its records carry, no law, no null of its own) and whose valves all leave the stock it senses. Any
    outflow follows the level it drains (nothing leaves an empty stock; a first-order delay drains in proportion), so
    the correlation is the stock's own law: a ticket's assignment draining the agents called, every 2 s."""
    ev = lp.get("evidence") or {}
    if set(ev) - {"surrogate_r"} or not ev:
        return False
    sens = lp["sensor"] if isinstance(lp["sensor"], list | tuple) else [lp["sensor"]]
    vs = [(m.get("flows") or {}).get(v) or {} for v in lp.get("valves") or []]
    return bool(vs) and all(x.get("from") in sens for x in vs)


def slips(lp: dict) -> float | None:
    """The share of its decisions that slip from its law, as its finder says it: ``evidence["slips"]`` (or a slip
    mixture's ``eps``, in its evidence or its ``hazard`` fit)."""
    ev = lp.get("evidence") or {}
    for v in (ev.get("slips"), lp.get("slips"), ev.get("eps"), (lp.get("hazard") or {}).get("eps")):
        if isinstance(v, int | float):
            return float(v)
    return None


def slips_shown(lp: dict, sl: float | None) -> str | None:
    """Why a slip share is no evidence of how often the law is slipped from (None: it is): too few moves to measure
    it, or moves all of one size (``hazard``'s ``moves_train`` and ``sizes``, where its finder says them)."""
    if sl is None:
        return "no slip share"
    hz_ = (lp.get("evidence") or {}).get("hazard") or lp.get("hazard") or {}
    n, k = hz_.get("moves_train"), hz_.get("sizes")
    if isinstance(k, int) and k < 2:
        return "its moves are all one size: the share says its law's size is no better than a constant step"
    if isinstance(n, int) and n < L.LEAST:
        return f"measured on {n} moves"
    return None


def relation(lp: dict) -> bool:
    """Shown to slip more often than not: its slip share measured (``slips_shown``) and above ``RELATION`` by two of
    its standard errors (binomial, on the moves it was measured on). A finder that says no number of moves gives the
    share alone, taken as said."""
    sl = slips(lp)
    if sl is None or sl <= RELATION or slips_shown(lp, sl):
        return False
    hz_ = (lp.get("evidence") or {}).get("hazard") or lp.get("hazard") or {}
    n = hz_.get("moves_train")
    if not isinstance(n, int):
        return True
    return sl - 2.0 * math.sqrt(sl * (1.0 - sl) / max(1, n)) > RELATION


def band(sl: float | None, shown: bool = True, rel: bool | None = None) -> str | None:
    """The slip rate in words: the rung's signal. ``shown``: measured (``slips_shown``); ``rel``: shown above
    ``RELATION`` (``relation``; by the share alone when not said)."""
    if sl is None:
        return None
    if not shown:
        return None
    if rel if rel is not None else sl > RELATION:
        return "a relation: its decisions follow its sensor less often than not, perhaps not a controller"
    if sl > RELATION:
        return "it follows its law less often than not, by a share not shown above that"
    if sl < 0.05:
        return "it follows its law almost always: a program could do this"
    return "it follows its law mostly"


def judge(m: dict, n: int = SHIFTS, q: float = Q, seed=0) -> dict:
    """Each loop tested; those that fail dropped from ``m["loops"]`` (an inner loop of a dropped outer keeps its own
    claim, its setpoint none). ``{loop: {closure, p, ..., kept, why}}``, also ``m["claims"]``."""
    loops = m.get("loops") or {}
    rec = m.get("record")
    prep = m.get("searched") or {}
    step = None
    if rec is not None:
        from . import bits
        step = bits.step_for(rec)
    out: dict = {}
    testable = []
    for name, lp in loops.items():
        ev = lp.get("evidence") or {}
        c = {"decides": lp.get("decides"), "sensor": lp.get("sensor"), "r2": ev.get("r2"), "inferred": True,
             "closure": closure(m, lp, step)}
        sl = slips(lp)
        if sl is not None:
            why_not = slips_shown(lp, sl)
            c["slips"], c["band"] = round(sl, 3), band(sl, why_not is None, relation(lp))
            if why_not:
                c["slips_unshown"] = why_not
        pr = prep.get(lp.get("decides"))
        own_p = ev.get("p")
        if c["closure"] == "open":
            c["null"] = "untested: open"
        elif isinstance(own_p, int | float):            # (a finder that tests its own claim against its own null:
            c["p"], c["null"] = float(own_p), "its finder's own null"   # its p in the model's false discovery rate)
            if ev.get("hazard") and pr is not None and rec is not None:
                ff = feedforward(m, lp, pr)             # (and, found by the hazard, beside what came in)
                if ff is not None:
                    c["beside_inputs"] = ff
        elif lp.get("owned") or lp.get("reading"):
            c["null"] = "untested here: found object by object, tested where it is found"
        elif pr is None or rec is None or lp.get("dormant") or not n:
            c["null"] = "untested: its controller's search not at hand"
        else:
            ff = feedforward(m, lp, pr)
            if ff is not None:
                c["beside_inputs"] = ff
            if (ff or {}).get("gain", 1.0) >= FLOOR:
                testable.append((name, lp, pr))
        out[name] = c
    # (``n`` shifts, and more where the model has many loops to test: none as strong in m/q of them puts a loop under
    #  q*i/m whatever its rank i; fewer would leave a true loop's p to the chance of one shift. Besag and Clifford's
    #  stop ends a hopeless one sooner)
    n_eff = max(n, math.ceil(len(testable) / q)) if n else 0
    for name, lp, pr in testable:
        ev = lp.get("evidence") or {}
        # (a loop the hazard chose (``loops.HAZARD``) was chosen among all its controller's decision series: its null
        #  redoes that whole selection, never the one series alone)
        out[name].update(null_p(rec, pr, n_eff, f"{seed}/{name}", None if ev.get("hazard") else ev.get("action"),
                                FLOOR))
    drop: dict = {}
    for name, c in out.items():
        if c["closure"] == "open":
            drop[name] = "open: what it moves never reaches what it senses (feedforward, or a link not yet seen)"
        elif c.get("persist") is not None and -9.0 < c["persist"] < FLOOR:
            drop[name] = (f"its sensors add {c['persist']} to what its own last {AR} decisions explain: they echo "
                          f"its decisions")
        elif drains_only(m, loops[name]):
            drop[name] = ("its valves only drain what it senses, and only their counts say it: as many leave as are "
                          "there, the stock's own outflow law, not a controller's (no record of its decisions says "
                          "more)")
        elif (c.get("beside_inputs") or {}).get("gain", 1.0) < FLOOR:
            drop[name] = (f"what came in from outside explains its decisions as well without its sensor (alone: "
                          f"{c['beside_inputs']['base']}; the sensor adds {c['beside_inputs']['gain']}): feedforward")
    tested = sorted((c["p"], name) for name, c in out.items() if c.get("p") is not None and name not in drop)
    k_ok = max((i for i, (p, _) in enumerate(tested, 1) if p <= q * i / len(tested)), default=0)
    for i, (p, name) in enumerate(tested, 1):
        if i > k_ok:
            drop[name] = (f"no stronger than its finder's null (p {p:.3g})" if out[name].get("null") else
                          f"no stronger than its decisions shifted in time (p {p:.3g})")
    for name, lp in loops.items():
        inner = [x for x in loops.values() if isinstance(x.get("setpoint"), dict) and x["setpoint"].get("loop") == name]
        if name not in drop and not lp.get("valves") and inner and all(x["name"] in drop for x in inner):
            drop[name] = "its inner loops dropped"
    for name in drop:
        loops.pop(name, None)
    for lp in loops.values():
        if isinstance(lp.get("setpoint"), dict) and lp["setpoint"].get("loop") not in loops:
            lp["setpoint"] = None
            lp.pop("setpoint_from", None)
        sl = slips(lp)
        if relation(lp):
            lp["relation"] = True
        elif sl is not None and sl > RELATION and slips_shown(lp, sl):
            # (its share says it slips more often than not, but is not measured: neither a relation nor a loop to
            #  write; held, said why)
            lp["held"] = f"its slip share {sl:g} is not measured ({slips_shown(lp, sl)}): held until it is"
    for name, c in out.items():
        c["kept"] = name not in drop
        if name in drop:
            c["why"] = drop[name]
        elif loops.get(name, {}).get("relation"):
            c["why"] = c["band"]
    for name, u in (m.get("unlooped") or {}).items():   # (no loop of it was found: said why, as a claim not kept)
        out.setdefault(name, {"decides": u["decides"], "sensor": u.get("sensor"), "inferred": True,
                              "closure": "untested: no loop", "kept": False, "why": u["why"]})
    m["claims"] = out
    return out


def says(c: dict) -> str:
    """A claim's verdict in a line, as a draft says it (a kept loop's words stable from pass to pass: no p in them)."""
    words = [f"closure: {c['closure']}"]
    own = c.get("null") == "its finder's own null"
    if c.get("p") is not None:
        words.append(("stronger than its finder's null" if own else "stronger than its decisions shifted in time")
                     if c.get("kept") else
                     f"timing p {c['p']:.3g}" + (f" over {c['shifts']} shifts" if c.get("shifts") else
                                                 f" ({c.get('null') or 'its finder'})"))
    elif c.get("null") and c.get("kept"):      # (kept untested: said so, never as if it had passed)
        words.append(f"timing {c['null']}")
    if c.get("band"):
        words.append(c["band"] if c.get("kept") else f"slips {c['slips']}: {c['band']}")
    return "; ".join(words) + (f". Not a loop: {c['why']}" if not c.get("kept") else "")
