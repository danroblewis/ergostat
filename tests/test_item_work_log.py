"""Story 4, an item's work log (docs/stories/04-item-work-log.md): a task's own events, its sessions' and the runs that
touched it, read through relations and never copied into it. Each gap: ``follow`` by a relation's inverse (1), ``with``
(2), ``ergostat.run``'s ``item`` kept past the cap (3), several items' events as one history (4), a run's ``log`` and an
item's work counted (6), a variable's values written out (7)."""

from __future__ import annotations

import json
import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery import QueryError
from ergostat.modelquery.answer import answer
from ergostat.spec import runitems
from ergostat.store import Project
from ergostat.web.server import Live

NOW = time.time()
MODEL = """
name: w
materializations:
  task:
    query: key.startswith('task/')
    fields:
      state: {values: [todo, doing, review, done]}
      title: text
    events:
      created: {when: "type == 'task.created'", '...': data, state: set('todo')}
      claimed: {when: "type == 'task.claimed'", '...': data, state: set('doing')}
      moved: {when: "type == 'task.moved'", '...': data, state: set('review')}
  session:
    query: key.startswith('session/')
    formats: {transcript: claude-session}
    fields:
      state: {values: [running, ran, failed]}
      role: text
      turns: integer
      cost_usd: number
      messages: {fold: append}
      tool_calls: {fold: append}
      tool_results: {fold: append}
      thinking: {fold: append}
      tokens_in: {type: integer, fold: add}
      tokens_out: {type: integer, fold: add}
    events:
      started: {when: "type == 'session.started'", '...': data, state: set('running')}
      ran: {when: "type == 'session.ran'", '...': data, state: set('ran')}
      said: {when: "type.startswith('claude.')", '...': data}
    relations:
      task: {materialization: task, inverse: sessions}
blocks:
  tester: {type: program, run: "true", every: 1h}
"""


def _build(d):
    d.mkdir(parents=True, exist_ok=True)
    (d / "ergostat.yaml").write_text(MODEL)
    p = Project(mdl.load(d))
    add = p.events.add
    add("task.created", item="task/42", source="intake", at=NOW - 7200, data={"title": "Add retries"})
    add("task.created", item="task/7", source="intake", at=NOW - 7100, data={"title": "Other"})
    add("task.claimed", item="task/42", source="runner", at=NOW - 3600, data={"claimed_by": "runner"})
    for n, (t, task) in enumerate(((NOW - 3000, "task/42"), (NOW - 1000, "task/42"), (NOW - 900, "task/7")), 1):
        s = f"session/s{n}"
        add("session.started", item=s, source="claude", at=t, data={"role": "dev", "task": task})
        add("claude.message", item=s, source="claude", at=t + 5,
            data={"messages": [{"role": "user", "text": f"work on {task}"}]})
        add("claude.message", item=s, source="claude", at=t + 9,
            data={"messages": [{"role": "assistant", "text": "done"}], "tokens_in": 100, "tokens_out": 20})
        add("session.ran", item=s, source="claude", at=t + 60, data={"turns": 1, "cost_usd": 0.5 * n})
    log = p.dir / "logs" / "runs" / "tester"
    log.mkdir(parents=True, exist_ok=True)
    (log / "1-run.log").write_text("".join(f"line {i}\n" for i in range(60)) + "41 passed\n")
    for n, t in enumerate((NOW - 2000, NOW - 500), 1):
        run = add("agent.started", item="tester", source="ergostat", at=t, data={"trigger": "lease", "item": "task/42"})["id"]
        add("agent.ran", item="tester", source="ergostat", causedby=run, at=t + 100,
            data={"exit": 0, "seconds": 100.0, "item": "task/42", "said": "41 passed", "cost_usd": 0.25,
                  **({"log": "logs/runs/tester/1-run.log"} if n == 2 else {})})
    add("task.moved", item="task/42", source="reviewer-bot", at=NOW - 60, data={})
    return p


@pytest.fixture(scope="module")
def work(tmp_path_factory):
    p = _build(tmp_path_factory.mktemp("worklog") / "w")
    return p, Live(p)


def ask(pl, text, values=None, page=None):
    p, live = pl
    return answer(live, p, text, values or {"item": "task/42"}, NOW - 86400, NOW, 60, time.monotonic() + 20, False,
                  **({"page": page} if page else {}))


def table(got) -> list[dict]:
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=True)) for r in got["rows"]]


T = "all | item $item | items"


# ---- gap 1: follow by a relation's inverse name
def test_follow_a_relation_from_its_other_side(work):
    got = table(ask(work, T + " | follow sessions | show turns | as table"))
    assert sorted(r["id"] for r in got) == ["session/s1", "session/s2"]
    back = table(ask(work, "all | item session/s1 | items | follow task | as table"))
    assert [r["id"] for r in back] == ["task/42"]


