"""The items group's panels in the page (SPEC §4f): each draws on a declared dashboard with no page error, and the
Items, Materialization and Item pages, now drawn from them, still draw what they did, their filters in the address still work,
and their links lead where the page reads them.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_panels_items.py
"""

from __future__ import annotations

import re

from urllib.parse import quote

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.spec import read
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, ITEM, WAIT, browser, heading, opened, project_with_items, settled, site  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

KINDS = ("document", "graph", "time-chart", "table", "log", "bars")
BOARD = """
dashboards:
  tickets:
    title: Tickets board
    panels:
      - {panel: table, query: {model: "all | materialization $row | items | show id, name, state, its fields, last | as table"}, repeat: {by: {sql: "select distinct materialization from item_list order by materialization"}}, draw: {columns: [{name: id, title: item, format: link, to: item, text: ["{name}", "{id}"]}, state, ..., {name: last, format: ago}], page: 25, search: true, finished: hide}, title: Every materialization's items, size: full}
      - {panel: document, query: {model: "all | where kind = materialization and name = ticket | show name, objects, not finished, system | as table"}, draw: {format: fields, heading: 2, name: name, columns: [{name: name, format: link, to: materialization}, {name: objects, title: items}, {name: not finished}]}}
      - {panel: graph, query: {model: "all | materialization ticket | moves | as graph"}}
      - {panel: time-chart, query: {model: "all | materialization ticket | states | show items | as series"}, draw: {style: stacked}}
      - {panel: table, title: In the model, query: {model: "all | materialization ticket | counted | as table"}}
      - {panel: table, title: Tickets listed, query: {model: "all | materialization ticket | items | show id, state, its fields | as table"}, draw: {page: 25}, size: full}
      - {panel: document, title: Summary, query: {model: "all | item ticket/1 | items | show notes, materialization, state, entered, events, first, latest, last, on the diagrams | as document"}, draw: {format: fields, layout: row, columns: [{name: notes, title: ""}, {name: materialization, format: link, to: materialization}, {name: state, text: "{state}, entered {entered|ago}"}, {name: events, format: number}, {name: latest, text: "{latest}, {last|ago}"}, on the diagrams]}}
      - {panel: document, title: "Why isn't this done?", query: {model: "all | item ticket/1 | items | show waiting, next, why, evidence | as document"}, draw: {format: fields}}
      - {panel: table, title: Its relations, query: {preset: item-relations, item: ticket/1}, quiet: true}
      - {panel: document, title: Fields, query: {model: "all | item ticket/1 | items | fields | as document"}, draw: {format: fields}}
      - {panel: log, query: {model: "all | item ticket/1 | items | events | where not type ~ claude.* | as log"}, draw: {changes: true, page: 25}}
      - {panel: table, title: Its fields, query: {model: "all | materialization ticket | as schema"}, draw: {columns: [{name: field, format: code}, type, fold, filled, {name: spread, format: histogram}, holds, description], emphasis: key}}
      - {panel: bars, title: How it compares, query: {model: "all | item ticket/1 | items | compare | as table"}, draw: {category: state, range: [p50, p90], mark: took, format: duration, columns: [{name: took, title: it}, p50, p90, {name: now, title: ""}]}}
      - {panel: time-chart, title: "Its events over time, by kind", query: {model: "all | item ticket/1 | items | buckets | as series"}, draw: {stack: stacked, range: series}}
"""
COUNTED = {"stocks:\n": "stocks:\n  open-tickets:\n    sensor: {materialization: ticket, state: [opened, working]}\n",
           "goals:\n": "goals:\n  few-tickets: {stock: open-tickets, hold: \"< 10\"}\n",   # a stock that counts tickets
           "        values: [opened, working, done]\n": "        values: [opened, working, done]\n    show: [title]\n"}


def counted(text: str) -> str:
    for old, new in COUNTED.items():
        assert old in text, old                      # (the materialization's text changed: say so, not a missing column)
        text = text.replace(old, new, 1)
    return text


