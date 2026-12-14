"""Stage 3 of the joint structure search (ergostat/numbers/dyninfer/search, docs/proposals/joint-structure-search.md
section 16): the search improves stage 1's layered result by the joint score, on the dynamics bench's generator, and
keeps the owner's rules; the gated law form (``laws.gates``) stops inventory's backorder trap winning."""

from __future__ import annotations

import json

import sys
from pathlib import Path

import pytest

from ergostat.numbers.dyninfer import bits as bt
from ergostat.numbers.dyninfer import search as sr
from ergostat.numbers.dyninfer.record import Record
from ergostat.numbers.dyninfer.search import moves as mv
from ergostat.numbers.dyninfer.search import materializations as pj
from ergostat.numbers.dyninfer.search import system

BENCH = Path(__file__).resolve().parent.parent / "research" / "materialization-inference" / "bench"
sys.path.insert(0, str(BENCH))

import bench  # noqa: E402
import dyntraps  # noqa: E402
import methods  # noqa: E402


def _case(tmp: Path, case: str, seed: int):
    d = bench.make_one(tmp, "small", "dyn", case, seed)
    events, _, _ = bench.load(d)
    cut_i = max(0, int(len(events) * bench.CUT) - 1)
    return d, events, cut_i


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    return tmp_path_factory.mktemp("dynsearch")


@pytest.mark.slow
def test_gate_stops_the_backorder_trap(data):
    """inventory-101: the truth's backorders, a law of stock levels, lose to the structure without the backorder flow
    (stage 2's weakness); gated by the shelf's emptiness (chosen on the training record, ``laws.gates``), they win."""
    d, _, _ = _case(data, "inventory", 101)
    ds = dyntraps.Dataset(d)
    step = bt.step_for(Record(ds.events, ds.materializations(ds.rows), ds.cut))
    out = {}
    for gates in (False, True):
        dyntraps.GATES = gates
        try:
            m = dyntraps.truth_model(ds, ds.rows, step)
        finally:
            dyntraps.GATES = True
        m["materialization_bits"] = 0.0
        sc = bt.Scorer(m["record"], step)
        f = "inventory:order:placed->backordered"
        if gates:
            gt = m["flows"][f].get("gate") or {}
            assert gt.get("when") == "empty" and gt.get("stock", "").startswith("q:"), gt
        out[gates] = sc.score(dyntraps.drop_flow(m, f))["total"] - sc.score(m)["total"]
    assert out[False] <= 0 < out[True], out


def test_gate_chosen_only_where_the_events_take_the_stock(data):
    """A gate's stock is one whose units the same events take: none on a case with no such stock."""
    d, _, _ = _case(data, "farm", 101)
    ds = dyntraps.Dataset(d)
    step = bt.step_for(Record(ds.events, ds.materializations(ds.rows), ds.cut))
    m = dyntraps.truth_model(ds, ds.rows, step)
    assert not any(x.get("gate") for x in m["flows"].values())


@pytest.mark.slow
def test_search_re_roots_accounts(data):
    """accounts-202: modelling2's key search keys the requests (stage 1 finds nothing on them); the search keys the
    same events by the customer, its state set by the routes that come once a customer, and the onboarding loop is found
    on it. (The object-centric front end drafts the customer itself: the key search's drafts are what is re-rooted.)"""
    _, events, cut_i = _case(data, "accounts", 202)
    train = events[:cut_i + 1]
    projs = methods.modelling2(train, events, front="infer")
    m = sr.improve(events, projs, float(events[cut_i]["time"]), budget_s=60)
    got = m["search"]
    kinds = [c["kind"] for c in got["changes"]]
    assert any(k in ("re-key a materialization", "add a materialization") for k in kinds), kinds
    cust = [p for p in m["materializations"] if pj.is_spec(p) and p.get("rule") == "field"]
    assert cust and all(set(p["key"].values()) == {"data.customer"} for p in cust)
    assert any(lp["decides"] == "onboarding/invite.decision" for lp in m["loops"].values())
    assert got["score"] < got["start"]
    props = sr.proposals(m)
    assert props["materializations"] and "data.customer" in props["materializations"][0]["yaml"]


