"""The panel editor's "How it is drawn" (the Design Bible 5.4 step 4): a form of the kind's declared draw: options (GET
/api/panel-kinds), a diagram's those of the view its model query draws. On a Dynamics, a Blocks (as control) and a
Process panel: one option changed, the preview drawn so, the panel saved, and the model's YAML holding it."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401  (browser: the module's fixture)

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ROOT = Path(__file__).resolve().parent
BOARD = """
dashboards:
  pics:
    title: Three drawings
    panels:
      - panel: diagram
        title: Its dynamics
        query: {model: "chirp | as dynamics"}
        size: full
      - panel: diagram
        title: Its control
        query: {model: "chirp | goal pending-short | as control"}
        size: full
      - panel: diagram
        title: Its process
        query: {model: "chirp | projection task | as process"}
        size: full
"""


@pytest.fixture
def site(tmp_path):
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    (d / "ergostat.yaml").write_text((d / "ergostat.yaml").read_text() + BOARD)
    p = Project(mdl.load(d))
    p.events.add("task.arrived", item="task/1", source="ec2-feed", data={})
    p.events.add("task.started", item="task/1", source="starter", data={})
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def edited(pg, title: str):
    """The editor opened on the panel titled so, on the dashboard being edited."""
    pg.locator(f"article.panel[aria-label='{title}'] button[aria-label^='Edit']").first.click()
    editor = pg.locator("[aria-label='Edit panel']")
    editor.locator("section[aria-label='How it is drawn']").wait_for(timeout=WAIT)
    return editor, editor.locator("section[aria-label='The panel as it will draw']")


def test_each_view_s_draw_options_are_a_form_and_what_is_chosen_is_drawn_and_saved(browser, site):
    p, url = site
    pg = opened(browser, url + "/pics")
    pg.locator("article.panel[aria-label='Its dynamics'] .node.k-stock").first.wait_for(timeout=WAIT)
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)

    editor, preview = edited(pg, "Its dynamics")                     # Dynamics: its own options, none of Blocks'
    form = editor.locator("section[aria-label='How it is drawn']")
    assert form.locator("[data-draw=levels-only]").count() == 1 and form.locator("[data-draw=values]").count() == 0
    assert form.locator("[data-draw=layout] option").all_text_contents()[1:] == ["chain", "snake"]
    preview.locator(".sd-valve").first.wait_for(timeout=WAIT)
    form.locator("[data-draw=levels-only] input[type=checkbox]").check()
    pg.wait_for_function("() => !document.querySelector(\"[aria-label='The panel as it will draw'] .sd-valve\")"
                         " && document.querySelector(\"[aria-label='The panel as it will draw'] .node.k-stock\")", timeout=WAIT)
    editor.get_by_role("button", name="Save panel").click()

    editor, preview = edited(pg, "Its control")                      # Blocks (as control): a select of its layouts
    form = editor.locator("section[aria-label='How it is drawn']")
    assert form.locator("[data-draw=levels-only]").count() == 0 and form.locator("[data-draw=live]").count() == 1
    assert form.locator("[data-draw=layout] option").all_text_contents()[1:] == ["row", "system"]
    form.locator("[data-draw=layout] select").select_option("row")
    preview.locator("svg.lr").first.wait_for(timeout=WAIT)          # each goal's loop as one textbook row
    editor.get_by_role("button", name="Save panel").click()

    editor, preview = edited(pg, "Its process")                      # Process: the map on its column grid
    form = editor.locator("section[aria-label='How it is drawn']")
    assert form.locator("[data-draw=times] option").all_text_contents()[1:] == ["none", "median", "p90"]
    assert preview.locator(".pm-grid").count() == 0
    form.locator("[data-draw=counts] input[type=checkbox]").check()
    preview.locator(".pm-grid").first.wait_for(timeout=WAIT)
    editor.get_by_role("button", name="Save panel").click()

    pg.get_by_role("button", name="Save", exact=True).click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)
    text = p.model.path.read_text().split("dashboards:")[1]
    assert '"levels-only": true' in text and '"layout": "row"' in text and '"counts": true' in text
    assert mdl.load(p.model.path.parent)                              # and the model still loads, as saved
    assert settled(pg) == []
    pg.close()