@pytest.fixture(scope="module")
def board(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("panels-items") / EXAMPLE)
    p.model.path.write_text(counted(p.model.path.read_text()) + BOARD)
    assert [x for x in read(p.model.path)[1] if x.level == "error"] == []
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_every_items_kind_draws_on_a_declared_dashboard(browser, board):
    pg = opened(browser, board + "/tickets")
    pg.wait_for_function("() => document.querySelector('#main h1')?.textContent.startsWith('Tickets board')", timeout=WAIT)
    for kind in KINDS:
        pg.locator(f".panel.panel-kind-{kind}").first.wait_for(timeout=WAIT)
    pg.locator(".panel[aria-label='Tickets listed'] table tbody tr").first.wait_for(timeout=WAIT)
    # every materialization's items: a table repeated by materialization, each with its own columns (its fields)
    each = pg.locator(".panel-kind-table[aria-label^=\"Every materialization's items\"]", has_text="ticket/1")
    each.locator("table tbody tr").first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-log .history-entry").first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-log .history-move").first.wait_for(timeout=WAIT)
    fields = pg.locator(".panel[aria-label='Its fields'] tbody tr", has_text="title")   # (materialization-fields, deleted)
    fields.first.wait_for(timeout=WAIT)
    assert "3" in fields.first.inner_text().split("\t")                           # filled in its 3 objects
    pg.locator(".panel[aria-label='Its events over time, by kind'] rect.tc-bar").first.wait_for(timeout=WAIT)      # its events over its life
    pg.locator(".panel[aria-label='How it compares'] tr[data-state=working] [data-mark]").wait_for(timeout=WAIT)
    why = pg.locator(".panel[aria-label=\"Why isn't this done?\"]")                # ticket/1 is working: waiting, why
    why.locator("[data-field=waiting] dd").wait_for(timeout=WAIT)
    assert why.locator("[data-field=why] dd").inner_text()
    pg.locator(".panel[aria-label='Summary'] [data-field=materialization] a[href='/ticket']").wait_for(timeout=WAIT)
    pg.locator(".panel[aria-label='Fields'] [data-field=title]").wait_for(timeout=WAIT)
    assert "Nothing is recorded" not in pg.locator("#main").inner_text()
    assert settled(pg, 2500) == []
    pg.close()


def test_the_old_items_addresses_lead_to_each_materializations_own(browser, board):
    for old, new in (("/items/ticket?state=opened", "**/ticket?var-state=opened"), ("/items?materialization=ticket", "**/ticket"),
                     ("/items", "**/overview")):
        pg = opened(browser, board + old)
        pg.wait_for_url(new, timeout=WAIT)
        assert settled(pg, 500) == []
        pg.close()
    pg = opened(browser, board + "/tickets")                         # its states, on another dashboard: drawn, and a state leads to its list
    g = pg.locator(".panel-kind-graph .state-graph")               # (the graph of materialization P | moves | as graph)
    more = pg.locator("section.dash-row[data-row=solver-more].is-folded .dash-row-fold")   # (the page seen before: its
    pg.locator(".panel-kind-graph .state-graph .sg-edge, section.dash-row[data-row=solver-more].is-folded").first.wait_for(
        timeout=WAIT)                                               #  solved layout, remembered, may fold the graph)
    if g.count() == 0 and more.count():
        more.click()
    g.locator(".sg-edge").first.wait_for(timeout=WAIT)
    assert {(e.get_attribute("data-from"), e.get_attribute("data-to")) for e in g.locator(".sg-edge").all()} == {
        ("opened", "working"), ("working", "done")}
    assert g.locator(".stbox[data-state=working]").get_attribute("href") == "/ticket?state=working"
    assert pg.locator(".panel-kind-document .page-head h2 a[href='/ticket']").count() == 1   # its head, a link
    g.locator(".stbox[data-state=working]").click()
    pg.wait_for_url("**/ticket?var-state=working", timeout=WAIT)   # read as its page's variable, chosen
    pg.locator(".panel[data-panel=items] table tbody tr").first.wait_for(timeout=WAIT)
    about = pg.locator("section.dash-row[aria-label='About this kind of item']")   # (a state chosen: the rest folded,
    about.locator(".dash-row-fold").click()                                          #  story 6; opened to see it)
    pg.locator(".panel-kind-graph .stbox.on[data-state=working]").wait_for(timeout=WAIT)   # chosen on its own page
    assert pg.locator(".panel[data-panel=items] tbody tr").count() == pg.locator(
        ".panel[data-panel=items] tbody tr", has_text="working").count()                  # and its list filtered
    assert "state working" in pg.locator(".panel[data-panel=items] .panel-chosen").text_content()   # said beside it
    assert settled(pg) == []
    pg.close()


