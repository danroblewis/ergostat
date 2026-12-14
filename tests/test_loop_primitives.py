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
    key = f"stock.{stock}.#readings"
    e.signals[key] = e.signals.get(key, 0.0) + 1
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


WORDS = """
name: words
stocks:
  wrong:
    sensor: {run: "cat wrong.txt", every: 1h}
  spread:
    sensor: {run: "cat spread.txt", every: 1h}
flows:
  corrected: {from: wrong}
goals:
  model-good:
    stock: wrong
    hold: "<= 5"
    drift: {threshold: 3}
  spread-small:
    stock: spread
    hold: "<= 2"
blocks:
  train:
    type: program
    run: "echo 1"
    goal: model-good
    out: flow.corrected
  save-model:
    type: program
    run: "echo saved"
    goal: {name: model-good, when: met}
  tidy:
    type: program
    run: "echo 1"
    goal: {any: [model-good, spread-small]}
  update:
    type: emit
    goal: model-good
    emit: {event: weights.updated, item: "'model/current'"}
"""


def test_the_words_for_gates_emit_blocks_and_a_cusum(tmp_path):
    spec, errs = problems(tmp_path, WORDS)
    assert not errs, errs
    from ergostat import stuck
    from ergostat.spec.explain import Explainer
    assert set(stuck.actors(spec, None, "model-good", {})) == {"train", "tidy", "update"}   # never save-model
    x = Explainer(spec)
    said = x.goal("model-good")
    assert "runs save-model while the goal is met" in said, said
    assert "save-model while the goal is off" not in said
    assert "implied by  naming" not in said and "tidy naming the goal)" in said and "decides for ;" not in said, said
    assert "a cusum → ;" not in said and "reopens the goal once the sum passes 3" in said, said
    b = x.block("update")
    assert "None" not in b and "weights.updated" in b, b
    assert "Runs while goal model-good is met" in x.block("save-model")
    assert "Runs while goal model-good is off or goal spread-small is off" in x.block("tidy")


def test_a_when_met_gate_never_makes_its_goal_stuck(tmp_path):
    spec, errs = problems(tmp_path, WORDS.replace("""  train:
    type: program
    run: "echo 1"
    goal: model-good
    out: flow.corrected
""", "").replace("""    goal: {any: [model-good, spread-small]}""", """    goal: spread-small""").replace("""    goal: model-good
    emit""", "    emit"))
    assert not errs, errs
    from ergostat import stuck
    assert stuck.actors(spec, None, "model-good", {}) == []
    from ergostat.spec.engine import Engine
    p = project(tmp_path, (tmp_path / "ergostat.yaml").read_text())
    snap = {"agents": {}}
    got = stuck.block_step(p, snap, p.model, spec, "save-model", time.time(), None)
    assert "misses its setpoint" not in got["says"], got


def test_a_goal_judged_while_another_misses_reads_the_engines_word(tmp_path):
    p = project(tmp_path, WORDS.replace("""    hold: "<= 2"
""", """    hold: "<= 2"
    while-missed: model-good
""").replace("""    goal: {any: [model-good, spread-small]}
""", """    goal: {any: [model-good, spread-small]}
    affects: [stock.spread]
"""))
    now = time.time()
    s_wrong = next(iter(p.model.spec.stocks["wrong"].sensors.values())).series
    s_spread = next(iter(p.model.spec.stocks["spread"].sensors.values())).series
    p.measurements.add_many([(s_wrong, now - 5, 3.0), (s_spread, now - 5, 9.0)])
    from ergostat import state
    lp = state.snapshot(p, now=now)["loops"]["spread-small"]
    assert lp["status"] == "holding" and lp["word"] == "met", lp      # model-good is met: spread-small is not judged


ADAPT = """
name: adapting
stocks:
  score:
    sensor: {run: "cat score.txt", every: 1h}
goals:
  g:
    stock: score
    hold: "<= 5"
    adapt: {setting: sigma, start: 1, gain: 0.1, limits: [0, 10]}
blocks:
  train:
    type: program
    run: "echo ${sigma}"
    affects: [stock.score]
"""


def test_an_adapt_blocks_steps_are_its_settings_steps(tmp_path):
    p = project(tmp_path, ADAPT)
    now = time.time()
    rows = []
    for i in range(12):                                    # the block steps sigma from 1 up to 2.1 over the hour
        t, v = now - 3600 + i * 300, 1 + 0.1 * i
        rows += [("sensor/sigma.set", t, v), ("block/g-adapt", t, v), ("sensor/score.main", t, 8.0)]
    p.measurements.add_many(rows)
    from ergostat import state
    snap = state.snapshot(p, now=now)
    r = snap["residuals"].get("sigma")
    assert r is None or not r["significant"], r
    assert snap["flows"]["sigma-steps"]["rate"] and "g-adapt" in snap["flows"]["sigma-steps"]["how"], snap["flows"]["sigma-steps"]