def test_follow_a_relation_neither_side_has_says_both_ways(work):
    with pytest.raises(QueryError, match="colour is not a relation of task either way .its relations: sessions, runs"):
        ask(work, T + " | follow colour")


# ---- gap 3: ergostat.run's item, a relation of every block's runs, kept past the cap
def test_a_run_names_its_item_as_a_relation_and_the_item_its_runs(work):
    p, _ = work
    k = p.model.spec.items[runitems.RUN]
    assert k.relations["item"].inverse == "runs" and k.relations["item"].kinds == []
    got = table(ask(work, T + " | follow runs | show item, outcome | as table"))
    assert len(got) == 2 and {r["item"] for r in got} == {"task/42"}


def test_an_old_item_s_runs_are_kept_past_the_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(runitems, "KEPT", 1)
    p = _build(tmp_path / "w")
    from ergostat.modelquery.related import runs_of
    from ergostat.spec.itemindex import index_for
    ix = index_for(p.events, p.model.spec, False)
    with ix.lock:
        rows = ix.db.execute(f"select count(*) from {ix.rows(runitems.RUN)}").fetchone()[0]
    assert rows == 1                                  # (the index keeps the block's newest run only)
    live = Live(p)
    a = type("A", (), {"dry": False, "p": p, "spec": p.model.spec, "note": lambda self, x: None})()
    assert len(runs_of(a, ["task/42"])) == 2          # (both found, by the item, after the cap)
    got = answer(live, p, "all | item task/42 | items | with runs | as table", {}, NOW - 86400, NOW, 60,
                 time.monotonic() + 20, False)
    assert sum(1 for r in table(got) if r["via"] == "runs") == 2


def test_a_run_s_log_is_its_file_s_end_else_what_it_said(work):
    runs = table(ask(work, T + " | follow runs | show log | sort -first | as table"))
    newest, older = runs
    assert newest["log"].splitlines()[-1] == "41 passed" and len(newest["log"].splitlines()) == 40
    assert older["log"] == "41 passed"


# ---- gap 6: an item's work counted for its head
def test_an_item_s_sessions_runs_and_cost_counted(work):
    got = ask(work, T + " | show sessions n, runs n, cost | as document")["value"]
    assert got == {"sessions n": 2, "runs n": 2, "cost": pytest.approx(0.5 + 1.0 + 0.25 + 0.25)}
    other = ask(work, T + " | show sessions n, runs n, cost | as document", {"item": "task/7"})["value"]
    assert other == {"sessions n": 1, "runs n": 0, "cost": pytest.approx(1.5)}


def test_a_session_s_turn_counted_once_not_as_the_run_and_again_as_the_session(tmp_path):
    """Pilot B (2026-12-06): an item's one $0.27 turn showed as $0.54, the run's cost and its session's total (the sum
    of its turns, this one) both summed. A session reached through a run that carries a cost is that run's cost."""
    p = _build(tmp_path / "w")
    add = p.events.add
    add("task.created", item="task/9", source="intake", at=NOW - 600, data={"title": "A PR"})
    add("session.started", item="session/s9", source="claude", at=NOW - 500, data={"role": "dev", "task": "task/9"})
    add("session.ran", item="session/s9", source="claude", at=NOW - 400, data={"turns": 1, "cost_usd": 0.27})
    run = add("agent.started", item="tester", source="ergostat", at=NOW - 510, data={"trigger": "pr", "item": "task/9"})["id"]
    add("agent.ran", item="tester", source="ergostat", causedby=run, at=NOW - 400,
        data={"exit": 0, "seconds": 100.0, "item": "task/9", "ai": {"cost_usd": 0.27, "items": ["session/s9"]}})
    got = ask((p, Live(p)), T + " | show sessions n, runs n, cost | as document", {"item": "task/9"})["value"]
    assert got == {"sessions n": 1, "runs n": 1, "cost": pytest.approx(0.27)}


def test_a_model_with_no_relations_reads_an_item_s_work_log_as_its_own_history(tmp_path):
    (tmp_path / "ergostat.yaml").write_text("name: w\nmaterializations:\n  task:\n    query: key.startswith('task/')\n")
    p = Project(mdl.load(tmp_path))
    p.events.add("task.created", item="task/1", source="intake", at=NOW - 60, data={"title": "one"})
    got = answer(Live(p), p, "all | item $item | items | with runs | with sessions | events | as log", {"item": "task/1"},
                 NOW - 3600, NOW, 60, time.monotonic() + 20, False)
    assert [e["via"] for e in got["events"]] == ["itself"] and got["total"] == 1


# ---- gap 7: a variable's values written out
@pytest.mark.parametrize("values, ok", [("[itself, sessions, runs]", True), ("[]", False), ("[[a]]", False),
                                        ("{sql: select 1}", True)])
