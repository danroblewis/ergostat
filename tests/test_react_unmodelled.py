"""An item no materialization matches is still drawn (its row, its events on the record), labelled as not in the model, with
the materialization to add; its address keeps the id's slash (/item/missioner/1235)."""

from __future__ import annotations

import pytest

from ergostat import web
from ergostat.web import server as ws

from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401  (browser: the module's fixture)
from tests.test_sensor_failing import project

pytestmark = pytest.mark.skipif(not (ws.STATIC / "app" / "index.html").is_file(), reason="the React page is not built")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = project(tmp_path_factory.mktemp("unmodelled"))
    p.events.add("mission.started", item="missioner/1235", data={"name": "mission dolores"})
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_an_unmodelled_item_says_so_and_what_to_add(site, browser):
    pg = opened(browser, site + "/item/missioner/1235")
    note = pg.locator("[data-panel=summary] [data-field=notes]")    # (the summary's notes: a reading of its row)
    note.wait_for(timeout=WAIT)
    words = note.inner_text()
    assert "Not in the model: no materialization matches missioner/1235" in words
    assert "missioner: {query: \"key.startswith('missioner/')\"}" in words
    pg.locator(".panel-kind-log", has_text="mission.started").wait_for(timeout=WAIT)   # its events: on the record
    assert settled(pg) == []
    pg.close()
