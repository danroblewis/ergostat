"""``$slice``: a page's address as its query (docs/proposals/model-algebra.md 12.6), a panel written ``$slice | …``, and
the check that a page's panels derive from its slice (12.8): every address in route_cases has a slice; ``$slice`` is
parsed on its own and evaluated first, never spliced; ``check`` names a page's panel that reads something else."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ergostat.modelquery import QueryError, from_address, parse
from ergostat.modelquery.slices import derivation, page_slice, slice_of, slice_of_address
from ergostat.spec import read

from .test_model_query import ask, chirp, parts  # noqa: F401  (the fixture)

ROOT = Path(__file__).resolve().parent
CASES = json.loads((ROOT / "fixtures" / "route_cases.json").read_text())


def test_every_address_in_the_route_cases_has_a_slice():
    for m in CASES["models"]:
        for path, expected, *_ in m["resolve"]:
            if expected is None or expected.get("name") == "query":   # (the Query page: a query of its own)
                continue
            got = slice_of(expected)
            assert got, (m["name"], path)
            parse(got)


@pytest.mark.parametrize("resolved, want", [
    ({"scope": "", "kind": "system", "name": ""}, "$system"),
    ({"scope": "", "kind": "dashboard", "name": "overview"}, "$system"),
    ({"scope": "tasks", "kind": "dashboard", "name": "goals"}, "tasks | goals"),
    ({"scope": "tasks", "kind": "dashboard", "name": "agents"}, "tasks | blocks"),
    ({"scope": "tasks", "kind": "goal", "name": "tasks-running-held"}, "tasks | goal tasks-running-held"),
    ({"scope": "", "kind": "agent", "name": "ops"}, "all | block ops"),
    ({"scope": "qa", "kind": "materialization", "name": "note"}, "qa | materialization note"),
    ({"scope": "qa", "kind": "item", "name": "note", "id": "factory/qa/note/7"}, "qa | item factory/qa/note/7"),
    ({"scope": "intake", "kind": "dashboard", "name": "intake.ticket", "materialization": "ticket"},
     "intake | materialization ticket"),
])
def test_an_address_is_its_page_s_slice(resolved, want):
    assert slice_of(resolved) == want


def test_from_address_resolves_a_page_to_its_slice(chirp):  # noqa: F811
    p, _ = chirp
    assert slice_of_address(p.model.spec, "/chirp/goals/pending-short") == "chirp | goal pending-short"
    assert from_address("/chirp/goals/pending-short", model=p.model) == "chirp | goal pending-short"
    assert from_address("/chirp/goals", model=p.model) == "chirp | goals"
    assert from_address("/chirp/diagrams?view=blocks", model=p.model) == "chirp | as control"   # (as it was)
    assert slice_of_address(p.model.spec, "/nothing/here") is None


def test_a_panel_written_from_slice_reads_its_page_s_slice(chirp):  # noqa: F811
    goal = {"system": "chirp", "slice": "/chirp/goals/pending-short"}
    assert parts(chirp, "$slice", goal) == parts(chirp, "chirp | goal pending-short")
    assert ask(chirp, "$slice | as control", goal)["nodes"] == ask(chirp, "chirp | goal pending-short | as control")["nodes"]
    goals = {"system": "chirp", "slice": "/chirp/goals"}
    assert parts(chirp, "$slice", goals) == parts(chirp, "chirp | goals")
    # (a query's text too, as the Query page would send it)
    assert parts(chirp, "$slice | stocks", {"slice": "all | goal pending-short"}) == \
        parts(chirp, "all | goal pending-short | stocks")


def test_slice_has_its_value_in_sub_queries_members_and_say(chirp):  # noqa: F811
    """21.10: the page's slice is bound everywhere in the query, not only at its start."""
    page = {"system": "chirp", "slice": "/chirp/goals"}
    assert parts(chirp, "$slice | in ($slice | goals)", page) == parts(chirp, "chirp | goals")
    assert parts(chirp, "all | in ($slice)", page) == parts(chirp, "chirp | goals")
    assert parts(chirp, "($slice; all | goals) | goals", page) == parts(chirp, "all | goals")
    got = ask(chirp, "$slice | say goals = count ($slice | goals) | as document", page)
    assert got["value"] == {"goals": len(parts(chirp, "chirp | goals"))}


def test_slice_is_never_spliced(chirp):  # noqa: F811
    """A value that would read differently spliced (a second step after a pipe) is its own query: the panel's steps
    follow its answer, and a slice that converts is refused."""
    with pytest.raises(QueryError, match="no conversion and no as"):
        ask(chirp, "$slice | as table", {"slice": "all | goals | items"})
    with pytest.raises(QueryError, match="names nothing"):
        ask(chirp, "$slice | as table", {"slice": "/nowhere/at/all"})
    with pytest.raises(QueryError):
        ask(chirp, "$slice | as table", {"system": "chirp"})


@pytest.mark.parametrize("text, page, verdict", [
    ("$slice | as control", "goal", "derived"),
    ("($slice; all | goal other) | as control", "goal", "union"),
    ("all | goal $goal | where kind = goal | show r, y | as series", "goal", "written out"),
    ("$system | goal $goal | as control", "goal", "written out"),
    ("all | where kind = block and scope = $system | as table", "agents", "written out"),
    ("$system | where kind = goal | show name | as table", "goals", "written out"),
    ("$system | as dynamics", "overview", "written out"),
    ("all | about $item | as series", "item", "off"),
    ("modelling | as dynamics", "overview", "off"),
    ("all | materialization ergostat.goal | moves | as graph", "goals", "off"),
])
def test_a_panel_s_derivation_from_its_page_s_slice(text, page, verdict):
    assert derivation(text, page)[0] == verdict, derivation(text, page)
    assert parse(page_slice(page))


def test_check_names_a_page_panel_off_its_slice(tmp_path):
    from .test_dashboards import MODEL
    text = MODEL + """\
  goal:
    page: goal
    panels:
      - {name: its loop, query: {model: "$slice | as control"}}
      - {name: its stock, query: {model: "all | goal $goal | stocks | as table"}}
      - {name: everything, query: {model: "all | as dynamics"}}
"""
    (tmp_path / "ergostat.yaml").write_text(text)
    _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    assert not [x for x in problems if x.level == "error"], problems
    off = [x for x in problems if x.code == "off-slice"]
    assert len(off) == 1 and "'everything'" in off[0].message and off[0].level == "note", off
