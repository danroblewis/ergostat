"""The model's numbers everywhere (SPEC §7b, *The model's numbers everywhere*; spec/modelvalues.py): ``param.NAME``,
``goal.NAME.setpoint`` / ``.band`` in a materialization's expressions (declared, bound at compile time, in the index's
key), ``${REF}`` in a block's ``run:``, an ``expr:`` and a ``takes: where:`` (live), and ``:param_NAME`` in SQL."""

from __future__ import annotations

import json
import textwrap

from ergostat import model as mdl
from ergostat.spec import itemindex
from ergostat.spec import items as its
from ergostat.spec import modelvalues as mv
from ergostat.spec.engine import Engine, read_sensor
from ergostat.store import Project

T0 = 1_700_000_000.0

MODEL = """\
name: mv
parameters:
  bad-share: 0.05
  lr: 0.1
  wait: 30m
materializations:
  epoch:
    query: type.startswith('epoch.')
    key: n
    fields:
      n: {type: integer}
      error: {type: number}
      scaled: {type: number}
      round: {type: integer}
      good: {type: boolean, from: "error != null and error <= goal.accurate.setpoint + goal.accurate.band"}
      state:
        values: [new, scored]
    events:
      scored:
        when: type == 'epoch.scored' and data.error < param['bad-share'] * 10
        n: data.n
        error: data.error
        scaled: data.error * param.lr
        round: data.round
        state: "'scored'"
stocks:
  queue:
    sensor: {materialization: epoch, state: scored}
auxiliaries:
  error-now: {}
goals:
  accurate:
    auxiliary: error-now
    hold: "<= 0.05"
    tolerance: 0.01
"""


def project(tmp_path, text: str = MODEL) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    m = mdl.load(tmp_path)
    assert m.spec is not None, [str(e) for e in m.errors]
    return Project(m)


def problems(tmp_path, text: str, level: str = "error") -> list[tuple[str, str]]:
    from ergostat.spec import read
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    _, got = read(tmp_path / "ergostat.yaml", extremes=False)
    return [(x.code, x.message) for x in got if x.level == level]


def test_a_materialization_reads_parameters_and_a_goals_setpoint_and_band(tmp_path):
    p = project(tmp_path)
    p.events.add("epoch.scored", data={"n": 1, "error": 0.055, "round": 2}, at=T0)
    p.events.add("epoch.scored", data={"n": 2, "error": 0.2, "round": 2}, at=T0 + 1)
    p.events.add("epoch.scored", data={"n": 3, "error": 0.7, "round": 2}, at=T0 + 2)   # when: 0.7 < 0.5 is false
    got = {i.id: i for i in its.project(p.events, p.model.spec, "epoch")}
    assert set(got) == {"1", "2"}
    assert got["1"].fields["good"] is True and got["2"].fields["good"] is False       # <= 0.05 + 0.01
    assert abs(got["1"].fields["scaled"] - 0.0055) < 1e-12
    spec = p.model.spec
    assert spec.model_reads == {"param.bad-share": 0.05, "param.lr": 0.1, "goal.accurate.setpoint": 0.05,
                                "goal.accurate.band": 0.01}


def test_a_changed_number_changes_the_index_key_so_the_record_folds_again(tmp_path):
    a = project(tmp_path).model.spec
    b = project(tmp_path, MODEL.replace("lr: 0.1", "lr: 0.2")).model.spec
    c = project(tmp_path, MODEL.replace("hold: \"<= 0.05\"", "hold: \"<= 0.04\"")).model.spec
    assert itemindex.kinds_key(a) != itemindex.kinds_key(b) != itemindex.kinds_key(c)
    d = project(tmp_path, MODEL.replace("wait: 30m", "wait: 40m")).model.spec   # read by nothing in a fold
    assert itemindex.kinds_key(a) == itemindex.kinds_key(d)


def test_a_fold_refuses_a_value_that_moves_and_a_name_that_is_none(tmp_path):
    live = problems(tmp_path, MODEL.replace("data.error * param.lr", "data.error * stock.queue"))
    assert any(c == "live-in-fold" and "stock.queue" in m for c, m in live), live
    none = problems(tmp_path, MODEL.replace("param.lr", "param.nope"))
    assert any(c == "unknown-ref" and "nope" in m for c, m in none), none
    computed = problems(tmp_path, MODEL.replace("goal.accurate.band", "goal.missing.band"))
    assert any("missing" in m for _, m in computed), computed


def test_a_parameter_read_only_by_a_materialization_is_used(tmp_path):
    from ergostat.spec import read
    (tmp_path / "ergostat.yaml").write_text(MODEL)
    _, got = read(tmp_path / "ergostat.yaml", extremes=False)
    said = [x.message for x in got if x.code == "parameter-unused"]
    assert len(said) == 1 and "parameter wait:" in said[0], said


