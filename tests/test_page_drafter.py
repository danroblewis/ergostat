"""Answering a question with a page (the owner, 2026-11-30: "have AI make a dashboard to help answer questions ... just
click 'regenerate' a bunch of times"; then: "something that eventually converges on the dashboards that solve the
problem without needing AI"): the modelling template's `pages: ask` loop (ergostat/query/pagedrafter.py). Each question
an ergostat.question item; its answer a recorded run of the block of the rung that answered; the AI rung's panels each
tested, a failing one retried then dropped; counted in ai-daily; off, nothing runs. No test spends AI: tests/fake_ai.py
answers as scripted."""
from __future__ import annotations

import json
import time

import pytest

from ergostat import model as mdl
from ergostat.query import pagedrafter as pd
from ergostat.spec import items as its
from ergostat.store import Project
from ergostat.web.server import Live

from .test_query_drafter import prompts, scripted
from .test_series import MODEL

GOOD = "select id, events from item_list where materialization = 'pr'"
COUNT = "select count(*) as n from item_list where materialization = 'pr'"


def project(tmp_path, ai: bool = True, pages: str | None = "ask", more: str = "") -> Project:
    tmp_path.mkdir(parents=True, exist_ok=True)
    w = {"ai": "true" if ai else "false", "ai-daily": "5", **({"pages": pages} if pages else {})}
    text = MODEL + "uses:\n  modelling:\n    use: modelling\n    with:\n" + "".join(f"      {k}: {v}\n" for k, v in w.items()) + more
    (tmp_path / "ergostat.yaml").write_text(text)
    p = Project(mdl.load(tmp_path))
    now = time.time()
    for n in range(3):
        p.events.add("pr.opened", item=f"pr/{n}", at=now - 600 + n)
    return p


def dashboard(*panels, title="Open prs"):
    return {"dashboard": {"title": title, "panels": list(panels)}}


def test_the_template_declares_the_loop_and_its_blocks(tmp_path):
    spec = project(tmp_path).model.spec
    assert {"query-drafter", "page-drafter"} <= set(spec.blocks)
    assert spec.blocks["page-drafter"].type == "ai"
    assert {"questions-open", "pages-proposed"} <= set(spec.stocks)
    assert {"questions-asked", "pages-served", "pages-found", "pages-adapted", "pages-drafted", "pages-kept",
            "pages-dropped"} <= set(spec.flows)
    assert {"page-rule", "page-finder", "page-adapter"} <= set(spec.blocks)
    from ergostat.claims.record import rung_of
    assert [rung_of(spec, b) for b in ("page-rule", "page-finder", "page-adapter", "page-drafter")] == \
        ["rule", "program", "narrow-ai", "ai"]
    assert pd.MATERIALIZATION in spec.items
    off = project(tmp_path / "off", pages=None).model.spec
    assert "page-drafter" not in off.blocks and "pages-proposed" not in off.stocks and "query-drafter" in off.blocks