def test_the_materialization_page_draws_its_panels_and_keeps_its_filters_in_the_address(browser, board):
    pg = opened(browser, board + "/ticket")
    pg.locator("[data-panel=summary] .page-head h1").wait_for(timeout=WAIT)   # the page is all panels
    for kind in ("document", "graph", "table"):
        pg.locator(f".panel-kind-{kind}").first.wait_for(timeout=WAIT)
    # Now: its states by stage over the window, stacked from zero (a band a stage: waiting, working, done), its
    # finished said with the median they took, and its process map a link
    now = pg.locator(".panel-kind-time-chart[data-panel=now]")
    now.locator("path[data-stacked]").first.wait_for(timeout=WAIT)
    assert sorted(now.locator("path[data-stacked]").evaluate_all("ps => [...new Set(ps.map((p) => p.dataset.stacked))]")) \
        == ["done", "waiting", "working"]
    assert now.locator("[data-key-tone]").count() == 3                             # the legend's keys: each band's grey
    said = now.locator("[data-says]")
    said.wait_for(timeout=WAIT)
    assert re.fullmatch(r"1 reached done, median \S+ · process map", said.inner_text()), said.inner_text()
    assert said.locator("a").get_attribute("href") == "/diagrams?view=process&materializations=ticket"
    items = pg.locator(".panel-kind-table[data-panel=items]")                     # its items: a table of them
    over = pg.locator(".panel-kind-time-chart[data-panel=states-over-time]")     # its states over time: a model query
    over.locator("svg path, p").first.wait_for(timeout=WAIT)
    assert over.locator(".panel-title").inner_text() == "Its items in each state over time"
    schema = pg.locator(".panel-kind-table[data-panel=schema]")                   # its schema: a table, first
    schema.locator("tr[data-row=state] .mini-hist").wait_for(timeout=WAIT)        # each field's spread, small
    assert "KEY" in schema.locator("[data-key]").inner_text().upper()
    for panel in ("events", "arrivals"):                                          # charts of the presets' SQL
        pg.locator(f".panel[data-panel={panel}] .panel-body canvas, .panel[data-panel={panel}] .panel-body svg").first.wait_for(timeout=WAIT)
    assert pg.locator(".panel[data-panel=events] .panel-title").inner_text() == "Events per minute, by type of event"
    pg.locator(".panel-kind-bars[data-panel=stays] tr[data-state]").first.wait_for(timeout=WAIT)
    assert pg.locator(".panel-kind-materialization-definition").count() == 0           # the YAML shows it: not drawn by default
    items.locator("table tbody tr").first.wait_for(timeout=WAIT)
    assert items.locator("table tbody tr").count() == 2                            # ticket/3 is done: hidden
    assert items.locator("th").all_inner_texts()[:3] == ["item", "state", "title"]  # its fields, as it shows them
    assert items.locator("tbody tr a[href='/ticket/1']").count() == 1             # each item a link to its page
    # in the model (the model query's counted): the goal its page, the part the Diagram page around it, each with why
    model = pg.locator(".panel-kind-table[data-panel=model]")
    goal = model.locator("a[href='/goals/few-tickets']")
    goal.wait_for(timeout=WAIT)
    assert "keeps open-tickets < 10" in model.locator("tr", has=pg.locator("a[href='/goals/few-tickets']")).inner_text()
    part = model.locator("a[href='/diagrams?around=stock/open-tickets']")
    assert part.inner_text() == "open-tickets" and "counts its items in opened, working" in \
        model.locator("tr", has=pg.locator("a[href='/diagrams?around=stock/open-tickets']")).inner_text()
    # the finished shown, from the panel's own note: into the address
    pg.locator(".finished-flip").click()
    pg.wait_for_url("**finished=show**", timeout=WAIT)
    pg.wait_for_function("() => document.querySelectorAll('[data-panel=items] table tbody tr').length === 3", timeout=WAIT)
    # a sort, by the header: into the address
    items.locator("button[title='Sort by title']").click()
    pg.wait_for_url("**sort=title**", timeout=WAIT)
    assert settled(pg) == []
    pg.close()
    # from the address: a state, a search, a page size, each state
    pg = opened(browser, board + "/ticket?state=opened")
    pg.locator("[data-panel=items] table tbody tr").first.wait_for(timeout=WAIT)
    pg.wait_for_function("() => [...document.querySelectorAll('[data-panel=items] tbody tr')].map((r) => r.innerText)"
                         ".join('|').includes('ticket/2')", timeout=WAIT)
    assert pg.locator("[data-panel=items] tbody tr").count() == 1
    assert "state opened" in pg.locator("[data-panel=items] .panel-chosen").text_content()
    pg.locator("[data-panel=items] .panel-chosen button").click()                   # let go: every state again
    pg.wait_for_function("() => !location.search.includes('var-state')", timeout=WAIT)
    pg.close()
    pg = opened(browser, board + "/ticket?q=ticket%201&size=100")
    pg.wait_for_function("() => document.querySelectorAll('[data-panel=items] tbody tr').length === 1", timeout=WAIT)
    assert pg.locator("[data-panel=items] input[type=search]").input_value() == "ticket 1"
    assert pg.locator("select[aria-label='Rows a page']").first.input_value() == "100"
    assert settled(pg) == []
    pg.close()


