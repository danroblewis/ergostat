"""What every ``type: ai`` block run gets by default, brought from the factory (docs/roadmap/factory-lessons.md):
the provider's usage limit is a hold (aihold.py), an AI block nothing bounds by money is a ``check`` finding and a
spend goal fails closed, an hour's timeout, refused tool calls counted and the session told what to do about them,
and kept session copies pruned by age and size."""

import json
import os
import shlex
import sys
import textwrap
import time

import pytest

from ergostat import aihold
from ergostat import model as mdl
from ergostat import sessionlog
from ergostat.numbers import modeller as md
from ergostat.numbers.modeller_spend import Capped
from ergostat.spec import engine as eng
from ergostat.spec import runitems
from ergostat.spec.engine import Engine
from ergostat.store import Project

# a stand-in named claude: prints the result message in $FAKE_RESULT (a file), and counts its calls in $FAKE_CALLS
FAKE = r'''#!{py}
import json, os, sys
sys.stdin.read()
with open(os.environ["FAKE_CALLS"], "a") as f:
    f.write("x")
print(open(os.environ["FAKE_RESULT"]).read())
'''

PROJECT = """
name: defaults
stocks:
  done:
    unit: things
flows:
  did:
    to: done
blocks:
  dev:
    type: ai
    prompt: "Move what is waiting."
    model: haiku
    out: flow.did
"""


def reset_text(t: float) -> str:
    g = time.gmtime(t)
    return (f"You've hit your weekly limit · resets {time.strftime('%b', g)} {g.tm_mday}, "
            f"{(g.tm_hour % 12) or 12}:{g.tm_min:02d}{'pm' if g.tm_hour >= 12 else 'am'} (UTC)")


def setup(tmp_path, monkeypatch, result: dict, text: str = PROJECT):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    fake = bindir / "claude"
    fake.write_text(FAKE.replace("{py}", sys.executable))
    fake.chmod(0o755)
    (tmp_path / "result.json").write_text(json.dumps(result))
    monkeypatch.setenv("FAKE_RESULT", str(tmp_path / "result.json"))
    monkeypatch.setenv("FAKE_CALLS", str(tmp_path / "calls"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "home"))
    monkeypatch.setattr(eng, "AI_COMMAND", f"{shlex.quote(str(fake))} -p")
    (tmp_path / "proj").mkdir(exist_ok=True)
    (tmp_path / "proj" / "ergostat.yaml").write_text(textwrap.dedent(text))
    return Project(mdl.load(tmp_path / "proj")), fake


def calls(tmp_path) -> int:
    f = tmp_path / "calls"
    return len(f.read_text()) if f.exists() else 0


# ---- 1. the provider's usage limit is a pause

def test_a_usage_limit_said_as_success_holds_the_ai_till_its_reset(tmp_path, monkeypatch):
    reset = time.time() + 2 * 3600
    said = reset_text(reset)
    p, _ = setup(tmp_path, monkeypatch, {"type": "result", "subtype": "success", "is_error": False, "result": said,
                                          "total_cost_usd": 0, "num_turns": 1})
    e = Engine(p, say=lambda s: None)
    b = p.model.spec.blocks["dev"]
    out: dict = {}
    e.run_block(b, "schedule", outcome=out)
    end = p.events.query(n=1, item="dev", type="agent.ran,agent.failed")[0]
    assert end["type"] == "agent.ran", "not a failure: no triage, no retry"
    assert end["data"]["note"].startswith("held: the AI is held till") and "usage limit" in end["data"]["note"]
    assert abs(end["data"]["held"]["until"] - reset) < 61
    assert runitems.outcome_of(end) == "held", "not done either: its run's outcome is held"
    h = aihold.held(p.dir)
    assert h and abs(h["until"] - reset) < 61 and h["block"] == "dev"
    rec = p.events.query(n=None, item=aihold.ITEM, type=aihold.HELD)
    assert len(rec) == 1 and "usage limit" in rec[0]["data"]["why"], "why it is held, recorded"

    n = calls(tmp_path)
    again: dict = {}
    e.run_block(b, "schedule", outcome=again)                  # held: no run starts, nothing spent
    assert calls(tmp_path) == n and "held till" in again["held"] and again["refused"] == again["held"]
    assert len(p.events.query(n=None, item="dev", type="agent.started")) == 1

    leased: dict = {}                                          # an item taken in the hold's first moment: given back
    e.run_block(b, "item", item="thing/1", fence=1, outcome=leased)   # uncounted, put off till the reset
    assert leased["nack"]["count"] is False and leased["nack"]["after"] > 3600


