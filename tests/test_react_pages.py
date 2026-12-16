"""The page's smoke suite: the React app (ergostat/web/ui, built into static/app), served by ``web.serve`` for a small
project with items on its record, opened in Chromium at each page's path. Each page draws its heading and its content,
and none raises an error in the page or gets a server error from the API.

It needs Playwright and a Chromium, so the unit run skips it:

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_pages.py
"""

from __future__ import annotations

import re
import shutil
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from ergostat.web import server as ws

playwright = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = "first-loop"
ITEM = "ticket/1"
MATERIALIZATION = """
materializations:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [opened, working, done]
    events:
      ticket-opened:
        when: type == 'ticket.opened'
        '...': data
        state: set('opened')
      ticket-working:
        when: type == 'ticket.working'
        '...': data
        state: set('working')
      ticket-done:
        when: type == 'ticket.done'
        '...': data
        state: set('done')
      other:
        when: true
        '...': data
"""
WAIT = 20_000                      # ms: a page's first answers on a busy machine

pytestmark = pytest.mark.skipif(not (ws.STATIC / "app" / "index.html").is_file(), reason="the React page is not built")


def project_with_items(d: Path) -> Project:
    """The first loop, with a few readings and three tickets on its record (one finished)."""
    shutil.copytree(ROOT / "tests" / "fixtures" / EXAMPLE, d, ignore=shutil.ignore_patterns("run", "__pycache__", "inbox"))
    f = d / "ergostat.yaml"
    f.write_text(f.read_text() + MATERIALIZATION)
    p = Project(mdl.load(d))
    now = time.time()
    for i in range(6):
        p.measurements.add("sensor/inbox", 10.0 + i, now - 300 + 50 * i)
    for n, states in ((1, ("opened", "working")), (2, ("opened",)), (3, ("opened", "working", "done"))):
        for j, s in enumerate(states):
            p.events.add(f"ticket.{s}", item=f"ticket/{n}", data={"state": s, "title": f"ticket {n}"},
                         at=now - 600 + 60 * n + 10 * j)
    return p


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("react") / EXAMPLE)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as e:                        # no Chromium here
            pytest.skip(f"no Chromium to drive: {e}")
        yield b
        b.close()


def opened(browser, url: str, width: int = 1400, height: int = 900):
    """A new page at ``url``, with its page errors and the API's server errors kept in ``pg.errs``."""
    pg = browser.new_page(viewport={"width": width, "height": height})
    errs: list[str] = []
    pg.on("pageerror", lambda e: errs.append(f"page error: {e}"))
    pg.on("response", lambda r: errs.append(f"{r.status} {r.url}") if r.status >= 500 else None)
    pg.errs = errs
    pg.goto(url, wait_until="load")
    return pg


def heading(pg, selector: str = "#main h1") -> str:
    pg.wait_for_selector(selector, timeout=WAIT)
    return pg.locator(selector).first.inner_text()


def unfolded(pg) -> None:
    """Every fold of the solved page opened. The page solver remembers each page as its whole search laid it out (on
    the server, for every viewer: lib/layout/memory.ts), and a later visit draws that at once; it may fold a panel
    under "More on this page" that the first visit's quick layout drew (a test sharing the module's site sees the
    page as remembered by whichever test came before it)."""
    pg.locator(".dash-solved article.panel, .dash-solved .dash-row-fold").first.wait_for(timeout=WAIT)
    for fold in pg.locator(".dash-solved .dash-row-fold[aria-expanded=false]").all():
        fold.click()


def laid(pg, timeout: int = WAIT):
    """Wait for the solver's layout to be drawn: a laid-out page (``[data-laid]``) and nothing still "Laying out…"
    (``[data-solving]``). Never read a solved page's panels before it."""
    pg.wait_for_function("() => !!document.querySelector('[data-laid]') && !document.querySelector('[data-solving]')",
                         timeout=timeout)


def unfold_more(pg) -> None:
    """Open "More on this page", the row of the panels the solver folded (one gesture away), when the page has one."""
    laid(pg)
    fold = pg.locator("section.dash-row[data-row='solver-more'] .dash-row-fold[aria-expanded='false']")
    if fold.count():
        fold.first.click()
        pg.locator("section.dash-row[data-row='solver-more'] .dash-row-fold[aria-expanded='true']").wait_for(timeout=WAIT)


def folded(pg) -> list[str]:
    """The panels the solver folded into "More on this page" (their data-panel ids), as the page draws them."""
    laid(pg)
    return pg.evaluate("() => (window.__ergostatLayout?.drawn ?? []).filter(d => d.inRow === 'solver-more').map(d => String(d.id))")


def open_slice_more(pg) -> None:
    """On the Query page's slice view, once the solver has laid it out: open "More in this slice", the sections it
    folded (one gesture away), when it folded any."""
    laid(pg)
    more = pg.locator("[data-testid='slice-more']")
    if more.count() and not more.first.evaluate("d => d.open"):
        more.locator("summary").first.click()


def at_width(panel, px: int | None) -> None:
    """A panel's frame held at ``px`` wide (None: its own again): what its component sees as its width, whatever the
    solver gave it on the page. For a test of what a component draws at a width (Design Bible 5.7), or of a column a
    table draws whole, apart from where the page put it."""
    panel.evaluate("(e, px) => { e.style.width = px == null ? '' : px + 'px'; e.style.maxWidth = px == null ? '' : 'none'; }", px)


def titled(pg, title: str):
    """A panel by its title: the panel, or each of its parts, where the page draws a drawing whose parts are not
    connected as a panel a part ("TITLE: its part", found by graph analysis: invariant 8)."""
    return pg.locator(f"article.panel[aria-label='{title}'], article.panel[aria-label^='{title}: ']")


def settled(pg, ms: int = 1500) -> list[str]:
    """The page's errors, after it has had a moment to draw what its first answers said."""
    pg.wait_for_timeout(ms)
    return pg.errs


def test_the_header_names_the_pages_and_no_project_list(browser, site):
    pg = opened(browser, site + "/goals")
    pg.wait_for_selector("#nav a", timeout=WAIT)
    pg.wait_for_selector("#nav a:has-text('Ticket')", timeout=WAIT)     # the model's materializations, after a bar
    assert pg.locator("#nav a").all_inner_texts() == ["Overview", "Diagrams", "Query", "Inbox", "Goals", "Agents", "ticket"]
    pg.locator("#nav a", has_text="Ticket").click()                      # each at /MATERIALIZATION
    pg.wait_for_url("**/ticket", timeout=WAIT)
    assert pg.locator("select#project").count() == 0
    pg.wait_for_selector("#running", timeout=WAIT)          # the run state, from /api/status
    assert settled(pg) == []
    pg.close()


