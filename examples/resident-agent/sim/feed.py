#!/usr/bin/env python3
"""The customers' tickets and the owner's milestone (a program block, every few seconds): it prints, as event lines,
what of ``sim/scenario.json`` has fallen due since the scenario began (its start kept in ``sim/state/feed.json``),
each once."""

import json
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = HERE / "state" / "feed.json"


def main() -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    try:
        st = json.loads(STATE.read_text())
    except (OSError, ValueError):
        st = {"began": time.time(), "said": 0}
    steps = json.loads((HERE / "scenario.json").read_text())
    now = time.time() - st["began"]
    for s in steps[st["said"]:]:
        if s["at"] > now:
            break
        print(json.dumps({"event": s["type"], "item": s["item"], "data": s.get("data") or {}}), flush=True)
        st["said"] += 1
    STATE.write_text(json.dumps(st))


if __name__ == "__main__":
    main()
