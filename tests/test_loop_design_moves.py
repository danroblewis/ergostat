"""The moves a loop design is changed by (ergostat/loopdesign/moves.py): each compiles with no error, wires itself, never
collides with a name, and a reality move changes only reality:."""

from __future__ import annotations

import copy

import pytest
import yaml

from ergostat.control import tuning
from ergostat.loopdesign import file as F
from ergostat.loopdesign import moves as M
from ergostat.loopdesign import test as T

CANON = yaml.safe_load("""\
loop-design: tonight
stocks:
  queue: {unit: items, initial: 4, sensor: {manual: true}}
flows:
  arrivals: {to: queue, rate: 4}
  served: {from: queue}
goals:
  queue-short: {stock: queue, hold: "<= 10", tolerance: 1}
blocks:
  desk: {type: proportional, goal: queue-short, gain: 2, max: 30, out: block.reviewer}
  reviewer: {type: person, ask: "Review the queue at the rate asked.", out: flow.served}
test: {length: 12h, every: 5m}
reality: {}
""")


def d0() -> dict:
    return copy.deepcopy(CANON)


@pytest.mark.parametrize("op,args", [
    ("tune", ["desk.gain=8"]), ("tune-simc", []), ("add-integral", ["desk"]), ("add-limit", ["desk", "max=9", "rate=2"]),
    ("add-delay", ["desk", "delay=15m"]), ("use-onoff", []), ("dead-time", ["reviewer=15m"]), ("most", ["reviewer=9"]),
    ("ramp", ["reviewer=2"]), ("sensor-lag", ["queue=10m"]), ("noise", ["arrivals=0.3"])])
def test_each_move_compiles_and_runs(op, args):
    made = M.apply(d0(), op, args)
    spec, errors, _ = F.compile_design(made.design)
    assert spec is not None, errors
    assert T.run(made.design).valid
    assert made.said


def test_add_integral_wires_a_setting_and_a_sum_and_tune_simc_matches_simc():
    made = M.apply(d0(), "add-integral", ["desk"])
    b = made.design["blocks"]
    assert b["desk-i"]["type"] == "integral" and b["desk-i"]["leak"] == 0.0833 and b["desk-i"]["limits"] == [0, 30.0]
    assert b["desk-i"]["gain"] < 0                       # the valve drains the queue: e < 0 asks for more
    assert b["desk-sum"]["in"] == {"p": "block.desk", "i": "stock.desk-base"} and b["desk-sum"]["out"] == "block.reviewer"
    assert "out" not in b["desk"]
    simc = M.apply(made.design, "tune-simc", [])
    th = (300 / 2) / 3600.0                              # no dead time: half the period
    want = tuning.simc({"form": "integrating", "K": 1.0, "theta": th}, "PI")
    assert simc.design["blocks"]["desk"]["gain"] == round(want["Kc"], 3)
    T_ = 300 / 3600.0
    assert simc.design["blocks"]["desk-i"]["gain"] == round(-round(want["Kc"], 3) * T_ / want["Ti"], 4)


def test_names_never_collide():
    a = M.apply(d0(), "add-limit", ["desk", "max=9"]).design
    b = M.apply(a, "add-limit", ["desk", "max=5"]).design
    assert "desk-lim" in b["blocks"] and "desk-lim-2" in b["blocks"]
    spec, errors, _ = F.compile_design(b)
    assert spec is not None, errors


def test_remove_closes_the_chain():
    a = M.apply(d0(), "add-delay", ["desk", "delay=15m"]).design
    assert a["blocks"]["desk-wait"]["out"] == "block.reviewer"
    b = M.apply(a, "remove", ["desk-wait"]).design
    assert b["blocks"]["desk"]["out"] == "block.reviewer" and "desk-wait" not in b["blocks"]
    pi = M.apply(d0(), "add-integral", ["desk"]).design
    back = M.apply(pi, "remove", ["desk-i"]).design
    assert set(back["blocks"]) == {"desk", "reviewer"} and back["blocks"]["desk"]["out"] == "block.reviewer"
    assert "desk-base" not in back["stocks"] and "desk-base-moves" not in back["flows"]