def test_the_dashboard_editor_page_is_gone(browser, site):
    pg = opened(browser, site + "/dashboard")                # an address like any other: the model names nothing there
    pg.wait_for_function("() => document.querySelector('#main h1')?.textContent === 'Nothing here'", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def _only_panels(pg) -> list[str]:
    """What the page draws outside its panels: nothing but its editing bar (and its heading)."""
    # (the panels' arranging area, and the solved page's box around it: every page is laid out by the solver)
    return pg.evaluate("""() => { const open = (x) => x.matches('.dash-arrange') || x.querySelector(':scope > .dash-arrange')
          ? [...x.children].flatMap(open) : [x];
        return [...document.querySelector('#main .page').children].flatMap(open)
        .filter((x) => !x.matches('.page-edit, .panel-grid, h1, .page-head, header, .dash-drop'))
        .map((x) => x.className || x.tagName); }""")


def test_the_diagrams_page_is_a_dashboard_of_panels_editable_in_place(browser, site):
    """The Diagrams page draws only its dashboard: the diagram (its view's tabs and system its own controls), how to
    read it, the view's own list, and how its materializations relate (a graph, the same answer a table under it: approved
    2026-12-02); Edit shows every panel it is made of, each movable and removable."""
    pg = opened(browser, site + "/diagrams")
    heading(pg, "#diagram-caption")
    pg.locator(".panel.panel-diagram-controls svg.canvas g.node").first.wait_for(timeout=WAIT)
    assert pg.locator(".panel.panel-diagram-controls .toolbar [aria-label='System']").count() == 1
    pg.locator(".panel-diagram-controls .diagram-legend[data-legend='dynamics'] .legend").wait_for(timeout=WAIT)
    pg.locator("[data-panel='feedback-loops']").wait_for(timeout=WAIT)        # the Dynamics view's own list
    assert pg.locator("[data-panel='control-loops'], [data-panel='materializations']").count() == 0
    assert _only_panels(pg) == []
    pg.locator("[data-panel='relate']").wait_for(timeout=WAIT)              # how the materializations relate
    pg.get_by_role("tab", name="Blocks").click()
    pg.wait_for_url("**/diagrams?view=blocks", timeout=WAIT)
    pg.locator("[data-panel='control-loops']").wait_for(timeout=WAIT)
    pg.locator(".diagram-legend[data-legend='blocks']").wait_for(timeout=WAIT)   # its legend follows the address's view
    assert pg.locator("[data-panel='feedback-loops']").count() == 0
    pg.get_by_role("tab", name="Process").click()                        # the process map's materializations: a table
    pg.wait_for_url("**/diagrams?view=process", timeout=WAIT)
    materializations = pg.locator("[data-panel='materializations']")
    materializations.locator("tbody tr").first.wait_for(timeout=WAIT)
    # (its says: the count and since when the record was read, the answer's values alone)
    assert re.search(r"\b\d+, read since \d+\s?\w+ ago", materializations.inner_text()) and "states" in materializations.inner_text()
    assert materializations.get_by_role("link", name="its map alone").first.get_attribute("href").startswith(
        "/diagrams?view=process&materializations=")
    pg.get_by_role("tab", name="Blocks").click()
    pg.wait_for_url("**/diagrams?view=blocks", timeout=WAIT)
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("button", name="Add panel").wait_for(timeout=WAIT)
    removes = pg.locator(".panel-grid button[aria-label^='Remove ']")
    assert removes.evaluate_all("bs => bs.map(b => b.getAttribute('aria-label'))") == [
        "Remove page-query", "Remove diagram", "Remove Feedback loops", "Remove Control loops", "Remove Materializations", "Remove How they relate",
        "Remove table"]
    pg.get_by_role("button", name="Cancel", exact=True).click()
    pg.wait_for_function("() => !document.querySelector(\"[data-panel='feedback-loops']\")", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_the_query_page_on_events_is_the_record_as_a_log(browser, site):
    """The Query page replaced the Events page (2026-11-30): on the events source it draws the record's log, its
    filter (the scope, Unexplained only, Show runs) the log's own and its query the page's box."""
    pg = opened(browser, site + "/query?source=events")
    assert heading(pg).startswith("Query")
    pg.locator(".query-drawn .panel-kind-log .filters").wait_for(timeout=WAIT)
    pg.locator(".panel-kind-log tbody tr").first.wait_for(timeout=WAIT)
    assert pg.locator(".panel-kind-log .events-query").count() == 0       # one query box: the page's
    assert settled(pg) == []
    pg.close()


def test_a_diagram_panel_is_added_in_place_and_cancel_forgets_it(browser, site):
    pg = opened(browser, site + "/goals")
    pg.locator("[data-panel='goals'] table.general-table tbody tr").first.wait_for(timeout=WAIT)
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("button", name="Add panel").click()
    editor = pg.locator("[aria-label='Edit panel']")
    editor.wait_for(timeout=WAIT)
    editor.get_by_label("Kind of panel").select_option("diagram")
    pg.wait_for_function("() => document.querySelector(\"[aria-label='Edit panel'] .pe-kind-about\")?.textContent"
                         ".includes('diagrams')", timeout=WAIT)   # what the kind shows, in a sentence (once
    #                                                                /api/panel-kinds has answered: a race under load)
    editor.get_by_label("Title").fill("Control")
    # its model query, as text: typed after the editor's own select-all (a fill selects the DOM's text, which CodeMirror
    # reads a moment later: under load the text went in before the old one, "all | as control$system | as dynamics")
    text = editor.locator(".pe-model .cm-content")
    text.click(timeout=WAIT)
    text.press("ControlOrMeta+a")
    text.type("all | as control")
    pg.wait_for_function("() => document.querySelector(\"[aria-label='Edit panel'] .pe-model .cm-content\")?.innerText.trim()"
                         " === 'all | as control'", timeout=WAIT)
    assert editor.get_by_role("button", name="Add query").count() == 0           # a diagram asks no query
    editor.get_by_role("button", name="Save panel").click()
    added = pg.locator(".panel.panel-form-diagram[aria-label='Control']")
    added.locator("svg.canvas.bd g.node").first.wait_for(timeout=WAIT)          # drawn as a block diagram
    pg.get_by_role("button", name="Cancel", exact=True).click()                  # nothing kept: ergostat's page again
    pg.wait_for_function("() => !document.querySelector(\".panel[aria-label='Control']\")", timeout=WAIT)
    assert pg.get_by_role("button", name="Edit", exact=True).count() == 1
    assert settled(pg) == []
    pg.close()


def test_the_panel_editor_offers_the_four_sources_the_model_query_first(browser, site):
    """A new panel's query is written in one of the four sources (NOTES.md, Four sources), the model query first; the
    query panel and its shortcut forms are gone (folded into the components, D9): a generator's query is kept in YAML."""
    pg = opened(browser, site + "/inbox")
    heading(pg)
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("button", name="Add panel").click()
    editor = pg.locator("[aria-label='Edit panel']")
    editor.wait_for(timeout=WAIT)
    source = editor.locator("select[aria-label='Query source']").first
    source.wait_for(timeout=WAIT)
    values = source.locator("option").evaluate_all("os => os.map(o => o.value)")
    assert values[:4] == ["model", "sql", "promql", "events"]          # the sources; then the presets to start from
    assert all(v.startswith("start-from:") for v in values[4:])
    assert editor.get_by_label("Kind of panel").input_value() == "table"
    assert editor.locator("option[value=query]").count() == 0
    assert pg.get_by_role("button", name="Preview").count() == 0
    assert settled(pg) == []
    pg.close()


def new_query(pg, form: str | None = None):
    """A dashboard edited in place (the Goals page), a new panel with one query; its text editor, once drawn."""
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)
    pg.get_by_role("button", name="Add panel").click()
    editor = pg.locator("[aria-label='Edit panel']")
    editor.wait_for(timeout=WAIT)
    if form:
        editor.get_by_label("Kind of panel").select_option(form)
    pg.wait_for_function("() => document.querySelectorAll(\"select[aria-label='Query source'] option\").length >= 2",
                         timeout=WAIT)
    return editor


def test_the_sql_editor_highlights_completes_a_view_at_the_cursor_and_the_preview_follows_the_text(browser, site):
    """The query text is CodeMirror: SQL drawn in its tokens, the views the SQL source reads offered in a popup at the
    cursor (taken with Enter), and the preview, always there, asked again on its own a moment after the typing stops."""
    pg = opened(browser, site + "/goals")
    editor = new_query(pg, "table")
    editor.locator("select[aria-label='Query source']").first.select_option("sql")
    text = editor.locator(".qe .cm-content").first
    text.wait_for(timeout=WAIT)
    assert editor.locator(".qe-preview").count() == 1                       # there before anything is written
    text.click()
    pg.keyboard.type("select id, events from item_lis")        # (item_links: another view of the same start)
    popup = pg.locator(".cm-tooltip-autocomplete")
    popup.wait_for(timeout=WAIT)
    assert "item_list" in popup.inner_text()
    pg.wait_for_timeout(200)                     # (CodeMirror takes no Enter in its popup's first 75 ms: a typed one)
    pg.keyboard.press("Enter")                                              # the one chosen, at the cursor
    assert text.inner_text().strip() == "select id, events from item_list"
    assert editor.locator(".qe .tok-keyword").count() >= 2                  # select, from: highlighted
    preview = editor.locator(".qe-preview")
    preview.locator("td", has_text="ticket/1").first.wait_for(timeout=WAIT)  # asked with no button pressed
    text.click()
    pg.keyboard.press("End")
    pg.keyboard.type(" where id = 'ticket/2'")
    pg.wait_for_function("() => { const t = [...document.querySelectorAll('.qe-preview td')].map(x => x.textContent);"
                         " return t.includes('ticket/2') && !t.includes('ticket/1'); }", timeout=WAIT)
    pg.keyboard.type(" and nonsense_column = 1")                            # a query that fails says why, inline
    preview.locator("[role='alert']").first.wait_for(timeout=WAIT)
    assert "nonsense_column" in preview.locator("[role='alert']").first.inner_text()
    pg.keyboard.type(" or ")
    pg.keyboard.press("Control+Space")                                      # the popup asked for
    popup.wait_for(timeout=WAIT)
    pg.keyboard.press("Escape")                                             # closes the popup, not the panel editor
    popup.wait_for(state="hidden", timeout=WAIT)
    assert editor.count() == 1
    assert settled(pg) == []
    pg.close()


def test_the_model_query_editor_completes_underlines_and_shows_what_it_compiled(browser, site):
    """The model query in the query box (docs/bible/proposals/model-query.md 5.8): no form controls beside it; after
    `| around stock.` the model's stocks at the cursor; a bad step underlined with the reason said; beneath the box the
    answer's shape and size, and Compiled, folded, by source, the computed readings said as ergostat's own."""
    pg = opened(browser, site + "/goals")
    editor = new_query(pg)
    editor.locator("select[aria-label='Query source']").first.select_option("model")
    assert editor.locator("select[aria-label='Query']").count() == 0           # the text alone
    text = editor.locator(".qe .cm-content").first
    text.wait_for(timeout=WAIT)
    text.click()
    pg.keyboard.type("all | around stock.")
    popup = pg.locator(".cm-tooltip-autocomplete")
    popup.wait_for(timeout=WAIT)
    pg.wait_for_function("() => document.querySelector('.cm-tooltip-autocomplete')?.textContent.includes('inbox')",
                         timeout=WAIT)                                           # the model's stocks
    assert editor.locator(".qe .mq-step").first.inner_text() == "around"        # the step, highlighted
    pg.keyboard.type("inbox within 1")
    pg.keyboard.press("Escape")
    meta = editor.locator("[data-testid='mq-meta']")
    meta.wait_for(timeout=WAIT)
    assert meta.inner_text().startswith("dynamics · ") and " parts" in meta.inner_text()
    fold = editor.locator("details.mq-compiled")
    assert fold.get_attribute("open") is None                                   # folded
    fold.locator("summary").click()
    assert "Compiled" in fold.locator("summary").inner_text()
    assert fold.locator(".mq-src").all_inner_texts()[-1] == "Computed by ergostat"
    assert fold.get_by_text("no text: computed by ergostat").count() >= 1
    assert "stock.inbox · level over the window" in fold.inner_text()
    fold.get_by_role("button", name="Copy as a custom panel").first.click()
    fold.get_by_role("status").wait_for(timeout=WAIT)                           # a panel of its own, not linked
    text.click()
    pg.keyboard.press("ControlOrMeta+a")
    pg.keyboard.type("all | bogus")
    editor.locator(".qe .cm-lintRange-error").first.wait_for(timeout=WAIT)       # underlined where it is
    problem = editor.locator("[data-testid='qe-problem']")
    problem.wait_for(timeout=WAIT)
    assert "a step goes here" in problem.inner_text() and "'bogus'" in problem.inner_text()
    assert settled(pg) == []
    pg.close()


def test_the_promql_editor_completes_the_sources_metric_names_and_highlights_a_function(browser, site):
    """PromQL's completion asks /api/query/suggest (what=metrics): the names the source knows, at the cursor. Here no
    VictoriaMetrics runs, so the page is told the source answers and the suggestions are given it."""
    import json

    def fields(route):
        got = route.fetch().json()
        for d in got["datasources"]:
            d["available"], _ = True, d.pop("reason", None)
        route.fulfill(json=got)

    asked = []

    def suggest(route):
        asked.append(route.request.url)
        names = ["http_requests_total", "http_request_seconds", "up"] if "what=metrics" in route.request.url else []
        route.fulfill(body=json.dumps({"suggestions": names, "more": False}), content_type="application/json")

    pg = browser.new_page(viewport={"width": 1400, "height": 900})
    pg.route("**/api/query/fields*", fields)
    pg.route("**/api/query/suggest*", suggest)
    pg.goto(site + "/goals", wait_until="load")
    editor = new_query(pg)
    editor.locator("select[aria-label='Query source']").first.select_option("promql")
    text = editor.locator(".qe .cm-content").first
    text.wait_for(timeout=WAIT)
    text.click()
    pg.keyboard.type("rate(http_req")
    popup = pg.locator(".cm-tooltip-autocomplete")
    popup.wait_for(timeout=WAIT)
    pg.wait_for_function("() => document.querySelector('.cm-tooltip-autocomplete')?.textContent.includes('http_requests_total')",
                         timeout=WAIT)
    assert any("source=promql" in u and "what=metrics" in u for u in asked)
    assert editor.locator(".qe .tok-function").first.inner_text() == "rate"
    pg.close()


@pytest.mark.parametrize("view, caption, nodes", [
    ("dynamics", "Stock-and-flow diagram", True),
    ("blocks", "Block diagram", True),
    ("process", "Process map", False),
])
def test_each_view_of_the_diagram_draws(browser, site, view, caption, nodes):
    pg = opened(browser, f"{site}/diagrams?view={view}")
    assert caption in heading(pg, "#diagram-caption")
    if nodes:                                               # the model's parts, laid out and drawn
        pg.wait_for_selector("svg.canvas g.node", timeout=WAIT)
        assert pg.locator("svg.canvas g.node").count() > 1
    assert settled(pg) == []
    pg.close()


@pytest.mark.parametrize("path, title, content", [
    ("/goals", "Goals", "inbox-short"),
    ("/agents", "Agents", "worker"),
    ("/ticket", "ticket", "ticket/2"),                    # a materialization: its page at /MATERIALIZATION
    ("/query?source=events", "Query", "ticket"),        # the top level's events: every event
])
def test_each_list_page_draws_its_heading_and_its_rows(browser, site, path, title, content):
    pg = opened(browser, site + path)
    assert heading(pg).startswith(title)
    unfolded(pg)
    pg.wait_for_function(f"() => document.querySelector('#main').innerText.includes({content!r})", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


@pytest.mark.parametrize("path", ["/ticket/1", f"/item/{quote(ITEM, safe='')}", "/items/ticket"])
def test_an_item_page_draws_the_item_at_its_materializations_address(browser, site, path):
    pg = opened(browser, site + path)
    if path == "/items/ticket":                             # an old address: the materialization's own
        pg.wait_for_url("**/ticket", timeout=WAIT)
        pg.close()
        return
    pg.wait_for_url("**/ticket/1", timeout=WAIT)            # /item/ID of a materialization: at its address
    assert heading(pg).split()[-1] == ITEM              # (its kind word, then its id: the head of its page)
    pg.wait_for_function("() => document.querySelector('#main').innerText.includes('working')", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_an_address_the_model_names_nothing_at_says_so(browser, site):
    pg = opened(browser, site + "/diagrams")
    heading(pg, "#diagram-caption")
    pg.evaluate("() => { history.pushState(null, '', '/check'); dispatchEvent(new PopStateEvent('popstate')); }")
    pg.wait_for_function("() => document.querySelector('#main h1')?.textContent === 'Nothing here'", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


@pytest.mark.parametrize("how", ["dropped", "503", "busy"])
def test_a_panel_whose_answer_failed_asks_again_on_its_own(browser, site, how):
    """Each panel loads alone: one whose request was dropped in the server's queue, answered 503, or whose query the
    server had no time left to read (``error_kind: busy``) is asked again on its own and fills in, never left failed
    for the owner to load the page again (2026-12-01: "forced to refresh, which is risky")."""
    import json as js
    failed: list[str] = []

    def flaky(route):
        if len(failed) >= 3 or "items" not in _said(route.request.url):
            return route.continue_()
        failed.append(route.request.url)
        if how == "dropped":
            return route.abort("connectionreset")
        if how == "503":
            return route.fulfill(status=503, body='{"error": "busy"}', content_type="application/json")
        got = route.fetch()
        body = got.json()
        for r in body["results"]:
            r.update(error="model: busy: this request ran past 10 s; try again", error_kind="busy")
            for k in ("columns", "rows"):
                r.pop(k, None)
        return route.fulfill(response=got, body=js.dumps(body))

    pg = browser.new_page(viewport={"width": 1400, "height": 900})
    pg.route("**/api/query?*", flaky)
    pg.goto(site + "/ticket", wait_until="load")
    pg.wait_for_function("() => !!document.querySelector('#main')?.innerText?.includes('ticket/2')", timeout=20_000)   # (sooner than its 30 s poll)
    assert failed, "no answer was made to fail"
    assert "busy: this request" not in pg.locator("#main").inner_text()   # never said as a failure while asked again
    pg.close()


def _said(url: str) -> str:
    """A /api/query request's queries, as text."""
    import base64
    import json as js
    from urllib.parse import parse_qs, urlsplit
    q = (parse_qs(urlsplit(url).query).get("q") or [""])[0]
    try:
        return js.dumps(js.loads(base64.urlsafe_b64decode(q + "=" * (-len(q) % 4))))
    except ValueError:
        return ""


def test_model_errors_are_said_in_a_note_under_the_run_state(browser, tmp_path):
    p = project_with_items(tmp_path / EXAMPLE)
    server, url = web.serve(p, 0)
    try:
        f = p.model.path
        f.write_text(f.read_text() + "\ngoals:\n  broken: {stock: nowhere, hold: '<= 1'}\n")
        pg = opened(browser, url + "/goals")
        pg.wait_for_selector("button.model-errors", timeout=WAIT)
        assert "Model errors" in pg.locator("button.model-errors").inner_text()
        pg.locator("button.model-errors").click()
        note = pg.locator("#model-errors")
        note.wait_for(timeout=WAIT)
        assert note.inner_text().strip()
        assert settled(pg, 500) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()


DECLARED = """
dashboards:
  ops:
    title: Ops board
    panels:
      - {panel: document, title: Read me, size: s, draw: {text: "What this board is **for**"}}
      - {panel: table, title: Goals, query: {model: "all | where kind = goal | show state | as table"}, size: m}
      - {panel: time-chart, title: Inbox, query: {model: "all | keep stock.inbox | as series"}, draw: {nulls: connect}, size: m}
      - {panel: time-chart, title: Ticket states, query: {model: "all | materialization ticket | states | show stage, items | as series"},
         draw: {style: stacked}, size: m}
      - {panel: time-chart, title: Ticket cycle time, query: [{id: took, sql: "with fs as (select state from model_states where materialization = :materialization and finished = 1), f as (select id, min(entered) as at from item_spans where materialization = :materialization and state in (select state from fs) and entered > :since and entered <= :until group by id) select f.at as time, f.at - (select min(s.entered) from item_spans s where s.materialization = :materialization and s.id = f.id) as took from f where not exists (select 1 from item_spans e where e.materialization = :materialization and e.id = f.id and e.state in (select state from fs) and e.entered <= :since) order by time", materialization: ticket, unit: s, name: took}, {id: median, model: "all | where kind = materialization and name = ticket | show median took | as table"}], draw: {style: points, steps: 1000, band: {query: median, label: median}, empty: "None finished in the window."}, says: {query: {model: "all | where kind = materialization and name = ticket | show finished, median took | as table"}, text: ["{finished} finished in the window; the median took {median took|duration}"]}, size: m}
      - {panel: table, title: Open tickets, query: {model: "all | materialization ticket | items | show id, state, its fields | as table"}, draw: {page: 25, search: true}, size: full}
      - {panel: diagram, title: Blocks, query: {model: "all | as control"}, size: full}
"""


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


def test_a_declared_dashboard_draws_a_panel_of_every_kind(browser, declared):
    _, url = declared
    pg = opened(browser, url + "/ops")
    heading(pg)
    pg.wait_for_function("() => document.querySelector('#main h1').textContent.startsWith('Ops board')", timeout=WAIT)
    for kind in ("document", "table", "time-chart"):
        pg.locator(f".panel.panel-kind-{kind}").first.wait_for(timeout=WAIT)
    # its cycle time: a dot an item finished in the window, its scale in durations, the median a dashed line
    took = pg.locator(".panel-kind-time-chart[aria-label='Ticket cycle time']")
    took.locator("circle.tc-dot").first.wait_for(timeout=WAIT)
    assert took.locator(".tc-head").first.inner_text() == "durations"
    assert took.locator("[data-setpoint]").count() == 1 and took.locator("text.tc-words").first.text_content().strip() == "median"
    assert all(not t[-1].isdigit() for t in took.locator("text.tc-tick").all_text_contents())   # 0s, 30s, 1m: durations
    assert "finished in the window; the median took" in took.locator("[data-says]").inner_text()
    pg.locator(".panel-kind-time-chart path[data-stacked]").first.wait_for(timeout=WAIT)    # its states, stacked by stage
    assert "for" in pg.locator(".panel-kind-document strong").inner_text()
    pg.locator(".panel-kind-table table.general-table tbody tr").first.wait_for(timeout=WAIT)
    inbox = pg.locator(".panel-kind-time-chart[aria-label='Inbox']")      # (the chart kind's: a Time chart of a stock)
    inbox.locator(".time-chart, p.muted").first.wait_for(timeout=WAIT)   # drawn, or said empty
    pg.locator(".panel-kind-table[aria-label='Open tickets'] table tbody tr").first.wait_for(timeout=WAIT)
    pg.locator(".panel.panel-form-diagram svg.canvas.bd g.node").first.wait_for(timeout=WAIT)
    assert settled(pg, 2500) == []
    pg.close()



def test_a_panel_draws_itself_by_its_width(browser, declared):
    """Design Bible 5.7 (owner, 2026-12-05): narrow, a time chart is a sparkline a series with its last value and a
    table its key columns (tiny: its count); wide again, each is drawn whole. The component's own rule, at a width
    given to its frame directly (the page's solver chooses each panel's width, so the YAML's size says nothing)."""
    _, url = declared
    pg = opened(browser, url + "/ops")
    unfold_more(pg)                                                      # (each drawn, on the page or folded)
    states = pg.locator(".panel-kind-time-chart[aria-label='Ticket states']")
    tickets = pg.locator(".panel-kind-table[aria-label='Open tickets']")
    states.wait_for(timeout=WAIT)
    tickets.wait_for(timeout=WAIT)
    at_width(states, 360)
    states.locator(".spark-rows[data-fit=narrow] .spark-row").first.wait_for(timeout=WAIT)
    assert states.locator(".time-chart").count() == 0
    at_width(tickets, 360)                                                 # (its key columns, or tiny: its count)
    # (its key columns: its first, its rows' state and a measure (2026-12-07); a table of no more than those keeps
    # them all and says nothing of more columns)
    pg.wait_for_function("""(el) => !!el.querySelector('[data-fit=narrow], [data-fit=tiny]')
        || [...el.querySelectorAll('thead th')].map((t) => t.textContent.trim()).join(',') === 'id,state'""",
                         arg=tickets.element_handle(), timeout=WAIT)
    fit = tickets.locator("[data-fit]")
    assert not fit.count() or "when wider" in fit.first.inner_text() or \
        tickets.locator("[data-fit=tiny] .panel-stat-num").inner_text() == "3"
    at_width(tickets, 200)                                                 # tiny: its count
    tickets.locator("[data-fit=tiny]").first.wait_for(timeout=WAIT)
    at_width(states, 1000)
    at_width(tickets, 1000)
    states.locator(".time-chart").first.wait_for(timeout=WAIT)
    tickets.locator("table tbody tr").first.wait_for(timeout=WAIT)
    assert states.locator(".spark-rows").count() == 0 and tickets.locator("[data-fit=narrow], [data-fit=tiny]").count() == 0
    assert settled(pg) == []
    pg.close()

MODEL_DIAGRAMS = """
dashboards:
  pics:
    title: Pictures
    panels:
      - {panel: diagram, title: Its stocks and flows, query: {model: "all | drop edges information | as dynamics"}, size: m}
      - {panel: diagram, title: Its loop, query: {model: "all | goal inbox-short | as control"}, size: m}
      - {panel: diagram, title: Its tickets, query: {model: "all | materialization ticket | as process"}, size: full}
      - {panel: diagram, title: Around the inbox, query: {model: "all | around stock.inbox within 1 | as dynamics"},
         compact: true, size: m}
"""


@pytest.mark.parametrize("title, drawn", [("Its stocks and flows", "svg.canvas g.node"), ("Its loop", "svg.lr[data-goal='inbox-short']"),
                                          ("Its tickets", "svg.canvas g.node"), ("Around the inbox", "svg.canvas g.node")])
# (a goal's loop with no layout said: its row, the answer's own layout; docs/QUERYING.md *Narrowing and widening*)
def test_a_diagram_panel_draws_each_view_from_its_model_query(browser, tmp_path, title, drawn):
    p = project_with_items(tmp_path / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + MODEL_DIAGRAMS)
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + "/pics")
        # (^=: a drawing of 2 to 4 unconnected parts is a panel each, "TITLE: part" (invariant 8); all's, ergostat's own
        # left out since 2026-12-16, is the inbox's stock and its goal, apart once information edges are dropped)
        pg.locator(f".panel.panel-form-diagram[aria-label^='{title}'] {drawn}").first.wait_for(timeout=WAIT)
        assert settled(pg, 1500) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()


# ---- a materialization tried before it is written (SPEC §5a, Trying a materialization): the nav bar's +, the Definition editor

GADGET = "query: type.startswith('gadget.')\nfields:\n  state:\n    values: [made, sold]\n  colour: text\nevents:\n  gadget-made:\n    when: type == 'gadget.made'\n    state: set('made')\n  other:\n    when: true\n    '...': data\n" \
         "    colour: data.colour\n"


@pytest.fixture
def gadgets(tmp_path):
    p = project_with_items(tmp_path / EXAMPLE)
    now = time.time()
    for i in range(3):
        p.events.add("gadget.made", item=f"gadget/{i}", data={"colour": "red"}, at=now - 300 + i)
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def definition(pg, text: str) -> None:
    box = pg.locator(".wb-yaml .cm-content")
    box.wait_for(timeout=WAIT)
    box.fill(text)


def test_the_nav_bar_s_plus_makes_a_materialization_tried_and_saved_on_its_page(browser, gadgets):
    p, url = gadgets
    pg = opened(browser, url + "/goals")
    pg.wait_for_selector("#nav a:has-text('Ticket')", timeout=WAIT)
    pg.hover("#nav")
    pg.get_by_role("button", name="New materialization").click()
    pg.get_by_label("The new materialization's name").fill("gadget")
    pg.keyboard.press("Enter")
    pg.wait_for_url("**/gadget", timeout=WAIT)
    pg.locator(".wb-yaml .cm-content").wait_for(timeout=WAIT)
    assert "query: type.startswith('gadget.')" in pg.locator(".wb-yaml .cm-content").inner_text()   # its start
    definition(pg, GADGET)
    pg.locator("[data-step='4'] .wb-step-head button").click()                               # the review (one step open at a time)
    pg.wait_for_function("() => document.querySelector('[data-testid=review-objects]')?.textContent === '3'", timeout=WAIT)
    pg.locator(".panel-kind-table:has(input[type=search]) a:has-text('gadget/1')").first.wait_for(timeout=WAIT)   # the list draws the draft
    assert "gadget" not in p.model.path.read_text()                                          # nothing written yet
    pg.locator("button[data-save=one]").click()
    pg.get_by_role("button", name="Edit", exact=True).wait_for(timeout=WAIT)
    text = p.model.path.read_text()
    assert "  gadget:\n    # updated " in text and "query: type.startswith('gadget.')" in text and "colour: data.colour" in text
    pg.wait_for_selector("#nav a:has-text('Gadget')", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_editing_a_materialization_s_definition_tries_it_and_cancel_discards_it(browser, gadgets):
    p, url = gadgets
    before = p.model.path.read_text()
    pg = opened(browser, url + "/ticket")
    pg.locator(".panel-kind-table:has(input[type=search])").wait_for(timeout=WAIT)
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.locator(".wb-yaml .cm-content").wait_for(timeout=WAIT)
    pg.wait_for_function("() => document.querySelector('[data-testid=review-objects]')?.textContent === '3'", timeout=WAIT)
    definition(pg, "query: key.startswith('ticket/')\nfields:\n  state:\n    values: [opened, nope]\nevents:\n  ticket-done:\n    when: type == 'ticket.done'\n    state: set('gone')\n  other:\n    when: true\n    '...': data\n")
    pg.locator(".try-errors li").first.wait_for(timeout=WAIT)                            # check's error, said
    assert "gone" in pg.locator(".try-errors").inner_text()
    pg.get_by_role("button", name="Cancel", exact=True).click()
    pg.get_by_role("button", name="Edit", exact=True).wait_for(timeout=WAIT)
    assert pg.locator(".wb").count() == 0 and p.model.path.read_text() == before
    assert settled(pg) == []
    pg.close()


def test_a_materialization_edited_draws_the_drafts_states_in_its_graph(browser, gadgets):
    """While its definition is edited, its graph of states (`materialization P | moves | as graph`) draws the draft's states
    and moves as tried, not the recorded ones (the owner, 2026-11-29: "the draft's states")."""
    p, url = gadgets
    pg = opened(browser, url + "/ticket")
    graph = pg.locator(".panel-kind-graph").first
    graph.locator("[data-state]").first.wait_for(timeout=WAIT)
    assert graph.locator("[data-state='shut']").count() == 0                              # the recorded states
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.locator(".wb-yaml .cm-content").wait_for(timeout=WAIT)
    definition(pg, "query: key.startswith('ticket/')\nfields:\n  state:\n    values: [opened, shut]\nevents:\n  ticket-done:\n    when: type == 'ticket.done'\n    state: set('shut')\n  other:\n    when: true\n    state: set('opened')\n")
    graph.locator("[data-state='shut']").wait_for(timeout=WAIT)                            # the draft's
    assert settled(pg) == []
    pg.get_by_role("button", name="Cancel", exact=True).click()
    graph.locator("[data-state='shut']").wait_for(state="detached", timeout=WAIT)          # back to the recorded
    assert settled(pg) == []
    pg.close()


def test_a_group_of_unexplained_events_links_its_events_and_shows_its_examples(browser, tmp_path):
    from urllib.parse import parse_qs, urlparse

    from ergostat.numbers import unexplained as ux
    p = project_with_items(tmp_path / EXAMPLE)                 # (under use: modelling: the built-in ergostat.unexplained)
    p.events.add("deploy.finished", source="deployer", data={"service": "s1"})
    ux.sync(p)
    (g,) = [g for g in ux.groups(p) if g["type"] == "deploy.finished"]
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + f"/item/{quote('ergostat.unexplained/' + g['id'], safe='')}")
        pg.wait_for_selector("[data-panel=summary] [data-field=examples] .field-map-row[data-key=service]:has-text('s1')",
                             timeout=WAIT)                     # its newest events, whole: each a map's rows
        href = pg.get_by_role("link", name="all its events").get_attribute("href")
        assert parse_qs(urlparse(href).query)["q"] == ["source == 'deployer' and type == 'deploy.finished'"], href
        assert settled(pg) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()


def test_the_events_filter_is_the_event_query(browser, site):
    """On the Query page's events, the box is the event query (CodeMirror): a word typed and Enter is a full-text
    search, kept in the address (q=); an expression filters; "Unexplained only" puts unexplained() in the query and,
    with nothing indexed, says what counts them."""
    pg = opened(browser, site + "/query?source=events")
    heading(pg)
    box = pg.locator(".query-box .cm-content")
    box.wait_for(timeout=WAIT)
    box.click()
    pg.keyboard.type("working")
    pg.keyboard.press("Escape")                                          # a completion's popup closed: Enter is done
    pg.keyboard.press("Enter")
    pg.wait_for_url("**/query?source=events&q=working", timeout=WAIT)
    pg.wait_for_function("() => document.querySelector(\"[data-testid='events-query-count']\")?.textContent"
                         ".startsWith('2 events match')", timeout=WAIT)
    assert "ticket.working" in pg.locator(".panel-events").first.inner_text()
    assert "ticket.opened" not in pg.locator(".panel-events table").first.inner_text()
    pg.goto(site + "/query?source=events&q=" + quote("key == 'ticket/3' and type == 'ticket.done'"), wait_until="load")
    pg.wait_for_function("() => document.querySelector(\"[data-testid='events-query-count']\")?.textContent"
                         ".startsWith('1 event match')", timeout=WAIT)
    assert pg.locator(".query-box .cm-content").inner_text().strip() == "key == 'ticket/3' and type == 'ticket.done'"
    pg.get_by_label("Unexplained only").check()
    pg.wait_for_url("**/query?source=events&q=unexplained*", timeout=WAIT)
    pg.wait_for_selector("[data-testid='events-unexplained-note']", timeout=WAIT)
    assert "modelling's events loop" in pg.locator("[data-testid='events-unexplained-note']").inner_text()
    pg.wait_for_function("() => document.querySelector('.query-box .cm-content')?.innerText.trim().startsWith('unexplained() and ')",
                         timeout=WAIT)
    pg.get_by_label("Unexplained only").uncheck()
    pg.wait_for_function("() => !location.search.includes('unexplained')", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_the_daemons_panel_links_each_daemon_to_its_object(browser, tmp_path):
    import json
    project_with_items(tmp_path / EXAMPLE)
    f = tmp_path / EXAMPLE / "ergostat.yaml"
    f.write_text(f.read_text() + '\ndaemons:\n  tail:\n    run: "sleep 600"\n')
    p = Project(mdl.load(tmp_path / EXAMPLE))
    assert "ergostat.daemon" in p.model.spec.items
    p.events.add("ergostat.daemon.started", item="ergostat.daemon/tail", source="ergostat",
                 data={"daemon": "tail", "pid": 4242, "restarts": 0, "why": "", "serves": []})
    (p.dir / "daemons.json").write_text(json.dumps({"at": time.time(), "pid": 1, "daemons": {"tail": {
        "state": "running", "pid": 4242, "why": "", "alarm": None, "last_line": time.time(), "restarts": 0,
        "restarts_total": 0, "in_flight": 0, "served": 0, "concurrency": 1, "users": [], "run": "sleep 600"}}}))
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + "/agents")
        link = pg.locator("[data-panel=daemons] tr[data-row='ergostat.daemon/tail'] a")   # (the model query's daemon)
        link.wait_for(timeout=WAIT)
        assert link.get_attribute("href").endswith("/ergostat.daemon/tail")
        link.click()
        pg.locator("section.dash-row[aria-label='More about it'] .dash-row-fold").click()   # (its fields: Story 4)
        pg.wait_for_selector("text=4242", timeout=WAIT)
        assert settled(pg) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()


def test_an_agents_and_a_runs_page_show_its_ai_sessions_conversation(browser, tmp_path):
    from ergostat.spec.runitems import id_of
    p = project_with_items(tmp_path / EXAMPLE)
    run = p.events.add("agent.started", item="worker", source="ergostat", data={"trigger": "schedule"})["id"]
    item = f"session/worker-{run[:8]}"
    p.events.add("session.started", item=item, source="worker", causedby=run, data={"role": "worker", "model": "haiku"})
    p.events.add_many([{"type": "claude.message", "item": item, "source": "worker", "at": time.time(),
                        "data": {"messages": [{"role": "assistant", "text": "I cannot draft it: no key in the events."}]}}])
    server, url = web.serve(p, 0)
    try:
        for path, kind in (("/agents/worker", "transcript"), (f"/item/{quote(id_of('worker', run), safe='')}", "run")):
            pg = opened(browser, url + path)          # (an agent's: its sessions' table; a row opens the session's page)
            if kind == "transcript":
                row = pg.locator(f".panel-kind-table tr[data-row='{item}']")
                row.wait_for(timeout=WAIT)
                # (no transcript beside the list: the chat panel, quiet, is drawn while its query is asked and gone once
                # it answers nothing, which may be after the sessions table's row; it must go, and stay gone)
                pg.wait_for_selector(".panel-kind-transcript", state="detached", timeout=WAIT)
                assert pg.locator(".panel-kind-transcript").count() == 0
                row.locator("td").last.click()
                pg.wait_for_url(f"**/{item}", timeout=WAIT)
                pg.wait_for_selector(".panel-kind-transcript :text('no key in the events')", timeout=WAIT)
            else:                                     # its run's: its session a row of its work log, opened in place
                row = pg.locator(f"[data-row='session'][data-item='{item}']")
                row.wait_for(timeout=WAIT)
                row.locator("[data-open]").click()
                pg.wait_for_selector("[data-opened-transcript] :text('no key in the events')", timeout=WAIT)
            assert settled(pg) == [], path
            pg.close()
        pg = opened(browser, url + f"/item/{quote(ITEM, safe='')}")   # an item with no AI session: no such panel
        heading(pg)
        assert settled(pg) == [] and pg.locator(".panel-kind-transcript").count() == 0
        pg.close()
    finally:
        server.shutdown()
        server.server_close()


def test_a_resident_of_many_sessions_agent_page_and_a_session_page_draw(browser, tmp_path):
    """examples/resident-desk (docs/proposals/re-entrant-residents.md 6): the desk's agent page lists its sessions (a row
    opens the session's page), and a session's page draws what it holds beside its conversation; no page error."""
    d = tmp_path / "resident-desk"
    shutil.copytree(ROOT / "examples" / "resident-desk", d, ignore=shutil.ignore_patterns("state"))
    p = Project(mdl.load(d))
    s = "session/desk-login-1a2b3c4d"
    p.events.add("ticket.opened", item="ticket/1", source="customer", data={"topic": "login", "origin": "customer"})
    p.events.add("session.started", item=s, source="ergostat",
                 data={"role": "desk", "key": "login", "slot": "login", "by": "topic", "holds": [], "held": []})
    p.events.add("hold.assigned", item=s, source="ergostat",
                 data={"item": "ticket/1", "holds": ["ticket/1"], "held": ["ticket/1"], "since": time.time()})
    p.events.add("ergostat.resident.turn", item="ergostat.resident/desk", source="ergostat",
                 data={"run": "r1", "session": s, "key": "login", "items": ["ticket/1"], "started": time.time() - 30})
    p.events.add("ergostat.resident.turned", item="ergostat.resident/desk", source="ergostat",
                 data={"run": "r1", "session": s, "key": "login", "turns": 1, "cost_usd": 0.02, "ended": time.time() - 20})
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + "/agents/desk")
        row = pg.locator(f"[data-panel=sessions] tr[data-row='{s}']")
        row.wait_for(timeout=WAIT)
        assert settled(pg) == []
        pg.close()
        pg = opened(browser, url + f"/{s}")
        pg.wait_for_selector("[data-panel=holds] :text('ticket/1')", timeout=WAIT)
        # its box to say something to it (or, while no process runs it, the line saying a message waits)
        pg.wait_for_selector("[data-panel=transcript] textarea, [data-panel=transcript] [data-send-off]", timeout=WAIT)
        assert settled(pg) == []
        pg.close()
        pg = opened(browser, url + "/desk")          # (the model's own dashboard: its nav says Desk)
        pg.wait_for_selector(f"[data-panel] tr[data-row='{s}']", timeout=WAIT)
        assert "Nothing here" not in heading(pg) and settled(pg) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()


def test_saying_hello_to_a_resident_on_its_agent_page_shows_its_answer(browser, tmp_path, monkeypatch):
    """examples/resident-desk with nothing to do yet (no tickets, no session): hello typed in the agent page's box
    opens a session for the owner's words, and the stand-in's answer shows under the box and in the conversation,
    without a reload; then the same on that session's own page."""
    import shlex
    import sys

    from ergostat.spec.engine import Engine
    d = tmp_path / "resident-desk"
    shutil.copytree(ROOT / "examples" / "resident-desk", d, ignore=shutil.ignore_patterns("state"))
    (d / "sim" / "scenario.json").write_text("[]")
    rules = tmp_path / "rules.json"
    rules.write_text('{"reply": "hello, owner: nothing waits on me"}')
    monkeypatch.setenv("ERGOSTAT_CLAUDE", f"{shlex.quote(sys.executable)} {shlex.quote(str(ROOT / 'tests' / 'resident_fake_claude.py'))}")
    monkeypatch.setenv("FAKE_RULES", str(rules))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    p = Project(mdl.load(d))
    e = Engine(p, say=lambda *a, **k: None)
    e.start_all()
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + "/agents/desk")
        box = pg.locator("[data-panel=chat] [data-send] textarea")
        box.wait_for(timeout=WAIT)
        box.fill("hello")
        pg.locator("[data-panel=chat] [data-send] button", has_text="Send").click()
        # (drawn at once under *you*, then its turn, its answer under its name and rung: the page never reloaded)
        pg.wait_for_selector("[data-panel=chat] [data-pending] :text('hello')", timeout=WAIT)
        turn = pg.locator("[data-panel=chat] [data-turn]", has_text="hello, owner").last
        turn.wait_for(timeout=60_000)
        assert "ai agent" in turn.inner_text().lower()
        assert settled(pg) == []
        pg.close()
        s = [i for i in p.events.query(n=None, type="session.started") if (i["data"] or {}).get("role") == "desk"][0]["item"]
        pg = opened(browser, url + f"/{s}")
        box = pg.locator("[data-panel=transcript] [data-send] textarea")
        box.wait_for(timeout=WAIT)
        box.fill("hello again")
        pg.locator("[data-panel=transcript] [data-send] button", has_text="Send").click()
        pg.locator("[data-panel=transcript] [data-turn]", has_text="hello again").last.wait_for(timeout=60_000)
        pg.locator("[data-panel=transcript] [data-turn]", has_text="hello again").last.locator(
            ":text('hello, owner')").first.wait_for(timeout=60_000)
        assert settled(pg) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()
        e.close()


def test_saved_queries_are_in_the_nav_bar_as_dashboards_and_a_proposal_is_accepted(browser, tmp_path):
    """A query looked at is in the nav bar, its page a dashboard of its answer; a proposal waits under "proposed",
    accepted from its page into the nav bar; "Say…" records a remark to no one (ergostat/savedqueries.py)."""
    from ergostat import savedqueries as sq
    p = project_with_items(tmp_path / EXAMPLE)
    q = "all | materialization ticket | items | show id, state | as table"
    iid = sq.looked(p, {"source": "model", "text": q, "dwell": 30, "first": True, "kind": "table"})["id"]
    p.events.add(sq.NAMED_BY_AI, item=iid, source="namer", data={"name": "Tickets by state", "named_by": "namer"})
    texts = ["all | goals | show name, state | as table", q]
    pid = sq.layout_id("model", texts)
    p.events.add(sq.PROPOSED, item=pid, source="companion", data={
        "source": "model", "text": texts[0], "name": "Goals beside tickets", "why": "you looked at tickets",
        "proposed_by": "companion", "panels": [{"source": "model", "text": t} for t in texts]})
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + "/goals")
        link = pg.locator(f"#nav [data-saved-query='{iid}']")
        link.wait_for(timeout=WAIT)
        assert link.inner_text() == "Tickets by state"
        link.click()
        pg.wait_for_selector("#main h1:has-text('Tickets by state')", timeout=WAIT)
        pg.wait_for_selector("text=named by namer", timeout=WAIT)
        pg.wait_for_selector(".panel-grid td:has-text('ticket/1')", timeout=WAIT)
        pg.locator(".nav-proposed .menu-btn").click()
        pg.locator(f"[data-proposal='{pid}'] a").click()
        pg.wait_for_selector("#main h1:has-text('Goals beside tickets')", timeout=WAIT)
        pg.locator("#main .page-actions button", has_text="Accept").click()
        pg.locator(f"#nav [data-saved-query='{pid}']").wait_for(timeout=WAIT)
        assert pg.locator(".nav-proposed").count() == 0
        pg.locator(".remark .menu-btn").click()
        pg.fill("#remark-text", "tickets matter more this week")
        pg.locator(".remark button", has_text="Say it").click()
        pg.wait_for_selector("text=No agent is asked it", timeout=WAIT)
        assert settled(pg) == []
        pg.close()
    finally:
        server.shutdown()
        server.server_close()
    assert sq.one(p, pid)["state"] == "saved" and sq.one(p, pid)["pinned"]
    assert p.events.query(n=1, type=sq.SAID)[0]["data"]["text"] == "tickets matter more this week"


