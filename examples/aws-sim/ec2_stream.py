#!/usr/bin/env python3
"""The shop's EC2 instances (world.py): the Kubernetes cluster's nodes, as EventBridge delivers their events and a
CloudWatch metric stream their metrics.

What it simulates: every node of the world's cluster is an EC2 instance in its node group's Auto Scaling group. When
the cluster autoscaler adds a node, the group launches an instance (RunInstances, by the Auto Scaling service), pending
then running, and the kubelet registers it with the cluster; when the autoscaler drains one, it terminates the
instance (TerminateInstances, by the cluster autoscaler's role). A failed node (the node-failure scenario) is an
instance whose system status check fails: StatusCheckFailed rises to 1 in its metrics, and its CloudWatch alarm goes
to ALARM after two failed minutes, before Kubernetes evicts its pods; the group replaces it, terminating the instance,
and the alarm goes to INSUFFICIENT_DATA once its instance is gone.

Lines (shapes from memory of AWS's, close but not checked against it):
- {"event": "aws.eventbridge", "data": EVENT}, EVENT one of:
  - "EC2 Instance State-change Notification" (source aws.ec2): detail {instance-id, state}, resources [its ARN];
  - "AWS API Call via CloudTrail" (source aws.ec2): RunInstances (responseElements.instancesSet.items[*]), and
    TerminateInstances; userIdentity the role that called (the Auto Scaling service's, or the cluster autoscaler's);
  - "CloudWatch Alarm State Change" (source aws.cloudwatch): detail {alarmName, state {value, reason, timestamp},
    previousState, configuration {metrics}}, an instance's StatusCheckFailed_System alarm;
- {"event": "aws.metricstream", "data": RECORD}: a CloudWatch metric stream's record, a minute of one metric
  (namespace AWS/EC2, dimensions {InstanceId}): CPUUtilization (Percent; none while the instance is impaired) and
  StatusCheckFailed_System (Count, 0 or 1), delivered a minute or three after the minute.

Identities: an instance id is its node's, the one in the Kubernetes Node's spec.providerID (k8s_stream.py), never
given to a second instance. Modes, time, the shared world and --scenario: world.py.
"""

from sim_common import ACCOUNTS, REGIONS, assumed_role, cloudtrail, deliveries, eventbridge, iso, metric
from world import AMI, CLUSTER, INSTANCE_TYPE, MIN, View, main

ACCOUNT, REGION = ACCOUNTS[0], REGIONS[0]
GROUP = f"eks-{CLUSTER}-general"                     # the node group's Auto Scaling group


