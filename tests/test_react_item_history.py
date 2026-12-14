"""An item's page as panels with one history (SPEC §5a, *The item's page*): a modelling request raised for a group of
unexplained events (ergostat's built-in bookkeeping) leads to its group, says no "Why isn't this done?", folds its
bookkeeping fields apart and draws a nested map as rows, not JSON; and its history is one list, each event with the move
it made."""

from __future__ import annotations

from urllib.parse import quote

import pytest

from ergostat import web
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled  # noqa: F401
from tests.test_react_pages import pytestmark  # noqa: F401  (skipped when the page is not built)

pytest.importorskip("playwright.sync_api")


@pytest.fixture
def request_page(tmp_path):
    from ergostat.numbers import requests as rq
    from ergostat.numbers import unexplained as ux
    p = project_with_items(tmp_path / EXAMPLE)                 # (under use: modelling: the built-in materializations)
    p.events.add("deploy.finished", source="deployer", data={"service": "s1"})
    ux.sync(p)
    (g,) = [g for g in ux.groups(p) if g["type"] == "deploy.finished"]
    (r,) = [r for r in rq.stored(p).values() if r.get("about") == f"events:{g['id']}"]
    server, url = web.serve(p, 0)
    try:
        yield url, rq.item_of(r["id"]), g
    finally:
        server.shutdown()
        server.server_close()


def test_a_modelling_requests_page_leads_to_its_group_with_one_history(browser, request_page):
    url, rid, g = request_page
    pg = opened(browser, url + f"/item/{quote(rid, safe='')}")
    belongs = pg.locator("[data-panel=summary] [data-field='belongs to']")
    to = belongs.locator("a")
    to.wait_for(timeout=WAIT)
    assert to.inner_text() == f"ergostat.unexplained/{g['id']}"
    assert "This is the group deploy.finished from deployer" in belongs.inner_text()
    assert f"ergostat.unexplained/{quote(g['id'], safe='')}" in (to.get_attribute("href") or "") or \
        g["id"] in (to.get_attribute("href") or "")

    hist = pg.locator(".panel-kind-log .history-entry")
    hist.first.wait_for(timeout=WAIT)
    assert pg.locator(".panel-kind-log .history-move[data-to=open]").count() >= 1
    assert pg.locator(".panel-kind-log .history-kind").first.inner_text() == "raised"   # (less its materialization's name)

    # its bookkeeping folded apart; a nested map as rows, never JSON (its fields: under "More about it", Story 4)
    pg.locator("section.dash-row[aria-label='More about it'] .dash-row-fold").click()
    book = pg.locator("[data-panel=fields] details[data-apart]")
    book.wait_for(timeout=WAIT)
    assert book.locator("summary").inner_text().startswith("ergostat's bookkeeping (")
    book.locator("summary").click()
    group = book.locator("[data-field=group]")
    group.wait_for(timeout=WAIT)
    assert group.locator(".field-map-row[data-key=source] dd").inner_text() == "deployer"
    assert "{" not in group.inner_text() and group.locator("pre").count() == 0

    assert settled(pg, 2500) == []
    assert pg.locator("[data-panel=why]").count() == 0                       # ergostat's own: no "Why isn't this done?"
    for panel in ("summary", "fields", "work-log", "state-timeline"):
        assert pg.locator(f"[data-panel={panel}]").count() <= 1, panel       # no part twice
    for gone in ("item-path", "item-moves", "item-events", "item-changes"):
        assert pg.locator(f".panel-kind-{gone}").count() == 0, gone
    pg.close()


def test_a_busy_items_history_is_paged_and_live(browser, tmp_path):
    """An item of thousands of events: the page asks no field's whole history; its history (C7's log with changes and
    page) is a page of 25 newest first, an older page asked when turned to (the page's words n and offset), and kept
    live."""
    from tests.test_item_history_paged import N, busy
    p, _ = busy(tmp_path)
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + "/item/ticket%2F1")
        asked: list[str] = []
        pg.on("request", lambda r: asked.append(r.url) if "/api/" in r.url else None)
        pg.reload(wait_until="load")
        hist = pg.locator(".panel-kind-log .history-entry")
        hist.first.wait_for(timeout=WAIT)
        assert 0 < hist.count() <= 50                              # (its work log's page: Story 4)
        assert pg.locator(".panel-kind-log [data-log-pager] .pager-says").first.inner_text().startswith(f"1-{hist.count()} of {N}")
        first = hist.first.get_attribute("data-event")
        pg.locator(".panel-kind-log [data-log-pager] button:has-text('Next')").first.click()
        pg.wait_for_function("f => document.querySelector('.panel-kind-log .history-entry')?.dataset.event !== f",
                             arg=first, timeout=WAIT)
        assert pg.locator(".panel-kind-log [data-log-pager] .pager-says").first.inner_text().startswith(f"51-100 of {N}")
        assert not [u for u in asked if "history=all" in u], asked
        # its numbers over its life: a chart a field that changed twice, headed with its name and unit (the model
        # query's numbers, its latest 200 changes)
        pg.locator("section.dash-row[aria-label='More about it'] .dash-row-fold").click()
        head = pg.locator("[data-panel=numbers] .tc-pane .tc-head")
        head.first.wait_for(timeout=WAIT)
        assert head.first.inner_text().startswith("count · count · now ") and head.count() == 1
        pg.locator("[data-panel=numbers] .tc-line[data-series=count]").wait_for(timeout=WAIT)
        life = pg.locator("[data-panel=life-strip] .item-timeline-span")          # its life: a span a change (story 20's
        life.first.wait_for(timeout=WAIT)                                          #  Explore it row, for its events over time)
        assert life.count() == pg.locator("[data-panel=changed] .item-timeline-span").count()
        assert settled(pg, 500) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()


def test_an_event_query_log_is_paged(browser, tmp_path):
    """C7's page on an event query: n events a page, the next page asked with offset (GET /api/events)."""
    from tests.test_item_history_paged import busy
    p, _ = busy(tmp_path)
    p.model.path.write_text(p.model.path.read_text() + """
dashboards:
  busy:
    title: Busy
    panels:
      - panel: log
        title: Its progress
        query: {events: "type == 'ticket.progressed'"}
        draw: {page: 10}
""")
    from ergostat import model as mdl
    from ergostat.store import Project
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + "/busy")
        says = pg.locator(".panel-kind-log [data-log-pager] .pager-says")
        says.first.wait_for(timeout=WAIT)
        assert says.first.inner_text().startswith("1-10 of ")
        asked: list[str] = []
        pg.on("request", lambda r: asked.append(r.url) if "/api/events" in r.url else None)
        pg.locator(".panel-kind-log [data-log-pager] button:has-text('Next')").first.click()
        pg.wait_for_function("() => document.querySelector('.panel-kind-log [data-log-pager] .pager-says')"
                             "?.textContent.startsWith('11-20 of ')", timeout=WAIT)
        assert any("offset=10" in u and "n=10" in u for u in asked), asked
        assert settled(pg, 500) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()
