"""The page designs on the page (web/ui/src/lib/designs): the header's "Page design" select, kept in the address and
remembered in the browser; design v2's pages (control first), each drawn with no page errors and its main panels
there; and an owner's own dashboard winning over any design's default."""

from __future__ import annotations

import shutil
import time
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
GROUP = "ergostat.unexplained/ec2-feed"
OWN = """
dashboards:
  diagrams:
    title: My diagrams
    panels:
      - {panel: document, title: The owner's own, draw: {text: "drawn in place of every design's"}}
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("designs") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    f = d / "ergostat.yaml"
    f.write_text(f.read_text() + OWN)
    assert [x for x in read(f)[1] if x.level == "error"] == []
    p = Project(mdl.load(d))
    now = time.time()
    for n, states in ((1, ("arrived", "started")), (2, ("arrived",)), (3, ("arrived", "started", "stopped"))):
        for j, s in enumerate(states):
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n}, at=now - 600 + 60 * n + 10 * j)
    for i in range(7):                                                # a collector's events, as it prints them
        p.events.add("aws.eventbridge", item=f"i-{i}", source="ec2-feed", data={"n": i}, at=now - 40 - 100 * i)
    p.events.add("ergostat.unexplained.unexplained", item=GROUP, source="ergostat", at=now - 500,
                 data={"source": "ec2-feed", "type": "aws.eventbridge", "count": 4136})
    p.events.add("ergostat.unexplained.sent-back", item=GROUP, source="ergostat", at=now - 200,
                 data={"round": 2, "latest": "launch keyed on the first instance only"})
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f'article.panel[aria-label="{title}"]')


def present(pg, *titles: str) -> None:
    for t in titles:
        panel(pg, t).first.wait_for(timeout=WAIT)


def test_the_switch_changes_the_overview_and_goes_back(browser, site):
    pg = opened(browser, site + "/overview")
    choice = pg.locator("#when select[aria-label='Page design']")
    choice.wait_for(timeout=WAIT)
    assert choice.input_value() == "current"
    present(pg, "At a glance")
    choice.select_option("v2")
    present(pg, "Its loops", "Events no projection takes")
    assert "design=v2" in pg.url and panel(pg, "At a glance").count() == 0
    pg.goto(site + "/overview")                                       # remembered by this browser
    present(pg, "Its loops")
    assert pg.locator("#when select[aria-label='Page design']").input_value() == "v2"
    pg.locator("#when select[aria-label='Page design']").select_option("current")
    present(pg, "At a glance")
    assert panel(pg, "Its loops").count() == 0
    assert settled(pg) == []
    pg.close()


def test_v2_overview(browser, site):
    pg = opened(browser, site + "/overview?design=v2")
    present(pg, "Your events, by source", "Events arriving, by source", "What modelling has made of them",
            "Events no projection takes", "Its loops", "AI today")
    src = panel(pg, "Your events, by source")
    src.locator("td[data-col='recorded']", has_text="7").wait_for(timeout=WAIT)
    panel(pg, "Events arriving, by source").locator("svg").first.wait_for(timeout=WAIT)
    ai = panel(pg, "AI today")
    ai.locator("[data-layout='row']").wait_for(timeout=WAIT)
    assert "budget." not in ai.inner_text()
    unexplained = panel(pg, "Events no projection takes")                 # not measurable here: said, never failing
    unexplained.get_by_text("not measurable yet").first.wait_for(timeout=WAIT)
    assert unexplained.locator("[role=alert], .lvl-error").count() == 0
    panel(pg, "What modelling has made of them").locator("td[data-col='source']", has_text="ec2-feed").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()
    # modelling's loops are on modelling's own pages, not the top level's (hierarchical views, the owner's decision 4)
    pg = opened(browser, site + "/modelling/overview?design=v2")
    loops = panel(pg, "Its loops")
    loops.locator("td[data-col='keeps']", has_text="unanswered-requests at 0").wait_for(timeout=WAIT)
    assert "stock." not in loops.inner_text()
    loops.locator("a", has_text="events-explained").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v2_goals_is_one_row_a_goal_its_loop_beside_its_response(browser, site):
    pg = opened(browser, site + "/modelling/goals?design=v2")   # (modelling's goals: on its own pages)
    for g in ("events-explained", "model-fits", "requests-handled"):
        row = pg.locator(f"section.dash-row[aria-label='Goal: {g}']")             # a row a goal, titled by its name
        row.locator("h2.dash-row-title").wait_for(timeout=WAIT)
        # each copy's panels answer for their own goal: its loop is that goal's, beside its response
        row.locator("article.panel[aria-label='The loop']").locator(f"svg.lr[data-goal='{g}']").wait_for(timeout=WAIT)
        resp = row.locator("article.panel[aria-label='Its response']")
        resp.wait_for(timeout=WAIT)
        # both boxes read in one layout: rows above still answering move this row down between two separate reads
        loop, box = row.evaluate("r => ['The loop', 'Its response'].map((t) => { const b = r.querySelector("
                                 "`article.panel[aria-label='${t}']`).getBoundingClientRect(); "
                                 "return {x: b.x, y: b.y, width: b.width}; })")
        assert abs(loop["y"] - box["y"]) < 4 and box["x"] > loop["x"] + loop["width"] / 2      # beside it, not below
    titles = pg.locator("section.dash-row h2.dash-row-title").all_inner_texts()
    assert len(titles) == 3 and all(t.startswith("Goal: ") and "goal." not in t for t in titles)   # (never the part's id)
    # the panels in order: each goal's loop then its response, not every loop first
    labels = pg.locator("section.dash-row article.panel").evaluate_all("xs => xs.map(x => x.getAttribute('aria-label'))")
    assert labels == ["The loop", "Its response"] * 3
    present(pg, "How to read a loop")
    assert settled(pg) == []
    pg.close()


def test_a_row_folds_by_its_title_and_the_fold_is_remembered(browser, site):
    pg = opened(browser, site + "/modelling/goals?design=v2")   # (modelling's goals: on its own pages)
    row = pg.locator("section.dash-row[aria-label='Goal: model-fits']")
    fold = row.locator("button.dash-row-fold")
    row.locator("article.panel[aria-label='The loop']").wait_for(timeout=WAIT)
    assert fold.get_attribute("aria-expanded") == "true"
    fold.click()
    assert fold.get_attribute("aria-expanded") == "false" and row.locator("article.panel").count() == 0
    assert "2 panels" in row.inner_text()
    other = pg.locator("section.dash-row[aria-label='Goal: events-explained'] article.panel")
    assert other.count() == 2                                                  # (each copy folds on its own)
    pg.reload()
    row.locator("button.dash-row-fold").wait_for(timeout=WAIT)
    pg.locator("section.dash-row[aria-label='Goal: events-explained'] article.panel").first.wait_for(timeout=WAIT)
    assert row.locator("button.dash-row-fold").get_attribute("aria-expanded") == "false"   # remembered in this browser
    row.locator("button.dash-row-fold").click()
    row.locator("article.panel[aria-label='The loop']").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v2_one_goals_loop(browser, site):
    pg = opened(browser, site + "/modelling/goals/events-explained?design=v2")
    present(pg, "Its loop", "Its response", "What acted", "The controller's runs")
    head = pg.locator("[data-page-head]")                                    # its head: crumbs, goal, its facts
    head.wait_for(timeout=WAIT)
    assert head.locator("[data-kind]").inner_text().strip() == "goal" and "events-explained" in head.locator("h1").inner_text()
    assert "goal." not in head.inner_text() and "stock." not in head.inner_text()
    panel(pg, "Its loop").locator("svg.lr[data-goal='events-explained']").wait_for(timeout=WAIT)
    # beside the loop, its signals now: a tile a series (C2 from S1, each series' last), y and e first, AI today last
    tiles = panel(pg, "Its signals now").locator(".panel-stat-name")
    tiles.first.wait_for(timeout=WAIT)
    said = tiles.all_text_contents()
    assert said[:2] == ["y, what it holds", "e = r − y"] and said[-1] == "AI today, of ai-daily"
    assert "unexplained-arrived" in said and "u, its decisions a step" in said
    loop, readout = (panel(pg, t).bounding_box() for t in ("Its loop", "Its signals now"))
    assert readout["x"] > loop["x"] + loop["width"] - 1 and abs(readout["y"] - loop["y"]) < 4   # beside it
    assert settled(pg) == []
    pg.close()


def test_v2_an_item_of_ergostat_unexplained(browser, site):
    pg = opened(browser, site + "/" + GROUP + "?design=v2")
    present(pg, "Where it is", "Its states over time", "The change drafted for it")
    head = pg.locator("[data-page-head]")                                    # named by its fields, never "group"
    head.locator("h1", has_text="source: ec2-feed").wait_for(timeout=WAIT)
    assert head.locator("dt", has_text="round").count() == 1 and "ergostat.unexplained/" not in head.locator("dl").inner_text()
    assert "group" not in head.inner_text()
    assert settled(pg) == []
    pg.close()


def schema_evidence(pg) -> None:
    """A projection's schema (task's, its model query `as schema`): each field with its evidence beside it, how many
    distinct values, how many objects have none (nulls), the spread as a strip and the commonest values with their
    share; the head says its objects and its key."""
    t = panel(pg, "Its schema")
    t.locator("tr[data-row='cost'] td[data-col='commonest']").wait_for(timeout=WAIT)
    for c in ("distinct", "nulls", "spread", "commonest"):
        assert t.locator("th", has_text=c).count() >= 1, c
    assert t.locator("tr[data-row='cost'] td[data-col='empty']").inner_text().strip() == "0"
    assert t.locator("tr[data-row='cost'] td[data-col='spread'] svg rect").count() >= 1
    assert "%" in t.locator("tr[data-row='state'] td[data-col='commonest']").inner_text()
    assert t.locator("[data-caption]").inner_text().strip().startswith("3 objects")


def fold_rules(pg) -> None:
    """A projection's fold rules (task's): its head line (its query, its key, its id pattern), a row a kind of event
    with its when as written and the state it moves to (none: nothing, never "null"), the remainder last, and the YAML
    folded under "As the model defines it"."""
    head = panel(pg, "Its fold rules")
    head.locator("[data-layout='row'] dd", has_text="key.startswith('task/')").wait_for(timeout=WAIT)
    assert head.locator("dt", has_text="key").count() >= 1 and head.locator("dt", has_text="id pattern").count() == 1
    table = pg.locator("table.general-table:has(th:text-is('writes'))")
    row = table.locator("tr[data-row='task-arrived']")
    row.locator("td[data-col='when'] code", has_text="type == 'task.arrived'").wait_for(timeout=WAIT)
    assert row.locator("td[data-col='moves to']").inner_text().strip() == "pending"
    assert row.locator("td[data-col='writes'] code", has_text="each field of data").count() == 1
    rest = table.locator("tr[data-row='(the remainder)']")
    assert rest.locator("td[data-col='when']").inner_text().strip() == ""
    assert rest.locator("td[data-col='moves to']").inner_text().strip() == ""
    assert "null" not in table.inner_text() and "Value(" not in table.inner_text()
    pg.locator("details summary", has_text="As the model defines it").first.wait_for(timeout=WAIT)


def test_v2_a_projection(browser, site):
    pg = opened(browser, site + "/task?design=v2")
    present(pg, "Its schema", "Its fold rules", "Its states", "Its objects")
    fold_rules(pg)
    schema_evidence(pg)
    assert settled(pg) == []
    pg.close()


def test_the_current_projection_page_has_its_fold_rules(browser, site):
    pg = opened(browser, site + "/task")
    present(pg, "Its fold rules")
    fold_rules(pg)
    assert settled(pg) == []
    pg.close()


def test_the_owners_own_dashboard_wins_over_every_design(browser, site):
    pg = opened(browser, site + "/diagrams?design=v2")
    present(pg, "The owner's own")
    assert panel(pg, "Not on the diagram yet").count() == 0
    assert settled(pg) == []
    pg.close()


def test_v2_diagrams(browser, site):
    pg = opened(browser, site + "/diagrams?design=v2&builtin=1")
    present(pg, "Not on the diagram yet")
    panel(pg, "Dynamics").locator(".diagram-legend[data-legend=dynamics] .legend").wait_for(timeout=WAIT)   # how to read it
    panel(pg, "Not on the diagram yet").locator("td[data-col='source']", has_text="ec2-feed").wait_for(timeout=WAIT)
    pg.locator("article.panel svg").first.wait_for(timeout=WAIT)
    d = panel(pg, "Dynamics")
    d.locator(".viewport .node").first.wait_for(timeout=WAIT)
    assert d.locator(".k-system").count() == 0                       # ergostat's upkeep (modelling) is not drawn here
    assert pg.locator(".panel-diagram-controls").count() == 0         # no toolbar box: the page's panels, drawn plain
    present(pg, "Blocks")
    assert "ergostat.unexplained/" not in panel(pg, "Not on the diagram yet").inner_text()
    assert settled(pg) == []
    pg.close()


def test_the_header_is_one_line_and_a_panel_is_no_card(browser, site):
    pg = browser.new_page(viewport={"width": 1280, "height": 900})
    pg.goto(site + "/modelling/goals/events-explained?design=v2")
    panel(pg, "Its loop").wait_for(timeout=WAIT)
    bar = pg.locator("header.bar").bounding_box()
    assert bar["height"] < 60, bar                                       # one line at 1280
    style = panel(pg, "Its loop").evaluate("x => { const s = getComputedStyle(x); return [s.borderLeftWidth, "
                                           "s.borderTopWidth, s.borderTopLeftRadius, s.boxShadow] }")
    assert style[0] == "0px" and style[1] == "1px" and style[2] == "0px" and style[3] == "none", style
    pg.close()


def test_with_no_unexplained_items_the_table_never_says_every_event_is_taken(browser, tmp_path_factory):
    d = tmp_path_factory.mktemp("nounexplained") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + "/overview?design=v2")
        g = panel(pg, "What modelling has made of them")
        g.get_by_text("No unexplained-events item recorded").wait_for(timeout=WAIT)
        assert "Every event" not in g.inner_text()
        assert settled(pg) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()
