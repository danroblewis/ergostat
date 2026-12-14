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

ROOT = Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("blocks-values") / "first-loop"
    shutil.copytree(ROOT / "fixtures" / "first-loop", d, ignore=shutil.ignore_patterns("run", "__pycache__", "inbox"))
    f = d / "ergostat.yaml"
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
