"""The generator's renderings (ergostat/layout/generator.py; docs/solver/MODEL.md §2) on the 14 captured pages: each
candidate a fixed query whose answer was measured on copies of examples/aws-sim and examples/modelling3-farm
(tests/fixtures/generator/pages.json), each enumerated into its legal renderings R_p with every constant the solver's
constraints read (wmin, wmax, H[w], legible[w], conv[k], emit[d], acc[d]). No solver; nothing chosen."""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

from ergostat.layout import generator as g
from ergostat.layout import vocabulary as v

PAGES = json.loads((Path(__file__).parent / "fixtures" / "generator" / "pages.json").read_text())["pages"]
# the renderings each captured page's candidates have today: a change to the catalogue or the size functions that
# moves these is a change to what the solver is given, so it is seen and said in its commit
# (2026-12-06: a diagram is never clipped, always drawn whole and fitted, and its estimate is about 130 px a layer:
# no diagram:clipped renderings, and the fit and small ones at the widths its words now say)
COUNTS = {"aws-agents": 537, "aws-goal": 178, "aws-goals": 337, "aws-overview": 433, "aws-materialization": 92,
          "aws-q-goal": 68, "aws-q-materialization": 25, "aws-q-system": 182, "aws-tickets": 224, "farm-goals": 383,
          "farm-overview": 321, "farm-materialization": 331, "farm-q-materialization": 81, "farm-q-system": 193}
# (2026-12-06: a table's columns option, its long text columns left out, adds the renderings a wide table needs;
#  a stat of a table needs a number in its last column, general.tsx tableTiles: fewer;
#  3f4d7e713, pages as a textbook's figures (no panel headings: heights changed), fewer forms fit: re-recorded 2026-12-07;
#  a column of page addresses always leaves out first (columns option, up to three): more, 2026-12-07;
#  a table's and a log's height range, a step each 3, 5, 8, 13, 21, 34 rows short of all in place of the box and the
#  tall box: more, 2026-12-07;
#  which columns a table shows a choice (generator.column_drops: a blank column, a repeat of another, one value for
#  every row, long text, up to four left out in turn besides the blank; and one naming column with its state and value
#  alone; a narrow table keeps its rows' state column; a key column that repeats another qualified, or one word for
#  every row, may go too; a log with no page draws all its events, its height steps up to all of them): 2026-12-07;
#  the narrowest set keeps a column the engine marks a measure (count by state kept its state alone): more, 2026-12-07;
#  a box plot only of a distribution's samples or quartiles (lib/forms.ts): fewer, 2026-12-07;
#  a qualified column that tells rows apart is no repeat, and a naming column must tell its rows apart: 2026-12-07)


def page(name: str) -> dict:
    return {c["id"]: c for c in g.instance(next(p for p in PAGES if p["page"] == name)["candidates"])}


def by_id(rs: list) -> dict:
    return {r["id"]: r for r in rs}


def test_the_14_pages_counts_of_renderings():
    assert sorted(p["page"] for p in PAGES) == sorted(COUNTS)
    t0 = time.monotonic()
    got = {p["page"]: sum(len(c["renderings"]) for c in g.instance(p["candidates"])) for p in PAGES}
    took = time.monotonic() - t0
    assert got == COUNTS
    assert took < 10, took                       # (about half a second on a quiet machine: 2,157 renderings)


def test_every_rendering_has_its_constants_well_formed():
    for p in PAGES:
        for c in g.instance(p["candidates"]):
            ids = [r["id"] for r in c["renderings"]]
            assert len(ids) == len(set(ids)), (p["page"], c["id"])
            for r in c["renderings"]:
                where = (p["page"], c["id"], r["id"])
                assert 1 <= r["wmin"] <= r["wmax"] <= 12, where
                assert set(r["H"]) == set(r["legible"]) and min(r["H"]) == r["wmin"] and max(r["H"]) == r["wmax"], where
                assert all(h > 0 for h in r["H"].values()), where
                assert set(r["legible"].values()) <= {0, 1}, where
                assert set(r["conv"]) == set(g.KINDS) and all(0 <= q <= 1 for q in r["conv"].values()), where
                assert set(r["emit"].values()) <= {0, 1} and set(r["acc"].values()) <= {0, 1}, where
                assert all(r["legible"][w] == 0 for w in r["why"]), where
                if c["chars"]["empty"]:
                    assert len(c["renderings"]) == 1 and not any(r["conv"].values()), where


