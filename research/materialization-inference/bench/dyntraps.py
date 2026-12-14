"""The trap test of the joint score (docs/proposals/joint-structure-search.md, stage 2, section 15): on each dynamics
case and seed (``dyngen.py``), the TRUE structure against the same structure with one known mistake made, both scored
on held-out time (the bench's time split: everything fitted on the first 60% of the events, coded after it). A trap
*wins* when it scores at least as well as the truth (its bits no more than the truth's).

**The truth**: the answer key's materializations (``truth.jsonl``, keyed as ``key.json`` says); dyninfer's stocks and flows of
them (``structure.build``: what the layers below the loops make of the true materializations); the answer key's loops and
cascades (``dynamics.json``) mapped onto those stocks and flows by their series (``dynscore``: names never compared),
their setpoint handed down where the record hands it (``loops.handed_values``); each flow's drivers chosen on the
training record (``laws.drivers``) and each loop's actions oriented there (``loops.orient``). The materialization layer is
``projinfer.score.judge`` on the same events, as ``traps.py`` builds them.

**The traps**, every one that applies on each dataset:

    remove a stock          each stock that is not dormant (its flows' ends to the cloud, loops on it gone)
    remove a flow           each flow that is not dormant (its events left to their family's code)
    remove a loop           each loop (an inner loop's setpoint then a constant)
    add a decoy loop        the decoy (a reading nothing reads) as a second sensor of each controller with a loop
    flip a loop's sign      each loop
    wrong lag               each loop's sensor read at 0 when its lag is two bins or more, else 4 periods (and 4
                            bins at least) late
    merge two stocks        each two states of one materialization with a flow between them, one state
    split a stock           each state of a materialization cut in two by its objects' ids (for no reason)
    drop a cascade          each inner loop's setpoint a constant, not its outer loop's value
    remove a dormant stock  fulfil's held orders (with their retry loop)
    the wrong root          accounts: the requests' materialization alone, the customers' dropped
    a materialization re-keyed   the largest materialization a loop senses keyed by one of its attributes (a channel, a team)
    split by size           the largest materialization cut into two materializations of half its objects each
    per object              the materialization of fewest objects (a pool of agents, workers, instances; at most
                            ``PER_OBJECT``) as one stock per object and state (0 or 1 each), its flows and loops per
                            object: a discrete-event model of what the truth counts in aggregate
    wrong time scale        each trickle input (under ``TRICKLE`` events a bin on the training record) read over one
                            bin instead of four

Each is scored by the stage-1 score (``dynbits1.py``, frozen: the dynamics' bits alone, no materialization layer) and by the
joint score (``ergostat/numbers/dyninfer/bits.py``); the joint score's difference by the cone (``Scorer.delta``) is
checked against a full re-score on every trap.

    uv run python dyntraps.py [--suite dyn-tuning|dyn-heldout] [--size small] [--only CASE,...] [--b-loop B]
                              [--out FILE.json] [--detail]
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path[:0] = [str(HERE), str(REPO)]

import bench  # noqa: E402
import dynbits1  # noqa: E402
import dynscore  # noqa: E402
import traps as tp  # noqa: E402

from ergostat.numbers.dyninfer import bits as bt  # noqa: E402
from ergostat.numbers.dyninfer import laws, loops, structure  # noqa: E402
from ergostat.numbers.dyninfer.record import Record  # noqa: E402
from ergostat.numbers.dyninfer.structure import fam_name  # noqa: E402
from ergostat.numbers.projinfer import score as sc  # noqa: E402

KINDS = ("remove a stock", "remove a flow", "remove a loop", "add a decoy loop", "flip a loop's sign", "wrong lag",
         "merge two stocks", "split a stock", "drop a cascade", "remove a dormant stock", "the wrong root",
         "a materialization re-keyed", "split by size", "per object", "wrong time scale")
GATES = True              # the truth's laws may take the gated form (stage 3: ``laws.gates``); False: stage 2's
PER_OBJECT = 120          # the per-object trap is built on a materialization of at most this many objects (a pool)
TRICKLE = 0.5             # an input of fewer events a bin than this is a trickle


def _h(s: str) -> int:
    return int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)


# ---------------------------------------------------------------- the materializations, as rows per event


class Dataset:
    """One dataset: its events, the answer key, the true materializations as rows (event index -> [(kind, object, state,
    key paths)]), and the materialization layer's bits of any rows."""

    def __init__(self, d: Path):
        events, truth, key = bench.load(d)
        self.td = json.loads((d / "dynamics.json").read_text())
        self.events = events
        self.cut = float(events[max(0, int(len(events) * bench.CUT) - 1)]["time"])
        self.case = tp.Case(events, truth, key)
        self.key = key
        c = self.case
        self.idx = {e["id"]: i for i, e in enumerate(c.events)}
        self.rows = {i: [(T, str(O), S, c.kp(T, c.cls[i])) for T, O, S in of] for i, of in enumerate(c.of)}
        self.ref = sc.reference(self._entries(self.rows))
        self._pbits: dict = {}

    def _entries(self, rows: dict) -> list:
        c = self.case
        out = []
        for i in range(len(c.events)):
            got = rows.get(i) or []
            if not got:
                out.append(sc.entry(i, c.times[i], c.cls[i], vals=c.vals[i]))
            for k, o, _, key in got:
                out.append(sc.entry(i, c.times[i], c.cls[i], k, o, None, c.vals[i], key))
        return out

    def materializations(self, rows: dict) -> list[dict]:
        out: dict = {}
        for i, got in rows.items():
            eid = self.case.events[i]["id"]
            for k, o, s, _ in got:
                out.setdefault(k, {}).setdefault(eid, {})[o] = s
        return [{"name": k, "members": m} for k, m in out.items()]

    def materialization_bits(self, rows: dict, tag: str) -> float:
        if tag not in self._pbits:
            st = {i: [(k, o, key) for k, o, _, key in got] for i, got in rows.items()}
            j = sc.judge(self._entries(rows), tp.prior(self.case, st), self.ref)
            self._pbits[tag] = j["bits"]
        return self._pbits[tag]


