"""The hazard + size law (hazard.evaluate) against the R^2 level fit, on the bench cases with known loops (dyngen + farm),
stage-wise: the sensors are the TRUE stocks (folded from the truth's objects), every gauge (a numeric field of a family
that moves no object) and the decision record's own numbers; the decisions are each varying number the true deciding
family's records carry. (wave2 lead 3)

    uv run python dyn_loops.py CASE [--frac 1.0] [--shifts 19] [--json OUT]

``--frac``: the record's prefix used (a share of its time).
"""
import argparse
import bisect
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

E2E = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(E2E), str(E2E.parent), str(E2E.parents[3])]

import fast  # noqa: E402
import parts as pg  # noqa: E402

from ergostat.numbers.dyninfer import hazard as hz  # noqa: E402
from ergostat.numbers.dyninfer import loops as lp  # noqa: E402
from ergostat.numbers.dyninfer import stats  # noqa: E402

LAGS = (0, 60, 300, 600, 900, 1800, 2700, 3600, 5400, 7200)


class Step:
    def __init__(self, pts):
        self.t = [a for a, _ in pts]
        self.v = [b for _, b in pts]

    def at(self, t):
        k = bisect.bisect_right(self.t, t) - 1
        return self.v[k] if k >= 0 else None


def stock_series(truth, events):
    objs = pg.true_objects(truth, events)
    state = {}
    cnt = defaultdict(int)
    series = defaultdict(list)
    stocks = {n: (x["of"]["type"], x["of"]["state"]) for n, x in (truth.get("stocks") or {}).items()
              if "type" in (x.get("of") or {})}
    order = sorted(range(len(events)), key=lambda i: events[i]["time"])
    for i in order:
        for kind, key, st in objs[i]:
            old = state.get((kind, key))
            if old == st:
                continue
            if old is not None:
                cnt[(kind, old)] -= 1
            cnt[(kind, st)] += 1
            state[(kind, key)] = st
            for n, ks in stocks.items():
                if ks in ((kind, old), (kind, st)):
                    series[n].append((events[i]["time"], cnt[ks]))
    return {n: Step(series[n]) for n in stocks if series[n]}, objs


def gauges(events, objs, skip):
    pts = defaultdict(list)
    for i, e in enumerate(events):
        if objs[i] or f"{e['source']}/{e['type']}" in skip:
            continue
        for k, v in (e.get("data") or {}).items():
            if isinstance(v, int | float) and not isinstance(v, bool):
                pts[f"gauge:{e['type']}.{k}"].append((e["time"], float(v)))
    return {n: Step(p) for n, p in pts.items() if len({v for _, v in p}) >= 3}


