"""The moves of the joint structure search (docs/proposals/joint-structure-search.md section 7), each a ``Change``:
what it is (``kind``), its size (``part``, ``loop`` or ``structure``), the layer it changes (``materializations``, whose
change the layers above are built on again, or ``dynamics``, a change of the built structure), what it touches (two
changes touching one thing are not made together: a population's crossover), and how it is applied.

**Part edits**: re-key a materialization, split or merge materializations by key evidence, add a materialization (a kind of object
its keys show), merge two states; remove a stock, add a stock (a sum of a field its objects carry), remove a flow, add
or remove a law's driver, gate a law (the form that takes as much as is there, or only while a stock is empty), a
flow's time scale. **Whole loops**: add, remove, flip, re-lag, and replace (one compound move: "B supersedes A", the
system with B instead of A). **Structure**: nest a loop under another as a cascade (the outer's decision its
setpoint), un-nest; aggregate a per-object materialization (one state an object) into counts; re-root (a materialization's events
keyed by another object, its old key's materialization kept or not).

**Never changed** (the owner's rules): the owner's declared structure (a declared materialization, and the stocks and flows
of it); a dormant stock, its flows and loops, and a flow the held-out record never moves (``numbers/exercised.py``:
never a removal); a key the key of another materialization (a key is one materialization's: the same field set on other kinds
of event is allowed). An event stays in at least one materialization when it was in one."""

from __future__ import annotations

from .. import laws
from .. import loops as lps
from . import materializations as pj


class Change:
    layer = "dynamics"
    kind = "change"
    size = "part"
    cost = "modify"          # its class in the change pipeline's costs (``changepipe.COSTS``): what it costs to write

    def price(self) -> float:
        """What writing it costs, in the change pipeline's points (additive 1, modify 2, split, merge and re-key 3,
        delete 5): a move must save ``schedule.EPS`` bits a point to be taken."""
        from ...changepipe import COSTS
        return float(COSTS.get(self.cost, 2.0))

    def __init__(self, **kw):
        self.kw = kw

    def label(self) -> str:
        return f"{self.kind}: " + ", ".join(f"{k}={_short(v)}" for k, v in self.kw.items() if not k.startswith("_"))

    def touches(self) -> set:
        return {self.kw.get("target") or self.label()}

    def keys(self) -> list:
        return list(self.kw.get("_keys") or [])

    def to_dict(self) -> dict:
        return {"kind": self.kind, "size": self.size, "layer": self.layer,
                **{k: v for k, v in self.kw.items() if not k.startswith("_")}}

    def apply(self, m: dict, ctx) -> bool | None:          # a dynamics change: m in place; False: no longer applies
        raise NotImplementedError

    def apply_materializations(self, projs: list[dict], ctx) -> list[dict] | None:
        raise NotImplementedError

    def __repr__(self) -> str:
        return self.label()


def _short(v) -> str:
    s = str(v)
    return s if len(s) <= 60 else s[:57] + "..."


# ---------------------------------------------------------------- guards


def declared_part(m: dict, ctx, stock: str | None = None, flow: str | None = None) -> bool:
    """A stock or flow of a materialization the owner declared (never changed by the search)."""
    if not ctx.declared:
        return False
    if stock is not None:
        x = m["stocks"].get(stock) or {}
        return (x.get("of") or {}).get("materialization") in ctx.declared
    x = m["flows"].get(flow) or {}
    return x.get("materialization") in ctx.declared


def exempt_stock(m: dict, s: str, ctx) -> bool:
    x = m["stocks"].get(s)
    return x is None or bool(x.get("dormant")) or declared_part(m, ctx, stock=s)


def exempt_flow(m: dict, f: str, ctx) -> bool:
    x = m["flows"].get(f)
    if x is None or declared_part(m, ctx, flow=f):
        return True
    dorm = {s for s, y in m["stocks"].items() if y.get("dormant")}
    return x["from"] in dorm or x["to"] in dorm or not ctx.scorer.exercised(x)


