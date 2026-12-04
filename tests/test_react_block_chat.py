"""Story 13 (docs/stories/13-a-chat-with-a-resident-agent.md): a resident's page has its conversation with a box under it
(C18's ``send:``). Words sent there are an ergostat.message about the block; they wait for its next turn (first among
what waits), then are in its conversation as that turn, and the message is answered. The side panel opens it.

No AI: the resident's session is the stand-in for Claude Code (tests/resident_fake_claude.py), as tests/test_resident.py
runs it; its first turn works a few seconds, so the words wait while it is busy.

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
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401
from tests.test_resident import FAKE, project, ready, start, wait_for

pytest.importorskip("playwright.sync_api")

TEXT = "hold merges until the flaky test is fixed"


@pytest.fixture(scope="module")
def resident(tmp_path_factory):
    d = tmp_path_factory.mktemp("resident")
    rules = d / "rules.json"
    rules.write_text(json.dumps({"sleep": 4.0, "heard": "holding merges",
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


def test_the_side_panel_opens_a_residents_chat(browser, resident):  # noqa: F811
    _, url = resident
    pg = opened(browser, url + "/diagrams?view=blocks")
    pg.locator('g[data-id="blk:integrator"]').first.click()
    pg.locator('#detail .block-line a[data-link="chat"]').wait_for(timeout=WAIT)
    line = pg.locator("#detail .block-line").inner_text()
    assert line.startswith("Open its chat · Now · Its turns") and "Its page" in line
    pg.locator('#detail .block-line a[data-link="chat"]').click()
    pg.wait_for_url("**/agents/integrator#chat", timeout=WAIT)
    panel(pg, "now").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_words_sent_wait_for_its_next_turn_then_are_its_conversation(browser, resident):  # noqa: F811
    p, url = resident
    pg = opened(browser, url + "/agents/integrator#chat")
    ready(p, "change/1")                                        # its first turn: busy for a few seconds
    box = panel(pg, "chat").locator("[data-send] textarea")
    box.wait_for(timeout=WAIT)                                  # (its conversation, once its session has begun)
    assert box.get_attribute("placeholder") == "Say something to integrator"
    box.fill(TEXT)
    panel(pg, "chat").locator("[data-send] button", has_text="Send").click()
    panel(pg, "chat").locator("[data-sent]").wait_for(timeout=WAIT)
    assert box.input_value() == ""
    (m,) = p.events.query(n=None, type="ergostat.message.received")
    assert m["data"]["text"] == TEXT and m["data"]["about"] == ["block.integrator"] and m["data"]["via"] == "page"
    queue = panel(pg, "queue")                                  # waiting while it is busy, the owner's words first
    queue.locator("tbody tr", has_text=TEXT).wait_for(timeout=WAIT)
    assert "message" in queue.locator("tbody tr").first.inner_text()
    panel(pg, "chat").locator(".panel-body", has_text=TEXT).wait_for(timeout=60_000)   # its next turn
    assert wait_for(lambda: (record.get(p, m["item"]) or {}).get("state") == "answered", 60)
    assert settled(pg) == []
    pg.close()
