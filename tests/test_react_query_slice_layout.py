"""A bare slice on the dashboard's grid (docs/stories/11-the-whole-slice-on-the-query-page.md, *Laid out on the
dashboard grid*; the owner, 2026-12-04): its sections laid out by the page solver, as every page is (the owner,
2026-12-06: "i think we should just always use the solver": no arrangement by hand, nothing to reset); Keep as a
dashboard puts the sections, as laid out, on a new dashboard below, saved in the new form; a section's handle, while a
dashboard is open below, puts that section there.

It needs Playwright and a Chromium, as the smoke suite (tests/test_react_pages.py) does."""

from __future__ import annotations

from urllib.parse import quote

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled  # noqa: F401

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                                   reason="the React page is not built")]

BOARD = """
dashboards:
  desk:
    title: The desk
    panels:
      - {panel: document, title: Alpha, size: m, draw: {text: The first.}}
"""


@pytest.fixture
def site(tmp_path):
    p = project_with_items(tmp_path / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def laid(pg) -> dict[str, dict]:
    """Each drawn section's place: its width word, and its box on the page."""
    return {x["key"]: x for x in pg.locator(".slice-grid > .slice-section:not([hidden])").evaluate_all(
        """ss => ss.map(s => { const r = s.getBoundingClientRect();
             return {key: s.dataset.key, size: s.dataset.size, x: r.x, y: r.y, w: r.width}; })""")}


def unfolded(pg):
    """The sections the solver folded under "More in this slice" opened (one gesture away), once it has laid out."""
    pg.get_by_test_id("slice-solved").wait_for(state="attached", timeout=WAIT)
    pg.evaluate("() => document.querySelectorAll(\"[data-testid='slice-more']\").forEach((d) => { d.open = true; })")


def slice_page(browser, url: str, q: str = "all", extra: str = ""):
    pg = opened(browser, f"{url}/query?q={quote(q)}{extra}")
    unfolded(pg)
    pg.locator(".slice-section:not([hidden])[data-section='parts'] .panel-kind-table tbody tr").first.wait_for(timeout=WAIT)
    pg.wait_for_function("() => !!document.querySelector(\"[data-testid='slice-times']\")?.dataset.allMs",
                         timeout=WAIT)
    return pg


def steady(pg, ms: int = 600) -> list[str]:
    """The slice's drawn order once it holds still: the solver lays the slice out again as the drawings' measured sizes
    arrive (SliceView's solved, over its measures), later on a loaded machine; a gesture or an order read before then
    races it (the drag test failed only under -n 4, its order read before the slice held still)."""
    read = lambda: pg.locator(".slice-grid > .slice-section:not([hidden])").evaluate_all(  # noqa: E731
        "ss => ss.map(s => [s.dataset.key, Math.round(s.getBoundingClientRect().y)])")
    last, waited = read(), 0
    while waited < WAIT:
        pg.wait_for_timeout(ms)
        waited += ms
        now = read()
        if now == last:
            return [k for k, _ in now]
        last = now
    return [k for k, _ in last]


def word(size: str) -> str:
    """A drawn section's span (c1 to c12) in the YAML's width words, as Keep as a dashboard writes it."""
    n = int(size[1:])
    return "s" if n <= 4 else "m" if n <= 6 else "l" if n <= 9 else "full"


def test_the_slice_is_laid_out_by_the_solver_and_nothing_is_arranged_by_hand(browser, site):
    _, url = site
    pg = slice_page(browser, url)
    pg.get_by_test_id("slice-solved").wait_for(state="attached", timeout=WAIT)        # (its data: data-drawn of data-sections, data-ms ...)
    got = laid(pg)
    assert got and all(v["size"].startswith("c") and 1 <= int(v["size"][1:]) <= 12 for v in got.values()), got
    # every section with something to draw is on the grid or folded under "More in this slice", the diagrams wide
    assert {"dynamics", "parts", "events"} <= set(got), got
    assert int(got["dynamics"]["size"][1:]) >= 6, got
    assert pg.get_by_role("button", name="Reset layout").count() == 0
    assert pg.locator(".slice-grid .dash-edge").count() == 0                  # no edges to resize by
    assert settled(pg) == []
    pg.close()


def test_a_sections_handle_puts_it_on_the_dashboard_below_when_let_go_there(browser, site):
    _, url = site
    pg = slice_page(browser, url, extra="&canvas=dashboard:desk")
    canvas = pg.get_by_test_id("canvas")
    alpha = canvas.locator(".panel[aria-label='Alpha']")
    alpha.wait_for(timeout=WAIT)
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)
    before = steady(pg)
    handle = pg.locator(".slice-section:not([hidden])[data-key='parts'] [data-testid='section-handle']")
    handle.scroll_into_view_if_needed()
    h = handle.bounding_box()
    pg.mouse.move(h["x"] + h["width"] / 2, h["y"] + h["height"] / 2)
    pg.mouse.down()
    alpha.scroll_into_view_if_needed()
    r = alpha.bounding_box()
    pg.mouse.move(r["x"] + r["width"] * 0.8, r["y"] + r["height"] / 2, steps=12)
    pg.mouse.up()
    canvas.locator(".panel[aria-label='Everything: its parts']").wait_for(timeout=WAIT)
    # and the slice's grid is as it was
    assert pg.locator(".slice-grid > .slice-section:not([hidden])").evaluate_all("ss => ss.map(s => s.dataset.key)") == before
    assert settled(pg) == []
    pg.close()
