"""The Story 1 review's fixes on the page, over the "Story 1 at 15 minutes" fixture (tests/fixtures/story1): a diagram
panel sized to its drawing (never below 0.8), the window since the record began when it is younger than an hour, tables
at the page's size with thousands separated, Edit in the head's row, and a projection's states and items (chips as wide
as their names, counts apart, no wrapped rows, the key not repeated)."""

from __future__ import annotations

import importlib.util
import re
import time
from pathlib import Path

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

_SPEC = importlib.util.spec_from_file_location("story1_build", Path(__file__).parent / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = story1.build(tmp_path_factory.mktemp("story1-page") / "chirp", time.time())
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f'article.panel[aria-label="{title}"]')


def test_v1_overview_diagram_sized_window_whole_tables_and_head(browser, site):
    pg = opened(browser, site + "/overview?design=v1")
    d = panel(pg, "Your events, and what modelling does with them: events-explained")
    d.locator(".viewport .node").first.wait_for(timeout=WAIT)
    settled(pg)
    k = float(re.search(r"scale\(([\d.]+)\)", d.locator(".viewport").get_attribute("transform")).group(1))
    assert k >= 0.8 - 1e-6                                       # never shrunk below 0.8: it pans instead
    canvas = d.locator(".canvas-wrap.canvas-sized")
    assert canvas.count() == 1 and 120 <= canvas.bounding_box()["height"] <= 900
    assert d.locator("[data-key='stock:unexplained-events'], .node").count() > 0
    assert "model-error" not in d.locator(".viewport").text_content()             # the story's loop, not every loop
    assert pg.locator("#when").inner_text().count("Since start") == 1             # not the last hour
    src = panel(pg, "Your events, by source")
    src.locator("td", has_text=re.compile(r"^\d{1,3},\d{3}$")).first.wait_for(timeout=WAIT)  # 8,698: separated
    assert src.locator("table").evaluate("t => getComputedStyle(t).fontSize") == "14px"
    edit = pg.locator(".page-edit button", has_text="Edit")
    name = pg.locator("[data-page-head] .page-head-name")
    e, n = edit.bounding_box(), name.bounding_box()
    assert e["y"] < n["y"] + n["height"] and e["y"] + e["height"] > n["y"] - 30      # in the head's row, not above it
    assert not re.search(r"\de-\d", pg.locator("main").inner_text())                  # never 8.64e-7
    assert settled(pg) == []
    pg.close()


def test_v1_overview_each_source_s_pipe_and_every_level_pane_headed_by_its_unit(browser, site):
    pg = opened(browser, site + "/overview?design=v1")
    d = panel(pg, "Your events, and what modelling does with them: events-explained")
    d.locator(".viewport .node").first.wait_for(timeout=WAIT)
    pg.wait_for_function("() => document.querySelector('article.panel[aria-label=\"Your events, and what modelling does "
                         "with them: events-explained\"] .viewport')?.textContent.includes('source: ec2-feed')", timeout=WAIT)
    text = d.locator(".viewport").text_content()
    assert "source: ebs-feed" in text and "source: rds-feed" in text           # the tally's sources, each a pipe
    assert "no source read yet" not in text
    lv = panel(pg, "Levels")
    lv.locator(".tc-pane").first.wait_for(timeout=WAIT)
    # (model-error's series answers after the others on a busy machine: its pane is waited for, never read early)
    lv.locator(".tc-pane .tc-head", has_text="dimensionless").first.wait_for(state="attached", timeout=WAIT)
    heads = lv.locator(".tc-pane .tc-head").all_inner_texts()
    assert heads and "1" not in heads and all(h.strip() for h in heads), heads      # never a bare number, never none
    # model-error's unit, 1: read (the fit the Fit page shows), its pane headed in words, never a bare "1"
    assert "dimensionless" in heads, heads
    assert lv.locator("[data-no-reading]").count() == 0
    assert settled(pg) == []
    pg.close()


def test_v1_overview_marks_its_two_loops_every_sign_and_one_rate_unit(browser, site):
    pg = opened(browser, site + "/overview?design=v1")
    d = panel(pg, "Your events, and what modelling does with them: events-explained")
    d.locator(".sd-loop-mark").first.wait_for(timeout=WAIT)
    settled(pg)
    marks = sorted(d.locator(".sd-loop-mark").all_text_contents())
    assert [m.replace(" ", "") for m in marks] == ["↻B1events-explained", "↻R1rework"], marks   # never B20
    assert d.locator(".polarity.unknown").count() == 0                            # no ? where the sign is known
    rates = [t for t in d.locator(".viewport text.sd-value").all_text_contents() if re.match(r"^[\d.,]+/", t)]
    assert rates and all(t.endswith("/h") for t in rates), rates                  # one rate unit, said once
    said = " ".join(d.locator(".viewport text").all_text_contents())             # (a merged stub names them on hover)
    assert "changes-made-by-redesigner" not in said and "4 more inflows" in said   # (the owner's own among them)
    assert settled(pg) == []
    pg.close()


