#!/usr/bin/env python3
"""Test generator: three small simulated systems -> opaque event records + ground truth.

usage: python3 gen.py OUTDIR --seed N [--no-decoy] [--off LOOPNAME ...]
  --no-decoy / --off are for self-checks only (drop decoy records / disable a controller).
"""
import argparse
import hashlib
import heapq
import json
import math
import os
import random

T0 = 1767225600.0
CONS = "bcdfghjklmnpqrstvwxz"


def _digitize(s, h):
    if not any(c.isdigit() for c in s):
        s = s[:-1] + str(int(h[-1], 16) % 10)
    return s


class Names:
    """Seeded opaque token factory with a glossary token -> real meaning."""

    def __init__(self, seed, sysid):
        self.seed, self.sysid = seed, sysid
        self.tok, self.used, self.gloss = {}, set(), {}

    def _h(self, s):
        return hashlib.sha256(f"{self.seed}|{self.sysid}|{s}".encode()).hexdigest()

    def _make(self, key, meaning, short):
        if key in self.tok:
            return self.tok[key]
        salt = 0
        while True:
            h = self._h(f"{key}#{salt}")
            if short:
                tail = h[3:3 + 1 + int(h[0], 16) % 3]
            else:
                tail = h[3:7]
            t = _digitize(CONS[int(h[1:3], 16) % len(CONS)] + tail, h)
            if t not in self.used:
                break
            salt += 1
        self.used.add(t)
        self.tok[key] = t
        self.gloss[t] = meaning
        return t

    def name(self, key, meaning):
        return self._make(key, meaning, True)

    def value(self, key, meaning):
        return self._make(key, meaning, False)


class Sim:
    LABEL = "base"

    def __init__(self, seed, opts):
        self.seed, self.opts = seed, opts
        self.N = Names(seed, self.LABEL)
        self.q, self.seq, self.t = [], 0, 0.0
        self.out, self.idn = [], 0
        self.setup()

    # ---- infrastructure
    def rng(self, s):
        return random.Random(f"{self.seed}|{self.LABEL}|{s}")

    def at(self, dt, fn, *a):
        self.seq += 1
        heapq.heappush(self.q, (self.t + max(0.0, dt), self.seq, fn, a))

    def run(self):
        while self.q and self.q[0][0] <= self.T:
            t, _, fn, a = heapq.heappop(self.q)
            self.t = t
            fn(*a)

    def on(self, loop):
        return loop not in self.opts.off

    def F(self, src, ev):
        return self.N.name("s:" + src, "source: " + src) + "/" + self.N.name("e:" + ev, "event: " + ev)

    def fld(self, k):
        return "data." + self.N.name("f:" + k, "field: " + k)

    def E(self, v):
        return self.N.value("v:" + v, "value: " + v)

    def oid(self, kind):
        self.idn += 1
        h = hashlib.sha256(f"{self.seed}|{self.LABEL}|{kind}|{self.idn}".encode()).hexdigest()
        return _digitize(CONS[int(h[:2], 16) % len(CONS)] + h[2:8], h)

    def emit(self, src, ev, data, decoy=False):
        d = {}
        for k, v in data.items():
            if isinstance(v, float):
                v = round(v, 4)
            d[self.N.name("f:" + k, "field: " + k)] = v
        fam = self.F(src, ev)  # names are registered even when the record is dropped (self-check mode)
        if decoy and self.opts.no_decoy:
            return
        self.seq += 1
        self.out.append((self.t, self.seq, fam, d))

    def later(self, dt, src, ev, data, then=None):
        def go():
            self.emit(src, ev, data)
            if then:
                then()
        self.at(dt, go)

    def records(self):
        for t, _, fam, d in sorted(self.out, key=lambda r: (r[0], r[1])):
            s, e = fam.split("/")
            yield {"at": round(T0 + t, 3), "source": s, "event": e, "data": d}


