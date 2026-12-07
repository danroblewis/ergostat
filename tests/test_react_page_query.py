"""The page's query (the owner, 2026-12-05): every default page shows what it is about as a model query, one line at
its top that grows with its lines; Enter says it, Shift-Enter starts a new line; another value of the page's own scope
goes to that page, anything else to the Query page with it, and Back returns.

It needs Playwright and a Chromium, as the smoke suite (tests/test_react_pages.py) does."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

import pytest

from tests.test_react_pages import ITEM, WAIT, browser, laid, opened, settled, site  # noqa: F401

pytestmark = pytest.mark.slow
BOX = ".page-query .cm-content"


def shown(pg) -> str:
    pg.wait_for_selector(BOX, timeout=WAIT)
    return pg.locator(BOX).inner_text().strip()


def say(pg, text: str) -> None:
    pg.locator(BOX).click()
    pg.keyboard.press("ControlOrMeta+a")
    pg.keyboard.type(text)
    pg.keyboard.press("Escape")                       # (a completion's popup closed: Enter is the box's)
    pg.keyboard.press("Enter")


def test_each_page_shows_its_query_first(browser, site):  # noqa: F811
    for path, want in (("/overview", "$system"), ("/goals", "$system | goals"), ("/goals/inbox-short", "all | goal inbox-short"),
                       (f"/item/{ITEM}", f"all | item {ITEM}")):
        pg = opened(browser, site + path)
        assert shown(pg) == want, path
        # the first thing on the page, before every other panel, the page's other heads too (a hard rule the solver
        # keeps: the query bar is the first of the page's heads)
        laid(pg)
        first = pg.evaluate("() => document.querySelector('.panel-grid > *')?.getAttribute('data-testid')")
        assert first == "page-query", (path, first)
        assert settled(pg) == []
        pg.close()


def test_it_grows_with_its_lines_and_shrinks_back(browser, site):  # noqa: F811
    pg = opened(browser, site + "/overview")
    shown(pg)
    one = pg.locator(".page-query .qe-box").bounding_box()["height"]
    pg.locator(BOX).click()
    pg.keyboard.press("End")
    pg.keyboard.press("Shift+Enter")
    pg.keyboard.type("| goals")
    pg.keyboard.press("Escape")
    assert pg.url.endswith("/overview")                # (Shift-Enter: a new line, not said)
    pg.wait_for_function(f"() => document.querySelector('.page-query .qe-box').getBoundingClientRect().height > {one * 1.5}",
                         timeout=WAIT)
    for _ in range(len("\n| goals")):                 # (the new line taken back, a key at a time)
        pg.keyboard.press("Backspace")
    pg.keyboard.press("Escape")
    pg.wait_for_function(f"() => document.querySelector('.page-query .qe-box').getBoundingClientRect().height === {one}",
                         timeout=WAIT)
    pg.close()


def test_another_item_goes_to_its_page_and_anything_else_to_the_query_page(browser, site):  # noqa: F811
    pg = opened(browser, site + f"/item/{ITEM}")
    shown(pg)
    say(pg, "all | item ticket/2")
    pg.wait_for_function("() => document.querySelector('.page-query .cm-content')?.innerText.trim() === 'all | item ticket/2'",
                         timeout=WAIT)
    assert "/query" not in pg.url and pg.url.rstrip("/").endswith("ticket/2"), pg.url
    pg.goto(site + "/overview")
    shown(pg)
    say(pg, "$system | goals | where state = stuck")
    pg.wait_for_url(re.compile(r".*/query\?"), timeout=WAIT)
    q = {k: v[0] for k, v in parse_qs(urlparse(pg.url).query).items()}
    assert q["q"] == "$system | goals | where state = stuck" and q["source"] == "model"
    pg.go_back()
    pg.wait_for_url(re.compile(r".*/overview$"), timeout=WAIT)
    assert shown(pg) == "$system"
    assert settled(pg) == []
    pg.close()
