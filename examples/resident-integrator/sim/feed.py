#!/usr/bin/env python3
"""The factory's synthetic stream (a program block, every few seconds): requests from requesters, branches pushed,
suites run. It prints, as event lines, what of ``sim/scenario.json`` has fallen due since the scenario began (its
start kept in ``sim/state/feed.json``), each once. A change pushed is built on main as it is then (``base``)."""

import json
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = HERE / "state" / "feed.json"
REPO = HERE / "state" / "repo.json"


def main() -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    try:
        st = json.loads(STATE.read_text())
    except (OSError, ValueError):
        st = {"began": time.time(), "said": 0}
    steps = json.loads((HERE / "scenario.json").read_text())
    try:
        main_now = json.loads(REPO.read_text())["main"]
    except (OSError, ValueError, KeyError):
        main_now = 0
    now = time.time() - st["began"]
    for s in steps[st["said"]:]:
        if s["at"] > now:
            break
        data = dict(s.get("data") or {})
        if s["type"] in ("change.ready", "change.failed") and "base" not in data:
            data["base"] = main_now
        print(json.dumps({"event": s["type"], "item": s["item"], "data": data}), flush=True)
        st["said"] += 1
    STATE.write_text(json.dumps(st))


if __name__ == "__main__":
    main()
