"""Name-blind per-object law search on aws-sim's k8s feed, scored by hazard.evaluate (wave2 lead 3).

Every k8s kind, objects by uid, records in arrival order; every numeric leaf that changes in >= 2% of an object's
consecutive records (>= 3 values) is a decision; every other numeric leaf, read from the same record ("same:") or the
object's previous record ("prev:"), a sensor; every other numeric leaf of the record (and the previous record's) a copy
to beat. The best sensor per decision (by held-out gain over persistence, copies excluded) is then put to the
circular-shift null. Also the old score for the same pairs: two-fold out-of-sample linear R^2 of the level on the
sensor (loops.oos2), the pipeline's form.

    uv run python aws_k8s.py RECORDING MINUTES [--shifts 19] [--json OUT]
"""
import argparse
import json
import sys
import time
from collections import defaultdict

from ergostat.numbers.dyninfer import hazard as hz
from ergostat.numbers.dyninfer import loops as lp


def flat(d, pre=""):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from flat(v, f"{pre}.{k}" if pre else k)
    elif isinstance(d, list):
        for i, v in enumerate(d):
            yield from flat(v, f"{pre}.{i}")
    elif isinstance(d, (int, float)) and not isinstance(d, bool):
        yield pre, float(d)


def load(path, minutes):
    recs = defaultdict(lambda: defaultdict(list))      # kind -> uid -> [(t, {path: v})]
    t0 = None
    for line in open(path):
        e = json.loads(line)
        t0 = e["at"] if t0 is None else t0
        if e["at"] - t0 > minutes * 60:
            break
        if e["event"] != "k8s.watch" or e["data"].get("type") == "DELETED":
            continue
        o = e["data"].get("object") or {}
        kind, uid = o.get("kind"), (o.get("metadata") or {}).get("uid")
        if not kind or not uid or kind == "Event":
            continue
        leaves = {p: v for p, v in flat(o) if not p.startswith("metadata.resourceVersion")}
        recs[kind][uid].append((e["at"], leaves))
    return recs


def candidates(objs):
    paths = set()
    for rs in objs.values():
        for _, lv in rs:
            paths |= set(lv)
    dec, sens = [], []
    for p in sorted(paths):
        ch = pairs = 0
        vals = set()
        for rs in objs.values():
            for a, b in zip(rs, rs[1:]):
                if p in a[1] and p in b[1]:
                    pairs += 1
                    ch += a[1][p] != b[1][p]
            vals |= {lv[p] for _, lv in rs if p in lv}
        if len(vals) >= 2:
            sens.append(p)
        if pairs and ch >= 0.02 * pairs and len(vals) >= 3:
            dec.append(p)
    return dec, sens


def rows(objs, d, s, which, paths):
    obj, t, u, x, fields = [], [], [], [], defaultdict(list)
    for uid, rs in objs.items():
        for k, (tt, lv) in enumerate(rs):
            prev = rs[k - 1][1] if k else {}
            src = prev if which == "prev" else lv
            obj.append(uid)
            t.append(tt)
            u.append(lv.get(d))
            x.append(src.get(s))
            for p in paths:
                if p != d:
                    fields["same:" + p].append(lv.get(p))
                    fields["prev:" + p].append(prev.get(p) if k else None)
    ys = [v for v in u if v is not None]
    kind = "level" if lp.level(ys[:200]) or len(set(ys)) > 0.2 * len(ys) else "amount"
    kind = "level"                      # (a k8s object's numbers are levels it holds)
    return hz.rows_of(obj, t, u, x, kind, fields=dict(fields))


def r2_old(r):
    if len(r["u"]) < 16:
        return None
    f = lp.oos2([[v] for v in r["x"]], r["u"])
    return f["r2"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rec")
    ap.add_argument("minutes", type=float)
    ap.add_argument("--shifts", type=int, default=19)
    ap.add_argument("--json")
    ap.add_argument("--kinds", default="")
    a = ap.parse_args()
    t_0 = time.time()
    recs = load(a.rec, a.minutes)
    out = {"minutes": a.minutes, "kinds": {}}
    for kind, objs in sorted(recs.items()):
        if a.kinds and kind not in a.kinds.split(","):
            continue
        dec, sens = candidates(objs)
        paths = sorted({p for rs in objs.values() for _, lv in rs for p in lv})
        kout = {}
        for d in dec:
            res = []
            for s in sens:
                if s == d:
                    continue
                for which in ("prev", "same"):
                    r = rows(objs, d, s, which, paths)
                    if len(r["u"]) < 16 or f"{which}:{s}" in hz.aliases(r):
                        continue                    # (an alias of the decision is the decision, never its sensor)
                    # (a sensor equal to the decision in the same record is the decision itself)
                    ev = hz.evaluate(r, shifts=0)
                    if not ev.get("law"):
                        continue
                    res.append({"sensor": f"{which}:{s}", "gain": ev["gain"], "form": ev["law"]["form"],
                                "sp": ev["law"]["sp"], "sign": ev["law"]["sign"], "eps": ev["law"]["eps"],
                                "copy_gain": (ev["copy"] or {}).get("gain"), "copy_field": (ev["copy"] or {}).get("field"),
                                "copy_of": ev["copy_of"], "beats": ev["beats"], "moves_test": ev["moves_test"],
                                "exact_test": ev["law"]["exact_test"], "r2_old": r2_old(r), "n": ev["n"],
                                "laws": ev["laws"], "deadband": ev["law"]["deadband"],
                                "hazard_sp": ev["law"]["hazard_sp"]})
            if not res:
                continue
            res.sort(key=lambda z: -z["gain"])
            clean = [z for z in res if z["copy_of"] is None and z["beats"]["copies"] and z["gain"] > 0]
            best = clean[0] if clean else None
            if best is not None and a.shifts:
                which, s = best["sensor"].split(":", 1)
                ev = hz.evaluate(rows(objs, d, s, which, paths), shifts=a.shifts)
                best["shift_max"] = ev.get("shift_max")
                best["ok"] = ev.get("ok")
            old = max((z for z in res if z["r2_old"] is not None), key=lambda z: z["r2_old"], default=None)
            kout[d] = {"best": best, "top": res[:6], "old_best": old and {k: old[k] for k in ("sensor", "r2_old")},
                       "n_candidates": len(res)}
        out["kinds"][kind] = kout
    out["seconds"] = round(time.time() - t_0, 1)
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1, default=str)
    for kind, kout in out["kinds"].items():
        for d, v in kout.items():
            b = v["best"]
            if b is None:
                print(f"{kind:24s} {d:60s} -- no law beats persistence and every copy (top: {v['top'][0]['sensor']} "
                      f"gain {v['top'][0]['gain']:.1f}, copy_of {v['top'][0]['copy_of']})")
                continue
            print(f"{kind:24s} {d:60s} {b['sensor']:55s} {b['form']:5s} gain {b['gain']:7.1f} copy {b['copy_gain'] or 0:7.1f} "
                  f"shift {b.get('shift_max') or 0:7.1f} ok {b.get('ok')} sp {b['sp']} eps {b['eps']:.2f} "
                  f"exact {b['exact_test']}/{b['moves_test']}  | old R2 best {v['old_best']}")
    print("seconds", out["seconds"])


if __name__ == "__main__":
    sys.exit(main())
