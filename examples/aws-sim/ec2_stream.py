#!/usr/bin/env python3
"""A simulated AWS EC2 instance event stream, as EventBridge delivers it.

What it simulates: a fleet in two accounts and two regions, kept near --size live instances. Instances are launched
(RunInstances, sometimes several in one call; most tagged in the call or soon after with CreateTags, some never),
rebooted (an API call: the state stays running), stopped and started again (sometimes resized while stopped:
ModifyInstanceAttribute) and terminated; a few never get past pending (no capacity) and go to terminated.

Shapes (from memory of AWS's, close but not checked against it):
- "EC2 Instance State-change Notification" (source aws.ec2): detail {instance-id, state}, resources [the instance's
  ARN]; state is pending, running, stopping, stopped, shutting-down or terminated.
- "AWS API Call via CloudTrail" (source aws.ec2): RunInstances (responseElements.instancesSet.items[*].instanceId),
  CreateTags, RebootInstances, StopInstances, StartInstances, ModifyInstanceAttribute, TerminateInstances.

Every instance id is unique, in every account, for the state file's life. The state file also keeps each instance's
running intervals in real time, which ebs_stream.py --ec2 reads to attach its volumes to running instances.
--expected: each instance's truth, keyed account/region/instance-id. Modes, time and delivery: sim_common.py.
"""

from sim_common import ACCOUNTS, HOUR, REGIONS, Sim, iso, main

TYPES = ["t3.micro", "t3.small", "t3.large", "m6i.large", "c6i.xlarge"]
AMIS = ["ami-0a1b2c3d4e5f60718", "ami-0e4f5a6b7c8d90123", "ami-0c7d8e9f0a1b2c3d4"]
USERS = ["ana", "ben", "cai", "deploy-bot"]
TEAMS = ["payments", "search", "platform"]
CODES = {"pending": 0, "running": 16, "shutting-down": 32, "terminated": 48, "stopping": 64, "stopped": 80}


