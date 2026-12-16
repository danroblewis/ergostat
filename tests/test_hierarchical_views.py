"""A system's view is about that system (docs/proposals/hierarchical-views.md, the owner's decisions of 2026-12-01): a
system with parts of its own opens no child of itself; one with nothing of its own is seen through to its lone child;
a goal a subsystem keeps to itself stays on its own system's goal table and attention, and reaches its parent only
when the parent's own definition of correct depends on it (an edge brings it there). On a copy of examples/aws-sim with
modelling (AI off), a drafted ``sessions`` chain, a system ``review`` within it, and the owner's own top-level stock and
goal (tests/fixtures/hierarchy); and on Story 1 (``tasks`` within ``chirp``, the top level and ``chirp`` defining
nothing)."""

from __future__ import annotations

import json
import re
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
    # (its $slice, the page's own query, written out in the page's words: what the page's address resolves to)
    from ergostat.modelquery.slices import page_slice
    return re.sub(r"\$slice\b", page_slice(dashboard), got[0])


@pytest.fixture
def sim(tmp_path):
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp(dir=tmp_path)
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
    assert transparent(spec, None)                                                # ... collectors and materializations only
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
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp(dir=tmp_path)
    d = build(tmp_path / "sim")
    y = d / "ergostat.yaml"
    # the top level's own goal on what sessions holds: its definition of correct depends on sessions' running count
    y.write_text(y.read_text() + '  sessions-few:\n    stock: sessions-running\n    hold: "<= 4"\n')
    p = Project(mdl.load(d))
    readings(p)
    assert "sessions-few" in names(p, panel("overview", "goals"))
    att = table(ask(p, "$system | attention | where group = stuck | show what, system | as table", {"system": ""}))
    assert ("goal sessions-few", "") in {(r["what"], r["system"]) for r in att}


def test_the_materializations_at_a_glance_are_the_systems_own_with_no_hand_patch(sim):
    q = panel("overview", "work")
    assert "drop where name = session" not in json.dumps(DESIGN)
    top = names(sim, q.replace("| where objects ", ""))
    assert top == []                     # ergostat's own (session is the sessions' materialization: internal) left out
    every = names(sim, "(all; ergostat) | where kind = materialization | show name | as table")
    assert "session" in every and any(n.startswith("ergostat.") for n in every)
    assert names(sim, q.replace("| where objects ", ""), "review") == []


def test_story1_top_level_and_chirp_are_seen_through_to_tasks(tmp_path):
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp(dir=tmp_path)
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


# ---- phase 2: one meaning of "this system": the start is the system's view

KINDS = {"stocks": "stock", "flows": "flow", "auxiliaries": "auxiliary", "goals": "goal", "materializations": "materialization"}


def contains(spec, system: str) -> set[str]:
    """What explain --contains says the system holds (through a system with nothing of its own to its lone child),
    and a box for each of its direct children: the start's parts, worked out here from scope() alone."""
    from ergostat.spec.scope import scope
    sc = scope(spec)
    through = seen_through(spec, system or None)
    out = {f"{KINDS[k]}.{r['name']}" for s in (system, *through) for k, rows in sc[s]["contains"].items()
           if k in KINDS for r in rows}
    out |= {f"system.{c}" for s in (system, *through) for c in sc[s]["systems"] if c not in through}
    from ergostat.modelquery.select import inside_own
    from ergostat.modelquery.slices import own_thing
    if not inside_own(spec, system or None):      # (ergostat's own, the system ergostat, left out: 2026-12-16)
        out = {x for x in out if not (x.startswith("system.") and own_thing_system(spec, x[7:]))
               and not (x.startswith("materialization.") and own_thing(spec, "materialization", x[16:]))}
    return out


def own_thing_system(spec, name: str) -> bool:
    from ergostat.fold import upkeep
    return any(upkeep(spec, s) for s in spec.chain(name))


def started(p, system: str) -> set[str]:
    got = table(ask(p, "$system | where kind in (stock, flow, auxiliary, goal, materialization, system) | as table",
                    {"system": system}))
    return {r["id"] for r in got}


@pytest.mark.parametrize("which", ["sim", "story1", "example"])
def test_the_start_of_every_system_is_what_it_contains_and_a_box_for_each_child(tmp_path, which):
    import shutil
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp(dir=tmp_path)
    if which == "sim":
        d = build(tmp_path / "sim")
    elif which == "story1":
        d = tmp_path / "story1"
        shutil.copytree(ROOT / "tests" / "fixtures" / "story1", d, ignore=shutil.ignore_patterns("*.py"))
    else:
        d = tmp_path / "example"
        d.mkdir()
        (d / "ergostat.yaml").write_text((ROOT / "examples" / "aws-sim" / "ergostat.example.yaml").read_text()
                                         .replace("ai: true", "ai: false").split("\n  route-ticket:")[0] + "\n")
    p = Project(mdl.load(d))
    spec = p.model.spec
    for system in ("", *spec.systems):
        assert started(p, system) == contains(spec, system), system
    if which == "sim":
        assert "stock.sessions-running" not in started(p, "") and "system.sessions" in started(p, "")