def test_a_goal_page_its_loop_and_its_runs():
    p = page("aws-goal")
    loop = by_id(p["loop"]["renderings"])                    # $slice | as control: 10 parts, 6 layers
    assert set(loop) == {"diagram:fit", "diagram:small", "diagram:whole"}      # (never clipped: always drawn whole)
    whole = loop["diagram:whole"]
    assert (whole["wmin"], whole["wmax"]) == (10, 12) and all(whole["legible"].values())
    assert whole["conv"]["structure"] == 1.0 and whole["conv"]["state"] == 0.7
    assert not any(loop["diagram:small"]["legible"].values())          # (its words under the 10 px floor)
    acted = by_id(p["acted"]["renderings"])                  # three failed runs, asked as spans
    assert acted["spans:whole"]["conv"]["sequence"] == 1.0 and acted["spans:whole"]["conv"]["state"] == 0.8
    # (its drag sets the window; a lane's click is not kept: a 22 px lane is under the 24 px target floor, vocabulary.py)
    assert acted["spans:whole"]["emit"] == {"time": 1, "block": 0}
    assert "spans:strip" not in acted                     # (one lane: no lanes to merge into a strip)
    assert p["runs"]["chars"]["empty"] and [r["id"] for r in p["runs"]["renderings"]] == ["table:empty"]


def test_values_over_time_their_charts_tiles_and_tables():
    rs = by_id(page("aws-agents")["events"]["renderings"])   # three series, an hour at 30 s
    tc = rs["time-chart[legend=below]:whole"]
    assert (tc["wmin"], tc["wmax"]) == (5, 12) and tc["conv"]["trend"] == 1.0
    assert tc["emit"]["time"] == 1 and tc["acc"]["time"] == 1
    sparks = rs["time-chart[legend=below]:sparks"]
    assert (sparks["wmin"], sparks["wmax"]) == (1, 4) and sparks["emit"]["time"] == 0      # (no axis to drag across)
    # (each line's name at its end is a button, but 12 px apart: under the 24 px target floor, not a selection)
    assert rs["time-chart[legend=end]:whole"]["emit"]["series"] == 0
    assert rs["time-chart[legend=below,split=series]:whole"]["H"][12] > tc["H"][12]   # (a pane a series)
    assert rs["stat[spark=true]:whole"]["conv"]["trend"] > 0 == rs["stat[spark=false]:whole"]["conv"]["trend"]
    assert rs["table[height=fit]:whole"]["conv"]["value"] == 1.0
    # (the whole chart's value read off its 108 px plot, over Heer, Kong & Agrawala's 24 px knee: nothing lost; the
    #  sparklines' from the number said beside each)
    # (and since 2026-12-07 its legend's own number: each series' latest value written beside its name, read as the
    #  sparklines' number is, 0.8; the line's position no longer the only way the value is read)
    assert tc["conv"]["value"] == 0.8 and sparks["conv"]["value"] == 0.8


def test_a_tall_table_has_a_height_range_and_each_step_conveys_what_is_in_view():
    """Its HEIGHT RANGE (the owner, 2026-12-07): from ROW_STEPS[0] rows (its smallest legible height) up to all of
    them (fit, the most it shows); each step a height in px showing so many rows, the rest a scroll away, conveying
    what is in view."""
    for p in PAGES:
        for c in g.instance(p["candidates"]):
            rs = by_id(c["renderings"])
            steps = sorted((r for r in rs.values() if r["component"] == "table" and r["form"] == "whole"
                            and isinstance(r["options"].get("height"), int)), key=lambda r: r["options"]["height"])
            if len(steps) < 2:
                continue
            same = {k: x for k, x in steps[0]["options"].items() if k != "height"}
            fit = next(r for r in rs.values() if r["form"] == "whole" and r["options"] == {**same, "height": "fit"})
            hs = [r["H"][12] for r in steps]
            assert hs == sorted(hs) and hs[-1] < fit["H"][12]
            assert all(r["H"][12] == r["options"]["height"] for r in steps)       # (the step is the panel's height)
            assert steps[0]["conv"]["value"] <= steps[-1]["conv"]["value"] < fit["conv"]["value"]
            return
    raise AssertionError("no captured table is taller than its first height step")