@pytest.mark.parametrize("page,query", [("since", "$system | since 1h | happened"), ("progress", "$system | progress"),
                                        ("forecast", "$system | forecast"),
                                        ("focus", "$system | focus on ($system | goals stuck, correcting)")])
def test_a_removed_perspective_page_opens_the_query_page_on_its_step(browser, site, page, query):
    """The Since, Progress, Forecast and Focus pages were removed (the owner, 2026-12-06: "i was asking to use these as
    guidance in developing the Query system"): not in the nav bar, and their old addresses open the Query page on the
    model query's step each drew, answered there."""
    pg = opened(browser, site + "/" + page)
    pg.wait_for_url("**/query?**", timeout=WAIT)
    assert parse_qs(urlparse(pg.url).query)["q"] == [query]
    pg.wait_for_function("(q) => document.querySelector('#main')?.innerText.includes(q)", arg=query,
                         timeout=WAIT)                                     # the step's query, in the box, asked
    if page == "focus":          # (a narrowing step: a slice, its sections said, here none of them stuck)
        pg.wait_for_function("() => /\\d+ parts? of \\d+/.test(document.querySelector('#main')?.innerText || '')",
                             timeout=WAIT)
    else:                        # (a perspective's rows: its own questions drawn, each a panel)
        pg.locator("article.panel >> visible=true").first.wait_for(timeout=WAIT)
    assert pg.locator("#nav a", has_text=page.capitalize()).count() == 0
    assert settled(pg) == []
    pg.close()


