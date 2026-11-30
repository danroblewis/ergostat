"""Words filled from a panel's answer, on the page (the Design Bible 4.3: `says:`, a stat's `of`, a table column's
`text`; web/ui/src/lib/says.ts): the panel's line under its heading a sentence of its rows, in its note's place; its
note kept when nothing can be said; a diagram's from a query of its own; and the designs' sentences drawn."""

from __future__ import annotations

import re
import time

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_panel_says import GOOD, model
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401
from playwright.sync_api import expect  # noqa: E402  (after test_react_pages: skipped without it)

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

UNSAID = """\
      - panel: table
        title: Unsaid
        note: the note, when nothing can be said
        query: {sql: "select id from item_list where projection = 'task' and state = 'nowhere'"}
        says: "the first is {id}"
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    f = model(tmp_path_factory.mktemp("says"), GOOD + UNSAID)
    p = Project(mdl.load(f.parent))
    now = time.time()
    for n in range(1, 4):
        for j, s in enumerate(("arrived", "started", "stopped")[:n]):
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n}, at=now - 600 + 60 * n + 10 * j)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f'article.panel[aria-label="{title}"]')


def test_a_panel_says_its_rows_a_stat_its_line_a_cell_its_words(browser, site):
    pg = opened(browser, site + "/said")
    tasks = panel(pg, "Tasks")
    says = tasks.locator("[data-says]")
    expect(says).to_have_text(re.compile(r"^3 tasks, \d+ events; the first task/\d is (pending|running|stopped)$"), timeout=WAIT)
    tasks.locator("td[data-col=state]", has_text=re.compile(r"^(pending|running|stopped) \(\d+ events\)$")).first.wait_for(timeout=WAIT)
    of = panel(pg, "Counts").locator("[data-of]")
    expect(of).to_have_text(re.compile(r"^the first since \d\d:\d\d"), timeout=WAIT)
    expect(panel(pg, "Its map").locator("[data-says]")).to_have_text(re.compile(r"^3 tasks now$"), timeout=WAIT)
    unsaid = panel(pg, "Unsaid")
    expect(unsaid.locator(".panel-note")).to_have_text("the note, when nothing can be said", timeout=WAIT)
    assert unsaid.locator("[data-says]").count() == 0
    assert settled(pg) == []
    pg.close()


def test_the_designs_say_their_sentences(browser, site):
    pg = opened(browser, site + "/task?design=v1")
    states = panel(pg, "Its objects in each state")
    expect(states.locator("[data-says]")).to_contain_text("objects in its 3 states now", timeout=WAIT)
    assert settled(pg) == []
    pg.close()
