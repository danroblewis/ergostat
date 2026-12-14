"""Per-object loop shapes (numbers/dyninfer/shapes.py) and their drafts (numbers/shapedraft.py), on small made-up
records: a reconciler whose live children reach each parent's field, a per-object law on its own records' moves (and
one with no decision record, shown only by the objects it moves), a reaction on the same object, and a record with
none of them, where nothing is found."""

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


def reconciler(seed=1, minutes=240, n=4, same=False):
    """``n`` parents (``kind: Set``) whose ``spec.size`` steps every few minutes (``same``: all of them together, to
    one size); each pass, children (``kind: Unit``, naming their parent's uid) are made or deleted until the live ones
    match, a few seconds later."""
    rng = random.Random(seed)
    evs = []
    parents = [{"uid": _uid(rng), "name": f"set-{k}x{rng.randrange(10**6):06d}", "size": 2} for k in range(n)]
    kids = {p["uid"]: [] for p in parents}

    def rec(t, typ, obj):
        evs.append({"source": "cluster", "type": "watch", "time": t, "data": {"type": typ, "object": obj}})
    for p in parents:
        rec(T0, "ADDED", {"kind": "Set", "metadata": {"name": p["name"], "uid": p["uid"]},
                          "spec": {"size": p["size"]}, "status": {"ready": 0}})
    t = T0
    while t < T0 + minutes * 60:
        t += 60
        step = same and rng.random() < 0.25 and rng.choice([-2, -1, 1, 2, 3])
        for p in parents:
            if (step if same else rng.random() < 0.25):
                p["size"] = max(1, min(9, p["size"] + (step if same else rng.choice([-2, -1, 1, 2, 3]))))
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


def test_convergence_needs_another_parent_to_beat():
    """The null is another parent's children, never the parent's own: three parents stepped together to one size have
    children that reach each other's size as often as their own, so no convergence is told apart (drawing the parent
    itself as its own null counted a miss, lowering the null by a third, 1.0 to 0.64, and one was found); one parent
    alone has no null at all, and nothing is claimed."""
    for seed in (1, 2):
        f = sh.find(reconciler(seed=seed, n=3, same=True))
        assert not [x for x in f["convergence"] if x["parent"].endswith("{Set}")], f["convergence"]
        f = sh.find(reconciler(seed=seed, n=3))
        assert [x for x in f["convergence"] if x["parent"].endswith("{Set}")], f["objects"]
    assert not sh.find(reconciler(n=1))["convergence"]


def test_a_per_object_law_beats_copies_held_out():
    """The scaler's count moves to ceil(count x reading / 60): found per object by the hazard (``object_laws``), its
    form one of the hazard's, reading the object's own reading, the count and the copy written beside it one
    decision."""
    f = sh.find(scaler())
    ls = [x for x in f["laws"] if x["family"].endswith("{Scaler}") or x["family"].endswith("watch")]
    assert len(ls) == 1, f["laws"]
    x = ls[0]
    assert x["decision"] in ("own:data.object.status.current", "own:data.object.status.desired"), x
    assert x["reading"] == "own:data.object.status.util" and x["sign"] == 1 and x["p"] <= 0.05 and x["bits"] > 0
    assert not f["scalers"]