def test_a_height_range_is_rows_for_tables_and_logs_and_none_for_a_drawing():
    from ergostat.layout.characteristics import characteristics
    rows = [[f"a{i}", "k", f"n{i}"] for i in range(30)]
    c = characteristics({"shape": "table", "columns": [{"name": "id"}, {"name": "kind"}, {"name": "name"}], "rows": rows})
    hs = g.height_steps("table", c)
    assert len(hs) == len([k for k in g.ROW_STEPS if k < 30]) and hs == sorted(hs)
    two = characteristics({"shape": "table", "columns": [{"name": "id"}], "rows": [["a"], ["b"]]})
    assert g.height_steps("table", two) == []                   # (all its rows within its smallest step: one height)
    assert g.height_steps("time-chart", c) == [] and g.height_steps("diagram", c) == []


def test_what_each_shape_is_offered_as():
    seen: dict = {}
    for p in PAGES:
        for c in g.instance(p["candidates"]):
            if not c["chars"]["empty"]:
                seen.setdefault(c["chars"]["shape"], set()).update(r["component"] for r in c["renderings"])
    assert seen["series"] >= {"time-chart", "stat", "table", "bars", "distribution"}
    assert seen["control"] == seen["dynamics"] == {"diagram"}
    assert seen["graph"] >= {"graph", "table", "heatmap"}
    assert seen["log"] >= {"log"} and "time-chart" not in seen["log"]
    counts = Counter(r["component"] for p in PAGES for c in g.instance(p["candidates"]) for r in c["renderings"])
    assert counts["table"] > counts["diagram"] > 0


def test_which_columns_a_table_shows_is_a_choice():
    from ergostat.layout.characteristics import characteristics
    """A column of one value in every row (dashes too) is said once, never drawn: every set leaves it out first; a
    column repeating another next; the key columns otherwise stay; the sets are nested."""
    rows = [[f"t{i}", "ticket", "–", 100 + i, 100 + i, "tickets", i % 3] for i in range(6)]
    c = characteristics({"shape": "table", "rows": rows, "columns": [
        {"name": "id"}, {"name": "kind"}, {"name": "state"}, {"name": "first", "type": "time"},
        {"name": "last", "type": "time"}, {"name": "system"}, {"name": "n", "type": "number"}]})
    by = {x["name"]: x for x in c["column"]}
    assert by["state"].get("blank") and by["last"].get("same_as") == "first" and not by["n"].get("blank")
    assert g.said_once(c) == {"kind": "ticket", "state": None, "system": "tickets"}
    assert g.column_drops(c) == [["kind", "state", "system"], ["kind", "state", "system", "last"],
                                 ["kind", "state", "system", "last", "first", "n"]]   # (its naming column alone, last)
    doms = {r["options"].get("columns") for r in g.renderings(c) if r["component"] == "table"}
    assert None not in doms and {"-kind+state+system", "-kind+state+system+last"} <= doms


def test_a_column_of_one_value_is_said_once_only_over_enough_rows():
    """A row alone is no repeat: its cells stay; two rows of one value are; a column of one value and a gap is not one
    value in every row; a sparkline column and the naming column are never said once; one column always stays."""
    from ergostat.layout.characteristics import characteristics
    one = characteristics({"shape": "table", "rows": [["a", "x"]], "columns": [{"name": "id"}, {"name": "kind"}]})
    assert g.said_once(one) == {}
    two = characteristics({"shape": "table", "rows": [["a", "x"], ["b", "x"]], "columns": [{"name": "id"}, {"name": "kind"}]})
    assert g.said_once(two) == {"kind": "x"}
    gap = characteristics({"shape": "table", "rows": [["a", "x"], ["b", None], ["c", "x"]],
                           "columns": [{"name": "id"}, {"name": "system"}]})
    assert g.said_once(gap) == {}
    same = characteristics({"shape": "table", "rows": [["x", "y"]] * 4, "columns": [{"name": "kind"}, {"name": "unit"}]})
    assert list(g.said_once(same)) == ["kind"]


