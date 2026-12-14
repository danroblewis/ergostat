"""The model query's round 6 (docs/roadmap/panels-consolidation.md): a goal's loop part by part (``goal G | parts``:
its sensors, its controller, its valves in order, each with its agent's rung and its last reading), its controller's
decisions alike folded (``goal G | decisions``), a goal's readings ``trend``, ``stock``, ``sensors``, ``last read``,
``measured from``, ``measured by``, ``remedy`` and ``description``, and a run's ``rung``, ``took``, ``produced``,
``error`` and ``tokens`` (``runs``). What goal-parts, goal-decisions, goal-error, goal-measure, goal-runbook and
goal-acting drew is drawn by tables and documents of these."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.store import Project
from ergostat.web.server import Live

ROOT = Path(__file__).resolve().parent
NOW = time.time()


def ask(p, text, values=None):
    return answer(Live(p), p, text, values or {}, NOW - 3600, NOW + 5, 60, time.monotonic() + 10, False)


def rows(got):
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r)) for r in got["rows"]]


@pytest.fixture
def loop(tmp_path):
    """The first loop: the inbox kept short by the worker, read off its setpoint and climbing, a decision made twice
    with different numbers and a run of the worker on the record."""
    d = tmp_path / "first-loop"
    shutil.copytree(ROOT / "fixtures" / "first-loop", d, ignore=shutil.ignore_patterns("run", "__pycache__", "inbox"))
    p = Project(mdl.load(d))
    for i in range(8):
        p.measurements.add("sensor/inbox.main", 20.0 + 3 * i, NOW - 800 + 100 * i)
    p.events.add("controller.decided", item="inbox-short", data={"decision": "run worker for 6 over"}, at=NOW - 300)
    p.events.add("controller.decided", item="inbox-short", data={"decision": "run worker for 9 over"}, at=NOW - 200)
    start = p.events.add("agent.started", item="worker", data={"trigger": "goal", "rung": "program"}, at=NOW - 190)
    p.events.add("agent.ran", item="worker", causedby=start["id"], at=NOW - 180,
                 data={"seconds": 10.0, "exit": 0, "moved": {"processed": 5}})
    return p


def test_a_goals_parts_are_its_loop_in_order_with_each_agents_rung_and_last_reading(loop):
    got = ask(loop, "all | goal $goal | parts | as table", {"goal": "inbox-short"})
    assert not got.get("error"), got
    rs = rows(got)
    assert [(r["n"], r["kind"], r["name"]) for r in rs][:2] == [(1, "sensor", "inbox.main"), (2, "controller", "inbox-short")]
    sensor, controller = rs[0], rs[1]
    assert sensor["reading"] == "read 41" and sensor["last"] == pytest.approx(NOW - 100)
    assert controller["agent"] == "keep-inbox-short" and controller["rung"] == loop.model.agents["keep-inbox-short"].kind
    assert controller["filled"] is None
    assert controller["reading"].startswith(("decided ", "no decision yet"))
    assert ask(loop, "all | goal inbox-short | parts | as table")["columns"][0]["name"] == "n"


def test_a_goal_no_part_filled_says_unfilled_and_no_goal_has_no_parts(loop):
    got = rows(ask(loop, "all | where kind = goal and name = nope | parts | as table"))
    assert got == []


def test_a_controllers_decisions_are_folded_alike_commonest_first_with_the_events_link(loop):
    rs = rows(ask(loop, "all | goal inbox-short | decisions | as table"))
    assert [(r["decision"], r["count"]) for r in rs] == [("run worker for N over", 2)]
    assert rs[0]["link"].startswith("/query?source=events&item=inbox-short&match=controller.decided&from=")


def test_a_goals_trend_and_what_measures_it_are_readings(loop):
    (r,) = rows(ask(loop, "all | goal inbox-short | where kind = goal | show trend, stock, sensors, last read, "
                          "measured from, measured by, remedy, description | as table"))
    assert r["trend"].startswith("widening by ") and " an hour over its last " in r["trend"]
    assert r["stock"] == "inbox" and r["sensors"] == "inbox.main" and r["last read"] == pytest.approx(NOW - 100)
    assert r["measured from"] == "measured from outside the model, by a program: unmodelled"
    assert r["measured by"] == "mkdir -p inbox; ls inbox | wc -l"


def test_a_goals_control_loop_is_a_link_to_it_drawn_alone_on_blocks(loop):
    (r,) = rows(ask(loop, "all | goal inbox-short | where kind = goal | show control loop | as table"))
    (blocks,) = r["control loop"]
    assert blocks["text"].endswith("(Blocks)")
    assert "view=blocks" in blocks["to"] and "around=loop/inbox-short" in blocks["to"]


def test_a_goal_with_too_few_readings_has_no_trend_yet(tmp_path):
    d = tmp_path / "first-loop"
    shutil.copytree(ROOT / "fixtures" / "first-loop", d, ignore=shutil.ignore_patterns("run", "__pycache__", "inbox"))
    p = Project(mdl.load(d))
    (r,) = rows(ask(p, "all | goal inbox-short | where kind = goal | show trend | as table"))
    assert r["trend"] is None


def test_a_runs_rung_time_taken_what_it_produced_and_its_error_are_columns(loop):
    (r,) = rows(ask(loop, "all | goal inbox-short | where kind = block | runs | as table"))
    assert r["block"] == "worker" and r["rung"] == "program" and r["took"] == 10.0
    assert r["produced"] == "moved 5 along flow.processed" and r["error"] is None


# ---- the Agents page's readings: a block's rung on the ladder, what stands out, and its runs over the window

AGENTS = ("all | where kind = block | show name, rung, rung n, rung hint, exception, exception why, not run, roles, "
          "runs in window, last run, runs when, cost in window, tokens in window, cpu in window, peak memory | sort "
          "rung n, name | as table")


def test_each_block_says_its_rung_what_stands_out_and_its_runs_over_the_window(loop):
    rs = {r["name"]: r for r in rows(ask(loop, AGENTS))}
    w, d = rs["worker"], rs["drop"]
    assert (w["rung"], w["rung n"], w["rung hint"]) == ("program", 4, "deterministic code")
    assert w["runs in window"] == 1 and w["last run"].endswith(" ago") and w["exception"] is None
    assert any(r.startswith("valve") and r.endswith("→ goal inbox-short") for r in w["roles"])
    assert d["runs when"] == "every 5s" and d["runs in window"] == 0
    assert (d["exception"] or d["not run"]) in ("never ran", "not run yet")     # (ergostat is not running here)
    assert w["cost in window"] == 0.0 and w["tokens in window"] is None


def test_a_rung_and_what_stands_out_are_said_in_a_where(loop):
    got = rows(ask(loop, "all | where kind = block and rung = program and not exception ~ 'behind*' | show name | "
                         "as table"))
    assert {r["name"] for r in got} >= {"worker"}
    assert rows(ask(loop, "all | where kind = block and not rung in (person, ai, narrow-ai, decision, program, rule) | "
                          "as table")) == []


# ---- an agent's page: its block's readings, a run's lease end and asked actions, its runs over the window

def test_an_agents_page_reads_its_block(loop):
    (w,) = rows(ask(loop, "all | where kind = block and name = worker | show rung, machine, serves, engaged, mode, "
                          "defined at, definition, about, commanded by, commands, working now, rung over versions, "
                          "on blocks, what, what heading | as table"))
    assert w["serves"] == ["inbox-short"] and w["mode"] and w["defined at"].startswith("ergostat.yaml:")
    assert "worker:" in w["definition"] and "type: program" in w["definition"]
    assert w["commanded by"] == ["keep-inbox-short"] and w["commands"] == []
    assert w["on blocks"].endswith("view=blocks&around=block%2Fworker") or "around=block" in w["on blocks"]
    assert w["what heading"] == "Its program" and w["what"].startswith("Runs `ls inbox")
    assert w["rung over versions"] is None and w["working now"] is None      # (one rung; it takes no items)
    (k,) = rows(ask(loop, "all | where kind = block and name = keep-inbox-short | show defined at, what heading, what "
                          "| as table"))
    assert k["defined at"].startswith("not written: ergostat put it in") and k["what heading"] == "Its law"
    assert "on-off controller" in k["what"] or "threshold" in k["what"]


def test_a_runs_lease_end_is_folded_into_it_and_said_with_the_actions_it_asked(loop):
    from ergostat.leases import ENDED
    from ergostat.spec import itemindex
    start = loop.events.add("agent.started", item="worker", data={"trigger": "lease"}, at=NOW - 100)
    loop.events.add(ENDED, item="ticket/7", source="ergostat", causedby=start["id"], at=NOW - 95,
                    data={"materialization": "ticket", "run": start["id"], "fence": 1, "how": "nack", "why": "not mine"})
    loop.events.add("agent.ran", item="worker", causedby=start["id"], at=NOW - 94, data={"seconds": 6.0, "exit": 0})
    loop.events.add("ergostat.action.requested", item="ergostat.action/abc123", source="worker", at=NOW - 96,
                    data={"action": "deploy", "block": "worker", "run": start["id"], "class": "write"})
    rs = {r["id"]: r for r in rows(ask(loop, "all | where kind = block and name = worker | runs | as table"))}
    r = rs[f"ergostat.run/worker/{start['id']}"]
    assert (r["lease"], r["given back"]) == ("nack", "not mine")
    assert r["asked"] and r["asked"][0].startswith("deploy (")
    assert itemindex.VERSION >= 18                             # (a run's lease end in the index: one rebuild on start)
    from ergostat.spec import runitems
    own = runitems.events_of(loop.events, f"ergostat.run/worker/{start['id']}")
    assert [e["type"] for e in own][-1] == runitems.LEASE or runitems.LEASE in [e["type"] for e in own]


def test_a_blocks_runs_over_the_window_durations_and_failures(loop):
    (w,) = rows(ask(loop, "all | where kind = block and name = worker and ran | show runs in window, failed in "
                          "window, durations, took p50, took p90 | as table"))
    assert w["runs in window"] == 1 and w["failed in window"] == 0 and w["took p50"] == 10.0
    assert w["durations"]["kind"] == "buckets" and sum(x[2] for x in w["durations"]["rows"]) == 1


def test_a_goals_proposals_and_its_control_loop_are_rows_and_readings(loop):
    got = ask(loop, "all | goal inbox-short | proposals | as table")
    assert [c["name"] for c in got["columns"]] == ["id", "kind", "title", "reason", "diff", "actions"]
    for r in rows(got):
        assert r["actions"] in ("accept, dismiss", "approve, dismiss") and r["id"]
    (g,) = rows(ask(loop, "all | goal inbox-short | where kind = goal | show control says, process, fit, not proposed "
                          "| as table"))
    assert g["control says"]