def test_a_childs_row_says_its_goals_quietly_and_what_it_hides(sim):
    rows = {r["name"]: r for r in table(ask(sim, panel("overview", "inside"), {"system": ""}))}
    assert set(rows) == {"sessions"}                 # (modelling: ergostat's own, left out of $system, 2026-12-16)
    s = rows["sessions"]
    assert s["goals inside"] == "2 goals stuck inside: reviews-waiting-held, sessions-running-held"
    assert s["inside"] == "inside: 2 stocks, 4 flows, 3 goals, 1 subsystem"
    assert names(sim, "$system | where kind = system | show name | as table", "sessions") == ["review"]
    got = table(ask(sim, "$system | where kind = system | show state, stuck | as table", {"system": ""}))
    assert {r["id"]: r["state"] for r in got}["system.sessions"] == "stuck"


def test_the_top_levels_blocks_rows_and_process_are_its_own(sim):
    got = ask(sim, "$system | as control", {"system": ""})
    assert [r["goal"] for r in got["rows"]] == ["backlog-low"]
    every = ask(sim, "(all; ergostat) | as control", {"system": ""})
    assert {r["goal"] for r in every["rows"]} >= {"backlog-low", "sessions-running-held", "model-fits"}
    inner = ask(sim, "$system | as control", {"system": "sessions"})
    assert sorted(r["goal"] for r in inner["rows"]) == ["sessions-failing-low", "sessions-running-held"]
    from ergostat.process import view_kinds
    spec = sim.model.spec
    assert not [k for k in view_kinds(spec, None) if k.startswith("ergostat.")]
    assert "session" in view_kinds(spec, "sessions") and "session" not in view_kinds(spec, None)


def test_check_says_once_that_an_owners_panel_starting_with_a_system_now_reads_its_view(tmp_path):
    d = build(tmp_path / "sim")
    y = d / "ergostat.yaml"
    y.write_text(y.read_text() + DASHBOARD)
    _, problems = read(y)
    said = [x for x in problems if x.code == "system-start-view"]
    assert len(said) == 1 and said[0].level == "finding" and said[0].message.startswith("2 panels start with a system")
    assert "all | where in NAME" in said[0].message


DASHBOARD = """
dashboards:
  mine:
    panels:
      - {panel: table, query: {model: "$system | where kind = goal | as table"}}
      - {panel: table, query: {model: "review | where kind = stock | as table"}}
      - {panel: table, query: {model: "all | where kind = goal and in $system | as table"}}
"""


# ---- phase 3: the box says how its system is doing

def boxes(p, view="graph", q=None):
    from ergostat.web.server import Live, api
    g = api(Live(p), view, q or {})
    return {n["label"]: n for n in g["nodes"] if n.get("kind") == "system" or n.get("role") == "subsystem"}


def test_a_closed_box_says_its_measures_and_its_goals_quietly_never_the_parent_failing(sim):
    from ergostat.web.server import Live, api
    g = api(Live(sim), "graph", {"view": ["dynamics"]})
    got = {n["label"]: n for n in g["nodes"] if n.get("kind") == "system"}
    s = got["sessions"]
    # (what its goals hold, its own first: the goals with a loop drawn; each with its value and its points)
    assert [(m["label"], m["value"], m["goal"]) for m in s["measures"]] == [
        ("sessions-running", "10", "sessions-running-held"), ("reviews-waiting", "5", "reviews-waiting-held")]
    assert all(len(m["points"]) >= 2 for m in s["measures"])
    assert s["inside"] == "2 goals stuck inside: reviews-waiting-held, sessions-running-held"
    assert s["status"] is None                              # stuck inside, and nothing at the top level depends on it
    m = got["modelling"]
    assert m["upkeep"] and m["measures"] == [] and m["inside"] == "5 unmeasured inside"   # upkeep: no measures of itself


