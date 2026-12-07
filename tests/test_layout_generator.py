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
COUNTS = {"aws-agents": 297, "aws-goal": 126, "aws-goals": 205, "aws-overview": 301, "aws-projection": 86,
          "aws-q-goal": 34, "aws-q-projection": 23, "aws-q-system": 92, "aws-tickets": 190, "farm-goals": 210,
          "farm-overview": 264, "farm-projection": 196, "farm-q-projection": 39, "farm-q-system": 83}
# (2026-12-06: a table's columns option, its long text columns left out, adds the renderings a wide table needs;
#  a stat of a table needs a number in its last column, general.tsx tableTiles: fewer;
#  3f4d7e713, pages as a textbook's figures (no panel headings: heights changed), fewer forms fit: re-recorded 2026-12-07;
#  a column of page addresses always leaves out first (columns option, up to three): more, 2026-12-07)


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
    assert tc["conv"]["value"] == 0.6 and sparks["conv"]["value"] == 0.8


def test_a_tall_table_may_be_drawn_in_its_box_and_then_conveys_what_is_in_view():
    for p in PAGES:
        for c in g.instance(p["candidates"]):
            rs = by_id(c["renderings"])
            box = rs.get("table[height=box]:whole")
            if not box:
                continue
            fit = rs["table[height=fit]:whole"]
            assert box["H"][12] == v.PANEL_H < fit["H"][12]
            assert box["conv"]["value"] < fit["conv"]["value"]
            return
    raise AssertionError("no captured table is taller than the page's box")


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
