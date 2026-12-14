"""A system's Overview, a summary of it (SPEC §4f, *A system's Overview*): its goals first; nothing of the attention list
(what waits is the Inbox's count, faults and housekeeping the Goals page's); the system at a glance, each tile a link;
its three diagrams small and drawn; its stocks as steps and its flows as rates, each its own chart; its runs; its
materializations, each card titled by the materialization with its graph of states inline.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_overview.py
"""

from __future__ import annotations

import time

import pytest

from ergostat import web
from ergostat.web import server as ws
from tests.test_react_pages import EXAMPLE, WAIT, browser, folded, laid, opened, project_with_items, settled, unfold_more  # noqa: F401

pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.skipif(not (ws.STATIC / "app" / "index.html").is_file(), reason="the React page is not built")


@pytest.fixture(scope="module")
def overview(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("overview") / EXAMPLE)
    (s,) = p.model.spec.stocks["inbox"].sensors.values()
    now = time.time()
    for i, v in enumerate((12.0, 18.0, 9.0)):           # three readings, sparse over the hour
        p.measurements.add(s.series, v, at=now - 3000 + 1200 * i)
    start = p.events.add("agent.started", item="worker", at=now - 900)
    p.events.add("agent.ran", item="worker", causedby=start["id"], at=now - 880, data={"seconds": 20.0})
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_the_overview_is_a_summary_goals_first_and_no_attention_list(browser, overview):  # noqa: F811
    pg = opened(browser, overview + "/overview")
    pg.locator("[data-panel='goals'] table.general-table tbody tr").first.wait_for(timeout=WAIT)
    # the example's modelling has ai: false: that said in words (C10 AI-off note); prose with no figure, so the solver
    # starts it folded, one gesture away (the owner, 2026-12-06: words alone go unread), or on the page
    unfold_more(pg)
    pg.locator("[data-panel='ai-off']", has_text="drafting is off (ai: false)").wait_for(timeout=WAIT)
    ids = pg.locator("#main .panel").evaluate_all("els => els.map(e => e.dataset.panel)")
    first = pg.evaluate("() => document.querySelector('.panel-grid > *')?.getAttribute('data-testid')")
    assert first == "page-query", first                                # the page's query first (a hard rule)
    assert "goals" in ids and "ai-off" in ids, ids
    kinds = pg.locator("#main .panel").evaluate_all("els => els.map(e => [...e.classList].find(c => c.startsWith('panel-kind-') || c === 'panel-form-diagram'))")
    for gone in ("What needs attention", "Nothing waits for you", "Model housekeeping", "Suggestions", "In materializations"):
        assert pg.get_by_text(gone).count() == 0, gone
    assert pg.locator("[data-panel='attention'], #may-do").count() == 0
    # at a glance (a stat of model queries, grouped): its work, each tile a link to its list with its states as a bar;
    # its runs under Health; and its health counted, said in words when nothing is failing
    glance = pg.locator("[data-panel='glance']")
    tile = glance.locator(".stat-group[data-group='Its work'] [data-tile='ticket']")
    tile.wait_for(timeout=WAIT)
    assert tile.locator("a").get_attribute("href").endswith("/ticket")
    assert "unfinished of" in tile.inner_text()
    assert tile.locator(".stat-segments > span").count() >= 1
    glance.locator(".stat-group[data-group='Health'] [data-tile='Runs']").wait_for(timeout=WAIT)   # its title, never its id
    assert "ergostat." not in glance.inner_text()                     # (round 3: ergostat.agent, .daemon, .finding as text)
    pg.locator("[data-panel='health']").get_by_text("No alarm, fault, failing sensor or daemon down.").wait_for(timeout=WAIT)
    # what it costs, right after the goals: a row of AI spend, CPU and memory over the window, each its own chart (the
    # model query's costs, a line its own and one each internal subsystem), and what consumed the most
    # (after Inside: a row a subsystem, modelling's here; hierarchical views phase 2)
    # (where is the solver's; one figure in parts, AI spend, CPU and memory, stays together, side by side in order)
    costs = ["costs-spend", "costs-cpu", "costs-memory"]
    assert "inside" in ids and ids[ids.index("costs-spend"):ids.index("costs-spend") + 3] == costs, ids
    for x in costs:
        # (a chart, or narrow its sparkline rows: Design Bible 5.7, at the width the solver gave it)
        pg.locator(f"[data-panel='{x}'] .time-chart, [data-panel='{x}'] .spark-rows, [data-panel='{x}'] .panel-body p").first.wait_for(timeout=WAIT)
    # what consumed the most: drawn, or left off while nothing consumed anything (an empty table: nothing to draw)
    if "costs-top" in ids:
        pg.locator("[data-panel='costs-top'] table").first.wait_for(timeout=WAIT)
    else:
        assert "costs-top" in pg.evaluate("() => window.__ergostatLayout.layout.dropped"), ids
    # the three diagrams reduced: each the real drawing, each with a way into the whole one
    # (each, or each of its parts where they are not connected: a panel a part)
    pg.locator("[data-panel^='dynamics'] .diagram-reduced svg.canvas .node[data-id='stock:inbox']").wait_for(timeout=WAIT)
    pg.locator("[data-panel^='blocks'] .diagram-reduced svg.canvas .bd-node").first.wait_for(timeout=WAIT)
    pg.locator("[data-panel^='process'] .diagram-reduced svg.canvas .pm-node").first.wait_for(timeout=WAIT)
    for v in ("dynamics", "blocks", "process"):
        assert pg.locator(f"[data-panel^='{v}'].panel-diagram-compact a.diagram-open, [data-panel^='{v}'] .panel-diagram-compact a.diagram-open").count() >= 1, v
    # the stocks as steps, held between readings; the flows a chart of their own
    # (Time charts of the model query's series: levels a pane of their own, rates another)
    pg.locator("[data-panel='stocks'] .time-chart .tc-pane[data-kind='level']").first.wait_for(timeout=WAIT)
    assert pg.locator("[data-panel='stocks'] .tc-pane[data-kind='rate']").count() == 0
    pg.locator("[data-panel='flows'] .time-chart .tc-pane[data-kind='rate'], [data-panel='flows'] p.muted").first \
        .wait_for(timeout=WAIT)
    assert pg.locator("[data-panel='flows'] .tc-pane[data-kind='level']").count() == 0
    # the runs: by outcome over time, each block's row
    pg.locator("[data-panel='runs-blocks'] a", has_text="worker").first.wait_for(timeout=WAIT)
    # the materializations: a row each (a repeated row of the model query's), its readings, its graph of states, its
    # stages over the window
    counts = pg.locator("[data-panel='counts:materialization.ticket']")
    counts.locator("a[href='/ticket']").first.wait_for(timeout=WAIT)
    assert "unfinished" in counts.inner_text() and "out, an hour" in counts.inner_text()
    graph = pg.locator("[data-panel='moves:materialization.ticket'] .state-graph")
    graph.wait_for(timeout=WAIT)
    chips = set(graph.locator("[data-state]").evaluate_all("els => els.map(e => e.dataset.state)"))
    assert {"opened", "working", "done"} <= chips, chips
    pg.locator("[data-panel='stages:materialization.ticket'] .time-chart").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_the_reduced_diagrams_are_the_real_drawings_with_less_on_them(browser, overview):  # noqa: F811
    pg = opened(browser, overview + "/overview")
    # (each drawing, or each of its parts: a drawing whose parts are not connected is drawn a panel a part)
    sd = "[data-panel^='dynamics'] .diagram-reduced"
    pg.locator(f"{sd} .node.k-stock").first.wait_for(timeout=WAIT)
    assert pg.locator(f"{sd} .edge.pipe").count() > 0                          # its flows, as pipes
    assert pg.locator(f"{sd} .node.k-auxiliary, {sd} .sd-connector").count() == 0   # no auxiliaries, no information links
    bd = "[data-panel^='blocks'] .diagram-reduced"
    pg.locator(f"{bd} .bd-node").first.wait_for(timeout=WAIT)
    assert pg.locator(f"{bd} .bd-signal").count() == 0                         # no signals' names on the wires
    pm = "[data-panel^='process'] .diagram-reduced"
    pg.locator(f"{pm} .pm-node").first.wait_for(timeout=WAIT)
    assert pg.locator(f"{pm} .elabel").count() == 0                            # no numbers on the moves
    for p in ("dynamics", "blocks", "process"):        # still figures: no zoom box; a click opens it large (2026-12-06)
        for part in pg.locator(f"[data-panel^='{p}'] .diagram-reduced").all():
            assert part.locator(".zoom button").count() == 0 and part.locator("svg.canvas[data-still]").count() == 1, p
    assert settled(pg) == []
    pg.close()


