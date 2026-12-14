"""The questions a page's base query offers by its kind (modelquery/candidates.py, solver v3): the kind read from the
base and its ``$slice`` written out, each kind's questions in the plan, each a query the analyser accepts with its
component and the line it answers, a head per kind of one thing, a perspective's rows with its own questions alone,
and the purposes that tell two pages of one base apart."""

from __future__ import annotations

import time

from ergostat.modelquery.answer import answer
from ergostat.modelquery.candidates import RULES, candidates, kind_of
from ergostat.modelquery.complete import problem


def ask(w, text: str, bare=False, values=None) -> dict:
    return answer(w.live, w.p, text, {**w.values, **(values or {})}, w.since, w.until, 60, time.monotonic() + 60, bare=bare)


def test_the_kind_is_read_from_the_base_and_its_slice():
    assert kind_of("$slice", "$system")[0] == "system"
    assert kind_of("$slice", "$system | goals")[0] == "goals"
    assert kind_of("$slice", "$system | blocks")[0] == "blocks"
    assert kind_of("$slice", "all | goal x")[0] == "goal"
    assert kind_of("$slice", "all | item 10")[0] == "item"
    assert kind_of("all | block $agent", None)[0] == "block"
    assert kind_of("($slice; all | materialization p) | materialization p", "$system")[0] == "materialization"
    assert kind_of("$slice | since $looked | happened", "$system") == ("since", 0)
    assert kind_of("$slice | focus on ($slice | goals stuck)", "$system") == ("focus", 0)


def test_a_list_page_offers_its_lists_questions_of_its_slice():
    got = candidates(None, "($slice; all | materialization ergostat.goal) | materialization ergostat.goal", "$system | goals")
    assert got["kind"] == "materialization"
    ids = [c["id"] for c in got["candidates"]]
    assert "attention" in ids and "moves" in ids
    assert next(c for c in got["candidates"] if c["id"] == "attention")["query"].startswith("$slice | attention")


def test_the_decisions_materialization_offers_what_waits():
    got = candidates(None, "all | materialization ergostat.inbox", None)
    assert any(c["panel"] == "decisions" for c in got["candidates"])


def test_each_kind_has_bounded_questions_each_with_its_line_and_component():
    for kind, rules in RULES.items():
        assert 1 <= len(rules) <= 24, kind
        for r in rules:
            assert r["says"].endswith("?"), (kind, r["id"])
            assert r["panel"] and r["steps"], (kind, r["id"])
            assert set(r["purpose"]) <= {"now", "structure"}


def test_a_system_and_a_goal_are_offered_their_questions_in_the_plan(story1):
    got = ask(story1, "all", bare="plan")
    assert got["kind"] == "system"
    assert len(got["candidates"]) >= 10
    for c in got["candidates"]:
        assert c["query"].startswith("all | ") and c["says"] and c["panel"]
    purposes = [set(c["purpose"]) for c in got["candidates"]]
    assert {"now"} in purposes and {"structure"} in purposes, "two pages of one base told apart by what they are for"
    goal = ask(story1, "all | goal tasks-running-held", bare="plan")
    assert goal["kind"] == "goal"
    head = [c for c in goal["candidates"] if c.get("head")]
    assert len(head) == 1 and head[0]["query"].endswith("as document")


def test_every_offered_question_is_one_the_analyser_accepts(story1):
    for text in ("all", "all | goal tasks-running-held"):
        for c in ask(story1, text, bare="plan")["candidates"]:
            assert problem(story1.p.model, c["query"]) is None, c["query"]


def test_a_perspective_is_offered_its_own_questions_alone(story1):
    got = ask(story1, "all | progress", bare="plan")
    assert got["plan"] is True and got["kind"] == "progress"
    assert got["sections"] == [], "a perspective's rows: never its slice's sections"
    assert [c["id"] for c in got["candidates"]][:1] == ["each"]
