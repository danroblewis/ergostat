"""C2 Stat's group, hide_zero, count, cap and segments drawn (docs/DESIGN-BIBLE.md C2): tiles under headings, a tile
of nothing left out, a query's rows counted as one tile linked to its dashboard, a number against its cap, a
materialization's states as one thin bar; with no page error.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_stat_options.py
"""

from __future__ import annotations

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.spec import read
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

BOARD = """
dashboards:
  tiles:
    title: Tiles
    panels:
      - panel: stat
        title: Grouped
        query:
          - {id: work, group: Its work, model: "all | where kind = materialization | drop where internal | where objects | show name, by state, objects, open | as table"}
          - {id: none, group: Nothing, model: "all | where kind = materialization and name = ergostat.steptest | show name, open | as table"}
        draw: {label: name, href: name, to: materialization, of: "unfinished of {objects}", segments: by state, hide_zero: true}
      - panel: stat
        title: Counted
        query:
          - {id: all, name: blocks, href: agents, model: "all | where kind = block | as table"}
          - {id: alarms, name: alarms raised, href: goals, model: "all | where kind = block and alarm | as table"}
        draw: {count: true, hide_zero: true}
      - panel: stat
        title: Capped
        query: {sql: "select 'spent' as label, 12 as value, 10 as cap union all select 'kept', 4, 10"}
        draw: {label: label, value: value, cap: cap}
      - panel: stat
        title: Fine
        query: {model: "all | where kind = block and alarm | as table"}
        draw: {count: true, hide_zero: true, empty: "No alarm raised."}
        none_is_answer: true
"""


@pytest.fixture(scope="module")
def board(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("stats") / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    assert [x for x in read(p.model.path)[1] if x.level == "error"] == []
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title):
    return pg.locator(f'article.panel[aria-label="{title}"]')


def test_group_hide_zero_count_cap_and_segments_are_drawn(browser, board):  # noqa: F811
    pg = opened(browser, board + "/tiles")
    grouped = panel(pg, "Grouped")
    tile = grouped.locator(".stat-group[data-group='Its work'] [data-tile='ticket']")
    tile.wait_for(timeout=WAIT)
    assert grouped.locator(".stat-group-head").first.inner_text() == "Its work"
    assert tile.locator("a").get_attribute("href").endswith("/ticket")              # to: materialization
    assert "unfinished of" in tile.inner_text() and tile.locator(".stat-segments > span").count() >= 2
    assert grouped.locator(".stat-group[data-group='Nothing']").count() == 0         # hide_zero: none left there
    counted = panel(pg, "Counted")
    blocks = counted.locator("[data-tile='blocks']")
    blocks.wait_for(timeout=WAIT)
    assert int(blocks.locator(".panel-stat-num").inner_text()) >= 1 and blocks.locator("a").get_attribute("href").endswith("/agents")
    assert counted.locator("[data-tile='alarms raised']").count() == 0
    capped = panel(pg, "Capped")
    capped.locator(".panel-stat-cap").first.wait_for(timeout=WAIT)
    assert capped.locator(".stat-cap-over").inner_text().startswith("over its cap of 10")
    assert "of 10" in capped.locator("[data-tile='kept'] .panel-stat-cap").inner_text()
    panel(pg, "Fine").get_by_text("No alarm raised.").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()