@pytest.mark.slow
def test_search_adds_the_pool_workqueue(data):
    """workqueue-202: modelling2 leaves the agents out (12 objects); the prototype proposer finds their key, the
    materialization pays by the stocks and the staffing loop it lets the layers above find, sensing the waiting items."""
    _, events, cut_i = _case(data, "workqueue", 202)
    projs = methods.modelling2(events[:cut_i + 1], events)
    m = sr.improve(events, projs, float(events[cut_i]["time"]), budget_s=60, challengers=False)
    names = [p["name"] for p in m["materializations"]]
    assert any(n.startswith("agent") for n in names), names
    lp = m["loops"].get("loop:queue/staffing.decision")
    assert lp is not None and lp["sensor"].endswith(":arrived") and lp["sign"] == 1


def _ctx(data, case="fulfil", seed=101, declared=()):
    _, events, cut_i = _case(data, case, seed)
    projs = methods.modelling2(events[:cut_i + 1], events)
    return system.Context(events, projs, float(events[cut_i]["time"]), declared=declared), projs


def test_owner_rules(data):
    """The dormant backlog is never removed; a declared materialization is never changed; a key is one materialization's."""
    ctx, projs = _ctx(data, "fulfil", 101)
    m = ctx.system([])
    dormant = [s for s, x in m["stocks"].items() if x.get("dormant")]
    assert dormant
    for s in dormant:
        assert mv.RemoveStock(target=s).apply(system.clone(m), ctx) is False
    assert not any(isinstance(c, mv.RemoveStock) and c.kw["target"] in dormant
                   for c in sr.proposers.parts(m, ctx))
    p0 = projs[0]["name"]
    ctx2, _ = _ctx(data, "fulfil", 101, declared=(p0,))
    base = ctx2.materializations([])
    assert mv.MergeStates(target=p0, a="a", b="b").apply_materializations(base, ctx2) is None
    assert mv.Rekey(target=p0, spec={"name": "x", "key": {"f/t": "data.x"}}).apply_materializations(base, ctx2) is None
    kp = pj.key_paths(base[0], ctx2.ev)
    same = {"name": "twin", "key": dict(kp), "rule": "type", "states": {}}
    assert mv.AddMaterialization(spec=same).apply_materializations(base, ctx2) is None


def test_scores_by_the_cone_equal_a_full_score(data):
    """The search's scorer keeps each part's bits by its signature: a change set scored after others equals a fresh
    scorer's score of it."""
    ctx, _ = _ctx(data, "farm", 101)
    m0 = ctx.system([])
    ctx.score(m0)
    cands = (sr.proposers.parts(m0, ctx) + sr.proposers.loops(m0, ctx))[:12]
    assert cands
    for c in cands:
        m = ctx.system([c])
        got = ctx.score(m)
        fresh = bt.Scorer(ctx.scorer.rec, ctx.step).score(m)["total"]
        assert abs(got - fresh) <= 1e-6 * abs(fresh) + 1e-3, c.label()


def test_population_and_greedy_never_worse(data):
    """Every scheduler ends at a system no worse than where it started (held-out bits)."""
    _, events, cut_i = _case(data, "farm", 102)
    projs = methods.modelling2(events[:cut_i + 1], events)
    for mode in ("greedy", "population"):
        got = sr.search(events, projs, float(events[cut_i]["time"]), budget_s=20, mode=mode, challengers=False)
        assert got["score"] <= got["start"] + 1e-6, mode
        assert got["history"]


def test_materialization_draft_says_the_spec():
    spec = {"name": "customer@route", "key": {"api/request.completed": "data.customer"}, "rule": "field",
            "field": "data.route", "values": {"/signup": "/signup", "/billing/cancel": "/billing/cancel"}}
    import yaml
    d = sr.changes.materialization_draft(spec)
    body = yaml.safe_load(d["yaml"])
    assert body["key"] == "customer" and set(body["fields"]["state"]["values"]) == {"/signup", "/billing/cancel"}
    assert all("data.route" in k["when"] and k[body["key"]] == "str(data.customer)" for k in body["events"].values())


