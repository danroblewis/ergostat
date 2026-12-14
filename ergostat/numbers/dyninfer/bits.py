"""The joint score (docs/proposals/joint-structure-search.md sections 3 and 15; owner's decision 1, 2026-12-03: bits are
the one score): one code of the record, in bits, on held-out time, plus the bits to state the structure. Fewer is
better. Stage 2 of the joint structure search: a score that ranks the true structure above the wrong ones (the trap
test, research/materialization-inference/bench/dyntraps.py), with no search.

**What is coded**, on a grid of ``step`` seconds, over the bins after the cut, prequentially: the held-out bins are cut
into ``WINDOWS`` windows, and each window is coded with what was fitted on every bin before it (the training bins and
the windows already coded). Each thing is coded once, by the one part of the structure that explains it:

- **events** (``family:SOURCE/TYPE``): each family's events, in each bin, once. *How many*: a Poisson of what the count
  flows that count them expect (each flow's law, below) and of what the family's events no flow counts expect by a law
  of their own (a cloud flow of the family's). *What they do*, of the events flows count: the state each moves its
  object into, coded by the flows' shares of what is expected in place of the shares they have over the training
  record (what the materialization layer's frequency code pays for the same split). Flows into one state are one category
  (which of them it was says which object, not what the event did), and whether an event is counted at all is not
  coded here (it says which object it is about: the materialization layer's). An event no materialization, stock or flow
  explains is paid for here, never dropped (invariant 7).
- **laws** (``flow:F``, no bits of their own): a law's terms are the structure's, never chosen here. An input from
  outside (a flow from the cloud) by its recent amount over its ``window`` (its time scale) and its time of day; an
  outflow by what is there (the level of the stock it drains; a valve's is its controller's instead), the stocks the
  structure names as its drivers, and for a loop's valve the loop's error (its sensor at its lag, or the gauge of a
  sum its controller logs, less its setpoint: a constant, or the value an outer loop hands it), oriented by the loop's
  sign and the valve's direction, its weight held to 0 or above (a loop flipped explains nothing). What an outflow
  expects is never more than its stock held and took in. A quantity flow's units are values the materialization layer
  codes: its law is fitted (the extremes run it) and codes nothing. **A gated outflow** (a law's form, stage 3: the
  flow's ``gate``, ``laws.gates``) takes what is there only while another stock is stocked (a flow as much as is
  there) or only while it is empty (backorders while the shelf is empty): its source's level times the gate, the gate
  a stock named in the structure (``gate_value``).
- **series** (``series:FAMILY:PATH``): every number of the families no materialization takes, at its own samples, by a
  Gaussian of its last value (persistence: the floor) and what the structure says drives it: the stocks it reads (a
  stock at its delay, the sum of two, or a gauge of a sum of stocks: owner's decision 7), else, for one of a loop's
  decisions, the loop's error (oriented, held to the sign), and a setpoint handed down a cascade (the outer loop's
  value). A reading is coded given what it tracks, so it costs the same in any structure that keeps that stock.
- **conservation** (``stock:S``): what a stock's change its flows leave unexplained, coded as a cloud flow of its own
  (invariant 7): 0 bits when the stocks and flows conserve.
- **materializations**: the materialization layer's code (``projinfer.score.judge``: which object an event is about, its kind
  given its state, its values; an event in several materializations coded once, under its most specific object), handed in
  as ``model["materialization_bits"]``; this module never codes it again.

Every code is mixed with a wide one (``MIX``), so no bin is ever priced as impossible. The parameters are fitted on
what came before (the training bins, then each window) and never charged: the prequential code prices a parameter by
what it costs to learn (section 3).

**The structure** (``Scorer.prior``): what is chosen, given what the materializations already say. Each live state of a
materialization is a stock or not (a bit); the flows between stocks are its transitions (implied), each law naming its
drivers; an input its time scale; a quantity stock its definition; a reading the stocks it tracks and its delay; a loop
its sensor, lag, sign, valves, decisions (a bit each: its orientation) and setpoint, less ``b_loop`` when it regulates
(``polarity``: its action comes back to what it senses with the sign that pushes it back; owner's decision 2, tuned on
the bench's tuning suite, overridable per system) and ``b_cascade`` when its outer loop regulates too. A loop whose
sensor is no stock (a decoy) never comes back. Dormant structure (``structure.dormant``: a stock at 0 nearly always,
its flows and its loops) and a flow the held-out record never moves are neither charged nor credited, and never a
removal (``numbers/exercised.py``).

**Extremes** (Sterman's extreme-conditions test, as ``numbers/extremes.py`` runs it on the model): the laws fitted on
the training bins run on from the cut for ``EXTREME_STEPS`` with nothing coming in, with each valve failed, and with
each loop's setpoint at its limits. Work the record holds (a state its objects stay in a minute or more, and leave)
that a flow sends to the cloud vanishes: each such flow that moves any is charged ``EXTREME_BITS``. A model without a
dormant backlog sends the orders it would hold to the cloud when the carrier fails; the model with it piles them up.

**Each part's cone** (``Scorer``): every part's bits are a function of its signature (the series it codes and the
series and settings its terms read), so a change re-scores only the parts whose signature it changes (its dependency
cone: a materialization, the stocks counted from it, the flows touching those, the loops sensing or acting on them, their
cascade), and ``Scorer.delta`` equals the full re-score's difference exactly. The prior and the extremes are sums
over the structure, recomputed whole: arithmetic and a short run.

Standard library only. Linear in the events and the bins; each part's state its normal equations (bounded by its
number of terms), the training bins at most ``MOST_STEPS``."""

from __future__ import annotations

import math
from bisect import bisect_right

from ..leastsq import solve
from . import stats
from .laws import gate_value  # noqa: F401  (a gate's opening: the laws' own)
from .record import binned

