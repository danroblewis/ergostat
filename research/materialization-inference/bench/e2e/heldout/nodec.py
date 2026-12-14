#!/usr/bin/env python3
"""Held-out systems whose controllers leave no decision record (report §3.2): records -> opaque events + truth.

usage: python3 nodec.py OUTDIR --seed N [--no-decoy] [--off LOOP ...]

Every controller here acts on the world and writes nothing of its own: no family of decisions, no "decided" record.
What it decided shows only where it acted: a field of the object it holds (a damper's position in the zone's own
status), objects it makes that name the object they are for (purchase orders naming a stock-keeping unit), or members
it moves in and out of a group (agents joining and leaving a team). Each system has one controller *per object*,
running one program, with each object's own setpoint, and a decoy that a law can fit but that closes no loop (a reading
computed from the sensed level; a pipeline step that always follows another). Names are seeded opaque tokens
(``gen.py``'s ``Names``), so nothing can be read from a word.

The truth says, per loop, what a grade can check without a decision record: ``decides`` (where its decisions show: a
family and the field, or the family of objects it makes and removes), ``sensor`` (the family and field it reads; some
loops list a second family that measures the same level), ``valves`` (the families its acts are recorded in), the
sign (of the decision against the sensor), the lag (from a change in the sensor to the act), its period and its
setpoint (a field of each object: ``{"field": PATH}``; else none graded).

Written for round 14 by the agent that also changed the shapes it grades. That is a weaker hold-out than
``gen.py`` (written by an agent that had seen neither): the laws here were chosen *before* any shape was run on them
and are not changed after (the three were fixed: a velocity PI, an order-up-to with review, a ratio staffing with
hysteresis), and the decoys were chosen to break a law-only finder, not to suit one."""
import argparse
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen  # noqa: E402  (the held-out generator's names and its event-queue simulator)


class Zones(gen.Sim):
    """Thermal zones: each zone's damper moved by one PI program toward the zone's own target. The zone's status
    carries its temperature, its damper and its target, every few tens of seconds; nothing records a decision."""
    LABEL = "zones"

    def setup(self):
        p = self.rng("params")
        self.T = p.uniform(6.0, 7.5) * 3600
        self.n = p.randint(6, 9)
        self.S = p.choice([20, 30, 40])                 # the status period
        self.P = p.choice([60, 90, 120])                # the controller's pass over every zone
        self.kp, self.ki = p.uniform(4.0, 7.0), p.uniform(0.04, 0.08)
        self.gain, self.tau = p.uniform(0.020, 0.030), p.uniform(900, 1500)
        self.r_phys, self.r_dec, self.r_ctl = self.rng("phys"), self.rng("decoy"), self.rng("ctl")
        self.z = {}
        for _ in range(self.n):
            zid = self.oid("zone")
            tgt = float(p.choice([19, 20, 21, 22, 23]))
            self.z[zid] = {"temp": tgt - p.uniform(1, 3), "damper": 30.0, "target": tgt, "err": None,
                           "hum": p.uniform(35, 55), "loss": p.uniform(0.8, 1.2)}
        self.front = 0.0
        self.at(1.0, self.physics)
        for i, zid in enumerate(self.z):
            self.at(self.S * (i + 1) / (self.n + 1), self.status, zid)
        self.at(self.P * 0.4, self.control)
        self.at(p.uniform(0.2, 0.4) * self.T, self.retarget)
        self.at(p.uniform(0.6, 0.8) * self.T, self.retarget)
        self.at(p.uniform(600, 1800), self.weather)

    def ambient(self):
        return 8 + 6 * math.sin(2 * math.pi * (self.t / 86400.0 - 0.3)) + self.front

    def physics(self):
        dt = 10.0
        for z in self.z.values():
            z["temp"] += dt * ((self.ambient() - z["temp"]) * z["loss"] / self.tau + self.gain * z["damper"] / 100 * 4)
            z["temp"] += self.r_phys.gauss(0, 0.01)
            z["hum"] += self.r_dec.gauss(0, 0.15)      # (a decoy: a random walk nothing moves)
        self.at(dt, self.physics)

    def weather(self):
        self.front = self.r_phys.uniform(-5, 4)          # a disturbance: a front coming through
        self.at(self.r_phys.uniform(1200, 3600), self.weather)

    def retarget(self):
        for zid, z in self.z.items():                   # (the owner's schedule: each target moves, a handed setpoint)
            if self.r_ctl.random() < 0.6:
                z["target"] = float(min(25, max(17, z["target"] + self.r_ctl.choice([-2, -1, 1, 2]))))

    def status(self, zid):
        z = self.z[zid]
        fan = round(max(0.0, (z["temp"] - 18.0)) * 12)  # (a decoy: a reading computed from the temperature; acts on
        #                                                  nothing, so a law fits it and no loop closes through it)
        self.emit("bms", "zone status", {"zone": zid, "temp": round(z["temp"], 2), "damper": z["damper"],
                                         "target": z["target"], "fan": fan, "humidity": round(z["hum"], 1)})
        self.at(self.S, self.status, zid)

    def control(self):
        if self.on("zones"):
            for z in self.z.values():
                e = z["target"] - z["temp"]
                de = 0.0 if z["err"] is None else e - z["err"]
                z["err"] = e
                v = z["damper"] + self.kp * de + self.ki * e * self.P
                z["damper"] = float(min(100, max(0, round(v))))
        self.at(self.P, self.control)

    def truth(self):
        F, f = self.F, self.fld
        st = F("bms", "zone status")
        return dict(
            system="thermal zones: one PI program per zone moves its damper toward the zone's target",
            loops=[dict(name="zones", decides={"family": st, "path": f("damper"), "how": "field"},
                        sensor=[{"family": st, "path": f("temp")}], valves=[st], sign=-1,
                        lag_range=[0, self.P + self.S], period_s=self.P, setpoint={"field": f("target")},
                        law="pi", per_object=True,
                        notes="damper += %.2f*de + %.3f*e*%ds, e = target - temp, clamped 0..100, rounded"
                              % (self.kp, self.ki, self.P))],
            decoys=[{"family": st, "path": f("fan")}, {"family": st, "path": f("humidity")}],
            disturbances=["the weather (unrecorded)", "the targets moved twice"],
            materializations=[dict(name="zone", key=f("zone"), families={st: "reported"}, end_states=[], relations=[])])


