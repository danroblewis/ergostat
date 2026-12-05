#!/usr/bin/env python3
"""Runs the project's suite when a session stops with every file it changed verified (``process.verified-stop``):
a program block, no AI. Its input is the block's (the event under ``event``); it prints ``suite.passed`` or
``suite.failed`` on ``suite/<session>``.

The suite here is a stand-in (``SUITE``, a command that passes); for your own project, give the block your suite's
command: ``run: python3 sim/suite.py -- uv run pytest -q``. Its output is not kept, only its exit and how long."""

from __future__ import annotations

import json
import subprocess
import sys
import time

SUITE = [sys.executable, "-c", "print('12 passed')"]


def main() -> int:
    cmd = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else SUITE
    try:
        given = json.load(sys.stdin)
    except ValueError:
        given = {}
    ev = given.get("event") or {}
    owner = str(ev.get("item") or "process/unknown").split("/", 1)[-1]
    t = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    print(json.dumps({"event": "suite.passed" if p.returncode == 0 else "suite.failed", "item": f"suite/{owner}",
                      "data": {"exit": p.returncode, "seconds": round(time.time() - t, 2),
                               "process": f"process/{owner}", "after": ev.get("type")}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