def test_a_question_is_drafted_into_panels_each_tested_and_a_failing_one_dropped(tmp_path, monkeypatch):
    p = project(tmp_path)
    bad = {"title": "Their states as a graph", "source": "sql", "query": "select id from item_list", "kind": "graph"}
    second = dashboard({"title": "How many prs are open", "source": "sql", "query": COUNT, "kind": "stat", "size": "s",
                        "says": ["{n} open", "{nope|bad} x"]},
                       {"title": "Each pr's events", "source": "sql", "query": GOOD, "kind": "distribution",
                        "note": "how spread their events are"}, bad)
    f = scripted(tmp_path, monkeypatch, [
        {"try": {"source": "model", "query": "all | materialization pr | states | as table"}},
        dashboard({"title": "How many prs are open", "source": "sql", "query": COUNT, "kind": "stat"},
                  {"title": "Each pr's events", "source": "sql", "query": "select nonsense", "kind": "table"}, bad),
        second, second])
    got = pd.answer(Live(p), p, {"question": "# how are my prs doing !!make", "where": "/new", "place": "new"})
    assert got["ok"] and got["question"] == "how are my prs doing" and got["title"] == "Open prs"
    assert got["rung"] == "ai" and got["block"] == "page-drafter" and got["rung_words"] == pd.RUNG
    stat, dist = got["panels"]
    assert stat == {"panel": "stat", "title": "How many prs are open", "size": "s", "query": {"sql": COUNT}}  # (bad says out)
    assert dist["panel"] == "distribution" and dist["query"] == {"sql": GOOD} and dist["note"]
    assert [x["title"] for x in got["dropped"]] == ["Their states as a graph"] and "graph" in got["dropped"][0]["why"]
    assert got["turns"] == 5 and got["cost_usd"] == pytest.approx(0.05)   # (the 5th: its self-check)
    said = prompts(f)
    assert "how are my prs doing" in said[0] and "Answer the question first" in said[0] and "## The four sources" in said[0]
    assert "ergostat ran it: shape table" in said[1]
    assert "2. Each pr's events: does not pass" in said[2] and "Give the whole dashboard again" in said[2]
    # recorded: a run of the page-drafter block (in the costs), its session, ai-daily, and the question
    from ergostat.costs import record
    from ergostat.numbers import modeller_spend
    ran = p.events.query(n=None, item="page-drafter", type="agent.ran")
    assert len(ran) == 1 and record.numbers(ran[0])["cost_usd"] == pytest.approx(0.05)
    assert got["session"].startswith("session/page-drafter-")
    assert modeller_spend.spent(p) == pytest.approx(0.05)
    q = its.one(p.events, p.model.spec, got["of"])
    assert q.kind == pd.MATERIALIZATION and q.state == "drafted"
    assert q.fields["question"] == "how are my prs doing" and q.fields["place"] == "new" and q.fields["rung"] == "ai"
    assert q.fields["drafts"] == 1 and q.fields["cost_usd"] == pytest.approx(0.05)


def test_the_page_s_words_are_bound_and_said_so_a_saved_draft_is_parametric(tmp_path, monkeypatch):
    p = project(tmp_path)
    q = "select id, state from item_list where id = :item"
    f = scripted(tmp_path, monkeypatch, [dashboard(
        {"title": "This pr", "source": "sql", "query": q, "kind": "table", "size": "full"},
        {"title": "Its events", "source": "events", "query": "key == 'pr/1'", "kind": "log"})])
    got = pd.answer(Live(p), p, {"question": "what is this pr doing", "bind": {"item": "pr/1", "nope": "x"}})
    assert got["ok"] and got["panels"][0]["query"] == {"sql": q}
    assert got["panels"][1]["query"] == {"events": "key == 'pr/1'"}
    assert "The page's `$item` is `pr/1`" in prompts(f)[0] and "nope" not in prompts(f)[0]


def test_regenerate_drafts_the_same_question_again_and_kept_and_dropped_are_recorded(tmp_path, monkeypatch):
    p = project(tmp_path)
    scripted(tmp_path, monkeypatch, [dashboard({"title": "How many", "source": "sql", "query": COUNT, "kind": "stat"},
                                               {"title": "Which", "source": "sql", "query": GOOD, "kind": "table"})])
    live = Live(p)
    one = pd.answer(live, p, {"question": "how many prs"})
    two = pd.answer(live, p, {"question": "how many prs", "of": one["of"], "after": "ai"})
    assert one["of"] == two["of"] and two["rung"] == "ai"
    code, said = pd.post(live, "page/kept", json.dumps({"of": two["of"], "level": "new", "rung": "ai",
                                                        "panels": two["panels"]}).encode(), 3600)
    assert code == 200
    q = its.one(p.events, p.model.spec, one["of"])
    assert q.state == "kept" and q.fields["drafts"] == 2 and q.fields["regenerations"] == 1
    assert q.fields["level"] == "new" and q.fields["cost_usd"] == pytest.approx(0.04)   # (each draft and its self-check)
    other = pd.answer(live, p, {"question": "which prs"})
    assert pd.post(live, "page/dropped", json.dumps({"of": other["of"]}).encode(), 3600)[0] == 200
    assert its.one(p.events, p.model.spec, other["of"]).state == "dropped"
    assert pd.post(live, "page/kept", json.dumps({"of": "x", "level": "somewhere"}).encode(), 3600)[0] == 400


