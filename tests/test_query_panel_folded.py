"""The query panel folded into the Design Bible's components (2026-11-30, D9, for the owner's review): each chart
family is a component kind's (C13 to C17 their own: xy, frequency, distribution, heatmap, candlestick; line, bar,
stat, table and graph the components that drew them already), a dashboard that still names ``panel: query`` is a
model error saying the component to write (by its ``form:``), a draft an older page kept is kept as that component,
and a component's query may be the old shortcuts' generator queries, as written."""

from __future__ import annotations

import pytest

from ergostat.query.presets import expand, generator, presets
from ergostat.spec import dashboards as D
from ergostat.spec.query_panel import FAMILY_KIND, as_component, flow
from tests.test_dashboards import MODEL as BOARD_MODEL, errors


def board(tmp_path, body: str) -> list[str]:
    return [x.message for x in errors(tmp_path, BOARD_MODEL + "  board:\n" + body)]


def old(form: str, options: dict | None = None, queries: list | None = None) -> dict:
    return {"panel": "query", "title": "T", "form": form, **({"options": options} if options else {}),
            "queries": queries or [{"id": "a", "source": "promql", "text": "sum(up)"}]}


# ---- the kinds

def test_the_query_kind_is_gone_and_the_five_families_are_components():
    assert "query" not in D.KINDS and "query" in D.DELETED
    for kind in ("xy", "frequency", "distribution", "heatmap", "candlestick"):
        assert kind in D.COMPONENTS and D.KINDS[kind] == {"query", "draw"} and kind in D.ABOUT
        assert D.NEEDS[kind] == "query"
    assert D.DRAW_WORDS["xy"]["form"] == ("scatter", "phase", "line")
    assert D.DRAW_WORDS["frequency"]["form"] == ("bode", "nyquist", "pole-zero")
    assert D.DRAW_WORDS["distribution"]["form"] == ("histogram", "box")
    for k in ("stack", "nulls", "points", "width"):
        assert k in D.DRAW["time-chart"]
    assert "smooth" in D.DRAW_WORDS["time-chart"]["style"] and "sort" in D.DRAW["bars"]


@pytest.mark.parametrize("form", sorted(FAMILY_KIND))
def test_every_family_maps_to_a_component(form):
    kind, family = FAMILY_KIND[form]
    assert kind in D.COMPONENTS
    if family is not None:
        assert family in D.DRAW_WORDS[kind]["form"]


# ---- a dashboard naming it: the component to write, by its form

@pytest.mark.parametrize(("form", "options", "queries", "want"), [
    ("line", {}, None, "{panel: time-chart, title: T, query: [{id: a, promql: \"sum(up)\"}]}"),
    ("bar", {"stack": "stacked"}, None, "{panel: time-chart, title: T, query: [{id: a, promql: \"sum(up)\"}], draw: {style: bars, stack: stacked}}"),
    ("bar", {"sort": "value-desc"}, [{"id": "a", "source": "sql", "text": "select state, count(*) as n from item_list group by 1"}],
     "{panel: bars, title: T, query: [{id: a, sql: \"select state, count(*) as n from item_list group by 1\"}], draw: {sort: value-desc}}"),
    ("stat", {}, None, "{panel: stat, title: T, query: [{id: a, promql: \"sum(up)\"}]}"),
    ("table", {}, None, "{panel: table, title: T, query: [{id: a, promql: \"sum(up)\"}]}"),
    ("scatter", {"trend": "linear"}, [{"id": "a", "source": "items", "materialization": "ticket", "field": "cost",
                                       "x": {"type": "field", "field": "age"}}],
     "{panel: xy, title: T, query: [{id: a, source: items, materialization: ticket, field: cost, x: {type: field, field: age}}], "
     "draw: {form: scatter, trend: linear}}"),
    ("phase", {}, None, "draw: {form: phase}"),
    ("histogram", {"normalize": "percent"}, None, "{panel: distribution, title: T, query: [{id: a, promql: \"sum(up)\"}], draw: {form: histogram, normalize: percent}}"),
    ("box", {"violin": "on"}, None, "draw: {form: box, violin: true}"),
    ("heatmap", {"scale": "log"}, None, "{panel: heatmap, title: T, query: [{id: a, promql: \"sum(up)\"}], draw: {scale: log}}"),
    ("candlestick", {"volume": "on"}, None, "{panel: candlestick, title: T, query: [{id: a, promql: \"sum(up)\"}], draw: {volume: true}}"),
    ("bode", {}, None, "{panel: frequency, title: T, query: [{id: a, promql: \"sum(up)\"}], draw: {form: bode}}"),
    ("nyquist", {"mirror": "on"}, None, "draw: {form: nyquist, mirror: true}"),
    ("pole-zero", {}, None, "draw: {form: pole-zero}"),
    ("graph", {}, None, "{panel: graph, title: T, query: [{id: a, promql: \"sum(up)\"}]}"),
])
def test_a_query_panel_is_a_model_error_that_writes_its_component(tmp_path, form, options, queries, want):
    import json
    x = old(form, options, queries)
    said = D.instead("query", x)
    assert want in said, said
    got = board(tmp_path, f"    panels:\n      - {json.dumps(x)}\n")
    assert len(got) == 1 and "'query' is not a kind of panel any more: write {panel: " in got[0], got
    # what it says to write is a panel the model takes
    import yaml
    assert board(tmp_path, f"    panels:\n      - {json.dumps(yaml.safe_load(said))}\n") == []


