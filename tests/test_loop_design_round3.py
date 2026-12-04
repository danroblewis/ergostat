"""Loop design, round 3 (docs/proposals/designing-loops-step-by-step.md, its status): anti-windup as a move (an
integral's ``windup:``, clamp or back-calculation), ``add-cascade on=process`` (an inner loop on the supply line), the
canonical loop of a stock fed through a supply line, and the stockroom example where each added part plainly helps."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from ergostat.loopdesign import file as F
from ergostat.loopdesign import moves as M
from ergostat.loopdesign import reduce as R
from ergostat.loopdesign import scores as S
from ergostat.loopdesign import test as T
from ergostat.spec import blocks as bl
from ergostat.spec.ir import Ref

from tests.test_loop_design_structure import CANON

ROOT = Path(__file__).resolve().parent.parent


def tried(d: dict) -> dict:
    spec, errors, _ = F.compile_design(d)
    assert spec is not None, errors
    res = T.run(d, spec)
    assert res.valid, res.invalid
    return S.scores(res)


def made(d: dict, *moves: str) -> dict:
    for mv in moves:
        op, args = M.parse(mv)
        d = M.apply(d, op, args).design
    return d


# ---- an integral's windup:

class _Compiled:
    def __init__(self, text: str, tmp: Path):
        from ergostat import spec as SP
        (tmp / "ergostat.yaml").write_text(text)
        spec, problems = SP.read(tmp / "ergostat.yaml", extremes=False)
        self.spec, self.errors = spec, [str(getattr(p, "message", p)) for p in problems if p.level == "error"]


def compile_text(text: str) -> _Compiled:
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        return _Compiled(text, Path(t))

@pytest.mark.parametrize("bad", [{"clamp": "queue"}, {"clamp": "stock.queue", "back": "stock.queue"},
                                 {"back": "stock.queue"}, {"clamp": "stock.queue", "below": -1}, "clamp"])
def test_a_windup_that_says_no_stock_is_refused(bad):
    w = yaml.safe_dump(bad, default_flow_style=True).strip()
    got = compile_text(CANON_TEXT.replace("WINDUP", w))
    assert any("windup" in str(e) for e in got.errors), got.errors


CANON_TEXT = """\
name: w
stocks: {queue: {unit: items, initial: 0}, pace: {unit: items/h, initial: 0}}
flows: {served: {from: queue}, steps: {to: pace, two-way: true}}
auxiliaries: {rate: {unit: items/h, equation: flow.served, driven-by: [+flow.served]}}
goals: {at: {auxiliary: rate, hold: '>= 5', tolerance: 0}}
blocks: {i: {type: integral, goal: at, gain: 1, limits: [0, 50], deadband: 0, out: flow.steps, windup: WINDUP}}
"""


def _stepped(windup, queue: float, measured: float, track: float | None = None) -> float:
    """One integral, its goal's error from ``measured`` (setpoint 5), stepped twice with the queue at ``queue``."""
    w = yaml.safe_dump(windup, default_flow_style=True).strip() if windup else "null"
    text = CANON_TEXT.replace(", windup: WINDUP", "" if windup is None else f", windup: {w}")
    got = compile_text(text)
    assert not got.errors, got.errors
    spec = got.spec
    b = bl.make(spec.blocks["i"], spec)
    n = {"v": 0.0}
    sig = {"stock.queue": queue, "goal.at.error": 5 - measured, "auxiliary.rate": track, "auxiliary.rate.#readings": 0}

    def get(r: Ref):
        if str(r).endswith("#readings"):
            return n["v"]
        return sig.get(str(r))
    out = b.compute(get, 0)
    for _ in range(2):
        n["v"] += 1
        out = b.compute(get, 0)
    return out


def test_without_windup_the_integral_keeps_adding_what_the_valve_cannot_do():
    assert _stepped(None, queue=0, measured=0) > 0


