"""Story 13 (docs/stories/13-a-chat-with-a-resident-agent.md): the side panel's Open its chat leads to a resident's
conversation on its page (``#chat``), with a box under it (C18's ``send:``). Words sent there are an ergostat.message
about the block; they wait for its next turn (first among what waits), then are in its conversation as that turn, and
the message is answered.

No AI: the resident's session is the stand-in for Claude Code (tests/resident_fake_claude.py), as tests/test_resident.py
runs it; each turn works 12 seconds (long enough on a loaded machine), so the words wait while it is busy.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_block_chat.py
"""

from __future__ import annotations

import json
import os
import shlex
import sys

import pytest

from ergostat import web
from ergostat.messages import record
from tests.test_react_block_history import links_land
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401
from tests.test_resident import FAKE, project, ready, start, wait_for

pytest.importorskip("playwright.sync_api")

TEXT = "hold merges until the flaky test is fixed"


@pytest.fixture(scope="module")
def resident(tmp_path_factory):
    d = tmp_path_factory.mktemp("resident")
    rules = d / "rules.json"
    rules.write_text(json.dumps({"sleep": 12.0, "heard": "holding merges",
                                 "rules": {"ready": {"status": {"is": "waiting", "on": "the owner's hold",
                                                                "says": "held"}}}}))
    env = {"ERGOSTAT_CLAUDE": f"{shlex.quote(sys.executable)} {shlex.quote(str(FAKE))}", "FAKE_RULES": str(rules),
           "FAKE_LOG": str(d / "fake.log"), "CLAUDE_CONFIG_DIR": str(d / "claude")}
    was = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    p = project(d)
    e = start(p)
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        e.close()
        server.shutdown()
        server.server_close()
        for k, v in was.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def panel(pg, id: str):
    return pg.locator(f'article[data-panel="{id}"]')


def test_from_the_diagram_open_its_chat_goes_to_its_conversation_where_words_wait_then_are_its_turn(browser, resident):  # noqa: F811
    """Blocks, click the integrator, Open its chat: its page at its conversation, scrolled to it, the box under it;
    words sent there wait for its next turn (queued, while it is busy), then are its conversation, and are answered."""
    p, url = resident
    pg = opened(browser, url + "/diagrams?view=blocks")
    pg.locator('g[data-id="blk:integrator"]').first.click()
    chat = pg.locator('#detail .block-line a[data-link="chat"]')
    chat.wait_for(timeout=WAIT)
    line = pg.locator("#detail .block-line").inner_text()
    assert line.startswith("Open its chat · Now · Its turns") and "Its page" in line
    hrefs = links_land(browser, pg)                             # each of its links: where it says (#chat, #now, ...)
    assert hrefs[0].endswith("/agents/integrator#chat") and len(hrefs) == 4
    ready(p, "change/1")                                        # its first turn: busy for a few seconds
    chat.click()
    pg.wait_for_url("**/agents/integrator#chat", timeout=WAIT)
    convo = panel(pg, "chat")
    convo.locator(".panel-body", has_text="change/1").wait_for(timeout=WAIT)   # its conversation: the turn under way
    pg.wait_for_function("() => { const r = document.querySelector('article[data-panel=\"chat\"]')?.getBoundingClientRect();"
                         " return r && r.top < window.innerHeight && r.bottom > 0; }", timeout=WAIT)   # scrolled to it
    box = convo.locator("[data-send] textarea")
    assert box.get_attribute("placeholder") == "Say something to integrator"
    box.fill(TEXT)
    convo.locator("[data-send] button", has_text="Send").click()
    convo.locator("[data-sent]").wait_for(timeout=WAIT)
    assert box.input_value() == ""
    (m,) = p.events.query(n=None, type="ergostat.message.received")
    assert m["data"]["text"] == TEXT and m["data"]["about"] == ["block.integrator"] and m["data"]["via"] == "page"
    queue = panel(pg, "queue")                                  # queued while it is busy, yours first
    queue.locator("tbody tr", has_text=TEXT).wait_for(timeout=WAIT)
    assert "message" in queue.locator("tbody tr").first.inner_text()
    convo.locator(".panel-body", has_text=TEXT).wait_for(timeout=60_000)   # its next turn took it
    assert wait_for(lambda: (record.get(p, m["item"]) or {}).get("state") == "answered", 60)
    assert settled(pg) == []
    pg.close()


def test_its_page_has_the_same_conversation_with_the_box(browser, resident):  # noqa: F811
    _, url = resident
    pg = opened(browser, url + "/agents/integrator#chat")
    box = panel(pg, "chat").locator("[data-send] textarea")
    box.wait_for(timeout=WAIT)
    assert box.get_attribute("placeholder") == "Say something to integrator"
    panel(pg, "now").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()
