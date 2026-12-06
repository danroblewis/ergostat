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
    assert "Ask about this page" in box.inner_text() and "page-answers, program (rung 4)" in box.inner_text()
    area = box.locator("textarea")
    area.fill("what is on this page")
    area.press("Enter")
    pg.wait_for_function("() => /The page asks/.test(document.querySelector('[data-testid=query-assistant]')?.innerText"
                         " || '')", timeout=WAIT * 2)
    said = box.inner_text()
    assert "what is on this page" in said and "page-answers, program (rung 4)" in said
    assert settled(pg) == []


def test_off_the_page_says_how_to_turn_it_on(browser, tmp_path):
    dest = tmp_path / "chirp"
    p = story1.build(dest, time.time())
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + "/query")
        pg.locator("[data-testid=assistant-off]").wait_for(timeout=WAIT)
        assert "assistant: ask" in pg.locator("[data-testid=assistant-off]").inner_text()
        assert settled(pg) == []
    finally:
        server.shutdown()
        server.server_close()
