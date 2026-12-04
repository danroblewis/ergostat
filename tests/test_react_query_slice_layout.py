"""A bare slice on the dashboard's grid (docs/stories/11-the-whole-slice-on-the-query-page.md, *Laid out on the
dashboard grid*; the owner, 2026-12-04): its sections laid out at first by what each draws (two tables side by side),
moved by their handles and resized by their edges at any time, the arrangement remembered in the browser by the
query's shape and forgotten by Reset layout; Keep as a dashboard puts the sections, as arranged, on a new dashboard
below, saved in the new form; a section's handle, while a dashboard is open below, puts that section there.

It needs Playwright and a Chromium, as the smoke suite (tests/test_react_pages.py) does."""

from __future__ import annotations

from urllib.parse import quote

import pytest
import yaml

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


def slice_page(browser, url: str, q: str = "all", extra: str = ""):
    pg = opened(browser, f"{url}/query?q={quote(q)}{extra}")
    pg.locator(".slice-section[data-section='parts'] .panel-kind-table tbody tr").first.wait_for(timeout=WAIT)
    pg.wait_for_function("() => /all \\d+ ms/.test(document.querySelector(\"[data-testid='slice-times']\")?.innerText || '')",
                         timeout=WAIT)
    return pg


def test_the_first_layout_puts_two_tables_side_by_side_and_the_diagrams_wide(browser, site):
    _, url = site
    pg = slice_page(browser, url)
    got = laid(pg)
    assert got["dynamics"]["size"] in ("full", "m")
    # tables, series and logs at half width (a small one a third), two of them side by side on one row
    flat = [v for k, v in got.items() if k not in ("dynamics", "control", "process")]
    pairs = [(a, b) for a in flat for b in flat if a is not b and abs(a["y"] - b["y"]) < 2 and b["x"] >= a["x"] + a["w"] - 1]
    assert any(a["key"] in ("parts", "events", "runs") and b["key"] in ("parts", "events", "runs") for a, b in pairs), got
    assert all(v["size"] in ("s", "m", "l") for v in flat if any(v in pr for pr in pairs)), got
    assert pg.get_by_role("button", name="Reset layout").count() == 0     # nothing to forget yet
    assert settled(pg) == []
    pg.close()


def test_a_resize_is_remembered_across_a_reload_and_reset_restores_the_first(browser, site):
    _, url = site
    pg = slice_page(browser, url)
    first = laid(pg)
    parts = pg.locator(".slice-section[data-key='parts']")
    parts.scroll_into_view_if_needed()
    parts.hover()
    edge = parts.locator(".dash-edge-x").bounding_box()
    grid = pg.get_by_test_id("slice-grid").bounding_box()
    y = edge["y"] + 60
    pg.mouse.move(edge["x"] + edge["width"] / 2, y)
    pg.mouse.down()
    box = parts.bounding_box()
    pg.mouse.move(box["x"] + grid["width"] / 3, y, steps=8)                  # its right edge to a third of the grid
    pg.mouse.up()
    assert first["parts"]["size"] != "s"
    pg.wait_for_function("() => document.querySelector(\".slice-section[data-key='parts']\")?.dataset.size === 's'",
                         timeout=WAIT)
    pg.get_by_role("button", name="Reset layout").wait_for(timeout=WAIT)
    pg.reload()
    pg.locator(".slice-section[data-key='parts'][data-size='s']").wait_for(timeout=WAIT)   # remembered, by its shape
    pg.get_by_role("button", name="Reset layout").click()
    pg.wait_for_function("() => document.querySelector(\".slice-section[data-key='parts']\")?.dataset.size === "
                         f"'{first['parts']['size']}'", timeout=WAIT)
    assert pg.get_by_role("button", name="Reset layout").count() == 0
    pg.reload()
    slice_page_ready = pg.locator(".slice-section[data-key='parts']")
    slice_page_ready.wait_for(timeout=WAIT)
    pg.wait_for_timeout(1000)
    assert slice_page_ready.get_attribute("data-size") == first["parts"]["size"]
    assert settled(pg) == []
    pg.close()