@pytest.mark.parametrize("path", ["/", "/query"])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_a_page_resized_through_widths_draws_with_no_page_error(browser, site, path, scheme):
    """The solver lays a page out again as its width changes, with explain's margin notes on (the owner, 2026-12-06:
    a resize read a panel's note for a panel the new layout no longer had). Through desktop, tablet and phone widths
    and back, in light and dark, the page draws with no page error."""
    pg = browser.new_page(viewport={"width": 1400, "height": 900})
    pg.add_init_script("localStorage.setItem('ergostat.explain', 'on')")
    pg.errs = []
    pg.on("pageerror", lambda e: pg.errs.append(f"page error: {e}"))
    pg.emulate_media(color_scheme=scheme)
    pg.goto(site + path, wait_until="load")
    pg.locator("#main").first.wait_for(timeout=WAIT)
    settled(pg, 1500)
    for w in (1280, 1024, 768, 600, 390, 320, 900, 1400):
        pg.set_viewport_size({"width": w, "height": 900})
        pg.wait_for_timeout(300)
    assert settled(pg) == []
    pg.close()


@pytest.mark.parametrize("path", ["/overview", "/diagrams", "/inbox", "/goals",
                                  "/agents", "/ticket", "/ticket/1", "/goals/inbox-short", "/agents/worker",
                                  "/query?source=events", "/query?q=all"])
