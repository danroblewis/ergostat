"""The Time chart (C3) and the Spans (C5) as the Story 1 designs v1, v2 and v3 draw them (the component sheets
K-TimeChart and K-Spans): levels and rates in panes of their own headed with their units, a setpoint dashed, marks
labelled with the change across them, a value off the scale cut and named, the legend at the lines' ends; a control
chart's XmR limits with the point outside named and the excluded one named; a goal's response (y and r with the band
shaded, e, u's impulses over its effort bar) from the model query; words while nothing is measured yet; and spans in
lanes kept when empty, open ones outlined, a write a tick, now a rule, the emphasised in full ink, on the shared axis
with the chart's crosshair. Each page drawn with no page error."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.spec import read
from ergostat.store import Project
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

SHOTS = Path(os.environ["ERGOSTAT_SHOTS"]) if os.environ.get("ERGOSTAT_SHOTS") else None   # (to look at them)

# a series over the window, a point a step: n counts the points
SERIES = ("with recursive t(n, time) as (select 1, :since + :step union all select n + 1, time + :step from t "
          "where time + :step <= :until) ")

BOARD = f"""
dashboards:
  charts:
    title: Time charts
    variables:
      source: {{values: none, default: none}}
    panels:
      - panel: time-chart
        title: Levels
        size: full
        query:
          - {{id: inbox, sql: "{SERIES}select time, 'tickets open' as label, 3 + n % 4 as value from t", kind: level,
             unit: tickets}}
          - {{id: setpoint, sql: "select 5 as value"}}
          - {{id: written, sql: "select at as time, to_state || ' written' as label, id from transitions where materialization = 'ticket' and to_state = 'done'"}}
        draw: {{split: unit, legend: end, band: {{query: setpoint, on: inbox, style: dash}},
                marks: {{query: written, label: label, delta: true}}}}
        on: {{click: link}}
      - panel: time-chart
        title: Rates
        size: full
        query:
          - {{id: arrivals, sql: "{SERIES}select time, l.label, case when n = 3 and l.label = 'ec2-feed' then 900 else 1 + (n + length(l.label)) % 5 end as value from t, (select 'ec2-feed' as label union all select 'ebs-feed') l",
             kind: rate, unit: events/min}}
          - {{id: counted, sql: "{SERIES}select time, 'moves' as label, n % 3 as value from t", kind: count, unit: moves}}
        draw: {{split: role, series: {{arrivals: {{style: line, dash: auto}}}}, y: {{clip: p95}}, legend: below}}
        on: {{click: {{set: source, from: source}}}}
      - panel: time-chart
        title: Backfilled
        size: full
        query: {{id: b, sql: "{SERIES}select time, 'feed' as label, case when n < 10 then 0 when n = 10 then 4000 else 5 + n % 4 end as value from t",
                kind: rate, unit: events/min}}
        draw: {{y: {{clip: outliers}}}}
      - panel: time-chart
        title: Events recorded
        size: full
        query: {{id: n, sql: "{SERIES}select time, 'feed' as label, case when n = 1 then 500 when n = 12 then 60 else 10 + n % 3 end as value from t",
                kind: count}}
        draw: {{style: points, limits: xmr, exclude: {{first: 1, say: "the backfill, recorded at once"}}}}
      - panel: time-chart
        title: Its response
        size: full
        query: {{model: "all | goal inbox-short | show r, y, e, u | as series"}}
        draw: {{mode: response, u: {{style: impulses}}}}
        on: {{drag: window}}
        axis: share
      - panel: spans
        title: What acted
        size: full
        query:
          sql: >
            select id as lane, entered as start, "left" as "end", state as label, (state = 'working') as this
            from item_spans where materialization = 'ticket'
            union all select 'ticket/2', :until - 600, :until - 600, 'written', 0
        draw: {{lane: {{column: lane, link: true}}, lanes: [ticket/1, ticket/2, ticket/3, nobody], still_open: outline,
                now: true, label_at: auto, emphasis: this}}
        axis: share
      - panel: time-chart
        title: Not yet
        query:
          - {{id: none, sql: "select time, label, value from (select 0 as time, 'x' as label, 1 as value) where time > 1"}}
          - {{id: why, sql: "select 'volume' as what, 'reviewing' as status"}}
        draw: {{empty: {{say: "{{what}} is not written yet: the model-reviewer is {{status}} its draft.", head: why}}}}
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("timechart") / EXAMPLE)
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    assert [x for x in read(p.model.path)[1] if x.level == "error"] == []
    p = Project(mdl.load(p.model.path.parent))
    now = time.time()
    ran = p.events.add("agent.started", item="worker", source="ergostat", at=now - 1500)   # a run that made nothing
    p.events.add("agent.ran", item="worker", source="ergostat", causedby=ran["id"], at=now - 1400)
    ran = p.events.add("agent.started", item="worker", source="ergostat", at=now - 700)
    p.events.add("valve.opened", item="worker", source="ergostat", data={"amount": 5}, at=now - 650)
    p.events.add("agent.ran", item="worker", source="ergostat", causedby=ran["id"], at=now - 600)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def panel(pg, title: str):
    return pg.locator(f"article.panel[aria-label='{title}']")


