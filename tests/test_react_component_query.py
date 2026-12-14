"""A component's query in the panel editor (the Design Bible 5.4 step 3): every component kind's `query:` is edited in
the form, as a diagram's model query is: a source (the model query first, SQL, PromQL, events) and its text in that
source's editor, the answer's shape and first rows beneath it, saved into the model's YAML. And changing a panel's
kind keeps its query and the `draw:` options the new kind takes, the rest given back on changing back."""

from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

import pytest
import yaml

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, open_slice_more, opened, unfold_more  # noqa: F401  (browser: the module's fixture)

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ROOT = Path(__file__).resolve().parent
BOARD = """
dashboards:
  pics:
    title: Pictures
    panels:
      - panel: document
        title: A note
        draw: {text: Here.}
"""
STATES = "chirp | materialization task | states | as table"


@pytest.fixture
def site(tmp_path):
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    (d / "ergostat.yaml").write_text((d / "ergostat.yaml").read_text() + BOARD)
    p = Project(mdl.load(d))
    for n, states in ((1, ("arrived", "started")), (2, ("arrived",)), (3, ("arrived", "started", "stopped"))):
        for s in states:
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n})
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def added(pg, kind: str, title: str):
    """The editor, adding a panel of this kind on the dashboard being edited."""
    pg.get_by_role("button", name="Add panel").click()
    editor = pg.locator("[aria-label='Edit panel']")
    editor.wait_for(timeout=WAIT)
    editor.get_by_label("Kind of panel").select_option(kind)
    editor.locator("[data-testid=pe-query]").wait_for(timeout=WAIT)          # (once /api/panel-kinds has answered)
    editor.get_by_label("Title").fill(title)
    return editor


def typed(editor, text: str):
    """Text typed into the query's editor (CodeMirror, or its plain box until it loads)."""
    box = editor.locator("[data-testid=pe-query] .cm-content, [data-testid=pe-query] textarea.qe-fallback").first
    box.click()
    box.press("ControlOrMeta+a")
    box.press("Delete")
    box.type(text, delay=2)


def saved(pg, p):
    pg.locator("button[data-save=one]").click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(state="detached", timeout=WAIT)
    unfold_more(pg)                                    # (the page solved again: each panel on it, or folded)
    return {x.get("title"): x for x in yaml.safe_load(p.model.path.read_text())["dashboards"]["pics"]["panels"]}


def greyed(kinds, kind: str) -> bool:
    """Whether the kind select greys this kind (its option disabled: it cannot draw the answer)."""
    return kinds.locator(f"option[value='{kind}']").evaluate("(o) => o.disabled")


def editing(browser, url):
    pg = opened(browser, url + "/pics")
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)
    return pg


def test_a_bars_panel_s_model_query_is_written_in_the_form_its_shape_shown_and_saved(browser, site):
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "bars", "Stays")
    assert editor.get_by_label("Query source").input_value() == "model"          # the model query first
    assert editor.get_by_role("button", name="Save panel").is_disabled()        # (no query yet: a bars panel needs one)
    typed(editor, STATES)
    meta = editor.locator("[data-testid=pe-query] [data-testid=mq-meta]")
    meta.wait_for(timeout=WAIT)
    assert meta.inner_text().startswith("table · 3 rows")                       # its shape and size
    rows = editor.locator("table[aria-label='Its first rows']")
    assert rows.locator("th").first.inner_text() == "state" and rows.locator("tbody tr").count() == 3
    editor.locator("[data-draw=value] select").select_option("arrivals")
    editor.locator("[aria-label='The panel as it will draw'] table.stays tbody tr[data-state=pending] .stay-p50").wait_for(state="attached", timeout=WAIT)
    assert editor.locator("[data-testid=pe-kind-needs]").count() == 0           # a table: what bars draw
    editor.get_by_role("button", name="Save panel").click()
    pg.locator(".panel[aria-label='Stays'] table.stays tbody tr").first.wait_for(timeout=WAIT)
    got = saved(pg, p)["Stays"]
    assert got["panel"] == "bars" and got["query"] == {"model": STATES} and got["draw"] == {"value": "arrivals"}
    pg.close()


