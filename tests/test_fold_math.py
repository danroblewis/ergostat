"""Math, deterministic random numbers, and the newer folds (SPEC §5a, *Expressions*): ln/exp/sqrt..., min/max of
several values, random()/gauss()/uniform() seeded by the event, argmax/argmin, top/bottom, ewma, a windowed or reset
mean, ``item`` (the item's other fields) in an event's values, and add element by element."""

from __future__ import annotations

import math
import textwrap

import pytest

from ergostat import model as mdl
from ergostat.spec import handlers as h
from ergostat.spec import items as its
from ergostat.store import Project

T0 = 1_700_000_000.0


def _project(tmp_path, body: str, files: dict | None = None):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(body))
    for n, t in (files or {}).items():
        (tmp_path / n).write_text(textwrap.dedent(t))
    m = mdl.load(tmp_path)
    assert m.spec is not None, [str(e) for e in m.errors]
    return Project(m)


def _items(p) -> dict:
    return {i.id: i for i in its.project(p.events, p.model.spec, None)}


def _ev(text, **env):
    return h.evaluate_strict(h.compile_value(text), env)


def test_math_helpers():
    assert _ev("ln(data.x)", data={"x": math.e}) == pytest.approx(1.0)
    assert _ev("exp(0)") == 1.0 and _ev("sqrt(16)") == 4.0 and _ev("abs(-3)") == 3
    assert _ev("log(8, 2)") == pytest.approx(3.0) and _ev("log(100)") == pytest.approx(math.log(100))
    assert _ev("round(2.567, 2)") == 2.57 and _ev("floor(2.5)") == 2 and _ev("ceil(2.1)") == 3
    assert _ev("ln(0)") is None and _ev("sqrt(-1)") is None and _ev("ln(data.x)", data={}) is None
    assert _ev("exp(100000)") is None                       # overflow: null, never an error
    assert _ev("min(3, 1, 2)") == 1 and _ev("max(data.a, data.b)", data={"a": 1, "b": 5}) == 5
    assert _ev("max(data.a, 2)", data={}) == 2              # a null is skipped
    assert _ev("0.5 * ln((1 - 0.2) / 0.2)") == pytest.approx(0.5 * math.log(4))


@pytest.mark.parametrize("text, says", [
    ("ln(1, 2)", "takes one value"),
    ("round(1, 2, 3)", "one or two values"),
    ("gauss(1)", "gauss(mu, sigma)"),
    ("random(1, 2, 3)", "random()"),
])
def test_math_misuse_is_said(text, says):
    with pytest.raises(h.BadExpr, match=says.replace("(", r"\(").replace(")", r"\)")):
        h.compile_value(text)


BODY = """
materializations:
  run:
    query: type.startswith('run.')
    fields:
      noise: {type: number}
      jitter: {type: number}
      pick: {type: number}
      best: {type: map}
      worst: {type: map}
      podium: {type: list}
      smooth: {type: number}
      avg: {type: number}
      last3: {type: number}
      w: {type: list of number}
      wv: {type: list of number, fold: add}
      p: {type: list}
      step: {type: number}
      gain: {type: number}
      draw: {type: number, from: "uniform(0, 1) if step else null"}
      alpha: {type: number, from: "0.5 * ln((1 - err) / err) if err else null"}
      err: {type: number}
    events:
      scored:
        when: type == 'run.scored'
        noise: gauss(0, 1)
        jitter: random()
        pick: random('other')
        best: argmax(data.score, pick(data, 'id', 'lr'))
        worst: argmin(data.score)
        podium: top(data.score, data.id, 2)
        smooth: ewma(data.score, 0.5)
        avg: mean(data.score)
        last3: mean(data.score, 3)
        w: add(data.grad)
        wv: data.grad
        p: add(data.m)
        step: item.gain * data.score if item.gain else null
        err: first(data.err)
      tuned:
        when: type == 'run.tuned'
        gain: data.gain
      reset:
        when: type == 'run.reset'
        avg: unset()
"""