# =====================================================================================
# System 1: a compute cluster running submitted jobs on autoscaled workers
# =====================================================================================
class Cluster(Sim):
    LABEL = "cluster"

    def setup(self):
        p = self.rng("params")
        self.T = p.uniform(5.5, 7.0) * 3600
        self.base = p.uniform(0.036, 0.044)
        self.peak, self.wid = p.uniform(0.4, 0.6) * self.T, 0.18 * self.T
        self.lmax = self.base * 3.3
        self.sp = p.choice([6, 8, 10])
        self.k = p.choice([0.2, 0.25, 0.3])
        self.P1 = p.choice([45, 60, 75])
        self.boot = p.uniform(200, 300)
        self.hi = p.choice([18, 20, 22])
        self.lo = self.hi - 8
        self.P2 = p.choice([20, 30])
        self.outage_t = p.uniform(0.3, 0.8) * self.T
        self.r_arr, self.r_svc, self.r_crash = self.rng("arr"), self.rng("svc"), self.rng("crash")
        self.r_ctl, self.r_dec, self.r_pat = self.rng("ctl"), self.rng("decoy"), self.rng("pat")
        self.classes = ["batch", "interactive", "etl"]
        self.pool = self.oid("pool")
        self.queue, self.jobs, self.W = [], {}, {}
        self.gate_open = True
        for _ in range(3):
            w = self.oid("worker")
            self.W[w] = {"st": "prov", "job": None}
            self.ready(w)
        self.at(self.r_arr.expovariate(self.lmax), self.arrive)
        self.at(self.P1 * 0.5, self.autoscale)
        self.at(self.P2 * 0.3, self.gate)
        self.at(20.0, self.decoy)
        self.at(self.outage_t, self.outage)

    def lam(self, t):
        return self.base * (1 + 2.2 * math.exp(-((t - self.peak) / self.wid) ** 2))

    # -- exogenous arrivals
    def arrive(self):
        if self.r_arr.random() < self.lam(self.t) / self.lmax:
            j = self.oid("job")
            size = self.r_arr.lognormvariate(0, 0.5)
            self.emit("scheduler", "job submitted",
                      {"job": j, "size": size, "class": self.E(self.r_arr.choice(self.classes))})
            if not self.gate_open:
                self.later(0.05, "admission", "job rejected", {"job": j})
            else:
                self.jobs[j] = {"st": "queued", "size": size}
                self.queue.append(j)
                self.at(self.r_pat.expovariate(1 / 500.0) + 60, self.timeout, j)
                self.dispatch()
        self.at(self.r_arr.expovariate(self.lmax), self.arrive)

    def timeout(self, j):
        if self.jobs[j]["st"] == "queued":
            self.jobs[j]["st"] = "cancelled"
            self.queue.remove(j)
            self.emit("scheduler", "job cancelled", {"job": j})

    def dispatch(self):
        idle = [w for w, s in self.W.items() if s["st"] == "idle"]
        while idle and self.queue:
            j, w = self.queue.pop(0), idle.pop(0)
            self.jobs[j]["st"] = "running"
            self.W[w].update(st="busy", job=j)
            self.emit("executor", "job started", {"job": j, "worker": w})
            d = 48 * self.jobs[j]["size"] * self.r_svc.uniform(0.8, 1.2)
            self.at(d, self.finish, j, w, d)

    def finish(self, j, w, d):
        if self.jobs[j]["st"] != "running" or self.W.get(w, {}).get("job") != j:
            return
        if self.r_svc.random() < 0.94:
            self.jobs[j]["st"] = "completed"
            self.emit("executor", "job completed", {"job": j, "worker": w, "dur": d})
        else:
            self.jobs[j]["st"] = "failed"
            self.emit("executor", "job failed", {"job": j, "worker": w, "code": self.E("exit-error")})
        if self.W[w]["st"] == "draining":
            del self.W[w]
            self.emit("pool", "worker removed", {"worker": w})
        else:
            self.W[w].update(st="idle", job=None)
        self.dispatch()

    # -- worker lifecycle
    def provision(self):
        w = self.oid("worker")
        self.W[w] = {"st": "prov", "job": None}
        self.emit("pool", "worker requested", {"worker": w, "pool": self.pool})
        self.at(self.boot * self.r_ctl.uniform(0.8, 1.2), self.ready, w)

    def ready(self, w):
        if w not in self.W:
            return
        self.W[w]["st"] = "idle"
        self.emit("pool", "worker ready", {"worker": w, "cores": 4})
        self.at(self.r_crash.expovariate(1 / (5 * 3600.0)), self.crash, w)
        self.dispatch()

    def crash(self, w):
        s = self.W.get(w)
        if not s or s["st"] == "prov":
            return
        if s["job"] is not None:
            j = s["job"]
            self.jobs[j]["st"] = "failed"
            self.emit("executor", "job failed", {"job": j, "worker": w, "code": self.E("host-lost")})
        del self.W[w]
        self.t += 0.001
        self.emit("pool", "worker crashed", {"worker": w})

    def outage(self):
        self.emit("infra", "zone fault", {"zone": self.E("zone-b")})
        for w, s in list(self.W.items()):
            if s["st"] in ("idle", "busy") and self.r_crash.random() < 0.55:
                self.at(self.r_crash.uniform(1, 25), self.crash, w)

    def drain_one(self):
        cand = [w for w, s in self.W.items() if s["st"] == "idle"]
        if cand:
            w = cand[-1]
            self.W[w]["st"] = "draining"
            self.emit("pool", "worker draining", {"worker": w})
            del self.W[w]
            self.later(self.r_ctl.uniform(1, 3), "pool", "worker removed", {"worker": w})
            return
        cand = [w for w, s in self.W.items() if s["st"] == "busy"]
        if cand:
            w = cand[-1]
            self.W[w]["st"] = "draining"
            self.emit("pool", "worker draining", {"worker": w})

    # -- loop A1: autoscaler (proportional on queued-job count, decision record hides sensed value)
    def autoscale(self):
        if self.on("autoscaler"):
            ql = len(self.queue)
            nw = sum(1 for s in self.W.values() if s["st"] in ("prov", "idle", "busy"))
            d = max(-2, min(3, round(self.k * (ql - self.sp))))
            d = max(2 - nw, min(30 - nw, d))
            self.emit("autoscaler", "scale decision", {"pool": self.pool, "delta": d})
            for _ in range(max(d, 0)):
                self.at(self.r_ctl.uniform(2, 8), self.provision)
            for _ in range(max(-d, 0)):
                self.at(self.r_ctl.uniform(1, 4), self.drain_one)
        self.at(self.P1, self.autoscale)

    # -- loop A2: admission gate (threshold with hysteresis)
    def gate(self):
        if self.on("admission"):
            ql = len(self.queue)
            want = self.gate_open
            if self.gate_open and ql >= self.hi:
                want = False
            elif not self.gate_open and ql <= self.lo:
                want = True
            self.emit("admission", "gate decision",
                      {"waiting": ql, "limit": self.hi, "gate_state": self.E("open" if want else "closed")})
            self.at(self.r_ctl.uniform(1, 3), setattr, self, "gate_open", want)
        self.at(self.P2, self.gate)

    # -- decoy: host temperature, tracks busy workers, read by nobody
    def decoy(self):
        busy = sum(1 for s in self.W.values() if s["st"] in ("busy", "draining"))
        self.emit("thermal", "temp reading",
                  {"probe": self.E("rack-1"), "celsius": 38 + 1.8 * busy + self.r_dec.gauss(0, 1.2)}, decoy=True)
        self.at(60.0, self.decoy)

    def truth(self):
        F, f = self.F, self.fld
        q = "count of job objects (materialization 'job', key %s) currently in state 'queued'" % f("job")
        loops = [
            dict(name="autoscaler", controller=F("autoscaler", "scale decision"), sensor=q,
                 sensor_logged=False, setpoint=self.sp, setpoint_from=None,
                 valves=[F("pool", "worker requested"), F("pool", "worker ready"),
                         F("pool", "worker draining"), F("pool", "worker removed")],
                 sign=1, period_s=self.P1, lag_s=round(self.P1 / 2 + 5 + self.boot),
                 law="proportional", slip=0.0, output_field=f("delta"),
                 sensor_spec={"materialization": "job", "state": "queued"},
                 notes="delta workers = clamp(round(%.2f*(queued-%d)),-2,3); provisioning takes ~%ds"
                       % (self.k, self.sp, self.boot)),
            dict(name="admission", controller=F("admission", "gate decision"), sensor=q,
                 sensor_logged=True, setpoint=self.hi, setpoint_from=None,
                 valves=[F("admission", "job rejected")], sign=1, period_s=self.P2,
                 lag_s=round(self.P2 / 2 + 2), law="threshold", slip=0.0, output_field=f("gate_state"),
                 sensor_spec={"materialization": "job", "state": "queued"},
                 notes="closes at queued>=%d, reopens at queued<=%d (hysteresis); while closed new jobs are rejected"
                       % (self.hi, self.lo)),
        ]
        return dict(
            system="compute cluster: jobs queued onto autoscaled workers",
            loops=loops,
            decoys=[F("thermal", "temp reading")],
            disturbances=[F("scheduler", "job submitted"), F("pool", "worker crashed"), F("infra", "zone fault")],
            materializations=[
                dict(name="job", key=f("job"),
                     families={F("scheduler", "job submitted"): "queued", F("admission", "job rejected"): "rejected",
                               F("executor", "job started"): "running", F("executor", "job completed"): "completed",
                               F("executor", "job failed"): "failed", F("scheduler", "job cancelled"): "cancelled"},
                     end_states=["completed", "failed", "cancelled", "rejected"],
                     relations=[{"field": f("worker"), "family": F("executor", "job started"), "to": "worker"}]),
                dict(name="worker", key=f("worker"),
                     families={F("pool", "worker requested"): "provisioning", F("pool", "worker ready"): "idle",
                               F("executor", "job started"): "busy", F("executor", "job completed"): "idle",
                               F("executor", "job failed"): "idle", F("pool", "worker draining"): "draining",
                               F("pool", "worker removed"): "removed", F("pool", "worker crashed"): "crashed"},
                     end_states=["removed", "crashed"],
                     relations=[{"field": f("pool"), "family": F("pool", "worker requested"), "to": "pool"}]),
            ])


