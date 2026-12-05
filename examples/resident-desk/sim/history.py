"""Eight weeks of the desk's turns before today, played into this project's measurements (and the record of what was
noticed then), so `ergostat cost` and the pages have a history to compare with: docs/proposals/cost-feedback.md.

Never a real model and nothing spent: each turn is one cost of its topic's line, written as the desk's wrapper writes a
turn's (``costs/spend.record``: its tokens, priced at sonnet's prices). Login turns cost about $0.04 for the first four
weeks; from four weeks ago they cost about 2.5 times as much (their sessions' context grew from about 20k tokens to
60k, and they write twice as much), while billing and docs stay as they were. The day's check is run as the engine
would have run it four weeks ago (the lines' references learned then); `ergostat cost --check` then says the rest.

    uv run --project /path/to/ergostat python sim/history.py      # in the example's folder, ERGOSTAT_HOME set
"""

from __future__ import annotations

import random
import sys
import time
from pathlib import Path

DAY = 86400.0
TOPICS = {"login": 6, "billing": 4, "docs": 2}       # turns a day
WEEKS, RISE_WEEKS = 8, 4


def turn(rng, topic: str, risen: bool) -> dict:
    ctx = rng.uniform(15_000, 25_000) * (3.0 if risen else 1.0)
    out = rng.uniform(2_500, 4_500) * (2.0 if risen else 1.0)
    if topic == "docs":
        out *= 0.6
    return {"input": 40, "output": int(out), "cache_read": int(ctx * 0.9), "cache_write": int(ctx * 0.1)}


def play(p, now: float | None = None, seed: int = 4) -> None:
    from ergostat.costs import spend
    now = time.time() if now is None else now
    rng = random.Random(seed)
    start = now - WEEKS * 7 * DAY
    for d in range(WEEKS * 7):
        for topic, n in TOPICS.items():
            risen = topic == "login" and d >= (WEEKS - RISE_WEEKS) * 7
            for k in range(n):
                at = start + d * DAY + 9 * 3600 + k * 1800 + rng.uniform(0, 600)
                toks = turn(rng, topic, risen)
                from ergostat.costs import prices
                spend.record(p, "desk", topic, "claude-sonnet-5-5", prices.estimate("sonnet", toks), toks, 1,
                             f"session/desk-{topic}-week{d // 7}", None, at)
    spend.check(p, p.model.spec, now=start + 4 * 7 * DAY + 3600, force=True)   # (the day's check, four weeks ago)


def main() -> int:
    from ergostat import model as mdl
    from ergostat.store import Project
    p = Project(mdl.load(Path.cwd()))
    play(p)
    print(f"{WEEKS} weeks of the desk's turns written ({sum(TOPICS.values()) * WEEKS * 7} turns); "
          "now: uv run --project /path/to/ergostat ergostat cost --check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