# ---------------------------------------------------------------- materializations


def _named(projs: list[dict], name: str) -> dict | None:
    return next((p for p in projs if p["name"] == name), None)


def _key_free(projs: list[dict], spec: dict, ctx, but: str | None = None) -> bool:
    """The owner's rule: a key (a field on a kind of event) is the key of at most one materialization."""
    mine = set(spec["key"].items())
    for p in projs:
        if p["name"] == but or p["name"] == spec["name"]:
            continue
        if mine & pj.keys_of(p, ctx.ev):
            return False
    return True


class AddMaterialization(Change):
    """A kind of object its keys show (fields grouped by their values' overlap), as a materialization beside the others."""
    layer, kind, size = "materializations", "add a materialization", "part"
    cost = "additive"

    def touches(self):
        return {f"materialization:{self.kw['spec']['name']}"} | {f"key:{f}:{p}" for f, p in self.kw["spec"]["key"].items()}

    def keys(self):
        return list(self.kw["spec"]["key"].items())

    def apply_materializations(self, projs, ctx):
        spec = self.kw["spec"]
        if _named(projs, spec["name"]) or not _key_free(projs, spec, ctx):
            return None
        return projs + [dict(spec)]


class Rekey(Change):
    """A materialization's events keyed by another object (re-root, when the materialization is the one the model is about:
    requests to customers): the spec replaces it (``keep``: the old one kept beside it)."""
    layer, kind, size = "materializations", "re-key a materialization", "structure"
    cost = "rekey"

    def touches(self):
        return {f"materialization:{self.kw['target']}"}

    def keys(self):
        return list(self.kw["spec"]["key"].items())

    def apply_materializations(self, projs, ctx):
        old = _named(projs, self.kw["target"])
        spec = self.kw["spec"]
        if old is None or old.get("declared") or not _key_free(projs, spec, ctx, but=old["name"]):
            return None
        return [p for p in projs if p["name"] != old["name"]] + [dict(spec)]


class SplitMaterialization(Change):
    """A materialization whose families' objects never meet (key evidence: their key values do not overlap) cut into one
    materialization a group of families."""
    layer, kind, size = "materializations", "split a materialization", "part"
    cost = "split"

    def touches(self):
        return {f"materialization:{self.kw['target']}"}

    def apply_materializations(self, projs, ctx):
        old = _named(projs, self.kw["target"])
        if old is None or old.get("declared"):
            return None
        spec = pj.derive(old, ctx.ev)
        if spec is None:
            return None
        out = [p for p in projs if p["name"] != old["name"]]
        for i, fams in enumerate(self.kw["parts"]):
            out.append({**spec, "name": f"{old['name']}#{i + 1}", "key": {f: spec["key"][f] for f in fams
                                                                          if f in spec["key"]},
                        "states": {f: s for f, s in (spec.get("states") or {}).items() if f in fams}})
        return out


class MergeMaterializations(Change):
    """Two materializations whose objects are one another's (their keys' values overlap) as one."""
    layer, kind, size = "materializations", "merge materializations", "part"
    cost = "merge"

    def touches(self):
        return {f"materialization:{self.kw['a']}", f"materialization:{self.kw['b']}"}

    def apply_materializations(self, projs, ctx):
        a, b = _named(projs, self.kw["a"]), _named(projs, self.kw["b"])
        if a is None or b is None or a.get("declared") or b.get("declared"):
            return None
        sa, sb = pj.derive(a, ctx.ev), pj.derive(b, ctx.ev)
        if sa is None or sb is None or set(sa["key"]) & set(sb["key"]):
            return None
        spec = {**sa, "name": f"{a['name']}+{b['name']}", "key": {**sa["key"], **sb["key"]},
                "states": {**(sa.get("states") or {}), **(sb.get("states") or {})}, "rule": "type"}
        return [p for p in projs if p["name"] not in (a["name"], b["name"])] + [spec]


