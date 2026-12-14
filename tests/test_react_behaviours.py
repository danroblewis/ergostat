"""The panels' behaviours on the page (the component sheets' vocabulary, approved 2026-11-29): a row clicked sets the
dashboard's variable and the panels reading it ask again with its value (B2), a second click lets it go; a panel
repeated by a query is drawn once per row (B9) and by a variable once per value; a drag across a time axis sets the
page's window (B4); the variable's choice is in the top row and the address, so a link reproduces it."""

from __future__ import annotations

import base64
import json
from urllib.parse import parse_qs, urlparse

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.spec import read
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

BOARD = """
dashboards:
  used:
    title: Behaviours
    variables:
      chosen: {values: none, default: none}
      state: {values: {sql: "select distinct state from item_list where materialization = 'ticket' order by state"},
              default: all, title: State}
    panels:
      - panel: table
        title: Tickets
        query: {sql: "select id, state from item_list where materialization = 'ticket' order by id"}
        on: {click: {set: chosen, from: id}}
      - panel: table
        title: The one chosen
        query: {sql: "select id, state from item_list where id = :chosen"}
        draw: {empty: Nothing chosen.}
      - {panel: log, title: Its events, query: {events: "key == $chosen"}}
      - panel: stat
        title: Each
        query: {sql: "select :row as id, 1 as n"}
        draw: {value: n, label: id}
        repeat: {by: {sql: "select id from item_list where materialization = 'ticket' order by id"}}
      - panel: table
        title: In state
        query: {sql: "select count(*) as n from item_list where materialization = 'ticket' and state = :row"}
        repeat: $state
      - panel: spans
        title: Its states
        query: {preset: item-state-timeline, item: ticket/3}
        on: {drag: window}
        axis: share
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("behaviours") / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    assert [x for x in read(p.model.path)[1] if x.level == "error"] == []
    p = Project(mdl.load(p.model.path.parent))
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def asked_vars(urls: list[str]) -> list[dict]:
    """Each /api/query asked: the vars of each of its queries."""
    out = []
    for u in urls:
        q = parse_qs(urlparse(u).query).get("q")
        if q and "/api/query?" in u:
            body = json.loads(base64.urlsafe_b64decode(q[0] + "=" * (-len(q[0]) % 4)))
            out += [x.get("vars") for x in body.get("queries", []) if x.get("vars")]
    return out


def panel(pg, title: str):
    return pg.locator(f"article.panel[aria-label='{title}']")


def test_a_row_clicked_sets_the_variable_and_the_panels_reading_it_ask_again(browser, site):
    pg = opened(browser, site + "/used")
    urls: list[str] = []
    pg.on("request", lambda r: urls.append(r.url))
    tickets = panel(pg, "Tickets")
    tickets.locator("tr[data-row='ticket/2']").wait_for(timeout=WAIT)
    assert "Nothing chosen." in panel(pg, "The one chosen").inner_text()
    tickets.locator("tr[data-row='ticket/2'] td").first.click()
    pg.wait_for_url("**var-chosen=ticket%2F2**", timeout=WAIT)                    # kept in the address
    panel(pg, "The one chosen").locator("tr[data-row='ticket/2']").wait_for(timeout=WAIT)
    assert {"chosen": ["ticket/2"]} in asked_vars(urls)                         # asked again, the value sent as vars
    assert tickets.locator("tr.is-picked").get_attribute("data-row") == "ticket/2"      # drawn as chosen
    assert tickets.locator("tr.is-picked").count() == 1
    panel(pg, "Its events").locator("table tbody tr").first.wait_for(timeout=WAIT)   # the log of it, $chosen bound
    assert any("vars=" in u and "chosen" in u for u in urls if "/api/events?" in u)
    tickets.locator("tr[data-row='ticket/2'] td").first.click()                  # again: let go
    panel(pg, "The one chosen").get_by_text("Nothing chosen.").wait_for(timeout=WAIT)
    assert "var-chosen" not in pg.url and tickets.locator("tr.is-picked").count() == 0
    assert settled(pg) == []
    pg.close()
    pg = opened(browser, site + "/used?var-chosen=ticket%2F3")                     # a link reproduces it
    panel(pg, "The one chosen").locator("tr[data-row='ticket/3']").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_back_undoes_a_choice_a_panel_reads(browser, site):
    """A choice some panel reads is a step of the page's history: Back undoes it (the design panel, round 3)."""
    pg = opened(browser, site + "/used")
    tickets = panel(pg, "Tickets")
    tickets.locator("tr[data-row='ticket/2']").wait_for(timeout=WAIT)
    tickets.locator("tr[data-row='ticket/2'] td").first.click()
    pg.wait_for_url("**var-chosen=ticket%2F2**", timeout=WAIT)
    tickets.locator("tr[data-row='ticket/3'] td").first.click()
    pg.wait_for_url("**var-chosen=ticket%2F3**", timeout=WAIT)
    pg.go_back()                                                                  # Back: the choice before
    pg.wait_for_url("**var-chosen=ticket%2F2**", timeout=WAIT)
    panel(pg, "The one chosen").locator("tr[data-row='ticket/2']").wait_for(timeout=WAIT)
    pg.go_back()                                                                  # and again: none chosen
    panel(pg, "The one chosen").get_by_text("Nothing chosen.").wait_for(timeout=WAIT)
    assert "var-chosen" not in pg.url and pg.url.endswith("/used")
    assert settled(pg) == []
    pg.close()


