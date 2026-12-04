"""Loop design, round 4 (the round-3 review's findings): a cascade on the supply line holds it both ways (above its
setpoint it is drawn down, so the shelves stop filling), anti-windup's refusals and its switch of kind, removal's
reasons, completion that offers only what fits the position, and the offset said as the end of a phase."""

from __future__ import annotations

import copy

import pytest

from ergostat.loopdesign import file as F
from ergostat.loopdesign import moves as M
from ergostat.loopdesign import test as T

from tests.test_loop_design_round3 import _stockroom, made, tried
from tests.test_loop_design_structure import CANON

WALK = ["add-integral restock", "add-cascade on=process", "tune restock-i.gain=1", "add-feedforward from=taken"]


def _run(d: dict):
    spec, errors, _ = F.compile_design(d)
    assert spec is not None, errors
    return T.run(d, spec)


def _at(res, h: float, part: str) -> float:
    i = min(range(len(res.times)), key=lambda k: abs(res.times[k] - h * 3600))
    return res.levels[part][i]


def test_the_supply_lines_inner_goal_is_two_sided_and_its_sum_reads_the_errors_sign():
    d, _ = _stockroom()
    b = made(d, "add-cascade on=process")
    assert b["goals"]["on-order-held"]["hold"] == "== 30"
    s = b["blocks"]["on-order-sum"]
    assert s["in"]["e"] == "goal.on-order-held.error" and "else -p" in s["expr"]


def test_after_demand_drops_the_line_is_drawn_down_and_the_shelves_stop_filling():
    """The review's repro: one-sided, the line stayed at 60 and the shelves rose 10 an hour to the end."""
    d, _ = _stockroom()
    for mv in WALK:
        d = made(d, mv)
    res = _run(d)
    assert _at(res, 9, "on-order") > 50                  # (what the doubled demand needed)
    assert _at(res, 12, "on-order") < 35                 # (drawn back toward its at-rest 30)
    assert _at(res, 12, "on-hand") - _at(res, 11, "on-hand") < 2      # (no longer rising 10 an hour)
    i = len(res.times) - 1
    assert res.series["u"][i] < 15                       # (orders back near demand, never held at 20)


def test_the_stockroom_walk_still_ends_never_under_its_floor():
    d, _ = _stockroom()
    missed = [tried(d)["missed"]["value"]]
    for mv in WALK:
        d = made(d, mv)
        missed.append(tried(d)["missed"]["value"])
    assert missed[0] > 0.5 and missed[-1] < 0.05 and missed[3] < missed[1], missed


def test_the_one_sided_note_says_the_valve_is_off_only_for_a_lone_proportional():
    d, _ = _stockroom()
    assert any("above it the valve is off" in n for n in _run(d).notes)
    d = made(d, "add-integral restock")
    notes = _run(d).notes
    assert not any("the valve is off" in n for n in notes)
    assert any("still drives the valve" in n for n in notes)


def test_the_offset_is_said_as_the_end_of_a_phase_never_as_settling():
    d, _ = _stockroom()
    said = tried(made(d, "add-integral restock", "add-cascade on=process"))
    assert said["offset"]["said"].startswith("ends a phase ") and said["settles"]["said"] == "settles at once"


# ---- anti-windup: which integral, its refusals, and a switch of kind

def _aw() -> dict:
    return made(copy.deepcopy(CANON), "add-integral desk relax=10h", "add-cascade", "add-anti-windup")


def test_back_with_no_integral_named_takes_the_cascades_inner_one_and_switches_it():
    d = _aw()
    inner = M._inner_integral(d)
    assert "clamp" in d["blocks"][inner]["windup"]
    got = M.apply(d, "add-anti-windup", ["mode=back"])
    assert got.part == inner and "back" in got.design["blocks"][inner]["windup"]
    assert got.said.startswith(f"switched {inner}'s anti-windup from clamp to back")
    assert got.design["blocks"][inner]["description"].count("anti-windup:") == 1
    with pytest.raises(M.MoveError, match=r"already \(back.*mode=clamp switches"):
        M.apply(got.design, "add-anti-windup", [inner, "mode=back"])


def test_back_on_the_outer_integral_names_the_inner_one_not_add_cascade_first():
    d = _aw()
    with pytest.raises(M.MoveError) as e:
        M.apply(d, "add-anti-windup", ["desk-i", "mode=back"])
    assert "add-cascade first" not in str(e.value) and M._inner_integral(d) in str(e.value)


def test_with_every_integral_done_the_refusal_says_which_has_which():
    d = M.apply(_aw(), "add-anti-windup", ["desk-i"]).design
    with pytest.raises(M.MoveError, match="every integral on this loop has anti-windup already"):
        M.apply(d, "add-anti-windup", [])


def test_a_cascade_on_the_process_with_no_integral_is_not_told_to_add_a_cascade():
    d, _ = _stockroom()
    d = made(d, "add-cascade on=process")
    with pytest.raises(M.MoveError) as e:
        M.apply(d, "add-anti-windup", [])
    assert "add-cascade first" not in str(e.value)


# ---- remove: the reasons

def test_removing_a_cascades_parts_is_refused_with_why():
    d, _ = _stockroom()
    for mv in WALK:
        d = made(d, mv)
    for part, why in (("on-order-ctl", "a cascade's inner controller"), ("on-order-wanted", "a cascade's inner setpoint"),
                      ("on-order-sum", "part of a cascade"), ("restock", "the loop's controller"),
                      ("buyer", "the loop's valve")):
        with pytest.raises(M.MoveError, match=why):
            M.apply(d, "remove", [part])
    got = M.apply(d, "remove", ["taken-ff"]).design     # (the feedforward into it comes out, and the rest runs)
    assert got["blocks"]["on-order-wanted"]["out"] == "goal.on-order-held"
    tried(got)


# ---- completion: what fits the position

def _texts(d: dict, typed: str) -> list[str]:
    return [t for t, _ in M.complete(d, typed)]


def test_completion_offers_no_second_block_and_no_key_twice():
    d = _aw()
    got = _texts(d, "add-anti-windup reviewer-loop ")
    assert got and all(t.split()[2].startswith(("mode=", "below=")) for t in got)
    assert not any(t.count("mode=") > 1 for t in _texts(d, "add-anti-windup mode=back "))


def test_completion_never_offers_a_removal_that_would_be_refused():
    d = _aw()
    got = _texts(d, "remove ")
    assert not any(t.split()[1] in ("desk", "reviewer", M._inner_integral(d)) for t in got)


def test_add_sensor_completion_leaves_out_the_controllers_own_parts():
    d = _aw()
    got = {t.split()[1] for t in _texts(d, "add-sensor ") if "=" not in t.split()[1]}
    assert "arrivals" in got and "queue" in got
    assert not got & {"desk-base", "desk-base-moves", "reviewer-pace", "reviewer-pace-moves", "served-rate"}, got


def test_anti_windup_completion_is_empty_where_nothing_saturates_the_valve():
    d, _ = _stockroom()
    assert _texts(made(d, "add-integral restock"), "add-anti-windup ") == []
