"""Goals as gates (SPEC §8, §9.3): a goal's stall: (no progress reads stuck and closes its gates until its reading moves),
while-missed: (judged only while another goal is missed), a block gated by several goals (all/any) or while a goal is
met, fresh: true (a run only on a reading newer than its last run's end); the sampled built-ins (filter, difference,
sample) indexed by a count; and a pool read from a built-in's output."""

import textwrap
import time

from ergostat import model as mdl
from ergostat.spec import read
from ergostat.spec.engine import Engine
from ergostat.store import Project

MODEL = """
name: gates
stocks:
  wrong:
    unit: flowers
    sensor: {run: "cat wrong.txt", every: 1h}
  spread:
    unit: flowers
    sensor: {run: "cat spread.txt", every: 1h}
flows:
  arriving: {to: wrong, unit: flowers}
  corrected: {from: wrong, unit: flowers}
goals:
  model-good:
    stock: wrong
    hold: "<= 6"
    stall: {by: 1, within: 3}
  spread-small:
    stock: spread
    hold: "<= 2"
    while-missed: model-good
blocks:
  train:
    type: program
    run: "echo 1"
    goal: {name: model-good, fresh: true}
    out: flow.corrected
  tidy:
    type: program
    run: "echo 1"
    goal: {all: [model-good, {name: spread-small, when: met}]}
    affects: [stock.spread]
  smooth:
    type: filter
    in: stock.wrong
    each: {runs: train}
    last: 2
  change:
    type: difference
    in: stock.wrong
    each: {event: model.trained}
  held:
    type: sample
    in: stock.wrong
    each: {rise: goal.model-good.off}
"""


def project(tmp_path, text=MODEL) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    return Project(mdl.load(tmp_path))


def problems(tmp_path, text):
    p = tmp_path / "ergostat.yaml"
    p.write_text(textwrap.dedent(text))
    spec, got = read(p)
    return spec, [x for x in got if x.level == "error"]


def test_the_model_checks_and_its_gates_are_implied(tmp_path):
    spec, errs = problems(tmp_path, MODEL)
    assert not errs, errs
    g = spec.goals["model-good"]
    assert g.stall == {"by": 1.0, "runs": 3, "seconds": None}
    assert spec.goals["spread-small"].judged_while == ["model-good"]
    tidy = spec.blocks["tidy"]
    assert tidy.goals == ["model-good", "spread-small"]
    gate = spec.blocks["gate-tidy"]
    assert gate.type == "select" and gate.params["pick"] == "min" and gate.implied
    assert {r.name for r in gate.inputs.values()} == {"keep-model-good", "while-spread-small-met"}
    assert spec.blocks["while-spread-small-met"].params["when"] == "met"
    assert spec.blocks["train"].params["fresh"] == ["model-good"]
    assert spec.commanders_of("train")[0].name == "keep-model-good"


def test_bad_keys_are_said(tmp_path):
    _, errs = problems(tmp_path, MODEL.replace("stall: {by: 1, within: 3}", "stall: {by: -1}")
                       .replace("while-missed: model-good", "while-missed: nope")
                       .replace("last: 2", "last: 0"))
    codes = {e.code for e in errs}
    assert "bad-number" in codes and "unknown-ref" in codes, errs
    _, errs = problems(tmp_path, MODEL.replace("each: {runs: train}", "each: {runs: nobody}"))
    assert any("each.runs" in e.message for e in errs), errs


def step(e: Engine, wrong: float, spread: float | None = None, read_at: float | None = None):
    e.signals["stock.wrong"] = wrong
    if spread is not None:
        e.signals["stock.spread"] = spread
    for s in e.spec.stocks["wrong"].sensors.values():
        e.seen[s.series] = read_at if read_at is not None else time.time()
    out: list = []
    e.goals(time.time(), out=out)
    e._builtins(time.time(), None, {}, out, [])
    return out


