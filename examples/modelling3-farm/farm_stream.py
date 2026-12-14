#!/usr/bin/env python3
"""A render farm, simulated live, second by second (the dynamics bench's `farm` case, research/materialization-inference/
bench/dyngen.py, on a faster clock so that modelling3 has decisions to learn from within the hour).

The system (the truth modelling3 should find; README.md says it in words, truth.json as data):
- jobs are **submitted** at random (about 4 a minute, swelling and falling over a 40-minute cycle: a disturbance
  nothing here controls), and wait in the backlog;
- a **dispatcher** decides every minute: it admits up to 20 less the jobs rendering, oldest first, and records each
  decision (`dispatch.decision`, with its limit and how many it admitted); each admitted job starts a second or two later;
- a job **renders** for about 6 minutes (exponential), then is rendered (most) or fails (one in fifty);
- a job waiting more than about 15 minutes may be cancelled by its submitter;
- a decoy: the electricity price, every 2 minutes, a cycle that causes nothing.

So: stocks backlog (submitted) and rendering (started); flows submit (in, a disturbance), admit (the dispatcher's
valve), render and fail (out, to clouds), cancel (out); one loop: the dispatcher senses rendering and fills it to 20
(sign -1: it admits more the fewer are rendering), a lag of about half a minute.

Each line is an event as a collector prints it: {"event": TYPE, "data": {...}}, at the real time it happens.

    python3 farm_stream.py [--seed N] [--speed X]
    python3 farm_stream.py --record MINUTES [--seed N] > farm.jsonl     # a recording, at once: ergostat run --replay
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time

LIMIT = 20
EVERY = 60.0            # the dispatcher's period (s)
RENDER = 360.0          # mean render time (s)
CYCLE = 2400.0          # the arrivals' cycle (s)


def farm(seed: int, run: str):
    """The farm's events, forever: (simulated seconds from its start, event, data), in order. ``run`` is in each job's
    id: a stream restarted (the daemon is, when it is stopped) makes new jobs, never a finished job's id again."""
    rng = random.Random(seed)
    n = 0
    backlog: list[tuple[str, float]] = []          # (job, submitted at)
    rendering: dict[str, float] = {}               # job -> ends at
    t = 0.0
    next_decision, next_price = 5.0, 0.0
    while True:
        rate = 4.0 / 60.0 * (1 + 0.6 * math.cos(2 * math.pi * t / CYCLE))   # submissions a second (at the peak first)
        if rng.random() < rate:
            n += 1
            j = f"job-{seed}-{run}-{n:06d}"
            backlog.append((j, t))
            yield t, "job.submitted", {"job": j, "user": f"artist{rng.randint(1, 9)}", "frames": rng.randint(10, 400)}
        for j, end in list(rendering.items()):
            if end <= t:
                del rendering[j]
                yield t, "job.failed" if rng.random() < 0.02 else "job.rendered", {"job": j}
        for j, at in list(backlog):
            if t - at > 900 and rng.random() < 1 / 300:
                backlog.remove((j, at))
                yield t, "job.cancelled", {"job": j}
        if t >= next_decision:
            admit = max(0, min(len(backlog), LIMIT - len(rendering)))
            yield t, "dispatch.decision", {"limit": LIMIT, "rendering": len(rendering), "admitted": admit}
            for k in range(admit):
                j, _ = backlog.pop(0)
                rendering[j] = t + 1 + k * 0.05 + rng.expovariate(1 / RENDER)
                yield t, "job.started", {"job": j, "slot": f"s{len(rendering):02d}"}
            next_decision += EVERY
        if t >= next_price:
            yield t, "electricity.price", {"value": round(0.2 + 0.08 * math.sin(2 * math.pi * t / 3000) + rng.gauss(0, 0.01), 4)}
            next_price += 120.0
        t += 1.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--speed", type=float, default=1.0, help="simulated seconds a real second (1: real time)")
    ap.add_argument("--record", type=float, metavar="MINUTES", help="print a recording of this many simulated minutes "
                                                                    "at once, each line with its time (at) and source, "
                                                                    "for ergostat run --replay; no waiting")
    ap.add_argument("--start", type=float, default=1_790_000_000.0, metavar="EPOCH",
                    help="with --record: the epoch the farm starts at (default 2026-09-21 14:13:20 UTC)")
    ap.add_argument("--source", default="farm-feed", help="with --record: the source each event is from (the daemon)")
    a = ap.parse_args()
    if a.record is not None:
        for t, event, data in farm(a.seed, format(int(a.start) % 46656, "x")):
            if t >= a.record * 60:
                return 0
            print(json.dumps({"at": a.start + t, "event": event, "source": a.source, "data": data}))
    start = time.time()
    last = 0.0
    for t, event, data in farm(a.seed, format(int(start) % 46656, "x")):
        if t > last:                                # (a second's events said, then the wait for the next)
            time.sleep(max(0.0, start + t / a.speed - time.time()))
            last = t
        print(json.dumps({"event": event, "data": data}), flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, BrokenPipeError):
        pass