def test_a_variable_s_values_may_be_written_out_as_a_list(tmp_path, values, ok):
    (tmp_path / "ergostat.yaml").write_text(MODEL + f"""
dashboards:
  work:
    variables:
      show: {{values: {values}, default: all}}
    panels:
      - {{panel: log, title: Its work log, query: {{model: "all | item task/42 | items | with runs | events | where via = $show | as log"}}}}
""")
    if ok:
        assert not [str(x) for x in mdl.load(tmp_path).problems if x.level == "error"]
    else:
        with pytest.raises(mdl.ModelError, match="show.values: a list of 1 to 50 words"):
            mdl.load(tmp_path)


# ---- gap 2: with, the rows kept and what each relation names, either way
def test_with_keeps_the_item_and_adds_its_runs_then_their_and_its_sessions(work):
    got = table(ask(work, T + " | with runs, sessions | as table"))
    via = {r["id"]: r["via"] for r in got}
    assert via["task/42"] == "itself"
    runs = sorted(r["id"] for r in table(ask(work, T + " | follow runs | as table")))
    assert sorted(i for i, v in via.items() if v == "runs") == runs
    assert sorted(i for i, v in via.items() if v == "sessions") == ["session/s1", "session/s2"]
    assert "session/s3" not in via                   # (another task's)


def test_with_a_relation_no_row_has_either_way_is_an_error(work):
    with pytest.raises(QueryError, match="colour is not a relation of task either way"):
        ask(work, T + " | with colour")


# ---- gap 4: several items' events as one history, a session and a run a row each
W = T + " | with runs | with sessions | events"


def test_the_work_log_merges_its_own_events_its_sessions_and_its_runs_newest_first(work):
    got = ask(work, W + " | as log")
    evs = got["events"]
    assert got["profile"] == "work" and got["total"] == len(evs) == 3 + 2 + 2
    assert [e["time"] for e in evs] == sorted((e["time"] for e in evs), reverse=True)
    assert [e["via"] for e in evs if e["row"] == "session"] == ["sessions", "sessions"]
    own = [e for e in evs if e["via"] == "itself"]
    assert [e["kind"] for e in own] == ["moved", "claimed", "created"]
    assert own[0]["move"] == {"from": "doing", "to": "review"}
    s = next(e for e in evs if e["row"] == "session")
    assert s["item"] == "session/s2" and s["data"]["turns"] == 1 and s["data"]["state"] == "ran"
    r = next(e for e in evs if e["row"] == "run")
    assert r["data"]["block"] == "tester" and r["data"]["outcome"] == "ran" and r["data"]["said"] == "41 passed"
    assert not any(str(e["type"]).startswith("claude.") for e in evs)    # (a session's lines are its one row)


def test_the_work_log_pages_and_narrows_by_via_before_it_reads(work):
    first = ask(work, W + " | as log", {"item": "task/42", "n": "3"})["events"]
    second = ask(work, W + " | as log", {"item": "task/42", "n": "3", "offset": "3"})["events"]
    whole = ask(work, W + " | as log")["events"]
    assert [e["id"] for e in first + second] == [e["id"] for e in whole[:6]]
    runs = ask(work, W + " | where via = $show | as log", {"item": "task/42", "show": "runs"})
    assert {e["row"] for e in runs["events"]} == {"run"} and runs["total"] == 2
    from ergostat.modelquery.select import ALL
    every = ask(work, W + " | where via = $show | as log", {"item": "task/42", "show": ALL})
    assert every["total"] == 7


def test_an_item_with_no_relations_reads_its_own_history_as_its_work_log(work):
    got = ask(work, "all | item task/7 | items | with runs | with sessions | events | as log", {"item": "task/7"})
    assert {e["via"] for e in got["events"]} == {"itself", "sessions"}
    alone = ask(work, T + " | events | as log")                 # (one item alone: its history, as before)
    assert alone.get("profile") != "work" and all(e.get("via") is None for e in alone["events"])


# ---- items | runs: the runs that touched the items (docs/proposals/items-drill-down.md, G6)
def test_runs_after_items_are_the_runs_that_touched_them_with_block_agent_and_rung(work):
    got = ask(work, T + " | runs | show block, agent, rung, started, ended, item | as table")
    rows = table(got)
    assert len(rows) == 2 and {r["block"] for r in rows} == {"tester"} and {r["item"] for r in rows} == {"task/42"}
    assert all(r["rung"] == "program" for r in rows)
    lane = next(c for c in got["columns"] if c["name"] == "block")
    assert lane["role"] == "lane"
    assert table(ask(work, T + " | runs | as table", {"item": "task/7"})) == []      # (none touched it: none)


def test_runs_after_too_many_items_is_refused_never_the_slice_s_runs(work, monkeypatch):
    from ergostat.modelquery import rows as R
    monkeypatch.setattr(R, "MOST_IDS", 1)
    with pytest.raises(QueryError, match="runs follows at most 1 items; these are 2"):
        ask(work, "all | materialization task | items | runs | as table")
