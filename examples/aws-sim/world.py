#!/usr/bin/env python3
"""The shared world: one company running one product (a shop: web, api, checkout, search on Kubernetes behind a load
balancer; api and checkout on an orders database), minute by minute, and the load on it. The fast and medium streams
(k8s_stream.py, lb_stream.py, deploy_stream.py, paging_stream.py, and the AWS account's: ec2_stream.py, ebs_stream.py,
ecs_stream.py, rds_stream.py) each run a copy of this world and print their own view of it; this file's own stream
prints the load and the services' own metrics, and writes world.jsonl, which the slow streams (helpdesk_stream.py)
read.

The world is a small queueing model, not random noise:
- the load: each service's offered requests a second follow a diurnal curve (lowest at 03:00 UTC, highest at 15:00),
  a weekly shape (weekends at 65%), a slow organic growth (3% a week), short organic bursts, and noise;
- capacity: the ready pods (each its own workers, a request taking the service's time), as an M/M/c queue: latency's
  percentiles and the overload's shed requests follow utilisation (Erlang C);
- the HPA is a real controller on CPU (target 60%, a five-minute stabilisation on the way down), the deployment
  controller rolls out a new version 25% at a time, the scheduler packs pods onto nodes, and a cluster autoscaler adds
  a node when a pod cannot be scheduled and drains one that is under half used;
- monitoring: alert rules on the minute's numbers, a page to the on-call person, an incident declared, a responder
  who rolls back a bad version or raises the HPA's ceiling, a postmortem days later;
- deploys: a few a day per service, in working hours (weekdays 13:00 to 22:00 UTC): build, tests (some fail), a
  rollout; a canary check rolls back web and checkout by itself when errors rise;
- the orders database (an RDS instance): the api's and checkout's queries and the batch jobs' are its load, a query's
  time 1 / (1 - u) of its own; each api and checkout pod holds a pool of connections, and when they are all in use
  queries wait for one (a stock, kept in db["wait"] and printed by no stream: the hidden quantity, README.md) and give
  up after 2 s, failing their requests; a request's database time adds to its latency and a little to its worker's;
- the machines: each node an EC2 instance with an EBS root volume, its CPU and disk work its pods'; the batch jobs
  (ECS tasks) a schedule starts, which load the database at night.

Lines of this file's own stream: load.minute (a service's offered load and its parts) and app.metrics (a service's
own metrics as a metrics agent ships them: requests in flight and queued; for api and checkout, the pools'
connections used, idle and their size), each a line per service per minute.

Faults (--scenario NAME[:TARGET][@WHEN], repeatable; WHEN a duration after the world was made, negative for the
history before it; without @, 10 minutes after; batch: after --start, default 2 h):
  bad-deploy         a version that fails a quarter of its requests (default api), until it is rolled back
  memory-leak        a version whose pods grow until OOMKilled, faster under load (default search), until a fix
  node-failure       a node stops answering (NotReady); its pods are evicted after 5 minutes, it is replaced
  traffic-spike      the offered load rises threefold for 30 to 60 minutes (default web and api)
  dependency-outage  the orders database is slow (every query 40 to 140 ms slower) for 20 to 75 minutes
  random             faults at random under --seed, about one every 12 simulated hours (the default)
  none               no random faults (only the named ones)
  pod-loss           a ready pod of the target (default mailer) is lost now and then: evicted by its kubelet, the
                     node short of memory, so its container is not restarted and only its ReplicaSet replaces it; at
                     random, on average once every --loss-every (default 20m), the times drawn from the seed alone
                     (the same in every run, whoever replaces the pods). A target that is not a service of the shop
                     is added as a worker: a Deployment of one pod, no load, no HPA, no deploys. Several targets:
                     pod-loss:mailer,resizer. Named alone, no random faults (add random for them)

The handover (README.md, *The handover experiment*): --external-controller replicaset:SERVICE (repeatable, or
replicaset:A,B) turns the simulator's ReplicaSet controller off for those Deployments: their lost pods stay lost and
nothing makes replacements. Their Deployments carry the annotation shop.example.com/replicaset-controller: external.
Something outside then acts as the API server's clients do, through commands appended to --commands (default
commands.jsonl beside --world-def), one JSON object a line, each read once by every stream:
  {"create_pod": {"deployment": D | "replicaset": RS, "key": K}, "at": EPOCH, "by": WHO}
      a pod in D's current ReplicaSet (or RS), as its controller makes one: Pod ADDED, SuccessfulCreate (its source
      the caller, WHO), ReplicaSet MODIFIED; then scheduled, pulled, started and ready as any pod. Keyed: a create
      with a key already used (the last day's) makes nothing, so a repeated command never makes two pods
  {"delete_pod": {"pod": NAME}, "at": EPOCH, "by": WHO}         a pod deleted (Terminating, then DELETED); once
  {"set_external": {"replicaset": SERVICE, "on": true|false}, "at": EPOCH}   the switch, while the world runs
at is when the caller sent it (the real time); a command is applied at that moment of the world, so every stream
applies it the same way. One without at is applied when it is read (each stream on its own: give at). The truth
about every controller in the world, the ReplicaSet's among them, is loops.yaml.

One world for every stream. The world is defined once, in --world-def (default .world.json beside the state: the
seed, the scenarios, when it starts and its speed), by whichever stream starts first; every stream then simulates the
same world from it, deterministically: each simulated minute draws from a generator seeded by the seed and the
minute alone, so how the ticks are cut never changes what happens. A new world starts a day before it was made (its
history, so the HPA, the nodes and the deploys have settled), and each stream prints only its own --backfill of it.

world.jsonl (--world; this stream writes it, a line per service per simulated minute, appended as each minute ends):
  {"t": EPOCH, "time": ISO, "sim": SECONDS, "service": NAME, "rps": n, "p95_ms": n, "error_rate": x,
   "incident": ID|null, "deploy": VERSION}
t is the minute's start as every stream stamps it (the real time the simulated minute maps to); read it with
WorldReader (follows the file as it grows; at(t, service)) or read_world(path).

Time: as sim_common.py (real = R0 + (sim - S0) / speed), at --speed 1 by default: the world's minutes are real
minutes. Modes: batch | tick | live | serve, as the other streams. Standard library only.
"""

import argparse
import bisect
import hashlib
import heapq
import json
import math
import os
import random
import sys
import time
import uuid
from datetime import datetime, timezone

from sim_common import cloudwatch_sample, duration, exposition, iso, iso_ms, printed, when

MIN = 60.0
HOUR = 3600.0
DAY = 86400.0
WEEK = 7 * DAY
HISTORY = DAY               # a new world starts this long before it was made
NAMESPACE = "shop"
REGISTRY = "registry.example.com/shop"
CLUSTER = "prod-1"
PEOPLE = ["ana", "ben", "chen", "dara", "eli", "fay", "gus", "hana"]

# Each service: its peak offered requests a second, a request's time (ms) and the workers in a pod (so a pod serves
# k * 1000 / s_ms a second), its CPU request (millicores) and memory (MiB: limit, resident at start), the HPA's
# bounds, its latency objective for p95, and what it waits on.
SERVICES = {
    "web": {"rps": 150, "s_ms": 40, "k": 2, "cpu_m": 500, "mem_mi": 512, "mem_base": 180, "min": 3, "max": 20,
            "slo_ms": 300, "deps": [], "canary": True},
    "api": {"rps": 250, "s_ms": 60, "k": 3, "cpu_m": 500, "mem_mi": 768, "mem_base": 260, "min": 3, "max": 30,
            "slo_ms": 400, "deps": ["orders-db"], "canary": False},
    "checkout": {"rps": 40, "s_ms": 150, "k": 2, "cpu_m": 1000, "mem_mi": 1024, "mem_base": 400, "min": 2, "max": 12,
                 "slo_ms": 1000, "deps": ["orders-db"], "canary": True},
    "search": {"rps": 90, "s_ms": 80, "k": 2, "cpu_m": 750, "mem_mi": 1024, "mem_base": 350, "min": 2, "max": 16,
               "slo_ms": 500, "deps": [], "canary": False},
}
NODE_M = 3500               # a node's allocatable CPU (millicores)
MIN_NODES = 3
HPA_TARGET = 0.6
FAULTS = ["bad-deploy", "memory-leak", "node-failure", "traffic-spike", "dependency-outage"]
DEFAULT_TARGET = {"bad-deploy": "api", "memory-leak": "search", "traffic-spike": "web,api",
                  "dependency-outage": "orders-db", "node-failure": "", "pod-loss": "mailer"}
# A worker the pod-loss scenario adds when its target is no service of the shop: one pod, no load, no HPA
WORKER = {"rps": 0, "s_ms": 1, "k": 1, "cpu_m": 100, "mem_mi": 256, "mem_base": 120, "min": 1, "max": 1,
          "slo_ms": 1000, "deps": [], "canary": False, "worker": True}
LOSS_EVERY = 20 * MIN
POD_CHARS = "bcdfghjklmnpqrstvwxz2456789"   # what Kubernetes draws a pod's suffix from
QUANT = {"p50": 0.8, "p95": 2.0, "p99": 3.2}  # a request's own time at each percentile, times its mean

# The orders database: an RDS instance the api and checkout query (and the batch jobs, at night). Its queries take
# their own time, longer as its CPU fills (an M/M/1's 1 / (1 - u)); a dependency-outage adds to every query.
DB = "orders-db"
DB_CLASS = "db.r6g.xlarge"
DB_QPS = 4000.0             # the queries a second it answers at full CPU
DB_READ_MS, DB_WRITE_MS = 1.2, 2.6                   # a read's and a write's own time on an idle database
DB_ALLOC_GB, DB_USED_GB = 500, 212.0                 # its storage, and what the world starts with used
ROW_BYTES = 60              # what a write adds to the storage used, on average (rows, indexes, WAL kept)
QUERIES = {"api": (2.5, 0.25), "checkout": (6.0, 0.4)}   # a request's queries, and the share that writes
POOL = {"api": 8, "checkout": 6}  # each pod's connection pool, opened when its container starts (min idle = max)
POOL_TIMEOUT = 2.0          # seconds a query waits for a connection before its request fails
HOLD = 0.03                 # the share of a request's database time that holds its worker (a slow database holds
                            # the api's workers, so their utilisation rises)
# The batch jobs (ECS Fargate tasks, started by a schedule): each task holds two connections and queries the database
# while it runs.
JOBS = {"orders-export": {"minute": 5, "tasks": 1, "mins": (3, 8), "qps": 60, "cpu": "512", "memory": "1024"},
        "reports-nightly": {"hour": 2, "tasks": 3, "mins": (25, 60), "qps": 140, "cpu": "1024", "memory": "4096"}}
TASK_FLOW = ["PROVISIONING", "PENDING", "ACTIVATING", "RUNNING", "DEACTIVATING", "STOPPING", "DEPROVISIONING",
             "STOPPED"]
