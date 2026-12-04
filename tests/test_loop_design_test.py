"""A loop design's test (ergostat/loopdesign/test.py, scores.py): the closed-loop projection on a timeline from 0 with
the test's schedule, the valve's assumed form, reality, and the scores per kind of goal."""

from __future__ import annotations

import copy

import yaml

from ergostat.loopdesign import file as F
from ergostat.loopdesign import scores as S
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
test:
  length: 12h
  every: 5m
  setpoint: {queue-short: [[0, 10], [3h, 6]]}
  inputs: {arrivals: [[0, 4], [6h, 8], [9h, 4]]}
reality: {}
""")


def design(**k) -> dict:
    d = copy.deepcopy(CANON)
    for path, v in k.items():
        node = d
        parts = path.split("__")
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = v
    return d


def steady(gain: float) -> dict:
    d = design()
    d["blocks"]["desk"]["gain"] = gain
    d["test"] = {"length": "12h", "every": "5m", "setpoint": {"queue-short": [[0, 10]]}, "inputs": {"arrivals": [[0, 4]]}}
    return d


def test_the_same_design_runs_the_same():
    a, b = T.run(design()), T.run(design())
    assert a.series == b.series and a.times == b.times
    assert a.times[0] == 300.0 and abs(a.times[-1] - 12 * 3600) < 1e-6   # elapsed seconds, never a clock time


def test_p_leaves_the_offset_d_over_k_and_doubling_the_gain_halves_it():
    # y settles at r + d/Kp: 10 + 4/2 = 12; then 10 + 4/4 = 11 (the reading is a whole number, as the sensor counts)
    y2 = T.run(steady(2)).series["y"][-1]
    y4 = T.run(steady(4)).series["y"][-1]
    assert abs(y2 - 12) <= 0.5
    assert abs(y4 - 11) <= 0.5


def test_dead_time_past_the_limit_keeps_swinging_and_below_it_does_not():
    d = design(reality={"reviewer": {"dead-time": "15m"}})
    d["blocks"]["desk"]["gain"] = 8                        # Kθ ≈ 8 × (0.25 + 0.04) h ≈ 2.3, past π/2
    s = S.scores(T.run(d))
    assert s["swings"]["keeps"]
    d["blocks"]["desk"]["gain"] = 2                        # Kθ ≈ 0.6
    s = S.scores(T.run(d))
    assert not s["swings"]["keeps"] and s["swings"]["value"] == 0
    ys = T.run(design(reality={"reviewer": {"dead-time": "15m"}}) | {"blocks": {**CANON["blocks"], "desk": {
        **CANON["blocks"]["desk"], "gain": 8}}}).series["y"]
    assert max(ys) < 40                                     # a bounded limit cycle, never growing


PI = yaml.safe_load("""\
loop-design: pi
stocks:
  queue: {unit: items, initial: 4, sensor: {manual: true}}
  desk-base: {unit: items, initial: 0}
flows:
  arrivals: {to: queue, rate: 4}
  served: {from: queue}
  desk-base-moves: {to: desk-base, two-way: true}
goals:
  queue-short: {stock: queue, hold: "<= 10", tolerance: 1}
blocks:
  desk: {type: proportional, goal: queue-short, gain: 2, max: 30}
  desk-i: {type: integral, goal: queue-short, gain: -0.1, limits: [0, 30], deadband: 0, out: flow.desk-base-moves}
  desk-sum: {type: expr, in: {p: block.desk, i: stock.desk-base}, expr: "p + i", out: block.reviewer}
  reviewer: {type: person, ask: "Review the queue.", out: flow.served}
