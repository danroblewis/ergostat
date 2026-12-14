"""The built-in goal types after adapt (SPEC §8, *Goal types*; docs/proposals/goal-types.md): anneal (a temperature
cooled per step and reheated on new data), champion (a winner replaced only by a better one scored on the same data)
and drift (a met goal reopened only on a sustained shift in its measure: a CUSUM, never one noisy reading)."""

from __future__ import annotations

import textwrap

from ergostat import model as mdl
from ergostat.spec import blocks as bl
from ergostat.spec.engine import Engine
from ergostat.spec.ir import Block, Goal, Ref, Setpoint, Spec
from ergostat.store import Project

T0 = 1_700_000_000.0

BASE = """\
name: gt
stocks:
  wrong: {unit: flowers, sensor: {run: echo 3, every: 1h}}
flows:
  trained: {from: wrong, unit: flowers}
goals:
  model-good:
    stock: wrong
    hold: "<= 5"
GOAL
blocks:
  train:
    type: program
    goal: model-good
    every: 1h
    run: echo ${temperature}
    out: flow.trained
"""


def write(tmp_path, text: str):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))


def project(tmp_path, text: str) -> Project:
    write(tmp_path, text)
    m = mdl.load(tmp_path)
    assert m.spec is not None, [str(e) for e in m.errors]
    return Project(m)


def errors(tmp_path, text: str) -> list[tuple[str, str]]:
    from ergostat.spec import read
    write(tmp_path, text)
    _, got = read(tmp_path / "ergostat.yaml", extremes=False)
    return [(x.code, x.message) for x in got if x.level == "error"]


ANNEAL = BASE.replace("GOAL\n", """\
    anneal:
      setting: temperature
      start: 2
      cool: 0.5
      each: step.done
      reheat: 0.5
      reheat-on: data.changed
      limits: [0.1, 4]
""")


def test_anneal_adds_a_temperature_and_an_anneal_block_made_by_the_goal(tmp_path):
    spec = project(tmp_path, ANNEAL).model.spec
    b = spec.blocks["model-good-anneal"]
    assert b.type == "anneal" and [str(t) for t in b.targets()] == ["flow.temperature-steps"]
    assert b.params["each"] == Ref("each", "event", "step.done")
    assert b.params["reheat-on"] == Ref("each", "event", "data.changed")
    assert b.where.made_by == "goal.model-good (anneal)" and "temperature" in spec.stocks


def test_anneal_cools_per_each_and_reheats_per_event_clamped():
    spec = Spec.__new__(Spec)
    spec.goals = {}
    b = Block("a", "anneal", {}, {"out": [Ref("flow", "t-steps")]},
              {"cool": 0.5, "reheat": 1.0, "start": 2.0, "limits": [0.1, 2.5], "each": Ref("each", "event", "s"),
               "reheat-on": Ref("each", "event", "d")})
    blk = bl.make(b, spec)
    sig = {}
    get = lambda r: sig.get(str(r))                                     # noqa: E731
    assert blk.step(get, 0) == 2.0                                      # its first look: nothing counted
    sig["each.event.s"] = 2.0                                           # two steps: x0.25
    assert blk.step(get, 1) == 0.5 and blk.cause == "cooled"
    sig["each.event.d"] = 1.0                                           # new data: +1
    assert blk.step(get, 2) == 1.5 and blk.cause == "reheated"
    sig["each.event.d"] = 3.0                                           # clamped at the top
    assert blk.step(get, 3) == 2.5
    sig["each.event.s"] = 30.0
    assert blk.step(get, 4) == 0.1                                      # and at the bottom


def test_the_engine_cools_the_temperature_on_each_event_and_a_run_reads_it(tmp_path):
    p = project(tmp_path, ANNEAL)
    spec = p.model.spec
    e = Engine(p, say=lambda s: None)
    try:
        p.measurements.add_many([("sensor/wrong.main", T0, 9.0)])
        e.evaluate(full=True)
        assert e.signals["stock.temperature"] == 2.0
        e.sampling.look()                                               # counted from now
        p.events.add("step.done", data={})
        p.events.add("data.changed", data={})
        e.sampling.look()
        e.evaluate()
        assert e.signals["stock.temperature"] == 2.0 * 0.5 + 0.5
        got = p.events.query(n=None, type="setting.stepped")
        assert len(got) == 1 and got[0]["data"]["why"] == "cooled and reheated"
        cmd, _ = e.program(spec.blocks["train"], {"block": "train"}, spec)
        assert cmd == "echo 1.5"
    finally:
        e.close()