def test_every_page_is_laid_out_by_the_solver(browser, site, path):
    """No page is laid out by hand (the owner, 2026-12-06: "i think we should just always use the solver"): each route
    draws its panels through the page solver (a dashboard's `.dash-solved`, the Query page's slice view solved too), and
    no grid of the YAML's own is drawn outside editing."""
    pg = opened(browser, site + path)
    pg.locator(".dash-solved").first.wait_for(timeout=WAIT)
    assert pg.locator("article.panel").count() >= 1
    assert pg.locator(".dash-arrange:not(.dash-solved):not([data-solving])").count() == 0
    assert settled(pg) == []
    pg.close()


@pytest.mark.parametrize("height", [520, 900])
def test_the_explain_overlay_numbers_only_what_is_on_the_first_screen(browser, site, height):
    """The explain overlay's gaze path (the owner, 2026-12-06: "the panel for 1 crosses below the fold so it's
    impossible for the user to look at that first"): the fold is drawn where the window's first screen ends, and every
    numbered stop is above it, on a short window and a tall one."""
    pg = browser.new_page(viewport={"width": 1280, "height": height})
    pg.add_init_script("localStorage.setItem('ergostat.explain', 'on')")
    pg.errs = []
    pg.on("pageerror", lambda e: pg.errs.append(f"page error: {e}"))
    pg.goto(site + "/", wait_until="load")
    pg.locator(".xo-below").first.wait_for(state="attached", timeout=WAIT)
    settled(pg, 1500)
    got = pg.evaluate("""() => {
      const below = document.querySelector('.xo-below'), layer = below.parentElement.getBoundingClientRect();
      const fold = +below.dataset.fold;
      const host = below.closest('.explain-host').getBoundingClientRect();
      return { fold, expect: Math.max(0, innerHeight - (host.top + scrollY)),
        stops: [...document.querySelectorAll('.xo-path circle')].map((c) => +c.getAttribute('cy')), layerTop: layer.top - host.top };
    }""")
    assert abs(got["fold"] - got["expect"]) <= 1
    assert all(cy < got["fold"] for cy in got["stops"]), got
    assert "one screen" in pg.locator(".xo-summary").inner_text() or pg.locator(".xo-summary-handle").count()
    # (a panel wholly below the fold says it is seen only after scrolling, with its chance of coming into view)
    below = pg.evaluate("""(fold) => [...document.querySelectorAll('.xo-box')].filter((b) => b.offsetTop >= fold).map((b) => b.textContent)""", got["fold"])
    assert all("seen only after scrolling (probability" in t for t in below), below
    if height == 520:
        assert below
    assert settled(pg) == []
    pg.close()