def test_with_ai_off_or_pages_off_it_says_so_and_no_ai_runs(tmp_path, monkeypatch):
    p = project(tmp_path / "pages-off", True, None)
    f = scripted(tmp_path / "pages-off", monkeypatch, ["never asked"])
    with pytest.raises(pd.qd.Off, match="Pages are off in this project: pages: ask"):
        pd.answer(Live(p), p, {"question": "how many prs"})
    assert not p.events.query(n=None, type="ergostat.question.*")
    assert pd.post(Live(p), "page/draft", json.dumps({"question": "how many prs"}).encode(), 3600)[0] == 409
    # AI off, pages on: the rungs below AI still look (nothing kept here), and it says AI is off; no AI is called
    p = project(tmp_path / "ai-off", False, "ask")
    f = scripted(tmp_path / "ai-off", monkeypatch, ["never asked"])
    got = pd.answer(Live(p), p, {"question": "how many prs", "place": "new"})
    assert not got["ok"] and "AI is off in this project: ai: false" in got["error"]
    assert prompts(f) == [] and not p.events.query(n=None, item="page-drafter")
    assert "page-adapter" not in p.model.spec.blocks and "page-finder" in p.model.spec.blocks


def keep(p, live, question, place, panels, level="one", investigate=""):
    """A question asked and its page kept, as the page records them."""
    of = pd.asked(p, question, "/x", place, investigate, "owner")
    p.events.add("ergostat.question.drafted", item=of, source="ergostat", data={"rung": "ai", "drafts": 1})
    assert pd.post(live, "page/kept", json.dumps({"of": of, "level": level, "rung": "ai", "panels": panels}).encode(),
                   3600)[0] == 200
    return of


PAGE = [{"panel": "stat", "title": "How many prs are open", "size": "s", "query": {"sql": COUNT}},
        {"panel": "table", "title": "Which prs", "size": "l", "query": {"sql": GOOD}}]


def test_the_ladder_a_kept_page_answers_first_then_adapted_then_drafted_anew(tmp_path, monkeypatch):
    p = project(tmp_path)
    live = Live(p)
    f = scripted(tmp_path, monkeypatch, [dashboard(
        {"title": "How many prs are open now", "source": "sql", "query": COUNT, "kind": "stat"},
        {"title": "Which prs, newest first", "source": "sql", "query": GOOD + " order by last desc", "kind": "table"},
        title="Open prs now")])
    was = keep(p, live, "which prs are open", "dashboard:prs", PAGE, level="new")
    # program: the page kept for an alike question at the same place, offered as it is; no AI
    got = pd.answer(live, p, {"question": "which prs are open now?", "place": "dashboard:prs"})
    assert got["ok"] and got["rung"] == "program" and got["block"] == "page-finder" and got["higher"]
    assert [x["title"] for x in got["panels"]] == ["How many prs are open", "Which prs"]
    assert got["similar"]["of"] == was and got["cost_usd"] == 0 and prompts(f) == []
    assert p.events.query(n=None, item="page-finder", type="agent.ran")
    # elsewhere, or a question not alike: no kept page answers, so the AI agent drafts
    assert pd.answer(live, p, {"question": "which prs are open now?", "place": "dashboard:other"})["rung"] == "ai"
    # Regenerate: the rung above, the narrow AI agent adapting the kept page (a cheap model, a small brief)
    n = len(prompts(f))
    again = pd.answer(live, p, {"question": "which prs are open now?", "of": got["of"], "after": "program",
                                "place": "dashboard:prs"})
    assert again["ok"] and again["rung"] == "narrow-ai" and again["block"] == "page-adapter"
    assert again["session"].startswith("session/page-adapter-")
    brief = prompts(f)[n]
    assert "adapt" in brief and "which prs are open" in brief and "How many prs are open" in brief
    assert p.model.spec.blocks["page-adapter"].params.get("model") == "haiku"
    # Draft new: the AI agent, past the pages kept
    fresh = pd.answer(live, p, {"question": "which prs are open now?", "of": got["of"], "fresh": True})
    assert fresh["rung"] == "ai" and not fresh["higher"]
    q = its.one(p.events, p.model.spec, got["of"])
    assert q.fields["drafts"] == 3 and q.fields["regenerations"] == 2 and q.fields["rung"] == "ai"


