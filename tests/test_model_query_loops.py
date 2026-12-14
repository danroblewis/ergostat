"""The model query's ``loops`` step (round 3 of docs/roadmap/panels-consolidation.md): the feedback loops through the
parts selected, a row each, tagged and counted as the Dynamics diagram draws them; the control loops are the goals
(``where kind = goal``). What the feedback-loops and control-loops kinds listed beside the Diagrams page's diagram."""

from __future__ import annotations

import pytest

from ergostat.modelquery import QueryError
from tests.test_model_query import ask, chirp, loop  # noqa: F401  (the fixtures)


def table(got) -> list[dict]:
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=True)) for r in got["rows"]]


def test_loops_are_the_dynamics_diagrams_tagged_and_counted_alike(chirp):  # noqa: F811
    drawn = ask(chirp, "all | as dynamics")
    rows = table(ask(chirp, "all | loops | as table"))
    assert rows and {r["name"] for r in rows} == {c["name"] for c in drawn["causalLoops"]}
    tags = {c["name"]: c["label"] for c in drawn["causalLoops"]}
    assert all(r["loop"] == tags[r["name"]] for r in rows)
    named = sum(r["drawn"] == "named" for r in rows)
    assert {"named": named, "minor": len(rows) - named} == drawn["loopCount"]
    assert all(r["polarity"] in ("R", "B", "?") and r["parts"] for r in rows)
    assert [r["drawn"] for r in rows] == sorted((r["drawn"] for r in rows), key=lambda d: d == "minor")


def test_loops_are_those_through_the_parts_selected(chirp):  # noqa: F811
    every = table(ask(chirp, "all | loops | as table"))
    one = every[0]
    got = table(ask(chirp, f"all | loop {one['loop']} | loops | as table"))
    assert one["name"] in {r["name"] for r in got}
    assert table(ask(chirp, "modelling | budget ai-daily | loops | as table")) == []
    cls = {c["name"]: c["class"] for c in ask(chirp, "all | loops | as table")["columns"]}
    assert set(cls.values()) == {"computed"}


def test_loops_follows_parts_not_rows(chirp):  # noqa: F811
    with pytest.raises(QueryError, match="loops follows parts"):
        ask(chirp, "all | materialization task | states | loops | as table")


def test_control_loops_are_the_goals_with_their_words(loop):  # noqa: F811
    rows = table(ask(loop, "all | where kind = goal | show name, state, keeps, r | as table"))
    assert [r["name"] for r in rows] == ["keep-full"] and rows[0]["r"] and rows[0]["keeps"]
