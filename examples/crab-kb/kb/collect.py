"""The collector: the researcher's record, read from a folder of JSON-lines files (corpus/), each event printed once.

Each line of a file is an event as ergostat records it, {"event": TYPE, "item": ID, "data": {...}}. Files are read in
name order; a file copied in later (corpus-next/, during a run) is read when it appears. Its place in each file is kept
in .state/collected.json, so a restarted collector goes on where it stopped (delete .state/ with `ergostat reset`).
With --once it reads what is there and stops.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path


def lines(folder: Path):
    for path in sorted(folder.glob("*.jsonl")):
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if line.strip():
                yield path.name, n, json.loads(line)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="corpus")
    ap.add_argument("--every", type=float, default=5.0)
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    folder = Path(args.dir)
    state = Path(".state/collected.json")
    done: dict[str, int] = json.loads(state.read_text()) if state.exists() else {}
    while True:
        changed = False
        for name, n, ev in lines(folder):
            if n <= done.get(name, 0):
                continue
            print(json.dumps(ev), flush=True)
            done[name] = n
            changed = True
        if changed:
            state.parent.mkdir(exist_ok=True)
            state.write_text(json.dumps(done))
        if args.once:
            return
        time.sleep(args.every)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
