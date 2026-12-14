"""The model-language forms the owner approved on 2026-12-06 ("Model-language additions, yes sure"; NOTES.md): a gauge
quantity as a sensor (``events:``), two loops on one controller, a cascade's outer loop judged and written, and a
loop with no setpoint in the record written at the median it held, assumed and asked (SPEC §6, §8, §12e3a)."""

from __future__ import annotations

import textwrap
import time

import pytest

from ergostat import model as mdl
from ergostat.spec.engine import read_sensor
from ergostat.store import Project

GAUGE = """
name: gauge
stocks:
  on-hand:
    unit: units
    sensor: {events: {source: warehouse, type: stock.level}, value: value}
flows:
  shipped:
    from: on-hand
    sensor: {events: {source: shop, type: order.shipped}, sum: qty, over: 1h}
  received:
    to: on-hand
    sensor: {events: {type: po.received}}
"""


def load(tmp_path, text: str):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    return mdl.load(tmp_path)


def problems(tmp_path, text: str) -> list[str]:
    from ergostat.model import ModelError
    try:
        load(tmp_path, text)
    except ModelError as e:
        return str(e).splitlines()[1:]
    return []


def test_a_gauge_is_read_off_raw_events(tmp_path):
    p = Project(load(tmp_path, GAUGE))
    spec = p.model.spec
    level = spec.stocks["on-hand"].sensors["main"]
    shipped = spec.flows["shipped"].sensors["main"]
    received = spec.flows["received"].sensors["main"]
    assert level.measured and shipped.measured
    v, why = read_sensor(spec, level, p.events)
    assert v is None and "no warehouse stock.level event" in why
    now = time.time()
    p.events.add("stock.level", source="warehouse", data={"value": 100}, at=now - 120)
    p.events.add("stock.level", source="warehouse", data={"value": 97}, at=now - 60)
    p.events.add("stock.level", source="other", data={"value": 5}, at=now - 30)        # another source: not this one
    for q in (1, 2):
        p.events.add("order.shipped", source="shop", data={"qty": q}, at=now - 30)
    p.events.add("order.shipped", source="shop", data={"qty": 9}, at=now - 7200)        # outside the hour
    p.events.add("po.received", source="supply", data={"qty": 40}, at=now - 10)
    assert read_sensor(spec, level, p.events)[0] == 97
    assert read_sensor(spec, shipped, p.events)[0] == 3.0            # units an hour: 1 + 2
    assert read_sensor(spec, received, p.events)[0] == 1.0           # events an hour, counted


def test_an_events_sensor_is_checked(tmp_path):
    bad = """
    name: bad
    stocks:
      a: {sensor: {events: {type: x}}}
      b: {sensor: {events: {type: x}, value: v, over: 1h}}
    flows:
      f: {to: a, sensor: {events: {type: x}, value: v}}
      g: {to: a, sensor: {events: {kind: x}}}
      h: {to: a, sensor: {events: {type: x}, run: "echo 1"}}
    """
    got = problems(tmp_path, bad)
    assert any("stock a" in x and "value: PATH" in x for x in got)
    assert any("stock b" in x and "over" in x for x in got)
    assert any("flow f" in x and "a flow is a rate" in x for x in got)
    assert any("flow g" in x and "type:" in x for x in got)
    assert any("flow h" in x and "exactly one of" in x for x in got)


def test_an_events_sensor_says_what_it_reads(tmp_path):
    from ergostat import sensing
    spec = load(tmp_path, GAUGE).spec
    assert sensing.what(spec, spec.stocks["on-hand"].sensors["main"]) == "events: warehouse stock.level, the newest value"
    assert sensing.what(spec, spec.flows["shipped"].sensors["main"]) == \
        "events: shop order.shipped, the sum of qty, over 1 h"


# ---- modelling3 says them (dyndraft), replayed fast over the bench's dyngen cases

def _fast():
    import sys
    from pathlib import Path
    e2e = Path(__file__).resolve().parent.parent / "research" / "materialization-inference" / "bench" / "e2e"
    for d in (str(e2e), str(e2e.parent)):
        if d not in sys.path:
            sys.path.insert(0, d)
    import fast
    return fast


@pytest.mark.slow
def test_a_gauge_and_a_cascades_outer_loop_are_written(tmp_path):
    """dyn-inventory: units on hand read off the warehouse's gauge, received in and shipped and adjusted out (sums of
    other events' fields: before, unexpressed); the reorder review holding it (before, waiting for a stock the model
    could not say) and the planner setting the reorder's target (a cascade's outer loop: before, never written), its
    setpoint assumed (the record shows none) and asked."""
    import yaml
    fast = _fast()
    fast.record(tmp_path, only=["dyn-inventory"])
    r = fast.run("dyn-inventory", materializations="oracle", passes=6, out=tmp_path / "m", streams=tmp_path)
    doc = yaml.safe_load((tmp_path / "m" / "ergostat.yaml").read_text())
    gauge = doc["stocks"]["warehouse-stock-level"]
    assert gauge["sensor"] == {"events": {"source": "warehouse", "type": "stock.level"}, "value": "value"}
    flows = doc["flows"]
    assert flows["order-shipped-qty"]["from"] == "warehouse-stock-level"
    assert flows["order-shipped-qty"]["sensor"]["sum"] == "qty"
    assert flows["po-received-qty"]["to"] == "warehouse-stock-level"
    assert flows["po-received-qty"]["from"] == "purchase-qty-held"           # one pipe: in transit, then on hand
    blocks = doc["blocks"]
    assert blocks["observed-reorder-review"]["in"] == "goal.warehouse-stock-level-held"
    assert blocks["observed-plan-target"]["out"] == "goal.warehouse-stock-level-held"   # the outer sets the inner
    goal = doc["goals"][blocks["observed-plan-target"]["in"].split(".", 1)[1]]
    assert goal["assumed"].startswith("the median level it kept")
    assert r["parts"]["loops.found"] == 1.0
    from ergostat import model as mdl
    from ergostat.inbox import entries as en
    p = Project(mdl.load(tmp_path / "m"))
    asked = [e for e in en.entries(p) if e["kind"] == "setpoint"]
    assert len(asked) == 1 and asked[0]["verbs"] == ["approve", "done"] and asked[0]["type"] == "question"