def test_an_adapt_resolution_rounds_its_setting_and_steps_only_on_a_real_change(tmp_path):
    text = ADAPT.replace("adapt: {setting: sigma, start: 1, gain: 0.1, limits: [0, 10]}",
                         "adapt: {setting: workers, start: 4, gain: -0.3, limits: [1, 20], leak: 0.2, base: 2, "
                         "resolution: 1}\n    tolerance: 1")
    spec, errs = problems(tmp_path, text)
    assert not errs, errs
    assert spec.blocks["g-adapt"].params["resolution"] == 1
    e = Engine(project(tmp_path, text), say=lambda s: None)
    try:
        stepped, seen = [], []
        for y in (9, 9, 9, *[5.5] * 14):
            out = step(e, "score", y)
            stepped += [x for x in out if x["type"] == "setting.stepped"]
            seen.append(e.signals.get("block.g-adapt"))
        assert all(v == int(v) for v in seen if v is not None), seen
        assert seen[1] == 5 and seen[2] == 6                    # 4 + 1.2, 5.2 + 1.2: whole numbers, the rest kept
        assert len(stepped) < len(seen) - 2, (stepped, seen)    # within its tolerance it leaks to 2 a step at a time
        assert all(x["data"]["value"] != x["data"]["was"] for x in stepped)
        assert seen[-1] == 2, seen
    finally:
        e.close()
    _, errs = problems(tmp_path, text.replace("resolution: 1", "resolution: 0"))
    assert any("resolution" in x.message for x in errs), errs


SEARCH = """
template: search
description: a search whose step size is a setting its goal steps
params:
  target: {type: number, default: 5}
parameters:
  size: {value: 0.1}
stocks:
  score:
    sensor: {run: "cat score.txt", every: 1h}
goals:
  good:
    stock: score
    hold: "<= ${target}"
    adapt: {setting: sigma, start: 1, gain: 0.1, limits: [0, 10]}
blocks:
  step:
    type: program
    run: "python3 step.py --sigma ${sigma} --size ${param.size} --score ${score} --env ${HOME} --at ${target}"
    affects: [stock.score]
"""


def test_a_templates_run_reads_its_own_settings_and_parameters(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "search.yaml").write_text(SEARCH)
    (tmp_path / "proj").mkdir()
    path = tmp_path / "proj" / "ergostat.yaml"
    path.write_text(textwrap.dedent("""
        name: t
        library: ../lib
        uses:
          s:
            use: search
            with: {target: 4}
        """))
    spec, got = read(path)
    assert not [p for p in got if p.level == "error"], [str(p) for p in got if p.level == "error"]
    run = spec.blocks["s-step"].params["run"]
    assert run == "python3 step.py --sigma ${sigma} --size ${param.s-size} --score ${s-score} --env ${HOME} --at 4", run
    (lib / "search.yaml").write_text(SEARCH.replace("${HOME}", "${nope}"))
    _, got = read(path)
    assert any("nope" in p.message for p in got if p.level == "error"), got     # a template's own place, still checked


def _ev(text, **env):
    from ergostat.spec import handlers as h
    return h.evaluate_strict(h.compile_value(text), env)


def test_lists_of_numbers_are_added_and_scaled_element_by_element():
    import pytest
    from ergostat.spec import handlers as h
    d = {"w": [1.0, 2.0, 3.0], "m": [0.5, -1.0, 2.0]}
    assert _ev("data.w + data.m", data=d) == [1.5, 1.0, 5.0]
    assert _ev("data.w - data.m", data=d) == [0.5, 3.0, 1.0]
    assert _ev("data.w * 2", data=d) == [2.0, 4.0, 6.0] and _ev("0.5 * data.w", data=d) == [0.5, 1.0, 1.5]
    assert _ev("data.w / 2", data=d) == [0.5, 1.0, 1.5] and _ev("-data.m", data=d) == [-0.5, 1.0, -2.0]
    assert _ev("data.w + 0.1 * data.m", data=d) == pytest.approx([1.05, 1.9, 3.2])
    assert _ev("dot(data.w, data.m)", data=d) == 0.5 - 2.0 + 6.0
    assert _ev("[[1, 2], [3, 4]] + [[1, 1], [1, 1]]") == [[2, 3], [4, 5]]
    assert _ev("['a'] + ['b']") == ["a", "b"]                    # (a list of text: joined, as before)
    with pytest.raises(h.PatchError, match="same length"):
        _ev("data.w + [1, 2]", data=d)
    with pytest.raises(h.PatchError, match="same length"):
        _ev("dot(data.w, [1])", data=d)
    with pytest.raises(h.BadExpr, match="dot"):
        h.compile_value("dot(data.w)")