# The nodes' EBS volumes (gp3, a root volume each): the disk operations a request makes on its pod's node
IO = {"web": 0.05, "api": 0.3, "checkout": 0.6, "search": 1.2}
VOL_IOPS = 3000.0           # gp3's baseline
INSTANCE_TYPE = "m6i.xlarge"
AMI = "ami-0f3a9c2b7d4e61a58"                        # the nodes' image (an EKS-optimized one)


def hexid(*parts, n=17) -> str:
    """A stable hex id from parts (an instance's, a volume's)."""
    return hashlib.sha256(":".join(map(str, parts)).encode()).hexdigest()[:n]


def h(*parts, n=10) -> str:
    """A stable name from parts (a replica set's hash, an object's uid)."""
    d = hashlib.sha256(":".join(map(str, parts)).encode()).digest()
    return "".join(POD_CHARS[b % len(POD_CHARS)] for b in d[:n])


def huid(*parts) -> str:
    return str(uuid.UUID(bytes=hashlib.sha256(":".join(map(str, parts)).encode()).digest()[:16], version=4))


def erlang_c(n: int, a: float) -> float:
    """The chance a request waits, in an M/M/n queue offered a erlangs."""
    if a <= 0:
        return 0.0
    if a >= n:
        return 1.0
    b = 1.0
    for i in range(1, n + 1):
        b = a * b / (i + a * b)
    rho = a / n
    return b / (1 - rho + rho * b)


def parse_scenario(s: str) -> dict:
    name, _, at = s.partition("@")
    name, _, target = name.partition(":")
    if name not in FAULTS + ["pod-loss", "random", "none"]:
        raise argparse.ArgumentTypeError(f"{s!r}: a scenario is one of "
                                         f"{', '.join(FAULTS + ['pod-loss', 'random', 'none'])}")
    neg = at.startswith("-")
    return {"kind": name, "target": target or DEFAULT_TARGET.get(name, ""),
            "at": (-duration(at[1:]) if neg else duration(at)) if at else None}


def services() -> list[str]:
    """The shop's own services (not the workers a pod-loss scenario adds)."""
    return [k for k, c in SERVICES.items() if not c.get("worker")]


