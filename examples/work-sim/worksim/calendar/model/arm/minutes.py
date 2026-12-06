#!/usr/bin/env python3
"""Minutes (a program, no AI): when a meeting's minutes arrive, cut them at each discussed comment's heading and read
the room's conclusion: "close with no action" (or "no action") means no change to the documents; anything else is an
action item, a change owed. Records `comment.decided` per comment discussed: outcome only, never the minutes' text."""

import re

from common import given, inbox_text, items, say

NO_ACTION = re.compile(r"clos\w* (it )?(with )?no action|no action|close as no|close with no change|"
                       r"close, no action|tl;dr: close no action", re.I)
EDITORIAL = re.compile(r"editorial", re.I)

ev = given().get("event") or {}
ref = (ev.get("data") or {}).get("ref") or ev.get("item") or ""
text = inbox_text(ref)
parts = re.split(r"^#+\s*\[?\\?#(\d{3,5})[^\n]*$", text, flags=re.M)
seen = {}
for k in range(1, len(parts) - 1, 2):
    n, body = parts[k], parts[k + 1]
    seen.setdefault(n, "")
    seen[n] += body  # a comment discussed twice (after lunch) is read as one discussion
received = {c['id'] for c in items('comment')}
for n, body in seen.items():
    if f'comment/{n}' not in received:
        continue  # discussed, but never received here: not ours to decide
    no = bool(NO_ACTION.search(body))
    outcome = "no-change" if no and not EDITORIAL.search(body) else "changed"
    say("comment.decided", f"comment/{n}", {"outcome": outcome, "by": ev.get("item"), "editorial": bool(EDITORIAL.search(body))})