def test_every_overview_panels_editor_says_what_it_is_and_previews_the_page(browser, overview):  # noqa: F811
    pg = opened(browser, overview + "/overview")
    pg.locator("[data-panel='goals'] table.general-table tbody tr").first.wait_for(timeout=WAIT)
    pg.locator("button.dash-edit").click()
    names = pg.locator("button[aria-label^='Edit ']").evaluate_all("els => els.map(e => e.getAttribute('aria-label'))")
    assert len(names) >= 10, names
    for i, name in enumerate(names):
        pg.locator("button[aria-label^='Edit ']").nth(i).click()
        dlg = pg.locator(".pe-overlay")
        kind = dlg.locator(".pe-kind").get_attribute("data-kind")
        assert dlg.locator(".pe-kind-name").inner_text() == kind, name               # its kind's name
        assert dlg.get_by_label("Kind of panel").input_value() == kind, name         # the kinds, to change it
        dlg.locator(".pe-kind-about span").filter(has_text=".").wait_for(timeout=WAIT)   # what it shows, a sentence
        if kind not in ("query", "page-query"):                                    # (the page's query: no options, no data shape)
            assert dlg.locator(".pe-fields input, .pe-fields select").count() >= 3, name   # its options, editable
            dlg.locator(".pe-kind-preview .panel").first.wait_for(timeout=WAIT)     # drawn as the page draws it
            assert dlg.get_by_role("button", name="Save panel").is_enabled(), name   # as it stands, it can be saved
        if kind == "diagram":                                                       # reduced, as on the page
            dlg.locator(".pe-kind-preview .diagram-reduced").wait_for(timeout=WAIT)
        dlg.get_by_role("button", name="Cancel").last.click()
        dlg.wait_for(state="detached", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_the_goals_say_what_they_keep_in_words(browser, overview):  # noqa: F811
    pg = opened(browser, overview + "/overview")
    pg.locator("[data-panel='goals'] table.general-table tbody tr").first.wait_for(timeout=WAIT)
    heads = pg.locator("[data-panel='goals'] table.general-table thead th").all_inner_texts()
    assert "keeps" in heads and "holds" not in heads and "r" not in heads, heads
    text = pg.locator("[data-panel='goals'] table.general-table").inner_text()
    assert "limit" not in text and "inbox ≤ 20" in text, text                      # (what it keeps, in words)
    words = pg.locator("[data-panel='goals'] table.general-table tbody tr").evaluate_all("rows => rows.map(r => r.children[[...r.closest('table').querySelectorAll('thead th')].findIndex(h => h.textContent.trim() === 'status')].textContent.trim())")
    assert words and set(words) <= {"met", "correcting", "stuck", "unmeasured"}, words
    pg.close()


def test_a_materializations_graph_stays_within_its_panel_and_its_chart_says_what_it_plots(browser, overview):  # noqa: F811
    pg = opened(browser, overview + "/overview")
    unfold_more(pg)                                    # (on the page, or folded by the solver)
    panel = pg.locator("[data-panel='moves:materialization.ticket']")
    panel.locator(".state-graph [data-state]").first.wait_for(timeout=WAIT)
    box = panel.bounding_box()
    g = panel.locator(".sg-scroll").bounding_box()
    assert g["x"] >= box["x"] - 1 and g["x"] + g["width"] <= box["x"] + box["width"] + 1, (g, box)
    # its stages over the window, each named in the legend by its grey
    stages = pg.locator("[data-panel='stages:materialization.ticket']")
    stages.locator(".tc-legend li").first.wait_for(timeout=WAIT)
    pg.close()