def test_v3_control_charts_a_point_a_minute_the_outside_counted(browser, site):
    pg = opened(browser, site + "/overview?design=v3")
    pg.locator("article.panel-kind-time-chart [data-limits]").first.wait_for(timeout=WAIT)
    settled(pg)
    charts = pg.locator("article.panel-kind-time-chart").all()
    assert len(charts) == 4
    for c in charts:
        dots = c.locator("circle.tc-dot, circle.tc-hollow").count()
        assert 0 < dots <= 32, dots                                            # a minute a point, not every 10 s step
        assert c.locator("[data-outside-label]").count() <= 2                 # the extreme each side, no more
        assert c.locator("[data-said]").count() <= 3, c.locator("[data-said]").all_inner_texts()
        boxes = [b for b in (x.bounding_box() for x in c.locator("text.tc-words").all()) if b]
        for i, a in enumerate(boxes):                                          # never one label over another
            for b in boxes[i + 1:]:
                assert not (a["x"] < b["x"] + b["width"] and b["x"] < a["x"] + a["width"]
                            and a["y"] < b["y"] + b["height"] and b["y"] < a["y"] + a["height"]), (a, b)
    assert settled(pg) == []
    pg.close()


def test_spans_say_the_date_once_and_never_cut_a_lane_s_name(browser, site):
    pg = opened(browser, site + "/modelling/goals/events-explained?design=v3")
    j = panel(pg, "What exactly is happening? Each unexplained-events item's journey through the steps")
    j.locator(".spans-lane-name").first.wait_for(timeout=WAIT)
    settled(pg)
    for n in j.locator(".spans-lane-name").all():                                # its whole name, never "source: ec2…"
        assert n.evaluate("e => e.scrollWidth <= e.clientWidth"), n.inner_text()
    ticks = j.locator(".item-timeline-axis span").all_inner_texts()
    assert sum(bool(re.search(r"\d{4}-\d\d-\d\d", t)) for t in ticks) == 1, ticks      # the date once, then times
    assert settled(pg) == []
    pg.close()


def test_the_missing_content_is_there(browser, site):
    pg = opened(browser, site + "/agents/drafter?design=v1")                  # the drafter: what each session made
    s = panel(pg, "Its sessions")
    s.locator("td[data-col='made']", has_text="projection task drafted").first.wait_for(timeout=WAIT)
    present_ = panel(pg, "Its spend and turns")
    present_.locator("circle.tc-dot").first.wait_for(timeout=WAIT)
    pg.close()
    pg = opened(browser, site + "/modelling/goals/events-explained?design=v2")
    lanes = panel(pg, "What acted on its changes").locator(".spans-lane-name")
    lanes.first.wait_for(timeout=WAIT)
    assert {"judge", "model-reviewer", "written"} <= set(lanes.all_inner_texts())
    r = panel(pg, "Its response")
    pg.wait_for_function("() => /y is [\\d,]+/.test(document.querySelector('article.panel[aria-label=\"Its response\"]')"
                         "?.textContent || '')", timeout=WAIT)                 # its conclusion in words
    assert "stuck at" in r.inner_text()
    pg.close()
    pg = opened(browser, site + "/overview?design=v3")                         # the whole ladder of a written item
    pg.locator("[data-ladder], .vs-ladder, svg").first.wait_for(timeout=WAIT)
    pg.wait_for_function("() => document.body.textContent.includes('lead 7m30s')", timeout=WAIT)
    pg.close()


def test_a_small_drawing_gets_a_panel_its_size(browser, site):
    pg = opened(browser, site + "/agents/drafter?design=v1")
    d = panel(pg, "Its place in the stocks and flows")
    d.locator(".viewport .node").first.wait_for(timeout=WAIT)
    settled(pg)
    k = float(re.search(r"scale\(([\d.]+)\)", d.locator(".viewport").get_attribute("transform")).group(1))
    assert k == 1                                                                  # at full size
    assert d.locator(".canvas-wrap").bounding_box()["height"] < 432                # not the old fixed box
    assert settled(pg) == []
    pg.close()


def test_a_projection_s_states_and_items(browser, site):
    pg = opened(browser, site + "/task")
    g = pg.locator(".state-graph .sg-canvas")
    g.wait_for(timeout=WAIT)
    settled(pg)
    cut = pg.evaluate("[...document.querySelectorAll('.state-graph .sg-canvas .stbox')].filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.textContent)")
    assert cut == []                                                               # every name whole
    boxes = pg.evaluate("[...document.querySelectorAll('.state-graph .sg-edge text')].map(t => { const b = t.getBBox(); return [b.x, b.y, b.width, b.height] })")
    assert boxes
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert not (a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]), (a, b)
    items = pg.locator("[data-panel='items'] table")
    items.locator("tbody tr").first.wait_for(timeout=WAIT)
    heads = [h.strip() for h in items.locator("thead th").all_inner_texts()]
    assert "taskArn" not in heads                                                  # the key is the item column already
    tall = pg.evaluate("Math.max(...[...document.querySelectorAll('[data-panel=items] table tbody tr')].map(r => r.getBoundingClientRect().height))")
    assert tall < 48                                                               # one line a row
    assert settled(pg) == []
    pg.close()


