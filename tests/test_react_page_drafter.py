"""A question answered with a page, on the page (the owner, 2026-11-30; the modelling template's `pages: ask`,
ergostat/query/pagedrafter.py, lib/draftPage.ts): the dashboard editor's Draft with AI box drafts panels into the edit,
unsaved; Regenerate asks again and the drafts are stepped through; Save keeps it (recorded as kept, at its level). An
Inbox entry's page has Investigate with AI, its panels drafted below the four parts, parametric on `$item`, saved for
this entry only. Over the Story 1 fixture with Story 3's goal stuck (`--held`); no AI is spent: the agent is
tests/fake_ai.py, scripted."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import quote

import pytest
import yaml

from ergostat import web
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401  (browser: the module's fixture)

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                                   reason="the React page is not built")]

_SPEC = importlib.util.spec_from_file_location("story1_build", Path(__file__).parent / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)

ROOT = Path(__file__).resolve().parent
GOALS = "all | where kind = goal | show name, state, keeps, value | as table"
FIRST = {"dashboard": {"title": "Goals now", "panels": [
    {"title": "How many goals are stuck", "source": "model", "kind": "stat", "size": "s",
     "query": "all | where kind = goal and state = stuck | show name | as table"},
    {"title": "Each goal as it reads now", "source": "model", "kind": "table", "size": "l", "query": GOALS}]}}
SECOND = {"dashboard": {"title": "Goals now", "panels": [
    {"title": "Which goals are stuck", "source": "model", "kind": "table", "size": "full",
     "query": "all | where kind = goal and state = stuck | show name, why | as table"},
    {"title": "Each goal as it reads now", "source": "model", "kind": "table", "size": "full", "query": GOALS}]}}
CONFIRM = {"confirmed": "the answer is first, above the fold"}   # (its self-check: the draft stands)
INVESTIGATED = {"dashboard": {"title": "Why stopper", "panels": [
    {"title": "Where its goal stands", "source": "model", "kind": "table", "size": "full",
     "query": "all | about $item | where kind = goal | show name, state, stuck at, who acts | as table"},
    {"title": "The parts it names", "source": "model", "kind": "table", "size": "m",
     "query": "all | about $item | show kind, name | as table"}]}}


@pytest.fixture
def site(tmp_path, monkeypatch):
    p = story1.build(tmp_path / "chirp", time.time(), held=True, pages=True)
    script = tmp_path / "answers.json"
    monkeypatch.setenv("ERGOSTAT_AI", str(ROOT / "fake_ai.py"))
    monkeypatch.setenv("ERGOSTAT_FAKE_AI", str(script))
    server, url = web.serve(p, 0)
    try:
        yield p, url, script
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f'article.panel[aria-label="{title}"]')


def questions(p, kind: str) -> list[dict]:
    return [e["data"] for e in p.events.query(n=None, type=f"ergostat.question.{kind}")]


def test_a_new_dashboard_is_drafted_from_a_question_regenerated_and_saved(browser, site):
    p, url, script = site
    script.write_text(json.dumps([FIRST, CONFIRM, SECOND, CONFIRM]))
    pg = opened(browser, url + "/diagrams")
    pg.wait_for_selector("#nav a", timeout=WAIT)
    pg.locator("#nav").hover()
    pg.get_by_role("button", name="New dashboard").click()
    box = pg.get_by_test_id("page-draft")
    box.get_by_label("The question this page should answer").fill("which of my goals are stuck?")
    box.get_by_role("button", name="Draft", exact=True).click()
    panel(pg, "How many goals are stuck").wait_for(timeout=WAIT)
    panel(pg, "Each goal as it reads now").wait_for(timeout=WAIT)
    said = box.get_by_role("status")
    said.get_by_text(re.compile(r"Drafted by page-drafter, AI agent \(rung 1\): 2 panels")).wait_for(timeout=WAIT)
    said.get_by_text(re.compile(r"Checked against the design guide; it stands as drafted\.")).wait_for(timeout=WAIT)
    assert "page-drafter" in said.get_by_role("link", name="Its session").get_attribute("href")
    assert pg.locator("input[aria-label='Its name']").input_value() == "goals-now"        # (from the draft's title)
    box.get_by_role("button", name="Regenerate").click()
    panel(pg, "Which goals are stuck").wait_for(timeout=WAIT)
    assert panel(pg, "How many goals are stuck").count() == 0                          # (the last draft's replaced)
    assert box.get_by_test_id("draft-step").inner_text() == "draft 2 of 2"
    box.get_by_role("button", name="An earlier draft").click()
    panel(pg, "How many goals are stuck").wait_for(timeout=WAIT)
    box.get_by_role("button", name="A later draft").click()
    panel(pg, "Which goals are stuck").wait_for(timeout=WAIT)
    pg.locator("button[data-save=one]").click()
    pg.wait_for_url("**/goals-now", timeout=WAIT)
    got = yaml.safe_load(p.model.path.read_text())["dashboards"]["goals-now"]
    assert [x["title"] for x in got["panels"]] == ["Which goals are stuck", "Each goal as it reads now"]
    deadline = time.time() + WAIT / 1000
    while not questions(p, "kept") and time.time() < deadline:
        pg.wait_for_timeout(100)
    (kept,) = questions(p, "kept")
    assert kept["level"] == "new" and kept["rung"] == "ai" and len(kept["kept"]) == 2
    asked = questions(p, "asked")
    assert len(asked) == 1 and asked[0]["question"] == "which of my goals are stuck?" and asked[0]["place"] == "new"
    assert [d["regenerated"] for d in questions(p, "drafted")] == [False, True]
    assert settled(pg) == []
    pg.close()


def test_investigate_with_ai_drafts_panels_below_an_inbox_entry_s_parts_saved_for_it_alone(browser, site):
    p, url, script = site
    script.write_text(json.dumps([INVESTIGATED]))
    pg = opened(browser, url + "/ergostat.inbox/change/d4e8a7")
    panel(pg, "3  Likely cause").wait_for(timeout=WAIT)
    assert not questions(p, "asked")                                       # nothing asked until the owner clicks
    pg.get_by_role("button", name="Investigate with AI").click()
    panel(pg, "Where its goal stands").get_by_text("tasks-running-held").first.wait_for(timeout=WAIT)
    panel(pg, "The parts it names").wait_for(timeout=WAIT)
    box = pg.get_by_test_id("page-draft")
    assert "Why was I asked" in box.get_by_label("The question this page should answer").input_value()
    titles = pg.locator("article.panel").evaluate_all("(xs) => xs.map((x) => x.getAttribute('aria-label'))")
    assert titles.index("Where its goal stands") > titles.index("3  Likely cause")        # below the four parts
    pg.locator("button[data-save=item]").click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)
    text = p.model.path.read_text() + "".join(f.read_text() for f in p.model.path.parent.glob("*.yaml"))
    assert "all | about $item | where kind = goal" in text                 # parametric: $item, not the entry's id
    deadline = time.time() + WAIT / 1000
    while not questions(p, "kept") and time.time() < deadline:
        pg.wait_for_timeout(100)
    (kept,) = questions(p, "kept")
    assert kept["level"] == "item" and kept["rung"] == "ai"
    (asked,) = questions(p, "asked")
    assert asked["place"] == "ergostat.inbox:change" and asked["investigated"] == "ergostat.inbox/change/d4e8a7"
    # asked again: the page saved for this entry answers by rule, drawn already, no AI
    calls = Path(str(script) + ".n").read_text()
    pg.get_by_role("button", name="Investigate with AI").click()
    pg.get_by_test_id("page-draft").get_by_text(re.compile("Already answered by a rule: 0 panels")).wait_for(timeout=WAIT)
    assert pg.get_by_test_id("page-draft").get_by_text("drawn on this page already").count() == 1
    assert Path(str(script) + ".n").read_text() == calls
    assert settled(pg) == []
    pg.close()


def test_an_entry_opened_shows_the_investigation_the_page_designer_drafted_before(browser, site):
    """`pages: auto` (query/pagedesigner.py): the page designer investigated the entry when it was raised, so its
    panels are there when the owner opens it, unsaved, with no click and no AI spent on opening."""
    from ergostat.query import pagedrafter as pd
    from ergostat.web.server import Live
    p, url, script = site
    script.write_text(json.dumps([INVESTIGATED]))
    got = pd.answer(Live(p), p, {"investigate": "ergostat.inbox/change/d4e8a7"}, by="page-designer")
    assert got["ok"]
    calls = Path(str(script) + ".n").read_text()
    pg = opened(browser, url + "/ergostat.inbox/change/d4e8a7")
    panel(pg, "Where its goal stands").get_by_text("tasks-running-held").first.wait_for(timeout=WAIT)
    panel(pg, "The parts it names").wait_for(timeout=WAIT)
    box = pg.get_by_test_id("page-draft")
    assert "Why was I asked" in box.get_by_label("The question this page should answer").input_value()
    box.get_by_text(re.compile("Drafted by the page designer when this was raised")).wait_for(timeout=WAIT)
    titles = pg.locator("article.panel").evaluate_all("(xs) => xs.map((x) => x.getAttribute('aria-label'))")
    assert titles.index("Where its goal stands") > titles.index("3  Likely cause")        # below the four parts
    assert Path(str(script) + ".n").read_text() == calls                                  # nothing drafted on opening
    assert [a["asked_by"] for a in questions(p, "asked")] == ["page-designer"]
    assert settled(pg) == []
    pg.close()


PLAN = {"plan": {
    "problem": "Items of the projection task that entered running and never left it: the stock of tasks running, and "
               "the items that stay in it.",
    "glance": ["How many tasks are running now (the answer)", "Tasks by state: how running compares with stopped",
               "Which tasks are running, the oldest first (where to look closer)"],
    "panels": ["How many tasks are running now: a stat", "Tasks by state: bars", "The running tasks, oldest first: a table"]}}
STUCK = {"dashboard": {"title": "Tasks stuck running", "panels": [
    {"title": "How many tasks are running now", "source": "sql", "kind": "stat", "size": "s",
     "query": "select count(*) as n from item_list where projection = :projection and state = 'running'"},
    {"title": "Tasks by state", "source": "sql", "kind": "bars", "size": "l",
     "query": "select state, count(*) as n from item_list where projection = :projection group by state order by n desc"},
    {"title": "The running tasks, the oldest first", "source": "model", "kind": "table", "size": "full",
     "query": "all | projection $projection | items | where state = running | show id, cluster, first | as table"}]}}
PARAGRAPH = ("Every morning I open this list and I can't tell whether anything is wrong.\n"
             "Some tasks seem to start and never stop, and I'd like to know how many, since when, and which ones, "
             "so I know where to look first.\n"
             "Mostly I want the answer at the top, and then the list.")


def shots(pg, name: str, at=None):
    """With DRAFT_SHOTS=DIR, the page at 1280 wide in light and dark, kept there to look at."""
    d = os.environ.get("DRAFT_SHOTS")
    if not d:
        return
    Path(d).mkdir(parents=True, exist_ok=True)
    pg.set_viewport_size({"width": 1280, "height": 900})
    for theme in ("light", "dark"):
        pg.emulate_media(color_scheme=theme)
        pg.mouse.move(0, 0)
        if at is not None:
            at.scroll_into_view_if_needed()
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(Path(d) / f"draft-{name}-{theme}.png"), full_page=at is None)
    pg.emulate_media(color_scheme="light")


def test_from_a_projection_s_items_a_paragraph_is_planned_then_drafted_and_saved(browser, site):
    p, url, script = site
    script.write_text(json.dumps([PLAN, STUCK, CONFIRM, PLAN, STUCK, CONFIRM]))
    pg = opened(browser, url + "/task")
    pg.locator("article.panel").first.wait_for(timeout=WAIT)
    pg.get_by_role("button", name="Draft a page with AI…").click()
    box = pg.get_by_test_id("page-draft")
    ask = box.get_by_label("The question this page should answer")
    pg.wait_for_function("document.activeElement && document.activeElement.id === 'dash-draft-q'", timeout=WAIT)
    assert ask.evaluate("(e) => e.tagName") == "TEXTAREA"
    h0 = ask.evaluate("(e) => e.getBoundingClientRect().height")
    ask.fill(PARAGRAPH)
    assert ask.evaluate("(e) => e.getBoundingClientRect().height") > h0             # (it grows with a paragraph)
    assert box.get_by_label("Start from this page").is_checked() is False
    ask.press("Enter")                                                               # (Enter is a new line: no draft)
    assert not questions(p, "asked")
    ask.press("ControlOrMeta+Enter")
    plan = box.get_by_test_id("draft-plan")
    plan.get_by_text("never left it").wait_for(timeout=WAIT)
    assert plan.locator("ol").first.locator("li").all_inner_texts()[0] == "How many tasks are running now (the answer)"
    panel(pg, "How many tasks are running now").wait_for(timeout=WAIT)
    panel(pg, "The running tasks, the oldest first").wait_for(timeout=WAIT)
    titles = pg.locator("article.panel").evaluate_all("(xs) => xs.map((x) => x.getAttribute('aria-label'))")
    assert titles == ["How many tasks are running now", "Tasks by state", "The running tasks, the oldest first"]  # a whole new page
    brief = json.loads(Path(str(script) + ".prompts").read_text().splitlines()[0])
    assert "start and never stop" in brief and "The page's `$projection` is `task`" in brief
    assert "The page as it is now" not in brief
    shots(pg, "plan", plan)
    (drafted,) = questions(p, "drafted")
    assert drafted["plan"] == PLAN["plan"] and drafted["from_page"] == 0
    plan.locator("summary").click()                                               # (it folds)
    assert plan.get_attribute("open") is None
    # started from this page: its panels given, and the draft is the whole page
    box.get_by_label("Start from this page").check()
    box.get_by_role("button", name="Draft", exact=True).click()
    box.get_by_test_id("draft-step").get_by_text("draft 2 of 2").wait_for(timeout=WAIT)
    brief = json.loads(Path(str(script) + ".prompts").read_text().splitlines()[3])   # (the 3rd: its self-check)
    assert "## The page as it is now: start from it" in brief
    panel(pg, "Tasks by state").wait_for(timeout=WAIT)
    titles = pg.locator("article.panel").evaluate_all("(xs) => xs.map((x) => x.getAttribute('aria-label'))")
    assert titles == ["How many tasks are running now", "Tasks by state", "The running tasks, the oldest first"]
    pg.locator("button[data-save=one]").click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)
    text = "".join(f.read_text() for f in p.model.path.parent.glob("*.yaml"))
    assert "all | projection $projection | items | where state = running" in text
    deadline = time.time() + WAIT / 1000
    while not questions(p, "kept") and time.time() < deadline:
        pg.wait_for_timeout(100)
    (kept,) = questions(p, "kept")
    assert kept["level"] == "one" and kept["rung"] == "ai" and len(kept["kept"]) == 3
    panel(pg, "The running tasks, the oldest first").wait_for(timeout=WAIT)
    shots(pg, "dashboard")
    assert settled(pg) == []
    pg.close()


def test_the_query_page_makes_a_dashboard_of_its_query_a_hint_to_the_drafter(browser, site):
    p, url, script = site
    q = "select state, count(*) as n from item_list where projection = 'task' group by state"
    script.write_text(json.dumps([PLAN, {"dashboard": {"title": "Tasks", "panels": [
        {"title": "Tasks by state", "source": "sql", "kind": "bars", "query": q},
        {"title": "Tasks by state, as a table", "source": "sql", "kind": "table", "query": q}]}}]))
    pg = opened(browser, url + "/query?source=sql&q=" + quote(q))
    pg.get_by_test_id("query-drawn-by").wait_for(timeout=WAIT)
    pg.get_by_role("button", name="Make a dashboard of this…").click()
    box = pg.get_by_test_id("page-draft")
    pg.wait_for_function("document.activeElement && document.activeElement.id === 'dash-draft-q'", timeout=WAIT)
    box.get_by_text("From the query (sql)").wait_for(timeout=WAIT)
    assert box.get_by_label("Start from this page").count() == 0                   # (a new dashboard: no page yet)
    box.get_by_label("The question this page should answer").fill("which tasks never stop?")
    box.get_by_role("button", name="Draft", exact=True).click()
    box.get_by_test_id("draft-plan").wait_for(timeout=WAIT)
    brief = json.loads(Path(str(script) + ".prompts").read_text().splitlines()[0])
    assert "## A query the owner started from" in brief and q in brief
    assert questions(p, "drafted")[0]["hint"] == {"source": "sql", "query": q}
    assert settled(pg) == []
    pg.close()


def test_a_question_asked_on_the_overview_replaces_its_panels_with_the_drafted_page(browser, site):
    """The owner, 2026-11-30: "make a dashboard with nothing in it ... maybe one panel that gives the current date" on
    the Overview appended its panel after the Overview's own. A question is answered with a whole page: the draft is
    the page shown, the Overview's panels gone from it until Cancel."""
    p, url, script = site
    script.write_text(json.dumps([{"dashboard": {"title": "Today", "panels": [
        {"title": "Today's date", "source": "model", "kind": "table", "size": "full", "query": GOALS}]}}]))
    pg = opened(browser, url + "/")
    pg.locator("article.panel").first.wait_for(timeout=WAIT)
    before = pg.locator("article.panel").count()
    assert before > 1
    pg.get_by_role("button", name="Draft a page with AI…").click()
    box = pg.get_by_test_id("page-draft")
    box.get_by_label("The question this page should answer").fill("a page with nothing but today's date")
    box.get_by_role("button", name="Draft", exact=True).click()
    panel(pg, "Today's date").wait_for(timeout=WAIT)
    titles = pg.locator("article.panel").evaluate_all("(xs) => xs.map((x) => x.getAttribute('aria-label'))")
    assert titles == ["Today's date"]
    assert settled(pg) == []
    pg.close()


