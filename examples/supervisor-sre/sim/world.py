"""A small, invented engineering organisation as an SRE sees it, for the streams (chat_stream.py, ticket_stream.py,
paging_stream.py). Everything here is made up and generic: four teams (payments, search, identity, storage), their
chat channels, their ticket queue (OPS-N) and their pages and incidents.

The world runs in **cycles** of ``CYCLE`` seconds of real time. In each cycle the teams take turns at four parts:

- **outage**: an alert pages the team, its channel fills with an incident thread ("checkout is returning 500s",
  "declaring an incident"), an incident is opened and a P1 ticket filed; mitigated after ``MITIGATE`` seconds and
  resolved later, the thread saying so;
- **postmortem**: the team reviews the postmortem of an earlier outage in a thread that says "outage" often (the
  false positive a rule on words alone would fire on);
- **release**: the team cuts a release (a thread about the release, a freeze, a ticket for it);
- **help**: the team asks SRE for help (a thread, a ticket assigned to SRE).

Cycle k gives the outage to team k mod 4, the postmortem to team k+1, the release to k+2, the help to k+3. Between them
every channel has quiet chatter, tickets are opened and commented on, and low-urgency pages come and go. Each stream
prints its own family of what falls due since its last tick, stamped with when it happened. The whole is seeded, so a
cycle reads the same every time.

Lines: ``{"event": TYPE, "item": ID, "data": {...}}``, one JSON object a line:

- chat: ``chat.message`` (item ``thread/CHANNEL-N``; data: channel, team, thread, user, text, reply), ``chat.reaction``
  (data: channel, team, thread, user, emoji);
- tickets: ``ticket.created``, ``ticket.assigned``, ``ticket.status``, ``ticket.commented`` (item ``ticket/OPS-N``; data:
  team, title, priority, status, assignee, text);
- pages: ``page.triggered``, ``page.acknowledged``, ``page.resolved`` (item ``page/PN``; data: team, service, title,
  urgency, by); incidents: ``incident.opened``, ``incident.mitigated``, ``incident.resolved`` (item
  ``incident/INC-N``; data: team, title, severity, commander, thread).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

TEAMS = ["payments", "search", "identity", "storage"]
SERVICE = {"payments": "checkout-api", "search": "query-api", "identity": "login-api", "storage": "blob-api"}
PEOPLE = {"payments": ["ana", "bo", "cy"], "search": ["dee", "eli", "fay"], "identity": ["gus", "hal", "ivy"],
          "storage": ["jo", "kai", "lu"]}
SRE = ["sam", "tess"]
CYCLE = 600.0              # seconds of real time a cycle lasts
MITIGATE = 240.0           # an outage's incident is mitigated this long after its page
CHATTER = ["anyone have time to review PR {n}?", "the flaky test in CI is back", "standup moved to 10:30",
           "who owns the dashboard for {svc}?", "pushed a fix for the lint failures", "lunch?",
           "docs for {svc} updated", "is staging slow for anyone else?", "merged {n}, thanks for the review"]
TICKETS = ["Upgrade the {svc} base image", "Rotate the {svc} service credentials", "Add a runbook link to {svc} alerts",
           "Clean up unused feature flags in {svc}", "Document the {svc} deploy steps"]


def story(k: int) -> list[dict]:
    """Cycle k's events, each ``{"at": seconds into the cycle, "family", "event", "item", "data"}``, in time order."""
    rng = random.Random(1000 + k)
    out: list[dict] = []
    t_out, t_pm, t_rel, t_help = (TEAMS[(k + i) % 4] for i in range(4))
    n = k * 100                                       # ids, never used twice across cycles

    def add(at, family, event, item, **data):
        out.append({"at": at, "family": family, "event": event, "item": item, "data": data})

    def thread(at, team, tid, lines, gap=8.0):
        ch = f"#{team}"
        for i, (user, text) in enumerate(lines):
            add(at + i * gap + rng.uniform(0, 3), "chat", "chat.message", tid, channel=ch, team=team, thread=tid,
                user=user, text=text, reply=i > 0)

    def react(at, team, tid, user, emoji):
        add(at, "chat", "chat.reaction", tid, channel=f"#{team}", team=team, thread=tid, user=user, emoji=emoji)

    # the outage: a page, an incident thread, an incident and a P1 ticket; mitigated, then resolved
    a, b, c = PEOPLE[t_out]
    svc = SERVICE[t_out]
    page, inc, tk = f"page/P{n + 1}", f"incident/INC-{k + 1}", f"ticket/OPS-{n + 1}"
    tid = f"thread/{t_out}-{n + 1}"
    add(60, "paging", "page.triggered", page, team=t_out, service=svc, title=f"{svc}: more than 5% of requests fail",
        urgency="high")
    add(75, "paging", "page.acknowledged", page, team=t_out, service=svc, by=a)
    thread(70, t_out, tid, [(a, f"{svc} is returning 500s for about a third of requests, looking"),
                            (b, "confirmed, customers can't complete checkout. this is an outage"),
                            (a, f"declaring an incident, INC-{k + 1}. {c} can you take comms?"),
                            (c, "on it. status page updated: degraded"),
                            (b, "errors started right after the 14:02 deploy, rolling it back")])
    react(90, t_out, tid, c, "rotating_light")
    add(100, "paging", "incident.opened", inc, team=t_out, title=f"{svc} failing requests", severity="SEV2",
        commander=a, thread=tid)
    add(105, "tickets", "ticket.created", tk, team=t_out, title=f"{svc} errors after deploy", priority="P1",
        status="open")
    add(110, "tickets", "ticket.assigned", tk, team=t_out, assignee=b, status="in-progress")
    thread(60 + MITIGATE, t_out, tid, [(b, "rollback done, error rate back under 0.1%"),
                                       (a, "mitigated. keeping the incident open while we watch it")])
    add(60 + MITIGATE + 10, "paging", "page.resolved", page, team=t_out, service=svc)
    add(60 + MITIGATE + 15, "paging", "incident.mitigated", inc, team=t_out)
    thread(60 + MITIGATE + 120, t_out, tid, [(a, f"resolving INC-{k + 1}. postmortem to follow")])
    add(60 + MITIGATE + 125, "paging", "incident.resolved", inc, team=t_out)
    add(60 + MITIGATE + 130, "tickets", "ticket.status", tk, team=t_out, status="resolved")

    # the postmortem review: says "outage" a lot, and nothing is down
    a, b, c = PEOPLE[t_pm]
    thread(120, t_pm, f"thread/{t_pm}-{n + 2}",
           [(a, f"postmortem for last week's outage is up for review: root cause was an expired certificate on {SERVICE[t_pm]}"),
            (b, "nice writeup. the outage timeline section is really clear"),
            (c, "can we add an action item so this outage can't happen again? cert expiry alerts"),
            (a, "added. we'll go through the outage postmortem at thursday's review")], gap=20)
    react(150, t_pm, f"thread/{t_pm}-{n + 2}", b, "+1")

    # the release
    a, b, c = PEOPLE[t_rel]
    rt = f"ticket/OPS-{n + 3}"
    thread(180, t_rel, f"thread/{t_rel}-{n + 3}",
           [(a, f"cutting release {k % 9 + 1}.{k % 5} of {SERVICE[t_rel]} this afternoon"),
            (b, "code freeze for the release starts at 15:00"),
            (c, "release notes are in the doc, please add yours")], gap=15)
    add(185, "tickets", "ticket.created", rt, team=t_rel, title=f"Release {k % 9 + 1}.{k % 5} of {SERVICE[t_rel]}",
        priority="P3", status="open")

    # the help request
    a, b, c = PEOPLE[t_help]
    ht = f"ticket/OPS-{n + 4}"
    thread(240, t_help, f"thread/{t_help}-{n + 4}",
           [(a, f"could SRE help us? {SERVICE[t_help]} queue latency keeps climbing and we don't know why"),
            (SRE[k % 2], "sure, I'll take a look. can you file a ticket?"),
            (a, f"filed OPS-{n + 4}")], gap=25)
    add(290, "tickets", "ticket.created", ht, team=t_help, title=f"Need SRE help: {SERVICE[t_help]} queue latency",
        priority="P2", status="open")
    add(300, "tickets", "ticket.assigned", ht, team=t_help, assignee=SRE[k % 2], status="in-progress")
    add(330, "tickets", "ticket.commented", ht, team=t_help, text="worker pool is undersized after the traffic shift")

    # chatter, ordinary tickets and low-urgency pages, everywhere
    for i in range(10):
        team = rng.choice(TEAMS)
        add(rng.uniform(0, CYCLE), "chat", "chat.message", f"thread/{team}-{n + 10 + i}", channel=f"#{team}",
            team=team, thread=f"thread/{team}-{n + 10 + i}", user=rng.choice(PEOPLE[team]),
            text=rng.choice(CHATTER).format(n=rng.randint(100, 999), svc=SERVICE[team]), reply=False)
    for i in range(3):
        team, at = rng.choice(TEAMS), rng.uniform(0, CYCLE - 120)
        t = f"ticket/OPS-{n + 20 + i}"
        add(at, "tickets", "ticket.created", t, team=team, title=rng.choice(TICKETS).format(svc=SERVICE[team]),
            priority="P4", status="open")
        add(at + rng.uniform(20, 100), "tickets", "ticket.assigned", t, team=team, assignee=rng.choice(PEOPLE[team]),
            status="in-progress")
    for i in range(2):
        team, at = rng.choice(TEAMS), rng.uniform(0, CYCLE - 120)
        p = f"page/P{n + 30 + i}"
        add(at, "paging", "page.triggered", p, team=team, service=SERVICE[team],
            title=f"{SERVICE[team]}: disk usage above 80%", urgency="low")
        add(at + rng.uniform(30, 90), "paging", "page.resolved", p, team=team, service=SERVICE[team])
    out.sort(key=lambda e: e["at"])
    return out