def test_an_agent_with_a_run_open_is_said_running_for_never_idle(browser, site):
    """The drafter's run has begun and not ended (its open run in ergostat.run), and the seeded instance is not running
    (round 3: "the drafter is running" beside "Not running"): its page's summary says it "was running when ergostat
    stopped", never "idle for" nor "running for", the Agents page's list of their objects says it in its state's place,
    and v1's head says it as its state; an agent with no run open keeps its state."""
    pg = opened(browser, site + "/agents/drafter")
    pg.locator("main").get_by_text("was running when ergostat stopped").first.wait_for(timeout=WAIT)   # its summary's state
    said = pg.locator("main").inner_text()
    assert "idle for" not in said and not re.search(r"running for \d+m", said), said[:600]
    assert settled(pg) == []
    pg.close()
    pg = opened(browser, site + "/agents")
    row = pg.locator("[data-panel='items'] table tbody tr", has_text="drafter")
    row.first.wait_for(timeout=WAIT)
    assert re.search(r"was running when ergostat stopped \(\d\d:\d\d", row.first.inner_text())
    assert "running" not in pg.locator("[data-panel='items'] table tbody tr", has_text="fixer").first.inner_text()
    assert settled(pg) == []
    pg.close()
    pg = opened(browser, site + "/agents/drafter?design=v1")
    pg.locator("[data-page-head] .general-fields-row").wait_for(timeout=WAIT)
    pg.wait_for_function("() => /was running when ergostat stopped/.test(document.querySelector('[data-page-head]')?.textContent || '')",
                         timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_a_time_goal_reads_in_its_setpoint_s_unit_and_its_open_loop_says_so(browser, site):
    """Round 3 (all four testers): oldest-task-running (kept in hours) read 0.629 beside ≤ 45m on the loop, the head
    and the response's axis, and "met: nothing has measured y yet" sat over a plotted y. A time is said as one, and
    an open loop's y is said without an e; a stock's sum with one input is no sum."""
    pg = opened(browser, site + "/goals/tasks-running-on-time?design=v2")
    loop = pg.locator("svg.lr").first
    loop.wait_for(timeout=WAIT)
    settled(pg)
    said = loop.text_content()
    assert "hours" not in said and "0.629" not in said and re.search(r"\d+m", said), said
    assert loop.locator("circle.lr-sum").count() == 1            # r's sum alone: nothing but u goes into P
    head = pg.locator("[data-page-head]").inner_text()
    assert "0.629" not in head and re.search(r"y\s+\d+m", head), head
    main = pg.locator("main").inner_text()
    assert "nothing has measured y yet" not in main and re.search(r"y is \d+m", main)
    assert "$0.03" in main and "0.0301" not in main                # money as money
    words = " ".join(pg.locator(".tc-lab .tc-words").all_text_contents())
    assert re.search(r"0 to \d+m", words) and "hours" not in words, words
    assert settled(pg) == []
    pg.close()


def test_a_loop_whose_valve_lowers_its_stock_has_one_minus_on_each_side_of_its_controller(browser, site):
    """Round 3 (engineer 17): v2's events-explained loop had − at both sums and an unsigned controller, which reads as
    positive feedback. The feedback subtracts at r's sum, the valve's outflow at the stock's: its controller is −K. Since
    block-symbols (accepted 2026-12-04, section 4), the − goes before a linear gain only: this loop's controller is an
    AI, f(·), unsigned, and the stock's sum carries the valve's − (the summing junction carries the direction)."""
    pg = opened(browser, site + "/goals/events-explained?design=v2")
    loop = pg.locator("svg.lr").first
    loop.wait_for(timeout=WAIT)
    settled(pg)
    ctl = loop.locator(".lr-block").first
    assert ctl.get_attribute("data-mark") == "f"
    assert not ctl.locator("text.bd-math").first.text_content().startswith("−")
    assert "−" in loop.locator("text.lr-sign").all_text_contents()
    assert settled(pg) == []
    pg.close()


def test_since_start_says_the_span_its_charts_draw(browser, site):
    """Round 3 (sre 24, engineer 2): "Since start (16m)" drew 07:00 to 13:00, the backfill's own times. The window says
    the span its events' times cover, and how long it was recorded in."""
    pg = opened(browser, site + "/overview")
    when = pg.locator("#when").inner_text()
    assert re.search(r"Since start \(\d+(\.\d)?h, recorded in \d+m\)", when), when
    pg.close()
