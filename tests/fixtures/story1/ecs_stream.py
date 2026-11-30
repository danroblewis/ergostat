#!/usr/bin/env python3
"""A simulated AWS ECS task event stream (Fargate), as EventBridge delivers it.

What it simulates: tasks of four services in three clusters, two accounts and two regions, kept near --size live
ones. Tasks are started by a deploy (RunTask, one or two at once; now and then a new task definition revision), run,
and stop: stopped by a person (StopTask) or because their essential container exited. A few fail in PENDING (the
image cannot be pulled) and go straight to STOPPED.

Shapes (from memory of AWS's, close but not checked against it):
- "ECS Task State Change" (source aws.ecs): detail {clusterArn, taskArn, taskDefinitionArn, group: "service:NAME",
  launchType, lastStatus, desiredStatus, cpu, memory, createdAt, startedAt?, stoppingAt?, stoppedAt?, stopCode?,
  stoppedReason?, version, containers: [{containerArn, name, lastStatus, taskArn, exitCode?}]}; resources [taskArn].
- "AWS API Call via CloudTrail" (source aws.ecs): RunTask (responseElements.tasks[*].taskArn), StopTask.

Task lifecycle: PROVISIONING -> PENDING -> ACTIVATING -> RUNNING -> DEACTIVATING -> STOPPING -> DEPROVISIONING ->
STOPPED; a failed one PENDING -> DEPROVISIONING -> STOPPED. Every task id is unique for the state file's life.
--expected: each task's truth keyed account/region/task-id (the ARN's last part). Modes, time and delivery:
sim_common.py.
"""

import uuid

from sim_common import ACCOUNTS, HOUR, REGIONS, Sim, iso_ms, main

CLUSTERS = ["prod", "staging", "batch"]
SERVICES = ["web", "api", "worker", "scheduler"]
FLOW = ["PROVISIONING", "PENDING", "ACTIVATING", "RUNNING", "DEACTIVATING", "STOPPING", "DEPROVISIONING", "STOPPED"]