class Depot(gen.Sim):
    """A depot's stock: each stock-keeping unit reviewed every R seconds; when what it has and has on order is at or
    under its reorder point, a purchase order is opened for the rest up to its level. The only trace of the decision
    is the order opened; it is received after a lead time and then closed (a pipeline step, always)."""
    LABEL = "depot"

    def setup(self):
        p = self.rng("params")
        self.T = p.uniform(7.0, 8.0) * 3600
        self.n = p.randint(8, 12)
        self.R = p.choice([300, 450, 600])              # the review period (the stock record's too)
        self.lead = p.uniform(1500, 2700)
        self.r_dem, self.r_ctl, self.r_dec = self.rng("dem"), self.rng("ctl"), self.rng("decoy")
        self.k = {}
        for _ in range(self.n):
            sid = self.oid("sku")
            rate = p.uniform(0.004, 0.012)              # picks a second
            lo = int(rate * self.lead * 3 * p.uniform(0.9, 1.4)) + 2
            self.k[sid] = {"on": lo + p.randint(5, 20), "order": 0, "min": lo, "max": lo + p.randint(15, 40),
                           "rate": rate, "price": p.uniform(5, 50)}
        for i, sid in enumerate(self.k):
            self.at(self.R * (i + 1) / (self.n + 1), self.review, sid)
            self.at(self.r_dem.expovariate(self.k[sid]["rate"] * 3), self.pick, sid)

    def lam(self, sid):
        return self.k[sid]["rate"] * (1 + 0.7 * math.sin(2 * math.pi * self.t / 86400.0 * 3))

    def pick(self, sid):
        k = self.k[sid]
        cap = k["rate"] * 3
        if self.r_dem.random() < self.lam(sid) / cap and k["on"] > 0:
            q = min(k["on"], self.r_dem.choice([1, 1, 1, 2, 2, 3]))
            k["on"] -= q
            self.emit("wms", "pick", {"pick": self.oid("pick"), "sku": sid, "qty": q})
        self.at(self.r_dem.expovariate(cap), self.pick, sid)

    def review(self, sid):
        k = self.k[sid]
        k["price"] *= math.exp(self.r_dec.gauss(0, 0.01))   # (a decoy: a supplier's price, a random walk)
        self.emit("wms", "stock level", {"sku": sid, "on_hand": k["on"], "on_order": k["order"], "min": k["min"],
                                         "price": round(k["price"], 2)})
        if self.on("depot") and k["on"] + k["order"] <= k["min"]:
            q = k["max"] - k["on"] - k["order"]
            po = self.oid("po")
            k["order"] += q
            self.later(self.r_ctl.uniform(5, 40), "erp", "order opened", {"po": po, "sku": sid, "qty": q})
            self.at(self.lead * self.r_ctl.uniform(0.8, 1.2), self.receive, sid, po, q)
        self.at(self.R, self.review, sid)

    def receive(self, sid, po, q):
        k = self.k[sid]
        k["order"] -= q
        k["on"] += q
        self.emit("erp", "order received", {"po": po, "sku": sid, "qty": q})
        self.later(self.r_ctl.uniform(60, 180), "erp", "order closed", {"po": po})   # (always: a pipeline, no loop)

    def truth(self):
        F, f = self.F, self.fld
        lv, op = F("wms", "stock level"), F("erp", "order opened")
        return dict(
            system="a depot: each stock-keeping unit reordered up to its level when at or under its reorder point",
            loops=[dict(name="depot", decides={"family": op, "path": None, "how": "made"},
                        sensor=[{"family": lv, "path": f("on_hand")}, {"family": lv, "path": f("on_order")}],
                        valves=[op, F("erp", "order received")], sign=-1, lag_range=[0, self.R + 60],
                        period_s=self.R, setpoint={"field": f("min")}, law="order-up-to", per_object=True,
                        notes="at each review: if on_hand + on_order <= min, order max - on_hand - on_order")],
            decoys=[{"family": lv, "path": f("price")}, {"family": F("erp", "order closed"), "path": None}],
            disturbances=[F("wms", "pick")],
            materializations=[
                dict(name="sku", key=f("sku"), families={lv: "reviewed"}, end_states=[], relations=[]),
                dict(name="po", key=f("po"), families={op: "open", F("erp", "order received"): "received",
                                                       F("erp", "order closed"): "closed"},
                     end_states=["closed"], relations=[{"field": f("sku"), "family": op, "to": "sku"}])])


