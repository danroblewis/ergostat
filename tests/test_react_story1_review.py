"""The Story 1 review's fixes on the page, over the "Story 1 at 15 minutes" fixture (tests/fixtures/story1): a diagram
panel sized to its drawing (never below 0.8), the window since the record began when it is younger than an hour, tables
at the page's size with thousands separated, Edit in the head's row, and a materialization's states and items (chips as wide
as their names, counts apart, no wrapped rows, the key not repeated)."""

from __future__ import annotations

import importlib.util
import re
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


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = story1.build(tmp_path_factory.mktemp("story1-page") / "chirp", time.time())
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f'article.panel[aria-label="{title}"]')


def test_a_materialization_s_states_and_items(browser, site):
    pg = opened(browser, site + "/task")
    g = pg.locator(".state-graph .sg-canvas")
    g.wait_for(timeout=WAIT)
    settled(pg)
    cut = pg.evaluate("[...document.querySelectorAll('.state-graph .sg-canvas .stbox')].filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.textContent)")
    assert cut == []                                                               # every name whole
    boxes = pg.evaluate("[...document.querySelectorAll('.state-graph .sg-edge text')].map(t => { const b = t.getBBox(); return [b.x, b.y, b.width, b.height] })")
    assert boxes
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert not (a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]), (a, b)
    items = pg.locator("[data-panel='items'] table")
    items.locator("tbody tr").first.wait_for(timeout=WAIT)
    heads = [h.strip() for h in items.locator("thead th").all_inner_texts()]
    assert "taskArn" not in heads                                                  # the key is the item column already
    tall = pg.evaluate("Math.max(...[...document.querySelectorAll('[data-panel=items] table tbody tr')].map(r => r.getBoundingClientRect().height))")
    assert tall < 48                                                               # one line a row
    assert settled(pg) == []
    pg.close()


def test_a_loop_whose_valve_lowers_its_stock_has_one_minus_on_each_side_of_its_controller(browser, site):
    """Round 3 (engineer 17): v2's events-explained loop had − at both sums and an unsigned controller, which reads as
    positive feedback. The feedback subtracts at r's sum, the valve's outflow at the stock's: its controller is −K. Since
    block-symbols (accepted 2026-12-04, section 4), the − goes before a linear gain only: this loop's controller is an
    AI, f(·), unsigned, and the stock's sum carries the valve's − (the summing junction carries the direction)."""
    pg = opened(browser, site + "/goals/events-explained")
    loop = pg.locator("svg.lr").first
    loop.wait_for(timeout=WAIT)
    settled(pg)
    ctl = loop.locator(".lr-block").first
    assert ctl.get_attribute("data-mark") == "f"
    assert not ctl.locator("text.bd-math").first.text_content().startswith("−")
    assert "−" in loop.locator("text.lr-sign").all_text_contents()
    assert settled(pg) == []
    pg.close()


def test_since_start_says_the_span_its_charts_draw(browser, site):
    """Round 3 (sre 24, engineer 2): "Since start (16m)" drew 07:00 to 13:00, the backfill's own times. The window says
    the span its events' times cover, and how long it was recorded in."""
    pg = opened(browser, site + "/overview")
    when = pg.locator("#when").inner_text()
    assert re.search(r"Since start \(\d+(\.\d)?h, recorded in \d+m\)", when), when
    pg.close()