def test_the_explain_overlay_reads_elements_not_panels(browser, site):
    """The owner, 2026-12-06: "The eye tracking seems to only look at entire panels. It should look inside the panels."
    With explain on, the overlay's heat and numbered gaze path are on the panels' measured elements (a title, a number,
    a cell, a line), every stop on the first screen, and the summary says what the element models' check found."""
    pg = browser.new_page(viewport={"width": 1280, "height": 800})
    pg.add_init_script("localStorage.setItem('ergostat.explain', 'on')")
    pg.errs = []
    pg.on("pageerror", lambda e: pg.errs.append(f"page error: {e}"))
    pg.goto(site + "/", wait_until="load")
    pg.locator(".xo-path g[data-el]").first.wait_for(state="attached", timeout=WAIT)
    settled(pg, 1500)
    got = pg.evaluate("""() => {
      const fold = +document.querySelector('.xo-below').dataset.fold;
      const stops = [...document.querySelectorAll('.xo-path g[data-el]')].map((g) => ({ id: g.dataset.el, cy: +g.querySelector('circle').getAttribute('cy') }));
      return { fold, stops, heat: document.querySelectorAll('.xo-el').length, panelHeat: [...document.querySelectorAll('.xo-box')].filter((b) => b.style.getPropertyValue('--xo-heat')).length };
    }""")
    assert len(got["stops"]) >= 2, got
    assert all("|" in s["id"] and s["cy"] < got["fold"] for s in got["stops"]), got
    assert len({s["id"] for s in got["stops"]}) == len(got["stops"])
    assert got["heat"] >= 2 and got["panelHeat"] == 0
    assert "only ties salience plus reading order" in pg.locator(".xo-summary").inner_text()
    assert settled(pg) == []
    pg.close()