def test_a_page_saved_where_it_applies_answers_by_rule_with_nothing_new(tmp_path, monkeypatch):
    p = project(tmp_path)
    live = Live(p)
    f = scripted(tmp_path, monkeypatch, ["never asked"])
    keep(p, live, "why was I asked this", "ergostat.inbox:change", PAGE, level="one",
         investigate="ergostat.inbox/change/abc")
    a = {"investigated": "ergostat.inbox/change/def", "question": "why was I asked that", "place": "ergostat.inbox:change",
         "of": "", "window": 3600, "system": "", "bind": {}, "by": "owner", "about": ""}
    assert pd._rule(live, p, p.model.spec, a) is None                    # (its panels are not in the model yet)
    with open(p.model.path, "a") as fh:                                   # the owner's Save wrote them
        fh.write("dashboards:\n  prs:\n    panels:\n" + "".join(
            f"      - {{panel: {x['panel']}, title: {x['title']}, query: {{sql: \"{x['query']['sql']}\"}}}}\n" for x in PAGE))
    got = pd._rule(live, p, p.model.spec, a)
    assert got["ok"] and got["panels"] == [] and "drawn on this page already" in got["said"]
    assert p.events.query(n=None, item="page-rule", type="agent.ran") and prompts(f) == []


GOAL_PAGE = """pages:
  ergostat.goal:
    items:
      few-in-review:
        panels:
          - {panel: table, title: Where it stands, query: {model: "all | goal $goal | where kind = goal | show name, state | as table"}}
"""


def test_the_template_reads_the_ladder_and_holds_it_to_a_goal(tmp_path):
    spec = project(tmp_path).model.spec
    assert {"questions-without-ai", "cost-per-question", "regenerations-per-kept", "kept-share"} <= set(spec.auxiliaries)
    g = spec.goals["pages-converge"]
    assert g.of.name == "regenerations-per-kept"
    assert spec.blocks["page-promoter"].type == "program"


def test_a_page_kept_for_one_goal_and_asked_again_is_proposed_for_every_goal(tmp_path, monkeypatch):
    p = project(tmp_path, more=GOAL_PAGE)
    live = Live(p)
    scripted(tmp_path, monkeypatch, ["never asked"])
    panels = [{"panel": "table", "title": "Where it stands",
               "query": {"model": "all | goal $goal | where kind = goal | show name, state | as table"}}]
    was = keep(p, live, "Why is the goal few-in-review not met?", "ergostat.goal", panels, level="item",
               investigate="ergostat.goal/few-in-review")
    assert pd.promote(live, p)["proposed"] == []                        # (not asked again yet)
    for n in range(2):                                                  # asked again: answered from the kept page
        got = pd.answer(live, p, {"investigate": "ergostat.goal/few-in-review"})
        assert got["rung"] == "rule" and got["similar"]["of"] == was
    got = pd.promote(live, p)
    assert len(got["proposed"]) == 1, got["said"]
    from ergostat.numbers import proposals as pr
    assert [x["id"] for x in pr.pending(p, p.model.spec)] == got["proposed"]   # (the judge passes it, then the Inbox asks)
    x = pr.stored(p)[got["proposed"][0]]
    assert "the page for every goal" in x["title"]
    assert x["made_by"] == "page-promoter" and x["kind"] == "display" and x["status"] == "pending"
    assert 'page: "goal"' in "".join(n for f in x["edit"]["files"] for h in f["hunks"] for n in h["new"])


