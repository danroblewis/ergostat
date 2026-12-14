"""The agents group's kinds of panel in the page (SPEC §4f): each draws on a declared dashboard with no page errors, and
the Agents page and an agent's own page, built-in dashboards of these panels, still draw what they drew.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_panels_agents.py
"""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, WAIT, browser, heading, opened, project_with_items, settled  # noqa: F401

pytest.importorskip("playwright.sync_api")

BOARD = """
dashboards:
  crew:
    title: The crew
    panels:
      - {panel: stat, title: Ladder, query: [{id: program, name: program, model: "all | where kind = block and rung = program | as table"}], draw: {count: true}, size: full, fit: true}
      - {panel: table, title: Every agent, query: {model: "all | where kind = block | show name, rung, runs in window, last run | as table"}, draw: {group: [rung], columns: [{name: name, format: link, to: agent}, runs in window, last run]}, size: full, fit: true}
      - {panel: document, title: What it is, query: {model: "all | where kind = block and name = worker | show what, what heading | as document"}, says: "{what heading}", draw: {format: markdown, column: what}, size: m}
      - {panel: document, title: Its definition, query: {model: "all | where kind = block and name = worker | show definition, defined at | as document"}, says: "{defined at}", draw: {format: yaml, column: definition}, size: m}
      - {panel: table, title: Its place, query: {model: "all | where kind = block and name = worker | show serves, roles, on blocks | as table"}, draw: {columns: [{name: serves, format: list}, {name: roles, format: list}, {name: on blocks, title: "", format: link, to: path, text: Show on Blocks}]}, size: m}
      - {panel: table, title: Its runs, query: {model: "all | where kind = block and name = worker | runs | as table"}, draw: {columns: [{name: id, title: when, format: link, to: item, text: "{started|ago}"}, {name: outcome, text: ["{outcome}: {note}", "{outcome}"]}]}, size: full, fit: true}
      - {panel: document, title: End of its log, query: {model: "all | where kind = block and name = worker | where log | show log | as document"}, draw: {format: log-tail, column: log, lines: 15}, quiet: true, size: m}
"""
KINDS = ("stat", "table", "document")


@pytest.fixture(scope="module")
def crew(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("crew") / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    p = Project(mdl.load(p.model.path.parent))
    p.events.add("agent.ran", item="worker", data={"seconds": 1, "note": "5 handled"}, at=time.time() - 60)
    run = p.events.add("agent.started", item="worker", source="ergostat", at=time.time() - 50,   # a run that made one:
                       data={"trigger": "schedule"})["id"]                                     # ticket 2, working
    p.events.add("ticket.working", item="ticket/2", source="worker", causedby=run, at=time.time() - 49,
                 data={"state": "working", "title": "ticket 2"})
    p.events.add("agent.ran", item="worker", source="ergostat", causedby=run, at=time.time() - 48, data={"seconds": 2})
    from ergostat.runner import log_path
    root = str(p.model.spec.root)
    log_path(p, "worker").write_text("".join(f"handled {i} in {root}/inbox\n" for i in range(60)))   # (its log)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_each_agents_kind_draws_on_a_declared_dashboard(browser, crew):  # noqa: F811
    pg = opened(browser, crew + "/crew")
    heading(pg)
    pg.wait_for_function("() => document.querySelector('#main h1').textContent.startsWith('The crew')", timeout=WAIT)
    for kind in KINDS:
        pg.locator(f".panel.panel-kind-{kind}").first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-stat", has_text="program").first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-table", has_text="Every agent").locator("a", has_text="worker").first.wait_for(timeout=WAIT)
    definition = pg.locator(".panel-kind-document", has_text="Its definition")       # its block as written, and where
    definition.locator("pre, code").first.wait_for(timeout=WAIT)
    assert "ergostat.yaml:" in definition.inner_text()
    what = pg.locator(".panel-kind-document", has_text="What it is")                  # what it is, said by its rung
    what.locator(".panel-says").wait_for(timeout=WAIT)
    assert what.locator(".panel-says").inner_text() == "Its program" and "Runs" in what.inner_text()
    pg.locator(".panel-kind-table", has_text="Its place").locator("a", has_text="Show on Blocks").wait_for(timeout=WAIT)
    pg.locator(".panel-kind-table", has_text="Its runs").locator("tbody tr", has_text="5 handled").wait_for(timeout=WAIT)
    assert settled(pg, 2000) == []
    pg.close()


