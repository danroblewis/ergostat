"""The whole slice on the Query page (docs/stories/11-the-whole-slice-on-the-query-page.md): a query that ends in a
slice and says no `as` draws each section it has, the diagrams first, each saying what it cut; a narrowing step and a
heading's `| as X` each edit the query and run it; while the answer is a whole slice the panel buttons are disabled;
a fork draws its members in the order written. And the owner's of 2026-12-03: control diagrams on the Query page start
with their values live (a loop row's too), the Values toggle means the same on every diagram, and `all | as process`
draws on a model that declares no systems.

It needs Playwright and a Chromium, as the smoke suite (tests/test_react_pages.py) does."""

from __future__ import annotations

import re
import shutil
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, WAIT, browser, open_slice_more, opened, project_with_items, settled  # noqa: F401

pytestmark = pytest.mark.slow
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("slice") / EXAMPLE)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def q_of(pg) -> str:
    return parse_qs(urlparse(pg.url).query).get("q", [""])[0]


def sections(pg) -> list[str]:
    return pg.locator(".slice-section:not([hidden])").evaluate_all("ss => ss.map(s => s.dataset.section)")


def test_a_bare_slice_draws_its_sections_and_says_their_counts(browser, site):
    pg = opened(browser, site + "/query?q=all")
    pg.locator("[data-testid='slice-view']").wait_for(timeout=WAIT)
    open_slice_more(pg)                                # (each section: laid out, or folded under "More in this slice")
    pg.locator(".slice-section[data-section='parts'] [data-testid='slice-count']", has_text="parts").wait_for(timeout=WAIT)
    pg.wait_for_function("() => !!document.querySelector(\"[data-testid='slice-times']\")?.dataset.allMs",
                         timeout=WAIT)
    got = sections(pg)
    order = ["dynamics", "control", "process", "parts", "items", "readings", "events", "runs"]
    assert {"dynamics", "control", "parts", "events"} <= set(got), got
    # (where each is drawn is the solver's; the index names them in 12.2's order, the diagrams first)
    named = pg.locator("[data-testid='slice-index'] [data-index]").evaluate_all("xs => xs.map(x => x.dataset.index)")
    assert [order.index(s) for s in named] == sorted(order.index(s) for s in named), named
    # each drawn section says its count in the engine's words, and is drawn by its panel
    # (a section folded under "More in this slice" asks its count once opened: each answered)
    pg.wait_for_function("() => [...document.querySelectorAll(\".slice-section:not([hidden]) [data-testid='slice-count']\")]"
                         ".every(c => c.innerText.trim() && c.innerText.trim() !== 'Asking…')", timeout=WAIT)
    counts = pg.locator(".slice-section:not([hidden]) [data-testid='slice-count']").all_inner_texts()
    assert all(c.strip() and c.strip() != "Asking…" for c in counts), counts
    assert "first" in pg.locator(".slice-section[data-section='events'] [data-testid='slice-count']").inner_text() \
        or "events" in pg.locator(".slice-section[data-section='events'] [data-testid='slice-count']").inner_text()
    pg.locator(".slice-section[data-section='dynamics'] .panel-form-diagram").wait_for(timeout=WAIT)
    pg.locator(".slice-section[data-section='parts'] .panel-kind-table tbody tr").first.wait_for(timeout=WAIT)
    # the index names each section; one not drawn says why, in grey
    index = pg.locator("[data-testid='slice-index']").inner_text()
    assert "Dynamics" in index and "Parts" in index
    # its counts and its index stand beside the editor (the owner, 2026-12-06), the sections right under it
    assert pg.locator(".query-head .query-beside [data-testid='slice-index']").count() == 1
    assert re.fullmatch(r"[\d,]+ parts?( of [\d,]+)?", pg.get_by_test_id("slice-line").inner_text().strip())
    box, side = pg.locator(".query-box").bounding_box(), pg.locator(".query-beside").bounding_box()
    assert side["x"] >= box["x"] + box["width"] and side["y"] < box["y"] + box["height"], (box, side)
    # no dashboard is made from here (the owner's, 2026-12-06): no keep line, no Keep as a dashboard
    assert pg.get_by_test_id("keep-slice").count() == 0 and pg.get_by_test_id("keep-line").count() == 0
    assert settled(pg) == []
    pg.close()