class MergeStates(Change):
    """Two states of a materialization as one (an object's two states that only differ by an attribute)."""
    layer, kind, size = "materializations", "merge two states", "part"
    cost = "merge"

    def touches(self):
        return {f"materialization:{self.kw['target']}"}

    def apply_materializations(self, projs, ctx):
        p = _named(projs, self.kw["target"])
        if p is None or p.get("declared"):
            return None
        ab = f"{self.kw['a']}+{self.kw['b']}"
        ren = dict(p.get("rename") or {})
        ren.update({self.kw["a"]: ab, self.kw["b"]: ab})
        q = dict(p, rename=ren)
        if not pj.is_spec(q):
            q["_sig"] = f"{p.get('_sig', '')}|{sorted(ren.items())}"
        return [q if x is p else x for x in projs]


class Aggregate(Change):
    """A per-object materialization (each state one object's: a discrete-event model) as counts: its states its kinds of
    event, every object counted in the state its last event put it in."""
    layer, kind, size = "materializations", "aggregate per object", "structure"
    cost = "merge"

    def touches(self):
        return {f"materialization:{self.kw['target']}"}

    def apply_materializations(self, projs, ctx):
        p = _named(projs, self.kw["target"])
        if p is None or p.get("declared"):
            return None
        kp = pj.key_paths(p, ctx.ev)
        if not kp:
            return None
        spec = {"name": p["name"], "key": kp, "rule": "type", "states": {}, "inferred": True, "from": p["name"]}
        return [spec if x is p else x for x in projs]


class DropMaterialization(Change):
    """A materialization the search may take out (never the owner's, never one whose events no other materialization holds)."""
    layer, kind, size = "materializations", "remove a materialization", "part"
    cost = "delete"

    def touches(self):
        return {f"materialization:{self.kw['target']}"}

    def apply_materializations(self, projs, ctx):
        p = _named(projs, self.kw["target"])
        if p is None or p.get("declared"):
            return None
        rest = [x for x in projs if x is not p]
        held = set()
        for x in rest:
            held |= set(pj.members(x, ctx.ev))
        if any(e not in held for e in pj.members(p, ctx.ev)):
            return None                     # (an event stays in at least one materialization)
        return rest


# ---------------------------------------------------------------- stocks and flows


def _reselect(m: dict, ctx, flows: set) -> None:
    if flows:
        laws.drivers(m["record"], m, ctx.step, only=set(flows))


def _drop_loops(m: dict, names: set) -> None:
    for n in names:
        m["loops"].pop(n, None)
    for lp in m["loops"].values():
        if isinstance(lp.get("setpoint"), dict) and lp["setpoint"].get("loop") not in m["loops"]:
            lp["setpoint"] = None
            lp.pop("setpoint_from", None)


def _is_outer(m: dict, name: str) -> bool:
    return any(isinstance(lp.get("setpoint"), dict) and lp["setpoint"].get("loop") == name
               for lp in m["loops"].values())


class RemoveStock(Change):
    kind, size = "remove a stock", "part"
    cost = "delete"

    def touches(self):
        return {f"stock:{self.kw['target']}"}

    def apply(self, m, ctx):
        s = self.kw["target"]
        if s not in m["stocks"] or exempt_stock(m, s, ctx):
            return False
        del m["stocks"][s]
        hit = set()
        for f in list(m["flows"]):
            x = m["flows"][f]
            if x["from"] == s:
                x["from"] = None
            if x["to"] == s:
                x["to"] = None
            if x["from"] is None and x["to"] is None:
                del m["flows"][f]
                continue
            if s in (x.get("drivers") or []):
                x["drivers"] = [d for d in x["drivers"] if d != s]
                hit.add(f)
            if (x.get("gate") or {}).get("stock") == s:
                x = m["flows"][f] = dict(x)
                x.pop("gate")
                hit.add(f)
        for n, r in list(m["readings"].items()):
            if r.get("stock") == s or s in (r.get("sum") or ()) or (r.get("aux") and s in (r["aux"].get("of") or {})):
                r = m["readings"][n] = dict(r)
                if r.get("stock") == s:
                    r["stock"] = None
                if s in (r.get("sum") or ()):
                    r["sum"] = None
                if r.get("aux") and s in (r["aux"].get("of") or {}):
                    r["aux"] = None
        _drop_loops(m, {n for n, lp in m["loops"].items() if lp["sensor"] == s
                        or (isinstance(lp["sensor"], list) and s in lp["sensor"])})
        for lp in m["loops"].values():
            lp["valves"] = [v for v in lp["valves"] if v in m["flows"]]
        _drop_loops(m, {n for n, lp in m["loops"].items() if not lp["valves"] and not _is_outer(m, n)})
        _reselect(m, ctx, hit)
        return True