class Crews(gen.Sim):
    """Crews: each team's waiting work read every few minutes; one dispatcher program brings an agent into a team
    whose waiting needs more than it has (by a ratio of work an agent takes), and lets one go when it has two more than
    it needs. Agents travel before they are ready. Nothing records the dispatcher's decision: an agent's own records
    name the team it joins and leaves."""
    LABEL = "crews"

    def setup(self):
        p = self.rng("params")
        self.T = p.uniform(7.0, 8.0) * 3600
        self.n = p.randint(4, 6)
        self.Pt = p.choice([60, 90, 120])               # the team record's period
        self.P = p.choice([180, 240, 300])              # the dispatcher's pass
        self.per = p.choice([3, 4, 5])                  # waiting items an agent takes
        self.travel = p.uniform(240, 480)
        self.svc = p.uniform(150, 260)
        self.r_arr, self.r_ctl, self.r_svc, self.r_dec = (self.rng(s) for s in ("arr", "ctl", "svc", "decoy"))
        self.tm = {}
        for i in range(self.n):
            tid = self.oid("team")
            self.tm[tid] = {"wait": [], "agents": {}, "rate": p.uniform(0.006, 0.016), "phase": p.uniform(0, 6.28),
                            "mood": 50.0}
        for i, tid in enumerate(self.tm):
            for _ in range(2):
                self.join(tid, ready_now=True)
            self.at(self.Pt * (i + 1) / (self.n + 1), self.report, tid)
            self.at(self.r_arr.expovariate(self.tm[tid]["rate"] * 2.5), self.arrive, tid)
        self.at(self.P * 0.5, self.dispatch)

    def lam(self, tid):
        x = self.tm[tid]
        return x["rate"] * (1 + 0.9 * math.sin(2 * math.pi * self.t / 14400.0 + x["phase"]))

    def arrive(self, tid):
        x = self.tm[tid]
        if self.r_arr.random() < self.lam(tid) / (x["rate"] * 2.5):
            it = self.oid("item")
            x["wait"].append(it)
            self.emit("work", "item queued", {"item": it, "team": tid})
            self.serve(tid)
        self.at(self.r_arr.expovariate(x["rate"] * 2.5), self.arrive, tid)

    def serve(self, tid):
        x = self.tm[tid]
        for a, s in x["agents"].items():
            if s == "idle" and x["wait"]:
                it = x["wait"].pop(0)
                x["agents"][a] = "busy"
                self.at(self.r_svc.expovariate(1 / self.svc), self.done, tid, a, it)

    def done(self, tid, a, it):
        x = self.tm[tid]
        self.emit("work", "item done", {"item": it, "team": tid, "agent": a})
        if x["agents"].get(a) == "busy":
            x["agents"][a] = "idle"
        elif x["agents"].get(a) == "leaving":
            del x["agents"][a]
            self.emit("roster", "agent left", {"agent": a, "team": tid})
        self.serve(tid)

    def join(self, tid, ready_now=False):
        a = self.oid("agent")
        self.tm[tid]["agents"][a] = "travel"
        self.emit("roster", "agent joined", {"agent": a, "team": tid})
        self.at(1.0 if ready_now else self.travel * self.r_ctl.uniform(0.8, 1.2), self.ready, tid, a)

    def ready(self, tid, a):
        x = self.tm[tid]
        if x["agents"].get(a) != "travel":
            return
        x["agents"][a] = "idle"
        self.emit("roster", "agent ready", {"agent": a, "team": tid})
        self.serve(tid)

    def report(self, tid):
        x = self.tm[tid]
        x["mood"] = min(100.0, max(0.0, x["mood"] + self.r_dec.gauss(0, 2)))   # (a decoy: a survey score's walk)
        self.emit("work", "team load", {"team": tid, "waiting": len(x["wait"]), "survey": round(x["mood"], 1)})
        self.at(self.Pt, self.report, tid)

    def dispatch(self):
        if self.on("crews"):
            for tid, x in self.tm.items():
                want = min(8, max(1, math.ceil(len(x["wait"]) / self.per)))
                have = [a for a, s in x["agents"].items() if s != "leaving"]
                if len(have) < want:
                    self.join(tid)
                elif len(have) > want + 1:
                    idle = [a for a in have if x["agents"][a] == "idle"]
                    if idle:
                        del x["agents"][idle[0]]
                        self.emit("roster", "agent left", {"agent": idle[0], "team": tid})
                    else:
                        x["agents"][have[0]] = "leaving"
        self.at(self.P, self.dispatch)

    def truth(self):
        F, f = self.F, self.fld
        ld = F("work", "team load")
        return dict(
            system="crews: a dispatcher staffs each team by its waiting work",
            loops=[dict(name="crews", decides={"family": F("roster", "agent joined"), "path": None, "how": "count"},
                        sensor=[{"family": ld, "path": f("waiting")}, {"family": F("work", "item queued"),
                                                                       "path": None}],
                        valves=[F("roster", "agent joined"), F("roster", "agent left")], sign=1,
                        lag_range=[0, self.P + self.Pt], period_s=self.P, setpoint=None, law="ratio-hysteresis",
                        per_object=True,
                        notes="want = min(8, max(1, ceil(waiting/%d))); join one when fewer, release one when "
                              "two more" % self.per)],
            decoys=[{"family": ld, "path": f("survey")}],
            disturbances=[F("work", "item queued")],
            materializations=[
                dict(name="team", key=f("team"), families={ld: "reported"}, end_states=[], relations=[]),
                dict(name="agent", key=f("agent"), families={F("roster", "agent joined"): "travel",
                                                             F("roster", "agent ready"): "ready",
                                                             F("roster", "agent left"): "left"},
                     end_states=["left"], relations=[{"field": f("team"), "family": F("roster", "agent joined"),
                                                      "to": "team"}]),
                dict(name="item", key=f("item"), families={F("work", "item queued"): "waiting",
                                                           F("work", "item done"): "done"},
                     end_states=["done"], relations=[{"field": f("team"), "family": F("work", "item queued"),
                                                      "to": "team"}])])


SYSTEMS = [Zones, Depot, Crews]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--no-decoy", action="store_true")
    ap.add_argument("--off", nargs="*", default=[])
    a = ap.parse_args()
    a.off = set(a.off)
    for i, S in enumerate(SYSTEMS):                     # (a fixed order: held-nodec1 is the zones at every seed)
        sim = S(a.seed, a)
        sim.run()
        tr = sim.truth()
        tr["glossary"] = dict(sim.N.gloss)
        d = os.path.join(a.outdir, "s%d" % (i + 1))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "events.jsonl"), "w") as fh:
            for r in sim.records():
                fh.write(gen.json.dumps(r, separators=(",", ":")) + "\n")
        with open(os.path.join(d, "truth.json"), "w") as fh:
            gen.json.dump(tr, fh, indent=1)


if __name__ == "__main__":
    main()
