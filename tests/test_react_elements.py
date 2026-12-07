"""The panels' visual elements, measured from the drawn page (ergostat/web/ui/src/lib/layout/elements/measure.ts, read
through ``window.ergostatElements``): what the eye models look at INSIDE a panel (the owner, 2026-12-06: "It should look
inside the panels"). On the vocabulary's fixture page (tests/layout_fixture.py): a table reports its header, each row
and each cell; stat tiles their number and label; a time chart its panes, each series' line, its latest point and
peak, its ticks, its axis and the brush; spans their lanes, names and spans. Every element lies inside its panel, has
a rank in the component's reading order, and the answer (a stat's number, a chart's latest value) is marked. The
overlay (``ergostat.explain`` = "elements") draws a box for each."""

from __future__ import annotations

import pytest

from ergostat import web
from tests.layout_fixture import TICKETS, seeded
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")


@pytest.fixture(scope="module")
def sheet(tmp_path_factory):
    p = seeded(tmp_path_factory.mktemp("elements") / EXAMPLE)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def roles(p: dict) -> dict:
    out: dict = {}
    for e in p["elements"]:
        out[e["role"]] = out.get(e["role"], 0) + 1
    return out


def ready(pg):
    pg.locator("article.panel[aria-label='Lanes'] .spans-lane").first.wait_for(timeout=WAIT)
    pg.locator("article.panel[aria-label='Events'] .tc-pane svg").first.wait_for(timeout=WAIT)
    pg.locator("article.panel[aria-label='Tickets'] tbody tr").first.wait_for(timeout=WAIT)
    pg.locator("article.panel[aria-label='By state'] .panel-stat").first.wait_for(timeout=WAIT)


@pytest.mark.slow
def test_each_component_reports_its_elements(browser, sheet):
    pg = opened(browser, sheet + "/sheet")
    ready(pg)
    ps = {p["panel"]: p for p in pg.evaluate("() => window.ergostatElements.measure()")}
    by = {pg.evaluate(f"() => document.querySelector('article.panel[data-panel=\"{k}\"]').getAttribute('aria-label')"): v for k, v in ps.items()}

    t = by["Tickets"]
    assert t["kind"] == "table"
    r = roles(t)
    # (no title over a panel since 2026-12-06, the textbook page: its table's headings say what it is)
    assert "title" not in r and r["header"] == 1 and r["header-cell"] == 4
    assert r["row"] == TICKETS and r["cell"] >= TICKETS * 3
    ids = {e["id"]: e for e in t["elements"]}
    assert ids["row0/c0"]["parent"] == "row0" and ids["row0/c0"]["font"] > 0 and ids["row0/c0"]["contrast"] > 3
    # read row by row: row 0's cells before row 1's, the header before both
    assert ids["h0"]["rank"] < ids["row0/c0"]["rank"] < ids["row0/c3"]["rank"] < ids["row1/c0"]["rank"]

    s = by["By state"]
    assert s["kind"] == "stat"
    r = roles(s)
    assert r["tile"] == 3 and r["number"] == 3 and r["label"] == 3
    nums = [e for e in s["elements"] if e["role"] == "number"]
    assert all(e["answer"] for e in nums) and all(e["font"] > 20 for e in nums)
    # a number's box is its ink, not its tile's width
    tile0 = next(e for e in s["elements"] if e["id"] == "tile0")
    assert next(e for e in nums if e["id"] == "tile0/number")["box"][2] < tile0["box"][2]

    c = by["Events"]
    assert c["kind"] == "time-chart"
    r = roles(c)
    assert r["pane"] == 1 and r["plot"] == 1 and r["line"] >= 1 and r["latest"] >= 1 and r["tick"] >= 3 and r["axis"] == 1
    assert r["brush"] == 1                  # (it writes the window by a drag)
    assert any(e["answer"] for e in c["elements"] if e["role"] == "latest")
    split = roles(by["Split"])
    assert split["pane"] == 3 and split["line"] >= 3

    ln = by["Lanes"]
    assert ln["kind"] == "spans"
    r = roles(ln)
    assert r["lane"] == 3 and r["lane-label"] == 3 and r["span"] >= 9

    for p in ps.values():
        w, h = p["box"][2], p["box"][3]
        ranks = sorted(e["rank"] for e in p["elements"])
        assert ranks == list(range(len(ranks))), p["panel"]
        for e in p["elements"]:
            x, y, ew, eh = e["box"]
            # (inside its panel, within a pixel or two; a table's rows scrolled out of its box are below it)
            assert x >= -2 and x + ew <= w + 2, (p["panel"], e)
            assert y >= -2, (p["panel"], e)
    assert pg.errs == []
    pg.close()