class EC2(Sim):
    source = "aws.ec2"
    name = "ec2"
    size = 20

    def state(self, rng, out, t, r, state):
        a, g, i = r["account"], r["region"], r["instance_id"]
        out.append(self.envelope(rng, "EC2 Instance State-change Notification", t, a, g,
                                 {"instance-id": i, "state": state}, [f"arn:aws:ec2:{g}:{a}:instance/{i}"]))
        r["state"] = state

    def tag(self, rng, out, t, r, tags):
        self.call(rng, out, t, r["account"], r["region"], "ec2", "CreateTags", r["launched_by"],
                  {"resourcesSet": {"items": [{"resourceId": r["instance_id"]}]},
                   "tagSet": {"items": [{"key": k, "value": v} for k, v in tags.items()]}}, {"_return": True})
        r["tags"].update(tags)

    def launch(self, rng, out, t):
        a, g = rng.choice(ACCOUNTS), rng.choice(REGIONS)
        n = rng.choice([1, 1, 1, 2, 3])
        user, itype, ami = rng.choice(USERS), rng.choice(TYPES), rng.choice(AMIS)
        ids = [self.uid(lambda: f"i-{self.hex17(rng)}") for _ in range(n)]
        role = rng.choice(["web", "worker", "cache", "batch"])
        tags = {"Name": f"{role}-{rng.randint(1, 99)}", "team": rng.choice(TEAMS)}
        how = rng.random()                         # tagged in the call (half), soon after (a third), or never
        request = {"instancesSet": {"items": [{"imageId": ami, "minCount": n, "maxCount": n}]}, "instanceType": itype}
        if how < 0.5:
            request["tagSpecificationSet"] = {"items": [{"resourceType": "instance", "tags": [
                {"key": k, "value": v} for k, v in tags.items()]}]}
        zone = f"{g}{rng.choice('abc')}"
        self.call(rng, out, t, a, g, "ec2", "RunInstances", user, request, {
            "reservationId": self.uid(lambda: f"r-{self.hex17(rng)}"), "ownerId": a,
            "instancesSet": {"items": [{"instanceId": i, "imageId": ami, "instanceType": itype,
                                        "instanceState": {"code": 0, "name": "pending"},
                                        "placement": {"availabilityZone": zone}} for i in ids]}})
        for i in ids:
            self.res[f"{a}/{g}/{i}"] = {
                "account": a, "region": g, "instance_id": i, "type": itype, "image": ami, "zone": zone,
                "launched_by": user, "launched_at": iso(self.real(t)), "tags": dict(tags) if how < 0.5 else {},
                "state": None, "starts": 1, "reboots": 0, "running": [], "gone": None,
                "tag_later": tags if 0.5 <= how < 0.83 else None,
                "step": "pending", "next": t + rng.uniform(1, 5)}

    def step(self, rng, out, r):
        """The step due at r["next"]; then which is next, and when (None: it is gone)."""
        t, s, a, g = r["next"], r["step"], r["account"], r["region"]
        user, items = r["launched_by"], {"instancesSet": {"items": [{"instanceId": r["instance_id"]}]}}
        if s == "pending":
            self.state(rng, out, t, r, "pending")
            dies = rng.random() < (0.05 if r["starts"] == 1 else 0.01)         # no capacity: it never runs
            r["step"], r["next"] = ("doa" if dies else "running"), t + rng.uniform(15, 60)
        elif s == "doa":
            self.state(rng, out, t, r, "shutting-down")
            r["gone"] = self.real(t)
            r["step"], r["next"] = "terminated", t + rng.uniform(5, 30)
        elif s == "running":
            self.state(rng, out, t, r, "running")
            r["running"].append([self.real(t), None])
            if r.get("tag_later"):
                r["step"], r["next"] = "tag", t + rng.uniform(10, 300)
            else:
                r["step"], r["next"] = "decide", t + rng.expovariate(1 / (10 * HOUR))
        elif s == "tag":
            self.tag(rng, out, t, r, r.pop("tag_later"))
            r["step"], r["next"] = "decide", t + rng.expovariate(1 / (10 * HOUR))
        elif s == "decide":
            x = rng.random()
            if x < 0.3:                                                       # a reboot: it stays running
                self.call(rng, out, t, a, g, "ec2", "RebootInstances", user, items, {"_return": True})
                r["reboots"] += 1
                r["next"] = t + rng.expovariate(1 / (10 * HOUR))
            elif x < 0.75:                                                    # stopped, to be started again
                self.call(rng, out, t, a, g, "ec2", "StopInstances", user, items, self.moved(r, "stopping"))
                r["running"][-1][1] = self.real(t)
                r["step"], r["next"] = "stopping", t + rng.uniform(1, 3)
            else:                                                             # terminated: the end
                self.call(rng, out, t, a, g, "ec2", "TerminateInstances", user, items,
                          self.moved(r, "shutting-down"))
                r["running"][-1][1] = r["gone"] = self.real(t)
                r["step"], r["next"] = "shutting-down", t + rng.uniform(1, 3)
        elif s == "stopping":
            self.state(rng, out, t, r, "stopping")
            r["step"], r["next"] = "stopped", t + rng.uniform(20, 90)
        elif s == "stopped":
            self.state(rng, out, t, r, "stopped")
            if rng.random() < 0.3:                                            # resized while stopped
                r["step"], r["next"] = "resize", t + rng.uniform(30, 300)
            else:
                r["step"], r["next"] = "start", t + rng.uniform(0.2, 6) * HOUR
        elif s == "resize":
            new = rng.choice([x for x in TYPES if x != r["type"]])
            self.call(rng, out, t, a, g, "ec2", "ModifyInstanceAttribute", user,
                      {"instanceId": r["instance_id"], "instanceType": {"value": new}}, {"_return": True})
            r["type"] = new
            r["step"], r["next"] = "start", t + rng.uniform(0.2, 6) * HOUR
        elif s == "start":
            self.call(rng, out, t, a, g, "ec2", "StartInstances", user, items, self.moved(r, "pending"))
            r["starts"] += 1
            r["step"], r["next"] = "pending", t + rng.uniform(1, 3)
        elif s == "shutting-down":
            self.state(rng, out, t, r, "shutting-down")
            r["step"], r["next"] = "terminated", t + rng.uniform(30, 120)
        elif s == "terminated":
            self.state(rng, out, t, r, "terminated")
            r["step"], r["next"] = None, None

    def moved(self, r, to):
        return {"instancesSet": {"items": [{"instanceId": r["instance_id"],
                                            "currentState": {"code": CODES[to], "name": to},
                                            "previousState": {"code": CODES[r["state"]], "name": r["state"]}}]}}

    def truth(self) -> dict:
        keep = ("account", "region", "instance_id", "type", "image", "launched_by", "launched_at", "tags", "state",
                "starts", "reboots")
        return {k: {f: v[f] for f in keep} for k, v in sorted(self.res.items())}


if __name__ == "__main__":
    main(EC2, __doc__)
