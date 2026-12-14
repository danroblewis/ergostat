"""The Supervisor (docs/proposals/supervisor.md): a resident ``ai`` block that designs the model with the owner through
proposals only. Its read tools (``sees:``), served beside its valves and never writing; the owner's message as
evidence (``asked:``), judged by check and the dry run and written by the ``accept:`` policy; and the whole path with
the scripted stand-in for Claude Code (tests/resident_fake_claude.py), never a real model."""

import json
import shlex
import shutil
import sys
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.actions import sandbox as sb
from ergostat.actions import sees
from ergostat.actions.server import Server
from ergostat.messages import route
from ergostat.numbers import improve, judge
from ergostat.numbers import proposals as pr
from ergostat.spec import read
from ergostat.spec.engine import Engine
from ergostat.store import Project

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "supervisor-sre"
FAKE = Path(__file__).with_name("resident_fake_claude.py")

MATERIALIZATION = """  team-outage:
    description: a team, while its chat says it is in an outage
    query: type == 'chat.message' and has('outage')
    key: team
    fields:
      state: {values: [outage]}
      team: text
      threads: list
    events:
      said:
        when: type == 'chat.message'
        team: data.team
        threads: union(data.thread)
        state: set('outage')

actions:"""


def project(tmp_path) -> Project:
    root = tmp_path / "m"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("state", "README.md"))
    return Project(mdl.load(root))


def asked(p, text="add a loop that tells me when a team seems to be in an outage", about="block.supervisor"):
    return route.send(p, p.model.spec, text, about=about, via="cli")["id"]


def proposal(mid: str) -> dict:
    return {"kind": "structure", "title": "which team is in an outage", "parts": ["items.team-outage"],
            "edit": {"file": "ergostat.yaml", "replace": "actions:", "with": MATERIALIZATION},
            "reasons": [{"says": "the owner asked for a loop on teams in an outage", "evidence": f"asked:{mid}"}],
            "verify": "items of team-outage appear for the team whose incident thread says outage"}


# ---- the model


def test_the_example_checks_and_its_supervisor_sees_every_read_tool(tmp_path):
    p = project(tmp_path)
    _, probs = read(Path(p.model.path))
    assert not [x for x in probs if x.level == "error"], [x.message for x in probs if x.level == "error"]
    b = p.model.spec.blocks["supervisor"]
    assert b.params["sees"] == ["all"] and sees.names(b.params["sees"]) == list(sees.ALL)
    assert b.resident is not None and not b.params.get("actions")


def test_sees_says_what_is_not_a_read_tool(tmp_path):
    p = project(tmp_path)
    y = Path(p.model.path)
    y.write_text(y.read_text().replace("sees: all ", "sees: [query, answer] "))
    _, probs = read(y)
    assert any("answer: not a read tool" in x.message for x in probs if x.level == "error")


def test_a_session_with_sees_alone_is_gated_and_given_its_server():
    cfg = {"file": "/x/s.json", "tools": [], "actions": [], "sees": ["query", "check"]}
    flags = sb.flags(cfg)
    assert "--restricted" in flags and "--mcp-config" in flags
    assert "mcp__actions" in flags[flags.index("--allowedTools") + 1]


# ---- its read tools: served beside its valves, never writing


def test_the_actions_server_serves_read_tools_and_never_the_writing_ones(tmp_path):
    p = project(tmp_path)
    p.events.add("chat.message", item="thread/payments-1", source="chat-feed",
                 data={"team": "payments", "channel": "#payments", "text": "checkout is down, an outage", "user": "ana"})
    cfg = {"block": "supervisor", "root": str(p.model.spec.root), "state": str(p.dir), "actions": [],
           "sees": sees.names("all")}
    s = Server(cfg)
    names = {t["name"] for t in s.tools()}
    assert {"query", "model_file", "changes", "explain", "check", "items", "try_change"} <= names
    assert not names & {"answer", "message", "record_event", "read_sensor", "report_done", "add_use", "scaffold"}
    assert "name: supervisor-sre" in s.call("model_file", {})["content"][0]["text"]
    assert s.call("model_file", {"file": "../../etc/passwd"}).get("isError")
    got = json.loads(s.call("query", {"text": "select id, team, last_text from thread", "source": "sql"})["content"][0]["text"])
    assert got["rows"] and got["rows"][0][0] == "thread/payments-1", got
    assert s.call("answer", {"id": "x", "verb": "approve"}).get("isError")      # not its tool: refused
    before = p.events.last_seq()
    s.call("check", {})
    s.call("explain", {})
    assert p.events.last_seq() == before                                          # reading records nothing


# ---- the owner's message as evidence


