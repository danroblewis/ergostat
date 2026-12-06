"""What phase 3 left of the Design Bible's components (docs/roadmap/panels-consolidation.md), each drawn from its
panel's query answer with no page error: C6 the Graph (a projection's states and moves, `projection P | moves | as
graph`, left to right or top to bottom, a node's click setting a variable a table reads), C7's filter bar and an item's
history with what each event changed (`changes`), C1's sparkline (a model query's `show R over window`, and a series
cell's range, bars and cut), actions, indicator and group cells, and C3's coarsen."""

from __future__ import annotations

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.spec import read
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

SERIES = ("with recursive t(n, time) as (select 1, :since + :step union all select n + 1, time + :step from t "
          "where time + :step <= :until) ")

BOARD = f"""
dashboards:
  left:
    title: What phase 3 left
    variables:
      state: {{values: none, default: none}}
      item: {{values: none, default: ticket/3}}
    panels:
      - panel: graph
        title: Its states
        query: {{model: "all | projection ticket | moves | as graph"}}
        draw: {{select: {{set: state, from: label}}}}
      - panel: table
        title: In that state
        query: {{sql: "select id, state from item_list where projection = 'ticket' and (:state is null or state = :state) order by id"}}
      - panel: graph
        title: Downwards
        query: {{model: "all | projection ticket | moves | as graph"}}
        draw: {{layout: down, edge: {{label: median time}}, counts: true}}
      - panel: log
        title: Its history
        query: {{model: "all | projection ticket | items | where id = $item | events | as log"}}
        draw: {{changes: true, filter: [query, scope]}}
      - panel: log
        title: Ticket events
        query: {{events: "type.startswith('ticket')"}}
        draw: {{filter: [query, unexplained, scope, runs]}}
      - panel: table
        title: Levels
        query: {{model: "all | keep stock.inbox | show level, level over window | as table"}}
      - panel: table
        title: Arriving
        query: {{sql: "select 'ec2-feed' as source, '[3982, 11, 12, 10, 11, 9, 12]' as a_minute union all select 'ebs-feed', '[5, 6, 7, 8, 7, 6, 5]'"}}
        draw: {{columns: [source, {{name: a_minute, format: sparkline, style: bars, y: {{max: 30}}, range: [7, 15]}}]}}
      - panel: table
        title: Over the window
        query: {{sql: "select 'small' as name, '[2, 3]' as y, 'items' as unit union all select 'large', '[200, 300]', 'items' union all select 'slow', '[50, 80]', 'h'"}}
        draw: {{columns: [name, {{name: y, format: sparkline, unit: "{{unit}}"}}]}}
      - panel: table
        title: Against their setpoints
        query: {{sql: "select 'events-explained' as goal, 9133 as now, 0 as lo, 18000 as hi, null as reason union all select 'model-fits', null, 0, 0.05, 'no replay yet'"}}
        draw: {{columns: [goal, {{name: where, format: indicator, value: now, band: [lo, hi], scale: [0, auto], empty: "{{reason}}"}}]}}
      - panel: table
        title: By source
        query: {{sql: "select 'ec2-feed' as source, 'state-change' as type, 2557 as events union all select 'ec2-feed', 'api-call', 1580 union all select 'ebs-feed', 'volume', 1757"}}
        draw: {{group: [source], totals: [events], columns: [type, {{name: events, format: number}}]}}
      - panel: table
        title: Waiting on you
        query: {{sql: "select 'ergostat.inbox/none' as id, 'a question no one asked' as subject, '[\\"approve\\", \\"deny\\"]' as verbs"}}
        draw: {{columns: [subject, {{name: verbs, format: actions}}], answer: inbox}}
      - panel: time-chart
        title: Coarse
        query: {{id: n, sql: "{SERIES}select time, 'moves' as label, n % 3 as value from t", kind: count}}
        draw: {{coarsen: 12, style: bars}}
"""


@pytest.fixture(scope="module")
def board(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("left") / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    assert [x for x in read(p.model.path)[1] if x.level == "error"] == []
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f"article.panel[aria-label='{title}']")


def test_the_graph_draws_a_projection_s_states_and_a_click_sets_a_variable(browser, board):
    pg = opened(browser, board + "/left")
    g = panel(pg, "Its states")
    g.locator(".sg-edge[data-from=opened][data-to=working]").wait_for(state="attached", timeout=WAIT)
    assert g.locator(".graph-view[data-graph=process]").count() == 1
    assert g.locator(".stbox[data-state=opened] .n").inner_text() == "1"            # its items now, in its box
    assert g.locator(".sg-entry[data-to=opened] text").text_content() == "3"         # three arrived in it
    rows = panel(pg, "In that state")
    rows.locator("tr[data-row]").nth(2).wait_for(timeout=WAIT)
    g.locator(".stbox[data-state=working]").click()                                  # B2: $state set to its label
    pg.wait_for_url("**var-state=working**", timeout=WAIT)
    rows.locator("tr[data-row='ticket/1']").wait_for(timeout=WAIT)
    pg.wait_for_function("document.querySelectorAll(\"article[aria-label='In that state'] tr[data-row]\").length === 1",
                         timeout=WAIT)
    assert "on" in g.locator(".stbox[data-state=working]").get_attribute("class")
    down = panel(pg, "Downwards")
    down.locator(".sg-canvas[data-layout=down]").wait_for(timeout=WAIT)
    assert "s" in down.locator(".sg-edge[data-from=opened] text").first.text_content()   # the median time on it
    assert settled(pg) == []
    pg.close()