def test_a_line_over_a_number_is_an_xy_line_and_its_unit_and_label_are_kept():
    x = old("line", {"style": "smooth", "width": 2}, [{"id": "a", "source": "items", "materialization": "t", "field": "cost",
                                                        "x": {"type": "field", "field": "age"}, "label": "cost"}])
    got = as_component(x)
    assert got["panel"] == "xy" and got["draw"]["form"] == "line" and got["query"][0]["name"] == "cost"
    x = {**old("line", {"style": "smooth", "nulls": "connect"}), "display": {"unit": "s"}}
    got = as_component(x)
    assert got["panel"] == "time-chart" and got["draw"] == {"style": "smooth", "nulls": "connect"}
    assert got["query"][0]["unit"] == "s"


def test_a_sql_querys_page_words_are_its_own_and_flow_quotes_what_it_must():
    x = old("table", {}, [{"id": "a", "source": "sql", "text": "select :materialization", "params": {"materialization": "$materialization"}}])
    assert as_component(x)["query"] == [{"id": "a", "sql": "select :materialization"}]
    assert flow({"a": "x y", "b": "true", "c": 1.5, "d": [True]}) == '{a: "x y", b: "true", c: 1.5, d: [true]}'


# ---- a component's query: a generator's, as written

def test_a_component_takes_a_generator_query_and_its_x_by_id(tmp_path):
    assert generator({"source": "items", "materialization": "ticket"}) and not generator({"sql": "select 1"})
    assert not generator({"source": "events", "text": "type == 'x'"}) and not generator({"preset": "materialization-events"})
    flat = expand([{"id": "a", "source": "items", "materialization": "ticket", "field": "cost", "name": "cost", "hidden": True}])
    assert flat == [{"source": "items", "materialization": "ticket", "field": "cost", "id": "a"}]
    assert board(tmp_path, "    panels:\n      - {panel: xy, query: [{id: a, source: moves, materialization: ticket, measure: "
                           "entries}, {id: b, source: moves, materialization: ticket, measure: exits, x: {type: query, query: a}}], "
                           "draw: {form: scatter}}\n") == []
    got = board(tmp_path, "    panels:\n      - {panel: xy, query: [{id: a, source: moves, materialization: nowhere, measure: entries}]}\n")
    assert got and "nowhere" in got[0], got


def test_a_model_query_asked_as_candles():
    assert expand([{"model": "all | as series", "agg": "ohlc"}])[0]["agg"] == "ohlc"


def test_a_components_options_are_checked(tmp_path):
    assert board(tmp_path, "    panels:\n      - {panel: distribution, query: {promql: \"up\"}, draw: {form: box, whiskers: "
                           "min-max}}\n") == []
    got = board(tmp_path, "    panels:\n      - {panel: distribution, query: {promql: \"up\"}, draw: {form: pie}}\n")
    assert got and "draw.form: one of histogram, box" in got[0], got
    got = board(tmp_path, "    panels:\n      - {panel: time-chart, query: {promql: \"up\"}, draw: {stack: piled}}\n")
    assert got and "draw.stack" in got[0], got


# ---- what was a query panel elsewhere

def test_the_two_presets_that_were_charts_are_time_charts():
    for name, draw in (("materialization-events", {"style": "bars", "stack": "stacked", "legend": "below"}),
                       ("materialization-arrivals", {"style": "bars", "legend": "below"})):
        assert presets()[name]["panel"] == "time-chart" and presets()[name]["draw"] == draw
        assert "form" not in presets()[name]


def test_a_kept_draft_chart_of_queries_is_kept_as_its_component():
    from ergostat.numbers.display import _panel
    got = _panel({"title": "Errors", "form": "histogram", "size": "l", "options": {"bins": 12},
                  "queries": [{"id": "a", "source": "promql", "text": "rate(errors[5m])"}]})
    assert got == {"panel": "distribution", "title": "Errors", "size": "l",
                   "query": [{"id": "a", "promql": "rate(errors[5m])"}], "draw": {"form": "histogram", "bins": 12}}
    got = _panel({"panel": "query", "form": "line", "queries": [{"id": "a", "source": "promql", "text": "up"}]})
    assert got["panel"] == "time-chart" and got["query"] == [{"id": "a", "promql": "up"}]


def test_the_designs_name_no_query_panel():
    import json
    from pathlib import Path
    for f in sorted((Path(__file__).resolve().parent.parent / "ergostat/web/ui/src/lib/designs").glob("*.json")):
        assert '"panel": "query"' not in f.read_text(), f.name
    assert json  # (read as text: a query panel anywhere in a design)
