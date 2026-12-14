"""The attention group's panels in the page (SPEC §4f): each kind draws on a declared dashboard with no page error, and
the pages drawn from them (the Diagram page's side list, the Goals page, a goal's detail) still draw.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_panels_attention.py
"""

from __future__ import annotations

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from ergostat.web import server as ws
from tests.test_react_pages import EXAMPLE, WAIT, browser, heading, opened, project_with_items, settled, site  # noqa: F401

pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.skipif(not (ws.STATIC / "app" / "index.html").is_file(), reason="the React page is not built")

DECLARED = """
dashboards:
  watch:
    title: Watch board
    panels:
      - {panel: table, title: Asks for me, query: {model: "all | attention | as table"}, size: m, none_is_answer: true,
         draw: {group: [group], group_head: "{heading}", columns: [word, {name: link, title: what, format: link, to: path,
                text: "{what}"}, says, {name: stops at link, title: where it stops, format: link, to: path,
                text: "{stops at}"}]}}
      - {panel: diagram, title: Blocks, query: {model: "all | as control"}, draw: {legend: true}, size: m}
      - {panel: table, title: Feedback, query: {model: "all | loops | show loop, name, polarity, closes, drawn | as table"}, size: s,
         none_is_answer: true}
      - {panel: table, title: Control, query: {model: "all | where kind = goal | show name, state, keeps, r, value | as table"},
         draw: {columns: [{name: name, format: link, to: goal}, state, keeps, r, value]}, size: s}
      - {panel: document, title: Runbook, query: {model: "all | goal inbox-short | where kind = goal | show state, keeps, why, remedy | as document"}, draw: {format: fields}, size: m}
      - {panel: table, title: Parts, query: {model: "all | goal inbox-short | parts | as table"}, size: m}
      - {panel: table, title: Proposed, query: {model: "all | goal inbox-short | proposals | as table"}, draw: {answer: control, columns: [kind, title, {name: actions, format: actions}], empty: "Nothing proposed."}, size: full, fit: true,
         none_is_answer: true}
"""
KINDS = ("table", "document")


@pytest.fixture
def declared(tmp_path):
    p = project_with_items(tmp_path / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + DECLARED)
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def test_each_attention_kind_draws_on_a_declared_dashboard(browser, declared):  # noqa: F811
    _, url = declared
    pg = opened(browser, url + "/watch")
    heading(pg)
    pg.wait_for_function("() => document.querySelector('#main h1').textContent.startsWith('Watch board')", timeout=WAIT)
    for kind in KINDS:
        pg.locator(f".panel.panel-kind-{kind}").first.wait_for(timeout=WAIT)
        assert "Not a kind of panel" not in pg.locator(f".panel-kind-{kind}").first.inner_text()
    att = pg.locator(".panel-kind-table", has_text="Asks for me")
    att.locator("table.general-table, p.muted").first.wait_for(timeout=WAIT)      # the attention step's rows, or none
    legend = pg.locator(".panel-form-diagram .diagram-legend[data-legend='blocks']")    # the diagram's legend option:
    legend.locator(".legend svg").nth(1).wait_for(timeout=WAIT)                        # the block diagram's marks
    assert "How to read the block diagram" in legend.inner_text()
    control = pg.locator(".panel-kind-table", has_text="Control")                     # the control loops: the goals
    control.locator("a", has_text="inbox-short").first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-table", has_text="Feedback").locator("tbody tr, .muted").first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-document", has_text="Runbook").locator(".general-fields").first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-table", has_text="Parts").locator("tbody tr", has_text="controller").first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-table", has_text="Proposed").locator("tbody tr, p.muted").first.wait_for(timeout=WAIT)
    control.locator("a", has_text="inbox-short").first.click()                        # a goal's link: its page
    pg.wait_for_url("**/goals/inbox-short", timeout=WAIT)
    assert settled(pg, 2500) == []
    pg.close()


@pytest.mark.parametrize("view, own", [("dynamics", "Feedback loops"), ("blocks", "Control loops"),
                                       ("process", "Materializations")])
def test_the_diagram_side_list_reads_the_diagram_only(browser, site, view, own):  # noqa: F811
    pg = opened(browser, f"{site}/diagram?view={view}")
    heading(pg, "#diagram-caption")
    pg.locator(f".diagram-legend[data-legend={view}]").first.wait_for(timeout=WAIT)   # the diagram's legend
    # (its own list, a panel: named by its label, no title drawn over it since 2026-12-06)
    pg.locator(f"article.panel[aria-label='{own}'], :text('{own}')").first.wait_for(state="attached", timeout=WAIT)
    side = pg.locator(".diagram")
    for gone in ("Goals stuck", "Model housekeeping", "Suggestions", "Waiting for you", "Nothing waits for you"):
        assert side.get_by_text(gone).count() == 0, gone                    # nothing of the attention list stays here
    assert pg.locator("#may-do, #waiting, .wait-card, .goals-off, .housekeeping").count() == 0
    assert settled(pg) == []
    pg.close()