def crews(seed=4, hours=8.0, teams=5, follower=False):
    """Teams whose waiting work is recorded every 90 s; a dispatcher program brings in an agent (a record of the agent,
    naming its team) when a team's waiting needs more than it has (ceil(waiting / 4)) and lets one go when it has two
    more; it writes no decision of its own. ``follower``: the team's record also carries a number computed from its
    waiting (it acts on nothing)."""
    rng = random.Random(seed)
    evs = []
    ts = {f"team-{rng.randrange(10**6):06d}": {"wait": 0, "agents": [], "rate": rng.uniform(0.008, 0.016),
                                              "ph": rng.uniform(0, 6)} for _ in range(teams)}
    for tid, x in ts.items():
        for _ in range(2):
            a = f"agent-{rng.randrange(10**9):09d}"
            x["agents"].append(a)
            evs.append({"source": "roster", "type": "joined", "time": T0, "data": {"agent": a, "team": tid}})
    t, dt = T0, 30.0
    while t < T0 + hours * 3600:
        t += dt
        for tid, x in ts.items():
            lam = x["rate"] * (1 + 0.9 * math.sin(2 * math.pi * (t - T0) / 14400 + x["ph"]))
            x["wait"] += sum(1 for _ in range(3) if rng.random() < lam * dt / 3)
            x["wait"] = max(0, x["wait"] - sum(1 for _ in x["agents"] if rng.random() < dt / 200))
            if int(t - T0) % 90 == 0:
                d = {"team": tid, "waiting": x["wait"]}
                if follower:
                    d["pressure"] = x["wait"] * 3 + 1
                evs.append({"source": "work", "type": "load", "time": t + rng.uniform(0, 3), "data": d})
            if int(t - T0) % 240 == 0:
                want = min(8, max(1, math.ceil(x["wait"] / 4)))
                if len(x["agents"]) < want:
                    a = f"agent-{rng.randrange(10**9):09d}"
                    x["agents"].append(a)
                    evs.append({"source": "roster", "type": "joined", "time": t + 5, "data": {"agent": a, "team": tid}})
                elif len(x["agents"]) > want + 1:
                    a = x["agents"].pop(0)
                    evs.append({"source": "roster", "type": "left", "time": t + 5, "data": {"agent": a, "team": tid}})
    evs.sort(key=lambda e: e["time"])
    return evs


def test_a_controller_without_decision_records_is_found_by_the_objects_it_moves():
    """No decision record: the dispatcher shows only as agents joining and leaving a team. The per-object law reads the
    live agents naming each team (their own records: joined, then the family that is their last, left) against the
    team's waiting, sign +1; and is drafted with its evidence in record terms."""
    f = sh.find(crews())
    ls = [x for x in f["laws"] if x["child"] == "roster/joined"]
    assert ls, f["laws"]
    x = ls[0]
    assert x["family"] == "work/load" and x["reading"] == "own:data.waiting" and x["sign"] == 1
    assert x["ends"] == ["roster/left"]
    d = next(d for d in sd.drafts(f)["dynamics"] if d["key"] == f"shape:law:work/load:{x['decision']}")
    assert d["raw"] and d["evidence"]["decides"] == {"family": "roster/joined", "path": None}
    assert d["evidence"]["sensor"] == {"family": "work/load", "path": "data.waiting"}


def test_a_number_computed_from_the_reading_is_no_decision():
    """A number computed from the waiting moves as often as it does: it holds no output between passes, so it never
    decides (``HOLDS``); the dispatcher's law is still the one found."""
    f = sh.find(crews(follower=True))
    assert not [x for x in f["laws"] if "pressure" in x["decision"]], f["laws"]
    assert [x for x in f["laws"] if x["child"] == "roster/joined"]


def test_an_occurrence_id_is_one_never_seen_again_but_never_a_version():
    """A family whose records each carry a value no other record holds is a record of occurrences (a pick naming the
    unit picked), however short the value; a whole number written as text (a resource version) is not one."""
    rng = random.Random(7)
    evs = []
    for k in range(400):
        sku = f"s{k % 6}x"
        evs.append({"source": "w", "type": "pick", "time": T0 + k, "data": {"pick": f"p{k:05d}q", "sku": sku}})
        if k % 20 == 0:
            for j in range(6):
                evs.append({"source": "w", "type": "level", "time": T0 + k + 0.5 + j / 10,
                            "data": {"sku": f"s{j}x", "on_hand": rng.randint(0, 50), "rv": str(1000 + k * 10 + j)}})
    ix = sh.Index(evs)
    assert "w/pick" in ix.occurrences and "w/level" not in ix.occurrences
    assert ix.of.get("s1x") == "w/level"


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
    assert not f["convergence"] and not f["scalers"] and not f["laws"] and \
        not [x for x in f["reactions"] if x.get("strong")]


def _apply(tmp_path, events):
    (tmp_path / "ergostat.yaml").write_text("name: shapes-test\n")
    props = sd.drafts(sh.find(events))
    written = []
    for x in props["materializations"]:
        doc = yaml.safe_load((tmp_path / "ergostat.yaml").read_text()) or {}
        doc.setdefault("materializations", {})[x["name"]] = x["yaml"]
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
    # (what it senses is read, not filled: auxiliaries with their causes, so check finds no stock without flows)
    assert any(n.endswith("-missing") for n in spec.auxiliaries) and any(n.endswith("-surplus") for n in spec.auxiliaries)
    found = {getattr(p, "code", None) for p in mdl.load(tmp_path).problems}
    assert not found & {"stock-without-flows", "stock-without-outflow", "auxiliary-without-causes", "missing-feedback"}
    assert "set-desired" in spec.items and "unit-life" in spec.items


