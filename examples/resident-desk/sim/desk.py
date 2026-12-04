#!/usr/bin/env python3
"""The valves and the tracker (the plant) behind the desk and the lead: ``desk.py VERB ID [TEXT ...]``.

Each verb records what it did as an event (``ergostat event --add``), so the item moves, and prints what happened:

- ``start TICKET``: ``ticket.started``;
- ``resolve TICKET RESULT``: ``ticket.resolved`` with its ``result``;
- ``block TICKET WHY``: ``ticket.blocked`` (the customer stand-in replies 20 s later);
- ``reply TICKET TEXT``: ``ticket.messaged`` to its customer (the ticket does not move);
- ``open-ticket MILESTONE TOPIC TITLE``: a new ticket for the milestone, ``origin: lead`` (``ticket.opened``);
- ``close-milestone MILESTONE SUMMARY``: the tracker closes it (``milestone.closed``, ``members: "2 of 2 resolved"``)
  only when every ticket of it is resolved; otherwise it refuses (exit 1, saying which are not), and it stays open;
- ``note-milestone MILESTONE TEXT``: ``milestone.noted``.

Its world (which tickets each milestone has, the next ticket's number) is ``sim/state/desk.json``."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = HERE / "state" / "desk.json"
TOPICS = ("login", "billing", "docs")


def ergostat() -> list[str]:
    try:
        import ergostat as _  # noqa: F401
        return [sys.executable, "-m", "ergostat"]
    except ImportError:
        found = shutil.which("ergostat")
        if not found:
            sys.exit("desk.py: ergostat is not on PATH (run under uv run, or install it)")
        return [found]


def record(type_: str, item: str, data: dict) -> None:
    subprocess.run([*ergostat(), "-C", str(ROOT), "event", "--add", type_, "--item", item, "--data", json.dumps(data)],
                   check=True, stdout=subprocess.DEVNULL)


def item(id_: str) -> dict:
    got = subprocess.run([*ergostat(), "-C", str(ROOT), "item", id_, "--json"], capture_output=True, text=True)
    try:
        d = json.loads(got.stdout)
    except ValueError:
        return {}
    return {**(d.get("fields") or {}), "state": d.get("state")}


def load() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        scenario = json.loads((HERE / "scenario.json").read_text())
        top = max([int(s["item"].split("/")[1]) for s in scenario if s["item"].startswith("ticket/")] or [0])
        return {"next": top + 1, "milestones": {}}


def save(world: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(world, indent=1))


def main() -> int:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    verb, id_, rest = sys.argv[1], sys.argv[2], sys.argv[3:]
    text = " ".join(rest).strip()
    if verb in ("start", "resolve", "block", "reply"):
        if not id_.startswith("ticket/"):
            print(f"not done: {id_} is not a ticket (ticket/N)")
            return 1
        t = item(id_)
        if not t.get("state"):
            print(f"not done: no ticket {id_}")
            return 1
        if verb == "start":
            record("ticket.started", id_, {})
            print(f"{id_} is being worked on")
        elif verb == "resolve":
            if not text:
                sys.exit("desk.py resolve: what was wrong and what you did")
            record("ticket.resolved", id_, {"result": text})
            print(f"resolved {id_}: {text}")
        elif verb == "block":
            record("ticket.blocked", id_, {"why": text})
            print(f"{id_} blocked on its customer: {text}")
        else:
            record("ticket.messaged", id_, {"text": text, "to": t.get("customer") or "the customer"})
            print(f"told {t.get('customer') or 'the customer'} about {id_}: {text}")
        return 0
    world = load()
    if not id_.startswith("milestone/"):
        print(f"not done: {id_} is not a milestone (milestone/N)")
        return 1
    if verb == "open-ticket":
        topic, title = (rest[0] if rest else ""), " ".join(rest[1:]).strip()
        if topic not in TOPICS or not title:
            print(f"not opened: a topic ({', '.join(TOPICS)}) and a title")
            return 1
        tid = f"ticket/{world['next']}"
        world["next"] += 1
        world["milestones"].setdefault(id_, []).append(tid)
        save(world)
        record("ticket.opened", tid, {"topic": topic, "title": title, "origin": "lead", "milestone": id_})
        print(f"opened {tid} ({topic}) for {id_}: {title}")
        return 0
    if verb == "close-milestone":
        tickets = world["milestones"].get(id_) or []
        states = {t: item(t).get("state") for t in tickets}
        open_ = [f"{t} is {s}" for t, s in states.items() if s != "resolved"]
        if not tickets or open_:
            print(f"not closed: {id_} " + ("has no tickets" if not tickets else "still has " + "; ".join(open_))
                  + ". The tracker closes a milestone only when every ticket of it is resolved.")
            return 1
        record("milestone.closed", id_, {"summary": text, "members": f"{len(tickets)} of {len(tickets)} resolved"})
        print(f"closed {id_}: {len(tickets)} of {len(tickets)} tickets resolved")
        return 0
    if verb == "note-milestone":
        record("milestone.noted", id_, {"note": text})
        print(f"noted on {id_}: {text}")
        return 0
    sys.exit(f"desk.py: no verb {verb}")


if __name__ == "__main__":
    sys.exit(main())
