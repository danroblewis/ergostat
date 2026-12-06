"""The Time chart's (C3) and the Spans' (C5) options that the Story 1 designs v1, v2 and v3 use (the component sheets
K-TimeChart and K-Spans): each checked at load with words that say why, declared for the editor with its words
(GET /api/panel-kinds), and a query entry's own words for how it is drawn (kind, role, unit, name) kept out of what is
asked. The drawing: tests/test_react_time_chart.py."""

from __future__ import annotations

import pytest

from ergostat.query.presets import expand
from ergostat.web import dashboard_api
from tests.test_dashboards import MODEL as BOARD_MODEL, errors


def board(tmp_path, body: str) -> list[str]:
    return [p.message for p in errors(tmp_path, BOARD_MODEL + "  board:\n" + body)]


GOOD = """\
    variables:
      source: {values: none, default: none}
      lane: {values: none, default: none}
    panels:
      - panel: time-chart
        title: Levels
        query:
          - {id: stock, promql: unexplained_events, kind: level, unit: events}
          - {id: setpoint, sql: "select 0 as value"}
          - {id: written, sql: "select at as time, to_state as label, id from transitions"}
        draw: {style: step, split: unit, legend: end, band: {query: setpoint, on: stock, style: dash},
               marks: {query: written, label: label, delta: true}, y: {clip: p95}}
        on: {drag: window, click: link}
        axis: share
      - panel: time-chart
        query: {promql: "sum by (source) (rate(ergostat_events_recorded_total[1m]))", kind: rate, unit: events/min}
        draw: {series: {"0": {style: line, dash: auto}}, legend: below}
        on: {click: {set: source, from: source}}
      - panel: time-chart
        query:
          - {id: y, promql: unexplained_events, role: y}
          - {id: r, sql: "select 0 as value", role: r}
          - {id: u, promql: changes_made, role: u}
          - {id: runs, sql: "select 1 as start, null as \\"end\\""}
        draw: {mode: response, u: {style: impulses, effort: runs}}
      - panel: time-chart
        query: {model: "all | goal ok | show r, y, e, u | as series"}
        draw: {mode: response}
      - panel: time-chart
        query: {promql: "sum(increase(ergostat_events_recorded_total[1m]))", kind: count}
        draw: {style: points, limits: xmr, exclude: {first: 1, say: the backfill},
               empty: {say: "{row} is not written yet", head: "0"}}
      - panel: spans
        query: {sql: "select id as lane, entered as start, \\"left\\" as \\"end\\", state as label, 1 as this from item_spans"}
        draw: {lane: {column: lane, link: true}, lanes: [a, b], still_open: outline, now: true, label_at: auto,
               emphasis: this, range: window}
        axis: share
        on: {click: {set: lane, from: lane}}
"""


def test_the_designs_options_load(tmp_path):
    assert board(tmp_path, GOOD) == []


@pytest.mark.parametrize("draw, says", [
    ("{mode: replay}", "draw.mode: one of chart, response"),
    ("{style: wiggle}", "draw.style: one of line, smooth, step"),
    ("{split: hue}", "draw.split: one of role, unit"),
    ("{legend: left}", "draw.legend: one of end, below, none"),
    ("{limits: sigma}", "draw.limits: one of none, xmr"),
    ("{band: 0}", "draw.band: a map"),
    ("{band: {query: a, colour: red}}", "draw.band: 'colour' is not one of its words"),
    ("{band: {value: 1, style: fill}}", "draw.band.style: dash"),
    ("{u: {style: bars}}", "draw.u.style: impulses"),
    ("{marks: {label: label}}", "draw.marks: {query: ID}"),
    ("{exclude: {say: why}}", "draw.exclude: {first: N} or {query: ID}"),
    ("{exclude: {first: 0, say: why}}", "draw.exclude.first: a whole number"),
    ("{mode: response, limits: xmr}", "draw.limits: of a chart"),
    ("{y: {clip: high}}", "draw.y.clip: p95, outliers, or the number"),
    ("{colour: state}", "'colour' is not an option of a time-chart"),
])
def test_a_wrong_time_chart_option_says_why(tmp_path, draw, says):
    got = board(tmp_path, f"""\
    panels:
      - {{panel: time-chart, query: {{promql: up}}, draw: {draw}}}
""")
    assert any(says in m for m in got), got


@pytest.mark.parametrize("draw, says", [
    ("{still_open: grey}", "draw.still_open: one of outline, dashed"),
    ("{label_at: below}", "draw.label_at: one of inside, after, auto, hover"),
    ("{range: all}", "draw.range: one of window, spans"),
    ("{colour: label}", "'colour' is not an option of a spans"),          # emphasis replaces it: no hue for data
])
def test_a_wrong_spans_option_says_why(tmp_path, draw, says):
    got = board(tmp_path, f"""\
    panels:
      - {{panel: spans, query: {{sql: "select 1 as start"}}, draw: {draw}}}
""")
    assert any(says in m for m in got), got


def test_the_editor_is_told_each_option_and_its_words():
    k = dashboard_api.kinds()
    tc, sp = k["time-chart"], k["spans"]
    assert tc["draw"]["mode"]["words"] == ["chart", "response"] and tc["draw"]["limits"]["words"] == ["none", "xmr"]
    assert set(tc["draw"]) >= {"style", "split", "series", "legend", "y", "band", "marks", "mode", "u", "limits",
                               "exclude", "empty"}
    assert sp["draw"]["still_open"]["words"] == ["outline", "dashed"] and "colour" not in sp["draw"]
    assert set(sp["draw"]) >= {"lanes", "still_open", "now", "label_at", "emphasis", "lane", "range"}
    assert {"on", "axis"} <= set(tc["shared"])                                # a drag, a click, the shared axis


def test_a_query_entry_s_drawing_words_are_never_asked():
    got = expand([{"id": "y", "promql": "unexplained_events", "role": "y", "kind": "level", "unit": "events",
                   "name": "its events"}])
    assert got == [{"id": "y", "source": "promql", "text": "unexplained_events", "params": {}}]