class World:
    def __init__(self, seed: int = 7, scenarios=("random",), start: float = 0.0, speed: float = 1.0,
                 origin: float | None = None, default_at: float = 10 * MIN, external=(),
                 loss_every: float = LOSS_EVERY):
        self.seed, self.speed = seed, speed
        self.start = start                                   # the real time of simulated second 0
        self.origin = start + HISTORY / speed if origin is None else origin   # when the world was made
        self.scenarios = [x if isinstance(x, dict) else parse_scenario(x) for x in scenarios]
        self.m = 0                                           # the next minute to simulate
        self.seq = 0
        self.agenda: list[list] = []                         # [t, seq, action, arg]: what is due, by time
        self.n = {"pod": 0, "node": 0, "run": 1000, "inc": 1000 + seed % 100 * 10, "page": 100, "alert": 0}
        self.svc: dict[str, dict] = {}
        self.nodes: dict[str, dict] = {}
        self.pods: dict[str, dict] = {}
        self.faults: dict[str, dict] = {}                   # id: a fault, planned or under way
        self.pipes: dict[str, dict] = {}
        self.alerts: dict[str, dict] = {}
        self.pages: dict[str, dict] = {}
        self.incidents: dict[str, dict] = {}
        self.oncall = 0
        self.next_random = None
        self.last: dict[str, dict] = {}                      # each service's last minute
        # the orders database: storage used, each pool's queries waiting for a connection (a stock no stream prints),
        # a backup under way; and the batch jobs' tasks
        self.db = {"used_gb": DB_USED_GB, "wait": {s: 0.0 for s in POOL}, "backup": None}
        self.tasks: dict[str, dict] = {}
        self._out: list = []
        self._acc: dict = {}
        rng = random.Random(f"world:{seed}:init")
        osim = (self.origin - start) * speed
        for sc in self.scenarios:
            if sc["kind"] in FAULTS:
                at = osim + (sc["at"] if sc["at"] is not None else default_at)
                self.plan_fault(rng, sc["kind"], sc["target"], max(at, MIN))
        if any(sc["kind"] == "random" for sc in self.scenarios) or not self.scenarios:
            self.next_random = rng.uniform(2, 12) * HOUR
        self.init_cluster(rng)
        # the handover (none unless asked: the default world is unchanged): pod-loss's targets, the Deployments whose
        # ReplicaSet controller is outside, and the keys of the commands applied
        losses = [sc for sc in self.scenarios if sc["kind"] == "pod-loss"]
        if losses or external:
            self.losses = [{"svc": x, "from": osim + (sc["at"] if sc["at"] is not None else default_at)}
                           for sc in losses for x in sc["target"].split(",") if x]
            self.loss_every = loss_every
            self.workers = [x["svc"] for x in self.losses if x["svc"] not in services()]
            self.external = sorted({x.split(":", 1)[1] for e in external for x in e.split(",")
                                    if x.startswith("replicaset:")} |
                                   {x for e in external for x in e.split(",") if ":" not in x})
            self.keys = {}
            for name in self.workers:
                self.add_worker(name)

    # ---- state
    def dump(self) -> dict:
        return {k: v for k, v in vars(self).items() if not k.startswith("_")}

    @classmethod
    def load(cls, d: dict) -> "World":
        w = cls.__new__(cls)
        vars(w).update(d)
        w._out, w._acc = [], {}
        for name in d.get("workers", []):
            SERVICES.setdefault(name, dict(WORKER))
        if "db" not in d:                                    # (a world saved before the database and the jobs)
            w.db = {"used_gb": DB_USED_GB, "wait": {s: 0.0 for s in POOL}, "backup": None}
            w.tasks = {}
            for n in w.nodes.values():
                n.setdefault("instance", f"i-{hexid('i', w.seed, n['name'])}")
                n.setdefault("volume", f"vol-{hexid('vol', w.seed, n['name'])}")
        return w

    # ---- time
    def real(self, sim: float) -> float:
        return self.start + sim / self.speed

    def sim(self, real: float) -> float:
        return (real - self.start) * self.speed

    def cal(self, sim: float) -> datetime:
        """The world's calendar at simulated time sim (at --speed 1, the real time)."""
        return datetime.fromtimestamp(self.start + sim, timezone.utc)

    def at(self, t: float, action: str, arg=None) -> None:
        self.seq += 1
        heapq.heappush(self.agenda, [t, self.seq, action, arg])

    def emit(self, t: float, kind: str, ev: str, **kw) -> None:
        self._out.append({"t": t, "k": kind, "e": ev, **kw})

    # ---- the start
    def init_cluster(self, rng) -> None:
        for name in services():
            c = SERVICES[name]
            v = f"v{rng.randint(1, 4)}.{rng.randint(5, 40)}.{rng.randint(0, 9)}"
            rs = self.rs_name(name, v)
            self.svc[name] = {"versions": {v: {"bad": 0.0, "leak": 0.0}}, "version": v, "current": rs,
                              "rs": {rs: {"version": v, "replicas": c["min"], "revision": 1}}, "revision": 1,
                              "replicas": c["min"], "max": c["max"], "hist": [], "cpu": None, "rollout": None,
                              "history": [v], "flaw": {}}
        for _ in range(MIN_NODES):
            self.add_node(rng, 0.0, ready=True)
        for name in services():
            for _ in range(SERVICES[name]["min"]):
                p = self.new_pod(rng, name, self.svc[name]["current"], 0.0, quiet=True)
                node = self.place(p)
                p.update({"node": node, "phase": "Running", "ready": True, "state": "running", "step": None,
                          "next": None, "since": 0.0})

    def add_worker(self, name: str) -> None:
        """A worker: a Deployment of one pod, running from the start, drawing from a generator of its own (the rest
        of the world's draws are as without it, until it runs on a node)."""
        SERVICES.setdefault(name, dict(WORKER))
        rng = random.Random(f"world:{self.seed}:worker:{name}")
        v = f"v1.{rng.randint(0, 9)}.{rng.randint(0, 9)}"
        rs = self.rs_name(name, v)
        self.svc[name] = {"versions": {v: {"bad": 0.0, "leak": 0.0}}, "version": v, "current": rs,
                          "rs": {rs: {"version": v, "replicas": 1, "revision": 1}}, "revision": 1, "replicas": 1,
                          "max": 1, "hist": [], "cpu": None, "rollout": None, "history": [v], "flaw": {}}
        p = self.new_pod(rng, name, rs, 0.0, quiet=True)
        p.update({"node": self.place(p), "phase": "Running", "ready": True, "state": "running", "step": None,
                  "next": None, "since": 0.0})

    def rs_name(self, svc: str, version: str) -> str:
        return f"{svc}-{h(svc, version, self.seed)}"

    # ---- nodes
    def add_node(self, rng, t: float, ready=False) -> dict:
        self.n["node"] += 1
        k = self.n["node"]
        name = f"ip-10-1-{k // 250 + 16}-{k % 250 + 4}.ec2.internal"
        n = {"name": name, "uid": huid("node", self.seed, k), "state": "Ready" if ready else "NotReady",
             "created": t, "since": t, "low_since": None, "cordoned": False, "ip": f"10.1.{k // 250 + 16}.{k % 250 + 4}",
             "zone": ["a", "b", "c"][k % 3], "instance": f"i-{hexid('i', self.seed, name)}",
             "volume": f"vol-{hexid('vol', self.seed, name)}"}
        self.nodes[name] = n
        if not ready:
            self.emit(t, "node", "added", node=dict(n))
            self.at(t + rng.uniform(90, 180), "node", [name, "ready"])
        return n

    def used_m(self, node: str) -> int:
        return sum(SERVICES[p["svc"]]["cpu_m"] for p in self.pods.values() if p["node"] == node)

    def place(self, p: dict) -> str | None:
        """The scheduler: the Ready, uncordoned node with room that is already the most used (bin packing)."""
        need = SERVICES[p["svc"]]["cpu_m"]
        best = None
        for n in sorted(self.nodes.values(), key=lambda n: n["name"]):
            if n["state"] != "Ready" or n["cordoned"]:
                continue
            used = self.used_m(n["name"])
            if used + need <= NODE_M and (best is None or used > best[0]):
                best = (used, n["name"])
        return best[1] if best else None

    # ---- pods
    def new_pod(self, rng, svc: str, rs: str, t: float, quiet=False) -> dict:
        self.n["pod"] += 1
        k = self.n["pod"]
        x = (k * 7919 + self.seed * 104729) % len(POD_CHARS) ** 5          # a bijection: no suffix twice
        suffix = "".join(POD_CHARS[x // len(POD_CHARS) ** i % len(POD_CHARS)] for i in range(5))
        version = self.svc[svc]["rs"][rs]["version"]
        p = {"name": f"{rs}-{suffix}", "uid": str(uuid.UUID(int=rng.getrandbits(128), version=4)), "svc": svc,
             "rs": rs, "version": version, "ip": f"10.{64 + k // 64516}.{k // 254 % 254 + 1}.{k % 254 + 1}",
             "node": None, "phase": "Pending", "ready": False, "state": "pending", "restarts": 0, "recent": [],
             "mem": float(SERVICES[svc]["mem_base"]), "created": t, "since": None, "why": None,
             "step": "schedule", "next": t + rng.uniform(0.2, 1.5)}
        self.pods[p["name"]] = p
        if not quiet:
            self.emit(t, "pod", "created", pod=dict(p))
            self.at(p["next"], "pod", p["name"])
        return p

    def ready(self, p: dict, t: float, on: bool, why=None) -> None:
        a = self._acc.setdefault(p["svc"], 0.0)
        if on and not p["ready"]:
            p["rf"] = t
        elif not on and p["ready"]:
            self._acc[p["svc"]] = a + max(0.0, t - p.get("rf", t))
            p["rf"] = None
        p["ready"] = on

    def pod_step(self, rng, t: float, name: str) -> None:
        p = self.pods.get(name)
        if p is None or p["next"] is None or abs(p["next"] - t) > 1e-6:
            return                                               # superseded
        s = p["step"]
        p["next"] = None
        if s == "schedule":
            node = self.place(p)
            if node is None:
                p["unschedulable"] = p.get("unschedulable") or t
                ready_nodes = sum(1 for n in self.nodes.values() if n["state"] == "Ready" and not n["cordoned"])
                self.emit(t, "pod", "unschedulable", pod=dict(p), nodes=ready_nodes)
                p["step"], p["next"] = "schedule", t + 60
            else:
                p.update({"node": node, "unschedulable": None})
                self.emit(t, "pod", "scheduled", pod=dict(p))
                p["step"], p["next"] = "pulled", t + rng.uniform(2, 12)
        elif s == "pulled":
            self.emit(t, "pod", "pulled", pod=dict(p), took=round(rng.uniform(1.5, 9), 2))
            p["step"], p["next"] = "started", t + rng.uniform(0.5, 2.5)
        elif s == "started":
            restart = p["state"] in ("oom", "backoff")
            p.update({"phase": "Running", "state": "running", "since": t})
            self.emit(t, "pod", "restarted" if restart else "started", pod=dict(p))
            p["step"], p["next"] = "ready", t + rng.uniform(5, 20)
        elif s == "ready":
            self.ready(p, t, True)
            self.emit(t, "pod", "ready", pod=dict(p))
        elif s == "deleted":
            self.ready(p, t, False)
            self.emit(t, "pod", "deleted", pod=dict(p))
            del self.pods[name]
            return
        if p["next"] is not None:
            self.at(p["next"], "pod", name)

    def terminate(self, rng, p: dict, t: float, why: str) -> None:
        """Delete a pod: Terminating now (not ready), gone after its grace."""
        if p["state"] == "terminating":
            return
        self.ready(p, t, False)
        p.update({"state": "terminating", "why": why, "deleting": t})
        self.emit(t, "pod", "terminating", pod=dict(p), why=why)
        stuck = p["node"] and self.nodes.get(p["node"], {}).get("state") == "NotReady"
        if p["node"] is None:
            p["step"], p["next"] = "deleted", t + rng.uniform(0.1, 1)
        elif stuck:
            p["step"], p["next"] = "deleted", None                  # its kubelet is gone: until the node is
        else:
            p["step"], p["next"] = "deleted", t + rng.uniform(2, 30)
        if p["next"] is not None:
            self.at(p["next"], "pod", p["name"])

    def oom(self, rng, p: dict, t: float) -> None:
        self.ready(p, t, False)
        p["recent"] = [x for x in p["recent"] if x > t - 10 * MIN] + [t]
        p["restarts"] += 1
        p["mem"] = float(SERVICES[p["svc"]]["mem_base"])
        back = min(300.0, 10.0 * 2 ** (len(p["recent"]) - 1))
        p.update({"state": "backoff" if back > 10 else "oom", "phase": "Running"})
        self.emit(t, "pod", "oomkilled", pod=dict(p), backoff=back)
        p["step"], p["next"] = "started", t + back + rng.uniform(0.5, 2)
        self.at(p["next"], "pod", p["name"])

    def live(self, svc: str, rs: str | None = None) -> list[dict]:
        return [p for p in self.pods.values() if p["svc"] == svc and p["state"] != "terminating"
                and (rs is None or p["rs"] == rs)]

    # ---- the deployment controller
    def scale_rs(self, rng, t: float, svc: str, rs: str, n: int) -> None:
        r = self.svc[svc]["rs"][rs]
        if r["replicas"] != n:
            self.emit(t, "rs", "scaled", svc=svc, rs=rs, version=r["version"], old=r["replicas"], replicas=n,
                      revision=r["revision"])
            r["replicas"] = n
        pods = self.live(svc, rs)
        for _ in range(n - len(pods)):
            p = self.new_pod(rng, svc, rs, t)
            self.emit(t, "rs", "created-pod", svc=svc, rs=rs, pod=p["name"])
        if len(pods) > n:
            order = sorted(pods, key=lambda p: (p["ready"], p["state"] == "running", -p["created"]))
            for p in order[:len(pods) - n]:
                self.terminate(rng, p, t, "ScaledDown")
                self.emit(t, "rs", "deleted-pod", svc=svc, rs=rs, pod=p["name"])

    def reconcile(self, rng, t: float) -> None:
        for name, s in self.svc.items():
            if name in getattr(self, "external", ()):
                continue                                         # its ReplicaSet controller is outside
            n, cur = s["replicas"], s["current"]
            olds = [k for k, r in s["rs"].items() if k != cur and r["replicas"] > 0]
            if not olds:
                self.scale_rs(rng, t, name, cur, n)
                # a pod deleted under it (a node lost, an eviction) is replaced by scale_rs
                if s["rollout"] and sum(1 for p in self.live(name, cur) if p["ready"]) >= n:
                    self.rollout_done(t, name)
                continue
            surge = max(1, math.ceil(0.25 * n))
            total = sum(r["replicas"] for r in s["rs"].values())
            new = s["rs"][cur]["replicas"]
            self.scale_rs(rng, t, name, cur, min(n, new + max(0, n + surge - total)))
            ready = sum(1 for p in self.live(name) if p["ready"])
            spare = max(0, ready - n)
            for k in sorted(olds, key=lambda k: s["rs"][k]["revision"]):
                if spare <= 0:
                    break
                cut = min(spare, s["rs"][k]["replicas"])
                self.scale_rs(rng, t, name, k, s["rs"][k]["replicas"] - cut)
                spare -= cut

    def rollout(self, rng, t: float, svc: str, version: str, run: str | None, why: str) -> None:
        s = self.svc[svc]
        old = s["version"]
        rs = self.rs_name(svc, version)
        s["revision"] += 1
        if rs not in s["rs"]:
            s["rs"][rs] = {"version": version, "replicas": 0, "revision": s["revision"]}
            self.emit(t, "rs", "created", svc=svc, rs=rs, version=version, revision=s["revision"])
        else:
            s["rs"][rs]["revision"] = s["revision"]
        if s["rollout"] and s["rollout"]["run"] != run:
            self.emit(t, "deploy", "aborted", svc=svc, run=s["rollout"]["run"], version=s["rollout"]["version"],
                      by=run)
            self.pipe_end(t, s["rollout"]["run"], "rolled_back")
        s.update({"current": rs, "version": version,
                  "rollout": {"run": run, "version": version, "from": old, "why": why, "started": t}})
        self.emit(t, "deploy", "started", svc=svc, run=run, version=version, previous=old, why=why,
                  revision=s["revision"], rs=rs)
        self.reconcile(rng, t)
        for k in list(s["rs"]):                                      # keep the last ten revisions
            if len(s["rs"]) > 10 and k != rs and s["rs"][k]["replicas"] == 0 and not self.live(svc, k):
                del s["rs"][k]

    def rollout_done(self, t: float, svc: str) -> None:
        s = self.svc[svc]
        r = s["rollout"]
        s["rollout"] = None
        s["history"] = (s["history"] + [r["version"]])[-12:]
        self.emit(t, "deploy", "completed", svc=svc, run=r["run"], version=r["version"], previous=r["from"],
                  why=r["why"], took=round(t - r["started"]))
        self.pipe_end(t, r["run"], "success")

    # ---- the HPA and the cluster autoscaler
    def hpa(self, rng, t: float) -> None:
        for name, s in self.svc.items():
            c = SERVICES[name]
            cpu, cur = s["cpu"], s["replicas"]
            if cpu is None:
                continue
            want = cur if abs(cpu / HPA_TARGET - 1) <= 0.1 else math.ceil(cur * cpu / HPA_TARGET)
            want = max(c["min"], min(s["max"], want, max(2 * cur, cur + 4)))
            s["hist"] = (s["hist"] + [want])[-5:]
            if want < cur:
                want = max(s["hist"])                                # stabilised on the way down
            s["desired"] = want
            if want != cur:
                self.emit(t, "hpa", "rescaled", svc=name, old=cur, replicas=want, cpu=round(cpu * 100),
                          max=s["max"], min=c["min"])
                s["replicas"] = want
        self.reconcile(rng, t)

    def autoscale(self, rng, t: float) -> None:
        waiting = [p for p in self.pods.values() if p.get("unschedulable") and t - p["unschedulable"] >= 20]
        coming = [n for n in self.nodes.values() if n["state"] == "NotReady" and not n.get("failed")]
        if waiting and not coming:
            need = sum(SERVICES[p["svc"]]["cpu_m"] for p in waiting)
            for _ in range(max(1, math.ceil(need / NODE_M))):
                n = self.add_node(rng, t + rng.uniform(0, 3))
                self.emit(t, "ca", "scale-up", node=n["name"], pending=len(waiting))
            return
        ready = [n for n in self.nodes.values() if n["state"] == "Ready"]
        if len(ready) <= MIN_NODES or waiting:
            for n in ready:
                n["low_since"] = None
            return
        free = sum(NODE_M - self.used_m(n["name"]) for n in ready if not n["cordoned"])
        for n in sorted(ready, key=lambda n: self.used_m(n["name"])):
            used = self.used_m(n["name"])
            if n["cordoned"]:
                if used == 0:
                    self.remove_node(rng, t, n["name"], "ScaleDown")
                continue
            if used < NODE_M / 2:
                n["low_since"] = n["low_since"] if n["low_since"] is not None else t
                if t - n["low_since"] >= 10 * MIN and free - (NODE_M - used) >= used:
                    n["cordoned"] = True
                    self.emit(t, "ca", "scale-down", node=n["name"])
                    self.emit(t, "node", "cordoned", node=dict(n))
                    for p in [p for p in self.pods.values() if p["node"] == n["name"]]:
                        self.terminate(rng, p, t + rng.uniform(0.5, 5), "Evicted")
                    return                                           # one node at a time
            else:
                n["low_since"] = None

    def remove_node(self, rng, t: float, name: str, why: str) -> None:
        n = self.nodes.pop(name)
        for p in [p for p in self.pods.values() if p["node"] == name]:
            self.ready(p, t, False)
            self.emit(t, "pod", "deleted", pod=dict(p), why="NodeLost")
            del self.pods[p["name"]]
        self.emit(t, "node", "removed", node=dict(n), why=why)

    def node_step(self, rng, t: float, arg) -> None:
        name, what = arg
        n = self.nodes.get(name)
        if n is None:
            return
        if what == "ready" and n["state"] == "NotReady" and not n.get("failed"):
            n.update({"state": "Ready", "since": t})
            self.emit(t, "node", "ready", node=dict(n))
        elif what == "fail":
            n.update({"state": "NotReady", "since": t, "failed": True})
            self.emit(t, "node", "notready", node=dict(n))
            for p in self.pods.values():
                if p["node"] == name and p["ready"]:
                    self.ready(p, t + 40, False)
                    self.emit(t + 40, "pod", "unready", pod=dict(p), why="NodeNotReady")
            self.at(t + 300, "node", [name, "evict"])
            self.at(t + rng.uniform(8, 15) * MIN, "node", [name, "replace"])
        elif what == "evict":
            for p in [p for p in self.pods.values() if p["node"] == name]:
                self.terminate(rng, p, t + rng.uniform(0, 2), "TaintManagerEviction")
        elif what == "replace":
            self.remove_node(rng, t, name, "NodeNotReady")

    # ---- the handover: a pod lost, and the commands of a controller outside
    def lose(self, rng, t: float, svc: str, u: float) -> None:
        """A ready pod of svc evicted by its kubelet (the node short of memory): Terminating, then gone."""
        ready = sorted((p for p in self.live(svc) if p["ready"]), key=lambda p: p["name"])
        if ready:
            self.terminate(rng, ready[int(u * len(ready))], t, "NodePressure")

    def command(self, rng, t: float, c: dict) -> None:
        """A command from a client of the API server (README.md, *The handover experiment*)."""
        by = str(c.get("by") or "api-client")
        if isinstance(c.get("create_pod"), dict):
            a = c["create_pod"]
            svc = a.get("deployment") or next((k for k, s in self.svc.items() if a.get("replicaset") in s["rs"]), None)
            if svc not in self.svc:
                return
            rs = a.get("replicaset") if a.get("replicaset") in self.svc[svc]["rs"] else self.svc[svc]["current"]
            key = str(a.get("key") or json.dumps(c, sort_keys=True))
            keys = self.__dict__.setdefault("keys", {})
            for k in [k for k, at in keys.items() if at < t - DAY]:
                del keys[k]
            if key in keys:
                self.emit(t, "cmd", "repeated", svc=svc, key=key, by=by)
                return
            keys[key] = t
            p = self.new_pod(rng, svc, rs, t)
            self.emit(t, "rs", "created-pod", svc=svc, rs=rs, pod=p["name"], by=by)
            self.emit(t, "rs", "status", svc=svc, rs=rs)
        elif isinstance(c.get("delete_pod"), dict):
            p = self.pods.get(c["delete_pod"].get("pod"))
            if p is not None and p["state"] != "terminating":
                self.terminate(rng, p, t, "Deleted")
                self.emit(t, "rs", "deleted-pod", svc=p["svc"], rs=p["rs"], pod=p["name"], by=by)
                self.emit(t, "rs", "status", svc=p["svc"], rs=p["rs"])
        elif isinstance(c.get("set_external"), dict):
            a = c["set_external"]
            svc = a.get("replicaset")
            if svc in self.svc:
                ext = set(self.__dict__.setdefault("external", []))
                was = svc in ext
                (ext.add if a.get("on", True) else ext.discard)(svc)
                self.external = sorted(ext)
                if (svc in ext) != was:
                    self.emit(t, "external", "replicaset", svc=svc, on=svc in ext)

    # ---- faults
    def plan_fault(self, rng, kind: str, target: str, at: float) -> None:
        f = {"kind": kind, "target": target, "at": at, "on": False}
        if kind == "traffic-spike":
            f.update({"until": at + rng.uniform(30, 60) * MIN, "mult": rng.uniform(2.6, 3.4)})
        elif kind == "dependency-outage":
            f.update({"until": at + rng.uniform(20, 75) * MIN, "dep_ms": rng.uniform(40, 140)})   # each query slower
        elif kind == "burst":
            f.update({"until": at + rng.uniform(10, 30) * MIN, "mult": rng.uniform(1.25, 1.7)})
        self.n["fault"] = self.n.get("fault", 0) + 1
        self.faults[str(self.n["fault"])] = f
        self.at(at, "fault", str(self.n["fault"]))

    def fault(self, rng, t: float, i: str) -> None:
        f = self.faults[i]
        f["on"] = True
        self.emit(t, "fault", f["kind"], target=f["target"], until=f.get("until"))
        if f["kind"] in ("bad-deploy", "memory-leak"):
            svc = f["target"] if f["target"] in SERVICES else DEFAULT_TARGET[f["kind"]]
            flaw = {"bad": 0.25} if f["kind"] == "bad-deploy" else {"leak": rng.uniform(8, 14)}
            self.svc[svc]["flaw"] = flaw                             # in the code now: every build carries it
            run = self.pipeline(rng, t, svc, "deploy")
            self.emit(t, "fault", "shipped", target=svc, run=run, version=self.pipes[run]["version"])
            if f["kind"] == "memory-leak":
                self.at(t + rng.uniform(6, 16) * HOUR, "fix", [svc, self.pipes[run]["version"]])
        elif f["kind"] == "node-failure":
            nodes = [n for n in self.nodes.values() if n["state"] == "Ready"]
            if f["target"] in self.nodes:
                name = f["target"]
            elif nodes:
                name = max(nodes, key=lambda n: (self.used_m(n["name"]), n["name"]))["name"]
            else:
                return
            f["target"] = name
            self.at(t, "node", [name, "fail"])

    def active(self, t: float) -> list[dict]:
        return [f for f in self.faults.values() if f["at"] <= t < f.get("until", -1)]

    def offered(self, svc: str, t: float, rng) -> tuple[float, dict]:
        """Requests a second offered to a service at simulated time t, and its parts."""
        d = self.cal(t)
        hr = d.hour + d.minute / 60
        diurnal = 0.25 + 0.75 * ((1 - math.cos(2 * math.pi * (hr - 3) / 24)) / 2) ** 1.5
        weekly = 0.65 if d.weekday() >= 5 else 1.0
        growth = 1 + 0.03 * t / WEEK
        burst = 1.0
        for f in self.active(t):
            if f["kind"] == "burst" or (f["kind"] == "traffic-spike" and svc in f["target"].split(",")):
                ramp = min(1.0, (t - f["at"]) / (5 * MIN), (f["until"] - t) / (5 * MIN))
                burst *= 1 + (f["mult"] - 1) * max(0.0, ramp)
        noise = math.exp(rng.gauss(0, 0.04))
        rps = SERVICES[svc]["rps"] * diurnal * weekly * growth * burst * noise
        return rps, {"diurnal": round(diurnal, 3), "weekly": weekly, "growth": round(growth, 4),
                     "burst": round(burst, 3), "noise": round(noise, 3)}

    # ---- deploys
    def pipeline(self, rng, t: float, svc: str, kind: str, version=None, why="pipeline", fix=False) -> str:
        self.n["run"] += 1
        run = str(self.n["run"])
        s = self.svc[svc]
        if version is None:                                      # the next after the newest made
            a, b, c = max(tuple(int(x) for x in v[1:].split(".")) for v in s["versions"])
            version = f"v{a}.{b + 1}.0" if rng.random() < 0.4 else f"v{a}.{b}.{c + 1}"
        if fix or kind == "rollback":
            s["flaw"] = {}                                       # the fix, or the change reverted
        if version not in s["versions"]:
            s["versions"][version] = {"bad": 0.0, "leak": 0.0, **s["flaw"]}
        for v in list(s["versions"])[:-12]:
            if v != s["version"] and v not in s["history"] and all(r["version"] != v for r in s["rs"].values()):
                del s["versions"][v]
        p = {"run": run, "svc": svc, "kind": kind, "version": version, "from": s["version"],
             "sha": f"{rng.getrandbits(160):040x}", "author": rng.choice(PEOPLE), "state": "queued", "why": why,
             "queued": t}
        self.pipes[run] = p
        self.emit(t, "pipe", "queued", pipe=dict(p))
        if kind == "rollback":
            self.at(t + rng.uniform(5, 20), "pipe", [run, "deploy"])
        else:
            self.at(t + rng.uniform(5, 60), "pipe", [run, "build"])
        return run

    def pipe_step(self, rng, t: float, arg) -> None:
        run, what = arg
        p = self.pipes.get(run)
        if p is None or p["state"] in ("success", "failed", "rolled_back"):
            return
        if what == "build":
            p["state"] = "building"
            self.emit(t, "pipe", "build", pipe=dict(p))
            self.at(t + rng.uniform(150, 420), "pipe", [run, "test"])
        elif what == "test":
            p["state"] = "testing"
            self.emit(t, "pipe", "built", pipe=dict(p))
            self.at(t + rng.uniform(180, 540), "pipe", [run, "tested"])
        elif what == "tested":
            if rng.random() < 0.06 and not self.svc[p["svc"]]["versions"].get(p["version"], {}).get("bad") \
                    and not self.svc[p["svc"]]["versions"].get(p["version"], {}).get("leak"):
                self.emit(t, "pipe", "tests-failed", pipe=dict(p), failed=rng.randint(1, 4))
                self.pipe_end(t, run, "failed")
            else:
                self.emit(t, "pipe", "tested", pipe=dict(p))
                self.at(t + rng.uniform(5, 30), "pipe", [run, "deploy"])
        elif what == "deploy":
            p["state"] = "deploying"
            self.emit(t, "pipe", "deploying", pipe=dict(p))
            self.rollout(rng, t, p["svc"], p["version"], run, p["why"])

    def pipe_end(self, t: float, run: str | None, state: str) -> None:
        p = self.pipes.get(run) if run else None
        if p is None or p["state"] in ("success", "failed", "rolled_back"):
            return
        p.update({"state": state, "ended": t})
        self.emit(t, "pipe", state, pipe=dict(p))

    def rollback(self, rng, t: float, svc: str, why: str) -> str | None:
        s = self.svc[svc]
        flawed = {v for v, x in s["versions"].items() if x["bad"] or x["leak"]}
        good = [v for v in s["history"] if v not in flawed and v != s["version"]]   # deployed, newest last
        back = good[-1] if good else None
        if back is None:
            return None
        return self.pipeline(rng, t, svc, "rollback", version=back, why=why)

    # ---- the batch jobs (ECS tasks) and the database's own doings
    def run_task(self, rng, t: float, job: str, shard: int) -> None:
        self.n["task"] = self.n.get("task", 0) + 1
        tid = hexid("task", self.seed, self.n["task"], n=32)
        j = JOBS[job]
        tk = {"id": tid, "job": job, "shard": shard, "state": None, "created": t, "started": None, "stopping": None,
              "failed": rng.random() < 0.03, "runs": rng.uniform(*j["mins"]) * MIN, "version": 1,
              "zone": "abc"[rng.randrange(3)], "revision": 7 + len(job) % 5, "code": "", "reason": "", "exit": 0,
              "step": 0}
        self.tasks[tid] = tk
        self.emit(t, "task", "run", task=dict(tk))
        self.at(t + rng.uniform(0.5, 2), "task", tid)

    def task_step(self, rng, t: float, tid: str) -> None:
        tk = self.tasks.get(tid)
        if tk is None:
            return
        i = tk["step"]
        state = TASK_FLOW[i]
        tk["state"] = state
        if state == "RUNNING":
            tk["started"] = t
        if tk["failed"] and state == "PENDING":                  # never runs: straight on to stopped
            tk.update({"reason": "CannotPullContainerError: pull image manifest has been retried 5 time(s): "
                                 "image not found", "code": "TaskFailedToStart", "exit": 1, "stopping": t})
            self.emit(t, "task", state, task=dict(tk))
            tk["version"] += 1
            tk["step"] = TASK_FLOW.index("DEPROVISIONING")
            self.at(t + rng.uniform(5, 30), "task", tid)
            return
        if state == "DEACTIVATING" and not tk["stopping"]:
            tk.update({"reason": "Essential container in task exited", "code": "EssentialContainerExited",
                       "exit": 0, "stopping": t})
        self.emit(t, "task", state, task=dict(tk))
        tk["version"] += 1
        if state == "STOPPED":
            del self.tasks[tid]
            return
        tk["step"] = i + 1
        self.at(t + (tk["runs"] if state == "RUNNING" else rng.uniform(2, 30)), "task", tid)

    def db_step(self, rng, t: float, what: str) -> None:
        if what == "backup" and not self.db["backup"]:
            self.db["backup"] = t
            self.emit(t, "db", "backup-started")
            self.at(t + rng.uniform(15, 35) * MIN, "db", "backed-up")
        elif what == "backed-up" and self.db["backup"]:
            self.db["backup"] = None
            self.emit(t, "db", "backup-done")

    # ---- monitoring, pages, incidents
    def rules(self, svc: str, row: dict, t: float) -> dict[str, str | None]:
        """Each alert rule's condition for a service this minute: its severity when it holds, else None."""
        c = SERVICES[svc]
        out = {"HighErrorRate": "critical" if row["error_rate"] > 0.02 else None,
               "HighLatency": ("critical" if row["p95_ms"] > 2 * c["slo_ms"] else "warning")
               if row["p95_ms"] > c["slo_ms"] else None,
               "HPAMaxedOut": "warning" if self.svc[svc]["replicas"] >= self.svc[svc]["max"] and
               (row["cpu"] or 0) > 0.8 else None}
        restarts = sum(1 for p in self.pods.values() if p["svc"] == svc for x in p["recent"] if x > t - HOUR)
        out["PodRestarting"] = "warning" if restarts >= 3 else None
        return out

    FOR = {"HighErrorRate": 3, "HighLatency": 5, "HPAMaxedOut": 10, "PodRestarting": 1, "NodeNotReady": 3}

    def alert_eval(self, rng, t: float, key: str, rule: str, labels: dict, sev: str | None) -> None:
        a = self.alerts.get(key)
        if sev:
            if a is None or a["state"] == "resolved":
                self.n["alert"] += 1
                a = self.alerts[key] = {"key": key, "rule": rule, "labels": labels, "severity": sev,
                                        "state": "pending", "since": t, "n": 1, "ok": 0,
                                        "fp": h(key, self.n["alert"], n=16)}
                self.emit(t, "alert", "pending", alert=dict(a))
            else:
                a["n"] += 1
                a["ok"] = 0
                if sev == "critical":
                    a["severity"] = "critical"
            if a["state"] == "pending" and a["n"] >= self.FOR[rule]:
                a.update({"state": "firing", "fired": t})
                self.emit(t, "alert", "firing", alert=dict(a))
                self.at(t + rng.uniform(5, 40), "page", [key, "trigger"])
        elif a is not None and a["state"] != "resolved":
            a["ok"] += 1
            if a["state"] == "pending" or a["ok"] >= 5:
                was = a["state"]
                a.update({"state": "resolved", "ended": t})
                if was == "firing":
                    self.emit(t, "alert", "resolved", alert=dict(a))
                    if a.get("page"):
                        self.at(t + rng.uniform(5, 40), "page", [a["page"], "resolve"])
                else:
                    self.emit(t, "alert", "dropped", alert=dict(a))
        for k in [k for k, a in self.alerts.items() if a["state"] == "resolved" and a["ended"] < t - DAY]:
            del self.alerts[k]

    def on_call(self, t: float) -> tuple[str, str]:
        wk = int(t // WEEK) + self.seed
        return PEOPLE[wk % len(PEOPLE)], PEOPLE[(wk + 3) % len(PEOPLE)]

    def page_step(self, rng, t: float, arg) -> None:
        ref, what = arg
        if what == "trigger":
            a = self.alerts.get(ref)
            if a is None or a["state"] != "firing":
                return
            self.n["page"] += 1
            pid = f"P{h('page', self.seed, self.n['page'], n=6).upper()}"
            first, second = self.on_call(t)
            hr = self.cal(t).hour
            night = hr < 13 or hr >= 23
            pg = {"id": pid, "number": self.n["page"], "alert": ref, "rule": a["rule"],
                  "svc": a["labels"].get("service") or a["labels"].get("node"), "urgency":
                  "high" if a["severity"] == "critical" else "low", "state": "triggered", "to": first,
                  "level": 1, "triggered": t, "second": second, "incident": None}
            a["page"] = pid
            self.pages[pid] = pg
            self.emit(t, "page", "triggered", page=dict(pg))
            if pg["urgency"] == "high":
                ack = rng.uniform(4, 25) if night else rng.uniform(1, 6)
                if ack > 15:
                    self.at(t + 15 * MIN, "page", [pid, "escalate"])
                    ack = 15 + rng.uniform(1, 5)
                self.at(t + ack * MIN, "page", [pid, "ack"])
            elif rng.random() < 0.7:
                self.at(t + rng.uniform(10, 90) * MIN, "page", [pid, "ack"])
            return
        pg = self.pages.get(ref)
        if pg is None or pg["state"] == "resolved":
            return
        if what == "escalate" and pg["state"] == "triggered":
            pg.update({"level": 2, "to": pg["second"]})
            self.emit(t, "page", "escalated", page=dict(pg))
        elif what == "ack" and pg["state"] == "triggered":
            pg.update({"state": "acknowledged", "acked": t})
            self.emit(t, "page", "acknowledged", page=dict(pg))
            if pg["urgency"] == "high":
                self.at(t + rng.uniform(2, 8) * MIN, "inc", [pg["id"], "declare"])
        elif what == "resolve":
            pg.update({"state": "resolved", "resolved": t})
            self.emit(t, "page", "resolved", page=dict(pg))
        for k in [k for k, p in self.pages.items() if p["state"] == "resolved" and p["resolved"] < t - DAY]:
            del self.pages[k]

    def inc_step(self, rng, t: float, arg) -> None:
        ref, what = arg
        if what == "declare":
            pg = self.pages.get(ref)
            if pg is None or pg["state"] == "resolved" or pg["incident"]:
                return
            open_ = [i for i in self.incidents.values() if i["state"] in ("investigating", "identified")]
            svc = pg["svc"]
            if open_:
                inc = open_[0]
                pg["incident"] = inc["id"]
                if svc and svc not in inc["services"]:
                    inc["services"].append(svc)
                    if inc["severity"] == "SEV2" and len(inc["services"]) > 1:
                        inc["severity"] = "SEV1"
                inc["pages"].append(pg["id"])
                self.emit(t, "inc", "linked", inc=dict(inc), page=pg["id"])
                return
            self.n["inc"] += 1
            iid = f"INC-{self.n['inc']}"
            row = self.last.get(svc) or {}
            sev = "SEV1" if (row.get("error_rate") or 0) >= 0.2 else "SEV2"
            what_ = {"HighErrorRate": "elevated errors", "HighLatency": "slow responses",
                     "HPAMaxedOut": "running out of capacity"}.get(pg["rule"], "degraded")
            inc = {"id": iid, "title": f"{svc}: {what_}", "severity": sev, "services": [svc] if svc else [],
                   "state": "investigating", "opened": t, "commander": pg["to"], "pages": [pg["id"]],
                   "ok": 0, "acked": None, "mitigated": None, "resolved": None}
            self.incidents[iid] = inc
            pg["incident"] = iid
            self.emit(t, "inc", "opened", inc=dict(inc))
            self.at(t + rng.uniform(1, 4) * MIN, "inc", [iid, "ack"])
            self.at(t + rng.uniform(4, 15) * MIN, "inc", [iid, "act"])
            return
        inc = self.incidents.get(ref)
        if inc is None:
            return
        if what == "ack" and inc["acked"] is None:
            inc["acked"] = t
            self.emit(t, "inc", "acknowledged", inc=dict(inc))
        elif what == "act" and inc["state"] == "investigating":
            for svc in inc["services"]:
                s = self.svc.get(svc)
                if s is None:
                    continue
                v = s["versions"].get(s["version"], {})
                if v.get("bad") or v.get("leak"):
                    run = self.rollback(rng, t, svc, f"incident {inc['id']}")
                    if run:
                        inc.update({"state": "identified", "action": f"rollback of {svc} to "
                                    f"{self.pipes[run]['version']}"})
                        self.emit(t, "inc", "identified", inc=dict(inc), run=run)
                elif s["replicas"] >= s["max"]:
                    old = s["max"]
                    s["max"] = min(2 * SERVICES[svc]["max"], math.ceil(old * 1.5))
                    inc.update({"state": "identified", "action": f"{svc}'s HPA maximum raised {old} to {s['max']}"})
                    self.emit(t, "hpa", "max", svc=svc, old=old, max=s["max"], by=inc["commander"])
                    self.emit(t, "inc", "identified", inc=dict(inc))
            if inc["state"] == "investigating":
                cause = [f for f in self.active(t) if f["kind"] in ("dependency-outage", "node-failure",
                                                                    "traffic-spike")]
                if cause:
                    inc.update({"state": "identified", "action": f"waiting out {cause[0]['kind']} "
                                                                 f"({cause[0]['target']})"})
                    self.emit(t, "inc", "identified", inc=dict(inc))
                else:
                    self.at(t + rng.uniform(10, 20) * MIN, "inc", [inc["id"], "act"])
        elif what == "resolve" and inc["state"] == "monitoring":
            inc.update({"state": "resolved", "resolved": t})
            self.emit(t, "inc", "resolved", inc=dict(inc))
            if inc["severity"] in ("SEV1", "SEV2"):
                self.at(t + rng.uniform(3, 20) * HOUR, "inc", [inc["id"], "postmortem"])
        elif what == "postmortem" and inc["state"] == "resolved":
            inc["state"] = "postmortem-draft"
            self.emit(t, "inc", "postmortem-drafted", inc=dict(inc), author=inc["commander"])
            self.at(t + rng.uniform(1, 3) * DAY, "inc", [inc["id"], "published"])
        elif what == "published" and inc["state"] == "postmortem-draft":
            inc["state"] = "closed"
            self.emit(t, "inc", "postmortem-published", inc=dict(inc), author=inc["commander"])
        for k in [k for k, i in self.incidents.items() if i["state"] == "closed" and i["resolved"] < t - 7 * DAY]:
            del self.incidents[k]

    def incident_of(self, svc: str) -> str | None:
        for i in self.incidents.values():
            if svc in i["services"] and i["state"] in ("investigating", "identified", "monitoring"):
                return i["id"]
        return None

    def database(self, rng, t0: float, lams: dict) -> dict:
        """The orders database's minute: its load (the api's and checkout's queries, the batch jobs'), how long a
        query takes, and what its CloudWatch metrics would say. A dependency-outage (its storage degraded) adds to
        every query, ramping up over four minutes: the database is slow first, and the services follow."""
        mid = t0 + 30
        dep = sum(f["dep_ms"] * max(0.0, min(1.0, (mid - f["at"]) / (4 * MIN), (f["until"] - mid) / (2 * MIN)))
                  for f in self.active(mid) if f["kind"] == "dependency-outage" and f["target"] == DB)
        jobs = [tk for tk in self.tasks.values() if tk["state"] == "RUNNING"]
        q_svc = {s: lams[s] * QUERIES[s][0] for s in QUERIES}
        q_jobs = sum(JOBS[tk["job"]]["qps"] for tk in jobs)
        q = sum(q_svc.values()) + q_jobs
        writes = sum(q_svc[s] * QUERIES[s][1] for s in QUERIES) + 0.05 * q_jobs
        u = min(0.95, q / DB_QPS)
        backup = self.db["backup"] is not None
        jitter = math.exp(rng.gauss(0, 0.05))
        read_ms = (DB_READ_MS / (1 - u) + dep) * jitter
        write_ms = (DB_WRITE_MS / (1 - u) + 1.3 * dep) * jitter
        read_iops = (q - writes) * 0.12 + (900 if backup else 0) + 20
        write_iops = writes * 1.1 + 15
        io_ms = 0.6 + 0.8 * dep / 10                                # the storage's own latency: up in an outage
        self.db["used_gb"] += writes * MIN * ROW_BYTES / 1e9
        open_ = sum(POOL[p["svc"]] for p in self.pods.values() if p["svc"] in POOL and p["state"] == "running")
        return {"t0": t0, "dep": dep, "read_ms": read_ms, "write_ms": write_ms, "queries": q, "writes": writes,
                "q_svc": q_svc, "cpu": min(100.0, (4 + 88 * u + (6 if backup else 0)) * math.exp(rng.gauss(0, 0.04))),
                "connections": open_ + 2 * len(jobs) + 3, "read_iops": read_iops, "write_iops": write_iops,
                "queue_depth": (read_iops + write_iops) * io_ms / 1000, "free_bytes":
                    (DB_ALLOC_GB - self.db["used_gb"]) * 1e9, "jobs": len(jobs), "backup": backup}

    def pool(self, svc: str, db: dict, ready: int) -> dict:
        """A service's connection pools this minute, second by second: queries come at its rate, a connection serves
        one for a query's time, and when every connection is busy they wait (a queue, held across minutes: a stock),
        each giving up after POOL_TIMEOUT, failing its request."""
        n = POOL[svc] * ready
        wr = QUERIES[svc][1]
        lat = ((1 - wr) * db["read_ms"] + wr * db["write_ms"]) / 1000
        a = db["q_svc"][svc]
        w = self.db["wait"][svc]
        cap = n / lat if n else 0.0                                  # queries a second the pools can serve
        used = waited = gave_up = 0.0
        for _ in range(60):
            if w <= 0 and a <= cap:
                w, busy = 0.0, a * lat
            else:
                busy = n
                out = w / POOL_TIMEOUT
                gave_up += out
                w = max(0.0, w + a - cap - out)
            used += busy
            waited += w
        self.db["wait"][svc] = w
        wait_s = min(POOL_TIMEOUT, waited / 60 / a) if a else 0.0  # (Little's law: a query's mean wait)
        return {"max": n, "used": used / 60, "waiting": waited / 60, "gave_up": gave_up / 60, "query_s": lat,
                "wait_s": wait_s}

    # ---- a minute's numbers
    def measure(self, rng, t0: float, t: float) -> None:
        span = t - t0
        rows = {}
        offered = {name: self.offered(name, t0 + 30, rng) for name in services()}
        db = self.database(rng, t0, {k: v[0] for k, v in offered.items()})
        work: dict[str, dict] = {}                                   # what each pod did: its CPU and disk
        for name in services():
            c, s = SERVICES[name], self.svc[name]
            pods = [p for p in self.pods.values() if p["svc"] == name]
            ready_s = self._acc.get(name, 0.0) + sum(t - p["rf"] for p in pods if p["ready"] and p.get("rf") is not None)
            cpods = ready_s / span
            readyp = [p for p in pods if p["ready"]]
            lam, parts = offered[name]
            s_cpu = c["s_ms"] / 1000
            pl = self.pool(name, db, len(readyp)) if name in POOL else None
            d_s = QUERIES[name][0] * (pl["query_s"] + pl["wait_s"]) if pl else 0.0   # a request's database time
            sv = s_cpu + HOLD * d_s                                  # a worker's time per request
            servers = int(cpods * c["k"] + 0.5)
            base_err = 0.0008 * math.exp(rng.gauss(0, 0.4))
            bad = (sum(s["versions"].get(p["version"], {}).get("bad", 0) for p in readyp) / len(readyp)
                   if readyp else 0.0)
            queued = 0.0
            if servers == 0:
                served, shed, elb5, lat = 0.0, 0.0, lam, {"p50": None, "p95": None, "p99": None}
                cpu = None
            else:
                a = lam * sv
                if a >= 0.97 * servers:
                    served = 0.97 * servers / sv
                    shed = lam - served
                    queued = 4.0 * servers                           # the accept queue, full: the rest are shed
                    lat = {"p50": (s_cpu + d_s) * 1000 + 1500, "p95": 6000.0, "p99": 10000.0}
                else:
                    served, shed = lam, 0.0
                    cw = erlang_c(servers, a)
                    rho = a / servers
                    queued = cw * rho / (1 - rho)                    # Erlang C: the mean number waiting
                    gap = servers / sv - lam
                    lat = {q: ((s_cpu + d_s) * f + (math.log(cw / (1 - pq)) / gap if cw > 1 - pq else 0.0)) * 1000
                           for (q, f), pq in zip(QUANT.items(), (0.5, 0.95, 0.99))}
                elb5 = 0.0
                cpu = min(1.0, served * s_cpu / (cpods * c["k"]))
                lat = {q: round(v * math.exp(rng.gauss(0, 0.03)), 1) for q, v in lat.items()}
            timeouts = min(served, pl["gave_up"]) if pl else 0.0     # a query that gave up fails its request
            err5 = min(served, served * min(1.0, base_err + bad) + timeouts) + shed
            total = lam
            rate = (err5 + elb5) / total if total else 0.0
            s["cpu"] = cpu
            # memory: a leaking version's pods grow with what they serve, until OOMKilled
            per_pod = served / max(len(readyp), 1)
            for p in readyp:
                work[p["name"]] = {"cpu_m": per_pod * s_cpu * 1000, "io": per_pod * IO[name]}
                leak = s["versions"].get(p["version"], {}).get("leak", 0)
                if not leak:
                    continue
                grow = leak * per_pod * span / 1000 * math.exp(rng.gauss(0, 0.15))
                room = c["mem_mi"] - p["mem"]
                if grow >= room:
                    self.oom(rng, p, t0 + span * room / grow)
                else:
                    p["mem"] += grow
            row = {"rps": round(total, 2), "offered": parts, "served": round(served, 2),
                   "requests": round(total * span), "errors_5xx": round(err5 * span), "elb_5xx": round(elb5 * span),
                   "error_rate": round(rate, 5), "p50_ms": lat["p50"], "p95_ms": lat["p95"], "p99_ms": lat["p99"],
                   "pods_ready": round(cpods, 2), "pods": len(pods), "replicas": s["replicas"],
                   "cpu": round(cpu, 3) if cpu is not None else None, "version": s["version"],
                   "targets": sorted(p["ip"] for p in readyp), "dep_ms": round(db["dep"]) if pl else 0,
                   "max": s["max"], "in_flight": round(served * (s_cpu + d_s), 2), "queued": round(queued, 2),
                   "pool": {k: round(v, 4) for k, v in pl.items()} if pl else None}
            rows[name] = row
            # a canary check: a rollout that raises errors is rolled back by the delivery pipeline itself
            ro = s["rollout"]
            if c["canary"] and ro and ro["why"] == "pipeline" and rate > 0.05 and not ro.get("checked"):
                ro["checked"] = True
                self.rollback(rng, t + rng.uniform(0, 0.08), name, "canary analysis: error rate "
                                                                    f"{rate:.1%} above 5%")
        self.last = rows
        for name, row in rows.items():
            row["incident"] = None
            for rule, sev in self.rules(name, {**row, "p95_ms": row["p95_ms"] or 0}, t).items():
                self.alert_eval(rng, t, f"{rule}/{name}", rule, {"alertname": rule, "service": name,
                                                                  "namespace": NAMESPACE}, sev)
        for n in self.nodes.values():
            down = n["state"] == "NotReady" and n.get("failed")
            self.alert_eval(rng, t, f"NodeNotReady/{n['name']}", "NodeNotReady",
                            {"alertname": "NodeNotReady", "node": n["name"]}, "warning" if down else None)
        for k in [k for k, a in self.alerts.items() if a["rule"] == "NodeNotReady" and a["state"] != "resolved"
                  and a["labels"]["node"] not in self.nodes]:
            self.alert_eval(rng, t, k, "NodeNotReady", self.alerts[k]["labels"], None)
        # an incident is mitigated once its services have been healthy five minutes running
        for inc in self.incidents.values():
            if inc["state"] not in ("investigating", "identified"):
                continue
            healthy = all(rows[x]["error_rate"] < 0.01 and (rows[x]["p95_ms"] or 1e9) < SERVICES[x]["slo_ms"]
                          for x in inc["services"] if x in rows)
            inc["ok"] = inc["ok"] + 1 if healthy else 0
            if inc["ok"] >= 5:
                inc.update({"state": "monitoring", "mitigated": t})
                self.emit(t, "inc", "mitigated", inc=dict(inc))
                self.at(t + rng.uniform(15, 60) * MIN, "inc", [inc["id"], "resolve"])
        # the machines under it: each node's CPU and its volume's disk work (its pods' requests), each pod's usage
        nodes, pods = {}, []
        for p in sorted(self.pods.values(), key=lambda p: p["name"]):
            if p["node"] is None or p["state"] not in ("running", "terminating") or p.get("since") is None:
                continue
            wk = work.get(p["name"], {"cpu_m": 0.0, "io": 0.0})
            cpu_m = (wk["cpu_m"] + 8) * math.exp(rng.gauss(0, 0.05))
            mem = p["mem"] + wk["cpu_m"] * 0.08                  # (its working set: a little more under load)
            pods.append({"name": p["name"], "svc": p["svc"], "node": p["node"], "cpu_m": round(cpu_m, 1),
                         "mem_mi": round(mem, 1)})
            n = nodes.setdefault(p["node"], {"cpu_m": 0.0, "io": 0.0})
            n["cpu_m"] += cpu_m
            n["io"] += wk["io"]
        machines = []
        for n in sorted(self.nodes.values(), key=lambda n: n["name"]):
            x = nodes.get(n["name"], {"cpu_m": 0.0, "io": 0.0})
            failed = bool(n.get("failed"))
            iops = 0.0 if failed else (x["io"] + 6) * math.exp(rng.gauss(0, 0.05))
            lat_ms = 0.5 / max(0.05, 1 - iops / VOL_IOPS)
            machines.append({"name": n["name"], "instance": n["instance"], "volume": n["volume"], "zone": n["zone"],
                             "cpu": None if failed else round(min(100.0, 3 + 100 * x["cpu_m"] / NODE_M), 2),
                             "status_failed": failed, "read_ops": round(iops * 0.35 * MIN),
                             "write_ops": round(iops * 0.65 * MIN), "queue": round(iops * lat_ms / 1000, 4)})
        self.emit(t, "infra", "minute", start=t0, db={k: (round(v, 4) if isinstance(v, float) else v)
                                                       for k, v in db.items() if k != "q_svc"},
                  machines=machines, pods=pods)
        for name, row in rows.items():
            row["incident"] = self.incident_of(name)
            self.emit(t, "minute", name, row=row, start=t0)

    # ---- a simulated minute
    def step(self) -> list[dict]:
        """Simulate minute self.m; what happened in it, in time order (each with its simulated time t)."""
        m = self.m
        t0, t1 = m * MIN, (m + 1) * MIN
        rng = random.Random(f"world:{self.seed}:{m}")
        self._out, self._acc = [], {}
        for p in self.pods.values():
            p["rf"] = t0 if p["ready"] else None
        self.at(t0 + rng.uniform(10, 20), "hpa")
        self.at(t0 + rng.uniform(38, 44), "reconcile")
        self.at(t0 + rng.uniform(25, 35), "ca")
        self.at(t0 + 59.5, "measure")
        for x in getattr(self, "losses", ()):                    # pod-loss: drawn from the seed and the minute alone
            lr = random.Random(f"loss:{self.seed}:{x['svc']}:{m}")
            if t0 >= x["from"] and lr.random() < 1 - math.exp(-MIN / self.loss_every):
                self.at(t0 + lr.uniform(0, MIN), "loss", [x["svc"], lr.random()])
        if self.next_random is not None and t0 >= self.next_random:
            kind = rng.choices(FAULTS + ["burst"], weights=[2, 1, 1, 2, 2, 4])[0]
            target = (rng.choice(services()) if kind in ("bad-deploy", "memory-leak")
                      else DEFAULT_TARGET.get(kind, ""))
            self.plan_fault(rng, kind, target, t0 + rng.uniform(0, 50))
            self.next_random = t0 + rng.expovariate(1 / (12 * HOUR)) if kind != "burst" else \
                t0 + rng.expovariate(1 / (6 * HOUR))
        d = self.cal(t0)
        if d.weekday() < 5 and 13 <= d.hour < 22:
            for name, s in self.svc.items():
                if SERVICES[name].get("worker") or name in getattr(self, "external", ()):
                    continue                                     # (no deploys: a rollout needs its ReplicaSet's)
                busy = s["rollout"] or any(p["svc"] == name and p["state"] not in ("success", "failed",
                                                                                   "rolled_back")
                                           for p in self.pipes.values()) or self.incident_of(name)
                if not busy and rng.random() < 2.0 / (9 * 60):
                    self.pipeline(rng, t0 + rng.uniform(0, 55), name, "deploy")
        for job, j in JOBS.items():                               # the batch jobs' schedules (UTC)
            if d.minute == j.get("minute", 0) and d.hour == j.get("hour", d.hour):
                for shard in range(j["tasks"]):
                    self.run_task(rng, t0 + rng.uniform(0, 20), job, shard)
        if d.hour == 3 and d.minute == 10 and not self.db["backup"]:   # the database's automated backup window
            self.at(t0 + rng.uniform(0, 30), "db", "backup")
        while self.agenda and self.agenda[0][0] < t1:
            t, _, action, arg = heapq.heappop(self.agenda)
            if action == "pod":
                self.pod_step(rng, t, arg)
            elif action == "hpa":
                self.hpa(rng, t)
            elif action == "reconcile":
                self.reconcile(rng, t)
            elif action == "ca":
                self.autoscale(rng, t)
            elif action == "measure":
                self.measure(rng, t0, t)
            elif action == "node":
                self.node_step(rng, t, arg)
            elif action == "fault":
                self.fault(rng, t, arg)
            elif action == "pipe":
                self.pipe_step(rng, t, arg)
            elif action == "page":
                self.page_step(rng, t, arg)
            elif action == "inc":
                self.inc_step(rng, t, arg)
            elif action == "task":
                self.task_step(rng, t, arg)
            elif action == "db":
                self.db_step(rng, t, arg)
            elif action == "loss":
                self.lose(rng, t, *arg)
            elif action == "cmd":
                self.command(rng, t, arg)
            elif action == "fix":
                svc, bad = arg
                if self.svc[svc]["flaw"]:
                    self.pipeline(rng, t, svc, "deploy", fix=True)
        for k, f in list(self.faults.items()):
            if f["on"] and f.get("until") is not None and f["until"] < t1:
                f["on"] = False
            if f["at"] < t0 - DAY and f.get("until", 0) < t0 - DAY:
                del self.faults[k]
        for k in [k for k, p in self.pipes.items() if p.get("ended", t1) < t0 - DAY]:
            del self.pipes[k]
        self.m += 1
        out, self._out = self._out, []
        out.sort(key=lambda x: x["t"])
        return out


# ---- world.jsonl: the contract with the slow streams

def world_line(w: World, row: dict, svc: str, t0: float) -> dict:
    at = w.real(t0)
    return {"t": round(at, 3), "time": iso(at), "sim": t0, "service": svc, "rps": row["rps"],
            "p95_ms": row["p95_ms"], "error_rate": row["error_rate"], "incident": row["incident"],
            "deploy": row["version"]}


def read_world(path: str) -> list[dict]:
    """Every line of a world.jsonl (none when it is missing)."""
    try:
        with open(path) as fh:
            return [json.loads(x) for x in fh if x.strip().endswith("}")]
    except FileNotFoundError:
        return []


class WorldReader:
    """Follows a world.jsonl as it grows, reading only what was added since (never the whole file again unless it
    was replaced), and keeps the last ``keep`` seconds of it.

        r = WorldReader(".world.jsonl")
        r.at(t, "api")      # the api's line for the minute holding real time t, or None (no world, or not yet)
        r.incidents(since, until)   # {INC-ID: {"services": [...], "from": t, "to": t}} seen in that span
    """

    def __init__(self, path: str, keep: float = 8 * DAY):
        self.path, self.keep = path, keep
        self.offset, self.ino, self.ts, self.rows = 0, None, [], {}

    def poll(self) -> int:
        """Read what was appended; the number of new lines."""
        try:
            st = os.stat(self.path)
        except FileNotFoundError:
            return 0
        if st.st_ino != self.ino or st.st_size < self.offset:
            self.offset, self.ino, self.ts, self.rows = 0, st.st_ino, [], {}
        if st.st_size == self.offset:
            return 0
        n = 0
        with open(self.path, "rb") as fh:
            fh.seek(self.offset)
            data = fh.read()
        end = data.rfind(b"\n") + 1
        for raw in data[:end].splitlines():
            try:
                x = json.loads(raw)
            except ValueError:
                continue
            t = x["t"]
            if t not in self.rows:
                bisect.insort(self.ts, t)
                self.rows[t] = {}
            self.rows[t][x["service"]] = x
            n += 1
        self.offset += end
        if self.ts and self.ts[-1] - self.ts[0] > self.keep:
            cut = bisect.bisect_left(self.ts, self.ts[-1] - self.keep)
            for t in self.ts[:cut]:
                del self.rows[t]
            del self.ts[:cut]
        return n

    def at(self, t: float, service: str | None = None):
        """The line (or, with no service, every service's lines) of the minute holding real time t."""
        self.poll()
        i = bisect.bisect_right(self.ts, t) - 1
        if i < 0 or t - self.ts[i] > 2 * MIN:
            return None
        got = self.rows[self.ts[i]]
        return got.get(service) if service else got

    def latest(self) -> float | None:
        self.poll()
        return self.ts[-1] if self.ts else None

    def incidents(self, since: float, until: float) -> dict:
        self.poll()
        out = {}
        for t in self.ts[bisect.bisect_left(self.ts, since):bisect.bisect_right(self.ts, until)]:
            for svc, x in self.rows[t].items():
                if x.get("incident"):
                    i = out.setdefault(x["incident"], {"services": [], "from": t, "to": t})
                    i["to"] = t
                    if svc not in i["services"]:
                        i["services"].append(svc)
        return out


# ---- the streams' driver: a view of the world, in the four modes

class View:
    """A stream's view of the world: render() turns a minute's happenings into lines, each with when it is
    delivered (real time) and when it is stamped (real time). ``state`` is kept between ticks (JSON)."""
    name = "view"
    backfill = "1h"

    def __init__(self, args):
        self.args = args
        self.state: dict = {}

    @staticmethod
    def add_args(p) -> None:
        pass

    def sample(self, out: list, deliver: float, at: float, name: str, labels: dict, value) -> None:
        """With --metrics, a metric sample (Prometheus's text exposition format) delivered with the line it came from."""
        if getattr(self.args, "metrics", False) and value is not None:
            out.append([deliver, at, exposition(name, labels, value, at)])

    def metric_record(self, out: list, deliver: float, at: float, record: dict, stat: str = "average") -> None:
        """A CloudWatch metric stream's record; with --metrics, also as cloudwatch_exporter would name it."""
        out.append([deliver, at, {"event": "aws.metricstream", "data": record}])
        if getattr(self.args, "metrics", False):
            out.append([deliver, at, cloudwatch_sample(record, stat)])

    def start(self, w: World, out: list) -> None:
        """Called once, before the first minute rendered (a watch's initial list, say)."""

    def render(self, w: World, m: int, haps: list[dict], rng, out: list) -> None:
        raise NotImplementedError

    def done(self) -> None:
        """Called after each tick (or batch), e.g. to flush a file."""


def scenario_list(a) -> list:
    return a.scenario if a.scenario else ["random"]


def handover(a) -> dict:
    """The handover's options, only those given (a world without them is defined as before)."""
    d = {}
    if getattr(a, "external_controller", None):
        d["external"] = a.external_controller
    if getattr(a, "loss_every", LOSS_EVERY) != LOSS_EVERY:
        d["loss_every"] = a.loss_every
    return d


def world_def(a, now: float) -> dict:
    """The world every stream shares: made by the first to start, read by the rest."""
    now = now // MIN * MIN                                       # (its minutes start on the wall clock's)
    want = {"seed": a.seed, "scenarios": scenario_list(a), "start": now - HISTORY / a.speed, "origin": now,
            "speed": a.speed, **handover(a)}
    try:
        fd = os.open(a.world_def, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        for _ in range(50):
            try:
                with open(a.world_def) as fh:
                    d = json.load(fh)
                break
            except ValueError:
                time.sleep(0.02)            # (being written by the stream that made it)
        else:
            raise SystemExit(f"{a.world_def}: not a world definition")
        diff = [k for k in ("seed", "scenarios", "speed") if d.get(k) != want[k]]
        if diff:
            print(f"{a.world_def}: the shared world's {', '.join(diff)} differ from this stream's options; using "
                  f"the world's (remove the file to make a new world)", file=sys.stderr)
        return d
    with os.fdopen(fd, "w") as fh:
        json.dump(want, fh)
    return want


def main(cls, doc: str) -> None:
    ap = argparse.ArgumentParser(description=doc.strip().split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    b = sub.add_parser("batch", help="a whole stream at once, as a file")
    t = sub.add_parser("tick", help="one step: what was delivered since the last tick, to stdout")
    lv = sub.add_parser("live", help="tick every --every seconds, forever")
    sv = sub.add_parser("serve", help="an ergostat daemon (SPEC 9.7): one tick for each run it is handed")
    for p in (b, t, lv, sv):
        p.add_argument("--seed", type=int, default=7, help="the same seed, the same world (default 7)")
        p.add_argument("--scenario", action="append", type=str,
                       help="a fault: NAME[:TARGET][@WHEN], repeatable; random (the default) or none")
        p.add_argument("--speed", type=float, default=1,
                       help="the world runs this many times faster than real time (default 1)")
        p.add_argument("--metrics", action="store_true",
                       help="also print its numbers as metric samples, in Prometheus's text exposition format")
        p.add_argument("--external-controller", action="append", default=[], metavar="replicaset:SERVICE",
                       help="the simulator's ReplicaSet controller off for SERVICE (repeatable; README.md, "
                            "*The handover experiment*)")
        p.add_argument("--loss-every", type=duration, default=LOSS_EVERY,
                       help="pod-loss: a pod lost on average once this often (default 20m)")
        cls.add_args(p)
    b.add_argument("--start", type=when, default=when("2026-11-20T08:00:00Z"), help="the first event's time (UTC)")
    b.add_argument("--days", type=float, default=1, help="days of the world (default 1)")
    b.add_argument("--events", default="events.jsonl")
    for p in (t, lv, sv):
        p.add_argument("--backfill", type=duration, default=duration(cls.backfill),
                       help=f"on a first start, the real time of history to print at once (default {cls.backfill})")
        p.add_argument("--catch-up", type=duration, default=duration("12h"),
                       help="after a stop longer than this, only this much of the gap is printed (default 12h)")
        p.add_argument("--state", default=f".{cls.name}-sim.json", help="where the stream is kept between ticks")
        p.add_argument("--world-def", default=".world.json", help="the world every stream shares (default "
                                                                    ".world.json)")
        p.add_argument("--commands", default=None, help="the commands a controller outside sends (default "
                                                         "commands.jsonl beside --world-def)")
    lv.add_argument("--every", type=float, default=10, help="seconds between ticks (default 10)")
    a = ap.parse_args()
    for x in scenario_list(a):
        parse_scenario(x)
    run(cls, a)


def advance(st: dict, view: View, until_real: float, render_from: float) -> None:
    """Simulate every whole minute that has ended by until_real, rendering those from render_from on."""
    w: World = st["_world"]
    while w.real((w.m + 1) * MIN) <= until_real:
        read_commands(st, w)
        m = w.m
        show = w.real(m * MIN) >= render_from
        if show and not st["started"]:
            view.start(w, st["held"])                            # (the world as the first minute shown starts)
            st["started"] = True
        haps = w.step()
        if show:
            view.render(w, m, haps, random.Random(f"{view.name}:{w.seed}:{m}"), st["held"])


def read_commands(st: dict, w: World) -> None:
    """The commands appended to the commands file since the last look, each put on the world's agenda at its own
    moment (one already past, at the minute about to be simulated)."""
    path = st.get("_commands")
    if not path:
        return
    try:
        with open(path, "rb") as fh:
            fh.seek(st.get("commands_at", 0))
            data = fh.read()
    except FileNotFoundError:
        return
    end = data.rfind(b"\n") + 1
    st["commands_at"] = st.get("commands_at", 0) + end
    for raw in data[:end].splitlines():
        try:
            c = json.loads(raw)
        except ValueError:
            continue
        if isinstance(c, dict):
            at = c.get("at") if isinstance(c.get("at"), (int, float)) else time.time()
            w.at(max(w.sim(at), w.m * MIN), "cmd", c)


def deliver(st: dict, now: float, mode: str) -> list[dict]:
    held = st["held"]
    held.sort(key=lambda x: (x[0], x[1]))
    n = next((i for i, x in enumerate(held) if x[0] > now), len(held))
    due, st["held"] = held[:n], held[n:]
    return [line for _, at, line in due
            if "reading" not in line or (mode != "batch" and now - at <= 300)]


def run(cls, a) -> None:
    view = cls(a)
    if a.mode == "batch":
        sc = scenario_list(a)
        w = World(a.seed, sc, a.start - HOUR / a.speed, a.speed, origin=a.start, default_at=2 * HOUR,
                  external=a.external_controller, loss_every=a.loss_every)
        st = {"_world": w, "held": [], "started": False}
        advance(st, view, a.start + a.days * DAY / a.speed, a.start)
        lines = deliver(st, float("inf"), "batch")
        view.done()
        with open(a.events, "w") as out:
            out.writelines(printed(x) + "\n" for x in lines)
        print(f"{len(lines)} lines: {a.events}", file=sys.stderr)
        return

    commands = a.commands or os.path.join(os.path.dirname(a.world_def), "commands.jsonl")

    def load():
        try:
            with open(a.state) as fh:
                d = json.load(fh)
            st = {**d, "_world": World.load(d["world"]), "_commands": commands}
            view.state = d["view"]
            return st
        except FileNotFoundError:
            now = time.time()
            d = world_def(a, now)
            w = World(d["seed"], d["scenarios"], d["start"], d["speed"], origin=d["origin"],
                      external=d.get("external", ()), loss_every=d.get("loss_every", LOSS_EVERY))
            return {"_world": w, "held": [], "started": False, "render_from": now - a.backfill, "new": True,
                    "_commands": commands}

    def save(st):
        d = {k: v for k, v in st.items() if not k.startswith("_")}
        d.update(world=st["_world"].dump(), view=view.state)
        tmp = f"{a.state}.tmp"
        with open(tmp, "w") as fh:
            json.dump(d, fh)
        os.replace(tmp, a.state)

    def tick(st):
        now = time.time()
        w = st["_world"]
        if w.real(w.m * MIN) < now - a.catch_up and not st.pop("new", False):
            print(f"{cls.name}: {(now - w.real(w.m * MIN)) / 3600:.1f} h since the last tick; printing the last "
                  f"{a.catch_up / 3600:g} h of it", file=sys.stderr)
            st["render_from"] = max(st["render_from"], now - a.catch_up)
        advance(st, view, now, st["render_from"])
        due = deliver(st, now, a.mode)
        view.done()
        save(st)
        return due

    if a.mode == "tick":
        for x in tick(load()):
            print(printed(x))
    elif a.mode == "serve":
        st = load()
        for raw in sys.stdin:
            try:
                op = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(op, dict) or op.get("op") == "stop":
                break
            if op.get("op") == "item":
                r = op.get("run")
                for x in tick(st):
                    sys.stdout.write(printed({**x, "run": r} if "event" in x else x) + "\n")
                print(json.dumps({"done": 0, "run": r}), flush=True)
    else:
        st = load()
        while True:
            for x in tick(st):
                print(printed(x), flush=True)
            sys.stdout.flush()
            time.sleep(a.every)


def app_metrics(w: World, svc: str, row: dict, at: float) -> dict:
    """A service's own metrics for a minute, as a metrics agent scrapes its pods and ships them (one line a service a
    minute, its samples summed over the pods): requests in flight and queued for a worker; and for the services on
    the orders database, their connection pools' connections in use and idle and the pools' size. The pools' waiting
    queries (OpenTelemetry's db.client.connections.pending_requests) are not shipped: the one quantity the world keeps
    hidden on purpose (README.md, *The hidden quantity*)."""
    base = {"service": svc, "namespace": NAMESPACE, "cluster": CLUSTER}
    s = [{"name": "http_server_active_requests", "labels": base, "value": row["in_flight"]},
         {"name": "http_server_queued_requests", "labels": base, "value": row["queued"]}]
    pl = row.get("pool")
    if pl:
        db = {**base, "pool": f"{svc}-{DB}"}
        s += [{"name": "db_client_connections_usage", "labels": {**db, "state": "used"}, "value": round(pl["used"], 2)},
              {"name": "db_client_connections_usage", "labels": {**db, "state": "idle"},
               "value": round(pl["max"] - pl["used"], 2)},
              {"name": "db_client_connections_max", "labels": db, "value": pl["max"]}]
    return {"time": iso(at), "interval": 60, "job": svc, "samples": s}


# ---- this file's own stream: the load, and world.jsonl

class Load(View):
    """The offered load, as the traffic model says it (an input no valve controls: a disturbance), a line per
    service per minute; and world.jsonl."""
    name = "world"
    backfill = "1h"

    @staticmethod
    def add_args(p) -> None:
        p.add_argument("--world", default=None, help="where world.jsonl is written (default .world.jsonl; batch: "
                                                     "world.jsonl)")

    def __init__(self, args):
        super().__init__(args)
        self.path = args.world or ("world.jsonl" if args.mode == "batch" else ".world.jsonl")
        self.buf: list[str] = []

    def start(self, w, out):
        if os.path.isfile(self.path):
            os.remove(self.path)                                 # a new stream: an old world's lines go

    def render(self, w, m, haps, rng, out):
        for x in haps:
            if x["k"] != "minute":
                continue
            row, t0 = x["row"], x["start"]
            at = w.real(t0)
            self.buf.append(json.dumps(world_line(w, row, x["e"], t0)) + "\n")
            out.append([w.real(x["t"]) + rng.uniform(0, 2), at,
                        {"event": "load.minute", "data": {"time": iso(at), "service": x["e"],
                                                          "offered_rps": row["rps"], **row["offered"]}}])
            got = app_metrics(w, x["e"], row, at)
            when = w.real(x["t"]) + rng.uniform(2, 15)
            out.append([when, at, {"event": "app.metrics", "data": got}])
            for s in got["samples"]:
                self.sample(out, when, at, s["name"], s["labels"], s["value"])
            self.sample(out, when, at, "shop_offered_requests_per_second", {"service": x["e"]}, row["rps"])

    def done(self):
        if self.buf:
            with open(self.path, "a") as fh:
                fh.writelines(self.buf)
            self.buf = []


if __name__ == "__main__":
    main(Load, __doc__)