def test_anneal_checks_its_section(tmp_path):
    got = errors(tmp_path, ANNEAL.replace("      cool: 0.5\n", ""))
    assert any("goal model-good: anneal: needs cool:" in m for _, m in got), got
    got = errors(tmp_path, ANNEAL.replace("cool: 0.5", "cool: 1.5"))
    assert any("cool: more than 0 and at most 1" in m for _, m in got), got


DRIFT = BASE.replace("GOAL\n", """\
    tolerance: 0.5
    drift: {threshold: 2}
""").replace("run: echo ${temperature}", "run: echo hi")


def test_drift_adds_a_cusum_block(tmp_path):
    spec = project(tmp_path, DRIFT).model.spec
    b = spec.blocks["model-good-drift"]
    assert b.type == "cusum" and b.goal == "model-good" and b.params["threshold"] == 2 and b.params["least"] == 2
    assert bl.trigger_key(b, spec) == "stock.wrong.#readings"


def test_the_cusum_fires_on_a_sustained_shift_not_on_one_reading():
    spec = Spec.__new__(Spec)
    spec.goals = {"g": Goal("g", Ref("stock", "w"), Setpoint("<=", 5.0), 0.5)}
    blk = bl.make(Block("d", "cusum", {}, {}, {"threshold": 2.0, "goal": "g", "least": 2}), spec)
    sig = {"goal.g.off": 0.0, "goal.g": 5.0}
    n = [0]

    def read(y):
        n[0] += 1
        sig["stock.w.#readings"], sig["stock.w"] = float(n[0]), y
        return blk.step(lambda r: sig.get(str(r)), n[0])

    assert read(4.0) == 0.0
    assert read(20.0) == 0.0                         # one wild reading: a sum of 14.5, but one reading alone
    assert read(3.0) == 0.0 and blk.s == 12.0        # a good one takes some back
    for _ in range(20):
        read(1.0)
    assert blk.s == 0.0
    assert read(6.0) == 0.0 and read(6.0) == 0.0     # 0.5, then 1.0: past the slack, under the threshold
    assert read(6.0) == 0.0 and read(6.0) == 0.0     # 1.5, 2.0
    assert read(6.0) == 1.0                          # 2.5: past 2 over five readings in a row: drifted
    sig["goal.g.off"] = 1.0                          # reopened: it starts again
    assert read(6.0) == 0.0 and blk.s == 0.0


def test_a_met_goal_with_drift_is_reopened_only_on_a_sustained_shift(tmp_path):
    p = project(tmp_path, DRIFT)
    e = Engine(p, say=lambda s: None)
    t = [T0]

    def reading(y):
        t[0] += 1
        p.measurements.add_many([("sensor/wrong.main", t[0], y)])
        e.evaluate()

    try:
        p.measurements.add_many([("sensor/wrong.main", T0, 3.0)])
        e.evaluate(full=True)
        assert e.status["model-good"] == "holding"
        reading(9.0)                                                    # one noisy reading: still met
        assert e.status["model-good"] == "holding" and e.signals["goal.model-good.off"] == 0.0
        reading(3.0)                                                    # the sum: 3.5, then 1.0
        reading(6.0)
        reading(6.0)                                                    # 1.5, 2.0: not past 2
        assert e.status["model-good"] == "holding"
        reading(6.0)                                                    # 2.5, over three readings in a row
        assert e.status["model-good"] == "off"
        drifted = p.events.query(n=None, type="goal.drifted")
        assert len(drifted) == 1 and drifted[0]["item"] == "model-good"
        reading(3.0)                                                    # back: met again, judged as any goal
        assert e.status["model-good"] == "holding"
    finally:
        e.close()


DRIFT_EACH = DRIFT.replace("drift: {threshold: 2}", "drift: {threshold: 2, least: 1, each: batch.scored}")


