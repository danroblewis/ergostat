"""The migration's rewrite rules (docs/proposals/model-algebra.md 7.5, 16), one before-and-after a rule, and the
spelling back to today's words the corpus's adapter uses. No engine is asked."""

from __future__ import annotations

import pytest

from .spelling import Unsupported, downgrade, migrate, rewrite, split

REWRITES = [
    ("all | where kind = goal | as control", "all | goals | as control"),
    ("all | where kind in (stock, flow) | as table", "all | stocks, flows | as table"),
    ("all | where kind = goal and state = stuck | as control", "all | goals stuck | as control"),
    ("all | where kind = goal and state in (stuck, correcting) | show name | as table",
     "all | goals stuck, correcting | show name | as table"),
    ("all | where kind = block and rung = ai and failing | as table", "all | blocks ai failing | as table"),
    ("all | where kind = materialization and not internal | as table", "all | materializations not internal | as table"),
    ("all | where kind = block and scope = $system | as table", "all | blocks in $system | as table"),
    ("all | where kind = block and daemon | sort name | as table", "all | blocks daemon | sort name | as table"),
    ("all | where kind = block and exception ~ 'behind*' | as table",
     "all | blocks | where exception ~ 'behind*' | as table"),
    ("all | where kind = goal and name = events-explained | show state | as document",
     "all | goal events-explained | show state | as document"),
    ("all | where kind = block and name = $agent | runs | as table", "all | block $agent | runs | as table"),
    ("all | where kind = stock and name = tasks-pending | as table", "all | keep stock.tasks-pending | as table"),
    ("all | where id = $row | moves | as graph", "all | keep $row | moves | as graph"),
    ("all | where in tasks | as table", "all | system tasks | as table"),
    ("$system | drop where internal | as dynamics", "$system | drop internal | as dynamics"),
    ("all | drop where kind = flow | as dynamics", "all | drop flows | as dynamics"),
    ("$system | loops | as table", "$system | feedback | as table"),
    ("all | keep stock.tasks-running | loops | as control", "all | loops through stock.tasks-running | as control"),
    ("all | goal X | loops | as control", "all | loops through (all | goal X) | as control"),
    # the singular hands its focus a reading or a one-row answer (7.2), or a step that reads only the focus
    ("all | goal $goal | where kind = goal | show state | as document", "all | goal $goal | show state | as document"),
    ("all | goal $goal | where kind = goal | steps | as table", "all | goal $goal | steps | as table"),
    ("all | goal $goal | where kind = goal | items | as table", "all | goal $goal | goals | items | as table"),
    ("all | goal $goal | where kind = goal | show state | as table", "all | goal $goal | goals | show state | as table"),
    # left: a singular before as table would answer its whole submodel (the corpus's 5 saved tables)
    ("all | where kind = goal and name = events-explained | as table",
     "all | where kind = goal and name = events-explained | as table"),
    ("all | where kind = materialization and name = $materialization | show name | as table",
     "all | where kind = materialization and name = $materialization | show name | as table"),
    ("all | where kind = goal and name = x | events | as log", "all | where kind = goal and name = x | events | as log"),
    ("all | where kind = goal and name = x | as control", "all | where kind = goal and name = x | as control"),
    # a where on rows stays
    ("all | materialization task | items | where kind = goal | as table", "all | materialization task | items | where kind = goal | as table"),
    ("all | materialization task | items | where state = running | as table",
     "all | materialization task | items | where state = running | as table"),
]


@pytest.mark.parametrize("old, new", REWRITES, ids=[o for o, _ in REWRITES])
def test_a_rewrite_rule(old, new):
    assert rewrite(old)[0] == new


def test_what_is_left_says_why():
    got = migrate("all | where kind = goal and name = events-explained | as table")
    assert not got.changed and got.new == got.old and "whole submodel" in got.left[0]


def test_the_goldens_hold_the_rewrite_as_the_migration_writes_it():
    """The corpus's goldens and the migration agree (one implementation: ergostat/modelquery/migrate.py)."""
    from . import goldens as G
    for name in ("saved", "querying"):
        for e in G.load(name):
            assert rewrite(e["query"]) == (e["rewrite"], e["rules"]), e["query"]


DOWN = [
    ("all | goals stuck | as control", "all | where kind = goal and state = stuck | as control"),
    ("all | blocks ai failing | as table", "all | where kind = block and rung = ai and failing | as table"),
    ("all | goals stuck, correcting | as table", "all | where kind = goal and state in (stuck, correcting) | as table"),
    ("all | blocks not ai | as table", "all | where kind = block and not (rung = ai) | as table"),
    ("all | blocks in $system | as table", "all | where kind = block and scope = $system | as table"),
    ("all | drop internal | as table", "all | drop where internal | as table"),
    ("all | drop goals met | as table", "all | drop where kind = goal and state = met | as table"),
    ("all | system tasks | as table", "all | where in tasks | as table"),
]


@pytest.mark.parametrize("new, old", DOWN, ids=[n for n, _ in DOWN])
def test_spelled_back(new, old):
    assert downgrade(new) == old


@pytest.mark.parametrize("new", [
    "(tasks; modelling) | as control", "all | goals | (stuck; met) | as table", "all | in (all | system tasks) | as table",
    "all | goal in (all | goals stuck) | as control", "all | loops through stock.x | as control",
    "all | events | during 1h | as log", "all | as of 2026-12-02 | goals | as table", "all | goal X | as (control; table)",
    "all | unexplained | events | as log", "all | block stopper | as table", "all | goal X"])
def test_what_today_cannot_say(new):
    with pytest.raises(Unsupported):
        downgrade(new)


def test_split_keeps_brackets_and_quotes():
    assert split("all | goal in (all | goals | first 2) | where name ~ 'a|b' | as table") == [
        "all", "goal in (all | goals | first 2)", "where name ~ 'a|b'", "as table"]
