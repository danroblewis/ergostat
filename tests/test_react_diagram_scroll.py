"""A diagram on a page is a still figure (the owner, 2026-12-06: "I also don't really know how valuable it is to be able
to pan/zoom within a diagram ... might make more sense to make it a pop-up dialog that has pan/zoom"; before that, the
same day, the wheel had to scroll the page over a diagram). Drawn fitted, it never takes the wheel: the page scrolls
over it. A click on a part opens the part; a click anywhere else on it, Enter, or a tap opens it large in a dialog,
taken up at once: the wheel zooms it there and a drag pans it; Esc or × closes it. components/diagram/DiagramCanvas.tsx
(onEnlarge), DiagramPanel.tsx (DiagramDialog), usePanZoom.ts."""

from __future__ import annotations

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, opened, site  # noqa: F401  (the module's fixtures)

pytestmark = pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                reason="the React page is not built")

# (whether the last wheel event was kept by the page: its default prevented by something under it)
WATCH = """() => { window.__wheels = []; window.addEventListener('wheel', (e) => window.__wheels.push(e.defaultPrevented)); }"""
# a point over the canvas's own background (no part, no toolbar, no zoom box): the svg itself is what is hit there
BACKGROUND = """(svg) => { const r = svg.getBoundingClientRect();
  for (let fy = 0.5; fy < 0.95; fy += 0.07) for (let fx = 0.05; fx < 0.95; fx += 0.05) {
    const x = r.left + r.width * fx, y = r.top + r.height * fy;
    if (document.elementFromPoint(x, y) === svg) return [x, y]; }
  return null; }"""
# (a finger's: clear of every part by 24 px all round, as a touch's target is the part nearest it)
CLEAR = """(svg) => { const r = svg.getBoundingClientRect(), d = 24;
  const bare = (x, y) => [[0, 0], [d, 0], [-d, 0], [0, d], [0, -d], [d, d], [-d, -d], [d, -d], [-d, d]]
    .every(([a, b]) => document.elementFromPoint(x + a, y + b) === svg);
  for (let fy = 0.1; fy < 0.95; fy += 0.05) for (let fx = 0.05; fx < 0.95; fx += 0.03) {
    const x = r.left + r.width * fx, y = r.top + r.height * fy;
    if (bare(x, y)) return [x, y]; }
  return null; }"""
SCROLLED = """() => { let s = window.scrollY; document.querySelectorAll('*').forEach((e) => { s += e.scrollTop; }); return s; }"""


def _diagram(pg):
    svg = pg.locator("svg.canvas").first
    svg.wait_for(timeout=WAIT)
    pg.locator("svg.canvas .viewport g.node, svg.canvas .viewport .node").first.wait_for(timeout=WAIT)
    # (the page laid out again once the solver's search in its worker is done: wait for it, then until its drawings
    # stand still)
    pg.wait_for_function("() => !!window.__ergostatLayout?.searched", timeout=WAIT)
    last, still = None, 0
    for _ in range(40):
        pg.wait_for_timeout(250)
        now = pg.evaluate("[...document.querySelectorAll('svg.canvas .viewport')].map((v) => v.getAttribute('transform')).join('|')")
        still = still + 1 if now == last and now else 0
        last = now
        if still >= 4:
            break
    svg.scroll_into_view_if_needed()
    return svg


def _wheel_at(pg, x: float, y: float, dy: float = 240) -> bool:
    """A wheel turned at (x, y): whether the diagram kept it (its default prevented)."""
    pg.mouse.move(x, y)
    pg.mouse.wheel(0, dy)
    pg.wait_for_timeout(250)
    return pg.evaluate("window.__wheels[window.__wheels.length - 1]")


def test_the_wheel_scrolls_the_page_over_a_diagram_and_a_click_opens_it_large_to_pan_and_zoom(browser, site):
    pg = opened(browser, site + "/overview")
    pg.set_viewport_size({"width": 1280, "height": 560})
    pg.evaluate(WATCH)
    svg = _diagram(pg)
    wrap = pg.locator(".canvas-wrap").first
    assert "canvas-still" in wrap.get_attribute("class") and pg.locator(".canvas-wrap.canvas-still .zoom").count() == 0
    at = svg.evaluate(BACKGROUND)
    assert at, "a point of the canvas's background"
    view = svg.locator(".viewport").get_attribute("transform")
    before = pg.evaluate(SCROLLED)
    assert _wheel_at(pg, *at) is False, "a still figure: the wheel is the page's"
    assert svg.locator(".viewport").get_attribute("transform") == view
    assert pg.evaluate(SCROLLED) != before, "the page scrolled under the pointer"

    svg.scroll_into_view_if_needed()
    pg.mouse.click(*svg.evaluate(BACKGROUND))        # a click off its parts: the dialog, the drawing large
    dlg = pg.locator("[data-testid=diagram-dialog]")
    dlg.wait_for(timeout=WAIT)
    big = dlg.locator("svg.canvas")
    big.locator(".viewport .node").first.wait_for(timeout=WAIT)
    assert "pz-on" in dlg.locator(".canvas-wrap").get_attribute("class")   # (taken up at once: no click first)
    bat = big.evaluate(BACKGROUND)
    assert bat
    view = big.locator(".viewport").get_attribute("transform")
    assert _wheel_at(pg, *bat) is True
    assert big.locator(".viewport").get_attribute("transform") != view
    pg.keyboard.press("Escape")
    dlg.wait_for(state="detached", timeout=WAIT)
    assert svg.locator(".viewport").get_attribute("transform") is not None

    svg.focus()                                      # the keyboard: Enter opens it too
    pg.keyboard.press("Enter")
    dlg.wait_for(timeout=WAIT)
    dlg.locator("button.close").click()
    dlg.wait_for(state="detached", timeout=WAIT)
    assert pg.errs == []
    pg.close()


def test_a_click_on_a_part_opens_it_and_not_the_dialog(browser, site):
    pg = opened(browser, site + "/overview")
    _diagram(pg)
    node = pg.locator("svg.canvas .viewport g.node[data-id^='stock:'], svg.canvas .viewport g.node[data-id^='blk:']").first
    node.click()
    pg.locator("#detail:not([hidden])").wait_for(timeout=WAIT)
    assert pg.locator("[data-testid=diagram-dialog]").count() == 0
    assert pg.errs == []
    pg.close()


def test_a_tap_opens_it_large_on_a_touch_screen(browser, site):
    ctx = browser.new_context(viewport={"width": 480, "height": 800}, has_touch=True, is_mobile=True)
    pg = ctx.new_page()
    errs: list[str] = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(site + "/overview", wait_until="load")
    svg = _diagram(pg)
    assert svg.evaluate("(s) => getComputedStyle(s).touchAction") != "none", "a still figure: a drag scrolls the page"
    at = svg.evaluate(CLEAR)
    assert at, "a point of the canvas's background clear of its parts"
    pg.touchscreen.tap(*at)
    dlg = pg.locator("[data-testid=diagram-dialog]")
    dlg.locator(".canvas-wrap.pz-on svg.canvas .viewport .node").first.wait_for(timeout=WAIT)   # (taken up at once)
    assert dlg.locator("svg.canvas").evaluate("(s) => getComputedStyle(s).touchAction") == "none"
    assert errs == []
    ctx.close()
