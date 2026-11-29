#!/usr/bin/env python3
"""A simulated AWS RDS DB instance event stream, as EventBridge delivers it.

What it simulates: DB instances in two accounts and two regions, kept near --size live ones. Each is created, then
modified (a new instance class), rebooted, stopped and started again, and in the end deleted.

Shapes (from memory of AWS's, close but not checked against it):
- "RDS DB Instance Event" (source aws.rds): detail {EventCategories, SourceType: DB_INSTANCE, SourceArn, Date,
  Message, SourceIdentifier, EventID: RDS-EVENT-NNNN}; resources [the DB's ARN]. The DB's status is not a field:
  EventID and Message say what happened. As in AWS, these name the DB by its identifier only.
- "AWS API Call via CloudTrail" (source aws.rds): CreateDBInstance, ModifyDBInstance, RebootDBInstance,
  StopDBInstance, StartDBInstance, DeleteDBInstance; requestParameters.dBInstanceIdentifier, and responseElements the
  DBInstance as AWS returns it (dBInstanceIdentifier, dBInstanceArn, dbiResourceId, dBInstanceStatus, ...).

Lifecycle: creating -> available -> (modifying -> available | rebooting -> available |
stopping -> stopped -> starting -> available)* -> deleting -> deleted.

Every DB has an identifier never used before by this feed (in any account or region) and a dbiResourceId
("db-" and 26 base32 characters) of its own.
--expected: each DB's truth keyed account/region/identifier. Modes, time and delivery: sim_common.py.
"""

from sim_common import ACCOUNTS, HOUR, REGIONS, Sim, iso, iso_ms, main

CLASSES = ["db.t3.micro", "db.t3.medium", "db.r6g.large", "db.m6g.xlarge"]
ENGINES = {"postgres": "16.4", "mysql": "8.0.39"}
USERS = ["ana", "ben", "dba-bot"]
APPS = ["orders", "billing", "users", "search", "audit", "reports", "events", "catalog"]
ENVS = ["prod", "staging", "dev"]

EVENTS = {   # what happened -> (EventID, category, message)
    "created": ("RDS-EVENT-0005", "creation", "DB instance created"),
    "modifying": ("RDS-EVENT-0012", "configuration change", "Applying modification to database instance class"),
    "modified": ("RDS-EVENT-0014", "configuration change", "Finished applying modification to DB instance class"),
    "rebooted": ("RDS-EVENT-0006", "availability", "DB instance restarted"),
    "stopped": ("RDS-EVENT-0087", "notification", "DB instance stopped"),
    "started": ("RDS-EVENT-0088", "notification", "DB instance started"),
    "deleted": ("RDS-EVENT-0003", "deletion", "DB instance deleted"),
}