def test_a_move_that_does_not_compile_is_refused():
    with pytest.raises(M.MoveError):
        M.apply(d0(), "tune", ["desk.gain=lots"])
    with pytest.raises(M.MoveError):
        M.apply(d0(), "remove", ["reviewer"])             # the valve
    with pytest.raises(M.MoveError):
        M.apply(d0(), "tune", ["nobody.gain=2"])


def test_reality_moves_change_only_reality():
    for op, args in (("dead-time", ["reviewer=15m"]), ("most", ["reviewer=9"]), ("sensor-lag", ["queue=10m"])):
        made = M.apply(d0(), op, args)
        assert made.kind == "reality"
        assert {k: v for k, v in made.design.items() if k != "reality"} == {k: v for k, v in CANON.items() if k != "reality"}


def test_an_edit_that_changes_the_test_is_a_new_epoch_whatever_else_it_changes():
    new = d0()
    new["reality"] = {"reviewer": {"most": 5}}
    assert M.apply(d0(), "edit", [], F.dump(new)).kind == "reality"
    new["blocks"]["desk"]["gain"] = 5                       # the loop and reality together: still a new epoch
    both = M.apply(d0(), "edit", [], F.dump(new))
    assert both.kind == "reality" and "a new epoch" in both.said
    only = d0()
    only["blocks"]["desk"]["gain"] = 5
    assert M.apply(d0(), "edit", [], F.dump(only)).kind == "design"
    with pytest.raises(M.MoveError, match="nothing to record"):
        M.apply(d0(), "edit", [], F.dump(d0()))             # an edit that changes nothing records nothing


def test_noise_takes_a_share_or_a_percentage_and_is_offered():
    a = M.apply(d0(), "noise", ["arrivals=20%"])
    b = M.apply(d0(), "noise", ["arrivals=0.2"])
    assert a.design["reality"] == b.design["reality"] == {"arrivals": {"noise": 0.2}} and "±20%" in a.said
    assert ("noise", ["arrivals=20%"]) in M.candidates(d0())
    with pytest.raises(M.MoveError, match="the moves are"):
        M.apply(d0(), "frobnicate", [])


def test_an_integral_s_gain_is_said_by_its_size_and_whose_it_is():
    d = M.apply(d0(), "add-integral", ["desk"]).design
    g = d["blocks"]["desk-i"]["gain"]
    assert g < 0 and d["blocks"]["desk-i"]["deadband"] == 0
    made = M.apply(d, "tune", [f"desk-i.gain={g * 2}"])
    assert made.said.startswith("strengthened desk's integral action ×2") and " -" not in made.said and "→ 1 " in made.said
    assert M.apply(d, "tune", [f"desk-i.gain={g / 2}"]).said.startswith("weakened desk's integral action")


def test_candidates_cover_the_catalogue_and_narrow_to_a_part():
    got = M.candidates(d0())
    ops = {op for op, _ in got}
    assert {"tune", "tune-simc", "add-integral", "use-onoff", "dead-time", "most", "sensor-lag"} <= ops
    assert all(M._about(op, a, M.context(d0()), d0()) == "reviewer" for op, a in M.candidates(d0(), "reviewer"))
    assert M.candidates(d0(), "reviewer")


def test_a_tune_that_changes_nothing_is_refused_like_an_edit_that_changes_nothing():
    with pytest.raises(M.MoveError, match="already 2: nothing to record"):
        M.apply(d0(), "tune", ["desk.gain=2"])
    assert M.apply(d0(), "tune", ["desk.gain=3"]).design["blocks"]["desk"]["gain"] == 3



def test_windup_is_said_in_the_valve_stocks_unit_never_in_ys():
    import dataclasses
    from ergostat.loopdesign import scores as S
    d = M.apply(d0(), "add-integral", ["desk"]).design
    d["stocks"]["queue"]["initial"] = 0
    d["flows"]["arrivals"]["rate"] = 0.5                 # (a queue that runs empty while the integral asks for more)
    res = T.run(d)
    assert res.source == "queue" and res.source_unit == "items"
    res = dataclasses.replace(res, plan=dataclasses.replace(res.plan, unit="h"))   # (an outer loop's y: a wait in hours)
    said = S.scores(res)["windup"]["said"]
    assert "items" in said or "nothing" in said or "never" in said, said
