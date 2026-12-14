"""Every AI agent's session is kept, with no YAML (sessionlog.py): an ``ai`` block's own ``claude -p`` and the modelling
tiers' calls are given a session id, Claude Code's file for it is copied (the token scrubbed) and read into the record as
``claude.*`` events about the run's session item, the built-in ``session`` materialization folds them into the conversation,
and the agent's and the run's pages ask for them (``GET /api/events?sessions=``)."""

import json
import shlex
import sys
import textwrap

from ergostat import model as mdl
from ergostat import sessionlog
from ergostat import transcripts as tr
from ergostat.numbers import modeller as md
from ergostat.spec import engine as eng
from ergostat.spec import items as its
from ergostat.spec.engine import Engine
from ergostat.spec.runitems import id_of
from ergostat.store import Project

TOKEN = "sk-ant-oat01-secret-token-for-the-test"

# a stand-in named claude: writes the session's file where Claude Code would (its --session-id, $CLAUDE_CONFIG_DIR,
# the folder it runs in), saying the token it was given, then prints its result as JSON
FAKE = r'''#!{py}
import json, os, re, sys
prompt = sys.stdin.read()
a = sys.argv[1:]
sid = a[a.index("--session-id") + 1] if "--session-id" in a else None
if sid:
    d = os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "projects", re.sub(r"[^A-Za-z0-9-]", "-", os.path.realpath(os.getcwd())))
    os.makedirs(d, exist_ok=True)
    lines = [
        {"type": "user", "uuid": "u1", "parentUuid": None, "message": {"role": "user", "content": "Move what is waiting."}},
        {"type": "assistant", "uuid": "a1", "parentUuid": "u1", "message": {"id": "m1", "role": "assistant",
         "content": [{"type": "text", "text": "I cannot: the token " + os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "") + " is mine."},
                     {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}],
         "usage": {"input_tokens": 10, "output_tokens": 5}}},
        {"type": "user", "uuid": "r1", "parentUuid": "a1", "message": {"role": "user",
         "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "x" * 9000}]}},
    ]
    with open(os.path.join(d, sid + ".jsonl"), "w") as f:
        f.write("".join(json.dumps(x) + "\n" for x in lines))
print(json.dumps({"type": "result", "result": "cannot", "total_cost_usd": 0.02, "num_turns": 2,
                  "usage": {"input_tokens": 10, "output_tokens": 5}}))
'''

