"""What the page drafter tried and why each panel is where it is (docs/stories/12-building-a-dashboard-on-the-query-page
.md, G6, G7): each query it tried is kept on its question's item (``ergostat.question.tried``: its shape and size, kept
or dropped and why), and each panel's place (``ergostat.question.placed``: the question it answers, its place in the
reading order, the rule that put it there); a bare slice tried is answered with its sections, the members to choose
from. No test spends AI: tests/fake_ai.py answers as scripted."""
from __future__ import annotations

from ergostat.query import pagedrafter as pd
from ergostat.spec import items as its
from ergostat.web.server import Live

from .test_page_drafter import COUNT, GOOD, dashboard, project
from .test_query_drafter import prompts, scripted

PLAN = {"plan": {"problem": "the prs", "glance": ["how many are open", "which they are"], "panels": ["How many", "Which"]}}


def test_what_it_tried_and_why_each_panel_is_where_it_is_are_kept_on_its_question(tmp_path, monkeypatch):
    p = project(tmp_path)
    f = scripted(tmp_path, monkeypatch, [
        PLAN,
        {"try": {"source": "model", "query": "all | materialization pr"}},                  # bare: its sections
        {"try": {"source": "sql", "query": "select id from item_list where materialization = 'nope'"}},   # empty
        {"try": {"source": "sql", "query": COUNT}},
        dashboard({"title": "How many", "source": "sql", "query": COUNT, "kind": "stat", "size": "s", "answers": 1,
                   "why": "the answer above the fold: one number"},
                  {"title": "Which", "source": "sql", "query": GOOD, "kind": "table", "size": "l"}),
        {"confirmed": "the answer first"}])
    got = pd.answer(Live(p), p, {"question": "how are my prs", "place": "new"})
    assert got["ok"]
    said = prompts(f)
    assert "shape slice" in said[2] and "| as table" in said[2]                  # the bare slice's members, as queries
    tried = {t["query"]: t for t in got["tried"]}
    assert tried["all | materialization pr"]["shape"] == "slice" and not tried["all | materialization pr"]["kept"]
    assert tried["select id from item_list where materialization = 'nope'"]["why"].startswith("empty")
    assert tried[COUNT]["kept"] and tried[COUNT]["why"] == "panel 1: question 1"
    assert tried[GOOD]["kept"] and tried[GOOD]["shape"] == "table" and tried[GOOD]["size"] == "3 rows"
    one, two = got["placed"]
    assert one == {"panel": "How many", "order": 1, "answers": "how many are open", "glance": 1,
                   "rule": "the answer above the fold: one number", "said": "1st, the answer above the fold: one number",
                   "first": True}
    assert two["answers"] == "which they are" and two["said"].startswith("2nd, ") and two["first"]
    # kept on the question's item, as events of it, and its state is still what its answer made it
    evs = p.events.query(n=None, item=got["of"])
    assert [e["data"]["query"] for e in evs if e["type"] == "ergostat.question.tried"] == [t["query"] for t in got["tried"]]
    assert [e["data"]["panel"] for e in evs if e["type"] == "ergostat.question.placed"] == ["How many", "Which"]
    q = its.one(p.events, p.model.spec, got["of"])
    assert q.state == "drafted" and q.fields["question"] == "how are my prs"    # (its own fields as they were)


def test_the_layout_rules_place_a_drafted_page_when_it_says_nothing():
    panels = [{"panel": "diagram", "title": "Its loop", "size": "l"}, {"panel": "table", "title": "Its runs", "size": "s"},
              {"panel": "table", "title": "Its steps", "size": "full"}, {"panel": "log", "title": "Its events", "size": "full"}]
    got = pd.placements(panels, {"glance": ["where it stops", "why"]})
    assert [x["said"] for x in got] == [
        "1st, the answer above the fold: a diagram first", "2nd, beside the drawing it explains: a table",
        "3rd, the detail: full width, after the answer and its evidence",
        "4th, the detail: full width, after the answer and its evidence"]
    assert [x["answers"] for x in got] == ["where it stops", "why", "", ""]
    assert [x["glance"] for x in got] == [1, 2, None, None]
    assert pd.first_screen(panels) == [True, True, False, False]        # 432 + 24 + 288 > 650: the third below the fold
    small = [{"panel": "stat", "size": "s"}] * 3 + [{"panel": "table", "size": "m"}] * 2
    assert pd.first_screen(small) == [True] * 5                          # 192 + 24 + 288: a row of stats and a row of tables
    assert pd.bare("all | goal x") and pd.bare("all | goal x | runs") and not pd.bare("all | goal x | as control")


def test_a_drafted_page_may_open_with_a_diagram_of_a_model_query(tmp_path):
    p = project(tmp_path)
    live = Live(p)
    got, line = pd.check_panel(live, p, {"title": "Its stocks and flows", "source": "model", "kind": "diagram",
                                         "query": "all | as dynamics", "size": "l"}, "", 3600, {})
    assert got == {"panel": "diagram", "title": "Its stocks and flows", "size": "l", "query": {"model": "all | as dynamics"}}
    no, why = pd.check_panel(live, p, {"title": "Not a drawing", "source": "model", "kind": "diagram",
                                       "query": "all | as table"}, "", 3600, {})
    assert no is None and "as dynamics, as control or as process" in why
    no, why = pd.check_panel(live, p, {"title": "SQL", "source": "sql", "kind": "diagram", "query": COUNT}, "", 3600, {})
    assert no is None and "not a kind it may choose" in why
