"""Pages that are dashboards (SPEC §4f): a dashboard at its name, /NAME, in the header with ``nav:``; one named as
ergostat's page drawn there instead; one named as a materialization that materialization's page; ``page: agent`` drawn on every agent's page,
bound to the address's agent; ?builtin=1 for ergostat's own page; the Goals page a list of panels. And every dashboard
edited where it is drawn (SPEC §4f, *Editing in place*): a materialization's list and show saved under the materialization, the
Goals page as the dashboard goals, a new one from the nav bar's + saved with nav: true; Reset to ergostat's takes a
saved one out again."""

from __future__ import annotations

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, WAIT, browser, heading, opened, project_with_items, settled, unfold_more  # noqa: F401

pytestmark = pytest.mark.slow

BOARD = """
dashboards:
  crew:
    title: The crew
    nav: Crew
    panels:
      - {panel: table, title: Rungs, query: {model: "all | where kind = block | show name, rung | as table"}, size: full, fit: true}
  goals:
    title: My goals
    panels:
      - {panel: table, title: Just some, query: {model: "all | where kind = goal | show name, state | as table"},
         draw: {columns: [name, state]}, size: full, fit: true}
  one-agent:
    title: One agent
    page: agent
    panels:
      - {panel: document, title: What it is, query: {model: "all | where kind = block and name = $agent | show what | as document"}, draw: {format: markdown, column: what}, size: full, fit: true}
      - {panel: log, title: Its own events, query: {events: "source == $agent or key == $item"}, size: full,
         draw: {empty: "Nothing of its own recorded."}}
      - {panel: table, title: Its block, query: {model: "all | where kind = block and name = $agent | show name | as table"},
         size: full, draw: {empty: "No block of that name."}}
  ticket:
    title: Tickets, my way
    panels:
      - {panel: document, query: {model: "all | where kind = materialization and name = $materialization | show name, objects, not finished, system | as table"}, draw: {format: fields, heading: 1, name: name, columns: [{name: name, format: link, to: materialization}, {name: objects, title: items}, {name: not finished}]}, size: full, fit: true}
"""


