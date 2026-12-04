"""The review desk's world, simulated (no AI), in real time and in the model's own units, so the loop design's test is
this world: items arrive at 36 an hour (the flow ``arrivals``' declared rate: the disturbance, which no valve
controls); the reviewers serve at the rate the desk last asked (``$ERGOSTAT_COMMAND``, items an hour), as much as is
waiting. ``serve`` takes the desk's new rate and prints the items served since its last run (the flow ``served``);
``read`` prints the queue. Its state is ``sim/state/world.json``: delete it (and ``loop-designs/``) to play again."""

import json
import os
import sys
import time
from pathlib import Path

STATE = Path(__file__).resolve().parent / "state" / "world.json"
ARRIVALS = 36.0                  # items an hour (ergostat.yaml: flows.arrivals.rate)
INITIAL = 14.0                   # items waiting at the start (ergostat.yaml: stocks.queue.initial)


def load() -> dict:
    d = {"queue": INITIAL, "t": time.time(), "asked": 0.0, "served": 0.0}
    try:
        d.update(json.loads(STATE.read_text()))
    except (OSError, ValueError):
        pass
    return d


def save(d: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d))
    os.replace(tmp, STATE)


def advance(d: dict) -> None:
    """The world from its last look to now: arrivals in, the reviewers serving at the rate last asked."""
    now = time.time()
    hours = max(0.0, min(now - d["t"], 600.0)) / 3600.0
    d["queue"] += ARRIVALS * hours
    out = min(d["queue"], max(0.0, d["asked"]) * hours)
    d["queue"] -= out
    d["served"] += out
    d["t"] = now


def main(verb: str) -> int:
    d = load()
    advance(d)
    if verb == "read":
        print(round(d["queue"], 2))
    elif verb == "serve":
        # what was served since it last said, at most once a second: a run right after another (the desk asking again
        # as the queue moves) says 0, so the valve moving its stock never sets off the desk again and again
        if d["t"] - d.get("said_at", 0.0) >= 1.0:
            print(round(d["served"], 4))
            d["served"], d["said_at"] = 0.0, d["t"]
        else:
            print(0)
        d["asked"] = float(os.environ.get("ERGOSTAT_COMMAND") or 0)
    else:
        print(f"world.py: read or serve, not {verb}", file=sys.stderr)
        return 2
    save(d)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "read"))