ENTRY_PAGE = """pages:
  ergostat.inbox:
    items:
      change/abc:
        panels:
          - {panel: table, title: The parts it names, query: {model: "all | about $item | show kind, name | as table"}}
"""


def test_a_page_kept_for_one_inbox_entry_and_asked_again_at_its_kind_is_proposed_for_every_entry_of_it(tmp_path, monkeypatch):
    p = project(tmp_path, more=ENTRY_PAGE)
    live = Live(p)
    scripted(tmp_path, monkeypatch, ["never asked"])
    panels = [{"panel": "table", "title": "The parts it names",
               "query": {"model": "all | about $item | show kind, name | as table"}}]
    keep(p, live, "Why was I asked about this change?", pd.place_of("ergostat.inbox/change/abc", ""), panels,
         level="item", investigate="ergostat.inbox/change/abc")
    assert pd.promote(live, p)["proposed"] == []                        # (not asked again yet)
    for key in ("def", "ghi"):                                          # asked again at its kind: other change entries
        keep(p, live, "Why was I asked about this change?", "ergostat.inbox:change", panels, level="item",
             investigate=f"ergostat.inbox/change/{key}")
    got = pd.promote(live, p)
    assert len(got["proposed"]) == 1, got["said"]
    from ergostat.numbers import proposals as pr
    x = pr.stored(p)[got["proposed"][0]]
    assert x["title"].startswith("Make this the page for every change entry?")
    assert x["made_by"] == "page-promoter" and x["kind"] == "display" and x["target"] == "dashboard.ergostat.inbox.kinds.change"
    new = "".join(n + "\n" for f in x["edit"]["files"] for h in f["hunks"] for n in h["new"])
    assert "kinds:\n" in new and "change:\n" in new
    pr.accept(p, x["id"], {"at": time.time(), "window": 3600.0}, by="owner")
    q = mdl.load(tmp_path)
    assert "change" in q.spec.kind_pages["ergostat.inbox"] and "change/abc" in q.spec.item_pages["ergostat.inbox"]


def test_nothing_that_passes_is_a_failed_draft_said_and_recorded(tmp_path, monkeypatch):
    p = project(tmp_path)
    scripted(tmp_path, monkeypatch, [dashboard({"title": "A graph", "source": "sql", "query": GOOD, "kind": "graph"})])
    got = pd.answer(Live(p), p, {"question": "how many prs"})
    assert not got["ok"] and "no panel of its 3 dashboards passed" in got["error"] and got["turns"] == pd.ROUNDS
    assert p.events.query(n=None, item="page-drafter", type="agent.failed")
    assert p.events.query(n=None, item=got["of"], type="ergostat.question.drafted")[0]["data"]["failed"]
    with pytest.raises(pd.qd.Refused):
        pd.answer(Live(p), p, {"question": "  # !!make"})
    with pytest.raises(pd.qd.Refused):
        pd.answer(Live(p), p, {"investigate": "pr/1"})


PLAN = {"plan": {"problem": "Which items of the materialization pr are open, and how long they have been.",
                 "glance": ["How many prs are open now", "Which ones, the oldest first", "Each one's events"],
                 "panels": ["How many prs are open: a stat", "Which prs: a table"]}}