B_LOOP = 24.0            # bits a closed loop's description is discounted (the survivorship prior): tuned on dyn-tuning
B_CASCADE = 12.0         # ... and a loop nested in a cascade, further
EXTREME_BITS = 32.0      # a failure under extreme conditions
EXTREME_STEPS = 24
PUSH = 10.0              # a setpoint pushed to its limit: this many times the sensor's largest (numbers/extremes.py)
LADDER = (60.0, 300.0, 900.0, 3600.0, 7200.0)
MOST_STEPS = 1500
WINDOWS = 20             # held-out windows, each coded with what was fitted on every bin before it
WINDOW = 4               # bins an input's recent amount is read over (a flow's ``window``: its time scale)
SCALES = 4               # time scales a window is chosen among (1, 4, 16, 64 bins): its description
MIX = 1.0 / 16           # the weight of the wide component every code is mixed with (no bin is priced impossible)
RIDGE = 1e-3
FLOOR = 0.02             # a Poisson rate is never quite 0
LAGS = 16                # lags a loop's sensor is chosen among (loops.LAGS): the lag's description
DELAYS = 13              # delays a reading is chosen among (structure.DELAYS)
MIN_RESIDENCE = 60.0     # a state that holds its objects this long on average holds work (structure.MIN_RESIDENCE)
LN2 = math.log(2.0)
SQ2PI = math.sqrt(2 * math.pi)


def step_for(rec) -> float:
    """The scoring grid's step: the finest of ``LADDER`` with at most ``MOST_STEPS`` steps over the record."""
    span = max(1.0, rec.t1 - rec.t0)
    k = getattr(rec, "scale", 1.0)              # (on the record's own clock: a farm run ten times faster, steps of seconds)
    for s in LADDER:
        if span / (s * k) <= MOST_STEPS:
            return s * k
    return LADDER[-1] * k


def score(rec, model: dict, step: float | None = None, b_loop: float = B_LOOP, b_cascade: float = B_CASCADE) -> dict:
    """The model's bits (``Scorer(...).score``): ``{"total", "data", "structure", "extremes", "by_layer", "parts",
    "step", "steps", "b_loop", "b_cascade"}``."""
    return Scorer(rec, step, b_loop, b_cascade).score(model)


# ---------------------------------------------------------------- codes


def pois_bits(y: float, mu: float, wide: float) -> float:
    """A count ``y`` by a Poisson of ``mu`` mixed (``MIX``) with one of the series' mean ``wide``."""
    k = max(0, int(round(y)))

    def p(m):
        m = max(m, FLOOR)
        return math.exp(k * math.log(m) - m - math.lgamma(k + 1))
    return -math.log(max((1 - MIX) * p(mu) + MIX * p(wide), 1e-300)) / LN2


def gauss_bits(y: float, mu: float, sigma: float, center: float, spread: float, quantum: float) -> float:
    """A value ``y`` at resolution ``quantum`` by a Gaussian of ``mu`` and ``sigma`` mixed with a wide one."""
    def p(m, s):
        s = max(s, quantum / 2.0)
        return quantum / (s * SQ2PI) * math.exp(-0.5 * ((y - m) / s) ** 2)
    q = min(1.0, (1 - MIX) * p(mu, sigma) + MIX * p(center, max(spread, sigma)))
    return -math.log(max(q, 1e-300)) / LN2


class _Fit:
    """Least squares kept as sums (normal equations, bounded by the number of terms), re-solved at each window: the
    weights of ``held`` (indices) held to 0 or above (a loop's error by its sign: an active set, small)."""

    __slots__ = ("k", "a", "b", "n", "sy", "syy", "held")

    def __init__(self, k: int, held=()):
        self.k = k
        self.a = [[0.0] * k for _ in range(k)]
        self.b = [0.0] * k
        self.n = 0
        self.sy = self.syy = 0.0
        self.held = tuple(held)

    def add(self, x: list[float], y: float) -> None:
        a, b = self.a, self.b
        for i in range(self.k):
            xi = x[i]
            if xi == 0.0:
                continue
            ai = a[i]
            for j in range(self.k):
                ai[j] += xi * x[j]
            b[i] += xi * y
        self.n += 1
        self.sy += y
        self.syy += y * y

    def solve(self) -> list[float]:
        if self.n == 0:
            return [0.0] * self.k
        on = list(range(self.k))
        while True:
            sub_a = [[self.a[i][j] for j in on] for i in on]
            sub_b = [self.b[i] for i in on]
            w_on = solve(sub_a, sub_b, ridge=RIDGE * self.n, free=1)
            w = [0.0] * self.k
            for i, v in zip(on, w_on):
                w[i] = v
            bad = [i for i in self.held if i in on and w[i] < 0]
            if not bad:
                return w
            on.remove(min(bad, key=lambda i: w[i]))

    def sse(self, w: list[float]) -> float:
        k = self.k
        e = self.syy - 2 * sum(w[i] * self.b[i] for i in range(k))
        e += sum(w[i] * sum(self.a[i][j] * w[j] for j in range(k)) for i in range(k))
        return max(0.0, e)

    def mean(self) -> float:
        return self.sy / self.n if self.n else 0.0

    def spread(self) -> float:
        if self.n < 2:
            return 0.0
        m = self.sy / self.n
        return math.sqrt(max(0.0, self.syy / self.n - m * m))


def coded(rows, ys, wins, held=(), quantum: float = 1.0) -> float:
    """A series' held-out bits: ``rows`` (each starting with the constant), ``ys``, ``wins`` (-1: training, fitted
    only; 0..: the held-out window), each value by a Gaussian of what the rows fitted before its window say (the
    weights at ``held`` held to 0 or above), at resolution ``quantum``."""
    if not rows:
        return 0.0
    f = _Fit(len(rows[0]), held)
    bits = 0.0
    cur, w, sig = None, None, 1.0
    for x, y, k in zip(rows, ys, wins):
        if k >= 0:
            if k != cur:
                cur = k
                w = f.solve()
                sig = math.sqrt(f.sse(w) / f.n) if f.n else max(1.0, abs(y))
            bits += gauss_bits(y, sum(a * b for a, b in zip(w, x)), sig, f.mean(), f.spread(), quantum)
        f.add(x, y)
    return bits


