"""dyninfer (ergostat/numbers/dyninfer), the layered baseline of the joint structure search (stage 1): stocks of states
and of quantities, flows that conserve, loops from the decision records and the valves (a decoy never one), cascades
from a value handed down, a predictor that never reads after its origin, the bits score, and everything marked
inferred. On small records from the dynamics bench's generator (research/materialization-inference/bench/dyngen.py), given
the answer key's materializations (what modelling2 would have to find), names hashed or not."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

from ergostat.numbers import dyninfer
from ergostat.numbers.dyninfer import bits, laws, record, structure

BENCH = Path(__file__).resolve().parent.parent / "research" / "materialization-inference" / "bench"
sys.path.insert(0, str(BENCH))

import dyngen  # noqa: E402
import dynscore  # noqa: E402


def _record(case: str, seed: int = 7, n: int = 5000, blind: bool = False):
    recs, key, dyn = dyngen.make(case, seed, n)
    events, materializations = [], {}
    for i, (t, src, typ, data, of) in enumerate(recs):
        eid = f"e{i:06d}"
        if blind:
            src, typ = f"s{hash(src) % 997}", f"t{hash(typ) % 997}"
            data = {f"f{abs(hash(k)) % 10007}": v for k, v in data.items()}
        events.append({"id": eid, "time": dyngen.T0 + t, "type": typ, "source": src, "item": None, "data": data})
        for ty, o, s in of:
            materializations.setdefault(ty, {}).setdefault(eid, {})[str(o)] = s
    ps = [{"name": ty, "members": m} for ty, m in materializations.items()]
    cut = events[int(len(events) * 0.6) - 1]["time"]
    return events, ps, dyn, cut


@pytest.fixture(scope="module")
def runs():
    out = {}
    for case in ("workqueue", "autoscale", "inventory", "farm", "lagged", "fulfil", "accounts"):
        # (inventory's planner sets a target a few times a day: 5000 events hold 9 of its decisions before the cut,
        #  too few for its loop to beat its decisions shifted in time; 8000 hold 16)
        events, ps, dyn, cut = _record(case, n=8000 if case == "inventory" else 5000)
        m = dyninfer.infer(events, ps, cut)
        out[case] = (m, dyn, cut, dynscore.score(dyn, dyninfer.bench(m), cut)["summary"])
    return out


def test_series_reads_the_level_at_any_moment():
    se = record.Series(2.0)
    for t, d in ((10, 1), (5, 1), (10, -1), (20, 3)):
        se.add(t, d)
    assert [se.at(t) for t in (0, 5, 9, 10, 25)] == [2.0, 3.0, 3.0, 3.0, 6.0]
    assert se.grid(0.0, 10.0, 3) == [3.0, 3.0, 6.0]
    assert record.numbers({"a": 1, "b": {"c": 2.5, "d": True, "e": "x"}, "f": [1]}) == {"a": 1.0, "b.c": 2.5}


def test_stocks_and_flows_conserve_and_are_marked_inferred(runs):
    for case, (m, dyn, cut, s) in runs.items():
        assert s["conserv"] in (0, 0.0, None), case
        assert all(x.get("inferred") for x in m["stocks"].values()), case
        assert all(x.get("inferred") for x in m["flows"].values()), case
        assert all(x.get("inferred") for x in m["loops"].values()), case
        assert s["stocks_P"] == 1.0 and s["stocks_R"] == 1.0, (case, s["stocks_P"], s["stocks_R"])


def test_quantity_stocks_are_read_off_a_gauge_and_carried_by_objects(runs):
    m, dyn, cut, s = runs["inventory"]
    q = {n: x for n, x in m["stocks"].items() if x["kind"] == "quantity"}
    assert len(q) == 2                                  # units on hand (the gauge), units on order (purchases' qty)
    gauged = next(x for x in q.values() if x["of"].get("reading"))
    assert gauged["evidence"]["explained"] >= structure.EXPLAINED
    assert {t["sign"] for t in gauged["of"]["terms"]} == {1, -1}
    carried = next(x for x in q.values() if x["of"].get("sum"))
    assert any(f["from"] in q and f["to"] in q for f in m["flows"].values())     # on order -> on hand: one flow
    assert s["flows_R"] == 1.0 and carried["of"]["states"]


def test_a_gauge_of_a_sum_of_stocks_is_no_stock(runs):
    m, *_ = runs["inventory"]
    aux = [r for r in m["readings"].values() if r.get("aux")]
    assert aux and all(r["stock"] is None for r in aux)          # the controller's position: on hand + on order - owed


def test_requests_served_in_a_second_are_no_stock(runs):
    m, dyn, cut, s = runs["accounts"]
    assert m["transient"] and all(t not in m["stocks"] for t in m["transient"])
    assert s["stocks_P"] == 1.0


def test_the_dormant_backlog_is_kept_and_marked(runs):
    m, dyn, cut, s = runs["fulfil"]
    assert s["dormant_kept"] == s["dormant_true"] == 1
    assert any(x.get("dormant") for x in m["stocks"].values())
    assert not any(x.get("dormant") for n, x in runs["autoscale"][0]["stocks"].items())   # booting: busy, not dormant


@pytest.mark.parametrize("case", ["workqueue", "farm", "lagged", "accounts", "autoscale", "inventory"])
def test_loops_are_found_with_their_sign_and_lag(runs, case):
    m, dyn, cut, s = runs[case]
    assert s["loops_R"] == 1.0 and s["loops_P"] == 1.0, (case, s["loops_R"], s["loops_P"])
    assert s["sign_ok"] == 1.0, case
    assert s["decoy_used"] == 0, case
    for lp in m["loops"].values():
        ev = lp["evidence"]
        assert ev["r2"] >= 0.2 and lp["sensor"] in m["stocks"]


def test_the_late_sensor_is_read_late(runs):
    m, dyn, cut, s = runs["lagged"]
    lp = next(iter(m["loops"].values()))
    assert 1200 <= lp["sensor_lag"] <= 2400 and s["lag_ok"] == 1.0


def test_cascades_from_a_value_handed_down(runs):
    for case in ("autoscale", "inventory"):
        m, dyn, cut, s = runs[case]
        assert s["cascades_found"] == 1 and s["depth_found"] == 2, case
        inner = [lp for lp in m["loops"].values() if isinstance(lp["setpoint"], dict)]
        assert inner and inner[0]["setpoint_from"]["handed_as"]


def test_a_decoy_is_never_a_sensor(runs):
    for case, (m, dyn, cut, s) in runs.items():
        assert s["decoy_used"] == 0, case
        sensors = {lp["sensor"] for lp in m["loops"].values()}
        reads = {r["stock"] for r in m["readings"].values() if r.get("stock")}
        assert sensors <= set(m["stocks"]), case
        assert not any(n.startswith("q:") and n not in reads for n in sensors), case


def test_names_hashed_change_nothing():
    a = _record("farm")
    b = _record("farm", blind=True)
    sa = dynscore.score(a[2], dyninfer.bench(dyninfer.infer(*a[:2], a[3])), a[3])["summary"]
    sb = dynscore.score(b[2], dyninfer.bench(dyninfer.infer(*b[:2], b[3])), b[3])["summary"]
    for k in ("stocks_R", "flows_R", "loops_R", "sign_ok", "lag_ok", "skill_1"):
        assert sa[k] == sb[k], k


def test_the_predictor_reads_nothing_after_its_origin():
    events, ps, dyn, cut = _record("workqueue")
    m = dyninfer.infer(events, ps, cut)
    t = cut + 6 * 3600
    early = [e for e in events if e["time"] <= t]
    m2 = dyninfer.infer(early, ps, cut)                       # the same, the record after the origin never there
    a = m["predict"](t, 6, 900.0)
    b = m2["predict"](t, 6, 900.0)
    for s in a:
        assert all(math.isclose(x, y, abs_tol=1e-9) for x, y in zip(a[s], b[s])), s


def test_skill_beats_persistence_where_the_loops_are(runs):
    for case in ("workqueue", "lagged", "farm"):
        assert runs[case][3]["skill_h"] > 0.0, case


def test_bits_add_up_and_count_the_extremes(runs):
    m, *_ = runs["farm"]
    b = m["bits"]
    assert math.isclose(b["total"], b["data"] + b["materializations"] + b["structure"] + b["extremes"]["bits"], abs_tol=0.5)
    assert set(b["by_layer"]) >= {"events", "series", "conservation", "stocks", "flow_laws", "loops"}
    assert b["by_layer"]["conservation"] == 0.0                 # the stocks conserve: their residual costs nothing
    assert all(m["flows"][v].get("drivers") is not None for lp in m["loops"].values() for v in lp["valves"])
    assert all(lp.get("orient") for lp in m["loops"].values())  # each loop's actions oriented: structure, as its sign
    stronger = bits.score(m["record"], m, b_loop=b["b_loop"] + 10)
    assert stronger["total"] < b["total"]                        # the survivorship prior discounts each closed loop


def test_bounded_state_on_a_long_record():
    events, ps, dyn, cut = _record("farm", n=12000)
    m = dyninfer.infer(events, ps, cut)
    g = laws.Grid(m["record"], m, 60.0)
    assert g.ntrain - g.lo <= laws.MOST


@pytest.mark.parametrize("case", ["farm", "inventory"])
def test_a_short_record_cut_after_its_last_event_trains_on_the_grid_it_has(case):
    """A short record cut at the present, an hour after its last event: the training range ran past the grid's end
    (IndexError in laws: the profile on inventory, the laws on farm). It trains on every step the grid has."""
    events, ps, dyn, _ = _record(case, n=40)
    m = dyninfer.infer(events, ps, events[-1]["time"] + 3600)
    g = laws.Grid(m["record"], m, 60.0)
    assert g.ntrain == g.n


def test_the_records_clock_is_read_from_lifecycles_not_kinds_of_event_nor_short_stays_alone():
    """aws-sim replayed (2026-12-04): its record was read 77 times faster than it is (scale 0.013), so no valve was ever
    near enough its controller's record: a Deployment's "states" (the kinds of its last event, read again every few
    seconds) and a pod's seconds before its target registered set the clock, while the targets it then stays in for
    hours were left out, not over yet. A state its objects return to says nothing of the clock, and a stay not over
    counts as long as it has lasted, in a state objects leave (never an end, a finished job)."""
    from ergostat.numbers.dyninfer.record import dwell_scale
    t0, objs = 1.7e9, {}
    for k in range(40):                                  # a kind-log: metrics / deployment / metrics ... seconds apart
        objs[f"d{k}"] = [(t0 + 2 * i, "metrics" if i % 2 else "deployment", f"e{k}-{i}") for i in range(30)]
    pods = {}
    for k in range(20):                                  # a pod 4 s, then a target for good (half of them gone by 1800)
        t = t0 + 30 * k
        pods[f"p{k}"] = [(t, "pod", f"a{k}"), (t + 4, "target", f"b{k}")] + ([(t + 1200, "gone", f"c{k}")] if k % 2 else [])
    cut = t0 + 3600
    scale, slowest = dwell_scale([{"objects": objs}, {"objects": pods}], cut)
    assert scale == 1.0 and slowest and slowest > 300, (scale, slowest)
    scale, slowest = dwell_scale([{"objects": objs}], cut)
    assert (scale, slowest) == (1.0, None)


def test_a_stock_only_a_controllers_own_valves_move_is_never_its_sensor():
    """The workqueue's roster: twelve agents rostered before the first staffing decision, then only the calls take
    from it. Its level is the sum of the controller's own past calls, and its decisions follow it perfectly: never
    what it senses. A backlog its valve drains that arrivals fill is."""
    from ergostat.numbers.dyninfer import loops as lps
    flows = {"roster": {"from": None, "to": "rostered", "times": [0.0] * 12},
             "call": {"from": "rostered", "to": "called", "times": [100.0, 900.0, 1800.0, 2700.0]},
             "arrive": {"from": None, "to": "backlog", "times": [float(t) for t in range(60, 3600, 60)]},
             "admit": {"from": "backlog", "to": "started", "times": [float(t) for t in range(300, 3600, 300)]}}
    assert lps._own_record(flows, ["call"], 50.0, 3600.0) == {"rostered", "called"}
    assert "backlog" not in lps._own_record(flows, ["admit"], 50.0, 3600.0)


def test_a_stock_the_called_agents_work_fills_echoes_the_calls_one_hop_on():
    """The workqueue's items in service: each started by an agent on shift (an act within the agent's phase, the agent
    stock the staffing calls fill). It rises after the calls as the agents on shift do, so it echoes them one hop on and
    is never the staffing loop's sensor; the waiting items those starts drain are not taken by it."""
    from types import SimpleNamespace

    from ergostat.numbers.dyninfer import loops as lps
    rec = SimpleNamespace(materializations=[
        {"name": "agent", "phases": {"on+done+started": ["on", "done", "started"]},
         "orig": {"a1": "on", "s1": "started", "s2": "started", "d1": "done"}},
        {"name": "item", "objects": {}}])
    flows = {"call": {"from": "agent:rostered", "to": "agent:called", "eids": ["c1"]},
             "on": {"from": "agent:called", "to": "agent:on+done+started", "eids": ["a1"]},
             "arrive": {"from": None, "to": "item:arrived", "eids": ["r1", "r2", "r3"]},
             "start": {"from": "item:arrived", "to": "item:started", "eids": ["s1", "s2"]},
             "done": {"from": "item:started", "to": None, "eids": ["d1"]}}
    filled = lps.downstream({"flows": flows}, ["call"])
    assert filled == {"agent:called", "agent:on+done+started"}
    assert lps.taken(rec, flows, filled) == {"item:started"}
    assert lps.taken(rec, flows, {"agent:called"}) == set()          # (the agents not yet on: nothing of theirs)


