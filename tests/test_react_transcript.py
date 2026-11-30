"""The Transcript on the page (the Design Bible C18, D8): an AI block's page draws the session its Sessions table chose
as a transcript beside it, and a session's own page has it as its main panel: what was said as Markdown, each tool
call one line that opens to its input, a long result cut with "Show all N lines", thinking folded with its tokens, a
margin a turn with its tokens and cost, and the controls Expand all, Show its thinking and Raw JSON."""

from __future__ import annotations

import json
import time
from urllib.parse import quote

import pytest

from ergostat import transcripts as tr
from ergostat import web
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ITEM = "session/worker-tx1"


def line(kind, content, uid, parent=None, usage=None, mid=None):
    msg = {"role": kind, "content": content}
    if usage:
        msg.update(usage=usage, id=mid, model="claude-sonnet-5-5")
    return {"type": kind, "uuid": uid, "parentUuid": parent, "timestamp": "2026-11-29T07:52:00Z", "message": msg}


RESULT = "\n".join(f"row {i}" for i in range(1, 21))
LINES = [
    line("user", "### Requests (1)\n1. `source: ebs-feed`, 1,757 events", "u1"),
    line("assistant", [{"type": "thinking", "thinking": "Starting with the shape of the events."}], "a1", "u1",
         {"input_tokens": 200, "cache_read_input_tokens": 5000, "output_tokens": 180}, "m1"),
    line("assistant", [{"type": "tool_use", "id": "toolu_01", "name": "Bash",
                        "input": {"command": "ergostat events shape --source ebs-feed"}}], "a2", "a1",
         {"input_tokens": 200, "cache_read_input_tokens": 5000, "output_tokens": 180}, "m1"),
    line("user", [{"type": "tool_result", "tool_use_id": "toolu_01", "content": RESULT}], "r1", "a2"),
    line("assistant", [{"type": "text", "text": "volume is **ready**. <script>bad()</script>"}], "a3", "r1",
         {"input_tokens": 10, "cache_read_input_tokens": 8000, "output_tokens": 60}, "m2"),
]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = project_with_items(tmp_path_factory.mktemp("transcript") / EXAMPLE)
    run = p.events.add("agent.started", item="worker", source="ergostat", data={"trigger": "schedule"})["id"]
    p.events.add("session.started", item=ITEM, source="worker", causedby=run, data={"role": "worker", "model": "sonnet"})
    seen: set = set()
    p.events.add_many([{**tr.line_event(ITEM, json.dumps(x), n, "f.jsonl", seen, time.time()), "source": "worker"}
                       for n, x in enumerate(LINES, 1)])
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def drawn(pg):
    t = pg.locator(".panel-kind-transcript .transcript")
    t.locator(".transcript-turn[data-turn='2']").wait_for(timeout=WAIT)
    return t


def check_transcript(pg):
    t = drawn(pg)
    assert t.locator(".transcript-md h3", has_text="Requests (1)").count() == 1           # Markdown
    assert t.locator(".transcript-md strong", has_text="ready").count() == 1
    assert t.locator("script").count() == 0 and "<script>bad()</script>" in t.inner_text()   # HTML shown as text
    call = t.locator(".transcript-call[data-call='Bash']")
    assert call.locator(".transcript-tool-arg").inner_text() == "ergostat events shape --source ebs-feed"
    assert call.locator("[data-input]").count() == 0
    call.locator(".transcript-tool").click()                                                  # opens to its input
    assert '"command": "ergostat events shape --source ebs-feed"' in call.locator("[data-input]").inner_text()
    assert "row 6" in call.locator("[data-result]").inner_text() and "row 7" not in call.locator("[data-result]").inner_text()
    call.get_by_role("button", name="Show all 20 lines").click()
    assert "row 20" in call.locator("[data-result]").inner_text()
    fold = t.locator(".transcript-fold", has_text="Thinking, about")
    assert fold.count() == 1 and t.locator(".transcript-thinking").count() == 0
    fold.click()
    assert "shape of the events" in t.locator(".transcript-thinking").inner_text()
    margin = t.locator("[data-margin='1']").inner_text()
    assert "turn 1" in margin and "in 5.2k" in margin and "out 180" in margin and "$0." in margin
    t.get_by_role("button", name="Raw JSON").click()
    assert '"claude.tool-use"' in t.locator("[data-raw]").first.inner_text()
    t.get_by_role("button", name="Raw JSON").click()
    t.get_by_role("button", name="Expand all").click()
    assert t.locator("[data-input]").count() == 1 and t.locator(".transcript-thinking").count() == 1
    assert t.locator(".transcript-running").count() == 1                                    # running: no end recorded


def test_an_ai_blocks_page_lists_its_sessions_and_a_row_opens_the_sessions_page(browser, site):
    """The owner (2026-11-29): "if I am on a page for an ai agent called drafter, and i see a list of sessions, and I
    click on the session, then it would open the session page"; the transcript is the session page's, not the
    block's."""
    pg = opened(browser, site + "/agents/worker")
    row = pg.locator(f".panel-kind-table tr[data-row='{ITEM}']").first
    row.wait_for(timeout=WAIT)
    assert pg.locator(".panel-kind-transcript").count() == 0
    row.click()
    check_transcript(pg)
    assert settled(pg) == []
    pg.close()


def test_a_sessions_own_page_has_its_transcript(browser, site):
    pg = opened(browser, site + f"/item/{quote(ITEM, safe='')}")
    check_transcript(pg)
    assert settled(pg) == []
    pg.close()