def test_an_ai_block_that_takes_items_is_held_while_the_hold_stands_and_takes_again_after(tmp_path, monkeypatch):
    text = PROJECT.replace("    out: flow.did\n", "    out: flow.did\n    takes: {materialization: thing, at: open, to: [done]}\n") \
        .replace("blocks:", "materializations:\n  thing:\n    query: key.startswith('thing/')\n    fields:\n      state:\n"
                            "        values: [open, done]\nblocks:")
    p, _ = setup(tmp_path, monkeypatch, {"type": "result", "result": "ok", "total_cost_usd": 0.01}, text)
    e = Engine(p, say=lambda s: None)
    e.measured = True
    b = p.model.spec.blocks["dev"]
    holds = e.dispatch.holds
    assert holds.open(b)
    aihold.record(p.dir, reset_text(time.time() + 3600), p.events, block="dev")
    assert not holds.open(b) and not holds.open(b)
    held = p.events.query(n=None, item="dev", type="ergostat.queue.held")
    assert len(held) == 1 and held[0]["data"]["cause"] == "usage-limit" and "held till" in held[0]["data"]["why"]
    (p.dir / aihold.FILE).write_text(json.dumps({"until": time.time() - 1, "why": "x"}))   # its reset passed
    assert holds.open(b)
    assert p.events.query(n=1, item="dev", type="ergostat.queue.resumed")[0]["data"]["why"] == "the AI hold lifted"


def test_the_reset_is_read_and_an_unreadable_one_or_file_still_holds(tmp_path):
    now = time.time()
    assert aihold.limited("You've hit your weekly limit · resets 3pm") and not aihold.limited("I read: you've hit your limit")
    assert aihold.found("Error: claude: You've hit your session limit", anywhere=True).startswith("You've hit")
    h = aihold.record(tmp_path, "You've hit your limit", now=now)
    assert h["until"] == pytest.approx(now + aihold.UNREAD_HOLD) and not h["readable"] and "cannot be read" in h["why"]
    later = aihold.record(tmp_path, reset_text(now + 5 * 3600), now=now)
    assert later["until"] > h["until"] and aihold.record(tmp_path, reset_text(now + 1800), now=now) == aihold.held(tmp_path, now)
    (tmp_path / aihold.FILE).write_text("{not json")
    assert aihold.held(tmp_path, now)["until"] == pytest.approx(now + aihold.UNREAD_HOLD), "unreadable: held"


def test_the_modellers_calls_stop_at_the_limit_and_make_none_while_held(tmp_path, monkeypatch):
    p, fake = setup(tmp_path, monkeypatch, {"type": "result", "subtype": "success", "is_error": False,
                                             "result": reset_text(time.time() + 3600), "total_cost_usd": 0})
    monkeypatch.setenv("ERGOSTAT_AI", str(fake))
    monkeypatch.setenv("ERGOSTAT_STATE_DIR", str(p.dir))
    monkeypatch.setattr(md, "KEEP", {})
    with pytest.raises(Capped) as got:
        md.call("draft it", "haiku", 30, cwd=str(tmp_path))
    assert got.value.held and "held till" in str(got.value) and aihold.held(p.dir)
    with pytest.raises(Capped):
        md.call("draft it again", "haiku", 30, cwd=str(tmp_path))
    assert calls(tmp_path) == 1, "while held, no call is made"


# ---- 2. an AI block nothing bounds by money is a finding; a spend goal fails closed

GATED = """
name: gated
auxiliaries:
  ai-spend:
    unit: USD
    driven-by: [+flow.did]
    sensor: {builtin: ergostat.cost.usd, every: 5m}
stocks:
  done:
    unit: things
    sensor: {manual: true}
flows:
  did:
    to: done
goals:
  ai-budget:
    auxiliary: ai-spend
    hold: "<= 5"
blocks:
  go:
    type: expr
    in: {over: goal.ai-budget.off}
    expr: 1 - over
    out: block.dev
  dev:
    type: ai
    prompt: "Move what is waiting."
    in: block.go
    out: flow.did
"""


def findings(tmp_path, text: str) -> list:
    from ergostat.spec import load
    from ergostat.spec.findings import find
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    spec = load(tmp_path / "ergostat.yaml")
    return spec, [f for f in find(spec, extremes=False) if f.code == "ai-unbounded"]


def test_an_ai_block_with_no_budget_and_no_spend_gate_is_a_finding(tmp_path):
    (tmp_path / "a").mkdir()
    _, got = findings(tmp_path / "a", PROJECT)
    assert [f.about for f in got] == ["block.dev"] and "budget:" in got[0].message
    (tmp_path / "b").mkdir()
    _, got = findings(tmp_path / "b", PROJECT + "budget: {daily: 5, max-cost: 0.5}\n")
    assert got == []
    (tmp_path / "c").mkdir()
    spec, got = findings(tmp_path / "c", GATED)
    assert got == [], "gated on a goal on ergostat.cost.usd: bounded"
    assert spec.goals["ai-budget"].on_stale == "off", "a spend not read counts as over: the gate closes"


