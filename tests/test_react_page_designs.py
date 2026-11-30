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
      - {panel: note, title: The owner's own, text: "drawn in place of every design's"}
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
    present(pg, "Your events, by source", "What modelling has made of them", "Events no projection takes",
            "Its loops", "AI today")
    panel(pg, "What modelling has made of them").locator("td[data-col='source']", has_text="ec2-feed").wait_for(timeout=WAIT)
    panel(pg, "Its loops").locator("a", has_text="events-explained").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v2_goals_is_one_loop_a_goal(browser, site):
    pg = opened(browser, site + "/goals?design=v2")
    for g in ("events-explained", "model-fits", "requests-handled"):
        panel(pg, f"The loop: goal.{g}").locator(f"svg.lr[data-goal='{g}']").wait_for(timeout=WAIT)
        present(pg, f"Its response: goal.{g}")
    present(pg, "How to read a loop")
    assert settled(pg) == []
    pg.close()


def test_v2_one_goals_loop(browser, site):
    pg = opened(browser, site + "/modelling/goals/events-explained?design=v2")
    present(pg, "Where it stands", "Its loop", "Its response", "What acted", "The controller's runs")
    panel(pg, "Its loop").locator("svg.lr[data-goal='events-explained']").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v2_a_group_of_unexplained_events(browser, site):
    pg = opened(browser, site + "/" + GROUP + "?design=v2")
    present(pg, "This group", "Where it is", "Its states over time", "The change drafted for it")
    panel(pg, "This group").get_by_text("ec2-feed").first.wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v2_a_projection(browser, site):
    pg = opened(browser, site + "/task?design=v2")
    present(pg, "Its events", "Its states", "Its objects")
    panel(pg, "Its events").get_by_text("task-arrived").first.wait_for(timeout=WAIT)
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
    present(pg, "Not on the diagram yet", "How to read it")
    pg.locator("article.panel svg").first.wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()
