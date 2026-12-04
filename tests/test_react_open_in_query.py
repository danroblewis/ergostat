"""Open in Query: every panel with a query of its own has a small link in its head that opens that query on the Query
page with its kind and options and the words its page gave it, `$slice` written out as the query its page's address
is (docs/proposals/model-algebra.md 12.6), so the same answer is drawn there to explore and change, with no Edit."""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ROOT = Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("open-in-query") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    now = time.time()
    for n, states in ((1, ("arrived", "started")), (2, ("arrived",)), (3, ("arrived", "started", "stopped"))):
        for j, s in enumerate(states):
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n}, at=now - 600 + 60 * n + 10 * j)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f'article.panel[aria-label="{title}"]').first


def opened_in_query(pg, title: str) -> str:
    """Follow the panel's Open in Query (by the keyboard: it is a link in the panel's head), and wait until the
    Query page has written its $slice out; the query in the box."""
    link = panel(pg, title).get_by_role("link", name=f"Open in Query: {title}")
    link.wait_for(timeout=WAIT)
    assert link.inner_text() == "Open in Query"
    link.focus()
    pg.keyboard.press("Enter")
    pg.wait_for_url(lambda u: urlsplit(u).path.endswith("/query") and "%24slice" not in u and "$slice" not in u,
                    timeout=WAIT)
    return parse_qs(urlsplit(pg.url).query)["q"][0]


def body(pg, sel: str) -> str:
    pg.locator(f"{sel} .panel-body").first.wait_for(timeout=WAIT)
    pg.wait_for_timeout(1500)
    return pg.locator(f"{sel} .panel-body").first.inner_text()


def test_a_goal_page_panel_opens_on_the_query_page_with_its_slice_written_out(browser, site):
    pg = opened(browser, site + "/chirp/goals/pending-short")
    title = "3  Likely cause"
    here = body(pg, f'article.panel[aria-label="{title}"]')
    q = opened_in_query(pg, title)
    assert q.startswith("chirp | goal pending-short | show root"), q      # (its page's slice, written out)
    there = body(pg, 'article.panel[data-panel="query"]')
    assert there == here
    assert not [e for e in settled(pg) if "page error" in e]


def test_a_table_panel_opens_with_its_kind_and_options_and_draws_the_same_rows(browser, site):
    pg = opened(browser, site + "/chirp/goals")
    title = "Every goal"
    sel = f'article.panel[aria-label="{title}"]'
    pg.locator(f"{sel} tbody tr").first.wait_for(timeout=WAIT)
    rows = pg.locator(f"{sel} tbody tr").all_inner_texts()
    q = opened_in_query(pg, title)
    assert q.startswith("chirp | goals | show name"), q
    asked = parse_qs(urlsplit(pg.url).query)
    assert "draw" in asked and '"columns"' in asked["draw"][0]                 # (its options came with it)
    there = 'article.panel[data-panel="query"]'
    pg.locator(f"{there} tbody tr").first.wait_for(timeout=WAIT)
    pg.wait_for_timeout(1000)
    # (the same rows, each its goal, state and what it keeps; a reading the loop analysis works out in the background,
    #  its behaviour, may be said on one and not yet on the other)
    lead = lambda rs: [r.split("\t")[:5] for r in rs]                       # noqa: E731
    assert lead(pg.locator(f"{there} tbody tr").all_inner_texts()) == lead(rows)
    assert not [e for e in settled(pg) if "page error" in e]