def test_a_panel_repeated_by_a_query_or_a_variable_is_drawn_once_per_row(browser, site):
    pg = opened(browser, site + "/used")
    pg.locator("article.panel[aria-label='Each: ticket/3']").wait_for(timeout=WAIT)
    assert pg.locator("article.panel[aria-label^='Each: ']").count() == 3
    assert "ticket/1" in panel(pg, "Each: ticket/1").inner_text()             # its $row bound into its query
    pg.locator("article.panel[aria-label^='In state: ']").first.wait_for(timeout=WAIT)
    states = pg.locator("article.panel[aria-label^='In state: ']").count()
    assert states >= 2                                                           # all: one a state
    choice = pg.locator("select[data-variable=state]")                          # the top row's choice
    choice.select_option("done")
    pg.wait_for_url("**var-state=done**", timeout=WAIT)
    pg.wait_for_function("document.querySelectorAll(\"article.panel[aria-label^='In state: ']\").length === 1", timeout=WAIT)
    panel(pg, "In state: done").locator("td[data-col=n]").wait_for(timeout=WAIT)
    assert panel(pg, "In state: done").locator("td[data-col=n]").inner_text() == "1"
    assert settled(pg) == []
    pg.close()


def test_a_drag_across_time_sets_the_page_s_window(browser, site):
    pg = opened(browser, site + "/used")
    band = panel(pg, "Its states").locator(".item-timeline-band[data-brush]")
    band.wait_for(timeout=WAIT)
    settled(pg)                     # the panels above as tall as what they say (sized to it): measured once they have
    band.scroll_into_view_if_needed()
    box = band.bounding_box()
    y = box["y"] + box["height"] / 2
    pg.mouse.move(box["x"] + box["width"] * 0.2, y)
    pg.locator("[data-crosshair]").wait_for(timeout=WAIT)                       # the shared axis's hovered time
    pg.mouse.down()
    pg.mouse.move(box["x"] + box["width"] * 0.5, y, steps=5)
    pg.locator("[data-brushing]").wait_for(timeout=WAIT)
    pg.mouse.move(box["x"] + box["width"] * 0.8, y, steps=5)
    pg.mouse.up()
    pg.wait_for_url("**window=*s**", timeout=WAIT)
    w = parse_qs(urlparse(pg.url).query)["window"][0]
    assert w.endswith("s") and int(w[:-1]) >= 60
    assert settled(pg) == []
    pg.close()
