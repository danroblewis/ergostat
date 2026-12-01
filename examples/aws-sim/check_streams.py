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

The world's streams (world.py's load, k8s_stream.py, lb_stream.py, deploy_stream.py, paging_stream.py) are checked
too: a pod's name and uid, a node's, a Kubernetes Event's name, an access log line's trace id, a CI run, an alert's
fingerprint, a page and an incident each made once and never given to a second object; and no object goes on after
its lifecycle ended (a pod or node after DELETED, a target after unused, a run after success, failed or rolled_back,
a rollout after Complete or Aborted, an alert or a page after resolved, an incident after closed). A lifecycle cut by
the window's start (a pod already running when the watch began) is not a fault. Their duplicates (a paging webhook
delivered twice) are known by the id each carries: a watch event's resourceVersion, a webhook's event id.
"""

import json
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

FINAL = {"terminated", "deleted", "failed", "STOPPED", "closed", "unused", "success", "rolled_back", "Complete",
         "Aborted", "resolved"}
NOT_MADE = {"rds dbiResourceId", "helpdesk ticket's organization",     # an identity's other name, not its creation
            "k8s pod name", "k8s node name", "k8s object name", "lb target", "ebs volume's instance"}
WORLD = {"load.minute", "app.metrics", "k8s.watch", "k8s.metrics", "lb.target", "lb.metrics", "lb.access", "ci.run",
         "cd.rollout", "alerts.webhook", "paging.webhook", "incident.update", "aws.metricstream", "helpdesk.views"}
END = {"k8s pod": {"deleted"}, "k8s node": {"deleted"}, "lb target": {"unused"},
       "ci run": {"success", "failed", "rolled_back"}, "rollout": {"Complete", "Aborted"}, "alert": {"resolved"},
       "page": {"resolved"}, "incident": {"closed"}, "ec2": {"terminated"}, "ebs": {"deleted"},
       "ecs": {"STOPPED"}}


def stamp():
    for raw in sys.stdin:
        sys.stdout.write(f"{time.time():.3f}\t{raw}")
        sys.stdout.flush()


def seconds(s):
    return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()


def read(paths):
    for p in paths:
        with open(p) as fh:
            for raw in fh:
                recv = None
                if "\t" in raw[:20]:
                    head, raw = raw.split("\t", 1)
                    recv = float(head)
                if raw.strip() and not raw.startswith("{"):     # a metric sample (--metrics): name{labels} value ms
                    m = SAMPLE.fullmatch(raw.strip())
                    if m is None:
                        raise SystemExit(f"not a sample: {raw[:200]!r}")
                    t = datetime.fromtimestamp(int(m[4]) // 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    yield recv, {"_event": "sample", "_id": raw.strip(), "time": t, "name": m[1], "labels": m[2] or ""}
                elif raw.strip():
                    line = json.loads(raw)
                    if line.get("event") in WORLD:
                        d = line["data"]
                        if line["event"] == "aws.metricstream":       # (its time is the minute it is of)
                            d = {**d, "time": datetime.fromtimestamp(d["timestamp"] // 1000, timezone.utc)
                                 .strftime("%Y-%m-%dT%H:%M:%SZ")}
                        yield recv, {"_event": line["event"], "_id": world_id(line["event"], d), **d}
                    else:
                        yield recv, line["data"]


def world_id(ev, d):
    """The id a world stream's line carries, by which a second delivery of it is known."""
    if ev == "k8s.watch":
        return f"k8s:{d['object']['metadata']['resourceVersion']}"
    if ev == "lb.access":
        return d["trace_id"]
    if ev == "paging.webhook":
        return d["event"]["id"]
    if ev == "lb.target":
        return f"{ev}:{d['targetGroup']}:{d['target']['id']}:{d['state']}:{d['time']}"
    if ev == "lb.metrics":
        return f"{ev}:{d['targetGroup']}:{d['time']}"
    if ev == "ci.run":
        return f"{ev}:{d['run']}:{d['status']}:{d['stage']}:{d['stageStatus']}"
    if ev == "cd.rollout":
        return f"{ev}:{d['run']}:{d['phase']}"
    if ev == "alerts.webhook":
        return f"{ev}:{d['alerts'][0]['fingerprint']}:{d['status']}"
    if ev == "incident.update":
        return f"{ev}:{d['id']}:{d['action']}:{d['time']}"
    if ev == "aws.metricstream":            # a series' minute: a second record of it is a second delivery
        return f"{ev}:{d['namespace']}:{d['metric_name']}:{json.dumps(d['dimensions'], sort_keys=True)}:{d['time']}"
    if ev == "app.metrics":
        return f"{ev}:{d['job']}:{d['time']}"
    if ev == "k8s.metrics":
        return f"{ev}:{d['object']['metadata']['name']}:{d['time']}"
    if ev == "helpdesk.views":
        return d["id"]
    return f"{ev}:{d.get('service')}:{d['time']}"


