"""Measures modelling2's fold on a big record: a project whose record holds about a million events (a recorded
stream, research/materialization-inference/make_aws_data.py's, repeated with fresh ids and times until it is that long),
then the first folds (the bounded backfill, from the record's end), an incremental fold of a thousand new events, the
key search over the bounded sample, the unexplained tally's first read, and the state's size. Run it in the container:

    scripts/in_container.sh uv run python scripts/modelling2_bigfold.py EVENTS.jsonl [--total 1000000]

Standard library and ergostat only; nothing runs but these steps (no engine, no metrics store)."""

from __future__ import annotations

import argparse
import json
import os
import resource
import sys
import tempfile
import time
from pathlib import Path


def cpu() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("events")
    ap.add_argument("--total", type=int, default=1_000_000)
    a = ap.parse_args()
    with open(a.events) as fh:                      # (read before the project is opened)
        base = [json.loads(line) for line in fh]
    work = Path(tempfile.mkdtemp(prefix="m2-big-"))
    os.environ["ERGOSTAT_HOME"] = str(work / "home")
    (work / "ergostat.yaml").write_text("name: big\nuses:\n  modelling:\n    use: modelling2\n    with: {accept: all}\n")
    from ergostat import model as mdl
    from ergostat.store import Project
    p = Project(mdl.load(work))
    span = base[-1]["time"] - base[0]["time"] + 60
    t0, n, rnd = time.time(), 0, 0
    while n < a.total:
        batch = []
        for e in base:
            if n >= a.total:
                break
            batch.append({"id": f"{e['id']}-{rnd}", "at": e["time"] + rnd * span, "type": e["type"],
                          "source": e["source"], "item": e.get("item"), "data": e["data"]})
            n += 1
            if len(batch) >= 20000:
                p.events.add_many(batch, new=True)
                batch = []
        if batch:
            p.events.add_many(batch, new=True)
        rnd += 1
    print(f"record: {p.events.last_seq()} events written in {time.time() - t0:.0f}s")
    from ergostat.library.run import modelling2 as m2
    from ergostat.numbers.projinfer import store as st
    k = 0
    while True:
        c0, w0 = cpu(), time.perf_counter()
        got = st.fold(p)
        k += 1
        print(f"fold {k}: {got['read']} events, {time.perf_counter() - w0:.2f}s wall, {cpu() - c0:.2f}s CPU")
        if got["read"] < st.CHUNK:
            break
    last = p.events.last_seq()
    p.events.add_many([{"id": f"new-{i}", "type": e["type"], "source": e["source"], "data": e["data"]}
                       for i, e in enumerate(base[-1000:])], new=True)
    c0, w0 = cpu(), time.perf_counter()
    got = st.fold(p)
    print(f"incremental fold: {got['read']} new events (record {last} -> {p.events.last_seq()}), "
          f"{time.perf_counter() - w0:.3f}s wall, {cpu() - c0:.3f}s CPU, {1e6 * (cpu() - c0) / max(1, got['read']):.0f} us an event")
    c0, w0 = cpu(), time.perf_counter()
    got = st.fold(p)
    print(f"a fold with nothing new: {time.perf_counter() - w0:.3f}s wall, {cpu() - c0:.3f}s CPU")
    with st.opened(p) as c:
        size = c.execute("select count(*) from sample").fetchone()[0]
        nvc = c.execute("select count(*) from vc").fetchone()[0]
    c0, w0 = cpu(), time.perf_counter()
    got = m2.search(p)
    print(f"key search over the sample ({size} events, {nvc} values indexed): {time.perf_counter() - w0:.1f}s wall, "
          f"{cpu() - c0:.1f}s CPU, {got['drafts']} drafts")
    c0, w0 = cpu(), time.perf_counter()
    m2._ux_start(p, st.BACKFILL)
    from ergostat.numbers import unexplained as ux
    read = 0
    while True:
        s = ux.update(p)
        if s["read"] - read < ux.CHUNK:
            break
        read = s["read"]
    print(f"unexplained tally's first read (backfill {st.BACKFILL}): {s['read']} events, {time.perf_counter() - w0:.1f}s "
          f"wall, {cpu() - c0:.1f}s CPU")
    db = st.path_of(p)
    print(f"state: {db.stat().st_size / 1e6:.1f} MB ({db})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