def test_the_item_page_draws_its_parts_and_its_one_history(browser, board):
    pg = opened(browser, f"{board}/ticket/1")
    assert heading(pg).split()[-1] == ITEM              # (its kind word, then its id: the head of its page)
    pg.locator("[data-panel=work-log]").first.wait_for(timeout=WAIT)  # (its work log leads: Story 4)
    pg.locator("section.dash-row[aria-label='More about it'] .dash-row-fold").click()   # (the rest, folded under it)
    for panel in ("summary", "lineage"):                                # (a document and a table of the model query)
        pg.locator(f"[data-panel={panel}]").first.wait_for(timeout=WAIT)
    pg.wait_for_function("() => document.querySelector('#main')?.innerText.includes('working')", timeout=WAIT)
    pg.locator("[data-panel=compare] tr[data-state=working] [data-mark]").wait_for(timeout=WAIT)   # how it compares: so far
    # its whole life, a span a change (story 20's Explore it row, in place of its events over time), and what changed,
    # a lane a field: its state's lane a span a move, to working last
    life = pg.locator("[data-panel=life-strip] .item-timeline-span")
    life.first.wait_for(timeout=WAIT)
    lanes = pg.locator("[data-panel=changed] .item-timeline-band")
    assert life.count() == lanes.locator(".item-timeline-span").count()
    states = pg.locator("[data-panel=changed] .item-timeline-band[aria-label^='state:'] .item-timeline-span")
    assert "→ working, by" in (states.last.get_attribute("title") or ""), states.last.get_attribute("title")
    pg.locator(".panel[data-panel=relations]").wait_for(state="detached", timeout=WAIT)   # no relations: not drawn (quiet)
    went = pg.locator("[data-panel=summary] [data-field='on the diagrams'] a")    # its path on the two diagrams, no more
    went.first.wait_for(timeout=WAIT)
    assert went.count() == 2 and "item=ticket" in (went.first.get_attribute("href") or "")
    # one history: no separate moves, events or changes; each entry its event, with the move and the fields it changed
    for gone in ("item-path", "item-moves", "item-events", "item-changes"):
        assert pg.locator(f".panel-kind-{gone}").count() == 0, gone
    entries = pg.locator(".panel-kind-log .history-entry")
    entries.first.wait_for(timeout=WAIT)
    pg.locator(".panel-kind-log .history-move[data-to=working]").wait_for(timeout=WAIT)
    pg.locator(".panel-kind-log .history-change[data-field=title]").first.wait_for(timeout=WAIT)
    first = entries.last                                            # the oldest: it arrived, and its title was set
    assert first.locator(".history-move").get_attribute("data-from") == ""
    first.locator(".history-raw > summary").click()
    assert '"id"' in first.locator(".history-raw pre").first.inner_text()
    assert settled(pg) == []
    pg.close()
    pg = opened(browser, f"{board}/ticket/nope")
    pg.wait_for_function("() => document.querySelector('#main')?.innerText.includes('Nothing is recorded about this id')",
                         timeout=WAIT)
    pg.close()