def test_a_table_panel_s_sql_query_is_written_in_the_form_and_saved(browser, site):
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "table", "Counts")
    editor.get_by_label("Query source").select_option("sql")
    sql = "select state, count(*) as n from item_list group by state order by state"
    typed(editor, sql)
    meta = editor.locator("[data-testid=pe-query] [data-testid=mq-meta]")
    meta.wait_for(timeout=WAIT)
    pg.wait_for_function("() => /^table · \\d+ rows?/.test(document.querySelector(\"[data-testid=pe-query] "
                         "[data-testid=mq-meta]\")?.textContent || '')", timeout=WAIT)
    assert editor.locator("table[aria-label='Its first rows'] th").all_inner_texts() == ["state", "n"]
    editor.locator("[aria-label='The panel as it will draw'] table tbody tr").first.wait_for(timeout=WAIT)
    editor.get_by_role("button", name="Save panel").click()
    pg.locator(".panel[aria-label='Counts'] table tbody tr").first.wait_for(timeout=WAIT)
    got = saved(pg, p)["Counts"]
    assert got["panel"] == "table" and got["query"] == {"sql": sql}
    pg.close()


def test_changing_kind_keeps_the_query_and_changing_back_gives_back_the_options(browser, site):
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "bars", "Stays")
    typed(editor, STATES)
    editor.locator("[data-testid=pe-query] [data-testid=mq-meta]").wait_for(timeout=WAIT)
    editor.locator("[data-draw=value] select").select_option("arrivals")
    preview = editor.locator("[aria-label='The panel as it will draw']")
    preview.locator("table.stays tbody tr").first.wait_for(timeout=WAIT)

    editor.get_by_label("Kind of panel").select_option("table")                 # its query kept: its rows at once
    preview.locator("table.general-table tbody tr, table tbody tr").first.wait_for(timeout=WAIT)
    assert STATES in editor.locator("[data-testid=pe-query]").inner_text()
    assert editor.locator("[data-draw=value]").count() == 0

    # a component that cannot draw it is greyed in the kind select, with what it needs (the Bible 5.4): a time chart
    # needs a time column, a frequency plot a response; a table of states and numbers is drawn by every general one
    kinds = editor.get_by_label("Kind of panel")
    time_chart = kinds.locator("option[value='time-chart']")
    pg.wait_for_function("(o) => o.disabled", arg=time_chart.element_handle(), timeout=WAIT)
    assert "needs a time column" in time_chart.inner_text() and "select ... as time" in time_chart.get_attribute("title")
    assert greyed(kinds, "frequency") and not greyed(kinds, "xy")

    editor.get_by_label("Kind of panel").select_option("bars")                  # back: the bars' value given back
    preview.locator("table.stays tbody tr[data-state=pending] .stay-p50").wait_for(state="attached", timeout=WAIT)
    assert editor.locator("[data-draw=value] select").input_value() == "arrivals"
    assert STATES in editor.locator("[data-testid=pe-query]").inner_text()
    editor.get_by_role("button", name="Save panel").click()
    got = saved(pg, p)["Stays"]
    assert got["panel"] == "bars" and got["query"] == {"model": STATES} and got["draw"] == {"value": "arrivals"}
    pg.close()


# ---- the pivot rule (D9, for the owner's review): every general component draws a table answer by its defaults

SPREAD = ("select state, min(first) as first, count(*) as n from item_list where materialization = 'task' group by state "
          "order by first")
DRAWS = {   # each general kind: what in the preview says it drew
    "stat": ".panel-stat-num", "bars": "table.stays tbody tr",
    "time-chart": ".time-chart svg .tc-bar, .time-chart svg .tc-line, .time-chart svg .tc-dot",
    "xy": "figure.plot-form[data-form=scatter]", "distribution": "figure.plot-form[data-form=histogram]",
    "heatmap": "figure.plot-form[data-form=heatmap]", "document": ".panel-body", "table": "table tbody tr",
}


def test_a_panels_kind_changed_across_every_general_kind_keeps_its_query_and_draws(browser, site):
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "table", "Spread")
    editor.get_by_label("Query source").select_option("sql")
    typed(editor, SPREAD)
    preview = editor.locator("[aria-label='The panel as it will draw']")
    preview.locator("table tbody tr").first.wait_for(timeout=WAIT)
    kinds = editor.get_by_label("Kind of panel")
    for kind, drew in DRAWS.items():
        kinds.select_option(kind)
        preview.locator(drew).first.wait_for(state="attached", timeout=WAIT)
        assert SPREAD in editor.locator("[data-testid=pe-query]").inner_text(), kind
        assert editor.locator("[data-testid=pe-kind-needs]").count() == 0, kind
        assert preview.locator("[data-testid=panel-mismatch]").count() == 0, kind
        if kind in ("bars", "time-chart", "xy", "distribution", "heatmap", "stat"):     # what it assumed, said quietly
            said = preview.locator("[data-assumed]")
            said.wait_for(timeout=WAIT)
            assert ":" in said.inner_text(), kind

    kinds.select_option("bars")
    said = preview.locator("[data-assumed]")
    said.wait_for(timeout=WAIT)
    assert said.inner_text() == "category: state; measures: n", said.inner_text()
    # the special ones say what they need instead: greyed, never drawn wrong
    for kind in ("frequency", "candlestick", "graph", "log", "transcript"):
        assert greyed(kinds, kind), kind
    editor.get_by_role("button", name="Save panel").click()
    got = saved(pg, p)["Spread"]
    assert got["panel"] == "bars" and got["query"] == {"sql": SPREAD} and "draw" not in got
    # on the dashboard it draws by the same defaults, unsaid
    pg.locator(".panel[aria-label='Spread'] table.stays tbody tr").first.wait_for(timeout=WAIT)
    assert pg.locator(".panel[aria-label='Spread'] [data-assumed]").count() == 0
    pg.close()