def test_a_narrowing_step_is_query_text_that_edits_the_box_and_runs(browser, site):
    pg = opened(browser, site + "/query?q=all")
    open_slice_more(pg)
    step = pg.locator(".slice-section[data-section='parts'] .slice-step-add", has_text="| goals")
    step.wait_for(timeout=WAIT)
    assert "add to the query" in (step.get_attribute("title") or "").lower()
    assert step.locator("code").inner_text() == "| goals"
    # (a section's steps are its tools, over its panel's corner on hover: no heading row, 2026-12-06)
    pg.locator(".slice-section[data-section='parts'] article.panel").first.hover()
    step.click()
    pg.wait_for_function("() => new URLSearchParams(location.search).get('q') === 'all | goals'", timeout=WAIT)
    pg.locator(".query-box .cm-content", has_text="all | goals").wait_for(timeout=WAIT)
    count = pg.locator(".slice-section[data-section='parts'] [data-testid='slice-count']", has_text=re.compile(r"^\d+ parts?\.$"))
    count.wait_for(state="attached", timeout=WAIT)     # (the new slice's: laid out, or under "More in this slice")
    open_slice_more(pg)
    count.wait_for(timeout=WAIT)
    pg.go_back()                                       # Back: the slice before the step
    pg.wait_for_function("() => new URLSearchParams(location.search).get('q') === 'all'", timeout=WAIT)
    dynamics = pg.locator(".slice-section[data-section='dynamics']")
    dynamics.wait_for(state="attached", timeout=WAIT)
    open_slice_more(pg)                                # (laid out, or under "More in this slice")
    dynamics.wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_a_headings_as_keeps_that_section_alone_and_runs(browser, site):
    pg = opened(browser, site + "/query?q=all")
    open_slice_more(pg)
    head = pg.locator(".slice-section[data-section='control'] [data-testid='slice-heading']")
    head.wait_for(timeout=WAIT)
    assert "| as control" in head.inner_text()
    head.click()
    pg.wait_for_function("() => new URLSearchParams(location.search).get('q') === 'all | as control'", timeout=WAIT)
    pg.locator(".query-drawn .panel-form-diagram").first.wait_for(timeout=WAIT)   # (a part a panel, when not connected)
    assert pg.locator("[data-testid='slice-view']").count() == 0
    assert settled(pg) == []
    pg.close()


def test_a_fork_draws_its_members_in_the_order_written(browser, site):
    pg = opened(browser, site + "/query?q=" + quote("all | goal inbox-short | as (runs | table\ncontrol)"))
    pg.locator("[data-testid='slice-view']").wait_for(timeout=WAIT)
    pg.wait_for_function("() => document.querySelectorAll('.slice-section').length === 2", timeout=WAIT)
    names = pg.locator(".slice-section").evaluate_all("ss => ss.map(s => s.dataset.section)")
    assert sorted(names) == ["control", "runs | table"], names                  # (where each is drawn: the solver's)
    named = pg.locator("[data-testid='slice-index'] [data-index]").evaluate_all("xs => xs.map(x => x.dataset.index)")
    assert named == ["runs | table", "control"], named                          # named in the order written
    assert settled(pg) == []
    pg.close()


def test_a_goals_loop_row_on_the_query_page_shows_its_values_live(browser, site):
    """The owner, 2026-12-03: "the control diagrams on the query page don't show live metrics"."""
    pg = opened(browser, site + "/query?q=" + quote("all | goal inbox-short | as control"))
    row = pg.locator(".query-drawn .lr-loop[data-goal='inbox-short']")
    row.wait_for(timeout=WAIT)
    for sym in ("r", "e", "u", "y"):
        val = row.locator(f".lr-sig[data-sig='{sym}'] .lr-val")
        val.first.wait_for(timeout=WAIT)
        assert (val.first.text_content() or "").strip(), sym
    # its Values turns them off, kept for this viewer
    pg.locator(".query-drawn .lr-values .diagram-values").click()
    pg.wait_for_function("() => !document.querySelector(\".lr-sig[data-sig='e'] .lr-val\")", timeout=WAIT)  # (r: the model's)
    pg.reload()
    row.wait_for(timeout=WAIT)
    pg.wait_for_timeout(1500)
    assert row.locator(".lr-sig[data-sig='e'] .lr-val").count() == 0, "the viewer's off is kept"
    assert settled(pg) == []
    pg.close()


def _press(b) -> None:
    """A diagram's Values pressed: on a still figure it is over the drawing's corner on hover (2026-12-06)."""
    wrap = b.locator("xpath=ancestor::div[contains(@class, 'canvas-wrap')][1]")
    if wrap.count():
        wrap.hover()
    b.click()


def _values_shown(pg, scope: str) -> bool:
    """Whether every drawing (each part, where its parts are not connected) shows its values."""
    return all(pg.locator(f"{scope} .canvas-wrap").evaluate_all("ws => ws.map(w => !w.classList.contains('values-off'))"))