def test_a_drawing_that_writes_values_conveys_them():
    """A control drawing writes a reference's setpoint and an output's reading beside its symbols: it conveys a
    goal's value against its setpoint; one that writes none reads values poorly."""
    from ergostat.layout.characteristics import characteristics
    nodes = [{"id": "ref:g", "kind": "input", "fn": {"sym": "r", "value": "g <= 40"}}, {"id": "out:g", "kind": "output"},
             {"id": "sys:t", "kind": "block"}]
    a = {"shape": "control", "nodes": nodes, "edges": [{"source": "ref:g", "target": "sys:t"},
                                                       {"source": "sys:t", "target": "out:g"}]}
    bare = {**a, "nodes": [{"id": n["id"], "kind": "block"} for n in nodes]}
    q = lambda ans: max(r["conv"]["value"] for r in g.renderings(characteristics(ans)) if r["component"] == "diagram")  # noqa
    assert q(a) >= 0.5 > q(bare)


def test_a_qualified_id_beside_its_name_and_one_kind_for_all_may_go():
    from ergostat.layout.characteristics import characteristics
    rows = [[f"block.f{i}", "block", f"f{i}", None] for i in range(10)]
    c = characteristics({"shape": "table", "rows": rows, "columns": [{"name": "id"}, {"name": "kind"}, {"name": "name"},
                                                                       {"name": "system"}]})
    assert g.said_once(c) == {"kind": "block", "system": None}
    assert g.column_drops(c) == [["kind", "system"], ["kind", "system", "id"]]


def test_a_rows_quantity_column_may_go_and_is_not_said_twice():
    """A forecast's level column is each row's part's value, which its line or sparkline says too: a column the table
    may leave out (last, after the long text), so "said once" can keep the rest of the row (rate, band, ahead) beside
    the part's sparkline; and the row says its level once, as the part's value, not again as "level: N"."""
    from ergostat.layout import takeaways as T
    from ergostat.layout.characteristics import characteristics
    a = {"shape": "table", "rows": [[1990, "tickets", 74.4, 5.2, 2064, "stock", "routed-tickets"]], "columns": [
        {"name": "level", "type": "number"}, {"name": "unit"}, {"name": "rate", "type": "number"},
        {"name": "band", "type": "number"}, {"name": "ahead", "type": "number"}, {"name": "kind"}, {"name": "name"}]}
    assert any("level" in d for d in g.column_drops(characteristics(a)))
    keys = [t["key"] for t in T.takeaways_for({"id": "p", "query": "$system | stocks | forecast | as table",
                                               "answer": a}, {"graph": {"nodes": {"stock.routed-tickets": "stock"}}})]
    assert "value:stock.routed-tickets" in keys and "value:stock.routed-tickets:level" not in keys


def test_the_narrowest_column_set_keeps_a_measure_as_the_rows_value():
    """``count by state``: the narrowest set keeps the state and the count (the engine's measure), never the state
    alone with the counts it was asked for left out (the demo, 2026-12-07)."""
    from ergostat.layout.characteristics import characteristics
    cols = [{"name": "state", "type": "text", "role": "dim"}, {"name": "materialization", "type": "text", "role": "dim"},
            {"name": "count", "type": "number", "role": "measure"}]
    rows = [["closed", "ticket", 2741], ["new", "ticket", 8], ["open", "ticket", 19], ["none", "routed-ticket", 2303]]
    drops = g.column_drops(characteristics({"shape": "table", "columns": cols, "rows": rows, "total": 4}))
    assert drops and not any("count" in d for d in drops), drops


