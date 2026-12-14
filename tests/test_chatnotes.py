"""The notes in a conversation's margin (ergostat/chatnotes.py; the owner, 2026-12-05): each says how it was linked,
by an id (exact), by the session's hold on an item (a frame), or seen afterwards (inferred), and never from the words
a message says."""

import json
import textwrap
import time

from ergostat import chatnotes
from ergostat import model as mdl
from ergostat import transcripts as tr
from ergostat.modelquery.answer import transcript
from ergostat.store import Project

MODEL = """
name: notes
materializations:
  change:
    query: key.startswith('change/')
    fields:
      state: {values: [open, merged]}
      branch: text
      file: text
    events:
      opened: {when: type == 'change.opened', '...': data, state: set('open')}
      merged: {when: type == 'change.merged', state: set('merged')}
"""
SESSION = "session/worker-n1"


def project(tmp_path) -> Project:
    root = tmp_path / "m"
    root.mkdir()
    (root / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    return Project(mdl.load(root))


def line(kind, content, uid, parent=None):
    return {"type": kind, "uuid": uid, "parentUuid": parent, "timestamp": "2026-12-05T10:00:00Z",
            "message": {"role": kind, "content": content}}


def said(p, lines, workdir="/w"):
    p.events.add("session.started", item=SESSION, source="worker", data={"role": "worker", "workdir": workdir})
    seen: set = set()
    p.events.add_many([{**tr.line_event(SESSION, json.dumps(x), n, "f.jsonl", seen, time.time()), "source": "worker"}
                       for n, x in enumerate(lines, 1)])
    return transcript(p.events.query(n=None, item=SESSION), p)


def notes_of(got) -> dict:
    return {c["id"]: c.get("notes") for e in got["events"] if e["type"] == "claude.tool-use"
            for c in e["data"]["tool_calls"]}


def test_a_bash_edit_or_write_call_is_noted_with_the_items_its_objects_are_or_name(tmp_path):
    p = project(tmp_path)
    p.events.add("change.opened", item="change/1", source="feed", data={"branch": "fix-login", "file": "src/login.py"})
    p.events.add("change.opened", item="change/2", source="feed", data={"branch": "other", "file": "src/other.py"})
    p.events.add("change.opened", item="change/3", source="feed", data={"branch": "third"})
    got = said(p, [
        line("user", "go", "u1"),
        line("assistant", [{"type": "tool_use", "id": "toolu_e", "name": "Edit",
                            "input": {"file_path": "/w/src/login.py", "old_string": "a", "new_string": "b"}}], "a1", "u1"),
        line("user", [{"type": "tool_result", "tool_use_id": "toolu_e", "content": "ok"}], "r1", "a1"),
        line("assistant", [{"type": "tool_use", "id": "toolu_b", "name": "Bash",
                            "input": {"command": "git commit -am 'login' && echo change/3"}}], "a2", "r1"),
        line("user", [{"type": "tool_result", "tool_use_id": "toolu_b",
                       "content": "[fix-login 1a2b3c4] login\n 1 file changed"}], "r2", "a2"),
        line("assistant", [{"type": "tool_use", "id": "toolu_r", "name": "Read", "input": {"file_path": "/w/src/login.py"}}],
             "a3", "r2"),
        line("assistant", [{"type": "tool_use", "id": "toolu_x", "name": "Bash", "input": {"command": "ls change/9"}}],
             "a4", "a3"),
    ])
    n = notes_of(got)
    assert n["toolu_e"] == [{"item": "change/1", "how": "id", "via": "its file", "changes": []}]   # its path, relative
    assert {(x["item"], x["via"]) for x in n["toolu_b"]} == {("change/1", "its branch"), ("change/3", "named in it")}
    assert n["toolu_r"] is None                                      # a Read is not a Bash, Edit or Write
    assert n["toolu_x"] is None                                      # an id no item has: nothing
    assert all(x["how"] == "id" for v in n.values() if v for x in v)


def test_the_value_index_follows_the_record(tmp_path):
    p = project(tmp_path)
    p.events.add("change.opened", item="change/1", source="feed", data={"branch": "fix-login"})
    spec = p.model.spec
    assert chatnotes.value_index(p, spec)["fix-login"] == [("change/1", "branch")]
    p.events.add("change.opened", item="change/2", source="feed", data={"branch": "fix-login"})
    assert sorted(chatnotes.value_index(p, spec)["fix-login"]) == [("change/1", "branch"), ("change/2", "branch")]


def test_a_change_seen_soon_after_a_call_is_noted_as_seen_afterwards_never_as_caused(tmp_path):
    """Invariant 11: a change no id joins to the call, recorded about its item within the window after it, is noted
    ``seen`` (inferred); one after the window, or the call's own action's, is not."""
    p = project(tmp_path)
    p.events.add("change.opened", item="change/1", source="feed", data={"branch": "fix-login"})
    got = said(p, [line("user", "go", "u1"),
                   line("assistant", [{"type": "tool_use", "id": "toolu_b", "name": "Bash",
                                       "input": {"command": "ergostat item change/1"}}], "a1", "u1")])
    at = next(e["time"] for e in got["events"] if e["type"] == "claude.tool-use")
    p.events.add("change.merged", item="change/1", source="ci", at=at + 30)
    p.events.add("change.opened", item="change/1", source="feed", data={"file": "late.py"}, at=at + chatnotes.WINDOW + 60)
    n = notes_of(transcript(p.events.query(n=None, item=SESSION), p))["toolu_b"]
    assert [(x["item"], x["how"]) for x in n] == [("change/1", "id"), ("change/1", "seen")]
    assert n[1]["via"] == "seen afterwards" and n[1]["changes"] == [{"field": "state", "from": "open", "to": "merged"}]
