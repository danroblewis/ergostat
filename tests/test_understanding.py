"""The sensors of understanding (docs/research/user-understanding-metrics.md, sections 5 and 7; the owner, 2026-12-01:
build them, record and show only): the page's use recorded as events when the model turns it on (modelling's
record-use: true), folded into ergostat.visit and ergostat.ask, and read by three auxiliaries (asked-again,
unresolved-chains, asked-of-agents) that nothing acts on. Each sequence is scripted with its own times; nothing sleeps
and nothing scans the record."""
from __future__ import annotations

import json
import time

import pytest

from ergostat import model as mdl
from ergostat import understanding as us
from ergostat.datasources.sql import reading
from ergostat.spec import items as its
from ergostat.store import Project
from ergostat.web.server import Live

from .test_series import MODEL

DAY = 86400.0
SENSORS = ("asked-again", "unresolved-chains", "asked-of-agents")
Q = "all | where kind = goal | show name, state | as table"


def project(tmp_path, record: bool | None = True, more: str = "") -> Project:
    tmp_path.mkdir(parents=True, exist_ok=True)
    w = {"ai": "false", **({"record-use": "true" if record else "false"} if record is not None else {})}
    text = MODEL + "uses:\n  modelling:\n    use: modelling\n    with:\n" + "".join(f"      {k}: {v}\n" for k, v in w.items()) + more
    (tmp_path / "ergostat.yaml").write_text(text)
    return Project(mdl.load(tmp_path))


def item(p, iid):
    return its.current(p.events, p.model.spec, [iid])[iid]


def value(p, name):
    """The auxiliary's reading, as its sensor reads it (the SQL source over the item views)."""
    s = p.model.spec.auxiliaries[name].sensors["main"]
    got, why = reading(p.model.spec, p.events, s.query["sql"], 10.0)
    assert not why, why
    return got


def test_off_unless_the_model_turns_it_on_and_nothing_is_recorded_off(tmp_path):
    for i, record in enumerate((None, False)):
        p = project(tmp_path / str(i), record)
        spec = p.model.spec
        assert not us.on(spec) and us.VISIT_KIND not in spec.items and us.ASK_KIND not in spec.items
        assert not set(SENSORS) & set(spec.auxiliaries)
        before = p.events.count()
        code, got = us.post(Live(p), "use/viewed", json.dumps({"address": "/overview"}).encode())
        assert code == 200 and got == {"recorded": False, "off": True} and p.events.count() == before
    from ergostat.cli.spec_cmds import use_line
    assert use_line(spec).startswith("the page's use: not recorded")
    on = project(tmp_path / "on").model.spec
    assert us.on(on) and set(SENSORS) <= set(on.auxiliaries) and "nothing acts on them" in use_line(on)
    assert {on.auxiliaries[n].unit for n in SENSORS} == {"questions", "chains"}


def test_nothing_acts_on_the_sensors(tmp_path):
    """Recorded and shown only (the owner, 2026-12-01): no goal holds them, no block reads them, nothing is driven by
    them; each is an input from outside the model (the owner's own asking)."""
    spec = project(tmp_path).model.spec
    others = [*spec.goals.values(), *spec.blocks.values(), *spec.flows.values(), *spec.stocks.values(),
              *[a for n, a in spec.auxiliaries.items() if n not in SENSORS], *getattr(spec, "controllers", {}).values()]
    assert others and not [repr(x)[:80] for x in others if any(n in repr(x) for n in SENSORS)]
    assert all(spec.auxiliaries[n].exogenous for n in SENSORS)


def test_the_signature_is_one_question_however_written():
    s = us.signature
    assert s("model", Q) == s("model", "all  |  where kind = goal |show name, state | as stat")
    assert s("model", Q) != s("model", "all | where kind = stock | show name | as table")
    assert s("sql", "select * from item_list where state = 'open' limit 5") == \
        s("sql", "SELECT *  FROM item_list WHERE state = 'review' LIMIT 50")
    assert s("promql", "rate(x_total[5m])") == s("promql", "rate(x_total[1h])")
    assert s("make", "# how many prs are open !!make") == s("make", "# How many PRs are open?")
    assert s("model", "# a note\n" + Q) == s("model", Q) and s("model", Q) != s("sql", Q)