class ECS(Sim):
    source = "aws.ecs"
    name = "ecs"
    size = 20

    def task_event(self, rng, out, t, r):
        a, g, arn, status = r["account"], r["region"], r["arn"], r["status"]
        at = FLOW.index(status)
        cstatus = "PENDING" if at < 3 else "RUNNING" if at < 7 else "STOPPED"
        if r["failed"]:
            cstatus = "STOPPED" if at >= 6 else "PENDING"
        detail = {"clusterArn": f"arn:aws:ecs:{g}:{a}:cluster/{r['cluster']}", "taskArn": arn,
                  "taskDefinitionArn": f"arn:aws:ecs:{g}:{a}:task-definition/{r['service']}:{r['revision']}",
                  "group": f"service:{r['service']}", "launchType": "FARGATE", "lastStatus": status,
                  "desiredStatus": "STOPPED" if at >= 4 else "RUNNING",
                  "cpu": "256", "memory": "512", "createdAt": iso_ms(self.real(r["created"])),
                  "availabilityZone": r["zone"], "version": r["version"],
                  "containers": [{"containerArn": f"arn:aws:ecs:{g}:{a}:container/{r['cluster']}/{r['id']}/{c}",
                                  "name": n, "lastStatus": cstatus, "taskArn": arn} for n, c in r["containers"]]}
        if r.get("started") is not None:
            detail["startedAt"] = iso_ms(self.real(r["started"]))
        if r.get("stopping") is not None:
            detail["stoppingAt"] = iso_ms(self.real(r["stopping"]))
            detail["stopCode"] = r["code"]
            detail["stoppedReason"] = r["reason"]
        if status == "STOPPED":
            detail["stoppedAt"] = iso_ms(self.real(t))
            for c in detail["containers"]:
                c["exitCode"] = r["exit"]
        r["version"] += 1
        out.append(self.envelope(rng, "ECS Task State Change", t, a, g, detail, [arn]))

    def launch(self, rng, out, t):
        a, g = rng.choice(ACCOUNTS), rng.choice(REGIONS)
        cluster, service = rng.choice(CLUSTERS), rng.choice(SERVICES)
        revs = self.extra.setdefault("rev", {})
        key = f"{a}/{g}/{service}"
        if key not in revs or rng.random() < 0.1:                       # a new revision deployed
            revs[key] = revs.get(key, rng.randint(1, 40)) + 1
        rev = revs[key]
        n = rng.choice([1, 1, 2])
        arns = []
        for _ in range(n):
            tid = self.uid(lambda: f"{rng.getrandbits(128):032x}")
            arn = f"arn:aws:ecs:{g}:{a}:task/{cluster}/{tid}"
            arns.append(arn)
            names = ["app"] + (["sidecar"] if rng.random() < 0.5 else [])
            self.res[f"{a}/{g}/{tid}"] = {
                "account": a, "region": g, "id": tid, "arn": arn, "cluster": cluster, "service": service,
                "revision": rev, "status": None, "created": t, "version": 1, "zone": f"{g}{rng.choice('abc')}",
                "containers": [(nm, str(uuid.UUID(int=rng.getrandbits(128), version=4))) for nm in names],
                "failed": rng.random() < 0.05, "reason": "", "code": "", "exit": 0, "started": None,
                "stopping": None, "step": 0, "next": t + rng.uniform(1, 5)}
        self.call(rng, out, t, a, g, "ecs", "RunTask", "deploy-bot",
                  {"cluster": cluster, "taskDefinition": f"{service}:{rev}", "count": n, "launchType": "FARGATE",
                   "startedBy": f"ecs-svc/{rng.randrange(10**18, 10**19)}", "group": f"service:{service}"},
                  {"tasks": [{"taskArn": x, "lastStatus": "PROVISIONING", "desiredStatus": "RUNNING"} for x in arns],
                   "failures": []}, source="aws.ecs")

    def step(self, rng, out, r):
        t, i = r["next"], r["step"]
        if i == "stop-call":                                            # a person stops it
            self.call(rng, out, t, r["account"], r["region"], "ecs", "StopTask", rng.choice(["ana", "ben"]),
                      {"cluster": r["cluster"], "task": r["arn"], "reason": "Task stopped by user"},
                      {"task": {"taskArn": r["arn"], "lastStatus": "RUNNING", "desiredStatus": "STOPPED"}},
                      source="aws.ecs")
            r["reason"], r["code"], r["exit"] = "Task stopped by user", "UserInitiated", 143
            r["stopping"], r["step"], r["next"] = t, FLOW.index("DEACTIVATING"), t + rng.uniform(1, 3)
            return
        r["status"] = FLOW[i]
        if FLOW[i] == "RUNNING":
            r["started"] = t
        if r["failed"] and FLOW[i] == "PENDING":                        # never runs: straight on to stopped
            self.task_event(rng, out, t, r)
            r["reason"], r["code"], r["exit"] = ("CannotPullContainerError: pull image manifest has been retried "
                                                 "5 time(s): image not found"), "TaskFailedToStart", 1
            r["stopping"], r["step"], r["next"] = t, FLOW.index("DEPROVISIONING"), t + rng.uniform(5, 30)
            return
        self.task_event(rng, out, t, r)
        if FLOW[i] == "STOPPED":
            r["step"], r["next"] = None, None
        elif FLOW[i] == "RUNNING":
            when = t + rng.expovariate(1 / (8 * HOUR))
            if rng.random() < 0.5:                                      # stopped by a person
                r["step"], r["next"] = "stop-call", when
            else:                                                       # its essential container exits
                r["reason"], r["code"] = "Essential container in task exited", "EssentialContainerExited"
                r["exit"] = rng.choice([0, 0, 1, 137])
                r["stopping"], r["step"], r["next"] = when, i + 1, when
        else:
            r["step"], r["next"] = i + 1, t + rng.uniform(2, 40)

    def truth(self):
        out = {}
        for k, v in sorted(self.res.items()):
            out[k] = {"account": v["account"], "region": v["region"], "task_id": v["id"], "task_arn": v["arn"],
                      "cluster": v["cluster"], "service": v["service"], "revision": v["revision"],
                      "status": v["status"], "stopped_reason": v["reason"] if v["status"] == "STOPPED" else "",
                      "containers": [n for n, _ in v["containers"]]}
        return out


if __name__ == "__main__":
    main(ECS, __doc__)
