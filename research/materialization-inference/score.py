"""Score the inferred materializations against an answer key, read only here (after inferring).

    python3 score.py aws EVENTS.jsonl [--no-item]            the key: examples/aws-sim/check_streams.py's own fold
    python3 score.py dev EVENTS.jsonl TRUTH.json [--no-item]  the key: ergostat's materializations (truth_dev.py) by item

The aws-sim key is the simulators' checker (check_streams.observe): for each event, the object kind, the object's id
and its state, and each kind's final states; plus the helpdesk's one-event objects (organizations, people). There is no
hand-written materialization file for aws-sim on main (examples/aws-sim has no ergostat.yaml; its example declares only
the ticket router's own materialization), so the simulators' truth is the fairest key there is.

The dev key: an event belongs to materialization P when its item is P/<id> (or, for a type P's `on:` names, with a plain
item, P/<item>); its state is P's `on:` state for its type.

For each true materialization: the inferred materialization sharing most of its events; recall and precision of events; whether
the key is the same (each true object's events in one inferred item, and each inferred item one true object's: 90%
both ways); the states (names of the state signal against the true states) and finished states; the fields (dev only).
And the inferred materializations matching nothing.
"""

import argparse
import importlib.util
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import flat
import infer

HERE = Path(__file__).resolve().parent


def aws_truth(path):
    spec = importlib.util.spec_from_file_location("check_streams", HERE.parents[1] / "examples/aws-sim/check_streams.py")
    cs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cs)
    truth = []                          # per row: (kind, key, state) or None
    with open(path) as fh:
        for raw in fh:
            e = json.loads(raw)
            typ, d = e["type"], e["data"]
            got = None
            try:
                if typ in cs.WORLD:
                    if typ == "aws.metricstream" or typ in ("k8s.metrics", "lb.metrics", "app.metrics", "load.minute",
                                                            "helpdesk.views"):
                        got = None      # readings: a series' points, no object's lifecycle in the key
                    else:
                        f, ids = cs.world({"_event": typ, **d})
                        got = f
                else:
                    f, ids = cs.observe(d)
                    got = f
                    if got is None:
                        for kind, oid, _ in ids:
                            if kind in ("helpdesk organization", "helpdesk person", "ec2 instance", "ecs task"):
                                got = ({"ec2 instance": "ec2", "ecs task": "ecs"}.get(kind, kind), oid, "created")
                                break
            except (KeyError, TypeError, IndexError):
                got = None
            truth.append(got)
    end = {k: {s.lower() for s in v} for k, v in cs.END.items()}
    end["rds"] = {"deleted"}
    return truth, end


def dev_truth(path, tpath):
    kinds = json.loads(Path(tpath).read_text())
    by_type = {}
    for name, k in kinds.items():
        for typ in k["on"]:
            if name != "ergostat.run":     # a run's id is not on its events (only as the started event's id)
                by_type.setdefault(typ, name)
    truth = []
    with open(path) as fh:
        for raw in fh:
            e = json.loads(raw)
            it, typ = e.get("item"), e.get("type")
            got = None
            if isinstance(it, str) and "/" in it and it.split("/")[0] in kinds:
                k = it.split("/")[0]
                got = (k, it, kinds[k]["on"].get(typ, typ.rsplit(".", 1)[-1]))
            elif typ in by_type and it:
                k = by_type[typ]
                got = (k, f"{k}/{it}", kinds[k]["on"][typ])
            truth.append(got)
    end = {name: {s.lower() for s in k["finished"]} for name, k in kinds.items()}
    fields = {name: set(k["show"]) | set(k["fold"]) for name, k in kinds.items()}
    return truth, end, fields


