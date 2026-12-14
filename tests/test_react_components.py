"""The Design Bible's general components on one dashboard (docs/roadmap/panels-consolidation.md, phase 3): a table
(its cell formats, a caption from its head query), stat tiles, bars, spans, a document, a log of the record, the
Inbox's decisions and a chart of a preset, each drawn from its query's answer with no page error; and a panel's words
bound from the address. Laid out by the page's solver: each found by what it is, on the page or folded."""

from __future__ import annotations

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.spec import read
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled, unfold_more  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

BOARD = """
dashboards:
  parts:
    title: Every component
    panels:
      - {panel: table, query: {preset: materialization-schema, materialization: ticket}, size: full}
      - panel: table
        title: Tickets
        query: {sql: "select id, state, last, events from item_list where materialization = :materialization order by id",
                materialization: ticket}
        draw: {columns: [{name: id, format: link, to: item}, {name: state, format: text},
                         {name: last, format: ago}, {name: events, format: bar}]}
      - panel: stat
        title: Tickets by state
        query: {sql: "select state, count(*) as n from item_list where materialization = 'ticket' group by state"}
        draw: {value: n, label: state}
      - {panel: bars, query: {preset: materialization-stays, materialization: ticket}}
      - {panel: spans, query: {preset: item-state-timeline, item: ticket/1}}
      - {panel: document, query: {preset: materialization-definition, materialization: ticket}}
      - {panel: log, title: Its events, query: {events: "type.startswith('ticket')", n: 20}, draw: {fold: true}}
      - {panel: decisions, query: {preset: inbox-decisions}, repeat: row, none_is_answer: true}
      - {panel: time-chart, query: {preset: materialization-events, materialization: ticket}}
"""


@pytest.fixture(scope="module")
def board(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("components") / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    assert [x for x in read(p.model.path)[1] if x.level == "error"] == []
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_every_component_draws_its_query_s_answer(browser, board):
    pg = opened(browser, board + "/parts")
    unfold_more(pg)
    schema = pg.locator(".panel-kind-table", has=pg.locator("[data-caption]"))
    schema.locator("tr[data-row=state] .mini-hist").wait_for(timeout=WAIT)        # a histogram cell
    assert schema.locator("[data-key]").count() == 1 and "objects" in schema.locator("[data-caption]").inner_text()
    tickets = pg.locator(".panel-kind-table[aria-label='Tickets']")
    tickets.locator("td[data-col=id] a").first.wait_for(timeout=WAIT)              # a link cell, to the item's page
    assert tickets.locator("td[data-col=state]").count() >= 3 and tickets.locator(".cell-bar").count() >= 3
    pg.locator(".panel-kind-stat .panel-stat-num").first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-bars tr[data-state]").first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-spans .item-timeline-span").first.wait_for(timeout=WAIT)
    assert "moved here by" in (pg.locator(".panel-kind-spans .item-timeline-span").first.get_attribute("title") or "")
    doc = pg.locator(".panel-kind-document details")                              # folded until asked
    doc.locator("summary").click()
    doc.locator("pre code").wait_for(timeout=WAIT)
    pg.locator(".panel-kind-log table tbody tr").first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-decisions #may-do").wait_for(timeout=WAIT)
    pg.locator(".panel-kind-time-chart .time-chart svg").first.wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()
