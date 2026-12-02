"""Design v4 (control-room levels) on the page (web/ui/src/lib/designs/v4.json): the switch to it, and each of its
pages drawn with no page errors and its main panels there: the Overview (Level 1: each source's events over the
window, each goal on its scale, the three views in miniature), a system's loops (Level 2, the Goals page), Diagrams
(Level 2), a projection (Level 3), an unexplained-events item (Level 3), a model change (Level 4) and the Inbox."""

from __future__ import annotations

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401
from tests.test_react_page_designs_v3 import MC, UX, built, panel, present

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    server, url = web.serve(built(tmp_path_factory.mktemp("v4") / "chirp"), 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def level(pg, n: str) -> None:
    head = pg.locator("[data-page-head]")
    head.locator("dt", has_text="level").first.wait_for(timeout=WAIT)
    assert n in head.locator("dt", has_text="level").first.locator("xpath=following-sibling::dd").inner_text()


def gone(pg, title: str) -> None:
    """Not drawn once answered: a panel left out while it has nothing to say (quiet) is drawn loading until its query
    answers, which may come after the page's other panels; waited for, never read in that moment."""
    panel(pg, title).first.wait_for(state="detached", timeout=WAIT)


def test_the_switch_to_v4_draws_level_1(browser, site):
    pg = opened(browser, site + "/overview")
    choice = pg.locator("#when select[aria-label='Page design']")
    choice.wait_for(timeout=WAIT)
    choice.select_option("v4")
    present(pg, "Goals, against their setpoints")
    assert "design=v4" in pg.url
    choice.select_option("current")
    panel(pg, "At a glance").first.wait_for(timeout=WAIT)
    assert panel(pg, "Goals, against their setpoints").count() == 0
    assert settled(pg) == []
    pg.close()


def test_v4_overview(browser, site):
    pg = opened(browser, site + "/overview?design=v4")
    level(pg, "1")
    present(pg, "Events in, by source", "Goals, against their setpoints", "Modelling's progress",
            "The loop that drafts projections", "AI today", "Stocks and flows")
    panel(pg, "Events in, by source").locator("svg.cell-spark").first.wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()
    # modelling's goals are on modelling's own pages, not the top level's (hierarchical views, the owner's decision 4)
    pg = opened(browser, site + "/modelling/overview?design=v4")
    goals = panel(pg, "Goals, against their setpoints")               # each goal on its scale, or "not measurable yet"
    goals.locator("th", has_text="where it is").wait_for(timeout=WAIT)
    goals.locator("td", has_text="events-explained").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v4_a_systems_loops(browser, site):
    pg = opened(browser, site + "/modelling/goals?design=v4")
    level(pg, "2")
    pg.locator("[data-page-head] h1", has_text="modelling").wait_for(timeout=WAIT)
    present(pg, "Its loops", "Its stocks and flows", "Its stocks over time", "Its flows over time")
    # (a row a goal: those missing their setpoint open, those met or unmeasured folded until opened)
    pg.locator(".dash-row-title", has_text="The loop of").first.wait_for(timeout=WAIT)
    held = pg.locator(".dash-row.is-folded .dash-row-title", has_text="The loop of")
    assert held.count() + pg.locator("article.panel[aria-label*='The loop']").count() >= 1
    assert settled(pg) == []
    pg.close()


def test_v4_diagrams(browser, site):
    pg = opened(browser, site + "/diagrams?design=v4")
    level(pg, "2")
    present(pg, "Dynamics", "Blocks: its loops", "Process")
    assert settled(pg) == []
    pg.close()


def test_v4_a_projection(browser, site):
    pg = opened(browser, site + "/task?design=v4")
    level(pg, "3")
    present(pg, "Its schema", "Its states: how many now, and how long in each", "What the model built on it",
            "Its objects")
    # (its state variable is set only by a click, values: none: no choice drawn, and never "None" above the head)
    assert pg.locator(".dash-vars").count() == 0 and pg.get_by_text("None", exact=True).count() == 0
    assert settled(pg) == []
    pg.close()


def test_v4_an_unexplained_events_item(browser, site):
    pg = opened(browser, site + f"/{UX}/ec2-feed?design=v4")
    pg.locator("[data-page-head] h1", has_text="source: ec2-feed").wait_for(timeout=WAIT)
    level(pg, "3")
    present(pg, "Where its loop is", "Modelling's attempts", "The drafter's runs", "Its drafts", "Its newest events")
    assert settled(pg) == []
    pg.close()


def test_v4_a_model_change(browser, site):
    pg = opened(browser, site + f"/{MC}/mc-0000?design=v4")
    level(pg, "4")
    present(pg, "model-reviewer's findings", "Its history")
    panel(pg, "model-reviewer's findings").get_by_text("fold by the event's own time").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v4_inbox(browser, site):
    pg = opened(browser, site + "/inbox?design=v4")
    present(pg, "Each decision", "Written for you by policy")
    assert settled(pg) == []
    pg.close()


def test_v4_one_of_ergostats_own_projections_says_what_ergostat_does_with_it(browser, site):
    """The owner, 2026-12-01: an engine fault's list said "Nothing in the model reads it yet". Ergostat's own projection
    says what ergostat keeps it for (its description) in that place; the stocks and flows built on it are left out
    while there are none."""
    pg = opened(browser, site + "/ergostat.fault?design=v4")
    level(pg, "3")
    present(pg, "What ergostat does with it")
    panel(pg, "What ergostat does with it").get_by_text("engine faults", exact=False).wait_for(timeout=WAIT)
    gone(pg, "What the model built on it")
    assert pg.get_by_text("Nothing in the model reads it yet").count() == 0
    assert settled(pg) == []
    pg.close()
    pg = opened(browser, site + "/task?design=v4")                     # (the model's own: no such panel)
    present(pg, "What the model built on it")
    gone(pg, "What ergostat does with it")
    pg.close()
