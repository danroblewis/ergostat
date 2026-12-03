"""Synthetic records with known dynamics: stocks, flows, control loops, a cascade, a disturbance and a decoy, each
written with its answer key. Standard library only.

Each case simulates a system minute by minute and emits ergostat events from it, as ``gen.py``'s cases do (the same
``events.jsonl``, ``truth.jsonl`` and ``key.json``: the projections' truth, scored as before), and beside them
``dynamics.json``, the dynamics' truth (``Dyn``):

- ``stocks``: each true stock, its unit, what it is (a projection's state, or a quantity the events carry), and its
  level at the end of every bin of the grid (``t0``, ``step``, ``bins``). Every level is the running sum of the flows
  recorded into and out of it, so the truth conserves exactly.
- ``sinks``: the finished states objects pile up in (done, abandoned, terminated...): outside the system, a cloud. A
  method that keeps one as a stock is not wrong; the scorer maps a stock that matches one to the cloud.
- ``flows``: ``from`` and ``to`` (a stock, or None for a cloud), what it is (``valve``: a controller's action;
  ``disturbance``: an input no valve controls; ``internal``), the events that count it (``rate_source``), its law in
  words, and its count (units moved) in every bin.
- ``loops``: a controller's ``sensor`` (a stock), its ``setpoint`` (a number, or ``{"loop": OUTER}`` when an outer loop
  sets it: a cascade), what it ``acts_on`` (stocks and ``flow:NAME``, any of which an inferred loop may name), its
  ``sign`` (+1: the action rises when the sensor is above the setpoint; -1: when below), its ``lag_s`` (from a change in
  the sensor to the actuator's effect: the decision period's half plus the actuation delay), how often it decides
  (``every_s``), the events that carry its decisions (``decides``), and its law in words. A loop's setpoint series (the
  inner loop of a cascade) is in ``setpoint_levels``.
- ``cascades``: ``[OUTER, INNER]`` pairs; ``depth`` the longest chain of loops.
- ``disturbances``: the inputs no valve controls (a surge of arrivals, losses), each a flow.
- ``decoys``: a reading that moves with the system but causes nothing and is read by no controller (a sample-and-hold
  series on the grid): an inferred flow or loop built on one is wrong.
- ``horizon``: the bins ahead the held-out prediction is scored at.

The cases (``CASES``); generic names only:

    workqueue   a work queue: items arrive (a daily cycle and a surge: the disturbance), wait, are served by agents,
                finish or are abandoned; a PI staffing controller reads the queue's depth gauge every 15 minutes and
                calls agents in (they come on after a lag) or sends idle ones off. Decoy: dashboard views, which follow
                the queue half an hour late.
    autoscale   batch jobs run on instances, two slots each. Cascade: a scaler reads the queued jobs every 5 minutes
                and sets the desired instance count (outer loop); the group controller launches instances (booting
                3-6 minutes) or drains idle ones toward it every minute (inner loop). Disturbances: a load spike, and
                instances lost (their jobs fail). Decoy: a published load forecast, the daily cycle without the spike.
    inventory   one product's units on hand and on order. Customer orders consume units (or wait backordered); a
                reorder review every 4 hours orders up to a target when the position (on hand + on order - backorders)
                falls 30 below it (inner loop); a daily plan raises the target with the backorders and lowers it when
                none (outer loop, a cascade). Disturbances: demand (a promotion doubles it for two days) and shrinkage.
                Decoy: the dock's temperature, a daily cycle like the orders'.

    python3 dyngen.py CASE OUT_DIR [--seed N] [--events N]
"""

from __future__ import annotations

import argparse
import json
import math
import random
from collections import deque
from pathlib import Path

import gen

T0 = gen.T0
DAY = gen.DAY
MIN = 60.0
BASE_EVENTS = 5000            # the event count a case's base days make, about: --events scales its days