# =====================================================================================
# System 2: a reservoir with a release gate (cascade level->flow) and chlorine dosing
# =====================================================================================
class Reservoir(Sim):
    LABEL = "reservoir"

    def setup(self):
        p = self.rng("params")
        self.T = p.uniform(6.0, 7.5) * 3600
        self.A, self.Cmax, self.Lref = 20000.0, 12.0, 12.0
        self.Lsp = p.choice([11.5, 12.0, 12.5])
        self.L = self.Lsp + p.gauss(0, 0.3)
        self.qbase = p.uniform(2.6, 3.4)
        self.phase = p.uniform(0, 2 * math.pi)
        self.Qnom, self.Kp = 3.0, p.choice([5.0, 6.0, 8.0])
        self.Po, self.Pi = p.choice([240, 300]), p.choice([20, 30])
        self.Ki = p.choice([0.001, 0.0012, 0.0015])
        self.csp, self.db, self.Kd, self.Pc = p.choice([1.0, 1.2, 1.4]), 0.1, 300.0, p.choice([90, 120])
        self.kdec = 1 / (8 * 3600.0)
        self.gate_pos = self.gate_cmd = 0.25
        self.C = self.csp + 0.05
        self.M = self.C * self.A * self.L / 1000.0
        self.storm = 0.0
        self.inner_sp = self.Qnom
        self.Q = 0.0
        self.r_meas, self.r_storm, self.r_ctl, self.r_dec = (self.rng(s) for s in ("meas", "storm", "ctl", "decoy"))
        self.gate_id, self.u_lvl, self.u_flow, self.u_cl, self.u_vib = (self.oid(k) for k in
                                                                     ("gate", "ulvl", "uflow", "ucl", "uvib"))
        self.last_L = self.L
        self.last_Q = self.Cmax * self.gate_pos
        self.last_C = self.C
        self.at(0.0, self.physics)
        self.at(self.r_storm.expovariate(1 / 6000.0), self.storm_start)
        self.at(5.0, self.r_level)
        self.at(2.0, self.r_flow)
        self.at(7.0, self.r_cl)
        self.at(11.0, self.decoy)
        self.at(self.Po * 0.4, self.outer)
        self.at(self.Pi * 0.5, self.inner)
        self.at(self.Pc * 0.5, self.chlor)

    def qin(self):
        return self.qbase * (1 + 0.25 * math.sin(2 * math.pi * self.t / 86400 + self.phase)) + self.storm

    def physics(self):
        dt = 5.0
        self.Q = self.Cmax * self.gate_pos * math.sqrt(max(self.L, 0) / self.Lref)
        spill = max(0.0, self.L - 16.0) * 20
        self.L += (self.qin() - self.Q - spill) / self.A * dt
        self.M += (-self.kdec * self.M - (self.Q + spill) * self.C / 1000.0) * dt
        self.M = max(self.M, 0.0)
        self.C = self.M * 1000.0 / (self.A * self.L)
        self.at(dt, self.physics)

    def storm_start(self):
        inten, dur = self.r_storm.uniform(2, 7), self.r_storm.uniform(1200, 4200)
        self.storm += inten
        self.emit("weather", "storm onset", {"cell": self.E("cell-n"), "intensity": inten})
        self.at(dur, self.storm_end, inten)
        self.at(dur + self.r_storm.expovariate(1 / 6000.0), self.storm_start)

    def storm_end(self, inten):
        self.storm = max(0.0, self.storm - inten)
        self.emit("weather", "storm cleared", {"cell": self.E("cell-n"), "intensity": inten})

    # gauges
    def r_level(self):
        self.last_L = self.L + self.r_meas.gauss(0, 0.01)
        self.emit("level gauge", "level reading", {"unit": self.u_lvl, "metres": self.last_L})
        self.at(60.0, self.r_level)

    def r_flow(self):
        self.last_Q = self.Q + self.r_meas.gauss(0, 0.05)
        self.emit("flow meter", "flow reading", {"unit": self.u_flow, "m3s": self.last_Q})
        self.at(15.0, self.r_flow)

    def r_cl(self):
        self.last_C = self.C + self.r_meas.gauss(0, 0.01)
        self.emit("analyser", "chlorine reading", {"unit": self.u_cl, "mgl": self.last_C})
        self.at(60.0, self.r_cl)

    def decoy(self):
        v = 0.6 + 0.18 * self.Q + 0.05 * self.storm + self.r_dec.gauss(0, 0.08)
        self.emit("vibration", "vibration reading", {"unit": self.u_vib, "mms": v}, decoy=True)
        self.at(60.0, self.decoy)

    # loop B1 (outer, proportional): level -> flow setpoint for inner loop
    def outer(self):
        if self.on("level"):
            sp = max(0.3, min(11.0, self.Qnom + self.Kp * (self.last_L - self.Lsp)))
            self.emit("level ctl", "level decision", {"lvl_seen": self.last_L, "lvl_target": self.Lsp, "flow_sp": sp})
            self.at(self.r_ctl.uniform(1, 2), setattr, self, "inner_sp", sp)
        self.at(self.Po, self.outer)

    # loop B2 (inner, integral): flow -> gate position
    def inner(self):
        if self.on("flow"):
            e = self.inner_sp - self.last_Q
            new = max(0.0, min(1.0, self.gate_cmd + self.Ki * e * self.Pi))
            self.emit("flow ctl", "flow decision", {"flow_sp_in": self.inner_sp, "flow_seen": self.last_Q, "gate_cmd": new})
            if abs(new - self.gate_cmd) > 0.0005:
                self.gate_cmd = new
                self.at(self.r_ctl.uniform(4, 9), self.move_gate, new)
        self.at(self.Pi, self.inner)

    def move_gate(self, pos):
        self.gate_pos = pos
        self.emit("gate actuator", "gate moved", {"gate": self.gate_id, "position": pos})

    # loop B3 (deadband proportional): chlorine -> dose
    def chlor(self):
        if self.on("chlorine"):
            err = self.csp - self.last_C
            kg = self.Kd * err if err > self.db else 0.0
            self.emit("dosing ctl", "dose decision", {"cl_seen": self.last_C, "cl_target": self.csp, "dose_kg": kg})
            if kg > 0:
                self.at(self.r_ctl.uniform(20, 40), self.dose, kg)
        self.at(self.Pc, self.chlor)

    def dose(self, kg):
        self.M += kg
        self.C = self.M * 1000.0 / (self.A * self.L)
        self.emit("dosing pump", "dose injected", {"pump": self.gate_id, "kg": kg})

    def truth(self):
        F, f = self.F, self.fld
        outer_f = F("level ctl", "level decision")
        loops = [
            dict(name="level", controller=outer_f,
                 sensor="reservoir level: reading family %s field %s" % (F("level gauge", "level reading"), f("metres")),
                 sensor_logged=True, setpoint=self.Lsp, setpoint_from=None,
                 valves=[F("gate actuator", "gate moved")], sign=1, period_s=self.Po,
                 lag_s=round(self.Po / 2 + 30 + 2.5 * self.Pi + 10), law="proportional", slip=0.0,
                 output_field=f("flow_sp"),
                 sensor_spec={"family": F("level gauge", "level reading"), "field": f("metres")},
                 notes="outer loop of a cascade: output is a release-flow setpoint = %.1f + %.1f*(level-%.1f); acts on the "
                       "gate only through the inner flow loop" % (self.Qnom, self.Kp, self.Lsp)),
            dict(name="flow", controller=F("flow ctl", "flow decision"),
                 sensor="release flow: reading family %s field %s" % (F("flow meter", "flow reading"), f("m3s")),
                 sensor_logged=True, setpoint=None, setpoint_from=outer_f,
                 valves=[F("gate actuator", "gate moved")], sign=-1, period_s=self.Pi,
                 lag_s=round(self.Pi / 2 + 7.5 + 6.5), law="integral", slip=0.0, output_field=f("gate_cmd"),
                 sensor_spec={"family": F("flow meter", "flow reading"), "field": f("m3s")},
                 notes="gate += %.4f*(flow_sp - flow)*%ds, clamped [0,1]; inner loop of the cascade" % (self.Ki, self.Pi)),
            dict(name="chlorine", controller=F("dosing ctl", "dose decision"),
                 sensor="chlorine concentration: reading family %s field %s" % (F("analyser", "chlorine reading"), f("mgl")),
                 sensor_logged=True, setpoint=self.csp, setpoint_from=None,
                 valves=[F("dosing pump", "dose injected")], sign=-1, period_s=self.Pc,
                 lag_s=round(self.Pc / 2 + 30 + 30), law="deadband", slip=0.0, output_field=f("dose_kg"),
                 sensor_spec={"family": F("analyser", "chlorine reading"), "field": f("mgl")},
                 notes="dose_kg = %.0f*(sp-cl) when sp-cl > %.2f, else 0 (one-sided deadband)" % (self.Kd, self.db)),
        ]
        return dict(system="reservoir: level/flow cascade on a release gate, chlorine dosing",
                    loops=loops, decoys=[F("vibration", "vibration reading")],
                    disturbances=[F("weather", "storm onset"), F("weather", "storm cleared")],
                    materializations=[])


