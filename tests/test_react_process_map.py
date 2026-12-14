"""The Process map's options (the Design Bible's C11; the sheet K-Process; v3's proposals 1 and 4) on one dashboard:
modelling's ergostat.unexplained compact with its items as links and the states no group reached left out, a
materialization's map on the column grid with its finished state double-ruled and a click on a state setting $state (B2),
and the value stream (steps' data boxes, queues, a supplier, the owner's step, a return, the lead-time ladder), each
drawn from its model query's answer with no page error."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.spec import read
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened, settled, unfold_more  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ROOT = Path(__file__).resolve().parent
UX = "ergostat.unexplained"

BOARD = """
dashboards:
  flow:
    title: How work moves
    variables:
      state: {values: none, default: none}
    panels:
      - panel: diagram
        title: Events no materialization takes, by group
        query: {model: "modelling | materialization ergostat.unexplained | as process"}
        compact: true
        draw: {node: {wip: true, median: false, tokens: true}, tokens_most: 5, counts: true, times: median,
               hide_unreached: true}
      - panel: diagram
        title: How tasks move
        query: {model: "chirp | materialization task | as process"}
        draw: {node: {wip: true, median: true}, counts: true, grid: 152}
        on: {click: {set: state, from: state}}
      - panel: diagram
        title: How tasks move, only the common moves
        query: {model: "chirp | materialization task | as process"}
        draw: {counts: true, exceptions: {share: 0.5, most: 3}}
      - panel: diagram
        title: Engine faults
        query: {model: "all | keep materialization.ergostat.fault | as process"}
        draw: {counts: true}
      - panel: diagram
        title: Modelling's value stream
        size: full
        fit: true
        query: {model: "all | keep materialization.ergostat.unexplained | as process"}
        draw:
          value_stream:
            steps:
              - {name: Draft, states: [judging], queue: [unexplained], who: modeller}
              - {name: Review, states: [reviewing, sent-back], who: improver}
              - {name: Write, states: [explained], who: fixer}
            suppliers: [{name: fixer, into: Review, says: 1 chain drafted}]
            owner: {states: [waiting], after: Review, before: Write}
            ladder: {label: "from {source}"}
            sources: true
            written: true
"""


@pytest.fixture(scope="module")
def board(tmp_path_factory):
    d = tmp_path_factory.mktemp("pm") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    f = d / "ergostat.yaml"
    f.write_text(f.read_text() + BOARD)
    p = Project(mdl.load(d))
    assert [x for x in read(p.model.path)[1] if x.level == "error"] == []
    now = time.time()
    for n, states in ((1, ("arrived", "started")), (2, ("arrived",)), (3, ("arrived", "started", "stopped"))):
        for j, s in enumerate(states):
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n}, at=now - 600 + 60 * n + 10 * j)
    p.events.add("task.arrived", item="task/4", at=now - 300)          # a bypass: pending straight to stopped
    p.events.add("task.stopped", item="task/4", at=now - 200)
    for step, ago in (("started", 3 * 86400), ("cleared", 3 * 86400 - 60)):     # (a fault's move, days before the window)
        p.events.add(f"ergostat.fault.{step}", item="ergostat.fault/emit", source="ergostat",
                     data={"part": "emit", "why": "x", "since": now - 3 * 86400}, at=now - ago)
    groups = ((1, ("unexplained", "judging", "reviewing", "explained")), (2, ("unexplained",)),
              (3, ("unexplained", "judging", "reviewing", "sent-back", "judging")))
    for n, states in groups:
        for j, s in enumerate(states):
            p.events.add(f"{UX}.{s}", item=f"{UX}/feed-{n}", data={"source": f"feed-{n}"}, at=now - 900 + 60 * n + 40 * j)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_the_process_map_s_options_draw_and_a_state_sets_the_variable(browser, board):
    pg = opened(browser, board + "/flow")
    compact = pg.locator(".pm-grid[aria-label*='ergostat.unexplained']").first
    compact.locator(".pm-grid-state[data-state=unexplained]").wait_for(timeout=WAIT)
    assert compact.locator(".pm-grid-state[data-state=held]").count() == 0          # hide_unreached
    assert "held" in compact.locator(".pm-grid-said").text_content()                  # named under the map
    compact.locator(f"a[data-token='{UX}/feed-2']").wait_for(timeout=WAIT)          # an item, a link to its page
    assert compact.locator(".pm-grid-state.finished[data-state=explained] rect").count() == 2   # double-ruled
    assert compact.locator(".pm-grid-return").count() >= 1                           # sent-back → judging, below the row
    tasks = pg.locator("article.panel[aria-label='How tasks move'] .pm-grid[aria-label*='task']").first   # (by its panel:
    #                                                                       where each sits is the solver's)
    running = tasks.locator(".pm-grid-state[data-state=running]")
    running.wait_for(timeout=WAIT)
    assert "now 1" in running.text_content()
    assert tasks.locator(".pm-grid-next .pm-grid-count").first.text_content().strip().isdigit()   # a count over the line
    running.click()
    pg.wait_for_url("**var-state=running**", timeout=WAIT)
    tasks.locator(".pm-grid-state.chosen[data-state=running]").wait_for(timeout=WAIT)
    vs = pg.locator(".pm-vs").first
    vs.locator(".pm-vs-step[data-step=Draft]").wait_for(timeout=WAIT)
    assert vs.locator(".pm-vs-queue[data-queue=Draft]").count() == 1                 # its queue, a triangle
    assert "1" in vs.locator(".pm-vs-queue[data-queue=Draft] .pm-grid-count").text_content()
    assert vs.locator(".pm-vs-step.bottleneck").count() == 1
    assert "program" in vs.locator(".pm-vs-step[data-step=Write]").text_content()      # who fills it, with its rung
    assert vs.locator(".pm-vs-supplier[data-supplier=fixer]").count() == 1
    assert "to decide" in vs.locator(".pm-vs-owner").text_content()
    assert vs.locator(".pm-vs-rung").count() >= 1                                    # the lead-time ladder
    assert "lead" in vs.locator(".pm-vs-ladder").text_content()
    assert vs.locator("[data-vs-end=sources]").count() == 1 and vs.locator("[data-vs-end=written]").count() == 1
    assert "task" in vs.locator("[data-vs-end=written]").text_content()           # the materialization it wrote
    assert "from feed-" in vs.locator("[data-ladder-label]").first.text_content()   # a rung's words, its fields
    assert vs.locator(".pm-vs-rung[data-open] [data-ahead]").count() >= 1          # an open item's steps ahead
    common = pg.locator("article.panel[aria-label='How tasks move, only the common moves'] .pm-grid[aria-label*='task']").first
    assert "pending → stopped" in tasks.locator(".pm-grid-bypass").text_content()  # a common exception, in words
    assert common.locator(".pm-grid-bypass").count() == 0
    assert "and 1 rarer move, 1 item" in common.locator("[data-rarer]").text_content()
    unfold_more(pg)                                                           # (on the page, or folded by the solver)
    faults = pg.locator(".pm-grid[aria-label*='ergostat.fault']").first      # (no move in the window: its known one,
    faults.locator(".pm-grid-state[data-state=cleared]").wait_for(timeout=WAIT)   # faint, never boxes unconnected)
    known = faults.locator(".pm-grid-known[data-move='open>cleared']")
    assert known.count() == 1 and known.get_attribute("data-known") == "record"
    assert "1 move in all its record" in known.locator("title").text_content()
    assert settled(pg) == []
    pg.close()
