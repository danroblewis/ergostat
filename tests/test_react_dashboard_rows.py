"""A dashboard's rows edited where they are drawn (EditableDashboard): while editing, a panel dragged onto a row's
heading goes into that row and one dragged above everything out of it; Add row puts a titled row at the end, renamed in
its heading; a row's handle moves it with its panels; its marker folds it, saved as its collapsed:. Save writes each row
holding its panels, as the YAML declares one (spec/dashboards.py ROW_KEYS)."""

from __future__ import annotations

import pytest
import yaml

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled  # noqa: F401

pytestmark = pytest.mark.slow

BOARD = """
dashboards:
  desk:
    title: The desk
    nav: Desk
    panels:
      - {panel: document, title: Alpha, size: m, draw: {text: The first.}}
      - row: Inside
        panels:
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


def _desk(p) -> list:
    return yaml.safe_load(p.model.path.read_text())["dashboards"]["desk"]["panels"]


def _drag(pg, grip, to_x: float, to_y: float):
    g = grip.bounding_box()
    pg.mouse.move(g["x"] + g["width"] / 2, g["y"] + g["height"] / 2)
    pg.mouse.down()
    pg.mouse.move(to_x, to_y, steps=8)
    pg.locator(".dash-drop").wait_for(timeout=WAIT)                    # where it would go: a hairline in the accent
    pg.mouse.up()


def test_a_row_is_drawn_with_its_panels_and_a_panel_dragged_into_it_is_saved_there(browser, desk):
    p, url = desk
    pg = opened(browser, url + "/desk")
    row = pg.locator("section.dash-row[aria-label='Inside']")
    row.locator("article.panel[aria-label='Beta']").wait_for(timeout=WAIT)
    assert row.locator("h2.dash-row-title").inner_text() == "Inside"
    assert row.locator("article.panel").count() == 1                   # Alpha above it, Gamma after it: in no row
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)
    head = pg.locator("section.dash-row[data-row] > .dash-row-head").first.bounding_box()
    _drag(pg, pg.get_by_role("button", name="Arrange Gamma"), head["x"] + head["width"] / 2, head["y"] + head["height"] / 2)
    row = pg.locator("section.dash-row[data-row]")
    assert row.locator("article.panel").evaluate_all("xs => xs.map(x => x.getAttribute('aria-label'))") == ["Beta", "Gamma"]
    alpha = pg.locator("article.panel[aria-label='Alpha']").bounding_box()       # Beta above everything: out of the row
    _drag(pg, pg.get_by_role("button", name="Arrange Beta"), alpha["x"] + 20, alpha["y"] - 30)
    assert row.locator("article.panel").evaluate_all("xs => xs.map(x => x.getAttribute('aria-label'))") == ["Gamma"]
    pg.get_by_role("button", name="Add row").click()                   # a new row at the end, named where it is
    title = pg.get_by_role("textbox", name="Row title").last
    title.fill("Later")
    pg.locator("section.dash-row[data-row] button.dash-row-fold").first.click()   # folded while editing: saved so
    pg.locator("button[data-save=one]").click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)
    got = _desk(p)
    assert [x.get("title") or x.get("row") for x in got] == ["Beta", "Alpha", "Inside", "Later"]
    assert got[2] == {"row": "Inside", "collapsed": True,
                      "panels": [{"panel": "document", "title": "Gamma", "size": "s", "draw": {"text": "The third."}}]}
    assert got[3] == {"row": "Later", "panels": []}
    pg.reload()
    fold = pg.locator("section.dash-row[aria-label='Inside'] button.dash-row-fold")
    fold.wait_for(timeout=WAIT)
    assert fold.get_attribute("aria-expanded") == "false"              # collapsed: until this viewer opens it
    fold.click()
    pg.locator("section.dash-row[aria-label='Inside'] article.panel[aria-label='Gamma']").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


REPEATED = """
dashboards:
  copies:
    title: Copies
    nav: Copies
    panels:
      - row: "Copy {said}"
        repeat: {by: {sql: "select 'a' as id, 'first' as said union all select 'b', 'second'"}}
        panels:
          - {panel: table, title: Its own, query: {sql: "select :row as id, :said as said"}}
"""


def test_each_copy_of_a_repeated_row_answers_for_its_own_row(browser, tmp_path):
    p = project_with_items(tmp_path / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + REPEATED)
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + "/copies")
        for row, said in (("a", "first"), ("b", "second")):
            copy = pg.locator(f"section.dash-row[aria-label='Copy {said}']")        # titled from its row's columns
            cells = copy.locator("article.panel[aria-label='Its own'] tbody tr td")
            cells.first.wait_for(timeout=WAIT)
            assert cells.all_inner_texts()[:2] == [row, said]                     # $row and its column, its own
        assert pg.locator("section.dash-row").count() == 2
        assert settled(pg) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()


def test_a_rows_handle_moves_it_with_its_panels(browser, desk):
    p, url = desk
    pg = opened(browser, url + "/desk")
    pg.locator("article.panel[aria-label='Beta']").wait_for(timeout=WAIT)
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)
    grip = pg.get_by_role("button", name="Arrange row Inside")
    grip.focus()
    pg.keyboard.press("ArrowUp")                                       # before Alpha, Beta with it
    order = pg.locator(".dash-arrange article.panel").evaluate_all("xs => xs.map(x => x.getAttribute('aria-label'))")
    assert order == ["Beta", "Alpha", "Gamma"]
    alpha = pg.locator("article.panel[aria-label='Gamma']").bounding_box()
    _drag(pg, grip, alpha["x"] + 10, alpha["y"] + alpha["height"] + 60)       # below everything: last
    order = pg.locator(".dash-arrange article.panel").evaluate_all("xs => xs.map(x => x.getAttribute('aria-label'))")
    assert order == ["Alpha", "Gamma", "Beta"]
    pg.locator("button[data-save=one]").click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)
    got = _desk(p)
    assert [x.get("title") or x.get("row") for x in got] == ["Alpha", "Gamma", "Inside"]
    assert [x["title"] for x in got[2]["panels"]] == ["Beta"]
    assert settled(pg) == []
    pg.close()