def expected(rows, ys, wins, held=(), caps=None) -> tuple[list[float], list[float] | None]:
    """What a law expects of each held-out row (``wins`` 0 and on), each window by the weights fitted on every row
    before it (held to 0 or above at ``held``; under each row's cap), and the training-only weights."""
    if not rows:
        return [], None
    f = _Fit(len(rows[0]), held)
    out, w0, cur, w = [], None, None, None
    for i, (x, y, k) in enumerate(zip(rows, ys, wins)):
        if k >= 0:
            if k != cur:
                cur = k
                w = f.solve()
                if w0 is None:
                    w0 = w
            mu = max(0.0, sum(a * b for a, b in zip(w, x)))
            if caps is not None and caps[i] is not None:
                mu = min(mu, max(0.0, caps[i]))
            out.append(mu)
        f.add(x, y)
    return out, w0 if w0 is not None else f.solve()


# ---------------------------------------------------------------- the scorer


class Scorer:
    """The joint score of structures of one record: ``score(model)`` in full, ``delta(old, new)`` by the cone (each part
    whose signature is unchanged keeps its bits). A rebuilt structure of the same events (other materializations) is scored
    by the same scorer: the grid, the cut and the families are the record's."""

    def __init__(self, rec, step: float | None = None, b_loop: float = B_LOOP, b_cascade: float = B_CASCADE,
                 windows: int = WINDOWS):
        self.rec = rec
        self.step = step or step_for(rec)
        self.b_loop, self.b_cascade, self.windows = b_loop, b_cascade, windows
        self.cut = rec.cut if rec.cut < rec.t1 - self.step else rec.t0 + 0.6 * (rec.t1 - rec.t0)
        self.t0 = rec.t0
        self.n = max(1, int(math.ceil((rec.t1 - rec.t0) / self.step)))
        self.ntrain = max(1, min(self.n - 1, int((self.cut - rec.t0) // self.step)))
        self.lo = max(0, self.ntrain - MOST_STEPS)
        self.par = 0.5 * math.log2(max(2, self.ntrain - self.lo))
        self.cache: dict = {}
        self._memo: dict = {}
        self._fam = {f: [rec.when[e] for e in ids] for f, ids in rec.by_fam.items()}
        self._eid_fam = rec.fam

    # --- the grid

    def win(self, j: int) -> int:
        """The held-out window of bin ``j`` (-1: training)."""
        if j < self.ntrain:
            return -1
        return min(self.windows - 1, (j - self.ntrain) * self.windows // max(1, self.n - self.ntrain))

    def win_t(self, t: float) -> int:
        if t <= self.cut:
            return -1
        return self.win(max(self.ntrain, min(self.n - 1, int((t - self.t0) // self.step))))

    def end(self, j: int) -> float:
        return self.t0 + (j + 1) * self.step

    def _levels(self, se) -> tuple:
        k = ("lv", id(se))
        got = self._memo.get(k)
        if got is None or got[0] is not se:
            lv = tuple(se.grid(self.t0, self.step, self.n))
            got = (se, lv, hash(lv))
            self._memo[k] = got
        return got[1], got[2]

    def _counts(self, x: dict) -> tuple:
        k = ("ct", id(x["times"]))
        got = self._memo.get(k)
        if got is None or got[0] is not x["times"] or got[3] is not x.get("qty"):
            c = tuple(binned(x["times"], x.get("qty"), self.t0, self.step, self.n))
            got = (x["times"], c, hash(c), x.get("qty"))
            self._memo[k] = got
        return got[1], got[2]

    def _daily(self, c) -> list[float] | None:
        """A series' mean by time of day (a slot a bin long) over the training bins; None under 1.5 days of them."""
        if self.step >= 21600 or (self.ntrain - self.lo) * self.step < 1.5 * 86400:
            return None
        slots = max(1, int(round(86400 / self.step)))
        tot, cnt = [0.0] * slots, [0] * slots
        for b in range(self.lo, self.ntrain):
            s = self._slot(b, slots)
            tot[s] += c[b]
            cnt[s] += 1
        return [tot[s] / cnt[s] if cnt[s] else 0.0 for s in range(slots)]

    def _slot(self, b: int, slots: int) -> int:
        return int(((self.end(b) - self.step / 2) % 86400) // self.step) % slots

    # --- references: a stock, a list of stocks (their sum), or a series

    def ref_value(self, model: dict, ref, t: float) -> float:
        if isinstance(ref, dict):                   # a weighted sum of stocks (a gauge the controller logs)
            return sum(w * self.ref_value(model, r, t) for r, w in ref.items())
        if isinstance(ref, list | tuple):
            return sum(self.ref_value(model, r, t) for r in ref)
        if isinstance(ref, str) and ref.startswith("series:"):
            r = model["readings"].get(ref[7:])
            v = r["held"].at(t) if r else None
            return 0.0 if v is None else v
        x = model["stocks"].get(ref)
        return x["series"].at(t) if x else 0.0

    def ref_sig(self, model: dict, ref):
        if isinstance(ref, dict):
            return tuple((self.ref_sig(model, r), w) for r, w in sorted(ref.items()))
        if isinstance(ref, list | tuple):
            return tuple(self.ref_sig(model, r) for r in ref)
        if isinstance(ref, str) and ref.startswith("series:"):
            return ("series", ref)
        x = model["stocks"].get(ref)
        return ("stock", self._levels(x["series"])[1]) if x else ("none", ref)

    def is_stock(self, model: dict, ref) -> bool:
        if isinstance(ref, list | tuple):
            return bool(ref) and all(self.is_stock(model, r) for r in ref)
        return isinstance(ref, str) and ref in model["stocks"]

    def setpoint(self, model: dict, lp: dict):
        """A loop's setpoint as a function of time (None: a constant, which the law's constant takes)."""
        sf = lp.get("setpoint_from")
        if isinstance(lp.get("setpoint"), dict) and sf:
            r = model["readings"].get(f"{sf['family']}:{sf['path']}")
            if r is not None:
                return r["held"]
        return None

    def error(self, model: dict, lp: dict):
        """``e(t)``: the loop's sensor at its lag less its setpoint, and its signature."""
        ref, lag = lp["sensor"], float(lp.get("sensor_lag") or 0.0)
        sw = (lp.get("reads") or {}).get("sum_of")
        if sw and any(s in model["stocks"] for s in sw):
            ref = {s: float(w) for s, w in sw.items() if s in model["stocks"]}
        sp = self.setpoint(model, lp)
        sp_sig = None
        if sp is not None:
            sf = lp["setpoint_from"]
            sp_sig = (sf["family"], sf["path"])

        def e(t, ref=ref, lag=lag, sp=sp):
            v = self.ref_value(model, ref, t - lag)
            if sp is not None:
                s = sp.at(t)
                v -= 0.0 if s is None else s
            return v
        return e, (self.ref_sig(model, ref), lag, sp_sig)

    # --- the parts

    def loops_on(self, model: dict) -> tuple[dict, dict]:
        """Each valve's loops, each controller's loops."""
        by_valve: dict = {}
        by_ctrl: dict = {}
        for name, lp in (model.get("loops") or {}).items():
            for v in lp.get("valves") or []:
                by_valve.setdefault(v, []).append(name)
            by_ctrl.setdefault(lp.get("decides"), []).append(name)
        return by_valve, by_ctrl

    def parts(self, model: dict) -> dict:
        """``{part: (signature, thunk)}``: every term of the structure (a thunk takes ``get(signature, thunk)``, how it
        reads another part's result: a family reads its flows' laws)."""
        out: dict = {}
        flows = model["flows"]
        by_valve, by_ctrl = self.loops_on(model)
        loops = model.get("loops") or {}
        fp = {}
        for f, x in flows.items():
            fp[f] = out[f"flow:{f}"] = self._flow_part(model, f, x, [loops[n] for n in by_valve.get(f, [])])
        owner: dict = {}               # each event's bin is coded once: by the first count flow that counts it
        for f, x in flows.items():
            if x.get("qty"):
                continue
            for e in x.get("eids") or ():
                if e is not None and e not in owner:
                    owner[e] = f
        for fam, ids in self.rec.by_fam.items():
            out[f"family:{'/'.join(str(p) for p in fam if p)}"] = self._family_part(fam, ids, owner, fp, flows)
        handed = {}
        for lp in loops.values():
            sf = lp.get("setpoint_from")
            if isinstance(lp.get("setpoint"), dict) and sf:
                handed[f"{lp['decides']}:{sf['handed_as']}"] = f"{sf['family']}:{sf['path']}"
        for name, r in (model.get("readings") or {}).items():
            fam = "/".join(str(p) for p in r["fam"] if p)
            ls = [loops[n] for n in by_ctrl.get(fam, [])]
            out[f"series:{name}"] = self._series_part(model, name, r, ls, handed.get(name))
        for s, x in model["stocks"].items():
            out[f"stock:{s}"] = self._stock_part(model, s, x)
        return out

    def _flow_part(self, model: dict, f: str, x: dict, ls: list[dict]):
        """A flow's law: its weights fitted on the training bins (the extremes run them) and, for a count, what it
        expects in each held-out bin, each window by what was fitted before it (its family codes the events)."""
        c, csig = self._counts(x)
        src = x["from"]
        terms = []                    # (signature, function of the bin j whose amount is coded: known at its start)
        cap, cap_sig = None, None
        if src and src in model["stocks"]:
            lv, sg = self._levels(model["stocks"][src]["series"])
            gt = gate_of(model, x)
            if gt is not None and not ls:
                # (a gated outflow: as much as is there only while the gate's stock is stocked, or only while it is
                # empty: backorders while the shelf is empty)
                glv, gsg = self._levels(model["stocks"][gt["stock"]]["series"])
                terms.append((("gsrc", sg, gsg, gt["when"], gt["unit"]),
                              lambda j, lv=lv, glv=glv, gt=gt: lv[j - 1] * gate_value(gt, glv[j - 1])))
            elif not ls:              # an outflow in proportion to what is there; a valve's is the controller's
                terms.append((("src", sg), lambda j, lv=lv: lv[j - 1]))
            ins = [self._counts(y) for y in model["flows"].values() if y["to"] == src]
            cap_sig = (sg, tuple(sorted(h for _, h in ins)))
            ins = [ci for ci, _ in ins]
            cap = [max(0.0, lv[j - 1]) + sum(ci[j] for ci in ins) if j else None for j in range(self.n)]
        for d in x.get("drivers") or []:
            if d in model["stocks"] and d != src:
                lv, sg = self._levels(model["stocks"][d]["series"])
                terms.append((("drv", sg), lambda j, lv=lv: lv[j - 1]))
        if not (src and src in model["stocks"]):
            # (an input from outside: its own recent amount and its time of day; an outflow is what is there, the
            # stocks its law names and its controller)
            k = int(x.get("window") or WINDOW)        # (its time scale: the bins its recent amount is read over)
            terms.append((("own4", k), lambda j, c=c, k=k: sum(c[max(0, j - k):j]) / max(1, min(k, j))))
            prof = self._daily(c)
            if prof:
                slots = len(prof)
                terms.append((("daily",), lambda j, p=prof, s=slots: p[self._slot(j, s)]))
        held = []
        for lp in ls:
            e, esig = self.error(model, lp)
            o = float((lp.get("orient") or {}).get(f"flow:{f}", 1)) * float(lp.get("sign") or 1)
            held.append(len(terms) + 1)
            terms.append((("err", esig, o), lambda j, e=e, o=o: o * e(self.end(j - 1))))
        qty = bool(x.get("qty"))
        sig = ("flow", csig, qty, tuple(t[0] for t in terms), cap_sig)

        def thunk(get):
            rows, ys, wins, caps = [], [], [], []
            for j in range(self.lo + 1, self.n):
                rows.append([1.0] + [fn(j) for _, fn in terms])
                ys.append(c[j])
                wins.append(self.win(j))
                caps.append(cap[j] if cap is not None else None)
            mus, w = expected(rows, ys, wins, held, caps if cap is not None else None)
            return {"bits": 0.0, "law": {"w": w, "terms": [t[0][0] for t in terms]},
                    "mu": None if qty else mus, "n_train": sum(1 for t in x["times"] if t <= self.cut)}
        return sig, thunk

    def _family_part(self, fam, ids, owner: dict, fp: dict, flows: dict):
        """A family's events in each held-out bin, coded once, in two parts. **How many**: a Poisson of what its count
        flows' laws expect (each its share: the flow's events that are this family's) and of what its events no flow
        counts expect by a law of their own (their recent count, their time of day: a cloud flow of the family's).
        **What they do**, of the events flows count (the state each moves its object into; flows into one state are
        one, of whichever materialization: which of them it is says which object it was, not what the event did; whether an
        event is counted at all says which object it is about): the flows' shares of what is expected, in place of the shares they have over
        the training record, which is what the materialization layer's frequency code pays for the same split. A flow earns
        there where it says when its kind of event comes (an invitation as the controller decides)."""
        tot = binned([self.rec.when[e] for e in ids], None, self.t0, self.step, self.n)
        rest = binned([self.rec.when[e] for e in ids if e not in owner], None, self.t0, self.step, self.n)
        mine: dict = {}
        ts: dict = {}
        for e in ids:
            f = owner.get(e)
            if f is None:
                continue
            ts.setdefault(f, []).append(self.rec.when[e])
            if self.rec.when[e] <= self.cut:
                mine[f] = mine.get(f, 0) + 1
        shares = sorted((f, mine.get(f, 0)) for f in ts)
        cat = {f: ("into", flows[f]["into"]) if flows[f].get("into") else (f,) for f, _ in shares}
        cats = sorted(set(cat.values()), key=str)
        ncat = {c: [0.0] * self.n for c in cats}
        for f, _ in shares:
            for b, v in enumerate(binned(ts[f], None, self.t0, self.step, self.n)):
                ncat[cat[f]][b] += v
        sig = ("family", fam, hash(tuple(rest)), tuple((fp[f][0], k, cat[f]) for f, k in shares),
               hash(tuple(tuple(ncat[c]) for c in cats)))

        def thunk(get):
            parts = []
            for f, k in shares:
                got = get(*fp[f])
                parts.append((got["mu"], min(1.0, k / max(1, got["n_train"])), cat[f]))
            prof = self._daily(rest)
            rows, ys, wins = [], [], []
            for j in range(self.lo + 1, self.n):
                r = [1.0, sum(rest[max(0, j - 4):j]) / max(1, min(4, j))]
                if prof:
                    r.append(prof[self._slot(j, len(prof))])
                rows.append(r)
                ys.append(rest[j])
                wins.append(self.win(j))
            mr, _ = expected(rows, ys, wins, (), None)
            # the split's categories: the destinations of the events flows count (whether an event is counted at all
            # says which object it is about, which the materialization layer codes)
            keys = cats
            cnt = ncat
            tr = {c: sum(cnt[c][self.lo + 1:self.ntrain]) + 0.5 for c in keys}
            z = sum(tr.values())
            static = {c: tr[c] / z for c in keys}
            bits = split = 0.0
            seen, nseen = sum(tot[self.lo + 1:self.ntrain]), max(1, self.ntrain - self.lo - 1)
            cur, wide = None, 0.0
            for i, j in enumerate(range(self.ntrain, self.n)):
                w = self.win(j)
                if w != cur:              # (the wide component: the family's mean over every bin before the window)
                    cur, wide = w, seen / nseen
                mu = {c: 0.0 for c in keys}
                for m, sh, c in parts:
                    mu[c] += sh * m[i]
                tm = sum(mu.values())
                bits += pois_bits(tot[j], tm + mr[i], wide)
                if len(keys) > 1 and tm > 0:
                    for c in keys:
                        n = cnt[c][j]
                        if n:
                            p = (1 - MIX) * mu[c] / tm + MIX * static[c]
                            split += n * (math.log2(static[c]) - math.log2(p))
                seen += tot[j]
                nseen += 1
            return {"bits": bits + split, "split": split}
        return sig, thunk

    def series_terms(self, model: dict, name: str, r: dict, ls: list[dict], handed: str | None) -> tuple[list, list]:
        """What codes a series beside its last value: ``[(signature, f(t))]`` and the indices held to the sign."""
        terms, held = [], []
        st = reads(r, model["stocks"])
        if st and not r.get("aux"):
            ss = [model["stocks"][s]["series"] for s in st]
            d = float(r.get("delay") or 0.0)
            terms.append((("reads", tuple(self._levels(se)[1] for se in ss), d),
                          lambda t, ss=ss, d=d: sum(se.at(t - d) for se in ss)))
        elif r.get("aux"):
            for s in sorted(r["aux"].get("of") or {}):
                if s in model["stocks"]:
                    se = model["stocks"][s]["series"]
                    terms.append((("reads", self._levels(se)[1], 0.0), lambda t, se=se: se.at(t)))
        elif handed is not None and handed in model["readings"]:
            h = model["readings"][handed]["held"]
            terms.append((("handed", handed), lambda t, h=h: h.at(t) or 0.0))
        else:
            for lp in ls:
                k = f"field:{r['path']}"
                if k not in (lp.get("orient") or {}):
                    continue                     # (not one of its decisions: a number its record carries beside them)
                e, esig = self.error(model, lp)
                o = float(lp["orient"][k]) * float(lp.get("sign") or 1)
                held.append(len(terms) + 2)
                terms.append((("err", esig, o), lambda t, e=e, o=o: o * e(t)))
        return terms, held

    def _series_part(self, model: dict, name: str, r: dict, ls: list[dict], handed: str | None):
        terms, held = self.series_terms(model, name, r, ls, handed)
        sig = ("series", name, tuple(t[0] for t in terms))
        h = r["held"]

        def thunk(get):
            ts, vs = h.times, h.vals
            first = max(1, bisect_right(ts, self.t0 + self.lo * self.step))
            q = quantum(vs[:bisect_right(ts, self.cut)] or vs)
            rows, ys, wins = [], [], []
            for k in range(first, len(ts)):
                t = ts[k]
                rows.append([1.0, vs[k - 1]] + [fn(t) for _, fn in terms])
                ys.append(vs[k])
                wins.append(self.win_t(t))
            return {"bits": coded(rows, ys, wins, held, quantum=q)}
        return sig, thunk

    def _stock_part(self, model: dict, s: str, x: dict):
        lv, sg = self._levels(x["series"])
        touching = []
        for f, y in model["flows"].items():
            if y["to"] == s or y["from"] == s:
                c, cs = self._counts(y)
                touching.append((cs, (1 if y["to"] == s else 0) - (1 if y["from"] == s else 0), c))
        sig = ("stock", sg, tuple(sorted((a, b) for a, b, _ in touching)))

        def thunk(get):
            bits = 0.0
            for j in range(self.ntrain, self.n):
                net = sum(d * c[j] for _, d, c in touching)
                e = (lv[j] - lv[j - 1]) - net
                if abs(e) > 1e-9:
                    bits += stats.gauss_bits(e, 1.0)
            return {"bits": bits}
        return sig, thunk

    # --- scoring

    def score(self, model: dict, use_cache: bool = False) -> dict:
        """The total: the data's held-out bits (each part), the materializations' (handed in), the structure's, the
        extremes'. ``use_cache``: parts whose signature was scored before keep their bits (``delta``)."""
        memo = self.cache if use_cache else {}

        def get(sig, th):
            got = memo.get(sig)
            if got is None:
                got = memo[sig] = th(get)
            return got
        ps = self.parts(model)
        got = {k: get(sig, th) for k, (sig, th) in ps.items()}
        layer = {"events": 0.0, "series": 0.0, "conservation": 0.0}
        names = {"flow": "events", "family": "events", "series": "series", "stock": "conservation"}
        for k, v in got.items():
            layer[names[k.split(":", 1)[0]]] += v["bits"]
        proj = float(model.get("materialization_bits") or 0.0)
        laws = {k[5:]: v["law"] for k, v in got.items() if k.startswith("flow:")}
        prior = self.prior(model, laws)
        ext = self.extremes(model, laws)
        data = sum(layer.values())
        total = data + proj + prior["bits"] + ext["bits"]
        return {"total": round(total, 3), "data": round(data, 3), "materializations": round(proj, 3),
                "structure": round(prior["bits"], 3), "extremes": ext,
                "by_layer": {k: round(v, 3) for k, v in layer.items()} | {k: round(v, 3) for k, v in prior["by"].items()},
                "parts": {k: round(v["bits"], 3) for k, v in got.items() if not k.startswith("flow:")},
                "closed": prior["closed"], "quiet": prior["quiet"],
                "step": self.step, "steps": self.n - self.ntrain, "b_loop": self.b_loop, "b_cascade": self.b_cascade}

    def delta(self, old: dict, new: dict) -> dict:
        """``score(new) - score(old)`` re-scoring only the parts the change touches (their signature changed):
        ``{"delta", "recomputed", "parts"}``."""
        a = self.score(old, use_cache=True)
        before = set(self.cache)
        b = self.score(new, use_cache=True)
        return {"delta": round(b["total"] - a["total"], 3), "recomputed": len(set(self.cache) - before),
                "parts": len(self.parts(new)), "old": a, "new": b}

    # --- the structure's bits

    def sensed(self, model: dict, lp: dict) -> dict:
        """The stocks a loop's error reads, each with its weight: its sensor, or the gauge of a sum of stocks its
        controller logs (``lp["reads"]["sum_of"]``: the position, on hand plus on order less what is owed)."""
        sw = (lp.get("reads") or {}).get("sum_of")
        if sw:
            got = {s: float(w) for s, w in sw.items() if s in model["stocks"]}
            if got:
                return got
        sens = lp["sensor"]
        refs = sens if isinstance(sens, list | tuple) else [sens]
        return {s: 1.0 for s in refs if isinstance(s, str) and s in model["stocks"]} if all(
            isinstance(s, str) and s in model["stocks"] for s in refs) else {}

    def polarity(self, model: dict, lp: dict, laws: dict, depth: int = 0) -> int | None:
        """How a loop's action comes back to what it senses: -1 when an error pushes the sensor back (balancing: the
        loop regulates), +1 when it pushes it further (reinforcing), None when it never comes back (open). Read along
        the shortest path from its valves (an outer loop's: through its inner loops, each of which holds its sensor to
        the setpoint it is handed) to its sensor, through each flow's ends and the stocks its law reads, each by the
        sign of its fitted weight."""
        want = self.sensed(model, lp)
        if not want:
            return None
        flows = model["flows"]
        start = []                                   # (stock, sign of its change per unit of error)
        for v in lp.get("valves") or []:
            if v not in flows:
                continue
            sv = float((lp.get("orient") or {}).get(f"flow:{v}", 1)) * float(lp.get("sign") or 1)
            if flows[v]["from"]:
                start.append((flows[v]["from"], -sv))
            if flows[v]["to"]:
                start.append((flows[v]["to"], sv))
        if depth < 3:
            for inner in (model.get("loops") or {}).values():
                sp = inner.get("setpoint")
                if not (isinstance(sp, dict) and sp.get("loop") == lp.get("name") and inner.get("setpoint_from")):
                    continue
                if self.polarity(model, inner, laws, depth + 1) != -1:
                    continue                         # (an inner loop that does not regulate passes nothing on)
                # the outer's action moves the inner's setpoint (its decision's orientation), which moves the inner's
                # error the other way, and so each inner valve by its own orientation and sign, reversed
                o = float((lp.get("orient") or {}).get(f"field:{inner['setpoint_from']['path']}", 1))
                for v in inner.get("valves") or []:
                    if v not in flows:
                        continue
                    sv = -o * float(lp.get("sign") or 1) * float((inner.get("orient") or {}).get(f"flow:{v}", 1)) \
                        * float(inner.get("sign") or 1)
                    if flows[v]["from"]:
                        start.append((flows[v]["from"], -sv))
                    if flows[v]["to"]:
                        start.append((flows[v]["to"], sv))
        reads: dict = {}                             # stock -> [(flow, sign of the flow's change per unit of it)]
        for f, x in flows.items():
            law = laws.get(f) or {}
            w, names = law.get("w"), law.get("terms") or []
            if w is None:
                continue
            ds = [d for d in (x.get("drivers") or []) if d in model["stocks"] and d != x["from"]]
            k = 0
            gt = gate_of(model, x)
            for i, nm in enumerate(names):
                if nm in ("src", "gsrc") and x["from"] and abs(w[i + 1]) > 1e-12:
                    reads.setdefault(x["from"], []).append((f, 1 if w[i + 1] > 0 else -1))
                    if nm == "gsrc" and gt is not None:   # (more in the gate's stock: less taken while it is empty)
                        g = (1 if w[i + 1] > 0 else -1) * (-1 if gt["when"] == "empty" else 1)
                        reads.setdefault(gt["stock"], []).append((f, g))
                elif nm == "drv":
                    if k < len(ds) and abs(w[i + 1]) > 1e-12:
                        reads.setdefault(ds[k], []).append((f, 1 if w[i + 1] > 0 else -1))
                    k += 1
        seen: set = set()
        todo = list(start)
        while todo:
            nxt = []
            for st, sg in todo:
                if st in want:
                    return -1 if sg * (1 if want[st] > 0 else -1) < 0 else 1
                if st in seen:
                    continue
                seen.add(st)
                for f, s2 in reads.get(st, []):
                    a, z = flows[f]["from"], flows[f]["to"]
                    if a and a != st:
                        nxt.append((a, -sg * s2))
                    if z and z != st:
                        nxt.append((z, sg * s2))
            todo = nxt
        return None

    def prior(self, model: dict, laws: dict) -> dict:
        """The structure's bits: what is chosen given what the materializations already say. Each live state of a
        materialization is a stock or not (a bit); the flows between them are its transitions (implied), each naming the
        stocks its law reads; a quantity stock names its definition; a reading the stocks it tracks and its delay; a
        loop its sensor, lag, sign, valves, decisions (a bit each: its orientation) and setpoint, less ``b_loop`` when
        it regulates (balancing: ``polarity``) and ``b_cascade`` when its outer loop does too."""
        rec = model.get("record") or self.rec            # (a structure on other materializations carries its own)
        stocks, flows = model["stocks"], model["flows"]
        S = len(stocks)
        F = len(flows)
        nser = len(model.get("readings") or {})
        dormant = {s for s, x in stocks.items() if x.get("dormant")}
        cands = sum(len(p["states"]) for p in rec.materializations) + sum(1 for x in stocks.values()
                                                                     if x["kind"] == "quantity")
        st_bits = float(sum(len(p.get("live") or ()) for p in rec.materializations))
        st_bits += sum(math.log2(max(2, cands)) for s, x in stocks.items() if x["kind"] != "count" and s not in dormant)
        fl_bits = 0.0
        quiet = []
        for f, x in flows.items():
            if x["from"] in dormant or x["to"] in dormant:
                continue
            if not self.exercised(x):
                quiet.append(f)
                continue
            if x.get("kind") != "count":
                fl_bits += 2 * math.log2(S + 2)
            if not (x["from"] and x["from"] in stocks):
                fl_bits += math.log2(SCALES)                  # an input's time scale
            fl_bits += math.log2(S + 1) * len([d for d in x.get("drivers") or () if d in stocks])
            if gate_of(model, x) is not None:
                fl_bits += math.log2(S + 1) + 1.0             # a law's form: the stock it is gated by, and which way
        ser_bits = 0.0
        for r in (model.get("readings") or {}).values():
            st = reads(r, stocks)
            if st:
                ser_bits += len(st) * math.log2(S + 1) + (math.log2(DELAYS) if r.get("stock") in stocks else 0.0)
        lp_bits = 0.0
        closed = {}
        L = model.get("loops") or {}
        for name, lp in L.items():
            sens = lp["sensor"]
            if any(s in dormant for s in (sens if isinstance(sens, list | tuple) else [sens])):
                closed[name] = None
                continue
            refs = S + nser if not self.is_stock(model, sens) else S
            n_sens = len(sens) if isinstance(sens, list | tuple) else 1
            b = n_sens * math.log2(refs + 1) + math.log2(LAGS) + 1 + len(lp.get("valves") or []) * math.log2(F + 1)
            b += len(lp.get("orient") or {})                    # each action's orientation: a bit
            if (lp.get("reads") or {}).get("sum_of"):
                b += math.log2(nser + 1)                         # the gauge it reads
            pol = self.polarity(model, lp, laws)
            closed[name] = pol
            if pol == -1:
                b -= self.b_loop
            if isinstance(lp.get("setpoint"), dict):
                b += math.log2(nser + 1)
                outer = L.get(lp["setpoint"].get("loop"))
                if pol == -1 and outer is not None and self.polarity(model, outer, laws) == -1:
                    b -= self.b_cascade
            lp_bits += b
        by = {"stocks": st_bits, "flow_laws": fl_bits, "series_links": ser_bits, "loops": lp_bits}
        return {"bits": sum(by.values()), "by": by, "closed": closed, "quiet": quiet}

    def exercised(self, x: dict) -> bool:
        """A flow the held-out record moves (``numbers/exercised.py``: a part the record has not exercised is neither
        charged nor credited, and never a removal)."""
        c, _ = self._counts(x)
        return any(c[j] for j in range(self.ntrain, self.n))

    # --- extremes

    def holds_work(self, model: dict, x: dict) -> bool:
        """A flow into the cloud of objects whose state holds them (a minute or more, and they leave it)."""
        if x.get("to") is not None or not x.get("into") or x.get("sink"):
            return False
        rec = model.get("record") or self.rec
        p = next((p for p in rec.materializations if p["name"] == x.get("materialization")), None)
        if p is None or x["into"] not in (p.get("live") or ()):
            return False
        return (p.get("stay") or {}).get(x["into"], 0.0) >= rec.secs(MIN_RESIDENCE)

    def extremes(self, model: dict, laws: dict) -> dict:
        """The laws fitted on the training bins run on from the cut with nothing coming in, and with each valve failed:
        work the record holds that a flow sends to the cloud vanishes (each such flow, once)."""
        flows, stocks = model["flows"], model["stocks"]
        vanish = [f for f, x in flows.items() if self.holds_work(model, x)]
        if not vanish:
            return {"failures": [], "bits": 0.0}
        by_valve, _ = self.loops_on(model)
        loops = model.get("loops") or {}
        b0 = self.ntrain - 1
        conds = [("nothing coming in", {f for f, x in flows.items() if x["from"] is None}, None)]
        conds += [(f"valve {f} failed", {f}, None) for f, x in flows.items() if f in by_valve or x.get("valve")]
        for n, lp in loops.items():          # each loop's setpoint at its limits: its error pushed either way
            top = PUSH * max([abs(v) for v in self._ref_levels(model, lp["sensor"])] or [1.0])
            conds += [(f"{n}'s setpoint at {w}", set(), (n, e)) for w, e in (("0", None), ("its limit", -top))]
        fails = {}
        for words, off, push in conds:
            moved = self._run(model, laws, b0, off, loops, by_valve, push)
            for f in vanish:
                if f not in fails and moved.get(f, 0.0) > 0.5:
                    fails[f] = {"condition": words, "flow": f, "what": "work it holds sent to the cloud"}
        return {"failures": list(fails.values()), "bits": EXTREME_BITS * len(fails)}

    def _ref_levels(self, model: dict, ref) -> list[float]:
        refs = ref if isinstance(ref, list | tuple) else [ref]
        got = [self._levels(model["stocks"][r]["series"])[0] for r in refs if r in model["stocks"]]
        return [sum(v) for v in zip(*got)][self.lo:self.ntrain] if got else []

    def _run(self, model: dict, laws: dict, b0: int, off: set, loops: dict, by_valve: dict,
             push: tuple | None = None) -> dict:
        flows, stocks = model["flows"], model["stocks"]
        lv = {s: self._levels(x["series"])[0][b0] for s, x in stocks.items()}
        hist = {f: list(self._counts(x)[0][max(0, b0 - 63):b0 + 1]) for f, x in flows.items()}
        total = {f: 0.0 for f in flows}
        for k in range(EXTREME_STEPS):
            j = b0 + 1 + k
            moved = {}
            for f, x in flows.items():
                law = laws.get(f)
                if f in off or not law or law["w"] is None:
                    moved[f] = 0.0
                    continue
                w, names = law["w"], law["terms"]
                v, i = w[0], 1
                prof = None
                for nm in names:
                    if nm == "src":
                        xv = lv.get(x["from"], 0.0)
                    elif nm == "gsrc":
                        gt = gate_of(model, x)
                        xv = lv.get(x["from"], 0.0) * (gate_value(gt, lv.get(gt["stock"], 0.0)) if gt else 1.0)
                    elif nm == "drv":
                        ds = [d for d in (x.get("drivers") or []) if d in stocks and d != x["from"]]
                        xv = lv.get(ds[sum(1 for q in names[:i - 1] if q == "drv")], 0.0) if ds else 0.0
                    elif nm == "own4":
                        k = int(x.get("window") or WINDOW)
                        xv = sum(hist[f][-k:]) / max(1, len(hist[f][-k:]))
                    elif nm == "daily":
                        if prof is None:
                            prof = self._daily(self._counts(x)[0]) or [0.0]
                        xv = prof[self._slot(j, len(prof))]
                    else:              # a loop's error: its sensor as run, the setpoint as last known (or pushed)
                        ln = by_valve[f][sum(1 for q in names[:i - 1] if q == "err")]
                        lp = loops[ln]
                        sens = lp["sensor"]
                        ss = sens if isinstance(sens, list | tuple) else [sens]
                        xv = sum(lv.get(s, 0.0) for s in ss if s in stocks)
                        if push is not None and push[0] == ln and push[1] is not None:
                            xv = push[1]
                        o = float((lp.get("orient") or {}).get(f"flow:{f}", 1)) * float(lp.get("sign") or 1)
                        xv *= o
                    v += w[i] * xv
                    i += 1
                q = max(0.0, v)
                a = x["from"]
                if a in lv:
                    q = min(q, max(0.0, lv[a]))
                moved[f] = q
            for f, q in moved.items():
                a, z = flows[f]["from"], flows[f]["to"]
                if a in lv:
                    lv[a] -= q
                if z in lv:
                    lv[z] += q
                hist[f].append(q)
                total[f] += q
        return total


def gate_of(model: dict, x: dict) -> dict | None:
    """A flow's gate (a law's form: ``{"stock", "when": "empty" | "stocked", "unit"}``), when its stock is in the
    structure and the flow drains a stock."""
    gt = x.get("gate")
    if not gt or gt.get("stock") not in model["stocks"] or not (x.get("from") and x["from"] in model["stocks"]):
        return None
    return gt


def reads(r: dict, stocks: dict) -> list[str]:
    """The stocks a reading tracks (a stock, or the sum of two: ``r["sum"]``, a gauge of on + called), all of them in
    the structure, else none; a gauge of a sum of stocks (``aux``) its terms that are."""
    if r.get("aux"):
        return [s for s in (r["aux"].get("of") or {}) if s in stocks]
    got = r.get("sum") or ([r["stock"]] if r.get("stock") else [])
    return list(got) if got and all(s in stocks for s in got) else []


def quantum(vs: list[float]) -> float:
    """A series' resolution: 1 for whole numbers, else a hundredth of its range."""
    if not vs:
        return 1.0
    return 1.0 if all(abs(v - round(v)) < 1e-9 for v in vs) else 0.01 * ((max(vs) - min(vs)) or 1.0)
