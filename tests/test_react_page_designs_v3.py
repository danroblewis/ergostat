"""Design v3 (process first) on the page (web/ui/src/lib/designs/v3.json): the switch to it, and each of its pages
drawn with no page errors and its main panels there: the Overview (each collector's arrivals as an individuals chart
with its natural limits, modelling's value stream, where each source's unexplained events are), a goal's page as the steps of its
loop, a projection's page (its process map, Little's law per state, the flow into it as a control chart), Diagrams
(the process map first) and an unexplained-events item's own page."""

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
from tests.test_react_page_designs import fold_rules, schema_evidence
from playwright.sync_api import expect  # noqa: E402  (after test_react_pages: skipped without it)

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ROOT = Path(__file__).resolve().parent
UX, MC = "ergostat.unexplained", "ergostat.model-change"
COLLECTOR = """
daemons:
  ecs-feed:
    run: python3 -c "pass"
    description: a simulated feed
"""
UNEXPLAINED = {"ec2-feed": ("unexplained", "judging", "reviewing", "sent-back"),
          "ecs-feed": ("unexplained", "judging", "reviewing", "explained"),
          "ebs-feed": ("unexplained", "judging", "reviewing"),
          "rds-feed": ("unexplained",)}


def built(d: Path) -> Project:
    """The model query's fixture with a collector (ecs-feed, its daemon started), its events, a projection's objects,
    modelling's unexplained-events items at each step and one change sent back with the reviewer's findings."""
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    f = d / "ergostat.yaml"
    f.write_text(f.read_text().replace("\nblocks:\n", "\nblocks:\n  ecs-feed: {type: program, daemon: ecs-feed, "
                                       "description: ECS task events}\n", 1) + COLLECTOR)
    assert [x for x in read(f)[1] if x.level == "error"] == []
    p = Project(mdl.load(d))
    now = time.time()
    p.events.add("ergostat.daemon.started", item="ergostat.daemon/ecs-feed", source="ergostat", at=now - 1500)
    for i in range(60):                                     # the backfill at its start, then a steady trickle
        p.events.add("aws.eventbridge", source="ecs-feed", data={"n": i}, at=now - 1499 + i * 0.1)
    for i in range(24):
        p.events.add("aws.eventbridge", source="ecs-feed", data={"n": i}, at=now - 1400 + i * 55)
    for n in range(1, 4):
        for j, s in enumerate(("arrived", "started", "stopped")[:n]):
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n}, at=now - 600 + 60 * n + 10 * j)
    for n, (src, states) in enumerate(UNEXPLAINED.items()):
        for j, s in enumerate(states):
            p.events.add(f"{UX}.{s}", item=f"{UX}/{src}", source="ergostat", at=now - 900 + 30 * n + 120 * j,
                         data={"source": src, "type": "aws.eventbridge", "count": 1000 + n,
                               **({"round": 1} if s == "sent-back" else {}), **({"change": f"{MC}/mc-000{n}"} if j else {})})
    p.events.add(f"{MC}.made", item=f"{MC}/mc-0000", source="drafter", at=now - 780,
                 data={"title": "projection instance", "made_by": "drafter", "kind": "structure"})
    p.events.add(f"{MC}.reviewed", item=f"{MC}/mc-0000", source="model-reviewer", at=now - 545,
                 data={"review": {"verdict": "revise", "summary": "Two findings.",
                                  "findings": [{"check": "final", "says": "stopped is under final: yet objects left it"},
                                               {"check": "time", "says": "fold by the event's own time"}]}})
    p.events.add(f"{MC}.sent-back", item=f"{MC}/mc-0000", source="model-reviewer", at=now - 540,
                 data={"why": "sent back to drafter by the reviewer"})
    return p


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    server, url = web.serve(built(tmp_path_factory.mktemp("v3") / "chirp"), 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f'article.panel[aria-label*="{title}"]')


def present(pg, *titles: str) -> None:
    for t in titles:
        panel(pg, t).first.wait_for(timeout=WAIT)


def test_the_switch_to_v3_draws_the_value_stream(browser, site):
    pg = opened(browser, site + "/overview")
    choice = pg.locator("#when select[aria-label='Page design']")
    choice.wait_for(timeout=WAIT)
    choice.select_option("v3")
    present(pg, "Modelling's value stream")
    assert "design=v3" in pg.url
    choice.select_option("current")
    panel(pg, "At a glance").first.wait_for(timeout=WAIT)
    assert panel(pg, "Modelling's value stream").count() == 0
    assert settled(pg) == []
    pg.close()