def test_a_flat_lag_fit_of_few_decisions_says_the_shortest_lag_its_noise_allows():
    """Of a sensor's lags, the shortest whose out-of-sample R² is within what sampling moves it by (``(1 - best) /
    sqrt(n)``, or a tenth of the best, the wider): a staffing level fitted on 47 decisions at R² 0.21 at 3600 s and
    0.15 at 0 s is said at 0 s; a strong fit on many decisions keeps its tenth."""
    from ergostat.numbers.dyninfer import loops as L
    f = lambda lag, r2, n: {"sensor": "s", "lag": lag, "r2": r2, "ok": True, "n": n}        # noqa: E731
    got = L._shortest([f(0, 0.152, 47), f(900, 0.185, 47), f(3600, 0.213, 47)])
    assert [(x["lag"], x["r2_best"]) for x in got] == [(0, 0.213)]
    got = L._shortest([f(0, 0.80, 400), f(900, 0.95, 400)])
    assert [x["lag"] for x in got] == [900]


def test_a_value_handed_object_by_object_is_matched_by_the_words_naming_each_object():
    """aws-sim's ReplicaSets carry each Deployment's spec.replicas, the HPA moving each: four Deployments' values
    interleaved are no one value held across them, so they are matched object by object, by the words naming each
    (the ReplicaSet's app label, the Deployment's name), the Deployment's record stamped a little after; the setpoint
    is their sum (the pods the ReplicaSets hold in all)."""
    import random

    from ergostat.numbers.dyninfer import loops
    rng = random.Random(4)
    evs, t, n = [], 1.7e9, 0
    want = {a: 3 for a in ("web", "api", "search", "checkout")}
    for minute in range(120):
        for a in want:
            if rng.random() < 0.3:
                want[a] = max(1, min(30, want[a] + rng.choice((-2, -1, 1, 2, 3))))
                n += 1
                evs.append({"id": f"rs{n}", "time": t + 60 * minute + rng.random(), "source": "k8s", "type": "rs",
                            "data": {"labels": {"app": a}, "name": f"{a}-x1", "replicas": want[a]}})
                evs.append({"id": f"dp{n}", "time": t + 60 * minute + 2 + rng.random() * 5, "source": "k8s",
                            "type": "deploy", "data": {"name": a, "replicas": want[a]}})
    # (the Deployments a materialization's objects, in states of their own: their records no controller's)
    members = {e["id"]: {e["data"]["name"]: ("scaled" if i % 2 else "steady")}
               for i, e in enumerate(x for x in evs if x["type"] == "deploy")}
    both = record.Record(evs, [])
    assert loops.handed_values(both, {}) == {}          # each family's records alike: neither sets the other
    rec = record.Record(evs, [{"name": "deployment", "members": members}])
    got = loops.handed_values(rec, {})
    assert got == {(("k8s", "rs"), "replicas"): (("k8s", "deploy"), "replicas")}
    assert rec.handed_keys[(("k8s", "rs"), "replicas")][1] == ("labels.app", "name")
    total = loops.handed_series(rec, ("k8s", "deploy"), "replicas", "name")
    assert total[-1][1] == sum(want.values())
    # the same values held across the objects (no key): never matched as one value
    rec.handed_keys = {}
    assert loops.handed_by_object(rec, {}, {}) == {}


