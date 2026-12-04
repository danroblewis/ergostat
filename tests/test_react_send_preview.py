"""A send box (C18's ``send:``, docs/bible/proposals/transcript-send.md) drawn where a panel is not live sends nothing:
the panel editor's preview of the resident's conversation, and its dashboard while it is edited, show the box disabled
with "Sending is off in a preview." and record no ergostat.message.

examples/resident-integrator, its feed running, its integrator the scripted stand-in for Claude Code
(tests/resident_fake_claude.py), so it has a session and a conversation; no AI.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_send_preview.py
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.spec.engine import Engine
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401
from tests.test_resident import FAKE, wait_for

pytest.importorskip("playwright.sync_api")

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "resident-integrator"
TEXT = "this is only a preview"


@pytest.fixture(scope="module")
def integrator(tmp_path_factory):
    d = tmp_path_factory.mktemp("send-preview")
    root = d / "m"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("state"))
    rules = d / "rules.json"
    rules.write_text(json.dumps({"sleep": 0.5, "heard": "noted"}))
    env = {"ERGOSTAT_CLAUDE": f"{shlex.quote(sys.executable)} {shlex.quote(str(FAKE))}", "FAKE_RULES": str(rules),
           "FAKE_LOG": str(d / "fake.log"), "CLAUDE_CONFIG_DIR": str(d / "claude")}
    was = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    p = Project(mdl.load(root))
    e = Engine(p, say=lambda _: None)
    e.start_all()
    server, url = web.serve(p, 0)
    try:
        # its feed's first requests wake it: a session, a conversation to draw
        assert wait_for(lambda: p.events.query(n=1, type="claude.message"), 90)
        yield p, url
    finally:
        e.close()
        server.shutdown()
        server.server_close()
        for k, v in was.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def _inert(box, pg, p):
    """The box drawn, disabled, saying so; words forced into it and Send forced send nothing."""
    area = box.locator("textarea")
    area.wait_for(timeout=WAIT)
    assert area.is_disabled()
    assert box.locator("[data-send-preview]").inner_text() == "Sending is off in a preview."
    send = box.get_by_role("button", name="Send")
    assert send.is_disabled()
    # (as if it were not disabled: the words set as React sees typing, then each way it sends)
    area.evaluate("(el, t) => { el.disabled = false; Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')"
                  ".set.call(el, t); el.dispatchEvent(new Event('input', {bubbles: true})); }", TEXT)
    assert area.input_value() == TEXT
    area.press("Control+Enter")
    area.press("Meta+Enter")
    send.evaluate("(el) => { el.disabled = false; el.click(); }")
    pg.wait_for_timeout(1500)
    assert p.events.query(n=None, type="ergostat.message.received") == []


def test_the_panel_editor_s_preview_of_its_conversation_sends_nothing(browser, integrator):  # noqa: F811
    p, url = integrator
    pg = opened(browser, url + "/agents/integrator")
    chat = pg.locator('article[data-panel="chat"]')
    chat.locator("[data-send] textarea").wait_for(timeout=WAIT)          # live: its box works
    assert chat.locator("[data-send] textarea").is_enabled()
    pg.get_by_role("button", name="Edit", exact=True).first.click()
    pg.get_by_role("toolbar", name="Editing this dashboard").wait_for(timeout=WAIT)
    _inert(pg.locator('article[data-panel="chat"] [data-send]'), pg, p)  # the dashboard while edited: a preview
    pg.get_by_role("button", name="Edit Its conversation").click()
    editor = pg.locator("[aria-label='Edit panel']")
    editor.wait_for(timeout=WAIT)
    _inert(editor.locator("[aria-label='The panel as it will draw'] [data-send]"), pg, p)
    assert settled(pg) == []
    pg.close()
