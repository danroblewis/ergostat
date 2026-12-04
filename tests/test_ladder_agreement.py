"""A role's agreement over time (docs/bible/proposals/ladder-moves.md §8): ``show agreement share | as series``, at the
end of each step the share agreed of the last N compared, read from the role's own ``ladder.compared`` (the newest N
before the window and those in it, never a scan), begun afresh at a move; drawn on the agent page beside its move."""

from __future__ import annotations

import json
import time
from pathlib import Path

from ergostat.spec.dashboards import kind_of
from ergostat.ladder import core
from ergostat.ladder import readings as rd
from ergostat.modelquery.answer import answer
from ergostat.web.server import Live

from .test_ladder_engine import project

HOUR = 3600.0
DESIGNS = Path(__file__).resolve().parents[1] / "ergostat" / "web" / "ui" / "src" / "lib" / "designs"


def series(p, since, until, points=4):
    got = answer(Live(p), p, "all | where kind = block and name = sorter | show agreement share | as series", {},
                 since, until, points, time.monotonic() + 10, False)
    (s,) = got["series"]
    return s["values"]


def test_agreement_is_a_series_over_the_last_n_compared_begun_afresh_at_a_move(tmp_path, monkeypatch):
    monkeypatch.setattr(rd, "N", 4)
    p = project(tmp_path, 2, 2, "shadow")
    t0 = (time.time() // HOUR) * HOUR - 10 * HOUR
    for i, ok in enumerate([False, False]):                  # before the window: the newest N carried into it
        core.compared(p, "sorter", f"a/{i}", ok, {"decision": {}}, at=t0 - 2 * HOUR + i)
    for i, ok in enumerate([True, True]):                    # the first hour: 2 of 4
        core.compared(p, "sorter", f"b/{i}", ok, {"decision": {}}, at=t0 + 60 + i)
    for i, ok in enumerate([True, True]):                    # the second: 4 of the last 4
        core.compared(p, "sorter", f"c/{i}", ok, {"decision": {}}, at=t0 + HOUR + 60 + i)
    core.moved(p, "sorter", {"phase": "shadow"}, {"phase": "approval"}, "moved", "owner", at=t0 + 2 * HOUR + 60)
    core.compared(p, "sorter", "d/0", False, {"decision": {}}, at=t0 + 3 * HOUR + 60)   # afresh: 0 of 1
    assert series(p, t0, t0 + 4 * HOUR) == [0.5, 1.0, None, 0.0]


def test_a_block_never_compared_has_no_agreement_and_its_chart_is_quiet(tmp_path):
    p = project(tmp_path, 2, 2, "shadow")
    now = time.time()
    assert series(p, now - 4 * HOUR, now) == [None] * len(series(p, now - 4 * HOUR, now))


def test_every_design_with_the_agent_page_draws_agreement_over_time():
    for f in sorted(DESIGNS.glob("*.json")):
        agent = (json.loads(f.read_text()).get("pages") or {}).get("agent")   # (slice-view.json is no design set)
        if agent is None:
            continue
        (x,) = [x for x in agent["panels"] if x["id"] == "agreement"]
        assert kind_of(x) == "time-chart" and x["quiet"], f.name
        assert x["query"]["model"].endswith("show agreement share | as series"), f.name