def test_the_modelling_templates_own_ai_tiers_are_bounded_by_their_caps(tmp_path):
    text = PROJECT.replace("  dev:\n    type: ai\n    prompt: \"Move what is waiting.\"\n    model: haiku\n"
                           "    out: flow.did\n", "  dev: {type: program, run: echo 1, out: flow.did}\n") \
        + "uses:\n  modelling:\n    use: modelling\n    with:\n      ai: true\n"
    spec, got = findings(tmp_path, text)
    assert any(b.type == "ai" for b in spec.blocks.values()), "the template's AI tiers are there"
    assert got == [], [f.message for f in got]


# ---- 3. an hour's timeout

def test_an_ai_block_runs_an_hour_by_default_and_its_own_timeout_wins(tmp_path):
    from ergostat.spec import load
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(PROJECT.replace(
        "flows:\n", "flows:\n  a: {to: done}\n  b: {to: done}\n").replace(
        "    out: flow.did\n", "    out: flow.did\n  short:\n    type: ai\n    prompt: x\n    timeout: 2m\n    out: flow.a\n"
        "  prog: {type: program, run: echo 1, out: flow.b}\n")))
    spec = load(tmp_path / "ergostat.yaml")
    assert spec.blocks["dev"].timeout == 3600.0 and spec.blocks["short"].timeout == 120.0
    assert spec.blocks["prog"].timeout == 300.0


# ---- 4. refused tool calls counted, and the session told what to do

def test_refused_tool_calls_are_counted_on_the_runs_end(tmp_path, monkeypatch):
    p, _ = setup(tmp_path, monkeypatch, {"type": "result", "subtype": "success", "result": "done", "total_cost_usd": 0.01,
                                          "permission_denials": [{"tool_name": "Bash", "tool_use_id": "t1",
                                                                  "tool_input": {"command": "git push"}},
                                                                 {"tool_name": "Bash", "tool_use_id": "t2"},
                                                                 {"tool_name": "WebFetch", "tool_use_id": "t3"}]})
    Engine(p, say=lambda s: None).run_block(p.model.spec.blocks["dev"], "schedule")
    end = p.events.query(n=1, item="dev", type="agent.ran,agent.failed")[0]
    assert end["data"]["ai"]["denials"] == 3 and end["data"]["ai"]["denied"] == ["Bash", "WebFetch"]
    assert "refused" in eng.AI_FOOTER and "never work round" in eng.AI_FOOTER and "where you stopped" in eng.AI_FOOTER


# ---- 5. kept session copies pruned by age and size

def test_kept_session_copies_are_pruned_by_age_and_total_size(tmp_path):
    from ergostat.storage import parse
    d = tmp_path / "sessions"
    d.mkdir()
    now = time.time()
    for name, age, size in (("old.jsonl", 40 * 86400, 10), ("big1.jsonl", 3 * 86400, 600), ("big2.jsonl", 2 * 86400, 600),
                            ("live.jsonl", 60, 600), ("other.txt", 90 * 86400, 10)):
        (d / name).write_bytes(b"x" * size)
        os.utime(d / name, (now - age, now - age))
    gone = sessionlog.prune(tmp_path, 30 * 86400, 1300, now=now)
    assert gone == ["old.jsonl", "big1.jsonl"], "past its age, then the oldest past the total; a live one kept"
    assert sorted(x.name for x in d.iterdir()) == ["big2.jsonl", "live.jsonl", "other.txt"]
    problems: list = []
    s = parse({"logs": {"sessions": "7d", "sessions-size": "500MB"}}, problems)
    assert not problems and s.logs["sessions"] == 7 * 86400 and s.logs["sessions-size"] == 500 * 2**20
    assert parse({}, []).logs["sessions"] == 30 * 86400 and parse({}, []).logs["sessions-size"] == 2 * 2**30


# ---- 6. the hold lifted before its reset: by the owner, or by another sign-in

def _held(tmp_path, monkeypatch, **env):
    for k in aihold.TOKENS:
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    tmp_path.mkdir(parents=True, exist_ok=True)
    p, _ = setup(tmp_path, monkeypatch, {"type": "result", "result": "ok", "total_cost_usd": 0.01})
    aihold.record(p.dir, reset_text(time.time() + 6 * 3600), p.events, block="dev")
    return p


