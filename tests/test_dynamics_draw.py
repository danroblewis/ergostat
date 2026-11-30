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
    "{spark: level, per: min}",
])
def test_each_option_loads(tmp_path, draw):
    loaded(tmp_path, f'{{panel: diagram, query: {{model: "chirp | as dynamics"}}, draw: {draw}}}')


@pytest.mark.parametrize("draw, says", [
    ("{layout: spiral}", "draw.layout: one of row, system, chain, snake"),
    ("{per-row: 1}", "draw.per-row: a whole number from 2 to 12"),
    ("{pending: yes please}", "draw.pending: true or false"),
    ("{subscript: {flow: task-arrivals}}", "draw.subscript: {flow: NAME, by: source}"),
    ("{spark: bars}", "draw.spark: one of level"),
    ("{sparkle: level}", "'sparkle' is not an option of a diagram"),
])
def test_a_wrong_option_is_said(tmp_path, draw, says):
    with pytest.raises(mdl.ModelError) as e:
        loaded(tmp_path, f'{{panel: diagram, query: {{model: "chirp | as dynamics"}}, draw: {draw}}}')
    assert says in str(e.value)


def test_a_subscript_is_read_by_the_model_query_never_by_a_query_beside_it(tmp_path):
    loaded(tmp_path, '{panel: diagram, query: {model: "chirp | as dynamics"}, draw: {subscript: {flow: task-arrivals, by: source}}}')
    with pytest.raises(mdl.ModelError) as e:              # (a list of queries: the model query answers its readings)
        loaded(tmp_path, '{panel: diagram, query: [{model: "chirp | as dynamics"}, {id: subscript, sql: "select 1"}]}')
    assert "query: {model: TEXT}, the model query" in str(e.value)
    with pytest.raises(mdl.ModelError) as e:
        loaded(tmp_path, '{panel: diagram, query: {model: "chirp | as dynamics"}, draw: {subscript: {flow: task-arrivals, by: colour}}}')
    assert "draw.subscript: {flow: NAME, by: source}" in str(e.value)


def test_a_flow_s_rate_by_source_is_in_the_answer_from_the_index_s_moves(tmp_path):
    """Two collectors' events bring tasks in: the flow that counts the arrivals carries its rate by each source (the
    item index's moves, each by its event's source), the most first; a flow counted otherwise carries none."""
    import time

    from ergostat.modelquery.answer import answer
    from ergostat.store import Project
    from ergostat.web.server import Live
    p = Project(loaded(tmp_path, '{panel: diagram, query: {model: "chirp | as dynamics"}}'))
    now = time.time()
    for n, src in enumerate(("ec2-feed", "ec2-feed", "ebs-feed", "ec2-feed")):
        p.events.add("task.arrived", item=f"task/{n}", source=src, data={}, at=now - 600 + n)
    p.events.add("task.started", item="task/0", source="starter", data={}, at=now - 300)
    got = answer(Live(p), p, "chirp | as dynamics", {"system": "chirp"}, now - 3600, now, 60, time.monotonic() + 10)
    nodes = {n["id"]: n for n in got["nodes"]}
    assert nodes["flow:task-arrivals"]["by"] == {"source": [{"value": "ec2-feed", "rate": 3.0},
                                                            {"value": "ebs-feed", "rate": 1.0}]}
    assert nodes["flow:task-starts"]["by"] == {"source": [{"value": "starter", "rate": 1.0}]}
    assert {"part": "flow.task-arrivals", "reading": "rate by source"} in got["computed"]


def test_the_editor_is_told_every_drawing_option():
    got = dashboard_api.kinds()["diagram"]
    assert {"loops", "subscript", "pending", "levels-only", "layout", "per-row"} <= set(got["draw"]) == set(sd.DRAW["diagram"])
    assert "snake" in got["draw"]["layout"]["about"] and sd.DIAGRAM_DRAW["layout"][-2:] == ("chain", "snake")
    assert "draw" in got["params"] and all(o["about"] for o in got["draw"].values())


def test_the_editor_is_told_how_to_draw_each_option_as_a_field():
    """GET /api/panel-kinds' draw options as the editor's "How it is drawn" form draws them (the Bible 5.4 step 4):
    a diagram's each in the views it is drawn in, a layout's words by view, a choice's words, a column's marked."""
    got = dashboard_api.kinds()
    diagram = got["diagram"]["draw"]
    assert all(o["views"] for o in diagram.values())
    assert diagram["layout"]["by_view"] == {"blocks": ["row", "system"], "dynamics": ["chain", "snake"]}
    assert diagram["levels-only"]["views"] == ["dynamics"] and diagram["counts"]["views"] == ["process"]
    assert diagram["times"]["words"] == ["none", "median", "p90"] and not diagram["times"]["many"]
    assert got["stat"]["draw"]["value"]["column"] and got["bars"]["draw"]["range"]["column"]
    assert got["transcript"]["draw"]["margin"]["many"] and "follow" in got["transcript"]["draw"]["controls"]["words"]
    for k, o in got.items():                       # every column option and every word list names a declared option
        assert set(o.get("draw", {})) == set(sd.DRAW.get(k, {}))
    assert all(set(ks) <= set(sd.DRAW[k]) for k, ks in [*sd.DRAW_WORDS.items(), *sd.DRAW_OFFERS.items(), *sd.DRAW_COLUMNS.items()])