@pytest.mark.slow
def test_per_object_aggregated(data):
    """workqueue-202 with the agents given as a discrete-event model (one state per agent and kind of event, 0 or 1
    each: the owner's per-object warning): the search proposes the aggregate (counts by kind of event) and the bits
    take it."""
    _, events, cut_i = _case(data, "workqueue", 202)
    projs = methods.modelling2(events[:cut_i + 1], events)
    per = {}
    for e in events:
        if e.get("source") == "staff" and (e.get("data") or {}).get("agent"):
            a = e["data"]["agent"]
            per[e["id"]] = {a: f"{e['type']}@{a}"}
    projs = projs + [{"name": "agents", "members": per}]
    ctx = system.Context(events, projs, float(events[cut_i]["time"]))
    m0 = ctx.system([])
    agg = [c for c in sr.proposers.keys(m0, ctx, ctx.materializations([])) if isinstance(c, mv.Aggregate)]
    assert [c.kw["target"] for c in agg] == ["agents"]
    s0 = ctx.score(m0)
    m1 = ctx.system(agg)
    assert ctx.score(m1) < s0 - sr.schedule.EPS * agg[0].price()
    assert len([s for s in m1["stocks"] if s.startswith("agents:")]) < len([s for s in m0["stocks"]
                                                                            if s.startswith("agents:")])


def test_search_budget_is_work_not_wall_time(data, monkeypatch):
    """A pass is bounded by its work (systems scored, materialization sets built), never by the host's speed: on a clock
    that runs a hundred times slower the search judges the same moves and ends at the same system (a replay's model
    does not depend on how busy the machine was); a small budget stops it, and says so."""
    from ergostat.numbers.dyninfer.search import schedule
    _, events, cut_i = _case(data, "workqueue", 202)
    projs = methods.modelling2(events[:cut_i + 1], events)
    cut = float(events[cut_i]["time"])
    a = sr.search(events, projs, cut, work=400, budget_s=None, challengers=False)
    assert a["stopped"] == "work" and 400 <= a["work"] < 400 + len(events), (a["stopped"], a["work"])
    real = schedule.time.perf_counter
    ticks = {"n": 0}

    def slow():                                     # (each reading a second later than the last: a loaded host)
        ticks["n"] += 1
        return real() + ticks["n"]
    monkeypatch.setattr(schedule.time, "perf_counter", slow)
    b = sr.search(events, projs, cut, work=400, budget_s=None, challengers=False)
    assert [h["move"] for h in a["history"]] == [h["move"] for h in b["history"]]
    assert [c.label() for c in a["changes"]] == [c.label() for c in b["changes"]]
    assert sr.search(events, projs, cut, work=None, budget_s=None, challengers=False)["stopped"] is None


def test_challenger_roots_change_the_materializations(data, monkeypatch):
    """A challenger whose root leaves the materializations as they are is the current system again: never improved nor
    judged as one."""
    from ergostat.numbers.dyninfer.search import schedule
    ctx, projs = _ctx(data, "farm", 101)
    p0 = projs[0]["name"]
    same = mv.Rekey(target=p0, spec={"name": "same", "key": {"no/such": "data.nothing"}})
    monkeypatch.setattr(schedule.pr, "keys", lambda m, c, p: [same])
    monkeypatch.setattr(mv.Rekey, "apply_materializations", lambda self, projs_, ctx_: None)
    got = schedule.challenge(ctx, [], ctx.score(ctx.system([])), schedule.Budget(None))
    assert got["challengers"] == [] and got["winner"] is None


def test_a_time_never_keys_a_materialization():
    """Readings of one minute share their time across kinds of event (aws-sim's lb.metrics, app.metrics, load.minute):
    a time recurs across families as a key's values do, but names no object (projinfer's ``keyable``); an id does."""
    evs = []
    for m in range(30):
        t = f"2026-11-20T08:{m:02d}:00Z"
        for fam in ("lb.metrics", "app.metrics"):
            evs.append({"id": f"{fam}{m}", "time": 1.7e9 + 60 * m, "source": "s", "type": fam,
                        "data": {"time": t, "pod": f"p{m % 5}"}})
        evs.append({"id": f"h{m}", "time": 1.7e9 + 60 * m, "source": "s", "type": "heartbeat", "data": {"up": 1}})
    ev = pj.Events(evs)
    prof = pj.Profiles(ev)
    proto = pj.Prototypes(prof, [], ev)
    assert not proto.eligible(("s/lb.metrics", "data.time"))
    assert proto.eligible(("s/lb.metrics", "data.pod"))


