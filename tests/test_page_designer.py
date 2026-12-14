"""The page designer unasked (the owner, 2026-12-01: "We have `accept: all` and `pages: ask`. Why is it ask? Can I do
`pages: all`?"; ergostat/query/pagedesigner.py): with `pages: auto` (`all` the same word) it drafts a page where there
is none, investigates each new Inbox entry and each goal stuck, and drafts a page for a question asked again, each down
the ladder and recorded as asked by the page designer; at most `pages-daily` a day and only below ai-daily's reserve;
under `accept: all` saved by policy (Revert takes it back), else proposed; a page saved by hand never replaced. No test
spends AI: tests/fake_ai.py answers as scripted."""
from __future__ import annotations

import json
import time

import pytest

from ergostat import model as mdl
from ergostat.inbox import entries as en
from ergostat.numbers import display
from ergostat.numbers import proposals as pr
from ergostat.query import pagedesigner as pg
from ergostat.query import pagedrafter as pd
from ergostat.spec import items as its
from ergostat.store import Project
from ergostat.web.server import Live

from .test_page_drafter import COUNT, GOOD, dashboard
from .test_query_drafter import scripted
from .test_series import MODEL

PAGE = dashboard({"title": "How many prs", "source": "sql", "query": COUNT, "kind": "stat"},
                 {"title": "Which prs", "source": "sql", "query": GOOD, "kind": "table"})


def project(tmp_path, pages: str = "auto", accept: str = "owner", daily: str = "5", most: int | None = None) -> Project:
    tmp_path.mkdir(parents=True, exist_ok=True)
    w = {"ai": "true", "ai-daily": daily, "pages": pages, "accept": accept,
         **({"pages-daily": str(most)} if most is not None else {})}
    (tmp_path / "ergostat.yaml").write_text(MODEL + "uses:\n  modelling:\n    use: modelling\n    with:\n"
                                            + "".join(f"      {k}: {v}\n" for k, v in w.items()))
    p = Project(mdl.load(tmp_path))
    now = time.time()
    for n in range(3):
        p.events.add("pr.opened", item=f"pr/{n}", at=now - 600 + n)
    return p


def again(p) -> Project:
    return Project(mdl.load(p.model.path.parent))


def asked(p) -> list[dict]:
    return [e["data"] for e in p.events.query(n=None, type="ergostat.question.asked")]


def no_goals(monkeypatch):
    """Only the materialization's pages are due (the template's own goals' pages left out), so a test reads one trigger."""
    monkeypatch.setattr(pg, "nowhere", lambda live, p, spec, _n=pg.nowhere: [
        d for d in _n(live, p, spec) if not d["ask"]["place"].startswith("goal:")])


@pytest.mark.parametrize("word, auto", [("auto", True), ("all", True), ("ask", False), ("true", False)])
def test_pages_auto_and_all_declare_the_designer_ask_does_not(tmp_path, word, auto):
    spec = project(tmp_path, word, most=7).model.spec
    assert ("page-designer" in spec.blocks) is auto
    assert "page-drafter" in spec.blocks and "questions-open" in spec.stocks      # the asked loop is on in both
    if auto:
        assert "--most 7" in spec.blocks["page-designer"].params["run"]


def test_a_page_where_there_is_none_is_drafted_once_and_saved_by_policy_under_all_and_revert_takes_it_back(
        tmp_path, monkeypatch):
    p = project(tmp_path, accept="all")
    scripted(tmp_path, monkeypatch, [PAGE])
    no_goals(monkeypatch)
    got = pg.design(Live(p), p, 10)
    by = {x["of"]: x for x in got["drafted"]}
    assert sorted(x["at"] for x in by.values() if x.get("saved")) == ["pr.list", "pr.show"]
    p = again(p)
    assert {"pr.list", "pr.show"} <= set(p.model.spec.dashboards)
    for a in asked(p):                                         # the designer's question, never the owner's
        assert a["by"] == a["asked_by"] == "page-designer"
    x = pr.stored(p)[next(v["id"] for v in by.values() if v["at"] == "pr.list")]
    assert x["status"] == "accepted" and x["made_by"] == "page-designer" and "accept: all" in x["applied"]["policy"]
    q = its.one(p.events, p.model.spec, next(iter(by)))
    assert q.state == "kept" and q.fields["asked_by"] == "page-designer"
    assert pg.design(Live(p), p, 10)["drafted"] == []         # once each
    display.reset(p, {"materialization": "pr", "role": "list"}, {"at": time.time(), "window": 3600.0})   # Revert
    assert "pr.list" not in again(p).model.spec.dashboards


