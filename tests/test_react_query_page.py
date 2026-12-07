"""The Query page (docs/stories/02-query-page.md, the owner's 2026-11-30): one panel without its dashboard, in each of
the four sources; changing the kind keeps the query; the address reproduces what is asked; Add to a dashboard writes
the panel into the model as the dashboard's own Save does.

It needs Playwright and a Chromium, as the smoke suite (tests/test_react_pages.py) does."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, quote, urlparse

import pytest

from ergostat import web
from tests.test_react_pages import EXAMPLE, WAIT, browser, open_slice_more, opened, project_with_items, settled  # noqa: F401

pytestmark = pytest.mark.slow

SQL = "select source, sum(n) as n from events group by source order by n desc"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("query") / EXAMPLE
    p = project_with_items(d)
    server, url = web.serve(p, 0)
    try:
        yield url, d
    finally:
        server.shutdown()
        server.server_close()


def asked(pg) -> dict:
    return {k: v[0] for k, v in parse_qs(urlparse(pg.url).query).items()}


def box(pg) -> str:
    return pg.locator(".query-box .cm-content").inner_text().strip()


def test_each_source_runs_and_the_nav_names_query(browser, site):
    url, _ = site
    pg = opened(browser, url + "/query?q=")   # (an empty box: else it opens on $system)
    pg.wait_for_selector("#nav a:has-text('Query')", timeout=WAIT)
    assert "Events" not in pg.locator("#nav a").all_inner_texts()
    # the model query, the default source: run with ⌘↵ (Ctrl on others), a step Back returns to
    pg.locator(".query-box .cm-content").click()
    pg.keyboard.type("all | where kind = goal | as table")
    pg.keyboard.press("Escape")
    pg.keyboard.press("Control+Enter")
    pg.wait_for_url(re.compile(r".*/query\?q="), timeout=WAIT)
    pg.locator(".query-drawn .panel-kind-table tbody tr", has_text="inbox-short").wait_for(timeout=WAIT)
    # SQL, by the address
    pg.get_by_label("SQL").check()
    pg.wait_for_function("() => new URLSearchParams(location.search).get('source') === 'sql'", timeout=WAIT)
    pg.locator(".query-box .cm-content").click()
    pg.keyboard.type(SQL)
    pg.get_by_role("button", name=re.compile("^Run")).click()
    pg.wait_for_function("() => document.querySelector(\"[data-testid='query-answer']\")?.innerText.includes('rows')",
                         timeout=WAIT)
    pg.locator(".query-drawn .panel-kind-table tbody tr").first.wait_for(timeout=WAIT)
    # PromQL: its answer said (series, or why not), never nothing
    pg.get_by_label("PromQL").check()
    pg.locator(".query-box .cm-content").click()
    pg.keyboard.type("up")
    pg.get_by_role("button", name=re.compile("^Run")).click()
    pg.wait_for_function("() => (document.querySelector(\"[data-testid='query-answer']\")?.innerText || '').trim().length > 0",
                         timeout=WAIT)
    # the events, as a log: what the Events page was (the latest first, rows linking to their items)
    pg.get_by_label("events").check()
    pg.wait_for_function("() => new URLSearchParams(location.search).get('source') === 'events'", timeout=WAIT)
    log = pg.locator(".query-drawn .panel-kind-log")
    log.locator("tbody tr").first.wait_for(timeout=WAIT)
    assert log.locator("a", has_text="ticket/3").count() >= 1
    pg.locator(".query-box .cm-content").click()
    pg.keyboard.type("working")
    pg.keyboard.press("Escape")
    pg.keyboard.press("Enter")                                           # one line: Enter runs it
    pg.wait_for_function("() => document.querySelector(\"[data-testid='events-query-count']\")?.textContent"
                         ".startsWith('2 events match')", timeout=WAIT)
    assert asked(pg)["q"] == "working"
    pg.go_back()                                                         # Back: the run before, every event
    pg.wait_for_function("() => !new URLSearchParams(location.search).has('q')", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_changing_the_kind_keeps_the_query_and_the_address_reproduces_it(browser, site):
    url, _ = site
    pg = opened(browser, url + "/query?source=sql&q=" + quote(SQL))
    pg.locator(".query-drawn .panel-kind-table tbody tr").first.wait_for(timeout=WAIT)
    pg.get_by_label("Kind of panel").select_option("bars")
    pg.wait_for_function("() => new URLSearchParams(location.search).get('kind') === 'bars'", timeout=WAIT)
    pg.locator(".query-drawn .panel-kind-bars").wait_for(timeout=WAIT)
    assert asked(pg)["q"] == SQL and box(pg) == SQL                      # the query kept
    pg.locator(".query-folds summary", has_text="YAML of this panel").click()
    yaml = pg.locator(".query-yaml").inner_text()
    assert "panel: bars" in yaml and "sql: select source" in yaml
    link = pg.url
    pg.close()
    pg = opened(browser, link)                                           # the same view, from its link alone
    pg.locator(".query-drawn .panel-kind-bars").wait_for(timeout=WAIT)
    assert box(pg) == SQL
    assert pg.get_by_label("SQL").is_checked()
    assert pg.get_by_label("Kind of panel").input_value() == "bars"
    assert settled(pg) == []
    pg.close()


def test_add_to_a_dashboard_saves_the_panel_into_the_model(browser, site):
    url, d = site
    pg = opened(browser, url + "/query?source=sql&kind=bars&q=" + quote(SQL))
    pg.locator(".query-drawn .panel-kind-bars").wait_for(timeout=WAIT)
    pg.get_by_role("button", name="Add to a dashboard…").click()
    dialog = pg.locator("[role=dialog]")
    dialog.get_by_label("Dashboard").select_option("")                   # a new one
    dialog.get_by_label("Its name").fill("found")
    dialog.get_by_label("The panel's title").fill("Events by source")
    dialog.get_by_role("button", name="Add", exact=True).click()
    dialog.get_by_role("status").wait_for(timeout=WAIT)
    assert "Added to found" in dialog.get_by_role("status").inner_text()
    text = (d / "ergostat.yaml").read_text()
    assert re.search(r"^  found:", text, re.M), text
    assert "Events by source" in text and "select source, sum(n)" in text
    dialog.get_by_role("button", name="Close").click()
    # a second panel appended to the one just made, its first kept
    pg.get_by_label("Kind of panel").select_option("table")
    pg.get_by_role("button", name="Add to a dashboard…").click()
    dialog.get_by_label("Dashboard").select_option("found")
    dialog.get_by_label("The panel's title").fill("As a table")
    dialog.get_by_role("button", name="Add", exact=True).click()
    dialog.get_by_role("status").wait_for(timeout=WAIT)
    text = (d / "ergostat.yaml").read_text()
    assert "Events by source" in text and "As a table" in text, text
    assert settled(pg) == []
    pg.close()


def test_the_model_query_offers_only_what_takes_its_rows(browser, site):
    """The owner's 2026-11-30: `$system | as document` said it could not run (139 rows). After `as` the editor offers
    only the shapes that draw what the text gives (a document needs one row: not offered for the whole system; a log
    needs events); after `|` the step that narrows to one row, then the document; the fix said when it is run anyway."""
    url, _ = site
    pg = opened(browser, url + "/query?q=")   # (an empty box: else it opens on $system)
    pg.locator(".query-box .cm-content").click()
    pg.keyboard.type("$system | as ")
    popup = pg.locator(".cm-tooltip-autocomplete")
    popup.wait_for(timeout=WAIT)
    pg.wait_for_function("() => document.querySelector('.cm-tooltip-autocomplete')?.textContent.includes('dynamics')",
                         timeout=WAIT)
    shown = popup.locator("li").all_inner_texts()
    assert any(t.startswith("table") for t in shown), shown
    assert not any(t.startswith("document") or t.startswith("log") for t in shown), shown
    pg.keyboard.press("Escape")
    pg.keyboard.press("ControlOrMeta+a")
    pg.keyboard.type("$system | ")
    pg.wait_for_function("() => document.querySelector('.cm-tooltip-autocomplete')?.textContent.includes('as document')",
                         timeout=WAIT)
    narrowed = popup.locator("li", has_text="as document").first
    assert "where name =" in narrowed.inner_text() and "narrow them first" in narrowed.inner_text()
    assert popup.locator("li", has_text="refused").count() == 0                # (an item's: not of parts)
    pg.keyboard.press("Escape")
    pg.keyboard.type("as document")
    pg.keyboard.press("Escape")
    pg.keyboard.press("Control+Enter")
    problem = pg.locator("[data-testid='qe-problem']")
    problem.wait_for(timeout=WAIT)
    assert "narrow them first (| where name = '…')" in problem.inner_text()
    assert settled(pg) == []
    pg.close()


def test_sql_offers_the_columns_of_the_view_it_reads(browser, site):
    """SQL completes a column without its view's name: those of the views the text reads (`from item_list`)."""
    url, _ = site
    pg = opened(browser, url + "/query?source=sql")
    pg.locator(".query-box .cm-content").click()
    pg.keyboard.type("select id from item_list where stat")
    pg.wait_for_function("() => document.querySelector('.cm-tooltip-autocomplete')?.textContent.includes('a column of item_list')",
                         timeout=WAIT)
    assert pg.locator(".cm-tooltip-autocomplete li", has_text="state").count() >= 1
    assert settled(pg) == []
    pg.close()