def test_the_log_s_filter_bar_and_an_item_s_history_with_its_changes(browser, board):
    pg = opened(browser, board + "/left")
    h = panel(pg, "Its history")
    h.locator("[data-changes] .history-move[data-to=done]").wait_for(timeout=WAIT)   # each event with its move
    assert h.locator(".history-change[data-field=title]").count() >= 1              # and the fields it changed
    assert "item ticket/3" in h.locator("[data-filter-scope]").inner_text()
    ev = panel(pg, "Ticket events")
    ev.locator("table tbody tr").nth(5).wait_for(timeout=WAIT)
    ev.locator("[data-filter-query]").fill("data.state == 'done'")
    ev.locator("[data-filter-query]").press("Enter")
    pg.wait_for_function("document.querySelectorAll(\"article[aria-label='Ticket events'] tbody tr\").length === 1",
                         timeout=WAIT)
    assert ev.locator("[data-filter-unexplained]").count() == 1 and ev.locator("[data-filter-runs]").count() == 1
    assert settled(pg) == []
    pg.close()


def test_the_table_s_sparkline_indicator_group_and_actions_cells(browser, board):
    pg = opened(browser, board + "/left")
    lv = panel(pg, "Levels")
    lv.locator("td .cell-spark[data-spark=line] .spark-line").wait_for(state="attached", timeout=WAIT)   # show level over window
    ar = panel(pg, "Arriving")
    ar.locator(".cell-spark[data-spark=bars]").first.wait_for(state="attached", timeout=WAIT)
    first = ar.locator("tr[data-row=ec2-feed] .cell-spark")
    assert first.locator(".spark-cut").count() == 1 and first.locator(".spark-range").count() == 2   # cut at 30; 7–15
    assert "3982 off the scale" in first.get_attribute("aria-label").replace(",", "")
    # a column's rows share one scale (its cap here), so that they compare
    assert {ar.locator(".cell-spark").nth(i).get_attribute("data-top") for i in range(2)} == {"30"}
    assert ar.locator(".cell-spark[data-scale=shared]").count() == 2 and ar.locator("[data-scales]").count() == 0
    ov = panel(pg, "Over the window")                     # a scale a unit: a rise of 2 to 3 drawn on 300's scale
    ov.locator("tr[data-row=small] .cell-spark").wait_for(state="attached", timeout=WAIT)
    assert ov.locator("tr[data-row=small] .cell-spark").get_attribute("data-top") == "300"
    assert ov.locator("tr[data-row=slow] .cell-spark").get_attribute("data-top") == "80"
    assert "share" in ov.locator("tr[data-row=small] .cell-spark").get_attribute("aria-label")
    assert "own scale" in ov.locator("tr[data-row=slow] .cell-spark").get_attribute("aria-label")
    assert ov.locator("th [data-scales=unit]").count() == 1
    ind = panel(pg, "Against their setpoints")
    ind.locator(".cell-indicator [data-tick]").wait_for(state="attached", timeout=WAIT)
    assert ind.locator(".cell-indicator [data-band]").count() == 1
    assert "no replay yet" in ind.locator("tr[data-row=model-fits]").inner_text()
    grp = panel(pg, "By source")
    grp.locator("tr.group-head[data-group=ec2-feed]").wait_for(timeout=WAIT)
    assert "source: ec2-feed" in grp.locator("tr.group-head[data-group=ec2-feed]").inner_text()
    assert grp.locator("tr.group-head[data-group=ec2-feed] [data-total=events]").inner_text().replace(",", "") == "4137"
    assert grp.locator("tbody tr:not(.group-head)").count() == 3
    grp.locator("tr.group-head[data-group=ec2-feed] .group-fold").click()          # B6: folded to its heading
    assert grp.locator("tbody tr:not(.group-head)").count() == 1 and "2 rows" in grp.locator("tr.group-head").first.inner_text()
    acts = panel(pg, "Waiting on you")
    acts.locator("td[data-col=verbs] button[data-answer=deny]").wait_for(timeout=WAIT)   # the row's verbs, as buttons
    assert acts.locator("td[data-col=verbs] button").all_inner_texts() == ["Approve", "Deny"]
    acts.locator("button[data-answer=deny]").click()                               # answered through the inbox's set
    acts.locator("[data-answered]").wait_for(timeout=WAIT)                          # (none such: said, not failing)
    assert settled(pg) == []
    pg.close()


def test_the_time_chart_coarsens_to_at_most_n_buckets(browser, board):
    pg = opened(browser, board + "/left")
    c = panel(pg, "Coarse")
    c.locator("[data-coarsened]").wait_for(timeout=WAIT)
    assert "at most 12 drawn" in c.locator("[data-coarsened]").inner_text()
    assert settled(pg) == []
    pg.close()
