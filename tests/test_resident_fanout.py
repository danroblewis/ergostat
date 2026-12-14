"""A lead over a desk (docs/proposals/re-entrant-residents.md 4.5): the example examples/resident-desk run by the
engine with the scripted stand-in (its sim/standin.json, never a real model), its times compressed (gap, the customer's
delay, the milestone's time), so the whole scenario plays in seconds: fan-out through the lead's valve, a member's
resolution waking the lead, the tracker refusing an early close and closing at 2 of 2, a reopened ticket going back
to the session that resolved it. Then every page query of the proposal's section 6 asked of the model query."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.resident import TURN, item_of
from ergostat.spec import items as its
from ergostat.spec.engine import Engine
from ergostat.store import Project
from ergostat.web.server import Live

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "examples" / "resident-desk"
FAKE = HERE / "resident_fake_claude.py"

# (the section 6 queries, as the agent and session pages and the example's dashboard configure them)
PAGE = [
    "all | blocks | where name = $agent and resident and sharing != one | sessions | where state = running | show id, key, slot, state, "
    "holds, turns, context, cost, last turn | as table",
    "all | blocks | where name = $agent and resident and sharing != one | turns | as spans",
    "all | where kind = block and name = $agent and resident | queue | as table",
    "all | where kind = block and name = $agent and resident and sharing = one | queue | as table",
    "all | where kind = block and name = $agent | show shared as, holding sessions, waiting for a session, sharing "
    "| as document",
    "all | blocks | where resident | sessions | where state = running | show id, key, state, holds, turns, context, "
    "cost | as table",
    "all | blocks | where resident | turns | as spans",
    "all | materialization ticket | items | show id, state, topic, origin, milestone, result | sort id | as table",
    "all | blocks | where resident | turns | sort -started | first 30 | show started, block, key, session, items, "
    "waited, cost, error | as table",
    "all | item ticket/3 | items | show id, sessions n, runs n, cost | as document",
]
SESSION_PAGE = ["$slice | items | field holds | as table", "all | item $item | items | events | as transcript"]


def compressed(tmp_path) -> Path:
    root = tmp_path / "desk"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("state"))
    y = (root / "ergostat.yaml").read_text()
    for a, b in (("gap: 15s", "gap: 0.2s"), ("gap: 20s", "gap: 0.2s"), ("after: 20s", "after: 1s"),
                 ("every: 3s", "every: 1s"), ("budget: {daily: 2, max-cost: 0.6}", "")):
        assert a in y, a
        y = y.replace(a, b)
    (root / "ergostat.yaml").write_text(y)
    sc = json.loads((root / "sim" / "scenario.json").read_text())
    for s in sc:
        s["at"] = min(s["at"], 1)
    (root / "sim" / "scenario.json").write_text(json.dumps(sc))
    return root


def wait_for(cond, seconds=60.0):
    end = time.time() + seconds
    while time.time() < end:
        got = cond()
        if got:
            return got
        time.sleep(0.2)
    return cond()


def state_of(p, id):
    it = its.one(p.events, p.model.spec, id)
    return it.state if it else None


def ask(p, text, values=None):
    now = time.time()
    got = answer(Live(p), p, text, values or {}, now - 3600, now + 5, 60, time.monotonic() + 20, False)
    assert not got.get("error"), (text, got)
    if "columns" not in got:                         # (a transcript, a document of its own shape: answered)
        return got
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r)) for r in got["rows"]]


def test_the_lead_hands_out_and_gathers_and_a_reopened_ticket_goes_back(tmp_path, monkeypatch):
    root = compressed(tmp_path)
    log = tmp_path / "fake.log"
    monkeypatch.setenv("ERGOSTAT_CLAUDE", f"{shlex.quote(sys.executable)} {shlex.quote(str(FAKE))}")
    monkeypatch.setenv("FAKE_RULES", str(root / "sim" / "standin.json"))
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    p = Project(mdl.load(root))
    said: list[str] = []
    e = Engine(p, say=said.append)
    e.start_all()
    try:
        assert wait_for(lambda: state_of(p, "ticket/5") is not None, 40), said[-20:]
        # the tracker refuses an early close: the milestone stays open
        early = subprocess.run([sys.executable, "sim/desk.py", "close-milestone", "milestone/1", "too early"], cwd=root,
                               capture_output=True, text=True, env=dict(os.environ))
        assert early.returncode == 1 and "not closed" in early.stdout, early.stdout + early.stderr
        assert state_of(p, "milestone/1") == "planned"
        # fan-out: the lead's tickets, origin lead, of milestone/1; the desk's sessions take them
        t4 = its.one(p.events, p.model.spec, "ticket/4")
        assert t4.fields["origin"] == "lead" and t4.fields["milestone"] in (["milestone/1"], "milestone/1")
        assert wait_for(lambda: state_of(p, "milestone/1") == "closed", 60), said[-30:]
        closed = p.events.query(n=None, type="milestone.closed")[-1]
        assert closed["data"]["members"] == "2 of 2 resolved"
        # fan-in: a member's resolution was news for the lead (a turn on that wake, given its members)
        lead_turns = [x for x in json.loads("[" + ",".join(log.read_text().splitlines()) + "]")
                      if "text" in x and "of lead" in x["text"]]
        assert len(lead_turns) >= 2
        assert any("with (tickets): ticket/4 [resolved]" in x["text"] for x in lead_turns[1:])
        assert wait_for(lambda: [c for c in p.events.query(n=None, type="ergostat.claim.verified")
                                 if (c["data"].get("why") or "").startswith("milestone/1")], 20)
        # a reopened ticket goes back to the login session that resolved it, BACK to it
        assert wait_for(lambda: len(p.events.query(n=None, item="ticket/3", type="ticket.resolved")) >= 2, 60), \
            said[-30:]
        turns = [json.loads(x) for x in log.read_text().splitlines()]
        t3 = [x for x in turns if "text" in x and "ticket/3 [" in x["text"]]
        assert "BACK to you" in t3[-1]["text"] and t3[-1]["session"] == t3[0]["session"]
        # the inflows told apart: customers' tickets and the lead's
        assert {i["id"] for i in ask(p, "all | materialization ticket | items | where origin = lead | as table")} == \
            {"ticket/4", "ticket/5"}
        assert len(ask(p, "all | materialization ticket | items | where origin = customer | as table")) == 3
        # ... and by the two flows' own sensors (entering open, each with its where: on origin): 3 customers' to the
        # lead's 2, over the same window
        flows = {x.of.name: x for x in p.model.spec.sensors() if x.items and x.of.kind == "flow"}
        now = time.time()
        rate = {n: its.measure(p.events, p.model.spec, flows[n], now=now)[0]
                for n in ("tickets-from-customers", "tickets-from-lead")}
        assert rate["tickets-from-lead"] and rate["tickets-from-customers"], rate
        assert abs(rate["tickets-from-customers"] / rate["tickets-from-lead"] - 1.5) < 1e-6, rate
        # (a second login session, and an item waiting for a session, depend on the turns' timing: the stand-in's
        # sessions test and the assign test hold them; the example's README shows them at its own times)
        sess = [s for s in ask(p, "all | blocks | where name = desk and resident | sessions | as table")]
        assert {s["key"] for s in sess} >= {"login", "billing", "docs"}
        # the page's queries answer
        for q in PAGE:
            for agent in ("desk", "lead"):
                ask(p, q, {"agent": agent})
        login = [s for s in sess if s["key"] == "login"][0]["id"]
        for q in SESSION_PAGE:
            ask(p, q.replace("$slice", f"all | item {login}"), {"item": login})
        spans = ask(p, PAGE[1], {"agent": "desk"})
        assert {s["key"] for s in spans} >= {"login", "billing", "docs"}
        assert all(s["session"].startswith("session/desk-") for s in spans)
        head = ask(p, PAGE[4], {"agent": "desk"})[0]
        assert head["shared as"].startswith("a session per topic, at most 3") and head["sharing"] == "topic"
        assert len(p.events.query(n=None, item=item_of("lead"), type=TURN)) >= 2
        # who did it: each act through a valve said by the block that asked for it (its rung known), never "user"
        acts = p.events.query(n=None, type="ticket.resolved,ticket.blocked,milestone.closed")
        assert acts and {e["source"] for e in acts} <= {"desk", "lead"}, {e["source"] for e in acts}
        assert {e["source"] for e in p.events.query(n=None, type="ticket.opened")
                if (e["data"] or {}).get("origin") == "lead"} == {"lead"}
        # ticket/3's page counts the sessions that worked it (held, its inverse sessions), past ones too
        assert ask(p, "all | item ticket/3 | items | show id, sessions n | as table")[0]["sessions n"] >= 1
        # ... and the runs that took it: ticket/1 was given to its session's turns in two rounds (blocked, then
        # resolved), each with other tickets, so each run names every item its turns held (was: runs 0)
        w = ask(p, "all | item ticket/1 | items | show id, sessions n, runs n | as table")[0]
        assert w["runs n"] >= 2, w
        # (and those runs' other sessions are not its: only the login session worked ticket/1)
        assert w["sessions n"] == 1, w
        assert {r["sessions n"] for r in ask(p, "all | materialization ticket | items | show id, sessions n | as table")} \
            == {1}
        # a resolved ticket is let go by the round that resolved it, not at the next wake
        held = [s for s in ask(p, "all | blocks | where name = desk and resident | sessions | where state = running "
                                  "| show id, holds | as table")]
        assert wait_for(lambda: not [s for s in ask(p, "all | blocks | where name = desk and resident | sessions "
                                                      "| where state = running | show id, holds | as table")
                                     if any(state_of(p, i) == "resolved" for i in (s["holds"] or []))], 20), held
    finally:
        e.close()


def test_held_by_finds_the_session_holding_a_ticket(tmp_path):
    """ticket/3's page: follow held_by returns the session that holds it (the relation compiled per model)."""
    root = compressed(tmp_path)
    p = Project(mdl.load(root))
    p.events.add("ticket.opened", item="ticket/3", source="customer", data={"topic": "login", "origin": "customer"})
    p.events.add("session.started", item="session/desk-login-1a2b3c4d", source="ergostat",
                 data={"role": "desk", "key": "login", "slot": "login", "holds": []})
    p.events.add("hold.assigned", item="session/desk-login-1a2b3c4d", source="ergostat",
                 data={"item": "ticket/3", "holds": ["ticket/3"], "held": ["ticket/3"]})
    got = ask(p, "all | item ticket/3 | items | follow held_by | as table")
    assert [r["id"] for r in got] == ["session/desk-login-1a2b3c4d"]
    got = ask(p, "all | item session/desk-login-1a2b3c4d | items | follow holds | show id, materialization, state | as table")
    assert [r["id"] for r in got] == ["ticket/3"]
    # let go, the session still worked it: ticket/3's sessions (the inverse of held) name it, and its head counts it
    p.events.add("hold.released", item="session/desk-login-1a2b3c4d", source="ergostat",
                 data={"holds": [], "held": ["ticket/3"]})
    assert ask(p, "all | item ticket/3 | items | follow held_by | as table") == []
    got = ask(p, "all | item ticket/3 | items | follow sessions | as table")
    assert [r["id"] for r in got] == ["session/desk-login-1a2b3c4d"]
    got = ask(p, "all | item ticket/3 | items | show sessions n | as table")
    assert got[0]["sessions n"] == 1
