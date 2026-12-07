"""The dialog (the Design Bible's B3 with a panel, docs/bible/proposals/dialogs.md, approved 2026-12-04; the rules in
docs/DESIGNING-PAGES.md section 5, *Dialog, page or side panel*): one panel of another page by reference, at the right
edge, in the address as `dialog=`. Each test names the rule its use follows. The resident's chat over the diagrams is
tests/test_react_block_chat.py.

Seeded as tests/test_traces.py's ``driven`` (a relay with two episodes, a program that drains with a run), no AI.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_dialogs.py
"""

from __future__ import annotations

from urllib.parse import quote

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, at_width, browser, laid, opened, settled, unfold_more  # noqa: F401
from tests.test_traces import driven

pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p, _ = driven(tmp_path_factory.mktemp("dialogs"))
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, id: str):
    return pg.locator(f'#main article[data-panel="{id}"]')


def did_cells(pg, id: str):
    """The table's did cells. A table drawn narrow keeps its key columns alone (Design Bible 5.7), and the solver may
    lay this one out narrow (as remembered for the page by an earlier visit): then its frame is held wide, the
    component's own rule at a width, so the cell this test opens is drawn."""
    unfold_more(pg)                                    # (on the page, or folded by the solver)
    panel(pg, id).locator("tbody tr").first.wait_for(timeout=WAIT)
    if panel(pg, id).locator("[data-fit]").count():
        at_width(panel(pg, id), 1000)
    cells = panel(pg, id).locator('a[data-beside="did"]')
    cells.first.wait_for(timeout=WAIT)
    return cells


def sheet_says(pg, text: str = ""):
    """The dialog, once its `did` panel is drawn (saying `text`)."""
    sheet = pg.locator("#dialog")
    sheet.locator('[data-dialog-panel="did"] .panel-body', has_text=text).wait_for(timeout=WAIT)
    return sheet


def shown(pg) -> str:
    """The dialog's value: the page and panel it shows."""
    return pg.locator("#dialog").get_attribute("data-dialog") or ""


def test_rule_3_a_runs_did_cell_opens_what_it_did_beside_while_the_row_goes_to_its_page(browser, site):  # noqa: F811
    """Rule 3 (one panel about one value; the list keeps its scroll): a runs table's `did` cell opens the run page's
    `did` as a dialog, focus on its title and back on the cell; rule 1 (an object): the row goes to the run's page."""
    pg = opened(browser, site + "/agents/drain#its-runs")
    cell = did_cells(pg, "its-runs").first
    assert cell.inner_text() == "line 59"
    cell.click()
    sheet = sheet_says(pg, "line 59")                           # its output, by its rung (a program's)
    assert "/agents/drain" in pg.url and "dialog=" in pg.url and "%23did" in pg.url
    assert sheet.locator("[data-dialog-kind]").inner_text() == "A run of drain"
    assert sheet.locator("[data-dialog-title]").inner_text() == "Did"
    pg.wait_for_function("() => document.activeElement?.dataset.dialogTitle != null", timeout=WAIT)   # focus: its title
    page = sheet.locator("[data-dialog-page]").get_attribute("href")
    assert "ergostat.run/drain/" in page and page.endswith("#did")
    assert sheet.bounding_box()["width"] == pytest.approx(700, abs=2)   # its size (full): half the window
    assert panel(pg, "its-runs").bounding_box()["x"] + panel(pg, "its-runs").bounding_box()["width"] \
        <= sheet.bounding_box()["x"] + 1                             # beside, never over
    sheet.locator("button[aria-label='Close']").click()
    sheet.wait_for(state="hidden", timeout=WAIT)
    # focus back on the cell (the page laid out again as the dialog gave its width back: the same cell, drawn afresh)
    pg.wait_for_function("() => document.activeElement?.dataset.beside === 'did'", timeout=WAIT)
    panel(pg, "its-runs").locator("tbody tr").first.locator("td").nth(4).click()   # the row (its took): its page
    pg.wait_for_url("**/ergostat.run/**", timeout=WAIT)
    assert "dialog=" not in pg.url
    assert settled(pg) == []
    pg.close()


def test_rule_1_cmd_click_on_the_cell_goes_to_the_page(browser, site):  # noqa: F811
    """Rule 5, always a way out: Cmd, Ctrl or Shift click on a cell that opens beside goes to its page instead."""
    pg = opened(browser, site + "/agents/drain#its-runs")
    cell = did_cells(pg, "its-runs").first
    assert "ergostat.run/drain/" in cell.get_attribute("href") and cell.get_attribute("href").endswith("#did")
    with pg.context.expect_page() as other:
        cell.click(modifiers=["Shift"])
    assert "ergostat.run/drain/" in other.value.url and "dialog=" not in other.value.url
    assert pg.locator("#dialog").is_hidden()
    other.value.close()
    pg.close()