def test_a_list_valued_draw_is_seeded_like_the_scalar_ones():
    import pytest
    env = {"_seed": "ev-1", "_field": "move"}
    got = _ev("gauss(0, 0.5, 15)", **env)
    assert isinstance(got, list) and len(got) == 15 and len(set(got)) == 15
    assert _ev("gauss(0, 0.5, 15)", **env) == got                 # the same on every replay
    assert _ev("gauss(0, 0.5, 15, 'other')", **env) != got
    assert _ev("gauss(0, 0.5, 15)", _seed="ev-2", _field="move") != got
    r = _ev("random(4)", **env)
    assert len(r) == 4 and all(0 <= x < 1 for x in r)
    u = _ev("uniform(-1, 1, 3)", **env)
    assert len(u) == 3 and all(-1 <= x <= 1 for x in u)
    assert isinstance(_ev("gauss(0, 1)", **env), float) and isinstance(_ev("random('salt')", **env), float)
    from ergostat.spec import handlers as h
    with pytest.raises(h.PatchError, match="N draws"):
        _ev("random(0)", **env)


def test_variance_folds_a_list_element_by_element():
    import statistics
    import pytest
    from ergostat.spec.changes import aggregate
    rows = [[1.0, 10.0], [2.0, 14.0], [4.0, 9.0], [7.0, 11.0]]
    for rule, f in (("variance", statistics.variance), ("mean", statistics.mean), ("stdev", statistics.stdev)):
        doc, acc = {}, {}
        for i, x in enumerate(rows):
            ops, st = aggregate(doc, "v", x, rule, acc)
            acc["v"] = st
            for o in ops:
                doc["v"] = o["value"]
            if rule != "mean" and i == 0:
                assert doc["v"] is None                            # (null until two, as a number's)
        assert doc["v"] == pytest.approx([f([r[0] for r in rows]), f([r[1] for r in rows])])
    doc, acc = {}, {}
    for x in rows:
        ops, acc["v"] = aggregate(doc, "v", x, "variance", acc, 2)
        for o in ops:
            doc["v"] = o["value"]
    assert doc["v"] == pytest.approx([statistics.variance([4.0, 7.0]), statistics.variance([9.0, 11.0])])
    from ergostat.spec.changes import PatchError
    with pytest.raises(PatchError, match="same length"):
        aggregate(doc, "v", [1.0], "variance", acc, 2)
    doc, acc = {}, {}
    for x in rows[:2]:
        ops, acc["v"] = aggregate(doc, "v", x, "variance", acc)
        for o in ops:
            doc["v"] = o["value"]
    with pytest.raises(PatchError, match="same length"):
        aggregate(doc, "v", [1.0], "variance", acc)
    with pytest.raises(PatchError, match="holds a list"):
        aggregate(doc, "v", 1.0, "variance", acc)


def test_a_list_field_folds_variance_in_a_materialization(tmp_path):
    from ergostat.spec import items as its
    text = """
    materializations:
      population:
        query: type == 'child.born'
        key: gen
        fields:
          gen: {type: integer}
          spread: {type: list of number, fold: variance}
        events:
          born:
            when: "true"
            gen: data.gen
            spread: data.w
    """
    p = project(tmp_path, text)
    for i, w in enumerate(([1, 10], [3, 12], [5, 20])):
        p.events.add("child.born", item=f"c{i}", source="test", data={"gen": 1, "w": w})
    got = {i.id: i for i in its.project(p.events, p.model.spec, None)}
    one = next(iter(got.values()))
    assert one.fields["spread"] == [4.0, 28.0], one.fields


MEAN = """
materializations:
  flower:
    query: type == 'flower.scored'
    key: id
    fields:
      id: {type: text}
      wrong: {type: number}
    events:
      scored:
        when: "true"
        id: data.id
        wrong: data.wrong
stocks:
  weights:
    sensor: {run: "cat w.txt", every: 1h}
flows:
  updated: {to: weights, two-way: true}
goals:
  model-good:
    mean: flower.wrong
    hold: "<= 0.05"
    driven-by: [-stock.weights]
blocks:
  update:
    type: program
    run: "echo 1"
    goal: model-good
    out: flow.updated
"""


def test_a_goal_measured_from_items_says_what_drives_its_measure(tmp_path):
    spec, errs = problems(tmp_path, MEAN)
    assert not errs, errs
    a = spec.auxiliaries["model-good"]
    assert [str(r) for r in a.driven_by] == ["stock.weights"] and a.polarity == {"stock.weights": -1}
    _, got = read(tmp_path / "ergostat.yaml")
    assert not [p for p in got if p.code == "auxiliary-without-causes"], [str(p) for p in got]
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MEAN.replace("    driven-by: [-stock.weights]\n", "")))
    _, got = read(tmp_path / "ergostat.yaml")
    assert [p for p in got if p.code == "auxiliary-without-causes"]
    spec, errs = problems(tmp_path, MEAN.replace("    driven-by: [-stock.weights]\n", "    exogenous: true\n"))
    assert not errs and spec.auxiliaries["model-good"].exogenous
    _, errs = problems(tmp_path, MEAN.replace("    mean: flower.wrong\n", "    stock: weights\n"))
    assert any(e.code == "goal-driven-by" for e in errs), errs
