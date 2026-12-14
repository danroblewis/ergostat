"""One item's own page on the page (SPEC §4f, *One item's own page*): an item's page edited in place is saved for this
item only (under its materialization, by its key), for every item of its materialization, or for every item of every
materialization; saved for one, another item of the same materialization is unchanged, edit mode says it is drawn from this
item's own, and Revert drops it to the next level. A goal's page says the same levels in a goal's words.

It needs Playwright and a Chromium, as the smoke suite (tests/test_react_pages.py) does."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401
from tests.test_react_project_pages import editing, saved
from tests.test_react_systems import INTAKE, MAIN

pytestmark = pytest.mark.slow


def served(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(MAIN)
    (tmp_path / "intake.yaml").write_text(INTAKE)
    p = Project(mdl.load(tmp_path))
    now = time.time()
    p.events.add("ticket.new", item="factory/intake/ticket/1", data={"state": "new", "title": "first"}, at=now - 300)
    p.events.add("ticket.new", item="factory/intake/ticket/2", data={"state": "new", "title": "second"}, at=now - 250)
    return web.serve(p, 0)


def test_an_item_page_saved_for_this_item_only_leaves_another_unchanged_and_reverts(browser, tmp_path):
    server, url = served(tmp_path)
    try:
        pg = opened(browser, url + "/factory/intake/ticket/1")
        pg.locator(".panel[aria-label='Its work log']").wait_for(timeout=WAIT)
        bar = editing(pg)
        assert bar.locator("button[data-save=item]").inner_text() == "Save for this item only (1)"
        assert bar.locator("button[data-save=one]").inner_text() == "Save for every ticket item"
        assert bar.locator("button[data-save=every]").inner_text() == "Save for every item of every materialization"
        pg.get_by_role("button", name="Remove Its work log").click()
        bar.locator("button[data-save=item]").click()
        saved(pg)
        text = (tmp_path / "intake.yaml").read_text() + (tmp_path / "ergostat.yaml").read_text()
        assert "\n    dashboards:\n      items:\n        \"1\":\n" in text and "pages:" not in text
        pg.wait_for_timeout(1500)
        assert pg.locator(".panel[aria-label='Its work log']").count() == 0

        pg.goto(url + "/factory/intake/ticket/2")                         # the same materialization's other item: as it was
        pg.locator(".panel[aria-label='Its work log']").wait_for(timeout=WAIT)
        bar = editing(pg)
        assert bar.get_by_test_id("drawn-from").inner_text() == "drawn from: ergostat's default"
        assert bar.locator("button[data-save=revert]").count() == 0
        bar.get_by_role("button", name="Cancel").click()

        pg.goto(url + "/factory/intake/ticket/1")                         # back to the first: its own, then reverted
        pg.locator(".panel").first.wait_for(timeout=WAIT)
        bar = editing(pg)
        assert bar.get_by_test_id("drawn-from").inner_text() == "drawn from: this item's own"
        pg.once("dialog", lambda d: d.accept())                           # (it asks first)
        bar.get_by_role("button", name="Revert", exact=True).click()
        saved(pg)
        pg.locator(".panel[aria-label='Its work log']").wait_for(timeout=WAIT)
        assert "items:" not in (tmp_path / "ergostat.yaml").read_text()
        assert settled(pg) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()


def test_a_goals_page_says_this_goal_only_and_every_goal(browser, tmp_path):
    server, url = served(tmp_path)
    try:
        pg = opened(browser, url + "/goals/some-runs")
        pg.locator(".panel").first.wait_for(timeout=WAIT)
        bar = editing(pg)
        assert bar.locator("button[data-save=item]").inner_text() == "Save for this goal only (some-runs)"
        assert bar.locator("button[data-save=one]").inner_text() == "Save for every goal"
        bar.get_by_role("button", name="Cancel").click()
        assert settled(pg) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()
