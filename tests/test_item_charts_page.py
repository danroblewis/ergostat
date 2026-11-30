"""An item's show page, not in edit mode, has charts of its own history (SPEC §4f: its states as a band; its numbers
and its events over its life, Time charts of the model query's `numbers` and `buckets`, which replaced the deleted
item-field-chart and item-events-histogram kinds), here of an instance of the EC2 simulator's record
(tests/fixtures/ec2_stream.py): its states as a band with the time in each, a chart of its reboots (a numeric field
it changed at least twice), and its events per time bucket by kind of event."""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

import pytest

from ergostat import web
from tests.test_projection_workbench_page import ec2_project
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401  (the browser fixture)
from tests.test_react_pages import pytestmark  # noqa: F401  (skipped when the page is not built)

pytest.importorskip("playwright.sync_api")

MODEL = """\
name: wb
projections:
  instance:
    query: data.source == 'aws.ec2'
    key: [account, region, instance_id]
    fields:
      state: {values: [pending, running, stopping, stopped, shutting-down, terminated]}
      account: text
      region: text
      instance_id: text
      reboots: {type: integer, fold: add}
    events:
      state-change:
        when: data['detail-type'] == 'EC2 Instance State-change Notification'
        state: data.detail.state
        account: data.account
        region: data.region
        instance_id: data.detail['instance-id']
      reboot:
        when: data.detail.eventName == 'RebootInstances'
        account: data.account
        region: data.region
        instance_id: each(data.detail.requestParameters.instancesSet.items, 'instanceId')
        reboots: 1
"""


@pytest.fixture
def served(tmp_path):
    p = ec2_project(tmp_path / "wb", MODEL)
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def api(url: str, path: str) -> dict:
    return json.load(urllib.request.urlopen(url + "/api/" + path, timeout=30))


def test_an_items_show_page_charts_its_states_numbers_and_events(browser, served):
    _, url = served
    items = api(url, "items?projection=instance&n=200")["items"]
    rebooted = [i for i in items if isinstance(i["fields"].get("reboots"), int) and i["fields"]["reboots"] >= 2]
    assert rebooted, "the simulator's fleet has an instance rebooted twice"
    it = rebooted[0]["id"]
    d = api(url, f"items/{urllib.parse.quote(it, safe='')}?projection=instance")
    states = list(dict.fromkeys(m["to"] for m in d["moves"]))
    assert len(states) >= 2

    pg = opened(browser, url + "/instance/" + "/".join(urllib.parse.quote(s, safe="") for s in it.split("/")))
    band = pg.locator(".item-timeline-band")
    band.wait_for(timeout=WAIT)
    assert band.locator(".item-timeline-span").count() == len(d["moves"])
    spent = pg.locator(".item-timeline-spent tr")
    assert sorted(spent.evaluate_all("rs => rs.map(r => r.dataset.state)")) == sorted(states)
    assert all(t.strip() for t in pg.locator(".item-timeline-spent td.num").first.all_inner_texts())

    numbers = pg.locator("[data-panel=numbers]")
    numbers.locator(".tc-line[data-series=reboots]").wait_for(timeout=WAIT)        # a chart of its own, headed
    heads = numbers.locator(".tc-head").all_inner_texts()
    assert any(h.startswith("reboots · count · now ") for h in heads), heads
    assert not any(h.startswith("account") for h in heads)                         # text, set once: no chart

    hist = pg.locator("[data-panel=events-over-time]")
    hist.locator("rect.tc-bar").first.wait_for(timeout=WAIT)
    kinds = hist.locator(".tc-legend li").all_inner_texts()
    assert {"state-change", "reboot"} <= {k.rsplit(" ", 1)[0].strip() for k in kinds}, kinds
    assert hist.locator("rect.tc-bar[data-stacked=reboot]").count() >= 1          # stacked by kind
    assert re.fullmatch(r"[\d,]+ events, a bar each \S+", hist.locator("[data-says]").inner_text())   # its bucket said
    hist.scroll_into_view_if_needed()
    bar = hist.locator("rect.tc-bar[data-stacked=reboot]").first.bounding_box()
    pg.mouse.move(bar["x"] + bar["width"] / 2, bar["y"] + bar["height"] / 2)        # a bucket hovered: its counts
    tip = hist.locator("[data-detail]")
    tip.wait_for(timeout=WAIT)
    assert "reboot" in tip.inner_text(), tip.inner_text()
    pg.mouse.move(0, 0)

    # a state's span says the event that moved it there (a keyed item's move says its type: aws.eventbridge, not its kind)
    span = pg.locator(".item-timeline-span").nth(1)
    assert "moved here by " in (span.get_attribute("title") or ""), span.get_attribute("title")
    span.click()
    assert "moved here by " in pg.locator("[data-testid=state-said]").inner_text()

    kinds = ["summary", "state-timeline", "numbers", "events-over-time", "fields"]   # summary first, the charts, the rest
    order = pg.evaluate("(ks) => [...document.querySelectorAll('[data-panel]')].map(e => e.dataset.panel)"
                        ".filter(k => ks.includes(k))", kinds)
    assert order == kinds, order
    assert settled(pg) == []
    pg.close()


def test_hovering_a_chart_names_its_lines_and_values(browser, served):
    """A chart hovered says, under the cursor, the time and each line's name and value."""
    p, url = served
    its = api(url, "items?projection=instance&n=50")
    rows = its.get("items") or its.get("rows") or []
    it = next(r["id"] for r in rows if isinstance((r.get("fields") or r).get("reboots"), int)
              and (r.get("fields") or r)["reboots"] >= 2)
    pg = opened(browser, url + "/instance/" + "/".join(urllib.parse.quote(s, safe="") for s in it.split("/")))
    pane = pg.locator("[data-panel=numbers] .tc-pane svg").first
    pane.wait_for(timeout=WAIT)
    pane.scroll_into_view_if_needed()
    box = pane.bounding_box()
    pg.mouse.move(box["x"] + box["width"] * 0.9, box["y"] + box["height"] / 2)
    tip = pg.locator("[data-panel=numbers] [data-detail]")
    tip.wait_for(state="visible", timeout=WAIT)
    assert "reboots" in tip.inner_text(), tip.inner_text()
    pg.mouse.move(0, 0)
    pg.close()
