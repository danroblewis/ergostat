"""The stage-1 bits score of dyninfer (ergostat/numbers/dyninfer/bits.py as built in a4b696a96), frozen here so the
trap test (dyntraps.py) can show the score before stage 2 beside the score after it. Research code: nothing in
ergostat imports it.

Its own docstring, as it was:

The joint score (docs/proposals/joint-structure-search.md section 3; owner's decision 1, 2026-12-03: bits are the
one score): one code of the raw events, in bits, held out, plus the bits to state the structure. Fewer is better.

**What is coded** (``score``), on a grid of ``step`` seconds, over the steps after the scoring cut, each with what was
fitted before it (prequential: held-out prediction by construction):

- **flows**: each flow's amount in each step by its law given the state at the step before (``laws.fit_law``): a count
  by a Poisson of the law's rate, a quantity by a Gaussian of the law's error at unit resolution. A loop's valve is
  coded by its law with the loop's sensor in it, so a real loop makes its decisions cheaper; each event is coded once,
  by the one flow that counts it.
- **unexplained**: every family's events no flow counts, coded per step by a Poisson of the family's training rate:
  what the structure leaves to chance. An event no materialization, stock or flow explains is paid for here, never dropped.
- **readings**: a gauge a stock explains is coded by a Gaussian around that stock (scaled by its training fit); one no
  stock explains by its own last value (persistence). Decoys are here: they cost the same with or without a loop.
- **conservation**: a stock's change its flows leave unexplained is a cloud flow of its own (invariant 7), coded by a
  Gaussian at unit resolution: 0 bits when the stocks and flows conserve.

**The structure** (prior bits): a stock ``log2`` of the definitions it was chosen from; a flow its two ends and half
``log2(n)`` a law parameter; a loop its sensor, lag, sign and valves, less ``b_loop`` (systems that persist are
regulated: owner's decision 2, tuned on the bench's tuning suite, overridable per system); a cascade less
``b_cascade``. A dormant stock (``structure.dormant``) is neither charged nor credited while it sits at 0.

**Extremes**: the laws run under extreme conditions (every inflow from outside off; each valve failed) for
``EXTREME_STEPS``; a stock that rises with nothing coming in or goes below empty is a failure, charged ``EXTREME_BITS``.

Standard library only; bounded (the grid holds at most ``laws.MOST`` training steps)."""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from ergostat.numbers.dyninfer import laws as lw  # noqa: E402
from ergostat.numbers.dyninfer import stats  # noqa: E402
B_LOOP = 24.0            # bits a closed loop's description is discounted (the survivorship prior)
B_CASCADE = 12.0         # ... and a loop nested in a cascade, further
EXTREME_BITS = 32.0      # a failure under extreme conditions
EXTREME_STEPS = 24
LADDER = (60.0, 300.0, 900.0, 3600.0, 7200.0)
MOST_STEPS = 1500


def step_for(rec) -> float:
    """The scoring grid's step: the finest of ``LADDER`` with at most ``MOST_STEPS`` steps over the record."""
    span = max(1.0, rec.t1 - rec.t0)
    for s in LADDER:
        if span / s <= MOST_STEPS:
            return s
    return LADDER[-1]


