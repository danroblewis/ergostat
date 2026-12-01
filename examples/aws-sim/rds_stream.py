#!/usr/bin/env python3
"""The shop's orders database (world.py): one RDS DB instance, orders-db, as a CloudWatch metric stream delivers its
metrics and EventBridge its events.

What it simulates: the database the api and checkout query (world.py: each api request makes 2.5 queries, each
checkout request 6) and the batch jobs read at night (ecs_stream.py). Its numbers come from the world, minute by
minute: its CPU from the queries a second it is asked (so load growth, the HPA's new pods and the nightly reports
show in it), its read and write latency from how busy it is (an M/M/1's 1 / (1 - u)), its connections from the
pools the services' pods open (each api pod 8, each checkout pod 6, so it rises when the HPA adds pods) and the
running batch tasks' (2 each), its IOPS and queue depth from its reads and writes, and its free storage falling as
orders are written. In a dependency-outage (its storage degraded) every query is 40 to 140 ms slower, ramping up over
four minutes: its read and write latency and its disk queue depth rise first; the api's and checkout's connections
are held longer, their pools fill, queries wait for a connection and give up after 2 s, and their p95 and then their
5xx rise at the load balancer (lb_stream.py), then the alerts page (paging_stream.py), then customers write in
(helpdesk_stream.py). Each night an automated backup runs from about 03:10 UTC (its read IOPS up).

Lines (shapes from memory of AWS's, close but not checked against it):
- {"event": "aws.metricstream", "data": RECORD}: a CloudWatch metric stream's record, a minute of one metric
  (namespace AWS/RDS, dimensions {DBInstanceIdentifier: orders-db}): CPUUtilization (Percent),
  DatabaseConnections (Count), ReadLatency and WriteLatency (Seconds), ReadIOPS and WriteIOPS (Count/Second),
  DiskQueueDepth (Count), FreeStorageSpace (Bytes); delivered a minute or three after the minute;
- {"event": "aws.eventbridge", "data": EVENT}, EVENT an "RDS DB Instance Event" (source aws.rds): detail
  {EventCategories, SourceType: DB_INSTANCE, SourceArn, Date, Message, SourceIdentifier, EventID}: the backups,
  RDS-EVENT-0001 (Backing up DB instance) and RDS-EVENT-0002 (Finished DB instance backup). As in AWS, an event names
  the DB by its identifier only, and its status is not a field.

Modes, time, the shared world and --scenario: world.py.
"""

from sim_common import ACCOUNTS, REGIONS, deliveries, eventbridge, iso_ms, metric
from world import DB, MIN, View, main

ACCOUNT, REGION = ACCOUNTS[0], REGIONS[0]
ARN = f"arn:aws:rds:{REGION}:{ACCOUNT}:db:{DB}"
EVENTS = {"backup-started": ("RDS-EVENT-0001", "backup", "Backing up DB instance"),
          "backup-done": ("RDS-EVENT-0002", "backup", "Finished DB instance backup")}
METRICS = [("CPUUtilization", "cpu", "Percent", 1), ("DatabaseConnections", "connections", "Count", 1),
           ("ReadLatency", "read_ms", "Seconds", 0.001), ("WriteLatency", "write_ms", "Seconds", 0.001),
           ("ReadIOPS", "read_iops", "Count/Second", 1), ("WriteIOPS", "write_iops", "Count/Second", 1),
           ("DiskQueueDepth", "queue_depth", "Count", 1), ("FreeStorageSpace", "free_bytes", "Bytes", 1)]


class RDS(View):
    name = "rds"
    backfill = "1h"

    def render(self, w, m, haps, rng, out):
        for x in haps:
            k, e, t = x["k"], x["e"], x["t"]
            if k == "db" and e in EVENTS:
                eid, cat, msg = EVENTS[e]
                at = w.real(t)
                ev = eventbridge(rng, "RDS DB Instance Event", at, ACCOUNT, REGION, {
                    "EventCategories": [cat], "SourceType": "DB_INSTANCE", "SourceArn": ARN, "Date": iso_ms(at),
                    "Message": msg, "SourceIdentifier": DB, "EventID": eid}, [ARN], "aws.rds")
                for lag in deliveries(rng, ev):
                    out.append([at + lag, at, {"event": "aws.eventbridge", "data": ev}])
            elif k == "infra":
                at0, end = w.real(x["start"]), w.real(x["start"] + MIN)
                db = x["db"]
                for name, key, unit, scale in METRICS:
                    v = db[key] * scale
                    out.append([end + rng.uniform(60, 180), at0, {"event": "aws.metricstream", "data": metric(
                        "AWS/RDS", name, {"DBInstanceIdentifier": DB}, at0,
                        round(v) if unit in ("Count", "Bytes") and name != "DiskQueueDepth" else v, unit)}])


if __name__ == "__main__":
    main(RDS, __doc__)