OTHER = {"plan": {"problem": "The prs opened over time.", "glance": ["The count"], "panels": ["How many: a stat"]}}
TWO = dashboard({"title": "How many prs are open", "source": "sql", "query": COUNT, "kind": "stat"},
                {"title": "Which prs", "source": "sql", "query": GOOD, "kind": "table"})
CONFIRM = {"confirmed": "the answer is first and every number has its comparison"}


def test_the_ai_rung_plans_first_the_plan_is_recorded_and_regenerate_makes_a_new_one(tmp_path, monkeypatch):
    p = project(tmp_path)
    f = scripted(tmp_path, monkeypatch, [PLAN, TWO, CONFIRM, OTHER, TWO, CONFIRM])
    live = Live(p)
    got = pd.answer(live, p, {"question": "I keep losing track of the prs people opened; what is stuck?",
                              "place": "materialization:pr", "bind": {"materialization": "pr"}})
    assert got["ok"] and got["plan"] == PLAN["plan"] and got["turns"] == 3
    said = prompts(f)
    assert '{"plan": {"problem"' in said[0] and "the answer first" in said[0]      # (briefed to plan first)
    assert "It is asked on the list of the materialization `pr`'s items" in said[0]
    assert "The page as it is now" not in said[0] and "The plan drafted before" not in said[0]
    assert "Your plan is noted" in said[1]
    (drafted,) = [e["data"] for e in p.events.query(n=None, item=got["of"], type="ergostat.question.drafted")]
    assert drafted["plan"] == PLAN["plan"] and drafted["from_page"] == 0
    # Regenerate: told the plan before, it makes a new one, recorded with the new draft
    again = pd.answer(live, p, {"question": got["question"], "of": got["of"], "after": "ai", "place": "materialization:pr"})
    assert again["plan"] == OTHER["plan"]
    assert "The plan drafted before" in prompts(f)[3] and "how long they have been" in prompts(f)[3]
    plans = [e["data"]["plan"] for e in p.events.query(n=None, item=got["of"], type="ergostat.question.drafted")]
    assert plans == [PLAN["plan"], OTHER["plan"]]
    # a plan given inside the dashboard counts too; none at all is no plan, and the draft still stands
    scripted(tmp_path, monkeypatch, [{"dashboard": {**TWO["dashboard"], "plan": OTHER["plan"]}}])
    assert pd.answer(live, p, {"question": "which prs"})["plan"] == OTHER["plan"]
    scripted(tmp_path, monkeypatch, [TWO])
    assert pd.answer(live, p, {"question": "which prs are there"})["plan"] is None
    assert pd.plan_of({"problem": " ", "glance": []}) is None
    assert pd.plan_of({"glance": "one"}) == {"problem": "", "glance": ["one"], "panels": []}


def test_start_from_this_page_passes_its_panels_and_a_query_s_hint_otherwise_only_its_words(tmp_path, monkeypatch):
    p = project(tmp_path)
    f = scripted(tmp_path, monkeypatch, [PLAN, TWO])
    live = Live(p)
    got = pd.answer(live, p, {"question": "make it say which are stuck", "place": "materialization:pr",
                              "bind": {"materialization": "pr"}, "start": PAGE + [{"panel": "row", "title": "A row"}]})
    brief = prompts(f)[0]
    assert got["ok"] and got["from_page"] == 2 and "## The page as it is now: start from it" in brief
    assert '"title": "Which prs"' in brief and '"kind": "table"' in brief and GOOD in brief and '"title": "A row"' not in brief
    assert p.events.query(n=None, item=got["of"], type="ergostat.question.drafted")[0]["data"]["from_page"] == 2
    # unchecked: none of the page's panels, only its place and words
    n = len(prompts(f))
    got = pd.answer(live, p, {"question": "make it say which are stuck again", "place": "materialization:pr",
                              "bind": {"materialization": "pr"}})
    brief = prompts(f)[n]
    assert got["from_page"] == 0 and "The page as it is now" not in brief and "Which prs" not in brief
    assert "The page's `$materialization` is `pr`" in brief and "materialization `pr`'s items" in brief
    # the Query page's Make a dashboard of this: its query a hint
    n = len(prompts(f))
    got = pd.answer(live, p, {"question": "a page about this", "place": "new", "hint": {"source": "sql", "query": COUNT}})
    assert "## A query the owner started from" in prompts(f)[n] and COUNT in prompts(f)[n]
    assert p.events.query(n=None, item=got["of"], type="ergostat.question.drafted")[0]["data"]["hint"] == \
        {"source": "sql", "query": COUNT}
    n = len(prompts(f))
    pd.answer(live, p, {"question": "a page about that", "hint": {"source": "nope", "query": COUNT}})
    assert "A query the owner started from" not in prompts(f)[n]