class RemoveFlow(Change):
    kind, size = "remove a flow", "part"
    cost = "delete"

    def touches(self):
        return {f"flow:{self.kw['target']}"}

    def apply(self, m, ctx):
        f = self.kw["target"]
        if f not in m["flows"] or exempt_flow(m, f, ctx):
            return False
        del m["flows"][f]
        for lp in m["loops"].values():
            lp["valves"] = [v for v in lp["valves"] if v != f]
        _drop_loops(m, {n for n, lp in m["loops"].items() if not lp["valves"] and not _is_outer(m, n)})
        return True


class AddSumStock(Change):
    """A stock that is a sum of a field its objects carry (units on open orders), over its materialization's live states,
    with its flows in and out (from and to the cloud)."""
    kind, size = "add a stock (a sum)", "part"
    cost = "additive"

    def touches(self):
        return {f"stock:q:{self.kw['materialization']}:{self.kw['path']}"}

    def apply(self, m, ctx):
        from ..record import Series
        rec = m["record"]
        p = next((p for p in rec.materializations if p["name"] == self.kw["materialization"]), None)
        name = f"q:{self.kw['materialization']}:{self.kw['path']}"
        if p is None or name in m["stocks"] or not p.get("live"):
            return False
        path = self.kw["path"]
        se, ins, outs = Series(), [], []
        for xs in p["objects"].values():
            val = next((rec.nums.get(e, {}).get(path) for _, _, e in xs if rec.nums.get(e, {}).get(path) is not None),
                       None)
            if val is None:
                continue
            inside = False
            for t, s, e in xs:
                now = s in p["live"]
                if now and not inside:
                    ins.append((t, val, e))
                elif inside and not now:
                    outs.append((t, val, e))
                inside = now
        if not ins:
            return False
        for t, v, _ in ins:
            se.add(t, v)
        for t, v, _ in outs:
            se.add(t, -v)
        m["stocks"][name] = {"kind": "quantity", "series": se, "unit": path, "inferred": True,
                             "of": {"materialization": p["name"], "states": list(p["live"]), "sum": path}}
        for tag, xs, a, b in (("in", ins, None, name), ("out", outs, name, None)):
            if xs:
                fams: dict = {}
                for _, _, e in xs:
                    fams[rec.fam[e]] = fams.get(rec.fam[e], 0) + 1
                m["flows"][f"{name}:{tag}"] = {"kind": "quantity", "from": a, "to": b, "times": [t for t, _, _ in xs],
                                               "qty": [v for _, v, _ in xs], "fams": fams,
                                               "eids": [e for _, _, e in xs], "inferred": True}
        _reselect(m, ctx, {f"{name}:out"} & set(m["flows"]))
        return True


class Driver(Change):
    """A stock a flow's law reads (``add``) or no longer reads."""
    kind, size = "a law's driver", "part"
    cost = "modify"

    def touches(self):
        return {f"law:{self.kw['flow']}"}

    def apply(self, m, ctx):
        x = m["flows"].get(self.kw["flow"])
        s = self.kw["stock"]
        if x is None or exempt_flow(m, self.kw["flow"], ctx) or s not in m["stocks"] or s == x["from"]:
            return False
        ds = list(x.get("drivers") or [])
        if self.kw["add"]:
            if s in ds or x["from"] is None:
                return False
            ds.append(s)
        else:
            if s not in ds:
                return False
            ds.remove(s)
        x["drivers"] = ds
        return True