SAMPLE = re.compile(r"([a-zA-Z_:][a-zA-Z0-9_:]*)(\{.*\})? (\S+) (\d+)")
LB_SERIES = ["RequestCount", "HTTPCode_Target_2XX_Count", "HTTPCode_Target_4XX_Count", "HTTPCode_Target_5XX_Count",
             "HTTPCode_ELB_5XX_Count", "HealthyHostCount", "UnHealthyHostCount"]


def series(e):
    """The metric series a line holds a point of, each (its stream's event, name, labels): what a metrics store would
    keep of it."""
    ev = e.get("_event")
    if ev == "sample":
        return [(ev, e["name"], e["labels"])]
    if ev == "aws.metricstream":
        return [(ev, e["metric_name"], json.dumps(e["dimensions"], sort_keys=True))]
    if ev == "app.metrics":
        return [(ev, s["name"], json.dumps(s["labels"], sort_keys=True)) for s in e["samples"]]
    if ev == "k8s.metrics":
        return [(ev, f"container_{k}", e["object"]["metadata"]["name"]) for k in ("cpu", "memory")]
    if ev == "lb.metrics":
        return ([(ev, k, e["targetGroup"]) for k in LB_SERIES] +
                [(ev, f"TargetResponseTime_{q}", e["targetGroup"]) for q in e["TargetResponseTime"]])
    if ev == "helpdesk.views":
        return [(ev, "view_count", v["title"]) for v in e["views"]]
    return []


def world(e):
    """(feed, object key, state) and identities, for a line of the world's streams."""
    ev = e["_event"]
    if ev == "k8s.watch":
        o, typ = e["object"], e["type"]
        md, kind = o["metadata"], o["kind"]
        if kind == "Event":
            return None, [("k8s event", md["name"], md["uid"])] if typ == "ADDED" else []
        if kind == "Pod":
            ids = [("k8s pod name", md["name"], md["uid"])]
            if typ == "ADDED":
                ids.append(("k8s pod", md["uid"], md["name"]))
            st = o["status"]
            ready = any(c["type"] == "Ready" and c["status"] == "True" for c in st.get("conditions", []))
            state = ("deleted" if typ == "DELETED" else "Terminating" if md.get("deletionTimestamp") else
                     "Ready" if st["phase"] == "Running" and ready else st["phase"])
            return ("k8s pod", md["uid"], state), ids
        if kind == "Node":
            ids = [("k8s node name", md["name"], md["uid"])]
            if typ == "ADDED":
                ids.append(("k8s node", md["uid"], md["name"]))
            cond = {"True": "Ready", "False": "NotReady", "Unknown": "Unknown"}[o["status"]["conditions"][0]["status"]]
            return ("k8s node", md["uid"], "deleted" if typ == "DELETED" else cond), ids
        return None, [("k8s object name", f"{kind}/{md['name']}", md["uid"])]
    if ev == "lb.target":
        return ("lb target", e["target"]["id"], e["state"]), [("lb target", e["target"]["id"], e["targetGroup"])]
    if ev == "lb.access":
        return None, [("lb trace", e["trace_id"], e["target_group_arn"])]
    if ev == "ci.run":
        state = ({"build": "building", "test": "testing", "deploy": "deploying"}.get(e["stage"])
                 if e["status"] == "running" else e["status"])
        return ("ci run", e["run"], state), ([("ci run", e["run"], e["pipeline"])] if e["status"] == "queued" else [])
    if ev == "cd.rollout":
        return ("rollout", f"{e['service']}#{e['run']}", e["phase"]), []
    if ev == "alerts.webhook":
        a = e["alerts"][0]
        return ("alert", a["fingerprint"], e["status"]), ([("alert", a["fingerprint"], a["labels"]["alertname"])]
                                                          if e["status"] == "firing" else [])
    if ev == "paging.webhook":
        x = e["event"]["data"]
        return ("page", x["id"], x["status"]), ([("page", x["id"], x["number"])]
                                                if e["event"]["event_type"] == "incident.triggered" else [])
    if ev == "incident.update":
        return ("incident", e["id"], e["status"]), ([("incident", e["id"], e["title"])]
                                                    if e["action"] == "opened" else [])
    return None, []


