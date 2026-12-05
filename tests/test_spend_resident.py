"""A resident turn bounded while it runs (docs/proposals/cost-feedback.md section 3): with the scripted stand-in for
Claude Code (tests/resident_fake_claude.py), a turn that runs away is metered from its streamed usage and stopped at
its cap: interrupted (its conversation whole), or killed when it does not stop; recorded at its metered cost, never 0;
not a failure; its session told at its next turn, and resumed. On both paths: a resident of many sessions (driven
round by round) and the one session (run by the engine). Never a real model."""

import time

import pytest

from ergostat.costs import prices, spend
from ergostat.resident import TURNED, item_of
from tests.test_resident_sessions import Clock, Desk, fake, opened, said  # noqa: F401  (fixtures)
from tests.test_resident_sessions import project as desk_project

RUNAWAY_USAGE = {"input_tokens": 10, "output_tokens": 40000, "cache_read_input_tokens": 50000}   # haiku: $0.0205 each
EACH = prices.estimate("haiku", {"input": 10, "output": 40000, "cache_read": 50000})
WAIT = {"open": {"status": {"is": "waiting", "on": "customer", "says": "asked"}},
        "working": {"same_as": "open"}, "reopened": {"same_as": "open"}}


def turned(p):
    return p.events.query(n=None, item=item_of("desk"), type=TURNED)


def test_a_runaway_turn_is_interrupted_at_its_cap_and_its_session_goes_on(tmp_path, fake, said):  # noqa: F811
    fake.rules(rules=WAIT, runaway={"match": "ticket/1", "messages": 200, "every": 0.05, "usage": RUNAWAY_USAGE,
                                    "tool": "mcp__actions__resolve"})
    p = desk_project(tmp_path, budget="budget: {daily: 5, max-cost: 0.1}\n")
    d = Desk(p, Clock())
    try:
        opened(p, "ticket/1", "login")
        t0 = time.time()
        assert d.round(budget=0.1) == 0                         # a stop at the cap is not a failure
        assert time.time() - t0 < 30
        t = turned(p)[-1]["data"]
        assert t["stopped"] == "cap" and t["cap"] == pytest.approx(0.1) and not t.get("error")
        assert t["line"] == "login"
        assert 0.1 <= t["cost_usd"] <= 0.1 + 2 * EACH            # past its cap by about one call, never 0
        s = d.sessions()["login"]
        assert int(s.fields.get("failures") or 0) == 0
        lane = d.w.lanes[s.id]
        assert lane.claude is not None and lane.claude.alive()   # interrupted: its process (and conversation) whole
        p.events.add("ticket.replied", item="ticket/1", source="customer", data={"text": "x"})
        d.clock.go(5)
        d.round(budget=0.1)
        last = fake.turns()[-1]
        assert "stopped at its cost cap, $0.10" in last["text"] and "mcp__actions__resolve" in last["text"]
        assert turned(p)[-1]["data"].get("stopped") is None      # its next turn ran as any other
        rows = p.measurements.labelled_rows(spend.METRIC, 0, time.time() + 1, block="desk", measure="usd")
        assert any(m.get("stopped") == "cap" for m, _ in rows) and any(not m.get("stopped") for m, _ in rows)
    finally:
        d.close()


def test_a_turn_that_ignores_its_interrupt_is_killed_and_resumed(tmp_path, fake, said, monkeypatch):  # noqa: F811
    from ergostat.resident import wrapper as wr
    monkeypatch.setattr(wr, "INTERRUPT_GRACE", 1.0)
    fake.rules(rules=WAIT, runaway={"match": "ticket/1", "messages": 400, "every": 0.05, "usage": RUNAWAY_USAGE,
                                    "ignore_interrupt": True})
    p = desk_project(tmp_path, budget="budget: {daily: 5, max-cost: 0.1}\n")
    d = Desk(p, Clock())
    try:
        opened(p, "ticket/1", "login")
        assert d.round(budget=0.1) == 0
        t = turned(p)[-1]["data"]
        assert t["stopped"] == "cap" and t["estimated"] and "killed" in t["said"]
        assert t["cost_usd"] >= 0.1                                # its metered cost, never 0
        ran = [x for x in said if x.get("type") == "result" and x.get("total_cost_usd")]
        assert ran and ran[-1]["total_cost_usd"] == pytest.approx(t["cost_usd"])     # the run is charged it
        s = d.sessions()["login"]
        assert int(s.fields.get("failures") or 0) == 0 and d.w.lanes[s.id].claude is None
        p.events.add("ticket.replied", item="ticket/1", source="customer", data={"text": "x"})
        d.clock.go(5)
        d.round(budget=0.1)
        last = fake.turns()[-1]
        assert last["resumed"] and "stopped at its cost cap" in last["text"], fake.given()[-3:]
        assert turned(p)[-1]["data"].get("error") is False
    finally:
        d.close()


def test_with_no_budget_nothing_is_capped_and_the_meter_still_measures(tmp_path, fake, said):  # noqa: F811
    fake.rules(rules=WAIT, runaway={"match": "ticket/1", "messages": 6, "every": 0.01, "usage": RUNAWAY_USAGE})
    p = desk_project(tmp_path)
    d = Desk(p, Clock())
    try:
        opened(p, "ticket/1", "login")
        d.round()
        assert all(not e["data"].get("stopped") for e in turned(p))
        assert len([g for g in fake.given() if g.get("runaway")]) == 1
    finally:
        d.close()


# ---- the one session, run by the engine

def test_the_single_session_turn_is_capped_by_its_share_of_the_runs_reserve(tmp_path, monkeypatch):
    import json
    import shlex
    import sys
    from tests import test_resident as tr
    log, rules = tmp_path / "fake.log", tmp_path / "rules.json"
    rules.write_text(json.dumps({"runaway": {"match": "change/1", "messages": 300, "every": 0.05,
                                             "usage": RUNAWAY_USAGE}}))
    monkeypatch.setenv("ERGOSTAT_CLAUDE", f"{shlex.quote(sys.executable)} {shlex.quote(str(tr.FAKE))}")
    monkeypatch.setenv("FAKE_RULES", str(rules))
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    p = tr.project(tmp_path, budget="budget: {daily: 5, max-cost: 0.1}\n")
    e = tr.start(p)
    try:
        tr.ready(p, "change/1")
        got = tr.wait_for(lambda: [t for t in tr.events(p, TURNED, item_of("integrator")) if t["data"].get("stopped")],
                          60)
        assert got, tr.SAID[-20:]
        t = got[0]["data"]
        assert t["cap"] == pytest.approx(0.1) and 0.1 <= t["cost_usd"] <= 0.1 + 2 * EACH
        runs = tr.wait_for(lambda: tr.events(p, "agent.ran", "integrator"), 30)
        assert runs, [{k: v for k, v in x["data"].items() if k in ("note", "exit", "seconds")} for x in tr.events(p, "agent.failed", "integrator")]             # not a failed run
        assert (runs[0]["data"].get("ai") or {}).get("cost_usd") == pytest.approx(t["cost_usd"], abs=0.01)
    finally:
        e.close()
