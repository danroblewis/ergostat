"""An object's name on the page (SPEC §5a, *An object's name*): a materialization's list shows each item's name with its key
small, and the item's page names it in its head: its materialization and key in the heading, its name under it (story 4's
item page, docs/stories/04-item-work-log.md)."""

from __future__ import annotations

import pytest

from ergostat import web
from ergostat.web import server as ws

from tests.test_materialization_name import project, recorded
from tests.test_react_pages import WAIT, browser, heading, opened, settled  # noqa: F401  (browser: the module's fixture)

pytestmark = pytest.mark.skipif(not (ws.STATIC / "app" / "index.html").is_file(), reason="the React page is not built")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = project(tmp_path_factory.mktemp("names"))
    recorded(p)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_the_list_shows_the_name_and_the_key(site, browser):
    pg = opened(browser, site + "/instance")
    row = pg.locator("[data-panel='items'] table tbody tr", has_text="web-1")
    row.first.wait_for(timeout=WAIT)
    assert "eu/i-1" in row.first.inner_text()                          # the key, small, beside it
    assert pg.locator("[data-panel='items'] table tbody tr", has_text="i-2").count() == 1
    assert settled(pg) == []
    pg.close()


def test_the_item_page_is_titled_by_its_name(site, browser):
    pg = opened(browser, site + "/instance/eu/i-1")
    pg.wait_for_function("() => document.querySelector('#main [data-under]')?.textContent === 'web-1'", timeout=WAIT)
    assert heading(pg) == "instance eu/i-1"                              # its materialization, then its key (story 4)
    assert settled(pg) == []
    pg.close()


def test_a_map_in_a_cell_is_its_pairs_never_object_object(site, browser):
    pg = opened(browser, site + "/instance")
    row = pg.locator("[data-panel='items'] table tbody tr", has_text="web-1")
    row.first.wait_for(timeout=WAIT)
    cell = row.first.locator(".cell-words", has_text="Name: web-1")       # its key: value pairs, in full on hover
    assert cell.count() == 1 and cell.get_attribute("title") == "Name: web-1"
    assert "[object Object]" not in pg.locator("#main").inner_text()
    assert settled(pg) == []
    pg.close()
