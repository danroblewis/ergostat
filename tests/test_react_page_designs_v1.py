"""Design v1 on the page (web/ui/src/lib/designs/v1.json; system dynamics first, Story 1): the switch to it, and each
of its pages drawn with no page errors and its main panels there: the Overview, a block's page (a collector and an AI
block), an item of ergostat.unexplained, a model change, a session with its Transcript, a projection, the Inbox and
Diagrams."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat import transcripts as tr
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401
from tests.test_react_page_designs import fold_rules, schema_evidence

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ROOT = Path(__file__).resolve().parent
ITEM = "ergostat.unexplained/ec2-feed"
CHANGE = "ergostat.model-change/7f3a9c"
SESSION = "session/drafter-e02b"
DRAFT = "projections:\n  instance:\n    query: source == 'ec2-feed'\n    time: data.time\n"


def line(kind, content, uid, parent=None, usage=None, mid=None):
    msg = {"role": kind, "content": content}
    if usage:
        msg.update(usage=usage, id=mid, model="claude-haiku-4-5")
    return {"type": kind, "uuid": uid, "parentUuid": parent, "timestamp": "2026-11-29T07:52:00Z", "message": msg}


LINES = [
    line("user", "### Requests (1)\n1. `source: ec2-feed`, 4,136 events", "u1"),
    line("assistant", [{"type": "tool_use", "id": "toolu_01", "name": "Bash",
                        "input": {"command": "ergostat events shape --source ec2-feed"}}], "a1", "u1",
         {"input_tokens": 200, "output_tokens": 180}, "m1"),
    line("user", [{"type": "tool_result", "tool_use_id": "toolu_01", "content": "detail-type text 2 values"}], "r1", "a1"),
    line("assistant", [{"type": "text", "text": "instance is **ready**."}], "a2", "r1",
         {"input_tokens": 10, "output_tokens": 60}, "m2"),
]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("design-v1") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    now = time.time()
    for n, states in ((1, ("arrived", "started")), (2, ("arrived",)), (3, ("arrived", "started", "stopped"))):
        for j, s in enumerate(states):
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n}, at=now - 600 + 60 * n + 10 * j)
    for i in range(4):
        p.events.add("aws.eventbridge", item=f"i-{i}", source="ec2-feed", data={"n": i}, at=now - 30 - 60 * i)
    p.events.add("ergostat.unexplained.unexplained", item=ITEM, source="ergostat", at=now - 500,
                 data={"source": "ec2-feed", "type": "aws.eventbridge", "count": 4136})
    p.events.add("ergostat.model-change.made", item=CHANGE, source="drafter", at=now - 450,
                 data={"title": "projection instance drafted", "kind": "structure", "made_by": "drafter",
                       "drafted": {"instance": DRAFT}})
    p.events.add("ergostat.model-change.sent-back", item=CHANGE, source="model-reviewer", at=now - 300,
                 data={"verdict": {"verdict": "passed", "why": "all of its events taken", "by": "judge"},
                       "review": {"verdict": "revise", "summary": "two findings", "by": "model-reviewer",
                                  "findings": [{"check": "time", "says": "fold by the event's time"}]}})
    p.events.add("ergostat.unexplained.sent-back", item=ITEM, source="ergostat", at=now - 200,
                 data={"round": 2, "latest": "fold by the event's time", "change": "ergostat.model-change/7f3a9c"})
    run = p.events.add("agent.started", item="drafter", source="ergostat", data={"trigger": "schedule"})["id"]
    p.events.add("session.started", item=SESSION, source="drafter", causedby=run, data={"role": "drafter", "model": "haiku"})
    seen: set = set()
    p.events.add_many([{**tr.line_event(SESSION, json.dumps(x), n, "f.jsonl", seen, time.time()), "source": "drafter"}
                       for n, x in enumerate(LINES, 1)])
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f'article.panel[aria-label="{title}"]')


def head(pg):
    """The page's head (C8 with crumbs): its breadcrumbs, its kind word and name, its facts."""
    h = pg.locator("[data-page-head]")
    h.first.wait_for(timeout=WAIT)
    return h.first


def crumbs(pg) -> list[str]:
    return [c.strip() for c in head(pg).locator("[data-crumbs]").inner_text().split("/")]