PROJECT = """
name: kept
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


def setup(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "claude"
    fake.write_text(FAKE.replace("{py}", sys.executable))
    fake.chmod(0o755)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", TOKEN)
    (tmp_path / "proj").mkdir()
    (tmp_path / "proj" / "ergostat.yaml").write_text(textwrap.dedent(PROJECT))
    return Project(mdl.load(tmp_path / "proj")), fake


def test_an_ai_blocks_session_ends_up_as_claude_events_on_its_runs_session_item(tmp_path, monkeypatch):
    p, fake = setup(tmp_path, monkeypatch)
    monkeypatch.setattr(eng, "AI_COMMAND", f"{shlex.quote(str(fake))} -p")
    Engine(p, say=lambda s: None).run_block(p.model.spec.blocks["dev"], "schedule")
    run = p.events.query(n=1, item="dev", type="agent.started")[0]["id"]
    item = f"session/dev-{run[:8]}"
    started = p.events.query(n=1, item=item, type="session.started")[0]
    assert started["causedby"] == run and started["data"]["block"] == "dev" and started["data"]["model"] == "haiku"
    end = p.events.query(n=1, item=item, type="session.ran,session.failed")[0]
    assert end["type"] == "session.ran" and end["data"]["lines"] == 3
    ran = p.events.query(n=1, item="dev", type="agent.ran")[0]
    assert ran["data"]["ai"]["items"] == [item], "the run names its session: its object links it"

    kept = (p.dir / "sessions" / f"dev-{run[:8]}.jsonl").read_text()
    assert TOKEN not in kept and "[token]" in kept, "the token scrubbed"
    assert tr.Ingester(p, p.model.spec).once() == 3
    evs = p.events.query(n=None, item=item, type="claude.*")
    assert [e["type"] for e in evs] == ["claude.message", "claude.tool-use", "claude.tool-result"]
    assert all(TOKEN not in json.dumps(e) for e in evs)
    res = evs[2]["data"]["tool_results"][0]
    assert res["truncated"] and len(res["text"]) == tr.LIMIT, "a big text keeps its head"

    f = its.detail(p.events, p.model.spec, item)["fields"]      # the built-in materialization folds the conversation
    assert [m["role"] for m in f["messages"]] == ["user", "assistant"] and "I cannot" in f["messages"][1]["text"]
    assert [c["name"] for c in f["tool_calls"]] == ["Bash"] and f["tool_results"][0]["tool_use_id"] == "t1"
    assert f["tokens_in"] == 10 and f["tokens_out"] == 5 and f["turns"] == 2

    for asked in ("dev", "ergostat.agent/dev", id_of("dev", run), item):   # the agent's, the run's and its own page
        assert sessionlog.sessions_of(p.events, asked) == [item], asked
        assert [e["type"] for e in sessionlog.conversation(p.events, asked, 80)] == [e["type"] for e in evs]
    assert sessionlog.sessions_of(p.events, "ergostat.run/dev/nope") == []


def test_a_live_session_is_read_as_it_grows_and_its_end_reads_the_rest(tmp_path, monkeypatch):
    p, _ = setup(tmp_path, monkeypatch)
    ing = tr.Ingester(p, p.model.spec)
    assert ing.once() == 0                                      # (the first look)
    k = sessionlog.Kept(p, "session/dev-live", "dev", model="haiku", run="r1", block="dev", cwd=str(tmp_path),
                        env={"CLAUDE_CODE_OAUTH_TOKEN": TOKEN, "CLAUDE_CONFIG_DIR": str(tmp_path / "home")}).started()
    k.src.parent.mkdir(parents=True, exist_ok=True)
    line = {"type": "user", "uuid": "u1", "message": {"role": "user", "content": f"hello {TOKEN}"}}
    k.src.write_text(json.dumps(line) + "\n")
    k.copy.step()
    assert ing.once() == 1, "a new session's item is read once its start is in the record"
    with open(k.src, "a") as f:
        f.write(json.dumps({**line, "uuid": "u2", "message": {"role": "user", "content": "more"}}) + "\n")
    k.ended({"result": "ok", "total_cost_usd": 0.01})
    assert ing.once() == 1, "its end makes the last of it read"
    assert p.events.query(n=1, item="session/dev-live", type="session.ran")[0]["data"]["cost_usd"] == 0.01
    assert all(TOKEN not in json.dumps(e) for e in p.events.query(n=None, item="session/dev-live"))


def test_a_modelling_tiers_calls_are_kept_as_sessions_of_its_run(tmp_path, monkeypatch):
    p, fake = setup(tmp_path, monkeypatch)
    monkeypatch.setenv("ERGOSTAT_AI", str(fake))
    monkeypatch.setenv("ERGOSTAT_RUN", "abcdef0123")
    monkeypatch.setenv("ERGOSTAT_BLOCK", "modelling-draft")
    monkeypatch.setattr(md, "KEEP", {})
    md.keep_sessions(p, "drafter")
    got = md.call("draft it", "haiku", 30, cwd=str(tmp_path))
    assert got["result"] == "cannot" and not got.get("error")
    item = "session/drafter-abcdef01-1"
    end = p.events.query(n=1, item=item, type="session.ran")[0]
    assert end["causedby"] == "abcdef0123" and end["source"] == "modelling-draft" and end["data"]["cost_usd"] == 0.02
    tr.Ingester(p, p.model.spec).once()
    f = its.detail(p.events, p.model.spec, item)["fields"]
    assert "I cannot" in f["messages"][1]["text"], "why the drafter said cannot, readable"


def test_the_modelling_template_has_no_sessions_option_now():
    from pathlib import Path
    text = (Path(md.__file__).parent.parent / "library" / "templates" / "modelling" / "template.yaml").read_text()
    assert "${sessions}" not in text and "\n  sessions:" not in text
