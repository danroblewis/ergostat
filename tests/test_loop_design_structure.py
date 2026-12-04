"""The structural moves of a loop design (ergostat/loopdesign/moves.py; docs/proposals/designing-loops-step-by-step.md,
the status of round 2): a filter on the sensor, a second sensor mixed by a summer (or mean, max, min), a feedforward
from a measured disturbance, a cascade on the valve, an outer loop over this one. Each compiles, is tried on the test,
and wires itself as a textbook draws it."""

from __future__ import annotations

import copy

import pytest
import yaml

from ergostat.loopdesign import file as F
from ergostat.loopdesign import moves as M
from ergostat.loopdesign import scores as S
from ergostat.loopdesign import test as T

CANON = yaml.safe_load("""\
loop-design: tonight
stocks:
  queue: {unit: items, initial: 4, sensor: {manual: true}}
auxiliaries:
  wait: {unit: h, equation: "ZIDZ(stock.queue, MAX(flow.served, 0.1))", driven-by: [+stock.queue, -flow.served]}
flows:
  arrivals: {to: queue, rate: 4}
  served: {from: queue}
goals:
  queue-short: {stock: queue, hold: "<= 10", tolerance: 1}
blocks:
  desk: {type: proportional, goal: queue-short, gain: 2, max: 30, out: block.reviewer}
  reviewer: {type: person, ask: "Review the queue at the rate asked.", out: flow.served}
test: {length: 12h, every: 5m, setpoint: {queue-short: [[0, 10], [3h, 6]]}, inputs: {arrivals: [[0, 4], [6h, 8], [9h, 4]]}}
reality: {}
""")


def d0() -> dict:
    return copy.deepcopy(CANON)


def tried(d: dict) -> dict:
    spec, errors, _ = F.compile_design(d)
    assert spec is not None, errors
    res = T.run(d, spec)
    assert res.valid, res.invalid
    return S.scores(res)


@pytest.mark.parametrize("op,args", [
    ("add-filter", ["tau=30m"]), ("add-sensor", ["arrivals", "mix=sum", "weight=0.5"]), ("add-sensor", ["arrivals", "mix=mean"]),
    ("add-sensor", ["arrivals", "mix=max"]), ("add-sensor", ["arrivals", "mix=min"]), ("add-feedforward", []),
    ("add-cascade", []), ("add-outer-loop", ["wait", "hold=<= 2"])])
def test_each_structural_move_compiles_and_runs(op, args):
    made = M.apply(d0(), op, args)
    assert made.kind == "design" and made.said
    tried(made.design)


def test_a_filter_moves_the_goal_onto_the_smoothed_measurement_and_watches_the_stock():
    made = M.apply(d0(), "add-filter", ["tau=30m"])
    d = made.design
    assert d["goals"]["queue-short"]["auxiliary"] == "queue-seen" and "stock" not in d["goals"]["queue-short"]
    assert d["auxiliaries"]["queue-seen"]["equation"] == "SMOOTH(stock.queue, 0.5)"
    assert d["test"]["watch"] == "queue"
    res = T.run(d)
    assert res.plan.ref == "stock.queue"                   # y is the queue itself, the measurement apart (m)
    assert res.series["m"][5] != res.series["y"][5]


def test_a_second_sensor_is_mixed_by_a_summer_with_its_sign():
    made = M.apply(d0(), "add-sensor", ["arrivals", "mix=sum", "weight=-0.25"])
    eq = made.design["auxiliaries"]["queue-mixed"]["equation"]
    assert eq == "stock.queue - arrivals-ahead * flow.arrivals"            # (a rate × hours: items, like the queue)
    assert made.design["parameters"]["arrivals-ahead"] == {"value": 0.25, "unit": "h", **{
        "description": made.design["parameters"]["arrivals-ahead"]["description"]}}
    assert made.design["flows"]["arrivals"]["sensor"] == {"manual": True}     # the second sensor
    with pytest.raises(M.MoveError):
        M.apply(d0(), "add-sensor", ["queue"])                                # what it measures already
    with pytest.raises(M.MoveError):
        M.apply(d0(), "add-sensor", ["arrivals", "mix=median"])


