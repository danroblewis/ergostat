"""Synthetic records with known dynamics: stocks, flows, control loops, a cascade, a disturbance and a decoy, each
written with its answer key, and the traps a structure search must get past (a wrong root, a dormant backlog, a pool
held full, a sensor read late). Standard library only.

Each case simulates a system minute by minute and emits ergostat events from it, as ``gen.py``'s cases do (the same
``events.jsonl``, ``truth.jsonl`` and ``key.json``: the materializations' truth, scored as before), and beside them
``dynamics.json``, the dynamics' truth (``Dyn``):

- ``stocks``: each true stock, its unit, what it is (a materialization's state, or a quantity the events carry), and its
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
- ``dormant`` (on a stock, its flows and its loop): structure that sits at 0 almost always and moves only when a valve
  fails; ``failures`` (when a case has one): the valve, and when it was out of action. A loop's ``sensor_delay_s``
  (when it has one): how late its reading arrives, counted in its ``lag_s``.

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
    accounts    the wrong root. The record is API requests (about 83% of its events, two each, a clean lifecycle with
                its own key): the obvious first materialization. The system is customers, seen only through those requests:
                a customer's state changes when a lifecycle route is served (signup, invite, subscribe, trial-expired,
                cancel), and every other request it makes is about it but leaves its state. Customers wait for a trial
                seat; an onboarding controller invites from the waitlist every 2 hours to hold 10 trials. Requests
                are served in a second: no stock at the grid's step, only the cloud. Disturbance: signups (a campaign
                at 3x). Decoy: the API's latency.
    fulfil      a dormant backlog. Orders are picked, packed and booked with the carrier by a dispatcher every 5
                minutes; the carrier's link is down once (5 hours, 30% in), every booking fails and the order is held,
                and once it is back the held orders are released 15 a run. ``held`` is 0 in about 96% of the bins:
                marked dormant, with its flows and the retry loop. Disturbance: orders. Decoy: the conveyor's speed.
    farm        a pool held full. 20 render slots, filled from the backlog by a dispatcher every 5 minutes; demand is
                above capacity most of the day, so the pool sits at its limit (18 +- 1.3 at the end of a bin) while 2
                jobs a bin go in and out. Waiting jobs are cancelled at 1/4h. Disturbances: submissions, and a scene of
                80 jobs dropped at once halfway. Decoy: the electricity price.
    lagged      sensor lag beyond a bin. A scaler acts every 5 minutes on a queue-depth reading its metrics pipeline
                delivers 30 minutes late (six bins), launching workers (ready 3-5 minutes later) or stopping idle ones,
                so the pool runs out of phase with the queue. Disturbance: messages (a 2-hour surge at 2.5x). Decoy: a
                disk's use, a daily sawtooth.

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
        self.failures: list = []         # a valve out of action: {"flow", "from_s", "to_s", "note"}

    def bin(self, t: float) -> int:
        return min(self.bins - 1, max(0, int(t / self.step)))

    def stock(self, name, unit, of, note="", initial=0.0, dormant=False):
        self.stocks[name] = {"unit": unit, "of": of, "note": note, "initial": initial,
                             **({"dormant": True} if dormant else {})}

    def sink(self, name, unit, of, note=""):
        self.sinks[name] = {"unit": unit, "of": of, "note": note}

    def flow(self, name, frm, to, kind, rate_source, law, sink=None, dormant=False):
        self.flows[name] = {"from": frm, "to": to, "kind": kind, "rate_source": rate_source, "law": law,
                            **({"sink": sink} if sink else {}), **({"dormant": True} if dormant else {})}
        self.moves[name] = [0.0] * self.bins
        if kind == "disturbance":
            self.disturbances.append({"flow": name, "note": law})

    def move(self, name: str, t: float, q: float = 1.0) -> None:
        if 0 <= t < self.H:
            self.moves[name][self.bin(t)] += q

    def loop(self, name, sensor, setpoint, acts_on, sign, lag_s, every_s, decides, law, sensor_delay_s=None,
             dormant=False):
        self.loops[name] = {"sensor": sensor, "setpoint": setpoint, "acts_on": acts_on, "sign": sign,
                            "lag_s": lag_s, "every_s": every_s, "decides": decides, "law": law,
                            **({"sensor_delay_s": sensor_delay_s} if sensor_delay_s else {}),
                            **({"dormant": True} if dormant else {})}

    def failure(self, flow, start, end, note):
        """A valve out of action from ``start`` to ``end`` (seconds into the record)."""
        self.failures.append({"flow": flow, "from_s": round(start, 1), "to_s": round(end, 1), "note": note})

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
                "decoys": {d: {**x, "levels": self.held(f"decoy:{d}")} for d, x in self.decoys.items()},
                **({"failures": self.failures} if self.failures else {})}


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


def accounts(c: gen.Case, d: Dyn) -> None:
    """The wrong root: the record is API requests (most of its events, each a clean two-event lifecycle with its own
    key), and the system is customers, seen only through the requests they make and that are made about them."""
    rng = c.rng
    fams = ("api/request.received", "api/request.completed")
    RQ = c.type("request", {f: ["data.request"] for f in fams}, ["received", "served"], ["received"], ["served"],
                ["data.route", "data.client"], "an API request: received, served a second or so later (most of the record)")
    CU = c.type("customer", {f: ["data.customer"] for f in fams}, ["waitlisted", "trial", "active", "churned"],
                ["waitlisted", "active"], ["churned"], [],
                "a customer, seen only through requests: its state changes when a lifecycle route is served (signup, "
                "invite, subscribe, trial-expired, cancel, import); every other request it makes leaves it as it is")
    c.non_objects["onboarding/invite.decision"] = "a controller's decisions: trials, the waitlist, how many it invited"
    c.non_objects["api/latency.p95"] = "readings: the decoy (the API's latency, hourly)"
    d.stock("waitlisted", "customers", {"type": CU, "state": "waitlisted"}, "signed up, waiting for a trial seat")
    d.stock("trial", "customers", {"type": CU, "state": "trial"}, "customers on a trial")
    d.stock("active", "customers", {"type": CU, "state": "active"}, "paying customers")
    d.sink("churned", "customers", {"type": CU, "state": "churned"})
    d.sink("served", "requests", {"type": RQ, "state": "served"},
           "requests are served in a second or so: no stock of them at the grid's step, only the cloud")
    d.flow("signup", None, "waitlisted", "disturbance", "api/request.completed (route /signup)",
           "4.5 a day on a daily cycle, three times that in a campaign over 15% of the record from 35% in")
    d.flow("admit", "waitlisted", "trial", "valve", "api/request.completed (route /admin/invite)",
           "the onboarding controller's invitations, oldest first")
    d.flow("convert", "trial", "active", "internal", "api/request.completed (route /billing/subscribe)",
           "45% of trials, after 1.6 days on average")
    d.flow("expire", "trial", None, "internal", "api/request.completed (route /internal/trial-expired)",
           "the other 55% of trials", sink="churned")
    d.flow("cancel", "active", None, "internal", "api/request.completed (route /billing/cancel)",
           "each paying customer at 1/15 days", sink="churned")
    d.flow("import", None, "active", "internal", "api/request.completed (route /admin/import)",
           "the existing customers, read once at the start")
    SET, EVERY = 10, 2 * 3600
    d.loop("onboarding", "trial", SET, ["waitlisted", "flow:admit"], -1, EVERY // 2 + 60, EVERY,
           "onboarding/invite.decision", "every 2 hours: invite 10 - trials from the waitlist, oldest first")
    d.decoy("latency_p95", "api/latency.p95", "a daily cycle of the API's latency; nothing reads it")
    state: dict = {}                    # customer -> state
    since: dict = {}                    # trial customer -> (ends, converts)
    wait: deque = deque()
    campaign = (0.35 * c.H, 0.50 * c.H)
    flow_of = {"/signup": "signup", "/admin/invite": "admit", "/billing/subscribe": "convert",
               "/internal/trial-expired": "expire", "/billing/cancel": "cancel", "/admin/import": "import"}
    to_state = {"/signup": "waitlisted", "/admin/invite": "trial", "/billing/subscribe": "active",
                "/internal/trial-expired": "churned", "/billing/cancel": "churned", "/admin/import": "active"}

    def request(t, cust, route, client):
        r, dt = f"req_{hexid(rng, 12)}", rng.lognormvariate(math.log(0.3), 0.6)
        new = to_state.get(route)
        before = [[CU, cust, state[cust]]] if cust in state else []
        c.emit(t, "api", "request.received", {"request": r, "customer": cust, "route": route, "client": client},
               [[RQ, r, "received"], *before])
        if new:
            state[cust] = new
            d.move(flow_of[route], t + dt)
        c.emit(t + dt, "api", "request.completed", {"request": r, "customer": cust, "route": route,
                                                    "status": 201 if new else 200, "ms": round(dt * 1000)},
               [[RQ, r, "served"], [CU, cust, state[cust]]])
    for k in range(15):
        cu = f"cus_{hexid(rng, 8)}"
        request(5.0 * k, cu, "/admin/import", "admin")
    usage = ["/v1/projects", "/v1/reports", "/v1/exports", "/v1/search", "/v1/users"]
    for m in range(int(c.H // MIN)):
        t = m * MIN
        lam = 4.5 / DAY * MIN * daily(t, 0.5, 0.3) * (3.0 if campaign[0] <= t < campaign[1] else 1.0)
        for _ in range(poisson(rng, lam)):
            cu = f"cus_{hexid(rng, 8)}"
            request(t + rng.uniform(0, 10), cu, "/signup", "web")
            wait.append(cu)
        for cu, (te, conv) in list(since.items()):         # a trial ends in the minute it is due, 15 s in
            if te < t + MIN:
                del since[cu]
                if conv:
                    request(t + 15, cu, "/billing/subscribe", "web")
                else:
                    request(t + 15, cu, "/internal/trial-expired", "scheduler")
        live = [cu for cu, s in state.items() if s in ("trial", "active")]
        for cu in live:
            if state[cu] == "active" and rng.random() < MIN / (15 * DAY):
                request(t + 20, cu, "/billing/cancel", "web")
        rate = sum(1.5 if state[cu] == "trial" else 2.5 for cu in live) / DAY * MIN * daily(t, 0.7, 0.3)
        for _ in range(poisson(rng, rate)):
            cu = rng.choice(live)
            if state[cu] in ("trial", "active"):
                request(t + rng.uniform(25, 55), cu, rng.choice(usage), rng.choice(["web", "cli", "sdk"]))
        if m % 60 == 0:
            lat = 140 + 40 * math.sin(2 * math.pi * (t / DAY - 0.25)) + rng.gauss(0, 8)
            c.emit(t + 11, "api", "latency.p95", {"service": "api", "value": round(lat, 1)}, [])
            d.point("decoy:latency_p95", t + 11, lat)
        if m % (EVERY // 60) == 0:
            trials = sum(1 for s in state.values() if s == "trial")
            n = max(0, min(len(wait), SET - trials))
            c.emit(t + 30, "onboarding", "invite.decision", {"trials": trials, "waitlisted": len(wait),
                                                             "target": SET, "invited": n}, [])
            for _ in range(n):
                cu = wait.popleft()
                request(t + 31, cu, "/admin/invite", "onboarding")
                since[cu] = (t + 32 + rng.expovariate(1 / (1.6 * DAY)), rng.random() < 0.45)


def fulfil(c: gen.Case, d: Dyn) -> None:
    """A dormant backlog: packed orders are booked with the carrier every 5 minutes; while the carrier's link is down
    (once in the record) a booking fails and the order is held, and the held orders are released when it is back."""
    rng = c.rng
    OR = c.type("order", {f"shop/order.{k}": ["data.order"] for k in ("placed", "packed", "held", "dispatched")},
                ["queued", "packed", "held", "dispatched"], ["queued"], ["dispatched"], ["data.customer", "data.lines"],
                "an order: queued for picking, packed, booked with the carrier; held when the booking fails")
    c.non_objects["shop/dispatch.run"] = "the dispatcher's runs, every 5 minutes: booked, held, released, the link"
    c.non_objects["facility/conveyor.speed"] = "readings: the decoy (the conveyor's speed, hourly)"
    d.stock("queued", "orders", {"type": OR, "state": "queued"}, "waiting for a picker, or being picked")
    d.stock("packed", "orders", {"type": OR, "state": "packed"}, "packed, waiting for the dispatcher's next run")
    d.stock("held", "orders", {"type": OR, "state": "held"},
            "dormant: the booking failed (the carrier's link down); 0 except during the outage", dormant=True)
    d.sink("dispatched", "orders", {"type": OR, "state": "dispatched"})
    d.flow("place", None, "queued", "disturbance", "shop/order.placed", "10 an hour on a daily cycle (0.4x to 1.6x)")
    d.flow("pack", "queued", "packed", "internal", "shop/order.packed", "5 pickers, 15 to 25 minutes an order")
    d.flow("dispatch", "packed", None, "valve", "shop/order.dispatched (from packed)",
           "the dispatcher books every packed order, every 5 minutes, while the link is up", sink="dispatched")
    d.flow("hold", "packed", "held", "internal", "shop/order.held", "a booking that failed: only while the link is down",
           dormant=True)
    d.flow("release", "held", None, "valve", "shop/order.dispatched (from held)",
           "the dispatcher releases up to 15 held orders a run once the link is back", sink="dispatched", dormant=True)
    d.loop("dispatch", "packed", 0, ["flow:dispatch"], +1, 150 + 20, 300, "shop/dispatch.run",
           "every 5 minutes: book every packed order")
    d.loop("retry", "held", 0, ["flow:release"], +1, 150 + 20, 300, "shop/dispatch.run",
           "every 5 minutes with the link up: release up to 15 held orders, oldest first", dormant=True)
    d.decoy("conveyor_speed", "facility/conveyor.speed", "a daily cycle in phase with the orders; nothing reads it")
    down = (0.3 * c.H, 0.3 * c.H + 5 * 3600)
    d.failure("dispatch", *down, "the carrier's booking link is down for 5 hours: every booking fails")
    queue: deque = deque()
    pickers: dict = {k: None for k in range(5)}      # picker -> (order, ends)
    packed: list = []
    held: deque = deque()
    n = 0
    for m in range(int(c.H // MIN)):
        t = m * MIN
        for _ in range(poisson(rng, 10 / 60 * daily(t, 0.6, 0.3))):
            n += 1
            o, ta = f"ord-{n:06d}", t + rng.uniform(0, 30)
            c.emit(ta, "shop", "order.placed", {"order": o, "customer": f"c{rng.randint(1, 3000)}",
                                                "lines": rng.randint(1, 6)}, [[OR, o, "queued"]])
            d.move("place", ta)
            queue.append(o)
        for p, x in pickers.items():
            if x and x[1] < t + MIN:
                c.emit(x[1], "shop", "order.packed", {"order": x[0], "picker": f"p{p + 1}"}, [[OR, x[0], "packed"]])
                d.move("pack", x[1])
                packed.append((x[1], x[0]))
                pickers[p] = None
            if pickers[p] is None and queue:
                pickers[p] = (queue.popleft(), t + 50 + rng.uniform(15 * 60, 25 * 60))
        if m % 60 == 0:
            v = 1.2 + 0.3 * math.sin(2 * math.pi * (t / DAY - 0.3)) + rng.gauss(0, 0.04)
            c.emit(t + 13, "facility", "conveyor.speed", {"line": "c1", "value": round(v, 3)}, [])
            d.point("decoy:conveyor_speed", t + 13, v)
        if m % 5 == 0:
            tr = t + 20
            up = not (down[0] <= tr < down[1])
            ready, packed = [o for tp, o in packed if tp < tr], [(tp, o) for tp, o in packed if tp >= tr]
            booked, failed, released = len(ready) if up else 0, 0 if up else len(ready), 0
            for o in ready:
                if up:
                    c.emit(tr, "shop", "order.dispatched", {"order": o, "carrier": "carrier-1"},
                           [[OR, o, "dispatched"]])
                    d.move("dispatch", tr)
                else:
                    c.emit(tr, "shop", "order.held", {"order": o, "reason": "carrier unavailable"}, [[OR, o, "held"]])
                    d.move("hold", tr)
                    held.append(o)
            while up and held and released < 15:
                o = held.popleft()
                released += 1
                c.emit(tr + 1, "shop", "order.dispatched", {"order": o, "carrier": "carrier-1", "retried": True},
                       [[OR, o, "dispatched"]])
                d.move("release", tr + 1)
            if booked or failed or released:
                c.emit(tr - 1, "shop", "dispatch.run", {"link": "up" if up else "down", "booked": booked,
                                                        "held": failed, "released": released}, [])


def farm(c: gen.Case, d: Dyn) -> None:
    """A pool held full: 20 render slots, which a dispatcher fills from the backlog every 5 minutes; demand is above
    capacity most of the day, so the pool sits at its limit while jobs pour through it."""
    rng = c.rng
    JB = c.type("job", {f"farm/job.{k}": ["data.job"] for k in ("submitted", "started", "rendered", "cancelled")},
                ["backlog", "rendering", "rendered", "cancelled"], ["backlog"], ["rendered", "cancelled"],
                ["data.user", "data.frames"], "a render job: waits in the backlog, renders in a slot, done or cancelled")
    c.non_objects["farm/dispatch.decision"] = "the dispatcher's decisions: slots busy, the limit, jobs admitted"
    c.non_objects["facility/electricity.price"] = "readings: the decoy (the electricity price, hourly)"
    LIMIT = 20
    d.stock("backlog", "jobs", {"type": JB, "state": "backlog"}, "jobs waiting for a slot")
    d.stock("rendering", "jobs", {"type": JB, "state": "rendering"},
            f"the pool: jobs in the {LIMIT} slots, held at the limit (it barely moves; its flows are large)")
    d.sink("rendered", "jobs", {"type": JB, "state": "rendered"})
    d.sink("cancelled", "jobs", {"type": JB, "state": "cancelled"})
    d.flow("submit", None, "backlog", "disturbance", "farm/job.submitted",
           "32 an hour on a daily cycle (0.75x to 1.25x), and a scene of 80 jobs dropped at once halfway")
    d.flow("admit", "backlog", "rendering", "valve", "farm/job.started", "the dispatcher fills every free slot")
    d.flow("render", "rendering", None, "internal", "farm/job.rendered", "30 to 60 minutes a job", sink="rendered")
    d.flow("cancel", "backlog", None, "internal", "farm/job.cancelled", "each waiting job cancelled at 1/4h",
           sink="cancelled")
    d.loop("dispatcher", "rendering", LIMIT, ["backlog", "flow:admit"], -1, 150 + 1, 300, "farm/dispatch.decision",
           f"every 5 minutes: admit {LIMIT} - rendering jobs from the backlog, oldest first")
    d.decoy("electricity_price", "facility/electricity.price", "a daily cycle; nothing reads it")
    backlog: deque = deque()
    slots: dict = {}                      # job -> ends
    scene = 0.5 * c.H
    n = 0

    def submit(ta):
        nonlocal n
        n += 1
        j = f"rj-{n:06d}"
        c.emit(ta, "farm", "job.submitted", {"job": j, "user": f"artist{rng.randint(1, 25)}",
                                             "frames": rng.randint(10, 240)}, [[JB, j, "backlog"]])
        d.move("submit", ta)
        backlog.append(j)
    for m in range(int(c.H // MIN)):
        t = m * MIN
        for _ in range(poisson(rng, 32 / 60 * daily(t, 0.25, 0.3))):
            submit(t + rng.uniform(0, 30))
        if scene <= t < scene + MIN:
            for _ in range(80):
                submit(t + rng.uniform(0, 40))
        for j, te in list(slots.items()):
            if te < t + MIN:
                del slots[j]
                c.emit(te, "farm", "job.rendered", {"job": j}, [[JB, j, "rendered"]])
                d.move("render", te)
        for j in list(backlog):
            if rng.random() < MIN / (4 * 3600):
                backlog.remove(j)
                c.emit(t + 45, "farm", "job.cancelled", {"job": j}, [[JB, j, "cancelled"]])
                d.move("cancel", t + 45)
        if m % 60 == 0:
            v = 0.12 + 0.05 * math.sin(2 * math.pi * (t / DAY - 0.2)) + rng.gauss(0, 0.004)
            c.emit(t + 17, "facility", "electricity.price", {"zone": "z1", "value": round(v, 4)}, [])
            d.point("decoy:electricity_price", t + 17, v)
        if m % 5 == 0:
            free = LIMIT - len(slots)
            k = min(free, len(backlog))
            c.emit(t + 58, "farm", "dispatch.decision", {"busy": len(slots), "limit": LIMIT, "backlog": len(backlog),
                                                         "admitted": k}, [])
            for _ in range(k):                # after the minute's completions and cancellations
                j = backlog.popleft()
                ts = t + 59 + rng.uniform(0, 0.9)
                slots[j] = ts + rng.uniform(1800, 3600)
                c.emit(ts, "farm", "job.started", {"job": j, "slot": f"s{len(slots):02d}"}, [[JB, j, "rendering"]])
                d.move("admit", ts)


def lagged(c: gen.Case, d: Dyn) -> None:
    """Sensor lag beyond a bin: a scaler acts every 5 minutes on a queue-depth reading its metrics pipeline delivers 30
    minutes late (six bins of the grid), so its workers come and go out of phase with the queue."""
    rng = c.rng
    MS = c.type("message", {f"ingest/message.{k}": ["data.message"] for k in ("arrived", "claimed", "processed")},
                ["waiting", "processing", "processed"], ["waiting"], ["processed"], ["data.producer", "data.bytes"],
                "a message: waits, is processed by a worker, done")
    WK = c.type("worker", {f"fleet/worker.{k}": ["data.worker"] for k in ("registered", "launched", "ready", "stopped")},
                ["stopped", "starting", "running"], ["stopped"], [], ["data.zone"],
                "a worker in a pool of 30: launched by the scaler, ready 3 to 5 minutes later, stopped when idle")
    DELAY = 1800
    c.non_objects["metrics/queue.depth"] = "readings: the waiting messages, every 5 minutes, delivered 30 minutes late"
    c.non_objects["fleet/scaler.decision"] = "a controller's decisions: the workers it wants"
    c.non_objects["metrics/disk.used"] = "readings: the decoy (a disk's use, every 15 minutes)"
    d.stock("waiting", "messages", {"type": MS, "state": "waiting"})
    d.stock("processing", "messages", {"type": MS, "state": "processing"})
    d.stock("workers_stopped", "workers", {"type": WK, "state": "stopped"})
    d.stock("workers_starting", "workers", {"type": WK, "state": "starting"})
    d.stock("workers_running", "workers", {"type": WK, "state": "running"})
    d.sink("processed", "messages", {"type": MS, "state": "processed"})
    d.flow("arrive", None, "waiting", "disturbance", "ingest/message.arrived",
           "30 an hour on a daily cycle (0.4x to 1.6x), 2.5 times that for 2 hours 40% in")
    d.flow("claim", "waiting", "processing", "internal", "ingest/message.claimed", "as idle running workers allow")
    d.flow("process", "processing", None, "internal", "ingest/message.processed", "4 to 10 minutes a message",
           sink="processed")
    d.flow("register", None, "workers_stopped", "internal", "fleet/worker.registered", "the pool read once at the start")
    d.flow("launch", "workers_stopped", "workers_starting", "valve", "fleet/worker.launched", "the scaler's launches")
    d.flow("ready", "workers_starting", "workers_running", "internal", "fleet/worker.ready", "3 to 5 minutes after")
    d.flow("stop", "workers_running", "workers_stopped", "valve", "fleet/worker.stopped", "the scaler stops idle ones")
    d.loop("scaler", "waiting", 0, ["workers_running", "workers_starting", "flow:launch", "flow:stop"], +1,
           150 + DELAY + 240, 300, "fleet/scaler.decision",
           "every 5 minutes: want 1 + reading / 4 workers (1 to 30), the reading 30 minutes old",
           sensor_delay_s=DELAY)
    d.decoy("disk_used", "metrics/disk.used", "a slow daily sawtooth (logs written, rotated at midnight); nothing reads it")
    workers = [f"wk-{k:02d}" for k in range(1, 31)]
    state = {}
    for k, w in enumerate(workers):
        state[w] = "stopped"
        c.emit(k * 1.0, "fleet", "worker.registered", {"worker": w, "zone": rng.choice(["za", "zb"])},
               [[WK, w, "stopped"]])
        d.move("register", k * 1.0)
    waiting: deque = deque()
    busy: dict = {}                       # worker -> (message, ends)
    ready: dict = {}                      # worker -> when ready
    free_at: dict = {}                    # worker -> when it was last ready or free
    past: deque = deque()                 # (t, waiting) sampled every 5 minutes: the pipeline's buffer
    surge = (0.4 * c.H, 0.4 * c.H + 2 * 3600)
    want, n = 2, 0
    for m in range(int(c.H // MIN)):
        t = m * MIN
        lam = 30 / 60 * daily(t, 0.6, 0.3) * (2.5 if surge[0] <= t < surge[1] else 1.0)
        for _ in range(poisson(rng, lam)):
            n += 1
            ms, ta = f"msg-{hexid(rng, 10)}", t + rng.uniform(0, 30)
            c.emit(ta, "ingest", "message.arrived", {"message": ms, "producer": rng.choice(["a", "b", "c"]),
                                                     "bytes": rng.randint(200, 90000)}, [[MS, ms, "waiting"]])
            d.move("arrive", ta)
            waiting.append(ms)
        for w, (ms, te) in list(busy.items()):
            if te < t + MIN:
                del busy[w]
                free_at[w] = te
                c.emit(te, "ingest", "message.processed", {"message": ms, "worker": w}, [[MS, ms, "processed"]])
                d.move("process", te)
        for w, tr in list(ready.items()):
            if tr < t + MIN:
                del ready[w]
                free_at[w] = tr
                state[w] = "running"
                c.emit(tr, "fleet", "worker.ready", {"worker": w}, [[WK, w, "running"]])
                d.move("ready", tr)
        for w in workers:
            if state[w] == "running" and w not in busy and waiting:
                ms = waiting.popleft()
                tc = max(t + 45 + rng.uniform(0, 10), free_at.get(w, 0.0) + 1)
                busy[w] = (ms, tc + rng.uniform(240, 600))
                c.emit(tc, "ingest", "message.claimed", {"message": ms, "worker": w}, [[MS, ms, "processing"]])
                d.move("claim", tc)
        if m % 15 == 0:
            frac = (t % DAY) / DAY
            v = 40 + 30 * frac + rng.gauss(0, 0.5)
            c.emit(t + 8, "metrics", "disk.used", {"host": "db1", "value": round(v, 2)}, [])
            d.point("decoy:disk_used", t + 8, v)
        if m % 5 == 0:
            past.append((t, len(waiting)))
            reading = None
            while past and past[0][0] <= t - DELAY:
                reading = past.popleft()
            if reading is not None:
                c.emit(t + 5, "metrics", "queue.depth", {"queue": "ingest", "value": reading[1]}, [])
                want = max(1, min(30, 1 + round(reading[1] / 4)))
            have = [w for w in workers if state[w] in ("starting", "running")]
            c.emit(t + 50, "fleet", "scaler.decision", {"pool": "ingest", "desired": want, "had": len(have),
                                                        "reading": None if reading is None else reading[1]}, [])
            if want > len(have):
                for w in [w for w in workers if state[w] == "stopped"][:want - len(have)]:
                    state[w] = "starting"
                    c.emit(t + 51, "fleet", "worker.launched", {"worker": w, "by": "scaler"}, [[WK, w, "starting"]])
                    d.move("launch", t + 51)
                    ready[w] = t + 51 + rng.uniform(180, 300)
            elif want < len(have):
                for w in [w for w in workers if state[w] == "running" and w not in busy][:len(have) - want]:
                    state[w] = "stopped"
                    ts = max(t + 52, free_at.get(w, 0.0) + 1)
                    c.emit(ts, "fleet", "worker.stopped", {"worker": w}, [[WK, w, "stopped"]])
                    d.move("stop", ts)


def hexid(rng, n=6):
    return gen.hexid(rng, n)


CASES = {"workqueue": (workqueue, 7.0, 15 * MIN, 6), "autoscale": (autoscale, 4.0, 5 * MIN, 6),
         "inventory": (inventory, 21.0, 60 * MIN, 6), "accounts": (accounts, 21.0, 120 * MIN, 6),
         "fulfil": (fulfil, 5.0, 15 * MIN, 6), "farm": (farm, 2.0, 5 * MIN, 6), "lagged": (lagged, 2.0, 5 * MIN, 6)}       # case -> (function, base days, grid step, horizon bins)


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