def test_page_views_fold_into_a_visit_its_pages_back_and_forth_and_lostness(tmp_path):
    p = project(tmp_path)
    spec, t = p.model.spec, time.time() - 3600
    first = us.viewed(p, spec, {"address": "/overview", "how": "typed"}, t=t)
    vid = first["visit"]
    for i, a in enumerate(["/goals", "/overview", "/query"]):
        assert us.viewed(p, spec, {"address": a, "how": "nav"}, t=t + 10 * (i + 1))["visit"] == vid
    v = item(p, vid)
    f = v.fields
    assert v.kind == us.VISIT_KIND and v.state == "reading"
    assert f["views"] == 4 and f["pages"] == 3 and f["back_and_forth"] == 1 and f["address"] == "/query"
    assert f["from"] == "/overview" and f["how"] == "nav" and sorted(f["addresses"]) == ["/goals", "/overview", "/query"]
    assert f["lostness"] == us.lostness(4, 3) == pytest.approx(((3 / 4 - 1) ** 2 + (1 / 3 - 1) ** 2) ** 0.5, abs=1e-3)
    assert us.lostness(1, 1) == 0.0 and us.lostness(3, 3) > 0.4          # a glance is not lost; three pages for one answer is
    later = us.viewed(p, spec, {"address": "/overview"}, t=t + 40 + us.VISIT + 1)
    assert later["visit"] != vid and item(p, later["visit"]).fields["views"] == 1   # 30 minutes quiet: a new visit
    assert us.viewed(p, spec, {"address": "not a path"}, t=t + 3000)["recorded"] is False


def test_a_rephrase_chain_that_ends_on_an_error_is_unresolved_and_one_kept_is_resolved(tmp_path):
    p = project(tmp_path)
    spec, t = p.model.spec, time.time() - 1800
    us.viewed(p, spec, {"address": "/query"}, t=t)
    us.ran(p, spec, {"source": "model", "text": "all | where kind = goal | as table", "rows": 3}, t=t + 10)
    us.ran(p, spec, {"source": "model", "text": "all | where kind = goal | show name, state | as table", "rows": 3}, t=t + 40)
    got = us.ran(p, spec, {"source": "model", "text": "all | where kind = goal and state = stuck | show name, state | as table",
                           "error": "no such state"}, t=t + 90)
    assert got["chain"] == 3
    assert us.ran(p, spec, {"source": "sql", "text": "select count(*) from item_list", "rows": 1}, t=t + 120)["chain"] == 1
    vid = got["visit"]
    f = item(p, vid).fields
    assert f["queries"] == 4 and f["errors"] == 1 and f["chains"] == 1 and f["chains_unresolved"] == 1
    assert value(p, "unresolved-chains") == 1
    # a second chain, its last query kept on a dashboard: resolved
    us.ran(p, spec, {"source": "sql", "text": "select count(*) from item_list where state = 'open'", "rows": 1}, t=t + 150)
    us.kept(p, spec, [("sql", "select count(*) from item_list where state = 'review'")], "dashboard prs", t=t + 160)
    f = item(p, vid).fields
    assert f["chains"] == 2 and f["chains_unresolved"] == 1 and item(p, vid).state == "kept"
    # a third, long after the last query (past CHAIN): not a chain, and a !!make in a chain leaves it unresolved
    us.ran(p, spec, {"source": "events", "text": "type == 'pr.merged'", "rows": 2}, t=t + 160 + us.CHAIN + 1)
    us.ran(p, spec, {"source": "make", "text": "# merged prs today !!make"}, t=t + 160 + us.CHAIN + 20)
    us.ran(p, spec, {"source": "events", "text": "type == 'pr.merged' and data.today", "rows": 1}, t=t + 160 + us.CHAIN + 30)
    assert item(p, vid).fields["chain"]["n"] == 3 and item(p, vid).fields["chain"]["made"]
    us.viewed(p, spec, {"address": "/overview"}, t=t + 160 + us.CHAIN + 40 + us.VISIT)   # the visit ends: the chain with it
    f = item(p, vid).fields
    assert f["chains"] == 3 and f["chains_unresolved"] == 2 and value(p, "unresolved-chains") == 2


def test_a_question_asked_on_two_days_is_asked_again_found_elsewhere_answered_and_still_asked(tmp_path):
    p = project(tmp_path, more="dashboards:\n  board:\n    panels:\n      - panel: table\n        query: {sql: "
                                 "\"select id, state from item_list where state = 'merged'\"}\n")
    spec, t = p.model.spec, time.time() - 3 * DAY
    sig = us.signature("model", Q)
    us.ran(p, spec, {"source": "model", "text": Q, "rows": 2, "address": "/query"}, t=t)
    a = item(p, f"{us.ASK_KIND}/{sig}")
    assert a.state == "new" and a.fields["asked"] == 1 and value(p, "asked-again") == 0
    us.ran(p, spec, {"source": "model", "text": Q.replace("as table", "as stat"), "rows": 2}, t=t + 60)
    assert item(p, f"{us.ASK_KIND}/{sig}").state == "new"            # the same day: not again
    us.ran(p, spec, {"source": "model", "text": Q, "error": "bad"}, t=t + DAY)
    assert item(p, f"{us.ASK_KIND}/{sig}").fields["asked"] == 2      # a query that failed asks nothing
    us.ran(p, spec, {"source": "model", "text": Q, "rows": 2}, t=t + DAY + 60)
    a = item(p, f"{us.ASK_KIND}/{sig}")
    assert a.state == "repeated" and a.fields["on_days"] == 2 and a.fields["asked"] == 3 and value(p, "asked-again") == 1
    # one a dashboard of the model asks already: the answer is on a page not found
    other = "select id, state from item_list where state = 'open'"
    us.ran(p, spec, {"source": "sql", "text": other, "rows": 1}, t=t + 120)
    us.ran(p, spec, {"source": "sql", "text": other, "rows": 1}, t=t + DAY + 120)
    b = item(p, f"{us.ASK_KIND}/{us.signature('sql', other)}")
    assert b.state == "findability" and b.fields["on_page"] == "board" and value(p, "asked-again") == 2
    # kept on a dashboard: answered, and leaves the count; asked after that: still asked
    us.kept(p, spec, [("model", Q)], "dashboard mine", t=t + 2 * DAY)
    a = item(p, f"{us.ASK_KIND}/{sig}")
    assert a.state == "answered" and a.fields["answered_by"] == "dashboard mine" and value(p, "asked-again") == 1
    us.ran(p, spec, {"source": "model", "text": Q, "rows": 2}, t=t + 2 * DAY + 60)
    a = item(p, f"{us.ASK_KIND}/{sig}")
    assert a.state == "still-asked" and a.fields["asked_after"] == 1 and value(p, "asked-again") == 2


