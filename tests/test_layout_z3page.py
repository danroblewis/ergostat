"""The page as a constraint model (ergostat/layout/z3page.py; docs/solver/MODEL.md, THRESHOLDS.md): a small page of
real-shaped answers solved by Z3 — every panel placed without overlap, the stuck goal on the first screen, an empty
answer left out with its why-not, the empty space measured, the settings checked. Skipped without the solver extra."""

import pytest

from ergostat.layout import z3page as Z
from tests.test_layout_takeaways import GOALS_Q, goals_answer, ids_answer, series_answer

z3 = pytest.importorskip("z3")


def page():
    sections = [
        {"key": "goals", "title": "Goals", "kind": "table", "query": GOALS_Q, "section": "candidate"},
        {"key": "items", "title": "Items", "kind": "table", "section": "items",
         "query": "all | projection instance | items | first 20 | as table"},
        {"key": "readings", "title": "Readings", "kind": "time-chart", "section": "readings",
         "query": "$system | as series"},
        {"key": "nothing", "title": "Nothing", "kind": "table", "section": "runs", "query": "$system | runs | as table"},
    ]
    answers = {"goals": goals_answer(), "items": ids_answer(), "readings": series_answer(),
               "nothing": {"shape": "table", "columns": [{"name": "block", "type": "text"}], "rows": [], "total": 0}}
    return Z.instance(sections, answers, "wide", None, 760, 1230, "$system")


@pytest.fixture(scope="module")
def solved():
    return Z.solve(page(), Z.settings_of({"thresholds": {"solve_seconds": 60}}))


def test_the_page_is_solved_with_no_overlap_and_the_stuck_goal_first(solved):
    assert solved["ok"], solved
    ps = list(solved["placed"].values())
    for a in ps:
        assert 0 <= a["x"] and a["x"] + a["w"] <= 12
        for b in ps:
            if a is not b:
                assert (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"]
                        or b["y"] + b["h"] <= a["y"]), (a, b)
    assert solved["top_takeaway"] and solved["top_takeaway"] in solved["conveyed_first"]
    assert solved["placed"]["goals"]["top"]


def test_an_empty_answer_is_left_out_by_the_rules_and_said_why(solved):
    assert "nothing" not in solved["placed"]
    why = [c for c in solved["conflicts"] if c["panel"] == "nothing"]
    assert why and why[0]["what"] == "on the page"
    assert {"nothing to draw"} <= {x["id"] for x in why[0]["constraints"]}


def test_empty_space_and_data_ink_are_measured(solved):
    assert 0 < solved["fill_first"] <= 1 and 0 < solved["fill_page"] <= 1
    assert solved["data_ink_page"] is None or 0 < solved["data_ink_page"] <= 1
    prof = solved["profile"]
    assert prof["checks"] and "grounding" in prof and prof["total"] > 0


def test_the_same_facts_have_the_same_hash():
    assert page()["hash"] == page()["hash"]


def test_settings_are_checked_and_applied():
    assert Z.check_setting({"thresholds": {"data_ink": 40}, "families": {"shelves": True}}) == []
    bad = Z.check_setting({"thresholds": {"nope": 1}, "families": {"legible": "yes"}, "x": 1})
    assert len(bad) == 3
    s = Z.settings_of({"thresholds": {"data_ink": 40}, "families": {"eyes: looks": True}})
    assert s["thresholds"]["data_ink"] == 40 and s["families"]["eyes: looks"] is True
    assert s["thresholds"]["fill_first"] == Z.THRESHOLDS["fill_first"]


def test_the_page_review_runs_on_every_solve_and_flags_an_internal_projection():
    from ergostat.layout.review import review
    inst = page()
    for c in inst["candidates"]:
        if c["group"] == "items":
            c["internal"] = True               # (as layout_solve marks ergostat's own projection, put on the page)
    res = {"placed": {"items": {"candidate": "items", "form": "whole"}}, "conveyed_first": [], "conflicts": []}
    found = review(inst, res, Z.settings_of(None), {"stuck": ["changes-through"]})
    assert {f["check"] for f in found} >= {"a", "b", "d"}, found


