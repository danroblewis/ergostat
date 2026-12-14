"""An item's show page, not in edit mode, draws its own history (SPEC §4f), here of an instance of the EC2 simulator's
record (tests/fixtures/ec2_stream.py): what changed, a lane a field and a span a change (its states' lane a span a move),
its life, every change on one strip (story 20's Explore it row, in place of the state band and the events over time),
and a chart of its reboots (a numeric field it changed at least twice: the model query's `numbers`, under More about it)."""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

import pytest

from ergostat import web
from tests.test_materialization_workbench_page import ec2_project
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401  (the browser fixture)
from tests.test_react_pages import pytestmark  # noqa: F401  (skipped when the page is not built)

pytest.importorskip("playwright.sync_api")

MODEL = """\
name: wb
materializations:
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
    items = api(url, "items?materialization=instance&n=200")["items"]
    rebooted = [i for i in items if isinstance(i["fields"].get("reboots"), int) and i["fields"]["reboots"] >= 2]
    assert rebooted, "the simulator's fleet has an instance rebooted twice"
    it = rebooted[0]["id"]
    d = api(url, f"items/{urllib.parse.quote(it, safe='')}?materialization=instance")
    states = list(dict.fromkeys(m["to"] for m in d["moves"]))
    assert len(states) >= 2

    pg = opened(browser, url + "/instance/" + "/".join(urllib.parse.quote(s, safe="") for s in it.split("/")))
    # what changed: a lane a field, a span a change; its states' lane a span a move, each saying the state it moved to
    changed = pg.locator("[data-panel=changed]")
    lane = changed.locator(".item-timeline-band[aria-label^='state:']")
    lane.wait_for(timeout=WAIT)
    spans = lane.locator(".item-timeline-span")
    assert spans.count() == len(d["moves"])
    said = spans.evaluate_all("ss => ss.map(s => s.getAttribute('title') || '')")
    assert [re.search(r"→ (.*?), by", t).group(1) for t in said] == [m["to"] for m in d["moves"]], said
    reboots = changed.locator(".item-timeline-band[aria-label^='reboots:'] .item-timeline-span")
    assert reboots.count() == rebooted[0]["fields"]["reboots"]                      # a reboot a change of its count
    every = changed.locator(".item-timeline-span").count()
    life = pg.locator("[data-panel=life-strip] .item-timeline-span")               # its life: every change on one strip
    life.first.wait_for(timeout=WAIT)
    assert life.count() == every

    pg.locator("section.dash-row[aria-label='More about it'] .dash-row-fold").click()   # (folded under the rest)
    numbers = pg.locator("[data-panel=numbers]")
    numbers.locator(".tc-line[data-series=reboots]").wait_for(timeout=WAIT)        # a chart of its own, headed
    heads = numbers.locator(".tc-head").all_inner_texts()
    assert any(h.startswith("reboots · count · now ") for h in heads), heads
    assert not any(h.startswith("account") for h in heads)                         # text, set once: no chart

    kinds = ["life-strip", "changed", "numbers"]                                    # its life first, the charts after
    order = pg.evaluate("(ks) => [...document.querySelectorAll('[data-panel]')].map(e => e.dataset.panel)"
                        ".filter(k => ks.includes(k))", kinds)
    assert order == kinds, order
    assert settled(pg) == []
    pg.close()


def test_hovering_a_chart_names_its_lines_and_values(browser, served):
    """A chart hovered says, under the cursor, the time and each line's name and value."""
    p, url = served
    its = api(url, "items?materialization=instance&n=50")
    rows = its.get("items") or its.get("rows") or []
    it = next(r["id"] for r in rows if isinstance((r.get("fields") or r).get("reboots"), int)
              and (r.get("fields") or r)["reboots"] >= 2)
    pg = opened(browser, url + "/instance/" + "/".join(urllib.parse.quote(s, safe="") for s in it.split("/")))
    pg.locator("section.dash-row[aria-label='More about it'] .dash-row-fold").click()   # (folded under the rest)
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