def tool_use(item, n, calls, at):
    return {"id": f"line-{n}", "type": "claude.tool-use", "item": item, "at": at, "data": {"tool_calls": calls}}


def test_queries_an_agent_ran_are_questions_put_to_an_agent_once_each(tmp_path):
    p = project(tmp_path)
    spec, t = p.model.spec, time.time() - 8 * DAY
    calls = [{"name": "mcp__ergostat__events_query", "input": {"query": "type == 'pr.merged'"}},
             {"name": "Bash", "input": {"command": "cd x && ergostat items pr --state review | head"}},
             {"name": "WebSearch", "input": {"query": "how to merge prs"}},            # not a question of the data
             {"name": "Bash", "input": {"command": "ergostat check"}}]                  # nor this: it reads no data
    evs = [tool_use("session/a", 1, calls, t)]
    assert us.from_transcript(p, spec, evs) == 2
    assert us.from_transcript(p, spec, evs) == 0                                       # read again: nothing new
    asked = its.current(p.events, spec, [f"{us.ASK_KIND}/{us.signature(s, x)}" for s, x in
                                         [x for c in calls for x in us.agent_queries(c)]])
    assert len(asked) == 2 and all(a.fields["via"] == "agent" and a.fields["by_agent"] == 1 for a in asked.values())
    assert value(p, "asked-of-agents") == 0                                            # eight days ago: not this week
    us.from_transcript(p, spec, [tool_use("session/b", 2, calls[:1], time.time() - 60)])
    a = item(p, f"{us.ASK_KIND}/{us.signature('events', calls[0]['input']['query'])}")
    assert a.state == "repeated" and a.fields["session"] == "session/b"               # another day, another session
    assert value(p, "asked-of-agents") == 1 and value(p, "asked-again") == 1
    off = project(tmp_path / "off", record=False)
    assert us.from_transcript(off, off.model.spec, evs) == 0


def test_the_page_posts_its_views_and_runs_and_a_dashboard_saved_answers_its_questions(tmp_path):
    p = project(tmp_path)
    live = Live(p)
    code, got = us.post(live, "use/viewed", json.dumps({"address": "/query", "from": "/overview", "how": "link"}).encode())
    assert code == 200 and got["recorded"]
    code, ran = us.post(live, "use/ran", json.dumps({"source": "model", "text": Q, "rows": 1}).encode())
    assert code == 200 and ran["visit"] == got["visit"]
    assert us.post(live, "use/ran", json.dumps({"source": "nope", "text": Q}).encode())[0] == 400
    from ergostat.web.numbers_api import save
    code, _ = save(live, json.dumps({"name": "goals-now", "new": True, "title": "Goals now",
                                     "panels": [{"panel": "table", "query": {"model": Q}}]}).encode(), 3600.0)
    assert code == 200
    a = item(live.get(), f"{us.ASK_KIND}/{us.signature('model', Q)}")
    assert a.state == "answered" and a.fields["answered_by"] == "dashboard goals-now"
    assert item(live.get(), got["visit"]).fields.get("queries") == 1


def test_the_aws_sim_example_turns_it_on(tmp_path):
    import shutil
    from pathlib import Path
    sim = Path(__file__).resolve().parents[1] / "examples" / "aws-sim"
    shutil.copytree(sim, tmp_path / "sim")
    (tmp_path / "sim" / "ergostat.yaml").write_text((sim / "ergostat.example.yaml").read_text())
    spec = mdl.load(tmp_path / "sim").spec
    assert us.on(spec) and set(SENSORS) <= set(spec.auxiliaries)