def test_a_solved_page_carries_its_review(solved):
    assert isinstance(solved["review"], list)


def test_the_split_solve_and_the_one_formula_agree_on_a_small_page():
    """Logic-based Benders (content in Z3, places by the packer, failures back as no-goods) against the one formula:
    both place every section without overlap and put the stuck goal on the first screen."""
    for how in ("benders", "monolithic"):
        r = Z.solve(page(), Z.settings_of({"solve": how, "thresholds": {"solve_seconds": 60}}))
        assert r["ok"], (how, r.get("why"))
        assert r["top_takeaway"] in r["conveyed_first"], how
        ps = list(r["placed"].values())
        for a in ps:
            for b in ps:
                if a is not b:
                    assert (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"]
                            or b["y"] + b["h"] <= a["y"]), (how, a, b)


def test_the_packer_grows_a_panel_within_its_range_into_the_hole_beside_a_taller_one_and_measures_holes():
    """The owner (2026-12-07): a short panel beside a good one leaves white space. A first-screen panel is grown
    within its height range (``grow``) into the space under it; the holes are what no first-screen panel covers."""
    tall = {"g": "a", "w": 8, "h": 400, "grow": 400, "top": True, "imp": 2}
    short = {"g": "b", "w": 4, "h": 100, "grow": 380, "top": True, "imp": 1}
    rest = {"g": "c", "w": 12, "h": 300, "grow": 300, "top": False, "imp": 0}
    got = Z._skyline([tall, short, rest], 700, 16)
    assert got["grown"]["b"] == 380 and got["H1"] == 700
    # (the hole under b: 4 columns x (400 + 16 - 380 - 16) px; under both, down to the fold: 12 x (700 - 416))
    assert got["holes"] == 4 * 20 + 12 * (700 - 416)
    fixed = Z._skyline([tall, {**short, "grow": 100}, rest], 700, 16)
    assert fixed["holes"] > got["holes"] and fixed["share"] > got["share"]
    assert got["pos"]["c"][1] == 416                        # (the rest under the grown first screen)


def test_no_holes_is_an_aspiration_loosened_a_step_at_a_time():
    M = Z.Model(page(), Z.settings_of(None))
    assert M.hole_levels == [5, 10, 15, 20, 25] and M.holes_at == 5
    base = M.active()
    assert "holes<=5" in {str(b) for b in base}
    nb = M.loosen_holes(["holes<=5"], base)
    assert M.holes_at == 10 and "holes<=10" in {str(b) for b in nb} and "holes<=5" not in {str(b) for b in nb}
    assert M.loosen_holes(["dense"], nb) is None


def test_a_solved_page_says_its_holes_and_each_panel_its_height(solved):
    assert "share" in solved["holes"] and solved["holes"]["level"] in (5, 10, 15, 20, 25)
    for q in solved["placed"].values():
        assert q["height"] == "fit" or q["height"] in ("box", "tall") or q["height"] == q["h"]
        assert q["grows_to"] >= q["h"] - q["grew"]


def test_the_shorter_of_two_renderings_saying_the_same_dominates():
    """Two renderings at one span conveying the same, neither with a height range (a drawing with and without its lone
    collectors): the shorter is kept, the taller left out (it was kept, its "growth" its own height)."""
    inst = page()
    c = next(c for c in inst["candidates"] if c["group"] == "goals")
    o = dict(c["options"][0])
    tall = {**o, "rid": "x:tall", "h": o["h"] + 80, "grow": o["h"] + 80, "area": o["area"] + 10}
    short = {**o, "rid": "x:short", "h": o["h"], "grow": o["h"]}
    c["options"] = [tall, short]
    M = Z.Model(inst, Z.settings_of(None))
    kept = [x["rid"] for p in M.P if p["group"] == "goals" for x in p["options"]]
    assert "x:short" in kept and "x:tall" not in kept
