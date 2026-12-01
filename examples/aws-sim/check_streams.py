#!/usr/bin/env python3
"""Checks what the four simulators printed: that no two objects share an identity, that no event is stamped later
than it was printed, and how many times each state of each lifecycle was completed.

  python3 check_streams.py FILE...          each FILE the lines of one or more feeds (batch's events.jsonl, or what
                                            stamp wrote); exits 1 on an identity or time fault
  CMD | python3 check_streams.py stamp      copies CMD's lines, each prefixed with the wall time it arrived and a
                                            tab, so the time check has the moment each was printed

A state's completions: the objects that entered it and later left it, in event time; for a final state (terminated,
deleted, failed, STOPPED, closed), the objects that reached it. Duplicates (the same AWS id) are counted once.

The helpdesk's lines (helpdesk_stream.py) are checked too: each ticket, organization and person created once, a
ticket in one organization; every ticket event after its ticket's creation and none of a ticket never created; every
ticket with its SLA due time; a closed ticket solved first; a ticket linked to one incident at most. Its tally: the
tickets, how many linked to an incident, escalated, reopened, breached their SLA and rated.
"""

import json
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

FINAL = {"terminated", "deleted", "failed", "STOPPED", "closed"}
NOT_MADE = {"rds dbiResourceId", "helpdesk ticket's organization"}     # an identity's other name, not its creation


def stamp():
    for raw in sys.stdin:
        sys.stdout.write(f"{time.time():.3f}\t{raw}")
        sys.stdout.flush()


