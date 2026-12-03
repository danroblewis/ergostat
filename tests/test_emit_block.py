"""A block that says one event, with no program (SPEC §9.3, *Saying an event*; spec/emitblock.py): emit: on a program
block, run in ergostat's own process, on an item it takes, an event, or a goal's miss; a field named by a value."""

from __future__ import annotations

import textwrap
import time

from ergostat import model as mdl
from ergostat.claims.record import rung_of
from ergostat.spec import emitblock
from ergostat.spec import items as its
from ergostat.spec.engine import Engine
from ergostat.store import Project

MODEL = """\
name: em
projections:
  sample:
    query: key.startswith('sample/')
    fields:
      state:
        values: [new, weighed]
      weights: {type: map}
    events:
      opened:
        when: type == 'sample.opened'
        '...': data
        state: set('new')
      weighed:
        when: type == 'sample.weighed'
        '...': data
        weights: merge(data.weights)
        state: set('weighed')
stocks:
  waiting: {unit: samples, sensor: {projection: sample, state: new}}
flows:
  weighing: {from: waiting}
blocks:
  weigh:
    type: program
    takes: {projection: sample, at: new, to: [weighed]}
    emit:
      event: sample.weighed
      data:
        by: "'emit'"
        "[data.feature]": data.delta
        weights[data.feature]: data.delta * 2
        twice: data.delta * param.factor
    out: flow.weighing
parameters:
  factor: 2
"""


def write(tmp_path, text: str) -> None:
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


def wait_for(cond, seconds=15.0):
    end = time.time() + seconds
    while time.time() < end:
        got = cond()
        if got:
            return got
        time.sleep(0.05)
    return cond()


def test_keys_named_by_a_value_parse():
    assert emitblock.parse_key("a") == ["a"]
    assert emitblock.parse_key("a.b") == ["a", "b"]
    assert emitblock.parse_key("[data.w]") == [("expr", "data.w")]
    assert emitblock.parse_key("w[data.w].x") == ["w", ("expr", "data.w"), "x"]
    assert emitblock.parse_key("w[d[0]]") == ["w", ("expr", "d[0]")]
    for bad in ("", "a.", "[]", "a b", "a.[x]", "[x"):
        assert emitblock.parse_key(bad) is None, bad


def test_an_item_taken_says_one_event_with_fields_named_by_values(tmp_path):
    p = project(tmp_path)
    b = p.model.spec.blocks["weigh"]
    assert b.emitter is not None and rung_of(p.model.spec, "weigh") == "rule"
    p.events.add("sample.opened", item="sample/1", source="test", data={"feature": "petal", "delta": 0.5})
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        assert wait_for(lambda: its.one(p.events, p.model.spec, "sample/1").state == "weighed")
    finally:
        e.close()
    it = its.one(p.events, p.model.spec, "sample/1")
    assert it.fields["petal"] == 0.5 and it.fields["by"] == "emit" and it.fields["twice"] == 1.0
    assert it.fields["weights"] == {"petal": 1.0}
    said = p.events.query(n=None, type="sample.weighed")
    assert len(said) == 1 and said[0]["item"] == "sample/1"
    assert p.events.query(n=None, item="weigh", type="agent.ran")


def test_started_by_an_event_and_by_a_goals_miss(tmp_path):
    text = """\
    name: em
    projections:
      clf:
        query: key.startswith('clf/')
        fields:
          state: {values: [ok, escalated]}
        events:
          esc:
            when: type == 'clf.escalated'
            '...': data
            state: set('escalated')
          other:
            when: true
            '...': data
    stocks:
      errors: {unit: errors, sensor: {manual: true}}
    flows:
      fixed: {from: errors}
    goals:
      few-errors: {stock: errors, hold: "<= 1"}
    blocks:
      escalate:
        type: program
        on: {missed: few-errors}
        emit:
          event: clf.escalated
          item: "'clf/current'"
          data: {error: data.error, goal: key}
      relay:
        type: program
        on: {event: clf.changed}
        emit:
          event: clf.re-evaluate
          when: data.version > 1
          data: {version: data.version}
      fixer:
        type: program
        goal: few-errors
        run: "true"
        out: flow.fixed
    """
    p = project(tmp_path, text)
    spec = p.model.spec
    assert spec.blocks["escalate"].on.goal == "few-errors" and spec.blocks["escalate"].on.emits == ["clf.escalated"]
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        time.sleep(0.3)
        p.events.add("clf.changed", item="clf/a", source="test", data={"version": 1})
        p.events.add("clf.changed", item="clf/a", source="test", data={"version": 2})
        got = wait_for(lambda: p.events.query(n=None, type="clf.re-evaluate"))
        assert [x["data"] for x in got] == [{"version": 2}] and got[0]["item"] == "clf/a"
        p.events.add("loop.off", item="few-errors", source="ergostat",      # (the goal's miss, as the engine says it)
                     data={"value": 5.0, "setpoint": "<= 1", "error": -4.0})
        said = wait_for(lambda: p.events.query(n=None, type="clf.escalated"))
        assert said and said[0]["item"] == "clf/current" and said[0]["data"]["goal"] == "few-errors"
        assert said[0]["data"]["error"] is not None
    finally:
        e.close()


def test_check_refuses_what_it_cannot_say(tmp_path):
    base = MODEL.replace("params:\n  factor: {value: 2}\n", "")
    got = errors(tmp_path, base.replace("event: sample.weighed", "event: loop.off"))
    assert any(c == "bad-emit" and "ergostat's own record" in m for c, m in got), got
    got = errors(tmp_path, base.replace("        twice: data.delta * param.factor\n", "        x: add(1)\n"))
    assert any(c == "bad-emit" and "folds a field" in m for c, m in got), got
    got = errors(tmp_path, base.replace('"[data.feature]"', '"a b"'))
    assert any(c == "bad-emit" and "is not a field" in m for c, m in got), got
    got = errors(tmp_path, base.replace("    emit:\n", "    run: 'true'\n    emit:\n"))
    assert any(c == "bad-emit" and "no run:" in m for c, m in got), got
    missed = base.replace("    takes: {projection: sample, at: new, to: [weighed]}\n", "    on: {missed: nope}\n")
    got = errors(tmp_path, missed)
    assert any(c == "bad-emit" and "names no item" in m for c, m in got), got
    assert any(c == "unknown-ref" and "nope" in m for c, m in got), got
    prog = base.replace("""    emit:
      event: sample.weighed
      data:
        by: "'emit'"
        "[data.feature]": data.delta
        weights[data.feature]: data.delta * 2
        twice: data.delta * param.factor
""", "    run: 'true'\n").replace("    takes: {projection: sample, at: new, to: [weighed]}\n",
                              "    on: {missed: nope}\n")
    got = errors(tmp_path, prog)
    assert any(c == "bad-trigger" and "only a block that says an event" in m for c, m in got), got
