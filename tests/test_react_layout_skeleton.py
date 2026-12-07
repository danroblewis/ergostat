"""The vocabulary's honesty test (the layout report's ARCHITECTURE.md §2.4 rule 5): each component's skeleton, the
boxes of its parts computed without drawing (ergostat/layout/vocabulary.py), is the page it draws, within 2 px. The
fixture page (tests/layout_fixture.py) is drawn with every panel at one width after another, across the page's own
breakpoints (whole from 420 px, narrow from 260, tiny below); at each, the form the vocabulary says the page draws is
the one drawn, and every part it names is where it says (an ``est`` coordinate, one that follows the width of words,
left out). If this fails, every model computed on skeletons computes on fiction."""

from __future__ import annotations

import pytest

from ergostat import web
from ergostat.layout import vocabulary as v
from tests.layout_fixture import FIXTURES, MEASURE, SIZED, seeded
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

WIDTHS = (1260, 900, 640, 420, 410, 360, 260, 250, 200, 150)
TOLERANCE = 2.0
ALIASES = {"tile0", "num0", "label0", "panel", "_said"}        # (a table drawn as its count measures as a tile as well)


@pytest.fixture(scope="module")
def sheet(tmp_path_factory):
    p = seeded(tmp_path_factory.mktemp("vocabulary") / EXAMPLE)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def misses(sk: dict, got: dict) -> list:
    """Each part of the skeleton the page draws elsewhere (more than 2 px off in a coordinate it holds exactly), or
    not at all."""
    out = []
    for part in sk["parts"]:
        d = got.get(part["id"])
        if d is None:
            if part["id"] != "title":
                out.append((part["id"], "not drawn"))
            continue
        held = [i for i, k in enumerate("xywh") if k not in part.get("est", "")]
        off = {"xywh"[i]: round(d[i] - part["box"][i], 1) for i in held if abs(d[i] - part["box"][i]) > TOLERANCE}
        if off:
            out.append((part["id"], off))
    return out


def derived(pid: str) -> bool:
    """Parts inside a drawing the page has no element for (a plot area, its ticks, a column's heading cell)."""
    return pid.endswith((":plot", ":ticks", ":ends")) or pid.startswith(("col:", "sparkline"))


@pytest.mark.slow
def test_every_skeleton_is_the_drawn_page_within_2_px(browser, sheet):
    pg = opened(browser, sheet + "/sheet")
    pg.locator("article.panel[aria-label='Lanes'] .spans-lane").first.wait_for(timeout=WAIT)
    pg.locator("article.panel[aria-label='Events'] .tc-pane").first.wait_for(timeout=WAIT)
    # (every page is laid out by the page solver (the owner, 2026-12-06), which chooses each panel's span and height,
    # as tall as it shows, the box or the tall box, the YAML's only a preference: each skeleton is computed for the
    # panel as drawn)
    pg.wait_for_function("() => (window.__ergostatLayout?.drawn || []).length > 0", timeout=WAIT)
    solved = {t: d for t, d in pg.evaluate("""() => window.__ergostatLayout.drawn.map((d) => [d.title,
        {size: d.size, ...('fit' in d || 'tall' in d ? {fit: !!d.fit, tall: !!d.tall} : {})}])""")}
    assert set(FIXTURES) <= set(solved)
    failed, checked = [], 0
    for w in WIDTHS:
        pg.evaluate(SIZED, [w])
        pg.wait_for_timeout(400)
        for title, (kind, cfg, stats) in FIXTURES.items():
            cfg = {**cfg, **solved[title]}
            got = pg.evaluate(MEASURE, title)
            # (the lines a chart says under it are its answer's: a series off its scale, a pane with no reading)
            stats = {**stats, "said": got.pop("_said", 0)}
            form = v.choose(kind, cfg, stats, w, built_only=True)["id"]
            sk = v.skeleton(kind, form, cfg, stats, w)
            sk["parts"] = [x for x in sk["parts"] if not derived(x["id"])]
            bad = misses(sk, got)
            drawn = {k for k in got if k not in ALIASES} - {x["id"] for x in sk["parts"]}
            # (a part drawn that the skeleton does not name: a table's rows scrolled out of its box are the only kind)
            unnamed = [k for k in drawn if not (k.startswith("row") and kind == "table" and not cfg.get("fit"))]
            # (a panel as tall as it shows is as tall as its parts: estimated where one of their heights is)
            if abs(got["panel"][3] - sk["box"][3]) > TOLERANCE and not (cfg.get("fit") and any(
                    isinstance(x.get("est"), str) and "h" in x["est"] for x in sk["parts"])):
                bad.append(("panel height", round(got["panel"][3] - sk["box"][3], 1)))
            if bad or unnamed:
                failed.append((w, title, form, bad, unnamed))
            checked += len(sk["parts"])
    assert not failed, failed
    assert checked > 300
    assert pg.errs == []
    pg.close()


def test_the_form_drawn_follows_the_page_s_own_breakpoints():
    kind, cfg, stats = FIXTURES["Tickets"]
    assert [v.choose(kind, cfg, stats, w, built_only=True)["id"] for w in (900, 420, 419, 260, 259)] == \
        ["whole", "whole", "narrow", "narrow", "tiny"]
    # a writer drawn as its count loses its click: the form it may take there is the pick-list (proposed)
    assert v.choose(kind, cfg, stats, 200)["id"] == "pick-list"
    kind, cfg, stats = FIXTURES["Lanes"]
    assert v.choose(kind, cfg, stats, 900, 60)["id"] == "strip"
    assert "lanes merge" in v.choose(kind, cfg, stats, 900, 60)["reason"]
