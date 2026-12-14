"""A goal's crossings as the model query's (``goal G | crossings``; the goal-crossings kind it replaced: deleted): each
crossing in the window newest first, missed or met, its value then, how far it was off when it missed (from the
crossing's own data, in its unit's words) and a link to the Events page from it to the next. Read from the record's
index by the goal's key and type, as its page read them."""

from __future__ import annotations

import pytest

from tests.test_model_query_goal_loop import NOW, ask, loop, rows  # noqa: F401 (the fixture)


def test_each_crossing_newest_first_with_how_far_it_was_off(loop):  # noqa: F811
    loop.events.add("loop.off", item="inbox-short", data={"value": 31, "setpoint": "<= 20", "error": -11}, at=NOW - 600)
    loop.events.add("loop.holding", item="inbox-short", data={"value": 18}, at=NOW - 300)
    got = ask(loop, "all | goal inbox-short | crossings | as table")
    assert [c["name"] for c in got["columns"]] == ["time", "crossing", "value", "how far", "link"]
    met, missed = rows(got)
    assert (met["crossing"], met["value"], met["how far"]) == ("met", 18, None)
    assert (missed["crossing"], missed["value"]) == ("missed", 31) and "11" in missed["how far"]
    assert missed["time"] == pytest.approx(NOW - 600)
    assert missed["link"] == f"/query?source=events&about=inbox-short&from={NOW - 600}&to={NOW - 300}"   # to the next crossing
    assert met["link"].startswith(f"/query?source=events&about=inbox-short&from={NOW - 300}&to=")


def test_a_goal_that_did_not_cross_has_none_and_rows_are_not_a_goal(loop):  # noqa: F811
    assert rows(ask(loop, "all | goal inbox-short | crossings | as table")) == []
    with pytest.raises(Exception):
        ask(loop, "all | materialization ergostat.goal | items | crossings | as table")