def test_without_accept_all_a_drafted_page_waits_as_a_proposal(tmp_path, monkeypatch):
    p = project(tmp_path)
    scripted(tmp_path, monkeypatch, [PAGE])
    no_goals(monkeypatch)
    text = p.model.path.read_text()
    got = pg.design(Live(p), p, 10)
    assert got["drafted"] and all(x.get("proposed") for x in got["drafted"])
    assert p.model.path.read_text() == text
    waiting = [x for x in pr.stored(p).values() if x["made_by"] == "page-designer"]
    assert len(waiting) == 2 and all(x["status"] == "pending" for x in waiting)
    for x in waiting:                                          # (the judge passes it: then it is in the Inbox)
        pr.event(p, x["id"], "passed", {"verdict": {"verdict": "passed", "why": "set by the test"}})
    assert {e["id"] for e in en.entries(p)} >= {f"change/{x['id']}" for x in waiting}
    assert not [d for d in pg.investigations(Live(p), p, p.model.spec, time.time())
                if d["ask"]["investigate"].startswith("ergostat.inbox/change/")]   # its own proposals: not investigated


def test_a_page_saved_by_hand_is_never_replaced_beside_it_under_all_proposed_otherwise(tmp_path, monkeypatch):
    p = project(tmp_path, accept="all")
    scripted(tmp_path, monkeypatch, [PAGE])
    mine = [{"panel": "stat", "title": "Mine", "query": {"sql": COUNT}}]
    display.save(p, {"materialization": "pr", "role": "list", "panels": mine}, {"at": time.time(), "window": 3600.0})
    p = again(p)
    assert not [d for d in pg.nowhere(Live(p), p, p.model.spec) if d["ask"]["place"] == "materialization:pr"]
    got = pd.answer(Live(p), p, {"question": "which prs are open", "place": "materialization:pr"}, by="page-designer")
    saved = pg.save(p, got, {"materialization": "pr", "role": "list"}, "the list page of every pr item", "one")
    p = again(p)
    assert saved["saved"] and saved["at"].startswith("designed-") and saved["beside"]
    assert [x.title for x in p.model.spec.dashboards["pr.list"].panels] == ["Mine"]          # left as it is
    assert "beside the page saved" in p.model.spec.dashboards[saved["at"]].description
    # without accept: all: proposed, never written
    q = project(tmp_path / "owner")
    scripted(tmp_path / "owner", monkeypatch, [PAGE])
    display.save(q, {"materialization": "pr", "role": "list", "panels": mine}, {"at": time.time(), "window": 3600.0})
    q = again(q)
    got = pd.answer(Live(q), q, {"question": "which prs are open", "place": "materialization:pr"}, by="page-designer")
    out = pg.save(q, got, {"materialization": "pr", "role": "list"}, "the list page of every pr item", "one")
    assert out["proposed"] and [x.title for x in again(q).model.spec.dashboards["pr.list"].panels] == ["Mine"]


def test_a_new_inbox_entry_is_investigated_at_once_and_its_page_is_ready_when_opened(tmp_path, monkeypatch):
    p = project(tmp_path)
    scripted(tmp_path, monkeypatch, [PAGE])
    monkeypatch.setattr(pg, "nowhere", lambda *a: [])
    x = display.keep(p, {"name": "mine", "title": "Mine", "panels": [{"panel": "stat", "query": {"sql": COUNT}}]})
    pr.event(p, x["id"], "passed", {"verdict": {"verdict": "passed", "why": "set by the test"}})   # in the Inbox
    eid = f"ergostat.inbox/change/{x['id']}"
    assert pd.post(Live(p), "page/draft", json.dumps({"investigate": eid, "ready": True}).encode(), 3600)[1] == \
        {"ok": False, "none": True}
    got = pg.design(Live(p), p, 10)
    assert [d["trigger"] for d in got["drafted"]] == ["investigation"]
    code, ready = pd.post(Live(p), "page/draft", json.dumps({"investigate": eid, "ready": True}).encode(), 3600)
    assert code == 200 and ready["ok"] and ready["of"] == got["drafted"][0]["of"]
    assert [x["title"] for x in ready["panels"]] == ["How many prs", "Which prs"] and "page designer" in ready["said"]
    assert pr.stored(p)[x["id"]]["status"] == "pending"          # an investigation is shown, never saved by itself
    assert pg.design(Live(p), p, 10)["drafted"] == []            # once


def test_a_goal_turning_stuck_is_investigated_at_most_once_a_day(tmp_path, monkeypatch):
    p = project(tmp_path)
    scripted(tmp_path, monkeypatch, [PAGE])
    monkeypatch.setattr(pg, "nowhere", lambda *a: [])
    real = pg.qd.run_query

    def run(live, p, source, text, *a, **k):
        if source == "model" and text.startswith("all | where kind = goal | show name, state"):
            return {"columns": [{"name": "name"}, {"name": "state"}], "rows": [["few-in-review", "stuck"],
                                                                              ["model-fits", "met"]]}
        return real(live, p, source, text, *a, **k)
    monkeypatch.setattr(pg.qd, "run_query", run)
    got = pg.design(Live(p), p, 10)
    assert [a["investigated"] for a in asked(p)] == ["ergostat.goal/few-in-review"]
    assert got["drafted"][0]["ok"]
    assert pg.design(Live(p), p, 10)["drafted"] == []
    assert pg.investigations(Live(p), p, p.model.spec, time.time() + 2 * 86400)   # a day on, stuck still: again


