"""Per-object loop shapes (numbers/dyninfer/shapes.py) and their drafts (numbers/shapedraft.py), on small made-up
records: a reconciler whose live children reach each parent's field, a scaler law on its own records' moves, a reaction
on the same object, and a record with none of them, where nothing is found."""

from __future__ import annotations

import math
import random
import uuid

import yaml

from ergostat import model as mdl
from ergostat.numbers import improve as imp
from ergostat.numbers import shapedraft as sd
from ergostat.numbers import yamledit as ye
from ergostat.numbers.dyninfer import shapes as sh

T0 = 1_800_000_000.0


def _uid(rng):
    return str(uuid.UUID(int=rng.getrandbits(128)))


def reconciler(seed=1, minutes=240):
    """Parents (``kind: Set``) whose ``spec.size`` steps every few minutes; each pass, children (``kind: Unit``, naming
    their parent's uid) are made or deleted until the live ones match, a few seconds later."""
    rng = random.Random(seed)
    evs = []
    parents = [{"uid": _uid(rng), "name": f"set-{k}x{rng.randrange(10**6):06d}", "size": 2} for k in range(4)]
    kids = {p["uid"]: [] for p in parents}

    def rec(t, typ, obj):
        evs.append({"source": "cluster", "type": "watch", "time": t, "data": {"type": typ, "object": obj}})
    for p in parents:
        rec(T0, "ADDED", {"kind": "Set", "metadata": {"name": p["name"], "uid": p["uid"]},
                          "spec": {"size": p["size"]}, "status": {"ready": 0}})
    t = T0
    while t < T0 + minutes * 60:
        t += 60
        for p in parents:
            if rng.random() < 0.25:
                p["size"] = max(1, min(9, p["size"] + rng.choice([-2, -1, 1, 2, 3])))
                rec(t + rng.uniform(0, 5), "MODIFIED", {"kind": "Set", "metadata": {"name": p["name"], "uid": p["uid"]},
                                                        "spec": {"size": p["size"]},
                                                        "status": {"ready": len(kids[p["uid"]])}})
            live = kids[p["uid"]]
            u = t + rng.uniform(8, 20)
            while len(live) < p["size"]:
                k = {"uid": _uid(rng), "name": f"{p['name']}-{rng.randrange(10**6):06d}"}
                live.append(k)
                rec(u, "ADDED", {"kind": "Unit", "metadata": {"name": k["name"], "uid": k["uid"],
                                                              "ownerReferences": [{"uid": p["uid"], "name": p["name"]}]},
                                 "status": {"phase": "Pending"}})
                rec(u + rng.uniform(3, 6), "MODIFIED", {
                    "kind": "Unit", "metadata": {"name": k["name"], "uid": k["uid"],
                                                 "ownerReferences": [{"uid": p["uid"], "name": p["name"]}]},
                    "status": {"phase": "Running"}})
                u += rng.uniform(0.2, 1.0)
            while len(live) > p["size"]:
                k = live.pop()
                rec(u, "DELETED", {"kind": "Unit", "metadata": {"name": k["name"], "uid": k["uid"],
                                                                "ownerReferences": [{"uid": p["uid"], "name": p["name"]}]},
                                   "status": {"phase": "Running"}})
                u += rng.uniform(0.2, 1.0)
    evs.sort(key=lambda e: e["time"])
    return evs


def scaler(seed=2, minutes=300):
    """Scalers (``kind: Scaler``) recording each minute their count, a reading and a target of 60; the count moves to
    ceil(count x reading / 60) when the reading is off by more than a tenth, at most 12."""
    rng = random.Random(seed)
    evs = []
    objs = [{"uid": _uid(rng), "n": 3, "load": 120.0} for _ in range(3)]
    t = T0
    while t < T0 + minutes * 60:
        t += 60
        for o in objs:
            o["load"] = max(20.0, o["load"] * rng.uniform(0.8, 1.3))
            util = round(100 * o["load"] / (o["n"] * 60) * 0.6)
            want = math.ceil(o["n"] * util / 60)
            if abs(util / 60 - 1) > 0.1:
                o["n"] = max(1, min(12, want))
            evs.append({"source": "cluster", "type": "watch", "time": t + rng.uniform(0, 3),
                        "data": {"type": "MODIFIED", "object": {
                            "kind": "Scaler", "metadata": {"uid": o["uid"]},
                            "spec": {"target": 60, "most": 12, "least": 1},
                            "status": {"current": o["n"], "desired": o["n"], "util": util}}}})
    evs.sort(key=lambda e: e["time"])
    return evs


def reaction(seed=3, minutes=240):
    """Workers (``kind: Worker``) heartbeating; now and then one crashes (an event about it, ``reason: Crashed``),
    and 10 to 30 s later it is restarted (``reason: Restarted``); other events (``Pinged``) come at random."""
    rng = random.Random(seed)
    evs = []
    ws = [{"uid": _uid(rng), "name": f"worker-{k:03d}-{rng.randrange(10**6):06d}"} for k in range(100)]
    t = T0
    while t < T0 + minutes * 60:
        t += 60
        for w in ws:
            evs.append({"source": "fleet", "type": "watch", "time": t + rng.uniform(0, 5),
                        "data": {"type": "MODIFIED", "object": {"kind": "Worker", "metadata": {
                            "name": w["name"], "uid": w["uid"]}, "status": {"phase": "Up"}}}})
            if rng.random() < 0.005:
                evs.append({"source": "fleet", "type": "watch", "time": t + rng.uniform(0, 50),
                            "data": {"type": "ADDED", "object": {"kind": "Event", "metadata": {"uid": _uid(rng)},
                                                                 "involvedObject": {"uid": w["uid"], "name": w["name"]},
                                                                 "reason": "Pinged"}}})
        if rng.random() < 0.04:
            w = rng.choice(ws)
            c = t + rng.uniform(0, 30)
            evs.append({"source": "fleet", "type": "watch", "time": c,
                        "data": {"type": "ADDED", "object": {"kind": "Event", "metadata": {"uid": _uid(rng)},
                                                             "involvedObject": {"uid": w["uid"], "name": w["name"]},
                                                             "reason": "Crashed"}}})
            evs.append({"source": "fleet", "type": "watch", "time": c + rng.uniform(10, 30),
                        "data": {"type": "ADDED", "object": {"kind": "Event", "metadata": {"uid": _uid(rng)},
                                                             "involvedObject": {"uid": w["uid"], "name": w["name"]},
                                                             "reason": "Restarted"}}})
    evs.sort(key=lambda e: e["time"])
    return evs


