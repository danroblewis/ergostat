#!/usr/bin/env python3
"""The shop's EBS volumes (world.py): each node's root volume, attached to its EC2 instance (ec2_stream.py), as
EventBridge delivers their notifications and a CloudWatch metric stream their metrics: a relation between two object
types.

What it simulates: when the node group launches an instance, its launch template's root volume (gp3, 50 GiB) is
created and attached to it; when the instance is terminated, the volume is detached and deleted with it
(DeleteOnTermination). Each minute, a volume's disk operations follow the work of the pods on its node (the
requests they serve, each a few reads and writes: search's most, web's least), and its queue length follows them
(Little's law: operations a second times their latency, which rises as they near the volume's 3,000 IOPS).

Lines (shapes from memory of AWS's, close but not checked against it):
- {"event": "aws.eventbridge", "data": EVENT}, EVENT an "EBS Volume Notification" (source aws.ec2): detail {event:
  createVolume | attachVolume | detachVolume | deleteVolume, result: available | attached | detached | deleted,
  cause, request-id}; resources [the volume's ARN, and for attach and detach the instance's ARN]. The instance is
  named only in resources;
- {"event": "aws.metricstream", "data": RECORD}: a minute of one metric (namespace AWS/EBS, dimensions {VolumeId}):
  VolumeReadOps and VolumeWriteOps (Count, the minute's sum), VolumeQueueLength (Count, the minute's average).

Identities: a volume id is never given to a second volume, nor attached to a second instance. Modes, time, the
shared world and --scenario: world.py.
"""

from sim_common import ACCOUNTS, REGIONS, deliveries, eventbridge, metric
from world import MIN, View, main

ACCOUNT, REGION = ACCOUNTS[0], REGIONS[0]


class EBS(View):
    name = "ebs"
    backfill = "1h"

    def note(self, out, rng, at, n, event, result, attach=False):
        res = [f"arn:aws:ec2:{REGION}:{ACCOUNT}:volume/{n['volume']}"]
        if attach:
            res.append(f"arn:aws:ec2:{REGION}:{ACCOUNT}:instance/{n['instance']}")
        e = eventbridge(rng, "EBS Volume Notification", at, ACCOUNT, REGION,
                        {"event": event, "result": result, "cause": "", "request-id": f"{rng.getrandbits(128):032x}"},
                        res, "aws.ec2")
        for lag in deliveries(rng, e):
            out.append([at + lag, at, {"event": "aws.eventbridge", "data": e}])

    def render(self, w, m, haps, rng, out):
        for x in haps:
            k, e, t = x["k"], x["e"], x["t"]
            if k == "node" and e == "added":                   # with its instance (launched 45 s before)
                at = w.real(t)
                self.note(out, rng, at - 43, x["node"], "createVolume", "available")
                self.note(out, rng, at - 30, x["node"], "attachVolume", "attached", True)
            elif k == "node" and e == "removed":                # deleted with its instance
                at = w.real(t)
                self.note(out, rng, at + rng.uniform(20, 40), x["node"], "detachVolume", "detached", True)
                self.note(out, rng, at + rng.uniform(60, 120), x["node"], "deleteVolume", "deleted")
            elif k == "infra":
                at0, end = w.real(x["start"]), w.real(x["start"] + MIN)
                for n in x["machines"]:
                    dims = {"VolumeId": n["volume"]}
                    for name, v in (("VolumeReadOps", n["read_ops"]), ("VolumeWriteOps", n["write_ops"]),
                                    ("VolumeQueueLength", n["queue"])):
                        self.metric_record(out, end + rng.uniform(60, 180), at0,
                                           metric("AWS/EBS", name, dims, at0, v, "Count"),
                                           "average" if name == "VolumeQueueLength" else "sum")


if __name__ == "__main__":
    main(EBS, __doc__)
