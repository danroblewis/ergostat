"""The Diagrams page's lists (SPEC §4f): since round 4, what asks for the owner and the loops a view draws are tables of
the model query, and how to read a view is the diagram's legend option; since round 7, the process map's materializations
too (the map's own readings, drawn, read since and capped: the diagram-materializations kind deleted). Each checks in YAML,
a bad parameter is refused at its line, and the dashboard's one answer gives each its query's."""

from __future__ import annotations

import time

import pytest

from tests.test_dashboards import MODEL, errors, project  # noqa: F401

MATERIALIZATIONS = ("all | where kind = materialization and drawn | show name, objects, drawn, read since, capped "
               "| as table")
DIAGRAMS = """\
  diagrams:
    title: Diagrams
    panels:
      - {panel: diagram, query: {model: "$system | as dynamics"}, system: $system, controls: true, size: full,
         draw: {legend: true}}
      - {panel: table, title: Feedback loops, views: [dynamics], size: m, fit: true,
         query: {model: "$system | loops | show loop, name, polarity, closes, drawn | as table"}}
      - {panel: table, title: Control loops, views: [blocks], size: m, fit: true,
         query: {model: "$system | where kind = goal | show name, state, keeps, r, value | as table"}}
      - {panel: table, title: Materializations, views: [process], size: m, fit: true, query: {model: "MATERIALIZATIONS"}}
""".replace("MATERIALIZATIONS", MATERIALIZATIONS)


def test_the_diagrams_page_s_panels_check_and_answer_as_its_lists_do(tmp_path, monkeypatch):
    """The Diagrams page's own dashboard (web/ui/src/lib/designs/current.json's diagrams), saved in the model: the
    diagram with its controls and its legend (of the address's view), and each view's list drawn for its `views:`
    (any panel's): the feedback loops, the control loops and the process map's materializations, tables of the model
    query."""
    from ergostat.spec import read
    from ergostat.web import server
    from ergostat.web.server import api
    from tests.test_dashboards import write
    for x in ("a", "b"):
        (tmp_path / x).mkdir()
    spec, problems = read(write(tmp_path / "a", MODEL + DIAGRAMS) / "ergostat.yaml")
    assert not [p for p in problems if p.level == "error"], problems
    d = spec.dashboards["diagrams"]
    assert [(p.panel, p.params) for p in d.panels] == [
        ("diagram", {"query": {"model": "$system | as dynamics"}, "system": "$system", "controls": True,
                     "draw": {"legend": True}}),
        ("table", {"fit": True, "views": ["dynamics"],
                   "query": {"model": "$system | loops | show loop, name, polarity, closes, drawn | as table"}}),
        ("table", {"fit": True, "views": ["blocks"],
                   "query": {"model": "$system | where kind = goal | show name, state, keeps, r, value | as table"}}),
        ("table", {"fit": True, "views": ["process"], "query": {"model": MATERIALIZATIONS}})]
    monkeypatch.setattr(server, "_estimates", lambda *a, **k: None)
    live = server.Live(project(tmp_path / "b", MODEL + DIAGRAMS))
    got = api(live, "dashboard/diagrams", {"at": [str(time.time() - 5)]})
    [res] = next(x["answer"] for x in got["panels"] if x["panel"].get("title") == "Materializations")["results"]
    assert "rows" in res, res
    rows = [dict(zip([c["name"] for c in res["columns"]], r)) for r in res["rows"]]
    # (the top level's process map draws its own materializations: the built-in session, which no part here uses, is
    #  ergostat's, in no system's view; hierarchical views phase 2)
    assert [(r["name"], r["drawn"]) for r in rows] == [("ticket", "states")] and rows[0]["read since"], rows


def test_a_dashboard_naming_the_deleted_diagram_materializations_kind_says_the_table_to_write(tmp_path):
    text = MODEL + DIAGRAMS.replace("      - {panel: table, title: Materializations",
                                    "      - {panel: diagram-materializations, views: process}\n"
                                    "      - {panel: table, title: Materializations")
    got = errors(tmp_path, text)
    assert [p.code for p in got] == ["bad-dashboard"] and "and drawn | show name" in str(got[0]), got


@pytest.mark.parametrize("draw, said", [("{legend: yes please}", "draw.legend: true or false")])
def test_a_diagrams_legend_is_a_flag(tmp_path, draw, said):
    text = MODEL + DIAGRAMS.replace("draw: {legend: true}", f"draw: {draw}")
    got = errors(tmp_path, text)
    assert [p.code for p in got] == ["bad-dashboard"] and said in str(got[0]), got
