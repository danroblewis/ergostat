"""What a block made (the owner, 2026-12-01: "what I actually want to see is the artifacts that it's produced ... a
query where I want to find the materializations that the events of the page-drafter's runs are producing"): the model
query's ``made`` after blocks, a row per item their runs' events landed on, followed by ``causedby`` from each run (and
through events about no item, as the process map's caused edges), from the record's index. No test spends AI:
tests/fake_ai.py answers the page drafter as scripted."""
from __future__ import annotations

import json
import time

from ergostat.query import drafter as qd
from ergostat.query import pagedrafter as pd
from ergostat.web.server import Live

from .test_page_drafter import COUNT, GOOD, dashboard, project
from .test_query_drafter import scripted


def ask(p, text: str) -> dict:
    r = qd.run_query(Live(p), p, "model", text, "", 86400, {})
    assert not r.get("error"), r.get("error")
    return r


def rows(r: dict) -> list[dict]:
    names = [c["name"] for c in r["columns"]]
    return [dict(zip(names, x, strict=False)) if isinstance(x, list) else x for x in r["rows"]]


def run_of(p, block: str, at: float, made: list[tuple[str, str]], hop: tuple[str, str] | None = None) -> str:
    """A program block's run, as the engine records one: its start, what it printed (caused by it), its end."""
    run = p.events.add("agent.started", item=block, source="ergostat", at=at, data={"trigger": "schedule"})["id"]
    for t, it in made:
        p.events.add(t, item=it, source=block, causedby=run, at=at + 1)
    if hop:                                           # (about no item, then what it caused: one step further)
        mid = p.events.add("budget.call", item=block, source="ergostat", causedby=run, at=at + 1)["id"]
        p.events.add(hop[0], item=hop[1], source=block, causedby=mid, at=at + 2)
    p.events.add("agent.ran", item=block, source="ergostat", causedby=run, at=at + 3, data={"exit": 0})
    return run


def test_made_lists_each_item_a_block_s_runs_made_newest_first_with_its_materialization_state_and_run(tmp_path):
    p = project(tmp_path, ai=False)
    now = time.time()
    one = run_of(p, "nudge", now - 500, [("pr.review-asked", "pr/0"), ("pr.review-asked", "pr/1")])
    two = run_of(p, "nudge", now - 100, [("pr.merged", "pr/0")], hop=("pr.closed", "pr/2"))
    p.events.add("pr.closed", item="pr/1", at=now - 50)            # (the owner's, no run's: not counted)
    got = rows(ask(p, "all | where kind = block and name = nudge | made | as table"))
    by = {r["item"]: r for r in got}
    assert set(by) == {"pr/0", "pr/1", "pr/2"}
    assert [r["item"] for r in got][0] in ("pr/0", "pr/2") and got[-1]["item"] == "pr/1"     # newest first
    assert by["pr/0"]["events"] == 2 and by["pr/0"]["materialization"] == "pr" and by["pr/0"]["state"] == "merged"
    assert by["pr/0"]["run"] == f"ergostat.run/nudge/{two}" and by["pr/1"]["run"] == f"ergostat.run/nudge/{one}"
    assert by["pr/1"]["events"] == 1 and by["pr/1"]["state"] == "closed"     # (its state now, whoever moved it)
    assert by["pr/2"]["events"] == 1 and by["pr/2"]["first"] >= now - 100   # (through an event about no item)
    assert all(r["block"] == "nudge" and r["n"] == 1 for r in got)
    assert by["pr/0"]["about"] is None
    # grouped by materialization, and filtered
    piv = ask(p, "all | where kind = block and name = nudge | made | show materialization, n | as pivot")
    assert piv["shape"] == "pivot"
    assert [r["item"] for r in rows(ask(p, "all | where kind = block and name = nudge | made | where state = review "
                                            "| as table"))] == []
    assert {r["item"] for r in rows(ask(p, "all | where kind = block and name = nudge | made | where materialization = pr "
                                           "| show item, events | as table"))} == {"pr/0", "pr/1", "pr/2"}
    # another block made nothing; no block selected: no rows, never an error
    assert rows(ask(p, "(all; ergostat) | where kind = block and name = page-drafter | made | as table")) == []
    assert rows(ask(p, "all | where kind = goal and name = nope | made | as table")) == []


def test_the_page_drafter_s_page_lists_the_questions_it_drafted(tmp_path, monkeypatch):
    """questions-answered: the page drafter's drafts, each question with its state (drafted, kept), traced to the run."""
    p = project(tmp_path)
    live = Live(p)
    scripted(tmp_path, monkeypatch, [dashboard({"title": "How many", "source": "sql", "query": COUNT, "kind": "stat"},
                                               {"title": "Which", "source": "sql", "query": GOOD, "kind": "table"})])
    a = pd.answer(live, p, {"question": "how many prs are open"})
    b = pd.answer(live, p, {"question": "which prs are stuck"})
    pd.post(live, "page/kept", json.dumps({"of": a["of"], "level": "new", "rung": "ai", "panels": a["panels"]}).encode(), 3600)
    got = rows(ask(p, "(all; ergostat) | where kind = block and name = page-drafter | made | where materialization = ergostat.question "
                      "| as table"))
    by = {r["item"]: r for r in got}
    assert set(by) == {a["of"], b["of"]}
    assert by[a["of"]]["state"] == "kept" and by[b["of"]]["state"] == "drafted"
    assert by[a["of"]]["name"] == "how many prs are open" and by[a["of"]]["about"] == "Open prs"   # (its words; its draft's)
    assert by[a["of"]]["title"] == "Open prs" and by[a["of"]]["run"].startswith("ergostat.run/page-drafter/")
    # and its sessions, made by the same runs, are kept apart by materialization
    allof = rows(ask(p, "(all; ergostat) | where kind = block and name = page-drafter | made | as table"))
    assert {r["materialization"] for r in allof} == {"ergostat.question", "session"}
    # what it made, then those items' events
    ev = ask(p, "(all; ergostat) | where kind = block and name = page-drafter | made | where materialization = ergostat.question "
                "| events | as log")
    assert ev["shape"] == "log"


def test_a_question_is_named_by_its_words_shortened(tmp_path):
    """A question's item says its words, never its hash: its page's head, a link to it, What it made."""
    from ergostat.spec import items as its
    p = project(tmp_path, ai=False)
    short = pd.asked(p, "which of my goals are stuck?", "", "", "", "owner")
    long = pd.asked(p, "why " + "is the queue of open pull requests growing " * 4 + "today", "", "", "", "owner")
    kinds = p.model.spec.items
    assert its.display_name(kinds[pd.MATERIALIZATION], its.one(p.events, p.model.spec, short)) == "which of my goals are stuck?"
    got = its.display_name(kinds[pd.MATERIALIZATION], its.one(p.events, p.model.spec, long))
    assert got.endswith("…") and len(got) <= 80 and got.startswith("why is the queue") and not got[:-1].endswith(" ")
    rows_ = rows(ask(p, f"all | item {short} | items | show name | as table"))
    assert rows_[0]["name"] == "which of my goals are stuck?"
