"""The takeaway ledger (ergostat/layout/review.py): every proposition ranked by importance, where the model put it,
and compared with what the browser drew (scripts/page_review.py --ledger)."""

from ergostat.layout import review as R


def inst_and_result():
    t = lambda tid, key, imp, says: {"id": tid, "key": key, "imp": imp, "importance": imp, "kind": "state",  # noqa
                                     "says": says, "base": imp - 1, "surprise": 1, "rests_on": ["row:0:state"],
                                     "about": ["goal.x"], "distance": 0}
    inst = {"candidates": [
        {"id": "a", "group": "a", "takeaways": [t("a/0", "state:goal.x:off", 12, "x is stuck"), t("a/1", "k2", 2, "two")]},
        {"id": "b", "group": "b", "takeaways": [t("b/0", "k3", 5, "three")]},
        {"id": "c", "group": "c", "takeaways": [t("c/0", "k4", 1, "four")]}]}
    result = {"placed": {"a": {"candidate": "a", "top": True, "keys": {"state:goal.x:off": "a/0", "k2": "a/1"}},
                         "b": {"candidate": "b", "top": False, "keys": {"k3": "b/0"}}}}
    return inst, result


def test_the_ledger_ranks_every_proposition_and_says_where_the_model_put_it():
    rows = R.ledger(*inst_and_result())
    assert [r["key"] for r in rows] == ["state:goal.x:off", "k3", "k2", "k4"]
    assert [r["where"] for r in rows] == ["first", "below", "first", "none"]
    assert rows[0]["panel"] == "a" and rows[0]["base"] == 11 and rows[0]["surprise"] == 1


def test_compared_with_what_was_drawn():
    rows = R.ledger(*inst_and_result())
    drawn = {"state:goal.x:off": {"where": "none", "why": "its panel is still loading", "panel": "a"},
             "k2": {"where": "first", "panel": "a"}, "k3": {"where": "below", "panel": "b"}}
    cmp = R.compare(rows, drawn, {"a": {"area": 1000, "first": True}, "b": {"area": 500, "first": False}})
    assert cmp["agreement"] == round(2 / 3, 3) and cmp["compared"] == 3
    assert cmp["fails"][0]["key"] == "state:goal.x:off" and cmp["fails"][0]["drawn_why"] == "its panel is still loading"
    assert cmp["low_value"] == [{"panel": "a", "area": 1000, "best": 2}] and cmp["low_value_share"] == 1.0
    md = R.markdown("/query?q=$system", cmp)
    assert "x is stuck" in md and "missing:" in md and "| 1 | 12 (11 + 1) | state |" in md


def test_a_definition_s_text_is_template_ink_by_design_not_a_wrong_fact():
    from ergostat.layout import z3page as Z
    opt = {"data_ink": 0, "why": ""}
    inst = {"candidates": [{"id": "def", "group": "def", "takeaways": [], "options": [opt], "chars": {"format": "yaml"}},
                           {"id": "tab", "group": "tab", "takeaways": [], "options": [opt], "chars": {"shape": "table"}}]}
    got = R.review(inst, {"placed": {}}, Z.settings_of(None))
    assert [x["panel"] for x in got if x["check"] == "f"] == ["tab"]
