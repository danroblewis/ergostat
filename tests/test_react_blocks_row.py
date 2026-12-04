"""The Blocks diagram's `layout: row` on the page (the component sheet K-Blocks; v2's Proposal 1): a control panel from
`modelling | goal events-explained | as control` drawn as one textbook row, its options (values, mark, notes,
compact), and one repeated per goal; a goal's loop drawn as its row with no layout said (docs/QUERYING.md *Narrowing and
widening*), and `all | as control` on the Query page drawing every loop; each with no page errors."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.spec import read
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ROOT = Path(__file__).resolve().parent
BOARD = """
dashboards:
  loops:
    title: Loops
    panels:
      - panel: diagram
        title: The loop of events-explained
        query: {model: "modelling | goal events-explained | as control"}
        draw: {layout: row, values: live, live: true, mark: {part: drafter, says: "now: round 2"}, notes: stuck}
        size: full
      - panel: diagram
        title: Each loop
        query: {model: "modelling | goal $row | as control"}
        draw: {layout: row, values: live, mark: true}
        repeat: {by: {sql: "select goal from model_goals where system = 'modelling' order by goal"}}
        size: full
      - panel: diagram
        title: By the model
        query: {model: "modelling | goal $row | as control"}
        draw: {layout: row}
        repeat: {by: {model: "modelling | where kind = goal | as table"}}
        size: full
      - panel: diagram
        title: At a glance
        query: {model: "modelling | goal events-explained | as control"}
        draw: {layout: row}
        compact: true
      - panel: diagram
        title: One goal, no layout said
        query: {model: "all | goal events-explained | as control"}
        size: full
      - panel: diagram
        title: One goal, the whole diagram
        query: {model: "all | goal events-explained | as control"}
        draw: {layout: system}
        size: full
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("rows") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    f = d / "ergostat.yaml"
    f.write_text(f.read_text() + BOARD)
    assert [x for x in read(f)[1] if x.level == "error"] == []
    p = Project(mdl.load(d))
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f"article.panel[aria-label='{title}']")


def test_one_loop_is_drawn_as_a_textbook_row_with_its_values_mark_and_note(browser, site):
    pg = opened(browser, site + "/loops")
    one = panel(pg, "The loop of events-explained")
    svg = one.locator("svg.lr[data-goal='events-explained']")
    svg.wait_for(timeout=WAIT)
    parts = [svg.locator(".lr-block").nth(i).get_attribute("data-part") for i in range(svg.locator(".lr-block").count())]
    assert parts[:2] == ["drafter", "judge"] and "process" in parts and "sensor" in parts
    # each block its mark (block-symbols: an AI's f(·), a judge's f(·) ∈ {pass, fail}); its valve takes events away,
    # entering the stock's sum with −, but a sign goes only before a linear gain, never before f(·)
    assert svg.locator(".lr-block[data-part='drafter']").get_attribute("data-mark") == "f"
    assert svg.locator(".lr-block[data-part='drafter'] text.bd-math").first.text_content() == "f(·)"
    assert svg.locator(".lr-block[data-part='judge']").get_attribute("data-mark") == "judge"
    assert svg.locator(".lr-block[data-part='valve'] .lr-fn").text_content() == "write"   # (its flow's function:)
    assert svg.locator(".lr-block[data-part='process']").get_attribute("data-mark") == "stock"
    cap = svg.locator(".lr-block[data-part='drafter'] .lr-cap").all_text_contents()
    assert cap[0] == "drafter" and cap[1].startswith("AI")               # the name and rung under it, not inside
    assert svg.locator(".lr-block.lr-heavy[data-part='drafter']").count() == 1     # the mark: heavier, with its word
    assert svg.locator(".lr-block[data-part='drafter'] .lr-word").text_content() == "now: round 2"
    for s in ("r", "e", "u", "v", "d", "y", "ym"):
        assert svg.locator(f"[data-sig='{s}']").count() >= 1, s
    assert "≤ 0" in svg.text_content()                                      # r's value under its wire
    assert one.locator(".lr-headline").inner_text().startswith("events-explained")
    assert one.locator(".lr-note").count() == 1                           # notes: where it stands, in words
    assert settled(pg) == []
    pg.close()


def test_a_loop_repeated_per_goal_is_one_row_each_with_the_same_geometry(browser, site):
    pg = opened(browser, site + "/loops")
    pg.locator("article.panel[aria-label='Each loop: model-fits'] svg.lr").wait_for(timeout=WAIT)
    copies = pg.locator("article.panel[aria-label^='Each loop: ']")
    assert copies.count() == 3
    for g in ("events-explained", "model-fits", "requests-handled"):
        svg = panel(pg, f"Each loop: {g}").locator("svg.lr")
        assert svg.get_attribute("data-goal") == g
        assert svg.locator("circle.lr-sum").count() == 2 and svg.get_attribute("height") == "272"
    pg.locator("article.panel[aria-label='By the model: model-fits'] svg.lr[data-goal='model-fits']").wait_for(
        timeout=WAIT)                                                    # a model table's ids, its goal step's
    glance = panel(pg, "At a glance").locator("svg.lr.lr-compact")
    glance.wait_for(timeout=WAIT)
    assert glance.locator(".lr-cap").count() == 0 and glance.locator("[data-part='sensor']").count() == 0
    assert settled(pg) == []
    pg.close()


def test_a_goal_is_drawn_as_its_row_when_no_layout_is_said(browser, site):
    pg = opened(browser, site + "/loops")
    one = panel(pg, "One goal, no layout said")
    one.locator("svg.lr[data-goal='events-explained']").wait_for(timeout=WAIT)
    assert one.locator("svg.lr").count() == 1 and one.locator("g.bd-node").count() == 0    # its loop alone, as a row
    whole = panel(pg, "One goal, the whole diagram")                    # layout: system, the block diagram all the same
    whole.locator("g.bd-node[data-id='sum:events-explained']").wait_for(timeout=WAIT)
    assert whole.locator("svg.lr").count() == 0
    assert whole.locator("g.bd-node.bd-comparator").count() == 1        # one loop: never another that shares its blocks
    assert settled(pg) == []
    pg.close()


def test_all_as_control_on_the_query_page_draws_every_loop(browser, site):
    from urllib.parse import urlencode
    pg = opened(browser, site + "/query?" + urlencode({"source": "model", "q": "all | as control", "kind": "diagram"}))
    drawn = pg.locator("section.query-drawn")
    drawn.locator("g.bd-node[data-id='sum:pending-short']").wait_for(timeout=WAIT)
    sums = {drawn.locator("g.bd-node.bd-comparator").nth(i).get_attribute("data-id")
            for i in range(drawn.locator("g.bd-node.bd-comparator").count())}
    assert sums == {"sum:pending-short", "sum:events-explained", "sum:model-fits", "sum:requests-handled"}
    assert drawn.locator("g.bd-node.bd-subsystem").count() == 0          # (modelling's loops drawn, not its box)
    assert settled(pg) == []
    pg.close()
