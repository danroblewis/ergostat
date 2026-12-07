"""The page model's band layout drawn (docs/solver/proposals/bands.md; behind localStorage ergostat.solver.layout =
"bands", off by default): the page's sections in bands, each band a row of the 12 columns, each side its panels
stacked, no two overlapping; on a narrow screen a band's sides are stacked.

It needs Playwright, a Chromium and the solver extra (z3-solver)."""

from __future__ import annotations

from urllib.parse import quote

import pytest

from ergostat import web
from tests.test_react_pages import EXAMPLE, browser, project_with_items  # noqa: F401

pytest.importorskip("z3")
pytestmark = [pytest.mark.slow, pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                                   reason="the React page is not built")]


@pytest.fixture
def site(tmp_path):
    p = project_with_items(tmp_path / EXAMPLE)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def boxes(browser, url: str, width: int, height: int):
    ctx = browser.new_context(viewport={"width": width, "height": height})
    ctx.add_init_script("try { localStorage.setItem('ergostat.solver.layout', 'bands'); } catch (e) {}")
    pg = ctx.new_page()
    errs: list[str] = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(f"{url}/query?q={quote('all')}", wait_until="load")
    pg.wait_for_selector("[data-testid=slice-grid][data-layout=bands] > .slice-section[data-band]", timeout=240_000)
    pg.wait_for_timeout(1500)
    got = pg.locator("[data-testid=slice-grid] > .slice-section[data-band]:not([hidden])").evaluate_all(
        """ss => ss.map(s => { const r = s.getBoundingClientRect();
             return {key: s.dataset.key, band: +s.dataset.band, x: r.x, y: r.y, w: r.width, h: r.height}; })""")
    sides = [g["w"] for g in got]
    ctx.close()
    return got, sides, errs


def test_the_page_is_drawn_in_bands_when_switched(browser, site):
    got, sides, errs = boxes(browser, site, 1400, 900)
    assert got and not errs
    # (a band starts under every panel of the bands before it)
    for a in got:
        for b in got:
            if b["band"] > a["band"]:
                assert b["y"] >= a["y"] + a["h"] - 1, (a, b)
    for i, a in enumerate(got):
        for b in got[i + 1:]:
            assert (a["x"] + a["w"] <= b["x"] + 1 or b["x"] + b["w"] <= a["x"] + 1 or a["y"] + a["h"] <= b["y"] + 1
                    or b["y"] + b["h"] <= a["y"] + 1), (a, b)


def test_a_narrow_screen_stacks_the_bands_sides(browser, site):
    got, sides, errs = boxes(browser, site, 390, 844)
    assert got and not errs
    assert all(w > 300 for w in sides)                 # (every panel the page's width: the sidebars in the stack)