class EC2(View):
    name = "ec2"
    backfill = "1h"

    def send(self, out, rng, e, at):
        for lag in deliveries(rng, e):
            out.append([at + lag, at, {"event": "aws.eventbridge", "data": e}])

    def arn(self, i):
        return f"arn:aws:ec2:{REGION}:{ACCOUNT}:instance/{i}"

    def state_change(self, out, rng, at, i, state):
        self.send(out, rng, eventbridge(rng, "EC2 Instance State-change Notification", at, ACCOUNT, REGION,
                                        {"instance-id": i, "state": state}, [self.arn(i)], "aws.ec2"), at)

    def launch(self, w, out, rng, t, n):
        at, i = w.real(t), n["instance"]
        zone = f"{REGION}{n['zone']}"
        who = assumed_role(ACCOUNT, "AWSServiceRoleForAutoScaling", "AutoScaling", "autoscaling.amazonaws.com")
        self.send(out, rng, cloudtrail(rng, at - 45, ACCOUNT, REGION, "ec2", "RunInstances", {
            "instancesSet": {"items": [{"imageId": AMI, "minCount": 1, "maxCount": 1}]}, "instanceType": INSTANCE_TYPE,
            "launchTemplate": {"launchTemplateName": f"{GROUP}-lt", "version": "3"},
            "tagSpecificationSet": {"items": [{"resourceType": "instance", "tags": [
                {"key": "aws:autoscaling:groupName", "value": GROUP},
                {"key": f"kubernetes.io/cluster/{CLUSTER}", "value": "owned"}]}]}}, {
            "reservationId": f"r-{i[2:]}", "ownerId": ACCOUNT, "requesterId": "940372691376",
            "instancesSet": {"items": [{"instanceId": i, "imageId": AMI, "instanceType": INSTANCE_TYPE,
                                        "instanceState": {"code": 0, "name": "pending"},
                                        "privateIpAddress": n["ip"], "placement": {"availabilityZone": zone}}]}},
            identity=who), at - 45)
        self.state_change(out, rng, at - 44, i, "pending")
        self.state_change(out, rng, at - 15, i, "running")

    def terminate(self, w, out, rng, t, n, why):
        at, i = w.real(t), n["instance"]
        who = (assumed_role(ACCOUNT, "AWSServiceRoleForAutoScaling", "AutoScaling", "autoscaling.amazonaws.com")
               if why == "NodeNotReady" else assumed_role(ACCOUNT, f"{CLUSTER}-cluster-autoscaler",
                                                           "cluster-autoscaler"))
        items = {"instancesSet": {"items": [{"instanceId": i}]}}
        self.send(out, rng, cloudtrail(rng, at, ACCOUNT, REGION, "ec2", "TerminateInstances", items, {
            "instancesSet": {"items": [{"instanceId": i, "currentState": {"code": 32, "name": "shutting-down"},
                                        "previousState": {"code": 16, "name": "running"}}]}}, identity=who), at)
        self.state_change(out, rng, at + 2, i, "shutting-down")
        self.state_change(out, rng, at + rng.uniform(40, 90), i, "terminated")
        alarm = self.state.setdefault("alarms", {}).pop(i, None)
        if alarm == "ALARM":
            self.alarm(out, rng, at + 60, i, "INSUFFICIENT_DATA", "ALARM",
                       "Insufficient Data: 1 datapoint was unknown.")

    def alarm(self, out, rng, at, i, state, prev, reason):
        name = f"{i}-StatusCheckFailed_System"
        self.send(out, rng, eventbridge(rng, "CloudWatch Alarm State Change", at, ACCOUNT, REGION, {
            "alarmName": name, "state": {"value": state, "reason": reason, "timestamp": iso(at)},
            "previousState": {"value": prev}, "configuration": {"metrics": [{"id": "m1", "metricStat": {
                "metric": {"namespace": "AWS/EC2", "name": "StatusCheckFailed_System",
                           "dimensions": {"InstanceId": i}}, "period": 60, "stat": "Maximum"}}]}},
            [f"arn:aws:cloudwatch:{REGION}:{ACCOUNT}:alarm:{name}"], "aws.cloudwatch"), at)

    def render(self, w, m, haps, rng, out):
        alarms = self.state.setdefault("alarms", {})
        for x in haps:
            k, e, t = x["k"], x["e"], x["t"]
            if k == "node" and e == "added":
                self.launch(w, out, rng, t, x["node"])
            elif k == "node" and e == "removed":
                self.terminate(w, out, rng, t, x["node"], x.get("why"))
            elif k == "infra":
                at0, end = w.real(x["start"]), w.real(x["start"] + MIN)
                for n in x["machines"]:
                    i = n["instance"]
                    dims = {"InstanceId": i}
                    recs = [metric("AWS/EC2", "StatusCheckFailed_System", dims, at0, int(n["status_failed"]),
                                   "Count")]
                    if n["cpu"] is not None:
                        recs.append(metric("AWS/EC2", "CPUUtilization", dims, at0, n["cpu"], "Percent"))
                    for r in recs:
                        out.append([end + rng.uniform(60, 180), at0, {"event": "aws.metricstream", "data": r}])
                    bad = self.state.setdefault("failing", {})
                    if n["status_failed"]:
                        bad[i] = bad.get(i, 0) + 1
                        if bad[i] == 2 and alarms.get(i) != "ALARM":
                            alarms[i] = "ALARM"
                            self.alarm(out, rng, end + rng.uniform(5, 30), i, "ALARM", "OK",
                                       "Threshold Crossed: 2 out of the last 2 datapoints were greater than or "
                                       "equal to the threshold (1.0).")
                    else:
                        bad.pop(i, None)
                live = {n["instance"] for n in x["machines"]}
                for i in [i for i in self.state.get("failing", {}) if i not in live]:
                    del self.state["failing"][i]


if __name__ == "__main__":
    main(EC2, __doc__)