def test_the_newer_folds(tmp_path):
    p = _project(tmp_path, BODY)
    e = p.events.add
    e("run.scored", item="r/1", data={"id": "a", "lr": 0.1, "score": 0.5, "grad": [1, 2], "m": [[1, 0], [0, 1]]}, at=T0)
    e("run.tuned", item="r/1", data={"gain": 2.0}, at=T0 + 1)
    e("run.scored", item="r/1", data={"id": "b", "lr": 0.2, "score": 0.9, "grad": [1, 1], "m": [[1, 1], [1, 1]],
                                      "err": 0.2}, at=T0 + 2)
    e("run.scored", item="r/1", data={"id": "c", "lr": 0.3, "score": 0.7, "grad": [0, 1], "m": [[0, 0], [0, 0]]}, at=T0 + 3)
    e("run.scored", item="r/1", data={"id": "d", "lr": 0.4, "score": 0.1, "grad": [0, 0], "m": [[0, 0], [0, 0]]}, at=T0 + 4)
    f = _items(p)["r/1"].fields
    assert f["best"] == {"value": 0.9, "of": {"id": "b", "lr": 0.2}}
    assert f["worst"]["value"] == 0.1 and isinstance(f["worst"]["of"], str)        # the event's id, when not said
    assert f["podium"] == [{"value": 0.9, "of": "b"}, {"value": 0.7, "of": "c"}]
    assert f["smooth"] == pytest.approx(0.4)
    assert f["avg"] == pytest.approx((0.5 + 0.9 + 0.7 + 0.1) / 4)
    assert f["last3"] == pytest.approx((0.9 + 0.7 + 0.1) / 3)
    assert f["w"] == [2, 4] and f["wv"] == [2, 4] and f["p"] == [[2, 1], [1, 2]]
    assert f["step"] == pytest.approx(0.2)                  # item.gain, as the item was before the event
    assert f["alpha"] == pytest.approx(0.5 * math.log(4))
    assert 0 <= f["jitter"] < 1 and f["jitter"] != f["pick"] and 0 <= f["draw"] <= 1
    again = _items(_project(tmp_path, BODY))["r/1"].fields   # folded again from the record: the same numbers
    assert (again["noise"], again["jitter"], again["draw"]) == (f["noise"], f["jitter"], f["draw"])
    e("run.reset", item="r/1", data={}, at=T0 + 5)
    e("run.scored", item="r/1", data={"id": "e", "score": 0.3, "grad": [0, 0], "m": [[0, 0], [0, 0]]}, at=T0 + 6)
    f = _items(p)["r/1"].fields
    assert f["avg"] == pytest.approx(0.3)                   # a kind that unsets it starts the mean over
    assert f["last3"] == pytest.approx((0.7 + 0.1 + 0.3) / 3)


def test_an_element_wise_add_of_another_shape_is_refused(tmp_path):
    p = _project(tmp_path, BODY)
    p.events.add("run.scored", item="r/1", data={"score": 1, "grad": [1, 2], "m": [1]}, at=T0)
    p.events.add("run.scored", item="r/1", data={"score": 1, "grad": [1, 2, 3], "m": [1]}, at=T0 + 1)
    it = _items(p)["r/1"]
    assert it.fields["w"] == [1, 2] and "same length" in it.refused[0]["why"]


def test_a_models_own_function_named_as_a_newer_built_in_wins(tmp_path):
    p = _project(tmp_path, """
        functions: [folds.py]
        materializations:
          t:
            fields:
              a: {}
            events:
              t-x:
                when: type == 't.x'
                a: top(data.x)
        """, {"folds.py": "def top(current, x):\n    return (current or 0) + 100 * x\n"})
    p.events.add("t.x", item="t/1", data={"x": 1}, at=T0)
    assert _items(p)["t/1"].fields["a"] == 100
