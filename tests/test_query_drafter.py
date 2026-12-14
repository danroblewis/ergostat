"""The query drafter (the owner, 2026-11-30: a `# ... !!make` comment line in a query box, run, drafts the query): an AI
agent that tries queries, drafts one, has it run and checked against the kind it chose, and tries again when it does
not pass; recorded as a run and a session with its cost; off, it says so and nothing runs (ergostat/query/drafter.py).
No test spends AI: tests/fake_ai.py answers as scripted."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.query import drafter as dr
from ergostat.store import Project
from ergostat.web.server import Live

from .test_series import MODEL

FAKE = Path(__file__).with_name("fake_ai.py")
AI = "uses:\n  modelling:\n    use: modelling\n    with:\n      ai: true\n      ai-daily: 5\n"
ASK = "# a histogram of the open prs !!make\n"
GOOD_SQL = "select id, events from item_list where materialization = 'pr'"


def project(tmp_path, ai: bool | None = True) -> Project:
    text = MODEL + ("" if ai is None else AI if ai else "uses:\n  modelling:\n    use: modelling\n")
    (tmp_path / "ergostat.yaml").write_text(text)
    p = Project(mdl.load(tmp_path))
    now = time.time()
    for n in range(3):
        p.events.add("pr.opened", item=f"pr/{n}", at=now - 600 + n)
    return p


def scripted(tmp_path, monkeypatch, answers) -> Path:
    f = tmp_path / "answers.json"
    f.write_text(json.dumps(answers))
    monkeypatch.setenv("ERGOSTAT_AI", str(FAKE))
    monkeypatch.setenv("ERGOSTAT_FAKE_AI", str(f))
    return f


def prompts(f: Path) -> list[str]:
    p = Path(str(f) + ".prompts")
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def test_the_request_is_the_make_line_and_the_comment_stays():
    assert dr.asked("  # a histogram of x !!make  \nselect 1") == ("a histogram of x", "# a histogram of x")
    assert dr.asked("# just a comment\nselect 1") is None
    assert dr.asked("select 1 -- !!make") is None


def test_it_tries_drafts_is_told_why_a_draft_fails_and_keeps_the_one_that_passes(tmp_path, monkeypatch):
    p = project(tmp_path)
    f = scripted(tmp_path, monkeypatch, [
        {"try": {"source": "model", "query": "all | materialization pr | states | as table"}},
        {"draft": {"source": "sql", "query": "select nonsense from nowhere", "kind": "distribution"}},
        {"draft": {"source": "sql", "query": "select id, state from item_list", "kind": "distribution"}},
        {"draft": {"source": "sql", "query": GOOD_SQL, "kind": "distribution", "draw": {"value": "events", "nope": 1},
                   "why": "each pr's events, spread"}},
    ])
    got = dr.draft(Live(p), p, {"text": ASK + "select 1", "source": "sql", "kind": "table"})
    assert got["ok"] and (got["source"], got["query"], got["kind"]) == ("sql", GOOD_SQL, "distribution")
    assert got["draw"] == {"value": "events"}                               # only the options the kind takes
    assert got["text"] == "# a histogram of the open prs\n" + GOOD_SQL        # the comment stays, without !!make
    assert got["turns"] == 4 and got["cost_usd"] == pytest.approx(0.04) and got["rung"] == dr.RUNG
    said = prompts(f)
    assert "a histogram of the open prs" in said[0] and "materialization `pr`" in said[0]
    assert "ergostat ran it: shape table" in said[1]                       # the try's answer, shown to it
    assert "error:" in said[2] and "It does not pass" in said[2]           # the bad SQL's error
    assert "a distribution needs a number" in said[3]                      # the wrong shape for its kind
    # recorded: its run (its cost in the costs) and its session, the transcript's lines as events
    from ergostat.costs import record
    ran = p.events.query(n=None, item="query-drafter", type="agent.ran")
    assert len(ran) == 1 and record.numbers(ran[0])["cost_usd"] == pytest.approx(0.04)
    s = got["session"]
    assert s.startswith("session/query-drafter-")
    assert [e["type"] for e in p.events.query(n=None, item=s, type="session.*")] == ["session.started", "session.ran"]
    lines = p.events.query(n=None, item=s, type="claude.*")
    assert len(lines) == 9 and (Path(p.dir) / "sessions" / f"{s.split('/', 1)[1]}.jsonl").read_text().count("\n") == 9
    # counted against modelling's ai-daily
    from ergostat.numbers import modeller_spend
    assert modeller_spend.spent(p) == pytest.approx(0.04)


def test_after_three_failed_drafts_it_says_why_and_drafts_nothing(tmp_path, monkeypatch):
    p = project(tmp_path)
    scripted(tmp_path, monkeypatch, [{"draft": {"source": "sql", "query": "select id from item_list", "kind": "graph"}}])
    got = dr.draft(Live(p), p, {"text": ASK})
    assert not got["ok"] and got["turns"] == dr.DRAFTS
    assert "3 drafts did not pass" in got["error"] and "graph" in got["error"]
    assert p.events.query(n=None, item="query-drafter", type="agent.failed")
    assert p.events.query(n=None, item=got["session"], type="session.failed")


def test_with_ai_off_it_says_so_and_nothing_runs(tmp_path, monkeypatch):
    for ai, words in ((False, "AI is off in this project: ai: false"), (None, "no modelling with ai: true")):
        d = tmp_path / str(ai)
        d.mkdir()
        p = project(d, ai)
        f = scripted(d, monkeypatch, ["never asked"])
        with pytest.raises(dr.Off, match=words):
            dr.draft(Live(p), p, {"text": ASK})
        assert prompts(f) == [] and not p.events.query(n=None, item="query-drafter")
    code, said = dr.post(Live(p), json.dumps({"text": ASK}).encode(), 3600)
    assert code == 409 and said["off"] is True


def test_a_comment_line_is_ignored_by_every_source(tmp_path):
    p = project(tmp_path, None)
    live = Live(p)
    for source, text in (("sql", "select count(*) as n from item_list"), ("model", "all | where kind = stock | as table"),
                         ("events", "type == 'pr.opened'")):
        r = dr.run_query(live, p, source, "# a note\n" + text, "", 3600)
        assert not r.get("error"), (source, r.get("error"))
