"""Goal types (SPEC §8, *Goal types*; docs/proposals/goal-types.md; spec/goaltypes.py): a goal's one nested section,
named by a type, expanded into the parts it adds; the goal measuring items itself (share:, mean:, variance:, over:);
the integral block adapt: adds, stepped once per event of a kind or per reading, its setting read as ${NAME}."""

from __future__ import annotations

import math
import textwrap

from ergostat import model as mdl
from ergostat.spec import blocks as bl
from ergostat.spec.engine import Engine, read_sensor
from ergostat.spec.ir import Ref
from ergostat.store import Project

T0 = 1_700_000_000.0

MODEL = """\
name: es
materializations:
  child:
    query: type.startswith('child.')
    key: n
    fields:
      n: {type: integer}
      better: {type: boolean}
      loss: {type: number}
      state:
        values: [new, settled]
    events:
      settled:
        when: type == 'child.settled'
        n: data.n
        better: data.better
        loss: data.loss
        state: "'settled'"
stocks:
  children: {unit: children, sensor: {materialization: child, state: settled}}
flows:
  children-in: {to: children}
goals:
  one-fifth:
    share: child.better
    over: {last: 20}
    hold: "== 0.2"
    tolerance: 0.05
    adapt:
      setting: sigma
      start: 0.5
      scale: log
      gain: -0.2
      limits: [0.001, 10]
      each: child.settled
blocks:
  mutate:
    type: program
    every: 1h
    run: echo ${sigma}
    out: flow.children-in
"""


def write(tmp_path, text: str):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))


def project(tmp_path, text: str = MODEL) -> Project:
    write(tmp_path, text)
    m = mdl.load(tmp_path)
    assert m.spec is not None, [str(e) for e in m.errors]
    return Project(m)


def errors(tmp_path, text: str) -> list[tuple[str, str]]:
    from ergostat.spec import read
    write(tmp_path, text)
    _, got = read(tmp_path / "ergostat.yaml", extremes=False)
    return [(x.code, x.message) for x in got if x.level == "error"]


def test_adapt_adds_a_setting_its_flow_and_an_integral_block_marked_made_by_the_goal(tmp_path):
    spec = project(tmp_path).model.spec
    assert "sigma" in spec.stocks and spec.flows["sigma-steps"].two_way and spec.flows["sigma-steps"].target == "sigma"
    b = spec.blocks["one-fifth-adapt"]
    assert b.type == "integral" and b.goal == "one-fifth" and [str(t) for t in b.targets()] == ["flow.sigma-steps"]
    assert b.params["scale"] == "log" and b.params["each"] == Ref("each", "event", "child.settled") and b.params["limits"] == [0.001, 10.0]
    for part in (spec.stocks["sigma"], spec.flows["sigma-steps"], b):
        assert part.where.made_by == "goal.one-fifth (adapt)"
    assert "set" in spec.stocks["sigma"].sensors                    # its level: what the block last set it to
    assert spec.goals["one-fifth"].of == Ref("auxiliary", "one-fifth")  # share: made the goal's measure


def test_the_section_is_checked_against_the_types_params_naming_both_levels(tmp_path):
    got = errors(tmp_path, MODEL.replace("gain: -0.2", "gian: -0.2"))
    assert any("goal one-fifth: adapt: unknown key 'gian'" in m for _, m in got), got
    assert any("goal one-fifth: adapt: needs gain:" in m for _, m in got), got
    got = errors(tmp_path, MODEL.replace("    adapt:", "    adpat:"))
    assert any(c == "unknown-goal-type" and "no goal type 'adpat' (known: adapt" in m for c, m in got), got
    got = errors(tmp_path, MODEL.replace("setting: sigma", "setting: sigma\n      sets: goal.one-fifth"))
    assert any("give one of setting or sets" in m for _, m in got), got
    got = errors(tmp_path, MODEL.replace("scale: log", "scale: cubic"))
    assert any("adapt.scale: one of linear, log" in m for _, m in got), got
    clash = MODEL.replace("stocks:\n", "stocks:\n  sigma: {unit: x}\n")
    assert any(c == "goal-type-clash" for c, _ in errors(tmp_path, clash))


def test_an_owners_own_goal_type_is_declared_by_name_and_path(tmp_path):
    (tmp_path / "types").mkdir()
    (tmp_path / "types" / "floor.yaml").write_text(textwrap.dedent("""\
        goal-type: floor
        params:
          least: {type: number, required: true}
        needs: measure
        adds:
          parameters:
            ${goal}-floor: {value: "${least}"}
        """))
    text = MODEL.replace("name: es\n", "name: es\ngoal-types:\n  floor: types/floor.yaml\n").replace(
        "goals:\n", "goals:\n  enough:\n    stock: children\n    hold: \">= 3\"\n    floor: {least: 2}\n")
    spec = project(tmp_path, text).model.spec
    assert spec.parameters["enough-floor"].value == 2
    assert spec.parameters["enough-floor"].where.made_by == "goal.enough (floor)"


def test_a_goal_measures_the_share_mean_and_variance_of_its_items_field(tmp_path):
    text = MODEL.replace("blocks:\n", """\
  low-loss:
    mean: child.loss
    hold: "<= 1"
  spread:
    variance: child.loss
    over: {last: 2}
    hold: "<= 1"
blocks:
""")
    p = project(tmp_path, text)
    spec = p.model.spec
    for n, (better, loss) in enumerate([(True, 1.0), (False, 2.0), (False, 4.0), (True, 6.0)]):
        p.events.add("child.settled", data={"n": n, "better": better, "loss": loss}, at=T0 + n)
    def read(goal):
        s = next(iter(spec.auxiliaries[goal].sensors.values()))
        v, why = read_sensor(spec, s, p.events)
        assert why == "", why
        return v
    assert abs(read("one-fifth") - 0.5) < 1e-9
    assert abs(read("low-loss") - 3.25) < 1e-9
    assert abs(read("spread") - 1.0) < 1e-9                          # the last two: 4 and 6