def observe(e):
    """(feed, object key, state) said by one event, or None; and identities it names: [(kind, id, owner)]."""
    if "_event" in e:
        return world(e)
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
        ids = [("ebs volume's instance", vol, e["resources"][1].rsplit("/", 1)[1])] if len(e["resources"]) > 1 else []
        return ("ebs", vol, state), ids                    # (a volume attached to one instance, never a second)
    if dt == "ECS Task State Change":
        return ("ecs", d["taskArn"], d["lastStatus"]), []
    if dt == "RDS DB Instance Event":
        state = {"RDS-EVENT-0087": "stopped", "RDS-EVENT-0003": "deleted", "RDS-EVENT-0012": None,
                 "RDS-EVENT-0001": "backing-up"}.get(d["EventID"], "available")
        return (("rds", d["SourceIdentifier"], state) if state else None), []
    if dt == "CloudWatch Alarm State Change":
        return ("cloudwatch alarm", d["alarmName"], d["state"]["value"]), []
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
    points = Counter()                  # each metric series' points
    nodes, launched = set(), set()      # the instances the cluster's nodes are, and those launched
    for recv, e in read(paths):
        key = e.get("_id") or e["id"]
        if recv is not None and seconds(e["time"]) > recv:
            late += 1
            faults.append(f"stamped {e['time']}, printed at {recv:.0f}: {key}")
        if key in seen:
            dups += 1
            if seen[key] != e:
                faults.append(f"id {key} delivered twice with different content")
            continue
        seen[key] = e
        n += 1
        tickets.see(e)
        obs, ids = observe(e)
        for kind, x, owner in ids:
            owners[(kind, x)].add(owner)
            if kind not in NOT_MADE:
                made[(kind, x)] += 1
        if obs and obs[2]:
            states[obs[:2]].append((e["time"], n, obs[2]))
        for s in series(e):
            points[s] += 1
        if e.get("_event") == "k8s.watch" and e["object"]["kind"] == "Node":
            nodes.add(e["object"]["spec"]["providerID"].rsplit("/", 1)[1])
        if e.get("detail", {}).get("eventName") == "RunInstances":
            launched.update(i["instanceId"] for i in e["detail"]["responseElements"]["instancesSet"]["items"])
    if nodes:                           # one world: every instance launched is a node of the cluster
        faults += [f"ec2 instance {i} launched, and no Kubernetes node is it" for i in sorted(launched - nodes)]
    for (kind, x), who in owners.items():
        if len(who) > 1:
            faults.append(f"{kind} {x} belongs to {len(who)}: {sorted(who)}")
    for (kind, x), c in made.items():
        if c > 1:
            faults.append(f"{kind} {x} created {c} times")
    faults += tickets.check()
    done = defaultdict(Counter)
    for (feed, key), seq in states.items():
        seq.sort()
        ends = [i for i, x in enumerate(seq) if x[2] in END.get(feed, ())]
        if ends and any(x[2] not in END[feed] for x in seq[ends[0]:]):
            faults.append(f"{feed} {key}: {seq[ends[0]][2]} at {seq[ends[0]][0]}, then "
                          f"{[x[2] for x in seq[ends[0]:] if x[2] not in END[feed]][0]}")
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
    if points:
        by = Counter(s[0] for s in points)
        print(f"  metrics: {len(points)} series, {sum(points.values())} points (" +
              ", ".join(f"{k} {v}" for k, v in sorted(by.items())) + " series)")
    for f in faults[:20]:
        print("FAULT", f)
    print(f"{len(faults)} faults")
    return 1 if faults else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["stamp"]:
        stamp()
    else:
        sys.exit(main(sys.argv[1:]))
