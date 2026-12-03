"""The feedback-loop primitives as the iris learning models found them (SPEC §8, §9.2, §9.3): a stall judged while a
gate still acts past the setpoint, a stall's time that does not count a suspended host, and the rest of the fixes their
reports asked for."""

import textwrap
import time

from ergostat import model as mdl
from ergostat.spec import read
from ergostat.spec.engine import Engine
from ergostat.store import Project

UNTIL = """
name: until
stocks:
  score:
    sensor: {run: "cat score.txt", every: 1h}
flows:
  corrected: {from: score}
goals:
  g:
    stock: score
    hold: "<= 5"
    stall: {by: 0.5, within: 3}
blocks:
  train:
    type: program
    run: "echo 1"
    goal: g
    until: "<= 4.2"
    out: flow.corrected
"""


def project(tmp_path, text) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    return Project(mdl.load(tmp_path))


def problems(tmp_path, text):
    p = tmp_path / "ergostat.yaml"
    p.write_text(textwrap.dedent(text))
    spec, got = read(p)
    return spec, [x for x in got if x.level == "error"]


def step(e: Engine, stock: str, y: float, now: float | None = None):
    e.signals[f"stock.{stock}"] = y
    for s in e.spec.stocks[stock].sensors.values():
        e.seen[s.series] = time.time()
    out: list = []
    now = time.time() if now is None else now
    e.goals(now, out=out)
    e._builtins(now, None, {}, out, [])
    return out


def test_a_stall_is_judged_while_a_gate_acts_past_the_setpoint(tmp_path):
    e = Engine(project(tmp_path, UNTIL), say=lambda s: None)
    try:
        step(e, "score", 6)
        assert e.signals["block.keep-g"] == 1.0
        step(e, "score", 4.6)                                   # met, but held on to its until: 4.2
        assert e.signals["goal.g.off"] == 0.0 and e.signals["block.keep-g"] == 1.0
        out = []
        for _ in range(3):
            with e.lock:
                e.count_run(e.spec.blocks["train"])
            time.sleep(0.01)
            out += step(e, "score", 4.6)
        stuck = [x for x in out if x["type"] == "goal.stuck"]
        assert stuck and "3 runs" in stuck[0]["data"]["why"], out
        assert e.signals["block.keep-g"] == 0.0                 # the training stops
    finally:
        e.close()


TIMED = UNTIL.replace("stall: {by: 0.5, within: 3}", "stall: {by: 0.5, within: {time: 2h}}")


def test_a_stall_in_time_does_not_count_a_suspended_host(tmp_path):
    e = Engine(project(tmp_path, TIMED), say=lambda s: None)
    clock = [1000.0]
    e._clock = lambda: clock[0]
    try:
        t0 = time.time()
        step(e, "score", 8, now=t0)
        clock[0] += 60
        step(e, "score", 8, now=t0 + 60)
        clock[0] += 120                                         # the host slept 9 hours: its monotonic clock did not move
        out = step(e, "score", 8, now=t0 + 9 * 3600)
        assert not [x for x in out if x["type"] == "goal.stuck"], out
        assert e.signals["goal.g.stuck"] == 0.0
        clock[0] += 9 * 3600                                    # 9 hours with no reading at all: at most 3 read intervals
        out = step(e, "score", 8, now=t0 + 18 * 3600)
        stuck = [x for x in out if x["type"] == "goal.stuck"]
        assert stuck and "3h" in stuck[0]["data"]["why"], out
    finally:
        e.close()


TOLERANT = """
name: tolerant
stocks:
  score:
    sensor: {run: "cat score.txt", every: 1h}
flows:
  corrected: {from: score}
goals:
  g:
    stock: score
    hold: "<= 4.2"
    tolerance: 0.8
blocks:
  train:
    type: program
    run: "echo 1"
    goal: g
    out: flow.corrected
"""


def test_a_tolerance_is_hysteresis_for_the_gate_and_check_says_no_more(tmp_path):
    e = Engine(project(tmp_path, TOLERANT), say=lambda s: None)
    try:
        for y, on in ((4.8, 0.0), (5.5, 1.0), (4.5, 1.0), (4.0, 0.0), (4.8, 0.0)):
            step(e, "score", y)
            assert e.signals["block.keep-g"] == on, (y, on)
    finally:
        e.close()
    _, errs = problems(tmp_path, TOLERANT)
    assert not errs
    _, got = read(tmp_path / "ergostat.yaml")
    assert not [p for p in got if p.code == "onoff-no-hysteresis"]
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(TOLERANT.replace("    tolerance: 0.8\n", "")))
    _, got = read(tmp_path / "ergostat.yaml")
    assert [p for p in got if p.code == "onoff-no-hysteresis"]
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(TOLERANT.replace("    tolerance: 0.8\n", "")
                                                            .replace('"<= 4.2"', '"<= 0"')))
    _, got = read(tmp_path / "ergostat.yaml")
    assert not [p for p in got if p.code == "onoff-no-hysteresis"]       # a queue held empty


def test_until_reads_a_declared_number(tmp_path):
    text = UNTIL.replace('until: "<= 4.2"', 'until: "<= ${param.release}"') + """
parameters:
  release: {value: 4.2}
"""
    spec, errs = problems(tmp_path, text)
    assert not errs, errs
    assert str(spec.blocks["keep-g"].params["until"]) == "<= 4.2"
    spec, errs = problems(tmp_path, UNTIL.replace('until: "<= 4.2"', 'goal: {name: g, until: "<= ${goal.g.setpoint}"}')
                          .replace("    goal: g\n", ""))
    assert not errs, errs
    assert str(spec.blocks["keep-g"].params["until"]) == "<= 5"
    _, errs = problems(tmp_path, UNTIL.replace('until: "<= 4.2"', 'until: "<= ${param.nope}"'))
    assert any("param.nope" in e.message for e in errs), errs