# ---------------------------------------------------------------- the true structure


def truth_model(ds: Dataset, rows: dict, step: float) -> dict:
    """dyninfer's stocks and flows of the true materializations, the answer key's loops mapped onto them."""
    rec = Record(ds.events, ds.materializations(rows), ds.cut)
    m = structure.build(rec)
    m["record"] = rec
    got = {"stocks": {n: {"levels": s["series"].levels()} for n, s in m["stocks"].items()},
           "flows": {n: {"from": f["from"], "to": f["to"], "moves": [[t, q] for t, q in zip(f["times"], f["qty"])]
                         if f.get("qty") else list(f["times"])} for n, f in m["flows"].items()}}
    det = dynscore.score(ds.td, got, ds.cut)["detail"]
    inv_s = {t: n for n, t in det["stocks"].items()}
    inv_f = {t: n for n, t in det["flows"].items()}
    handed = loops.handed_values(rec, m["readings"])
    td = ds.td
    outer_of = {i: o for o, i in td.get("cascades", [])}
    is_outer = {o for o, _ in td.get("cascades", [])}
    L = {}
    for name, x in td["loops"].items():
        s = inv_s.get(x["sensor"])
        if s is None:
            continue
        valves = [] if name in is_outer else [inv_f[a[5:]] for a in x["acts_on"]
                                             if a.startswith("flow:") and a[5:] in inv_f]
        if name not in is_outer and not valves:
            continue
        lp = {"name": f"loop:{name}", "decides": x["decides"], "sensor": s,
              "sensor_lag": float(x.get("sensor_delay_s") or 0.0), "sign": int(x["sign"]), "valves": valves,
              "setpoint": x["setpoint"] if not isinstance(x["setpoint"], dict) else {"loop": f"loop:{outer_of[name]}"},
              "period_s": float(x["every_s"]), "inferred": False, **({"dormant": True} if x.get("dormant") else {})}
        if isinstance(lp["setpoint"], dict):
            o = td["loops"][outer_of[name]]["decides"]
            for (fi, pi), (fo, po) in handed.items():
                if fam_name(fi) == x["decides"] and fam_name(fo) == o:
                    lp["setpoint_from"] = {"family": fam_name(fo), "path": po, "handed_as": pi}
        L[lp["name"]] = lp
    for lp in L.values():                       # a setpoint handed by a loop that was not mapped: a constant
        if isinstance(lp["setpoint"], dict) and (lp["setpoint"]["loop"] not in L or not lp.get("setpoint_from")):
            lp["setpoint"] = None
            lp.pop("setpoint_from", None)
    for lp in L.values():                       # the gauge of a sum its controller logs is what it reads (decision 7)
        for n, r in m["readings"].items():
            of = (r.get("aux") or {}).get("of") or {s: 1.0 for s in r.get("sum") or ()}
            if fam_name(r["fam"]) == lp["decides"] and lp["sensor"] in of:
                lp["reads"] = {"gauge": n, "sum_of": dict(of)}
    m["loops"] = L
    laws.drivers(rec, m, step)
    from ergostat.numbers.dyninfer import claims
    for lp in L.values():                       # (each true loop's path, where the record shows its link: tested, never
        claims.closure(m, lp, step)             #  added for it, as ``laws._close`` once did)
    if GATES:
        laws.gates(rec, m, step)                # (a law's form: an outflow gated by a stock's emptiness, stage 3)
    loops.orient(rec, m, step)
    return m