def test_entries_for_the_last_section_and_a_new_one_together(tmp_path):
    """Entries added to the file's last section and a new section after it, in one change: each where it belongs."""
    f = tmp_path / "ergostat.yaml"
    f.write_text("name: t\nstocks:\n  a: {unit: x}\n")
    es = [ye.add_entries(f, "stocks", [["  b:", "    unit: y"]]), ye.add_entries(f, "goals", [["  g:", "    stock: b"]])]
    for order in (es, es[::-1]):
        doc = yaml.safe_load(ye.apply_together(order)[str(f)])
        assert set(doc["stocks"]) == {"a", "b"} and set(doc["goals"]) == {"g"}


def test_engine_drafts_wait_for_their_materializations_then_carry_the_shape():
    """modelling3's pass drafts the shapes beside the search's: a loop whose materializations the model lacks waits for
    them (each drafted once as a materialization), then is ready with its key, families and the span it was found on."""
    from types import SimpleNamespace
    evs = scaler()
    found = sh.find(evs)
    ds = sd.engine(found, SimpleNamespace(items={}), 3600.0)
    pj = [d for d in ds if d["what"] == "materialization"]
    lp = [d for d in ds if d["what"] == "loop" and d["key"].startswith("shape:law:")]
    assert pj and lp and lp[0]["raw"] is None and lp[0]["waits"]
    assert all(isinstance(d["proj"]["yaml"], str) and yaml.safe_load(d["proj"]["yaml"])["key"] for d in pj)
    have = SimpleNamespace(items={d["materialization"]: object() for d in pj})
    ready = [d for d in sd.engine(found, have, 3600.0) if d["key"] == lp[0]["key"]][0]
    lo = ready["raw"]["loop"]
    assert lo["shape"] == "law" and lo["key"] == ready["key"] and lo["families"] and lo["span_s"] == 3600.0
    # (evidence the change pipeline can check: the structure object modelling3's pass keeps for the draft)
    assert [r["evidence"] for r in ready["raw"]["reasons"]] == [f"structure:ergostat.structure/{ready['key']}"]


class _Events:
    def __init__(self, evs):
        self.evs = evs

    def query(self, n=100, source=None, type=None, since=None, until=None, **_):
        got = [e for e in self.evs if (source is None or e["source"] == source) and (type is None or e["type"] == type)
               and (since is None or e["time"] >= since) and (until is None or e["time"] <= until)]
        return got[-n:] if n else got


def test_a_shape_loop_is_judged_by_finding_it_again_held_out():
    """loopjudge: a shape's loop passes when the shapes finder finds it again, strong, on its families' record since
    it was made; fails once as much record as it was found on does not show it; waits before."""
    from types import SimpleNamespace
    from ergostat.numbers import loopjudge as lj
    evs = reaction(minutes=480)
    half = T0 + 240 * 60
    found = sh.find([e for e in evs if e["time"] < half])
    d = next(x for x in sd.engine(found, SimpleNamespace(items={"x": 1}), 240 * 60)
             if x["what"] == "loop" and x.get("raw") is None and x.get("waits"))
    names = [w.split(" ", 1)[1] for w in d["waits"]]
    d = next(x for x in sd.engine(found, SimpleNamespace(items=dict.fromkeys(names, 1)), 240 * 60)
             if x["key"] == d["key"])
    loop = d["raw"]["loop"]
    p = SimpleNamespace(events=_Events(evs))
    v, why = lj.shape_verdict(lj._held_out_shape(p, None, loop, half, T0 + 480 * 60), loop)
    assert v == "passed", why
    quiet = SimpleNamespace(events=_Events([e for e in evs if e["time"] < half or
                                            e["data"]["object"].get("reason") not in ("Crashed", "Restarted")]))
    lj._SHAPES_SEEN.clear()
    v, why = lj.shape_verdict(lj._held_out_shape(quiet, None, loop, half, half + 60 * 60), loop)
    assert v is None, why
    v, why = lj.shape_verdict(lj._held_out_shape(quiet, None, loop, half, T0 + 480 * 60), loop)
    assert v == "failed", why


