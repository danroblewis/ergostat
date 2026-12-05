"""The page records its use when the model turns it on (modelling's record-use: true; ergostat/understanding.py, the
page's lib/use.ts): each page shown, how it was reached and from where, and each query the owner runs on the Query
page; off, it sends nothing. Each wait is for the page's own request, never a sleep.

It needs Playwright and a Chromium, as the smoke suite (tests/test_react_pages.py) does."""

from __future__ import annotations

import json
import re

import pytest

from ergostat import model as mdl
from ergostat import understanding as us
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items  # noqa: F401

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                                   reason="the React page is not built")]
SQL = "select state, count(*) as n from item_list group by state"


def served(tmp_path, record: bool):
    p = project_with_items(tmp_path / EXAMPLE)
    if record:
        f = p.model.path
        f.write_text(f.read_text().replace("    use: modelling ", "    with: {record-use: true}\n    use: modelling ", 1))
        p = Project(mdl.load(f.parent))
    assert us.on(p.model.spec) is record
    server, url = web.serve(p, 0)
    return p, url, server


@pytest.fixture
def recording(tmp_path):
    p, url, server = served(tmp_path, True)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def posted(resp) -> dict:
    return json.loads(resp.request.post_data or "{}")


def test_the_page_records_each_page_shown_and_each_query_run(browser, recording):
    p, url = recording
    pg = browser.new_page(viewport={"width": 1400, "height": 900})
    errs: list[str] = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    with pg.expect_response(lambda r: r.url.endswith("/api/use/viewed"), timeout=WAIT) as first:
        pg.goto(url + "/overview", wait_until="load")
    assert posted(first.value) == {"address": "/overview", "how": "typed"} and first.value.json()["recorded"]
    with pg.expect_response(lambda r: r.url.endswith("/api/use/viewed"), timeout=WAIT) as went:
        pg.locator("#nav a", has_text="Query").click()
    assert posted(went.value) == {"address": "/query", "from": "/overview", "how": "nav"}
    pg.get_by_label("SQL").check()
    pg.wait_for_function("() => new URLSearchParams(location.search).get('source') === 'sql'", timeout=WAIT)
    pg.locator(".query-box .cm-content").click()
    pg.keyboard.type(SQL)
    with pg.expect_response(lambda r: r.url.endswith("/api/use/ran"), timeout=WAIT) as ran:
        pg.get_by_role("button", name=re.compile("^Run")).click()
    said = posted(ran.value)
    assert said["source"] == "sql" and said["text"] == SQL and said["address"] == "/query" and said["rows"] >= 1
    visit = ran.value.json()["visit"]
    assert visit == went.value.json()["visit"]
    from ergostat.spec import items as its
    v = its.current(p.events, p.model.spec, [visit])[visit].fields
    assert v["views"] == 2 and v["queries"] == 1 and v["address"] == "/query"
    with pg.expect_response(lambda r: r.url.endswith("/api/use/viewed"), timeout=WAIT) as back:
        pg.evaluate("history.go(-3)")                               # (the SQL chosen and the run: each a step)
    assert posted(back.value)["how"] == "back"
    assert not errs


def test_off_the_page_sends_nothing(browser, tmp_path):
    p, url, server = served(tmp_path, False)
    try:
        sent = []
        pg = opened(browser, url + "/overview")
        pg.on("request", lambda r: sent.append(r.url) if "/api/use/" in r.url else None)
        pg.locator("#nav a", has_text="Query").click()
        pg.wait_for_url(re.compile(r".*/query(\?q=%24system)?$"), timeout=WAIT)   # (it opens on the base query)
        with pg.expect_response(lambda r: "/api/status" in r.url, timeout=WAIT):   # the status asked again (5 s)
            pass
        assert sent == [] and not p.events.query(n=1, type=us.VIEWED) and not pg.errs
    finally:
        server.shutdown()
        server.server_close()