def test_a_draft_asked_from_a_tab_older_than_the_server_s_run_still_drafts(browser, site):
    """The owner (2026-12-01): the AI drafter kept saying "only the page may ask": a tab loaded before ergostat started
    again holds the last run's token. The write refused for it reads this run's token from the page and is sent again."""
    p, url, script = site
    script.write_text(json.dumps([FIRST, CONFIRM]))
    pg = opened(browser, url + "/diagrams")
    pg.wait_for_selector("#nav a", timeout=WAIT)
    pg.evaluate("document.querySelector('meta[name=\"ergostat-token\"]').content = 'the-last-run-s-token'")
    pg.locator("#nav").hover()
    pg.get_by_role("button", name="New dashboard").click()
    box = pg.get_by_test_id("page-draft")
    box.get_by_label("The question this page should answer").fill("which of my goals are stuck?")
    box.get_by_role("button", name="Draft", exact=True).click()
    panel(pg, "How many goals are stuck").wait_for(timeout=WAIT)
    assert pg.evaluate("document.querySelector('meta[name=\"ergostat-token\"]').content") != "the-last-run-s-token"
    assert "only the page may ask" not in pg.inner_text("body")
    pg.close()


def test_the_page_drafter_s_page_lists_the_questions_it_drafted_each_opening_its_drafts(browser, site):
    """questions-answered (the owner, 2026-12-01: "what I actually want to see is the artifacts that it's produced ...
    the page drafts"): the agent page of page-drafter has What it made above Its runs, a row a question it drafted with
    its state, linking to the question's page, which shows its drafts (each one's panels) and the one kept."""
    from ergostat.query import pagedrafter as pd
    from ergostat.web.server import Live
    p, url, script = site
    script.write_text(json.dumps([FIRST, CONFIRM, SECOND, CONFIRM]))
    live = Live(p)
    one = pd.answer(live, p, {"question": "which of my goals are stuck?"})
    two = pd.answer(live, p, {"question": "what is each goal reading now?"})
    assert one["ok"] and two["ok"]
    pd.kept(p, {"of": one["of"], "level": "new", "rung": "ai", "panels": one["panels"]})
    pg = opened(browser, url + "/agents/page-drafter")
    made = pg.locator("[data-panel=what-it-made]")
    made.locator("tbody tr").nth(1).wait_for(timeout=WAIT)
    ids = pg.locator("article.panel").evaluate_all("(xs) => xs.map((x) => x.getAttribute('data-panel'))")
    assert ids.index("what-it-made") < ids.index("its-runs")
    rows = made.locator("tbody tr")
    assert rows.count() == 2
    text = made.inner_text()
    assert "Goals now" in text and "kept" in text and "drafted" in text and "ergostat.question" in text
    assert "which of my goals are stuck?" in made.locator("tbody tr", has_text="kept").inner_text()   # (its words)
    link = made.locator("tbody tr", has_text="kept").locator("a").first
    assert one["of"].split("/", 1)[1] in (link.get_attribute("href") or "")
    assert settled(pg) == []
    assert link.inner_text() == "which of my goals are stuck?"           # (its words, never its hash)
    link.click()
    pg.wait_for_url(f"**/{one['of'].split('/', 1)[1]}*", timeout=WAIT)
    pg.wait_for_function("() => document.querySelector('#main [data-under]')?.textContent === 'which of my goals are stuck?'",
                         timeout=WAIT)                                    # its page's head says the question, under its key
    pg.locator("#main", has_text="How many goals are stuck").first.wait_for(timeout=WAIT)   # its draft's panels
    pg.locator("#main", has_text="kept").first.wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()