@pytest.fixture
def boards(tmp_path):
    p = project_with_items(tmp_path / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def test_a_nav_dashboard_is_in_the_header_at_its_own_address(browser, boards):
    _, url = boards
    pg = opened(browser, url + "/diagrams")
    pg.wait_for_function("() => ['Crew', 'ticket'].every((t) => [...document.querySelectorAll('#nav a')]"
                         ".some((a) => a.textContent === t))", timeout=WAIT)   # the owner's and the materializations' both drawn
    assert pg.locator("#nav a").all_inner_texts() == ["Overview", "Diagrams", "Query", "Inbox", "Goals", "Agents", "Crew",
                                                      "ticket"]     # ergostat's, its materializations' pages, the owner's
    pg.locator("#nav a", has_text="Crew").click()
    pg.wait_for_url("**/crew", timeout=WAIT)
    pg.wait_for_function("() => document.querySelector('#main h1')?.textContent.startsWith('The crew')", timeout=WAIT)
    pg.locator(".panel.panel-kind-table", has_text="Rungs").wait_for(timeout=WAIT)
    assert pg.locator("#nav a.on").inner_text() == "Crew"
    assert settled(pg) == []
    pg.close()


def test_a_page_declared_in_place_is_drawn_and_builtin_shows_ergostats_own(browser, boards):
    _, url = boards
    pg = opened(browser, url + "/goals")
    pg.wait_for_function("() => document.querySelector('#main h1')?.textContent.startsWith('My goals')", timeout=WAIT)
    pg.locator(".panel-kind-table table.general-table tbody tr").first.wait_for(timeout=WAIT)
    assert pg.locator(".panel-kind-table table.general-table thead th").count() == 2      # columns: [name, state]
    pg.get_by_role("link", name="ergostat's own page").click()
    pg.wait_for_url("**/goals?builtin=1", timeout=WAIT)
    pg.wait_for_function("() => document.querySelector('#main h1')?.textContent.startsWith('Goals')", timeout=WAIT)
    pg.locator("[data-panel='goals'] table.general-table tbody tr").first.wait_for(timeout=WAIT)
    # every column of ergostat's own: drawn, or (at the width the solver gave it) said as more when wider
    own = pg.locator("[data-panel='goals']")
    more = own.locator(".table-narrow")
    hidden = int(more.inner_text().split()[0]) if more.count() else 0
    assert own.locator("table.general-table thead th").count() + hidden > 2
    assert settled(pg) == []
    pg.close()


def test_an_agent_page_in_place_takes_its_agent_from_the_address(browser, boards):
    _, url = boards
    pg = opened(browser, url + "/agent/worker")                     # the old address: the agent's own
    pg.wait_for_url("**/agents/worker", timeout=WAIT)
    pg.wait_for_function("() => document.querySelector('#main h1')?.textContent.startsWith('One agent')", timeout=WAIT)
    pg.locator(".panel.panel-kind-document", has_text="What it is").wait_for(timeout=WAIT)
    pg.wait_for_function("() => [...document.querySelectorAll('.panel-kind-document')].some((x) => x.innerText.includes('Runs ls inbox'))", timeout=WAIT)
    # its words read by the event query and the model query themselves, nothing beside them: never "has no value"
    log = pg.locator(".panel.panel-kind-log")
    log.wait_for(timeout=WAIT)
    pg.wait_for_function("""() => { const t = document.querySelector('.panel-kind-log')?.innerText || '';
      return t.includes('Nothing of its own recorded.') || !!document.querySelector('.panel-kind-log table'); }""", timeout=WAIT)
    assert "has no value" not in log.inner_text() and not log.locator(".lvl-error").count()
    table = pg.locator(".panel.panel-kind-table")
    pg.wait_for_function("""() => { const p = document.querySelector('.panel-kind-table');
      return !!p && (p.querySelector('table') || p.innerText.includes('No block of that name.')); }""", timeout=WAIT)
    assert "has no value" not in table.inner_text() and not table.locator(".lvl-error").count()
    assert settled(pg) == []
    pg.close()


def test_the_goals_page_is_its_panels_and_a_click_keeps_the_goal_in_the_address(browser, boards):
    _, url = boards
    pg = opened(browser, url + "/goals?builtin=1")
    row = pg.locator("[data-panel='goals'] table.general-table tbody tr").first
    row.wait_for(timeout=WAIT)
    row.locator("td a").first.click()                                   # a goal's name: its page
    pg.wait_for_url("**/goals/*", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_a_dashboard_named_as_a_materialization_is_its_page_and_its_items_stay_under_it(browser, boards):
    _, url = boards
    pg = opened(browser, url + "/ticket")
    pg.wait_for_function("() => document.querySelector('#main h1')?.textContent.startsWith('Tickets, my way')", timeout=WAIT)
    pg.locator(".panel-kind-document .page-head h1", has_text="ticket").wait_for(timeout=WAIT)
    pg.close()
    pg = opened(browser, url + "/ticket/1")                          # its items: the item page, under the materialization's address
    assert heading(pg) == "ticket ticket/1"                           # its materialization, then its key (story 4)
    pg.close()
    pg = opened(browser, url + "/big-board")                         # nothing of the model's there
    pg.wait_for_function("() => document.querySelector('#main h1')?.textContent === 'Nothing here'", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


@pytest.fixture
def plain(tmp_path):
    p = project_with_items(tmp_path / EXAMPLE)
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def _edit(pg):
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)


def _add_note(pg, title: str, text: str):
    pg.get_by_role("button", name="Add panel").click()
    editor = pg.locator("[aria-label='Edit panel']")
    editor.wait_for(timeout=WAIT)
    editor.get_by_label("Kind of panel").select_option("document")    # (its own words: what a note was)
    editor.get_by_label("Title").fill(title)
    editor.locator("input[aria-label='text']").fill(text)
    editor.get_by_role("button", name="Save panel").click()
    pg.locator(f".panel[aria-label='{title}'], .panel:has-text('{text}')").first.wait_for(timeout=WAIT)


def _saved(pg):
    pg.locator("button[data-save=one]").click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)


def test_a_materialization_s_list_is_edited_in_place_saved_under_the_materialization_and_reset(browser, plain):
    p, url = plain
    pg = opened(browser, url + "/ticket")
    pg.locator(".panel-kind-table:has(input[type=search])").wait_for(timeout=WAIT)
    _edit(pg)
    _add_note(pg, "About tickets", "Each ticket is a request.")
    _saved(pg)
    text = p.model.path.read_text()
    block = text.split("  ticket:\n")[1]
    assert "    dashboards:\n      list:\n" in block and "\n        panels:\n" in block and "Each ticket is a request." in block
    assert "$slice |" in block and "ticket |" not in block   # its model queries, as written for any materialization (its $slice)
    pg.reload()
    pg.wait_for_function("() => !!document.querySelector('#main')?.innerText.includes('Each ticket is a request.')", timeout=WAIT)   # (none yet while it reloads)
    unfold_more(pg)                                    # (on the page, or folded by the solver)
    pg.locator(".panel-kind-table:has(input[type=search]) table tbody tr").first.wait_for(timeout=WAIT)   # bound to ticket
    _edit(pg)
    pg.get_by_role("button", name="Reset to ergostat's").click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)
    assert "dashboards:" not in p.model.path.read_text()
    pg.reload()
    pg.locator(".panel-kind-table:has(input[type=search])").wait_for(timeout=WAIT)
    assert "Each ticket is a request." not in pg.locator("#main").inner_text()
    assert settled(pg) == []
    pg.close()


