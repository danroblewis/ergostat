"""The kinds of panel deleted for the Design Bible's components (docs/roadmap/panels-consolidation.md, the inventory):
a dashboard that still names one is a model error at its line that says the panel to write instead, with the panel's
own materialization, item or goal in it; and that panel, written as said, checks and is drawn by a component the model
knows. No shim: the old name is read as nothing else."""

import re

import pytest
import yaml

from ergostat.spec import dashboards as d
from tests.test_dashboards import MODEL, errors

HEAD = MODEL.split("dashboards:")[0] + "blocks:\n  closer:\n    type: program\n    run: echo 1\n    every: 1h\n" \
    + "dashboards:\n  ops:\n    panels:\n"
WORDS = {"materialization": "ticket", "item": "ticket/1", "goal": "short-queue", "agent": "closer"}


def test_no_deleted_kind_is_a_kind_or_offered_to_the_editor():
    from ergostat.web import dashboard_api
    assert d.DELETED and not set(d.DELETED) & set(d.KINDS)
    assert not set(d.DELETED) & set(dashboard_api.kinds()) and not set(d.DELETED) & set(dashboard_api.PATHS)


@pytest.mark.parametrize("kind", sorted(d.DELETED))
def test_a_deleted_kind_is_an_error_that_says_the_panel_to_write(tmp_path, kind):
    word = d.DELETED[kind][0]                     # (none: a kind about no one part, its panel as it is)
    got = errors(tmp_path, HEAD + f"      - {{panel: {kind}{f', {word}: {WORDS[word]}' if word else ''}}}\n")
    assert [p.code for p in got] == ["bad-dashboard"], got
    said = str(got[0])
    assert f"'{kind}' is not a kind of panel any more: write {{panel: " in said and (not word or WORDS[word] in said), said
    assert got[0].where and got[0].where.line == len(HEAD.splitlines()) + 1


@pytest.mark.parametrize("kind", sorted(d.DELETED))
def test_the_panel_it_says_checks_as_written(tmp_path, kind):
    word = d.DELETED[kind][0]
    said = d.instead(kind, {word: WORDS[word]} if word else {})
    panel = re.sub(r"\s*\([^()]*\)$", "", said).replace("STATE", "doing")       # (its words after it, a placeholder)
    assert yaml.safe_load(panel)["panel"] in d.KINDS
    assert errors(tmp_path, HEAD + f"      - {panel}\n") == []


def test_the_page_word_is_said_as_the_page_writes_it():
    assert d.instead("materialization-states-over-time", {}).endswith(
        'query: {model: "all | materialization $materialization | states | where not finished | show items | as series", '
        'materialization: $materialization}, draw: {style: stacked}}')
    assert "{preset: materialization-stays, materialization: task}" in d.instead("materialization-stays", {"materialization": "task"})


def test_a_document_of_its_own_words_asks_no_query_and_one_with_both_is_an_error(tmp_path):
    """C8's draw: {text} (round 6: what a note was): its words, no query; a text beside a query is refused."""
    assert errors(tmp_path, HEAD + '      - {panel: document, draw: {text: "Read **me**", format: markdown}}\n') == []
    got = errors(tmp_path, HEAD + '      - {panel: document, query: {model: "all | as table"}, draw: {text: x}}\n')
    assert [p.code for p in got] == ["bad-dashboard"] and "with no query" in str(got[0])
    got = errors(tmp_path, HEAD + "      - {panel: document, draw: {text: [x]}}\n")
    assert [p.code for p in got] == ["bad-dashboard"]


def test_a_time_chart_asks_its_own_points_and_names_its_band(tmp_path):
    """C3's draw: {steps} (the steps its queries ask the window in, 2 to 1000: a dot an item of a cycle time) and a
    band's label (said before its value: a median), round 6."""
    ok = ('      - {panel: time-chart, query: {sql: "select 1.0 as time, 2.0 as took", unit: s}, '
          'draw: {style: points, steps: 1000, band: {value: 3, label: median}}}\n')
    assert errors(tmp_path, HEAD + ok) == []
    got = errors(tmp_path, HEAD + ok.replace("steps: 1000", "steps: 5000"))
    assert [p.code for p in got] == ["bad-dashboard"] and "from 2 to 1000" in str(got[0])