def test_the_address_back_closes_refresh_reopens_a_link_opens_it_and_a_second_replaces(browser, site):  # noqa: F811
    """The address (section 4): the first open adds one history entry and a second replaces it, so Back closes it in
    one step; a refresh, and a link shared, open it over the page; × on such a link stays on the page. (A window wide
    enough that the page beside the dialog keeps its wide layout, its history's did cells drawn: at 1400 the page
    beside it is laid out for a medium width, where the solver may draw the table narrow, its key columns alone.)"""
    pg = opened(browser, site + "/agents/relay", width=2600)
    cells = did_cells(pg, "episodes")
    before = pg.evaluate("history.length")
    cells.nth(0).click()
    sheet = sheet_says(pg)
    first = shown(pg)
    assert "ergostat.episode/relay/" in first
    cells.nth(1).click()                                        # a second open: replaces the first
    pg.wait_for_function("v => document.getElementById('dialog')?.dataset.dialog !== v", arg=first, timeout=WAIT)
    second = shown(pg)
    sheet_says(pg)
    assert second and pg.evaluate("history.length") == before + 1
    pg.reload()                                                 # a refresh: open again
    sheet_says(pg)
    assert shown(pg) == second
    shared = pg.url
    pg.go_back()                                                # Back: closed in one step, on the same page
    sheet.wait_for(state="hidden", timeout=WAIT)
    assert pg.url.endswith("/agents/relay") and "dialog=" not in pg.url
    other = opened(browser, shared, width=2600)                 # a link shared: the page with it open over it
    sheet_says(other)
    assert shown(other) == second
    panel(other, "episodes").wait_for(timeout=WAIT)
    other.locator("#dialog button[aria-label='Close']").click()  # ×, the tab's first entry: stays on the page
    other.locator("#dialog").wait_for(state="hidden", timeout=WAIT)
    assert other.url.endswith("/agents/relay") and "dialog=" not in other.url
    assert settled(other) == [] and settled(pg) == []
    other.close()
    pg.close()


def test_a_dialog_that_does_not_resolve_opens_nothing_and_says_so_in_grey(browser, site):  # noqa: F811
    for bad, says in ((quote("/agents/drain#no-such-panel", safe=""), "not on this design's agent page"),
                      (quote("https://example.com/x#did", safe=""), "not one of this page's addresses"),
                      (quote("/nowhere/at/all#did", safe=""), "not a page of one thing")):
        pg = opened(browser, site + f"/agents/relay?dialog={bad}")
        line = pg.locator("#dialog [data-dialog-unresolved]")
        line.wait_for(timeout=WAIT)
        assert says in line.inner_text() and "muted" in line.get_attribute("class")
        assert pg.locator("#dialog [data-dialog-panel]").count() == 0
        unfold_more(pg)                                           # the page under it, whole (each panel, or folded)
        panel(pg, "episodes").wait_for(timeout=WAIT)
        assert settled(pg) == []
        pg.close()


def test_a_dialog_s_address_opened_on_a_phone_sits_under_the_header_once_the_header_has_grown(browser, site):  # noqa: F811
    """A page opened at a dialog's address on a phone draws its dialog before its header has its nav and names: the
    dialog follows the header as it grows, its top at the header's bottom, never over it (it once kept the first
    height, about 60 px too high)."""
    wide = opened(browser, site + "/agents/drain#its-runs")   # (the did cell is a wide window's: its address taken there)
    did_cells(wide, "its-runs").first.click()
    sheet_says(wide, "line 59")
    there = wide.url
    wide.close()
    pg = browser.new_page(viewport={"width": 390, "height": 844})
    pg.goto(there)
    sheet = sheet_says(pg, "line 59")
    pg.wait_for_function("""() => { const d = document.querySelector('#dialog.dialog-full'), h = document.querySelector('header.bar');
        return d && h && Math.abs(d.getBoundingClientRect().top - h.getBoundingClientRect().bottom) <= 2; }""", timeout=WAIT)
    box, head = sheet.bounding_box(), pg.locator("header.bar").bounding_box()
    assert box["x"] == 0 and box["width"] == pytest.approx(390, abs=1)
    assert box["y"] == pytest.approx(head["y"] + head["height"], abs=2)
    pg.close()


def test_on_a_phone_the_dialog_takes_the_whole_width_under_the_header(browser, site):  # noqa: F811
    # (a phone's runs table keeps its key columns, 63a4bb805, so the did cell is a wider window's: opened there, the
    # window then narrowed to a phone's)
    pg = browser.new_page(viewport={"width": 1400, "height": 844})
    pg.goto(site + "/agents/drain#its-runs")
    did_cells(pg, "its-runs").first.click()
    sheet_says(pg, "line 59")
    pg.set_viewport_size({"width": 390, "height": 844})
    sheet = sheet_says(pg, "line 59")
    pg.wait_for_function("() => document.querySelector('#dialog.dialog-full')?.getBoundingClientRect().width <= 391",
                         timeout=WAIT)                         # (laid out again at a phone's width: the whole width)
    box = sheet.bounding_box()
    head = pg.locator("header.bar").bounding_box()
    assert box["x"] == 0 and box["width"] == pytest.approx(390, abs=1)
    assert box["y"] == pytest.approx(head["y"] + head["height"], abs=2)
    assert pg.evaluate("document.documentElement.scrollWidth") <= 390          # no sideways scroll
    pg.wait_for_function("() => document.activeElement?.dataset.dialogTitle != null", timeout=WAIT)   # its title
    pg.go_back()
    sheet.wait_for(state="hidden", timeout=WAIT)
    pg.close()
