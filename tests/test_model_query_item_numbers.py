"""One item's numbers and its events over its life as the model query's (round 6 of deleting old panel kinds: the
item-field-chart and item-events-histogram kinds they replaced are deleted): ``item I | items | numbers`` each change
of each numeric field that changed at least twice, from the item index's ``item_numbers`` (never the record), with its
unit; ``item I | items | buckets`` its own events per round bucket over its whole life by kind, from its fold. Each
``as series`` over its own times, not the window's grid."""

from __future__ import annotations

import pytest

from tests.test_model_query_refused_prompt_log import NOW, ask, rows


@pytest.fixture
def busy(tmp_path):
    import shutil

    from ergostat import model as mdl
    from ergostat.store import Project
    from tests.test_model_query_refused_prompt_log import ROOT
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    p.events.add("task.arrived", item="task/9", data={"cost": 1, "tries": 1}, at=NOW - 7200)
    p.events.add("task.started", item="task/9", data={"cost": 3}, at=NOW - 5000)
    p.events.add("task.stopped", item="task/9", data={"cost": 4}, at=NOW - 100)
    p.events.add("task.arrived", item="task/8", data={"cost": 1}, at=NOW - 40)
    return p


def test_an_items_numbers_are_its_fields_that_changed_twice_each_a_series_of_its_own(busy):
    got = ask(busy, "all | item $item | items | numbers | as table", {"item": "task/9"})
    assert not got.get("error"), got
    rs = rows(got)
    assert [c["name"] for c in got["columns"]] == ["time", "field", "value", "unit"]
    assert [(r["field"], r["value"]) for r in rs] == [("cost", 1), ("cost", 3), ("cost", 4)]   # (tries: once only)
    assert rs[0]["unit"] == "count" and rs[0]["time"] == pytest.approx(NOW - 7200)
    s = ask(busy, "all | item $item | items | numbers | as series", {"item": "task/9"})
    assert [x["name"] for x in s["series"]] == ["cost"]
    cost = s["series"][0]
    assert cost["values"] == [1, 3, 4] and cost["kind"] == "level" and cost["unit"] == "count"
    assert cost["times"][0] == pytest.approx(NOW - 7200)      # (its own changes, before the window began)
    # read from the item index's view, never the record
    assert any("item_numbers" in c["text"] for c in got["compiled"] if c["source"] == "sql")
    none = ask(busy, "all | item $item | items | numbers | as series", {"item": "task/8"})
    assert none["series"] == [] and none["empty"] == "no numeric field has changed twice"


def test_a_field_named_is_read_from_its_first_reading(busy):
    """``numbers | where field = F`` (model-algebra.md 21.6): that field's every reading, once or more, so a count read
    once is drawn as a point, not "not measurable yet"."""
    got = ask(busy, "all | item $item | items | numbers | where field = tries | as table", {"item": "task/9"})
    assert [(r["field"], r["value"]) for r in rows(got)] == [("tries", 1)]
    s = ask(busy, "all | item $item | items | numbers | where field = cost | as series", {"item": "task/9"})
    assert s["series"][0]["values"] == [1, 3, 4]


def test_an_items_events_in_buckets_over_its_whole_life_by_kind(busy):
    got = ask(busy, "all | item $item | items | buckets | as table", {"item": "task/9"})
    assert not got.get("error"), got
    rs = rows(got)
    assert {r["kind"] for r in rs} == {"task-arrived", "task-started", "task-stopped"}
    assert sum(r["events"] for r in rs) == 3 and {r["total"] for r in rs} == {3}
    size = rs[0]["size"]
    assert size == 300 and min(r["time"] for r in rs) <= NOW - 7200      # (its life, from before the window)
    s = ask(busy, "all | item $item | items | buckets | as series", {"item": "task/9"})
    assert s["step"] == size and len(s["series"]) == 3
    assert all(x["kind"] == "count" and len(x["values"]) == len(s["times"]) for x in s["series"])
    assert sum(sum(x["values"]) for x in s["series"]) == 3


def test_numbers_and_buckets_follow_one_items_row(busy):
    from ergostat.modelquery.parse import QueryError
    for step in ("numbers", "buckets"):
        with pytest.raises(QueryError, match=f"{step} follows one item"):
            ask(busy, f"all | materialization task | items | {step} | as table")
        with pytest.raises(QueryError, match=f"{step} follows one item's row"):
            ask(busy, f"all | materialization task | {step} | as table")
