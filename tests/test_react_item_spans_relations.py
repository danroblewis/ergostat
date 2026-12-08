"""An item's page draws its related items and its states over time from the model query (``item $item | items |
associations`` and ``spans``): its one Related section a group an association (story 9 and the proposal's section 6:
it replaced What it touched, Each neighbour and the folded Related of the preset item-relations), each related item a
link with what it is and its state; and what changed, each change saying who made it."""

from __future__ import annotations

import textwrap
import time

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_graph_parts import MODEL
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("item-relations")
    (d / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    p = Project(mdl.load(d))
    now = time.time()
    p.events.add("ticket.planned", item="ticket/1", data={"title": "first"}, at=now - 400)
    p.events.add("ticket.planned", item="ticket/2", data={"blocked_by": "ticket/1"}, at=now - 300)
    p.events.add("ticket.started", item="ticket/2", source="alice", data={"because": "it is next"}, at=now - 200)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_an_items_relations_and_states_over_time(browser, site):  # noqa: F811
    pg = opened(browser, site + "/ticket/2")
    rel = pg.locator(".panel[data-panel=related]")
    rel.locator("td[data-col=item] a").first.wait_for(timeout=WAIT)
    assert rel.locator("td[data-col=item] a").first.inner_text() == "ticket/1"
    assert "blocked by · ticket · 1 (field ticket.blocked_by)" in rel.inner_text()      # (its group: the association)
    row = rel.locator("tbody tr:has(td[data-col=item] a)").first.inner_text()
    assert "first" in row and "todo" in row
    assert pg.locator(".panel[data-panel=relations]").count() == 0                     # (the folded Related: gone)
    # what changed, a lane a field (story 20's Explore it row, in place of the states' timeline): its move to doing
    # says who moved it, and the reason it gave is the change beside it
    changed = pg.locator("[data-panel=changed]")
    moved = changed.locator(".item-timeline-band[aria-label^='state:'] .item-timeline-span").last
    moved.wait_for(timeout=WAIT)
    assert (moved.get_attribute("title") or "").endswith("todo → doing, by alice"), moved.get_attribute("title")
    why = changed.locator(".item-timeline-band[aria-label^='because:'] .item-timeline-span")
    assert why.count() == 1 and (why.get_attribute("title") or "").endswith("→ it is next, by alice"), why.get_attribute("title")
    assert settled(pg) == []
    pg.close()
