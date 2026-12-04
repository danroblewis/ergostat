"""The closed-loop projection's control as the engine's (docs/proposals/designing-loops-step-by-step.md, 4.2): an
integral without each: steps once per reading of its goal's measure, a setting stock holds what the integral set (its
flow never an input), the control sampled once each ``every`` when asked, and a cascade's outer integral moves the
inner goal's setpoint."""

from __future__ import annotations

import textwrap

from ergostat.numbers import closedloop as cl
from ergostat.numbers import observe as ob
from ergostat.numbers import simulate as sim
from ergostat.numbers.blockmodels import BlockModel

PI = """\
name: pi
stocks:
  queue: {unit: items, initial: 14, sensor: {manual: true, every: 5m}}
  desk-base: {unit: items, initial: 0}
flows:
  arrivals: {to: queue, rate: 4}
  served: {from: queue}
  desk-base-moves: {to: desk-base, two-way: true}
goals:
  queue-short: {stock: queue, hold: "<= 10", tolerance: 1}
blocks:
  desk: {type: proportional, goal: queue-short, gain: 2, max: 30}
  desk-i: {type: integral, goal: queue-short, gain: -0.1, limits: [0, 30], out: flow.desk-base-moves}
  desk-sum: {type: expr, in: {p: block.desk, i: stock.desk-base}, expr: "p + i", out: block.reviewer}
  reviewer: {type: person, ask: "Review the queue.", out: flow.served}
"""

CASCADE = """\
name: cascade
stocks:
  queue: {unit: items, initial: 5, sensor: {manual: true, every: 5m}}
  done: {unit: items, initial: 0, sensor: {manual: true, every: 5m}}
flows:
  arrivals: {to: queue, rate: 4}
  served: {from: queue, to: done}
  shipped: {from: done, rate: 1}
goals:
  queue-short: {stock: queue, hold: "<= 10", tolerance: 1}
  done-high: {stock: done, hold: ">= 50", tolerance: 1}
blocks:
  outer: {type: integral, goal: done-high, gain: -0.2, limits: [2, 10], out: goal.queue-short}
  desk: {type: proportional, goal: queue-short, gain: 2, max: 30, out: block.reviewer}
  reviewer: {type: person, ask: "Review the queue.", out: flow.served}
"""


def compiled(tmp_path, text: str):
    from ergostat import spec as S
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    sp, problems = S.read(tmp_path / "ergostat.yaml", extremes=False)
    assert not [p for p in problems if p.level == "error"], problems
    return sp


def run(sp, hours: float, every: float | None, points: int, extra: dict | None = None):
    grid = ob.Grid(-60.0, 0.0, 1)
    data = ob.Data(grid)
    pl = sim.plan(sp)
    models = {}
    for name, b in sp.blocks.items():
        if not b.builtin:
            for t in b.targets():
                if t.kind == "flow":
                    f = sp.flows[t.name]
                    cs = sp.commanders_of(name)
                    models[f"flow.{t.name}"] = BlockModel(name, f"flow.{t.name}", form="command", gate=cs[0].name,
                                                          source=f.source, target=f.target)
    for name, f in sp.flows.items():
        data.values[f"flow.{name}"] = [float(f.rate or 0.0)]
    data.values.update(extra or {})
    state = {s: float(sp.stocks[s].initial or 0.0) for s in pl.integrate}
    at = sim.Run([], {}, {}, [], state, {})
    return cl.closed(sp, data, at, hours * 3600.0, pl, points, models, cl.Start(), every=every)


def test_an_integral_steps_once_a_reading(tmp_path):
    sp = compiled(tmp_path, PI)
    got = run(sp, 2.0, 300.0, 24)
    G = got.control.G
    assert G["stock.queue.#readings"] == 24              # one reading a pass: 2 h at 5 minutes
    assert G["block.desk-i"] > 0                         # it stepped: the queue started over its ceiling
    base = got.values["stock.desk-base"]
    assert base[0] < base[5]                              # its setting rose while the queue was over


def test_unsampled_the_readings_follow_the_sensor_period(tmp_path):
    sp = compiled(tmp_path, PI)
    got = run(sp, 1.0, None, 12)
    n = got.control.G["stock.queue.#readings"]
    assert 11 <= n <= 13                                  # the sensor's 5 minutes over an hour, not every substep
    assert got.control.G["block.desk-i"] > 0


def test_the_sum_reads_the_setting_the_integral_set(tmp_path):
    sp = compiled(tmp_path, PI)
    got = run(sp, 2.0, 300.0, 24)
    G = got.control.G
    assert abs(got.values["stock.desk-base"][-1] - G["block.desk-i"]) < 1e-9
    assert abs(G["block.desk-sum"] - (G["block.desk"] + G["block.desk-i"])) < 1e-9


def test_a_setting_flow_is_never_an_input(tmp_path):
    sp = compiled(tmp_path, PI)
    got = run(sp, 2.0, 300.0, 24, {"flow.desk-base-moves": [50.0]})   # a rate it would integrate, were it an input
    assert abs(got.values["stock.desk-base"][-1] - got.control.G["block.desk-i"]) < 1e-9
    assert max(got.values["stock.desk-base"]) <= 30.0


def test_sampled_control_commands_a_staircase(tmp_path):
    sp = compiled(tmp_path, PI)
    got = run(sp, 1.0, 900.0, 12)                        # a pass each 15 minutes, a point each 5
    u = [round(v, 9) for v in got.values["flow.served"]]
    assert u[0] == u[1] == u[2]                           # held between passes
    assert got.control.G["stock.queue.#readings"] == 4


def test_a_cascade_moves_the_inner_setpoint(tmp_path):
    sp = compiled(tmp_path, CASCADE)
    got = run(sp, 6.0, 300.0, 72)
    sh = got.control.sh
    assert sh.setpoint["queue-short"] != 10.0             # the outer integral set it
    assert 2.0 <= sh.setpoint["queue-short"] <= 10.0