def state_names(p):
    """The inferred materialization's state names: the state field's values, or each event class's name for itself."""
    st = p["states"] if p["state_field"] else p["class_states"]
    names = set(st["first"]) | set(st["last"]) | {x for k in st["dfg"] for x in k.split(" -> ")}
    fin = set(st["finished"])

    def name(x):
        if p["state_field"]:
            return x.lower()
        if "[" in x:
            return x.rsplit("=", 1)[-1].rstrip("]").lower()
        return x.rsplit("/", 1)[-1].rsplit(".", 1)[-1].lower()
    return {name(x) for x in names}, {name(x) for x in fin}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set", choices=["aws", "dev"])
    ap.add_argument("events")
    ap.add_argument("truth", nargs="?")
    ap.add_argument("--no-item", action="store_true")
    a = ap.parse_args()
    t0 = time.perf_counter()
    times, rows = flat.read(a.events, a.no_item)
    res = infer.infer(times, rows)
    took = time.perf_counter() - t0
    if a.set == "aws":
        truth, end = aws_truth(a.events)
        tfields = {}
    else:
        truth, end, tfields = dev_truth(a.events, a.truth)

    row_proj = defaultdict(list)          # row -> [(materialization, item)]
    for n, p in enumerate(res["materializations"]):
        for it, ix in p["_item_rows"].items():
            for i in ix:
                row_proj[i].append((n, it))
    psize = {n: sum(len(ix) for ix in p["_item_rows"].values()) for n, p in enumerate(res["materializations"])}
    reading = {c for p in res["materializations"] for c, v in p["classes"].items() if v["reading"]}
    plife = {n: sum(1 for ix in p["_item_rows"].values() for i in ix if infer.cls_of_row[i] not in reading)
             for n, p in enumerate(res["materializations"])}

    def istate(p, i):
        """The inferred state an event moves its item to: the state field's value, or its event class's name."""
        if p["state_field"]:
            v = rows[i].get(p["state_field"])
            return None if v is None else str(v).lower()
        c = infer.cls_of_row[i]
        return None if c in reading else infer.COARSE.get(c, c)

    tk = defaultdict(list)
    for i, t in enumerate(truth):
        if t:
            tk[t[0]].append(i)
    print(f"{a.set}{' without item' if a.no_item else ''}: {len(rows)} events, {len(res['materializations'])} inferred "
          f"materializations, {len(tk)} true ones; inferred in {took:.1f}s\n")
    print(f"{'true materialization':24} {'events':>6} {'objs':>5}  {'match':>5} {'recall':>6} {'prec':>5} {'key':>14} "
          f"{'states p/c':>10}  finished: true / inferred (as true states)")
    used = Counter()
    summary = Counter()
    for k, ix in sorted(tk.items(), key=lambda kv: -len(kv[1])):
        objs = {truth[i][1] for i in ix}
        hits = Counter(n for i in ix for n, _ in row_proj.get(i, []))
        if not hits:
            print(f"{k:28} {len(ix):6} {len(objs):5}  {'-':>5}   (no inferred materialization holds its events)")
            summary["missed"] += 1
            continue
        best = max(hits, key=lambda n: 2 * hits[n] / (len(ix) + plife[n]))
        used[best] += hits[best]
        p = res["materializations"][best]
        recall = hits[best] / len(ix)
        if plife[best]:            # precision over its lifecycle events (a reading class is a series beside them)
            prec = sum(1 for i in ix for n, _ in row_proj.get(i, []) if n == best
                       and infer.cls_of_row[i] not in reading) / plife[best]
        else:
            prec = hits[best] / psize[best]
        # key: each true object in one inferred item, each inferred item one true object
        t2i, i2t = defaultdict(set), defaultdict(set)
        for i in ix:
            for n, it in row_proj.get(i, []):
                if n == best:
                    t2i[truth[i][1]].add(it)
                    i2t[it].add(truth[i][1])
        complete = sum(1 for v in t2i.values() if len(v) == 1) / max(1, len(t2i))
        pure = sum(1 for v in i2t.values() if len(v) == 1) / max(1, len(i2t))
        key_ok = complete >= 0.9 and pure >= 0.9
        # states: does the inferred state signal tell the true states apart? purity: each inferred state is mostly one
        # true state; completeness: each true state is mostly one inferred state (names need not match)
        pairs = [(istate(p, i), str(truth[i][2]).lower()) for i in ix if truth[i][2] is not None
                 and any(n == best for n, _ in row_proj.get(i, []))]
        pairs = [(x, y) for x, y in pairs if x is not None]
        by_i, by_t = defaultdict(Counter), defaultdict(Counter)
        for x, y in pairs:
            by_i[x][y] += 1
            by_t[y][x] += 1
        spure = sum(c.most_common(1)[0][1] for c in by_i.values()) / max(1, len(pairs))
        scomp = sum(c.most_common(1)[0][1] for c in by_t.values()) / max(1, len(pairs))
        as_true = {x: c.most_common(1)[0][0] for x, c in by_i.items()}
        _, ifin = state_names(p)
        st = p["states"] if p["state_field"] else p["class_states"]
        ifin_raw = set(st["finished"])
        ifin_t = {as_true.get(x.lower() if p["state_field"] else infer.COARSE.get(x, x), "?") for x in ifin_raw}
        tfin = end.get(k, set())
        fin_ok = bool(tfin & ifin_t) if tfin else None
        jac = spure if scomp >= 0.5 else 0.0
        print(f"{k:24} {len(ix):6} {len(objs):5}  #{best:<4} {recall:6.2f} {prec:5.2f} "
              f"{'same' if key_ok else 'no':>4} {complete:.2f}/{pure:.2f} {spure:5.2f}/{scomp:.2f}  "
              f"{sorted(tfin)} / {sorted(ifin_t)[:5]}")
        if tfields.get(k):
            got = {x.replace("data.", "") for x in p["attributes"] + p["changing"]}
            want = tfields[k]
            print(f"{'':28} fields: {len(want & got)}/{len(want)} of {sorted(want)[:8]}")
        summary["key same"] += key_ok
        summary["events recall>=0.9"] += recall >= 0.9
        summary["states told apart (p,c>=0.8)"] += spure >= 0.8 and scomp >= 0.8
        summary["finished found"] += bool(fin_ok)
        summary["has finished"] += bool(tfin)
    print(f"\nof {len(tk)} true materializations: " + ", ".join(f"{k} {v}" for k, v in summary.items()))
    unmatched = []
    for n, p in enumerate(res["materializations"]):
        own = Counter(truth[i][0] for ix in p["_item_rows"].values() for i in ix
                      if truth[i] and infer.cls_of_row[i] not in reading)
        share = (own.most_common(1)[0][1] if own else 0) / max(1, plife[n])
        if share < 0.5:
            unmatched.append((n, p, share))
    print(f"\ninferred materializations matching no true one (under half their events in one): {len(unmatched)}")
    for n, p, share in unmatched:
        keys = sorted({"+".join(v["key"]) for v in p["classes"].values()})
        cl = sorted(p["classes"], key=lambda c: -p["classes"][c]["rows"])[:2]
        rd = plife[n] == 0
        print(f"  #{n} {p['items']} items {psize[n]} events ({'readings only' if rd else f'{plife[n]} lifecycle'}) "
              f"key {keys[:2]}  {cl}")


if __name__ == "__main__":
    main()
