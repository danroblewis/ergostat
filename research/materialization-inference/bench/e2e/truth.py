"""The truth adapters: each case's answer key in one common form, and that form laid on a run's own record as the
dynamics scorer's truth (``dynscore.py``: levels and counts on a grid).

**The common form** (a dict; times in the truth's own seconds, ``time_scale`` record seconds each):

    {"case": NAME, "time_scale": 1.0,
     "objects": {"kinds": {KIND: {TYPE: {"key": "data.job", "state": STATE}}}}       # each event's object and state
                | {"records": {(source, type, canonical data): [[KIND, KEY, STATE], ...]}},   # or event by event
     "materializations": {KIND: {"key": ..., "states": [...], "finished": [...]}},
     "stocks": {NAME: {"of": {"type": KIND, "state": STATE}, "dormant": bool}},
     "sinks":  {NAME: {"of": {"type": KIND, "state": STATE}}},
     "flows":  {NAME: {"from": STOCK|None, "to": STOCK|None, "kind": "valve"|"disturbance"|"internal",
                       "families": ["SOURCE/TYPE" | "*/TYPE", ...]}},              # the events that count it
     "loops":  {NAME: {"sensor": STOCK|None, "setpoint": NUMBER|{"loop": OUTER}|None, "acts_on": [...],
                       "sign": +1|-1|None, "lag_s": S|None, "every_s": S|None, "decides": "SOURCE/TYPE"|None,
                       "lag_range": [A, B]|None, "shows": [TYPE, ...]}},           # (aws: behaviour only, no series)
     "cascades": [[OUTER, INNER]], "decoys": {NAME: {"family": "SOURCE/TYPE", "field": "value"}},
     "horizon": BINS, "series": bool}                                          # series: stocks and flows to match

Adapters: ``farm`` (examples/modelling3-farm/truth.json), ``dyn`` (a dyngen case's dynamics.json, made again from
its case, seed and size), ``aws_loops`` (examples/aws-sim/loops.yaml: its controllers, no stocks)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
REPO = HERE.parents[3]
FARM = REPO / "examples" / "modelling3-farm" / "truth.json"
AWS_LOOPS = REPO / "examples" / "aws-sim" / "loops.yaml"


REFUSED = ("agent.", "loop.", "valve.", "controller.", "model.", "ergostat.", "auxiliary.", "variable.", "trigger.",
           "budget.", "ladder.", "block.", "person.", "sensor.")     # types a collector may not print (ergostat's own)


def live_type(source: str, typ: str) -> str:
    """A case's event type as its stream prints it: one ergostat keeps for its own (dyngen's ``agent.called``) gets its
    source in front (``staff.agent.called``), so the collector records it."""
    return f"{source}.{typ}" if typ.startswith(REFUSED) else typ


def live_family(fam: str | None) -> str | None:
    if not isinstance(fam, str) or "/" not in fam:
        return fam
    src, typ = fam.split("/", 1)
    return f"{src}/{live_type(src, typ)}"


def canonical(data) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


# ---- the adapters

def farm(path: Path = FARM, speed: float = 1.0) -> dict:
    """The render farm's truth (``truth.json``, its states and laws in words) in the common form. The farm's jobs are
    told by their event's type; its loop's times are the farm's simulated seconds (``speed`` of them a record
    second)."""
    t = json.loads(Path(path).read_text())
    (kind, pj), = t["materializations"].items()
    by_type = {f"job.{s}": {"key": pj["key"], "state": s} for s in pj["states"]}
    state_of = {"backlog": "submitted", "rendering": "started"}
    stocks = {n: {"of": {"type": kind, "state": state_of[n]}} for n in t["stocks"]}
    sinks = {s: {"of": {"type": kind, "state": s}} for s in pj["finished"]}
    fam = {"submit": "job.submitted", "admit": "job.started", "render": "job.rendered", "fail": "job.failed",
           "cancel": "job.cancelled"}
    flows = {n: {"from": x["from"], "to": x["to"], "kind": x.get("kind", "internal"), "families": [f"*/{fam[n]}"]}
             for n, x in t["flows"].items()}
    loops = {n: {"sensor": x["sensor"], "setpoint": x["setpoint"], "acts_on": x["acts_on"], "sign": x["sign"],
                 "lag_s": x["lag_s"], "every_s": x["every_s"], "decides": "*/" + x["decides"].split()[-1]}
             for n, x in t["loops"].items()}
    return {"case": "farm", "time_scale": 1.0 / speed, "objects": {"kinds": {kind: by_type}},
            "materializations": {kind: pj}, "stocks": stocks, "sinks": sinks, "flows": flows, "loops": loops,
            "cascades": t.get("cascades", []), "decoys": {"electricity": {"family": "*/electricity.price",
                                                                         "field": "value"}},
            "horizon": 6, "series": True}


def dyn(case: str, seed: int = 1, events: int = 5000, speed: float = 1.0) -> dict:
    """A dyngen case's truth (its ``dynamics.json``, made again from the case, seed and size: the same as the file),
    in the common form: its objects told event by event (``of``, as the case emitted them); its flows counted by
    their ``rate_source``; ``speed``: the case's seconds a record second."""
    sys.path.insert(0, str(BENCH))
    import dyngen
    recs, key, d = dyngen.make(case, seed, events)
    return from_dynamics(case, d, recs, speed)


