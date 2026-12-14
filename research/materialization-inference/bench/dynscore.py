"""The dynamics scorer: a method's stocks, flows, loops and cascades held against ``dynamics.json`` (``dyngen.py``).
Standard library only.

**A method's dynamics** (beside its materializations: the module attribute ``DYNAMICS`` after a run, as ``CHANGES`` is), a
dict, every part optional:

    {"stocks": {NAME: {"levels": [[TIME, LEVEL], ...]}},          # its level over the whole record it read (train and
                                                                   #   apply_to: observing is not inferring), held
                                                                   #   between points
     "flows":  {NAME: {"from": STOCK|None, "to": STOCK|None,       # None: a cloud (outside)
                       "moves": [[TIME, QTY], ...] or [TIME, ...]}},
     "loops":  {NAME: {"sensor": STOCK, "setpoint": NUMBER|{"loop": OUTER},   # a cascade: an outer loop sets it
                       "acts_on": [STOCK | "flow:NAME" | "loop:NAME", ...], "sign": +1|-1, "lag_s": SECONDS}},
     "predict": f(t_end, h, step) -> {STOCK: [LEVEL at t_end + k*step for k in 1..h]},
     "bits": NUMBER}                                               # the method's own joint score (fewer is better:
                                                                   #   docs/proposals/joint-structure-search.md s.3),
                                                                   #   passed through as the ``bits`` column

``predict`` must use only the events up to ``t_end`` (the bench trusts it, as it trusts a method to infer from
``events`` only): a measured input after ``t_end`` (tomorrow's arrivals) is not known yet and has to be forecast.

**Names are never compared.** Everything is matched by its series on the truth's grid (``step`` seconds, a level at the
end of each bin), so the scores are the same with the names and name-blind:

- **stocks**: an inferred stock matches the true stock its levels correlate with best (Pearson r ``STOCK_R`` or more),
  one to one, best first. One that matches a true *sink* (done, terminated: what objects pile up in, never leaving) and
  never falls is the cloud, not a stock: it is neither right nor spurious. One that matches a *decoy* is spurious.
- **flows**: an inferred flow matches a true flow when its ends map to the true one's ends (each a matched stock, or the
  cloud), one to one, the best correlated counts first. *clouds*: the flows with an end outside.
- **conservation** (``conserv``): the share of the inferred stocks' change their own inferred flows leave unexplained,
  ``Σ|Δlevel − (in − out)| / Σ|Δlevel|`` on the grid over the stocks with a flow: 0 when the stocks and flows conserve.
- **loops**: an inferred loop matches a true one when its sensor maps to the true sensor and one of what it acts on
  maps to one of the true loop's ``acts_on`` (a stock, a flow, or an inner loop's sensor). ``sign`` and ``lag`` (within
  a factor of 2) are the shares of matched loops right.
- **cascades**: a true ``[OUTER, INNER]`` pair is found when both loops are matched and the inferred inner loop's
  setpoint is the inferred outer loop (or the outer acts on ``loop:INNER``). ``depth`` the longest chain of loops found
  (1: a loop and no cascade), beside the true depth.
- **skill** (held out): from each origin bin after the cut (the time split's, or 60% of the record's time for the
  whole-record split, where it is in-sample), ``predict`` against persistence (the level held) on the method's own
  series of each matched stock, ``1 − SSE/SSE(persistence)`` at one step and at the truth's ``horizon``, clipped to
  [-1, 1], averaged over the *true* stocks that move after the cut (an unmatched one counts 0: no better than
  persistence).
- **decoys** (``decoy used``): inferred loops or flows built on a stock that matches a decoy.
- **dormant stocks** (``dormant``: kept / true): a true stock marked ``dormant`` sits at 0 almost always and fills only
  when a valve fails (``failures``). Keeping one is never penalised: it matches as any stock does (a found stock, never
  a spurious one), and it moves nowhere after the cut, so it is not among the stocks the skill is averaged over. Leaving
  it out lowers stocks R as any missed stock does; ``dormant`` says which way a method went.
"""

