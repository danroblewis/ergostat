"""What the Query page's canvas saves (docs/stories/12-building-a-dashboard-on-the-query-page.md): a dashboard built
there is written by the dashboard's own Save (POST /api/dashboards/save, numbers/display.py save), its panels in the
new form (docs/proposals/model-algebra.md 13.1, D16: ``name:``, the kind left out where the model query's ``as`` says
it, kept for SQL and PromQL), and a panel dropped on a page with an address written from its ``$slice`` (12.8). The
page's own conversion is EditableDashboard.tsx ``namedOf``; these are the bodies it sends, as the browser test
(tests/test_react_query_canvas.py) sees them sent."""

from __future__ import annotations

import time

import yaml

from ergostat import model as mdl
from ergostat.numbers import display
from ergostat.store import Project
from tests.test_dashboards import project


def snap() -> dict:
    return {"at": time.time(), "window": 3600.0}


def saved(tmp_path, name: str) -> list:
    return yaml.safe_load((tmp_path / "ergostat.yaml").read_text())["dashboards"][name]["panels"]


def test_a_dashboard_built_on_the_query_page_is_written_in_the_new_form_and_passes_check(tmp_path):
    p = project(tmp_path)
    body = {"name": "built", "new": True, "nav": True, "title": "built", "panels": [
        {"name": "Its goals", "query": {"model": "all | where kind = goal | show name, state | as table"}, "size": "m"},
        {"name": "Its loop", "query": {"model": "all | where kind = goal | as control"}, "size": "l"},
        {"name": "Events by source", "kind": "table", "size": "s",
         "query": {"sql": "select source, count(*) as n from events group by source"}},
        {"name": "How many", "kind": "stat", "query": {"model": "all | where kind = goal | as table"}, "size": "s",
         "says": ["{#rows} goals"]}]}
    x = display.save(p, body, snap(), by="owner")
    assert x["status"] == "accepted"
    got = saved(tmp_path, "built")
    assert [(d["name"], d.get("kind")) for d in got] == [("Its goals", None), ("Its loop", None),
                                                          ("Events by source", "table"), ("How many", "stat")]
    assert not any("panel" in d or "title" in d for d in got)
    d = Project(mdl.load(tmp_path)).model.spec.dashboards["built"]
    assert [(x.panel, x.title, x.size) for x in d.panels] == [("table", "Its goals", "m"), ("diagram", "Its loop", "l"),
                                                              ("table", "Events by source", "s"), ("stat", "How many", "s")]


def test_a_panel_dropped_on_a_page_with_an_address_is_written_from_its_slice(tmp_path):
    p = project(tmp_path)
    body = {"name": "goals", "title": "Goals", "panels": [
        {"name": "The goals", "query": {"model": "$system | goals | as table"}, "size": "full"},
        {"name": "Each goal's loop", "query": {"model": "$slice | as control"}, "size": "l"}]}
    assert display.save(p, body, snap(), by="owner")["status"] == "accepted"
    got = saved(tmp_path, "goals")
    assert got[1] == {"name": "Each goal's loop", "query": {"model": "$slice | as control"}, "size": "l"}
    d = Project(mdl.load(tmp_path)).model.spec.dashboards["goals"]
    assert [x.panel for x in d.panels] == ["table", "diagram"]
