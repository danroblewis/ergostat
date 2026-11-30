"""The model query's answers for what phase 3 left of the components (docs/roadmap/panels-consolidation.md): a
projection's states and moves as a graph (C6), a reading over the window in a table's row (C1's sparkline), and one
item's events each with the move and the field changes it made (C7's ``changes``); and the options checked at load."""

from __future__ import annotations

import pytest

from ergostat.modelquery import QueryError
from ergostat.spec import dashboards as sd
from tests.test_model_query import ask, chirp  # noqa: F401


def test_moves_as_graph_is_the_projection_s_state_graph(chirp):
    g = ask(chirp, "chirp | projection task | moves | as graph")
    assert g["shape"] == "graph" and g["kind"] == "process" and g["projection"] == "task"
    assert g["nodes"]["id"] == ["pending", "running", "stopped"]            # its declared states, in order
    f = {x["name"]: x["values"] for x in g["nodes"]["fields"]}
    assert f["items"] == [1, 1, 1] and f["arrivals"] == [3, 0, 0] and f["entered"] == [3, 2, 1]
    e = dict(zip(zip(g["edges"]["source"], g["edges"]["target"]), g["edges"]["n"]))
    assert e == {("pending", "running"): 2, ("running", "stopped"): 1}
    kept = ask(chirp, "chirp | projection task | moves | where to = running | as graph")
    assert kept["edges"]["target"] == ["running"]                         # a where on the moves keeps its edges
    with pytest.raises(QueryError, match="moves"):
        ask(chirp, "chirp | projection task | states | as graph")


def test_a_reading_over_the_window_is_a_series_cell_in_its_row(chirp):
    t = ask(chirp, "chirp | where kind = block | show rung, recorded over window | as table")
    cols = [c["name"] for c in t["columns"]]
    assert cols == ["id", "rung", "recorded over window"] and t["columns"][2]["type"] == "series"
    row = next(r for r in t["rows"] if r[0] == "block.ec2-feed")
    assert row[2]["step"] > 0 and sum(v or 0 for v in row[2]["values"]) == 1   # its one event, counted in a bucket
    with pytest.raises(QueryError, match="not a reading of these parts over the window"):
        ask(chirp, "chirp | where kind = block | show nonsense over window | as table")


def test_one_item_s_events_carry_their_move_and_changes(chirp):
    log = ask(chirp, "chirp | projection task | items | where id = $item | events | as log")
    first = next(e for e in log["events"] if e["type"] == "task.arrived")
    assert first["move"] == {"from": None, "to": "pending"}
    assert [c["field"] for c in first["changes"]] == ["cost"]
    started = next(e for e in log["events"] if e["type"] == "task.started")
    assert started["move"] == {"from": "pending", "to": "running"} and started["changes"] == []
    many = ask(chirp, "chirp | keep block.ec2-feed | events | as log")       # a block's events: no item's history
    assert all("move" not in e for e in many["events"])


def test_the_left_options_are_declared_and_checked():
    assert {"layout", "node", "edge", "counts", "select"} <= set(sd.DRAW["graph"])
    assert {"filter", "changes"} <= set(sd.DRAW["log"]) and "coarsen" in sd.DRAW["time-chart"]
    assert {"group", "totals", "join", "answer"} <= set(sd.DRAW["table"])
    for f in ("sparkline", "actions", "indicator"):
        assert f in sd.DRAW["table"]["columns"][1]