def test_each_draft_is_caused_by_the_run_that_drafted_it_and_its_session_too(tmp_path, monkeypatch):
    """What a block's run makes says which run made it (causedby), so an agent's page can list what it made: the page
    drafter's draft of a question, its session, and nothing it wrote outside a run (the owner's ask, kept, dropped)."""
    p = project(tmp_path)
    live = Live(p)
    scripted(tmp_path, monkeypatch, [dashboard({"title": "How many", "source": "sql", "query": COUNT, "kind": "stat"},
                                               {"title": "Which", "source": "sql", "query": GOOD, "kind": "table"})])
    got = pd.answer(live, p, {"question": "how many prs"})
    run = p.events.query(n=None, item="page-drafter", type="agent.started")[-1]["id"]
    by = {e["type"]: e.get("causedby") for e in p.events.query(n=None, item=got["of"])}
    assert by[f"{pd.MATERIALIZATION}.drafted"] == run and by[f"{pd.MATERIALIZATION}.asked"] is None
    assert {e["item"] for e in p.events.caused_by(run)} >= {got["of"], got["session"], "page-drafter"}
    pd.post(live, "page/kept", json.dumps({"of": got["of"], "level": "new", "rung": "ai",
                                           "panels": got["panels"]}).encode(), 3600)
    kept = p.events.query(n=None, item=got["of"], type=f"{pd.MATERIALIZATION}.kept")
    assert kept and kept[-1].get("causedby") is None           # (the owner's Save: no run's)
    # the program rung: its offer caused by its own run
    keep(p, live, "which prs are open", "dashboard:prs", PAGE, level="new")
    found = pd.answer(live, p, {"question": "which prs are open now?", "place": "dashboard:prs"})
    assert found["rung"] == "program"
    fr = p.events.query(n=None, item="page-finder", type="agent.started")[-1]["id"]
    assert [e["type"] for e in p.events.caused_by(fr) if e["item"] == found["of"]] == [f"{pd.MATERIALIZATION}.drafted"]


def test_an_event_recorded_inside_a_run_is_caused_by_it_by_any_path(tmp_path, monkeypatch):
    """Inside a run (in process, ``within``; or a block's program, ``$ERGOSTAT_RUN``) an event that names no cause is
    caused by the run; one naming its own keeps it; a run not in this record (another project's) marks nothing."""
    from ergostat.store import within
    p = project(tmp_path, ai=False)
    run = p.events.add("agent.started", item="maker", source="ergostat")["id"]
    with within(run):
        a = p.events.add("pr.opened", item="pr/9")
        b = p.events.add("pr.closed", item="pr/9", causedby=a["id"])
    assert a["causedby"] == run and b["causedby"] == a["id"]
    assert p.events.add("pr.opened", item="pr/10")["causedby"] is None
    monkeypatch.setenv("ERGOSTAT_RUN", run)
    assert p.events.add("pr.opened", item="pr/11")["causedby"] == run
    monkeypatch.setenv("ERGOSTAT_RUN", "not-a-run-here")
    assert p.events.add("pr.opened", item="pr/12")["causedby"] is None