def test_a_controller_writing_a_burst_each_pass_decides_once_a_pass():
    """aws-sim's ReplicaSet controller: a pass moves two ReplicaSets, seconds apart, about once a minute while the
    HPA rescales (at two phases of the minute, so no one phase holds), and nothing for a quarter of an hour between.
    Its period, as said (and in its lag), is read from the gaps between its passes (about a minute), not the records'
    shortest gap (seconds: still the period its decisions are fitted at, each record one); a controller writing one
    record a pass keeps its period as before."""
    from ergostat.numbers.dyninfer import loops
    import random
    rng = random.Random(3)
    ts, t = [], 0.0
    for burst in range(4):
        t += 900 + rng.uniform(0, 300)
        for k in range(6):
            t += 60 + rng.uniform(-8, 8) if k else 0.0
            ts += [t, t + rng.uniform(3, 7)]
    ts.sort()
    gaps = sorted(b - a for a, b in zip(ts, ts[1:]))
    assert gaps[2] < 10                                            # (the shortest gap is within a pass)
    starts = loops.passes(ts)
    assert starts is not None and len(starts) == 24, starts
    assert 45 <= loops.period(ts, by_passes=True) <= 75, loops.period(ts, by_passes=True)
    assert loops.period(ts) < 10                                  # (fitted each record a decision, as before)
    one = [60.0 * k + rng.uniform(0, 2) for k in range(40)]        # one record a pass: as before
    assert loops.passes(one) is None
    assert 55 <= loops.period(one, by_passes=True) <= 65


def test_a_catch_all_state_whose_objects_never_leave_their_first_is_no_sensor():
    """A materialization whose objects mostly never leave their first state gets no stocks (modelling3 drafts none), so no
    count of it is a loop's sensor: its other state, entered again and again by another controller's records, echoes
    that controller. A materialization whose states are the kind of its last event keeps its stocks as sensors."""
    from types import SimpleNamespace
    from ergostat.numbers.dyninfer import loops
    stuck = {f"d{i}": [(0.0, "deployment", f"a{i}")] + [(t, "deployment", f"b{i}{t}") for t in range(1, 5)]
             for i in range(99)}
    stuck["d99"] = [(0.0, "deployment", "x"), (1.0, "other", "y")]
    live = {f"p{i}": [(0.0, "pending", f"c{i}"), (1.0, "running", f"e{i}")] for i in range(10)}
    rec = SimpleNamespace(materializations=[{"name": "deployment", "objects": stuck}, {"name": "pod", "objects": live}])
    stocks = {"deployment:other": {"kind": "count", "of": {"materialization": "deployment", "states": ["other"]}},
              "pod:pending": {"kind": "count", "of": {"materialization": "pod", "states": ["pending"]}},
              "on-hand": {"kind": "quantity", "of": {"reading": "x"}}}
    assert set(loops.sensed(rec, stocks)) == {"pod:pending", "on-hand"}
    assert not loops.lifecycle(rec, "deployment")[0] and loops.lifecycle(rec, "pod")[0]