class Gate(Change):
    """A law's form (``laws.gates``): an outflow that takes what is there only while a stock is stocked, or only while
    it is empty (backorders while the shelf is empty); ``gate`` None takes a gate off."""
    kind, size = "a law's form", "part"
    cost = "modify"

    def touches(self):
        return {f"law:{self.kw['flow']}"}

    def apply(self, m, ctx):
        x = m["flows"].get(self.kw["flow"])
        if x is None or exempt_flow(m, self.kw["flow"], ctx):
            return False
        gt = self.kw.get("gate")
        if gt is None:
            if not x.get("gate"):
                return False
            x.pop("gate")
        else:
            if gt["stock"] not in m["stocks"] or not x.get("from"):
                return False
            x["gate"] = dict(gt)
        return True


class Window(Change):
    """A flow's time scale (an input's recent amount read over 1, 4, 16 or 64 bins)."""
    kind, size = "a flow's time scale", "structure"
    cost = "modify"

    def touches(self):
        return {f"law:{self.kw['flow']}"}

    def apply(self, m, ctx):
        x = m["flows"].get(self.kw["flow"])
        if x is None or x["from"] is not None or exempt_flow(m, self.kw["flow"], ctx):
            return False
        if int(x.get("window") or 4) == int(self.kw["window"]):
            return False
        x["window"] = int(self.kw["window"])
        return True


# ---------------------------------------------------------------- loops


def _orient(m: dict, ctx, names: list[str]) -> None:
    sub = {"loops": {n: m["loops"][n] for n in names if n in m["loops"]}, "readings": m["readings"],
           "stocks": m["stocks"], "flows": m["flows"]}
    lps.orient(m["record"], sub, ctx.step)


class AddLoop(Change):
    """A loop: a controller's decisions (its valves, the numbers its records carry) following a stock at a lag, with
    a sign. Its sensor must be a stock (a loop's decisions must be events a valve made, its sensor a stock read before
    them: a decoy cannot be one)."""
    kind, size = "add a loop", "loop"
    cost = "additive"

    def touches(self):
        return {f"controller:{self.kw['loop']['decides']}"}

    def apply(self, m, ctx):
        lp = dict(self.kw["loop"])
        if lp["name"] in m["loops"] or not all(v in m["flows"] for v in lp.get("valves") or []):
            return False
        sens = lp["sensor"] if isinstance(lp["sensor"], list) else [lp["sensor"]]
        if not all(s in m["stocks"] for s in sens):
            return False
        if any(x["decides"] == lp["decides"] and not x.get("dormant") for x in m["loops"].values()):
            return False                         # (one loop a controller: a second replaces it)
        lp["orient"], lp["valves"] = {}, list(lp.get("valves") or [])
        lp.setdefault("acts_on", [f"flow:{v}" for v in lp["valves"]])
        m["loops"][lp["name"]] = lp
        _orient(m, ctx, [lp["name"]])
        _reselect(m, ctx, set(lp["valves"]))
        return True


class RemoveLoop(Change):
    kind, size = "remove a loop", "loop"
    cost = "delete"

    def touches(self):
        lp = self.kw.get("_decides")
        return {f"controller:{lp}" if lp else f"loop:{self.kw['target']}"}

    def apply(self, m, ctx):
        lp = m["loops"].get(self.kw["target"])
        if lp is None or lp.get("dormant") or (isinstance(lp["sensor"], str)
                                               and (m["stocks"].get(lp["sensor"]) or {}).get("dormant")):
            return False
        valves = set(lp.get("valves") or [])
        _drop_loops(m, {self.kw["target"]})
        _reselect(m, ctx, valves)
        return True