def test_an_answer_the_kind_cannot_draw_moves_to_the_next_kind_that_can(browser, site):
    """The owner, 2026-11-30: an answer of a shape the kind does not draw chooses the next kind in the list that does
    (SQL's counts by source have no time column, so a time chart gives way, the query kept)."""
    url, _ = site
    pg = opened(browser, url + "/query?source=sql&kind=time-chart&q=" + quote(SQL))
    pg.wait_for_function("() => (new URLSearchParams(location.search).get('kind') || '') !== 'time-chart'", timeout=WAIT)
    kind = pg.get_by_label("Kind of panel").input_value()
    assert kind != "time-chart"
    pg.locator(f".query-drawn .panel-kind-{kind}").wait_for(timeout=WAIT)
    assert asked(pg)["q"] == SQL and box(pg) == SQL
    assert settled(pg) == []
    pg.close()


def test_a_diagram_answer_moves_to_the_diagram_and_every_kind_says_what_draws_it(browser, site):
    """The owner, 2026-11-30: `$system` with Spans chosen drew nothing, only Diagram was choosable, and once on Diagram
    every kind looked choosable. Its answer is a diagram's view: the kind moves to Diagram, the others stay greyed
    there, and the answer line says what draws it."""
    url, _ = site
    # (`$system` alone is a whole slice now, drawn section by section: story 11; its dynamics is one diagram)
    pg = opened(browser, url + "/query?kind=spans&q=" + quote("$system | as dynamics"))
    pg.wait_for_function("() => new URLSearchParams(location.search).get('kind') === 'diagram'", timeout=WAIT)
    pg.locator("[data-testid='query-drawn-by']", has_text="Drawn by: Diagram").wait_for(timeout=WAIT)
    off = pg.locator("select[aria-label='Kind of panel'] option").evaluate_all(
        "os => os.filter(o => o.disabled).map(o => o.value)")
    assert "table" in off and "spans" in off and "diagram" not in off
    # a table's answer: the diagram is greyed, the table drawn
    pg.goto(url + "/query?kind=diagram&q=" + quote("all | where kind = goal | as table"))
    pg.locator(".query-drawn .panel-kind-table").wait_for(timeout=WAIT)
    assert pg.get_by_label("Kind of panel").input_value() == "table"
    pg.wait_for_function("() => document.querySelector(\"select[aria-label='Kind of panel'] option[value='diagram']\")"
                         "?.disabled === true", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_a_sorted_slice_with_no_as_is_the_whole_slice_its_parts_a_table(browser, site):
    """The guide's writer, 2026-11-30: `all | where kind = goal | sort name` was drawn by the Diagram. A sort keeps a
    slice (the model algebra, 5.4 item 2), and with no `as` it is the whole slice (story 11): its parts a table, in
    its order, never one diagram of it."""
    url, _ = site
    pg = opened(browser, url + "/query?kind=table&q=" + quote("all | where kind = goal | sort name"))
    pg.get_by_test_id("slice-view").wait_for(timeout=WAIT)
    open_slice_more(pg)                                # (its parts: laid out, or under "More in this slice")
    pg.locator(".slice-section[data-section='parts'] .panel-kind-table tbody tr").first.wait_for(timeout=WAIT)
    assert pg.locator("[data-testid='query-drawn-by']").count() == 0
    assert settled(pg) == []
    pg.close()


def test_it_opens_on_the_base_query_answered_and_a_query_in_the_address_wins(browser, site):
    """The owner's 2026-12-05: "start with $system and ... run immediately when the Query page is opened". Opened with
    no query, the box holds $system, put into the address, and its answer (the whole slice) is drawn with no click;
    cleared and run, the box stays empty; a query in the address is the one asked."""
    url, _ = site
    pg = opened(browser, url + "/query")
    pg.get_by_test_id("slice-view").wait_for(timeout=WAIT)
    assert box(pg) == "$system" and asked(pg).get("q") == "$system"
    pg.locator(".query-box .cm-content").click()
    pg.keyboard.press("ControlOrMeta+a")
    pg.keyboard.press("Backspace")
    pg.keyboard.press("Escape")
    pg.keyboard.press("Control+Enter")
    pg.wait_for_function("() => !new URLSearchParams(location.search).has('q')", timeout=WAIT)
    pg.get_by_text("Write a query and run it.").wait_for(timeout=WAIT)
    assert pg.locator(".query-box .cm-placeholder").count() == 1             # (the box empty: its placeholder)
    assert settled(pg) == []
    pg.close()
    pg = opened(browser, url + "/query?q=" + quote("all | where kind = goal | as table"))
    pg.locator(".query-drawn .panel-kind-table tbody tr").first.wait_for(timeout=WAIT)
    assert box(pg) == "all | where kind = goal | as table"
    pg.close()
    pg = opened(browser, url + "/query?source=sql")                 # (another source: no base query)
    pg.locator(".query-box .cm-placeholder").wait_for(timeout=WAIT)
    assert "q" not in asked(pg)
    pg.close()


def test_as_a_panel_kind_chooses_that_kind_once(browser, site):
    """`as stat` is a table drawn by Stat tiles: the kind follows the query once, and a kind chosen after is kept."""
    url, _ = site
    pg = opened(browser, url + "/query?q=" + quote("all | where kind = goal | show name | as stat"))
    pg.wait_for_function("() => new URLSearchParams(location.search).get('kind') === 'stat'", timeout=WAIT)
    pg.locator(".query-drawn .panel-kind-stat").wait_for(timeout=WAIT)
    pg.get_by_label("Kind of panel").select_option("table")
    pg.locator(".query-drawn .panel-kind-table").wait_for(timeout=WAIT)
    assert asked(pg).get("kind") in (None, "table")
    assert settled(pg) == []
    pg.close()


def test_make_a_goal_shows_its_yaml_and_saves_it_as_the_owner_s(browser, site):
    url, d = site
    # several series: not a goal's yet, said
    pg = opened(browser, url + "/query?kind=time-chart&q=" + quote("all | where kind = stock | as series"))
    pg.get_by_role("button", name="Make a goal…").click()
    dialog = pg.locator("[role=dialog]")
    dialog.get_by_label("Level").fill("5")
    dialog.locator(".note, .error", has_text="choose one").first.wait_for(timeout=WAIT)
    assert dialog.get_by_role("button", name="Save").is_disabled()
    dialog.get_by_role("button", name="Cancel").click()
    pg.close()
    # one part's series: the goal on that part, its YAML shown, then written
    pg = opened(browser, url + "/query?kind=time-chart&q=" + quote("all | keep stock.inbox | as series"))
    pg.get_by_role("button", name="Make a goal…").click()
    dialog = pg.locator("[role=dialog]")
    dialog.get_by_label("Direction").select_option(">=")
    dialog.get_by_label("Level").fill("1")
    yaml = dialog.get_by_label("The goal as YAML")
    yaml.wait_for(timeout=WAIT)
    assert yaml.inner_text() == 'goals:\n  inbox-held:\n    stock: inbox\n    hold: ">= 1"'
    assert "stock.inbox's level" in dialog.get_by_test_id("goal-reads").inner_text()
    dialog.get_by_role("button", name="Save").click()
    dialog.get_by_role("status").wait_for(timeout=WAIT)
    assert "inbox-held" in dialog.get_by_role("status").inner_text()
    text = (d / "ergostat.yaml").read_text()
    assert '  inbox-held:\n    stock: inbox\n    hold: ">= 1"\n' in text and "inferred" not in text
    assert settled(pg) == []
    pg.close()
