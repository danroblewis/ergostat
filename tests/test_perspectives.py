"""The perspectives on a running system (the owner, 2026-12-05; docs/stories/16 to 19), each a step of the model
query (ergostat/modelquery/perspectives.py) and a default dashboard: ``happened`` with ``since 15m`` (since I last
looked), ``progress``, ``forecast`` and ``focus on (Q)``. Asked of Story 1's record (tests/fixtures/story1, its goal
tasks-running-held stuck, held=True)."""

from __future__ import annotations

import importlib.util
import json
import time
from pathlib import Path

import pytest

from ergostat.modelquery import QueryError
from ergostat.modelquery.answer import answer
from ergostat.modelquery.parse import parse
from ergostat.modelquery.perspectives import line
from ergostat.web.server import Live

ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("story1_build", ROOT / "tests" / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)


@pytest.fixture(scope="module")
def s1(tmp_path_factory):
    now = time.time()
    p = story1.build(tmp_path_factory.mktemp("perspectives") / "chirp", now, held=True)
    return p, Live(p), now


def ask(s, text: str, since: float = 900) -> dict:
    p, live, now = s
    return answer(live, p, text, {"system": "chirp"}, now - since, time.time(), 60, time.monotonic() + 30, False)


def rows(got: dict) -> list[dict]:
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=True)) for r in got["rows"]]


# ---- since: a duration back from now
def test_since_takes_a_duration_and_a_moment_alike():
    assert parse("all | since 15m | happened").steps[0].args["moment"].text == "15m"
    assert parse("all | since 2026-12-05T09:00 | happened").steps[0].name == "since"


def test_since_15m_narrows_the_window_to_the_last_fifteen_minutes(s1):
    wide = rows(ask(s1, "chirp | happened | where kind = arrived | as table", since=6 * 3600))
    narrow = rows(ask(s1, "chirp | since 15m | happened | where kind = arrived | as table", since=6 * 3600))
    assert wide and narrow and narrow[0]["count"] < wide[0]["count"]


# ---- happened
def test_happened_says_what_happened_grouped_by_part_in_time(s1):
    got = rows(ask(s1, "chirp | since 15m | happened | as table"))
    kinds = {r["kind"] for r in got}
    assert {"arrived", "finished", "decision", "fault"} <= kinds, kinds
    assert all(r["time"] for r in got)
    parts = [r["part"] for r in got]                     # each part's rows together
    assert len([p for i, p in enumerate(parts) if i == 0 or parts[i - 1] != p]) == len(set(parts))
    for p in set(parts):
        ts = [r["time"] for r in got if r["part"] == p]
        assert ts == sorted(ts)                          # each group in time
    fault = next(r for r in got if r["kind"] == "fault")
    assert fault["part"] == "block.stopper" and fault["what"] == "3 runs failed" and fault["bad"]
    assert next(r for r in got if r["kind"] == "finished")["what"].endswith("finished as stopped")
    task = next(r for r in got if r["part"] == "materialization.task")
    assert task["page"] and task["about"] == "materialization task"


def test_happened_counts_by_time_as_a_series(s1):
    got = ask(s1, "chirp | since 15m | happened | sum count by time, kind | as series")
    assert got["shape"] == "series" and {s["name"] for s in got["series"]} >= {"arrived", "finished"}


def test_happened_follows_parts_not_rows(s1):
    with pytest.raises(QueryError):
        ask(s1, "chirp | goals | runs | happened")


# ---- progress
def test_progress_says_how_far_and_how_fast_each_goal_is(s1):
    got = {r["goal"]: r for r in rows(ask(s1, "chirp | progress | as table"))}
    held = got["tasks-running-held"]
    assert held["state"] == "stuck" and held["setpoint"] == "<= 10" and held["now"] == 19
    assert held["gap"] == 9 and held["gap then"] is not None and held["speed"] is not None
    assert held["finished"] and held["finished an hour"] > 0
    assert held["says"].startswith(held["toward"])
    assert got["tasks-provisioning-held"]["toward"].startswith("met all")


def test_progress_of_one_goal_is_its_row_alone(s1):
    got = rows(ask(s1, "all | goal tasks-running-held | progress | as table"))
    assert [r["goal"] for r in got] == ["tasks-running-held"]


# ---- forecast
def test_a_straight_line_is_least_squares_with_its_standard_error():
    b, se, last = line([(0.0, 1.0), (1.0, 3.0), (2.0, 5.0), (3.0, 7.0)])
    assert b == pytest.approx(2.0) and se == pytest.approx(0.0) and last == pytest.approx(7.0)
    assert line([(0.0, 1.0), (1.0, 2.0)]) is None


def test_forecast_carries_each_stock_ahead_and_says_how(s1):
    got = {r["id"]: r for r in rows(ask(s1, "chirp | forecast | as table"))}
    run = got["stock.tasks-running"]
    assert run["rate"] is not None and run["band"] is not None and run["goal"] == "tasks-running-held"
    assert run["ahead lo"] <= run["ahead"] <= run["ahead hi"]
    assert "straight line" in run["method"] and "standard errors" in run["method"]
    assert "tasks-running-held" in run["says"]
    assert "auxiliary.oldest-task-running" in got                    # what a goal holds, an auxiliary too


# ---- focus on
def test_focus_on_keeps_the_set_its_loops_what_feeds_it_and_says_why(s1):
    got = rows(ask(s1, "chirp | focus on (chirp | goals stuck) | show via | as table"))
    via = {r["id"]: r["via"] for r in got}
    assert via["goal.tasks-running-held"] == "named"
    assert via["stock.tasks-running"] == "on its loops" and via["block.stopper"] == "on its loops"
    assert via["stock.tasks-activating"] == "feeds or drains it"
    assert got[0]["id"] == "goal.tasks-running-held"                 # ranked: the named first
    order = ["named", "on its loops", "feeds or drains it", "a goal on it"]
    assert [order.index(r["via"]) for r in got] == sorted(order.index(r["via"]) for r in got)


def test_focus_on_never_widens_what_it_is_given(s1):
    whole = {r["id"] for r in rows(ask(s1, "all | focus on (all | goals stuck) | as table"))}
    some = {r["id"] for r in rows(ask(s1, "all | stocks | focus on (all | goals stuck) | as table"))}
    assert some and some < whole and all(x.startswith("stock.") for x in some)
    assert {r["id"] for r in rows(ask(s1, "chirp | focus on stock.tasks-running | as table"))} >= {
        "stock.tasks-running", "goal.tasks-running-held"}


def test_focus_on_then_the_other_perspectives_read_only_the_focus(s1):
    got = rows(ask(s1, "chirp | focus on (chirp | goals stuck) | forecast | as table"))
    assert "stock.tasks-stopped" not in {r["id"] for r in got} and "stock.tasks-running" in {r["id"] for r in got}
    assert json.dumps(ask(s1, "chirp | focus on (chirp | goals stuck) | as control"))
