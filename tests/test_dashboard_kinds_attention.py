"""The attention group's kinds of panel (SPEC §4f): what asks for the owner, the process map's projections, and one
goal's runbook, parts and control loop (how to read a view is the diagram's legend option, and the loops a view draws
are tables of the model query since round 4: legend, feedback-loops and control-loops are deleted). Each checks in YAML, a bad parameter is
refused at its line, and the dashboard's one answer gives each what its own endpoint says."""

from __future__ import annotations

import time

import pytest

from tests.test_dashboards import MODEL, errors, project

PANELS = """\
  watch:
    title: What asks for me
    panels:
      - {panel: attention, show: [waiting, off], size: m}
      - {panel: goal-runbook, goal: short-queue}
      - {panel: goal-parts, goal: short-queue}
      - {panel: goal-control, goal: short-queue, size: full}
"""
TEXT = MODEL + PANELS


def test_each_kind_checks_and_keeps_its_parameters_as_written(tmp_path):
    from ergostat.spec import read
    from tests.test_dashboards import write
    spec, problems = read(write(tmp_path, TEXT) / "ergostat.yaml")
    assert not [p for p in problems if p.level == "error"], problems
    d = spec.dashboards["watch"]
    assert [(p.panel, p.params) for p in d.panels] == [
        ("attention", {"show": ["waiting", "off"]}),
        ("goal-runbook", {"goal": "short-queue"}), ("goal-parts", {"goal": "short-queue"}),
        ("goal-control", {"goal": "short-queue"})]


@pytest.mark.parametrize("old, new, code, about", [
    ("{panel: attention, show: [waiting, off], size: m}", "{panel: attention, views: [sideways]}", "bad-dashboard", ""),
    ("{panel: attention, show: [waiting, off], size: m}", "{panel: attention, show: [waiting, inbox]}", "bad-dashboard", ""),
    ("{panel: attention, show: [waiting, off], size: m}", "{panel: attention, show: 3}", "bad-dashboard", ""),
    ("{panel: attention, show: [waiting, off], size: m}", "{panel: attention, goal: short-queue}", "unknown-key", ""),
    ("{panel: goal-runbook, goal: short-queue}", "{panel: goal-runbook, goal: nope}", "unknown-ref", "goal.nope"),
    ("{panel: goal-parts, goal: short-queue}", "{panel: goal-parts}", "bad-dashboard", ""),
    ("{panel: goal-parts, goal: short-queue}", "{panel: goal-parts, goal: [short-queue]}", "bad-dashboard", ""),
    ("{panel: goal-control, goal: short-queue, size: full}", "{panel: goal-control, goal: nope}", "unknown-ref",
     "goal.nope"),
])
def test_a_bad_parameter_is_refused_at_its_line(tmp_path, old, new, code, about):
    text = TEXT.replace(old, new)
    assert text != TEXT
    got = errors(tmp_path, text)
    line = next(i for i, x in enumerate(text.splitlines(), 1) if new.strip() in x)
    assert [(p.code, p.about, p.where.line if p.where else None) for p in got] == [(code, about, line)], got


def test_the_dashboard_answers_each_kind_as_its_own_endpoint_does(tmp_path, monkeypatch):
    from ergostat.web import server
    from ergostat.web.server import api
    monkeypatch.setattr(server, "_estimates", lambda *a, **k: None)
    live = server.Live(project(tmp_path, TEXT))
    at = time.time() - 5
    got = api(live, "dashboard/watch", {"at": [str(at)]})
    assert [x["panel"]["panel"] for x in got["panels"]] == ["attention", "goal-runbook", "goal-parts", "goal-control"]
    assert all("answer" in x for x in got["panels"]), [x for x in got["panels"] if "answer" not in x]
    by = {x["panel"]["panel"]: x["answer"] for x in got["panels"]}
    q = {"since": [str(got["window"])], "at": [str(at)]}
    assert isinstance(by["attention"]["attention"], list) and "goals_off" in by["attention"]
    assert by["goal-runbook"]["stock"] == "queue" and by["goal-runbook"] == by["goal-parts"]
    assert [p["kind"] for p in by["goal-parts"]["parts"]] == ["sensor", "controller"]
    assert by["goal-control"] == api(live, "loop-control", {**q, "goal": ["short-queue"]})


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
