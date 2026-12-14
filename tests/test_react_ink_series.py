"""Chart series are ink, never a hue (invariant 13; docs/DESIGN.md §8.1): on a materialization's page and a dashboard of
lines, stacked areas and bars, in the light theme and the dark, every drawn series' stroke and fill is near grey. The
canvases' every painted pixel is read, and the SVG charts' strokes and fills; neither may carry chroma."""

from __future__ import annotations

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.spec import read
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened, project_with_items, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

BOARD = """
dashboards:
  inks:
    title: Inks
    panels:
      - {panel: time-chart, title: Lines, query: {preset: materialization-events, materialization: ticket}, draw: {style: line}}
      - {panel: time-chart, title: Stacked, query: {preset: materialization-events, materialization: ticket},
         draw: {style: area, stack: stacked}}
      - {panel: time-chart, query: {preset: materialization-events, materialization: ticket}}
      - {panel: distribution, title: Spread, query: {sql: "select events from item_list"}}
      - {panel: xy, title: Points, query: {sql: "select first, events from item_list"}}
"""

# the most a pixel's or a colour's channels may differ and still be grey: the ramp's cool bias is under 14 (#d9dfe5)
GREY = 18

CHROMA = """(sel) => {
  const out = [];
  const parse = (c) => { const m = c && c.match(/rgba?\\(([^)]+)\\)/); if (!m) return null;
    const [r, g, b, a] = m[1].split(',').map(Number); return a === 0 ? null : Math.max(r, g, b) - Math.min(r, g, b); };
  for (const cv of document.querySelectorAll(sel + ' canvas')) {
    if (!cv.width || !cv.height) continue;
    let d; try { d = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data; } catch { continue; }
    let most = 0, painted = 0;
    for (let i = 0; i < d.length; i += 4) {
      if (d[i + 3] < 128) continue;
      painted++;
      most = Math.max(most, Math.max(d[i], d[i + 1], d[i + 2]) - Math.min(d[i], d[i + 1], d[i + 2]));
    }
    out.push({ what: 'canvas', most, painted });
  }
  for (const el of document.querySelectorAll(sel + ' svg :is(path, line, rect, polyline, circle)')) {
    const s = getComputedStyle(el);
    for (const c of [s.stroke, s.fill]) { const k = parse(c); if (k != null) out.push({ what: el.outerHTML.slice(0, 80), most: k, painted: 1 }); }
  }
  for (const el of document.querySelectorAll(sel + ' :is(.panel-swatch, .item-swatch, .ink-key)')) {
    const k = parse(getComputedStyle(el).backgroundColor); if (k != null) out.push({ what: el.outerHTML.slice(0, 80), most: k, painted: 1 });
  }
  return out;
}"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("inks") / "first-loop")
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    assert [x for x in read(p.model.path)[1] if x.level == "error"] == []
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def themed(browser, url: str, theme: str):
    pg = opened(browser, "about:blank")
    pg.add_init_script(f"localStorage.setItem('ergostat.theme', '{theme}')")
    pg.goto(url, wait_until="load")
    return pg


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("page", ["/ticket", "/inks"])
def test_every_drawn_series_is_near_grey(browser, site, theme, page):
    pg = themed(browser, site + page, theme)
    pg.wait_for_selector("#main canvas, #main .time-chart svg", timeout=WAIT)
    assert settled(pg, 2500) == []
    got = pg.evaluate(CHROMA, "#main")
    drawn = [g for g in got if g["painted"]]
    assert sum(1 for g in drawn if g["what"] == "canvas" or "tc-" in g["what"]) >= 2   # charts drawn: the check checked
    hued = [g for g in drawn if g["most"] > GREY]
    assert hued == [], hued
    pg.close()


def test_the_chart_is_named_at_its_ends_not_by_coloured_keys(browser, site):
    pg = themed(browser, site + "/inks", "light")
    pg.wait_for_selector("#main .time-chart svg", timeout=WAIT)
    assert settled(pg, 2000) == []
    assert pg.locator("#main .tc-legend li").count() >= 1 or pg.locator("#main .plot-legend-mark").count() >= 1
    assert "■" not in pg.locator("#main").inner_text()
    pg.close()
