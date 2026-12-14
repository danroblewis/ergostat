"""Story 9 on the page: the Diagrams page draws its materializations as an entity-relationship diagram (C6 Graph with its
box, edge-words, ends, dashed, group and edge-link options) with the same answer as a table under it, a line's click
opens the from materialization's list with each item's links counted, and a materialization's page has a table of its own
associations. All configuration over the model query ``associations``.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_associations.py
"""

from __future__ import annotations

import time
from urllib.parse import unquote

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests import iris_model as iris
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    d = tmp_path_factory.mktemp("iris")
    text = iris.MODEL.replace("{materialization: experiment, inverse: runs, role: part of}",
                              "{materialization: experiment, inverse: runs, role: part of, inferred: true}")
    iris.write(d, text)
    p = Project(mdl.load(d))
    iris.record(p.events, time.time() - 1200)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_the_diagrams_page_draws_the_materializations_as_entities_and_their_associations(browser, lab):
    pg = opened(browser, lab + "/diagrams")
    g = pg.locator(".panel-kind-graph[data-panel=relate] .state-graph")
    g.locator(".sg-edge").first.wait_for(timeout=WAIT)
    boxes = {b.get_attribute("data-state"): b.inner_text() for b in g.locator(".stbox.box").all()}
    assert set(boxes) == {"materialization.run", "materialization.flower", "materialization.experiment"}
    assert "6 items, no states" in boxes["materialization.flower"] and "key flower" in boxes["materialization.flower"]
    assert "3 items, 1 open" in boxes["materialization.run"]
    edges = {e.get_attribute("data-to"): e for e in g.locator(".sg-edge").all()}
    flowers = edges["materialization.flower"]
    assert "evaluates ▸" in flowers.text_content() and "N:M · event run.predicted · 11" in flowers.text_content()
    ends = [t.text_content() for t in flowers.locator("text.sg-end").all()]
    assert ends == ["0..*", "1..*"]                                       # a multiplicity at each end
    assert flowers.get_attribute("data-dashed") is None                   # declared: solid
    assert edges["materialization.experiment"].get_attribute("data-dashed") == "1"   # inferred: dashed
    assert "3 kinds of thing, 2 associations, 1 inferred" in pg.locator("[data-panel=relate]").inner_text()
    table = pg.locator("[data-panel=associations] table")
    table.wait_for(timeout=WAIT)
    text = table.inner_text()
    assert "evaluates" in text and "part of" in text and "event run.predicted" in text and "field run.experiment" in text
    assert settled(pg) == []


def test_a_line_s_click_opens_the_from_materialization_s_list_with_each_item_s_links(browser, lab):
    pg = opened(browser, lab + "/diagrams")
    g = pg.locator(".panel-kind-graph[data-panel=relate] .state-graph")
    e = g.locator(".sg-edge[data-to='materialization.flower']")
    e.wait_for(timeout=WAIT)
    assert "var-with=flowers" in unquote(e.get_attribute("data-href"))
    e.locator("path.sg-hit").dispatch_event("click")
    pg.wait_for_url("**/run?*var-with=flowers*", timeout=WAIT)
    items = pg.locator("[data-panel=items] table")
    items.wait_for(timeout=WAIT)
    pg.locator("[data-panel=items] th", has_text="flowers").first.wait_for(timeout=WAIT)
    assert settled(pg) == []


def test_an_item_s_page_has_one_related_section_grouped_by_association(browser, lab):
    pg = opened(browser, lab + "/run/r-01")
    rel = pg.locator(".panel[data-panel=related]")
    rel.locator("td[data-col=item] a").first.wait_for(timeout=WAIT)
    text = rel.inner_text()
    assert "evaluates · flower · 4 (N:M, event run.predicted)" in text
    assert "part of · experiment · 1 (field run.experiment) · inferred" in text
    assert "predicted versicolor" in text and "k-NN against the tree" in text
    for gone in ("neighbours-graph", "neighbours", "relations"):                 # (the three it replaced)
        assert pg.locator(f".panel[data-panel={gone}]").count() == 0
    assert settled(pg) == []


def test_a_materialization_s_page_has_a_table_of_its_own_associations(browser, lab):
    pg = opened(browser, lab + "/flower")
    panel = pg.locator("[data-panel=associations]")
    panel.wait_for(timeout=WAIT, state="attached")
    if not panel.is_visible():                          # (in the row "About this kind of item", folded: opened)
        pg.get_by_text("About this kind of item").first.click()
    panel.locator("table").wait_for(timeout=WAIT)
    text = panel.inner_text()
    assert "evaluates" in text and "run" in text and "part of" not in text
    assert settled(pg) == []
