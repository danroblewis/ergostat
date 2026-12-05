"""The Goals and Agents pages are the list pages of the built-in projections ergostat.goal and ergostat.agent, a goal's
and an agent's page their objects' item pages, and the nav bar is in three sections: ergostat's irreducible pages, its
own projections' pages and the ergostat menu of its other built-ins, then the owner's (SPEC §4f, *The nav bar*).

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_model_objects.py
"""

from __future__ import annotations

import time

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, heading, opened, project_with_items, settled  # noqa: F401

pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def objs(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("objs") / "first-loop")
    now = time.time()
    p.events.add("loop.off", item="inbox-short", source="ergostat", data={"value": 30, "setpoint": "<= 20", "error": 10},
                 at=now - 400)
    p.events.add("loop.holding", item="inbox-short", source="ergostat", data={"value": 12, "setpoint": "<= 20", "error": 0},
                 at=now - 100)
    s = p.events.add("agent.started", item="worker", source="ergostat", data={}, at=now - 90)
    p.events.add("agent.ran", item="worker", source="ergostat", causedby=s["id"], data={"seconds": 1, "note": "5 handled"},
                 at=now - 89)
    server, url = web.serve(p, 0)                                       # (it records the model: model.changed)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def sections(pg) -> list[list[str]]:
    return [[x.strip() for x in s.locator("a, .menu-btn").all_inner_texts()]
            for s in pg.locator("#nav .nav-section").all()]


def test_the_nav_bar_is_ergostats_then_its_projections_then_the_owners(browser, objs):
    pg = opened(browser, objs + "/overview")
    pg.wait_for_selector("#nav a:has-text('Ticket')", timeout=WAIT)
    got = sections(pg)
    assert got[0] == ["Overview", "Diagrams", "Query"]
    assert got[1] == ["Since", "Progress", "Forecast", "Focus"]          # the perspectives (docs/stories/16 to 19)
    assert got[2] == ["Inbox", "Goals", "Agents", "ergostat"]
    assert got[3] == ["ticket"]
    assert pg.locator("#nav .nav-bar-sep").count() == 3
    pg.locator("#nav .nav-ergostat .menu-btn").click()                    # ergostat's other built-in projections
    words = [x.strip() for x in pg.locator("#nav .nav-ergostat .menu-item").all_inner_texts()]
    assert any(w.startswith("Runs") for w in words) and any(w.startswith("Model changes") for w in words)
    assert any(w.startswith("Engine faults") for w in words) and any(w.startswith("Model reloads") for w in words)
    assert not any(w.startswith(("Goals", "Agents", "Inbox")) for w in words)
    pg.locator("#nav .nav-ergostat .menu-item", has_text="Runs").click()
    pg.wait_for_url("**/ergostat.run", timeout=WAIT)
    try:
        pg.locator(".panel-kind-table:has(input[type=search])").first.wait_for(timeout=WAIT)
    except Exception:
        print(pg.locator("#main").inner_text()[:2000], pg.errs)
        raise
    assert settled(pg) == []
    pg.close()


def test_the_goals_page_is_the_goal_projections_list_with_the_goals_own_panels(browser, objs):
    pg = opened(browser, objs + "/goals")
    pg.locator("[data-panel=summary] .page-head h1", has_text="Goals").wait_for(timeout=WAIT)
    assert heading(pg).startswith("Goals")
    for kind in ("graph", "table"):                                   # (table: its schema, the goals, the attention, its items)
        pg.locator(f".panel-kind-{kind}").first.wait_for(timeout=WAIT)
    link = pg.locator(".panel-kind-table:has(input[type=search]) a", has_text="inbox-short").first
    link.wait_for(timeout=WAIT)
    assert (link.get_attribute("href") or "").endswith("/goals/inbox-short")   # its object's page: the goal's own
    assert "Goals" in pg.locator("#nav a.on").inner_text()
    assert settled(pg) == []
    pg.close()


def test_a_goals_page_is_its_objects_item_page_and_old_links_lead_there(browser, objs):
    for start in ("/goals/inbox-short", "/item/ergostat.goal/inbox-short"):
        pg = opened(browser, objs + start)
        pg.wait_for_url("**/goals/inbox-short", timeout=WAIT)
        assert heading(pg).split()[-1] == "inbox-short"          # (its head: the kind word, goal, before its name)
        for kind in ("document", "log"):
            pg.locator(f".panel-kind-{kind}").first.wait_for(timeout=WAIT)
        pg.locator(".dash-row-fold", has_text="More about this goal").click()    # (Story 3: the rest, folded)
        pg.locator("[data-panel=runbook] .general-fields").wait_for(timeout=WAIT)     # its runbook: a goal's readings
        pg.locator("[data-panel=parts] tbody tr", has_text="controller").wait_for(timeout=WAIT)   # its loop, in order
        pg.locator(".panel-kind-log", has_text="loop.off").wait_for(timeout=WAIT)   # each crossing
        assert "Goals" in pg.locator("#nav a.on").inner_text()
        assert settled(pg) == []
        pg.close()


def test_the_agents_page_is_the_agent_projections_list(browser, objs):
    pg = opened(browser, objs + "/agents")
    pg.locator("[data-panel=summary] .page-head h1", has_text="Agents").wait_for(timeout=WAIT)
    assert heading(pg).startswith("Agents")
    pg.locator("[data-panel=ladder].panel-kind-stat .general-stats").first.wait_for(timeout=WAIT)   # a tile a rung
    link = pg.locator(".panel-kind-table:has(input[type=search]) a", has_text="worker").first
    link.wait_for(timeout=WAIT)
    assert (link.get_attribute("href") or "").endswith("/agents/worker")
    assert settled(pg) == []
    pg.close()
