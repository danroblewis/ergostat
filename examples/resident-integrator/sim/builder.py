#!/usr/bin/env python3
"""The stub builder (a program block run a while after each ``change.assigned``): it pushes the change's branch and
runs its suite, which passes: ``change.ready``. A change no longer building (merged, rejected, or built by its
requester meanwhile) is left as it is."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
given = json.load(sys.stdin)
ev = given.get("event") or {}
change = ev.get("item")
if change:
    got = subprocess.run([sys.executable, "-m", "ergostat", "-C", str(ROOT), "item", change, "--json"],
                         capture_output=True, text=True)
    try:
        state = json.loads(got.stdout).get("state")
    except ValueError:
        state = None
    if state == "building":
        who = (ev.get("data") or {}).get("builder") or "builder"
        print(json.dumps({"event": "change.ready", "item": change,
                          "data": {"branch": f"{who}/{change.split('/')[-1]}", "suite": "passed"}}), flush=True)
    else:
        print(f"{change} is {state}, not building: nothing to build", file=sys.stderr)
