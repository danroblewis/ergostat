#!/usr/bin/env python3
"""The shop's batch jobs (world.py): ECS Fargate tasks the company's schedules start, as EventBridge delivers them.

What it simulates: two jobs that read the orders database (the same one the api and checkout use, rds_stream.py),
each a task definition run on the "batch" cluster by an EventBridge Scheduler schedule: orders-export, one task every
hour at :05 (3 to 8 minutes), and reports-nightly, three tasks (one a shard) at 02:00 UTC (25 to 60 minutes each).
While a task runs it holds two of the database's connections and adds its queries to the database's load (the
nightly reports raise its CPU and latency a little, at the quietest hour). About 3% fail in PENDING (the image cannot
be pulled) and go straight to STOPPED.

Why these: the shop's services run on Kubernetes (k8s_stream.py), so ECS is what the company runs beside them, its
scheduled batch work; and work that loads the one database at night is how a batch job relates to the rest of the
world.

Shapes (from memory of AWS's, close but not checked against it):
- "ECS Task State Change" (source aws.ecs): detail {clusterArn, taskArn, taskDefinitionArn, group: "family:JOB",
  launchType, lastStatus, desiredStatus, cpu, memory, createdAt, startedAt?, stoppingAt?, stoppedAt?, stopCode?,
  stoppedReason?, startedBy, version, containers: [{containerArn, name, lastStatus, taskArn, exitCode?}]};
  resources [taskArn];
- "AWS API Call via CloudTrail" (source aws.ecs): RunTask (responseElements.tasks[*].taskArn), by the scheduler's
  role.

Task lifecycle: PROVISIONING -> PENDING -> ACTIVATING -> RUNNING -> DEACTIVATING -> STOPPING -> DEPROVISIONING ->
STOPPED; a failed one PENDING -> DEPROVISIONING -> STOPPED. Every task id is unique. Modes, time, the shared world and
--scenario: world.py.
"""

from sim_common import ACCOUNTS, REGIONS, assumed_role, cloudtrail, deliveries, eventbridge, iso_ms
from world import JOBS, TASK_FLOW, View, hexid, main

ACCOUNT, REGION = ACCOUNTS[0], REGIONS[0]
CLUSTER = "batch"


class ECS(View):
    name = "ecs"
    backfill = "1h"

    def send(self, out, rng, e, at):
        for lag in deliveries(rng, e):
            out.append([at + lag, at, {"event": "aws.eventbridge", "data": e}])

    def arns(self, tk):
        arn = f"arn:aws:ecs:{REGION}:{ACCOUNT}:task/{CLUSTER}/{tk['id']}"
        return arn, f"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/{tk['job']}:{tk['revision']}"

    def task_event(self, w, out, rng, t, tk):
        arn, tdef = self.arns(tk)
        status = tk["state"]
        at = TASK_FLOW.index(status)
        cstatus = "PENDING" if at < 3 else "RUNNING" if at < 7 else "STOPPED"
        if tk["failed"]:
            cstatus = "STOPPED" if at >= 6 else "PENDING"
        j = JOBS[tk["job"]]
        detail = {"clusterArn": f"arn:aws:ecs:{REGION}:{ACCOUNT}:cluster/{CLUSTER}", "taskArn": arn,
                  "taskDefinitionArn": tdef, "group": f"family:{tk['job']}", "launchType": "FARGATE",
                  "lastStatus": status, "desiredStatus": "STOPPED" if at >= 4 else "RUNNING",
                  "cpu": j["cpu"], "memory": j["memory"], "createdAt": iso_ms(w.real(tk["created"])),
                  "availabilityZone": f"{REGION}{tk['zone']}", "startedBy": f"scheduler/{tk['job']}",
                  "version": tk["version"],
                  "containers": [{"containerArn": f"arn:aws:ecs:{REGION}:{ACCOUNT}:container/{CLUSTER}/{tk['id']}/"
                                                  f"{hexid('c', tk['id'], n=8)}-{tk['job']}",
                                  "name": tk["job"], "lastStatus": cstatus, "taskArn": arn}]}
        if tk["started"] is not None:
            detail["startedAt"] = iso_ms(w.real(tk["started"]))
        if tk["stopping"] is not None:
            detail.update(stoppingAt=iso_ms(w.real(tk["stopping"])), stopCode=tk["code"],
                          stoppedReason=tk["reason"])
        if status == "STOPPED":
            detail["stoppedAt"] = iso_ms(w.real(t))
            detail["containers"][0]["exitCode"] = tk["exit"]
        at_ = w.real(t)
        self.send(out, rng, eventbridge(rng, "ECS Task State Change", at_, ACCOUNT, REGION, detail, [arn], "aws.ecs"),
                  at_)

    def render(self, w, m, haps, rng, out):
        for x in haps:
            if x["k"] != "task":
                continue
            t, tk = x["t"], x["task"]
            if x["e"] == "run":
                arn, _ = self.arns(tk)
                at = w.real(t)
                who = assumed_role(ACCOUNT, "shop-batch-scheduler", f"schedule-{tk['job']}",
                                   "scheduler.amazonaws.com")
                self.send(out, rng, cloudtrail(rng, at, ACCOUNT, REGION, "ecs", "RunTask", {
                    "cluster": CLUSTER, "taskDefinition": f"{tk['job']}:{tk['revision']}", "count": 1,
                    "launchType": "FARGATE", "startedBy": f"scheduler/{tk['job']}", "group": f"family:{tk['job']}",
                    "overrides": {"containerOverrides": [{"name": tk["job"], "environment": [
                        {"name": "SHARD", "value": str(tk["shard"])}]}]}},
                    {"tasks": [{"taskArn": arn, "lastStatus": "PROVISIONING", "desiredStatus": "RUNNING"}],
                     "failures": []}, identity=who), at)
            else:
                self.task_event(w, out, rng, t, tk)


if __name__ == "__main__":
    main(ECS, __doc__)