def test_a_gauge_read_every_15_minutes_never_keys_a_materialization():
    """A queue's depth read every 15 minutes (the workqueue's gauge, and each staffing decision logging it) moves by a
    few each reading, more than a tenth of its range, and was keyed as objects by a 300-event record: its whole numbers
    rise and fall from one reading to the next (von Neumann's ratio 0.3), where a pool's numbered members, called in
    turn or at random, jump (1.2 to 2): those may still be keys."""
    import random
    rng = random.Random(3)
    depth = [0, 1, 0, 0, 0, 4, 7, 4, 3, 2, 0, 3, 3, 1, 1, 4, 3, 2, 6, 6, 6, 7, 9, 9, 8, 9, 9, 10, 10, 10, 11, 11, 15,
             12, 10, 11, 9, 4, 6, 2, 3]
    evs = []
    for k, d in enumerate(depth):
        t = 1.7e9 + 900 * k
        evs.append({"id": f"d{k}", "time": t, "source": "q", "type": "depth", "data": {"value": d}})
        evs.append({"id": f"s{k}", "time": t + 53, "source": "q", "type": "decision", "data": {"depth": d}})
    ev = pj.Events(evs)
    prof = pj.Profiles(ev)
    proto = pj.Prototypes(prof, [], ev)
    assert prof.profile[("q/depth", "data.value")]["level"]
    assert not proto.eligible(("q/depth", "data.value"))
    assert not proto.eligible(("q/decision", "data.depth"))
    turn = [str(1 + k % 8) for k in range(41)]
    shuffled = [str(rng.randint(1, 8)) for _ in range(41)]
    assert not pj._level(turn, 8 / 41) and not pj._level(shuffled, 8 / 41)
    assert not any(set(g["key"]) == {"q/depth", "q/decision"} for g in pj.groups(prof, proto))


def test_a_loop_stage_1_finds_survives_a_search_that_loses_it(data):
    """aws-sim (2026-12-04): stage 1 found the ReplicaSet controller's loop on two hours of the replay, and the
    search's result had none (its re-keys took the family its controller is, and it learns on less of the record).
    A loop stage 1 finds that the result lacks brings back the change that lost it, left out."""
    _, events, cut_i = _case(data, "farm", 101)
    projs = methods.modelling2(events[:cut_i + 1], events)
    cut = float(events[cut_i]["time"])
    base = sr.realise(events, projs, cut, [])
    assert base["loops"], "farm-101: stage 1 finds the dispatcher's loop"
    name = next(iter(base["loops"]))
    lose = mv.RemoveLoop(target=name)
    got = {"changes": [lose], "pinned": mv.PinLoops(loops=[], removed=[base["loops"][name]["decides"]])}
    m = sr.realise(events, projs, cut, got["changes"] + [got["pinned"]])
    assert name not in m["loops"]
    m2, out = sr.keep_loops(events, projs, cut, got, m)
    assert name in m2["loops"] and out == [lose.label()] and got["changes"] == []


def test_realisations_sharing_one_context_make_the_same_models(data):
    """``improve`` makes its model and ``keep_loops``'s base and tries in one context (``final_context``): a materialization
    set built once, the gauges' selections shared. Each model is the one a context of its own makes, in any order."""
    _, events, cut_i = _case(data, "farm", 101)
    projs = methods.modelling2(events[:cut_i + 1], events)
    cut = float(events[cut_i]["time"])
    name = next(iter(sr.realise(events, projs, cut, [])["loops"]))
    lose = [mv.RemoveLoop(target=name)]

    def said(m):
        return (json.dumps(m["bits"], sort_keys=True, default=str), sorted(m["stocks"]), sorted(m["flows"]),
                sorted((k, lp["decides"], lp.get("sensor")) for k, lp in m["loops"].items()))
    ctx = sr.final_context(events, projs, cut)
    shared = [said(sr.realise(events, projs, cut, c, ctx=ctx)) for c in (lose, [], lose)]
    alone = [said(sr.realise(events, projs, cut, c)) for c in (lose, [], lose)]
    assert shared == alone and shared[0] == shared[2] and shared[0] != shared[1]


def test_the_search_reads_a_family_as_the_kinds_the_models_materializations_fold_it_into():
    """aws-sim's watch stream holds its pods, its ReplicaSets and its Events in one family; dyninfer reads it as the
    kinds the model's materializations fold (``record.kinds_of``), so the ReplicaSet controller's records are a family of
    their own. The search's context dropped the kinds: its record never had that family, and stage 1's loop on it was
    lost to every search, whatever it changed."""
    evs, kinds = [], {}
    for i in range(40):
        for k, kind in enumerate(("pod", "replica-set")):
            eid = f"e{i}-{k}"
            evs.append({"id": eid, "time": 1.7e9 + 60 * i + k, "source": "k8s", "type": "watch",
                        "data": {"name": f"x{i % 5}"}})
            kinds[eid] = kind
    projs = [{"name": "obj", "members": {}, "kinds": kinds}]
    ctx = system.Context(evs, projs, None)
    m = ctx.system([])
    assert {("k8s", "watch", "obj.pod"), ("k8s", "watch", "obj.replica-set")} <= set(m["record"].by_fam)