# ---------------------------------------------------------------- the traps


def _clone(m: dict) -> dict:
    """A structure to change: its maps copied, each part a dict of its own (series and event lists shared)."""
    out = dict(m)
    for k in ("stocks", "flows", "loops", "readings"):
        out[k] = {n: dict(x) for n, x in (m.get(k) or {}).items()}
    for lp in out["loops"].values():
        lp["orient"] = dict(lp.get("orient") or {})
    return out


def _reselect(m: dict, flows: set, step: float) -> None:
    """The drivers of ``flows`` chosen again on what the changed structure has (the trap's best laws in its cone)."""
    if flows:
        laws.drivers(m["record"], m, step, only=set(flows))


def drop_stock(m: dict, s: str, step: float) -> dict:
    t = _clone(m)
    del t["stocks"][s]
    hit = set()
    for f in list(t["flows"]):
        x = t["flows"][f]
        if x["from"] == s:
            x["from"] = None
        if x["to"] == s:
            x["to"] = None
        if x["from"] is None and x["to"] is None:
            del t["flows"][f]
            continue
        if s in (x.get("drivers") or []):
            x["drivers"] = [d for d in x["drivers"] if d != s]
            hit.add(f)
        if (x.get("gate") or {}).get("stock") == s:
            x.pop("gate")
            hit.add(f)
    for r in t["readings"].values():
        if r.get("stock") == s:
            r["stock"] = None
        if s in (r.get("sum") or ()):
            r["sum"] = None
        if r.get("aux") and s in (r["aux"].get("of") or {}):
            r["aux"] = None
    _drop_loops(t, {n for n, lp in t["loops"].items() if lp["sensor"] == s
                    or (isinstance(lp["sensor"], list) and s in lp["sensor"])})
    for lp in t["loops"].values():
        lp["valves"] = [v for v in lp["valves"] if v in t["flows"]]
    _drop_loops(t, {n for n, lp in t["loops"].items() if not lp["valves"] and not _is_outer(t, n)})
    _reselect(t, hit, step)
    return t


def _is_outer(t: dict, name: str) -> bool:
    return any(isinstance(lp.get("setpoint"), dict) and lp["setpoint"].get("loop") == name for lp in t["loops"].values())


def _drop_loops(t: dict, names: set) -> None:
    for n in names:
        t["loops"].pop(n, None)
    for lp in t["loops"].values():
        if isinstance(lp.get("setpoint"), dict) and lp["setpoint"].get("loop") not in t["loops"]:
            lp["setpoint"] = None
            lp.pop("setpoint_from", None)