def test_a_box_plot_is_offered_only_for_a_distribution_of_samples_or_quartiles():
    """lib/forms.ts draws a box plot of a distribution's samples or quartiles only: offered for a series, the phone's
    $system drew "Box plot needs a distribution ..." where the solver placed it."""
    from ergostat.layout.generator import option_sets
    forms = lambda c: {o.get("form") for o in option_sets("distribution", c)}                         # noqa: E731
    assert "box" not in forms({"shape": "series", "series": 3})
    assert "box" not in forms({"shape": "table"})
    assert "box" in forms({"shape": "distribution", "form": "samples"})
    assert "box" not in forms({"shape": "distribution", "form": "bins"})


def test_the_narrowest_column_set_keeps_the_row_named():
    """The narrowest set is the key columns alone: the column that names the row is never left out of it, though
    another set may leave it out (an id that repeats the agent column qualified, "block.deploy-feed" beside
    "deploy-feed"): the program page's blocks table drew its numbers and no row's name."""
    from ergostat.layout.characteristics import characteristics
    from ergostat.layout.generator import column_drops
    rows = [[f"block.f{i}", "program", i, f"long text of the {i}th, longer than twenty-four letters", f"f{i}", "idle"]
            for i in range(10)]
    a = {"shape": "table", "columns": [{"name": "id", "type": "text", "role": "link"}, {"name": "type", "type": "text"},
         {"name": "recorded", "type": "number", "role": "measure"}, {"name": "about", "type": "text"},
         {"name": "agent", "type": "text"}, {"name": "state", "type": "text"}], "rows": rows}
    sets = column_drops(characteristics(a))
    assert "id" not in sets[-1] and "recorded" not in sets[-1], sets


def test_a_name_two_rows_share_does_not_name_them():
    """The scopes table: two scopes named routed-ticket (a process and a lifecycle). Its scope column, view:name, tells
    them apart and is no repeat of the name; the narrowest set keeps it."""
    from ergostat.layout.characteristics import characteristics
    cols = [{"name": "scope", "type": "text"}, {"name": "view", "type": "text"}, {"name": "name", "type": "text"},
            {"name": "elements", "type": "number"}, {"name": "rest", "type": "text"}]
    rows = [["model:router-budget", "model", "router-budget", 13, "no"],
            ["process:routed-ticket", "process", "routed-ticket", 2, "no"],
            ["lifecycle:routed-ticket", "lifecycle", "routed-ticket", 2, "no"]]
    c = characteristics({"shape": "table", "columns": cols, "rows": rows, "total": 3})
    assert not next(x for x in c["column"] if x["name"] == "scope").get("same_as")
    assert not any("scope" in d for d in g.column_drops(c))


def test_a_caption_states_the_columns_of_one_value_its_line_holds():
    """The caption states the columns of one value a column set leaves out as far as one line holds at the panel's
    width (80 characters at most), the most worth first (the takeaways resting on each alone); the rest go unsaid,
    and a narrower panel states fewer."""
    from ergostat.layout.characteristics import characteristics
    cols = [{"name": "id"}] + [{"name": f"column{i}"} for i in range(20)]
    c = characteristics({"shape": "table", "columns": cols, "rows": [[f"r{j}"] + ["value"] * 20 for j in range(5)]})
    opts = {"columns": "-" + "+".join(f"column{i}" for i in range(20))}
    wide, narrow = g.said_once_stated(c, opts, 1200), g.said_once_stated(c, opts, 300)
    assert 0 < len(narrow) < len(wide) < 20 and wide[0] == ["column0", "value"]
    assert len("every row: " + ", ".join(f"{n} {x}" for n, x in wide)) <= g.CAPTION_CHARS
    assert g.said_once_stated(c, {}, 1200) == []
    assert [g.once_words("system", None), g.once_words("resident", False), g.once_words("ran", True),
            g.once_words("kind", "block")] == ["no system", "not resident", "ran", "kind block"]
    assert g.said_once_stated({**c, "once_worth": {"column7": 3.0}}, opts, 300)[0] == ["column7", "value"]