# ---- the editor's kinds, its first rows, a family's forms, a time axis, and what the old families had

def test_the_kind_select_says_each_kind_by_its_label_under_its_heading_and_no_old_kinds(browser, site):
    """Each kind said by its label alone (never "bars: Bars"), under its heading: General, Diagrams, Charts, Others,
    and no "Old kinds, being replaced": every old kind is deleted (round 7), so that heading, drawn only over kinds
    not named under the others, is not drawn."""
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "table", "Spread")
    kinds = editor.get_by_label("Kind of panel")
    assert kinds.locator("optgroup").evaluate_all("gs => gs.map(g => g.label)") == [
        "General", "Diagrams", "Charts", "Others"]
    of = lambda g: kinds.locator(f"optgroup[label='{g}'] option").evaluate_all("os => os.map(o => o.value)")  # noqa: E731
    assert of("General") == ["table", "stat", "bars", "time-chart", "spans", "graph", "log", "document"]
    assert of("Diagrams") == ["diagram"]
    assert of("Charts") == ["xy", "frequency", "distribution", "heatmap", "candlestick"]
    assert of("Others") == ["decisions", "transcript", "page-query"]      # (the page's query: a prototype, 2026-12-05)
    assert of("Old kinds, being replaced") == []
    said = dict(kinds.locator("option").evaluate_all("os => os.map(o => [o.value, o.textContent])"))
    assert said["bars"] == "Bars" and said["table"] == "Table"
    assert not [k for k, t in said.items() if t.startswith(f"{k}:")], said
    pg.close()


def test_the_first_rows_say_a_time_as_a_time_and_spans_and_decisions_are_greyed_with_what_they_need(browser, site):
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "table", "Spread")
    editor.get_by_label("Query source").select_option("sql")
    typed(editor, SPREAD)
    rows = editor.locator("table[aria-label='Its first rows']")
    rows.locator("tbody tr").first.wait_for(timeout=WAIT)
    first = rows.locator("tbody tr td:nth-child(2)").first.inner_text()
    assert re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", first), first           # never 1796064305.00989
    kinds = editor.get_by_label("Kind of panel")
    spans = kinds.locator("option[value='spans']")
    spans_off = "(on) => document.querySelector(\"[aria-label='Kind of panel'] option[value=spans]\")?.disabled === on"
    pg.wait_for_function(spans_off, arg=True, timeout=WAIT)        # (by its selector: an option re-drawn is a new node)
    assert "needs an item and a start and end" in spans.inner_text()
    assert greyed(kinds, "decisions") and "needs an actions profile" in kinds.locator("option[value='decisions']").inner_text()
    # a table of a lane, a start and an end: spans draw it (decisions still not)
    typed(editor, "select state as lane, first as start, last as \"end\" from item_list where materialization = 'task'")
    pg.wait_for_function(spans_off, arg=False, timeout=WAIT)
    assert greyed(kinds, "decisions")
    pg.close()