def test_a_sections_handle_moves_it_on_the_grid(browser, site):
    _, url = site
    pg = slice_page(browser, url)
    order = pg.locator(".slice-grid > .slice-section:not([hidden])").evaluate_all("ss => ss.map(s => s.dataset.key)")
    assert order[-2:] == ["events", "runs"], order
    events = pg.locator(".slice-section[data-key='events']")
    events.scroll_into_view_if_needed()
    target = events.bounding_box()
    handle = pg.locator(".slice-section[data-key='runs'] [data-testid='section-handle']")
    h = handle.bounding_box()
    pg.mouse.move(h["x"] + h["width"] / 2, h["y"] + h["height"] / 2)
    pg.mouse.down()
    pg.mouse.move(target["x"] + 20, target["y"] + 40, steps=10)
    assert pg.locator(".slice-grid .dash-drop").count() == 1           # the hairline where it would go
    pg.mouse.up()
    pg.wait_for_function("() => [...document.querySelectorAll('.slice-grid > .slice-section:not([hidden])')]"
                         ".map(s => s.dataset.key).slice(-2).join() === 'runs,events'", timeout=WAIT)
    pg.reload()                                                          # remembered
    pg.wait_for_function("() => [...document.querySelectorAll('.slice-grid > .slice-section:not([hidden])')]"
                         ".map(s => s.dataset.key).slice(-2).join() === 'runs,events'", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_keep_as_a_dashboard_writes_the_sections_as_arranged(browser, site):
    p, url = site
    pg = slice_page(browser, url)
    arranged = list(laid(pg).values())
    keep = pg.get_by_test_id("keep-slice")
    keep.get_by_role("button", name="Keep as a dashboard").click()
    canvas = pg.get_by_test_id("canvas")
    canvas.locator("article.panel[aria-label='Everything: its parts']").wait_for(timeout=WAIT)
    canvas.get_by_label("Its name").fill("whole-slice")
    canvas.locator("button[data-save=one]").click()
    # saved, the canvas then on it, by its name
    canvas.get_by_label("Dashboard").locator("option[value='dashboard:whole-slice']").wait_for(state="attached", timeout=WAIT)
    saved = yaml.safe_load(p.model.path.read_text())["dashboards"]["whole-slice"]["panels"]
    assert len(saved) == len(arranged)
    assert [s.get("size", "").split("-")[0] for s in saved] == [a["size"] for a in arranged]          # in its order, at its sizes
    assert all("name" in s and "panel" not in s and s["query"]["model"].rstrip().split("|")[-1].strip().startswith("as ")
               for s in saved), saved                                                   # the new form: name:, an as
    assert settled(pg) == []
    pg.close()


def test_a_sections_handle_puts_it_on_the_dashboard_below_when_let_go_there(browser, site):
    _, url = site
    pg = slice_page(browser, url, extra="&canvas=dashboard:desk")
    canvas = pg.get_by_test_id("canvas")
    alpha = canvas.locator(".panel[aria-label='Alpha']")
    alpha.wait_for(timeout=WAIT)
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)
    handle = pg.locator(".slice-section[data-key='parts'] [data-testid='section-handle']")
    handle.scroll_into_view_if_needed()
    h = handle.bounding_box()
    pg.mouse.move(h["x"] + h["width"] / 2, h["y"] + h["height"] / 2)
    pg.mouse.down()
    alpha.scroll_into_view_if_needed()
    r = alpha.bounding_box()
    pg.mouse.move(r["x"] + r["width"] * 0.8, r["y"] + r["height"] / 2, steps=12)
    pg.mouse.up()
    canvas.locator(".panel[aria-label='Everything: its parts']").wait_for(timeout=WAIT)
    # and it stayed where it was on the slice's grid
    assert pg.locator(".slice-grid > .slice-section:not([hidden])").first.get_attribute("data-key") == "dynamics"
    assert settled(pg) == []
    pg.close()