def test_a_goal_with_no_progress_reads_stuck_and_closes_its_gates(tmp_path):
    e = Engine(project(tmp_path), say=lambda s: None)
    try:
        step(e, 20)
        assert e.signals["goal.model-good.off"] == 1.0 and e.signals["block.keep-model-good"] == 1.0
        train = e.spec.blocks["train"]
        for wrong in (19.5, 19.2, 19.4):                       # three runs, never better by 1
            with e.lock:
                e.count_run(train)
            time.sleep(0.01)
            out = step(e, wrong)
        stuck = [x for x in out if x["type"] == "goal.stuck"]
        assert stuck and "3 runs" in stuck[0]["data"]["why"], out
        assert e.signals["goal.model-good.stuck"] == 1.0
        assert e.signals["block.keep-model-good"] == 0.0        # its gate closed
        out = step(e, 19.3)                                     # the reading barely moves: still stuck
        assert e.signals["goal.model-good.stuck"] == 1.0
        out = step(e, 25)                                       # new data: unstuck, the gate opens again
        assert [x for x in out if x["type"] == "goal.unstuck"]
        assert e.signals["goal.model-good.stuck"] == 0.0 and e.signals["block.keep-model-good"] == 1.0
    finally:
        e.close()


def test_progress_resets_the_stall(tmp_path):
    e = Engine(project(tmp_path), say=lambda s: None)
    try:
        step(e, 20)
        train = e.spec.blocks["train"]
        for wrong in (18, 16, 14, 12):
            with e.lock:
                e.count_run(train)
            out = step(e, wrong)
            assert not [x for x in out if x["type"] == "goal.stuck"]
    finally:
        e.close()


def test_a_conditional_goal_is_judged_only_while_the_other_is_missed(tmp_path):
    e = Engine(project(tmp_path), say=lambda s: None)
    try:
        step(e, 3, spread=9)                                    # model-good met: spread-small is not judged
        assert e.signals["goal.spread-small.off"] == 0.0
        step(e, 20, spread=9)                                   # model-good missed: now it is
        assert e.signals["goal.spread-small.off"] == 1.0
        assert e.signals["block.gate-tidy"] == 0.0              # all: model-good missed, spread-small not met
        step(e, 20, spread=1)
        assert e.signals["block.gate-tidy"] == 1.0
    finally:
        e.close()


def test_a_fresh_gate_waits_for_a_newer_reading(tmp_path):
    e = Engine(project(tmp_path), say=lambda s: None)
    try:
        train = e.spec.blocks["train"]
        assert e.fresh_gate(train)                              # never ran: free
        step(e, 20, read_at=100.0)
        e.finished["train"] = 200.0
        assert not e.fresh_gate(train)
        step(e, 20, read_at=300.0)
        assert e.fresh_gate(train)
    finally:
        e.close()


def test_the_sampled_blocks_step_on_counts_not_the_clock(tmp_path):
    p = project(tmp_path)
    e = Engine(p, say=lambda s: None)
    try:
        step(e, 10)
        assert e.signals["block.smooth"] == 10 and "block.change" not in e.signals
        step(e, 12)                                             # no run, no event: nothing sampled
        assert e.signals["block.smooth"] == 10
        with e.lock:
            e.count_run(e.spec.blocks["train"])
        step(e, 12)
        assert e.signals["block.smooth"] == 11                  # the mean of 10 and 12
        e.sampling.look()                                       # (counted from now)
        p.events.add("model.trained", item="m", source="test", data={})
        p.events.add("model.trained", item="m", source="test", data={})
        e.sampling.look()
        assert e.signals["each.event.model.trained"] == 2
        step(e, 15)
        assert e.signals["block.change"] == 5                   # 15 now less 10, its sample when it started
        assert e.signals["block.held"] == 10                    # held at the first reading, when it rose
    finally:
        e.close()


def test_a_pool_read_from_a_blocks_output(tmp_path):
    text = MODEL + textwrap.dedent("""
      batch:
        type: expr
        in: {w: stock.wrong}
        expr: "min(w, 5)"
    materializations:
      flower:
        query: key.startswith('flower/')
        fields:
          state:
            values: [new, done]
        events:
          seen:
            when: type == 'flower.seen'
            state: set('new')
    """)
    text = text.replace("""  train:
    type: program
    run: "echo 1"
""", """  train:
    type: program
    run: "echo 1"
    takes: {materialization: flower, at: new}
    pool: {now: block.batch, most: 4}
""")
    spec, errs = problems(tmp_path, text)
    assert not errs, errs
    assert str(spec.blocks["train"].pool_now) == "block.batch"
    _, errs = problems(tmp_path, text.replace("block.batch", "block.train"))
    assert any("pool.now" in x.message for x in errs), errs
