"""The owner (2026-12-01): with many materializations the nav bar's tabs ran off the right of the page. They scroll
sideways in their own row instead, and a menu or the +'s words among them is never clipped by it."""

from __future__ import annotations

import pytest

from ergostat import model as mdl, web
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened  # noqa: F401  (browser: the module's fixture)

pytestmark = pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                reason="the React page is not built")

NAMES = [f"materialization-number-{n}" for n in range(24)]


@pytest.fixture
def site(tmp_path):
    (tmp_path / "ergostat.yaml").write_text("name: chirp\nmaterializations:\n" + "".join(
        f"  {n}:\n    query: key.startswith('{n}/')\n    fields:\n      state: {{values: [a, b]}}\n"
        f"    events:\n      moved:\n        when: true\n        state: data.state\n" for n in NAMES))
    server, url = web.serve(Project(mdl.load(tmp_path)), 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_many_materializations_scroll_in_the_nav_bar_never_the_page(browser, site):
    pg = opened(browser, site + "/")
    pg.set_viewport_size({"width": 1280, "height": 800})
    pg.wait_for_selector("#nav a", timeout=WAIT)
    assert pg.evaluate("document.documentElement.scrollWidth") <= 1280
    nav = pg.evaluate("(() => { const n = document.querySelector('#nav'); return [n.scrollWidth, n.clientWidth]; })()")
    assert nav[0] > nav[1], "the tabs scroll in their row"
    last = pg.locator("#nav a", has_text=NAMES[-1])
    last.scroll_into_view_if_needed()
    assert last.is_visible() and last.bounding_box()["x"] + last.bounding_box()["width"] <= 1280
    pg.locator("#nav .menu-btn").first.click()                     # "ergostat ▾": below its button, whole
    pop = pg.locator("#nav .menu-pop:not([hidden])")
    pop.wait_for(timeout=WAIT)
    box = pop.bounding_box()
    assert box["height"] > 100 and box["y"] >= pg.locator("#nav").bounding_box()["y"] + 30
    hit = pg.evaluate(f"document.elementFromPoint({box['x'] + 20}, {box['y'] + box['height'] - 10})?.closest('.menu-pop') != null")
    assert hit, "the menu is drawn above the page, not clipped by the nav bar's row"
    pg.close()