def run(case, frac=1.0, shifts=19):
    t_0 = time.time()
    events, truth = fast.case_inputs(case)
    t0, t1 = events[0]["time"], events[-1]["time"]
    events = [e for e in events if e["time"] <= t0 + frac * (t1 - t0)]
    sts, objs = stock_series(truth, events)
    out = {"case": case, "frac": frac, "loops": {}}
    for ln, tl in truth["loops"].items():
        src, typ = tl["decides"].split("/")
        recs = [e for e in events if e["type"] == typ and (src == "*" or e["source"] == src)]
        num = sorted({k for e in recs for k, v in (e["data"] or {}).items()
                      if isinstance(v, int | float) and not isinstance(v, bool)})
        gs = gauges(events, objs, {f"{src}/{typ}"})
        tsens = sts.get(tl["sensor"]) if isinstance(tl["sensor"], str) else None
        at = [e["time"] for e in recs]
        res = []
        for d in num:
            u = [e["data"].get(d) for e in recs]
            if len({v for v in u if v is not None}) < 3:
                continue
            kind = "level" if lp.level([float(v) for v in u if v is not None]) else "amount"
            fields = {f"rec:{k}": [e["data"].get(k) for e in recs] for k in num if k != d}
            sensors = [(f"stock:{n}", s, L) for n, s in sts.items() for L in LAGS]
            sensors += [(n, s, L) for n, s in gs.items() for L in (0, 300, 1800)]
            sensors += [(f"rec:{k}", None, 0) for k in num if k != d]
            # (a number equal to a gauge or a stock is a reading the record logs, not a decision: loops.py's rule)
            reading = False
            for name, se, L in sensors:
                if se is None or L:
                    continue
                xs = [se.at(t - 1e-3) for t in at]
                same = sum(1 for a, b in zip(xs, u) if a is not None and b is not None and abs(a - b) < 1e-9)
                if same >= 0.9 * len(u):
                    reading = name
                    break
            if reading:
                out.setdefault("readings", []).append((ln, d, reading))
                continue
            for name, se, L in sensors:
                x = fields[name] if se is None else [se.at(t - L - 1e-3) for t in at]
                r = hz.rows_of(["o"] * len(recs), at, u, x, kind, fields=fields)
                if len(r["u"]) < 16 or name in hz.aliases(r):
                    continue
                # (is this the true sensor? the truth's stock, or a reading that tracks it: r >= 0.9 at the decisions)
                true = None
                if tsens is not None:
                    tv = [tsens.at(t - 1e-3) for t in r["t"]]
                    ok = [(a, b) for a, b in zip(r["x"], tv) if b is not None]
                    true = len(ok) > 8 and stats.corr([a for a, _ in ok], [b for _, b in ok]) >= 0.9
                ev = hz.evaluate(r, shifts=0)
                old = lp.oos2([[v] for v in r["x"]], r["u"] if kind == "level" else [hz._y(r, i) for i in range(len(r["u"]))])
                w = old.get("w")
                if kind == "level" and w and abs(w[1]) > 1e-12:
                    sp_old = (min(r["u"]) - w[0]) / w[1]
                elif w and abs(w[1]) > 1e-12:
                    sp_old = -w[0] / w[1]
                else:
                    sp_old = None
                row = {"decision": d, "kind": kind, "sensor": name, "lag": L, "true_sensor": true,
                       "r2_old": old["r2"], "sp_old": sp_old, "n": len(r["u"])}
                if ev.get("law"):
                    b = ev["law"]
                    row.update({"gain": ev["gain"], "form": b["form"], "sp": b["sp"], "sign": b["sign"], "eps": b["eps"],
                                "laws": ev["laws"], "copy": ev["copy"], "copy_of": ev["copy_of"], "beats": ev["beats"],
                                "exact": b["exact_test"], "moves_test": b["moves_test"], "deadband": b["deadband"],
                                "hazard_sp": b["hazard_sp"]})
                else:
                    row.update({"gain": None, "why": ev.get("why")})
                res.append(row)
        scored = [z for z in res if z.get("gain") is not None]
        clean = [z for z in scored if z["gain"] > 0 and z["beats"]["copies"] and z["copy_of"] is None]
        best = max(clean, key=lambda z: z["gain"]) if clean else None
        if best and shifts:
            name = best["sensor"]
            recs_u = [e["data"].get(best["decision"]) for e in recs]
            fields = {f"rec:{k}": [e["data"].get(k) for e in recs] for k in num if k != best["decision"]}
            se = None if name.startswith("rec:") else (sts[name[6:]] if name.startswith("stock:") else gs[name])
            x = fields[name] if se is None else [se.at(t - best["lag"] - 1e-3) for t in at]
            ev = hz.evaluate(hz.rows_of(["o"] * len(recs), at, recs_u, x, best["kind"], fields=fields), shifts=shifts)
            best["shift_max"], best["ok"] = ev.get("shift_max"), ev.get("ok")
        tru = [z for z in scored if z["true_sensor"]]
        tbest = max(tru, key=lambda z: z["gain"]) if tru else None
        old_best = max((z for z in res if z["r2_old"] is not None), key=lambda z: z["r2_old"], default=None)
        rank = None
        if tbest:
            order = sorted({(z["sensor"]) for z in scored}, key=lambda s: -max(z["gain"] for z in scored if z["sensor"] == s))
            rank = order.index(tbest["sensor"]) + 1
        out["loops"][ln] = {"truth": {k: tl.get(k) for k in ("sensor", "setpoint", "sign", "lag_s", "every_s")},
                            "best": best, "true_best": tbest, "true_rank": rank, "n_sensors": len({z["sensor"] for z in scored}),
                            "old_best": old_best}
    out["seconds"] = round(time.time() - t_0, 1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("case")
    ap.add_argument("--frac", type=float, default=1.0)
    ap.add_argument("--shifts", type=int, default=19)
    ap.add_argument("--json")
    a = ap.parse_args()
    out = run(a.case, a.frac, a.shifts)
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1, default=str)
    for ln, v in out["loops"].items():
        b, t, o = v["best"], v["true_best"], v["old_best"]
        f = lambda z: z and (f"{z['decision']}<-{z['sensor']}@{z['lag']} {z.get('form')} gain {z.get('gain') and round(z['gain'],1)} "
                            f"sp {z.get('sp') and round(z['sp'],2)} sign {z.get('sign')} eps {z.get('eps') and round(z['eps'],2)} "
                            f"exact {z.get('exact')}/{z.get('moves_test')} copy {z.get('copy') and (z['copy']['field'], round(z['copy']['gain'],1))} "
                            f"beats {z.get('beats')} shift {z.get('shift_max') and round(z['shift_max'],1)} ok {z.get('ok')}")
        print(f"{a.case} {ln} truth {v['truth']}")
        print(f"   best   {f(b)}")
        print(f"   true   {f(t)}  rank {v['true_rank']}/{v['n_sensors']}")
        print(f"   old R2 {o and (o['decision'], o['sensor'], o['lag'], round(o['r2_old'],2), 'sp', o['sp_old'] and round(o['sp_old'],2), 'true', o['true_sensor'])}")
    print("seconds", out["seconds"])


if __name__ == "__main__":
    main()
