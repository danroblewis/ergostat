"""The data characteristics of a model query's answer (ergostat/layout/characteristics.py; docs/solver/MODEL.md §1.4),
read off real answers: copies of examples/aws-sim and examples/modelling3-farm asked on 2026-12-06
(tests/fixtures/generator/answers.json, trimmed). Facts, measured, never guessed."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ergostat.layout.characteristics import _layers, _volatility, characteristics

ANSWERS = json.loads((Path(__file__).parent / "fixtures" / "generator" / "answers.json").read_text())["answers"]


def of(key: str) -> dict:
    return characteristics(ANSWERS[key]["answer"])


def test_every_real_answer_has_its_shape_and_the_facts_every_answer_has():
    for key, x in ANSWERS.items():
        c = characteristics(x["answer"])
        assert c["shape"] == x["answer"].get("shape"), key
        for k in ("empty", "count", "states", "profiles"):
            assert k in c, (key, k)
        assert set(c["states"]) == {"off", "warning"}, key
        json.dumps(c)                                  # (plain JSON: the generator and the page read it alike)


def test_a_series_its_count_its_time_its_range_unit_and_volatility():
    c = of("aws-agents/events")                    # agents' events per minute by kind, an hour at 30 s
    assert (c["series"], c["points"]) == (3, 121)
    assert c["time"]["span"] == 3580 and c["time"]["step"] == 30 and c["time"]["points"] == 121
    assert c["range"] == {"min": 0.0, "max": 50.0} and c["units"] == ["per minute"]
    assert c["kinds"] == {"count": 3}
    v = {x["name"]: x for x in c["volatility"]}
    assert v["agent.failed"]["changes"] == 2 and v["agent.failed"]["cv"] == 11.0   # (two spikes in an hour of zeros)
    assert v["agent.failed"]["changes_per_hour"] == pytest.approx(2.01, abs=0.01)
    flat = of("aws/all | goal router-budget | show r, y | as series")
    r = next(x for x in flat["volatility"] if x["name"].endswith(" r"))
    assert r["cv"] == 0.0 and r["changes"] == 0            # (a setpoint: it never moves)


def test_a_table_its_columns_dimensions_text_lengths_units_and_what_is_off():
    c = of("aws-goal/acted")                       # a goal's blocks' runs, asked as spans: three failed runs
    assert (c["rows"], c["columns"]) == (3, 24)
    assert c["states"] == {"off": 3, "warning": 0}   # (outcome: failed, as the runs' table draws it red)
    assert "spans" in c["profiles"] and c["lane"] == "block" and c["lanes"] == 1 and c["spans"]["total"] == 3
    assert c["units"] == ["MB", "s", "usd"]
    assert c["dims"]["outcome"] == 1 and c["dims"]["id"] == 3
    by = {x["name"]: x for x in c["column"]}
    assert by["block"]["chars"]["max"] == len("route-ticket")
    assert by["started"]["type"] == "time" and by["started"]["min"] <= by["started"]["max"]
    assert c["time"]["points"] == 6 and 0 < c["time"]["span"] < 60


def test_an_empty_answer_is_empty_and_a_failed_one_an_error():
    assert of("farm-goals/goals")["empty"] and of("farm-goals/goals")["rows"] == 0
    assert of("farm-q-system/process")["empty"]
    assert of("aws/tickets | blocks | runs | count by time, outcome | as time-chart")["empty"]
    r = of("aws/all | goal router-budget | as response")
    assert r["empty"] and r["supported"] is False
    e = characteristics({"error": "model: no such goal"})
    assert e["shape"] == "error" and e["empty"] and "no such goal" in e["error"]


def test_drawings_and_graphs_their_nodes_edges_layers_breadth_and_loops():
    c = of("aws-goal/loop")                        # a goal's control loop as the Blocks diagram
    assert (c["nodes"], c["edges"], c["loops"]) == (10, 9, 1)
    assert (c["layers"], c["breadth"]) == (6, 3)
    assert c["node_kinds"]["block"] == 4
    farm = of("farm-overview/dynamics~0")
    assert (farm["nodes"], farm["loops"]) == (15, 12)
    assert farm["states"]["off"] == 1                # (a stuck loop: its word, never the model's attention list)
    g = of("aws-agents/states")                    # an agent materialization's states and moves
    assert (g["nodes"], g["edges"], g["layers"], g["breadth"]) == (3, 1, 2, 2)


def test_a_log_a_document_a_distribution_a_pivot_points_and_a_schema():
    log = of("farm-q-system/events")
    assert log["events"] == 12 and log["types"] == 4 and log["dims"]["source"] == 2
    assert log["time"]["span"] > 0 and log["volatility"][0]["changes_per_hour"] > 0
    head = of("aws-agents/q-head")
    assert head["format"] == "fields" and head["fields"] == 7 and head["label_chars"] == len("not finished")
    yaml = of("aws-agents/q-definition")
    assert yaml["format"] == "yaml" and yaml["lines"] >= 5 and yaml["chars"] == 205
    took = of("aws/all | where kind = block | runs | show took | as distribution")
    assert took["n"] == 8 and took["range"] == {"min": 0.019, "max": 1.421} and not took["empty"]
    piv = of("aws/all | where kind = block | show rung, name, runs today | as pivot")
    assert piv["hierarchy"] == ["rung", "name"] and piv["groups_per_level"] == [3] and piv["dims"]["rung"] == 3
    pts = of("aws/all | keep stock.routed-tickets, stock.unsolved-tickets | as points")
    assert pts["order"] == "time" and pts["points"] == 3 and pts["measures"][0]["unit"] == "tickets"
    sch = of("farm/all | materialization job | as schema")
    assert sch["fields"] == 5 and sch["states_declared"] == 5 and sch["rows"] == 5


def test_layers_leave_a_cycles_closing_edge_out_and_volatility_reads_numbers_only():
    assert _layers(["a", "b", "c"], [("a", "b"), ("b", "c"), ("c", "a")]) == (3, 1)
    assert _layers(["a", "b", "c", "d"], [("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")]) == (3, 2)
    assert _layers([], []) == (0, 0)
    v = _volatility([1, None, 1, 3, 3], 3600)
    assert v["n"] == 4 and v["changes"] == 1 and v["changes_per_hour"] == 1.0
    assert _volatility([5], 60)["cv"] is None


def test_a_column_is_as_wide_as_its_letters_are_drawn_not_seven_px_a_letter():
    """A table's column width counts its cells' letters by their measured advances (system-ui, 14 px): an id of narrow
    letters is narrower than its count (the open fault's 45-letter id is 279 px drawn, not 315: a phone's table of it
    was judged too wide and drawn nowhere), a column of digits wider."""
    from ergostat.layout import catalogue as cat
    from ergostat.layout.characteristics import _letters, characteristics
    fault = "ergostat.fault/accept-all/ladder/route-ticket"
    assert 38 < _letters(fault) < 42
    assert _letters(1234567890) > 12
    a = {"shape": "table", "columns": [{"name": "id", "type": "text"}, {"name": "n", "type": "number"}],
         "rows": [[fault, 1234567]], "total": 1}
    cols = {c["name"]: c["chars"] for c in cat.table_columns(characteristics(a))}
    assert cols["id"] == 41 and cols["n"] == 9


def test_a_count_zero_in_every_bucket_is_an_empty_answer():
    """A count of rows by time that is zero in every bucket counted nothing (none of its rows in the window): an empty
    answer, as the same rows' list in the window is, not a line along zero (the program page's "counts" chart of an
    inbox whose one decision was asked before the window). A count above zero somewhere, or a flat reading, is not."""
    from ergostat.layout.characteristics import characteristics
    zeros = {"shape": "series", "times": [0, 30, 60], "series": [{"name": "inbox", "kind": "count", "values": [0, 0, 0]}]}
    assert characteristics(zeros)["empty"] is True
    some = {**zeros, "series": [*zeros["series"], {"name": "lb", "kind": "count", "values": [0, 3, 0]}]}
    assert characteristics(some)["empty"] is False
    flat = {**zeros, "series": [{"name": "spend", "kind": "rate", "unit": "$/h", "values": [0, 0, 0]}]}
    assert characteristics(flat)["empty"] is False
    from ergostat.layout import critic
    assert critic.information_of({"_kind": "time-chart"}, [zeros])[:2] == (0.0, "nothing counted in the window")


def test_one_items_events_drawn_with_changes_are_sized_as_its_history():
    """A slice's events section draws `changes` (slice-view.json): one item's events as its history, a line an event,
    its raw event's small line and a small line each field it changed (itemParts.tsx ItemHistory); several items'
    stay the table. The solver is told the section's draw and sizes it so: the open fault's three events, which
    changed 2, 1 and 9 fields, drew 336 px where a line an event said 129."""
    from ergostat.layout import generator as G
    from ergostat.layout.characteristics import characteristics, history_of
    ev = [{"seq": i, "id": str(i), "time": 1000.0 + i, "type": "fault.started", "item": "ergostat.fault/x",
           "move": {"from": None, "to": "open"}, "changes": [{"field": f"f{k}"} for k in range(n)]}
          for i, n in enumerate((2, 1, 9))]
    a = {"shape": "log", "events": ev, "total": 3}
    assert history_of(ev) == {"drawn": True, "change_lines": 12}
    assert history_of([{**e, "item": f"x/{i}"} for i, e in enumerate(ev)])["drawn"] is False   # (several items: a table)
    ch = characteristics(a)
    plain = G.renderings(ch, "log", "wide@1408")[0]["H"][12]
    drawn = G.renderings({**ch, "draw": {"compact": True, "changes": True}}, "log", "wide@1408")[0]["H"][12]
    assert abs(drawn - 336) <= 12 and plain < 200, (plain, drawn)


def test_spans_with_a_lane_the_engine_names_are_sized_in_lanes():
    """A table whose lane column the engine names (role lane: a block's items made, lane `block`) is drawn in its
    lanes, the page given that column (z3page span_cols): one block's many items one lane, not a labelled row each
    (one block's 201 items drew 70 px where 3,512 were laid out)."""
    from ergostat.layout import generator as G
    from ergostat.layout.characteristics import characteristics
    rows = [[f"ticket/{i}", "route-ticket", 1000.0 + i, 1010.0 + i] for i in range(201)]
    a = {"shape": "table", "columns": [{"name": "item", "type": "text"}, {"name": "block", "type": "text", "role": "lane"},
         {"name": "first", "type": "time", "role": "start"}, {"name": "last", "type": "time", "role": "end"}], "rows": rows}
    ch = characteristics(a)
    assert ch["lanes"] == 1 and ch["lane_role"] is True
    hs = [r["H"][6] for r in G.renderings(ch, "table", "wide@1408") if r["component"] == "spans"]
    assert hs and max(hs) < 120, hs
