#!/usr/bin/env python3
"""A small shop for the companion to look at (no AI): ``world.py place`` (the customers: a disturbance, 0 to 2 new
orders a run, by a fixed pattern) and ``world.py pack`` (the packer's valve: the oldest order placed, packed). Each
prints its events as lines (``{"event", "item", "data"}``); what is placed and not yet packed is ``sim/state/world.json``."""

import json
import sys
from pathlib import Path

STATE = Path(__file__).resolve().parent / "state" / "world.json"
PATTERN = [1, 0, 2, 1, 0, 1, 2, 0, 1, 1, 0, 2]          # orders placed a run, in turn: arrivals in bursts
SIZES = ["small", "large", "small", "medium"]


def main(verb: str) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    try:
        st = json.loads(STATE.read_text())
    except (OSError, ValueError):
        st = {"next": 1, "runs": 0, "waiting": []}
    if verb == "place":
        for _ in range(PATTERN[st["runs"] % len(PATTERN)]):
            n = st["next"]
            st["next"] += 1
            st["waiting"].append(n)
            print(json.dumps({"event": "order.placed", "item": f"order/{n}", "data": {"size": SIZES[n % len(SIZES)]}}))
        st["runs"] += 1
    elif verb == "pack" and st["waiting"]:
        n = st["waiting"].pop(0)
        print(json.dumps({"event": "order.packed", "item": f"order/{n}", "data": {}}))
    STATE.write_text(json.dumps(st))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