def test_an_xy_shows_only_its_chosen_forms_options_and_a_time_axis_of_close_times_has_ticks(browser, site):
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "table", "Spread")
    editor.get_by_label("Query source").select_option("sql")
    typed(editor, SPREAD)
    preview = editor.locator("[aria-label='The panel as it will draw']")
    preview.locator("table tbody tr").first.wait_for(timeout=WAIT)
    kinds = editor.get_by_label("Kind of panel")
    kinds.select_option("xy")
    preview.locator("figure.plot-form").wait_for(timeout=WAIT)
    count = lambda k: editor.locator(f"[data-draw={k}]").count()  # noqa: E731
    assert count("size") == 1 and count("trend") == 1 and count("direction") == 0 and count("style") == 0   # a scatter's
    assert count("x") == 1 and count("unit") == 1                                                           # every form's
    editor.locator("[data-draw=form] select").select_option("phase")
    editor.locator("[data-draw=direction]").wait_for(timeout=WAIT)
    assert count("size") == 0 and count("style") == 0 and count("fade") == 1
    editor.locator("[data-draw=form] select").select_option("line")
    editor.locator("[data-draw=style]").wait_for(timeout=WAIT)
    assert count("direction") == 0 and count("size") == 0
    # a time chart of times a millisecond apart: its axis's ticks each their own words, never five of 10:56
    kinds.select_option("time-chart")
    ticks = preview.locator(".tc-xaxis span")
    ticks.first.wait_for(timeout=WAIT)
    words = ticks.all_inner_texts()
    assert len(words) >= 2 and len(set(words)) == len(words), words
    pg.close()


def test_a_stat_draws_its_spark_and_a_sortable_table_of_sql_sorts_by_a_heading(browser, site):
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "stat", "Sparked")
    editor.get_by_label("Query source").select_option("sql")
    typed(editor, "select 'arrivals' as label, 3 as value, '[1, 4, 2, 3]' as spark")
    editor.locator("[aria-label='The panel as it will draw'] .panel-stat-num").wait_for(timeout=WAIT)
    editor.locator("[data-draw=spark] select").select_option("spark")
    editor.locator("[aria-label='The panel as it will draw'] .panel-stat [data-spark] svg.cell-spark").wait_for(timeout=WAIT)
    editor.get_by_role("button", name="Save panel").click()
    pg.locator(".panel[aria-label='Sparked'] .panel-stat svg.cell-spark").wait_for(timeout=WAIT)

    editor = added(pg, "table", "Sorted")
    editor.get_by_label("Query source").select_option("sql")
    typed(editor, "select state, count(*) as n from item_list where materialization = 'task' group by state order by state")
    editor.locator("[aria-label='The panel as it will draw'] table tbody tr").first.wait_for(timeout=WAIT)
    editor.locator("[data-draw=sortable] input").check()
    editor.get_by_role("button", name="Save panel").click()
    got = saved(pg, p)
    assert got["Sparked"]["draw"] == {"spark": "spark"} and got["Sorted"]["draw"] == {"sortable": True}
    table = pg.locator(".panel[aria-label='Sorted'] table")
    table.locator("tbody tr").first.wait_for(timeout=WAIT)
    states = lambda: table.locator("tbody tr td:first-child").all_inner_texts()  # noqa: E731
    assert states() == sorted(states())
    table.locator("th button.th-sort[title='Sort by state']").click()
    table.locator("th button.th-sort[title='Sort by state']").click()                   # (again: descending)
    pg.wait_for_function("() => document.querySelector(\".panel[aria-label='Sorted'] th[aria-sort]\")"
                         "?.getAttribute('aria-sort') === 'descending'", timeout=WAIT)
    assert states() == sorted(states(), reverse=True), states()
    pg.close()


# ---- usersim3 (first-timer, SRE, morning): a preset to start from, a series' bars reduced, a diagram that cannot draw
#      the query said and never waited on, a new dashboard at its own address and its name's Save said

SERIES = "chirp | materialization task | states | show items | as series"
INBOX = "all | inbox | where state = waiting | sort asked | as decisions"     # presets.yaml's inbox-decisions


def test_a_preset_is_offered_as_a_start_and_written_out_as_its_query(browser, site):
    """The Source select offers every preset ("Start from a preset", the Bible's 5.4 step 2): choosing one makes the
    panel the preset's kind, title and drawing, its query written out (D5: nothing linked)."""
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "table", "")
    editor.get_by_label("Query source").select_option("start-from:inbox-decisions")
    pg.wait_for_function("() => document.querySelector(\"[aria-label='Edit panel'] [aria-label='Kind of panel']\")"
                         "?.value === 'decisions'", timeout=WAIT)
    assert editor.get_by_label("Title").input_value() == "Waiting for you"
    assert editor.get_by_label("Query source").input_value() == "model"         # a model query since 700634c11
    assert INBOX in editor.locator("[data-testid=pe-query]").inner_text()
    editor.get_by_role("button", name="Save panel").click()
    got = saved(pg, p)["Waiting for you"]
    assert got["panel"] == "decisions" and got["query"] == {"model": INBOX}
    assert got["draw"]["answer"] == "inbox"
    pg.close()