def test_the_agents_page_draws_the_ladder_and_the_table(browser, crew):  # noqa: F811
    pg = opened(browser, crew + "/agents")
    assert heading(pg).startswith("Agents")
    ladder = pg.locator("[data-panel=ladder].panel-kind-stat")             # a tile a rung, its count
    ladder.locator(".general-stats").first.wait_for(timeout=WAIT)
    assert "program" in ladder.inner_text() and "rule" in ladder.inner_text()
    table = pg.locator("[data-panel=agents].panel-kind-table")             # by rung, a heading each, with the totals
    table.locator("a", has_text="worker").first.wait_for(timeout=WAIT)
    assert {"cost", "tokens", "CPU"} <= {h.strip() for h in table.locator("th").all_inner_texts()}   # what the runs cost
    assert "deterministic code" in table.inner_text()                     # (its rung's heading: rung 4, its hint)
    assert settled(pg) == []
    pg.close()


def test_an_agent_page_is_its_objects_item_page_with_its_own_panels(browser, crew):  # noqa: F811
    pg = opened(browser, crew + "/agent/worker")                  # the old address: at /agents/worker
    pg.wait_for_url("**/agents/worker", timeout=WAIT)
    assert heading(pg) == "worker"
    for kind in ("document", "table", "log"):                                  # a dashboard: no section by hand
        pg.locator(f".panel-grid .panel-kind-{kind}").first.wait_for(timeout=WAIT)
    runs = pg.locator("[data-panel=its-runs]")
    runs.locator("tbody tr", has_text="5 handled").wait_for(timeout=WAIT)
    made = pg.locator("[data-panel=what-it-made]")                  # what it made: a row an item
    made.locator("tbody tr", has_text="ticket 2").wait_for(timeout=WAIT)
    assert made.locator("tbody tr").count() == 1 and "working" in made.inner_text() and "ticket" in made.inner_text()
    assert "ticket/2" in (made.locator("tbody tr a").first.get_attribute("href") or "")
    ids = pg.locator("article.panel").evaluate_all("(xs) => xs.map((x) => x.getAttribute('data-panel'))")
    # Now, History and what it made (story 14) each on the page; where each sits is the solver's
    assert {"agent", "now", "its-runs", "what-it-made"} <= set(ids), ids
    pg.locator("[data-panel=what-it-made-by-materialization] .group-head", has_text="ticket").wait_for(timeout=WAIT)
    head = pg.locator("[data-panel=agent]")
    head.locator(".general-fields").wait_for(timeout=WAIT)
    assert "rung" in head.inner_text() and "program" in head.inner_text()     # its rung, always (invariant 4)
    summary = pg.locator("[data-panel=summary] [data-field=materialization]")        # its object's: a document of its row
    summary.wait_for(timeout=WAIT)
    assert "ergostat.agent" in summary.inner_text()
    pg.locator("[data-panel=fields]").wait_for(timeout=WAIT)
    # the end of its log: a document of its block's reading log, its last 15 lines, the rest a click away, no path
    tail = pg.locator(".panel-kind-document pre.log-tail")
    tail.wait_for(timeout=WAIT)
    assert tail.inner_text().splitlines() == [f"handled {i} in inbox" for i in range(45, 60)]
    pg.locator(".panel-kind-document button[data-more]", has_text="Show all 40 lines").click()
    pg.wait_for_function("() => document.querySelector('.panel-kind-document pre.log-tail').innerText.split('\\n').length === 40",
                         timeout=WAIT)
    assert settled(pg) == []
    run = runs.locator("tbody tr", has_text="5 handled").locator("a").first   # each run: its object (§9.1); the one
    href = run.get_attribute("href") or ""                                      # that said "5 handled" (the newest,
    assert "ergostat.run" in href                                               # ticket 2's, said nothing)
    run.click()
    pg.wait_for_url("**" + href, timeout=WAIT)
    pg.wait_for_selector("#main [data-panel=its-runs]", state="detached", timeout=WAIT)   # (the agent's page gone)
    pg.locator("#main", has_text="worker").wait_for(timeout=WAIT)
    pg.locator("#main", has_text="5 handled").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_an_agent_the_model_does_not_have_is_said(browser, crew):  # noqa: F811
    pg = opened(browser, crew + "/agent/nobody")
    pg.locator("p.no-agent").wait_for(timeout=WAIT)
    pg.close()
