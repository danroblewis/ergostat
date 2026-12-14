"""A table (C1) and the panel editor, as the owner reviewed them (2026-11-29): the materialization schema's table is as
wide as its content, each row one line (no column wraps; the widest words cut short with their full text on hover),
its declared values separated, its distributions a strip of bars at the row's height whose hovered bar says its value
and count; and the panel editor, opened on a tall page scrolled down, starts inside the window with its head seen."""

from __future__ import annotations

import pytest

from ergostat import web
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("table-editor") / EXAMPLE)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_the_schema_table_is_one_line_a_row_and_as_wide_as_its_content(browser, site):
    pg = opened(browser, site + "/ticket")
    panel = pg.locator("article.panel[aria-label='Its schema']")
    table = panel.locator("table.general-table")
    table.locator("tr[data-row=state] .mini-hist rect").first.wait_for(timeout=WAIT)
    heads = [t.strip() for t in table.locator("thead th").all_inner_texts()]
    assert "spread" in heads and "how they spread" not in heads          # (its column headed in a word)
    # no column wraps: every row is one line high (the strip of bars at the text's height)
    line = pg.evaluate("parseFloat(getComputedStyle(document.querySelector('table.general-table td')).lineHeight)"
                       " || parseFloat(getComputedStyle(document.querySelector('table.general-table td')).fontSize) * 1.5")
    heights = table.locator("tbody tr").evaluate_all("rs => rs.map((r) => r.getBoundingClientRect().height)")
    assert heights and max(heights) < 2 * line, (heights, line)
    assert table.locator("td").evaluate_all("ds => ds.every((d) => getComputedStyle(d).whiteSpace === 'nowrap')")
    # as wide as its content, not stretched across its panel
    wide = panel.evaluate("p => [p.querySelector('table').getBoundingClientRect().width, p.getBoundingClientRect().width]")
    assert wide[0] < wide[1], wide
    # the declared values separated, never run together; no words under the strip
    values = table.locator("td[data-col=declared] .cell-list")
    if values.count():
        assert " · " in values.first.inner_text()
    assert table.locator(".mini-hist-words").count() == 0
    # a hovered bar says its value and its count
    table.locator("tr[data-row=state] .mini-hist rect").first.hover()
    tip = table.locator("tr[data-row=state] .mini-hist-tip")
    tip.wait_for(timeout=WAIT)
    assert tip.locator(".num").inner_text().strip().isdigit()
    # the cut-short column (the widest words) says its full text on hover
    flexed = table.get_attribute("data-flex")
    if flexed:
        cell = table.locator(f"td[data-col='{flexed}'].cell-flex").first
        assert cell.locator(".cell-cut").count() == 1
    assert settled(pg) == []
    pg.close()


H = 600                               # the window's height, px: the page several of it tall


def test_the_panel_editor_opened_on_a_scrolled_tall_page_starts_inside_the_window(browser, site):
    pg = opened(browser, site + "/ticket")
    pg.set_viewport_size({"width": 1400, "height": H})
    pg.locator("article.panel[aria-label='Its schema'] .mini-hist").first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-table:has(input[type=search])").wait_for(timeout=WAIT)
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)
    # the page's scrolling box (the document, or the page's main area), tall, scrolled down past the schema's top
    scroller = """() => [document.scrollingElement, ...document.querySelectorAll('*')].find((e) => {
        const o = getComputedStyle(e).overflowY;
        return e.scrollHeight > e.clientHeight + 10 && (e === document.scrollingElement || o === 'auto' || o === 'scroll')
          && e.clientHeight > 400; })"""
    assert pg.evaluate(f"({scroller})().scrollHeight") > 1.5 * H                     # a tall page
    schema = pg.locator("article.panel[aria-label='Its schema']")
    schema.scroll_into_view_if_needed()
    pg.evaluate(f"(() => {{ const e = ({scroller})(); e.scrollTop = e.scrollTop + 300; }})()")
    assert pg.evaluate(f"({scroller})().scrollTop") > 0
    schema.hover()
    schema.locator("button[aria-label^='Edit']").first.click()
    editor = pg.locator("[aria-label='Edit panel']")
    editor.wait_for(timeout=WAIT)
    editor.locator(".mini-hist").first.wait_for(timeout=WAIT)              # its preview drawn: the dialog at its height
    box = editor.locator(".dash-editor").bounding_box()
    assert box and box["height"] > H, box                     # taller than the window: what put its head out of reach
    head = editor.locator(".dash-editor h2").first
    hbox = head.bounding_box()
    assert box and box["y"] >= 0, box
    assert hbox and 0 <= hbox["y"] and hbox["y"] + hbox["height"] <= H, hbox
    assert head.is_visible() and pg.evaluate("document.elementFromPoint(%d, %d)?.closest('.dash-editor h2') != null"
                                             % (hbox["x"] + 4, hbox["y"] + hbox["height"] / 2))
    # on the body, not inside a panel or a dashboard's cell that may be moved
    assert editor.evaluate("e => e.parentElement === document.body")
    assert settled(pg) == []
    pg.close()
