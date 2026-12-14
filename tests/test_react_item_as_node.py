"""Story 6 on the page, over the "Story 1 at 15 minutes" fixture with its goal stuck: a materialization's list of objects comes
first on its page, with the rest folded while the address chooses a state."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, opened  # noqa: F401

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

def test_a_list_filtered_to_a_state_leads_with_its_objects_and_folds_the_rest(browser, site):  # noqa: F811
    url, _task = site
    pg = opened(browser, url + "/task?var-state=running")
    objects = pg.locator('article.panel[aria-label="Its objects"]')
    objects.locator("tbody tr").first.wait_for(timeout=WAIT)
    about = pg.locator("section.dash-row[aria-label='About this kind of item']")
    assert about.get_attribute("class").split().count("is-folded") == 1        # (a state chosen: folded)
    pg = opened(browser, url + "/task")
    pg.locator("section.dash-row[aria-label='About this kind of item']").wait_for(timeout=WAIT)
    assert "is-folded" not in (pg.locator("section.dash-row[aria-label='About this kind of item']")
                               .get_attribute("class") or "")
