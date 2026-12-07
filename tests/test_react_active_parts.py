"""Which parts are active, while a diagram shows its numbers (the owner, 2026-12-02: "some parts of the diagrams are
inactive ... they make a lot of stuff on the screen to look at and ignore"; docs/DESIGN.md §8.1, de-emphasise to
emphasise): the server marks each node and edge of the Dynamics and Blocks answers ``active`` from the snapshot's
window (activity.py), and the page draws a part where nothing moved in the muted grey, in place, by tone and never
hue; pointed at, it is ink again. Blocks greys only with Values on; off, its drawing is the textbook one, as before.
The first loop: its inbox read rising over its goal (so the stock, its sensor and the goal moved), its worker and
the drop never run (so they, and the flows they move, did not)."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.modelquery.answer import answer
from ergostat.spec import read
from ergostat.store import Project
from ergostat.web.server import Live
from tests.test_react_pages import WAIT, browser, opened, settled, titled  # noqa: F401  (browser: the module's fixture)

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ROOT = Path(__file__).resolve().parent
BOARD = """
dashboards:
  active:
    title: What moved
    panels:
      - panel: diagram
        title: Blocks with values
        query: {model: "all | as control"}
        size: full
      - panel: diagram
        title: Blocks without
        query: {model: "all | as control"}
        draw: {values: none}
        size: full
      - panel: diagram
        title: Dynamics
        query: {model: "all | as dynamics"}
        size: full
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("active-parts") / "first-loop"
    shutil.copytree(ROOT / "fixtures" / "first-loop", d, ignore=shutil.ignore_patterns("run", "__pycache__", "inbox"))
    f = d / "ergostat.yaml"
    f.write_text(f.read_text() + BOARD)
    assert [x for x in read(f)[1] if x.level == "error"] == []
    p = Project(mdl.load(d))
    now = time.time()
    for i in range(6):                                      # the inbox read at 20, 22 ... 30 files: over its goal (≤ 20)
        p.measurements.add("sensor/inbox.main", 20.0 + 2 * i, now - 300 + 50 * i)
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def test_the_answers_mark_each_part_active_or_not(site):
    p, _ = site
    now = time.time()
    live = Live(p)
    blocks = answer(live, p, "all | as control", {}, now - 3600, now, 60, time.monotonic() + 20)
    on = {n["id"]: n["active"] for n in blocks["nodes"]}
    assert on["sum:inbox-short"] and on["ref:inbox-short"]          # its goal is off: e = −10
    assert on["proc:stock.inbox"] and on["sen:stock.inbox"] and on["out:stock.inbox"]   # the level rose; read
    assert on["blk:worker"] is False and on["blk:keep-inbox-short"] is False             # never ran
    assert on["dist:flow.arrivals"] is False                                              # moved nothing
    wire = {e["key"]: e["active"] for e in blocks["edges"]}
    assert wire["goal.inbox-short.e"] and wire["meas.stock.inbox.main"]
    assert wire["cmd.keep-inbox-short.worker"] is False and wire["flow.processed"] is False
    dyn = answer(live, p, "all | as dynamics", {}, now - 3600, now, 60, time.monotonic() + 20)
    on = {n["id"]: n["active"] for n in dyn["nodes"]}
    assert on["stock:inbox"] and on["gap:inbox-short"] and on["desired:inbox-short"]
    assert on["flow:processed"] is False and on["flow:arrivals"] is False and on["cloud:arrivals:in"] is False
    pipe = {e["id"]: e["active"] for e in dyn["edges"]}
    assert pipe["pipe:flow:processed->cloud:processed:out"] is False
    assert pipe["connector:stock:inbox->gap:inbox-short"]


def panel(pg, title: str):
    return titled(pg, title)                         # (the drawing, or its parts: one panel a part)


GREY = """() => { const s = document.querySelector('svg.canvas'); const t = document.createElementNS('http://www.w3.org/2000/svg', 'text');
  t.style.fill = 'var(--ancillary)'; s.appendChild(t); const c = getComputedStyle(t).fill; t.remove(); return c; }"""
FILL = "(el) => getComputedStyle(el).fill"


def test_blocks_grey_what_did_not_move_with_values_on_and_nothing_without(browser, site):
    _, url = site
    pg = opened(browser, url + "/active")
    on = panel(pg, "Blocks with values")
    on.locator(".bd-val").first.wait_for(timeout=WAIT)
    grey = pg.evaluate(GREY)
    worker, ref = on.locator("g.node[data-id='blk:keep-inbox-short']"), on.locator("g.node[data-id='ref:inbox-short']")
    assert "idle" in worker.get_attribute("class") and "idle" not in ref.get_attribute("class")
    assert worker.locator("text").first.evaluate(FILL) == grey                     # in the muted grey, in place
    assert ref.locator("text").first.evaluate(FILL) != grey                        # what moved: ink
    assert on.locator("g.edge.idle").count() >= 1 and on.locator("g.edge:not(.idle)").count() >= 1
    worker.hover(force=True)                                                       # pointed at: ink again
    pg.wait_for_function("([el, g]) => getComputedStyle(el).fill !== g",
                         arg=[worker.locator("text").first.element_handle(), grey], timeout=WAIT)
    off = panel(pg, "Blocks without")
    off.locator(".bd-signal").first.wait_for(timeout=WAIT)
    assert off.locator(".idle").count() == 0                                       # no values: the textbook drawing
    for b in on.locator("button.diagram-values").all():                            # Values off: nothing greyed
        b.click()
    on.locator(".bd-val").first.wait_for(state="detached", timeout=WAIT)
    assert on.locator(".idle").count() == 0
    assert settled(pg) == []
    pg.close()


def test_dynamics_greys_what_did_not_move_and_pointing_draws_it_in_ink(browser, site):
    _, url = site
    pg = opened(browser, url + "/active")
    dyn = panel(pg, "Dynamics")
    stock = dyn.locator("g.node[data-id='stock:inbox']")
    stock.wait_for(timeout=WAIT)
    grey = pg.evaluate(GREY)
    valve = dyn.locator("g.node[data-id='flow:processed']")
    assert "idle" in valve.get_attribute("class") and "idle" not in stock.get_attribute("class")
    assert valve.locator("text").first.evaluate(FILL) == grey
    assert stock.locator("text.sd-stock-name").evaluate(FILL) != grey
    assert valve.locator(".sd-valve").evaluate(FILL) == grey                       # its bowtie too
    out = dyn.locator("g.edge[data-id='pipe:flow:processed->cloud:processed:out']")
    assert "idle" in out.get_attribute("class")
    valve.hover(force=True)
    pg.wait_for_function("([el, g]) => getComputedStyle(el).fill !== g",
                         arg=[valve.locator(".sd-valve").element_handle(), grey], timeout=WAIT)
    assert settled(pg) == []
    pg.close()
