#!/usr/bin/env python3
"""A simulated AWS EBS volume event stream, as EventBridge delivers it, its volumes attached to the instances of an
ec2_stream.py fleet: a relation between two object types.

What it simulates: volumes in two accounts and two regions, kept near --size live ones. A volume is created (a few
creates fail), often tagged (CreateTags on the volume: EC2's API tags every kind of resource), attached to an instance
of the EC2 fleet that is running then, in the same account and region, detached again (by a person, or because its
instance was terminated), and in the end deleted.

--ec2 FILE: the EC2 fleet's state file (ec2_stream.py's --state; in batch, the one its batch --state wrote). This feed
never runs ahead of that fleet: each tick goes no further than the time the EC2 fleet has reached, so an attachment
is always to an instance that was running at that moment, and a volume on an instance that is terminated is detached
when it is. Until the file exists, the feed waits (prints nothing). Without --ec2, volumes are never attached.

Shapes (from memory of AWS's, close but not checked against it):
- "EBS Volume Notification" (source aws.ec2): detail {event: createVolume | attachVolume | detachVolume |
  deleteVolume, result: available | attached | detached | deleted | failed, cause, request-id}; resources [the
  volume's ARN, and for attach and detach the instance's ARN]. The instance is named only in resources.
- "AWS API Call via CloudTrail" (source aws.ec2): CreateVolume, CreateTags, AttachVolume, DetachVolume, DeleteVolume.

Lifecycle: creating -> available -> (in-use -> available)* -> deleting -> deleted; a few go creating -> failed.
--expected: each volume's truth keyed account/region/volume-id. Modes, time and delivery: sim_common.py.
"""

import json

from sim_common import ACCOUNTS, HOUR, REGIONS, Sim, main

USERS = ["ana", "ben", "deploy-bot"]