from __future__ import annotations

import math

STOCK_R = 0.9
ORIGINS = 120                      # held-out origins at most, evenly spaced
LAG_FACTOR = 2.0


def grid_times(truth: dict) -> list[float]:
    return [truth["t0"] + (b + 1) * truth["step"] for b in range(truth["bins"])]


def held(points, times: list[float]) -> list[float | None]:
    """A series of ``[[t, v]]`` points held between them, at each of ``times`` (before the first: the first). Points at
    the same time keep the order given, so the last of them is the level after that instant (several events at one
    moment: ten orders booked at once)."""
    pts = sorted(((float(p[0]), float(p[1])) for p in points or [] if p[1] is not None), key=lambda p: p[0])
    out, k, v = [], 0, (pts[0][1] if pts else None)
    for t in times:
        while k < len(pts) and pts[k][0] < t:
            v = pts[k][1]
            k += 1
        out.append(v)
    return out


def binned(moves, truth: dict) -> list[float]:
    out = [0.0] * truth["bins"]
    t0, step = truth["t0"], truth["step"]
    for m in moves or []:
        t, q = (m, 1.0) if isinstance(m, int | float) else (m[0], m[1] if len(m) > 1 else 1.0)
        b = int((float(t) - t0) // step)
        if 0 <= b < truth["bins"]:
            out[b] += float(q)
    return out


def corr(a: list, b: list) -> float:
    xs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    n = len(xs)
    if n < 3:
        return 0.0
    ma = sum(x for x, _ in xs) / n
    mb = sum(y for _, y in xs) / n
    sab = sum((x - ma) * (y - mb) for x, y in xs)
    sa = math.sqrt(sum((x - ma) ** 2 for x, _ in xs))
    sb = math.sqrt(sum((y - mb) ** 2 for _, y in xs))
    return sab / (sa * sb) if sa > 0 and sb > 0 else 0.0


def _greedy(pairs: list) -> dict:
    """``[(score, a, b)]`` matched one to one, best first: ``{a: (b, score)}``."""
    out, used = {}, set()
    for s, a, b in sorted(pairs, key=lambda x: (-x[0], str(x[1]), str(x[2]))):
        if a in out or b in used:
            continue
        out[a] = (b, s)
        used.add(b)
    return out


def _pr(found: int, true: int, inferred: int) -> tuple:
    return (found / inferred if inferred else None), (found / true if true else None)


def score(truth: dict, got: dict | None, cut_time: float | None = None) -> dict:
    """The dynamics summary (``summary``) and what was matched to what (``detail``); ``got`` None: the method gave none."""
    if got is None:
        return {"summary": None, "detail": None}
    times = grid_times(truth)
    T, S, D = truth["stocks"], truth.get("sinks", {}), truth.get("decoys", {})
    mine = {n: held((x or {}).get("levels"), times) for n, x in (got.get("stocks") or {}).items()}
    # --- stocks
    pairs, to_sink, to_decoy = [], {}, {}
    for n, lv in mine.items():
        for t, x in T.items():
            r = corr(lv, x["levels"])
            if r >= STOCK_R:
                pairs.append((r, n, t))
    match = {a: b for a, (b, _) in _greedy(pairs).items()}
    for n, lv in mine.items():
        if n in match:
            continue
        rising = all(b is None or a is None or b >= a - 1e-9 for a, b in zip(lv, lv[1:]))
        best = max([(corr(lv, x["levels"]), s) for s, x in S.items()] or [(0.0, None)])
        if rising and best[0] >= STOCK_R:
            to_sink[n] = best[1]
            continue
        bd = max([(corr(lv, x["levels"]), s) for s, x in D.items()] or [(0.0, None)])
        if bd[0] >= STOCK_R:
            to_decoy[n] = bd[1]

    def end(n):
        if n is None or n in to_sink:
            return None                                  # the cloud
        if n in match:
            return match[n]
        return ("?", n)
    counted = [n for n in mine if n not in to_sink]
    sp, sr = _pr(len(match), len(T), len(counted))
    # --- flows
    F = truth["flows"]
    gf = got.get("flows") or {}
    gcounts = {n: binned(x.get("moves"), truth) for n, x in gf.items()}
    fpairs = []
    for n, x in gf.items():
        a, b = end(x.get("from")), end(x.get("to"))
        for f, y in F.items():
            if (a, b) == (y["from"], y["to"]):
                fpairs.append((1.0 + max(0.0, corr(gcounts[n], y["counts"])), n, f))
    fmatch = {a: b for a, (b, _) in _greedy(fpairs).items()}
    fp, fr = _pr(len(fmatch), len(F), len(gf))
    true_clouds = [f for f, y in F.items() if y["from"] is None or y["to"] is None]
    my_clouds = [n for n, x in gf.items() if end(x.get("from")) is None or end(x.get("to")) is None]
    flow_r = [round(corr(gcounts[n], F[f]["counts"]), 3) for n, f in fmatch.items()]
    # --- conservation of the inferred structure
    num = den = 0.0
    for s, lv in mine.items():
        if s in to_sink:
            continue
        net = [0.0] * truth["bins"]
        touched = False
        for n, x in gf.items():
            if x.get("to") == s:
                net = [u + v for u, v in zip(net, gcounts[n])]
                touched = True
            if x.get("from") == s:
                net = [u - v for u, v in zip(net, gcounts[n])]
                touched = True
        if not touched:
            continue
        for k in range(1, truth["bins"]):
            if lv[k] is None or lv[k - 1] is None:
                continue
            dl = lv[k] - lv[k - 1]
            num += abs(dl - net[k])
            den += abs(dl)
    conserv = round(num / den, 4) if den > 0 else None
    # --- loops
    L = truth.get("loops", {})
    gl = got.get("loops") or {}

    def acts(x) -> set:
        out = set()
        a = x.get("acts_on")
        for v in (a if isinstance(a, list) else [a]):
            if isinstance(v, dict) and v.get("loop"):
                v = "loop:" + v["loop"]
            if not isinstance(v, str):
                continue
            if v.startswith("flow:"):
                f = fmatch.get(v[5:])
                if f:
                    out.add("flow:" + f)
            elif v.startswith("loop:"):
                inner = gl.get(v[5:]) or {}
                m = end(inner.get("sensor"))
                if isinstance(m, str):
                    out.add(m)
            else:
                m = end(v)
                if isinstance(m, str):
                    out.add(m)
        return out
    lpairs = []
    for n, x in gl.items():
        sens = end(x.get("sensor"))
        for l, y in L.items():
            if sens == y["sensor"] and acts(x) & set(y["acts_on"]):
                lpairs.append((1.0, n, l))
    lmatch = {a: b for a, (b, _) in _greedy(lpairs).items()}
    lp, lr = _pr(len(lmatch), len(L), len(gl))
    sign_ok = [gl[n].get("sign") == L[l]["sign"] for n, l in lmatch.items()]
    lag_ok = [isinstance(gl[n].get("lag_s"), int | float) and gl[n]["lag_s"] > 0
              and abs(math.log(gl[n]["lag_s"] / L[l]["lag_s"])) <= math.log(LAG_FACTOR) for n, l in lmatch.items()]
    # --- cascades
    back = {l: n for n, l in lmatch.items()}
    found_pairs = []
    for o, i in truth.get("cascades", []):
        lo, li = back.get(o), back.get(i)
        if lo is None or li is None:
            continue
        sp_ = gl[li].get("setpoint")
        a = gl[lo].get("acts_on")
        a = a if isinstance(a, list) else [a]
        if (isinstance(sp_, dict) and sp_.get("loop") == lo) or f"loop:{li}" in a or {"loop": li} in a:
            found_pairs.append((o, i))

    def chain(start):
        nxt = [i for a, i in found_pairs if a == start]
        return 1 + max((chain(i) for i in nxt), default=0)
    depth = max([chain(o) for o in set(lmatch.values())] or [0])
    # --- decoys
    decoy_used = sum(1 for x in gl.values() if x.get("sensor") in to_decoy) + \
        sum(1 for x in gf.values() if x.get("from") in to_decoy or x.get("to") in to_decoy)
    # --- held-out skill
    sk1 = skh = None
    per = {}
    pred = got.get("predict")
    h = int(truth.get("horizon", 6))
    if callable(pred):
        cut = cut_time if cut_time is not None else truth["t0"] + 0.6 * truth["bins"] * truth["step"]
        first = next((b for b, t in enumerate(times) if t > cut), truth["bins"])
        last = truth["bins"] - h - 1
        orig = list(range(first, last + 1))
        if len(orig) > ORIGINS:
            orig = [orig[round(k * (len(orig) - 1) / (ORIGINS - 1))] for k in range(ORIGINS)]
        acc = {s: [0.0, 0.0, 0.0, 0.0] for s in match}       # sse1, base1, sseh, baseh
        try:
            for b in orig:
                p = pred(times[b], h, truth["step"]) or {}
                for s in match:
                    lv, ps = mine[s], p.get(s)
                    if lv[b] is None or not ps or len(ps) < h:
                        ps = [lv[b]] * h if lv[b] is not None else None
                    if ps is None or lv[b + 1] is None or lv[b + h] is None:
                        continue
                    acc[s][0] += (ps[0] - lv[b + 1]) ** 2
                    acc[s][1] += (lv[b] - lv[b + 1]) ** 2
                    acc[s][2] += (ps[h - 1] - lv[b + h]) ** 2
                    acc[s][3] += (lv[b] - lv[b + h]) ** 2

            def sk(e, base):
                return 0.0 if base <= 0 else max(-1.0, min(1.0, 1 - e / base))
            for s, (e1, b1, eh, bh) in acc.items():
                per[match[s]] = (round(sk(e1, b1), 4), round(sk(eh, bh), 4))
            # over the true stocks that move after the cut (one held still there leaves nothing to predict)
            movers = [t for t, x in T.items() if len({x["levels"][b] for b in range(max(0, first - 1), truth["bins"])}) > 1]
            if movers:
                sk1 = round(sum(per[t][0] for t in movers if t in per) / len(movers), 4)
                skh = round(sum(per[t][1] for t in movers if t in per) / len(movers), 4)
        except Exception as err:                         # noqa: BLE001  (a predictor that fails: no skill, said)
            per = {"error": str(err)[:200]}
    dormant = [t for t, x in T.items() if x.get("dormant")]
    kept = set(match.values())
    summary = {"stocks_true": len(T), "stocks_inferred": len(counted), "stocks_found": len(match),
               "stocks_P": sp, "stocks_R": sr,
               "flows_true": len(F), "flows_inferred": len(gf), "flows_found": len(fmatch), "flows_P": fp, "flows_R": fr,
               "clouds_true": len(true_clouds), "clouds_inferred": len(my_clouds),
               "conserv": conserv, "loops_true": len(L), "loops_inferred": len(gl), "loops_found": len(lmatch),
               "loops_P": lp, "loops_R": lr,
               "sign_ok": (sum(sign_ok) / len(sign_ok)) if sign_ok else None,
               "lag_ok": (sum(lag_ok) / len(lag_ok)) if lag_ok else None,
               "cascades_true": len(truth.get("cascades", [])), "cascades_found": len(found_pairs),
               "depth_true": truth.get("depth", 0), "depth_found": depth, "decoy_used": decoy_used,
               "skill_1": sk1, "skill_h": skh, "horizon": h,
               "dormant_true": len(dormant), "dormant_kept": sum(1 for t in dormant if t in kept),
               "bits": got.get("bits") if isinstance(got.get("bits"), int | float) else None}
    detail = {"stocks": match, "to_sink": to_sink, "to_decoy": to_decoy, "flows": fmatch, "flow_r": flow_r,
              "loops": lmatch, "cascades": found_pairs, "skill": per}
    return {"summary": summary, "detail": detail}


def oracle(truth: dict) -> dict:
    """The answer key as a method's dynamics: the scorer's self-check (all 1.0, conservation 0)."""
    times = grid_times(truth)
    step, t0 = truth["step"], truth["t0"]
    stocks = {s: {"levels": [[t0 + (b + 0.5) * step, v] for b, v in enumerate(x["levels"])]}
              for s, x in truth["stocks"].items()}
    flows = {f: {"from": x["from"], "to": x["to"],
                 "moves": [[t0 + (b + 0.5) * step, q] for b, q in enumerate(x["counts"]) if q]}
             for f, x in truth["flows"].items()}
    loops = {n: {"sensor": x["sensor"], "setpoint": x["setpoint"],
                 "acts_on": [a for a in x["acts_on"]], "sign": x["sign"], "lag_s": x["lag_s"]}
             for n, x in truth.get("loops", {}).items()}

    def predict(t_end, h, st):
        b = round((t_end - t0) / step) - 1
        return {s: [x["levels"][min(len(x["levels"]) - 1, b + k)] for k in range(1, h + 1)]
                for s, x in truth["stocks"].items()}
    return {"stocks": stocks, "flows": flows, "loops": loops, "predict": predict}


COLS = ("stocks P", "stocks R", "flows P", "flows R", "clouds", "conserv", "loops P", "loops R", "sign", "lag",
        "cascade", "depth", "decoy", "dormant", "skill 1", "skill h", "bits")


def cells(s: dict | None) -> list:
    """A summary as the table's dynamics columns (``COLS``)."""
    if not s:
        return [None] * len(COLS)
    return [s["stocks_P"], s["stocks_R"], s["flows_P"], s["flows_R"], f"{s['clouds_inferred']}/{s['clouds_true']}",
            s["conserv"], s["loops_P"], s["loops_R"], s["sign_ok"], s["lag_ok"],
            f"{s['cascades_found']}/{s['cascades_true']}", f"{s['depth_found']}/{s['depth_true']}", s["decoy_used"],
            f"{s.get('dormant_kept', 0)}/{s.get('dormant_true', 0)}", s["skill_1"], s["skill_h"], s.get("bits")]


def mean_cells(summaries: list) -> list:
    """The dynamics columns over several runs: P, R, conservation and skill their means; clouds, cascades, decoys and
    dormant stocks kept summed (depth: the mean found over the true)."""
    xs = [s for s in summaries if s]
    if not xs:
        return [None] * len(COLS)

    def m(k):
        v = [s[k] for s in xs if s.get(k) is not None]
        return sum(v) / len(v) if v else None
    return [m("stocks_P"), m("stocks_R"), m("flows_P"), m("flows_R"),
            f"{sum(s['clouds_inferred'] for s in xs)}/{sum(s['clouds_true'] for s in xs)}", m("conserv"),
            m("loops_P"), m("loops_R"), m("sign_ok"), m("lag_ok"),
            f"{sum(s['cascades_found'] for s in xs)}/{sum(s['cascades_true'] for s in xs)}",
            f"{m('depth_found'):.1f}/{m('depth_true'):.1f}", sum(s["decoy_used"] for s in xs),
            f"{sum(s.get('dormant_kept', 0) for s in xs)}/{sum(s.get('dormant_true', 0) for s in xs)}", m("skill_1"),
            m("skill_h"), m("bits")]
