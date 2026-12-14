"""Every ``ai`` session is given the model query (the owner, 2026-12-05: "the agents can have the model query language
explained to them, they can answer their own questions"): a read-only tool on ergostat's actions server
(``mcp__actions__query``, actions/sees.py ``DEFAULT``), a short guide to the language written with the session's own
parts, and its own place in the system as model queries answer it (modelquery/brief.py). Run with the scripted
stand-in for Claude Code (tests/resident_fake_claude.py), never a real model."""

import io
import json
import shlex
import sys
import textwrap
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.actions import prepare as prep
from ergostat.actions import sandbox, server
from ergostat.modelquery import brief
from ergostat.spec.engine import Engine
from ergostat.store import Project

FAKE = Path(__file__).with_name("resident_fake_claude.py")

MODEL = """
name: t
materializations:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [open, done]
    events:
      opened:
        when: type == 'ticket.opened'
        '...': data
        state: set('open')
      done:
        when: type == 'ticket.done'
        state: set('done')
stocks:
  open-tickets:
    sensor: {materialization: ticket, state: open, every: 1m}
flows:
  arrivals:
    to: open-tickets
    sensor: {materialization: ticket, entering: open, over: 10m}
  answered:
    from: open-tickets
    sensor: {materialization: ticket, entering: done, over: 10m}
goals:
  few-open:
    stock: open-tickets
    hold: "<= 2"
    description: at most two tickets open
blocks:
  desk:
    type: ai
    prompt: You answer tickets.
    model: haiku
    @RESIDENT@
    affects: goal.few-open
    timeout: 2m
  quiet:
    type: ai
    prompt: You say nothing.
    sees: []
    every: 1h
"""


def project(tmp_path, resident="every: 1h") -> Project:
    root = tmp_path / "m"
    root.mkdir(exist_ok=True)
    (root / "ergostat.yaml").write_text(textwrap.dedent(MODEL).replace("@RESIDENT@", resident))
    m = mdl.load(root)
    assert not [x for x in m.problems if x.level == "error"], [x.message for x in m.problems]
    return Project(m)


def wait_for(cond, seconds=30.0):
    end = time.time() + seconds
    while time.time() < end:
        got = cond()
        if got:
            return got
        time.sleep(0.1)
    return cond()


def test_the_first_context_has_the_guide_and_the_blocks_place(tmp_path):
    p = project(tmp_path)
    text = brief.for_block(p, p.model.spec.blocks["desk"])
    assert "mcp__actions__query" in text
    assert "all | block desk | as graph" in text and "all | goal few-open | as graph" in text   # its own parts
    assert "all | around stock.open-tickets within 1 | as table" in text
    assert "all | materialization ticket | states" not in text            # it takes no materialization's items
    assert "## Your place in the system" in text
    assert "goal.few-open holds stock.open-tickets at <= 2 (at most two tickets open)" in text
    assert "stock.open-tickets is fed by arrivals and drained by answered" in text
    assert "(no answer" not in text and "could not be worked out" not in text
    # its place in words comes from the model itself: said even when no query could be answered (readings down)
    where, goal, stock = brief.place(p, p.model.spec.blocks["desk"], lambda q: {"error": "no readings"})
    assert "(no answer: no readings)" in where and (goal, stock) == ("few-open", "open-tickets")
    assert "stock.open-tickets is fed by arrivals and drained by answered" in where
    # every example the guide gives is a query the language answers
    ask = brief.asker(p)
    for q, _ in brief.examples(p.model.spec, "desk", "few-open", "open-tickets", "ticket"):
        assert not ask(q).get("error"), (q, ask(q).get("error"))


def test_a_block_that_says_sees_none_is_given_neither_tool_nor_guide(tmp_path):
    p = project(tmp_path)
    quiet = p.model.spec.blocks["quiet"]
    assert brief.for_block(p, quiet) == ""
    ready = prep.prepare(p, p.model.spec, quiet, {}, "r1", {}, None)
    assert ready.cfg["asks"] == [] and ready.cfg["sees"] == []
    assert "--mcp-config" not in sandbox.flags(ready.cfg, "session/quiet-1")
    desk = p.model.spec.blocks["desk"]
    env: dict = {}
    ready = prep.prepare(p, p.model.spec, desk, {}, "r1", env, None)
    assert ready.cfg["asks"] == ["query"] and env["ERGOSTAT_SANDBOX"] == ready.cfg["file"]


