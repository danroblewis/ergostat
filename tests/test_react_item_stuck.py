"""Story 5 on the page (docs/stories/05-why-is-this-item-stuck.md), over the "Story 1 at 15 minutes" fixture with its
goal stuck (held=True: tasks-running-held, past its on-delay): a task's page says the stuck goal it is part of and
where its loop stops, draws its path on its process map in ink with where it is now ringed, its and its related
items' states as lanes, each goal on it against its setpoint on the same axis with the bad event marked in ink, then
its work log; with no page errors."""

from __future__ import annotations

import importlib.util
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
    from ergostat import state
    p = story1.build(tmp_path_factory.mktemp("story5-page") / "chirp", time.time(), held=True)
    state.record_delays(p, state.snapshot(p))
    task = story1.worked_task(p)
    server, url = web.serve(p, 0)
    try:
        yield url, task
    finally:
        server.shutdown()
        server.server_close()


def href(task: str) -> str:
    return "/item/" + "/".join(quote(s, safe="") for s in task.split("/"))


def test_a_task_s_page_says_why_it_is_stuck_on_one_time_axis(browser, site):
    url, task = site
    pg = opened(browser, url + href(task))
    pg.set_viewport_size({"width": 1280, "height": 900})
    stuck = pg.locator('article.panel[aria-label="Part of a stuck goal"]')
    stuck.get_by_text("tasks-running-held").first.wait_for(timeout=WAIT)
    assert "stopper" in stuck.inner_text()
    where = pg.locator('article.panel[aria-label="Where it is"]')
    where.locator('[data-state="running"][data-now]').wait_for(timeout=WAIT)
    assert where.locator('[data-move="activating>running"][data-path="on"]').count() == 1
    assert where.locator('[data-state="stopped"][data-path="off"]').count() == 1
    # (its fields now: its representative ones under its name, the rest beside where it is: stories 6 and 7)
    pg.locator('article.panel[aria-label="What it is"], article.panel[aria-label="Its other fields"]') \
        .get_by_text("FARGATE").first.wait_for(timeout=WAIT)
    lanes = pg.locator('article.panel[aria-label="Its timeline"]')
    lanes.locator(f'[data-lane="{task}"]').wait_for(timeout=WAIT)
    assert lanes.locator(f'[data-lane="{story1.WORKED}"]').count() == 1
    goal = pg.locator('article.panel[aria-label="Goal: tasks-running-held"]')
    goal.locator("[data-mark][data-lit]").first.wait_for(state="attached", timeout=WAIT)   # the bad event, in ink
    assert "past its on-delay" in goal.inner_text()
    # (a goal on what counts it now, story 7's readers: the provisioning stock no longer counts a running task)
    assert pg.locator('article.panel[aria-label="Goal: tasks-provisioning-held"]').count() == 0
    pg.locator('article.panel[aria-label="Its work log"]').wait_for(timeout=WAIT)
    assert not settled(pg)