def test_a_question_asked_again_at_one_place_gets_a_new_page_there(tmp_path, monkeypatch):
    p = project(tmp_path, accept="all")
    scripted(tmp_path, monkeypatch, [PAGE])
    monkeypatch.setattr(pg, "nowhere", lambda *a: [])
    live = Live(p)
    for q in ("how many prs are open now", "how many prs are open"):
        a = pd.answer(live, p, {"question": q, "place": "dashboard:overview"})
        pd.dropped(p, {"of": a["of"]})
    got = pg.design(live, p, 10)
    (d,) = got["drafted"]
    assert d["trigger"] == "asked again" and d["saved"] and d["at"].startswith("asked-how-many-prs")
    mine = [a for a in asked(p) if a["asked_by"] == "page-designer"]
    assert len(mine) == 1 and mine[0]["place"] == "dashboard:overview" and "asked again 2 times" in mine[0]["where"]
    p = again(p)
    assert pg.design(Live(p), p, 10)["drafted"] == []        # once


def test_a_query_an_agent_ran_in_two_sessions_gets_a_page(tmp_path, monkeypatch):
    p = project(tmp_path)
    scripted(tmp_path, monkeypatch, [PAGE])
    q = "select state, count(*) from item_list group by state"
    calls = lambda: json.dumps([{"id": "t", "name": "mcp__ergostat__query", "input": {"sql": q}},   # noqa: E731
                                {"id": "u", "name": "Bash", "input": {"command": "cd x && ergostat status --json"}}])
    real = pg._sql
    monkeypatch.setattr(pg, "_sql", lambda live, p, text, params=None: [["session/a", calls()], ["session/b", calls()]]
                        if "'tool_calls'" in text else real(live, p, text, params))
    seen = pg.agent_queries(Live(p), p, 0)
    assert {k: len(v["sessions"]) for k, v in seen.items()} == {q: 2, "ergostat status --json": 2}
    due = [d for d in pg.again(Live(p), p, p.model.spec, time.time()) if d["trigger"] == "asked again"]
    hinted = next(d for d in due if d["ask"].get("hint"))
    assert hinted["ask"]["hint"] == {"source": "sql", "query": q} and hinted["save"][0]["new"]


def test_at_most_pages_daily_drafts_a_day(tmp_path, monkeypatch):
    p = project(tmp_path)
    scripted(tmp_path, monkeypatch, [PAGE])
    got = pg.design(Live(p), p, 2)
    assert len(got["drafted"]) == 2 and "pages-daily reached" in got["said"][0]
    assert pg.design(Live(p), p, 2)["drafted"] == []                     # counted from the questions, not the pass
    assert len(pg.design(Live(p), p, 2, now=time.time() + 86400 + 60)["drafted"]) == 2   # the next day


def test_below_ai_daily_s_reserve_it_skips_and_counts_never_queues(tmp_path, monkeypatch):
    p = project(tmp_path, daily="1")                       # $1 a day: one call's reservation leaves less than a fifth
    f = scripted(tmp_path, monkeypatch, [PAGE])
    got = pg.design(Live(p), p, 10)
    assert got["drafted"] == [] and got["skipped"] >= 2 and "keeps $0.20" in got["said"][-1]
    assert asked(p) == [] and not f.with_suffix(".json.n").exists()
    (ev,) = p.events.query(n=None, type=pg.SKIPPED)
    assert ev["data"]["skipped"] == got["skipped"]


def test_the_promoter_never_counts_the_designer_s_questions_as_the_owner_s(tmp_path, monkeypatch):
    p = project(tmp_path, pages="auto")
    scripted(tmp_path, monkeypatch, [PAGE])
    live = Live(p)
    a = pd.answer(live, p, {"question": "how many prs", "place": "item:pr"})
    pd.kept(p, {"of": a["of"], "level": "item", "panels": a["panels"]})
    for _ in range(3):
        b = pd.answer(live, p, {"question": "how many prs", "place": "item:pr"}, by="page-designer")
        pd.kept(p, {"of": b["of"], "level": "one", "panels": b["panels"]}, by="by policy (accept: all)")
    k = pd.kept_at(live, p, {"place": "item:pr", "of": a["of"], "window": 86400, "investigated": "", "question": "how many prs"})
    assert {x["by"] for x in k} == {"page-designer"}
    assert pd.promote(live, p)["proposed"] == []
