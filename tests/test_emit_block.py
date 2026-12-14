"""An emit block, an event rule (SPEC §9.3, *Saying an event*; spec/emitblock.py): type: emit, run in ergostat's own
process, on an item it takes, an event, or a goal's miss; a field named by a value; run: refused; its rung always a rule
(the model query, the runs, the diagram); the old form (type: program with emit:) still read, noted and migrated."""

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
materializations:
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
  waiting: {unit: samples, sensor: {materialization: sample, state: new}}
flows:
  weighing: {from: waiting}
blocks:
  weigh:
    type: emit
    takes: {materialization: sample, at: new, to: [weighed]}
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
    materializations:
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
        type: emit
        on: {missed: few-errors}
        emit:
          event: clf.escalated
          item: "'clf/current'"
          data: {error: data.error, goal: key}
      relay:
        type: emit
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
        ran = wait_for(lambda: (lambda r: r if len(r) == 2 else None)(p.events.query(n=None, item="relay",
                                                                                     type="agent.ran")))
        did = sorted((x["data"].get("did") or {} for x in ran), key=lambda d: d.get("branch", ""))
        assert [d.get("branch") for d in did] == ["said", "silent"], did      # its trace's did: the rule's evaluation
        assert did[0]["conditions"] == [{"term": "when: data.version > 1", "value": True}]
        assert did[0]["value"] == {"event": "clf.re-evaluate", "item": "clf/a", "data": {"version": 2}}
        assert did[1]["conditions"][0]["value"] is False and "value" not in did[1]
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
    for k, v in (("run", "'true'"), ("daemon", "d"), ("prompt", "hi"), ("ask", "hi")):
        got = errors(tmp_path, base.replace("    emit:\n", f"    {k}: {v}\n    emit:\n"))
        assert any(c == "emit-with-run" and f"no {k}:" in m for c, m in got), (k, got)
    old = base.replace("    type: emit\n", "    type: program\n")             # the old form with run: as before
    got = errors(tmp_path, old.replace("    emit:\n", "    run: 'true'\n    emit:\n"))
    assert any(c == "bad-emit" and "no run:" in m for c, m in got), got
    got = errors(tmp_path, base.replace("    emit:\n      event: sample.weighed\n", "    nothing:\n      event: x.y\n"))
    assert any(c == "missing-key" and "needs emit:" in m for c, m in got), got
    missed = base.replace("    takes: {materialization: sample, at: new, to: [weighed]}\n", "    on: {missed: nope}\n")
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
""", "    run: 'true'\n").replace("    takes: {materialization: sample, at: new, to: [weighed]}\n",
                              "    on: {missed: nope}\n").replace("    type: emit\n", "    type: program\n")
    got = errors(tmp_path, prog)
    assert any(c == "bad-trigger" and "only a block that says an event" in m for c, m in got), got


# ---- the old form, its migration, its rung, and the docs

OLD = MODEL.replace("    type: emit\n", "    type: program\n")


def test_the_old_form_still_runs_and_check_notes_it(tmp_path):
    from ergostat.spec import read
    write(tmp_path, OLD)
    _, got = read(tmp_path / "ergostat.yaml", extremes=False)
    assert not [x for x in got if x.level == "error"], got
    notes = [x for x in got if x.code == "emit-block-type"]
    assert len(notes) == 1 and notes[0].level == "note" and "write type: emit" in notes[0].message
    assert notes[0].about == "block.weigh" and notes[0].where.line == OLD.split("\n").index("    type: program") + 1
    p = project(tmp_path, OLD)
    assert rung_of(p.model.spec, "weigh") == "rule"
    p.events.add("sample.opened", item="sample/1", source="test", data={"feature": "petal", "delta": 0.5})
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        assert wait_for(lambda: its.one(p.events, p.model.spec, "sample/1").state == "weighed")
    finally:
        e.close()
    write(tmp_path, MODEL)                                              # (type: emit says no note)
    _, got = read(tmp_path / "ergostat.yaml", extremes=False)
    assert not [x for x in got if x.code == "emit-block-type"]


def test_the_migration_rewrites_the_old_form(tmp_path, capsys):
    from ergostat.cli import main
    from ergostat.spec import read
    flow = OLD.replace("parameters:\n", """\
  relay: {type: program, on: {event: sample.weighed}, emit: {event: sample.relayed, data: {x: 1}}}
  worker:
    type: program
    run: "true"