def _replicasets(seed: int = 5):
    """aws-sim's ReplicaSets in small: each record carries the replicas its Deployment wants (``spec``, then held on
    ``status.replicas`` too) and the pods of its app running then (``ready``); the pods are a materialization's objects (pending, then
    running twenty seconds on), each named by its app, a watch's DELETED its last event once scaled down."""
    import random
    rng = random.Random(seed)
    evs, members, n = [], {}, 0
    pods: dict = {a: [] for a in ("web", "api", "search")}
    t0 = 1.7e9

    def pod(t, name, a, state, kind):
        nonlocal n
        n += 1
        evs.append({"id": f"p{n}", "time": t, "source": "k8s", "type": "pod",
                    "data": {"type": kind, "name": name, "labels": {"app": a}}})
        members[f"p{n}"] = {name: state}
    for a in pods:
        for k in range(3):
            pod(t0 - 100, f"{a}-{k}", a, "running", "ADDED")
            pods[a].append([f"{a}-{k}", t0 - 100])
    want = {a: 3 for a in pods}
    made = 3
    for minute in range(90):
        for a in pods:
            if rng.random() > 0.35:
                continue
            t = t0 + 60 * minute + rng.random() * 5
            ready = sum(1 for _nm, up in pods[a] if up <= t)
            want[a] = max(1, min(12, want[a] + rng.choice((-2, -1, 1, 2, 3))))
            evs.append({"id": f"rs{minute}{a}", "time": t, "source": "k8s", "type": "rs",
                        "data": {"labels": {"app": a}, "spec": want[a], "status": {"replicas": want[a],
                                                                                "ready": ready}}})
            while len(pods[a]) < want[a]:
                made += 1
                nm = f"{a}-{made}"
                pod(t + 1, nm, a, "pending", "ADDED")
                pod(t + 21, nm, a, "running", "MODIFIED")
                pods[a].append([nm, t + 21])
            while len(pods[a]) > want[a]:
                nm, _up = pods[a].pop()
                pod(t + 1, nm, a, "running", "DELETED")
    return record.Record(evs, [{"name": "pod", "members": members}])


def test_a_number_its_records_carry_that_reads_a_count_of_objects_named_alike_is_no_decision():
    """A ReplicaSet's ``status.ready`` is the pods of its app running when it writes (object by object, by the app
    label its records and the pods' carry; a pod's DELETED its end): a reading of what it holds, never its decision.
    The replicas it is handed lead the pods (they are made after), so they are no reading; its ``status.replicas``,
    equal to what it is handed record by record, is the setpoint again."""
    from ergostat.numbers.dyninfer import loops
    rec = _replicasets()
    end, names = loops.lives(rec, next(p for p in rec.materializations if p["name"] == "pod"))
    assert sum(1 for v in end.values() if v is not None) >= 5 and "labels.app" in names
    got = loops.counted(rec)
    assert set(got) == {("k8s", "rs")} and set(got[("k8s", "rs")]) == {"status.ready"}, got
    assert got[("k8s", "rs")]["status.ready"][:2] == ("pod", ["running"])
    handed = {(("k8s", "rs"), "spec"): (("k8s", "deploy"), "replicas")}
    assert loops.setpoint_paths(rec, handed) == {("k8s", "rs"): {"status.replicas"}}


def _owned(seed: int = 7, late: bool = False):
    """A ReplicaSet controller in small: each record names its app and carries the replicas it is to hold (``spec``);
    within seconds it makes the pods missing and ends the ones too many (a materialization's objects, ``live`` then
    ``deleted``, each carrying its app); its records come a few a pass, fewer than the pods it moves."""
    import random
    rng = random.Random(seed)
    evs, members, n = [], {}, 0
    pods: dict = {a: [] for a in ("web", "api", "search")}
    t0 = 1.7e9
    made = 0

    def pod(t, name, a, state, kind):
        nonlocal n
        n += 1
        evs.append({"id": f"p{n}", "time": t, "source": "k8s", "type": f"pod.{kind.lower()}",
                    "data": {"type": kind, "name": name, "labels": {"app": a}}})
        members[f"p{n}"] = {name: state}
    want = {a: 3 for a in pods}
    for a in pods:
        for _k in range(3):
            made += 1
            pod(t0 - 100 + made, f"{a}-{made}", a, "live", "ADDED")
            pods[a].append(f"{a}-{made}")
    for minute in range(120):
        for a in pods:
            if rng.random() > 0.3:
                continue
            t = t0 + 60 * minute + rng.random() * 5
            want[a] = max(1, min(14, want[a] + rng.choice((-3, -2, -1, 1, 2, 3))))
            step = 0.5
            gone = abs(len(pods[a]) - want[a])   # (late: its record as it starts says the pods it has, the one
            evs.append({"id": f"rs{minute}{a}", "time": t, "source": "k8s", "type": "rs",   # saying the new replicas
                        "data": {"labels": {"app": a}, **({"status": len(pods[a])} if late else {"spec": want[a]})}})
            if late:                             # (5 s after its last pod)
                evs.append({"id": f"rs{minute}{a}n", "time": t + step * gone + 5, "source": "k8s", "type": "rs",
                            "data": {"labels": {"app": a}, "spec": want[a]}})
            k = 0
            while len(pods[a]) < want[a]:
                made += 1
                k += 1
                pod(t + step * k, f"{a}-{made}", a, "live", "ADDED")
                pods[a].append(f"{a}-{made}")
            while len(pods[a]) > want[a]:
                k += 1
                pod(t + 2 + step * k, pods[a].pop(), a, "deleted", "DELETED")
    return evs, [{"name": "pod", "members": members}]


def test_a_controller_whose_decisions_are_the_objects_it_makes_and_ends_is_fitted_on_its_error_object_by_object():
    """Its records are few a pass; its decisions are the pods it makes and ends (the flows into and out of the live
    pods, named by the app its records name), a pass of them one decision, fitted on the error object by object: the
    replicas its record holds for that app less the app's live pods. Its loop senses the live pods, sign -1, its
    setpoint the number its own records carry (no Deployment hands it here)."""
    import ergostat.numbers.dyninfer as di
    from ergostat.numbers.dyninfer import loops
    evs, projs = _owned()
    m = di.infer(evs, projs, cut=evs[0]["time"] + 0.75 * (max(e["time"] for e in evs) - evs[0]["time"]))
    lp = m["loops"].get("loop:k8s/rs")
    assert lp is not None, m["loops"]
    assert lp["sensor"] == "pod:live" and lp["sign"] == -1 and lp["evidence"]["action"] == "owned"
    assert lp["owned"]["setpoint"] == "spec" and lp["owned"]["key"] == "labels.app"
    assert set(lp["valves"]) == {"pod:(new)->live", "pod:live->deleted"}
    assert lp["evidence"]["r2"] >= 0.9
    rows = loops.owned_rows(m["record"], ("k8s", "rs"), lp["owned"], m["flows"], train_only=False)
    assert rows and all(abs(e - y) < 1e-9 for _t, e, y in rows), rows[:5]


