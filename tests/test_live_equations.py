"""Live equations (spec/livedyn.py, SPEC §7b *Live equations*): an auxiliary's or a flow's equation worked out as the engine
runs, a goal judged on it and a block reading it; an unsensed stock integrated live from its flows, kept across a
restart; a sensor's reading winning over the equation; and check no longer calling such a goal unjudgeable."""

from __future__ import annotations

import math

import pytest

from ergostat.spec import livedyn
from tests.test_observer import Clock, _engine, _read

SMOOTHED = """
name: live
parameters:
  window: {value: 1h}
  share: 0.5
stocks:
  queue:
    unit: jobs
    sensor: {run: "echo 0", every: 10s}
auxiliaries:
  smooth-queue:
    unit: jobs
    driven-by: +stock.queue
    equation: SMOOTH(stock.queue, window)
  half-queue:
    unit: jobs
    driven-by: +stock.queue
    equation: share * stock.queue
goals:
  calm:
    auxiliary: smooth-queue
    hold: "<= 5"
blocks:
  watch:
    type: expr
    in: {h: auxiliary.half-queue}
    expr: h + 1
"""

TEMPERATURE = """
name: anneal
parameters:
  cooling: {value: 0.5, unit: 1/h}
stocks:
  temperature:
    unit: degrees
    initial: 100
flows:
  cooling:
    from: temperature
    driven-by: +stock.temperature
    equation: cooling * stock.temperature
goals:
  cool:
    stock: temperature
    hold: "<= 50"
"""


def test_a_smooth_auxiliary_is_worked_out_live_and_its_goal_judged(tmp_path, monkeypatch):
    e = _engine(tmp_path, SMOOTHED, monkeypatch)
    _read(e, "sensor/queue.main", 2)
    e.evaluate(tick=True)
    assert e.signals["auxiliary.smooth-queue"] == pytest.approx(2)        # a delay starts in equilibrium
    assert e.signals["auxiliary.half-queue"] == pytest.approx(1)
    assert e.signals["block.watch"] == pytest.approx(2)                   # a block reads it
    assert e.signals["goal.calm.off"] == 0
    _read(e, "sensor/queue.main", 20)                                     # a step: the smoothing follows over its hour
    for _ in range(60):
        e.clock.t += 60
        e.evaluate(tick=True)
    got = e.signals["auxiliary.smooth-queue"]
    assert got == pytest.approx(2 + 18 * (1 - math.exp(-1)), rel=0.05)
    assert e.signals["goal.calm.off"] == 1
    assert e.p.events.query(n=None, type="loop.off", item="calm")
    kept = e.p.measurements.latest("live/auxiliary.smooth-queue")
    assert kept is not None and kept[1] > 2


def test_an_unsensed_stock_is_integrated_live_and_resumes_after_a_restart(tmp_path, monkeypatch):
    clock = Clock()
    e = _engine(tmp_path, TEMPERATURE, monkeypatch, clock)
    e.evaluate(tick=True)
    assert e.signals["stock.temperature"] == pytest.approx(100)
    for _ in range(120):                                                  # two hours, a pass a minute
        clock.t += 60
        e.evaluate(tick=True)
    assert e.signals["stock.temperature"] == pytest.approx(100 * math.exp(-1), rel=0.02)
    assert e.signals["flow.cooling"] == pytest.approx(0.5 * e.signals["stock.temperature"], rel=1e-6)
    assert e.signals["goal.cool.off"] == 0
    was = e.p.measurements.latest("live/stock.temperature")[1]
    e2 = _engine(tmp_path, TEMPERATURE, monkeypatch, clock)               # a restart: it goes on from where it was kept
    e2.evaluate(tick=True)
    assert e2.signals["stock.temperature"] == pytest.approx(was)


def test_a_sensor_wins_over_the_equation(tmp_path, monkeypatch):
    text = SMOOTHED.replace("    equation: share * stock.queue\n",
                            "    equation: share * stock.queue\n    sensor: {run: \"echo 0\", every: 10s}\n")
    e = _engine(tmp_path, text, monkeypatch)
    _read(e, "sensor/queue.main", 2)
    _read(e, "sensor/half-queue.main", 7)
    e.evaluate(tick=True)
    assert e.signals["auxiliary.half-queue"] == 7
    assert "auxiliary.half-queue" not in livedyn.live_parts(e.spec)


def test_an_equation_reading_a_part_with_no_value_is_not_shown(tmp_path, monkeypatch):
    e = _engine(tmp_path, SMOOTHED, monkeypatch)
    e.evaluate(tick=True)                                                 # the queue not read yet
    assert "auxiliary.smooth-queue" not in e.signals and "goal.calm.off" not in e.signals


def test_check_no_longer_calls_a_goal_on_a_live_equation_unjudgeable(tmp_path):
    from ergostat import spec as sp
    from ergostat.spec.findings import find
    for text, live in ((SMOOTHED, True), (SMOOTHED.replace("    equation: SMOOTH(stock.queue, window)\n", ""), False)):
        (tmp_path / "ergostat.yaml").write_text(text)
        spec, probs = sp.read(tmp_path / "ergostat.yaml")
        assert not [x for x in probs if x.level == "error"], probs
        codes = {(p.code, p.about) for p in find(spec, extremes=False)}
        assert (("unjudgeable-goal", "goal.calm") in codes) is not live
    (tmp_path / "ergostat.yaml").write_text(TEMPERATURE)
    spec, _ = sp.read(tmp_path / "ergostat.yaml")
    assert ("unjudgeable-goal", "goal.cool") not in {(p.code, p.about) for p in find(spec, extremes=False)}