def test_values_off_means_the_symbols_alone_on_dynamics_and_control_alike(browser, site):
    """The owner, 2026-12-03: "the dynamics diagram shows them by default even with live turned off, but the control
    diagram respects the live"."""
    pg = opened(browser, site + "/query?q=" + quote("all | as dynamics"))
    pg.locator(".query-drawn .canvas-wrap .sd-value.live").first.wait_for(timeout=WAIT)
    assert _values_shown(pg, ".query-drawn")
    for b in pg.locator(".query-drawn .diagram-values").all():
        _press(b)
    pg.wait_for_function("() => [...document.querySelectorAll('.query-drawn .canvas-wrap')].every(w => w.classList.contains('values-off'))",
                         timeout=WAIT)
    assert not pg.locator(".query-drawn .sd-value.live").first.is_visible()
    pg.goto(site + "/query?q=" + quote("all | as control"))
    # (each part drawn: a goal's loop as its row, the rest as blocks)
    pg.locator(".query-drawn .canvas-wrap .bd-node, .query-drawn .canvas-wrap .lr-loop").first.wait_for(timeout=WAIT)
    vals = pg.locator(".query-drawn .diagram-values")
    assert {v.get_attribute("aria-pressed") for v in vals.all()} == {"true"}
    for v in vals.all():
        _press(v)
    pg.wait_for_function("() => [...document.querySelectorAll('.query-drawn .diagram-values')].every(v => v.getAttribute('aria-pressed') "
                         "=== 'false')", timeout=WAIT)
    assert not _values_shown(pg, ".query-drawn")
    assert settled(pg) == []
    pg.close()


FARM_MATERIALIZATION = """
materializations:
  render-job:
    query: key.startswith('job/')
    fields:
      state:
        values: [queued, rendering, done]
    events:
      queued: {when: "type == 'job.queued'", state: set('queued')}
      rendering: {when: "type == 'job.started'", state: set('rendering')}
      done: {when: "type == 'job.done'", state: set('done')}
"""


@pytest.fixture(scope="module")
def farm(tmp_path_factory):
    """examples/modelling3-farm (a model that declares no systems of its own) with a materialization such as modelling3 writes."""
    d = tmp_path_factory.mktemp("farm") / "render-farm"
    shutil.copytree(ROOT / "examples" / "modelling3-farm", d)
    f = d / "ergostat.yaml"
    f.write_text(f.read_text() + FARM_MATERIALIZATION)
    p = Project(mdl.load(d))
    assert not [s for s in p.model.spec.systems if s != "modelling"], "none of its own (modelling3's only)"
    now = time.time()
    for i in range(6):
        p.events.add("job.queued", item=f"job/{i}", at=now - 600 + i)
        if i % 2:
            p.events.add("job.started", item=f"job/{i}", at=now - 300 + i)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_all_as_process_draws_on_a_model_with_no_systems(browser, farm):
    """The owner, 2026-12-03: "Is it possible to make a process diagram? I have tried and I'm not seeing one"."""
    pg = opened(browser, farm + "/query?q=" + quote("all | as process"))
    pg.locator(".query-drawn .panel-form-diagram").wait_for(timeout=WAIT)
    pg.wait_for_function("() => /render-job/.test(document.querySelector('.query-drawn')?.textContent || '')",
                         timeout=WAIT)
    assert re.search(r"queued", pg.locator(".query-drawn").inner_text())
    assert settled(pg) == []
    pg.close()


@pytest.fixture(scope="module")
def story1(tmp_path_factory):
    """Story 1 at 15 minutes (tests/fixtures/story1): two goals stuck, model-fits (its improver never ran) and
    tasks-running-held (its stopper's last run failed)."""
    from tests.model_algebra.worlds import story1 as build
    p = build.build(tmp_path_factory.mktemp("story1") / "chirp", time.time(), held=True)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_several_stuck_loops_show_where_each_stops_and_the_failing_block(browser, story1):
    """The owner, 2026-12-03: "the control diagram doesn't seem to show the state of a goal; I want to see the blocks
    that are failing or stuck in the result"."""
    pg = opened(browser, story1 + "/query?q=" + quote("all | loops through (all | goals stuck) | as control"))
    pg.locator(".query-drawn .bd-node[data-id='blk:stopper']").wait_for(timeout=WAIT)
    stops = pg.locator(".query-drawn .bd-stop.s-off")
    stops.first.wait_for(timeout=WAIT)
    said = {t.strip() for t in stops.all_text_contents()}
    assert {"stops here: failed", "stops here: never ran"} <= said, said
    assert pg.locator(".query-drawn .bd-node[data-id='blk:stopper'] .bd-stop").text_content() == "stops here: failed"
    notes = pg.locator(".query-drawn .lr-notes .lr-note")
    notes.first.wait_for(timeout=WAIT)
    goals = notes.evaluate_all("ns => ns.map(n => n.dataset.goal)")
    assert set(goals) == {"model-fits", "tasks-running-held"}, goals
    assert "no slot free" in notes.filter(has_text="tasks-running-held").first.inner_text()
    # one goal's loop row: its stop in red with its word, and its note
    pg.goto(story1 + "/query?q=" + quote("all | goal tasks-running-held | as control"))
    word = pg.locator(".query-drawn .lr-loop .lr-word.lr-off")
    word.wait_for(timeout=WAIT)
    assert word.text_content() == "stops here: failed"
    assert "Stuck" in pg.locator(".query-drawn .lr-loop .lr-note").first.inner_text()
    assert settled(pg) == []
    pg.close()