def test_an_owned_pass_reads_the_setpoint_its_record_says_after_its_last_move(monkeypatch):
    """A ReplicaSet makes a pass's pods over seconds and its record saying the new replicas comes after the last of
    them (aws-sim's loops-act: a new one's first record says 0, the next 9 s after its first pod): each pass's error is
    read off the record up to a few seconds after its last move (``loops.OWNED_END``), so every pass acts on its error
    exactly; read after its first move, the bigger passes read the setpoint before."""
    import ergostat.numbers.dyninfer as di
    from ergostat.numbers.dyninfer import loops
    evs, projs = _owned(late=True)
    m = di.infer(evs, projs, cut=evs[0]["time"] + 0.75 * (max(e["time"] for e in evs) - evs[0]["time"]))
    rec, fam = m["record"], ("k8s", "rs")
    owned = loops.owned_valves(rec, fam, "labels.app", m["flows"], set(), 60.0)
    assert set(owned) == {"pod:(new)->live", "pod:live->deleted"}, owned
    info = {"key": "labels.app", "names": owned, "signs": loops.owned_signs(m["flows"], owned, set()),
            "early": loops.OWNED_EARLY, "gap": loops.PASS_GAP, "setpoint": "spec"}
    rows = loops.owned_rows(rec, fam, info, m["flows"], train_only=False)
    assert len(rows) >= 50 and all(abs(e - y) < 1e-9 for _t, e, y in rows), rows[:5]
    monkeypatch.setattr(loops, "OWNED_END", False)
    rows = loops.owned_rows(rec, fam, info, m["flows"], train_only=False)
    assert sum(abs(e - y) > 1e-9 for _t, e, y in rows) >= 0.2 * len(rows)


def test_an_owned_controllers_line_is_not_pulled_by_passes_whose_setpoint_came_late():
    """The line a controller that makes and ends objects follows (``dyndraft.robust_line``): its passes act on the
    error (a + b·error with a 0, b 1), and a few passes made before the record saying their new setpoint (read as made
    at an error of 0) do not pull it off, as they pull the least squares line's intercept."""
    from ergostat.numbers import dyndraft as dd
    pts = [(0.0, float(e), float(e)) for e in (2, 1, 1, 4, 3, 3, 7, 12, -3, -4, -2, -5, -4, -1, -2, -1)]
    pts += [(0.0, 0.0, 5.0), (0.0, 0.0, 8.0)]
    a, b = dd.robust_line(pts)
    assert abs(a) < 1e-9 and abs(b - 1.0) < 1e-9, (a, b)
    a2, b2 = dd.fit_line(pts)
    assert a2 > 0.5                                  # (the least squares line, pulled off)
    assert dd.robust_line(pts[:5]) is None


def test_the_judge_reads_an_owned_valves_moves_by_folding_its_materialization(tmp_path):
    """A valve that makes objects, its moves each object's first event whatever its kind (a change recorded before
    the making it followed): the judge folds the valve's materialization and reads its moves (``loopjudge._folded_moves``),
    not every event of the kinds the moves were made by."""
    from ergostat import model as mdl
    from ergostat.numbers import loopjudge as lj
    (tmp_path / "ergostat.yaml").write_text(
        "name: t\nmaterializations:\n  pod:\n    query: source == 'k8s'\n    key: name\n"
        "    fields: {name: null, app: null, state: {values: [live, deleted]}}\n    events:\n"
        "      deleted: {when: \"data.type == 'DELETED'\", name: data.name, state: \"set('deleted')\"}\n"
        "      added: {when: \"data.type == 'ADDED'\", name: data.name, app: data.app, state: \"set('live')\"}\n"
        "      changed: {when: \"data.type == 'MODIFIED'\", name: data.name}\n")
    spec = mdl.load(tmp_path).spec
    evs, n = [], 0
    for i in range(6):
        t = 100.0 * i
        order = ["MODIFIED", "ADDED"] if i % 2 else ["ADDED", "MODIFIED"]    # (half overtaken by a change)
        for k, typ in enumerate(order + ["MODIFIED", "MODIFIED", "DELETED"]):
            n += 1
            evs.append({"id": f"e{n}", "seq": n, "time": t + k, "source": "k8s", "type": "k8s.watch",
                        "data": {"type": typ, "name": f"p{i}", "app": "web"}})

    class Events:
        def query(self, n=None, source=None, type=None, since=None, until=None):
            return [e for e in evs if e["source"] == source and e["type"] == type and e["time"] <= until]

    class P:
        events = Events()
    made = lj._folded_moves(P(), spec, {"materialization": "pod", "from": None, "to": "live",
                                        "families": [["k8s", "k8s.watch"]]}, 1e9)
    ended = lj._folded_moves(P(), spec, {"materialization": "pod", "from": "live", "to": None, "sink": "deleted",
                                         "families": [["k8s", "k8s.watch"]]}, 1e9)
    assert len(made) == 6 and len(ended) == 6, (made, ended)
    assert all(d["name"] for _t, d in made)
    assert lj._folded_moves(P(), spec, {"materialization": "nope", "families": []}, 1e9) is None


# ---- a loop is a claim that can be wrong (claims: closure and a timing null)

def _decoy(events, ps, kind, seed=1, P=300.0):
    """An open-loop controller added to a record: ``sched`` a cron that follows the daily cycle demand follows,
    ``ff`` one that opens batches as the disturbance came in (feedforward); its batches a materialization of their own, and
    nothing it does reaches anything else."""
    import random
    from bisect import bisect_left
    rng = random.Random(f"decoy/{kind}/{seed}")
    t0, t1 = events[0]["time"], events[-1]["time"]
    first = {}
    for e in events:
        first.setdefault((e["source"], e["type"]), []).append(e["time"])
    arrivals = max(first.values(), key=len)                     # the busiest kind of event: the demand
    out, members, n, t = list(events), {}, 0, t0 + 120.0
    while t < t1:
        if kind == "sched":
            level = 3.0 * (1.0 + 0.6 * math.sin(2 * math.pi * ((t - t0) / 86400.0 - 0.3)))
            k = max(0, round(level + rng.gauss(0, 0.5)))
        else:
            level = (bisect_left(arrivals, t) - bisect_left(arrivals, t - P)) / 4.0
            k = max(0, round(level))
        n += 1
        out.append({"id": f"dc{n:07d}", "time": t, "type": "plan.decision", "source": "ops", "item": None,
                    "data": {"level": round(level, 3), "opened": k}})
        for _ in range(k):
            n += 1
            b, ts = f"b{n:07d}", t + rng.uniform(0.2, 2.0)
            out.append({"id": f"ob{n:07d}", "time": ts, "type": "batch.opened", "source": "ops", "item": None,
                        "data": {"batch": b}})
            members[f"ob{n:07d}"] = {b: "open"}
            tc = ts + rng.expovariate(1 / 1800.0)
            if tc < t1:
                n += 1
                out.append({"id": f"oc{n:07d}", "time": tc, "type": "batch.closed", "source": "ops", "item": None,
                            "data": {"batch": b}})
                members[f"oc{n:07d}"] = {b: "closed"}
        t += P
    out.sort(key=lambda e: e["time"])
    return out, ps + [{"name": "ops:batch", "members": members}]