def test_the_query_is_added_to_what_a_session_has_never_narrowing_it():
    ungated = {"file": "/s/f.json", "read": [], "tools": None, "actions": [], "asks": ["query"]}
    f = sandbox.flags(ungated, "session/desk-1")
    assert "--restricted" not in f and "--permission-mode" not in f      # not gated by it
    assert f[f.index("--allowedTools") + 1] == "mcp__actions__query"
    assert json.loads(f[f.index("--mcp-config") + 1])["mcpServers"]["actions"]["env"]["ERGOSTAT_SANDBOX"] == "/s/f.json"
    gated = {**ungated, "tools": ["Read"], "actions": ["push"]}
    g = sandbox.flags(gated, "session/desk-1")
    assert g[g.index("--allowedTools") + 1] == "Read,mcp__actions"
    assert sandbox.flags({"read": [], "tools": None, "actions": []}) == []   # no read tools: nothing added


def test_the_actions_server_answers_the_query_and_serves_nothing_that_writes(tmp_path):
    p = project(tmp_path)
    ready = prep.prepare(p, p.model.spec, p.model.spec.blocks["desk"], {}, "r1", {}, None)
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "query", "arguments": {"text": "all | goal few-open | as graph"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "record_event", "arguments": {"type": "x"}}}]
    out = io.StringIO()
    server.serve(ready.cfg, "session/desk-1", io.StringIO("".join(json.dumps(m) + "\n" for m in msgs)), out)
    got = {r["id"]: r for r in map(json.loads, out.getvalue().splitlines())}
    assert [t["name"] for t in got[2]["result"]["tools"]] == ["query"]
    said = got[3]["result"]["content"][0]["text"]
    assert not got[3]["result"].get("isError")
    assert '"stock.open-tickets -> flow.answered (flow)"' in said and '"goal.few-open"' in said
    assert got[4]["result"]["isError"]


def test_a_resident_session_is_told_and_asks_the_model_itself(tmp_path, monkeypatch):
    """The stand-in is started with the guide in its system prompt and the query allowed; asked by the owner, it
    calls the query on its own server and the answer is the model's."""
    log, starts, rules = tmp_path / "fake.log", tmp_path / "starts.log", tmp_path / "rules.json"
    rules.write_text(json.dumps({"message": {
        "calls": [["query", {"text": "all | around stock.open-tickets within 1 | as table"}]],
        "lines": [{"answer": {"message": "{message}", "says": "arrivals feed it and answered drains it"}}]}}))
    monkeypatch.setenv("ERGOSTAT_CLAUDE", f"{shlex.quote(sys.executable)} {shlex.quote(str(FAKE))}")
    monkeypatch.setenv("FAKE_RULES", str(rules))
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("FAKE_STARTS", str(starts))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    p = project(tmp_path, resident="resident: {gap: 1s}\n    on: {event: [ticket.opened], emits: []}")
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        assert wait_for(lambda: "desk" in e.triggers.at, 20)
        from ergostat.messages import record, route
        m = route.send(p, p.model.spec, "what feeds the open tickets?", about="desk", via="page")
        assert wait_for(lambda: starts.exists() and starts.read_text().strip())
        began = json.loads(starts.read_text().splitlines()[0])
        assert "## The model you work in, and how to ask it" in began["system"]
        assert "stock.open-tickets is fed by arrivals and drained by answered" in began["system"]
        assert began["mcp"] and "mcp__actions__query" in (began["allowed"] or "")
        said = wait_for(lambda: [t for x in (log.read_text().splitlines() if log.exists() else [])
                                 for t in json.loads(x).get("tools") or []])
        assert said[0]["tool"] == "query"
        assert "flow.arrivals" in said[0]["said"] and "flow.answered" in said[0]["said"], said[0]["said"][:400]
        assert wait_for(lambda: (record.get(p, m["id"]) or {}).get("state") == "answered")
    finally:
        e.close()
