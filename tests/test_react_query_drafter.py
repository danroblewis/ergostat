"""The query drafter in the page (the owner, 2026-11-30): a `# ... !!make` line in a query box, run, is drafted by the
AI agent instead of run, on the Query page and in the panel editor alike; the draft's source, query, kind and options
fill the box, the comment stays without !!make, and a link goes to the drafter's session. No AI is spent: the agent
is tests/fake_ai.py, scripted.

It needs Playwright and a Chromium, as the smoke suite (tests/test_react_pages.py) does."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import yaml

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_component_query import BOARD, added, editing, saved
from tests.test_react_pages import WAIT, browser, opened  # noqa: F401  (browser: the module's fixture)

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                                   reason="the React page is not built")]

ROOT = Path(__file__).resolve().parent
ASK = "# a histogram of the tasks' events !!make"
SQL = "select id, events from item_list where materialization = 'task'"
ANSWERS = [{"try": {"source": "model", "query": "chirp | materialization task | states | as table"}},
           {"draft": {"source": "sql", "query": SQL, "kind": "distribution", "why": "each task's events, spread"}}]


@pytest.fixture
def site(tmp_path, monkeypatch):
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)          # (its modelling has ai: true)
    (d / "ergostat.yaml").write_text((d / "ergostat.yaml").read_text() + BOARD)
    p = Project(mdl.load(d))
    for n, states in ((1, ("arrived", "started")), (2, ("arrived",)), (3, ("arrived", "started", "stopped"))):
        for s in states:
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n})
    script = tmp_path / "answers.json"
    script.write_text(json.dumps(ANSWERS))
    monkeypatch.setenv("ERGOSTAT_AI", str(ROOT / "fake_ai.py"))
    monkeypatch.setenv("ERGOSTAT_FAKE_AI", str(script))
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def test_the_query_page_drafts_a_make_line_and_runs_the_draft(browser, site):
    p, url = site
    pg = opened(browser, url + "/query?q=")   # (an empty box: else it opens on $system)
    pg.locator(".query-box .cm-content").click()
    pg.keyboard.type(ASK)
    pg.keyboard.press("Escape")
    pg.get_by_test_id("query-drafts").wait_for(timeout=WAIT)                  # "Run drafts a query with AI"
    pg.get_by_role("button", name=re.compile("^Run")).click()
    pg.wait_for_function("() => new URLSearchParams(location.search).get('kind') === 'distribution'", timeout=WAIT)
    asked = {k: v[0] for k, v in parse_qs(urlparse(pg.url).query).items()}
    assert asked["source"] == "sql" and asked["q"] == "# a histogram of the tasks' events\n" + SQL
    said = pg.get_by_test_id("qe-draft")
    said.get_by_text(re.compile("Drafted as distribution from sql")).wait_for(timeout=WAIT)
    link = said.get_by_role("link", name="Its session")
    assert "query-drafter" in link.get_attribute("href") and "AI agent (rung 1)" in said.inner_text()
    pg.locator(".query-drawn .panel-kind-distribution").wait_for(timeout=WAIT)   # the draft run, its comment ignored
    assert p.events.query(n=None, item="query-drafter", type="agent.ran")


def test_the_panel_editor_drafts_the_panel_s_query_kind_and_options(browser, site):
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "table", "Drafted")
    box = editor.locator("[data-testid=pe-query] .cm-content, [data-testid=pe-query] textarea.qe-fallback").first
    box.click()
    box.type(ASK, delay=2)
    pg.keyboard.press("Escape")
    editor.get_by_role("button", name="Draft with AI").click()
    editor.get_by_text(re.compile("Drafted as distribution from sql")).wait_for(timeout=WAIT)
    assert editor.get_by_label("Kind of panel").input_value() == "distribution"
    editor.get_by_role("button", name="Save panel").click()
    got = saved(pg, p)["Drafted"]
    assert got["panel"] == "distribution" and got["query"] == {"sql": "# a histogram of the tasks' events\n" + SQL}
    assert yaml.safe_load(p.model.path.read_text())
