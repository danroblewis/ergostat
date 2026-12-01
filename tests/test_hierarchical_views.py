"""A system's view is about that system (docs/proposals/hierarchical-views.md, the owner's decisions of 2026-12-01): a
system with parts of its own opens no child of itself; one with nothing of its own is seen through to its lone child;
a goal a subsystem keeps to itself stays on its own system's goal table and attention, and reaches its parent only
when the parent's own definition of correct depends on it (an edge brings it there). On a copy of examples/aws-sim with
modelling (AI off), a drafted ``sessions`` chain, a system ``review`` within it, and the owner's own top-level stock and
goal (tests/fixtures/hierarchy); and on Story 1 (``tasks`` within ``chirp``, the top level and ``chirp`` defining
nothing)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.fold import default_open
from ergostat.spec import read
from ergostat.spec.scope import seen_through, transparent
from ergostat.store import Project
from tests.fixtures.hierarchy.build import build, readings
from tests.test_model_query_snapshot import ask, table

ROOT = Path(__file__).resolve().parents[1]
DESIGN = json.loads((ROOT / "ergostat" / "web" / "ui" / "src" / "lib" / "designs" / "current.json").read_text())


def panel(dashboard: str, pid: str) -> str:
    """A default panel's model query, by its dashboard's name and its id (current.json)."""
    def walk(x):
        if isinstance(x, dict):
            if x.get("id") == pid and isinstance(x.get("query"), dict):
                yield x["query"]["model"]
            if x.get("id") == pid and isinstance(x.get("model"), str):
                yield x["model"]
            for v in x.values():
                yield from walk(v)
        elif isinstance(x, list):
            for v in x:
                yield from walk(v)
    got = list(walk(DESIGN["pages"][dashboard]))
    assert got, (dashboard, pid)
    return got[0]


@pytest.fixture
def sim(tmp_path):
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp()
    p = Project(mdl.load(build(tmp_path / "sim")))
    readings(p)
    return p


def names(p, text, system=""):
    return [r["name"] for r in table(ask(p, text, {"system": system}))]


def test_a_top_level_with_its_own_parts_opens_no_child_and_one_with_nothing_opens_its_lone_child(tmp_path):
    d = build(tmp_path / "sim")
    spec, problems = read(d / "ergostat.yaml")
    assert not [x for x in problems if x.level == "error"], problems
    assert not transparent(spec, None) and default_open(spec, None) == set()     # backlog is the owner's: sessions boxed
    assert not transparent(spec, "sessions") and default_open(spec, "sessions") == set()   # review boxed beside its parts
    bare = d / "bare.yaml"
    text = (d / "ergostat.yaml").read_text()
    cut = text.index("  backlog:\n    unit: items")
    text = text[:cut] + text[text.index("  sessions-running:\n"):]                 # the top level's stock taken out ...
    text = text.replace("  backlog-done:\n    from: backlog\n    description: the owner's backlog worked off\n", "")
    text = text.replace('  backlog-low:\n    stock: backlog\n    hold: "<= 20"\n    description: the owner\'s backlog at most 20\n', "")
    bare.write_text(text)
    spec, problems = read(bare)
    assert not [x for x in problems if x.level == "error"], problems
    assert transparent(spec, None)                                                # ... collectors and projections only
    assert default_open(spec, None) == {"sessions"} and seen_through(spec, None) == ["sessions"]


def test_the_top_levels_goals_are_its_own_and_a_subsystems_stay_on_its_pages(sim):
    goals = panel("overview", "goals")
    top = names(sim, goals)
    assert top == ["backlog-low"]                         # neither sessions' (one stuck) nor modelling's, nor review's
    assert sorted(names(sim, goals, "sessions")) == ["sessions-failing-low", "sessions-running-held"]
    assert names(sim, goals, "review") == ["reviews-waiting-held"]
    att = "$system | attention | where group = stuck | show what, system | as table"
    assert table(ask(sim, att, {"system": ""})) == []      # stuck below, and nothing here depends on it
    assert [(r["what"], r["system"]) for r in table(ask(sim, att, {"system": "sessions"}))] == [
        ("goal sessions-running-held", "sessions")]       # review's stuck goal two levels down stays on review's pages
    assert [r["what"] for r in table(ask(sim, att, {"system": "review"}))] == ["goal reviews-waiting-held"]
    every = {r["what"] for r in table(ask(sim, "all | attention | where group = stuck | as table"))}
    assert every == {"goal sessions-running-held", "goal reviews-waiting-held"}   # all is everything


def test_a_goal_the_parent_depends_on_crosses_into_its_goal_table_and_attention(tmp_path):
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp()
    d = build(tmp_path / "sim")
    y = d / "ergostat.yaml"
    # the top level's own goal on what sessions holds: its definition of correct depends on sessions' running count
    y.write_text(y.read_text() + '  sessions-few:\n    stock: sessions-running\n    hold: "<= 4"\n')
    p = Project(mdl.load(d))
    readings(p)
    assert "sessions-few" in names(p, panel("overview", "goals"))
    att = table(ask(p, "$system | attention | where group = stuck | show what, system | as table", {"system": ""}))
    assert ("goal sessions-few", "") in {(r["what"], r["system"]) for r in att}


def test_the_projections_at_a_glance_are_the_systems_own_with_no_hand_patch(sim):
    q = panel("overview", "work")
    assert "drop where name = session" not in json.dumps(DESIGN)
    top = names(sim, q.replace("| where objects ", ""))
    assert top == []                     # ergostat's own (session is the sessions' projection: internal) left out
    every = names(sim, "all | where kind = projection | show name | as table")
    assert "session" in every and any(n.startswith("ergostat.") for n in every)
    assert names(sim, q.replace("| where objects ", ""), "review") == []


def test_story1_top_level_and_chirp_are_seen_through_to_tasks(tmp_path):
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp()
    spec, _ = read(ROOT / "tests" / "fixtures" / "story1" / "ergostat.yaml")
    assert seen_through(spec, None) == ["chirp", "tasks"] and seen_through(spec, "chirp") == ["tasks"]
    assert default_open(spec, None) == {"chirp", "tasks"}
    import shutil
    d = tmp_path / "story1"
    shutil.copytree(ROOT / "tests" / "fixtures" / "story1", d, ignore=shutil.ignore_patterns("*.py"))
    p = Project(mdl.load(d))
    goals = panel("overview", "goals")
    want = ["tasks-provisioning-held", "tasks-running-on-time"]
    for system in ("", "chirp", "tasks"):
        assert sorted(names(p, goals, system)) == want, system
