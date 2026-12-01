#!/usr/bin/env python3
"""The free stand-in for the router's AI (`route-ticket` in ergostat.example.yaml): what it decides with no AI, so a
copy of the example with AI off still routes each new ticket, and its role still has runs for modelling's role drafter
(`ladder: draft`) to draft a cheaper replacement from. Run in the AI's place with `ERGOSTAT_AI="python3
route_ticket.py"` (README.md, *The ladder's example*): ergostat gives it what it gives the AI (the prompt, then the
run's input as the last line, JSON) and records the lines it prints, as it would the AI's. Its arguments (ergostat adds
`--model haiku`) are ignored.

It decides as a first-line triager would from the ticket's category: billing to billing; a bug, an outage or "is it
slow?" to engineering; a how-to, an access problem or a feature request to support. Standard library only."""

import json
import sys

TEAM = {"billing": "billing", "bug": "engineering", "outage": "engineering", "slow": "engineering",
        "howto": "support", "access": "support", "feature": "support"}


def route(ticket: dict) -> str:
    cat = str(ticket.get("category") or "")
    if cat in TEAM:
        return TEAM[cat]
    words = str(ticket.get("subject") or "").lower()
    if any(w in words for w in ("invoice", "charge", "refund", "billing", "price")):
        return "billing"
    if any(w in words for w in ("error", "502", "500", "timeout", "timing out", "down", "slow", "crash")):
        return "engineering"
    return "support"


def main() -> None:
    lines = [x for x in sys.stdin.read().strip().splitlines() if x.strip()]
    ctx = json.loads(lines[-1]) if lines else {}
    ev = ctx.get("event") or {}
    ticket = ((ev.get("data") or {}).get("ticket")) or {}
    if not ticket.get("id"):
        print("no ticket in the event: nothing routed", file=sys.stderr)
        return
    team = route(ticket)
    print(json.dumps({"decision": team, "why": f"its category is {ticket.get('category') or 'not given'}"}))
    print(json.dumps({"event": "ticket.routed", "item": f"ticket/{ticket['id']}", "data": {"queue": team}}))
    print(json.dumps({"out": "flow.tickets-routed", "moved": 1}))


if __name__ == "__main__":
    main()
