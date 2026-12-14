"""Round 5's drawings in the page (docs/roadmap/panels-consolidation.md): one item's refused changes as a table of the
model query's ``refused`` (each event a link to the Events page at it); C8's ``log-tail`` with ``lines``; a goal kept
in hours with its setpoint in its unit's words, and a number cell and an indicator cell in the row's own unit (a time
kept in hours said as a duration). Each drawn with no page error.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_refused_log_unit.py
"""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, heading, opened, settled  # noqa: F401
from tests.test_react_pages import pytestmark  # noqa: F401  (skipped when the page is not built)

pytest.importorskip("playwright.sync_api")

MODEL = """\
name: round5
materializations:
  task:
    query: key.startswith('task/')
    fields:
      state:
        values: [pending, running]
      cost:
        type: number
    events:
      task-arrived:
        when: type == 'task.arrived'
        '...': data
        state: set('pending')
      task-started:
        when: type == 'task.started'
        '...': data
        state: set('running')
stocks:
  oldest-running:
    unit: hours
    sensor: {run: echo 0.2, every: 1h}
goals:
  running-on-time:
    stock: oldest-running
    hold: "<= 0.35"
dashboards:
  round5:
    title: Round five
    panels:
      - {panel: table, title: Refused, note: "Events recorded that changed nothing.", query: {model: "all | item task/1 | items | refused | as table"}, draw: {columns: [{name: time, format: time}, {name: link, title: event, format: link, to: path, text: "{type}"}, {name: form, title: as}, {name: why}]}, quiet: true, size: full}
      - {panel: table, title: Nothing refused, query: {model: "all | item task/2 | items | refused | as table"}, quiet: true}
      - {panel: document, title: A log, query: {sql: "select 'one' || char(10) || 'two' || char(10) || 'three' || char(10) || 'four' as log"}, draw: {format: log-tail, lines: 2}}
      - {panel: document, title: A definition, query: {model: "all | materialization task | definition | as document"}}
      - {panel: document, title: A text, query: {sql: "select 'one' || char(10) || 'two' || char(10) || 'three' as t"}, draw: {format: code, lines: 2}}
      - {panel: table, title: Goals, query: {model: "all | where kind = goal | show name, keeps, unit | as table"}}
      - {panel: table, title: Where it is, query: {sql: "select 'running-on-time' as goal, 0.25 as now, 'hours' as unit, 0 as lo, 0.35 as hi"}, draw: {columns: [{name: goal}, {name: now, format: number, unit: "{unit}"}, {name: where, format: indicator, value: now, band: [lo, hi], scale: [0, 0.7], unit: "{unit}"}]}}
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("round5")
    (d / "ergostat.yaml").write_text(MODEL)
    p = Project(mdl.load(d))
    now = time.time()
    p.events.add("task.arrived", item="task/1", data={"cost": 1}, at=now - 300)
    p.events.add("task.started", item="task/1", data={"cost": "lots"}, at=now - 200)      # (refused: not a number)
    p.events.add("task.arrived", item="task/2", data={"cost": 2}, at=now - 100)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_refused_a_log_tail_and_a_setpoint_in_its_unit_are_drawn(browser, site):  # noqa: F811
    pg = opened(browser, site + "/round5")
    heading(pg)
    refused = pg.locator(".panel-kind-table", has_text="Refused").first
    refused.locator("tbody tr").first.wait_for(timeout=WAIT)
    assert refused.locator("tbody tr").count() == 1
    link = refused.locator("tbody tr a", has_text="task.started")
    assert "/query?source=events&match=task.started&from=" in (link.get_attribute("href") or "")
    assert 'cost: "lots" is not number' in refused.inner_text()
    assert "Events recorded that changed nothing." not in refused.inner_text()         # (a note is no longer drawn: 3f4d7e713)
    assert pg.locator(".panel", has_text="Nothing refused").count() == 0                 # (quiet: nothing to say)

    tail = pg.locator(".panel-kind-document", has_text="A log")
    tail.locator("pre.log-tail").wait_for(timeout=WAIT)
    assert tail.locator("pre.log-tail").inner_text().splitlines() == ["three", "four"]   # its last 2
    tail.locator("button[data-more]", has_text="Show all 4 lines").click()
    assert tail.locator("pre.log-tail").inner_text().splitlines() == ["one", "two", "three", "four"]
    text = pg.locator(".panel-kind-document", has_text="A text")
    text.locator("button[data-more]", has_text="Show all 3 lines").wait_for(timeout=WAIT)
    assert "three" not in text.locator("pre, code").first.inner_text()                   # its first 2

    # a document whose draw names no format takes its answer's own: a definition is YAML, drawn as code as its part's
    # page draws it, never as paragraphs of words (the page solver's quick layout drew the blocks' definitions so)
    defn = pg.locator(".panel-kind-document", has_text="task-arrived")
    defn.locator("pre code").wait_for(timeout=WAIT)
    assert "task-arrived:" in defn.locator("pre code").inner_text() and defn.locator("p").count() == 0

    goals = pg.locator(".panel-kind-table", has_text="Goals")
    goals.locator("tbody tr").first.wait_for(timeout=WAIT)
    assert "oldest-running ≤ 21m" in goals.inner_text() and "0.35" not in goals.inner_text()
    where = pg.locator(".panel-kind-table", has_text="Where it is")
    where.locator("svg.cell-indicator").wait_for(timeout=WAIT)
    assert "15m" in where.locator("tbody td").nth(1).inner_text()                        # 0.25 h, as a duration
    said = where.locator("svg.cell-indicator").get_attribute("aria-label") or ""
    assert said == "15m, its setpoint range 0 to 21m, on a scale from 0 to 42m", said
    assert settled(pg) == []
    pg.close()