def test_v3_overview(browser, site):
    pg = opened(browser, site + "/overview?design=v3")
    present(pg, "Your events, by source", "Is ergostat doing something with them?", "Modelling's value stream",
            "Each source's unexplained events, and where they are")
    chart = panel(pg, "ecs-feed").first                     # a collector's individuals chart, its title its name
    assert panel(pg, "block.ecs-feed").count() == 0         # (the part's name, never its id)
    chart.locator("[data-limits]").wait_for(timeout=WAIT)
    assert "limits" in chart.locator("[data-limits]").text_content()
    chart.get_by_text("what it printed as it started", exact=False).first.wait_for(timeout=WAIT)   # the step it started in, left out of the limits
    vs = panel(pg, "Modelling's value stream").locator(".pm-vs")
    vs.locator(".pm-vs-step[data-step=Draft]").wait_for(timeout=WAIT)
    assert "1" in vs.locator(".pm-vs-queue[data-queue=Draft] .pm-grid-count").text_content()   # rds-feed's waits
    assert vs.locator(".pm-vs-step.bottleneck").count() == 1
    assert "AI" in vs.locator(".pm-vs-step[data-step=Review]").text_content()                 # who fills it, its rung
    assert vs.locator(".pm-vs-owner").count() == 1 and vs.locator(".pm-vs-ladder").count() == 1
    unexplained = panel(pg, "Each source's unexplained events, and where they are")
    unexplained.locator("td[data-col='step']", has_text="Draft").first.wait_for(timeout=WAIT)   # the model's step
    assert unexplained.locator("td[data-col='step']", has_text="before Draft").count() == 1       # rds-feed's wait
    assert settled(pg) == []
    pg.close()


def test_v3_a_goal_as_the_steps_of_its_loop(browser, site):
    pg = opened(browser, site + "/modelling/goals/events-explained?design=v3")
    pg.locator("[data-page-head] [data-kind]", has_text="goal").wait_for(timeout=WAIT)   # its head: goal NAME
    present(pg, "Its steps now", "Each unexplained-events item's journey through the steps",
            "Little's law per step", "Is its loop working?")
    little = panel(pg, "Little's law per step")
    little.locator("td", has_text="before Draft").wait_for(timeout=WAIT)          # its steps, as the model names them
    steps = panel(pg, "Its steps now")
    steps.get_by_text("Judge", exact=True).first.wait_for(timeout=WAIT)
    panel(pg, "item's journey").get_by_text("source: rds-feed").first.wait_for(timeout=WAIT)   # (its own answer: drawn
    # before it comes, so waited for, never counted at once)
    assert settled(pg) == []
    pg.close()


def test_v3_another_goal_has_no_unexplained_steps(browser, site):
    pg = opened(browser, site + "/chirp/goals/pending-short?design=v3")
    pg.locator("[data-page-head] h1", has_text="pending-short").wait_for(timeout=WAIT)
    present(pg, "Is its loop working?")
    expect(panel(pg, "Its steps now")).to_have_count(0, timeout=WAIT)              # quiet: it counts no unexplained events
    expect(panel(pg, "Little's law per step")).to_have_count(0, timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v3_a_projection(browser, site):
    pg = opened(browser, site + "/task?design=v3")
    present(pg, "What it holds", "Its fold rules", "How its objects move", "Little's law per state", "The flow into it",
            "Its objects", "Its schema")
    fold_rules(pg)
    schema_evidence(pg)
    held = panel(pg, "What it holds")                        # the projection's own readings (a model query)
    held.locator("dt", has_text="kinds of event").wait_for(timeout=WAIT)
    assert held.locator("dt", has_text="objects").count() >= 1 and held.locator("dt", has_text="arrivals").count() == 1
    panel(pg, "The flow into it").locator("svg").first.wait_for(timeout=WAIT)          # its arrivals, as series
    panel(pg, "How its objects move").locator(".pm-grid-state[data-state=running]").wait_for(timeout=WAIT)
    little = panel(pg, "Little's law per state")
    little.locator("td", has_text="pending").first.wait_for(timeout=WAIT)
    assert little.locator("th", has_text="λ, arrived an hour").count() == 1 and little.locator("td[data-col='wip']").count() >= 2
    levels = panel(pg, "Behaviour over time: its objects in each state")
    levels.locator("svg").first.wait_for(timeout=WAIT)
    assert levels.locator(".lvl-error, [role=alert]").count() == 0 and "pending" in levels.inner_text()
    assert settled(pg) == []
    pg.close()


def test_v3_diagrams(browser, site):
    pg = opened(browser, site + "/diagrams?design=v3")
    present(pg, "Its process map", "Not on the map yet", "The same states as stocks and flows", "Its control loops")
    panel(pg, "Its process map").locator(".pm-grid-state[data-state=running]").first.wait_for(timeout=WAIT)
    pending = panel(pg, "Not on the map yet")
    pending.locator("td[data-col='source']", has_text="rds-feed").wait_for(timeout=WAIT)
    assert pending.locator("td[data-col='source']", has_text="ecs-feed").count() == 0       # explained: on the map
    assert settled(pg) == []
    pg.close()


def test_v3_an_unexplained_events_item(browser, site):
    pg = opened(browser, site + f"/{UX}/ec2-feed?design=v3")
    pg.locator("[data-page-head] h1", has_text="source: ec2-feed").wait_for(timeout=WAIT)   # by its fields
    present(pg, "Its journey through the steps", "The change drafted for it",
            "Why it came back: the reviewer's findings")
    panel(pg, "Why it came back").get_by_text("fold by the event's own time").wait_for(timeout=WAIT)   # follow, field
    panel(pg, "The change drafted for it").get_by_text("projection instance").wait_for(timeout=WAIT)
    head = pg.locator("[data-page-head]")                    # its head: a model query of the item's fields
    assert head.locator("[data-kind]").inner_text().strip() == UX and head.locator("dt", has_text="round").count() == 1
    first = head.locator("dt", has_text="first").locator("xpath=following-sibling::dd")      # a time, written as one
    assert not first.inner_text().replace(".", "").isdigit()
    assert settled(pg) == []
    pg.close()