def test_feedforward_cancels_the_measured_disturbance():
    base = tried(d0())
    made = M.apply(d0(), "add-feedforward", [])
    b = made.design["blocks"]["arrivals-ff"]
    assert b["in"] == {"p": "block.desk", "d": "flow.arrivals"} and b["out"] == "block.reviewer"
    assert "+ 1 * d" in b["expr"]                          # arrivals fill, the reviewers drain: serve what arrives
    assert "out" not in made.design["blocks"]["desk"]       # (the Σ reads it, as add-integral's does)
    got = tried(made.design)
    assert got["missed"]["value"] < base["missed"]["value"]


def test_a_cascade_makes_the_outer_controller_set_the_inner_setpoint():
    pi = M.apply(d0(), "add-integral", ["desk"]).design
    made = M.apply(pi, "add-cascade", [])
    b = made.design["blocks"]
    assert b["desk-sum"]["out"] == "goal.served-at"         # the outer chain sets the inner loop's setpoint
    assert b["reviewer-loop"] == {**b["reviewer-loop"], "type": "integral", "goal": "served-at"}
    assert b["reviewer-ask"]["out"] == "block.reviewer"
    assert made.design["goals"]["served-at"]["auxiliary"] == "served-rate"
    res = T.run(made.design)
    sh = res.series
    assert res.valid and max(v for v in sh["v"] if v is not None) > 0   # the inner loop drives the valve
    with pytest.raises(M.MoveError):
        M.apply(made.design, "add-cascade", [])
    with pytest.raises(M.MoveError):
        M.apply(made.design, "remove", ["reviewer-loop"])
    assert ("remove", ["reviewer-loop"]) not in M.candidates(made.design)
    ff = M.apply(made.design, "add-feedforward", [])        # with a cascade: added to the inner setpoint
    assert "out" not in ff.design["blocks"]["desk-sum"] and ff.design["blocks"]["arrivals-ff"]["in"]["p"] == "block.desk-sum"
    assert ff.design["blocks"]["arrivals-ff"]["out"] == "goal.served-at"


def test_an_outer_loop_sets_this_loop_s_setpoint_and_starts_an_epoch():
    made = M.apply(d0(), "add-outer-loop", ["wait", 'hold="<= 2"'])
    d = made.design
    assert made.fresh
    assert d["blocks"]["wait-ctl"]["out"] == "goal.queue-short" and d["blocks"]["wait-ctl"]["goal"] == "wait-held"
    assert d["test"]["goal"] == "wait-held" and "setpoint" not in d["test"]
    res = T.run(d)
    assert res.plan.goal == "wait-held" and res.plan.ref == "auxiliary.wait"


def test_the_move_box_keeps_a_quoted_hold_one_word():
    assert M.parse('add-outer-loop wait hold="<= 2"') == ("add-outer-loop", ["wait", "hold=<= 2"])


def test_the_structural_moves_are_offered_and_narrow_to_their_part():
    got = M.candidates(d0())
    for want in (("add-filter", ["tau=15m"]), ("add-feedforward", ["from=arrivals"]),
                 ("add-sensor", ["arrivals", "mix=sum", "weight=0.5"]), ("add-cascade", [])):
        assert want in got
    assert {op for op, _ in M.candidates(d0(), "sensor")} >= {"add-filter", "add-sensor"}
    assert {op for op, _ in M.candidates(d0(), "reviewer")} >= {"add-feedforward", "add-cascade", "dead-time"}
    filtered = M.apply(d0(), "add-filter", []).design
    assert not [a for op, a in M.candidates(filtered) if op == "add-filter"]


def test_a_cascade_corrects_a_valve_that_does_a_share_of_what_it_is_told():
    told = M.apply(d0(), "does", ["reviewer=60%"])
    assert told.kind == "reality" and told.design["reality"]["reviewer"]["does"] == 0.6
    assert told.said == "reality: reviewer does 60% of what it is told"
    assert ("does", ["reviewer=60%"]) in M.candidates(d0())
    p_only = T.run(told.design)
    cascade = T.run(M.apply(told.design, "add-cascade", []).design)
    ideal = T.run(d0())
    at = 90                                                   # 7.5 h: under the doubled load
    assert p_only.series["y"][at] > ideal.series["y"][at] + 1     # P alone: the valve's shortfall shows
    assert abs(cascade.series["y"][at] - ideal.series["y"][at]) < 0.5   # the inner loop takes it out
    assert "does 60% of what it is told" in " ".join(p_only.notes)
    with pytest.raises(M.MoveError):
        M.apply(d0(), "does", ["reviewer=0"])