def present(pg, *titles: str) -> None:
    for t in titles:
        panel(pg, t).first.wait_for(timeout=WAIT)


def test_the_switch_to_v1(browser, site):
    pg = opened(browser, site + "/overview")
    choice = pg.locator("#when select[aria-label='Page design']")
    choice.wait_for(timeout=WAIT)
    choice.select_option("v1")
    present(pg, "Your events, and what modelling does with them: events-explained", "What unexplained-events holds")
    assert "design=v1" in pg.url
    choice.select_option("current")
    present(pg, "At a glance")
    assert panel(pg, "What unexplained-events holds").count() == 0
    assert settled(pg) == []
    pg.close()


def test_v1_overview(browser, site):
    pg = opened(browser, site + "/overview?design=v1")
    assert crumbs(pg)[-1] == "Overview" and pg.locator(".page > h1").count() == 0   # the head a panel's, not the page's
    present(pg, "Your events, and what modelling does with them: events-explained",
            "Your events, by source", "Levels", "Rates", "What unexplained-events holds")
    panel(pg, "Your events, and what modelling does with them: events-explained").locator("svg").first.wait_for(timeout=WAIT)
    panel(pg, "Your events, and what modelling does with them: events-explained").locator(".diagram-legend[data-legend=dynamics]").wait_for(timeout=WAIT)
    panel(pg, "Your events, by source").locator("a", has_text="ec2-feed").wait_for(timeout=WAIT)
    held = panel(pg, "What unexplained-events holds")
    held.locator("td[data-col='source']", has_text="ec2-feed").wait_for(timeout=WAIT)      # (a model query: its fields)
    assert held.locator("td[data-col='count']", has_text="4,136").count() == 1      # (thousands separated)
    assert "ergostat.unexplained/" not in held.inner_text()             # a row opens its page; its id is not written
    assert settled(pg) == []
    pg.close()


def test_v1_a_collector(browser, site):
    pg = opened(browser, site + "/agents/ec2-feed?design=v1")
    present(pg, "Its place in the stocks and flows", "Its events", "Its daemon", "Its definition", "What it records")
    assert crumbs(pg)[-2:] == ["program block", "ec2-feed"]                  # system path / kind / name
    panel(pg, "What it records").locator("td[data-col='type']", has_text="aws.eventbridge").wait_for(timeout=WAIT)
    assert head(pg).locator("[data-kind]").inner_text().strip() == "program block"   # its rung, small and grey
    assert "the model is empty" not in panel(pg, "Its place in the stocks and flows").inner_text()
    assert settled(pg) == []
    pg.close()


def test_v1_an_ai_block(browser, site):
    pg = opened(browser, site + "/agents/drafter?design=v1")
    present(pg, "Its place in the stocks and flows", "Its events", "Its runs", "Its sessions", "Its definition")
    assert crumbs(pg)[-2:] == ["AI block", "drafter"]
    panel(pg, "Its sessions").locator("tbody tr").first.wait_for(timeout=WAIT)      # a running run's session
    runs = panel(pg, "Its runs")                                              # a lane an outcome, named in the gutter
    runs.locator(".spans-lane[data-lane='running']").wait_for(timeout=WAIT)
    assert runs.locator(".span-words").count() == 0                           # no word cut short inside a span
    assert settled(pg) == []
    pg.close()


def test_v1_an_item_of_ergostat_unexplained(browser, site):
    pg = opened(browser, site + "/" + ITEM + "?design=v1")
    present(pg, "Its share of unexplained-events", "Where the loop is", "The draft citing it")
    assert crumbs(pg)[-2:] == ["ergostat.unexplained", "source: ec2-feed · aws.eventbridge"]   # by its fields
    assert ITEM not in head(pg).locator("h1").inner_text() and "group" not in head(pg).inner_text()
    head(pg).locator("[data-trail] a").wait_for(timeout=WAIT)
    first = head(pg).locator("dt", has_text="first").locator("xpath=following-sibling::dd")   # a time, written as one
    assert not first.inner_text().replace(".", "").isdigit()
    panel(pg, "The draft citing it").locator("td", has_text="projection instance drafted").click()
    pg.wait_for_url("**/7f3a9c**", timeout=WAIT)                     # the row opens the change's page
    assert crumbs(pg)[-1] == "projection instance drafted"
    assert settled(pg) == []
    pg.close()