def drop_flow(m: dict, f: str) -> dict:
    t = _clone(m)
    del t["flows"][f]
    for lp in t["loops"].values():
        lp["valves"] = [v for v in lp["valves"] if v != f]
    _drop_loops(t, {n for n, lp in t["loops"].items() if not lp["valves"] and not _is_outer(t, n)})
    return t


def drop_loop(m: dict, name: str, step: float) -> dict:
    t = _clone(m)
    valves = set(t["loops"][name].get("valves") or [])
    _drop_loops(t, {name})
    _reselect(t, valves, step)
    return t


def decoy_loop(m: dict, decoy: str, ctrl: str, step: float) -> dict | None:
    """A second loop on a controller, its sensor the decoy (a series no stock explains), its lag the controller's own
    loop's, its sign the one the decoy's training record fits best, its valves the controller's."""
    t = _clone(m)
    own = [lp for lp in t["loops"].values() if lp["decides"] == ctrl]
    if not own or decoy not in t["readings"]:
        return None
    base = own[0]
    rec = t["record"]
    r = t["readings"][decoy]
    e_true = bt.Scorer(rec, step).error(t, base)[0]
    pts = [(tt, v) for tt, v in zip(r["held"].times, r["held"].vals) if tt <= rec.cut]
    sign = 1 if _corr([v for _, v in pts], [base["sign"] * e_true(tt) for tt, _ in pts]) >= 0 else -1
    name = f"loop:decoy:{decoy}"
    t["loops"][name] = {"name": name, "decides": ctrl, "sensor": f"series:{decoy}",
                        "sensor_lag": base.get("sensor_lag", 0.0), "sign": sign, "valves": list(base["valves"]),
                        "setpoint": None, "inferred": True, "orient": {}}
    loops.orient(rec, {"loops": {name: t["loops"][name]}, "readings": t["readings"], "stocks": t["stocks"],
                       "flows": t["flows"]}, step)
    return t


def _corr(a, b):
    from ergostat.numbers.dyninfer import stats
    return stats.corr(a, b)


def flip_sign(m: dict, name: str) -> dict:
    t = _clone(m)
    t["loops"][name]["sign"] = -t["loops"][name]["sign"]
    return t


def wrong_lag(m: dict, name: str, step: float) -> dict:
    t = _clone(m)
    lp = t["loops"][name]
    lag = float(lp.get("sensor_lag") or 0.0)
    lp["sensor_lag"] = 0.0 if lag >= 2 * step else lag + max(4 * float(lp.get("period_s") or step), 4 * step)
    return t


def drop_cascade(m: dict, name: str) -> dict:
    t = _clone(m)
    lp = t["loops"][name]
    lp["setpoint"] = None
    lp.pop("setpoint_from", None)
    return t


# --- traps that change the materializations: the stocks and flows built again on them, the loops carried over by name


