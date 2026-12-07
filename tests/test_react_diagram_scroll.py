"""A diagram takes the wheel only once it is taken up (the owner, 2026-12-06: "diagrams currently affect scrolling
behavior because the scroll action gets taken up by the diagram, the diagram should need to be clicked once to get it
into the pan/zoom mode, clicking outside of it should remove the pan/zoom mode"). Until it is clicked the wheel over it
scrolls the page; a click in it (a part clicked still opens) takes it up, drawn with a grey rule round it; a click
outside or Esc lets it go; Enter takes it up from the keyboard, and a tap from a touch screen. components/diagram/
usePanZoom.ts."""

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


def test_the_wheel_scrolls_the_page_until_the_diagram_is_clicked_and_again_after_a_click_outside(browser, site):
    pg = opened(browser, site + "/overview")
    pg.set_viewport_size({"width": 1280, "height": 560})
    pg.evaluate(WATCH)
    svg = _diagram(pg)
    wrap = pg.locator(".canvas-wrap").first
    at = svg.evaluate(BACKGROUND)
    assert at, "a point of the canvas's background"
    view = svg.locator(".viewport").get_attribute("transform")
    before = pg.evaluate(SCROLLED)
    assert _wheel_at(pg, *at) is False, "not taken up: the wheel is the page's"
    assert svg.locator(".viewport").get_attribute("transform") == view
    assert pg.evaluate(SCROLLED) != before, "the page scrolled under the pointer"
    assert "pz-on" not in (wrap.get_attribute("class") or "")

    svg.scroll_into_view_if_needed()
    at = svg.evaluate(BACKGROUND)
    pg.mouse.click(*at)                              # taken up: a grey rule round it, the wheel zooms it
    assert "pz-on" in wrap.get_attribute("class")
    assert wrap.evaluate("(w) => getComputedStyle(w).outlineStyle") == "solid"
    view = svg.locator(".viewport").get_attribute("transform")
    before = pg.evaluate(SCROLLED)
    assert _wheel_at(pg, *at) is True
    assert svg.locator(".viewport").get_attribute("transform") != view
    assert pg.evaluate(SCROLLED) == before, "the page stays where it was while the diagram zooms"

    pg.locator("#main h1, #nav").first.click(position={"x": 2, "y": 2})     # a click outside: let go
    assert "pz-on" not in (wrap.get_attribute("class") or "")
    svg.scroll_into_view_if_needed()
    at = svg.evaluate(BACKGROUND)
    assert _wheel_at(pg, *at) is False

    svg.scroll_into_view_if_needed()
    pg.mouse.click(*svg.evaluate(BACKGROUND))        # Esc lets it go too
    assert "pz-on" in wrap.get_attribute("class")
    pg.keyboard.press("Escape")
    assert "pz-on" not in (wrap.get_attribute("class") or "")

    svg.focus()                                      # the keyboard: Enter takes it up, the arrows pan
    pg.keyboard.press("Enter")
    assert "pz-on" in wrap.get_attribute("class")
    view = svg.locator(".viewport").get_attribute("transform")
    pg.keyboard.press("ArrowLeft")
    assert svg.locator(".viewport").get_attribute("transform") != view
    pg.keyboard.press("Escape")
    assert pg.errs == []
    pg.close()


def test_a_click_on_a_part_opens_it_and_takes_the_diagram_up(browser, site):
    pg = opened(browser, site + "/overview")
    _diagram(pg)
    node = pg.locator("svg.canvas .viewport g.node[data-id^='stock:'], svg.canvas .viewport g.node[data-id^='blk:']").first
    nid = node.get_attribute("data-id")
    node.click()
    # (the page is laid out again as the part's dialog narrows it: the diagram drawn anew, still taken up)
    pg.locator(f".canvas-wrap.pz-on svg.canvas [data-id='{nid}']").first.wait_for(timeout=WAIT)
    pg.locator("#detail:not([hidden])").wait_for(timeout=WAIT)
    assert pg.errs == []
    pg.close()


def test_a_tap_takes_it_up_on_a_touch_screen(browser, site):
    ctx = browser.new_context(viewport={"width": 480, "height": 800}, has_touch=True, is_mobile=True)
    pg = ctx.new_page()
    errs: list[str] = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(site + "/overview", wait_until="load")
    svg = _diagram(pg)
    wrap = pg.locator(".canvas-wrap").first
    assert svg.evaluate("(s) => getComputedStyle(s).touchAction") != "none", "not taken up: a drag scrolls the page"
    at = svg.evaluate(BACKGROUND)
    pg.touchscreen.tap(*at)
    assert "pz-on" in wrap.get_attribute("class")
    assert svg.evaluate("(s) => getComputedStyle(s).touchAction") == "none"
    assert errs == []
    ctx.close()