class RDS(Sim):
    source = "aws.rds"
    name = "rds"
    size = 12

    def arn(self, r):
        return f"arn:aws:rds:{r['region']}:{r['account']}:db:{r['identifier']}"

    def rds_event(self, rng, out, t, r, what):
        eid, cat, msg = EVENTS[what]
        detail = {"EventCategories": [cat], "SourceType": "DB_INSTANCE", "SourceArn": self.arn(r),
                  "Date": iso_ms(self.real(t)), "Message": msg, "SourceIdentifier": r["identifier"], "EventID": eid}
        out.append(self.envelope(rng, "RDS DB Instance Event", t, r["account"], r["region"], detail, [self.arn(r)]))

    def instance(self, r, status):
        """responseElements: the DBInstance, as AWS returns it."""
        return {"dBInstanceIdentifier": r["identifier"], "dBInstanceArn": self.arn(r),
                "dbiResourceId": r["resource_id"], "dBInstanceClass": r["class"], "engine": r["engine"],
                "engineVersion": ENGINES[r["engine"]], "dBInstanceStatus": status, "masterUsername": "admin",
                "allocatedStorage": r["storage"], "multiAZ": r["multi_az"], "storageType": "gp3",
                "instanceCreateTime": r["created_at"] if status != "creating" else None,
                "availabilityZone": r["zone"], "publiclyAccessible": False}

    def api(self, rng, out, t, r, name, request, status):
        self.call(rng, out, t, r["account"], r["region"], "rds", name, r["created_by"],
                  {"dBInstanceIdentifier": r["identifier"], **request}, self.instance(r, status), source="aws.rds")
        r["status"] = status

    def name_for(self, rng):
        """A new identifier, never one this feed gave out before: APP-ENV-N, N counting up per APP-ENV."""
        app, env = rng.choice(APPS), rng.choice(ENVS)
        n = self.extra.setdefault("names", {})
        while True:
            n[f"{app}-{env}"] = n.get(f"{app}-{env}", 0) + 1
            name = f"{app}-{env}-{n[f'{app}-{env}']}"
            if name not in self.used:
                self.used.add(name)
                return name

    def launch(self, rng, out, t):
        a, g = rng.choice(ACCOUNTS), rng.choice(REGIONS)
        engine = rng.choice(sorted(ENGINES))
        r = {"account": a, "region": g, "identifier": self.name_for(rng),
             "resource_id": self.uid(lambda: f"db-{self.base32(rng, 26)}"), "class": rng.choice(CLASSES),
             "engine": engine, "storage": rng.choice([20, 100, 500]), "multi_az": rng.random() < 0.5,
             "zone": f"{g}{rng.choice('abc')}", "created_by": rng.choice(USERS), "created_at": None, "status": None,
             "step": "created", "next": t + rng.uniform(300, 900)}
        self.api(rng, out, t, r, "CreateDBInstance",
                 {"dBInstanceClass": r["class"], "engine": engine, "allocatedStorage": r["storage"],
                  "multiAZ": r["multi_az"], "masterUsername": "admin"},
                 "creating")
        self.res[f"{a}/{g}/{r['identifier']}"] = r

    def step(self, rng, out, r):
        t, s = r["next"], r["step"]
        if s in ("created", "modified", "rebooted", "started"):
            if s == "created":
                r["created_at"] = iso(self.real(t))
            self.rds_event(rng, out, t, r, s)
            r["status"], r["step"], r["next"] = "available", "decide", t + rng.expovariate(1 / (12 * HOUR))
        elif s == "decide":
            x = rng.random()
            if x < 0.3:
                new = rng.choice([c for c in CLASSES if c != r["class"]])
                self.api(rng, out, t, r, "ModifyDBInstance", {"dBInstanceClass": new, "applyImmediately": True},
                         "modifying")
                r["class"] = new
                r["step"], r["next"] = "modifying", t + rng.uniform(5, 30)
            elif x < 0.55:
                self.api(rng, out, t, r, "RebootDBInstance", {}, "rebooting")
                r["step"], r["next"] = "rebooted", t + rng.uniform(30, 180)
            elif x < 0.7:
                self.api(rng, out, t, r, "StopDBInstance", {}, "stopping")
                r["step"], r["next"] = "stopped", t + rng.uniform(60, 300)
            else:
                self.api(rng, out, t, r, "DeleteDBInstance",
                         {"skipFinalSnapshot": rng.random() < 0.5, "deleteAutomatedBackups": True}, "deleting")
                r["step"], r["next"] = "deleted", t + rng.uniform(120, 600)
        elif s == "modifying":
            self.rds_event(rng, out, t, r, "modifying")
            r["step"], r["next"] = "modified", t + rng.uniform(300, 1200)
        elif s == "stopped":
            self.rds_event(rng, out, t, r, "stopped")
            r["status"], r["step"], r["next"] = "stopped", "start", t + rng.uniform(1, 8) * HOUR
        elif s == "start":
            self.api(rng, out, t, r, "StartDBInstance", {}, "starting")
            r["step"], r["next"] = "started", t + rng.uniform(180, 600)
        elif s == "deleted":
            self.rds_event(rng, out, t, r, "deleted")
            r["status"], r["step"], r["next"] = "deleted", None, None

    def truth(self):
        keep = ("account", "region", "identifier", "resource_id", "class", "engine", "created_by", "status")
        return {k: {f: v[f] for f in keep} for k, v in sorted(self.res.items())}


if __name__ == "__main__":
    main(RDS, __doc__)