def test_an_item_s_page_is_saved_as_its_materialization_s_show_dashboard(browser, plain):
    p, url = plain
    pg = opened(browser, url + "/ticket/1")
    assert heading(pg) == "ticket ticket/1"                           # its materialization, then its key (story 4)
    pg.locator(".panel.panel-kind-log").first.wait_for(timeout=WAIT)   # its work log (story 4), leading the page
    _edit(pg)
    n = pg.locator(".panel.panel-kind-log").count()
    pg.locator(".panel.panel-kind-log button[aria-label^='Remove']").first.click()
    pg.wait_for_function(f"() => document.querySelectorAll('.panel.panel-kind-log').length < {n}", timeout=WAIT)
    _saved(pg)
    show = p.model.path.read_text().split("  ticket:\n")[1]
    assert "      show:\n" in show and "item $item" in show and '"panel": "log"' not in show
    pg.close()
    pg = opened(browser, url + "/ticket/2")                              # every ticket's page: drawn so
    assert "ticket/2" in heading(pg)                                   # (then its buttons)
    pg.locator(".panel").first.wait_for(timeout=WAIT)
    assert pg.locator(".panel.panel-kind-log").count() == 0
    assert settled(pg) == []
    pg.close()


def test_the_goals_page_is_saved_as_the_dashboard_goals_and_reset(browser, plain):
    p, url = plain
    pg = opened(browser, url + "/goals")
    pg.locator("[data-panel='goals'] table.general-table tbody tr").first.wait_for(timeout=WAIT)
    _edit(pg)
    pg.locator("[data-panel='goals'] button[aria-label^='Edit']").first.click()
    editor = pg.locator("[aria-label='Edit panel']")
    editor.get_by_label("Title").fill("My goals")
    editor.get_by_role("button", name="Save panel").click()
    _saved(pg)
    text = p.model.path.read_text()
    assert "  goals:\n" in text.split("dashboards:")[1] and '"title": "My goals"' in text
    pg.wait_for_function("() => [...document.querySelectorAll('#main .panel-title')].some(h => h.textContent === 'My goals')", timeout=WAIT)
    assert pg.get_by_role("link", name="ergostat's own page").count() == 1       # drawn in the Goals page's place
    _edit(pg)
    pg.get_by_role("button", name="Reset to ergostat's").click()
    pg.wait_for_function("() => ![...document.querySelectorAll('#main .panel-title')].some(h => h.textContent === 'My goals')", timeout=WAIT)
    assert "dashboards:" not in p.model.path.read_text()
    assert settled(pg) == []
    pg.close()


def test_the_nav_bar_s_plus_makes_a_new_dashboard_in_the_nav(browser, plain):
    p, url = plain
    pg = opened(browser, url + "/diagrams")
    pg.wait_for_selector("#nav a", timeout=WAIT)
    plus = pg.get_by_role("button", name="New dashboard")
    pg.locator("#nav").hover()
    plus.click()
    pg.wait_for_function("() => document.querySelector('#main h1')?.textContent.startsWith('New dashboard')", timeout=WAIT)
    _add_note(pg, "Hello", "A board of my own.")
    save = pg.locator("button[data-save=one]")
    assert save.is_disabled()                                           # it needs its name first
    pg.locator("input[aria-label='Its name']").fill("my-board")
    save.click()
    pg.wait_for_url("**/my-board", timeout=WAIT)
    pg.wait_for_function("() => [...document.querySelectorAll('#nav a')].some((a) => a.textContent === 'my-board')", timeout=WAIT)   # (its name as written: usersim3)
    pg.wait_for_function("() => document.querySelector('#main').innerText.includes('A board of my own.')", timeout=WAIT)
    text = p.model.path.read_text()
    assert "  my-board:\n" in text and "    nav: true\n" in text
    assert settled(pg) == []
    pg.close()