def test_drift_with_each_steps_once_per_event_never_per_repeated_reading(tmp_path):
    """A measure that is a statistic of a batch (modelling2's healing windows) is read on the clock: with each:, the
    CUSUM steps once per batch event, on the first reading at or after it, so the clock repeating a bad batch's
    reading never adds to the sum."""
    p = project(tmp_path, DRIFT_EACH)
    spec = p.model.spec
    b = spec.blocks["model-good-drift"]
    assert b.params["each"] == Ref("each", "event", "batch.scored") and bl.trigger_key(b, spec) == "each.event.batch.scored"
    e = Engine(p, say=lambda s: None)
    t = [T0]

    def reading(y, batch=False):
        if batch:
            p.events.add("batch.scored", data={})
        t[0] += 1
        p.measurements.add_many([("sensor/wrong.main", t[0], y)])
        e.sampling.look()
        e.evaluate()

    try:
        p.measurements.add_many([("sensor/wrong.main", T0, 3.0)])
        e.evaluate(full=True)
        e.sampling.look()                                               # counted from now
        assert e.status["model-good"] == "holding"
        reading(6.5, batch=True)                                        # one bad batch: 1.5 - 0.5 = 1.0
        for _ in range(10):
            reading(6.5)                                                # the clock reading it again: no step
        assert e.status["model-good"] == "holding" and e.builtins["model-good-drift"].s == 1.0
        reading(6.5, batch=True)                                        # a second bad batch: 2.0, not past 2
        reading(6.0, batch=True)                                        # 2.5: past 2
        assert e.status["model-good"] == "off"
        assert len(p.events.query(n=None, type="goal.drifted")) == 1
        reading(3.0)                                                    # back: met again, with no batch scored
        assert e.status["model-good"] == "holding"
        reading(9.0)                                                    # one noisy reading: still met
        assert e.status["model-good"] == "holding"
    finally:
        e.close()


CHAMPION = BASE.replace("""  model-good:
    stock: wrong
    hold: "<= 5"
GOAL
""", """  model-good:
    stock: wrong
    hold: "<= 5"
  best:
    hold: "<= 0.1"
    champion: {scored: model.scored, of: data.model, data: data.version}
""").replace("run: echo ${temperature}", "run: echo hi")


def test_champion_adds_a_materialization_and_measures_its_score(tmp_path):
    spec = project(tmp_path, CHAMPION).model.spec
    assert "best-champion" in spec.items
    assert spec.items["best-champion"].where.made_by == "goal.best (champion)"
    assert spec.goals["best"].of == Ref("auxiliary", "best")


def test_champion_is_replaced_only_by_a_better_score_on_the_same_data(tmp_path):
    from ergostat.spec.engine import read_sensor
    p = project(tmp_path, CHAMPION)
    spec = p.model.spec
    for i, (model, version, score) in enumerate([
            ("a", "v1", 0.3),          # the first: the winner
            ("b", "v1", 0.2),          # better on the same data: replaces it
            ("c", "v2", 0.01),         # better, but on other data: not compared
            ("b", "v2", 0.25),         # the winner scored again on new data: moves to it
            ("d", "v2", 0.3),          # worse on the same data: kept
            ("e", "v2", 0.2)]):        # better on the same data: replaces it
        p.events.add("model.scored", data={"model": model, "version": version, "score": score}, at=T0 + i)
    from ergostat.spec import items as it
    got = it.one(p.events, spec, "best", "best-champion")
    assert got is not None
    f = got.fields
    assert (f["winner"], f["scored_on"], f["score"], f["scores"], f["replaced"]) == ("e", "v2", 0.2, 6, 2), f
    s = next(iter(spec.auxiliaries["best"].sensors.values()))
    v, why = read_sensor(spec, s, p.events)
    assert why == "" and abs(v - 0.2) < 1e-9, (v, why)


def test_the_blocks_view_says_what_the_anneal_and_the_cusum_do(tmp_path):
    from ergostat.blockdiagram import diagram
    write(tmp_path, ANNEAL.replace("  model-good:\n", "  model-good:\n    tolerance: 0.5\n").replace(
        "    anneal:", "    drift: {threshold: 2}\n  other:\n    stock: wrong\n    hold: \"<= 7\"\n    anneal:"))
    g = diagram(mdl.load(tmp_path))
    a = next(x for x in g["nodes"] if x["id"] == "blk:other-anneal")
    assert a["fn"]["kind"] == "anneal" and "T ← 0.5 T once per step.done event" in a["says"], a["says"]
    c = next(x for x in g["nodes"] if x["id"] == "blk:model-good-drift")
    assert c["fn"]["kind"] == "cusum" and "never on one reading" in c["says"], c["says"]
