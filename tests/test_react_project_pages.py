"""The project's own pages on the page (SPEC §4f, *The project's own pages*): a default page edited in place is saved
either for this one (where Save wrote before) or for every such page in the project (`pages:` in the main
ergostat.yaml), and then drawn in every other system or projection over the design's, under a dashboard the model names
for one; edit mode says which level a page is drawn from, reverts it to the design's, and copies the project's pages
as a design.

It needs Playwright and a Chromium, as the smoke suite (tests/test_react_pages.py) does."""

from __future__ import annotations

import json
import time

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401
from tests.test_react_systems import INTAKE, MAIN

pytestmark = pytest.mark.slow


def served(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(MAIN)
    (tmp_path / "intake.yaml").write_text(INTAKE)
    p = Project(mdl.load(tmp_path))
    now = time.time()
    p.events.add("ticket.new", item="factory/intake/ticket/1", data={"state": "new", "title": "first"}, at=now - 300)
    p.events.add("note.open", item="factory/qa/note/7", data={"state": "open", "title": "a note"}, at=now - 200)
    return web.serve(p, 0)


def editing(pg):
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    return pg.get_by_role("toolbar", name="Editing this dashboard")


def saved(pg):
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)


def test_an_overview_saved_for_every_overview_is_drawn_in_another_system(browser, tmp_path):
    server, url = served(tmp_path)
    try:
        pg = opened(browser, url + "/factory/intake/overview")          # intake's own, saved for it alone first
        pg.locator(".panel[aria-label='At a glance']").wait_for(timeout=WAIT)
        bar = editing(pg)
        assert bar.locator("button[data-save=one]").inner_text() == "Save for this overview (intake)"
        assert bar.locator("button[data-save=every]").inner_text() == "Save for every overview in this project"
        assert bar.get_by_test_id("drawn-from").inner_text() == "drawn from: design current"
        pg.get_by_role("button", name="Remove At a glance").click()
        bar.locator("button[data-save=one]").click()
        saved(pg)

        pg.goto(url + "/factory/qa/overview")                             # qa's: saved for every overview
        pg.locator(".panel[aria-label='Health']").wait_for(timeout=WAIT)
        bar = editing(pg)
        pg.get_by_role("button", name="Remove Health").click()
        bar.locator("button[data-save=every]").click()
        saved(pg)
        main = (tmp_path / "ergostat.yaml").read_text()
        assert main.startswith(MAIN) and "\npages:\n  overview:\n" in main and '"title": "Health"' not in main.split("pages:")[1]
        assert "pages:" not in (tmp_path / "intake.yaml").read_text()

        pg.goto(url + "/factory/delivery/overview")                       # another system's: the project's
        pg.locator(".panel[aria-label='At a glance']").wait_for(timeout=WAIT)
        assert pg.locator(".panel[aria-label='Health']").count() == 0
        bar = editing(pg)
        assert bar.get_by_test_id("drawn-from").inner_text() == "drawn from: this project's overview (over design current)"
        assert bar.get_by_role("button", name="Revert to the design's").is_visible()
        bar.get_by_role("button", name="Cancel").click()
        choice = pg.locator("#when select[aria-label='Page design']")
        assert choice.input_value() == "yours"                             # the project's own pages: a choice of the select
        pg.goto(url + "/factory/delivery/overview?design=v5")             # a design by name: its own pages, to compare
        bar = editing(pg)
        assert bar.get_by_test_id("drawn-from").inner_text() == "drawn from: design v5"
        assert bar.get_by_role("button", name="Revert to the design's").count() == 0
        bar.get_by_role("button", name="Cancel").click()
        choice.select_option("yours")                                     # and back to yours, over the project's design
        pg.locator(".panel[aria-label='At a glance']").wait_for(timeout=WAIT)
        assert pg.locator(".panel[aria-label='Health']").count() == 0
        pg.goto(url + "/factory/intake/overview?design=current")          # one system's own still wins
        pg.locator(".panel[aria-label='Health']").wait_for(timeout=WAIT)
        assert pg.locator(".panel[aria-label='At a glance']").count() == 0

        pg.goto(url + "/factory/delivery/overview?design=yours")          # back to the design's: it asks first
        pg.locator(".panel[aria-label='At a glance']").wait_for(timeout=WAIT)
        bar = editing(pg)
        asked = []
        pg.once("dialog", lambda d: (asked.append(d.message), d.dismiss()))
        bar.get_by_role("button", name="Revert to the design's").click()
        pg.wait_for_timeout(300)
        assert asked and "every overview in every system" in asked[0], asked
        assert "\npages:\n" in (tmp_path / "ergostat.yaml").read_text()   # dismissed: nothing taken out
        pg.once("dialog", lambda d: d.accept())
        bar.get_by_role("button", name="Revert to the design's").click()
        saved(pg)
        pg.locator(".panel[aria-label='Health']").wait_for(timeout=WAIT)
        assert "pages:" not in (tmp_path / "ergostat.yaml").read_text()
        assert settled(pg) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()


def test_an_item_page_saved_for_every_item_of_every_projection_and_copied_as_a_design(browser, tmp_path):
    server, url = served(tmp_path)
    try:
        pg = opened(browser, url + "/factory/intake/ticket/1")
        pg.locator(".panel[aria-label='Its work log']").wait_for(timeout=WAIT)
        bar = editing(pg)
        assert bar.locator("button[data-save=one]").inner_text() == "Save for every ticket item"
        assert bar.locator("button[data-save=every]").inner_text() == "Save for every item of every projection"
        pg.get_by_role("button", name="Remove Its work log").click()
        bar.locator("button[data-save=every]").click()
        saved(pg)
        assert "\npages:\n  item:\n" in (tmp_path / "ergostat.yaml").read_text()

        pg.goto(url + "/factory/qa/note/7")                               # another projection's item: the project's
        pg.locator(".panel").first.wait_for(timeout=WAIT)
        pg.wait_for_timeout(1500)
        assert pg.locator(".panel[aria-label='Its work log']").count() == 0
        bar = editing(pg)
        assert bar.get_by_test_id("drawn-from").inner_text() == "drawn from: this project's item page (over design current)"
        with pg.expect_download(timeout=WAIT) as got:
            bar.get_by_role("button", name="Copy as a design").click()
        design = json.loads(open(got.value.path()).read())
        assert set(design) == {"about", "pages", "items"} and list(design["pages"]) == ["item"]
        flat = [y for x in design["pages"]["item"]["panels"] for y in (x["panels"] if "row" in x else [x])]   # (its rows')
        ids = [x["id"] for x in flat]
        assert len(ids) == len(set(ids)) and "Its work log" not in [x.get("title") for x in flat]
        assert settled(pg) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()