@pytest.mark.slow
@pytest.mark.parametrize("kind", ["sched", "ff"])
def test_an_open_loop_decoy_is_said_and_never_a_loop(kind):
    events, ps, dyn, cut = _record("workqueue")
    ev2, ps2 = _decoy(events, ps, kind)
    m = dyninfer.infer(ev2, ps2, cut)
    assert not [lp for lp in m["loops"].values() if lp["decides"].startswith("ops/")]
    assert any(lp["decides"] == "queue/staffing.decision" for lp in m["loops"].values())   # the true loop kept
    said = [c for c in m["claims"].values() if c["decides"].startswith("ops/")]
    assert said and all(not c["kept"] and c["why"] for c in said)
    if kind == "ff":                    # (it reads what comes in, and its sensor adds nothing to that)
        assert all("feedforward" in c["why"] for c in said)


def test_closure_is_tested_never_added(runs):
    from ergostat.numbers.dyninfer import claims
    for case, (m, *_rest) in runs.items():
        for name, c in m["claims"].items():
            assert c["inferred"] and "closure" in c, (case, name)
            if c["kept"]:
                assert not c["closure"].startswith("open"), (case, name)
            lp = m["loops"].get(name)
            if lp is not None and lp.get("valves"):
                assert claims.closure(m, lp).startswith("closed"), (case, name)
    # (a driver added for a loop is one its flow's law is better with, out of sample, and is said as such)
    for case, (m, *_rest) in runs.items():
        for f, x in m["flows"].items():
            for ln in x.get("linked") or []:
                assert ln["driver"] in x["drivers"] and ln["tested"], (case, f)


def test_a_loop_on_too_few_decisions_is_no_stronger_than_its_decisions_shifted_and_is_said():
    events, ps, dyn, cut = _record("inventory")                 # (9 of the planner's decisions before the cut)
    m = dyninfer.infer(events, ps, cut)
    c = next(c for c in m["claims"].values() if c["decides"] == "supply/plan.target")
    assert not c["kept"] and c["p"] > 0.05 and "shifted in time" in c["why"]
    assert all(lp["decides"] != "supply/plan.target" for lp in m["loops"].values())
    assert any(lp["decides"] == "supply/reorder.review" for lp in m["loops"].values())   # (its inner loop kept)
    from ergostat.numbers import dyndraft
    said = dyndraft.refused_claims(m, set())
    assert any(d["decides"] == "supply/plan.target" and d["unexpressed"].startswith("not a loop") for d in said)


def test_a_slip_rate_above_the_band_is_a_relation():
    from ergostat.numbers.dyninfer import claims
    assert claims.band(0.0).endswith("a program could do this")
    assert claims.band(0.3) == "it follows its law mostly"
    assert claims.band(0.7).startswith("a relation")
    m = {"loops": {"loop:x": {"name": "loop:x", "decides": "x", "sensor": "s", "valves": ["f"], "slips": 0.7,
                              "evidence": {"r2": 0.5}}},
         "stocks": {"s": {}}, "flows": {"f": {"from": None, "to": "s"}}}
    out = claims.judge(m, n=0)
    assert out["loop:x"]["kept"] and m["loops"]["loop:x"]["relation"] and out["loop:x"]["why"].startswith("a relation")


def test_a_slip_share_is_a_relation_only_where_it_is_measured():
    """The slip mixture's share is evidence only on enough moves of more than one size: moves all one size (a
    threshold's step) are coded exactly by their own distribution, so a share of 0.95 there says nothing of slips (a
    held-out support desk's breaks rule, slip 0 by construction, was made a relation that way)."""
    from ergostat.numbers.dyninfer import claims

    def lp(eps, moves, sizes):
        return {"name": "loop:x", "decides": "x", "sensor": "s", "valves": ["f"],
                "evidence": {"slips": eps, "hazard": {"eps": eps, "moves_train": moves, "sizes": sizes}}}
    assert not claims.relation(lp(0.95, 40, 1)) and "one size" in claims.slips_shown(lp(0.95, 40, 1), 0.95)
    assert not claims.relation(lp(0.95, 5, 3)) and "5 moves" in claims.slips_shown(lp(0.95, 5, 3), 0.95)
    assert not claims.relation(lp(0.65, 20, 3))             # (above the cut, not by two standard errors)
    assert claims.relation(lp(0.9, 60, 4))
    m = {"loops": {"loop:x": lp(0.95, 40, 1)}, "stocks": {"s": {}}, "flows": {"f": {"from": None, "to": "s"}}}
    out = claims.judge(m, n=0)
    assert out["loop:x"]["kept"] and not m["loops"]["loop:x"].get("relation") and out["loop:x"]["band"] is None
    assert "one size" in out["loop:x"]["slips_unshown"]
    assert "not measured" in m["loops"]["loop:x"]["held"]   # (neither a relation nor written: held, said why)
    m = {"loops": {"loop:x": lp(0.3, 40, 1)}, "stocks": {"s": {}}, "flows": {"f": {"from": None, "to": "s"}}}
    claims.judge(m, n=0)
    assert not m["loops"]["loop:x"].get("held")              # (a share under the cut, unmeasured: written as found)


class _Rec:
    """The parts of a ``Record`` ``claims.unmodelled`` reads."""

    def __init__(self, rows, materializations=()):
        self.by_fam, self.data, self.other_fams = {}, {}, []
        self.materializations = list(materializations)
        for i, (fam, data, taken) in enumerate(rows):
            self.by_fam.setdefault(fam, []).append(f"e{i}")
            self.data[f"e{i}"] = data
            if not taken and fam not in self.other_fams:
                self.other_fams.append(fam)


