"""An oracle study of aws-sim's loops (the e2e bench's ``aws`` case, round 10B): how early each true loop in
``examples/aws-sim/loops.yaml`` could be known from the batch recording at all, given its true decisions, sensor and
setpoint, under modelling3's rules as written (``dyninfer.loops.oos2`` to find it, ``loopjudge.verdict`` to pass it).

Nothing here is inferred: the world's state is replayed from the recording's own events (the pods alive in each
Deployment, its spec.replicas, the pods waiting for room, the HPAs' readings), each controller's decisions are read off
its own records as the truth says it acts, and the pipeline's tests are applied to them:

- **found** at minute T (a structure pass reading the record to T): the decisions up to the cut (``dyndraft.HOLD_OUT``,
  the newest quarter held out: ``0.75 T``), ``loops.LEAST`` (8) of them at least, explained out of sample by the sensor
  (``oos2``: R² ``R2_MIN`` 0.2 or more, the halves' slopes not of opposite sign), beside the setpoint when it is
  handed one (then ``GAIN`` 0.05 over the setpoint alone);
- **passed** (the judge): the line ``a + b·level`` fitted on those decisions (``dyndraft.fit_line``), held out on the
  decisions after T: ``loopjudge.LEAST`` (12) of them and a skill of ``PASS`` (0.1) or more, the slope the same sign.
  The minute it passes is that of the decision that makes it pass. ``judged with its setpoint``: the fit dyninfer
  found it by (the handed setpoint a second regressor) held out instead. ``from cut`` is round 8's E (held out from the
  cut rather than from T), for comparison only.

The earliest minute is the best case: a structure pass every minute, the loop proposed at once (its stocks and flows
already written, its setpoint already known), the judge looking at every decision. Every real delay comes on top.
``deadline`` is the latest minute a loop proposed then still passes by the horizon; ``F1 passes`` the same with the
structure passes round 9's aws-F1 made; ``count bound`` the earliest minute the counts alone allow, whatever the fit.
The world's state is read on its own clock (``data.time``): the recording delays each event by 0 to 10 s, which
reorders a pass's events on the record's clock (the pipeline's), so the pipeline sees the same decisions a little
blurred.

Last, the bench's own matcher (``e2escore.match_loops_by_behaviour``) is asked which true loop a correctly written
ReplicaSet loop would be scored as, at the lags it could say.

    python3 awsrec.py 240 --recipe two-spike > runs/aws-batch240.jsonl   # rounds 1 to 10's recording
    python3 awsrec.py 120 > runs/aws-loops-act120.jsonl                   # round 10E's (the bench's aws case)
    uv run python oracle.py runs/aws-loops-act120.jsonl [--json OUT]

Round 10E added the other six loops (``others``): no stage of the pipeline reads them yet, so how their decisions are
read is the oracle's own choice, two ways each where it matters (a decision a minute, pooled; and object by object,
each object's own records), said in ``others``'s docstring.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from bisect import bisect_right
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO))

from ergostat.numbers import loopjudge  # noqa: E402
from ergostat.numbers.dyndraft import HOLD_OUT, fit_line  # noqa: E402
from ergostat.numbers.dyninfer import loops as L  # noqa: E402

TIE = 1e-3
PASS_GAP = 10.0          # (s) a controller's records this close, for the same object, are one pass's


class Step:
    """A level held between changes: ``at(t)`` the value set last before ``t``."""

    def __init__(self, v0: float = 0.0):
        self.ts: list[float] = [-1e18]
        self.vs: list[float] = [v0]

    def set(self, t: float, v: float) -> None:
        if v != self.vs[-1]:
            if t == self.ts[-1]:
                self.vs[-1] = v
            else:
                self.ts.append(t)
                self.vs.append(v)

    def at(self, t: float) -> float:
        return self.vs[bisect_right(self.ts, t) - 1]


def world_time(e: dict) -> float:
    """When it happened in the world (its own ``time``, or a metric stream's ``timestamp``), not when it arrived: the
    recording adds a delivery lag of 0 to 10 s to each event (``awsrec.lag``), which reorders a pass's events."""
    d = e.get("data") or {}
    t = d.get("time")
    if isinstance(t, str):
        return datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()
    ts = d.get("timestamp")
    return float(ts) / 1000.0 if isinstance(ts, int | float) else float(e["at"])


def replay(path: Path) -> dict:
    """The world's state from the recording's events, on the world's own clock (a second's events in the order they
    arrived), and each controller's records."""
    evs = [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]
    for e in evs:
        e["w"] = world_time(e)
    t0 = min(e["at"] for e in evs)
    evs.sort(key=lambda e: (e["w"], e["at"]))
    pods: dict = {}                  # name -> {app, live}
    target: dict = {}                # app -> the replicas it is to have (the HPA's new size, the ReplicaSet's or the
    #                                  Deployment's spec.replicas, whichever was said last)
    pending: set = set()             # pods that failed to schedule and are not yet scheduled
    s = {"live": Step(), "target": Step(), "pending": Step()}
    per_app: dict = {}
    rs_recs, hpa_recs, ca_recs, ctl_counts, rs_mod = [], [], [], {}, []

    def app_step(app: str, k: str) -> Step:
        return per_app.setdefault((app, k), Step())

    def refresh(t: float, app: str | None) -> None:
        s["live"].set(t, sum(1 for p in pods.values() if p["live"]))
        s["target"].set(t, sum(target.values()))
        s["pending"].set(t, len(pending))
        if app:
            app_step(app, "live").set(t, sum(1 for p in pods.values() if p["live"] and p["app"] == app))
            app_step(app, "target").set(t, target.get(app, 0))

    for e in evs:
        t = e["w"] - t0
        d = e.get("data") or {}
        ev = e["event"]
        app = None
        if ev == "k8s.watch":
            o = d.get("object") or {}
            kind, typ = o.get("kind"), d.get("type")
            md = o.get("metadata") or {}
            if kind == "Pod":
                name = md.get("name")
                app = (md.get("labels") or {}).get("app")
                if typ == "DELETED":
                    pods.pop(name, None)
                    pending.discard(name)
                else:
                    pods[name] = {"app": app, "live": not md.get("deletionTimestamp")}
                    if (o.get("spec") or {}).get("nodeName"):
                        pending.discard(name)
            elif kind in ("Deployment", "ReplicaSet") and typ != "DELETED":
                app = (md.get("labels") or {}).get("app") or md.get("name")
                if kind == "ReplicaSet" and typ == "MODIFIED":
                    rs_mod.append({"t": t, "app": app, "spec": float((o.get("spec") or {}).get("replicas") or 0)})
                if kind == "Deployment" or int((o.get("spec") or {}).get("replicas") or 0) > 0:
                    target[app] = int((o.get("spec") or {}).get("replicas") or 0)
            elif kind == "HorizontalPodAutoscaler" and typ == "MODIFIED":
                st = o.get("status") or {}
                cpu = None
                for m in st.get("currentMetrics") or []:
                    cpu = ((m.get("resource") or {}).get("current") or {}).get("averageUtilization")
                hpa_recs.append({"t": t, "app": md.get("name"), "cpu": cpu,
                                 "replicas": float(st.get("currentReplicas", 0)),
                                 "rescale": bool(st.get("lastScaleTime")) and str(st.get("lastScaleTime")) == d.get("time")})
            elif kind == "Event":
                reason = o.get("reason")
                comp = (o.get("source") or {}).get("component")
                inv = o.get("involvedObject") or {}
                ctl_counts[(comp, reason)] = ctl_counts.get((comp, reason), []) + [t]
                if reason == "FailedScheduling":
                    pending.add(inv.get("name"))
                elif reason == "SuccessfulRescale":
                    m = re.search(r"New size: (\d+)", o.get("message") or "")
                    if m:
                        app = inv.get("name")
                        target[app] = int(m.group(1))
                elif reason in ("SuccessfulCreate", "SuccessfulDelete") and comp == "replicaset-controller":
                    rs = inv.get("name") or ""
                    rs_recs.append({"t": t, "app": rs.rsplit("-", 1)[0],
                                    "y": 1.0 if reason == "SuccessfulCreate" else -1.0})
        elif ev == "aws.eventbridge":
            name = (d.get("detail") or {}).get("eventName")
            if name in ("RunInstances", "TerminateInstances"):
                ctl_counts[("ec2", name)] = ctl_counts.get(("ec2", name), []) + [t]
                ca_recs.append({"t": t, "y": 1.0 if name == "RunInstances" else -1.0})
        refresh(t, app)
    return {"t0": t0, "end": max(e["at"] for e in evs) - t0, "s": s, "app": per_app, "rs": rs_recs, "rs_mod": rs_mod,
            "hpa": hpa_recs, "ca": ca_recs, "counts": {f"{a}/{b}": v for (a, b), v in ctl_counts.items()}}


def passes(recs: list[dict], by_app: bool = True) -> list[dict]:
    """A controller's records grouped into its passes (one object, ``PASS_GAP`` apart at most): one decision a pass,
    its action the records' sum (the pods it made less those it deleted)."""
    out: list[dict] = []
    last: dict = {}
    for r in sorted(recs, key=lambda r: r["t"]):
        k = r.get("app") if by_app else None
        p = last.get(k)
        if p is not None and r["t"] - p["end"] <= PASS_GAP:
            p["y"] += r["y"]
            p["end"] = r["t"]
        else:
            p = {**r, "end": r["t"]}
            out.append(p)
            last[k] = p
    return out


def hpa_minutes(recs: list[dict]) -> list[dict]:
    """The HPA's passes, one an HPA a minute: the CPU its status said at the end of the minute before (its record at
    :59) against the replicas it then set (the step from that record's to the next one's: 0 for a minute it left
    alone). Its records show desiredReplicas equal to currentReplicas, the step already taken, so the step is read
    between records."""
    out = []
    by: dict = {}
    for r in sorted(recs, key=lambda r: r["t"]):
        if r["rescale"] or r["cpu"] is None:
            continue                                   # (its rescale's own record: the step shows at the next :59)
        by.setdefault(r["app"], []).append(r)
    for app, rs in by.items():
        for a, b in zip(rs, rs[1:]):
            if b["t"] - a["t"] > 90:
                continue
            out.append({"t": a["t"] + 15.0, "app": app, "x": float(a["cpu"]), "y": b["replicas"] - a["replicas"],
                        "replicas": a["replicas"]})
    return sorted(out, key=lambda r: r["t"])


def rs_records(w: dict, app_lv, before: float, pooled: bool = False) -> list:
    """The ReplicaSets' MODIFIED records as the decisions: each one's spec.replicas less the live pods of its app before
    its pass, against the pods its pass (the same app's creates and deletes within ``PASS_GAP``) made; 0 where none."""
    ps = passes(w["rs"])
    out = []
    for r in w["rs_mod"]:
        near = [p for p in ps if p["app"] == r["app"] and p["t"] - PASS_GAP <= r["t"] <= p["end"] + PASS_GAP]
        t = near[0]["t"] if near else r["t"]
        x = (w["s"]["target"].at(t + 0.5) - w["s"]["live"].at(t + before)) if pooled else \
            r["spec"] - app_lv(r["app"], "live", t + before)
        out.append((r["t"] / 60, x, None, near[0]["y"] if near else 0.0))
    return out


def records_in(recs: list[dict]) -> list[dict]:
    """Each record of a pass with the action that follows it in its pass (the moves stamped with it and after it), and
    the moves its pass made before it (``done``: the level it reads has them)."""
    out = []
    for p in passes(recs):
        mine = sorted([r for r in recs if r.get("app") == p.get("app") and p["t"] <= r["t"] <= p["end"]],
                      key=lambda r: r["t"])
        for i, r in enumerate(mine):
            out.append({"t": r["t"], "app": r["app"], "pass": p["t"], "y": sum(x["y"] for x in mine[i:]),
                        "done": sum(x["y"] for x in mine[:i])})
    return sorted(out, key=lambda r: r["t"])


# ---- each loop's decisions: (minute, level read just before, setpoint then, action)

def decisions(w: dict) -> dict:
    s, A = w["s"], w["app"]

    def app_lv(app, k, t):
        st = A.get((app, k))
        return st.at(t) if st else 0.0
    rs_p = passes(w["rs"])
    hp = hpa_minutes(w["hpa"])
    before = -0.5                                      # (s) what it read: the world in the second before its pass
    out = {
        # the ReplicaSet controller, all Deployments as one family (as dyninfer sees one controller): its action
        # (pods made less pods deleted, a pass) against the live pods of all of them, the replicas they are to
        # have, summed, handed as its setpoint
        "replicaset, pooled (live pods; setpoint handed)": [
            (p["t"] / 60, s["live"].at(p["t"] + before), s["target"].at(p["t"] + 0.5), p["y"]) for p in rs_p],
        # ... its true law, object by object: its Deployment's replicas wanted less its live pods
        "replicaset, object by object (wanted - live)": [
            (p["t"] / 60, app_lv(p["app"], "target", p["t"] + 0.5) - app_lv(p["app"], "live", p["t"] + before),
             None, p["y"]) for p in rs_p],
        # ... each of its records a decision, as the judge counts them (``loopjudge.records``: every SuccessfulCreate
        # and SuccessfulDelete), its action the pods its pass made from that record on (the valve's events after it)
        "replicaset, object by object, each record": [
            (r["t"] / 60, app_lv(r["app"], "target", r["pass"] + 0.5) - app_lv(r["app"], "live", r["pass"] + before)
             - r["done"], None, r["y"]) for r in records_in(w["rs"])],
        "replicaset, pooled, each record (live pods; setpoint handed)": [
            (r["t"] / 60, s["live"].at(r["pass"] + before) + r["done"], s["target"].at(r["pass"] + 0.5), r["y"])
            for r in records_in(w["rs"])],
        # ... its records as modelling3 reads its controller today: the ReplicaSets' own watch records (event-2's
        # replica-set), each carrying the spec.replicas it is to hold; its action the pods its pass made around it
        "replicaset, its ReplicaSet records (spec.replicas - live)": rs_records(w, app_lv, before),
        "replicaset, its ReplicaSet records, pooled (wanted - live, summed)": rs_records(w, app_lv, before, True),
        # ... pooled, on one level: the replicas all the Deployments want less all their live pods (the error a
        # setpoint handed object by object makes of a pooled stock)
        "replicaset, pooled, each record (wanted - live, summed)": [
            (r["t"] / 60, s["target"].at(r["pass"] + 0.5) - s["live"].at(r["pass"] + before) - r["done"], None, r["y"])
            for r in records_in(w["rs"])],
        # the HPA, every minute of each HPA: its step against the CPU it read (setpoint 60)
        "hpa, every minute (cpu)": [(r["t"] / 60, r["x"], None, r["y"]) for r in hp],
        # ... as its law says it: the step against replicas x (cpu / 60 - 1), the error scaled by the pods it has
        "hpa, every minute (replicas x (cpu/60 - 1))": [(r["t"] / 60, r["replicas"] * (r["x"] / 60 - 1), None, r["y"])
                                                       for r in hp],
        # the cluster autoscaler: an instance launched (+1) or terminated (-1) against the pods waiting for room
        "cluster-autoscaler (pending pods)": [(r["t"] / 60, s["pending"].at(r["t"] + before), None, r["y"])
                                              for r in passes(w["ca"], by_app=False)],
    }
    return out



# ---- the other six loops (round 10E): each a decision a minute while it is engaged

def others(path: Path, t0: float) -> dict:
    """The six loops the two-spike recording never shows acting, each read off the recording as a decision a minute:
    the minutes the controller is engaged (what it senses is off its setpoint, or it acts), the level it read then
    (at the truth's lag before the minute, where ``loops.yaml`` gives one) and what it did in the minute. The event
    loops act once per thing sensed (one restart a crash, one replacement a failed instance), so a decision a minute
    with the level it read is what gives a fit anything to explain.

    - rolling-update, a Deployment a minute while it rolls out (``cd.rollout`` Progressing to Complete or Aborted):
      its ready pods over its spec.replicas at the minute's start (the Deployment's own record: what it may take
      down), against the replicas it scaled the old ReplicaSets down by in the minute;
    - kubelet-restart, the pods pooled: containers down (OOMKilled, not started again) at the minute's start or
      killed in it, against restarts (Started after a kill) in it;
    - asg-replacement: failed instances (their node NotReady after Ready, not yet removed) now and 480, 690 and 900 s
      before (its lag is 8 to 15 minutes), against the Auto Scaling group's TerminateInstances in the minute;
    - taint-eviction: pods on a failed node, not yet marked for deletion, now and 300 s before (its lag), against the
      TaintManagerEvictions in the minute;
    - canary-rollback, web and checkout a minute while a pipeline rollout runs: the 5xx share of the service's target
      group that minute, against a canary rollback queued in it (1 or 0: the check runs at the minute's end);
    - incident-response, a minute while an incident is open (opened to mitigated): the critical alerts firing, against
      the responder's actions on the world in it (a rollback, an HPA's maximum raised)."""
    evs = []
    for x in Path(path).read_text().splitlines():
        if not x.strip():
            continue
        e = json.loads(x)
        if e["event"] in ("lb.access", "k8s.metrics", "helpdesk.webhook", "helpdesk.views", "load.minute",
                          "app.metrics", "lb.target"):
            continue
        e["w"] = world_time(e) - t0
        evs.append(e)
    evs.sort(key=lambda e: (e["w"], e["at"]))
    base = t0 % 60                   # (the minutes the world's own: its records' minutes are on the clock's)
    M = lambda t: int((t + base) // 60)                              # noqa: E731
    sets = {k: {} for k in ("rs_old_spec", "roll_dn", "down_start", "killed", "restart", "fail", "asg", "taint",
                            "evict", "canary_min", "share", "canary_rb", "inc_min", "crit", "inc_act")}
    rollout: dict = {}               # svc -> {"rs": new RS, "pipeline": bool} while it rolls out
    dep: dict = {}                   # svc -> (readyReplicas, spec.replicas), its Deployment's last record
    down: set = set()                # pods whose container is down
    node_state: dict = {}            # node -> Ready | NotReady
    failed: dict = {}                # node -> since (a failed node not yet removed)
    pod_node: dict = {}              # pod -> node, for pods not marked for deletion
    firing: dict = {}                # alert fingerprint -> critical?
    open_inc: set = set()
    pod_recs, node_recs = [], []     # (t, pod, down) and (t, node, failed, pods on it): each object's own records
    restarts: dict = {}              # pod -> the times its container was started again after a kill
    evicted: dict = {}               # node -> the times its pods were marked for deletion by the taint manager
    gone: dict = {}                  # failed node -> when it was removed (the Auto Scaling group's replacement)
    level_series = {"failed": Step(), "on_failed": Step(), "down": Step(), "crit": Step()}

    def bump(k, m, v=1.0):
        sets[k][m] = sets[k].get(m, 0.0) + v

    def refresh(t):
        level_series["failed"].set(t, len(failed))
        level_series["on_failed"].set(t, sum(1 for n in pod_node.values() if n in failed))
        level_series["down"].set(t, len(down))
        level_series["crit"].set(t, sum(1 for c in firing.values() if c))

    for e in evs:
        t, d, ev = e["w"], e.get("data") or {}, e["event"]
        m = M(t)
        if ev == "k8s.watch":
            o = d.get("object") or {}
            kind, typ, md = o.get("kind"), d.get("type"), o.get("metadata") or {}
            if kind == "Pod":
                name = md.get("name")
                node = (o.get("spec") or {}).get("nodeName")
                if typ == "DELETED" or md.get("deletionTimestamp"):
                    pod_node.pop(name, None)
                    down.discard(name)
                elif node:
                    pod_node[name] = node
                if typ != "DELETED":
                    st = json.dumps(((o.get("status") or {}).get("containerStatuses") or [{}])[0].get("state"))
                    pod_recs.append((t, name, 1.0 if ("OOMKilled" in st or "CrashLoopBackOff" in st) else 0.0))
            elif kind == "Deployment" and typ != "DELETED":
                dep[md.get("name")] = (float((o.get("status") or {}).get("readyReplicas") or 0),
                                       float((o.get("spec") or {}).get("replicas") or 0))
            elif kind == "Node":
                name = md.get("name")
                ready = any(c.get("type") == "Ready" and c.get("status") == "True"
                            for c in (o.get("status") or {}).get("conditions") or [])
                if typ == "DELETED":
                    if name in failed:
                        gone[name] = t
                    failed.pop(name, None)
                    node_state.pop(name, None)
                else:
                    if not ready and node_state.get(name) == "Ready":
                        failed[name] = t
                    node_state[name] = "Ready" if ready else "NotReady"
                    node_recs.append((t, name, name in failed,
                                      float(sum(1 for n in pod_node.values() if n == name))))
            elif kind == "Event":
                reason = o.get("reason")
                inv = o.get("involvedObject") or {}
                if reason == "OOMKilled":
                    down.add(inv.get("name"))
                    bump("killed", m)
                elif reason == "Started" and inv.get("name") in down:
                    down.discard(inv.get("name"))
                    bump("restart", m)
                    restarts.setdefault(inv.get("name"), []).append(t)
                elif reason == "TaintManagerEviction":
                    bump("taint", m)
                    if inv.get("name") in pod_node:
                        evicted.setdefault(pod_node[inv.get("name")], []).append(t)
                    pod_node.pop(inv.get("name"), None)
                elif reason == "ScalingReplicaSet":
                    mm = re.search(r"Scaled (up|down) replica set (\S+) from (\d+) to (\d+)", o.get("message") or "")
                    svc = inv.get("name")
                    if mm and svc in rollout and mm.group(2) != rollout[svc]["rs"] and mm.group(1) == "down":
                        bump("roll_dn", (svc, m), float(mm.group(3)) - float(mm.group(4)))
        elif ev == "aws.eventbridge":
            det = d.get("detail") or {}
            if det.get("eventName") == "TerminateInstances" and \
                    "AutoScaling" in str((det.get("userIdentity") or {}).get("arn")):
                bump("asg", m)
        elif ev == "cd.rollout":
            svc = d.get("service")
            if d.get("phase") == "Progressing":
                rollout[svc] = {"rs": d.get("replicaSet"), "pipeline": d.get("trigger") == "pipeline", "from": m}
            else:
                rollout.pop(svc, None)
        elif ev == "ci.run":
            if d.get("kind") == "rollback" and d.get("trigger") == "canary" and d.get("status") == "queued":
                bump("canary_rb", (d.get("pipeline", "").replace("shop-", ""), m))
        elif ev == "lb.metrics":
            svc = str(d.get("targetGroup") or "").split("-")[2:3]
            if svc and d.get("RequestCount"):
                sets["share"][(svc[0], m)] = (d.get("HTTPCode_Target_5XX_Count", 0) +
                                              d.get("HTTPCode_ELB_5XX_Count", 0)) / d["RequestCount"]
        elif ev == "alerts.webhook":
            for a in d.get("alerts") or []:
                fp = a.get("fingerprint")
                if a.get("status") == "firing":
                    firing[fp] = (a.get("labels") or {}).get("severity") == "critical"
                else:
                    firing.pop(fp, None)
        elif ev == "incident.update":
            act = d.get("action")
            if act == "opened":
                open_inc.add(d.get("id"))
            elif act in ("mitigated", "resolved"):
                open_inc.discard(d.get("id"))
            elif act == "identified" and re.search(r"^rollback of|maximum raised", str(d.get("summary") or "")):
                bump("inc_act", m)
        # the minutes each controller is engaged in, as they happen
        for svc, r in rollout.items():
            if svc in dep:
                sets["rs_old_spec"].setdefault((svc, m), dep[svc][0] - dep[svc][1])
            if r["pipeline"] and svc in ("web", "checkout"):
                sets["canary_min"][(svc, m)] = True
        if open_inc:
            sets["inc_min"][m] = True
        refresh(t)
    end = M(max(e["w"] for e in evs))
    lv = level_series
    out = {}
    out["rolling-update (ready - replicas, a Deployment a minute)"] = [
        (m + 1 - base / 60, x, None, sets["roll_dn"].get((svc, m), 0.0)) for (svc, m), x in sorted(sets["rs_old_spec"].items(),
                                                                                         key=lambda k: k[0][1])]
    ku = []
    for m in range(end + 1):
        x = lv["down"].at(m * 60 - base - TIE) + sets["killed"].get(m, 0.0)
        y = sets["restart"].get(m, 0.0)
        if x or y:
            ku.append((m + 1 - base / 60, x, None, y))
    out["kubelet-restart (containers down, pooled)"] = ku
    for name, key, act, lag in (("asg-replacement (failed instances, now)", "failed", "asg", 0),
                                *[(f"asg-replacement (failed instances, {s} s before)", "failed", "asg", s)
                                  for s in (480, 690, 900)],
                                ("taint-eviction (pods on a failed node, now)", "on_failed", "taint", 0),
                                ("taint-eviction (pods on a failed node, 300 s before)", "on_failed", "taint", 300)):
        ds = []
        for m in range(end + 1):
            x = lv[key].at(m * 60 - base - lag - TIE)
            y = sets[act].get(m, 0.0)
            if x or y:
                ds.append((m + 1 - base / 60, x, None, y))
        out[name] = ds
    # ... and the event loops object by object, each object's own records its decisions: a Pod's records against its
    # restarts within the kubelet's longest back-off (302 s); a Node's against its pods the taint manager marks within
    # 300 s (and 30 more), and against its removal (the group's replacement) within 15 minutes (and 30 s more)
    def within(ts, t, w):
        return float(sum(1 for x in ts or () if t < x <= t + w))
    out["kubelet-restart, object by object (a Pod's records: down)"] = [
        (t / 60, x, None, within(restarts.get(n), t, 307.0)) for t, n, x in pod_recs]
    out["taint-eviction, object by object (a Node's records: its pods, if failed)"] = [
        (t / 60, k if f else 0.0, None, within(evicted.get(n), t, 330.0)) for t, n, f, k in node_recs]
    out["asg-replacement, object by object (a Node's records: failed)"] = [
        (t / 60, 1.0 if f else 0.0, None, within([gone[n]] if n in gone else [], t, 930.0)) for t, n, f, k in node_recs]
    out["canary-rollback (5xx share, web and checkout rolling out)"] = [
        (m + 1 - base / 60, sets["share"].get((svc, m), 0.0), None, sets["canary_rb"].get((svc, m), 0.0))
        for (svc, m) in sorted(sets["canary_min"], key=lambda k: k[1])]
    out["incident-response (critical alerts firing)"] = [
        (m + 1 - base / 60, lv["crit"].at(m * 60 - base - TIE), None, sets["inc_act"].get(m, 0.0)) for m in sorted(sets["inc_min"])]
    return out


def found(ds: list, T: float) -> dict | None:
    """The structure pass at minute ``T``: the decisions up to its cut, fitted out of sample as dyninfer fits them."""
    cut = (1 - HOLD_OUT) * T
    tr = [d for d in ds if d[0] <= cut]
    if len(tr) < L.LEAST:
        return {"ok": False, "n": len(tr), "why": f"{len(tr)} decisions by the cut"}
    sp = tr[0][2] is not None
    rows = [[d[1]] + ([d[2]] if sp else []) for d in tr]
    ys = [d[3] for d in tr]
    f = L.oos2(rows, ys)
    if f["r2"] == -1.0 and "signs" not in f:
        return {"ok": False, "n": len(tr), "why": "too few"}
    base = L.oos2([[d[2]] for d in tr], ys)["r2"] if sp else 0.0
    gain = f["r2"] - max(0.0, base)
    sg = f.get("signs") or [0, 0]
    same = not (sg[0] and sg[1] and sg[0] != sg[1])
    line = fit_line([(d[0], d[1], d[3]) for d in tr])
    ok = f["r2"] >= L.R2_MIN and same and gain >= L.GAIN and line is not None
    return {"ok": ok, "n": len(tr), "r2": round(f["r2"], 3), "signs": sg, "gain": round(gain, 3), "line": line,
            "w": f.get("w"),
            "why": None if ok else ("halves disagree" if not same else f"R² {f['r2']:.2f}, gain {gain:.2f}")}


def judged(ds: list, since: float, f: dict, until: float, with_sp: bool = False) -> tuple[float | None, int, float | None]:
    """The judge on the decisions after ``since`` (minutes): the minute it passes (None), the decisions it had by
    ``until``, and the skill then. As written it holds out ``a + b·level`` (``dyndraft.fit_line``: the setpoint it is
    handed left out); ``with_sp``: the fit dyninfer found it by, the setpoint in it (``a + b·level + c·setpoint``), its
    slope then that of the decisions on what the fit says (1 when it holds)."""
    if with_sp and f.get("w") and len(f["w"]) == 3:
        w0, w1, w2 = f["w"]

        def pred(d):
            return w0 + w1 * d[1] + w2 * d[2]
        a, b, fit_slope = 0.0, 1.0, 1.0
    else:
        a, b = f["line"]
        fit_slope = b

        def pred(d):
            return d[1]
    xs, ys, last = [], [], None
    for d in ds:
        if d[0] <= since or d[0] > until:
            continue
        xs.append(pred(d))
        ys.append(d[3])
        n = len(xs)
        if n < 2:
            continue
        my = sum(ys) / n
        sst = sum((y - my) ** 2 for y in ys)
        sse = sum((y - (a + b * x)) ** 2 for x, y in zip(xs, ys))
        mx = sum(xs) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx > 0 else 0.0
        skill = 1 - sse / sst if sst > 0 else None
        last = skill
        v, _ = loopjudge.verdict({"n": n, "skill": skill, "slope": slope}, fit_slope)
        if v == "passed":
            return d[0], n, skill
        if v == "failed":
            return None, n, skill
    return None, len(xs), last


def study(ds: list, horizon: float, passes_at: list[float] | None = None, with_sp: bool = False) -> dict:
    """The earliest minute each test can pass, a structure pass every minute (or at ``passes_at``); and the latest
    minute a loop proposed then still passes by ``horizon`` (its deadline)."""
    first_found = None
    best = {"T": None, "at": None}
    best_cut = {"T": None, "at": None}
    deadline = None
    seen = []
    for T in (passes_at or [float(m) for m in range(1, int(horizon) + 1)]):
        if T > horizon:
            break
        f = found(ds, T)
        seen.append((T, f))
        if not f["ok"]:
            continue
        first_found = first_found or T
        at, n, sk = judged(ds, T, f, horizon, with_sp)
        if at is not None:
            deadline = T
        if at is not None and (best["at"] is None or at < best["at"]):
            best = {"T": T, "at": round(at, 1), "n": n, "skill": round(sk, 3), "r2": f["r2"]}
        at2, n2, sk2 = judged(ds, (1 - HOLD_OUT) * T, f, horizon, with_sp)
        if at2 is not None and (best_cut["at"] is None or at2 < best_cut["at"]):
            best_cut = {"T": T, "at": round(max(at2, T), 1), "n": n2, "skill": round(sk2, 3)}
    last = seen[-1][1] if seen else None
    if last:
        last = {k: v for k, v in last.items() if k not in ("line", "w")}
    return {"first_found": first_found, "passed": best, "passed_from_cut": best_cut, "deadline": deadline,
            "last_pass": last}


def count_bound(ds: list) -> float | None:
    """The earliest minute the counts alone allow, whatever the fit: ``loops.LEAST`` decisions by the cut of a pass at
    T, then ``loopjudge.LEAST`` after T."""
    ts = [d[0] for d in ds]
    for T in range(1, 100000):
        if sum(1 for t in ts if t <= (1 - HOLD_OUT) * T) >= L.LEAST:
            after = [t for t in ts if t > T]
            return round(after[loopjudge.LEAST - 1], 1) if len(after) >= loopjudge.LEAST else None
    return None


def describe(ds: list, until: float) -> dict:
    got = [d for d in ds if d[0] <= until]
    xs = [d[1] for d in got]
    return {"decisions": len(got), "acted": sum(1 for d in got if d[3]),
            "sensor": [min(xs), max(xs)] if xs else None, "levels": len(set(xs))}


# the passes of the structure finder in round 9's aws-F1 (structure-finder.log), minutes from the first event
F1_PASSES = [1, 3, 4, 5, 6, 8, 11, 13, 16, 20, 21, 22, 26, 31, 35, 36, 38, 39, 41, 43, 45, 48, 53, 59, 64, 69, 80, 91,
             95, 110]

# the loops the recording never shows acting, and the events that would show it (loops.yaml's shows-as)
SILENT = {
    "rolling-update": ("cd.rollout from deploy-feed, a Deployment's image changed", "no deploy in the scenarios"),
    "kubelet-restart": ("k8s.watch Event OOMKilled / BackOff", "no memory-leak scenario"),
    "asg-replacement": ("StatusCheckFailed_System above 0, a Node NotReady after it was Ready", "no node failure"),
    "taint-eviction": ("k8s.watch Event TaintManagerEviction", "no node failure"),
    "canary-rollback": ("ci.run (kind rollback)", "no deploy, so no canary"),
    "incident-response": ("incident.update; ci.run rollback; HPA spec.maxReplicas raised",
                          "one page at 156.5, resolved by itself at 162.5, nothing done"),
}


def silent_counts(path: Path) -> dict:
    """How often each silent loop's showing events occur in the recording (by 120 and 240 minutes)."""
    n = {k: [0, 0] for k in SILENT}
    t0 = None
    image: dict = {}
    maxr: dict = {}
    for x in Path(path).read_text().splitlines():
        e = json.loads(x)
        t0 = e["at"] if t0 is None else min(t0, e["at"])
    for x in Path(path).read_text().splitlines():
        e = json.loads(x)
        m = (e["at"] - t0) / 60
        d = e.get("data") or {}
        hit = []
        if e["event"] in ("cd.rollout",):
            hit.append("rolling-update")
        if e["event"] == "ci.run":
            hit.append("canary-rollback")
        if e["event"] == "incident.update":
            hit.append("incident-response")
        if e["event"] == "aws.metricstream" and d.get("metric_name") == "StatusCheckFailed_System" and \
                ((d.get("value") or {}).get("max") or 0) > 0:
            hit.append("asg-replacement")
        if e["event"] == "k8s.watch":
            o = d.get("object") or {}
            md = o.get("metadata") or {}
            if o.get("kind") == "Event" and o.get("reason") in ("OOMKilled", "BackOff"):
                hit.append("kubelet-restart")
            if o.get("kind") == "Event" and o.get("reason") == "TaintManagerEviction":
                hit.append("taint-eviction")
            if o.get("kind") == "Deployment":
                im = (((o.get("spec") or {}).get("template") or {}).get("spec") or {}).get("containers", [{}])[0].get(
                    "image")
                if md.get("name") in image and image[md["name"]] != im:
                    hit.append("rolling-update")
                image[md.get("name")] = im
            if o.get("kind") == "HorizontalPodAutoscaler":
                mr = (o.get("spec") or {}).get("maxReplicas")
                if md.get("name") in maxr and maxr[md["name"]] != mr:
                    hit.append("incident-response")
                maxr[md.get("name")] = mr
        for k in hit:
            n[k][1] += 1
            if m <= 120:
                n[k][0] += 1
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("recording", nargs="?", default=str(HERE / "runs" / "aws-batch240.jsonl"))
    ap.add_argument("--json", help="write the whole study here")
    a = ap.parse_args(argv)
    w = replay(Path(a.recording))
    ds = decisions(w)
    ds.update(others(Path(a.recording), w["t0"]))
    out: dict = {"loops": {}, "silent": silent_counts(Path(a.recording))}
    print(f"recording: {w['end'] / 60:.1f} minutes")
    print("\nthe controllers' records, by 120 and 240 minutes:")
    for k, ts in sorted(w["counts"].items()):
        print(f"  {k:55s} {sum(1 for t in ts if t <= 7200):4d} {len(ts):4d}")
    print("\nvariant                                              | by 120 | by 240 | found | passed (oracle) | "
          "deadline | F1 passes | from cut | 240: passed | count bound")
    for name, d in ds.items():
        row = {"by120": describe(d, 120), "by240": describe(d, 240), "count_bound": count_bound(d)}
        sp = bool(d) and d[0][2] is not None
        for h in (120, 240):
            row[f"every_minute_{h}"] = study(d, h)
        row["f1_passes_120"] = study(d, 120, F1_PASSES)
        out["loops"][name] = row
        rows = [(name, row)]
        if sp:                                  # (the judge on the fit dyninfer found it by, the setpoint in it)
            r2 = {"by120": row["by120"], "by240": row["by240"], "count_bound": row["count_bound"],
                  "every_minute_120": study(d, 120, with_sp=True), "every_minute_240": study(d, 240, with_sp=True),
                  "f1_passes_120": study(d, 120, F1_PASSES, with_sp=True)}
            out["loops"][name + ", judged with its setpoint"] = r2
            rows.append((name + ", judged with its setpoint", r2))
        for nm, r in rows:
            e1, e2, f1 = r["every_minute_120"], r["every_minute_240"], r["f1_passes_120"]
            print(f"{nm[:52]:52s} | {r['by120']['decisions']:3d} ({r['by120']['acted']:3d}) | "
                  f"{r['by240']['decisions']:3d} ({r['by240']['acted']:3d}) | {e1['first_found']} | "
                  f"{e1['passed']['at']} (prop. {e1['passed']['T']}) | {e1['deadline']} | {f1['passed']['at']} "
                  f"(prop. {f1['passed']['T']}) | {e1['passed_from_cut']['at']} | {e2['passed']['at']} "
                  f"(prop. {e2['passed']['T']}) | {r['count_bound']}")
            if e1["passed"]["at"] is None:
                print(f"{'':52s}   at 120: {e1['last_pass']}")
    rs = passes(w["rs"])
    by_app: dict = {}
    for p_ in rs:
        if p_["t"] <= 7200:
            by_app[p_["app"]] = by_app.get(p_["app"], 0) + 1
    print("\nthe ReplicaSet controller's passes by 120, by Deployment:", by_app)
    print("its passes' minutes:", [round(p_["t"] / 60, 1) for p_ in rs if p_["t"] <= 14400])
    for k, (shows, why) in SILENT.items():
        print(f"\n== {k}: {shows}: {out['silent'][k][0]} by 120, {out['silent'][k][1]} by 240 (in the two-spike recording: {why})")
    sys.path.insert(0, str(HERE.parent))
    import e2escore
    import truth
    tr = truth.aws_loops()
    print("\nthe bench's matcher on a ReplicaSet loop written right (decides k8s-feed/k8s.watch/event-2.replica-set, "
          "every 55 s):")
    out["matched_as"] = {}
    for lag in (3, 31, 60, 90):
        got = {"loops": {"rs": {"decides": "k8s-feed/k8s.watch/event-2.replica-set", "every_s": 55.0,
                                "lag_s": float(lag)}}}
        m = e2escore.match_loops_by_behaviour(tr, got, 1.0).get("rs")
        out["matched_as"][lag] = m
        print(f"  lag {lag:3d} s: scored as {m}")
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
