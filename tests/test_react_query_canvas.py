"""Building a dashboard on the Query page (docs/stories/12-building-a-dashboard-on-the-query-page.md): the panel being
built named on its keep line (the kind said from its `as`) and dragged onto a dashboard drawn below in edit mode (the
canvas), where it lands at the hairline at its kind's size; a drop let go away from the canvas puts nothing; Put on
the dashboard opens one when none is open; a bare slice dragged on whole, a panel a section; Into the box takes a
canvas panel's query into the box and Run redraws it in its place; Save writes the dashboard as its own Save does, in
the new form (name:, no kind: where the as says it); the page drafter, on the same canvas, places its panels and says
why each is where it is, and lists the queries it tried. No AI is spent: tests/fake_ai.py answers as scripted."""

from __future__ import annotations

import base64
import importlib.util
import json
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import pytest
import yaml

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_query_slice_layout import unfolded, word
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled  # noqa: F401

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                                   reason="the React page is not built")]

ROOT = Path(__file__).resolve().parent
BOARD = """
dashboards:
  desk:
    title: The desk
    nav: Desk
    panels:
      - {panel: document, title: Alpha, size: m, draw: {text: The first.}}
      - {panel: document, title: Beta, size: m, draw: {text: The second.}}
      - {panel: document, title: Gamma, size: s, draw: {text: The third.}}
"""
GOALS = "all | where kind = goal | show name, state | as table"
BARE = "all | where kind = goal"


@pytest.fixture
def desk(tmp_path):
    p = project_with_items(tmp_path / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def query_page(browser, url: str, q: str, canvas: str | None = "dashboard:desk"):
    pg = opened(browser, f"{url}/query?q={quote(q)}" + (f"&canvas={quote(canvas)}" if canvas else ""))
    if canvas:
        pg.get_by_test_id("canvas").locator(".panel[aria-label='Gamma']").wait_for(timeout=WAIT)
        pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)
    return pg


def titles(pg) -> list[str]:
    return pg.get_by_test_id("canvas").locator("article.panel").evaluate_all(
        "(xs) => xs.map((x) => x.getAttribute('aria-label'))")


def drag(pg, handle, x: float, y: float, release: bool = True):
    """The pointer down on ``handle``, moved to (x, y) in steps, let go there."""
    h = handle.bounding_box()
    pg.mouse.move(h["x"] + h["width"] / 2, h["y"] + h["height"] / 2)
    pg.mouse.down()
    pg.mouse.move(x, y, steps=10)
    if release:
        pg.mouse.up()


def beside(pg, title: str, after: bool = True) -> tuple[float, float]:
    """A point over a canvas panel: past its middle (after it), or before it."""
    box = pg.get_by_test_id("canvas").locator(f".panel[aria-label='{title}']")
    box.scroll_into_view_if_needed()
    r = box.bounding_box()
    return r["x"] + r["width"] * (0.8 if after else 0.2), r["y"] + r["height"] / 2


def saved_desk(p) -> list[dict]:
    return yaml.safe_load(p.model.path.read_text())["dashboards"]["desk"]["panels"]


def save(pg):
    pg.get_by_test_id("canvas").locator("button[data-save=one]").click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)


def test_the_panel_being_built_is_named_dragged_onto_the_canvas_and_saved_in_the_new_form(browser, desk):
    p, url = desk
    pg = query_page(browser, url, GOALS)
    keep = pg.get_by_test_id("keep-line")
    name = keep.get_by_label("Its name")
    name.wait_for(timeout=WAIT)
    assert name.input_value() == "Everything: its goals"                    # guessed from its focus and what it shows
    assert keep.get_by_test_id("keep-kind").inner_text() == "drawn by Table, from as table"
    name.fill("The goals")
    x, y = beside(pg, "Alpha")
    drag(pg, keep.get_by_label("Drag it onto the dashboard"), x, y, release=False)
    assert pg.locator(".dash-drop").count() == 1                            # the hairline where it would land
    pg.mouse.up()
    canvas = pg.get_by_test_id("canvas")
    canvas.locator(".panel[aria-label='The goals'] tbody tr").first.wait_for(timeout=WAIT)   # drawn live, unsaved
    assert titles(pg) == ["Alpha", "The goals", "Beta", "Gamma"]
    assert "panel-m" in canvas.locator(".panel[aria-label='The goals']").get_attribute("class")   # a table: half
    assert saved_desk(p)[1]["title"] == "Beta"                              # nothing written until Save
    save(pg)
    got = saved_desk(p)
    assert got[1] == {"name": "The goals", "query": {"model": GOALS}, "size": "m"}          # no kind: as table says it
    assert got[0]["name"] == "Alpha" and got[0]["kind"] == "document" and "panel" not in got[0]
    assert settled(pg) == []
    pg.close()