def test_a_box_is_drawn_stuck_when_the_parent_depends_on_a_goal_stuck_inside(tmp_path):
    from ergostat.web.server import Live, api
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp(dir=tmp_path)
    d = build(tmp_path / "sim")
    y = d / "ergostat.yaml"
    # a top-level block that reads sessions' goal: the top level's work depends on it, so an edge brings it in
    y.write_text(y.read_text().replace("\nblocks:", "\nblocks:\n  escalate: {type: program, run: echo 1, every: 1h, "
                                       "in: goal.sessions-running-held, description: pages the owner}", 1))
    _, problems = read(y)
    assert not [x for x in problems if x.level == "error"], problems
    p = Project(mdl.load(d))
    readings(p)
    g = api(Live(p), "graph", {"view": ["dynamics"]})
    s = next(n for n in g["nodes"] if n.get("kind") == "system" and n["label"] == "sessions")
    assert s["status"] == "stuck"                  # the goal the top level depends on is stuck: its outline heavy
    assert "sessions-running-held" in names(p, panel("overview", "goals"))       # and a row of the top level's goals
    assert "reviews-waiting-held" not in names(p, panel("overview", "goals"))


def test_show_names_a_goal_inside_and_a_goal_outside_is_an_error(tmp_path):
    from ergostat.web.server import Live, api
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp(dir=tmp_path)
    d = build(tmp_path / "sim")
    y = d / "ergostat.yaml"
    text = y.read_text()
    y.write_text(text.replace("  review:\n    within: sessions\n",
                              "  review:\n    within: sessions\n    show: [goal.reviews-waiting-held]\n"))
    spec, problems = read(y)
    assert not [x for x in problems if x.level == "error"], problems
    p = Project(mdl.load(d))
    readings(p)
    g = api(Live(p), "graph", {"view": ["dynamics"], "open": ["sessions"]})
    r = next(n for n in g["nodes"] if n.get("kind") == "system" and n["label"] == "review")
    assert [(m["label"], m["goal"], m["setpoint"]) for m in r["measures"]] == [("reviews-waiting", "reviews-waiting-held",
                                                                                "<= 2")]
    assert "reviews-waiting-held" not in names(p, panel("overview", "goals"), "sessions")   # (no row in the parent's table)
    y.write_text(text.replace("  review:\n    within: sessions\n", "  review:\n    within: sessions\n"
                              "    show: [goal.backlog-low]\n"))
    _, problems = read(y)
    bad = [x for x in problems if x.code == "show-outside"]
    assert bad and bad[0].level == "error" and "goal backlog-low is not inside review" in bad[0].message


def test_the_model_may_declare_a_template_instances_system_to_give_it_show(tmp_path):
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp(dir=tmp_path)
    d = build(tmp_path / "sim")
    y = d / "ergostat.yaml"
    y.write_text(y.read_text().replace("systems:\n  sessions:\n", "systems:\n  modelling:\n    description: mine\n"
                                       "    show: [goal.model-fits]\n  sessions:\n", 1))
    spec, problems = read(y)
    assert not [x for x in problems if x.level == "error"], problems
    assert [str(r) for r in spec.show["modelling"]] == ["goal.model-fits"] and spec.systems["modelling"] == "mine"


# ---- needs: a system declares which goals inside it its own idea of working depends on (the owner, 2026-12-01)

def shop(tmp_path, needs: str = "[goal.reviews-waiting-held]", stuck: bool = True):
    """The fixture with ``sessions`` within a system ``shop`` of its own (a stock ``orders``), ``shop`` needing ``needs``
    (review's goal: two levels down); its readings made (``stuck``: review's and sessions' goals stuck, else met)."""
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp(dir=tmp_path)
    d = build(tmp_path / "sim")
    y = d / "ergostat.yaml"
    text = y.read_text().replace("systems:\n  sessions:\n", "systems:\n  shop:\n    description: the shop\n"
                                 f"    needs: {needs}\n  sessions:\n    within: shop\n", 1)
    y.write_text(text.replace("stocks:\n", "stocks:\n  orders:\n    unit: orders\n    system: shop\n"
                              "    description: orders open\n    sensor: {manual: true}\n", 1))
    _, problems = read(y)
    assert not [x for x in problems if x.level == "error"], problems
    p = Project(mdl.load(d))
    readings(p, stuck)
    return p


def status(p, system: str | None, box: str):
    from ergostat.web.server import Live, api
    g = api(Live(p), "graph", {"view": ["dynamics"], **({"system": [system]} if system else {})})
    return next(n for n in g["nodes"] if n.get("kind") == "system" and n["label"] == box)["status"]


ATT = "$system | attention | where group = stuck | show what, system, from | as table"


