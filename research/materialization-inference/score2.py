"""Score modelling2 (ergostat's productionised inference, ergostat/numbers/projinfer) on a recorded stream, as the spike
scored itself (score.py), and time how soon each true kind appears as a candidate.

    uv run python research/materialization-inference/score2.py EVENTS.jsonl [--chunk 5000] [--fitness 0.95] [--out DIR]

The record is folded in chunks, in record order, as the fold sensor reads it (each chunk a fold; after each, the key
search when a family is due, then the candidates drafted and validated): after each chunk, the kinds of the answer key
(examples/aws-sim/check_streams.py, read only here) that some candidate holds (a candidate whose sampled events are
mostly one kind's, and which holds most of that kind's sampled events) are noted with the record time and the events of
that kind seen by then. At the end, the validated candidates are compiled into one model and every event of the record
is folded by them (each event's materialization and item), and scored as score.py scores the spike: per true kind, the
materialization holding most of its events, its event recall and precision, whether its key is the same (each true object
in one item, each item one true object, 90% both ways), and whether its states tell the true ones apart.
"""

import argparse
import json
import sys
import tempfile
import textwrap
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from score import aws_truth  # noqa: E402  (the answer key: read only to score)

from ergostat import model as mdl  # noqa: E402
from ergostat.library.run import modelling2 as m2  # noqa: E402
from ergostat.numbers.projinfer import store as st  # noqa: E402
from ergostat.store import Project  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("events")
    ap.add_argument("--chunk", type=int, default=5000)
    ap.add_argument("--fitness", type=float, default=0.95)
    ap.add_argument("--out")
    a = ap.parse_args()
    out = Path(a.out or tempfile.mkdtemp())
    out.mkdir(parents=True, exist_ok=True)
    (out / "ergostat.yaml").write_text("name: score2\n")
    p = Project(mdl.load(out), out / "state")       # (its record beside it, never in ~/.ergostat)
    db = out / "infer.db"
    if db.exists():
        db.unlink()
    evs = []
    with open(a.events) as fh:
        for n, line in enumerate(fh, 1):
            e = json.loads(line)
            e["seq"] = n
            evs.append(e)
    truth, _ = aws_truth(a.events)
    kind_of = {e["id"]: (truth[i][0] if truth[i] else None) for i, e in enumerate(evs)}
    seen = Counter()
    first = {}
    fold_s, search_s, cand_s, val_s, folds = 0.0, 0.0, 0.0, 0.0, 0
    for i in range(0, len(evs), a.chunk):
        part = evs[i:i + a.chunk]
        t0 = time.perf_counter()
        st.fold(p, events=part, path=db)
        fold_s += time.perf_counter() - t0
        folds += 1
        seen.update(kind_of[e["id"]] for e in part)
        with st.opened(p, db) as c:
            due = st.families_due(c)
        if due:
            t0 = time.perf_counter()
            m2.search(None, db)
            search_s += time.perf_counter() - t0
            t0 = time.perf_counter()
            m2.draft_candidates(p, db)
            cand_s += time.perf_counter() - t0
            t0 = time.perf_counter()
            m2.validate_all(p, a.fitness, most=1000, path=db)
            val_s += time.perf_counter() - t0
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
        held = holds(cands, kind_of)
        for k, (name, state) in held.items():
            key = (k, "candidate")
            if key not in first:
                first[key] = (part[-1]["time"], seen[k], name)
            if state == "validated" and (k, "validated") not in first:
                first[(k, "validated")] = (part[-1]["time"], seen[k], name)
    t_start = evs[0]["time"]
    print(f"{len(evs)} events in {folds} folds of {a.chunk}: fold {fold_s:.1f}s ({1e6 * fold_s / len(evs):.0f} us an "
          f"event), key search {search_s:.1f}s, candidates {cand_s:.1f}s, validation {val_s:.1f}s\n")
    kinds = Counter(k for k in kind_of.values() if k)
    print(f"{'true kind':24} {'events':>7}  first as candidate (record time, its events then)   first validated")
    for k, n in kinds.most_common():
        c = first.get((k, "candidate"))
        v = first.get((k, "validated"))
        say = lambda x: f"{(x[0] - t_start) / 60:7.0f} min, {x[1]:5} ev ({x[2]})" if x else "never"
        print(f"{k:24} {n:7}  {say(c):45} {say(v)}")
    with st.opened(p, db) as c:
        cands = st.meta(c, "candidates", {})
    score(cands, evs, truth, out)