test: {length: 12h, every: 5m, setpoint: {queue-short: [[0, 10]]}, inputs: {arrivals: [[0, 4]]}}
""")


def test_pi_settles_within_its_band_where_p_does_not():
    s = S.scores(T.run(PI))
    assert s["offset"]["value"] == 0.0
    assert S.scores(T.run(steady(2)))["offset"]["value"] > 0.5


def test_offset_never_says_within_its_band_while_the_goal_stays_off():
    # the integral's deadband the goal's tolerance (the default): it stops inside the band but past the setpoint, and
    # a goal once off stays off until back to its setpoint: missed and offset say the same thing
    d = copy.deepcopy(PI)
    del d["blocks"]["desk-i"]["deadband"]
    s = S.scores(T.run(d))
    assert s["missed"]["value"] > 0.5 and 0 < s["offset"]["value"] <= 1
    assert "stays off until back to 10" in s["offset"]["said"]
    # gain 8 under the lowered ceiling (the verifier's case): inside the tolerance, past the setpoint, off
    g8 = S.scores(T.run(design(blocks__desk={**CANON["blocks"]["desk"], "gain": 8})))
    assert g8["offset"]["value"] > 0 and "within its band" not in g8["offset"]["said"]
    assert g8["missed"]["said"].startswith("missed ")


def test_most_holds_the_flow_and_the_limits_stop_wind_up():
    d = copy.deepcopy(PI)
    d["reality"] = {"reviewer": {"most": 6}}
    d["test"]["inputs"] = {"arrivals": [[0, 8]]}           # more than the reviewers can ever do
    r = T.run(d)
    assert max(v for v in r.series["v"] if v is not None) <= 6 + 1e-9
    assert max(r.levels["desk-base"]) <= 30 + 1e-9          # the integral's limits: no wind-up past them
    assert S.scores(r)["effort"]["at_most"] > 0.5


def test_the_command_valve_never_drains_below_zero():
    d = steady(8)
    d["stocks"]["queue"]["initial"] = 0
    d["test"]["setpoint"] = {"queue-short": [[0, 0.5]]}
    d["goals"]["queue-short"]["tolerance"] = 0
    r = T.run(d)
    assert min(r.levels["queue"]) >= -1e-9


def test_an_equation_valve_runs_only_while_commanded():
    d = steady(2)
    d["flows"]["served"]["equation"] = "stock.queue / 2"
    d["blocks"]["desk"] = {"type": "onoff", "goal": "queue-short", "until": "<= 6", "out": "block.reviewer"}
    r = T.run(d)
    on = [u for u in r.series["u"]]
    v = r.series["v"]
    assert any(x == 0 for x in on)
    for i in range(1, len(v)):
        if not on[i - 1] and not on[i]:
            assert v[i] == 0.0


def test_scores_per_kind_of_goal():
    ceiling = S.scores(T.run(design()))
    assert ceiling["missed"]["said"].startswith("missed ") and "(over its ceiling)" in ceiling["missed"]["said"]
    floor = yaml.safe_load("""\
loop-design: shelf
stocks:
  shelf: {unit: items, initial: 30, sensor: {manual: true}}
flows:
  restock: {to: shelf}
  used: {from: shelf, rate: 4}
goals:
  shelf-full: {stock: shelf, hold: ">= 20", tolerance: 1}
blocks:
  buyer: {type: proportional, goal: shelf-full, gain: 4, max: 30, out: block.stocker}
  stocker: {type: person, ask: "Restock at the rate asked.", out: flow.restock}
""")
    r = T.run(floor)
    assert r.plan.setpoint[1][1] == 28.0                    # a floor steps up by 40%: the harder side
    assert r.plan.inputs["used"][1][1] == 8.0               # the load: what drains it, doubled at the half
    fs = S.scores(r)
    assert fs["missed"]["said"].endswith("(under its floor)")
    eq = copy.deepcopy(floor)
    eq["goals"]["shelf-full"]["hold"] = "== 20"
    es = S.scores(T.run(eq))
    assert "from its setpoint" in es["offset"]["said"] or es["offset"]["value"] == 0


def test_nothing_to_load_it_with_is_said_not_tested():
    d = design()
    del d["flows"]["arrivals"]
    d["test"] = {"length": "6h", "every": "5m"}
    r = T.run(d)
    s = S.scores(r)
    assert s["peak"].get("untested") and "not tested" in s["peak"]["said"]
    assert any("not tested: disturbance" in n for n in r.notes)


def test_the_valve_is_said_to_be_an_assumption():
    r = T.run(design())
    assert any("the test assumes it does what it is told" in n and "ERGOSTAT_COMMAND" in n for n in r.notes)


def test_a_verdict_compares_and_a_better_design_wins():
    a, b = T.run(steady(2)), T.run(PI)
    sa, sb = S.scores(a), S.scores(b)
    word, said = S.verdict(sb, sa, b)
    assert word in ("better", "mixed") and said
    assert S.better_than(sb, sa, b)
    assert S.verdict(sa, sa, a)[0] == "the same"


def test_the_file_is_never_a_model(tmp_path):
    from ergostat import spec as Sp
    (tmp_path / "ergostat.yaml").write_text(F.dump(design()))
    _, problems = Sp.read(tmp_path / "ergostat.yaml", extremes=False)
    assert any(p.level == "error" for p in problems)        # loop-design: is not a model's key