class EBS(Sim):
    source = "aws.ec2"
    name = "ebs"
    size = 20

    def before(self, rng, out):
        """The EC2 fleet as its state file has it: how far it has run (the cap on this tick), and its instances.
        Then each attached volume whose instance is gone is detached when it went."""
        self._ec2 = {}
        path = getattr(getattr(self, "_args", None), "ec2", None)
        if not path:
            return None
        try:
            with open(path) as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            return self.clock                                  # not there yet: wait for it
        s0, r0, speed = d["anchor"]
        horizon = r0 + (d["clock"] - s0) / speed               # the real time the EC2 fleet has reached
        for v in d["res"].values():
            self._ec2.setdefault((v["account"], v["region"]), []).append(v)
        self._by_id = {v["instance_id"]: v for v in d["res"].values()}
        for r in self.res.values():
            if r["step"] == "user-detach":
                self.orphan(r)
        return self.sim(horizon)

    def running_at(self, account, region, real):
        return [v["instance_id"] for v in self._ec2.get((account, region), [])
                if any(a <= real and (b is None or b > real) for a, b in v["running"])
                and (v["gone"] is None or v["gone"] > real)]

    def orphan(self, r):
        """If the volume's instance is terminated before the volume's next step, it is detached then instead."""
        v = getattr(self, "_by_id", {}).get(r["attached_to"])
        if v is not None and v["gone"] is not None and self.sim(v["gone"]) < r["next"]:
            r["step"], r["next"] = "orphaned", max(self.sim(v["gone"]) + 1, self.clock)

    def note(self, rng, out, t, r, event, result, instance=None, cause=""):
        a, g = r["account"], r["region"]
        res = [f"arn:aws:ec2:{g}:{a}:volume/{r['id']}"]
        if instance:
            res.append(f"arn:aws:ec2:{g}:{a}:instance/{instance}")
        detail = {"event": event, "result": result, "cause": cause,
                  "request-id": f"{rng.getrandbits(128):032x}"}
        out.append(self.envelope(rng, "EBS Volume Notification", t, a, g, detail, res))

    def launch(self, rng, out, t):
        a, g = rng.choice(ACCOUNTS), rng.choice(REGIONS)
        vid = self.uid(lambda: f"vol-{self.hex17(rng)}")
        size, vtype, user = rng.choice([8, 20, 100, 500]), rng.choice(["gp3", "gp3", "gp2", "io2"]), rng.choice(USERS)
        zone = f"{g}{rng.choice('abc')}"
        self.call(rng, out, t, a, g, "ec2", "CreateVolume", user,
                  {"size": size, "zone": zone, "volumeType": vtype, "encrypted": True},
                  {"volumeId": vid, "size": size, "zone": zone, "status": "creating", "volumeType": vtype,
                   "encrypted": True, "createTime": int(self.real(t) * 1000)})
        self.res[f"{a}/{g}/{vid}"] = {"account": a, "region": g, "id": vid, "size": size, "type": vtype,
                                      "created_by": user, "state": "creating", "attached_to": None, "tags": {},
                                      "step": "created", "next": t + rng.uniform(5, 30)}

    def step(self, rng, out, r):
        t, s, a, g, vid, user = r["next"], r["step"], r["account"], r["region"], r["id"], r["created_by"]
        if s == "created":
            if rng.random() < 0.08:
                self.note(rng, out, t, r, "createVolume", "failed", cause="InsufficientVolumeCapacity")
                r["state"], r["step"], r["next"] = "failed", None, None
                return
            self.note(rng, out, t, r, "createVolume", "available")
            r["state"] = "available"
            if rng.random() < 0.6:
                r["step"], r["next"] = "tag", t + rng.uniform(5, 120)
            else:
                r["step"], r["next"] = "decide", t + rng.uniform(60, 1800)
        elif s == "tag":
            tags = {"Name": f"data-{rng.randint(1, 99)}", "backup": rng.choice(["daily", "weekly", "none"])}
            self.call(rng, out, t, a, g, "ec2", "CreateTags", user,
                      {"resourcesSet": {"items": [{"resourceId": vid}]},
                       "tagSet": {"items": [{"key": k, "value": v} for k, v in tags.items()]}}, {"_return": True})
            r["tags"].update(tags)
            r["step"], r["next"] = "decide", t + rng.uniform(60, 1800)
        elif s == "decide":                                    # available: attach it, delete it, or leave it
            near = self.running_at(a, g, self.real(t))
            if near and rng.random() < 0.7:
                inst = rng.choice(near)
                dev = rng.choice(["/dev/sdf", "/dev/sdg", "/dev/xvdb"])
                self.call(rng, out, t, a, g, "ec2", "AttachVolume", user,
                          {"volumeId": vid, "instanceId": inst, "device": dev, "deleteOnTermination": False},
                          {"volumeId": vid, "instanceId": inst, "device": dev, "status": "attaching",
                           "attachTime": int(self.real(t) * 1000), "deleteOnTermination": False})
                r["state"], r["attached_to"] = "attaching", inst
                r["step"], r["next"] = "attached", t + rng.uniform(2, 10)
            elif rng.random() < 0.4:
                self.call(rng, out, t, a, g, "ec2", "DeleteVolume", user, {"volumeId": vid}, {"_return": True})
                r["state"], r["step"], r["next"] = "deleting", "deleted", t + rng.uniform(5, 60)
            else:
                r["next"] = t + rng.uniform(60, 3 * HOUR)
        elif s == "attached":
            self.note(rng, out, t, r, "attachVolume", "attached", r["attached_to"])
            r["state"], r["step"], r["next"] = "in-use", "user-detach", t + rng.expovariate(1 / (10 * HOUR))
            self.orphan(r)
        elif s == "user-detach":
            self.call(rng, out, t, a, g, "ec2", "DetachVolume", user, {"volumeId": vid},
                      {"volumeId": vid, "instanceId": r["attached_to"], "status": "detaching"})
            r["state"], r["step"], r["next"] = "detaching", "detached", t + rng.uniform(2, 10)
        elif s == "orphaned":                                  # its instance was terminated: detached with it
            r["state"], r["step"], r["next"] = "detaching", "detached", t + rng.uniform(2, 10)
        elif s == "detached":
            self.note(rng, out, t, r, "detachVolume", "detached", r["attached_to"])
            r["state"], r["attached_to"] = "available", None
            r["step"], r["next"] = "decide", t + rng.uniform(60, 3 * HOUR)
        elif s == "deleted":
            self.note(rng, out, t, r, "deleteVolume", "deleted")
            r["state"], r["step"], r["next"] = "deleted", None, None

    def truth(self):
        keep = ("account", "region", "id", "size", "type", "created_by", "state", "attached_to", "tags")
        return {k: {f: v[f] for f in keep} for k, v in sorted(self.res.items())}


def ec2_arg(p):
    p.add_argument("--ec2", help="the EC2 fleet's state file (ec2_stream.py --state), to attach volumes to its "
                                 "instances")


if __name__ == "__main__":
    main(EBS, __doc__, ec2_arg)