class ReplaceLoop(Change):
    """One compound move: loop B supersedes loop A on the same controller (each half alone sits in a valley: without
    A the decisions are coded by nothing, B beside A codes what A codes already)."""
    kind, size = "replace a loop", "loop"
    cost = "modify"

    def touches(self):
        return {f"controller:{self.kw['loop']['decides']}"}

    def apply(self, m, ctx):
        old = m["loops"].get(self.kw["target"])
        if old is None or old.get("dormant"):
            return False
        new = dict(self.kw["loop"])
        if not all(s in m["stocks"] for s in (new["sensor"] if isinstance(new["sensor"], list) else [new["sensor"]])):
            return False
        inner = [lp for lp in m["loops"].values() if isinstance(lp.get("setpoint"), dict)
                 and lp["setpoint"].get("loop") == old["name"]]
        _drop_loops(m, {old["name"]})
        new["name"] = old["name"] if new.get("keep_name") else new["name"]
        new["orient"], new["valves"] = {}, [v for v in new.get("valves") or [] if v in m["flows"]]
        new.setdefault("acts_on", [f"flow:{v}" for v in new["valves"]])
        m["loops"][new["name"]] = new
        for lp in inner:                      # (an inner loop's setpoint stays its outer loop's)
            lp["setpoint"] = {"loop": new["name"]}
        _orient(m, ctx, [new["name"]])
        _reselect(m, ctx, set(new["valves"]) | set(old.get("valves") or []))
        return True


class FlipLoop(Change):
    kind, size = "flip a loop's sign", "loop"
    cost = "modify"

    def touches(self):
        return {f"loop:{self.kw['target']}"}

    def apply(self, m, ctx):
        lp = m["loops"].get(self.kw["target"])
        if lp is None or lp.get("dormant"):
            return False
        lp["sign"] = -int(lp.get("sign") or 1)
        return True


class LagLoop(Change):
    kind, size = "a loop's lag", "loop"
    cost = "modify"

    def touches(self):
        return {f"loop:{self.kw['target']}"}

    def apply(self, m, ctx):
        lp = m["loops"].get(self.kw["target"])
        if lp is None or lp.get("dormant") or float(lp.get("sensor_lag") or 0.0) == float(self.kw["lag"]):
            return False
        d = float(self.kw["lag"]) - float(lp.get("sensor_lag") or 0.0)
        lp["sensor_lag"] = float(self.kw["lag"])
        lp["lag_s"] = float(lp.get("lag_s") or 0.0) + d
        return True


class Nest(Change):
    """A cascade: an outer controller's loop (its own decisions following a stock) whose decision an inner loop's
    controller is handed as its setpoint (``setpoint_from``: the value the inner records carry)."""
    kind, size = "nest a cascade", "structure"
    cost = "additive"

    def touches(self):
        return {f"loop:{self.kw['inner']}", f"controller:{self.kw['outer']['decides']}"}

    def apply(self, m, ctx):
        inner = m["loops"].get(self.kw["inner"])
        outer = dict(self.kw["outer"])
        if inner is None or inner.get("dormant") or outer["name"] in m["loops"] or outer["sensor"] not in m["stocks"]:
            return False
        if isinstance(inner.get("setpoint"), dict):
            return False
        sf = self.kw["setpoint_from"]
        if f"{sf['family']}:{sf['path']}" not in m["readings"]:
            return False
        outer.update(valves=[], orient={}, acts_on=[f"loop:{inner['name']}"] + list(inner.get("acts_on") or []))
        m["loops"][outer["name"]] = outer
        inner["setpoint"] = {"loop": outer["name"]}
        inner["setpoint_from"] = dict(sf)
        _orient(m, ctx, [outer["name"], inner["name"]])
        return True