def _canon(m) -> str:
    """A model as text, every number in it: two models alike to the last bit give the same text."""
    from ergostat.numbers.dyninfer.record import Held, Series
    drop = {"seconds", "cost", "predict", "context", "accepted", "record"}

    def c(x, seen=()):
        if isinstance(x, dict):
            return {repr(k): c(v) for k, v in x.items() if k not in drop}
        if isinstance(x, (list, tuple)):
            return [c(v) for v in x]
        if isinstance(x, (set, frozenset)):
            return sorted(repr(v) for v in x)
        if isinstance(x, Series):
            return ["series", x.levels()]
        if isinstance(x, Held):
            return ["held", x.times, x.vals]
        if isinstance(x, Record):
            return "record"
        if hasattr(x, "label") and callable(x.label):
            return ["change", x.label()]
        if isinstance(x, float):
            return repr(x)
        if x is None or isinstance(x, (str, int, bool)):
            return x
        return repr(type(x))
    return json.dumps(c(m), sort_keys=True)


@pytest.mark.slow
@pytest.mark.parametrize("case,seed", [("accounts", 202), ("workqueue", 202), ("farm", 101), ("autoscale", 101)])
def test_builds_sharing_what_reads_alike_make_the_same_model_to_the_bit(data, case, seed, monkeypatch):
    """The builds of one search share each part that reads only what another build has alike (a reading against a
    stock's level, a controller's decisions against a sensor, the values handed across families: ``Record.memo``,
    ``record.fingerprint``): the model, the search's every judged move and its score are the same, to the bit, as
    with every build made afresh."""
    from ergostat.numbers.dyninfer import record as rc
    _, events, cut_i = _case(data, case, seed)
    projs = methods.modelling2(events[:cut_i + 1], events)
    out = []
    for shared in (True, False):
        monkeypatch.setattr(rc, "SHARED", shared)
        m = sr.improve(events, projs, float(events[cut_i]["time"]), budget_s=None, work=1500)
        out.append(_canon(m))
    assert out[0] == out[1]


def test_the_search_keeps_the_loops_read_off_a_controllers_own_records():
    """A loop stage 1 read off a controller's records object by object (the objects it makes and ends, or the reading
    it records: an HPA's CPU over its ReplicaSets) is what those records say: the search proposes no removal, lag or
    surrogate replacement of it, nor unnests its cascade (``proposers.FIXED``)."""
    from types import SimpleNamespace
    from ergostat.numbers.dyninfer.search import proposers
    m = {"record": SimpleNamespace(cut=1.7e9 + 7200, t0=1.7e9), "stocks": {}, "flows": {"f": {}},
         "loops": {"loop:rs": {"decides": "rs", "sensor": "pod:live", "owned": {"key": "app"},
                               "setpoint": {"loop": "loop:hpa"}},
                   "loop:hpa": {"decides": "hpa", "sensor": "read:hpa:cpu", "reading": {"key": "name"}}},
         "controllers": {"rs": {"valves": ["f"]}, "hpa": {"valves": ["f"]}}}
    assert proposers.loops(m, SimpleNamespace()) == []


def test_the_model_improve_returns_is_scored_on_the_loops_its_claims_kept(data, monkeypatch):
    """``improve`` judges the loops after the model is realised (``claims.judge``): a loop refused there leaves the
    model's law and bits, which are made again on the loops kept, never left as they were with the refused ones."""
    from ergostat.numbers.dyninfer import claims
    _, events, cut_i = _case(data, "farm", 101)
    projs = methods.modelling2(events[:cut_i + 1], events)
    seen = {}

    def refuse_all(m, *a, **k):
        seen["before"] = bt.score(m["record"], {**m, "materialization_bits": 0.0})["total"]
        m["loops"] = {}
        m["claims"] = {}
        return {}
    monkeypatch.setattr(claims, "judge", refuse_all)
    m = sr.improve(events, projs, float(events[cut_i]["time"]), budget_s=None, work=300)
    assert m["loops"] == {} and seen["before"] != m["bits"]["total"]     # (the refused loop changed the score)
    assert m["bits"]["total"] == bt.score(m["record"], {**m, "materialization_bits": 0.0})["total"]
