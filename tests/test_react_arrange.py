"""A dashboard arranged where it is drawn (SPEC §4f, *Editing in place*): while editing, a panel's handle in its title
row drags it before another (the place it goes a hairline in the accent), its right edge drags it to the grid's widths
and its bottom edge to its heights, and the handle takes the keyboard (arrows move it, shift and arrows resize it).
Save writes the order and the sizes into the dashboard's YAML as the panel editor would; Cancel forgets them. Outside
editing the page is laid out by the solver, the YAML's order and sizes its preferences (invariant 14): so what is
checked after Save is the YAML, and the page drawn again with every panel on it."""

from __future__ import annotations

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, WAIT, browser, laid, opened, project_with_items, settled  # noqa: F401

pytestmark = pytest.mark.slow

BOARD = """
dashboards:
  desk:
    title: The desk
    nav: Desk
    panels:
      - {panel: document, title: Alpha, size: m, draw: {text: The first.}}
      - {panel: document, title: Beta, size: m, draw: {text: The second.}}
      - {panel: document, title: Gamma, size: s, draw: {text: The third.}}
"""


@pytest.fixture
def desk(tmp_path):
    p = project_with_items(tmp_path / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def _titles(pg) -> list[str]:
    return pg.locator(".panel .panel-title").all_inner_texts()


def _open(pg):
    laid(pg)
    pg.wait_for_function("() => document.querySelectorAll('.panel .panel-title').length === 3", timeout=WAIT)
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)


def _save(pg):
    pg.locator("button[data-save=one]").click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)


def _panel(pg, title: str):
    return pg.locator(f".panel[aria-label='{title}']")


def _desk(p) -> str:
    return p.model.path.read_text().split("  desk:\n")[1]


def test_panels_are_dragged_before_another_and_widened_then_saved(browser, desk):
    p, url = desk
    pg = opened(browser, url + "/desk")
    _open(pg)
    assert pg.locator(".dash-arrange.is-editing .dash-grab").count() == 3
    grip = pg.get_by_role("button", name="Arrange Gamma").bounding_box()
    alpha = _panel(pg, "Alpha").bounding_box()
    pg.mouse.move(grip["x"] + grip["width"] / 2, grip["y"] + grip["height"] / 2)
    pg.mouse.down()
    pg.mouse.move(alpha["x"] + 20, alpha["y"] + alpha["height"] / 2, steps=8)
    line = pg.locator(".dash-drop")
    line.wait_for(timeout=WAIT)                                        # where it would go: a hairline
    box = line.bounding_box()
    assert abs(box["x"] - alpha["x"]) < 40 and box["height"] > alpha["height"] / 2
    pg.mouse.up()
    assert _titles(pg) == ["Gamma", "Alpha", "Beta"]
    assert line.count() == 0
    edge = _panel(pg, "Beta").locator(".dash-edge-x").bounding_box()  # Beta's right edge, out to the page's right
    grid = pg.locator(".panel-grid").bounding_box()
    pg.mouse.move(edge["x"] + edge["width"] / 2, edge["y"] + edge["height"] / 2)
    pg.mouse.down()
    pg.mouse.move(grid["x"] + grid["width"] - 4, edge["y"] + edge["height"] / 2, steps=8)
    pg.mouse.up()
    assert "panel-full" in _panel(pg, "Beta").get_attribute("class")
    _save(pg)
    block = _desk(p)
    lines = [x for x in block.splitlines() if x.startswith("      - ")]
    assert ['"Gamma"' in lines[0], '"Alpha"' in lines[1], '"Beta"' in lines[2]] == [True, True, True]
    assert '"size": "full"' in lines[2] and '"size": "s"' in lines[0]
    pg.reload()
    laid(pg)                                                           # (laid out by the solver: the YAML a preference)
    pg.wait_for_function("() => document.querySelectorAll('.panel .panel-title').length === 3", timeout=WAIT)
    assert sorted(_titles(pg)) == ["Alpha", "Beta", "Gamma"]
    assert pg.locator(".dash-grab").count() == 0                       # no handles but while editing
    assert settled(pg) == []
    pg.close()


def test_the_keyboard_moves_and_resizes_a_panel_and_cancel_forgets_it(browser, desk):
    p, url = desk
    before = p.model.path.read_text()
    pg = opened(browser, url + "/desk")
    _open(pg)
    beta = pg.get_by_role("button", name="Arrange Beta")
    beta.focus()
    pg.keyboard.press("ArrowRight")                                    # later
    assert _titles(pg) == ["Alpha", "Gamma", "Beta"]
    assert pg.evaluate("() => document.activeElement?.getAttribute('aria-label')") == "Arrange Beta"   # still on it
    pg.keyboard.press("Shift+ArrowLeft")                               # narrower: m to s
    assert "panel-s" in _panel(pg, "Beta").get_attribute("class")
    pg.get_by_role("button", name="Cancel").click()                    # forgotten
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)
    laid(pg)
    assert sorted(_titles(pg)) == ["Alpha", "Beta", "Gamma"] and p.model.path.read_text() == before
    _open(pg)
    pg.get_by_role("button", name="Arrange Gamma").focus()
    pg.keyboard.press("ArrowUp")                                       # earlier, twice: first
    pg.keyboard.press("ArrowLeft")
    pg.keyboard.press("Shift+ArrowRight")                              # wider: s to m, then l
    pg.keyboard.press("Shift+ArrowRight")
    pg.keyboard.press("Shift+ArrowDown")                               # taller
    assert _titles(pg) == ["Gamma", "Alpha", "Beta"]
    assert "Gamma: two thirds, taller" in pg.locator(".dash-arrange [aria-live]").inner_text()
    _save(pg)
    lines = [x for x in _desk(p).splitlines() if x.startswith("      - ")]
    assert '"Gamma"' in lines[0] and '"size": "l-tall"' in lines[0]
    pg.reload()
    laid(pg)                                                           # (laid out by the solver: the YAML a preference)
    pg.wait_for_function("() => document.querySelectorAll('.panel .panel-title').length === 3", timeout=WAIT)
    assert sorted(_titles(pg)) == ["Alpha", "Beta", "Gamma"]
    assert settled(pg) == []
    pg.close()
