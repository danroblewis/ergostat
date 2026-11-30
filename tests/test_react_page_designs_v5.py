"""Design v5 (question-led) on the page (web/ui/src/lib/designs/v5.json): the switch to it, and each of its pages drawn
with no page errors and its main panels there: the Overview (events arriving by source, a bar a step; modelling's process
map of the unexplained-events items; the stock unexplained-events), an unexplained-events item's page (its loop, its
response with its stays and its loop's runs, its attempts, the reviewer's findings), a projection's page (what it takes,
its schema, its states, its objects), the Inbox (decisions only) and Diagrams (the stock-and-flow chain with each stock's
level drawn under it: C9's spark: level)."""

from __future__ import annotations

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401
from tests.test_react_page_designs_v3 import UX, built, panel, present
from playwright.sync_api import expect  # noqa: E402  (after test_react_pages: skipped without it)

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    server, url = web.serve(built(tmp_path_factory.mktemp("v5") / "chirp"), 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_the_switch_to_v5_and_its_overview(browser, site):
    pg = opened(browser, site + "/overview")
    choice = pg.locator("#when select[aria-label='Page design']")
    choice.wait_for(timeout=WAIT)
    choice.select_option("v5")
    present(pg, "Is my data getting in?", "Is ergostat doing something with it, and how far along?", "Did it work?")
    assert "design=v5" in pg.url
    arriving = panel(pg, "Is my data getting in?")
    arriving.locator("svg.cell-spark[data-spark=bars]").first.wait_for(timeout=WAIT)     # a bar a step
    arriving.get_by_text("ecs-feed").first.wait_for(timeout=WAIT)
    arriving.get_by_text("sources have recorded", exact=False).wait_for(timeout=WAIT)   # the answer, above it
    progress = panel(pg, "how far along?")
    progress.locator(".pm-grid-state").first.wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v5_an_unexplained_events_item(browser, site):
    pg = opened(browser, site + f"/{UX}/ec2-feed?design=v5")
    pg.locator("[data-page-head] h1", has_text="source: ec2-feed").wait_for(timeout=WAIT)
    present(pg, "Is it stuck?", "What exactly is happening?", "Its states", "Its loop's runs", "Its attempts",
            "What the reviewer found")
    panel(pg, "What the reviewer found").get_by_text("fold by the event's own time").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v5_a_projection(browser, site):
    pg = opened(browser, site + "/task?design=v5")
    present(pg, "Did it understand my data?", "Its schema", "Its states", "Its objects")
    panel(pg, "Its states").locator(".pm-grid-state[data-state=running]").wait_for(timeout=WAIT)
    panel(pg, "Did it understand my data?").get_by_text("remainder", exact=True).wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v5_the_inbox_is_decisions_only(browser, site):
    pg = opened(browser, site + "/inbox?design=v5")
    present(pg, "Each decision")
    panel(pg, "Each decision").get_by_text("Nothing waits for you", exact=False).wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v5_diagrams_draws_each_stocks_level_under_it(browser, site):
    pg = opened(browser, site + "/diagrams?design=v5")
    present(pg, "What does my system look like?")
    sparks = panel(pg, "What does my system look like?").locator(".sd-level-spark")
    sparks.first.wait_for(timeout=WAIT)
    stocks = panel(pg, "What does my system look like?").locator("g.node.k-stock")
    expect(sparks).to_have_count(stocks.count(), timeout=WAIT)               # one under each stock
    said = sparks.first.text_content() or ""
    assert "now" in said or "no level read yet" in said
    assert settled(pg) == []
    pg.close()