# ---- round 3: what the verifier found


def _check(made) -> list[str]:
    return [x for x in made.notes if x.startswith("check:")]


@pytest.mark.parametrize("op,args", [("add-filter", ["tau=15m"]), ("add-sensor", ["arrivals", "mix=sum", "weight=0.5"]),
                                     ("add-sensor", ["arrivals", "mix=max"]), ("add-sensor", ["arrivals", "mix=mean"])])
def test_a_measurement_move_leaves_no_check_finding(op, args):
    made = M.apply(d0(), op, args)
    assert _check(made) == []


def test_a_cascade_leaves_no_check_finding():
    pi = M.apply(d0(), "add-integral", ["desk"]).design
    assert _check(M.apply(pi, "add-cascade", [])) == []


def test_two_second_sensors_mix_onto_the_first_mix():
    m1 = M.apply(d0(), "add-sensor", ["arrivals", "mix=max"]).design
    m2 = M.apply(m1, "add-sensor", ["arrivals", "mix=mean"])
    aux = m2.design["auxiliaries"]
    assert aux["queue-mixed"]["equation"] == "MAX(stock.queue, arrivals-ahead * flow.arrivals)"
    assert aux["queue-mixed-2"]["equation"] == "(auxiliary.queue-mixed + arrivals-ahead-2 * flow.arrivals) / 2"
    assert m2.design["goals"]["queue-short"]["auxiliary"] == "queue-mixed-2"


def test_after_integral_action_the_queue_answers_the_load():
    """A ceiling's error is 0 while it is met, so integral action alone would only grow: the queue drained to 0 and no
    later load showed. Its leak lets it relax, so the queue comes back up under the ceiling and the load moves it."""
    d = M.apply(d0(), "add-integral", ["desk"]).design
    res = T.run(d)
    ys, ts = res.series["y"], res.times
    at = lambda h: ys[next(i for i, t in enumerate(ts) if t >= h * 3600)]           # noqa: E731
    assert at(5.5) > 1.0                                    # not drained
    assert max(ys[next(i for i, t in enumerate(ts) if t >= 6 * 3600):]) > at(5.5) + 1   # the load (×2 at 6h) shows
    base = res.levels["desk-base"]
    assert min(base[len(base) // 2:]) < max(base) - 1       # the integral unwinds


def test_an_outer_loop_is_offered_on_the_wait_and_its_valve_is_the_inner_loop_s():
    pi = M.apply(d0(), "add-integral", ["desk"]).design
    outer = [a for op, a in M.candidates(pi) if op == "add-outer-loop"]
    assert outer and outer[0][0] == "wait" and outer[0][1].startswith("hold=<= ")
    assert M.typed("add-outer-loop", outer[0]).startswith('add-outer-loop wait hold="<= ')
    made = M.apply(pi, "add-outer-loop", outer[0])
    res = T.run(made.design)
    assert res.valve == "reviewer" and not any("has no valve" in n for n in res.notes)
    assert "add-outer-loop" in [op for op, _ in M.candidates(pi, "queue")]       # a click on the process offers it


def test_a_click_on_the_disturbance_narrows_to_its_moves():
    got = {op for op, _ in M.candidates(d0(), "arrivals")}
    assert {"add-feedforward", "add-sensor", "noise"} <= got
    assert "tune" not in got


def test_the_same_is_never_said_of_scores_more_than_a_reading_apart():
    d = d0()
    res = T.run(d)
    now = S.scores(res)
    before = copy.deepcopy(now)
    before["missed"]["value"] = now["missed"]["value"] + 2.0 / len(res.times)
    assert S.verdict(now, before, res)[0] == "better"
    before["missed"]["value"] = now["missed"]["value"]
    word, said = S.verdict(now, before, res)
    assert word == "the same" and "missed" in said