def test_v1_a_model_change(browser, site):
    pg = opened(browser, site + "/" + CHANGE + "?design=v1")
    present(pg, "Its path through modelling's changes", "The draft over time", "The judge's numbers",
            "The reviewer's findings", "The draft")
    head(pg).get_by_text("drafter").first.wait_for(timeout=WAIT)
    panel(pg, "The reviewer's findings").get_by_text("fold by the event's time").wait_for(timeout=WAIT)
    diff = panel(pg, "The draft").locator("[data-diff-view]")               # against the model as written: all added
    diff.locator('[data-diff="added"]', has_text="instance").first.wait_for(timeout=WAIT)
    assert diff.locator('[data-diff="taken"]').count() == 0
    assert settled(pg) == []
    pg.close()


def test_v1_a_session_is_its_own_page_with_its_transcript(browser, site):
    pg = opened(browser, site + "/" + SESSION + "?design=v1")
    present(pg, "Transcript")
    assert crumbs(pg)[-2:] == ["session", "drafter-e02b"]
    head(pg).get_by_text("haiku").first.wait_for(timeout=WAIT)
    panel(pg, "Transcript").locator(".transcript-call[data-call='Bash']").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_v1_a_projection(browser, site):
    pg = opened(browser, site + "/task?design=v1")
    assert crumbs(pg)[-2:] == ["projection", "task"]
    present(pg, "Its schema", "Its fold rules", "Its objects in each state", "Its newest objects")
    fold_rules(pg)
    schema_evidence(pg)
    states = panel(pg, "Its objects in each state")      # now, the median and the 90th beside each bar
    states.locator("tr[data-state='running'] td[data-col='items now']").wait_for(timeout=WAIT)
    assert [states.locator("th", has_text=w).count() >= 1 for w in ("now", "median", "90th")] == [True] * 3
    assert settled(pg) == []
    pg.close()


def test_v1_inbox(browser, site):
    pg = opened(browser, site + "/inbox?design=v1")
    assert crumbs(pg)[-1] == "Inbox"
    present(pg, "Each decision", "Everything asked, answered or not")
    assert settled(pg) == []
    pg.close()


def test_v1_diagrams(browser, site):
    pg = opened(browser, site + "/diagrams?design=v1")
    assert crumbs(pg)[-1] == "Diagrams"
    present(pg, "Its stocks and flows", "Levels", "Rates")
    panel(pg, "Its stocks and flows").locator("svg").first.wait_for(timeout=WAIT)
    panel(pg, "Its stocks and flows").locator(".diagram-legend[data-legend=dynamics] .legend").wait_for(timeout=WAIT)
    # pending: a dashed frame for the projection still being drafted for ec2-feed's events, named by the projection its
    # change drafts (instance), its source under it, saying where it is
    frame = panel(pg, "Its stocks and flows").locator(".sd-pending[data-pending='instance']")
    frame.wait_for(timeout=WAIT)
    assert "drafting, round 2" in frame.text_content() and frame.locator(f"[data-pending-item='{ITEM}']").count() == 1
    assert "source: ec2-feed" in frame.text_content()
    assert settled(pg) == []
    pg.close()


def test_v1_a_model_changes_draft_over_time_is_in_its_actors_lanes(browser, site):
    pg = opened(browser, site + "/" + CHANGE + "?design=v1")
    lanes = panel(pg, "The draft over time").locator(".spans-lane")
    lanes.first.wait_for(timeout=WAIT)
    assert [lanes.nth(i).get_attribute("data-lane") for i in range(lanes.count())] == [
        "drafter", "judge", "model-reviewer", "you"]                       # kept in order, each even when empty
    judge = panel(pg, "The draft over time").locator(".spans-lane[data-lane='judge'] .item-timeline-span")
    assert judge.first.get_attribute("data-state") == "made"
    drafter = panel(pg, "The draft over time").locator(".spans-lane[data-lane='drafter'] .item-timeline-span")
    assert drafter.first.get_attribute("data-state") == "sent-back" and drafter.first.get_attribute("data-open") == ""
    assert settled(pg) == []
    pg.close()
