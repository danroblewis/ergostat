"""Which parts are active, while a diagram shows its numbers (the owner, 2026-12-02: "some parts of the diagrams are
inactive ... they make a lot of stuff on the screen to look at and ignore"; docs/DESIGN.md §8.1, de-emphasise to
emphasise): the server marks each node and edge of the Dynamics and Blocks answers ``active`` from the snapshot's
window (activity.py) (the page draws a part where nothing moved in grey).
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

ROOT = Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("active-parts") / "first-loop"
    shutil.copytree(ROOT / "fixtures" / "first-loop", d, ignore=shutil.ignore_patterns("run", "__pycache__", "inbox"))
    f = d / "ergostat.yaml"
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
