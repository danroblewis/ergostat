"""C9 Dynamics' drawing options as a diagram panel declares them (spec/dashboards.py DRAW["diagram"]; the Design Bible C9):
each checked at load with what it must be said, a query beside the model query read by id, and every option declared
for the panel editor (GET /api/panel-kinds). The drawing itself: tests/test_react_dynamics_options.py."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.spec import dashboards as sd
from ergostat.web import dashboard_api

ROOT = Path(__file__).resolve().parent


def loaded(tmp_path, panel: str):
    d = tmp_path / "m"
    if not d.exists():
        shutil.copytree(ROOT / "fixtures" / "model-query", d)
        (d / "base").write_text((d / "ergostat.yaml").read_text())
    (d / "ergostat.yaml").write_text((d / "base").read_text() + f"\ndashboards:\n  pics:\n    panels:\n      - {panel}\n")
    return mdl.load(d)


@pytest.mark.parametrize("draw", [
    "{loops: [pending-short], pending: true}",
    "{loops: all, levels-only: true}",
    "{layout: snake, per-row: 4}",
    "{subscript: {flow: task-arrivals, by: source}}",
])
def test_each_option_loads(tmp_path, draw):
    loaded(tmp_path, f'{{panel: diagram, query: {{model: "chirp | as dynamics"}}, draw: {draw}}}')


@pytest.mark.parametrize("draw, says", [
    ("{layout: spiral}", "draw.layout: one of row, system, chain, snake"),
    ("{per-row: 1}", "draw.per-row: a whole number from 2 to 12"),
    ("{pending: yes please}", "draw.pending: true or false"),
    ("{subscript: {flow: task-arrivals}}", "draw.subscript: {flow: NAME, by: FIELD}"),
    ("{spark: level}", "'spark' is not an option of a diagram"),
])
def test_a_wrong_option_is_said(tmp_path, draw, says):
    with pytest.raises(mdl.ModelError) as e:
        loaded(tmp_path, f'{{panel: diagram, query: {{model: "chirp | as dynamics"}}, draw: {draw}}}')
    assert says in str(e.value)


def test_a_subscript_s_query_is_beside_the_model_query_by_its_id(tmp_path):
    loaded(tmp_path, '{panel: diagram, query: [{model: "chirp | as dynamics"}, '
                     '{id: subscript, sql: "select 1 as source, 2 as rate"}], draw: {subscript: {flow: task-arrivals, by: source}}}')
    with pytest.raises(mdl.ModelError) as e:
        loaded(tmp_path, '{panel: diagram, query: [{sql: "select 1"}]}')
    assert "one model query" in str(e.value)
    with pytest.raises(mdl.ModelError) as e:
        loaded(tmp_path, '{panel: diagram, query: [{model: "chirp"}, {sql: "select 1"}]}')
    assert "each query beside the model query has an id" in str(e.value)


def test_the_editor_is_told_every_drawing_option():
    got = dashboard_api.kinds()["diagram"]
    assert {"loops", "subscript", "pending", "levels-only", "layout", "per-row"} <= set(got["draw"]) == set(sd.DRAW["diagram"])
    assert "snake" in got["draw"]["layout"]["about"] and sd.DIAGRAM_DRAW["layout"][-2:] == ("chain", "snake")
    assert "draw" in got["params"] and all(o["about"] for o in got["draw"].values())
