#!/usr/bin/env python3
"""The owner's notification channel, a stand-in for a chat message to them: ``notify.py TEXT`` appends the text, with
when, to ``sim/state/notifications.jsonl`` and prints it. It is the model's action ``notify`` (a valve: the one way
anything in this model tells the owner something)."""

import json
import sys
import time
from pathlib import Path

OUT = Path(__file__).resolve().parent / "state" / "notifications.jsonl"


def main() -> int:
    text = " ".join(sys.argv[1:]).strip()
    if not text:
        print("notify.py TEXT", file=sys.stderr)
        return 2
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("a") as f:
        f.write(json.dumps({"at": time.time(), "text": text}) + "\n")
    print(f"notified the owner: {text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
