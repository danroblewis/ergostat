"""The Blocks diagram's values (the Design Bible C10's `values`; the owner, 2026-12-02: on by default, like the stocks
diagram, with a Values toggle): each named wire's value now, small and grey under its symbol, from the model query's
own answer (blockdiagram.py `_Diagram.reading`); the Values button in the zoom box turns them off for that diagram
(aria-pressed says which), and `values: none` starts it off: the textbook drawing alone. A goal, a stock, its sensor
and a controller (the first loop)."""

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
  blocks:
    title: Blocks, with and without values
    panels:
      - panel: diagram
        title: With values
        query: {model: "all | as control"}
        size: full
      - panel: diagram
        title: Without
        query: {model: "all | as control"}
        draw: {values: none}
        size: full
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("blocks-values") / "first-loop"
    shutil.copytree(ROOT / "fixtures" / "first-loop", d, ignore=shutil.ignore_patterns("run", "__pycache__", "inbox"))
    f = d / "ergostat.yaml"
    f.write_text(f.read_text() + BOARD)
    assert [x for x in read(f)[1] if x.level == "error"] == []
    p = Project(mdl.load(d))
    now = time.time()
    for i in range(6):                                      # the inbox read at 20, 22 ... 30 files: over its goal (≤ 20)
        p.measurements.add("sensor/inbox.main", 20.0 + 2 * i, now - 300 + 50 * i)
    p.measurements.add("block/keep-inbox-short", 0.0, now - 400)  # the goal's relay, as the engine sets it: off, then
    p.measurements.add("block/keep-inbox-short", 1.0, now - 150)  # on once the inbox passed 20 (its gate open)
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def test_the_answer_carries_each_signal_s_value_now(site):
    p, _ = site
    now = time.time()
    got = answer(Live(p), p, "all | as control", {}, now - 3600, now, 60, time.monotonic() + 20)
    said = {e["key"]: e["signal"].get("now") for e in got["edges"]}
    assert said["goal.inbox-short.r"] == {"value": "≤ 20"}
    assert said["goal.inbox-short.e"]["value"] == -10.0                  # e = r − y: 20 − 30
    assert said["meas.stock.inbox.main"]["value"] == 30.0 and said["meas.stock.inbox.main"]["at"] > now - 100
    assert said["stock.inbox"]["unit"] == "files"
    assert said["cmd.keep-inbox-short.worker"] == {"value": 1.0}         # u: the relay's output, on (never its runs)
    assert said["flow.processed"]["per"] == "hour"                       # u: the rate it moves
    assert said["psum:stock.inbox"] is None                              # (a sum's own wire: no value of its own)


def panel(pg, title: str):
    """The drawing's part that holds the goal's loop (a drawing of parts not connected is drawn a panel a part)."""
    return titled(pg, title).filter(has=pg.locator("g.node[data-id='ref:inbox-short']"))


def test_values_are_drawn_by_default_and_the_toggle_turns_them_off(browser, site):
    _, url = site
    pg = opened(browser, url + "/blocks")
    on = panel(pg, "With values")
    on.locator(".bd-val").first.wait_for(timeout=WAIT)
    button = on.locator("button.diagram-values")
    assert button.text_content() == "Values" and button.get_attribute("aria-pressed") == "true"
    vals = {v.get_attribute("data-sig-value"): v.text_content() for v in on.locator(".bd-val").all()}
    assert vals["e_inbox-short"].endswith("−10")                         # (its tooltip's title, then its text)
    assert vals["y_m,inbox"].endswith("30 files") and vals["y_inbox"].endswith("30 files")
    assert vals["u_inbox-short"].endswith(": 11")                     # the relay on: u = 1 (its title, then its text)
    assert "read" in on.locator(".bd-val[data-sig-value='y_m,inbox'] title").text_content()   # its age, on hover
    assert "NaN" not in on.text_content()
    button.click()
    on.locator("button.diagram-values[aria-pressed='false']").wait_for(timeout=WAIT)
    on.locator(".bd-val").first.wait_for(state="detached", timeout=WAIT)
    assert on.locator(".bd-val").count() == 0 and on.locator(".bd-signal").count() >= 3      # the symbols alone
    off = panel(pg, "Without")
    off.locator(".bd-signal").first.wait_for(timeout=WAIT)
    assert off.locator("button.diagram-values").get_attribute("aria-pressed") == "false"
    assert off.locator(".bd-val").count() == 0                           # values: none starts it off
    assert settled(pg) == []
    pg.close()


def test_the_viewer_s_choice_is_kept_and_none_can_be_turned_on(browser, site):
    _, url = site
    pg = opened(browser, url + "/blocks")
    off = panel(pg, "Without")
    off.locator(".bd-signal").first.wait_for(timeout=WAIT)
    off.locator("button.diagram-values").click()
    off.locator(".bd-val").first.wait_for(timeout=WAIT)                  # the viewer's click over the panel's none
    pg.reload(wait_until="load")
    panel(pg, "With values").locator(".bd-val").first.wait_for(timeout=WAIT)   # (both draw one scope: kept for it)
    assert panel(pg, "Without").locator("button.diagram-values").get_attribute("aria-pressed") == "true"
    assert settled(pg) == []
    pg.close()