def holds(cands: dict, kind_of: dict) -> dict:
    """True kind -> (candidate, its state) for the candidates that hold it: most of the candidate's sampled events are
    the kind's."""
    out = {}
    for x in cands.values():
        if x["state"] in ("rejected",) and not x.get("variants"):
            continue
        ks = Counter(kind_of.get(i) for i in x.get("target") or [])
        if not ks:
            continue
        k, n = ks.most_common(1)[0]
        if k and n >= 0.5 * sum(ks.values()):
            have = out.get(k)
            if have is None or (have[1] != "validated" and x["state"] == "validated"):
                out[k] = (x["name"], x["state"])
    return out


def score(cands: dict, evs: list, truth: list, out: Path) -> None:
    ok = [x for x in cands.values() if x["state"] in ("validated", "written") and x.get("yaml")]
    print(f"\n{len(cands)} candidates: " + ", ".join(f"{s} {n}" for s, n in Counter(x["state"] for x in cands.values()).items()))
    for x in sorted(cands.values(), key=lambda x: -(x.get("events") or 0)):
        print(f"   {x['state']:10} {x['name']:24} key {x.get('key')} items {x.get('items')} events {x.get('events')} "
              f"fitness {x.get('fitness')} viol {x.get('violations')}  {(x.get('why') or '')[:90]}")
    body = "name: score2\nmaterializations:\n" + "".join(
        f"  {x['name']}:\n" + textwrap.indent(x["yaml"], "    ") for x in ok)
    out.mkdir(parents=True, exist_ok=True)
    (out / "ergostat.yaml").write_text(body)
    m = mdl.load(out)
    errs = [str(e) for e in m.problems if e.level == "error"]
    if errs:
        print("the drafts together do not compile:", errs[:5])
        return
    kinds = {x["name"]: m.spec.items[x["name"]] for x in ok}
    row_proj = defaultdict(list)
    for i, e in enumerate(evs):
        for name, k in kinds.items():
            try:
                if k.reads(e):
                    for key in k.keys_of(e):
                        row_proj[i].append((name, key))
            except Exception:
                pass
    tk = defaultdict(list)
    for i, t in enumerate(truth):
        if t:
            tk[t[0]].append(i)
    size = Counter(n for v in row_proj.values() for n, _ in v)
    print(f"\n{'true kind':24} {'events':>6} {'objs':>5}  {'materialization':22} {'recall':>6} {'prec':>5} {'key':>14}")
    summary = Counter()
    for k, ix in sorted(tk.items(), key=lambda kv: -len(kv[1])):
        objs = {truth[i][1] for i in ix}
        hits = Counter(n for i in ix for n, _ in row_proj.get(i, []))
        if not hits:
            print(f"{k:24} {len(ix):6} {len(objs):5}  {'-':22}   (no written materialization holds its events)")
            continue
        best = max(hits, key=lambda n: 2 * hits[n] / (len(ix) + size[n]))
        recall, prec = hits[best] / len(ix), hits[best] / size[best]
        t2i, i2t = defaultdict(set), defaultdict(set)
        for i in ix:
            for n, it in row_proj.get(i, []):
                if n == best:
                    t2i[truth[i][1]].add(it)
                    i2t[it].add(truth[i][1])
        comp = sum(1 for v in t2i.values() if len(v) == 1) / max(1, len(t2i))
        pure = sum(1 for v in i2t.values() if len(v) == 1) / max(1, len(i2t))
        same = comp >= 0.9 and pure >= 0.9
        summary["key same"] += same
        summary["recall>=0.9"] += recall >= 0.9
        summary["held"] += 1
        print(f"{k:24} {len(ix):6} {len(objs):5}  {best:22} {recall:6.2f} {prec:5.2f} {'same' if same else 'no':>4} "
              f"{comp:.2f}/{pure:.2f}")
    print(f"\nof {len(tk)} true kinds: " + ", ".join(f"{k} {v}" for k, v in summary.items()))


if __name__ == "__main__":
    main()