def test_a_drop_away_from_the_canvas_puts_nothing_and_put_on_the_dashboard_opens_one(browser, desk):
    p, url = desk
    pg = query_page(browser, url, GOALS)
    keep = pg.get_by_test_id("keep-line")
    keep.get_by_label("Its name").wait_for(timeout=WAIT)
    q = pg.locator(".query-box").bounding_box()
    drag(pg, keep.get_by_label("Drag it onto the dashboard"), q["x"] + 40, q["y"] + 20)    # let go over the box
    pg.wait_for_timeout(300)
    assert titles(pg) == ["Alpha", "Beta", "Gamma"] and pg.locator(".dash-drop").count() == 0
    # the keyboard's way: Put on the dashboard puts it at the end (and, with none open, opens one)
    keep.get_by_role("button", name="Put on the dashboard").click()
    pg.get_by_test_id("canvas").locator(".panel[aria-label='Everything: its goals']").wait_for(timeout=WAIT)
    assert titles(pg)[-1] == "Everything: its goals"
    pg.get_by_test_id("canvas").get_by_role("button", name="Close").click()
    pg.get_by_test_id("canvas").wait_for(state="detached", timeout=WAIT)
    keep.get_by_role("button", name="Put on the dashboard").click()           # none open: its Overview, it at the end
    pg.get_by_test_id("canvas").locator(".panel[aria-label='Everything: its goals']").wait_for(timeout=WAIT)
    assert parse_qs(urlparse(pg.url).query)["canvas"] == ["page:overview"]
    assert settled(pg) == []
    pg.close()


HELD = """() => {
  const r = (s) => { const b = document.querySelector(s).getBoundingClientRect(); return {top: b.top, bottom: b.bottom, left: b.left, right: b.right}; };
  const page = document.querySelector('.query-page'), keep = document.querySelector('[data-testid=keep-line]');
  const head = document.querySelector('[data-testid=canvas] .query-canvas-head'), canvas = document.querySelector('[data-testid=canvas]');
  return {page: r('.query-page'), keep: r('[data-testid=keep-line]'), head: r('[data-testid=canvas] .query-canvas-head'),
          canvas: canvas.getBoundingClientRect().top, keepBg: getComputedStyle(keep).backgroundColor,
          headBg: getComputedStyle(head).backgroundColor, bg: getComputedStyle(page).getPropertyValue('--bg').trim()};
}"""


def _scrolled(pg, by: int = 600) -> dict:
    """The page scrolled until the canvas's top is ``by`` pixels above the page's, then where the two held lines are."""
    pg.evaluate("""(by) => { const page = document.querySelector('.query-page');
        const c = document.querySelector('[data-testid=canvas]');
        page.scrollTop += c.getBoundingClientRect().top - page.getBoundingClientRect().top + by; }""", by)
    pg.wait_for_timeout(200)
    return pg.evaluate(HELD)


def _rgb(hex_: str) -> str:
    h = hex_.lstrip("#")
    return "rgb({}, {}, {})".format(*(int(h[i:i + 2], 16) for i in (0, 2, 4)))


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_keep_line_and_the_canvas_edit_bar_stack_when_scrolled_and_neither_covers_the_other(browser, desk, scheme):
    p, url = desk
    pg = query_page(browser, url, GOALS)
    pg.emulate_media(color_scheme=scheme)
    pg.get_by_test_id("keep-line").get_by_label("Its name").wait_for(timeout=WAIT)
    for width in (1280, 1700):                                              # stacked; above 1600, side by side
        pg.set_viewport_size({"width": width, "height": 420})   # (short enough that the canvas scrolls under, 63a4bb805)
        pg.wait_for_timeout(300)
        for more in (False, True):                                          # the keep line grows with More
            if more:
                pg.get_by_test_id("keep-line").get_by_role("button", name="More").click()
            g = _scrolled(pg)
            k, h = g["keep"], g["head"]
            assert g["canvas"] < g["page"]["top"], g                         # the canvas scrolled under them
            assert g["keepBg"] == g["headBg"] == _rgb(g["bg"]), g           # solid, the page's own background
            assert h["top"] >= g["page"]["top"] - 0.5, g                    # the edit bar held in sight
            if width < 1600:
                assert abs(k["top"] - g["page"]["top"]) < 0.5, g             # the keep line held at the top
                assert abs(h["top"] - k["bottom"]) < 0.5, g                  # the edit bar right under it: no overlap, no gap
            else:
                assert k["right"] <= h["left"] or k["bottom"] <= h["top"] or h["bottom"] <= k["top"], g   # beside it
            if more:
                pg.get_by_test_id("keep-line").get_by_role("button", name="More").click()
    assert settled(pg) == []
    pg.close()