def test_closure_is_untested_where_the_record_holds_objects_no_materialization_takes(monkeypatch):
    """A way back the model does not hold cannot be shown missing: tickets no materialization takes (each record a new id,
    named by other records too) leave a loop not shown closed untested, never open; a controller's own records (its
    settings, few values) are no such objects."""
    from ergostat.numbers.dyninfer import claims, laws
    monkeypatch.setattr(laws, "link", lambda *a, **k: None)
    rows = [(("desk", "ticket.opened"), {"ticket": f"t{i}"}, False) for i in range(20)]
    rows += [(("desk", "ticket.assigned"), {"ticket": f"t{i}", "agent": f"a{i % 3}"}, False) for i in range(20)]
    rows += [(("boss", "call"), {"pool": "p1", "n": i}, False) for i in range(20)]
    m = {"loops": {}, "stocks": {"s": {"of": {"materialization": "queue"}}, "v": {"of": {"materialization": "agent"}}},
         "flows": {"f": {"from": None, "to": "v", "materialization": "agent"}}}
    lp = {"name": "loop:boss/call", "decides": "boss/call", "sensor": "s", "valves": ["f"]}
    agents = [{"name": "agent", "objects": {"a0": [], "a1": [], "a2": []}}]
    m["record"] = _Rec(rows, agents)
    assert {f[1] for f in claims.unmodelled(m["record"])} == {"ticket.opened", "ticket.assigned"}
    assert claims.closure(m, lp, step=60.0).startswith("untested: the record holds the lives of objects")
    m["record"] = _Rec(rows, [{"name": "agent", "objects": {"b0": []}}])   # (they name none of its objects: open)
    assert claims.closure(m, lp, step=60.0) == "open"
    m["record"] = _Rec([r for r in rows if r[0][0] == "boss"], agents)     # (its own records alone: open, as before)
    assert claims.closure(m, lp, step=60.0) == "open"


def test_a_loop_whose_valves_only_drain_what_it_senses_on_their_counts_alone_is_refused():
    """A ticket's assignment draining the agents called, every 2 s, correlates with the agents called as any outflow
    with its source: found by the counts alone (the search's screen), it is the stock's own law, not a controller."""
    from ergostat.numbers.dyninfer import claims
    m = {"loops": {"loop:x": {"name": "loop:x", "decides": "x", "sensor": "s", "valves": ["f"],
                              "evidence": {"surrogate_r": 0.5}}},
         "stocks": {"s": {}, "t": {}}, "flows": {"f": {"from": "s", "to": "t"}}}
    assert claims.drains_only(m, m["loops"]["loop:x"])
    out = claims.judge(m, n=0)
    assert not out["loop:x"]["kept"] and "drain" in out["loop:x"]["why"] and not m["loops"]
    lp = {"name": "loop:y", "decides": "y", "sensor": "s", "valves": ["f"], "evidence": {"surrogate_r": 0.5, "r2": 0.4}}
    assert not claims.drains_only(m, lp)        # (a fit of its records says more)
    lp = {"name": "loop:y", "decides": "y", "sensor": "t", "valves": ["f"], "evidence": {"surrogate_r": 0.5}}
    assert not claims.drains_only(m, lp)        # (it fills what it senses)


def test_a_finders_own_null_joins_the_false_discovery_rate():
    from ergostat.numbers.dyninfer import claims
    def lp(name, p):
        return {"name": name, "decides": name, "sensor": "s", "valves": ["f"], "evidence": {"r2": 0.5, "p": p}}
    m = {"loops": {"a": lp("a", 0.001), "b": lp("b", 0.4)}, "stocks": {"s": {}}, "flows": {"f": {"from": None, "to": "s"}}}
    out = claims.judge(m)
    assert out["a"]["kept"] and out["a"]["null"] == "its finder's own null"
    assert not out["b"]["kept"] and "its finder's null" in out["b"]["why"] and set(m["loops"]) == {"a"}


def test_an_owned_controllers_period_and_lag_are_read_off_its_passes_not_its_records():
    """A controller whose decisions are the objects it makes and ends writes a record for each object it acts on,
    seconds apart, so its records' spacing says nothing of how often it decides; its passes (its objects' passes taken
    together) come a minute apart or more (it acts each minute only where there is something to do): its period is
    their median gap, and its lag the mean wait from a change to its next pass, from 30 s (a pass every minute) up,
    never a second (``loops.owned_timing``)."""
    import ergostat.numbers.dyninfer as di
    from ergostat.numbers.dyninfer import loops
    evs, projs = _owned()
    m = di.infer(evs, projs, cut=evs[0]["time"] + 0.75 * (max(e["time"] for e in evs) - evs[0]["time"]))
    lp = m["loops"]["loop:k8s/rs"]
    t = lp["owned"]["timing"]
    assert 55 <= t["period"] <= 125 and lp["period_s"] == pytest.approx(t["period"], abs=0.01), t
    assert 25 <= lp["lag_s"] <= 90, lp["lag_s"]
    assert t["passes"] >= 20 and loops.OWNED_TIMING


def _cascade(seed: int = 3):
    """An autoscaler over the ReplicaSet controller of ``_owned`` in small: each minute it writes a record for each app
    with the CPU it read (``cpu``), its target (``target``, 60), its bounds and the replicas it wants (``desired``):
    the CPU of the record before times the replicas over the target, rounded up, within its bounds; the ReplicaSet's
    record then carries the new replicas, and it makes or ends the pods."""
    import math
    import random
    rng = random.Random(seed)
    evs, members, n = [], {}, 0
    t0 = 1.7e9
    apps = ("web", "api", "search")
    pods: dict = {a: [] for a in apps}
    want = {a: 4 for a in apps}
    load = {a: 240.0 for a in apps}
    made = 0

    def pod(t, name, a, state, kind):
        nonlocal n
        n += 1
        evs.append({"id": f"p{n}", "time": t, "source": "k8s", "type": f"pod.{kind.lower()}",
                    "data": {"type": kind, "name": name, "labels": {"app": a}}})
        members[f"p{n}"] = {name: state}
    for a in apps:
        for _k in range(4):
            made += 1
            pod(t0 - 100 + made, f"{a}-{made}", a, "live", "ADDED")
            pods[a].append(f"{a}-{made}")
    cpu = {a: 60.0 for a in apps}
    for minute in range(150):
        for a in apps:
            load[a] = max(60.0, min(900.0, load[a] * math.exp(rng.gauss(0, 0.12))))
            t = t0 + 60 * minute + 10 + rng.random() * 5
            new = max(2, min(14, math.ceil(want[a] * cpu[a] / 60.0)))
            if abs(cpu[a] / 60.0 - 1) <= 0.1:
                new = want[a]
            want[a] = new
            cpu[a] = min(100.0, round(load[a] / want[a]))
            evs.append({"id": f"h{minute}{a}", "time": t, "source": "k8s", "type": "hpa",
                        "data": {"name": a, "target": 60, "min": 2, "max": 14, "cpu": cpu[a], "desired": want[a]}})
            if len(pods[a]) == want[a]:
                continue
            evs.append({"id": f"rs{minute}{a}", "time": t + 2, "source": "k8s", "type": "rs",
                        "data": {"labels": {"app": a}, "spec": want[a]}})
            k = 0
            while len(pods[a]) < want[a]:
                made += 1
                k += 1
                pod(t + 2 + 0.5 * k, f"{a}-{made}", a, "live", "ADDED")
                pods[a].append(f"{a}-{made}")
            while len(pods[a]) > want[a]:
                k += 1
                pod(t + 4 + 0.5 * k, pods[a].pop(), a, "deleted", "DELETED")
    evs.sort(key=lambda e: e["time"])
    return evs, [{"name": "pod", "members": members}]