def rebuild(ds: Dataset, m: dict, rows: dict, step: float, smap, tag: str) -> dict:
    """The structure on other materializations: stocks and flows built again (``structure.build``), each loop's sensor and
    valves carried to what ``smap`` (materialization, state) -> [(materialization, state)] makes of them (a stock cut in two is
    read as the sum of its halves), the drivers chosen again on the new structure."""
    rec = Record(ds.events, ds.materializations(rows), ds.cut)
    t = structure.build(rec)
    t["record"] = rec
    by_name = {}
    for p in rec.materializations:
        for s in p["states"]:
            by_name[f"{p['name']}:{s}"] = (p["name"], s)

    def stock_to(n: str) -> list[str]:
        x = m["stocks"].get(n)
        if x is None:
            return []
        if x["kind"] != "count":
            return [n] if n in t["stocks"] else []
        p, s = x["of"]["materialization"], x["of"]["states"][0]
        return [f"{q}:{r}" for q, r in smap(p, s) if f"{q}:{r}" in t["stocks"]]

    def flow_to(f: str) -> list[str]:
        x = m["flows"][f]
        if x.get("kind") != "count":
            return [f] if f in t["flows"] else []
        p = x["materialization"]
        a, b = f[len(p) + 1:].split("->", 1)
        out = []
        for q, b2 in smap(p, b):
            for q2, a2 in ([(q, "(new)")] if a == "(new)" else smap(p, a)):
                if q2 == q and f"{q}:{a2}->{b2}" in t["flows"]:
                    out.append(f"{q}:{a2}->{b2}")
        return out
    L = {}
    for n, lp in m["loops"].items():
        sens = stock_to(lp["sensor"]) if isinstance(lp["sensor"], str) else []
        if not sens:
            continue
        valves = [v for f in lp["valves"] for v in flow_to(f)]
        if lp["valves"] and not valves:
            continue
        x = dict(lp)
        x["sensor"] = sens[0] if len(sens) == 1 else sens
        x["valves"] = valves
        x["orient"] = {}
        L[n] = x
    t["loops"] = L
    _drop_loops(t, set())
    new = set()                                 # a flow the change left as it was keeps its drivers (carried over):
    for f, x in t["flows"].items():             # only the flows it made are chosen again (the cone)
        y = m["flows"].get(f)
        if y is None or y.get("drivers") is None:
            new.add(f)
            continue
        x["drivers"] = [d2 for d in y["drivers"] for d2 in stock_to(d) if d2 != x["from"]]
    laws.drivers(rec, t, step, only=new)
    for f, x in t["flows"].items():             # (a gate carried over where its stock is; chosen again where new)
        y = m["flows"].get(f)
        if f not in new and y is not None and y.get("gate"):
            to = stock_to(y["gate"]["stock"])
            if to:
                x["gate"] = dict(y["gate"], stock=to[0])
    if GATES:
        laws.gates(rec, t, step, only=new)
    loops.orient(rec, t, step)
    t["materialization_bits"] = ds.materialization_bits(rows, tag)
    return t


def merge_rows(rows: dict, kind: str, a: str, b: str) -> dict:
    ab = f"{a}+{b}"
    return {i: [(k, o, ab if k == kind and s in (a, b) else s, key) for k, o, s, key in got] for i, got in rows.items()}


def split_rows(rows: dict, kind: str, s0: str) -> dict:
    return {i: [(k, o, f"{s}#{_h(o) % 2}" if k == kind and s == s0 else s, key) for k, o, s, key in got]
            for i, got in rows.items()}


def size_rows(rows: dict, kind: str) -> dict:
    return {i: [(f"{k}#{'ab'[_h(o) % 2]}" if k == kind else k, o, s, key) for k, o, s, key in got]
            for i, got in rows.items()}


def rekey_rows(ds: Dataset, rows: dict, kind: str, attr: str) -> dict:
    c = ds.case
    return {i: [(k, str(c.vals[i].get(attr, "?")) if k == kind else o, s, (attr,) if k == kind else key)
                for k, o, s, key in got] for i, got in rows.items()}


def object_rows(rows: dict, kind: str) -> dict:
    return {i: [(k, o, f"{s}@{o}" if k == kind else s, key) for k, o, s, key in got] for i, got in rows.items()}


def time_scale(m: dict, f: str) -> dict:
    t = _clone(m)
    t["flows"][f]["window"] = 1
    return t


def root_rows(rows: dict, keep: str) -> dict:
    return {i: [r for r in got if r[0] == keep] for i, got in rows.items()}