def test_clamp_holds_a_rising_step_while_the_stock_is_empty_and_takes_it_once_it_is_not():
    assert _stepped({"clamp": "stock.queue", "below": 1}, queue=0.5, measured=0) == 0
    assert _stepped({"clamp": "stock.queue", "below": 1}, queue=3, measured=0) > 0


def test_back_calculation_moves_it_back_toward_what_the_valve_achieves():
    got = _stepped({"back": "stock.queue", "track": "auxiliary.rate", "gain": 0.5}, queue=0, measured=0, track=0)
    assert got == 0


# ---- the moves

def test_add_anti_windup_on_a_cascade_writes_the_inner_integrals_windup_and_compiles():
    d = made(copy.deepcopy(CANON), "add-integral desk", "add-cascade")
    got = M.apply(d, "add-anti-windup", [])
    inner = M._inner_integral(d)
    assert got.part == inner and got.design["blocks"][inner]["windup"] == {"clamp": "stock.queue", "below": 1}
    back = M.apply(d, "add-anti-windup", ["mode=back"])
    w = back.design["blocks"][inner]["windup"]
    assert w["back"] == "stock.queue" and w["track"].startswith("auxiliary.") and w["gain"] == 0.5
    tried(got.design)
    tried(back.design)
    assert ("add-anti-windup", [inner]) in M.candidates(d)
    with pytest.raises(M.MoveError, match="already"):
        M.apply(got.design, "add-anti-windup", [inner])


def test_back_calculation_needs_a_loop_that_measures_what_the_valve_does():
    d = made(copy.deepcopy(CANON), "add-integral desk")
    with pytest.raises(M.MoveError, match="cascade"):
        M.apply(d, "add-anti-windup", ["mode=back"])
    M.apply(d, "add-anti-windup", [])                    # (clamp works on any integral)


STOCKROOM = ROOT / "examples" / "loop-design-stockroom" / "ergostat.yaml"


def _stockroom() -> dict:
    got = compile_text(STOCKROOM.read_text())
    assert not got.errors, got.errors
    d, notes = R.canonical("s", got.spec, "in-stock")
    return d, notes


def test_the_canonical_loop_of_a_stock_fed_through_a_supply_line_keeps_the_line_and_the_models_valve():
    d, notes = _stockroom()
    assert d["flows"]["received"]["equation"] == "stock.on-order / lead-time"
    assert d["flows"]["ordered"]["to"] == "on-order" and "buyer" in d["blocks"] and "restock" in d["blocks"]
    assert d["parameters"]["lead-time"]["value"] == 3
    assert any("supply line" in n for n in notes)
    spec, _, _ = F.compile_design(d)
    assert T.valve_of(spec, "in-stock") == ("buyer", "ordered")


def test_add_cascade_on_process_holds_the_supply_line_and_is_refused_without_one():
    d, _ = _stockroom()
    got = M.apply(d, "add-cascade", ["on=process"])
    b = got.design["blocks"]
    assert got.design["goals"]["on-order-held"]["stock"] == "on-order"
    assert b["restock"]["out"] == "block.on-order-wanted" and b["on-order-wanted"]["out"] == "goal.on-order-held"
    assert b["on-order-sum"]["out"] == "block.buyer" and b["on-order-sum"]["in"]["o"] == "flow.received"
    tried(got.design)
    assert ("add-cascade", ["on=process"]) in M.candidates(d)
    with pytest.raises(M.MoveError, match="supply line"):
        M.apply(copy.deepcopy(CANON), "add-cascade", ["on=process"])


def test_the_stockroom_walk_each_part_plainly_helps():
    """The README's walk: primitive, PI, a cascade on the supply line, a stronger integral, the feedforward: the share
    missed falls at every step."""
    d, _ = _stockroom()
    walk = ["add-integral restock", "add-cascade on=process", "tune restock-i.gain=1", "add-feedforward from=taken gain=3"]
    missed = [tried(d)["missed"]["value"]]
    for mv in walk:
        d = made(d, mv)
        missed.append(tried(d)["missed"]["value"])
    assert all(b < a for a, b in zip(missed, missed[1:])), missed
    assert missed[-1] < 0.05
