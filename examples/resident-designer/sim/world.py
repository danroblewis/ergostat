"""The review desk's world, simulated (no AI): ``arrive`` adds an item (the disturbance), ``serve`` reviews what the
desk asks (``$ERGOSTAT_COMMAND``, items an hour), at most one item a run however much is asked (the reviewers are
few), ``read`` prints the queue. Its state is ``sim/state/world.json``: delete it to play again."""

import json
import os
import sys
from pathlib import Path

STATE = Path(__file__).resolve().parent / "state" / "world.json"
MOST = 25.0                      # the queue the world stops at (the demo's ceiling on its own growth)


def load() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {"queue": 4.0}


def save(d: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d))
    os.replace(tmp, STATE)


def main(verb: str) -> int:
    d = load()
    if verb == "read":
        print(round(d["queue"], 2))
        return 0
    if verb == "arrive":
        d["queue"] = min(MOST, d["queue"] + 1)
    elif verb == "serve":
        asked = float(os.environ.get("ERGOSTAT_COMMAND") or 0)
        d["queue"] = max(0.0, d["queue"] - min(asked / 60.0, 0.5))
    else:
        print(f"world.py: read, arrive or serve, not {verb}", file=sys.stderr)
        return 2
    save(d)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "read"))
