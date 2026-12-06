#!/usr/bin/env python3
"""The person (a program standing in for the owner: FAKE, a capacity model, not a person). Every hour of the simulated
working week (Mon-Fri 09-17 UTC) he has 60 minutes, less the share his meetings take; he spends them on what is open,
coworkers' requests first, then the oldest comments. What a thing costs him is a knob (minutes, below), and it costs
less when a program has already done part of it (a comment triaged to its sections, a meeting's decision recorded).
His answers are the tools' answers: he accepts the triage's first section (he does not check it: a knob for later).

Knobs (environment): PERSON_MEETING_SHARE (0.25), PERSON_POLICY (requests-first | fifo), PERSON_COST_* (minutes)."""

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from common import WORLD, inbox_text, items, plant_index, say

COST = {"status": 3, "where": 8, "review": 40, "comment": 30, "comment-triaged": 15, "decided-discount": 10}
for k in list(COST):
    COST[k] = float(os.environ.get(f"PERSON_COST_{k.upper().replace('-', '_')}", COST[k]))
SHARE = float(os.environ.get("PERSON_MEETING_SHARE", "0.25"))
POLICY = os.environ.get("PERSON_POLICY", "requests-first")
STATE = Path(os.environ.get("ERGOSTAT_STATE_DIR", ".")) / "person.json"

CAL = json.loads((WORLD / "calendar.json").read_text())  # public: the calendar's start and its compression
now = datetime.fromtimestamp(CAL["t0"] + (time.time() - CAL["t0"]) * CAL["compress"], timezone.utc)
if now.weekday() >= 5 or not 9 <= now.hour < 17:
    raise SystemExit(0)
try:
    st = json.loads(STATE.read_text())
except (OSError, ValueError):
    st = {"credit": 0.0}
budget = st["credit"] + 60 * (1 - SHARE)


def f(it: dict, k: str, d=None):
    return (it.get("fields") or {}).get(k, d)


def since(it: dict) -> float:
    return float(f(it, "received_at", 0) or it.get("created") or 0)


reqs = [r for r in items("request") if r.get("state") == "received"]
coms = [c for c in items("comment") if c.get("state") in ("received", "triaged", "decided")]
queue = sorted(reqs, key=since) + sorted(coms, key=since)
if POLICY == "fifo":
    queue.sort(key=since)

bm = None
for it in queue:
    pid = it["id"]
    if pid.startswith("request/"):
        kind = f(it, "kind", "status")
        cost = COST.get(kind, 10)
        if cost > budget:
            break
        budget -= cost
        if kind == "where":
            bm = bm or plant_index()
            ans = [s for s, _ in bm.rank(inbox_text(pid), 3)]
            say("request.answered", pid, {"sections": ans})
        elif kind == "status":
            say("request.answered", pid, {"open": len(coms)})
        else:
            say("request.answered", pid, {"reviewed": True})
    else:
        triaged = f(it, "sections") or []
        cost = COST["comment-triaged"] if triaged else COST["comment"]
        if f(it, "outcome"):
            cost = max(cost - COST["decided-discount"], 2)
        if cost > budget:
            break
        budget -= cost
        if not triaged:
            bm = bm or plant_index()
            triaged = [s for s, _ in bm.rank(inbox_text(f(it, "ref") or pid), 3)]
        say("comment.dispositioned", pid, {"outcome": f(it, "outcome") or "changed", "section": triaged[0] if triaged else None,
                                           "minutes": cost})
st["credit"] = min(budget, 30.0)
STATE.write_text(json.dumps(st))