class Unnest(Change):
    kind, size = "un-nest a cascade", "structure"
    cost = "delete"

    def touches(self):
        return {f"loop:{self.kw['target']}"}

    def apply(self, m, ctx):
        lp = m["loops"].get(self.kw["target"])
        if lp is None or not isinstance(lp.get("setpoint"), dict):
            return False
        outer = lp["setpoint"].get("loop")
        lp["setpoint"] = None
        lp.pop("setpoint_from", None)
        if outer in m["loops"] and not m["loops"][outer].get("valves") and not _is_outer(m, outer):
            _drop_loops(m, {outer})
        return True


LOOP_FIELDS = ("name", "decides", "sensor", "sensor_lag", "sign", "valves", "setpoint", "setpoint_from", "reads",
               "acts_on", "period_s", "lag_s", "dormant", "inferred", "evidence")


class PinLoops(Change):
    """The loops a search's changes made (the last change of its result): each controller whose loops the accepted
    changes altered (added, replaced, re-lagged, nested, removed, or found anew on a materialization the search made) gets
    the loops the search judged, so the model realised over the whole record has them, not what stage 1 would infer
    again; every other controller keeps what stage 1 infers there, on all of the training record (the search learns
    on less of it). Each pinned loop is kept where its sensor and valves are in the structure, oriented again on the
    record it is made on."""
    kind, size = "the judged loops", "structure"
    cost = "modify"

    def touches(self):
        return {"loops"}

    def label(self) -> str:
        return f"{self.kind}: " + ", ".join([f"{lp['name']} on {lp['sensor']}" for lp in self.kw["loops"]]
                                            + [f"none for {c}" for c in self.kw.get("removed") or ()])

    @staticmethod
    def _sig(lp: dict) -> tuple:
        sp = lp.get("setpoint")
        return (lp["name"], repr(lp["sensor"]), float(lp.get("sensor_lag") or 0.0), lp.get("sign"),
                tuple(sorted(lp.get("valves") or ())), repr(sp if isinstance(sp, dict) else None))

    @staticmethod
    def of(m: dict, base: dict | None = None) -> "PinLoops":
        """The controllers whose loops differ between ``base`` (the search's start) and ``m`` (its result)."""
        def by(x):
            out: dict = {}
            for lp in (x.get("loops") or {}).values():
                out.setdefault(lp["decides"], []).append(lp)
            return out
        now, was = by(m), by(base or {"loops": {}})
        changed = [c for c in now if sorted(map(PinLoops._sig, now[c])) != sorted(map(PinLoops._sig, was.get(c, [])))]
        removed = [c for c in was if c not in now]
        return PinLoops(loops=[{k: v for k, v in lp.items() if k in LOOP_FIELDS} for c in changed for lp in now[c]],
                        removed=removed)

    def apply(self, m, ctx):
        pinned = {lp["decides"] for lp in self.kw["loops"]} | set(self.kw.get("removed") or ())
        keep = {n: lp for n, lp in m["loops"].items() if lp["decides"] not in pinned}
        for lp in self.kw["loops"]:
            sens = lp["sensor"] if isinstance(lp["sensor"], list) else [lp["sensor"]]
            if not all(s in m["stocks"] for s in sens) or not all(v in m["flows"] for v in lp.get("valves") or []):
                continue
            keep[lp["name"]] = {**lp, "valves": list(lp.get("valves") or []), "orient": {}}
        m["loops"] = keep
        _drop_loops(m, set())
        new = [lp["name"] for lp in self.kw["loops"] if lp["name"] in keep]
        _orient(m, ctx, new)
        _reselect(m, ctx, {v for n in new for v in keep[n]["valves"]})
        return bool(pinned)


DYNAMICS = (RemoveStock, RemoveFlow, AddSumStock, Driver, Gate, Window, AddLoop, RemoveLoop, ReplaceLoop, FlipLoop,
            LagLoop, Nest, Unnest, PinLoops)
MATERIALIZATIONS = (AddMaterialization, Rekey, SplitMaterialization, MergeMaterializations, MergeStates, Aggregate, DropMaterialization)