def test_a_goal_a_system_needs_is_its_own_while_stuck_two_levels_down_and_nowhere_between(tmp_path):
    p = shop(tmp_path)
    goals = panel("overview", "goals")
    # shop needs review's goal, two levels down: a row of its goal table, marked with where it is, and in its attention
    rows = {r["name"]: r for r in table(ask(p, goals.replace("show name,", "show name, from,"), {"system": "shop"}))}
    assert set(rows) == {"reviews-waiting-held"} and rows["reviews-waiting-held"]["from"] == "review"
    assert [(r["what"], r["system"], r["from"]) for r in table(ask(p, ATT, {"system": "shop"}))] == [
        ("goal reviews-waiting-held", "review", "review")]
    assert len(table(ask(p, ATT, {"system": "shop"}))) == 1                   # its stuck count: this one
    assert status(p, "shop", "sessions") == "stuck"                            # the box it is inside: heavy
    # sessions, between them, does not need it: on its pages only its own (review's goal stays on review's)
    assert sorted(names(p, goals, "sessions")) == ["sessions-failing-low", "sessions-running-held"]
    assert [r["what"] for r in table(ask(p, ATT, {"system": "sessions"}))] == ["goal sessions-running-held"]
    assert status(p, "sessions", "review") is None
    # nor further up: the top level needs nothing, so shop's box there is quiet, never failing
    assert names(p, goals) == ["backlog-low"] and table(ask(p, ATT, {"system": ""})) == []
    assert status(p, None, "shop") is None
    got = table(ask(p, "$system | where kind = system | show name, needs | as table", {"system": ""}))
    assert {r["name"]: r["needs"] for r in got}["shop"] == ["goal.reviews-waiting-held"]


def test_a_stuck_goal_inside_that_is_not_needed_stays_on_its_own_pages(tmp_path):
    p = shop(tmp_path)
    assert "sessions-running-held" not in names(p, panel("overview", "goals"), "shop")   # stuck, inside, not needed
    assert "goal sessions-running-held" not in {r["what"] for r in table(ask(p, ATT, {"system": "shop"}))}


def test_a_needed_goal_that_is_met_is_not_shown_up_there(tmp_path):
    p = shop(tmp_path, stuck=False)
    assert names(p, panel("overview", "goals"), "shop") == []
    assert names(p, panel("overview", "goals"), "review") == ["reviews-waiting-held"]     # on its own pages, met
    assert table(ask(p, ATT, {"system": "shop"})) == []
    assert status(p, "shop", "sessions") is None
    assert [r["goal"] for r in ask(p, "$system | as control", {"system": "shop"})["rows"]] == []


def test_a_goal_reaches_each_ancestor_that_needs_it_directly(tmp_path):
    p = shop(tmp_path, needs="[goal.reviews-waiting-held, goal.sessions-running-held]")
    assert sorted(names(p, panel("overview", "goals"), "shop")) == ["reviews-waiting-held", "sessions-running-held"]
    assert sorted(names(p, panel("overview", "goals"), "sessions")) == ["sessions-failing-low", "sessions-running-held"]


def test_needs_names_goals_inside_the_system(tmp_path):
    d = build(tmp_path / "sim")
    y = d / "ergostat.yaml"
    text = y.read_text()

    def needing(goal: str) -> list:
        y.write_text(text.replace("  review:\n    within: sessions\n",
                                  f"  review:\n    within: sessions\n    needs: [goal.{goal}]\n"))
        return read(y)[1]
    bad = [x for x in needing("sessions-running-held") if x.code == "needs-outside"]
    assert bad and bad[0].level == "error" and \
        "goal sessions-running-held is not inside review (it is in sessions)" in bad[0].message
    assert "(it is at the top level)" in next(x for x in needing("backlog-low") if x.code == "needs-outside").message
    problems = needing("reviews-waiting-held")
    own = [x for x in problems if x.code == "needs-own"]
    assert own and own[0].level == "finding" and not [x for x in problems if x.level == "error"]
    assert any(x.level == "error" and ".needs:" in x.message for x in needing("nope"))


def test_check_and_explain_say_what_a_system_needs(tmp_path, capsys):
    from ergostat.spec.explain import explain
    from ergostat.spec.scope import lines
    p = shop(tmp_path)
    spec = p.model.spec
    assert "  Needs: goal reviews-waiting-held (in review), shown here while it is stuck." in \
        explain(spec, "system.shop", p).splitlines()
    assert ("Ancillary goal reviews-waiting-held (defined in review): shop needs goal reviews-waiting-held (review)"
            in "\n".join(lines(spec, "shop")))
    from ergostat.cli.spec_cmds import check_yaml
    import argparse
    check_yaml(argparse.Namespace(json=False, no_coherence=True), tmp_path / "sim" / "ergostat.yaml")
    assert "What each system needs: shop needs goal.reviews-waiting-held (in review)" in capsys.readouterr().out