def test_a_cascades_outer_loop_senses_the_reading_its_own_records_carry():
    """An autoscaler's records carry what it read (CPU) beside the replicas it wants, object by object, and hand those
    to the ReplicaSet controller's setpoint: its loop senses its reading (no stock), the replicas' change against the
    CPU of the record before, out of sample, sign +1, its setpoint the target its records carry (60), its bounds left
    out; the outer loop of a cascade over the owned loop, which is handed its setpoint (``loops.read_loop``)."""
    import ergostat.numbers.dyninfer as di
    evs, projs = _cascade()
    m = di.infer(evs, projs, cut=evs[0]["time"] + 0.75 * (max(e["time"] for e in evs) - evs[0]["time"]))
    inner, outer = m["loops"].get("loop:k8s/rs"), m["loops"].get("loop:k8s/hpa")
    assert inner is not None and outer is not None, m["loops"]
    assert outer["sensor"] == "read:k8s/hpa:cpu" and outer["sign"] == 1 and outer["setpoint"] == 60
    assert outer["reading"]["decision"] == "desired" and outer["reading"]["key"] == "name"
    assert outer["reading"]["lag"] == 1 and set(outer["reading"]["bounds"]) <= {"min", "max"} and outer["reading"]["bounds"]
    assert inner["setpoint"] == {"loop": "loop:k8s/hpa"} and inner["setpoint_from"]["by"] == "labels.app"
    # (its lag: half its period to its next pass, and the age of the reading it acts on, a record before: a minute)
    assert 80 <= outer["lag_s"] <= 100 and 55 <= outer["period_s"] <= 65, (outer["lag_s"], outer["period_s"])


def test_a_list_of_one_map_is_read_as_that_map():
    """An autoscaler's one metric is a list of one (``status.currentMetrics``): its numbers are read as ``[0]``'s; a
    list of several is left out, as before."""
    got = record.numbers({"status": {"currentMetrics": [{"resource": {"current": {"averageUtilization": 54}}}],
                                     "several": [{"a": 1}, {"a": 2}], "n": 3}})
    assert got == {"status.currentMetrics[0].resource.current.averageUtilization": 54.0, "status.n": 3.0}


def test_a_kinds_records_that_are_no_objects_life_are_a_family_of_their_own():
    """A materialization's catch-all kind takes the pods' Events (a stateful materialization's objects' events) and the
    autoscalers' records alike: the records apart are a family of their own (``record.REST``), so a controller among
    them is read as one; the objects' events stay where they were."""
    evs, members, kinds = [], {}, {}
    for i in range(64):
        evs.append({"id": f"e{i}", "time": 1.7e9 + i, "source": "k8s", "type": "watch", "data": {"n": i}})
        kinds[f"e{i}"] = "other" if i < 60 else "deployment"     # (the watch read as several kinds: told apart)
        if i >= 60:
            continue
        if i % 2:
            members[f"e{i}"] = {f"pod-{i}": "live" if i % 4 == 1 else "gone"}
    projs = [{"name": "deployment", "members": {}, "kinds": kinds},
             {"name": "pod", "members": members, "kinds": {e: "live" for e in members}}]
    rec = record.Record(evs, projs)
    rest = ("k8s", "watch", "deployment.other-rest")
    assert rest in rec.other_fams and len(rec.by_fam[rest]) == 30
    assert rec.fam["e1"] != rest and rec.fam["e0"] == rest


def test_a_read_loop_is_judged_on_its_reading_held_out(tmp_path):
    """The judge holds a cascade's outer loop on a reading out as any loop: each record since, object by object, its
    level's change against the reading of the record before, a record at a bound left out, scored against the line its
    fit said; it passes with skill, and the change pipeline verifies it so (``loopjudge._held_out_read``)."""
    import ergostat.numbers.dyninfer as di
    from ergostat import model as mdl
    from ergostat.numbers import loopjudge as lj
    from ergostat.store import Project
    evs, projs = _cascade()
    t0, t1 = evs[0]["time"], max(e["time"] for e in evs)
    cut = t0 + 0.5 * (t1 - t0)
    m = di.infer([e for e in evs if e["time"] <= cut], projs, cut=cut)
    outer = m["loops"]["loop:k8s/hpa"]
    (tmp_path / "ergostat.yaml").write_text("name: t\n")
    p = Project(mdl.load(tmp_path))
    for e in evs:
        if e["type"] == "hpa":
            p.events.add("hpa", source="k8s", at=e["time"], data=e["data"])
    loop = {"decides": ["k8s", "hpa"], "outer": True, "reading": outer["reading"]}
    got = lj._held_out_read(p, p.model.spec, loop, loop["decides"], cut, t1 + 1)
    v, why = lj.verdict(got, outer["reading"]["fit"][1])
    assert got["n"] >= 100 and v == "passed", (got, why)
    x = {"loop": loop}
    assert lj.verify(p, p.model.spec, x, cut, t1 + 1)[0] == "verified"


def test_a_kept_loop_its_timing_null_never_tested_says_so():
    """A loop kept without a timing test (found object by object, or its controller's search not at hand) is drafted
    as untested, never in words that read as if it had passed; one kept on its finder's own null says that null."""
    from ergostat.numbers.dyninfer import claims
    c = {"closure": "closed", "kept": True, "null": "untested: its controller's search not at hand"}
    assert claims.says(c) == "closure: closed; timing untested: its controller's search not at hand"
    c = {"closure": "closed", "kept": True, "p": 0.001, "null": "its finder's own null"}
    assert claims.says(c) == "closure: closed; stronger than its finder's null"
    c = {"closure": "closed", "kept": True, "p": 0.001, "shifts": 99}
    assert claims.says(c) == "closure: closed; stronger than its decisions shifted in time"


def test_a_flow_into_a_state_with_no_stock_is_drafted_to_a_cloud():
    """A held-out cluster's autoscaler acts through workers leaving ready for draining, a state its objects pass
    through with no stock drafted: the flow goes to a cloud (its state said), so the ready stock conserves and the loop
    no longer waits for a flow that never comes; a flow that makes objects of a state with no stock is none."""
    from ergostat.numbers import dyndraft
    assert dyndraft._sink({"from": "w:ready", "to": None, "into": "draining", "sink": None}, "w") == "draining"
    assert dyndraft._sink({"from": "w:ready", "to": None, "into": "gone", "sink": "gone"}, "w") == "gone"
    assert dyndraft._sink({"from": "w:ready", "to": "w:busy", "into": "busy"}, "w") is None
    assert dyndraft._sink({"from": None, "to": None, "into": "draining", "sink": None}, "w") is None
