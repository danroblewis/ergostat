"""A goal's behaviour from the background's loop analysis, its open loop, its allowed region and its urgency, and the
attention list as rows (round 4 of docs/roadmap/panels-consolidation.md): what the deleted `goals` and `attention`
kinds showed, as the model query's readings and its `attention` step, each read against what the endpoint it replaces
(/api/loops?perf=1, /api/status) says; and `scope`, the systems that contain a part (spec/scope.py)."""

from __future__ import annotations

import time

import pytest

from ergostat import state as st
from ergostat.modelquery import rows as R
from ergostat.web import server
from ergostat.web.server import Live
from tests.test_model_query_snapshot import ask, classes, stuck, story1, table  # noqa: F401 (fixtures)

pytestmark = pytest.mark.slow                 # (the background works out each loop; Story 1 is built)
GOALS = ("all | where kind = goal | show name, open loop, urgency, allowed lo, allowed hi, behaviour, law, settling, "
         "saturation | sort urgency, name | as table")


def worked_out(p, live, text, column, values=None):
    """The rows once the background has worked out every goal's analysis (``being worked out`` until then)."""
    for _ in range(80):
        rows = table(ask(p, text, values, live=live))
        if all(r[column] != "being worked out" for r in rows):
            return rows
        time.sleep(0.25)
    raise AssertionError(f"{column} never worked out: {rows}")


def test_a_goals_behaviour_is_the_background_analysis_said_as_the_goals_page_said_it(stuck):
    live = Live(stuck)
    first = table(ask(stuck, GOALS, live=live))
    assert {r["behaviour"] for r in first} == {"being worked out"}            # (never worked out in the request)
    rows = {r["name"]: r for r in worked_out(stuck, live, GOALS, "behaviour")}
    perf = server.api(live, "loops", {"perf": ["1"]})
    for name, r in rows.items():
        s = perf[name]["perf"]
        assert r["behaviour"] == (R.performance_word(s) or None), name
    assert rows["inbox-short"]["law"].startswith("its controller is onoff")
    got = ask(stuck, GOALS, live=live)
    assert {classes(got)[c] for c in ("behaviour", "law", "settling", "saturation", "urgency", "open loop")} == {"computed"}


def test_flapping_is_said_and_a_new_behaviour_is_held_a_while_before_it_is_said(stuck, monkeypatch):
    live = Live(stuck)
    worked_out(stuck, live, GOALS, "behaviour")
    from ergostat.modelquery.graph import Node
    n = Node("goal.inbox-short", "goal", "inbox-short", None, {})
    a = R.Asker(live, stuck, time.time() - 3600, time.time(), 60, time.monotonic() + 30, False)
    assert R._steady(a, "g", "Harris 0.4") == "Harris 0.4"
    assert R._steady(a, "g", "Harris 0.6") == "Harris 0.4"         # (its class the same: its numbers held)
    assert R._steady(a, "g", "saturated") == "Harris 0.4"          # (a new class: said once it has held a while)
    k = live.behaviour_held[("g", 3600)]
    k["since"] -= 3600
    assert R._steady(a, "g", "saturated") == "saturated"
    past = R.Asker(live, stuck, time.time() - 3600, time.time(), 60, time.monotonic() + 30, True)
    assert R._steady(past, "g", "oscillates, 30 s") == "oscillates, 30 s"   # (a past moment: its own word, kept nowhere)
    monkeypatch.setattr(R, "_loop", lambda a_, n_: {"times_off": 25})
    assert R._behaviour(a, n).startswith("flapping (25 crossings in ")


def test_a_goals_urgency_orders_those_that_need_someone_first_and_its_allowed_region(stuck):
    live = Live(stuck)
    rows = table(ask(stuck, GOALS, live=live))
    loops = live.snapshot(stuck, 3600, None)["loops"]
    assert [r["urgency"] for r in rows] == sorted(r["urgency"] for r in rows)
    assert rows[0]["name"] == "inbox-short" and rows[0]["urgency"] == 0             # (stuck: first)
    for r in rows:
        allowed = loops[r["name"]]["allowed"] or {}
        assert (r["allowed lo"], r["allowed hi"]) == (allowed.get("lo"), allowed.get("hi"))
        assert r["open loop"] == ("acts on its schedule, reads nothing" if loops[r["name"]]["open_loop"] else None)


def test_the_attention_step_is_the_status_list_as_rows_grouped(stuck):
    live = Live(stuck)
    got = ask(stuck, "all | attention | as table", live=live)
    rows = table(got)
    said = [a for a in server.api(live, "status", {})["attention"] if a["level"] != "hint" or a.get("goal")]
    assert {r["what"] for r in rows} >= {a["what"] for a in said if a.get("level") == "bad"}
    [goal] = [r for r in rows if r["what"] == "goal inbox-short"]
    assert (goal["group"], goal["word"], goal["link"]) == ("stuck", "stuck", "/goals/inbox-short")
    assert goal["stops at"] and goal["stops at link"] == "/agents/worker"
    assert goal["heading"] == "Goals stuck 1"
    groups = [r["group"] for r in rows]
    assert groups == sorted(groups, key=R.ATTENTION_GROUPS.index)                   # (in the page's order)
    assert classes(got)["says"] == "computed"
    left = table(ask(stuck, "all | attention | where group != stuck | as table", live=live))
    assert "goal inbox-short" not in {r["what"] for r in left}


def test_the_attention_step_of_a_system_is_what_it_contains_and_about_no_part_only_at_the_top(story1, monkeypatch):
    p = story1
    fake = [{"level": "bad", "what": "goal tasks-running-on-time", "goal": "tasks-running-on-time", "state": "stuck",
             "says": "off"},
            {"level": "warn", "what": "message m1", "says": "reached no work"},
            {"level": "bad", "what": "agent ec2-feed", "link": "/agents/ec2-feed", "says": "its last run failed"},
            {"level": "hint", "what": "goal model-fits", "goal": "model-fits", "says": "a suggestion"}]
    monkeypatch.setattr(st, "attention", lambda snap, running=True, model=None: list(fake))
    at = lambda system: [(r["group"], r["what"]) for r in table(ask(p, "$system | attention | as table",  # noqa: E731
                                                                   {"system": system}))]
    # (modelling's goal is its own: nothing at the top level depends on it, so it stays on modelling's pages; the
    # owner's decision of 2026-12-01, docs/proposals/hierarchical-views.md; tasks' is the top level's, seen through)
    assert at("") == [("stuck", "goal tasks-running-on-time"), ("housekeeping", "message m1"),
                      ("housekeeping", "agent ec2-feed")]
    assert ("suggestion", "goal model-fits") in [(r["group"], r["what"]) for r in table(ask(p, "all | attention | as table"))]
    assert at("tasks") == [("stuck", "goal tasks-running-on-time")]
    assert at("modelling") == [("suggestion", "goal model-fits")]
    assert "message m1" not in {w for _g, w in at("chirp")}                         # (about no part: the top level's)


def test_scope_is_the_systems_that_contain_a_part(story1):
    from ergostat.spec.scope import scope, seen_through
    p = story1
    sc = scope(p.model.spec)
    for system in sc:                     # (and what a system with nothing of its own is seen through to)
        want = sorted({r["name"] for s in (system, *seen_through(p.model.spec, system))
                       for r in sc[s]["contains"].get("goals", [])})
        got = table(ask(p, "(all; ergostat) | where kind = goal and scope = $system | as table", {"system": system}))
        assert sorted(r["name"] for r in got) == want, system
    with pytest.raises(AssertionError):
        assert table(ask(p, "all | where kind = goal and scope = nowhere | as table"))
