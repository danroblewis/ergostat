"""The owner's stories (docs/stories) as reference documents for the agents that model and draft pages: shipped with
ergostat (help/stories in a wheel), listed and shown by ``ergostat help stories [N]`` and the MCP tool ``stories``."""

from __future__ import annotations

import io
import json
import re
import tomllib
from pathlib import Path

from ergostat import helpdocs
from ergostat.cli import main

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "docs" / "stories"


def test_the_stories_are_shipped_from_their_one_source():
    built = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert built["force-include"]["docs/stories"] == "ergostat/help/stories"
    assert helpdocs.stories_dir() == DIR                     # a clone reads docs/ (an install, help/stories)
    assert [s["file"] for s in helpdocs.stories()] == sorted(p.name for p in DIR.glob("[0-9][0-9]-*.md"))


def test_each_story_says_who_and_its_status_and_its_questions():
    for s in helpdocs.stories():
        assert s["title"] and s["who"] and s["status"], s["file"]
        assert s["state"] in ("built", "mockup", "draft", "approved"), s["file"]
        assert len(s["questions"]) >= 3, s["file"]               # its table: I do, I expect, the question


def test_help_lists_the_stories_and_shows_one_whole(capsys):
    assert main(["help"]) == 0 and "ergostat help stories" in capsys.readouterr().out
    assert main(["help", "stories"]) == 0
    out = capsys.readouterr().out
    for s in helpdocs.stories():
        assert f"{s['n']}. {s['title']} ({s['status']})" in out
    assert "done when:" in out
    assert main(["help", "stories", "4"]) == 0
    assert capsys.readouterr().out.startswith("# Story 4: an item's work log")
    assert main(["help", "stories", "99"]) == 2


def _mcp(tmp_path, name, args):
    from ergostat.mcp import serve
    out = io.StringIO()
    serve(tmp_path, io.StringIO(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": name, "arguments": args}}) + "\n"), out)
    return json.loads(out.getvalue().splitlines()[0])["result"]["content"][0]["text"]


def test_an_agent_reads_them_over_mcp(tmp_path):
    listed = _mcp(tmp_path, "stories", {})
    assert listed == helpdocs.stories_text() and "3. why am I asked" in listed
    assert _mcp(tmp_path, "stories", {"n": 3}).startswith("# Story 3: why am I asked")
    assert _mcp(tmp_path, "stories", {"n": 99}).startswith("no story 99")


def test_each_story_says_what_it_asks_of_a_model_citing_how():
    for s in helpdocs.stories():
        assert s["asks"].startswith(f"For modelling agents (`ergostat help stories {s['n']}`)"), s["file"]
        assert "docs/MODELLING-WELL.md" in s["asks"] or s["n"] == 2 and "docs/QUERYING.md" in s["asks"], s["file"]


# ---- the agents told: those that change structure read what each story asks; those that draft pages, their questions

TEMPLATE = ROOT / "ergostat" / "library" / "templates" / "modelling"


def test_the_agents_that_change_structure_are_given_what_each_story_asks():
    from ergostat.numbers import drafter, redesigner
    asks = helpdocs.asks_text()
    assert "### Story 4: an item's work log (built)" in asks and "inverse: sessions" in asks
    assert "For modelling agents" not in asks                          # each section's lead-in left out
    assert redesigner.guides().endswith(asks)                          # the redesigner has no tools: in its brief
    assert "Keep the owner's stories possible" in (TEMPLATE / "redesigner.md").read_text()
    assert "`stories`" in (TEMPLATE / "improver.md").read_text()      # the improver reads it over MCP
    assert any(t.endswith(" help:*)") for t in drafter.tools(Path("/x")))   # the drafter: `ergostat help stories`
    assert "ergostat help stories" in (TEMPLATE / "drafter.md").read_text()


def test_the_page_drafter_is_given_the_stories_questions(tmp_path):
    from ergostat import model as mdl
    from ergostat.query import pagedrafter as pd
    (tmp_path / "ergostat.yaml").write_text("name: x\n")
    spec = mdl.load(tmp_path).spec
    brief = pd._brief(spec, "why is job/812 stuck?", "", {}, "")
    assert helpdocs.questions_text() in brief and "One whole" not in brief
    assert "What did the blocks actually do with it?" in brief           # story 3's fifth question
    assert brief.index("## The owner's stories") < brief.index("## What the owner asked")


# ---- still possible: each story names the tests that keep it so, and its status line stays the truth

def test_each_story_names_its_tests_and_they_exist():
    for s in helpdocs.stories():
        text = s["path"].read_text()
        assert re.search(r"^Tests: ", text, re.M), f"{s['file']}: no `Tests:` line (test files or ids, or none yet)"
        for t in s["tests"]:
            file, _, name = t.partition("::")
            assert file.startswith("tests/test_") and (ROOT / file).is_file(), f"{s['file']}: {t} does not exist"
            if name:
                assert re.search(rf"^(async )?def {re.escape(name.split('[')[0])}\(", (ROOT / file).read_text(),
                                 re.M), f"{s['file']}: {t} does not exist"


def test_a_story_marked_built_has_tests_and_one_without_is_not_built():
    for s in helpdocs.stories():
        assert (s["state"] == "built") <= bool(s["tests"]), f"{s['file']} says built, with no tests"
    by = {s["n"]: s for s in helpdocs.stories()}
    assert by[5]["state"] == "mockup" and by[5]["tests"] == []        # awaiting the owner's approval (2026-12-01)
    assert {by[n]["state"] for n in (2, 3, 4)} == {"built"}


# ---- check says a built story the model makes impossible, where the model alone tells it: story 4's sessions

SESSION = """  session:
    query: key.startswith('session/')
    description: one item per Claude Code session
    formats: {transcript: claude-session}
    fields:
      state: {values: [running, ran]}
    events:
      started: {when: "type == 'session.started'", '...': data, state: set('running')}
      ran: {when: "type == 'session.ran'", '...': data, state: set('ran')}
"""
TASK = """  task:
    query: key.startswith('task/')
    description: the owner's tasks
    fields:
      state: {values: [open, done]}
    events:
      opened: {when: "type == 'task.opened'", state: set('open')}
      done: {when: "type == 'task.done'", state: set('done')}
"""


def _notes(tmp_path, *projections):
    from ergostat.spec import read
    (tmp_path / "ergostat.yaml").write_text("name: x\nprojections:\n" + "".join(projections))
    spec, problems = read(tmp_path / "ergostat.yaml")
    assert not [p for p in problems if p.level == "error"], [str(p) for p in problems if p.level == "error"]
    return [p for p in problems if p.code == "sessions-unrelated"]


def test_check_notes_sessions_related_to_no_item(tmp_path):
    from ergostat.numbers.requests import NOT_MODELLING
    got = _notes(tmp_path, SESSION, TASK)
    assert [(p.level, p.about) for p in got] == [("note", "projections.session")]
    assert "story 4" in got[0].message and "projection: task, inverse: sessions" in got[0].message
    assert "sessions-unrelated" in NOT_MODELLING                     # the owner's to say: never guessed by modelling


def test_no_note_where_story_4_is_possible_or_has_nothing_to_relate(tmp_path):
    related = SESSION + "    relations:\n      task: {projection: task, inverse: sessions}\n"
    assert _notes(tmp_path, related, TASK) == []
    assert _notes(tmp_path, SESSION, TASK + "    relations:\n      sessions: {projection: session}\n") == []
    assert _notes(tmp_path, SESSION) == []                            # nothing to relate them to
    assert _notes(tmp_path, TASK) == []                               # the built-in session: ergostat's own runs'