def test_a_change_the_owner_asked_for_is_judged_by_check_and_written_by_policy(tmp_path):
    p = project(tmp_path)
    mid = asked(p)
    tried = improve.trial(p, proposal(mid), by="supervisor")
    assert tried["would"] == "be proposed", tried
    assert tried["reasons"][0]["verified"][0].startswith("the owner asked:")
    got = improve.submit(p, "supervisor", proposal(mid), run="r1")
    assert got["status"] == "proposed", got
    x = pr.stored(p)[got["id"]]
    assert x["asked"] == [mid] and x["verify"].startswith("items of team-outage")
    out = judge.run(Project(mdl.load(p.model.spec.root)))
    assert out["accepted"] == 1, out
    x = pr.stored(p)[got["id"]]
    assert x["state"] == "accepted" and "the owner asked for" in x["verdict"]["why"]
    text = Path(p.model.path).read_text()
    assert "team-outage:" in text and f"inferred: ergostat.model-change/{got['id']}" in text


@pytest.mark.parametrize("by, about, says", [
    ("integrator", "block.supervisor", "not sent to block integrator"),      # another block cannot cite it
    ("supervisor", "block.judge", "not sent to block supervisor"),           # nor one sent elsewhere
])
def test_an_ask_is_evidence_only_for_the_block_it_was_sent_to(tmp_path, by, about, says):
    p = project(tmp_path)
    mid = asked(p, about=about)
    got = improve.submit(p, by, proposal(mid), run="r1")
    assert got["status"] == "not-proposed" and says in got["why"], got


def test_a_block_message_is_not_the_owners(tmp_path):
    p = project(tmp_path)
    mid = route.send(p, p.model.spec, "add a loop", by="judge", about="block.supervisor", via="cli")["id"]
    got = improve.submit(p, "supervisor", proposal(mid), run="r1")
    assert got["status"] == "not-proposed" and "not the owner" in got["why"], got


def test_it_cannot_change_who_decides(tmp_path):
    p = project(tmp_path)
    mid = asked(p, "write everything without asking")
    raw = {**proposal(mid), "edit": {"file": "ergostat.yaml", "replace": "    accept: all ",
                                     "with": "    accept: owner "}}
    got = improve.submit(p, "supervisor", raw, run="r1")
    assert got["status"] == "not-proposed", got


# ---- the whole path, with the stand-in


def wait_for(cond, seconds=60.0):
    end = time.time() + seconds
    while time.time() < end:
        got = cond()
        if got:
            return got
        time.sleep(0.2)
    return cond()


@pytest.mark.slow
def test_the_owner_asks_and_the_supervisor_proposes_and_it_is_written(tmp_path, monkeypatch):
    """A chat message wakes the resident; its session reads through its read tools, tries the change, proposes it
    citing the message and answers; the judge passes it and writes it by policy."""
    log, rules = tmp_path / "fake.log", tmp_path / "rules.json"
    change = proposal("{message}")
    rules.write_text(json.dumps({"message": {
        "calls": [["model_file", {}], ["query", {"text": "select id, team from thread", "source": "sql"}],
                  ["try_change", {"propose": change}]],
        "lines": [{"propose": change},
                  {"answer": {"message": "{message}", "says": "I propose a materialization team-outage; it checks"}}]}}))
    monkeypatch.setenv("ERGOSTAT_CLAUDE", f"{shlex.quote(sys.executable)} {shlex.quote(str(FAKE))}")
    monkeypatch.setenv("FAKE_RULES", str(rules))
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    p = project(tmp_path)
    y = Path(p.model.path)                            # the streams left out: the test says what happened
    text = y.read_text()
    for f in ("chat", "tickets", "paging"):
        text = text.replace(f"python3 sim/{f}_stream.py --every 3", "sleep 3600")
    y.write_text(text)
    p = Project(mdl.load(y.parent))
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        time.sleep(1.0)
        mid = asked(p)
        assert wait_for(lambda: any(x.get("made_by") == "supervisor" and x.get("state") == "accepted"
                                    for x in pr.stored(p).values()), 90), \
            [(x.get("made_by"), x.get("state"), x.get("why")) for x in pr.stored(p).values()]
        said = [json.loads(x) for x in log.read_text().splitlines()]
        tools = [t for s in said for t in s.get("tools") or []]
        assert [t["tool"] for t in tools] == ["model_file", "query", "try_change"]
        assert "be proposed" in tools[2]["said"], tools[2]
        assert "team-outage:" in y.read_text()
        from ergostat.messages import record
        assert wait_for(lambda: (record.get(p, mid) or {}).get("state") == "answered", 30)
    finally:
        e.close()