def test_levels_and_rates_in_panes_of_their_own_marked_and_cut(browser, site):
    pg = opened(browser, site + "/charts")
    levels = panel(pg, "Levels")
    levels.locator("[data-setpoint]").wait_for(state="attached", timeout=WAIT)                     # the setpoint: a muted dash
    assert levels.locator("[data-pane]").count() == 1 and levels.locator(".tc-head").first.inner_text() == "tickets"
    assert levels.locator("[data-legend-end='tickets open']").count() == 1     # named at its line's end, with its value
    assert "setpoint 5" in levels.inner_text()
    levels.locator("[data-mark-label]").first.wait_for(state="attached", timeout=WAIT)
    assert "done written" in levels.locator("[data-mark-label]").first.text_content()   # a mark with its words
    rates = panel(pg, "Rates")
    rates.locator("[data-kind=rate]").wait_for(state="attached", timeout=WAIT)
    assert rates.locator("[data-kind=count]").count() == 1                      # rates and counts never one chart
    lines = rates.locator("[data-kind=rate] .tc-line")
    dashes = {lines.nth(i).get_attribute("stroke-dasharray") for i in range(lines.count())}
    assert len(dashes) == 2                                                    # two lines told apart by dash, not hue
    assert rates.locator("[data-off-scale]").count() == 1 and "off the scale: 900" in rates.locator(".tc-said").inner_text()
    back = panel(pg, "Backfilled")                                             # a backfill cut, the zeros before it not
    back.locator("[data-off-scale]").first.wait_for(state="attached", timeout=WAIT)  # counted: the rest keeps its scale
    assert back.locator("[data-off-scale]").count() == 1 and "off the scale: 4" in back.locator(".tc-said").inner_text()
    pg.screenshot(path=str(SHOTS / "levels-rates.png"), full_page=True) if SHOTS else None
    rates.locator(".tc-legend li", has_text="ec2-feed").click()                 # B2: the series' name sets $source
    pg.wait_for_url("**var-source=ec2-feed**", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_a_control_chart_names_its_limits_the_point_outside_and_the_cause_left_out(browser, site):
    pg = opened(browser, site + "/charts")
    xmr = panel(pg, "Events recorded")
    xmr.locator("[data-limits]").wait_for(state="attached", timeout=WAIT)
    said = xmr.locator("[data-limits]").inner_text()
    assert said.startswith("mean ") and " · limits " in said
    assert xmr.locator("[data-centre]").count() == 1 and xmr.locator("[data-limit]").count() == 2
    assert xmr.locator("[data-outside]").count() == 1                           # 60, drawn open
    under = xmr.locator(".tc-said").inner_text()
    assert "60, above its upper limit" in under
    assert "off the scale: 500 (the backfill, recorded at once)" in under       # excluded, off the scale, named
    assert settled(pg) == []
    pg.close()


def test_a_goal_s_response_and_the_spans_under_it_share_the_axis(browser, site):
    pg = opened(browser, site + "/charts")
    resp = panel(pg, "Its response")
    resp.locator("[data-symbol='y, r']").wait_for(state="attached", timeout=WAIT)
    assert resp.locator("[data-symbol=e]").count() == 1 and resp.locator("[data-symbol=u]").count() == 1
    assert resp.locator("[data-band]").count() == 1 and resp.locator("[data-setpoint]").count() == 1
    assert resp.locator("[data-impulse]").count() >= 1                          # the change made
    assert resp.locator("[data-effort]").count() >= 2                           # when the controller ran
    assert resp.locator("[data-hollow]").count() >= 1                           # a run that made none
    spans = panel(pg, "What acted")
    spans.locator("[data-lane=nobody]").wait_for(timeout=WAIT)                 # kept when empty
    spans.locator(".span-open-outline").first.wait_for(state="attached", timeout=WAIT)   # an open span, outlined
    assert spans.locator(".spans-lane").count() == 4
    assert spans.locator(".spans-lane-name a").first.get_attribute("href").endswith("/ticket/1")
    assert spans.locator("[data-tick]").count() == 1                            # a write: a tick
    assert spans.locator("[data-now]").count() >= 1 and spans.locator(".span-lit").count() >= 1
    assert "now, " in spans.locator(".item-timeline-axis").inner_text()
    pane = resp.locator("[data-pane=yr] svg")
    pane.scroll_into_view_if_needed()
    box = pane.bounding_box()
    pg.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] / 2)
    resp.locator("[data-detail]").wait_for(timeout=WAIT)                        # B10: the time and each value
    assert " · y " in resp.locator("[data-detail]").inner_text()
    spans.locator("[data-crosshair]").first.wait_for(state="attached", timeout=WAIT)              # B5: shown on the spans under it
    pg.screenshot(path=str(SHOTS / "response.png"), full_page=True) if SHOTS else None
    assert settled(pg) == []
    pg.close()


def test_nothing_measured_yet_is_said_in_words_never_as_failing(browser, site):
    pg = opened(browser, site + "/charts")
    empty = panel(pg, "Not yet")
    empty.locator("[data-empty]").wait_for(timeout=WAIT)
    assert "not measurable yet" in empty.inner_text().lower()
    empty.get_by_text("volume is not written yet: the model-reviewer is reviewing its draft.").wait_for(timeout=WAIT)
    assert empty.locator(".lvl-error").count() == 0
    assert settled(pg) == []
    pg.close()
