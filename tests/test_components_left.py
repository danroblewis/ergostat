"""The model query's answers for what phase 3 left of the components (docs/roadmap/panels-consolidation.md): a
materialization's states and moves as a graph (C6), a reading over the window in a table's row (C1's sparkline), and one
item's events each with the move and the field changes it made (C7's ``changes``); and the options checked at load."""

from __future__ import annotations

import pytest

from ergostat.modelquery import QueryError
from ergostat.spec import dashboards as sd
from tests.test_model_query import ask, chirp  # noqa: F401


def test_moves_as_graph_is_the_materialization_s_state_graph(chirp):
    g = ask(chirp, "chirp | materialization task | moves | as graph")
    assert g["shape"] == "graph" and g["kind"] == "process" and g["materialization"] == "task"
    assert g["nodes"]["id"] == ["pending", "running", "stopped"]            # its declared states, in order
    f = {x["name"]: x["values"] for x in g["nodes"]["fields"]}
    assert f["items"] == [1, 1, 1] and f["arrivals"] == [3, 0, 0] and f["entered"] == [3, 2, 1]
    e = dict(zip(zip(g["edges"]["source"], g["edges"]["target"]), g["edges"]["n"]))
    assert e == {("pending", "running"): 2, ("running", "stopped"): 1}
    kept = ask(chirp, "chirp | materialization task | moves | where to = running | as graph")
    assert kept["edges"]["target"] == ["running"]                         # a where on the moves keeps its edges
    with pytest.raises(QueryError, match="moves"):
        ask(chirp, "chirp | materialization task | states | as graph")


def test_a_reading_over_the_window_is_a_series_cell_in_its_row(chirp):
    t = ask(chirp, "chirp | where kind = block | show rung, recorded over window | as table")
    cols = [c["name"] for c in t["columns"]]
    assert cols == ["id", "rung", "recorded over window"] and t["columns"][2]["type"] == "series"
    row = next(r for r in t["rows"] if r[0] == "block.ec2-feed")
    assert row[2]["step"] > 0 and sum(v or 0 for v in row[2]["values"]) == 1   # its one event, counted in a bucket
    with pytest.raises(QueryError, match="not a reading of these parts over the window"):
        ask(chirp, "chirp | where kind = block | show nonsense over window | as table")


def test_one_item_s_events_carry_their_move_and_changes(chirp):
    log = ask(chirp, "chirp | materialization task | items | where id = $item | events | as log")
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


def test_since_start_reads_each_state_s_folded_stays_never_every_stay(tmp_path, monkeypatch):
    """Over the whole record ("Since start"), past STAYS_EXACT_MOST stays, a materialization's states (its process map, its
    moves graph) are read from the stays the item index folds as each move comes (entries counted, closed stays in
    10%-wide buckets) and the items in each state now: what a poll reads stays the same however long the record is
    (every stay read grew with the record and slowed a long run's pages). The answer agrees with the exact one: the
    same items, entries and oldest; median and p90 within 10%. The index layout is 21 or later."""
    import shutil
    import time as _t

    from ergostat import model as mdl
    from ergostat.modelquery import rows
    from ergostat.modelquery.ask import Asker
    from ergostat.spec import itemindex
    from ergostat.store import Project
    from ergostat.web.server import Live
    from tests.test_model_query import ROOT
    assert itemindex.VERSION >= 21                      # (21: the folded stays; later layouts keep them)
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    now = _t.time()
    for n in range(60):
        for j, s in enumerate(("arrived", "started", "stopped")[: 1 + n % 3]):
            p.events.add(f"task.{s}", item=f"task/{n}", at=now - 5000 + 50 * n + (7 + n) * j * 3)
    sql = []

    def states(most):
        monkeypatch.setattr(rows, "STAYS_EXACT_MOST", most)
        a = Asker(Live(p), p, now - 86400, now, 60, _t.monotonic() + 10, False)
        real = a.sql
        a.sql = lambda text, params: sql.append(text) or real(text, params)
        return {x["state"]: x for x in rows.process_states(a, "task")}
    exact = states(10**9)
    assert any("item_spans" in t for t in sql)
    sql.clear()
    folded = states(0)
    assert sql and not any("item_spans" in t for t in sql)
    for s, x in exact.items():
        y = folded[s]
        assert (y["now"], y["ids"], y["entered"], y["finished"]) == (x["now"], x["ids"], x["entered"], x["finished"]), s
        assert (x["oldest"] is None and y["oldest"] is None) or y["oldest"] == pytest.approx(x["oldest"]), s
        for q in ("median", "p90"):
            assert (x[q] is None) == (y[q] is None) and (x[q] is None or y[q] == pytest.approx(x[q], rel=0.1)), (s, q, x, y)
