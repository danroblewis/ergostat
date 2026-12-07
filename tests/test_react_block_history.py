"""Story 14 (docs/stories/14-what-a-block-is-doing-and-what-it-did-and-why.md): every block's side panel says where
its Now, its history and its page are; its page answers Now and History; a run or an episode opens to its trace.

Seeded as tests/test_traces.py's ``driven``: a relay and a rule (episodes), a program that drains (runs), a program that
predicts (narrow AI's line), run by the engine, no AI.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_block_history.py
"""

from __future__ import annotations

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, laid, opened, settled  # noqa: F401
from tests.test_traces import driven

pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p, _ = driven(tmp_path_factory.mktemp("history"))
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, id: str):
    return pg.locator(f'article[data-panel="{id}"]')


def says(pg, id: str, text: str) -> str:
    """The panel's words, once they hold ``text`` (its answer may still be coming)."""
    panel(pg, id).locator(f"text={text}").first.wait_for(timeout=WAIT)
    return panel(pg, id).inner_text()


def line_of(pg, block: str) -> str:
    """The side panel's line for a block clicked on Blocks, once it says its history and what it is doing."""
    pg.locator(f'g[data-id="blk:{block}"]').first.click()
    line = pg.locator("#detail .block-line")
    pg.locator(f'#detail .block-line a[data-link="page"][href$="/{block}"]').wait_for(timeout=WAIT)
    pg.wait_for_function("() => document.querySelector('#detail .block-line')?.dataset.blockLine", timeout=WAIT)
    pg.locator("#detail .block-now").wait_for(timeout=WAIT)
    return line.inner_text()


def links_land(browser, pg) -> list[str]:  # noqa: F811
    """Every link of the side panel's line leads to a page that has what it points at: its panel, for an address's
    #ID (a link to a section not drawn never ships). The links' addresses."""
    hrefs = [a.get_attribute("href") for a in pg.locator("#detail .block-line a").all()]
    base = pg.url.split("/", 3)
    for href in hrefs:
        to = opened(browser, f"{base[0]}//{base[2]}{href}")
        if "#" in href:
            to.locator(f'article[data-panel="{href.split("#", 1)[1]}"]').wait_for(timeout=WAIT)
        else:
            to.locator("#main h1, #main article.panel").first.wait_for(timeout=WAIT)
        assert settled(to) == [], href
        to.close()
    return hrefs


def test_the_side_panel_says_where_now_and_history_are_for_every_kind_of_block(browser, site):  # noqa: F811
    pg = opened(browser, site + "/diagrams?view=blocks")
    pg.locator('g[data-id="blk:drain"]').first.wait_for(timeout=WAIT)
    drain = line_of(pg, "drain")                                    # episodic: its runs
    assert "Now" in drain and "Its runs" in drain and "Its page" in drain and "Its history" not in drain
    assert "idle since its last run" in drain
    links = {a.get_attribute("data-link"): a.get_attribute("href") for a in pg.locator("#detail .block-line a").all()}
    assert links["history"].endswith("/drain#its-runs") and links["now"].endswith("/drain#now")
    assert len(links_land(browser, pg)) == 3
    relay = line_of(pg, "relay")                                    # continuous: its history (episodes)
    assert "Its history" in relay and "Its runs" not in relay and "switched" in relay
    assert "Open its chat" not in relay                             # (a resident's alone)
    assert any(h.endswith("/relay#episodes") for h in links_land(browser, pg))
    assert settled(pg) == []
    pg.close()


def test_a_programs_page_answers_now_and_history_and_a_run_opens_to_its_trace(browser, site):  # noqa: F811
    pg = opened(browser, site + "/agents/drain#its-runs")
    says(pg, "now", "idle since its last run")
    runs = panel(pg, "its-runs")
    assert "line 59" in says(pg, "its-runs", "relay commanded it")         # woken by, did
    pg.wait_for_function("() => { const r = document.querySelector('article[data-panel=\"its-runs\"]')?.getBoundingClientRect();"
                         " return r && r.top < window.innerHeight && r.bottom > 0; }", timeout=WAIT)   # #its-runs: in view
    panel(pg, "episodes").wait_for(state="detached", timeout=WAIT)  # (quiet: a program has runs, not episodes)
    runs.locator("tbody tr a").first.click()                        # its trace
    pg.wait_for_url("**/ergostat.run/**", timeout=WAIT)
    says(pg, "woke", "relay commanded it")
    says(pg, "output", "line 59")                                   # its output, the tail kept
    says(pg, "produced", "flower.corrected")
    panel(pg, "saw").wait_for(timeout=WAIT)
    assert "drain" in pg.locator("#main").inner_text()              # its head: a run of drain
    assert settled(pg) == []
    pg.close()


def test_a_controllers_page_lists_its_episodes_and_one_opens_to_its_trace(browser, site):  # noqa: F811
    pg = opened(browser, site + "/agents/relay")
    eps = panel(pg, "episodes")
    assert "switched on" in says(pg, "episodes", "switched off")
    laid(pg)                                                        # (a relay has episodes, not runs: its runs, with
    assert panel(pg, "its-runs").count() == 0                       # nothing to draw, are left off the page)
    eps.locator("tbody tr").last.locator("td").first.locator("a").click()   # its first: switched on (its time)
    pg.wait_for_url("**/ergostat.episode/**", timeout=WAIT)
    says(pg, "did", "on while low is off")                          # its law; its state before and after
    says(pg, "saw", "goal.low.off")
    assert settled(pg) == []
    pg.close()
