#!/usr/bin/env python3
"""The customer stand-in (a program block, 20 s after a ticket is blocked or resolved): it replies once to a customer's
blocked ticket (its own words for each ticket: a second question goes unanswered, as a customer gone quiet does), and
reopens ticket/3 once (the 2FA code is still rejected), so the login session that resolved it takes it up again. A
ticket the lead opened has no customer; every other resolution it leaves as it is."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "sim" / "state" / "customer.json"
REPLIES = {"ticket/1": "the error says 'this reset link has expired'; I clicked the first of two reset emails",
           "ticket/2": "invoice INV-20417, card ending 4242: 49.00 on the 3rd and 49.00 again on the 4th",
           "ticket/3": "my phone's clock was set by hand; it is now on automatic",
           "ticket/3 again": "I use the built-in authenticator; every code fails since I moved to a new phone last week"}



def ergostat() -> list[str]:
    try:
        import ergostat as _  # noqa: F401
        return [sys.executable, "-m", "ergostat"]
    except ImportError:
        found = shutil.which("ergostat")
        if not found:
            sys.exit("customer.py: ergostat is not on PATH (run under uv run, or install it)")
        return [found]


given = json.load(sys.stdin)
ev = given.get("event") or {}
tid = ev.get("item") or ""
got = subprocess.run([*ergostat(), "-C", str(ROOT), "item", tid, "--json"], capture_output=True, text=True)
try:
    t = json.loads(got.stdout)
except ValueError:
    t = {}
state, fields = t.get("state"), t.get("fields") or {}
try:
    done = json.loads(STATE.read_text())
except (OSError, ValueError):
    done = {"reopened": []}
done.setdefault("replied", [])
key = tid if tid not in done["replied"] else f"{tid} again"
if ev.get("type") == "ticket.blocked" and state == "blocked" and fields.get("origin") == "customer" \
        and key in REPLIES and key not in done["replied"]:
    done["replied"].append(key)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(done))
    print(json.dumps({"event": "ticket.replied", "item": tid, "data": {"text": REPLIES[key]}}), flush=True)
elif ev.get("type") == "ticket.resolved" and state == "resolved" and tid == "ticket/3" and tid not in done["reopened"]:
    done["reopened"].append(tid)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(done))
    print(json.dumps({"event": "ticket.reopened", "item": tid, "data": {"text": "still rejected on my phone"}}), flush=True)
else:
    print(f"{tid} is {state}: nothing from its customer", file=sys.stderr)