def test_a_shape_held_out_past_the_read_cap_is_judged_on_the_record_read(monkeypatch):
    """loopjudge reads a shape's families' newest ``SHAPE_EVENTS`` only: past that, the record read is shorter than
    the wall clock since, and a shape found on hours is never failed on the minutes read (it waits, saying the span)."""
    from types import SimpleNamespace
    from ergostat.numbers import loopjudge as lj
    evs = reaction(minutes=480)
    half = T0 + 240 * 60
    quiet = SimpleNamespace(events=_Events([e for e in evs if e["time"] < half or
                                            e["data"]["object"].get("reason") not in ("Crashed", "Restarted")]))
    loop = {"shape": "reaction", "key": "shape:reaction:none", "families": ["fleet/watch{Event}"], "span_s": 240 * 60}
    lj._SHAPES_SEEN.clear()
    monkeypatch.setattr(lj, "SHAPE_EVENTS", 2000)                  # (about 20 minutes of this record)
    got = lj._held_out_shape(quiet, None, loop, half, T0 + 480 * 60)
    assert got["span_s"] < 60 * 60 and got["n"] <= 2000, got
    v, why = lj.shape_verdict(got, loop)
    assert v is None, why
    lj._SHAPES_SEEN.clear()


def test_the_reactions_found_do_not_change_with_the_order_values_come_in(monkeypatch):
    """Each (trigger, reaction) pair's shifted triggers are drawn by their own seed, and loops are grouped and folded
    in an order of their own: one generator shared over the pairs, taken in the order sets of values happened to
    iterate, made a run's p-values, and so which loops were drafted, change with PYTHONHASHSEED (a fault record's
    kubelet restart drafted on five hash seeds of six)."""
    evs = reaction(minutes=300) + reconciler()
    ix = sh.Index(evs)
    a = sh.reactions(ix)
    atoms = sh._atoms
    monkeypatch.setattr(sh, "_atoms", lambda ix: dict(reversed(list(atoms(ix).items()))))
    b = sh.reactions(ix)

    def said(rs):
        return [(x["trigger"], x["acts"], x["shuffled"], x["p"], x["strong"], x.get("then")) for x in rs]
    assert said(a) == said(b) and said(a), (said(a), said(b))


def ready_set(seed=1, minutes=300, n=5):
    """Parents (``kind: Set``) whose size steps; children made and removed a few seconds after, each ready 20 to 120 s
    after it is made and unready now and then; each parent's record (each pass) carries its size and its ready
    children (``status.ready``: what it saw, never what it holds them at)."""
    rng = random.Random(seed)
    evs = []
    parents = [{"uid": _uid(rng), "name": f"set-{k}x{rng.randrange(10**6):06d}", "size": 3} for k in range(n)]
    kids = {p["uid"]: [] for p in parents}

    def rec(t, typ, obj):
        evs.append({"source": "cluster", "type": "watch", "time": t, "data": {"type": typ, "object": obj}})

    def unit(t, typ, p, k):
        rec(t, typ, {"kind": "Unit", "metadata": {"name": k["name"], "uid": k["uid"],
                                                  "ownerReferences": [{"uid": p["uid"], "name": p["name"]}]},
                     "status": {"ready": k["ready"] <= t}})
    t = T0
    while t < T0 + minutes * 60:
        t += 60
        for p in parents:
            live = kids[p["uid"]]
            for k in live:
                if k["ready"] <= t and rng.random() < 0.05:
                    k["ready"] = t + rng.uniform(30, 200)
                    unit(t + rng.uniform(0, 5), "MODIFIED", p, k)
                    unit(k["ready"], "MODIFIED", p, k)
            if rng.random() < 0.3:
                p["size"] = max(1, min(12, p["size"] + rng.choice([-3, -2, -1, 1, 2, 3])))
            at = t + rng.uniform(0, 5)
            rec(at, "MODIFIED", {"kind": "Set", "metadata": {"name": p["name"], "uid": p["uid"]},
                                 "spec": {"size": p["size"]},
                                 "status": {"ready": sum(1 for k in live if k["ready"] <= at)}})
            u = t + rng.uniform(8, 20)
            while len(live) < p["size"]:
                k = {"uid": _uid(rng), "name": f"{p['name']}-{rng.randrange(10**6):06d}",
                     "ready": u + rng.uniform(20, 120)}
                live.append(k)
                unit(u, "ADDED", p, k)
                unit(k["ready"], "MODIFIED", p, k)
                u += rng.uniform(0.2, 1.0)
            while len(live) > p["size"]:
                unit(u, "DELETED", p, live.pop(rng.randrange(len(live))))
                u += rng.uniform(0.2, 1.0)
    evs.sort(key=lambda e: e["time"])
    return evs