def from_dynamics(case: str, d: dict, recs: list, speed: float = 1.0) -> dict:
    records: dict = {}
    for _t, src, typ, data, of in recs:
        records.setdefault((src, live_type(src, typ), canonical(data)), []).append([list(x) for x in of])
    kinds = {}
    for s, x in {**d["stocks"], **d.get("sinks", {})}.items():
        of = x.get("of") or {}
        if "type" in of and "state" in of:
            kinds.setdefault(of["type"], set()).add(of["state"])
    stocks = {s: {"of": x["of"], **({"dormant": True} if x.get("dormant") else {})} for s, x in d["stocks"].items()
              if "type" in (x.get("of") or {})}
    quantities = {s: x for s, x in d["stocks"].items() if "type" not in (x.get("of") or {})}
    flows = {f: {"from": x["from"], "to": x["to"], "kind": x["kind"],
                 "families": [live_family(r) for r in ([x["rate_source"]] if isinstance(x.get("rate_source"), str)
                                                       else list(x.get("rate_source") or []))],
                 **({"dormant": True} if x.get("dormant") else {})}
             for f, x in d["flows"].items()}
    loops = {n: {"sensor": x["sensor"], "setpoint": x["setpoint"], "acts_on": list(x["acts_on"]), "sign": x["sign"],
                 "lag_s": x["lag_s"], "every_s": x["every_s"], "decides": live_family(x.get("decides"))}
             for n, x in d["loops"].items()}
    decoys = {n: {"family": live_family(x["source"]), "field": "value"} for n, x in d.get("decoys", {}).items()}
    return {"case": case, "time_scale": 1.0 / speed, "objects": {"records": records},
            "materializations": {k: {"states": sorted(v)} for k, v in kinds.items()}, "stocks": stocks,
            "quantities": sorted(quantities), "sinks": {s: {"of": x["of"]} for s, x in d.get("sinks", {}).items()},
            "flows": flows, "loops": loops, "cascades": [list(c) for c in d.get("cascades", [])],
            "decoys": decoys, "horizon": d.get("horizon", 6), "series": True}


SIGNS = {"replicaset": -1, "rolling-update": -1, "kubelet-restart": -1, "hpa": +1, "cluster-autoscaler": +1,
         "asg-replacement": -1, "taint-eviction": +1, "canary-rollback": +1, "incident-response": +1}
# (each controller's sign read off its law in loops.yaml: -1 when it acts more the further its sense is below its
#  setpoint, as the ReplicaSet creates pods for the replicas missing; +1 when above, as the HPA scales up on CPU over
#  0.6; kept here since loops.yaml says it in words)