def seconds(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def read(paths):
    for p in paths:
        with open(p) as fh:
            for raw in fh:
                recv = None
                if "\t" in raw[:20]:
                    head, raw = raw.split("\t", 1)
                    recv = float(head)
                if raw.strip():
                    yield recv, json.loads(raw)["data"]


def observe(e):
    """(feed, object key, state) said by one event, or None; and identities it names: [(kind, id, owner)]."""
    if "detail-type" not in e:
        return helpdesk(e)
    d, dt, src = e["detail"], e["detail-type"], e["source"]
    acct = e["account"]
    if dt == "AWS API Call via CloudTrail":
        name, req, resp = d["eventName"], d.get("requestParameters") or {}, d.get("responseElements") or {}
        if name == "RunInstances":
            return None, [("ec2 instance", i["instanceId"], acct) for i in resp["instancesSet"]["items"]]
        if name == "CreateVolume":
            return ("ebs", resp["volumeId"], "creating"), [("ebs volume", resp["volumeId"], acct)]
        if name == "AttachVolume":
            return ("ebs", req["volumeId"], "attaching"), []
        if name == "DetachVolume":
            return ("ebs", req["volumeId"], "detaching"), []
        if name == "DeleteVolume":
            return ("ebs", req["volumeId"], "deleting"), []
        if name == "RunTask":
            return None, [("ecs task", t["taskArn"], acct) for t in resp["tasks"]]
        if src == "aws.rds":
            ids = [("rds dbiResourceId", resp["dbiResourceId"], resp["dBInstanceIdentifier"])]
            if name == "CreateDBInstance":
                ids.append(("rds identifier", resp["dBInstanceIdentifier"], resp["dbiResourceId"]))
            return ("rds", resp["dBInstanceIdentifier"], resp["dBInstanceStatus"]), ids
        return None, []
    if dt == "EC2 Instance State-change Notification":
        return ("ec2", d["instance-id"], d["state"]), []
    if dt == "EBS Volume Notification":
        vol = e["resources"][0].rsplit("/", 1)[1]
        state = {"attached": "in-use", "detached": "available"}.get(d["result"], d["result"])
        return ("ebs", vol, state), []
    if dt == "ECS Task State Change":
        return ("ecs", d["taskArn"], d["lastStatus"]), []
    if dt == "RDS DB Instance Event":
        state = {"RDS-EVENT-0087": "stopped", "RDS-EVENT-0003": "deleted", "RDS-EVENT-0012": None}.get(
            d["EventID"], "available")
        return (("rds", d["SourceIdentifier"], state) if state else None), []
    return None, []


def helpdesk(e):
    """The helpdesk's webhooks: a ticket's status from its snapshot; its identities."""
    kind = e.get("type", "")
    if kind == "organization.created":
        return None, [("helpdesk organization", e["organization"]["id"], e["organization"]["name"])]
    if kind == "user.created":
        return None, [("helpdesk person", e["user"]["id"], e["user"]["organization_id"])]
    if "ticket" in e:
        tk = e["ticket"]
        ids = [("helpdesk ticket's organization", tk["id"], tk["organization_id"])]
        if kind == "ticket.created":
            ids.append(("helpdesk ticket", tk["id"], tk["organization_id"]))
        return ("helpdesk", tk["id"], tk["status"]), ids
    return None, []


class Tickets:
    """The helpdesk's own checks, and its tally."""

    def __init__(self):
        self.created, self.events, self.faults = {}, defaultdict(list), []
        self.tally = Counter()

    def see(self, e):
        if "ticket" not in e:
            return
        tk, kind = e["ticket"], e["type"]
        self.events[tk["id"]].append((e["time"], kind, tk["status"], tk.get("incident"), e))
        if kind == "ticket.created":
            self.created[tk["id"]] = e["time"]
            if not (tk.get("sla") or {}).get("first_reply_due"):
                self.faults.append(f"ticket {tk['id']} created with no SLA due time")

    def check(self):
        for tid, evs in self.events.items():
            evs.sort(key=lambda x: x[0])
            if tid not in self.created:
                self.faults.append(f"ticket {tid}: {len(evs)} events, never created")
                continue
            if evs[0][0] < self.created[tid]:
                self.faults.append(f"ticket {tid}: an event at {evs[0][0]}, before it was created")
            statuses = [x[2] for x in evs]
            if "closed" in statuses and "solved" not in statuses[:statuses.index("closed")]:
                self.faults.append(f"ticket {tid} closed without being solved")
            incs = {x[3] for x in evs if x[3]}
            if len(incs) > 1:
                self.faults.append(f"ticket {tid} linked to {sorted(incs)}")
            kinds = Counter(x[1] for x in evs)
            self.tally["tickets"] += 1
            self.tally["linked to an incident"] += bool(incs)
            self.tally["escalated"] += any("escalated" in x[4]["ticket"]["tags"] for x in evs)
            self.tally["reopened"] += any(x[4]["ticket"]["reopens"] for x in evs)
            self.tally["breached an SLA"] += bool(kinds["ticket.sla_breached"])
            self.tally["rated"] += bool(kinds["ticket.satisfaction_rated"])
            self.tally["comments"] += kinds["ticket.comment_added"]
        return self.faults


def main(paths):
    seen, faults, dups, late = {}, [], 0, 0
    owners = defaultdict(set)           # (kind, id) -> its owners (an account; for RDS the other identity)
    made = Counter()                    # (kind, id) -> how many times it was created
    states = defaultdict(list)          # (feed, key) -> [(time, n, state)]
    n = 0
    tickets = Tickets()
    for recv, e in read(paths):
        if recv is not None and seconds(e["time"]) > recv:
            late += 1
            faults.append(f"stamped {e['time']}, printed at {recv:.0f}: {e['id']}")
        if e["id"] in seen:
            dups += 1
            if seen[e["id"]] != e:
                faults.append(f"id {e['id']} delivered twice with different content")
            continue
        seen[e["id"]] = e
        n += 1
        tickets.see(e)
        obs, ids = observe(e)
        for kind, x, owner in ids:
            owners[(kind, x)].add(owner)
            if kind not in NOT_MADE:
                made[(kind, x)] += 1
        if obs and obs[2]:
            states[obs[:2]].append((e["time"], n, obs[2]))
    for (kind, x), who in owners.items():
        if len(who) > 1:
            faults.append(f"{kind} {x} belongs to {len(who)}: {sorted(who)}")
    for (kind, x), c in made.items():
        if c > 1:
            faults.append(f"{kind} {x} created {c} times")
    faults += tickets.check()
    done = defaultdict(Counter)
    for (feed, _), seq in states.items():
        seq.sort()
        flat = [s for i, (_, _, s) in enumerate(seq) if i == 0 or s != seq[i - 1][2]]
        for i, s in enumerate(flat):
            if i + 1 < len(flat) or s in FINAL:
                done[feed][s] += 1
    print(f"{n} events ({dups} duplicates dropped), {sum(1 for r, _ in read(paths) if r is not None)} with a "
          f"print time ({late} stamped after it)")
    for feed in sorted(done):
        objs = sum(1 for k in states if k[0] == feed)
        print(f"  {feed}: {objs} objects; completions: " + ", ".join(f"{s} {c}" for s, c in done[feed].most_common()))
    if tickets.tally:
        print("  helpdesk: " + ", ".join(f"{k} {v}" for k, v in tickets.tally.items()))
    for f in faults[:20]:
        print("FAULT", f)
    print(f"{len(faults)} faults")
    return 1 if faults else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["stamp"]:
        stamp()
    else:
        sys.exit(main(sys.argv[1:]))