class Dyn:
    """The dynamics' truth of one case, built as the simulation runs: every move recorded at its moment."""

    def __init__(self, H: float, step: float, horizon: int):
        self.H, self.step, self.horizon = H, step, horizon
        self.bins = int(math.ceil(H / step))
        self.stocks: dict = {}
        self.sinks: dict = {}
        self.flows: dict = {}
        self.moves: dict = {}            # flow -> [count per bin]
        self.loops: dict = {}
        self.cascades: list = []
        self.disturbances: list = []
        self.decoys: dict = {}
        self.points: dict = {}           # decoy or setpoint -> [(t, v)]

    def bin(self, t: float) -> int:
        return min(self.bins - 1, max(0, int(t / self.step)))

    def stock(self, name, unit, of, note="", initial=0.0):
        self.stocks[name] = {"unit": unit, "of": of, "note": note, "initial": initial}

    def sink(self, name, unit, of, note=""):
        self.sinks[name] = {"unit": unit, "of": of, "note": note}

    def flow(self, name, frm, to, kind, rate_source, law, sink=None):
        self.flows[name] = {"from": frm, "to": to, "kind": kind, "rate_source": rate_source, "law": law,
                            **({"sink": sink} if sink else {})}
        self.moves[name] = [0.0] * self.bins
        if kind == "disturbance":
            self.disturbances.append({"flow": name, "note": law})

    def move(self, name: str, t: float, q: float = 1.0) -> None:
        if 0 <= t < self.H:
            self.moves[name][self.bin(t)] += q

    def loop(self, name, sensor, setpoint, acts_on, sign, lag_s, every_s, decides, law):
        self.loops[name] = {"sensor": sensor, "setpoint": setpoint, "acts_on": acts_on, "sign": sign,
                            "lag_s": lag_s, "every_s": every_s, "decides": decides, "law": law}

    def decoy(self, name, source, why):
        self.decoys[name] = {"source": source, "why": why}

    def point(self, name: str, t: float, v: float) -> None:
        if 0 <= t < self.H:
            self.points.setdefault(name, []).append((t, v))

    def held(self, name: str) -> list:
        """A reading's sample-and-hold value at the end of every bin (None before its first)."""
        pts = sorted(self.points.get(name, []))
        out, k, v = [], 0, None
        for b in range(self.bins):
            end = (b + 1) * self.step
            while k < len(pts) and pts[k][0] < end:
                v = pts[k][1]
                k += 1
            out.append(v)
        return out

    def levels(self) -> dict:
        lv = {s: [0.0] * self.bins for s in self.stocks}
        now = {s: float(x["initial"]) for s, x in self.stocks.items()}
        sink = {s: [0.0] * self.bins for s in self.sinks}
        acc = {s: 0.0 for s in self.sinks}
        for b in range(self.bins):
            for f, x in self.flows.items():
                q = self.moves[f][b]
                if x["from"] is not None:
                    now[x["from"]] -= q
                if x["to"] is not None:
                    now[x["to"]] += q
                if x.get("sink"):
                    acc[x["sink"]] += q
            for s in self.stocks:
                lv[s][b] = round(now[s], 6)
            for s in self.sinks:
                sink[s][b] = acc[s]
        return lv, sink

    def out(self) -> dict:
        lv, sk = self.levels()

        def depth():
            inner = {i for _, i in self.cascades}
            best = 1 if self.loops else 0
            for o in self.loops:
                if o in inner:
                    continue
                d, cur = 1, o
                while True:
                    nxt = [i for a, i in self.cascades if a == cur]
                    if not nxt:
                        break
                    d, cur = d + 1, nxt[0]
                best = max(best, d)
            return best
        loops = {}
        for n, x in self.loops.items():
            loops[n] = dict(x)
            if isinstance(x["setpoint"], dict) and x["setpoint"].get("loop"):
                loops[n]["setpoint_levels"] = self.held(f"setpoint:{n}")
        return {"t0": T0, "step": self.step, "bins": self.bins, "horizon": self.horizon,
                "stocks": {s: {**{k: v for k, v in x.items() if k != "initial"}, "levels": lv[s]}
                           for s, x in self.stocks.items()},
                "sinks": {s: {**x, "levels": sk[s]} for s, x in self.sinks.items()},
                "flows": {f: {**x, "counts": self.moves[f]} for f, x in self.flows.items()},
                "loops": loops, "cascades": self.cascades, "depth": depth(), "disturbances": self.disturbances,
                "decoys": {d: {**x, "levels": self.held(f"decoy:{d}")} for d, x in self.decoys.items()}}


def poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    k, p, L = 0, 1.0, math.exp(-lam)
    while True:
        p *= rng.random()
        if p <= L:
            return k
        k += 1


def daily(t: float, amp: float = 0.6, phase: float = 0.3) -> float:
    return 1.0 + amp * math.sin(2 * math.pi * (t / DAY - phase))


# ---------------------------------------------------------------- the cases