parameters:
""")
    write(tmp_path, flow)
    assert main(["-C", str(tmp_path), "check", "--migrate-queries"]) == 0        # a dry run: shown, not written
    out = capsys.readouterr().out
    assert "block weigh: an emit block" in out and "block relay: an emit block" in out and "+ type: emit" in out
    assert (tmp_path / "ergostat.yaml").read_text() == textwrap.dedent(flow)
    assert main(["-C", str(tmp_path), "check", "--migrate-queries", "--write"]) == 0
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "  weigh:\n    type: emit\n" in text and "relay: {type: emit, on:" in text
    assert "  worker:\n    type: program\n" in text                          # a program with run: is left alone
    spec, got = read(tmp_path / "ergostat.yaml", extremes=False)
    assert not [x for x in got if x.level == "error" or x.code == "emit-block-type"], got
    assert spec.blocks["weigh"].type == spec.blocks["relay"].type == "emit"


AGENT = """\
agents:
  runner: {kind: KIND}
"""


def test_an_emit_blocks_agent_is_a_rule_and_its_rung_is_always_rule(tmp_path):
    named = MODEL.replace("    type: emit\n", "    type: emit\n    agent: runner\n")
    got = errors(tmp_path, named + AGENT.replace("KIND", "program"))
    assert any(c == "agent-kind" and "its rung is always rule" in m for c, m in got), got
    assert not errors(tmp_path, named + AGENT.replace("KIND", "rule"))
    old = OLD.replace("    type: program\n", "    type: program\n    agent: runner\n") + AGENT.replace("KIND", "program")
    p = project(tmp_path, old)                                  # the old form on a program agent: still read, a rule
    assert rung_of(p.model.spec, "weigh") == "rule" and p.model.agents["weigh"].kind == "rule"


def test_its_rung_reads_rule_in_the_model_query_the_runs_and_the_diagram(tmp_path):
    from ergostat.blockdiagram import diagram
    from ergostat.modelquery.answer import answer
    from ergostat.modelquery.graph import graph_of
    from ergostat.web.agent_spec import _rung_why
    from ergostat.web.server import Live
    p = project(tmp_path)
    assert graph_of(p.model).nodes["block.weigh"].props["rung"] == "rule"
    now = time.time()
    got = answer(Live(p), p, "all | blocks rule | as table", {}, now - 3600, now, 60, time.monotonic() + 10, False)
    assert "weigh" in {str(r[0]).split(".")[-1] for r in got["rows"]}, got["rows"]
    assert "event rule" in _rung_why(p.model.spec, p.model.spec.blocks["weigh"])
    p.events.add("sample.opened", item="sample/1", source="test", data={"feature": "petal", "delta": 0.5})
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        assert wait_for(lambda: its.one(p.events, p.model.spec, "sample/1").state == "weighed")
    finally:
        e.close()
    started = p.events.query(n=None, item="weigh", type="agent.started")
    assert started and started[0]["data"]["rung"] == "rule"                 # the runs table's rung column
    from ergostat.spec import runitems
    assert runitems.derive(started[0])["data"]["rung"] == "rule"                 # (the run object's rung)
    gated = MODEL.replace("parameters:\n", "goals:\n  few-waiting: {stock: waiting, hold: '<= 5'}\nparameters:\n") \
        .replace("    type: emit\n", "    type: emit\n    goal: few-waiting\n")     # (in a loop, so it is drawn)
    (tmp_path / "drawn").mkdir()
    write(tmp_path / "drawn", gated)
    g = diagram(mdl.load(tmp_path / "drawn"), {})
    node = next(n for n in g["nodes"] if n["id"] == "blk:weigh")
    assert node["tier"] == "rule" and node["fn"]["kind"] == "emit"          # drawn "weigh · emit · rule" (bdCaption)


def test_help_spec_teaches_type_emit():
    from ergostat import helpdocs
    text = helpdocs.read("spec")
    assert "**Saying an event** (`type: emit`" in text and "*Signal rules and event rules.*" in text
    say = text[text.index("**Saying an event**"):text.index("**How a commanded block runs.**")]
    assert "    type: emit\n" in say and "type: program\n" not in say.replace("`type: program` with", "")
    guide = helpdocs.read("agent-guide")
    assert "type: emit" in guide
