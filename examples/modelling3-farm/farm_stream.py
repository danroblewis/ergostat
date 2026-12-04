#!/usr/bin/env python3
"""A render farm, simulated live, second by second (the dynamics bench's `farm` case, research/projection-inference/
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


def say(event: str, **data) -> None:
    print(json.dumps({"event": event, "data": data}), flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--speed", type=float, default=1.0, help="simulated seconds a real second (1: real time)")
    a = ap.parse_args()
    rng = random.Random(a.seed)
    n = 0
    backlog: list[tuple[str, float]] = []          # (job, submitted at)
    rendering: dict[str, float] = {}               # job -> ends at
    t = 0.0
    next_decision, next_price = 5.0, 0.0
    start = time.time()
    run = format(int(start) % 46656, "x")         # restarted (the daemon is, when it is stopped), its jobs are new ones,
    while True:                                    # never a finished job's id submitted again
        rate = 4.0 / 60.0 * (1 + 0.6 * math.cos(2 * math.pi * t / CYCLE))   # submissions a second (at the peak first)
        if rng.random() < rate:
            n += 1
            j = f"job-{a.seed}-{run}-{n:06d}"
            backlog.append((j, t))
            say("job.submitted", job=j, user=f"artist{rng.randint(1, 9)}", frames=rng.randint(10, 400))
        for j, end in list(rendering.items()):
            if end <= t:
                del rendering[j]
                say("job.failed" if rng.random() < 0.02 else "job.rendered", job=j)
        for j, at in list(backlog):
            if t - at > 900 and rng.random() < 1 / 300:
                backlog.remove((j, at))
                say("job.cancelled", job=j)
        if t >= next_decision:
            admit = max(0, min(len(backlog), LIMIT - len(rendering)))
            say("dispatch.decision", limit=LIMIT, rendering=len(rendering), admitted=admit)
            for k in range(admit):
                j, _ = backlog.pop(0)
                rendering[j] = t + 1 + k * 0.05 + rng.expovariate(1 / RENDER)
                say("job.started", job=j, slot=f"s{len(rendering):02d}")
            next_decision += EVERY
        if t >= next_price:
            say("electricity.price", value=round(0.2 + 0.08 * math.sin(2 * math.pi * t / 3000) + rng.gauss(0, 0.01), 4))
            next_price += 120.0
        t += 1.0
        time.sleep(max(0.0, start + t / a.speed - time.time()))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, BrokenPipeError):
        pass
