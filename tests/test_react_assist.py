"""The ladder's first move on the page (ergostat/assist.py): an Inbox entry of a person's role in assist, opened, shows
the questions its AI candidate proposes, each opening the Query page drafting it; after the person answers, what the
candidate would have decided and whether they agreed. Over the Story 1 fixture with Story 3's goal stuck (`--held`) and
the reviewer's role in assist; no AI is spent: the agent is tests/fake_ai.py, scripted."""

from __future__ import annotations

import importlib.util
import json
import time
from pathlib import Path
from urllib.parse import unquote

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, opened  # noqa: F401  (browser: the module's fixture)

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                                   reason="the React page is not built")]

_SPEC = importlib.util.spec_from_file_location("story1_build", Path(__file__).parent / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)

ROOT = Path(__file__).resolve().parent
SAID = {"questions": ["Which tasks stopped with an error in the last hour?", "How long has each been stopped?",
                      "Which cluster do they run on?"],
        "decision": {"done": 2, "why": "two of the stopped tasks have a known cause and can be closed"}}


PAGE = {"dashboard": {"title": "Stopped tasks", "panels": [
    {"title": "Tasks by state", "source": "model", "kind": "table", "size": "m",
     "query": "all | materialization task | states | as table"},
    {"title": "The reviewer and its candidate", "source": "model", "kind": "table", "size": "m",
     "query": "all | where kind = block and ladder | show name, ladder phase, agreement said | as table"}]}}


def serve(tmp_path, monkeypatch, answers, pages=False):
    script = tmp_path / "answers.json"
    script.write_text(json.dumps(answers))
    monkeypatch.setenv("ERGOSTAT_AI", str(ROOT / "fake_ai.py"))
    monkeypatch.setenv("ERGOSTAT_FAKE_AI", str(script))
    p = story1.build(tmp_path / "chirp", time.time(), held=True, assist=True, pages=pages)
    server, url = web.serve(p, 0)
    return p, url, server


@pytest.fixture
def site(tmp_path, monkeypatch):
    p, url, server = serve(tmp_path, monkeypatch, [SAID])
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def paged(tmp_path, monkeypatch):
    p, url, server = serve(tmp_path, monkeypatch, [SAID, PAGE], pages=True)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f'article.panel[aria-label="{title}"]')


def test_an_entry_in_assist_shows_questions_then_what_it_would_decide(browser, site):
    p, url = site
    entry = next(e for e in p.events.query(n=None, type="person.asked"))
    item = f"ergostat.inbox/person/reviewer@{entry['seq']}"
    pg = opened(browser, f"{url}/{item}")
    qs = panel(pg, "Questions you might have")
    qs.get_by_role("link", name=SAID["questions"][0]).wait_for(timeout=WAIT)
    decide = panel(pg, "What I'd decide")
    decide.get_by_text("its decision is shown after you answer").wait_for(timeout=WAIT)
    assert "known cause" not in decide.inner_text()
    href = qs.get_by_role("link", name=SAID["questions"][1]).get_attribute("href")
    assert "/query?source=model&q=" in href and unquote(href).endswith("# How long has each been stopped? !!make")
    # the person answers on the page
    asked = panel(pg, "What you are asked")
    asked.get_by_role("spinbutton").fill("3")
    asked.get_by_role("button", name="Done").click()
    decide.get_by_text("two of the stopped tasks have a known cause").wait_for(timeout=WAIT)
    decide.get_by_text("done 3: not the same").wait_for(timeout=WAIT)
    c = p.events.query(n=None, type="ladder.compared")
    assert len(c) == 1 and c[0]["data"]["agree"] is False
    # its question opens the Query page, the drafting line in its box
    qs.get_by_role("link", name=SAID["questions"][1]).click()
    pg.wait_for_url("**/query?**", timeout=WAIT)
    pg.get_by_test_id("query-drafts").wait_for(timeout=WAIT)


def test_with_pages_on_a_question_opens_the_entry_drafted_for_it(browser, paged):
    p, url = paged
    entry = next(e for e in p.events.query(n=None, type="person.asked"))
    item = f"ergostat.inbox/person/reviewer@{entry['seq']}"
    pg = opened(browser, f"{url}/{item}")
    qs = panel(pg, "Questions you might have")
    qs.get_by_role("link", name=SAID["questions"][2]).click()
    panel(pg, "Tasks by state").wait_for(timeout=WAIT)
    panel(pg, "The reviewer and its candidate").wait_for(timeout=WAIT)
    pg.get_by_test_id("page-draft").get_by_text("Shown unsaved").wait_for(timeout=WAIT)
    asked = [e["data"] for e in p.events.query(n=None, type="ergostat.question.asked")]
    assert asked == [{**asked[0], "question": SAID["questions"][2], "investigated": item, "suggested": "reviewer-ai"}]
