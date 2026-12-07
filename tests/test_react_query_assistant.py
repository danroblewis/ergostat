"""The Query page's assistant, on the page (story 22; ergostat/query/assistant.py, pages/query/Assistant.tsx): *Ask
about this page* under the answer, its conversation drawn by the Transcript (C18) and C18's own box; what the owner
says is answered with the page as it is, and a change asked for is previewed (exact, then simulated, said in words)
and proposed. Over the Story 1 fixture with modelling's `assistant: ask`; no AI (the program rung answers)."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401  (browser: the module's fixture)

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                                   reason="the React page is not built")]

_SPEC = importlib.util.spec_from_file_location("story1_build", Path(__file__).parent / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)


@pytest.fixture
def site(tmp_path):
    dest = tmp_path / "chirp"
    story1.build(dest, time.time())
    y = dest / "ergostat.yaml"
    y.write_text(y.read_text().replace("      accept: all\n", "      accept: all\n      assistant: ask\n", 1))
    p = Project(mdl.load(dest))
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def test_asking_about_the_page_is_answered_in_its_conversation(browser, site):
    p, url = site
    pg = opened(browser, url + "/query")
    box = pg.locator("[data-testid=query-assistant]")
    box.wait_for(timeout=WAIT)
    pg.get_by_test_id("query-ask-link").wait_for(timeout=WAIT)             # (on: its link in the page's head)
    assert "Ask about this page" in box.inner_text() and "page-answers, program (rung 4)" in box.inner_text()
    area = box.locator("textarea")
    area.fill("what is on this page")
    area.press("Enter")
    pg.wait_for_function("() => /The page asks/.test(document.querySelector('[data-testid=query-assistant]')?.innerText"
                         " || '')", timeout=WAIT * 2)
    said = box.inner_text()
    assert "what is on this page" in said and "page-answers, program (rung 4)" in said
    assert settled(pg) == []


def test_off_the_page_shows_nothing_of_it(browser, tmp_path):
    """The owner's, 2026-12-06: "The assistant is off in this project: …" is template ink: off, the page shows nothing
    of the assistant, not even its link in the head."""
    dest = tmp_path / "chirp"
    p = story1.build(dest, time.time())
    server, url = web.serve(p, 0)
    try:
        pg = browser.new_page(viewport={"width": 1400, "height": 900})
        pg.errs = []
        pg.on("pageerror", lambda e: pg.errs.append(f"page error: {e}"))
        with pg.expect_response(lambda r: "/api/assistant" in r.url and r.request.method == "GET", timeout=WAIT):
            pg.goto(url + "/query", wait_until="load")                  # (its state asked, and answered: off)
        pg.get_by_test_id("slice-view").wait_for(timeout=WAIT)
        assert pg.locator("[data-testid=assistant-off], [data-testid=query-assistant], #ask").count() == 0
        assert pg.get_by_test_id("query-ask-link").count() == 0
        assert settled(pg) == []
    finally:
        server.shutdown()
        server.server_close()
