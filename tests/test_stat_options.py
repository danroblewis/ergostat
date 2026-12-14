"""C2 Stat's options that replaced the `glance` kind (docs/roadmap/panels-consolidation.md, round 4): `group`,
`hide_zero`, `count` (a tile a query, its number its rows), `cap`, `segments` and `to`, each checked at load; and the
materialization's readings they draw, `by state` (its objects in each state now, in its states' order) and `arrived`
(its objects that arrived in the window)."""

from __future__ import annotations

import pytest

from tests.test_dashboards import MODEL, errors
from tests.test_model_query_snapshot import ask, chirp, table  # noqa: F401

HEAD = MODEL.split("dashboards:")[0] + "dashboards:\n  ops:\n    panels:\n"
Q = '{model: "all | where kind = materialization | show name, open | as table"}'


@pytest.mark.parametrize("draw, bad", [
    ("{group: name, hide_zero: true, cap: 10, segments: open, to: materialization, href: name}", None),
    ("{count: true, hide_zero: true}", None),
    ("{count: [a, b]}", None),
    ("{cap: open}", None),
    ("{hide_zero: yes please}", "draw.hide_zero: true or false"),
    ("{count: 3}", "draw.count: true (every query), or a list"),
    ("{cap: true}", "draw.cap: a column, or a number"),
    ("{to: somewhere}", "draw.to: one of item, materialization"),
])
def test_a_stats_options_are_checked(tmp_path, draw, bad):
    got = errors(tmp_path, HEAD + f"      - {{panel: stat, query: {Q}, draw: {draw}}}\n")
    if bad is None:
        assert got == [], got
    else:
        assert [p.code for p in got] == ["bad-dashboard"] and bad in str(got[0]), got


def test_a_counted_querys_name_href_and_group_are_its_own_keys(tmp_path):
    entry = '{id: a, name: alarms raised, href: goals, group: Health, model: "all | where kind = block | as table"}'
    assert errors(tmp_path, HEAD + f"      - {{panel: stat, query: [{entry}], draw: {{count: true}}}}\n") == []


def test_a_materializations_objects_by_state_in_its_states_order_and_those_arrived(chirp):  # noqa: F811
    import time
    now = time.time()
    chirp.events.add("task.stopped", item="task/1", data={}, at=now - 60)
    (row,) = table(ask(chirp, "all | where kind = materialization and name = task | show by state, arrived, open | as table"))
    assert row["by state"] == [{"state": "pending", "n": 1, "finished": False},
                               {"state": "stopped", "n": 1, "finished": True}]
    assert row["arrived"] == 2 and row["open"] == 1