def _plan(url: str) -> list[dict]:
    """The bare slice's sections as story 11's page asks them (the plan: `bare: "plan"`)."""
    import urllib.request
    raw = base64.urlsafe_b64encode(json.dumps({"since": 3600, "points": 60, "queries": [
        {"id": "p", "source": "model", "text": BARE, "bare": "plan"}]}).encode()).decode().rstrip("=")
    with urllib.request.urlopen(f"{url}/api/query?q={raw}") as r:
        return json.load(r)["results"][0]["sections"]


def test_a_bare_slice_is_dragged_on_whole_a_panel_a_section(browser, desk):
    p, url = desk
    secs = _plan(url)
    assert len(secs) >= 2, secs
    pg = opened(browser, f"{url}/query?q={quote(BARE)}&canvas=dashboard:desk")
    pg.get_by_test_id("canvas").locator(".panel[aria-label='Gamma']").wait_for(timeout=WAIT)
    pg.get_by_test_id("slice-view").wait_for(timeout=WAIT)
    pg.wait_for_function("() => !!document.querySelector(\"[data-testid='slice-times']\")?.dataset.allMs",
                         timeout=WAIT)
    pg.get_by_test_id("slice-solved").wait_for(state="attached", timeout=WAIT)     # (placed by the solver)
    # (a panel a section that has something to draw, in the slice view's order and at its places)
    # (the solver's order: the grid's sections, then those it folded under "More in this slice")
    drawn = pg.locator(".slice-grid > .slice-section:not([hidden])").evaluate_all(
        "ss => ss.map(s => [s.dataset.section, s.dataset.size])")
    secs = [next(s for s in secs if s["section"] == d) for d, _ in drawn]
    whole = pg.get_by_test_id("keep-slice")
    whole.get_by_text(f"The whole slice: {len(secs)} sections, a panel each, as laid out").wait_for(timeout=WAIT)
    assert pg.get_by_test_id("keep-line").count() == 0                    # a panel draws one rendering (D6): no keep line
    x, y = beside(pg, "Gamma", after=False)
    drag(pg, whole.get_by_label("Drag the whole slice onto the dashboard"), x, y)
    pg.get_by_test_id("canvas").locator(".panel[aria-label='Everything: its parts']").wait_for(timeout=WAIT)
    got_titles = titles(pg)
    assert got_titles[:2] == ["Alpha", "Beta"] and got_titles[-1] == "Gamma" and len(got_titles) == 3 + len(secs)
    save(pg)
    got = saved_desk(p)
    asked = [s["query"].replace("\n| ", " | ") for s in secs]
    assert [g["query"]["model"] for g in got[2:2 + len(secs)]] == asked
    # (each at its drawn span in the YAML's width words; size-tall: taller)
    assert [g["size"].split("-")[0] for g in got[2:2 + len(secs)]] == [word(z) for _, z in drawn]
    (parts,) = [g for g in got if g.get("name") == "Everything: its parts"]
    assert parts["query"] == {"model": f"{BARE} | as table"} and "panel" not in parts and "kind" not in parts
    pg.close()


def test_a_sections_handle_drags_that_section_alone(browser, desk):
    """Story 12's handle on each of story 11's section headings: one section, as the panel its heading keeps."""
    p, url = desk
    pg = opened(browser, f"{url}/query?q={quote(BARE)}&canvas=dashboard:desk")
    pg.get_by_test_id("canvas").locator(".panel[aria-label='Gamma']").wait_for(timeout=WAIT)
    unfolded(pg)                                       # (it may be among those folded under "More in this slice")
    handle = pg.locator(".slice-section:not([hidden])[data-section='parts'] [data-testid='section-handle']")
    handle.wait_for(timeout=WAIT)
    handle.focus()                                     # (the keyboard's way: Enter puts it at the dashboard's end)
    pg.keyboard.press("Enter")
    pg.get_by_test_id("canvas").locator(".panel[aria-label='Everything: its parts']").wait_for(timeout=WAIT)
    assert titles(pg) == ["Alpha", "Beta", "Gamma", "Everything: its parts"]
    assert settled(pg) == []
    pg.close()


def test_into_the_box_changes_a_canvas_panel_in_its_place(browser, desk):
    p, url = desk
    pg = query_page(browser, url, GOALS)
    keep = pg.get_by_test_id("keep-line")
    keep.get_by_label("Its name").fill("The goals")
    keep.get_by_role("button", name="Put on the dashboard").click()
    canvas = pg.get_by_test_id("canvas")
    canvas.locator(".panel[aria-label='The goals'] tbody tr").first.wait_for(timeout=WAIT)
    canvas.get_by_role("button", name="Into the box: The goals").click()
    assert pg.get_by_test_id("query-changing").inner_text().startswith("Changing The goals, on The desk")
    assert pg.locator(".query-box .cm-content").inner_text().strip() == GOALS
    pg.locator(".query-box .cm-content").click()
    pg.keyboard.press("ControlOrMeta+a")
    pg.keyboard.type("all | where kind = goal | show name | as table")
    pg.keyboard.press("Escape")
    pg.keyboard.press("ControlOrMeta+Enter")
    pg.wait_for_function("() => [...document.querySelectorAll(\"[data-testid=canvas] .panel[aria-label='The goals'] th\")]"
                         ".map((x) => x.textContent.trim()).join(',') === 'id,name'", timeout=WAIT)
    assert titles(pg) == ["Alpha", "Beta", "Gamma", "The goals"]           # in its place
    pg.get_by_test_id("query-changing").get_by_role("button", name="Done").click()
    assert pg.get_by_test_id("query-changing").count() == 0
    save(pg)
    assert saved_desk(p)[3]["query"] == {"model": "all | where kind = goal | show name | as table"}
    assert settled(pg) == []
    pg.close()