def aws_loops(path: Path = AWS_LOOPS, speed: float = 1.0) -> dict:
    """aws-sim's controllers (``loops.yaml``, the truth in words, never loaded by the simulator) in the common form:
    loops only, matched by behaviour (the event types that show the controller acting, its period and its lag), since
    the simulator says no stock as a series. Phase A of the handover: inference sees them, read-only."""
    loops = {}
    for n, x in read_loops_yaml(Path(path).read_text()).items():
        sa = x.get("shows-as") or {}
        text = " ".join(str(sa.get(k) or "") for k in ("acts", "senses", "setpoint"))
        shows = sorted(set(re.findall(r"\b([a-z0-9]+\.[a-z0-9]+(?:\.[a-z0-9]+)?)\b", text)) - {"shop.example"})
        lag = x.get("lag")
        # (a lag a path: {setpoint-change: [0, 15], pod-lost: [0, 60]}; a controller acts at once on one cause and
        #  at its next pass on another, so one number fits neither: recoverable-3, sre-reply-1)
        paths = {str(k): ([float(v[0]), float(v[1])] if isinstance(v, list) else [float(v), float(v)])
                 for k, v in lag.items()} if isinstance(lag, dict) else None
        if isinstance(lag, dict):
            vals = [v for vs in lag.values() for v in (vs if isinstance(vs, list) else [vs])]
            lag = [min(vals), max(vals)]
        lag_range = [float(lag[0]), float(lag[1])] if isinstance(lag, list) else \
            [float(lag), float(lag)] if isinstance(lag, int | float) else None
        per = x.get("period")
        loops[n] = {"sensor": None, "setpoint": None, "acts_on": [], "sign": SIGNS.get(n),
                    "lag_s": (sum(lag_range) / 2 if lag_range else None),
                    "every_s": float(per) if isinstance(per, int | float) else None, "period": per,
                    "lag_range": lag_range, "lag_paths": paths, "shows": shows, "what": x.get("what"),
                    # (the kinds of object its acts name, as words: ReplicaSet MODIFIED -> replicaset)
                    "acts_words": sorted({w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9]*", str(sa.get("acts") or ""))})}
    return {"case": "aws", "time_scale": 1.0 / speed, "objects": {"kinds": {}}, "materializations": {}, "stocks": {},
            "sinks": {}, "flows": {}, "loops": loops, "cascades": [], "decoys": {}, "horizon": 6, "series": False}


def read_loops_yaml(text: str) -> dict:
    """loops.yaml read by its indentation (it is prose in YAML's shape, not YAML: ``pods lost (pod-loss: ...)``): each
    loop's keys, a value's continuation lines joined, ``shows-as`` one level deeper; a flow list (``[0, 60]``) or a
    flow map (``{up: [110, 240], down: 600}``) of numbers read as such; comments dropped."""
    out: dict = {}
    cur = sub = None
    last: tuple | None = None
    for raw in text.splitlines():
        line = re.sub(r"\s+#.*$", "", raw) if not raw.lstrip().startswith("#") else ""
        if not line.strip():
            continue
        ind = len(line) - len(line.lstrip())
        m = re.match(r"^(\s*)([A-Za-z0-9_-]+):\s*(.*)$", line)
        if ind == 2 and m:
            cur = out.setdefault(m.group(2), {})
            sub, last = None, None
        elif ind == 4 and m and cur is not None:
            if m.group(3):
                cur[m.group(2)] = m.group(3)
                sub, last = None, (cur, m.group(2))
            else:
                sub = cur.setdefault(m.group(2), {})
                last = None
        elif ind == 6 and m and sub is not None:
            sub[m.group(2)] = m.group(3)
            last = (sub, m.group(2))
        elif last is not None:
            last[0][last[1]] += " " + line.strip()

    def value(v):
        if isinstance(v, dict):
            return {k: value(x) for k, x in v.items()}
        v = v.strip()
        if re.fullmatch(r"-?\d+(\.\d+)?", v):
            return float(v) if "." in v else int(v)
        if re.fullmatch(r"\[[-\d.,\s]+\]", v):
            return [float(x) for x in v[1:-1].split(",")]
        if re.fullmatch(r"\{[^{}]*\}", v):
            d = {}
            for k, x in re.findall(r"(\w+):\s*(\[[^\]]*\]|[-\d.]+)", v):
                d[k] = value(x)
            return d
        return v
    return {n: value(x) for n, x in out.items()}


# ---- the truth on a run's record

def family_match(fam: str, e: dict) -> bool:
    src, _, typ = fam.rpartition("/")
    return e.get("type") == typ and (src in ("", "*") or e.get("source") == src)


def _path(data: dict, path: str):
    cur = {"data": data}
    for p in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


def objects_of(truth: dict, e: dict, records_left: dict | None = None) -> list:
    """The true objects an event moves: ``[(KIND, KEY, STATE)]``."""
    ob = truth.get("objects") or {}
    if "records" in ob:
        k = (e.get("source"), e.get("type"), canonical(e.get("data") or {}))
        q = (records_left if records_left is not None else ob["records"]).get(k)
        if not q:
            return []
        return [tuple(x) for x in (q.pop(0) if records_left is not None else q[0])]
    out = []
    for kind, types in (ob.get("kinds") or {}).items():
        x = types.get(e.get("type"))
        if x:
            key = _path(e.get("data") or {}, x["key"])
            if key is not None:
                out.append((kind, str(key), x["state"]))
    return out


def on_record(truth: dict, world: list[dict], t0: float, t1: float, bins: int = 100) -> dict:
    """The truth laid on a run's own record (its world events, on their own clock), as ``dynscore.score`` reads it: a
    grid of ``bins`` from ``t0`` to ``t1``; each stock the true objects in its state at the end of each bin; each flow
    its events in each bin; each sink its objects so far; each decoy its reading held; the loops' times in record
    seconds."""
    step = max(1e-6, (t1 - t0) / bins)
    times = [t0 + (b + 1) * step for b in range(bins)]
    left = {k: [list(x) for x in v] for k, v in (truth["objects"].get("records") or {}).items()}
    state: dict = {}
    want = {(x["of"]["type"], x["of"]["state"]): s for s, x in truth["stocks"].items()}
    sink_want = {(x["of"]["type"], x["of"]["state"]): s for s, x in truth.get("sinks", {}).items()}
    level = {s: 0 for s in truth["stocks"]}
    sink = {s: 0 for s in truth.get("sinks", {})}
    lv = {s: [0.0] * bins for s in truth["stocks"]}
    sk = {s: [0.0] * bins for s in truth.get("sinks", {})}
    counts = {f: [0.0] * bins for f in truth["flows"]}
    decoy_pts = {d: [] for d in truth.get("decoys", {})}
    evs = sorted(world, key=lambda e: e["time"])
    k = 0
    for b, end in enumerate(times):
        while k < len(evs) and (evs[k]["time"] <= end or b == bins - 1):
            e = evs[k]
            k += 1
            if e["time"] < t0:
                continue
            for kind, key, st in objects_of(truth, e, left):
                old = state.get((kind, key))
                if old is not None and (kind, old) in want:
                    level[want[(kind, old)]] -= 1
                state[(kind, key)] = st
                if (kind, st) in want:
                    level[want[(kind, st)]] += 1
                if (kind, st) in sink_want and old != st:
                    sink[sink_want[(kind, st)]] += 1
            for f, x in truth["flows"].items():
                if any(family_match(fam, e) for fam in x["families"]):
                    counts[f][b] += 1
            for d, x in truth.get("decoys", {}).items():
                if family_match(x["family"], e):
                    v = (e.get("data") or {}).get(x.get("field", "value"))
                    if isinstance(v, int | float):
                        decoy_pts[d].append([e["time"], float(v)])
        for s in lv:
            lv[s][b] = float(level[s])
        for s in sk:
            sk[s][b] = float(sink[s])
    ts = truth.get("time_scale") or 1.0

    def scaled(v):
        return None if v is None else v * ts
    loops = {}
    for n, x in truth["loops"].items():
        loops[n] = {**x, "lag_s": scaled(x.get("lag_s")), "every_s": scaled(x.get("every_s")),
                    **({"lag_range": [scaled(a) for a in x["lag_range"]]} if x.get("lag_range") else {})}

    def depth():
        inner = {i for _, i in truth.get("cascades", [])}
        best = 1 if loops else 0
        for o in loops:
            if o in inner:
                continue
            dd, cur = 1, o
            while True:
                nxt = [i for a, i in truth.get("cascades", []) if a == cur]
                if not nxt:
                    break
                dd, cur = dd + 1, nxt[0]
            best = max(best, dd)
        return best
    decoys = {d: {"levels": _held(pts, times)} for d, pts in decoy_pts.items()}
    return {"t0": t0, "step": step, "bins": bins, "horizon": truth.get("horizon", 6),
            "stocks": {s: {**truth["stocks"][s], "levels": lv[s]} for s in lv},
            "sinks": {s: {**truth["sinks"][s], "levels": sk[s]} for s in sk},
            "flows": {f: {**truth["flows"][f], "counts": counts[f]} for f in counts},
            "loops": loops, "cascades": truth.get("cascades", []), "depth": depth(), "decoys": decoys}


def _held(points, times):
    pts = sorted(points)
    out, k, v = [], 0, None
    for t in times:
        while k < len(pts) and pts[k][0] < t:
            v = pts[k][1]
            k += 1
        out.append(v)
    return out
