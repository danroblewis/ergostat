"""The Transcript's answer (the Design Bible C18, D8): the model query ``all | sessions | where id = $session | events |
as log`` answers a session's ``claude.*`` events, as transcripts.py records them from its JSONL, in the log shape's
*transcript* profile: oldest first, read whole (not only the window's), each event its turn, each turn its tokens in
and out, of them those from the cache, its model and its cost at that model's price, and whether the session runs."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat import transcripts as tr
from ergostat.costs.prices import estimate
from ergostat.modelquery.answer import answer
from ergostat.store import Project
from ergostat.web.server import Live

ROOT = Path(__file__).resolve().parent
NOW = time.time()
SESSION = "session/fx-1"
QUERY = "all | sessions | where id = $session | events | as log"


def line(kind, content, uid, parent=None, usage=None, mid=None, model=None):
    msg = {"role": kind, "content": content}
    if usage:
        msg.update(usage=usage, id=mid, model=model)
    return {"type": kind, "uuid": uid, "parentUuid": parent, "timestamp": "2026-11-29T07:52:00Z", "message": msg}


LINES = [
    line("user", "### Requests (1)\n1. `source: ebs-feed`", "u1"),
    line("assistant", [{"type": "thinking", "thinking": "Starting with the shape of the events."}], "a1", "u1",
         {"input_tokens": 200, "cache_read_input_tokens": 5000, "cache_creation_input_tokens": 1000, "output_tokens": 180},
         "m1", "claude-sonnet-5-5"),
    line("assistant", [{"type": "tool_use", "id": "toolu_01", "name": "Bash",
                        "input": {"command": "ergostat events shape --source ebs-feed"}}], "a2", "a1",
         {"input_tokens": 200, "cache_read_input_tokens": 5000, "cache_creation_input_tokens": 1000, "output_tokens": 180},
         "m1", "claude-sonnet-5-5"),
    line("user", [{"type": "tool_result", "tool_use_id": "toolu_01", "content": "3,674 events\n2 detail-types"}], "r1", "a2"),
    line("assistant", [{"type": "text", "text": "volume is **ready**."}], "a3", "r1",
         {"input_tokens": 10, "cache_read_input_tokens": 8000, "output_tokens": 60}, "m2", "claude-sonnet-5-5"),
]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("tx") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    p.events.add("session.started", item=SESSION, source="drafter", data={"role": "drafter", "model": "sonnet"},
                 at=NOW - 86400 * 3)                                     # long before the window asked
    seen: set = set()
    evs = [{**tr.line_event(SESSION, json.dumps(x), n, "run/sessions/fx-1.jsonl", seen, NOW - 86400 * 3),
            "source": "drafter"} for n, x in enumerate(LINES, 1)]
    p.events.add_many(evs)
    p.events.add("session.started", item="session/other", source="drafter", data={"model": "haiku"}, at=NOW - 60)
    return p, Live(p)


def ask(pl, values):
    p, live = pl
    return answer(live, p, QUERY, values, NOW - 3600, NOW, 60, time.monotonic() + 10, False)


def test_a_sessions_events_answer_its_transcript(site):
    got = ask(site, {"session": SESSION})
    assert got["shape"] == "log" and got["profile"] == "transcript" and got["order"] == "oldest"
    types = [e["type"] for e in got["events"]]
    assert types == ["session.started", "claude.message", "claude.thinking", "claude.tool-use", "claude.tool-result",
                     "claude.message"]                                   # oldest first, read whole: days old
    assert all(e["item"] == SESSION for e in got["events"])              # the one session, never the other
    byt = {e["type"]: e for e in got["events"]}
    call = byt["claude.tool-use"]["data"]["tool_calls"][0]
    assert call["name"] == "Bash" and call["input"] == {"command": "ergostat events shape --source ebs-feed"}
    assert byt["claude.tool-result"]["data"]["tool_results"][0]["tool_use_id"] == "toolu_01"
    assert byt["claude.thinking"]["data"]["thinking"][0]["text"].startswith("Starting")
    assert [m["data"]["messages"][0]["role"] for m in got["events"] if m["type"] == "claude.message"] == ["user", "assistant"]
    # causedby threads each line to its parent's event
    ids = {e["id"]: e for e in got["events"]}
    assert ids[byt["claude.tool-result"]["causedby"]]["type"] == "claude.tool-use"


def test_each_turn_has_its_tokens_and_its_cost_at_its_models_price(site):
    got = ask(site, {"session": SESSION})
    turns = got["turns"]
    assert [t["turn"] for t in turns] == [1, 2]
    one, two = turns
    assert (one["tokens_in"], one["tokens_out"], one["cache_read"]) == (6200, 180, 5000)   # m1 over two lines: once
    assert one["model"] == "claude-sonnet-5-5"
    assert one["cost"] == pytest.approx(estimate("claude-sonnet-5-5", {"input": 200, "cache_read": 5000,
                                                                       "cache_write": 1000, "output": 180}), abs=1e-6)
    assert (two["tokens_in"], two["tokens_out"]) == (8010, 60) and two["cost"] > 0
    assert [e.get("turn") for e in got["events"]] == [None, 1, 1, 1, 1, 2]     # the prompt with its first call
    assert got["session"] == {"model": "sonnet", "state": "running", "running": True}


def test_a_session_ended_is_not_running_and_a_new_prompt_starts_a_turn(tmp_path):
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    p.events.add("session.started", item=SESSION, data={"model": "haiku"})
    seen: set = set()
    more = [*LINES, line("user", "And the other one?", "u2", "a3"),
            line("assistant", [{"type": "text", "text": "Done."}], "a4", "u2", {"input_tokens": 5, "output_tokens": 2},
                 "m3")]
    p.events.add_many([tr.line_event(SESSION, json.dumps(x), n, "f.jsonl", seen, NOW) for n, x in enumerate(more, 1)])
    p.events.add("session.ran", item=SESSION, data={"turns": 3, "cost_usd": 0.05})
    got = ask((p, Live(p)), {"session": SESSION})
    assert [t["turn"] for t in got["turns"]] == [1, 2, 3]
    assert got["turns"][2]["model"] == "haiku" and got["turns"][2]["cache_read"] == 0   # no model said: the session's
    assert got["session"]["state"] == "ran" and not got["session"]["running"]


def test_no_session_chosen_says_so(site):
    from ergostat.modelquery import QueryError
    with pytest.raises(QueryError, match=r"\$session has no value"):
        ask(site, {})
    got = ask(site, {"session": "session/none"})
    assert got["events"] == [] and got["profile"] is None                 # nothing to draw: no transcript


def test_the_usage_line_keeps_what_it_is_priced_by():
    e = tr.line_event(SESSION, json.dumps(LINES[1]), 2, "f.jsonl", set(), NOW)
    assert e["data"]["usage"] == {"cache_read": 5000, "cache_write": 1000, "model": "claude-sonnet-5-5"}
    assert e["data"]["tokens_in"] == 6200
