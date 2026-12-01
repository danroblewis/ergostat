"""Story 4 on the page (docs/stories/04-item-work-log.md), over the "Story 1 at 15 minutes" fixture: a task's page leads
with its head and then its work log, its own events, the owner's Claude Code session on it (its conversation opened in
place, drawn as the Transcript draws it) and the fixer's run that took it (its log opened in place); the show variable
narrows it to the runs. ``STORY_SHOTS=DIR`` keeps a screenshot of it at 1280 wide, light and dark."""

from __future__ import annotations

import importlib.util
import os
import time
from pathlib import Path
from urllib.parse import quote

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

_SPEC = importlib.util.spec_from_file_location("story1_build", Path(__file__).parent / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = story1.build(tmp_path_factory.mktemp("story4-page") / "chirp", time.time())
    task = story1.worked_task(p)
    server, url = web.serve(p, 0)
    try:
        yield url, task
    finally:
        server.shutdown()
        server.server_close()


def href(task: str) -> str:
    return "/item/" + "/".join(quote(s, safe="") for s in task.split("/"))


def test_a_task_s_page_leads_with_its_work_log_its_session_and_its_run_opening_in_place(browser, site):
    url, task = site
    pg = opened(browser, url + href(task))
    pg.set_viewport_size({"width": 1280, "height": 900})
    log = pg.locator('article.panel[aria-label="Its work log"]')
    session = log.locator(f'[data-row="session"][data-item="{story1.WORKED}"]')
    session.wait_for(timeout=WAIT)
    run = log.locator('[data-row="run"]').first
    run.wait_for(timeout=WAIT)
    assert log.locator('[data-row="event"], .history-entry:not(.history-folded)').count() > 0     # its own events
    assert "AI session" in session.inner_text() and "2 turns" in session.inner_text()
    assert "run of fixer" in run.inner_text() and "7 moves, none late" in run.inner_text()
    heads = pg.locator("article.panel").all_inner_texts()
    assert not any(t.startswith("History") for t in heads)                 # (History is the work log now, moved up)
    session.locator("[data-open]").click()                                 # its conversation, in place
    said = session.locator("[data-opened-transcript]")
    said.wait_for(timeout=WAIT)
    said.get_by_text("long-running").wait_for(timeout=WAIT)
    assert "Bash" in said.inner_text()
    run.locator("[data-open]").click()                                     # its log's end, in place
    tail = run.locator("[data-opened-log] pre.log-tail")
    tail.wait_for(timeout=WAIT)
    assert tail.inner_text().rstrip().endswith("7 moves, none late") and "checking" not in tail.inner_text()
    shots = os.environ.get("STORY_SHOTS")
    if shots:
        for theme in ("light", "dark"):
            pg.emulate_media(color_scheme=theme)
            pg.mouse.move(0, 0)
            pg.locator("[data-page-head]").first.scroll_into_view_if_needed()
            pg.evaluate("document.querySelectorAll('*').forEach(e => { if (e.scrollTop) e.scrollTop = 0; })")
            pg.wait_for_timeout(300)
            pg.screenshot(path=str(Path(shots) / f"story4-head-{theme}.png"))
            session.scroll_into_view_if_needed()
            pg.wait_for_timeout(300)
            pg.screenshot(path=str(Path(shots) / f"story4-work-log-{theme}.png"))
    assert not settled(pg)


def test_the_show_variable_narrows_the_work_log_to_its_runs(browser, site):
    url, task = site
    pg = opened(browser, url + href(task) + "?var-show=runs")
    log = pg.locator('article.panel[aria-label="Its work log"]')
    log.locator('[data-row="run"]').first.wait_for(timeout=WAIT)
    settled(pg, 800)
    assert log.locator('[data-row="session"]').count() == 0
    assert log.locator(".history-entry:not(.history-folded)").count() == 0
    assert not pg.errs