def test_the_integral_steps_once_per_event_in_log_scale_clamped_and_leaks_back_in_band():
    from ergostat.spec.ir import Block, Goal, Setpoint, Spec
    spec = Spec.__new__(Spec)
    spec.goals = {"g": Goal("g", Ref("auxiliary", "m"), Setpoint("==", 0.2), 0.05)}
    b = Block("g-adapt", "integral", {}, {"out": [Ref("goal", "inner")]},
              {"gain": -0.2, "scale": "log", "start": 0.5, "limits": [0.001, 10.0], "each": Ref("each", "event", "x.done"), "leak": 0.5,
               "base": 1.0, "goal": "g"})
    blk = bl.make(b, spec)
    sig = {"each.event.x.done": 0.0, "goal.g.error": -0.3}
    get = lambda r: sig.get(str(r))                                     # noqa: E731
    assert blk.step(get, 0) == 0.5                                     # its first look: no step
    assert blk.step(get, 1) == 0.5                                     # no new event: no step
    sig["each.event.x.done"] = 1.0
    assert abs(blk.step(get, 2) - 0.5 * math.exp(0.06)) < 1e-12        # d ln sigma = -0.2 x -0.3
    sig["each.event.x.done"] = 3.0                                         # two more events: two steps
    assert abs(blk.step(get, 3) - 0.5 * math.exp(0.18)) < 1e-12
    sig["goal.g.error"], sig["each.event.x.done"] = 0.01, 4.0              # in band: half way back to base, in ln
    v = blk.step(get, 4)
    assert abs(math.log(v) - (math.log(0.5) + 0.18) / 2) < 1e-12
    sig["goal.g.error"], sig["each.event.x.done"] = -1e6, 5.0              # clamped
    assert blk.step(get, 5) == 10.0


def test_the_engine_steps_the_setting_on_each_event_records_it_and_a_run_reads_it(tmp_path):
    p = project(tmp_path)
    spec = p.model.spec
    e = Engine(p, say=lambda s: None)
    try:
        p.measurements.add_many([("sensor/one-fifth.main", T0, 0.5)])   # the share now: 0.5, error -0.3
        e.evaluate(full=True)
        assert e.signals["stock.sigma"] == 0.5
        e.sampling.look()                                               # counted from now
        p.events.add("child.settled", data={"n": 1, "better": True})
        e.sampling.look()
        e.evaluate()
        want = 0.5 * math.exp(0.06)
        assert abs(e.signals["stock.sigma"] - want) < 1e-9
        stepped = p.events.query(n=None, type="setting.stepped")
        assert len(stepped) == 1 and stepped[0]["item"] == "sigma" and stepped[0]["data"]["goal"] == "one-fifth"
        cmd, _ = e.program(spec.blocks["mutate"], {"block": "mutate"}, spec)
        assert cmd == f"echo {want!r}"
        assert abs(p.measurements.latest("sensor/sigma.set")[1] - want) < 1e-9
    finally:
        e.close()
    e = Engine(p, say=lambda s: None)                                   # restarted: from where it was
    try:
        e.evaluate(full=True)
        assert abs(e.signals["stock.sigma"] - 0.5 * math.exp(0.06)) < 1e-9
    finally:
        e.close()


def test_sets_steps_another_goals_setpoint_a_cascade(tmp_path):
    text = MODEL.replace("setting: sigma", "sets: inner").replace("      start: 0.5\n", "").replace(
        "run: echo ${sigma}", "run: echo ${goal.inner.setpoint}").replace(
        "goals:\n", "goals:\n  inner:\n    stock: children\n    hold: \">= 4\"\n").replace(
        "limits: [0.001, 10]", "limits: [1, 100]")
    p = project(tmp_path, text)
    spec = p.model.spec
    assert [str(t) for t in spec.blocks["one-fifth-adapt"].targets()] == ["goal.inner"]
    e = Engine(p, say=lambda s: None)
    try:
        p.measurements.add_many([("sensor/one-fifth.main", T0, 0.5)])
        e.evaluate(full=True)
        assert e.setpoint["inner"] == 4.0                               # starts at the setpoint written
        e.sampling.look()                                               # counted from now
        p.events.add("child.settled", data={"n": 1, "better": True})
        e.sampling.look()
        e.evaluate()
        assert abs(e.setpoint["inner"] - 4 * math.exp(0.06)) < 1e-9
    finally:
        e.close()


def test_trigger_key_per_reading_without_each(tmp_path):
    spec = project(tmp_path, MODEL.replace("      each: child.settled\n", "")).model.spec
    assert bl.trigger_key(spec.blocks["one-fifth-adapt"], spec) == "auxiliary.one-fifth.#readings"


def test_the_blocks_view_draws_the_adapter_as_an_integral_controller_of_its_setting(tmp_path):
    from ergostat.blockdiagram import diagram
    write(tmp_path, MODEL)
    g = diagram(mdl.load(tmp_path))
    n = next(x for x in g["nodes"] if x["id"] == "blk:one-fifth-adapt")
    assert n["fn"]["kind"] == "integral" and "integral" in n["says"], n
