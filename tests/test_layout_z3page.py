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
