"""A component's query in the panel editor (the Design Bible 5.4 step 3): every component kind's `query:` is edited in
the form, as a diagram's model query is: a source (the model query first, SQL, PromQL, events) and its text in that
source's editor, the answer's shape and first rows beneath it, saved into the model's YAML. And changing a panel's
kind keeps its query and the `draw:` options the new kind takes, the rest given back on changing back."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened  # noqa: F401  (browser: the module's fixture)

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ROOT = Path(__file__).resolve().parent
BOARD = """
dashboards:
  pics:
    title: Pictures
    panels:
      - panel: document
        title: A note
        draw: {text: Here.}
"""
STATES = "chirp | projection task | states | as table"


@pytest.fixture
def site(tmp_path):
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    (d / "ergostat.yaml").write_text((d / "ergostat.yaml").read_text() + BOARD)
    p = Project(mdl.load(d))
    for n, states in ((1, ("arrived", "started")), (2, ("arrived",)), (3, ("arrived", "started", "stopped"))):
        for s in states:
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n})
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def added(pg, kind: str, title: str):
    """The editor, adding a panel of this kind on the dashboard being edited."""
    pg.get_by_role("button", name="Add panel").click()
    editor = pg.locator("[aria-label='Edit panel']")
    editor.wait_for(timeout=WAIT)
    editor.get_by_label("Kind of panel").select_option(kind)
    editor.locator("[data-testid=pe-query]").wait_for(timeout=WAIT)          # (once /api/panel-kinds has answered)
    editor.get_by_label("Title").fill(title)
    return editor


def typed(editor, text: str):
    """Text typed into the query's editor (CodeMirror, or its plain box until it loads)."""
    box = editor.locator("[data-testid=pe-query] .cm-content, [data-testid=pe-query] textarea.qe-fallback").first
    box.click()
    box.press("ControlOrMeta+a")
    box.press("Delete")
    box.type(text, delay=2)


def saved(pg, p):
    pg.locator("button[data-save=one]").click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)
    return {x.get("title"): x for x in yaml.safe_load(p.model.path.read_text())["dashboards"]["pics"]["panels"]}


def editing(browser, url):
    pg = opened(browser, url + "/pics")
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)
    return pg


def test_a_bars_panel_s_model_query_is_written_in_the_form_its_shape_shown_and_saved(browser, site):
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "bars", "Stays")
    assert editor.get_by_label("Query source").input_value() == "model"          # the model query first
    assert editor.get_by_role("button", name="Save panel").is_disabled()        # (no query yet: a bars panel needs one)
    typed(editor, STATES)
    meta = editor.locator("[data-testid=pe-query] [data-testid=mq-meta]")
    meta.wait_for(timeout=WAIT)
    assert meta.inner_text().startswith("table · 3 rows")                       # its shape and size
    rows = editor.locator("table[aria-label='Its first rows']")
    assert rows.locator("th").first.inner_text() == "state" and rows.locator("tbody tr").count() == 3
    editor.locator("[data-draw=value] select").select_option("arrivals")
    editor.locator("[aria-label='The panel as it will draw'] table.stays tbody tr[data-state=pending] .stay-p50").wait_for(state="attached", timeout=WAIT)
    assert editor.locator("[data-testid=pe-kind-needs]").count() == 0           # a table: what bars draw
    editor.get_by_role("button", name="Save panel").click()
    pg.locator(".panel[aria-label='Stays'] table.stays tbody tr").first.wait_for(timeout=WAIT)
    got = saved(pg, p)["Stays"]
    assert got["panel"] == "bars" and got["query"] == {"model": STATES} and got["draw"] == {"value": "arrivals"}
    pg.close()


def test_a_table_panel_s_sql_query_is_written_in_the_form_and_saved(browser, site):
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "table", "Counts")
    editor.get_by_label("Query source").select_option("sql")
    sql = "select state, count(*) as n from item_list group by state order by state"
    typed(editor, sql)
    meta = editor.locator("[data-testid=pe-query] [data-testid=mq-meta]")
    meta.wait_for(timeout=WAIT)
    pg.wait_for_function("() => /^table · \\d+ rows?/.test(document.querySelector(\"[data-testid=pe-query] "
                         "[data-testid=mq-meta]\")?.textContent || '')", timeout=WAIT)
    assert editor.locator("table[aria-label='Its first rows'] th").all_inner_texts() == ["state", "n"]
    editor.locator("[aria-label='The panel as it will draw'] table tbody tr").first.wait_for(timeout=WAIT)
    editor.get_by_role("button", name="Save panel").click()
    pg.locator(".panel[aria-label='Counts'] table tbody tr").first.wait_for(timeout=WAIT)
    got = saved(pg, p)["Counts"]
    assert got["panel"] == "table" and got["query"] == {"sql": sql}
    pg.close()


def test_changing_kind_keeps_the_query_and_changing_back_gives_back_the_options(browser, site):
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "bars", "Stays")
    typed(editor, STATES)
    editor.locator("[data-testid=pe-query] [data-testid=mq-meta]").wait_for(timeout=WAIT)
    editor.locator("[data-draw=value] select").select_option("arrivals")
    preview = editor.locator("[aria-label='The panel as it will draw']")
    preview.locator("table.stays tbody tr").first.wait_for(timeout=WAIT)

    editor.get_by_label("Kind of panel").select_option("table")                 # its query kept: its rows at once
    preview.locator("table.general-table tbody tr, table tbody tr").first.wait_for(timeout=WAIT)
    assert STATES in editor.locator("[data-testid=pe-query]").inner_text()
    assert editor.locator("[data-draw=value]").count() == 0

    editor.get_by_label("Kind of panel").select_option("time-chart")            # not its shape: says what it needs
    needs = editor.locator("[data-testid=pe-kind-needs]")
    needs.wait_for(timeout=WAIT)
    assert "values over time" in needs.inner_text() and "as series" in needs.inner_text()

    editor.get_by_label("Kind of panel").select_option("bars")                  # back: the bars' value given back
    preview.locator("table.stays tbody tr[data-state=pending] .stay-p50").wait_for(state="attached", timeout=WAIT)
    assert editor.locator("[data-draw=value] select").input_value() == "arrivals"
    assert STATES in editor.locator("[data-testid=pe-query]").inner_text()
    editor.get_by_role("button", name="Save panel").click()
    got = saved(pg, p)["Stays"]
    assert got["panel"] == "bars" and got["query"] == {"model": STATES} and got["draw"] == {"value": "arrivals"}
    pg.close()