BLOCKS = MODEL + """\
blocks:
  trainer:
    type: program
    run: "echo ${param.lr} ${goal.accurate.setpoint} ${aux.error-now}"
    takes: {materialization: epoch, at: scored, where: {round: "${aux.error-now}"}}
  scaled:
    type: expr
    in: {q: stock.queue}
    expr: q * ${param.lr}
    out: auxiliary.error-now
"""


def test_a_blocks_run_and_where_read_the_numbers_now(tmp_path):
    p = project(tmp_path, BLOCKS)
    spec = p.model.spec
    e = Engine(p, say=lambda s: None)
    try:
        b = spec.blocks["trainer"]
        e.signals["auxiliary.error-now"] = 2.0
        e.signals["goal.accurate"] = 0.04                  # a cascade set the setpoint
        cmd, stdin = e.program(b, {"block": "trainer"}, spec)
        assert cmd == "echo 0.1 0.04 2"
        assert json.loads(stdin)["values"] == {"param.lr": 0.1, "goal.accurate.setpoint": 0.04, "auxiliary.error-now": 2.0}
        assert mv.where_now(b.takes.where, e.model_values()) == {"round": 2}
        e.signals["auxiliary.error-now"] = 3.0
        assert mv.where_now(b.takes.where, e.model_values()) == {"round": 3}
        assert mv.where_now(b.takes.where, mv.declared(spec))["round"] is mv.UNKNOWN
    finally:
        e.close()


def test_an_expr_block_reads_a_parameter(tmp_path):
    from ergostat.spec import blocks as bl
    from ergostat.spec.ir import Ref
    p = project(tmp_path, BLOCKS)
    spec = p.model.spec
    x = bl.make(spec.blocks["scaled"], spec)
    assert x.compute(lambda r: 10.0 if r == Ref("stock", "queue") else None, T0) == 1.0


def test_unknown_places_are_errors(tmp_path):
    got = problems(tmp_path, BLOCKS.replace("${param.lr} ${goal", "${param.nope} ${goal"))
    assert any(c == "unknown-ref" and "nope" in m for c, m in got), got
    got = problems(tmp_path, BLOCKS.replace("${goal.accurate.setpoint}", "${goal.accurate}"))
    assert any(c == "unknown-ref" and "setpoint" in m for c, m in got), got
    got = problems(tmp_path, BLOCKS.replace("${param.lr} ${goal", "${ERGOSTAT_ITEM#ticket/} ${X:-1} ${param.lr} ${goal"))
    assert not [m for c, m in got if c == "unknown-ref"], got             # (the shell's own: never the model's)


SQL = MODEL.replace("auxiliaries:\n", """\
  good-share:
    sensor:
      query:
        source: sql
        sql: "select count(*) * :param_bad_share + coalesce(:aux_error_now, 0) + :goal_accurate_band * 0 as n from item_list where materialization = 'epoch'"
auxiliaries:
""")


def test_a_sql_sensor_binds_the_models_numbers(tmp_path):
    p = project(tmp_path, SQL)
    spec = p.model.spec
    s = next(x for x in spec.sensors() if x.query and x.query.get("source") == "sql")
    p.events.add("epoch.scored", data={"n": 1, "error": 0.01, "round": 1}, at=T0)
    p.events.add("epoch.scored", data={"n": 2, "error": 0.01, "round": 1}, at=T0)
    v, why = read_sensor(spec, s, p.events, values=mv.live(spec, {"auxiliary.error-now": 1.0}))
    assert why == "" and v is not None and abs(v - 1.1) < 1e-9, (v, why)
    v, why = read_sensor(spec, s, p.events)                 # the declared numbers only: the auxiliary null
    assert abs(v - 0.1) < 1e-9, (v, why)
    bad = problems(tmp_path, SQL.replace(":param_bad_share", ":param_nope"))
    assert any(c == "unknown-ref" and "param_nope" in m for c, m in bad), bad


def test_substitute_and_canonical():
    assert mv.canonical("aux.x") == "auxiliary.x" and mv.canonical("parameter.k") == "param.k"
    assert mv.canonical("goal.g.tolerance") == "goal.g.band"
    out, missing = mv.substitute("a ${param.k} ${stock.s} ${nope}", {"param.k": 2.0})
    assert out == "a 2 ${stock.s} ${nope}" and missing == ["stock.s"]     # (${nope}: no stock of that name, the shell's)
    shell = 'n=${ERGOSTAT_ITEM#ticket/}; m=${X:-1}; h=${HOME}; q=${a%%.*} ${param.k}'   # the shell's own, untouched
    out, missing = mv.substitute(shell, {"param.k": 2.0})
    assert out == shell.replace("${param.k}", "2") and missing == []
    out, missing = mv.substitute("${sigma} ${tau}", {"stock.sigma": 0.5}, bare={"sigma", "tau"})   # a setting
    assert out == "0.5 ${tau}" and missing == ["tau"]
    assert mv.sql_name("goal.my-goal.setpoint") == "goal_my_goal_setpoint" and mv.sql_name("auxiliary.a-b") == "aux_a_b"
