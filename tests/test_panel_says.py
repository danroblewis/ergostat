"""Words filled from a panel's answer (the Design Bible 4.3: `says:`, an option of the panel frame; a stat's `of`; a
table column's `text`): a template of the answer's columns in the page's formats, never code, checked as the model is
read and declared for the panel editor (GET /api/panel-kinds)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ergostat.spec import read
from ergostat.spec.dashboards import DRAW, OPTIONS, PANEL_KEYS, template_problem, templates_problem

ROOT = Path(__file__).resolve().parent


@pytest.mark.parametrize("t", ["Not stuck: moving at {state}, round {round}", "{at|clock}: {#rows} steps",
                               "{sum(cost)|number} spent, the most {max(items now)}", "no values at all",
                               "{median stay|duration} {first|ago} {share|share} {n|number} {t|time} {x|text}"])
def test_a_template_of_columns_and_the_pages_formats_is_one(t):
    assert template_problem(t) is None


@pytest.mark.parametrize("t, why", [("{x|bogus}", "'bogus' is not a format"), ("{sum(x}", "is not {COLUMN}"),
                                    ("{a.b}", "is not {COLUMN}"), ("{len(x)}", "is not {COLUMN}"), ("", "text"),
                                    (3, "text")])
def test_anything_else_is_said_at_its_line(t, why):
    assert why in template_problem(t)


def test_a_list_is_each_of_its_templates():
    assert templates_problem(["{a}", "{b|duration}"]) is None
    assert "a template, or a list of them" in templates_problem(["{a}", "{b|nope}"])


def test_says_is_an_option_of_every_panel_and_declared_for_the_editor():
    assert "says" in PANEL_KEYS and OPTIONS["says"][0] == "data" and "{#rows}" in OPTIONS["says"][1]
    assert "of" in DRAW["stat"] and "text" in DRAW["table"]["columns"][1]


def model(tmp_path: Path, panels: str) -> Path:
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    f = d / "ergostat.yaml"
    f.write_text(f.read_text() + "\ndashboards:\n  said:\n    title: Said\n    panels:\n" + panels)
    return f


def errors(f: Path) -> list[str]:
    return [x.message for x in read(f)[1] if x.level == "error"]


GOOD = """\
      - panel: table
        title: Tasks
        query: {sql: "select id, state, events from item_list where materialization = 'task'"}
        says: ["{#rows} tasks, {sum(events)|number} events; the first {id} is {state}", "no tasks"]
        draw: {columns: [{name: id}, {name: state, text: "{state} ({events} events)"}]}
      - panel: stat
        title: Counts
        query: {sql: "select 'tasks' as label, count(*) as value, min(entered) as since from item_list where materialization = 'task'"}
        draw: {value: value, label: label, of: "the first since {since|clock}"}
      - panel: diagram
        title: Its map
        query: {model: "all | materialization task | as process"}
        says: {query: {model: "all | materialization task | states | as table"}, text: "{sum(items now)|number} tasks now", row: last}
      - panel: time-chart
        title: Levels
        query: {model: "chirp | where kind = stock | as series"}
        says: "{name} now {value|number}"
"""


def test_says_of_and_text_are_read_as_written(tmp_path):
    f = model(tmp_path, GOOD)
    assert errors(f) == []
    spec = read(f)[0]
    ps = spec.dashboards["said"].panels
    assert ps[0].params["says"][0].startswith("{#rows} tasks") and ps[2].params["says"]["row"] == "last"
    assert ps[1].params["draw"]["of"] == "the first since {since|clock}"


@pytest.mark.parametrize("panel, why", [
    ('      - {panel: table, query: {sql: "select 1 as a"}, says: "{a|weekday}"}\n', "says: {a|weekday}: 'weekday' is not a format"),
    ('      - {panel: table, query: {sql: "select 1 as a"}, says: {text: "{a}", when: a}}\n', "says: a template, a list of them, or {text, query, from, row}"),
    ('      - {panel: table, query: {sql: "select 1 as a"}, says: {text: "{a}", row: middle}}\n', "says.row: first or last"),
    ('      - {panel: diagram, query: {model: "all | as process"}, says: {text: "{a}", query: {model: "all | nonsense"}}}\n', "says"),
    ('      - {panel: stat, query: {sql: "select 1 as a"}, draw: {of: "{a|soon}"}}\n', "draw.of: {a|soon}"),
    ('      - {panel: table, query: {sql: "select 1 as a"}, draw: {columns: [{name: a, text: "{a"}]}}\n', None),
])
def test_a_wrong_one_is_an_error_at_its_line(tmp_path, panel, why):
    got = errors(model(tmp_path, panel))
    if why is None:                       # (an unclosed brace is words, said as written)
        assert got == []
    else:
        assert got and why in got[0], got
