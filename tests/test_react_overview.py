"""A system's Overview, a summary of it (SPEC §4f, *A system's Overview*): its goals first; nothing of the attention list
(what waits is the Inbox's count, faults and housekeeping the Goals page's); the system at a glance, each tile a link;
its three diagrams small and drawn; its stocks as steps and its flows as rates, each its own chart; its runs; its
projections, each card titled by the projection with its graph of states inline.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_overview.py
"""

from __future__ import annotations

import time

import pytest

from ergostat import web
from ergostat.web import server as ws
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled  # noqa: F401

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
    pg.locator(".panel-kind-goals table.loops tbody tr").first.wait_for(timeout=WAIT)
    kinds = pg.locator("#main .panel").evaluate_all("els => els.map(e => [...e.classList].find(c => c.startsWith('panel-kind-') || c === 'panel-form-diagram'))")
    assert kinds[0] == "panel-kind-goals", kinds                                # the goals first
    for gone in ("What needs attention", "Nothing waits for you", "Model housekeeping", "Suggestions", "In projections"):
        assert pg.get_by_text(gone).count() == 0, gone
    assert pg.locator(".panel-kind-attention, #may-do").count() == 0
    # at a glance: its work, each tile a link to its list
    tile = pg.locator(".panel-kind-glance [data-tile='ticket']")
    tile.wait_for(timeout=WAIT)
    assert tile.get_attribute("href").endswith("/ticket")
    pg.locator(".panel-kind-glance [data-tile='runs']").wait_for(timeout=WAIT)
    # the three diagrams small: each a summary drawn, each with a way into the full one
    pg.locator(".diagram-compact[data-view='dynamics'] .cs-box[data-part='stock:inbox']").wait_for(timeout=WAIT)
    pg.locator(".diagram-compact[data-view='blocks'] .cl-rows li[data-goal]").first.wait_for(timeout=WAIT)
    pg.locator(".diagram-compact[data-view='process'] .state-graph [data-state]").first.wait_for(timeout=WAIT)
    assert pg.locator(".panel-diagram-compact a.diagram-open").count() == 3
    assert pg.locator(".diagram-compact[data-view='dynamics'] .sd-aux").count() == 0      # no auxiliaries drawn small
    # the stocks as steps, held between readings; the flows a chart of their own
    pg.locator("[data-panel='stocks'] .chart-group[data-plots='levels'][data-step='1'] canvas").first.wait_for(timeout=WAIT)
    assert pg.locator("[data-panel='stocks'] .chart-group[data-plots='rates']").count() == 0
    assert pg.locator("[data-panel='flows'] .chart-group[data-plots='levels']").count() == 0
    # the runs: by outcome over time, each block's row
    pg.locator(".panel-kind-runs tr[data-block='worker']").wait_for(timeout=WAIT)
    # the projections: a card titled by the projection, its graph of states inline, no system heading
    card = pg.locator(".panel-kind-projections .projection-card[data-projection='ticket']")
    card.locator(".state-graph").wait_for(timeout=WAIT)
    assert card.locator(".kname").inner_text().startswith("ticket")
    assert card.locator("a.pm-link").count() == 0                                # drawn, not linked
    assert pg.locator(".panel-kind-projections .sys-head").count() == 0
    chips = set(card.locator(".state-graph [data-state]").evaluate_all("els => els.map(e => e.dataset.state)"))
    assert chips == {"opened", "working", "done"}, chips                         # the chart's states, the map's alike
    assert settled(pg) == []
    pg.close()


def readable(pg, sel):
    """Each text-bearing element under SEL: its rendered font size in px (getComputedStyle times any scale it is drawn
    at), the smallest first."""
    return pg.locator(sel).evaluate_all("""els => els.flatMap(el => [el, ...el.querySelectorAll('*')])
      .filter(e => [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()))
      .map(e => { const r = e.getBoundingClientRect(), w = e.offsetWidth || r.width;
                  const scale = w && r.width ? r.width / w : 1;
                  return parseFloat(getComputedStyle(e).fontSize) * scale; })
      .sort((a, b) => a - b)""")


def test_the_compact_diagrams_read_at_panel_size(browser, overview):  # noqa: F811
    pg = opened(browser, overview + "/overview")
    for view, part in (("dynamics", ".cs-box"), ("blocks", ".cl-row"), ("process", ".stbox")):
        d = f".diagram-compact[data-view='{view}']"
        pg.locator(f"{d} {part}").first.wait_for(timeout=WAIT)
        sizes = readable(pg, d)
        assert sizes and sizes[0] >= 11, (view, sizes[:5])                     # text a person can read, 11 px or more
    # the stocks' flows between them drawn as arrows, a flow from outside a stub
    assert pg.locator(".diagram-compact[data-view='dynamics'] .cs-lines path").count() > 0
    assert settled(pg) == []
    pg.close()


def test_the_goals_say_what_they_keep_in_words(browser, overview):  # noqa: F811
    pg = opened(browser, overview + "/overview")
    pg.locator(".panel-kind-goals table.loops tbody tr").first.wait_for(timeout=WAIT)
    heads = pg.locator(".panel-kind-goals table.loops thead th").all_inner_texts()
    assert "keeps" in heads and "holds" not in heads and "r" not in heads, heads
    text = pg.locator(".panel-kind-goals table.loops").inner_text()
    assert "limit" not in text and "keeps " in text, text
    words = pg.locator(".panel-kind-goals td.goal-status").evaluate_all("els => els.map(e => e.dataset.word)")
    assert words and set(words) <= {"met", "correcting", "stuck", "unmeasured"}, words
    pg.close()


def test_a_cards_state_graph_stays_within_it_and_its_chart_says_what_it_plots(browser, overview):  # noqa: F811
    pg = opened(browser, overview + "/overview")
    card = pg.locator(".panel-kind-projections .projection-card[data-projection='ticket']")
    card.locator(".state-graph [data-state]").first.wait_for(timeout=WAIT)
    box = card.bounding_box()
    g = card.locator(".sg-scroll").bounding_box()
    assert g["x"] >= box["x"] - 1 and g["x"] + g["width"] <= box["x"] + box["width"] + 1, (g, box)
    # its little chart says what it plots, its states named in their colours
    card.locator(".flow-legend .flow-key").first.wait_for(timeout=WAIT)
    # the narrowest card: a graph wider than it scrolls and says so
    pg.set_viewport_size({"width": 420, "height": 900})
    pg.wait_for_timeout(300)
    over = card.locator(".sg-scroll").get_attribute("data-overflows")
    sg = card.locator(".state-graph")
    if sg.evaluate("e => e.scrollWidth > e.clientWidth + 1"):
        assert over == "1" and card.locator(".sg-more").count() == 1
    pg.close()