@pytest.mark.slow
def test_the_overlay_draws_each_element_when_explain_is_elements(browser, sheet):
    pg = opened(browser, sheet + "/sheet?explain=elements")
    ready(pg)
    pg.locator("[data-testid=elements-overlay]").wait_for(state="attached", timeout=WAIT)
    pg.wait_for_timeout(800)
    n = pg.evaluate("() => window.ergostatElements.measure().reduce((a, p) => a + p.elements.length, 0)")
    drawn = pg.locator(".elements-box").count()
    assert drawn > 100 and abs(drawn - n) <= max(5, n // 10)
    assert pg.locator(".elements-box.is-answer").count() >= 4
    # the panels' own explain notes stay out of the way
    assert pg.locator(".explain-layer").count() == 0
    assert pg.errs == []
    pg.close()


@pytest.mark.slow
def test_the_overview_s_panels_report_their_elements(browser, sheet):
    pg = opened(browser, sheet + "/")
    pg.locator("article.panel").first.wait_for(timeout=WAIT)
    pg.wait_for_timeout(1500)
    ps = pg.evaluate("() => window.ergostatElements.measure()")
    assert ps, "no panels measured"
    every = [e for p in ps for e in p["elements"]]
    assert len(every) > 20
    # each panel at least its title; most more than their title
    assert sum(1 for p in ps if len(p["elements"]) > 1) >= len(ps) // 2
    assert pg.errs == []
    pg.close()


@pytest.mark.slow
def test_the_prediction_is_the_drawn_page(browser, sheet):
    """Predicted (before drawing: predict.ts) against measured (after paint), matched by id, on the fixture page: most
    predicted elements are drawn under the same id, and the coordinates the prediction holds exactly (not estimated)
    are within 3 px."""
    pg = opened(browser, sheet + "/sheet")
    ready(pg)
    pg.wait_for_timeout(1500)
    cs = pg.evaluate("() => window.ergostatElements.compare()")
    # (every panel drawn is predicted; which are drawn follows the layout last seen here, so it is not fixed)
    assert len(cs) == len(pg.evaluate("() => window.ergostatElements.measure()")) >= 6
    predicted = sum(c["predicted"] for c in cs)
    matched = sum(c["matched"] for c in cs)
    held, ok = sum(c["held"] for c in cs), sum(c["heldOk"] for c in cs)
    assert matched >= 0.8 * predicted, cs
    assert held > 200 and ok >= 0.9 * held, [(c["panel"], c["worst"]) for c in cs]
    # the stat tiles and the spans in lanes are predicted whole: every element, every held coordinate
    for c in cs:
        if c["kind"] == "stat":
            assert c["matched"] == c["predicted"] == c["measured"] and c["heldOk"] == c["held"], c
    assert pg.errs == []
    pg.close()


@pytest.mark.slow
def test_each_element_says_whether_its_ink_is_data_and_the_page_its_data_ink(browser, sheet):
    """Tufte's data-ink (the owner, 2026-12-06: "track which things on a panel are derived from data, and not include
    the 'template strings'"): every element carries ``data``: a title, a column's heading and an axis' words are the
    template's, a cell, a stat's number and a chart's line the data's; a ``says:`` line counts the characters its
    answer filled. The page's data-ink is data ink / all ink by area, measured and predicted, each panel's too; what
    lies outside the panels (the page's heads, a panel's tools) is counted apart as the page's chrome. The overlay
    hatches template ink."""
    pg = opened(browser, sheet + "/sheet?explain=elements")
    ready(pg)
    pg.wait_for_timeout(1500)
    ps = pg.evaluate("() => window.ergostatElements.measure()")
    every = [e for p in ps for e in p["elements"]]
    assert every and all(isinstance(e["data"], bool) for e in every)
    by_role: dict = {}
    for e in every:
        by_role.setdefault(e["role"], set()).add(e["data"])
    for r in ("title", "header-cell", "tick", "axis"):
        assert by_role.get(r, {False}) == {False}, r
    for r in ("cell", "number", "line", "span"):
        assert by_role.get(r, {True}) == {True}, r
    di = pg.evaluate("() => window.ergostatElements.dataInk()")
    for k in ("page", "measured", "predicted"):
        x = di[k]
        assert 0 < x["data"] <= x["all"] and abs(x["ratio"] - x["data"] / x["all"]) < 0.002, (k, x)
        assert x["panels"] and all(0 <= p["ratio"] <= 1 for p in x["panels"])
    # (the page as a whole is its panels and its chrome; the chrome is all template here)
    assert di["page"]["all"] >= di["measured"]["all"] and di["chrome"]["data"] == 0
    # (the prediction is of the same panels as measured: within a fifth of the measured ratio)
    assert abs(di["predicted"]["ratio"] - di["measuredRegistered"]["ratio"]) < 0.2, (di["predicted"]["ratio"], di["measuredRegistered"]["ratio"])
    pg.locator("[data-testid=elements-overlay]").wait_for(state="attached", timeout=WAIT)
    assert pg.locator(".elements-box.is-template").count() > 0 and pg.locator(".elements-box[data-ink=data]").count() > 0
    assert pg.errs == []
    pg.close()