_SPEC = importlib.util.spec_from_file_location("story1_build", ROOT / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)

STUCK = "all | where kind = goal and state = stuck | show name, why | as table"
EVERY = "all | where kind = goal | show name, state, keeps, value | as table"
PLAN = {"plan": {"problem": "Which goals are stuck, and how each reads now.",
                 "glance": ["which goals are stuck", "how every goal reads now"],
                 "panels": ["Which goals are stuck: a table", "Each goal as it reads now: a table"]}}
DRAFT = {"dashboard": {"title": "Goals now", "panels": [
    {"title": "Which goals are stuck", "source": "model", "kind": "table", "size": "m", "query": STUCK, "answers": 1,
     "why": "the answer above the fold"},
    {"title": "Each goal as it reads now", "source": "model", "kind": "table", "size": "m", "query": EVERY, "answers": 2}]}}


@pytest.fixture
def chirp(tmp_path, monkeypatch):
    p = story1.build(tmp_path / "chirp", time.time(), held=True, pages=True)
    script = tmp_path / "answers.json"
    monkeypatch.setenv("ERGOSTAT_AI", str(ROOT / "fake_ai.py"))
    monkeypatch.setenv("ERGOSTAT_FAKE_AI", str(script))
    server, url = web.serve(p, 0)
    try:
        yield p, url, script
    finally:
        server.shutdown()
        server.server_close()


def test_the_drafter_on_the_canvas_places_its_panels_says_why_and_lists_what_it_tried(browser, chirp):
    p, url, script = chirp
    script.write_text(json.dumps([PLAN, {"try": {"source": "model", "query": "all | where kind = goal"}},
                                  {"try": {"source": "model", "query": STUCK}}, DRAFT, {"confirmed": "the answer first"}]))
    pg = opened(browser, f"{url}/query?q={quote(EVERY)}&canvas=new")
    box = pg.get_by_test_id("page-draft")
    box.get_by_label("The question this page should answer").fill("which of my goals are stuck?")
    box.get_by_role("button", name="Draft", exact=True).click()
    canvas = pg.get_by_test_id("canvas")
    stuck = canvas.locator("article.panel[aria-label='Which goals are stuck']")
    stuck.wait_for(timeout=WAIT)
    # why each is where it is: one muted line under its title row, while editing
    assert stuck.get_by_test_id("placed").inner_text() == "1st, the answer above the fold"
    every = canvas.locator("article.panel[aria-label='Each goal as it reads now']")
    assert every.get_by_test_id("placed").inner_text().startswith("2nd, ")
    assert every.get_by_test_id("placed").get_attribute("title") == "It answers: how every goal reads now"
    pg.get_by_test_id("first-screen").get_by_text(re.compile(r"first screen: questions 1 and 2 whole, 2 panels · 2 panels in all"))\
        .wait_for(timeout=WAIT)
    # what it tried: each query, kept or dropped and why; a click puts it in the box
    tried = box.get_by_test_id("draft-tried")
    tried.locator("summary").click()
    assert tried.locator("summary").inner_text() == "Tried: 3 queries, 2 kept"
    rows = tried.locator("tbody tr").all_inner_texts()
    assert "explored: its sections are the members to choose from" in rows[0] and "slice" in rows[0]
    assert "kept: panel 1: question 1" in rows[1]
    tried.get_by_role("button", name=STUCK).click()
    pg.wait_for_function(f"() => document.querySelector('.query-box .cm-content')?.innerText.trim() === {json.dumps(STUCK)}",
                         timeout=WAIT)
    # kept on its question's item
    (q,) = [e["item"] for e in p.events.query(n=None, type="ergostat.question.asked")]
    placed = [e["data"] for e in p.events.query(n=None, item=q, type="ergostat.question.placed")]
    assert [x["panel"] for x in placed] == ["Which goals are stuck", "Each goal as it reads now"]
    assert len(p.events.query(n=None, item=q, type="ergostat.question.tried")) == 3
    assert settled(pg) == []
    pg.close()