# =====================================================================================
# System 3: a support desk; tickets handled by agents, staffed by a human supervisor
# =====================================================================================
class Desk(Sim):
    LABEL = "desk"

    def setup(self):
        p = self.rng("params")
        self.T = p.uniform(7.0, 8.0) * 3600
        self.base = p.uniform(0.036, 0.044)
        self.h1, self.h2 = p.uniform(0.22, 0.35) * self.T, p.uniform(0.62, 0.78) * self.T
        self.lmax = self.base * 2.0
        self.sp = p.choice([10, 12, 15])
        self.Ps = p.choice([540, 600, 720])
        self.travel = p.uniform(480, 720)
        self.Pb, self.bthr = p.choice([150, 180]), p.choice([3, 4])
        self.slip = 0.3
        self.r_arr, self.r_svc, self.r_sup, self.r_brk, self.r_sick, self.r_dec, self.r_pat = (
            self.rng(s) for s in ("arr", "svc", "sup", "brk", "sick", "decoy", "pat"))
        self.staff = [self.oid("agent") for _ in range(90)]
        self.A = {}  # agent -> dict(st, tkt, since)
        self.queue, self.tk = [], {}
        for _ in range(p.choice([6, 7, 8])):
            self.clock_in(self.staff.pop(0))
        self.at(self.r_arr.expovariate(self.lmax), self.arrive)
        self.at(self.Ps * 0.5, self.supervise)
        self.at(self.Pb * 0.5, self.breaks)
        self.at(300.0, self.decoy)

    def lam(self, t):
        T = self.T
        return self.base * (0.5 + math.exp(-((t - self.h1) / (0.12 * T)) ** 2)
                            + 0.8 * math.exp(-((t - self.h2) / (0.12 * T)) ** 2))

    def arrive(self):
        if self.r_arr.random() < self.lam(self.t) / self.lmax:
            k = self.oid("ticket")
            self.tk[k] = {"st": "open"}
            self.queue.append(k)
            self.emit("intake", "ticket opened", {"ticket": k, "channel": self.E(self.r_arr.choice(["mail", "chat", "phone"])),
                                                  "prio": self.r_arr.choice([1, 2, 2, 3, 3, 3])})
            self.at(self.r_pat.expovariate(1 / 1200.0) + 120, self.abandon, k)
            self.dispatch()
        self.at(self.r_arr.expovariate(self.lmax), self.arrive)

    def abandon(self, k):
        if self.tk[k]["st"] == "open":
            self.tk[k]["st"] = "abandoned"
            self.queue.remove(k)
            self.emit("intake", "ticket abandoned", {"ticket": k})

    def idle_agents(self):
        return sorted((a for a, s in self.A.items() if s["st"] == "avail"), key=lambda a: self.A[a]["since"])

    def dispatch(self):
        idle = self.idle_agents()
        while idle and self.queue:
            k, a = self.queue.pop(0), idle.pop(0)
            self.tk[k]["st"] = "assigned"
            self.A[a].update(st="busy", tkt=k)
            self.emit("router", "ticket assigned", {"ticket": k, "agent": a})
            d = self.r_svc.lognormvariate(math.log(280) - 0.18, 0.6)
            self.at(d, self.handled, k, a, d)

    def handled(self, k, a, d):
        if self.tk[k]["st"] != "assigned" or self.A.get(a, {}).get("tkt") != k:
            return
        if self.r_svc.random() < 0.87:
            self.tk[k]["st"] = "resolved"
            self.emit("desk", "ticket resolved", {"ticket": k, "agent": a, "secs": d})
        else:
            self.tk[k]["st"] = "escalated"
            self.emit("desk", "ticket escalated", {"ticket": k, "agent": a})
        if self.A[a]["st"] == "leaving":
            self.clock_out(a)
        else:
            self.A[a].update(st="avail", tkt=None, since=self.t)
        self.dispatch()

    # agent lifecycle
    def clock_in(self, a):
        self.A[a] = {"st": "avail", "tkt": None, "since": self.t}
        self.emit("timeclock", "agent clocked in", {"agent": a})
        self.at(self.r_sick.expovariate(1 / (16 * 3600.0)), self.sick, a)
        self.dispatch()

    def clock_out(self, a):
        del self.A[a]
        self.emit("timeclock", "agent clocked out", {"agent": a})

    def call_in(self):
        if not self.staff:
            return
        a = self.staff.pop(0)
        self.emit("roster", "agent called", {"agent": a})
        self.at(self.travel * self.r_sup.uniform(0.6, 1.4), self.clock_in, a)

    def send_home(self):
        idle = self.idle_agents()
        busy = [a for a, s in self.A.items() if s["st"] == "busy"]
        if idle:
            a = idle[-1]
            self.A[a]["st"] = "leaving"
            self.emit("roster", "agent sent home", {"agent": a})
            self.at(self.r_sup.uniform(30, 120), self.clock_out, a)
        elif busy:
            a = busy[-1]
            self.A[a]["st"] = "leaving"
            self.emit("roster", "agent sent home", {"agent": a})

    def sick(self, a):
        s = self.A.get(a)
        if not s or s["st"] in ("leaving",):
            return
        k = s["tkt"]
        del self.A[a]
        self.emit("timeclock", "agent left early", {"agent": a, "reason": self.E("unwell")})
        if k is not None and s["st"] == "busy":
            self.tk[k]["st"] = "open"
            self.queue.insert(0, k)
            self.emit("router", "ticket requeued", {"ticket": k})
            self.dispatch()

    # loop C1: supervisor (person with slips, jittered period)
    def supervise(self):
        if self.on("supervisor"):
            r = self.r_sup
            backlog = len(self.queue)
            idle = len(self.idle_agents())
            onshift = len(self.A)
            act, n = "none", 0
            if backlog > self.sp:
                act, n = "call", min(3, 1 + (backlog - self.sp) // 6)
            elif backlog <= self.sp // 4 and idle >= 2 and onshift > 4:
                act, n = "release", 1
            if r.random() < self.slip:
                if r.random() < 0.5:
                    act, n = "none", 0
                else:
                    act, n = r.choice([("call", 1), ("call", 2), ("release", 1)])
            self.emit("supervisor", "shift note", {"backlog_seen": backlog, "action": self.E(act), "count": n})
            for _ in range(n):
                self.at(r.uniform(5, 40), self.call_in if act == "call" else self.send_home)
            self.at(self.Ps * r.uniform(0.7, 1.3), self.supervise)
        else:
            self.at(self.Ps, self.supervise)

    # loop C2: break manager (threshold on idle agents)
    def breaks(self):
        if self.on("breaks"):
            idle = self.idle_agents()
            act = "none"
            if len(idle) >= self.bthr:
                act = "break"
                a = idle[0]
                self.at(self.r_brk.uniform(2, 10), self.start_break, a)
            elif not idle and len(self.queue) >= 3 and any(s["st"] == "break" for s in self.A.values()):
                act = "recall"
                self.at(self.r_brk.uniform(2, 10), self.recall)
            self.emit("break mgr", "break decision", {"idle_seen": len(idle), "idle_limit": self.bthr,
                                                      "break_act": self.E(act)})
        self.at(self.Pb, self.breaks)

    def start_break(self, a):
        s = self.A.get(a)
        if not s or s["st"] != "avail":
            return
        s["st"] = "break"
        s["bid"] = s.get("bid", 0) + 1
        self.emit("roster", "agent break start", {"agent": a})
        self.at(self.r_brk.uniform(600, 900), self.end_break, a, s["bid"])

    def end_break(self, a, bid):
        s = self.A.get(a)
        if s and s["st"] == "break" and s["bid"] == bid:
            s.update(st="avail", since=self.t)
            self.emit("roster", "agent break end", {"agent": a})
            self.dispatch()

    def recall(self):
        on_b = [a for a, s in self.A.items() if s["st"] == "break"]
        if on_b:
            a = on_b[0]
            self.A[a].update(st="avail", since=self.t)
            self.emit("roster", "agent recalled", {"agent": a})
            self.dispatch()

    # decoy: a staffing forecast that looks like a decision, read by nobody
    def decoy(self):
        rec = round(self.lam(self.t + 1800) * 280 * 1.1 + self.r_dec.gauss(0, 1.0))
        self.emit("planner", "staffing forecast", {"horizon_s": 1800, "recommended": rec}, decoy=True)
        self.at(900.0, self.decoy)

    def truth(self):
        F, f = self.F, self.fld
        loops = [
            dict(name="supervisor", controller=F("supervisor", "shift note"),
                 sensor="count of ticket objects (materialization 'ticket', key %s) in state 'open' (waiting, unassigned)" % f("ticket"),
                 sensor_logged=True, setpoint=self.sp, setpoint_from=None,
                 valves=[F("roster", "agent called"), F("timeclock", "agent clocked in"),
                         F("roster", "agent sent home"), F("timeclock", "agent clocked out")],
                 sign=1, period_s=self.Ps, lag_s=round(self.Ps / 2 + 22 + self.travel),
                 law="person-with-slips", slip=self.slip, output_field=f("count"),
                 sensor_spec={"materialization": "ticket", "state": "open"},
                 notes="calls in min(3,1+(backlog-sp)//6) agents when backlog>sp, releases one when backlog<=sp//4 and >=2 "
                       "idle; 30%% slips (half no action, half random action); period jittered +-30%%; travel ~%ds"
                       % self.travel),
            dict(name="breaks", controller=F("break mgr", "break decision"),
                 sensor="count of agent objects (materialization 'agent', key %s) in state 'available'" % f("agent"),
                 sensor_logged=True, setpoint=self.bthr, setpoint_from=None,
                 valves=[F("roster", "agent break start"), F("roster", "agent recalled")],
                 sign=1, period_s=self.Pb, lag_s=round(self.Pb / 2 + 6), law="threshold", slip=0.0,
                 output_field=f("break_act"), sensor_spec={"materialization": "agent", "state": "available"},
                 notes="sends one idle agent on break when idle>=%d; recalls one when idle==0 and >=3 tickets waiting"
                       % self.bthr),
        ]
        return dict(
            system="support desk: tickets routed to agents; supervisor staffs the shift",
            loops=loops, decoys=[F("planner", "staffing forecast")],
            disturbances=[F("intake", "ticket opened"), F("timeclock", "agent left early")],
            materializations=[
                dict(name="ticket", key=f("ticket"),
                     families={F("intake", "ticket opened"): "open", F("router", "ticket assigned"): "assigned",
                               F("router", "ticket requeued"): "open", F("desk", "ticket resolved"): "resolved",
                               F("desk", "ticket escalated"): "escalated", F("intake", "ticket abandoned"): "abandoned"},
                     end_states=["resolved", "escalated", "abandoned"],
                     relations=[{"field": f("agent"), "family": F("router", "ticket assigned"), "to": "agent"}]),
                dict(name="agent", key=f("agent"),
                     families={F("roster", "agent called"): "en_route", F("timeclock", "agent clocked in"): "available",
                               F("router", "ticket assigned"): "busy", F("desk", "ticket resolved"): "available",
                               F("desk", "ticket escalated"): "available", F("roster", "agent break start"): "on_break",
                               F("roster", "agent break end"): "available", F("roster", "agent recalled"): "available",
                               F("roster", "agent sent home"): "leaving", F("timeclock", "agent clocked out"): "off",
                               F("timeclock", "agent left early"): "off"},
                     end_states=["off"], relations=[]),
            ])


SYSTEMS = [Cluster, Reservoir, Desk]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--no-decoy", action="store_true", help="self-check: omit decoy records")
    ap.add_argument("--off", nargs="*", default=[], help="self-check: disable these loops")
    a = ap.parse_args()
    a.off = set(a.off)
    order = list(range(len(SYSTEMS)))
    random.Random(f"order|{a.seed}").shuffle(order)
    for i, si in enumerate(order):
        sim = SYSTEMS[si](a.seed, a)
        sim.run()
        tr = sim.truth()
        tr["glossary"] = dict(sim.N.gloss)
        d = os.path.join(a.outdir, "s%d" % (i + 1))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "events.jsonl"), "w") as fh:
            for r in sim.records():
                fh.write(json.dumps(r, separators=(",", ":")) + "\n")
        with open(os.path.join(d, "truth.json"), "w") as fh:
            json.dump(tr, fh, indent=1)


if __name__ == "__main__":
    main()
