#!/usr/bin/env python3
"""A simulated Kubernetes watch stream: the shop's cluster (world.py), as a watch on its API server delivers it.

What it simulates: the cluster under the world's load. Pods are created by their ReplicaSets, scheduled (or not: no
node has room, FailedScheduling, until the cluster autoscaler's new node is Ready), pull their image, start, pass
their readiness probe, and are deleted (scaled down, rolled out, drained from a node, evicted from a failed one). The
HPA rescales each Deployment on CPU every minute; a deploy rolls a new ReplicaSet out 25% at a time; a leaking
version's pods are OOMKilled and restarted, backing off (CrashLoopBackOff) when it comes fast; a failed node goes
NotReady and its pods are evicted after five minutes.

Each line is {"event": "k8s.watch", "data": {"type": ADDED|MODIFIED|DELETED, "object": OBJECT, "time": ISO}}: a
watch event as the API server sends it, and the time the collector saw it (a watch event carries none of its own).
The objects (shapes from memory of Kubernetes's, close but not checked against it):
- Pod (v1), ReplicaSet and Deployment (apps/v1), HorizontalPodAutoscaler (autoscaling/v2), Node (v1): metadata
  (name, namespace, uid, resourceVersion, creationTimestamp, labels, ownerReferences), spec and status as kubectl
  get -o json shows them, trimmed to what matters;
- Event (v1): reason, message, type (Normal | Warning), involvedObject, source, first/lastTimestamp. The reasons:
  Scheduled, FailedScheduling, Pulled, Created, Started, Killing, OOMKilled, BackOff, Evicted, NodeNotReady,
  TaintManagerEviction, SuccessfulCreate, SuccessfulDelete, ScalingReplicaSet, SuccessfulRescale, RegisteredNode,
  NodeReady, NodeNotSchedulable, RemovingNode.
The first tick (or a batch) starts with the watch's initial list: an ADDED for every object there.

Identities: a pod's name (its ReplicaSet's and five characters) and uid are never used twice; a ReplicaSet's name is
its Deployment's and a hash of its version, so a rollback scales an old ReplicaSet up again, as Kubernetes does;
each watch event has a resourceVersion of its own, counting up.

Each service's ready pods are in its Deployment's status.readyReplicas, a MODIFIED each time it changes.
--sensors: also print each service's ready pods each minute as a push reading, {"reading": N, "sensor":
"SERVICE-pods.main"} (live and serve only): only for a model that declares those stocks (reference.yaml). Modes, time, the shared world and
--scenario: world.py.
"""

from world import CLUSTER, MIN, NAMESPACE, NODE_M, REGISTRY, SERVICES, HPA_TARGET, INSTANCE_TYPE, View, h, huid, iso, main


