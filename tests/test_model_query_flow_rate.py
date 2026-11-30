"""A flow's rate as the model query's series where no sensor's series reads it: the chart's fallbacks (series.rate), in
order, its items moving (the item index), its valves' openings, its declared rate, its stock's changes, each said
(round 6 of deleting old panel kinds: `chart` is a Time chart of `as series`)."""

from __future__ import annotations

import time

from ergostat.modelquery.answer import answer
from ergostat.web.server import Live

from .test_series import spec_project


def ask(p, text, since, until):
    return answer(Live(p), p, text, {}, since, until, 4, time.monotonic() + 10, False)


def test_a_flow_no_sensor_has_read_is_its_items_moving_said_so(tmp_path):
    p = spec_project(tmp_path)
    now = time.time()
    for n in range(4):
        p.events.add("pr.opened", item=f"pr/{n}", at=now - 1200 + n)
        p.events.add("pr.merged", item=f"pr/{n}", at=now - 150 + n)
    got = ask(p, "all | keep flow.merging | as series", now - 3600, now)
    s = got["series"][0]
    assert s["how"].startswith("items moving, from the record") and s["role"] == "rate"
    assert s["values"][-1] and s["values"][-1] > 0 and not s.get("note")
    p.measurements.add("sensor/merging.main", 7.0, at=now - 100)        # read by its sensor: that
    s = ask(p, "all | keep flow.merging | as series", now - 3600, now)["series"][0]
    assert s.get("how", "measured by merging.main") == "measured by merging.main" and s["values"][-1] == 7.0


def test_a_flow_opened_by_a_valve_is_its_openings(project):
    now = time.time()
    for i in range(6):
        project.events.add("valve.opened", item="delete-old-files", data={"amount": 1}, at=now - 560 + i * 100)
    s = ask(project, "all | keep flow.cleaned | as series", now - 600, now)["series"][0]
    assert s["how"].startswith("opened by delete-old-files") and any(v for v in s["values"])


def test_a_chart_is_said_as_the_time_chart_of_its_own_parts():
    from ergostat.spec import dashboards as d
    assert d.instead("chart", {"refs": ["stock.queue", "flow.closed"]}) == \
        '{panel: time-chart, query: {model: "all | keep stock.queue, flow.closed | as series"}, draw: {nulls: connect}}'
    assert "where kind = flow and scope = $system" in d.instead("chart", {"system": "$system", "parts": "flows"})
