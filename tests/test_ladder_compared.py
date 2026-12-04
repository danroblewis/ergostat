"""The operator reviews a role's shadow runs (docs/bible/proposals/ladder-moves.md; the owner, 2026-12-01): the model
query step ``compared`` after a block, a row per comparison on its move down the ladder, newest first, from the role's
own ``ladder.compared`` paired with the candidate's ``ladder.decided`` (by the role's item, never a scan): when, the
item, what the incumbent did, what the candidate would have, agreed or not, what differed, and both runs; the agent
page's "Its comparisons", filterable to the disagreements by its variable."""

from __future__ import annotations

import json
import time
from pathlib import Path

from ergostat.spec.dashboards import kind_of
from ergostat.ladder import core
from ergostat.modelquery.answer import answer
from ergostat.modelquery.select import ALL
from ergostat.web.server import Live

from .test_ladder_engine import project, run

DESIGNS = Path(__file__).resolve().parents[1] / "ergostat" / "web" / "ui" / "src" / "lib" / "designs"


def rows(p, q: str, values: dict | None = None):
    now = time.time()
    got = answer(Live(p), p, q, values or {}, now - 3600, now + 60, 60, time.monotonic() + 10, False)
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=True)) for r in got["rows"]]


def test_each_shadow_run_is_a_row_with_both_decisions_and_both_runs(tmp_path):
    p = project(tmp_path, 2, 3, "shadow")                    # the candidate moves 3 where the role moves 2: disagree
    run(p)
    got = rows(p, "all | where kind = block and name = sorter | compared | as table")
    (r,) = got
    assert r["incumbent"] == "flow.done 2" and r["candidate"] == "flow.done 3" and r["agreed"] == "disagreed"
    assert r["differed"] == "what it commands" and r["by"] == "sorter-rule" and r["phase"] == "shadow"
    started = {e["id"] for e in p.events.query(n=None, type="agent.started")}
    assert r["incumbent run"].startswith("ergostat.run/sorter/") and r["incumbent run"].rsplit("/", 1)[1] in started
    assert r["candidate run"].startswith("ergostat.run/sorter-rule/") and r["candidate run"].rsplit("/", 1)[1] in started
    assert rows(p, "all | where kind = block and name = sorter-rule | compared | as table")[0]["role"] == "sorter"


def test_newest_first_filtered_to_the_disagreements_with_what_differed_per_field(tmp_path):
    p = project(tmp_path, 2, 2, "shadow")
    t = time.time() - 600
    for i, ok in enumerate([True, False, True]):
        core.decided(p, "sorter", "sorter-rule", "shadow", f"ticket/{i}", {"verdict": "billing" if ok else "support"},
                     run=f"r{i}", own_run=f"c{i}", at=t + i)
        core.compared(p, "sorter", f"ticket/{i}", ok, {"decision": {"verdict": "billing"}, "by": "sorter"}, at=t + i,
                      effects=None if ok else {"decision": False, "items": [0, 1], "fields": {"routed-ticket.queue": [0, 1]},
                                               "differ": [{"item": f"ticket/{i}", "field": "queue",
                                                           "incumbent": "billing", "candidate": "support"}]})
    q = "all | where kind = block and name = sorter | compared | where agreed = $compared | as table"
    got = rows(p, q, {"compared": ALL})                       # (all: nothing filtered)
    assert [r["item"] for r in got] == ["ticket/2", "ticket/1", "ticket/0"]
    (r,) = rows(p, q, {"compared": "disagreed"})
    assert r["item"] == "ticket/1" and r["differed"] == "decision billing → support; queue billing → support"
    assert r["candidate run"] == "ergostat.run/sorter-rule/c1" and r["incumbent run"] == "ergostat.run/sorter/r1"


def test_the_agent_page_shows_its_comparisons_filterable_to_disagreements():
    agent = json.loads((DESIGNS / "current.json").read_text())["pages"]["agent"]
    (x,) = [x for x in agent["panels"] if x["id"] == "comparisons"]
    assert kind_of(x) == "table" and x["quiet"]
    assert x["query"]["model"].endswith("compared | where agreed = $compared | as table")
    assert agent["variables"]["compared"]["values"] == ["disagreed", "agreed"]


def test_the_ladder_list_says_each_roles_rung_candidate_phase_and_next_step_and_when(tmp_path):
    p = project(tmp_path, 2, 2, "shadow")
    run(p)
    lists = json.loads((DESIGNS / "current.json").read_text())["lists"]["ergostat.ladder"]
    (x,) = [x for x in lists["panels"] if x["id"] == "roles"]
    got = rows(p, x["query"]["model"], {"slice": "/ergostat.ladder"})       # (the list's page: its address its $slice)
    (r,) = [r for r in got if r["name"] == "sorter"]
    assert r["moving to"] == "sorter-rule" and r["ladder phase"] == "shadow" and r["agreement said"].startswith("matched 1 of")
    assert r["ladder next"] == "approval of every one of sorter-rule's actions"
    assert r["ladder when"].startswith(f"after {19} more compared, if 90% agree (now matched 1 of the 1 sampled)")


def test_a_run_started_by_an_event_about_no_item_is_about_the_one_item_it_made():
    from ergostat.ladder.engine import about_of
    made = {"events": [{"type": "ticket.routed", "item": "ticket/812", "data": {"queue": "billing"}}]}
    assert about_of({"event": {"item": None}}, "abc123", made) == "ticket/812"
    assert about_of({"event": {"item": "desk/1"}}, "abc123", made) == "desk/1"
    two = {"events": [*made["events"], {"type": "ticket.routed", "item": "ticket/9", "data": {}}]}
    assert about_of({}, "abc123def4567", two) == "run/abc123def456"