def test_convergence_found_per_parent():
    f = sh.find(reconciler())
    cs = [x for x in f["convergence"] if x["parent"].endswith("{Set}")]
    assert cs, f["objects"]
    x = cs[0]
    assert x["child"].endswith("{Unit}") and x["field"] == "data.object.spec.size"
    assert x["share"] >= 0.8 and x["null"] < 0.4 and 5 <= x["lag_s"] <= 25 and x["sign"] == -1
    assert "reach its data.object.spec.size" in x["says"]


def test_scaler_law_beats_copies():
    f = sh.find(scaler())
    ls = [x for x in f["scalers"] if x["family"].endswith("{Scaler}") or x["family"].endswith("watch")]
    assert ls, f["scalers"]
    x = ls[0]
    assert x["target"] == "data.object.spec.target" and x["reading"] == "data.object.status.util"
    assert x["exact"] >= 0.8 and x["exact"] - x["copy"][0] >= 0.3 and x["setpoint"] == 60
    assert "data.object.status.current" in x["aliases"] or x["decision"] == "data.object.status.current"


def test_reaction_on_the_same_object_against_shifted_triggers():
    f = sh.find(reaction())
    rs = [x for x in f["reactions"] if x["trigger"][2] == "Crashed"]
    assert rs, [x["says"] for x in f["reactions"]]
    x = rs[0]
    assert x["acts"][2] == "Restarted" and x["strong"] and x["direct"]
    assert x["share"] >= 0.9 and x["shuffled"] <= 0.05 and 10 <= x["lag_s"] <= 30
    assert not any(y["trigger"][2] == "Pinged" for y in f["reactions"])


def test_nothing_in_a_record_of_none():
    rng = random.Random(5)
    evs = [{"source": "s", "type": "tick", "time": T0 + 60 * k + rng.uniform(0, 5),
            "data": {"host": f"h{k % 3}", "load": rng.uniform(0, 1), "ok": rng.random() < 0.9}} for k in range(600)]
    f = sh.find(evs)
    assert not f["convergence"] and not f["scalers"] and not [x for x in f["reactions"] if x.get("strong")]


def _apply(tmp_path, events):
    (tmp_path / "ergostat.yaml").write_text("name: shapes-test\n")
    props = sd.drafts(sh.find(events))
    written = []
    for x in props["projections"]:
        doc = yaml.safe_load((tmp_path / "ergostat.yaml").read_text()) or {}
        doc.setdefault("projections", {})[x["name"]] = x["yaml"]
        (tmp_path / "ergostat.yaml").write_text(yaml.safe_dump(doc, sort_keys=False))
    for d in props["dynamics"]:
        if d.get("raw") is None:
            continue
        spec = mdl.load(tmp_path).spec
        for f, text in ye.apply_together(imp.edits(spec, d["raw"]["edit"])).items():
            with open(f, "w") as fh:
                fh.write(text if text.endswith("\n") else text + "\n")
        written.append(d)
    m = mdl.load(tmp_path)
    assert not [p for p in m.problems if p.level == "error"], [str(p) for p in m.problems if p.level == "error"]
    return m.spec, written


def test_drafts_compile_and_say_inferred(tmp_path):
    spec, written = _apply(tmp_path, reaction())
    assert written
    blocks = [b for b in spec.blocks.values() if b.name.startswith("observed-")]
    assert blocks and all(b.type == "external" for b in blocks)
    assert all("inferred by modelling3's shapes" in (b.description or "") for b in blocks)
    assert all(a.kind in ("program", "person") for n, a in spec.agents.items() if n.endswith("-agent"))


def test_convergence_drafts_compile(tmp_path):
    spec, written = _apply(tmp_path, reconciler())
    assert any(d["key"].startswith("shape:convergence") for d in written)
    assert any(n.endswith("-missing") for n in spec.stocks) and any(n.endswith("-surplus") for n in spec.stocks)
    assert "set-desired" in spec.items and "unit-life" in spec.items


def test_entries_for_the_last_section_and_a_new_one_together(tmp_path):
    """Entries added to the file's last section and a new section after it, in one change: each where it belongs."""
    f = tmp_path / "ergostat.yaml"
    f.write_text("name: t\nstocks:\n  a: {unit: x}\n")
    es = [ye.add_entries(f, "stocks", [["  b:", "    unit: y"]]), ye.add_entries(f, "goals", [["  g:", "    stock: b"]])]
    for order in (es, es[::-1]):
        doc = yaml.safe_load(ye.apply_together(order)[str(f)])
        assert set(doc["stocks"]) == {"a", "b"} and set(doc["goals"]) == {"g"}
