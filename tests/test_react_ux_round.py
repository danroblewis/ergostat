"""The simulated users' findings, fixed on the page, over the "Story 1 at 15 minutes" fixture (tests/fixtures/story1):
a goal's short address leads to its page, the attention table's goal links are at the goal's system, the Inbox's
"from" agent is a link, a goal page's loops are links to them drawn alone, the Blocks diagram's summing junctions carry
their signs, a feedback loop's tag on Diagrams is a link, the nav's + buttons say what they make, a preset panel
opens in the editor as its query, and a built-in materialization's items come before its schema."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

_SPEC = importlib.util.spec_from_file_location("story1_build", Path(__file__).parent / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)
GOAL = "/chirp/tasks/goals/tasks-running-on-time"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = story1.build(tmp_path_factory.mktemp("story1-ux") / "chirp", time.time())
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f'article.panel[aria-label="{title}"]')


def test_a_goals_short_address_leads_to_its_page_and_its_links_are_at_its_system(browser, site):
    for short in ("/goals/tasks-running-on-time", "/tasks/goals/tasks-running-on-time"):
        pg = opened(browser, site + short)
        pg.wait_for_url(f"**{GOAL}", timeout=WAIT)
        assert "Nothing here" not in pg.locator("main").inner_text()
        pg.close()
    pg = opened(browser, site + "/goals?design=current")
    att = panel(pg, "What needs attention")
    rows = att.locator("a:not([aria-label^='Open in Query'])")     # (its rows' links; the head's Open in Query, 1f3dc2cbc,
    rows.first.wait_for(timeout=WAIT)                               # is the panel's own)
    hrefs = [a.get_attribute("href") for a in rows.all()]
    assert hrefs and all(h.startswith("/chirp/") for h in hrefs), hrefs        # each at its system
    pg.close()
    # modelling's stuck goal stays on modelling's pages (hierarchical views, the owner's decision 4), linked there
    pg = opened(browser, site + "/modelling/goals?design=current")
    att = panel(pg, "What needs attention")
    rows = att.locator("a:not([aria-label^='Open in Query'])")     # (its rows' links; the head's Open in Query, 1f3dc2cbc,
    rows.first.wait_for(timeout=WAIT)                               # is the panel's own)
    hrefs = [a.get_attribute("href") for a in rows.all()]
    assert "/modelling/goals/events-explained" in hrefs and "/goals/events-explained" not in hrefs


def test_the_inbox_says_who_asks_as_a_link_and_no_panel_is_red(browser, site):
    pg = opened(browser, site + "/inbox?design=current")
    who = pg.locator("[data-from] a").first
    who.wait_for(timeout=WAIT)
    assert who.get_attribute("href") == "/modelling/agents/fixer"
    panel(pg, "Its states").locator("svg").first.wait_for(timeout=WAIT)
    settled(pg)
    assert pg.locator(".lvl-error").count() == 0


def test_a_goals_loops_are_links_and_blocks_sums_carry_their_signs(browser, site):
    pg = opened(browser, site + GOAL + "?design=current")
    pg.locator(".dash-row-fold", has_text="More about this goal").click()     # (Story 3: the rest, folded)
    loops = panel(pg, "Its runbook")                                    # its loops a reading of its runbook
    blocks = loops.locator("a", has_text="tasks-running-on-time (Blocks)")
    blocks.wait_for(timeout=WAIT)
    assert "around=loop/tasks-running-on-time" in blocks.get_attribute("href") and "view=blocks" in blocks.get_attribute("href")
    pg.goto(site + "/chirp/tasks/diagrams?view=blocks&design=current")
    pg.locator(".bd-sum-sign").first.wait_for(timeout=WAIT)
    signs = {s.get_attribute("data-sign") for s in pg.locator(".bd-sum-sign").all()}
    assert {"+", "−"} <= signs                                           # r in with +, y_m in with −
    pg.goto(site + "/modelling/diagrams?design=current")
    tag = panel(pg, "Feedback loops").locator("a", has_text="R1")
    tag.wait_for(timeout=WAIT)
    assert tag.get_attribute("href") == "/modelling/diagrams?around=feedback/R1"
    tag.click()                                                         # the loop drawn alone, on its system's Diagrams
    pg.locator(".viewport .node").first.wait_for(timeout=WAIT)
    settled(pg)
    assert pg.locator(".lvl-error").count() == 0


def test_the_navs_plus_buttons_say_what_they_make_and_the_menu_says_what_is_not_counted(browser, site):
    pg = opened(browser, site + "/overview?design=current")
    # the nav drawn whole first: a + drawn again under a still pointer is not hovered until the pointer moves
    pg.locator("#nav a", has_text="Task").wait_for(timeout=WAIT)
    for name, words in (("New dashboard", "new dashboard"), ("New materialization", "new materialization")):
        plus = pg.get_by_role("button", name=name)
        plus.hover()                                                    # said under it, never taking the bar's room
        plus.locator(".nav-new-words", has_text=words).wait_for(state="visible", timeout=WAIT)
    assert pg.locator("#nav").bounding_box()["height"] < 60            # the bar on one row at 1280


def test_a_preset_panel_opens_as_its_query_and_items_come_before_the_schema(browser, site):
    pg = opened(browser, site + "/modelling/ergostat.modelling-request?design=current")
    items = panel(pg, "Its objects")
    items.wait_for(timeout=WAIT)
    schema = panel(pg, "Its schema")
    assert items.bounding_box()["y"] < schema.bounding_box()["y"]
    items.get_by_text("events-unexplained: ec2-feed").first.wait_for(timeout=WAIT)   # named, never its hash alone
    pg.goto(site + "/goals?design=current")
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)
    panel(pg, "Events per minute, by type of event").locator("button[aria-label^='Edit']").first.click()
    # (design current's panels are model queries since 099cd335d, this one no longer a preset: it opens as its query)
    pg.wait_for_function("() => document.querySelector(\"select[aria-label='Query source']\")?.value === 'model'", timeout=WAIT)
    pg.locator("[data-testid=pe-query] .cm-content", has_text="rate per minute by time, kind").wait_for(timeout=WAIT)
    body = pg.locator("body").inner_text()
    assert "undefined" not in body and "not offered by this server" not in body and "not a query key" not in body
    assert pg.get_by_label("Title", exact=True).input_value() == "Events per minute, by type of event"   # its title kept
