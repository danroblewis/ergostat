"""Run the inference on a JSONL record and print what it found.

    python3 run.py EVENTS.jsonl [--no-item] [--limit N] [--json OUT]
"""

import argparse
import json
import sys
import time

import flat
import infer


def short(p: str) -> str:
    return p.replace("data.", "").replace("detail.", "d.").replace("object.", "o.")


def report(res, out=sys.stdout):
    w = lambda *a: print(*a, file=out)
    w(f"{len(res['classes'])} classes, {len(res['materializations'])} materializations; unkeyed classes: {len(res['unkeyed'])}")
    for c in sorted(res["unkeyed"]):
        w(f"   unkeyed: {c} ({res['classes'][c]})")
    for n, p in enumerate(res["materializations"]):
        w(f"\n#{n} {p['items']} items, {p['events']} events  key: " +
          "; ".join(sorted({'+'.join(short(k) for k in v['key']) for v in p['classes'].values()})))
        w(f"   scope (composite key prefix): {[short(x) for x in p['scope']]}")
        for c, v in sorted(p["classes"].items(), key=lambda kv: -kv[1]["rows"]):
            w(f"   {'R' if v['reading'] else 'L'} {c}: {v['rows']}/{v['of']} key={[short(k) for k in v['key']]}"
              + (f" eq={[short(k) for k in v['equivalent']][:3]}" if v['equivalent'] else "")
              + (f" mention->{len(v['mention'])}" if v['mention'] else ""))
        w(f"   attributes: {[short(x) for x in p['attributes']][:14]}")
        w(f"   changing:   {[short(x) for x in p['changing']][:14]}")
        sf = p["state_field"]
        st = p["states"] if sf else p["class_states"]
        w(f"   state from: {short(sf) if sf else 'event class'}  start={st['start']} finished={st['finished']}")
        if sf:
            cs = p["class_states"]
            w(f"   (by class: start={cs['start']} finished={cs['finished']})")
        w(f"   links: {[(short(l['field']), l['rows']) for l in p['links']]}")
        w(f"   validation: {p['validation']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("events")
    ap.add_argument("--no-item", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--json")
    a = ap.parse_args()
    t0 = time.perf_counter()
    times, rows = flat.read(a.events, a.no_item, a.limit)
    t1 = time.perf_counter()
    res = infer.infer(times, rows)
    t2 = time.perf_counter()
    report(res)
    print(f"\n{len(rows)} events: read+flatten {t1 - t0:.1f}s, infer {t2 - t1:.1f}s "
          + ", ".join(f"{k} {v:.2f}s" for k, v in res["timing"].items()))
    if a.json:
        for p in res["materializations"]:
            p.pop("_item_rows", None)
        with open(a.json, "w") as fh:
            json.dump(res, fh, indent=1, default=str)


if __name__ == "__main__":
    main()