def workqueue(c: gen.Case, d: Dyn) -> None:
    rng = c.rng
    IT = c.type("item", {f"queue/item.{k}": ["data.item"] for k in ("arrived", "started", "done", "abandoned")},
                ["waiting", "in_service", "done", "abandoned"], ["waiting"], ["done", "abandoned"],
                ["data.channel", "data.priority"], "an item of work: waits, is served by an agent, done or abandoned")
    AG = c.type("agent", {f"staff/agent.{k}": ["data.agent"] for k in ("rostered", "called", "on", "off")},
                ["off", "called", "on"], ["off"], [], ["data.team"],
                "a person on the roster: called in by the staffing controller, on after a lag, sent off when idle")
    c.non_objects["queue/queue.depth"] = "readings: the queue's depth gauge, every 15 minutes (the controller's sensor)"
    c.non_objects["queue/staffing.decision"] = "a controller's decisions: the staffing level it wants"
    c.non_objects["portal/dashboard.views"] = "readings: the decoy (dashboard views, following the queue late)"
    d.stock("waiting", "items", {"type": IT, "state": "waiting"}, "items waiting for an agent")
    d.stock("in_service", "items", {"type": IT, "state": "in_service"}, "items an agent is working on")
    d.stock("agents_off", "agents", {"type": AG, "state": "off"}, "agents on the roster, not working")
    d.stock("agents_called", "agents", {"type": AG, "state": "called"}, "agents called in, not yet on")
    d.stock("agents_on", "agents", {"type": AG, "state": "on"}, "agents working")
    d.sink("done", "items", {"type": IT, "state": "done"})
    d.sink("abandoned", "items", {"type": IT, "state": "abandoned"})
    d.flow("arrive", None, "waiting", "disturbance", "queue/item.arrived",
           "8 an hour on a daily cycle (0.4x to 1.6x), three times that in a 3-hour surge on day 3")
    d.flow("start", "waiting", "in_service", "internal", "queue/item.started", "as idle agents (on - in service) allow")
    d.flow("finish", "in_service", None, "internal", "queue/item.done", "each item served for 25 minutes on average",
           sink="done")
    d.flow("abandon", "waiting", None, "internal", "queue/item.abandoned", "each waiting item leaves at 1/4h",
           sink="abandoned")
    d.flow("roster", None, "agents_off", "internal", "staff/agent.rostered", "the roster read once at the start")
    d.flow("call", "agents_off", "agents_called", "valve", "staff/agent.called", "the staffing controller's action")
    d.flow("come_on", "agents_called", "agents_on", "internal", "staff/agent.on", "10 to 20 minutes after the call")
    d.flow("send_off", "agents_on", "agents_off", "valve", "staff/agent.off", "the controller sends idle agents off")
    SET = 8
    d.loop("staffing", "waiting", SET, ["agents_on", "agents_called", "flow:call", "flow:send_off"], +1, 450 + 900,
           900, "queue/staffing.decision",
           "PI on the depth gauge: desired = 2 + 0.3 (depth - 8) + 0.1 * integral, 1 to 12 agents")
    d.decoy("dashboard_views", "portal/dashboard.views", "follows the waiting items 30 minutes late; nothing reads it")
    agents = [f"agent-{k:02d}" for k in range(1, 13)]
    team = {a: rng.choice(["north", "south"]) for a in agents}
    state = {}
    for k, a in enumerate(agents):
        state[a] = "off"
        c.emit(k * 1.0, "staff", "agent.rostered", {"agent": a, "team": team[a]}, [[AG, a, "off"]])
        d.move("roster", k * 1.0)
    ready: dict = {}                     # called agent -> when on
    waiting: deque = deque()             # (item, arrived)
    busy: dict = {}                      # agent -> (item, ends)
    integ, depth_hist = 0.0, deque(maxlen=3)
    surge = (3 * DAY + 9 * 3600, 3 * DAY + 12 * 3600)
    n = 0
    for m in range(int(c.H // MIN)):
        t = m * MIN
        lam = 8 / 60 * daily(t) * (3.0 if surge[0] <= t < surge[1] else 1.0)
        for _ in range(poisson(rng, lam)):
            n += 1
            it, ta = f"w-{hexid(rng)}{n}", t + rng.uniform(0, 30)
            c.emit(ta, "queue", "item.arrived", {"item": it, "channel": rng.choice(["mail", "web", "phone"]),
                                                 "priority": rng.choice(["low", "normal", "high"])}, [[IT, it, "waiting"]])
            d.move("arrive", ta)
            waiting.append((it, ta))
        for x in list(waiting):          # abandonment
            if rng.random() < MIN / (4 * 3600):
                waiting.remove(x)
                c.emit(t + 40, "queue", "item.abandoned", {"item": x[0], "waited_s": round(t + 40 - x[1])},
                       [[IT, x[0], "abandoned"]])
                d.move("abandon", t + 40)
        for a, (it, te) in list(busy.items()):
            if te < t + MIN:
                del busy[a]
                c.emit(te, "queue", "item.done", {"item": it, "agent": a,
                                                  "resolution": rng.choice(["solved", "solved", "referred"])},
                       [[IT, it, "done"]])
                d.move("finish", te)
        for a, tr in list(ready.items()):
            if tr < t + MIN:
                del ready[a]
                state[a] = "on"
                c.emit(tr, "staff", "agent.on", {"agent": a}, [[AG, a, "on"]])
                d.move("come_on", tr)
        for a in agents:                 # idle agents take the oldest waiting items
            if state[a] == "on" and a not in busy and waiting:
                it, _ = waiting.popleft()
                ts = t + 45 + rng.uniform(0, 10)
                busy[a] = (it, ts + rng.expovariate(1 / (25 * 60)))
                c.emit(ts, "queue", "item.started", {"item": it, "agent": a}, [[IT, it, "in_service"]])
                d.move("start", ts)
        if m % 15 == 0:
            tr = t + 2
            meas = max(0, len(waiting) + rng.choice([-1, 0, 0, 1]))
            c.emit(tr, "queue", "queue.depth", {"queue": "main", "value": meas}, [])
            depth_hist.append(len(waiting))
            dv = max(0.0, 0.8 * depth_hist[0] + 3 * daily(t, 0.5, 0.35) + rng.gauss(0, 1.0))
            c.emit(t + 300, "portal", "dashboard.views", {"board": "queue", "value": round(dv, 1)}, [])
            d.point("decoy:dashboard_views", t + 300, dv)
            e = meas - SET
            integ = max(-10.0, min(40.0, integ + e * 0.25))
            on = sum(1 for a in agents if state[a] in ("on", "called"))
            want = max(1, min(12, round(2 + 0.3 * e + 0.1 * integ)))
            c.emit(t + 55, "queue", "staffing.decision", {"queue": "main", "desired": want, "depth": meas,
                                                          "target": SET, "working": on}, [])
            if want > on:
                for a in [a for a in agents if state[a] == "off"][:want - on]:
                    state[a] = "called"
                    tc = t + 56
                    c.emit(tc, "staff", "agent.called", {"agent": a, "by": "staffing"}, [[AG, a, "called"]])
                    d.move("call", tc)
                    ready[a] = tc + rng.uniform(600, 1200)
            elif want < on:
                for a in [a for a in agents if state[a] == "on" and a not in busy][:on - want]:
                    state[a] = "off"
                    c.emit(t + 57, "staff", "agent.off", {"agent": a}, [[AG, a, "off"]])
                    d.move("send_off", t + 57)


def autoscale(c: gen.Case, d: Dyn) -> None:
    rng = c.rng
    JB = c.type("job", {f"batch/job.{k}": ["data.job"] for k in ("submitted", "started", "finished", "failed")},
                ["queued", "running", "finished", "failed"], ["queued"], ["finished", "failed"], ["data.user"],
                "a batch job: queued, run on an instance slot, finished, or failed when its instance is lost")
    IN = c.type("instance", {f"compute/instance.{k}": ["data.instance"] for k in
                             ("requested", "running", "draining", "terminated", "lost")},
                ["pending", "running", "draining", "terminated", "lost"], ["pending"], ["terminated", "lost"],
                ["data.zone", "data.size"], "an instance: requested, booting, running, drained and terminated, or lost")
    c.non_objects["batch/jobs.queued"] = "readings: the queued jobs gauge, every 5 minutes (the scaler's sensor)"
    c.non_objects["compute/scaler.desired"] = "the outer controller's decisions: the desired instance count"
    c.non_objects["compute/group.reconcile"] = "the inner controller's actions: launched and drained"
    c.non_objects["planning/forecast.load"] = "readings: the decoy (a published load forecast)"
    d.stock("queued", "jobs", {"type": JB, "state": "queued"})
    d.stock("running_jobs", "jobs", {"type": JB, "state": "running"})
    d.stock("pending", "instances", {"type": IN, "state": "pending"})
    d.stock("running", "instances", {"type": IN, "state": "running"})
    d.stock("draining", "instances", {"type": IN, "state": "draining"})
    for s, u, T in (("finished", "jobs", JB), ("failed", "jobs", JB), ("terminated", "instances", IN),
                    ("lost", "instances", IN)):
        d.sink(s, u, {"type": T, "state": s})
    d.flow("submit", None, "queued", "disturbance", "batch/job.submitted",
           "8 an hour on a daily cycle, 2.5 times that for 4 hours on day 2 (a load spike)")
    d.flow("start", "queued", "running_jobs", "internal", "batch/job.started", "as free slots (2 an instance) allow")
    d.flow("finish", "running_jobs", None, "internal", "batch/job.finished", "40 minutes a job on average",
           sink="finished")
    d.flow("fail", "running_jobs", None, "disturbance", "batch/job.failed", "the jobs on a lost instance",
           sink="failed")
    d.flow("launch", None, "pending", "valve", "compute/instance.requested", "the group controller's launches")
    d.flow("boot", "pending", "running", "internal", "compute/instance.running", "3 to 6 minutes after the launch")
    d.flow("drain", "running", "draining", "valve", "compute/instance.draining", "the group controller drains idle ones")
    d.flow("terminate", "draining", None, "internal", "compute/instance.terminated", "1 to 2 minutes after draining",
           sink="terminated")
    d.flow("lose", "running", None, "disturbance", "compute/instance.lost", "each running instance lost at 1/36h",
           sink="lost")
    SET = 4
    d.loop("scaler", "queued", SET, ["running", "pending", "flow:launch", "flow:drain"], +1, 150 + 270, 300,
           "compute/scaler.desired", "integral: desired += 0.12 (queued - 4) every 5 minutes, 1 to 20 instances")
    d.loop("group", "running", {"loop": "scaler"}, ["pending", "flow:launch", "flow:drain"], -1, 30 + 270, 60,
           "compute/group.reconcile",
           "every minute: launch desired - (pending + running), or drain the idle excess")
    d.cascades.append(["scaler", "group"])
    d.decoy("load_forecast", "planning/forecast.load", "the daily cycle without the spike; nothing reads it")
    insts: dict = {}           # id -> {"state", "ready", "jobs": set, "ends"}
    queue: deque = deque()
    jobs: dict = {}            # job -> (instance, ends)
    desired_f, desired = 2.0, 2
    spike = (2 * DAY + 14 * 3600, 2 * DAY + 18 * 3600)
    n = k = 0

    def launch(t, why):
        nonlocal k
        k += 1
        i = f"i-{hexid(rng, 10)}"
        insts[i] = {"state": "pending", "ready": t + rng.uniform(180, 360), "jobs": set()}
        c.emit(t, "compute", "instance.requested", {"instance": i, "zone": rng.choice(["za", "zb", "zc"]),
                                                    "size": "m", "by": why}, [[IN, i, "pending"]])
        d.move("launch", t)
    for _ in range(desired):
        launch(1.0, "initial")
    for m in range(int(c.H // MIN)):
        t = m * MIN
        lam = 8 / 60 * daily(t, 0.6, 0.3) * (2.5 if spike[0] <= t < spike[1] else 1.0)
        for _ in range(poisson(rng, lam)):
            n += 1
            j, ta = f"job-{n:06d}", t + rng.uniform(0, 20)
            c.emit(ta, "batch", "job.submitted", {"job": j, "user": f"user{rng.randint(1, 40)}",
                                                  "cpus": rng.choice([1, 2])}, [[JB, j, "queued"]])
            d.move("submit", ta)
            queue.append(j)
        for i, x in list(insts.items()):
            if x["state"] == "pending" and x["ready"] < t + MIN:
                x["state"] = "running"
                c.emit(x["ready"], "compute", "instance.running", {"instance": i}, [[IN, i, "running"]])
                d.move("boot", x["ready"])
            elif x["state"] == "draining" and x["ends"] < t + MIN:
                x["state"] = "terminated"
                c.emit(x["ends"], "compute", "instance.terminated", {"instance": i}, [[IN, i, "terminated"]])
                d.move("terminate", x["ends"])
            elif x["state"] == "running" and rng.random() < MIN / (36 * 3600):
                x["state"] = "lost"
                tl = t + 25
                c.emit(tl, "compute", "instance.lost", {"instance": i, "reason": "host failure"}, [[IN, i, "lost"]])
                d.move("lose", tl)
                for j in x["jobs"]:
                    del jobs[j]
                    c.emit(tl + 1, "batch", "job.failed", {"job": j, "instance": i, "exit": 137}, [[JB, j, "failed"]])
                    d.move("fail", tl + 1)
                x["jobs"] = set()
        for j, (i, te) in list(jobs.items()):
            if te < t + MIN:
                del jobs[j]
                insts[i]["jobs"].discard(j)
                c.emit(te, "batch", "job.finished", {"job": j, "instance": i}, [[JB, j, "finished"]])
                d.move("finish", te)
        for i, x in insts.items():
            while x["state"] == "running" and len(x["jobs"]) < 2 and queue:
                j = queue.popleft()
                ts = t + 40 + rng.uniform(0, 10)
                jobs[j] = (i, ts + rng.expovariate(1 / (40 * 60)))
                x["jobs"].add(j)
                c.emit(ts, "batch", "job.started", {"job": j, "instance": i}, [[JB, j, "running"]])
                d.move("start", ts)
        if m % 5 == 0:                    # the outer loop: the scaler
            q = len(queue)
            c.emit(t + 3, "batch", "jobs.queued", {"pool": "default", "value": q}, [])
            desired_f = max(1.0, min(20.0, desired_f + 0.12 * (q - SET)))
            desired = round(desired_f)
            c.emit(t + 52, "compute", "scaler.desired", {"group": "workers", "desired": desired, "queued": q,
                                                         "target": SET}, [])
            d.point("setpoint:group", t + 52, desired)
        if m % 15 == 0:
            fv = 8 * daily(t, 0.6, 0.3) + rng.gauss(0, 0.6)
            c.emit(t + 7, "planning", "forecast.load", {"pool": "default", "value": round(fv, 2)}, [])
            d.point("decoy:load_forecast", t + 7, fv)
        have = [i for i, x in insts.items() if x["state"] in ("pending", "running")]   # the inner loop: the group
        if len(have) < desired:
            for _ in range(desired - len(have)):
                launch(t + 55, "group")
            c.emit(t + 55, "compute", "group.reconcile", {"group": "workers", "desired": desired, "had": len(have),
                                                          "launched": desired - len(have), "drained": 0}, [])
        elif len(have) > desired:
            idle = [i for i in have if insts[i]["state"] == "running" and not insts[i]["jobs"]][:len(have) - desired]
            for i in idle:
                insts[i]["state"] = "draining"
                insts[i]["ends"] = t + 56 + rng.uniform(60, 120)
                c.emit(t + 56, "compute", "instance.draining", {"instance": i}, [[IN, i, "draining"]])
                d.move("drain", t + 56)
            if idle:
                c.emit(t + 55, "compute", "group.reconcile", {"group": "workers", "desired": desired,
                                                              "had": len(have), "launched": 0, "drained": len(idle)}, [])


def inventory(c: gen.Case, d: Dyn) -> None:
    rng = c.rng
    OR = c.type("order", {f"shop/order.{k}": ["data.order"] for k in ("placed", "backordered", "shipped")},
                ["placed", "backordered", "shipped"], ["placed"], ["shipped"], ["data.customer", "data.qty"],
                "a customer's order: shipped from stock, or backordered until stock arrives")
    PO = c.type("purchase", {f"supply/po.{k}": ["data.po"] for k in ("placed", "shipped", "received")},
                ["open", "in_transit", "received"], ["open"], ["received"], ["data.supplier", "data.qty"],
                "a purchase order to the supplier: placed, shipped, received into stock")
    c.non_objects["warehouse/stock.level"] = "readings: units on hand, hourly"
    c.non_objects["warehouse/stock.adjusted"] = "a count correction: units lost (shrinkage, a disturbance)"
    c.non_objects["supply/reorder.review"] = "the inner controller's reviews: the position, the target, what it ordered"
    c.non_objects["supply/plan.target"] = "the outer controller's decisions: the order-up-to target"
    c.non_objects["facility/dock.temperature"] = "readings: the decoy"
    d.stock("on_hand", "units", {"quantity": "units on hand: received in, shipped and adjusted out"}, initial=100)
    d.stock("on_order", "units", {"quantity": "units on open purchase orders (open and in transit)"})
    d.stock("orders_placed", "orders", {"type": OR, "state": "placed"})
    d.stock("backordered", "orders", {"type": OR, "state": "backordered"})
    d.stock("po_open", "purchases", {"type": PO, "state": "open"})
    d.stock("po_in_transit", "purchases", {"type": PO, "state": "in_transit"})
    d.sink("shipped", "orders", {"type": OR, "state": "shipped"})
    d.sink("received", "purchases", {"type": PO, "state": "received"})
    d.flow("order", None, "on_order", "valve", "supply/po.placed (qty)", "the reorder review's purchases")
    d.flow("receive", "on_order", "on_hand", "internal", "supply/po.received (qty)", "1 to 2 days after the purchase")
    d.flow("ship_units", "on_hand", None, "disturbance", "shop/order.shipped (qty)", "the customers' demand")
    d.flow("shrink", "on_hand", None, "disturbance", "warehouse/stock.adjusted (delta)", "about 2 units a day lost")
    d.flow("place", None, "orders_placed", "disturbance", "shop/order.placed",
           "3 an hour on a daily cycle, doubled by a promotion on days 8 and 9")
    d.flow("ship_now", "orders_placed", None, "internal", "shop/order.shipped", "picked in 30 minutes when in stock",
           sink="shipped")
    d.flow("backorder", "orders_placed", "backordered", "internal", "shop/order.backordered", "not enough on hand")
    d.flow("ship_late", "backordered", None, "internal", "shop/order.shipped", "first in, first out, as stock arrives",
           sink="shipped")
    d.flow("po_place", None, "po_open", "valve", "supply/po.placed", "one purchase a review that orders")
    d.flow("po_ship", "po_open", "po_in_transit", "internal", "supply/po.shipped", "4 to 10 hours after placing")
    d.flow("po_receive", "po_in_transit", None, "internal", "supply/po.received", "about a day in transit",
           sink="received")
    d.loop("reorder", "on_hand", {"loop": "planning"}, ["on_order", "po_open", "flow:order", "flow:po_place"], -1,
           2 * 3600 + 30 * 3600, 4 * 3600, "supply/reorder.review",
           "every 4 hours: position = on hand + on order - backordered units; below target - 30, order target - position")
    d.loop("planning", "backordered", 0, ["on_order", "flow:order"], +1, 12 * 3600 + 2 * 3600 + 30 * 3600, DAY,
           "supply/plan.target", "daily: target += 5 a backordered order (at most 25); none and plenty on hand: -5")
    d.cascades.append(["planning", "reorder"])
    d.decoy("dock_temperature", "facility/dock.temperature", "a daily cycle in phase with the orders; causes nothing")
    on_hand, target = 100.0, 120
    pos: dict = {}                      # po -> {"qty", "state", "at"}
    picking: list = []                  # (when, order, qty)
    back: deque = deque()               # (order, qty)
    promo = (8 * DAY, 10 * DAY)
    n = npo = 0
    d.point("setpoint:reorder", 0, target)

    def ship(t, o, qty, late):
        nonlocal on_hand
        on_hand -= qty
        c.emit(t, "shop", "order.shipped", {"order": o, "qty": qty, "late": late}, [[OR, o, "shipped"]])
        d.move("ship_units", t, qty)
        d.move("ship_late" if late else "ship_now", t)
    for m in range(int(c.H // MIN)):
        t = m * MIN
        lam = 3 / 60 * daily(t, 0.7, 0.3) * (2.0 if promo[0] <= t < promo[1] else 1.0)
        for _ in range(poisson(rng, lam)):
            n += 1
            o, ta, qty = f"so-{n:05d}", t + rng.uniform(0, 20), rng.randint(1, 3)
            c.emit(ta, "shop", "order.placed", {"order": o, "customer": f"c{rng.randint(1, 900)}", "qty": qty},
                   [[OR, o, "placed"]])
            d.move("place", ta)
            picking.append((ta + rng.expovariate(1 / 1800), o, qty))
        for p, x in pos.items():
            if x["state"] == "open" and x["at"] < t + MIN:
                x["state"], x["at"] = "in_transit", x["at"] + rng.lognormvariate(math.log(24 * 3600), 0.3)
                c.emit(x["ship"], "supply", "po.shipped", {"po": p, "carrier": rng.choice(["road", "rail"])},
                       [[PO, p, "in_transit"]])
                d.move("po_ship", x["ship"])
            elif x["state"] == "in_transit" and x["at"] < t + MIN:
                x["state"] = "received"
                on_hand += x["qty"]
                c.emit(x["at"], "supply", "po.received", {"po": p, "qty": x["qty"]}, [[PO, p, "received"]])
                d.move("po_receive", x["at"])
                d.move("receive", x["at"], x["qty"])
                while back and back[0][1] <= on_hand:          # backorders first, oldest first
                    o, q = back.popleft()
                    ship(x["at"] + 60, o, q, True)
        for w in [w for w in picking if w[0] < t + MIN]:
            picking.remove(w)
            if not back and on_hand >= w[2]:
                ship(w[0], w[1], w[2], False)
            else:
                c.emit(w[0], "shop", "order.backordered", {"order": w[1], "qty": w[2]}, [[OR, w[1], "backordered"]])
                d.move("backorder", w[0])
                back.append((w[1], w[2]))
        if rng.random() < MIN / (12 * 3600) and on_hand >= 1:
            q = min(on_hand, rng.randint(1, 2))
            on_hand -= q
            c.emit(t + 30, "warehouse", "stock.adjusted", {"sku": "widget-a", "delta": -q, "reason": "damaged"}, [])
            d.move("shrink", t + 30, q)
        if m % 60 == 0:
            c.emit(t + 5, "warehouse", "stock.level", {"sku": "widget-a", "value": on_hand}, [])
            temp = 18 + 4 * math.sin(2 * math.pi * (t / DAY - 0.3)) + rng.gauss(0, 0.4)
            c.emit(t + 9, "facility", "dock.temperature", {"dock": "d1", "value": round(temp, 2)}, [])
            d.point("decoy:dock_temperature", t + 9, temp)
        if m % (24 * 60) == 30:            # the outer loop: the plan
            nb = len(back)
            target = min(400, target + min(25, 5 * nb)) if nb else (target - 5 if on_hand > target / 2 else target)
            target = max(60, target)
            c.emit(t + 10, "supply", "plan.target", {"sku": "widget-a", "target": target, "backordered": nb}, [])
            d.point("setpoint:reorder", t + 10, target)
        if m % (4 * 60) == 0:              # the inner loop: the review
            on_order = sum(x["qty"] for x in pos.values() if x["state"] != "received")
            position = on_hand + on_order - sum(q for _, q in back)
            q = target - position if position < target - 30 else 0
            c.emit(t + 20, "supply", "reorder.review", {"sku": "widget-a", "position": position, "target": target,
                                                        "ordered": q}, [])
            if q > 0:
                npo += 1
                p = f"PO-{npo:04d}"
                tp = t + 21
                pos[p] = {"qty": q, "state": "open", "at": tp + rng.uniform(4 * 3600, 10 * 3600)}
                pos[p]["ship"] = pos[p]["at"]
                c.emit(tp, "supply", "po.placed", {"po": p, "qty": q, "supplier": "supplier-1"}, [[PO, p, "open"]])
                d.move("order", tp, q)
                d.move("po_place", tp)


def hexid(rng, n=6):
    return gen.hexid(rng, n)


CASES = {"workqueue": (workqueue, 7.0, 15 * MIN, 6), "autoscale": (autoscale, 4.0, 5 * MIN, 6),
         "inventory": (inventory, 21.0, 60 * MIN, 6)}       # case -> (function, base days, grid step, horizon bins)


def make(case: str, seed: int, events: int = BASE_EVENTS) -> tuple[list, dict, dict]:
    """The case's records (as ``gen.make``'s), its key, and its dynamics' truth."""
    fn, days, step, horizon = CASES[case]
    H = days * DAY * max(0.2, events / BASE_EVENTS)
    rng = random.Random(f"{seed}/{case}")
    c = gen.Case(case, rng, events, H)
    d = Dyn(H, step, horizon)
    fn(c, d)
    c.recs.sort(key=lambda r: r[0])
    return c.recs, {"types": c.types, "non_objects": c.non_objects}, d.out()


def write(case: str, seed: int, out: Path, events: int = BASE_EVENTS) -> int:
    recs, key, dyn = make(case, seed, events)
    n = gen.write(recs, key, out, seed)
    (out / "dynamics.json").write_text(json.dumps(dyn))
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("case", choices=list(CASES))
    ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--events", type=int, default=BASE_EVENTS)
    a = ap.parse_args()
    n = write(a.case, a.seed, Path(a.out), a.events)
    print(f"{a.case} seed {a.seed}: {n} events -> {a.out}")


if __name__ == "__main__":
    main()