def test_ergostat_ai_resume_lifts_the_hold_recorded_as_the_owners_and_the_next_call_tests_it(tmp_path, monkeypatch):
    from ergostat.cli import main
    p = _held(tmp_path, monkeypatch, CLAUDE_CODE_OAUTH_TOKEN="sk-ant-oat01-first")
    assert aihold.held(p.dir)
    monkeypatch.delenv("ERGOSTAT_SOCKET", raising=False)
    monkeypatch.chdir(tmp_path / "proj")
    assert main(["ai", "resume", "--note", "a new token"]) == 0
    assert aihold.held(p.dir) is None
    r = p.events.query(n=None, item=aihold.ITEM, type=aihold.RESUMED)
    assert len(r) == 1 and r[0]["source"] == "person" and r[0]["data"]["by"] == "owner"
    assert "a new token" in r[0]["data"]["why"] and "usage limit" in r[0]["data"]["held"]
    assert main(["ai", "resume"]) == 0 and len(p.events.query(n=None, item=aihold.ITEM, type=aihold.RESUMED)) == 1
    n = calls(tmp_path)                                        # the next AI call runs, and tests it
    (tmp_path / "result.json").write_text(json.dumps({"type": "result", "subtype": "success", "is_error": False,
                                                      "result": reset_text(time.time() + 3600), "total_cost_usd": 0}))
    Engine(p, say=lambda s: None).run_block(p.model.spec.blocks["dev"], "schedule")
    assert calls(tmp_path) == n + 1 and aihold.held(p.dir), "it met the limit again: held again, as before"
    assert len(p.events.query(n=None, item=aihold.ITEM, type=aihold.HELD)) == 2


def test_the_inbox_offers_to_resume_it_and_the_answer_is_the_owners(tmp_path, monkeypatch):
    from ergostat.inbox import answer, entries, history
    p = _held(tmp_path, monkeypatch)
    got = [e for e in entries.entries(p, p.model.spec) if e["kind"] == "ai"]
    assert len(got) == 1 and got[0]["buttons"] == [{"verb": "approve", "label": "Resume the AI now"}]
    assert got[0]["type"] == "action" and "held till" in got[0]["summary"] and "setup-token" in got[0]["waits"]
    out = answer.answer(p, p.model.spec, got[0]["id"], "approve", by="owner")
    assert out["said"].startswith("resumed") and aihold.held(p.dir) is None
    assert p.events.query(n=1, item=aihold.ITEM, type=aihold.RESUMED)[0]["data"]["by"] == "owner"
    assert not [e for e in entries.entries(p, p.model.spec) if e["kind"] == "ai"]
    assert history.how(p, p.model.spec, got[0]["id"])[:2] == ("approved", "owner")


def test_an_engine_that_starts_with_another_sign_in_lifts_the_hold(tmp_path, monkeypatch):
    p = _held(tmp_path, monkeypatch, CLAUDE_CODE_OAUTH_TOKEN="sk-ant-oat01-first")
    h = aihold.held(p.dir)
    assert h["sign_in"].startswith("env:CLAUDE_CODE_OAUTH_TOKEN:") and "first" not in json.dumps(h), "a hash, never it"
    assert aihold.at_start(p.dir, p.events) is None and aihold.held(p.dir), "the same sign-in: it stands"
    assert aihold.at_start(p.dir, p.events, env={"CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-oat01-second"})
    assert aihold.held(p.dir) is None
    r = p.events.query(n=1, item=aihold.ITEM, type=aihold.RESUMED)[0]
    assert r["data"]["by"] == "ergostat" and r["source"] == "ergostat" and "another sign-in" in r["data"]["why"]
    p2 = _held(tmp_path / "b", monkeypatch, CLAUDE_CODE_OAUTH_TOKEN="sk-ant-oat01-first")   # through the engine's start
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-second")
    e = Engine(p2, say=lambda s: None)
    try:
        e.start_all()
        assert aihold.held(p2.dir) is None
    finally:
        e.close()


def test_a_hold_with_no_sign_in_or_one_that_cannot_be_told_stands(tmp_path, monkeypatch):
    p = _held(tmp_path, monkeypatch)                         # no token, and CLAUDE_CONFIG_DIR has no login
    assert "sign_in" not in aihold.held(p.dir)
    assert aihold.at_start(p.dir, p.events, env={"CLAUDE_CODE_OAUTH_TOKEN": "x"}) is None and aihold.held(p.dir)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    (home / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "a-1", "organizationUuid": "o-1"}}))
    one = aihold.sign_in({"CLAUDE_CONFIG_DIR": str(home)})
    assert one.startswith("login:") and "a-1" not in one
    (home / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "a-2", "organizationUuid": "o-1"}}))
    assert aihold.sign_in({"CLAUDE_CONFIG_DIR": str(home)}) != one
    assert aihold.sign_in({"CLAUDE_CONFIG_DIR": str(tmp_path / "nowhere")}) is None