def due(began: float, last: float, now: float, family: str) -> list[dict]:
    """The family's events with times in (last, now], real times from ``began``."""
    got = []
    for k in range(max(0, int((last - began) // CYCLE)), int((now - began) // CYCLE) + 1):
        for e in story(k):
            t = began + k * CYCLE + e["at"]
            if e["family"] == family and last < t <= now:
                got.append((t, e))
    got.sort(key=lambda x: x[0])
    return got


def main(family: str) -> None:
    ap = argparse.ArgumentParser(description=f"the {family} stream of the invented organisation (sim/world.py)")
    ap.add_argument("--state", default=str(Path(__file__).resolve().parent / "state" / f"{family}.json"))
    ap.add_argument("--every", type=float, default=3.0, help="seconds between ticks")
    ap.add_argument("--once", action="store_true", help="one tick, then exit")
    args = ap.parse_args()
    state = Path(args.state)
    state.parent.mkdir(parents=True, exist_ok=True)
    world = state.parent / "world.json"              # the cycles' start, shared by the three streams
    try:
        began = json.loads(world.read_text())["began"]
    except (OSError, ValueError, KeyError):
        began = time.time()
        world.write_text(json.dumps({"began": began}))
    try:
        last = json.loads(state.read_text())["last"]
    except (OSError, ValueError, KeyError):
        last = began
    while True:
        now = time.time()
        for t, e in due(began, last, now, family):
            data = {"time": round(t, 3), **e["data"]}
            print(json.dumps({"event": e["event"], "item": e["item"], "data": data}), flush=True)
        last = now
        state.write_text(json.dumps({"last": last}))
        if args.once:
            return
        time.sleep(args.every)


if __name__ == "__main__":
    main(sys.argv.pop(1))
