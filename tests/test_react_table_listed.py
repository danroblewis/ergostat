"""A table of a materialization's items as a list (the Design Bible C1: `page`, `sortable`, `search`, `finished: hide`,
`address: true`): its page says how many there are, its finished items are left out until "show", and its sort,
search, page and finished are kept in the page's address, so a link or a reload draws the same list.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_table_listed.py
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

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
  listed:
    title: Listed
    panels:
      - panel: table
        title: Tickets
        query: {model: "all | materialization ticket | items | show id, state, last | as table"}
        draw: {page: 1, sortable: true, search: true, finished: hide, address: true}
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("listed") / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    assert [x for x in read(p.model.path)[1] if x.level == "error"] == []
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def rows(pg):
    return pg.locator(".panel-kind-table tbody tr")


def test_the_finished_are_hidden_until_shown_and_the_page_says_how_many(browser, site):  # noqa: F811
    pg = opened(browser, site + "/listed")
    note = pg.locator(".finished-note")
    note.wait_for(timeout=WAIT)
    assert "1 finished (done) not shown" in note.inner_text()
    assert rows(pg).count() == 1 and "1 to 1 of 2" in pg.locator(".table-pages").inner_text()
    pg.locator(".finished-flip").click()
    pg.wait_for_function("() => !document.querySelector('.finished-note')", timeout=WAIT)
    assert parse_qs(urlparse(pg.url).query).get("finished") == ["show"]
    pg.locator(".table-pages", has_text="of 3").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_sort_search_and_page_are_in_the_address(browser, site):  # noqa: F811
    pg = opened(browser, site + "/listed?finished=show&sort=-id&page=2")
    pg.locator(".table-pages", has_text="2 to 2 of 3").wait_for(timeout=WAIT)
    assert "ticket/2" in rows(pg).first.inner_text()            # (newest id first: 3, then 2 on the second page)
    pg.locator("input[type=search]").fill("ticket/1")
    pg.locator(".panel-kind-table tbody tr", has_text="ticket/1").wait_for(timeout=WAIT)
    q = parse_qs(urlparse(pg.url).query)
    assert q.get("q") == ["ticket/1"] and q.get("sort") == ["-id"] and "page" not in q
    assert settled(pg) == []
    pg.close()