def traps(ds: Dataset, m: dict, step: float, case: str = ""):
    """``(kind, label, structure)`` for every trap that applies to this dataset."""
    rows = ds.rows
    dorm = {s for s, x in m["stocks"].items() if x.get("dormant")}
    for s in m["stocks"]:
        if s not in dorm:
            yield "remove a stock", s, drop_stock(m, s, step)
    quiet = bt.Scorer(m["record"], step).prior(m, {})["quiet"]
    for f, x in m["flows"].items():
        if x["from"] not in dorm and x["to"] not in dorm and f not in quiet:   # (exercised.py: never a removal)
            yield "remove a flow", f, drop_flow(m, f)
    for n, lp in m["loops"].items():
        if lp.get("dormant") or (isinstance(lp["sensor"], str) and lp["sensor"] in dorm):
            continue                    # (dormant: the record does not exercise it; never changed, exercised.py)
        yield "remove a loop", n, drop_loop(m, n, step)
        yield "flip a loop's sign", n, flip_sign(m, n)
        yield "wrong lag", n, wrong_lag(m, n, step)
        if isinstance(lp.get("setpoint"), dict):
            yield "drop a cascade", n, drop_cascade(m, n)
    sc0 = bt.Scorer(m["record"], step)
    for f, x in m["flows"].items():
        if x["from"] is None and f not in quiet:
            c, _ = sc0._counts(x)
            if 0 < sum(c[sc0.lo:sc0.ntrain]) / max(1, sc0.ntrain - sc0.lo) < TRICKLE:
                yield "wrong time scale", f, time_scale(m, f)
    ctrls = sorted({lp["decides"] for lp in m["loops"].values() if not lp.get("dormant")})
    for d, x in ds.td.get("decoys", {}).items():
        for r in [n for n, r in m["readings"].items() if fam_name(r["fam"]) == x["source"]
                  and not r["path"].startswith("meta.")]:
            for c in ctrls:
                t = decoy_loop(m, r, c, step)
                if t is not None:
                    yield "add a decoy loop", f"{r} -> {c}", t
    for s in sorted(dorm):
        yield "remove a dormant stock", s, drop_stock(m, s, step)
    rec = m["record"]
    ident = lambda p, s: [(p, s)]                       # noqa: E731
    for p in rec.materializations:
        name = p["name"]
        live = [s for s in p["live"] if f"{name}:{s}" in m["stocks"] and f"{name}:{s}" not in dorm]
        pairs = {(f[len(name) + 1:].split("->")[0], f[len(name) + 1:].split("->")[1]) for f, x in m["flows"].items()
                 if x.get("materialization") == name}
        for a, b in sorted(pairs):
            if a in live and b in live:
                sm = (lambda q, s, a=a, b=b, name=name: [(q, f"{a}+{b}")] if q == name and s in (a, b) else [(q, s)])
                yield ("merge two stocks", f"{name}:{a}+{b}",
                       rebuild(ds, m, merge_rows(rows, name, a, b), step, sm, f"merge {name} {a} {b}"))
        for s in live:
            sm = (lambda q, st, s=s, name=name: [(q, f"{s}#0"), (q, f"{s}#1")] if q == name and st == s else [(q, st)])
            yield "split a stock", f"{name}:{s}", rebuild(ds, m, split_rows(rows, name, s), step, sm,
                                                          f"split {name} {s}")
    sizes = Counter(r[0] for got in rows.values() for r in got)
    sensed = {m["stocks"][lp["sensor"]]["of"].get("materialization") for lp in m["loops"].values()
              if isinstance(lp["sensor"], str) and lp["sensor"] in m["stocks"]}
    sensed.discard(None)
    if ds.case.key.get("types") and sizes:
        if sensed:
            big = max(sensed, key=lambda k: sizes.get(k, 0))
            attrs = (ds.key["types"].get(big) or {}).get("attributes") or []
            if attrs:
                yield ("a materialization re-keyed", f"{big} by {attrs[0]}",
                       rebuild(ds, m, rekey_rows(ds, rows, big, attrs[0]), step, ident, f"rekey {big}"))
        big = max(sizes, key=sizes.get)
        sm = (lambda q, s, big=big: [(f"{q}#a", s), (f"{q}#b", s)] if q == big else [(q, s)])
        yield "split by size", big, rebuild(ds, m, size_rows(rows, big), step, sm, f"size {big}")
        objs: dict = {}
        for got in rows.values():
            for k, o, _, _ in got:
                objs.setdefault(k, set()).add(o)
        pools = [k for k, os_ in objs.items() if 3 <= len(os_) <= PER_OBJECT]
        if pools:
            k = min(pools, key=lambda k: len(objs[k]))
            sm = (lambda q, s, k=k, os_=sorted(objs[k]): [(q, f"{s}@{o}") for o in os_] if q == k else [(q, s)])
            yield "per object", f"{k} ({len(objs[k])} objects)", rebuild(ds, m, object_rows(rows, k), step, sm,
                                                                         f"objects {k}")
        if case == "accounts":            # (the wrong root is that case's: its largest materialization is not the system)
            yield "the wrong root", big, rebuild(ds, m, root_rows(rows, big), step, ident, f"root {big}")


