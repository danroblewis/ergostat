"""What check and the loop see of a loop that closes through events or SQL (``affects:``), and the findings that read
such a model wrongly: an ``onoff`` without ``until:`` (a hint), ``competing-commands`` on an expr that combines the
gates it reads, ``saturating`` on a block a switch commands or that reports no moves, a controller reading
``goal.X.error`` counted as acting for X, and an SQL sensor naming a column no view has (said at check)."""

from __future__ import annotations

import textwrap
import time

from ergostat import model as mdl
from ergostat.datasources import _itemviews
from ergostat.spec import read
from ergostat.spec import watch
from ergostat.store import Project

MODEL = """
materializations:
  flower:
    query: key.startswith('flower/')
    show: [species]
    fields:
      state:
        values: [new, judged]
      wrong: {}
      score: {}
    events:
      flower-added:
        when: type == 'flower.added'
        '...': data
        state: set('new')
      flower-judged:
        when: type == 'flower.judged'
        score: data.score
        state: set('judged')
goals:
  model-good:
    description: the share of flowers judged wrong
    query: "select count(*) from flower where wrong = 1"
    source: sql
    hold: "<= 5"
    unit: flowers
blocks:
  judge:
    type: program
    description: judges a flower; what it prints folds into the flower, which the SQL sensor reads
    run: "true"
    in: goal.model-good.error
    takes: {materialization: flower, at: new, to: judged}
"""


def write(tmp_path, text: str):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    return read(tmp_path / "ergostat.yaml", extremes=False)


def codes(problems, code: str) -> list:
    return [p for p in problems if p.code == code]


def test_a_loop_through_sql_is_missing_feedback_until_it_is_declared(tmp_path):
    spec, problems = write(tmp_path, MODEL)
    assert not [p for p in problems if p.level == "error"], [str(p) for p in problems if p.level == "error"]
    assert codes(problems, "missing-feedback")
    spec, problems = write(tmp_path, MODEL.replace("    in: goal.model-good.error\n",
                                                   "    in: goal.model-good.error\n    affects: goal.model-good\n"))
    assert not [p for p in problems if p.level == "error"], [str(p) for p in problems if p.level == "error"]
    assert spec.blocks["judge"].affects[0].name == "model-good"
    assert not codes(problems, "missing-feedback")
    lp = spec.loop("model-good")
    assert lp.actuators == ["judge"] and lp.controllers == ["judge"] and lp.closes
    m = mdl.load(tmp_path)
    assert m.loop("model-good").closes                       # the status's loop: it can close
    from ergostat import stuck
    assert stuck.actors(spec, m, "model-good", {}) == ["judge"]
    from ergostat.spec.explain import Explainer
    assert "affects goal.model-good" in Explainer(spec).goal("model-good")


def test_affects_names_a_part_of_the_model(tmp_path):
    _, problems = write(tmp_path, MODEL.replace("    takes:", "    affects: goal.nope\n    takes:"))
    assert any("affects: 'nope' is not a goal" in p.message for p in problems if p.level == "error")


def test_a_controller_reading_the_error_acts_for_the_goal(tmp_path):
    spec, _ = write(tmp_path, MODEL)
    m = mdl.load(tmp_path)
    from ergostat import stuck
    assert stuck.actors(spec, m, "model-good", {}) == ["judge"]        # not "nothing acts for it"


ONOFF = MODEL.replace("    in: goal.model-good.error\n", "    goal: model-good\n")


def test_an_onoff_without_until_is_hinted_hysteresis(tmp_path):
    _, problems = write(tmp_path, ONOFF)
    got = codes(problems, "onoff-no-hysteresis")
    assert len(got) == 1 and got[0].level == "note" and 'until: "<= 4"' in got[0].message and got[0].about == "block.judge"
    _, problems = write(tmp_path, ONOFF.replace("    goal: model-good\n", "    goal: model-good\n    until: \"<= 3\"\n"))
    assert not codes(problems, "onoff-no-hysteresis")


GATES = MODEL.replace("    in: goal.model-good.error\n", "    in: block.both\n") + """
  new-waiting:
    type: compare
    in: goal.model-good.error
    above: 0
    out: block.both
  bad:
    type: onoff
    goal: model-good
    until: "<= 3"
    out: block.both
  both:
    type: expr
    in: {a: block.new-waiting, b: block.bad}
    expr: a * b
    out: block.judge
"""


def test_an_expr_combining_the_gates_it_reads_is_not_competing(tmp_path):
    _, problems = write(tmp_path, GATES)
    assert not [p for p in problems if p.level == "error"], [str(p) for p in problems if p.level == "error"]
    assert not codes(problems, "competing-commands")


def test_a_switched_block_is_not_saturating(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(ONOFF.replace("    takes: {materialization: flower, at: new, "
                                                                           "to: judged}\n", "    out: flow.judging\n")
                                                            + "stocks:\n  waiting: {unit: flowers}\nflows:\n  judging: {from: waiting, unit: flowers}\n"))
    p = Project(mdl.load(tmp_path))
    spec = p.model.spec
    now = time.time()
    for i in range(4):
        p.events.add("agent.ran", item="judge", data={"commanded": 1.0}, at=now - 60 + i)
    assert not [x for x in watch.find(p, spec, now=now) if x.code == "saturating"]


def test_the_materialization_view_has_every_named_field_and_a_missing_one_is_said(tmp_path):
    spec, problems = write(tmp_path, MODEL)
    assert not [p for p in problems if p.level == "error"]
    _, cols = _itemviews.kind_views(spec)["flower"]
    assert cols[0] == "species" and {"wrong", "score"} <= set(cols)
    _, problems = write(tmp_path, MODEL.replace("where wrong = 1", "where colour = 'red'"))
    bad = codes(problems, "sql-column")
    assert bad and "no column colour" in bad[0].message and "item_fields" in bad[0].message and "flower" in bad[0].message