def test_goals_off_housekeeping_and_suggestions_are_on_the_goals_page(browser, site):  # noqa: F811
    pg = opened(browser, f"{site}/goals")
    att = pg.locator("[data-panel=attention].panel-kind-table")            # the attention step's rows, grouped
    att.locator("table.general-table, p.muted").first.wait_for(timeout=WAIT)
    heads = att.locator("tr.group-head").all_inner_texts()
    assert all(h.strip().startswith(("Goals stuck", "Goals correcting", "Model housekeeping", "Suggestions"))
               for h in heads), heads
    assert att.locator("#may-do, #waiting, .wait-card").count() == 0         # decisions are the Inbox's
    assert settled(pg) == []
    pg.close()


def test_a_goal_off_says_where_its_loop_stops_on_its_row_and_each_step_in_its_detail(browser, tmp_path):  # noqa: F811
    import time
    p = project_with_items(tmp_path / EXAMPLE)
    (s,) = p.model.spec.stocks["inbox"].sensors.values()
    for i in range(3):                                   # the inbox far past its setpoint: inbox-short off
        p.measurements.add(s.series, 40.0, time.time() - 20 + 5 * i)
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + "/goals")
        att = pg.locator("[data-panel=attention]")
        att.locator("tr.group-head", has_text="Goals stuck 1").wait_for(timeout=WAIT)      # (the attention step's)
        row = att.locator("tr", has_text="goal inbox-short").first
        stop = row.locator("a", has_text="the worker has never run")
        assert stop.inner_text() == "the worker has never run (it runs while inbox-short misses its setpoint)"
        assert stop.get_attribute("href").endswith("/worker")
        assert settled(pg) == []
        row.locator("a", has_text="goal inbox-short").click()      # its own page: its correction at work, each a
        pg.wait_for_url("**/goals/inbox-short", timeout=WAIT)      # panel (SPEC §8, A goal's page)
        value = pg.locator("[data-panel=off].panel-kind-time-chart")         # its value, where it should be shaded,
        value.locator("[data-band]").first.wait_for(timeout=WAIT)            # its state and trend said above it
        assert value.locator(".panel-says, .says").first.inner_text().startswith("stuck")
        steps = pg.locator("[data-panel=steps].panel-kind-table")    # its loop step by step: a table of the model
        steps.locator("tr", has_text="the worker has never run").first.wait_for(timeout=WAIT)   # query's steps
        assert "it stops here" in steps.locator("tr", has_text="the worker has never run").first.inner_text()
        assert steps.locator("a", has_text="the worker has never run").first.get_attribute("href").endswith("/worker")
        pg.locator(".dash-row-fold", has_text="More about this goal").click()    # (Story 3: the rest, folded)
        acting = pg.locator("[data-panel=acting]")                         # what acts on it: its agent, by its rung
        acting.locator("a", has_text="worker").first.wait_for(timeout=WAIT)
        assert acting.locator(".rung").count() >= 1 or "program" in acting.inner_text().lower()
        measure = pg.locator("[data-panel=measure]")                       # what measures it, and from what
        measure.locator(".general-fields").wait_for(timeout=WAIT)
        assert "measured from outside the model" in measure.inner_text()
        pg.locator("[data-panel=parts] tbody tr", has_text="sensor").first.wait_for(timeout=WAIT)   # its loop, in order
        assert settled(pg) == []
        pg.close()
        # the Dynamics view marks each stock with what it is measured from
        pg = opened(browser, url + "/diagrams?view=dynamics")
        pg.locator("svg.sd [data-measured]").first.wait_for(timeout=WAIT)
        assert settled(pg) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()


def test_the_goals_page_is_the_goals_panel_with_every_column_and_select_opens_the_goal(browser, site):  # noqa: F811
    pg = opened(browser, site + "/goals?select=inbox-short")
    assert heading(pg).startswith("Goals")
    table = pg.locator("[data-panel=goals] table.general-table")
    table.locator("tbody tr").first.wait_for(timeout=WAIT)
    heads = table.locator("thead th").all_inner_texts()
    assert {"time off", "back in", "behaviour", "acted"} <= {h.strip() for h in heads}, heads   # every column
    pg.locator(".runbook .runbook-line").first.wait_for(timeout=WAIT)          # the goal's detail, opened by ?select=
    pg.locator("table.parts tbody tr").first.wait_for(timeout=WAIT)
    pg.locator(".control-box, p.muted.small", has_text="control loop of goal").first.wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()
