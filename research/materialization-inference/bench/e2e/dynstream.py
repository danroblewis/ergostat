#!/usr/bin/env python3
"""A dynamics bench case (``dyngen.py``) streamed live, as a collector prints it: each of the case's events at its own
moment on a clock ``--speed`` times faster than the case's, from ``--start`` (epoch seconds; every daemon of one run
is given the same, so the sources keep their order). Standard library only.

Each line is ``{"event": TYPE, "data": {...}}`` (a type ergostat keeps for its own, dyngen's ``agent.called``, with its
source in front: ``staff.agent.called``, ``truth.live_type``). A run's daemons are one per source of the case (``queue``,
``staff``...), named so, so the record keeps the sources the case has (``--source``). Restarted, it skips what is
past (the same events are never printed twice). After the case's last event it waits, so the daemon is not
restarted.

    python3 dynstream.py CASE --source NAME [--seed N] [--events N] [--speed X] [--start EPOCH]
    python3 dynstream.py CASE --recording [--seed N] [--events N] [--start EPOCH]    # every source, at once, as a
                                                                                  # recording (ergostat run --replay)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

BENCH = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BENCH))

import dyngen  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from truth import live_type  # noqa: E402

DYN_EVENTS = 5000


def records(case: str, seed: int, events: int) -> list[tuple]:
    """The case's events, ``(t, source, type, data, of)`` in time order (``t`` seconds from its start)."""
    recs, _key, _dyn = dyngen.make(case, seed, events)
    return recs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("case", choices=list(dyngen.CASES))
    ap.add_argument("--source", action="append", default=[])
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--events", type=int, default=DYN_EVENTS)
    ap.add_argument("--speed", type=float, default=60.0)
    ap.add_argument("--start", type=float, default=None)
    ap.add_argument("--recording", action="store_true")
    a = ap.parse_args(argv)
    recs = records(a.case, a.seed, a.events)
    start = a.start if a.start is not None else time.time()
    if a.recording:
        for t, src, typ, data, _of in recs:
            print(json.dumps({"at": round(start + t, 3), "event": live_type(src, typ), "source": src, "data": data}))
        return 0
    mine = [r for r in recs if not a.source or r[1] in a.source]
    late = time.time() - 1.0
    for t, src, typ, data, _of in mine:
        at = start + t / a.speed
        if at < late:
            continue                                  # (restarted: already printed before)
        time.sleep(max(0.0, at - time.time()))
        print(json.dumps({"event": live_type(src, typ), "data": data}), flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, BrokenPipeError):
        pass
