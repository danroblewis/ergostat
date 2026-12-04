"""Loop design, round 5: a score that reads what the controller asks while the valve's source is empty (anti-windup's
benefit in its verdict), and a cascade on the supply line under a goal held both ways (a band) signing the outer
correction by its error."""

from __future__ import annotations

from ergostat.loopdesign import reduce as RD
from ergostat.loopdesign import scores as SC

from tests.test_loop_design_round3 import STOCKROOM, compile_text, made, tried


def _band() -> dict:
    text = STOCKROOM.read_text().replace(
        'goals:\n', 'goals:\n  in-band: {stock: on-hand, hold: "== 55", tolerance: 15}\n').replace(
        "goal: in-stock, gain", "goal: in-band, gain")
    got = compile_text(text)
    assert not got.errors, got.errors
    return RD.canonical("b", got.spec, "in-band")[0]


def test_a_cascade_under_a_band_signs_the_outer_correction_and_holds_the_shelves():
    d = made(_band(), "add-integral restock")
    before = tried(d)["offset"]["value"]
    c = made(d, "add-cascade on=process")
    s = c["blocks"]["restock-sum"]
    assert s["in"]["e"] == "goal.in-band.error" and s["expr"] == "(p if e >= 0 else -p) + i"
    assert tried(c)["offset"]["value"] < before / 2          # (unsigned it ran away: the line's setpoint only rose)
    p = made(_band(), "add-cascade on=process")               # (no integral: the setpoint itself is signed)
    assert p["blocks"]["on-order-wanted"]["expr"] == "(a if e >= 0 else -a) + 30"
    f = made(p, "add-feedforward from=taken")                 # (the feedforward still finds the at-rest constant)
    assert f["blocks"]["taken-ff"]["expr"] == "max(0, p + 3 * d - 30)"


def test_the_windup_score_and_its_verdict_when_the_rest_are_the_same():
    class R:
        class plan:
            unit = "items"
    now = {"missed": {"value": 0.1, "said": ""}, "windup": {"value": 29.0, "said": "asks 29 items more than it can take"}}
    before = {"missed": {"value": 0.1, "said": ""}, "windup": {"value": 180.0, "said": ""}}
    R.times = [0.0] * 100
    R.plan.tolerance, R.plan.r0, R.plan.every = 1.0, 10.0, 300.0
    v, said = SC.verdict(now, before, R)
    assert v == "better" and "(was 180 items)" in said and "the same on the test" in said
    assert SC.verdict(before, now, R)[0] == "worse"
    near = {"missed": {"value": 0.1, "said": ""}, "windup": {"value": 179.5, "said": ""}}
    assert SC.verdict(near, before, R)[0] == "the same"