def score(rec, model: dict, step: float | None = None, b_loop: float = B_LOOP, b_cascade: float = B_CASCADE) -> dict:
    """The model's bits: ``{"total", "data", "structure", "extremes", "by_layer": {...}, "step", "steps"}``."""
    step = step or step_for(rec)
    cut = rec.cut if rec.cut < rec.t1 - step else rec.t0 + 0.6 * (rec.t1 - rec.t0)
    saved_cut = rec.cut
    rec.cut = cut                       # every law fitted before the scored steps only
    try:
        g = lw.Grid(rec, model, step)
        first, last = g.ntrain, g.n - 1
        layer = {"flows": 0.0, "unexplained": 0.0, "readings": 0.0, "conservation": 0.0}
        n_tr = max(1, g.ntrain - g.lo)
        v = g.lo + int(n_tr * (1 - lw.VALIDATE))
        fitted = {f: lw.fit_law(g, model, f, g.lo, v, v, g.ntrain - 1) for f in model["flows"]}
        cands = {f: lw._candidates(g, model, f) for f in model["flows"]}
        for f, law in fitted.items():
            x = model["flows"][f]
            for b in range(first, last):
                feats = {k: cands[f][k](b) for k in law.feats}
                mu = law.rate(feats)
                y = g.counts[f][b + 1]
                if x.get("qty"):
                    layer["flows"] += stats.gauss_bits(y - mu, max(law.sigma, 0.5))
                else:
                    layer["flows"] += stats.poisson_bits(y, mu)
        # families no flow counts
        counted: dict = {}
        for x in model["flows"].values():
            for fam, n in x.get("fams", {}).items():
                counted[fam] = counted.get(fam, 0) + n
        from ergostat.numbers.dyninfer.record import binned
        for fam, ids in rec.by_fam.items():
            total = len(ids)
            if counted.get(fam, 0) >= 0.5 * total:
                continue
            ts = [rec.when[e] for e in ids]
            c = binned(ts, None, g.t0, step, g.n)
            mu = sum(c[g.lo:g.ntrain]) / max(1, g.ntrain - g.lo)
            for b in range(first, g.n):
                layer["unexplained"] += stats.poisson_bits(c[b], mu)
        # readings
        for r in model.get("readings", {}).values():
            vals = [(t, v) for t, v in zip(r["held"].times, r["held"].vals) if t > cut]
            if len(vals) < 2:
                continue
            qu = _quantum(r)
            st = r.get("stock")
            if st and st in model["stocks"]:
                se = model["stocks"][st]["series"]
                d = r.get("delay") or 0.0
                tr = [(t, v) for t, v in zip(r["times"], r["values"])]
                xs = [se.at(t - d) for t, _ in tr]
                w = stats.fit([[x] for x in xs], [v for _, v in tr])
                sig = math.sqrt(stats.mean([(v - stats.predict(w, [x])) ** 2 for (t, v), x in zip(tr, xs)])) or 0.5
                for t, v in vals:
                    layer["readings"] += stats.gauss_bits(v - stats.predict(w, [se.at(t - d)]), sig, qu)
            else:
                diffs = [b - a for a, b in zip(r["values"], r["values"][1:])]
                sig = math.sqrt(stats.mean([x * x for x in diffs])) or 0.5
                for (ta, a), (tb, b) in zip(vals, vals[1:]):
                    layer["readings"] += stats.gauss_bits(b - a, sig, qu)
        # conservation: each stock's change its own flows leave unexplained
        for s in model["stocks"]:
            net = [0.0] * g.n
            for f, x in model["flows"].items():
                if x["to"] == s:
                    net = [a + b for a, b in zip(net, g.counts[f])]
                if x["from"] == s:
                    net = [a - b for a, b in zip(net, g.counts[f])]
            lv = g.levels[s]
            for b in range(first + 1, g.n):
                e = (lv[b] - lv[b - 1]) - net[b]
                if abs(e) > 1e-9:
                    layer["conservation"] += stats.gauss_bits(e, 1.0)
        data = sum(layer.values())
        # structure
        S = len(model["stocks"])
        states = sum(len(p["states"]) for p in rec.materializations) + sum(1 for x in model["stocks"].values()
                                                                    if x["kind"] == "quantity")
        st_bits = sum(0.0 if x.get("dormant") else math.log2(max(2, states)) for x in model["stocks"].values())
        par = 0.5 * math.log2(max(2, n_tr))
        fl_bits = sum(2 * math.log2(S + 2) + par * (1 + len(fitted[f].feats)) for f in model["flows"])
        lp_bits = 0.0
        L = model.get("loops", {})
        for lp in L.values():
            lp_bits += math.log2(S + 1) + math.log2(16) + 1 + math.log2(len(lp.get("valves", [])) + 2) - b_loop
            if isinstance(lp.get("setpoint"), dict):
                lp_bits += math.log2(len(L) + 1) - b_cascade
        structure = st_bits + fl_bits + lp_bits
        ext = extremes(g, model, fitted)
        total = data + structure + ext["bits"]
        return {"total": round(total, 1), "data": round(data, 1), "structure": round(structure, 1),
                "extremes": ext, "by_layer": {k: round(v, 1) for k, v in layer.items()} | {
                    "stocks": round(st_bits, 1), "flow_laws": round(fl_bits, 1), "loops": round(lp_bits, 1)},
                "step": step, "steps": g.n - first, "b_loop": b_loop, "b_cascade": b_cascade}
    finally:
        rec.cut = saved_cut


def _quantum(r: dict) -> float:
    vs = r["values"]
    return 1.0 if all(abs(v - round(v)) < 1e-9 for v in vs) else 0.01 * (max(vs) - min(vs) or 1.0)


def extremes(g, model: dict, fitted: dict) -> dict:
    """The laws run from the last training step under extreme conditions: every inflow from outside off (a stock fed
    only from outside must not rise), and each valve failed (no stock goes below empty). Each failure costs bits."""
    flows = model["flows"]
    b = max(0, g.ntrain - 1)
    fails = []

    def run(off: set):
        lv = {s: g.levels[s][b] for s in model["stocks"]}
        last = {f: g.counts[f][b] for f in flows}
        start = dict(lv)
        for k in range(EXTREME_STEPS):
            moved = {}
            for f, law in fitted.items():
                if f in off:
                    moved[f] = 0.0
                    continue
                x = {}
                for name in law.feats:
                    if name.startswith("level:"):
                        x[name] = lv.get(name[6:], 0.0)
                    elif name in ("own", "own4"):
                        x[name] = last.get(f, 0.0)
                    else:
                        x[name] = 0.0
                moved[f] = law.rate(x)
            for f, q in moved.items():
                a, z = flows[f]["from"], flows[f]["to"]
                if a:
                    lv[a] -= q
                if z:
                    lv[z] += q
                last[f] = q
        return start, lv
    clouds = {f for f, x in flows.items() if x["from"] is None}
    start, end = run(clouds)
    fed_only = {s for s in model["stocks"] if all(flows[f]["from"] is None for f in flows if flows[f]["to"] == s)
                and any(flows[f]["to"] == s for f in flows)}
    for s in fed_only:
        if end[s] > start[s] + 1e-6:
            fails.append({"condition": "nothing coming in", "stock": s, "what": "rises with nothing coming in"})
    for f, x in flows.items():
        if not x.get("valve"):
            continue
        _, end = run({f})
        for s, v in end.items():
            if v < -1e-6:
                fails.append({"condition": f"valve {f} failed", "stock": s, "what": "below empty"})
    return {"failures": fails, "bits": EXTREME_BITS * len(fails)}