# ---------------------------------------------------------------- scoring


def _regulating(model: dict, got: dict) -> tuple[int, int]:
    """The loops discounted ``b_loop`` (they regulate) and those discounted ``b_cascade`` (their outer loop does too)."""
    pol = got.get("closed") or {}
    loops_ = model.get("loops") or {}
    n = sum(1 for v in pol.values() if v == -1)
    c = sum(1 for k, lp in loops_.items() if pol.get(k) == -1 and isinstance(lp.get("setpoint"), dict)
            and pol.get(lp["setpoint"].get("loop")) == -1)
    return n, c


def sweep(rows: list[dict], b_loop: float, values=(0, 8, 16, 24, 32, 48, 64)) -> str:
    """The trap wins at other values of ``b_loop`` (the prior is linear in it: each regulating loop the trap has
    beyond the truth's takes ``b_loop`` more off its bits)."""
    out = ["| b_loop | " + " | ".join(str(v) for v in values) + " |", "|---|" + "---:|" * len(values)]
    for k in [*KINDS, "all"]:
        rs = [r for r in rows if r["kind"] == k or k == "all"]
        if not rs:
            continue
        cells = [str(sum(r["new"] - (v - b_loop) * r["d_loops"] <= 0 for r in rs)) for v in values]
        out.append(f"| {k} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def _old(model: dict, rec) -> float:
    """The stage-1 score: a sum sensor (a stock cut in two) read as its first part, which is all it can read."""
    m = dict(model)
    m["loops"] = {n: dict(lp, sensor=lp["sensor"][0] if isinstance(lp["sensor"], list) else lp["sensor"])
                  for n, lp in (model.get("loops") or {}).items()}
    old_cut = rec.cut
    try:
        return dynbits1.score(model.get("record") or rec, m)["total"]
    finally:
        rec.cut = old_cut


def run(suite: str, size: str, data: Path, only: str | None, b_loop: float | None, detail: bool) -> list[dict]:
    out = []
    for kind, case, seed in bench.datasets(suite):
        if only and case not in only.split(","):
            continue
        d = bench.make_one(data, size, kind, case, seed)
        ds = Dataset(d)
        t0 = time.perf_counter()
        rec0 = Record(ds.events, ds.materializations(ds.rows), ds.cut)
        step = bt.step_for(rec0)
        m = truth_model(ds, ds.rows, step)
        m["materialization_bits"] = ds.materialization_bits(ds.rows, "truth")
        sc_ = bt.Scorer(m["record"], step, b_loop=bt.B_LOOP if b_loop is None else b_loop)
        base = sc_.score(m)
        old_base = _old(m, m["record"])
        base_reg = _regulating(m, base)
        name = bench.ds_name(kind, case, seed)
        print(f"{name}: truth {base['total']:.1f} bits (stage 1 {old_base:.1f}); {len(m['stocks'])} stocks, "
              f"{len(m['flows'])} flows, {len(m['loops'])} loops ({time.perf_counter() - t0:.1f}s)", file=sys.stderr)
        for kd, label, t in traps(ds, m, step, case):
            t.setdefault("materialization_bits", m["materialization_bits"])
            a = time.perf_counter()
            dl = sc_.delta(m, t)
            b = time.perf_counter()
            full = bt.Scorer(m["record"], step, b_loop=sc_.b_loop).score(t)["total"] - base["total"]
            c = time.perf_counter()
            old = _old(t, m["record"]) - old_base
            reg = _regulating(t, dl["new"])
            row = {"dataset": name, "case": case, "seed": seed, "kind": kd, "trap": label,
                   "d_loops": reg[0] - base_reg[0], "d_cascades": reg[1] - base_reg[1],
                   "new": round(full, 2), "old": round(old, 2), "delta": dl["delta"],
                   "delta_ok": abs(dl["delta"] - full) <= 1e-6 * max(1.0, abs(base["total"])) + 1e-3,
                   "recomputed": dl["recomputed"], "parts": dl["parts"],
                   "t_delta": round(b - a, 3), "t_full": round(c - b, 3)}
            if detail:
                bn, tn = base["parts"], dl["new"]["parts"]
                ch = {k: round(tn.get(k, 0.0) - bn.get(k, 0.0), 1) for k in set(bn) | set(tn)
                      if abs(tn.get(k, 0.0) - bn.get(k, 0.0)) > 0.5}
                row["why"] = dict(sorted(ch.items(), key=lambda kv: kv[1])[:4] + sorted(ch.items(), key=lambda kv: kv[1])[-4:])
                row["why_layers"] = {k: round(dl["new"]["by_layer"][k] - base["by_layer"][k], 1)
                                     for k in base["by_layer"] if abs(dl["new"]["by_layer"][k] - base["by_layer"][k]) > 0.05}
                row["why_layers"]["materializations"] = round(dl["new"]["materializations"] - base["materializations"], 1)
                row["why_layers"]["extremes"] = dl["new"]["extremes"]["bits"] - base["extremes"]["bits"]
            out.append(row)
            print(f"  {kd:22} {label[:60]:60} new {full:+9.1f} old {old:+9.1f}"
                  + (f"  {row.get('why_layers')}" if detail else ""), file=sys.stderr)
    return out


def table(rows: list[dict]) -> str:
    """Per trap kind: how often it scores at least as well as the truth, stage 1 and the joint score."""
    lines = ["| trap | trials | stage 1 wins | joint wins | joint margin (median bits) |", "|---|---:|---:|---:|---:|"]
    for k in KINDS:
        rs = [r for r in rows if r["kind"] == k]
        if not rs:
            continue
        med = sorted(r["new"] for r in rs)[len(rs) // 2]
        lines.append(f"| {k} | {len(rs)} | {sum(r['old'] <= 0 for r in rs)} | {sum(r['new'] <= 0 for r in rs)} | "
                     f"{med:+.0f} |")
    lines.append(f"| **all** | {len(rows)} | {sum(r['old'] <= 0 for r in rows)} | {sum(r['new'] <= 0 for r in rows)} | |")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--suite", default="dyn-tuning", choices=["dyn-tuning", "dyn-heldout"])
    ap.add_argument("--size", default="small", choices=list(bench.SIZES))
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--only", default=None)
    ap.add_argument("--b-loop", dest="b_loop", type=float, default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--detail", action="store_true")
    ap.add_argument("--no-gates", dest="gates", action="store_false",
                    help="the laws without the gated form (stage 2's score as it was)")
    a = ap.parse_args(argv)
    global GATES
    GATES = a.gates
    rows = run(a.suite, a.size, Path(a.data), a.only, a.b_loop, a.detail)
    print(table(rows))
    print("\ntrap wins at other b_loop (the prior is linear in it):\n" + sweep(rows, bt.B_LOOP if a.b_loop is None
                                                                               else a.b_loop))
    wins = [r for r in rows if r["new"] <= 0]
    for r in wins:
        print(f"wins: {r['dataset']} {r['kind']} {r['trap']}: {r['new']:+.1f} bits {r.get('why_layers', '')}")
    bad = [r for r in rows if not r["delta_ok"]]
    print(f"\ndelta by the cone equals the full re-score on {len(rows) - len(bad)} of {len(rows)} traps"
          + (f"; not: {[(r['dataset'], r['trap'], r['delta'], r['new']) for r in bad]}" if bad else ""))
    if rows:
        td = sum(r["t_delta"] for r in rows)
        tf = sum(r["t_full"] for r in rows)
        print(f"time: delta {td:.1f}s, full {tf:.1f}s; parts re-scored by delta {sum(r['recomputed'] for r in rows)} "
              f"of {sum(r['parts'] for r in rows)}")
    if a.out:
        Path(a.out).write_text(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