def test_bars_of_values_over_time_reduce_each_series_and_a_diagram_says_it_cannot_draw_them(browser, site):
    p, url = site
    for i in range(3):                                        # a source's events: a series of counts (events per source)
        p.events.add("feed.saw", source="ec2-feed", data={"i": i}, at=time.time() - 900 + 60 * i)
    pg = editing(browser, url)
    editor = added(pg, "bars", "Per state")
    typed(editor, "chirp | where kind = block | events | as series")
    preview = editor.locator("[aria-label='The panel as it will draw']")
    preview.locator("[data-assumed]").wait_for(timeout=WAIT)
    assert "reduce" in preview.locator("[data-assumed]").inner_text()           # its last, and how to ask for another
    editor.locator("[data-draw=reduce] select").select_option("max")
    preview.locator("table.stays th", has_text="max").first.wait_for(timeout=WAIT)

    kinds = editor.get_by_label("Kind of panel")                               # a diagram: greyed, with what it needs
    diagram = kinds.locator("option[value='diagram']")
    assert diagram.evaluate("(o) => o.disabled") and "as dynamics, control or process" in diagram.inner_text()
    editor.get_by_role("button", name="Save panel").click()
    assert saved(pg, p)["Per state"]["draw"] == {"reduce": "max"}
    pg.close()


def test_a_diagram_of_another_shape_says_what_it_needs_and_never_waits(browser, tmp_path):
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    (d / "ergostat.yaml").write_text((d / "ergostat.yaml").read_text() + BOARD + f"""
      - panel: diagram
        title: Not a view
        query: {{model: "{SERIES}"}}
""")
    server, url = web.serve(Project(mdl.load(d)), 0)
    try:
        pg = opened(browser, url + "/pics")
        box = pg.locator(".panel[aria-label='Not a view']")
        box.get_by_text("A diagram needs a model query as dynamics, control or process").wait_for(timeout=WAIT)
        assert box.get_by_text("Loading…").count() == 0
        pg.close()
    finally:
        server.shutdown()
        server.server_close()


def test_a_new_dashboard_is_at_its_own_address_and_its_save_says_why_it_waits(browser, site):
    p, url = site
    pg = opened(browser, url + "/pics")
    pg.get_by_label("New dashboard").click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)
    assert pg.url.endswith("/?new=dashboard"), pg.url
    assert pg.locator("#nav a.on").count() == 0                                 # no tab is the new dashboard
    why = pg.locator("[data-testid=why-not-saved]")
    assert why.inner_text() == "Add a panel to save it."
    editor = added(pg, "bars", "Words")
    typed(editor, STATES)
    editor.locator("[aria-label='The panel as it will draw'] table.stays tbody tr").first.wait_for(timeout=WAIT)
    editor.get_by_role("button", name="Save panel").click()
    assert "Name it to save it" in why.inner_text()
    pg.get_by_label("Its name").fill("/my-events")                             # the placeholder's /NAME: taken as NAME
    assert pg.get_by_label("Its name").input_value() == "my-events"
    assert why.count() == 0 and pg.locator("button[data-save=one]").is_enabled()
    pg.get_by_label("Its name").fill("9 lives")
    assert "starts with a letter" in why.inner_text()
    pg.close()


def test_a_bare_slice_is_previewed_whole_and_save_needs_its_as(browser, site):
    """Story 11 (the model algebra's 12.5): the panel editor previews a query that ends in a slice with no `as` as the
    Query page draws it, the whole slice section by section; Save waits for the `as`, which a section's heading sets."""
    p, url = site
    pg = editing(browser, url)
    editor = added(pg, "table", "Whole")
    typed(editor, "all")
    preview = editor.locator("[aria-label='The panel as it will draw']")
    preview.get_by_test_id("slice-view").wait_for(timeout=WAIT)
    save = editor.get_by_role("button", name="Save panel")
    pg.wait_for_function("() => [...document.querySelectorAll('button')].find(b => b.textContent === 'Save panel')?.disabled",
                         timeout=WAIT)
    assert "one rendering" in (save.get_attribute("title") or "")
    open_slice_more(pg)                                # (the parts: laid out, or under "More in this slice")
    head = preview.locator(".slice-section[data-section='parts'] [data-testid='slice-heading']")
    head.wait_for(timeout=WAIT)
    head.click()
    pg.wait_for_function("() => ![...document.querySelectorAll('button')].find(b => b.textContent === 'Save panel')?.disabled",
                         timeout=WAIT)
    assert preview.get_by_test_id("slice-view").count() == 0
    save.click()
    pg.locator(".panel[aria-label='Whole']").wait_for(timeout=WAIT)
    assert saved(pg, p)["Whole"]["query"] == {"model": "all | as table"}
    pg.close()
