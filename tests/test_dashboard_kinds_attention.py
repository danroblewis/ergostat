"""The attention group's kinds of panel (SPEC §4f): the process map's projections
(since round 4, what asks for the owner and the loops a view draws are tables of the model query, and how
to read a view is the diagram's legend option). Each checks in YAML, a bad parameter is
refused at its line, and the dashboard's one answer gives each what its own endpoint says."""

from __future__ import annotations

import time

import pytest

from tests.test_dashboards import MODEL, errors, project  # noqa: F401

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
      - {panel: diagram-projections, views: process, system: $system, size: m, fit: true}
"""


def test_the_diagrams_page_s_panels_check_and_answer_as_its_lists_do(tmp_path, monkeypatch):
    """The Diagrams page's own dashboard (web/ui/src/lib/designs/current.json's diagrams), saved in the model: the diagram with
    its controls and its legend (of the address's view), and each view's list drawn for its `views:` (any panel's):
    the feedback loops and the control loops tables of the model query; the process map's projections answered by the
    process graph."""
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
        ("diagram-projections", {"fit": True, "views": "process", "system": "$system"})]
    monkeypatch.setattr(server, "_estimates", lambda *a, **k: None)
    live = server.Live(project(tmp_path / "b", MODEL + DIAGRAMS))
    got = api(live, "dashboard/diagrams", {"at": [str(time.time() - 5)]})
    by = {x["panel"]["panel"]: x["answer"] for x in got["panels"]}
    assert by["diagram-projections"]["kind"] == "process" and "projections" in by["diagram-projections"]


@pytest.mark.parametrize("draw, said", [("{legend: yes please}", "draw.legend: true or false")])
def test_a_diagrams_legend_is_a_flag(tmp_path, draw, said):
    text = MODEL + DIAGRAMS.replace("draw: {legend: true}", f"draw: {draw}")
    got = errors(tmp_path, text)
    assert [p.code for p in got] == ["bad-dashboard"] and said in str(got[0]), got
