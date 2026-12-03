"""Story 3, why am I asked (docs/stories/03-why-am-i-asked.md), on the page: an Inbox entry's own page and a goal's
page, each led by the four parts (what's off, its loop with where it stops in red with its word, the likely cause, its
items with the chosen one's runs, log and transcript), and the Inbox list's why line; over the Story 1 fixture with its
goal stuck on a failing block (tests/fixtures/story1/build.py, held=True)."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

_SPEC = importlib.util.spec_from_file_location("story1_build", Path(__file__).parent / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)

PARTS = ("1  What's off", "What acted", "2  What it's connected to", "Its parts along the loop", "3  Likely cause",
         "4  Look closer: its items", "Runs of its loop's blocks that touched it", "Its log",
         "Its AI session's transcript", "Its events")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = story1.build(tmp_path_factory.mktemp("story3-page") / "chirp", time.time(), held=True)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f'article.panel[aria-label="{title}"]')


def four_parts(pg) -> None:
    """The four parts there, the stop in red with its word, the cause, and the item waiting longest chosen: its run's
    log and transcript drawn without a click."""
    for t in PARTS:
        panel(pg, t).wait_for(timeout=WAIT)
    word = panel(pg, "2  What it's connected to").locator(".lr-word.lr-off")
    word.wait_for(timeout=WAIT)
    assert word.text_content() == "stops here: failed"
    assert panel(pg, "2  What it's connected to").locator(".lr-word").count() == 1     # (that one part only)
    panel(pg, "Its parts along the loop").locator(".cell-off", has_text="failed").first.wait_for(timeout=WAIT)
    panel(pg, "3  Likely cause").get_by_text("ergostat run").wait_for(timeout=WAIT)
    panel(pg, "Its log").get_by_text("error: no slot free").first.wait_for(timeout=WAIT)
    panel(pg, "Its AI session's transcript").get_by_text("No slot is free").wait_for(timeout=WAIT)


def test_an_inbox_entry_s_page_says_what_is_asked_and_why(browser, site):
    pg = opened(browser, site + "/ergostat.inbox/change/d4e8a7")
    asked = panel(pg, "What you are asked")
    asked.get_by_role("button", name="Accept the change").wait_for(timeout=WAIT)
    assert "why: a block: stopper" in asked.locator("[data-why]").text_content()
    four_parts(pg)
    assert settled(pg) == []
    pg.close()


def test_a_stuck_goal_s_page_leads_with_the_same_four_parts(browser, site):
    pg = opened(browser, site + "/goals/tasks-running-held")
    four_parts(pg)
    assert pg.get_by_text("More about this goal").count() == 1
    assert settled(pg) == []
    pg.close()


def test_the_inbox_list_says_why_each_is_asked_and_links_its_page(browser, site):
    pg = opened(browser, site + "/inbox")
    d = panel(pg, "Waiting for you")
    d.locator("[data-why]").first.wait_for(timeout=WAIT)
    assert d.locator("[data-why]").count() == 1                 # (the entry about no goal says none)
    card = d.locator(".wait-card[data-row='change/d4e8a7']")
    assert card.locator(".wait-title a").get_attribute("href").endswith("/ergostat.inbox/change/d4e8a7")
    assert settled(pg) == []
    pg.close()


@pytest.mark.slow
def test_an_answer_stays_on_the_entry_s_page_with_the_rest_as_it_is_now(browser, site, monkeypatch):
    """Question 4: after an answer, the answer on top (by whom, when) where the buttons were, the four parts as now;
    said in place however long the answer takes: here past the panel's next asking (5 s), as a loaded machine made it,
    the record ending the entry as the change was written, so that asking took the card and its answer away.
    (Last: it answers the fixture's entry.)"""
    from ergostat.numbers import proposals
    rebase = proposals.rebase                          # (after the change and its acceptance are written)
    monkeypatch.setattr(proposals, "rebase", lambda *a, **kw: (time.sleep(6), rebase(*a, **kw))[1])
    pg = opened(browser, site + "/ergostat.inbox/change/d4e8a7")
    panel(pg, "What you are asked").get_by_role("button", name="Accept the change").click()
    pg.locator("[data-answered]").first.wait_for(timeout=WAIT)          # (said in place as soon as it is answered)
    assert "Approved by you at" in pg.locator("[data-answered]").first.inner_text()
    pg.reload()
    panel(pg, "What you answered").get_by_text("approved by owner").first.wait_for(timeout=WAIT)
    panel(pg, "1  What's off").wait_for(timeout=WAIT)
    assert panel(pg, "What you are asked").count() == 0
    pg.close()
