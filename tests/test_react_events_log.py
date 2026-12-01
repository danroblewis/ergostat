"""The Query page's events, drawn as a log (the Events page's, before it) (round 3's findings): a query the event query refuses is said, never the last answer's events
left under it; the rows are newest first by their time; a delivery that came twice is said.

It needs Playwright and a Chromium, as the smoke suite (tests/test_react_pages.py) does."""

from __future__ import annotations

import re
import time
from urllib.parse import quote

import pytest

from ergostat import web
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items  # noqa: F401

pytestmark = pytest.mark.slow


def test_the_events_log_says_a_bad_query_is_in_time_order_and_counts_deliveries(browser, tmp_path):
    """Round 3: a query the event query refuses (`data.detail-type`, a hyphen read as a subtraction) said nothing and
    left the last answer's events drawn under it, every event unfiltered; rows "the latest recorded first" were in the
    record's order, not their time's (an event written with an earlier time, later); and a delivery that came twice
    was counted twice without a word."""
    p = project_with_items(tmp_path / EXAMPLE)
    now = time.time()
    p.events.add("aws.change", source="ec2-feed", data={"id": "e-1", "state": "running"}, at=now - 30)
    p.events.add("aws.change", source="ec2-feed", data={"id": "e-1", "state": "running"}, at=now - 29)   # again
    p.events.add("aws.late", source="ec2-feed", data={"id": "e-0"}, at=now - 3000)    # recorded last, its time earlier
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, url + "/query?source=events")
        rows = pg.locator(".panel-events table tbody tr")
        rows.first.wait_for(timeout=WAIT)
        texts = rows.all_inner_texts()
        assert "aws.late" in texts[-1] and "aws.late" not in texts[0], texts     # the oldest by its time: last
        pg.goto(url + "/query?source=events&q=" + quote("source == 'ec2-feed'"), wait_until="load")
        pg.wait_for_function("() => document.querySelector(\"[data-testid='events-query-count']\")?.textContent"
                             ".startsWith('3 events match')", timeout=WAIT)
        said = pg.get_by_test_id("events-query-count").inner_text()
        assert "each delivery counted: 1 of the 3 shown delivered more than once" in said, said
        pg.goto(url + "/query?source=events", wait_until="load")
        rows.first.wait_for(timeout=WAIT)
        pg.locator(".query-box .cm-content").click()
        pg.keyboard.type("data.detail-type == 'x'")
        pg.keyboard.press("Escape")
        pg.get_by_role("button", name=re.compile("^Run")).click()
        pg.get_by_test_id("events-query-error").wait_for(timeout=WAIT)
        assert "data['detail-type']" in pg.get_by_test_id("events-query-error").inner_text()
        assert pg.locator(".panel-events table").count() == 0              # never the last answer's events under it
        pg.close()
    finally:
        server.shutdown()
        server.server_close()