class K8s(View):
    name = "k8s"
    backfill = "1h"

    @staticmethod
    def add_args(p):
        p.add_argument("--sensors", action="store_true", help="also print each service's ready pods each minute "
                                                              "as a push reading (SERVICE-pods.main)")

    # ---- the objects
    def meta(self, w, kind, name, uid, created, labels=None, owner=None, ns=NAMESPACE):
        m = {"name": name, "uid": uid, "resourceVersion": "0", "creationTimestamp": iso(w.real(created))}
        if ns:
            m["namespace"] = ns
        if labels:
            m["labels"] = labels
        if owner:
            m["ownerReferences"] = [{"apiVersion": "apps/v1", "kind": owner[0], "name": owner[1],
                                     "uid": owner[2], "controller": True, "blockOwnerDeletion": True}]
        return m

    def pod(self, w, p, t, ev=None, why=None, backoff=0):
        svc, c = p["svc"], SERVICES[p["svc"]]
        image = f"{REGISTRY}/{svc}:{p['version']}"
        rs_hash = p["rs"].rsplit("-", 1)[1]
        o = {"apiVersion": "v1", "kind": "Pod",
             "metadata": self.meta(w, "Pod", p["name"], p["uid"], p["created"],
                                   {"app": svc, "pod-template-hash": rs_hash, "version": p["version"]},
                                   ("ReplicaSet", p["rs"], huid("rs", w.seed, p["rs"]))),
             "spec": {"containers": [{"name": svc, "image": image, "ports": [{"containerPort": 8080}],
                                      "resources": {"requests": {"cpu": f"{c['cpu_m']}m", "memory":
                                                                 f"{c['mem_mi']}Mi"},
                                                    "limits": {"memory": f"{c['mem_mi']}Mi"}}}],
                      "nodeName": p["node"], "serviceAccountName": svc, "restartPolicy": "Always"},
             "status": {"phase": p["phase"], "qosClass": "Burstable"}}
        if not p["node"]:
            del o["spec"]["nodeName"]
        st = o["status"]
        conds = [{"type": "PodScheduled", "status": "True" if p["node"] else "False"}]
        if p.get("unschedulable") and not p["node"]:
            conds[0].update(reason="Unschedulable", message="0/N nodes are available: Insufficient cpu.")
        if p["node"]:
            st.update(hostIP=w.nodes.get(p["node"], {}).get("ip"), podIP=p["ip"], podIPs=[{"ip": p["ip"]}])
            conds.append({"type": "Ready", "status": "True" if p["ready"] else "False"})
            cs = {"name": p["svc"], "image": image, "restartCount": p["restarts"], "ready": p["ready"],
                  "started": p["state"] == "running"}
            if p["state"] == "running" and p.get("since") is not None:
                cs["state"] = {"running": {"startedAt": iso(w.real(p["since"]))}}
            elif p["state"] == "backoff":
                cs["state"] = {"waiting": {"reason": "CrashLoopBackOff", "message":
                                           f"back-off {int(backoff)}s restarting failed container={svc} "
                                           f"pod={p['name']}"}}
            elif p["state"] == "oom":
                cs["state"] = {"terminated": {"reason": "OOMKilled", "exitCode": 137}}
            elif p["state"] == "terminating":
                cs["state"] = {"running": {"startedAt": iso(w.real(p["since"]))}} if p.get("since") is not None \
                    else {"waiting": {"reason": "ContainerCreating"}}
            else:
                cs["state"] = {"waiting": {"reason": "ContainerCreating"}}
            if p["restarts"]:
                cs["lastState"] = {"terminated": {"reason": "OOMKilled", "exitCode": 137}}
            st["containerStatuses"] = [cs]
        for c_ in conds:
            c_["lastTransitionTime"] = iso(w.real(t))
        st["conditions"] = conds
        if p["state"] == "terminating":
            o["metadata"]["deletionTimestamp"] = iso(w.real(p.get("deleting", t)) + 30)
            o["metadata"]["deletionGracePeriodSeconds"] = 30
        return o

    def rs(self, w, svc, name, replicas=None):
        r = dict(w.svc[svc]["rs"].get(name) or {"version": "?", "replicas": 0, "revision": 0})
        if replicas is not None:
            r["replicas"] = replicas
        ready = sum(1 for p in w.pods.values() if p["rs"] == name and p["ready"])
        dep = f"{svc}"
        o = {"apiVersion": "apps/v1", "kind": "ReplicaSet",
             "metadata": self.meta(w, "ReplicaSet", name, huid("rs", w.seed, name), 0,
                                   {"app": svc, "pod-template-hash": name.rsplit("-", 1)[1]},
                                   ("Deployment", dep, huid("deploy", w.seed, svc))),
             "spec": {"replicas": r["replicas"], "template": {"spec": {"containers": [
                 {"name": svc, "image": f"{REGISTRY}/{svc}:{r['version']}"}]}}},
             "status": {"replicas": r["replicas"], "readyReplicas": ready, "availableReplicas": ready}}
        o["metadata"]["annotations"] = {"deployment.kubernetes.io/revision": str(r["revision"])}
        return o

    def deployment(self, w, svc):
        s = w.svc[svc]
        g = self.state.setdefault("gen", {})
        pods = [p for p in w.pods.values() if p["svc"] == svc and p["state"] != "terminating"]
        updated = sum(1 for p in pods if p["rs"] == s["current"])
        ready = len(self.state.get("ready", {}).get(svc, [])) if "ready" in self.state else \
            sum(1 for p in pods if p["ready"])
        prog = ({"reason": "ReplicaSetUpdated", "message": f'ReplicaSet "{s["current"]}" is progressing.'}
                if s["rollout"] else {"reason": "NewReplicaSetAvailable",
                                      "message": f'ReplicaSet "{s["current"]}" has successfully progressed.'})
        notes = {"deployment.kubernetes.io/revision": str(s["revision"])}
        if svc in getattr(w, "external", ()):                   # the handover: its ReplicaSet controller outside
            notes["shop.example.com/replicaset-controller"] = "external"
        return {"apiVersion": "apps/v1", "kind": "Deployment",
                "metadata": {**self.meta(w, "Deployment", svc, huid("deploy", w.seed, svc), 0, {"app": svc}),
                             "generation": g.get(svc, 1), "annotations": notes},
                "spec": {"replicas": s["replicas"],
                         "strategy": {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": "25%",
                                                                                 "maxUnavailable": 0}},
                         "template": {"spec": {"containers": [{"name": svc,
                                                               "image": f"{REGISTRY}/{svc}:{s['version']}"}]}}},
                "status": {"observedGeneration": g.get(svc, 1), "replicas": len(pods), "updatedReplicas": updated,
                           "readyReplicas": ready, "availableReplicas": ready,
                           "conditions": [{"type": "Available", "status": "True" if ready else "False"},
                                          {"type": "Progressing", "status": "True", **prog}]}}

    def hpa(self, w, svc, t, row=None):
        s, c = w.svc[svc], SERVICES[svc]
        o = {"apiVersion": "autoscaling/v2", "kind": "HorizontalPodAutoscaler",
             "metadata": self.meta(w, "HorizontalPodAutoscaler", svc, huid("hpa", w.seed, svc), 0, {"app": svc}),
             "spec": {"scaleTargetRef": {"apiVersion": "apps/v1", "kind": "Deployment", "name": svc},
                      "minReplicas": c["min"], "maxReplicas": s["max"],
                      "metrics": [{"type": "Resource", "resource": {"name": "cpu", "target": {
                          "type": "Utilization", "averageUtilization": int(HPA_TARGET * 100)}}}]},
             "status": {"currentReplicas": s["replicas"], "desiredReplicas": s.get("desired", s["replicas"])}}
        if s["cpu"] is not None:
            o["status"]["currentMetrics"] = [{"type": "Resource", "resource": {"name": "cpu", "current": {
                "averageUtilization": round(s["cpu"] * 100)}}}]
        last = self.state.get("scaled", {}).get(svc)
        if last:
            o["status"]["lastScaleTime"] = last
        return o

    def node(self, w, n):
        cond = {"Ready": ("True", "KubeletReady", "kubelet is posting ready status"),
                "NotReady": ("False", "KubeletNotReady", "container runtime network not ready")}[n["state"]]
        if n.get("failed"):
            cond = ("Unknown", "NodeStatusUnknown", "Kubelet stopped posting node status.")
        o = {"apiVersion": "v1", "kind": "Node",
             "metadata": self.meta(w, "Node", n["name"], n["uid"], n["created"],
                                   {"kubernetes.io/hostname": n["name"],
                                    "node.kubernetes.io/instance-type": INSTANCE_TYPE,
                                    "topology.kubernetes.io/zone": f"us-east-1{n['zone']}",
                                    "nodegroup": f"{CLUSTER}-general"}, ns=None),
             "spec": {"providerID": f"aws:///us-east-1{n['zone']}/{n['instance']}"},
             "status": {"allocatable": {"cpu": f"{NODE_M}m", "memory": "15Gi", "pods": "58"},
                        "addresses": [{"type": "InternalIP", "address": n["ip"]},
                                      {"type": "Hostname", "address": n["name"]}],
                        "conditions": [{"type": "Ready", "status": cond[0], "reason": cond[1], "message": cond[2],
                                        "lastTransitionTime": iso(w.real(n["since"]))}]}}
        if n["cordoned"]:
            o["spec"]["unschedulable"] = True
            o["spec"]["taints"] = [{"key": "node.kubernetes.io/unschedulable", "effect": "NoSchedule"}]
        return o

    def event(self, w, t, about, reason, message, typ="Normal", component="kubelet", host=None):
        n = self.state["events"] = self.state.get("events", 0) + 1
        kind, name, uid = about
        at = iso(w.real(t))
        o = {"apiVersion": "v1", "kind": "Event",
             "metadata": {"name": f"{name}.{h('ev', w.seed, n, n=16)}", "namespace": NAMESPACE if kind != "Node"
                          else "default", "uid": huid("event", w.seed, n), "resourceVersion": "0",
                          "creationTimestamp": at},
             "involvedObject": {"kind": kind, "name": name, "uid": uid,
                                **({"namespace": NAMESPACE} if kind != "Node" else {})},
             "reason": reason, "message": message, "type": typ, "count": 1, "firstTimestamp": at,
             "lastTimestamp": at, "source": {"component": component, **({"host": host} if host else {})},
             "reportingComponent": component}
        return o

    # ---- the stream
    def put(self, w, out, t, typ, obj):
        rv = self.state["rv"] = self.state.get("rv", 0) + 1
        obj["metadata"]["resourceVersion"] = str(rv)
        at = w.real(t)
        out.append([at + 0.5, at, {"event": "k8s.watch", "data": {"type": typ, "object": obj, "time": iso(at)}}])

    def start(self, w, out):
        t = w.m * MIN
        for n in sorted(w.nodes.values(), key=lambda n: n["name"]):
            self.put(w, out, t, "ADDED", self.node(w, n))
        for svc in w.svc:
            self.put(w, out, t, "ADDED", self.deployment(w, svc))
            for name in w.svc[svc]["rs"]:
                self.put(w, out, t, "ADDED", self.rs(w, svc, name))
            if not SERVICES[svc].get("worker"):
                self.put(w, out, t, "ADDED", self.hpa(w, svc, t))
        for p in sorted(w.pods.values(), key=lambda p: p["name"]):
            self.put(w, out, t, "ADDED", self.pod(w, p, p["created"]))
        self.state["ready"] = {svc: sorted(p["name"] for p in w.pods.values() if p["svc"] == svc and p["ready"])
                               for svc in w.svc}

    def render(self, w, m, haps, rng, out):
        put = lambda t, typ, obj: self.put(w, out, t, typ, obj)       # noqa: E731
        ev = lambda t, *a, **k: put(t, "ADDED", self.event(w, t, *a, **k))   # noqa: E731
        for x in haps:
            t, k, e = x["t"], x["k"], x["e"]
            if k == "pod":
                p = x["pod"]
                ref = ("Pod", p["name"], p["uid"])
                image = f"{REGISTRY}/{p['svc']}:{p['version']}"
                if e == "created":
                    put(t, "ADDED", self.pod(w, p, t))
                elif e == "unschedulable":
                    if p["unschedulable"] == t:
                        put(t, "MODIFIED", self.pod(w, p, t))
                    n = x["nodes"]
                    ev(t, ref, "FailedScheduling", f"0/{n} nodes are available: {n} Insufficient cpu. preemption: "
                       f"0/{n} nodes are available: {n} No preemption victims found for incoming pod.",
                       "Warning", "default-scheduler")
                elif e == "scheduled":
                    put(t, "MODIFIED", self.pod(w, p, t))
                    ev(t, ref, "Scheduled", f"Successfully assigned {NAMESPACE}/{p['name']} to {p['node']}",
                       component="default-scheduler")
                elif e == "pulled":
                    ev(t, ref, "Pulled", f'Successfully pulled image "{image}" in {x["took"]}s', host=p["node"])
                elif e in ("started", "restarted"):
                    if e == "restarted":
                        ev(t, ref, "Pulled", f'Container image "{image}" already present on machine',
                           host=p["node"])
                    ev(t, ref, "Created", f"Created container {p['svc']}", host=p["node"])
                    ev(t, ref, "Started", f"Started container {p['svc']}", host=p["node"])
                    put(t, "MODIFIED", self.pod(w, p, t))
                elif e == "ready":
                    put(t, "MODIFIED", self.pod(w, p, t))
                elif e == "oomkilled":
                    put(t, "MODIFIED", self.pod(w, p, t, backoff=x["backoff"]))
                    ev(t, ref, "OOMKilled", f"Container {p['svc']} was OOMKilled (exit code 137): memory limit "
                       f"{SERVICES[p['svc']]['mem_mi']}Mi", "Warning", host=p["node"])
                    if x["backoff"] > 10:
                        ev(t, ref, "BackOff", f"Back-off restarting failed container {p['svc']} in pod "
                           f"{p['name']}_{NAMESPACE}({p['uid']})", "Warning", host=p["node"])
                elif e == "unready":
                    put(t, "MODIFIED", self.pod(w, p, t))
                    ev(t, ref, "NodeNotReady", "Node is not ready", "Warning", "node-controller")
                elif e == "terminating":
                    why = x.get("why")
                    if why == "Evicted":
                        ev(t, ref, "Evicted", f"Evicted: node {p['node']} is being drained (cluster autoscaler "
                           f"scale down)", "Warning", "cluster-autoscaler")
                    elif why == "NodePressure":
                        ev(t, ref, "Evicted", f"The node was low on resource: memory. Threshold quantity: 100Mi, "
                           f"available: 61Mi. Container {p['svc']} was using {round(p['mem'])}Mi, request is "
                           f"{SERVICES[p['svc']]['mem_mi']}Mi.", "Warning", host=p["node"])
                    elif why == "TaintManagerEviction":
                        ev(t, ref, "TaintManagerEviction", f"Marking for deletion Pod {NAMESPACE}/{p['name']}",
                           component="taint-eviction-controller")
                    put(t, "MODIFIED", self.pod(w, p, t))
                    if p["node"]:
                        ev(t + 0.01, ref, "Killing", f"Stopping container {p['svc']}", host=p["node"])
                elif e == "deleted":
                    put(t, "DELETED", self.pod(w, p, t))
            if k == "pod" and "ready" in self.state:      # the Deployment's readyReplicas, as it changes
                p = x["pod"]
                now = self.state["ready"].setdefault(p["svc"], [])
                if (e == "ready") != (p["name"] in now) and (e == "ready" or p["name"] in now):
                    if e == "ready":
                        now.append(p["name"])
                    else:
                        now.remove(p["name"])
                    put(t + 0.02, "MODIFIED", self.deployment(w, p["svc"]))
            if k == "rs":
                svc = x["svc"]
                ref = ("ReplicaSet", x["rs"], huid("rs", w.seed, x["rs"]))
                if e == "created":
                    put(t, "ADDED", self.rs(w, svc, x["rs"], 0))
                elif e == "scaled":
                    put(t, "MODIFIED", self.rs(w, svc, x["rs"], x["replicas"]))
                    word = "up" if x["replicas"] > x["old"] else "down"
                    ev(t, ("Deployment", svc, huid("deploy", w.seed, svc)), "ScalingReplicaSet",
                       f"Scaled {word} replica set {x['rs']} from {x['old']} to {x['replicas']}",
                       component="deployment-controller")
                elif e == "created-pod":
                    ev(t, ref, "SuccessfulCreate", f"Created pod: {x['pod']}",
                       component=x.get("by", "replicaset-controller"))
                elif e == "deleted-pod":
                    ev(t, ref, "SuccessfulDelete", f"Deleted pod: {x['pod']}",
                       component=x.get("by", "replicaset-controller"))
                elif e == "status":                       # a pod made or deleted by a client: its status
                    put(t + 0.01, "MODIFIED", self.rs(w, svc, x["rs"]))
            elif k == "hpa":
                svc = x["svc"]
                if e == "rescaled":
                    self.state.setdefault("scaled", {})[svc] = iso(w.real(t))
                    word = "above" if x["replicas"] > x["old"] else "below"
                    put(t, "MODIFIED", self.hpa(w, svc, t))
                    ev(t, ("HorizontalPodAutoscaler", svc, huid("hpa", w.seed, svc)), "SuccessfulRescale",
                       f"New size: {x['replicas']}; reason: cpu resource utilization (percentage of request) "
                       f"{word} target", component="horizontal-pod-autoscaler")
                elif e == "max":
                    put(t, "MODIFIED", self.hpa(w, svc, t))
            elif k == "external":                         # the handover switched: its annotation
                put(t, "MODIFIED", self.deployment(w, x["svc"]))
            elif k == "deploy" and e in ("started", "completed"):
                g = self.state.setdefault("gen", {})
                if e == "started":
                    g[x["svc"]] = g.get(x["svc"], 1) + 1
                put(t, "MODIFIED", self.deployment(w, x["svc"]))
            elif k == "node":
                n = x["node"]
                ref = ("Node", n["name"], n["uid"])
                if e == "added":
                    put(t, "ADDED", self.node(w, n))
                    ev(t, ref, "RegisteredNode", f"Node {n['name']} event: Registered Node {n['name']} in "
                       f"Controller", component="node-controller")
                elif e in ("ready", "notready"):
                    put(t, "MODIFIED", self.node(w, n))
                    word = "NodeReady" if e == "ready" else "NodeNotReady"
                    ev(t, ref, word, f"Node {n['name']} status is now: {word}",
                       "Normal" if e == "ready" else "Warning", "kubelet" if e == "ready" else "node-controller",
                       host=n["name"] if e == "ready" else None)
                elif e == "cordoned":
                    put(t, "MODIFIED", self.node(w, n))
                    ev(t, ref, "NodeNotSchedulable", f"Node {n['name']} status is now: NodeNotSchedulable",
                       host=n["name"])
                elif e == "removed":
                    put(t, "DELETED", self.node(w, n))
                    ev(t, ref, "RemovingNode", f"Node {n['name']} event: Removing Node {n['name']} from "
                       f"Controller", component="node-controller")
            elif k == "minute":
                svc, row = e, x["row"]
                put(t, "MODIFIED", self.hpa(w, svc, t, row))
                if self.args.sensors:
                    at = w.real(t)
                    out.append([at + 0.5, at, {"reading": round(row["pods_ready"], 2),
                                               "sensor": f"{svc}-pods.main"}])
            elif k == "infra":                            # each running pod's usage, as the metrics API has it
                at = w.real(t)
                for p in x["pods"]:
                    out.append([at + 1.0, at, {"event": "k8s.metrics", "data": {"time": iso(at), "object": {
                        "apiVersion": "metrics.k8s.io/v1beta1", "kind": "PodMetrics",
                        "metadata": {"name": p["name"], "namespace": NAMESPACE, "creationTimestamp": iso(at),
                                     "labels": {"app": p["svc"]}},
                        "timestamp": iso(at - 15), "window": "30s",
                        "containers": [{"name": p["svc"], "usage": {"cpu": f"{max(1, round(p['cpu_m']))}m",
                                                                    "memory": f"{round(p['mem_mi'] * 1024)}Ki"}}]}}}])
                    if getattr(self.args, "metrics", False):                # with --metrics, as the kubelet's cAdvisor names them
                        cpu = self.state.setdefault("cpu_s", {})
                        cpu[p["name"]] = round(cpu.get(p["name"], 0.0) + p["cpu_m"] / 1000 * MIN, 3)
                        lab = {"namespace": NAMESPACE, "pod": p["name"], "container": p["svc"]}
                        self.sample(out, at + 1.0, at, "container_memory_working_set_bytes", lab,
                                    round(p["mem_mi"] * 1024 * 1024))
                        self.sample(out, at + 1.0, at, "container_cpu_usage_seconds_total", lab, cpu[p["name"]])
                if getattr(self.args, "metrics", False):                    # (a pod gone: its counter forgotten)
                    live = {p["name"] for p in x["pods"]}
                    self.state["cpu_s"] = {k: v for k, v in self.state.get("cpu_s", {}).items() if k in live}
                    for svc, s in w.svc.items():         # as kube-state-metrics names them
                        ready = sum(1 for p in w.pods.values() if p["svc"] == svc and p["ready"])
                        self.sample(out, at + 1.0, at, "kube_deployment_status_replicas_ready",
                                    {"namespace": NAMESPACE, "deployment": svc}, ready)
                        if SERVICES[svc].get("worker"):
                            continue
                        self.sample(out, at + 1.0, at, "kube_horizontalpodautoscaler_status_desired_replicas",
                                    {"namespace": NAMESPACE, "horizontalpodautoscaler": svc}, s.get("desired", s["replicas"]))


if __name__ == "__main__":
    main(K8s, __doc__)