@pytest.mark.slow
def test_a_loop_with_no_setpoint_in_its_records_is_written_at_the_median_assumed(tmp_path):
    """dyn-lagged: a proportional scaler whose action crosses 0 outside the levels it kept (before: no setpoint, not
    written): written at the median level, ``assumed:`` saying so."""
    import yaml
    fast = _fast()
    fast.record(tmp_path, only=["dyn-lagged"])
    r = fast.run("dyn-lagged", materializations="oracle", passes=6, out=tmp_path / "m", streams=tmp_path)
    doc = yaml.safe_load((tmp_path / "m" / "ergostat.yaml").read_text())
    (goal,) = doc["goals"].values()
    assert "assumed" in goal and r["parts"]["loops.found"] == 1.0 and r["parts"]["loops.sign"] == 1.0


def test_an_assumed_setpoint_is_kept_or_said_by_the_owner(tmp_path):
    from ergostat.inbox import answer as an
    from ergostat.inbox import entries as en
    text = """
    name: said
    stocks:
      waiting: {unit: messages, sensor: {run: "echo 3", every: 1m}}
    goals:
      waiting-held:
        stock: waiting
        hold: "<= 12"
        assumed: "the median level it kept, 12: its records say no setpoint"
    """
    p = Project(load(tmp_path, text))
    (e,) = [e for e in en.entries(p) if e["kind"] == "setpoint"]
    assert e["id"] == "setpoint/waiting-held" and "Is 12 the level" in e["summary"]
    got = an.answer(p, p.model.spec, e["id"], "done", n=8)
    assert "<= 8" in got["said"]
    doc = (tmp_path / "ergostat.yaml").read_text()
    assert 'hold: "<= 8"' in doc and "assumed" not in doc
    p = Project(mdl.load(tmp_path))
    assert p.model.spec.goals["waiting-held"].assumed is None
    assert not [e for e in en.entries(p) if e["kind"] == "setpoint"]


def test_an_assumed_setpoint_is_drawn_so(tmp_path):
    text = """
    name: drawn
    stocks:
      waiting: {unit: messages, sensor: {run: "echo 3", every: 1m}}
    flows:
      served: {from: waiting}
    agents:
      scaler: {kind: program, external: true}
    blocks:
      observed-scaler: {type: external, agent: scaler, in: goal.waiting-held, out: flow.served}
    goals:
      waiting-held:
        stock: waiting
        hold: "<= 12"
        assumed: "the median level it kept"
    """
    from ergostat.blockdiagram import diagram
    g = diagram(load(tmp_path, text))
    ref = next(n for n in g["nodes"] if n["id"] == "ref:waiting-held")
    assert ref["fn"]["value"] == "≤ 12, assumed" and ["assumed", "the median level it kept"] in ref["rows"]
    from ergostat import graph, state
    from ergostat.dynamics import dynamics
    m = mdl.load(tmp_path)
    d = dynamics(graph.control(m, state.snapshot(Project(m)), graph.select(m)), m)
    want = next(n for n in d["nodes"] if n["id"] == "desired:waiting-held")
    assert want["valueText"].endswith(", assumed") and want["assumed"] == "the median level it kept"


def test_a_cascades_outer_loop_is_judged_on_the_change_it_hands_on(tmp_path):
    """loopjudge on an outer loop (no valves): the planner raises the reorder target by 0.5 a backorder each day, so its
    change over one record follows the backorders it read; one moving its target at random does not."""
    import random
    from ergostat.numbers import loopjudge as lj
    p = Project(load(tmp_path, "name: plan\nstocks:\n  backordered: {unit: orders, sensor: {run: echo 0, every: 1m}}\n"))
    series = p.model.spec.stocks["backordered"].sensors["main"].series
    rng = random.Random(3)
    t0, target = time.time() - 80 * 3600, 100.0
    for i in range(80):
        t = t0 + i * 3600
        level = rng.randint(0, 40)
        p.measurements.add(series, float(level), at=t - 1)
        p.events.add("plan.target", source="supply", at=t, data={"target": target})
        target += 0.5 * level if i < 40 else rng.uniform(-10, 10)
    loop = {"decides": ["supply", "plan.target"], "sensor": "backordered", "lag_s": 0.0, "fit": [0.0, 0.5],
            "outer": True, "field": "target", "change": 1, "valve_types": []}
    good = lj.held_out(p, p.model.spec, loop, t0 - 10, t0 + 40 * 3600 - 10)
    assert good["n"] >= 30 and good["skill"] > 0.9 and lj.verdict(good, 0.5)[0] == "passed"
    bad = lj.held_out(p, p.model.spec, loop, t0 + 40 * 3600 + 10, t0 + 80 * 3600)
    assert bad["skill"] < 0.1
