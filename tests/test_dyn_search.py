"""Stage 3 of the joint structure search (ergostat/numbers/dyninfer/search, docs/proposals/joint-structure-search.md
section 16): the search improves stage 1's layered result by the joint score, on the dynamics bench's generator, and
keeps the owner's rules; the gated law form (``laws.gates``) stops inventory's backorder trap winning."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from ergostat.numbers.dyninfer import bits as bt
from ergostat.numbers.dyninfer import search as sr
from ergostat.numbers.dyninfer.record import Record
from ergostat.numbers.dyninfer.search import moves as mv
from ergostat.numbers.dyninfer.search import projections as pj
from ergostat.numbers.dyninfer.search import system

BENCH = Path(__file__).resolve().parent.parent / "research" / "projection-inference" / "bench"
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
    step = bt.step_for(Record(ds.events, ds.projections(ds.rows), ds.cut))
    out = {}
    for gates in (False, True):
        dyntraps.GATES = gates
        try:
            m = dyntraps.truth_model(ds, ds.rows, step)
        finally:
            dyntraps.GATES = True
        m["projection_bits"] = 0.0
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
    step = bt.step_for(Record(ds.events, ds.projections(ds.rows), ds.cut))
    m = dyntraps.truth_model(ds, ds.rows, step)
    assert not any(x.get("gate") for x in m["flows"].values())


@pytest.mark.slow
def test_search_re_roots_accounts(data):
    """accounts-202: modelling2 keys the requests (stage 1 finds nothing on them); the search keys the same events by
    the customer, its state set by the routes that come once a customer, and the onboarding loop is found on it."""
    _, events, cut_i = _case(data, "accounts", 202)
    train = events[:cut_i + 1]
    projs = methods.modelling2(train, events)
    m = sr.improve(events, projs, float(events[cut_i]["time"]), budget_s=60)
    got = m["search"]
    kinds = [c["kind"] for c in got["changes"]]
    assert any(k in ("re-key a projection", "add a projection") for k in kinds), kinds
    cust = [p for p in m["projections"] if pj.is_spec(p) and p.get("rule") == "field"]
    assert cust and all(set(p["key"].values()) == {"data.customer"} for p in cust)
    assert any(lp["decides"] == "onboarding/invite.decision" for lp in m["loops"].values())
    assert got["score"] < got["start"]
    props = sr.proposals(m)
    assert props["projections"] and "data.customer" in props["projections"][0]["yaml"]


@pytest.mark.slow
def test_search_adds_the_pool_workqueue(data):
    """workqueue-202: modelling2 leaves the agents out (12 objects); the prototype proposer finds their key, the
    projection pays by the stocks and the staffing loop it lets the layers above find, sensing the waiting items."""
    _, events, cut_i = _case(data, "workqueue", 202)
    projs = methods.modelling2(events[:cut_i + 1], events)
    m = sr.improve(events, projs, float(events[cut_i]["time"]), budget_s=60, challengers=False)
    names = [p["name"] for p in m["projections"]]
    assert any(n.startswith("agent") for n in names), names
    lp = m["loops"].get("loop:queue/staffing.decision")
    assert lp is not None and lp["sensor"].endswith(":arrived") and lp["sign"] == 1


def _ctx(data, case="fulfil", seed=101, declared=()):
    _, events, cut_i = _case(data, case, seed)
    projs = methods.modelling2(events[:cut_i + 1], events)
    return system.Context(events, projs, float(events[cut_i]["time"]), declared=declared), projs


def test_owner_rules(data):
    """The dormant backlog is never removed; a declared projection is never changed; a key is one projection's."""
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
    base = ctx2.projections([])
    assert mv.MergeStates(target=p0, a="a", b="b").apply_projections(base, ctx2) is None
    assert mv.Rekey(target=p0, spec={"name": "x", "key": {"f/t": "data.x"}}).apply_projections(base, ctx2) is None
    kp = pj.key_paths(base[0], ctx2.ev)
    same = {"name": "twin", "key": dict(kp), "rule": "type", "states": {}}
    assert mv.AddProjection(spec=same).apply_projections(base, ctx2) is None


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


def test_projection_draft_says_the_spec():
    spec = {"name": "customer@route", "key": {"api/request.completed": "data.customer"}, "rule": "field",
            "field": "data.route", "values": {"/signup": "/signup", "/billing/cancel": "/billing/cancel"}}
    import yaml
    d = sr.changes.projection_draft(spec)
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
    agg = [c for c in sr.proposers.keys(m0, ctx, ctx.projections([])) if isinstance(c, mv.Aggregate)]
    assert [c.kw["target"] for c in agg] == ["agents"]
    s0 = ctx.score(m0)
    m1 = ctx.system(agg)
    assert ctx.score(m1) < s0 - sr.schedule.EPS * agg[0].price()
    assert len([s for s in m1["stocks"] if s.startswith("agents:")]) < len([s for s in m0["stocks"]
                                                                            if s.startswith("agents:")])


def test_search_budget_is_work_not_wall_time(data, monkeypatch):
    """A pass is bounded by its work (systems scored, projection sets built), never by the host's speed: on a clock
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


def test_challenger_roots_change_the_projections(data, monkeypatch):
    """A challenger whose root leaves the projections as they are is the current system again: never improved nor
    judged as one."""
    from ergostat.numbers.dyninfer.search import schedule
    ctx, projs = _ctx(data, "farm", 101)
    p0 = projs[0]["name"]
    same = mv.Rekey(target=p0, spec={"name": "same", "key": {"no/such": "data.nothing"}})
    monkeypatch.setattr(schedule.pr, "keys", lambda m, c, p: [same])
    monkeypatch.setattr(mv.Rekey, "apply_projections", lambda self, projs_, ctx_: None)
    got = schedule.challenge(ctx, [], ctx.score(ctx.system([])), schedule.Budget(None))
    assert got["challengers"] == [] and got["winner"] is None


def test_a_time_never_keys_a_projection():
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
