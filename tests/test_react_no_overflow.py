"""Nothing a page draws runs out of its box (the owner, 2026-12-06: "diagrams often render so that a lot of the diagram
is not visible, it extends down and to the right. components should render without anything overflowed. to choose a
layout where some components extend off and are hidden is bad design"). On every page in the nav bar, at 1280 and
480 wide, in light and dark: each diagram, as first drawn, shows the whole of its drawing inside its canvas (fitted
to its box, never from an origin that cuts its right or bottom); no panel's content runs past the panel; no diagram's
figure is taller or wider than its box; and the page never scrolls sideways. components/diagram/DiagramCanvas.tsx,
lib/vocabulary (the drawing's size facts), components/diagram/drawnSize.ts (measured before the page is laid out)."""

from __future__ import annotations

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, site  # noqa: F401  (the module's fixtures)

pytestmark = pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                reason="the React page is not built")

PAGES = ["/overview", "/diagrams", "/inbox", "/goals", "/agents", "/ticket",
         "/query?q=all"]

# each diagram's drawing on the screen against its canvas: how far it runs past each edge (> 1 px: cut)
DIAGRAMS = r"""() => [...document.querySelectorAll('svg.canvas')].flatMap((svg) => {
  const vp = svg.querySelector('.viewport');
  let b; try { b = vp.getBBox(); } catch { return []; }
  if (!b.width || !b.height) return [];
  const r = svg.getBoundingClientRect(), m = vp.transform.baseVal.consolidate()?.matrix, k = m ? m.a : 1;
  const x = r.left + (m ? m.e : 0) + b.x * k, y = r.top + (m ? m.f : 0) + b.y * k;
  const out = { left: r.left - x, top: r.top - y, right: x + b.width * k - r.right, bottom: y + b.height * k - r.bottom };
  const cut = Object.entries(out).filter(([, v]) => v > 1).map(([s, v]) => `${s} ${Math.round(v)} px`);
  return cut.length ? [`${svg.closest('article.panel')?.getAttribute('aria-label') || 'the diagram'}: ${cut.join(', ')}`] : [];
})"""
# a panel's content past the panel, a diagram's figure past its box, the page wider than the window
BOXES = r"""() => {
  const out = [];
  for (const p of document.querySelectorAll('#main article.panel')) {
    const dx = p.scrollWidth - p.clientWidth, dy = p.scrollHeight - p.clientHeight;
    if (dx > 1 || dy > 1) out.push(`panel ${p.getAttribute('aria-label')}: ${dx} x ${dy} px past it`);
  }
  for (const f of document.querySelectorAll('#main figure.diagram-embed, #main .canvas-wrap')) {
    const dx = f.scrollWidth - f.clientWidth, dy = f.scrollHeight - f.clientHeight;
    if (dx > 1 || dy > 1) out.push(`${f.className} in ${f.closest('article.panel')?.getAttribute('aria-label')}: ${dx} x ${dy} px past it`);
  }
  const over = document.documentElement.scrollWidth - innerWidth;
  if (over > 1) out.push(`the page scrolls ${over} px sideways`);
  return out;
}"""
# (and each panel's size, and nothing still loading: under load an answer that came after the drawings were still for a
# second and a half grew its panel after the page was judged, a 7 px overflow on /query?q=all measured mid-layout)
STILL = ("[...document.querySelectorAll('svg.canvas .viewport')].map((v) => v.getAttribute('transform')).join('|') + '#' + "
         "[...document.querySelectorAll('#main article.panel')].map((p) => p.scrollWidth + 'x' + p.scrollHeight + "
         "'/' + p.clientWidth + 'x' + p.clientHeight).join(',') + "
         "(document.querySelector('#main [aria-busy=\"true\"]') ? '#busy' + Date.now() : '')")


def _settled(pg) -> None:
    """The page laid out and its drawings fitted (the solver's worker may lay it out again after load)."""
    pg.locator(".dash-solved").first.wait_for(timeout=WAIT)
    last, still = None, 0
    for _ in range(60):
        pg.wait_for_timeout(250)
        now = pg.evaluate(STILL)
        still = still + 1 if now == last else 0
        last = now
        if still >= 6:
            return


@pytest.mark.slow
@pytest.mark.parametrize("path", PAGES)
def test_nothing_drawn_runs_out_of_its_box(browser, site, path):
    found: list[str] = []
    for scheme in ("light", "dark"):
        for width in (1280, 480):
            pg = browser.new_page(viewport={"width": width, "height": 900})
            errs: list[str] = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.emulate_media(color_scheme=scheme)
            pg.goto(site + path, wait_until="load")
            _settled(pg)
            found += [f"{width} {scheme}: {x}" for x in pg.evaluate(DIAGRAMS) + pg.evaluate(BOXES) + errs]
            pg.close()
    assert found == []


def test_a_diagram_is_fitted_whole_again_when_its_box_is_resized(browser, site):
    pg = browser.new_page(viewport={"width": 1280, "height": 900})
    pg.goto(site + "/overview", wait_until="load")
    _settled(pg)
    assert pg.locator("svg.canvas").count() >= 1
    for w in (900, 600, 1280):
        pg.set_viewport_size({"width": w, "height": 900})
        _settled(pg)
        assert pg.evaluate(DIAGRAMS) == [], w
    pg.close()