def test_a_field_counting_the_children_in_one_state_reads_them():
    """Round 9's ``counted``, in the convergence: a parent's field that sits at the count of its children in one state
    (its ready ones) far nearer than at its live children reads them, and is never the setpoint (on aws-sim's
    loops-act recordings the ReplicaSet's readyReplicas was drafted as what its pods are held at, 3 of 3 seeds);
    the field the live children sit at is (spec.size)."""
    for seed in (1, 2, 3):
        evs = ready_set(seed)
        ix = sh.Index(evs)
        c, P, via = next(x for x in ix.links if x[1].endswith("{Set}") and x[2].endswith("uid"))
        spans = {}
        for o, r in ix.recs[c].items():
            end = next((ix.times[i] for i in r if ix.flats[i].get("data.type") == "DELETED"), math.inf)
            spans[o] = (ix.canon[ix.flats[r[0]][via]], ix.times[r[0]], end, r)
        live, state = sh._steps(ix, c, spans)
        assert ("data.object.status.ready", True) in state
        held = {"data.object.spec.size": {}, "data.object.status.ready": {}}
        for f, by in held.items():
            for par, rs in ix.recs[P].items():
                xs = [(ix.times[i], ix.flats[i][f]) for i in rs]
                by[par] = [(t, v, xs[j + 1][0] if j + 1 < len(xs) else ix.T1) for j, (t, v) in enumerate(xs)]
        ready = state[("data.object.status.ready", True)]
        e_spec, e_ready = (sh._error(live, held[f], ix.T1) for f in held)
        assert e_spec < e_ready, (e_spec, e_ready)
        assert sh._error(ready, held["data.object.status.ready"], ix.T1) <= sh.COUNTED * e_ready
        assert sh._error(ready, held["data.object.spec.size"], ix.T1) > sh.COUNTED * e_spec
        cs = [x for x in sh.find(evs)["convergence"] if x["parent"] == P]
        assert cs and cs[0]["field"] == "data.object.spec.size", cs


def pipeline(seed=4, minutes=600):
    """Repositories a bot works in bursts: each burst several pushes (``size`` 1 to 3), each push's branch deleted 20
    to 40 s after it; quiet between bursts. "Deleted follows a push of size 2" beats its triggers shifted in time
    (both sit in the bursts) but no more than it follows any of the repository's pushes: a sequence, never an answer."""
    rng = random.Random(seed)
    evs = []
    repos = [f"org/repo-{k}" for k in range(8)]
    t = T0
    while t < T0 + minutes * 60:
        t += rng.uniform(300, 900)
        r = rng.choice(repos)
        u = t
        for _ in range(rng.randrange(3, 8)):
            u += rng.uniform(40, 90)
            evs.append({"source": "gh", "type": "PushEvent", "time": u,
                        "data": {"id": _uid(rng), "repo": r, "size": rng.choice([1, 2, 3])}})
            evs.append({"source": "gh", "type": "DeleteEvent", "time": u + rng.uniform(20, 40),
                        "data": {"id": _uid(rng), "repo": r, "ref_type": "branch"}})
    evs.sort(key=lambda e: e["time"])
    return evs


def test_a_pipeline_is_no_reaction_loop():
    """A reaction is drafted only when its act follows the trigger more than it follows the trigger's object's other
    records (a bot's push then its branch deleted: GitHub's only drafted reaction, a sequence, not feedback); a restart
    after a crash, never after a heartbeat, stays drafted."""
    f = sh.find(pipeline())
    assert not [x for x in f["reactions"] if x.get("strong")], [x["says"] for x in f["reactions"]]
    busy = [x for x in f["reactions"] if "busy" in x]
    assert all("not an answer to" in x["says"] for x in busy if not x["strong"])
    x = next(x for x in sh.find(reaction())["reactions"] if x["trigger"][2] == "Crashed")
    assert x["strong"] and x["busy"] < 0.2, x
