"""The model's goals and agents are objects (SPEC §8, *A goal is an object*; §9.1, *An agent is an object*):
``ergostat.goal`` and ``ergostat.agent``, folded from the events the engine writes already (a goal's crossings, an
agent's runs, the model's own changes), never an event more; and the engine's faults and the model's refused reloads,
``ergostat.fault`` and ``ergostat.reload``, from their own events."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ergostat import faults, history
from ergostat import model as mdl
from ergostat import reload as rl
from ergostat.spec import items as its
from ergostat.spec import modelitems
from ergostat.store import Project

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def p(tmp_path):
    d = tmp_path / "first-loop"
    shutil.copytree(ROOT / "tests" / "fixtures" / "first-loop", d, ignore=shutil.ignore_patterns("run", "__pycache__", "inbox"))
    return Project(mdl.load(d))


def objects(p, kind):
    n, _, got = its.in_states(p.events, p.model.spec, kind, items=True)
    return {i.id.split("/", 1)[1]: i for i in got}


def test_every_goal_and_agent_of_the_model_is_an_object_from_its_change(p):
    history.note(p)
    goals, agents = objects(p, modelitems.GOAL), objects(p, modelitems.AGENT)
    assert set(goals) == set(p.model.spec.goals) and {g.state for g in goals.values()} == {"unmeasured"}
    assert goals["inbox-short"].fields["of"] == "stock.inbox" and goals["inbox-short"].fields["holds"] == "<= 20"
    assert goals["inbox-short"].fields["controllers"] == ["keep-inbox-short"]
    assert {"worker", "drop", "improver"} <= set(agents) and {a.state for a in agents.values()} == {"idle"}
    assert agents["improver"].fields["rung"] == "ai" and agents["drop"].fields["schedule"] == "every 5s"


def test_a_goal_moves_at_its_crossings_and_its_history_says_how_long_it_was_off(p):
    history.note(p)
    n = p.events.count()
    p.events.add("loop.off", item="inbox-short", source="ergostat", data={"value": 30, "setpoint": "<= 20", "error": 10},
                 at=1000.0)
    p.events.add("loop.holding", item="inbox-short", source="ergostat", data={"value": 12, "setpoint": "<= 20", "error": 0},
                 at=1600.0)
    assert p.events.count() == n + 2                                   # nothing written for the goal's object
    g = objects(p, modelitems.GOAL)["inbox-short"]
    assert g.state == "met" and g.fields["value"] == 12 and g.fields["off_by"] == 0
    d = its.detail(p.events, p.model.spec, "ergostat.goal/inbox-short")
    assert [m["to"] for m in d["moves"]] == ["unmeasured", "correcting", "met"]
    off = next(m for m in d["moves"] if m["to"] == "correcting")
    back = next(m for m in d["moves"] if m["to"] == "met")
    assert back["time"] - off["time"] == 600
    log = its.log(p.events, p.model.spec, "ergostat.goal/inbox-short")
    assert [e["event"]["type"] for e in log["log"]] == ["loop.holding", "loop.off", "ergostat.goal.added"]


def test_a_goal_correcting_is_stuck_as_its_word_says_and_correcting_again(p):
    """met, correcting, stuck, unmeasured (SPEC §8): a crossing out is correcting; stuck and correcting again as its live
    word says them (goal.stuck with why, goal.acting: state.record_words writes them on a change), so its object and
    every page say one state; a block's run alone moves it no more; a word while it is met moves nothing and is not
    refused (quiet_from)."""
    history.note(p)
    s = p.events.add("agent.started", item="worker", source="ergostat", data={})
    p.events.add("agent.ran", item="worker", source="ergostat", causedby=s["id"], data={"seconds": 1})
    assert objects(p, modelitems.GOAL)["inbox-short"].state == "unmeasured"
    p.events.add("loop.off", item="inbox-short", source="ergostat", data={"value": 30, "setpoint": "<= 20", "error": 10})
    assert objects(p, modelitems.GOAL)["inbox-short"].state == "correcting"
    s = p.events.add("agent.started", item="worker", source="ergostat", data={})
    p.events.add("agent.failed", item="worker", source="ergostat", causedby=s["id"], data={"note": "exit 1"})
    assert objects(p, modelitems.GOAL)["inbox-short"].state == "correcting"     # (its word says it, not the run)
    p.events.add("goal.stuck", item="inbox-short", source="ergostat", data={"why": "the worker's last run failed: exit 1"})
    g = objects(p, modelitems.GOAL)["inbox-short"]
    assert g.state == "stuck" and g.fields["why"] == "the worker's last run failed: exit 1"
    p.events.add("goal.acting", item="inbox-short", source="ergostat", data={})
    assert objects(p, modelitems.GOAL)["inbox-short"].state == "correcting"
    p.events.add("loop.holding", item="inbox-short", source="ergostat", data={"value": 12, "setpoint": "<= 20", "error": 0})
    p.events.add("goal.stuck", item="inbox-short", source="ergostat", data={"why": "late"})
    g = objects(p, modelitems.GOAL)["inbox-short"]
    assert g.state == "met" and not g.refused, g.refused
    assert objects(p, modelitems.AGENT)["worker"].state == "failing"     # the agent's own reading, as before
    assert p.model.spec.items[modelitems.GOAL].states == ["unmeasured", "met", "correcting", "stuck", "removed"]


def test_an_agent_runs_fails_and_retires_with_its_rung_shown(p):
    history.note(p)
    s = p.events.add("agent.started", item="worker", source="ergostat", data={"trigger": "goal"})
    assert objects(p, modelitems.AGENT)["worker"].state == "idle"      # a run under way: its run's, not a move of the agent's
    p.events.add("agent.failed", item="worker", source="ergostat", causedby=s["id"], data={"note": "exit 1", "seconds": 2})
    a = objects(p, modelitems.AGENT)["worker"]
    assert a.state == "failing" and a.fields["last_run"] == f"ergostat.run/worker/{s['id']}" and a.fields["rung"] == "program"
    runs = objects(p, "ergostat.run")
    assert list(runs) == [f"worker/{s['id']}"]                          # its run still the run's own object, once
    s2 = p.events.add("agent.started", item="worker", source="ergostat", data={})
    p.events.add("agent.ran", item="worker", source="ergostat", causedby=s2["id"], data={"seconds": 1})
    assert objects(p, modelitems.AGENT)["worker"].state == "idle"
    p.events.add("model.changed", item=p.model.name, source="ergostat",
                 data={"added": [], "removed": ["agent:worker", "controller:inbox-short"], "changed": [], "rungs": {}})
    assert objects(p, modelitems.AGENT)["worker"].state == "retired"   # the work designed out: a finished state
    assert objects(p, modelitems.GOAL)["inbox-short"].state == "removed"
    assert "retired" in p.model.spec.items[modelitems.AGENT].finished
    assert "retired" not in p.model.spec.items[modelitems.AGENT].lost


def test_an_engine_fault_is_an_object_open_until_cleared(p):
    f = faults.Faults(p)
    f.failed("emit", RuntimeError("boom"))
    got = objects(p, faults.FAULT)
    assert got["emit"].state == "open" and "boom" in got["emit"].fields["why"]
    f.ok("emit")
    assert objects(p, faults.FAULT)["emit"].state == "cleared"


def test_a_refused_reload_is_an_object_until_the_files_load_again(p):
    rl.noted(p, ["ergostat.yaml:3: flow x: no such stock"], "v1")
    rl.noted(p, ["ergostat.yaml:3: flow x: no such stock", "ergostat.yaml:9: more"], "v1")
    got = objects(p, rl.RELOAD)
    assert len(got) == 1 and next(iter(got.values())).state == "refused"
    rl.noted(p, None)
    got = objects(p, rl.RELOAD)
    assert len(got) == 1 and next(iter(got.values())).state == "taken"
    rl.noted(p, ["ergostat.yaml:1: again"], "v2")                     # another refusal: another object
    assert sorted(i.state for i in objects(p, rl.RELOAD).values()) == ["refused", "taken"]


def test_a_goals_and_an_agents_object_is_at_its_own_address(p):
    from ergostat.spec import routes
    t = routes.table(p.model.spec)
    assert routes.href(t, {"kind": "materialization", "name": modelitems.GOAL}) == "/goals"
    assert routes.href(t, {"kind": "materialization", "name": modelitems.AGENT}) == "/agents"
    assert routes.href(t, {"kind": "item", "id": "ergostat.goal/inbox-short"}) == "/goals/inbox-short"
    assert routes.link(p.model.spec, "/item/ergostat.agent/worker") == "/agents/worker"


def test_the_nav_bars_counts_are_each_built_in_materializations_objects(p):
    from ergostat.web import server as ws
    history.note(p)

    class Live:
        def get(self):
            return p
    got = ws._answer(Live(), "materialization-counts", {})
    assert got[modelitems.GOAL] == len(p.model.spec.goals) and "ergostat.run" in got
    assert all(n.startswith("ergostat.") for n in got)
    # nothing in this model lists the unexplained events (modelling's drafting is off): none, never a 0 read as "all done"
    assert got.get("ergostat.unexplained", None) is None
