"""A dashboard's rows (the owner, 2026-11-29: "Grafana has rows, collections of panels, notably because rows can have
their own repeat properties"): ``panels: - row: TITLE`` a titled group of panels that folds by its title, drawn once,
or once per row of a query (``repeat: {by: QUERY}``) or value of a variable (``repeat: $VARIABLE``), each copy's
panels reading ``$row``. Its keys checked with errors that say why; declared for the editor (GET /api/panel-kinds);
read back as declared (the API, the page); written by Save as written."""

from __future__ import annotations

import pytest
import yaml

from ergostat.spec import read
from ergostat.spec.dashboards import plain
from tests.test_dashboard_behaviours import board

GOOD = """\
    variables:
      owner: {values: {sql: "select distinct owner from ticket"}, default: all}
    panels:
      - {panel: document, draw: {text: above every row}}
      - row: "Goal: {name}"
        repeat: {by: {sql: "select id, id as name from ticket"}}
        panels:
          - {panel: table, title: Its tickets, query: {sql: "select id from ticket where id = :row"}}
          - {panel: stat, title: How many, query: {sql: "select count(*) as n from ticket where id = :row"}}
      - row: By owner
        repeat: $owner
        collapsed: true
        panels:
          - {panel: table, query: {sql: "select :owner as owner, :row as also"}}
      - row: Empty, for now
      - {panel: document, draw: {text: after the rows}}
"""


def test_rows_check_and_read_back_as_declared(tmp_path):
    assert board(tmp_path, GOOD) == []
    spec, _ = read(tmp_path / "ergostat.yaml")
    d = spec.dashboards["board"]
    assert [p.panel for p in d.panels] == ["document", "table", "stat", "table", "document"]   # every panel, in order
    assert [p.row for p in d.panels] == [None, 0, 0, 1, None]
    assert [(r.title, r.at, r.collapsed) for r in d.rows] == [("Goal: {name}", 1, False), ("By owner", 3, True),
                                                              ("Empty, for now", 4, False)]
    got = plain(d)["panels"]
    assert [x.get("panel") or x["row"] for x in got] == ["document", "Goal: {name}", "By owner", "Empty, for now", "document"]
    assert got[1]["repeat"] == {"by": {"sql": "select id, id as name from ticket"}} and "collapsed" not in got[1]
    assert [p["title"] for p in got[1]["panels"]] == ["Its tickets", "How many"]
    assert got[2]["repeat"] == "$owner" and got[2]["collapsed"] is True and got[3]["panels"] == []


@pytest.mark.parametrize("body, says", [
    ("    panels:\n      - {row: x, colour: red, panels: []}\n", "'colour' is not a key of a row"),
    ("    panels:\n      - {row: '', panels: []}\n", "row: its title, text"),
    ("    panels:\n      - {row: 'Goal {x y z!}', panels: []}\n", "a template of its repeat's columns"),
    ("    panels:\n      - {row: x, collapsed: yes please, panels: []}\n", "collapsed: true or false"),
    ("    panels:\n      - {row: x, repeat: row, panels: []}\n", "a row repeats by $VARIABLE or {by: QUERY}"),
    ("    panels:\n      - {row: x, repeat: $nope, panels: []}\n", "not a variable of this dashboard"),
    ("    panels:\n      - {row: x, repeat: {by: 1}, panels: []}\n", "repeat.by: one query"),
    ("    panels:\n      - {row: x, repeat: [a], panels: []}\n", "$VARIABLE or {by: QUERY}"),
    ("    panels:\n      - {row: x, panels: {panel: document}}\n", "the row's panels, a list"),
    ("    panels:\n      - {row: x, panels: [{row: y, panels: []}]}\n", "rows don't nest"),
    ("    panels:\n      - {row: x, panels: [{panel: nope}]}\n", "board.panels[0].panels[0].panel: 'nope' is not a kind"),
    # $row is a repeated row's own: unbound in a row drawn once, or outside every row
    ("    panels:\n      - {row: x, panels: [{panel: table, query: {preset: item-state-timeline, item: $row}}]}\n",
     "'$row' is taken from no address"),
    ("    panels:\n      - {row: x, panels: [" + ", ".join("{panel: document, draw: {text: a}}" for _ in range(25)) + "]}\n",
     "25 panels; at most 24"),
    ("    panels:\n" + "".join(f"      - {{row: r{i}}}\n" for i in range(13)), "more than 12 rows"),
])
def test_a_wrong_row_says_why(tmp_path, body, says):
    got = board(tmp_path, body)
    assert any(says in m for m in got), got


def test_a_repeated_rows_panels_read_row_and_its_variable(tmp_path):
    body = """\
    variables:
      owner: {values: {sql: "select distinct owner from ticket"}, default: all}
    panels:
      - row: "{row}"
        repeat: {by: {sql: "select id from ticket"}}
        panels:
          - {panel: spans, query: {preset: item-state-timeline, item: $row}}
      - row: "{owner}"
        repeat: $owner
        panels:
          - {panel: spans, query: {preset: item-state-timeline, item: $owner}}
"""
    assert board(tmp_path, body) == []


def test_rows_are_declared_for_the_editor():
    from ergostat.spec import dashboards as sd
    from ergostat.web import dashboard_api
    row = dashboard_api.kinds()["row"]
    assert row["row"] is True and set(row["params"]) == sd.ROW_KEYS
    assert row["params"]["collapsed"]["type"] == "flag" and row["params"]["repeat"]["type"] == "data"


def test_save_writes_a_row_as_written(tmp_path):
    from ergostat.numbers.display import entry
    spec, _ = read(_model(tmp_path))
    draft = {"name": "rows", "title": "Rows", "panels": [
        {"panel": "document", "size": "m", "draw": {"text": "first"}},
        {"row": "Goal: {name}", "repeat": {"by": {"model": "$system | where kind = goal | as table"}}, "collapsed": False,
         "panels": [{"panel": "document", "size": "full", "tall": True, "draw": {"text": "inside"}}]}]}
    name, lines = entry(spec, draft)
    got = yaml.safe_load("\n".join(lines))[name]["panels"]
    assert got[1] == {"row": "Goal: {name}", "repeat": {"by": {"model": "$system | where kind = goal | as table"}},
                      "panels": [{"panel": "document", "size": "full-tall", "draw": {"text": "inside"}}]}


def _model(tmp_path):
    from tests.test_dashboards import MODEL
    f = tmp_path / "ergostat.yaml"
    f.write_text(MODEL.split("dashboards:")[0] if "dashboards:" in MODEL else MODEL)
    return f
