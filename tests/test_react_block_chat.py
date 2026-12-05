"""Story 13 (docs/stories/13-a-chat-with-a-resident-agent.md) with the dialog (docs/bible/proposals/dialogs.md, approved
2026-12-04): the side panel's Open its chat opens a resident's conversation beside the Blocks diagram (rule 3: one
panel; the diagram is the state; about this part), not on its page. It is a chat (C18 with ``send:``): oldest first in
a box of a fixed height, the box under it; words sent there are an ergostat.message about the block, drawn grey at the
bottom while they wait for its next turn, then are that turn. Escape blurs a box with words in it before it closes the
dialog; scrolled up, new turns say "N new turns ↓". The agent page's own ``chat`` is the same chat, in place.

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
CHAT = "/agents/integrator#chat"


@pytest.fixture(scope="module")
def resident(tmp_path_factory):
    d = tmp_path_factory.mktemp("resident")
    rules = d / "rules.json"
    rules.write_text(json.dumps({"sleep": 12.0, "heard": "holding merges", "prose": "I held what is ready.",
                                 "rules": {"ready": {"status": {"is": "waiting", "on": "the owner's hold",
                                                                "state": "ready", "says": "held"}}}}))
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


SEEN = {"n": 0}


@pytest.fixture
def session(resident):
    """The resident with a session of its own, whichever test asks first (each test stands alone, on any worker): a
    change made ready wakes it, and its first turn is recorded."""
    p, url = resident
    if not p.events.query(n=1, type="claude.message"):
        SEEN["n"] += 1
        ready(p, f"change/{SEEN['n']}")
        assert wait_for(lambda: p.events.query(n=1, type="claude.message"), 90)
    return p, url


def panel(pg, id: str):
    return pg.locator(f'article[data-panel="{id}"]')


def busy(p, id: str) -> None:
    """A change made ready: its next turn, 12 seconds, starts (so what is sent now waits)."""
    ready(p, id)
    n = len(p.events.query(n=None, type="ergostat.resident.turn"))
    assert wait_for(lambda: len(p.events.query(n=None, type="ergostat.resident.turn")) > n, 30)


def open_chat(pg):
    """Blocks, the integrator clicked, Open its chat: the dialog."""
    pg.locator('g[data-id="blk:integrator"]').first.click()
    chat = pg.locator('#detail .block-line a[data-link="chat"]')
    chat.wait_for(timeout=WAIT)
    chat.click()
    sheet = pg.locator("#dialog")
    sheet.locator('[data-dialog-panel="chat"] [data-send] textarea').wait_for(timeout=WAIT)
    return sheet


def test_rule_3_open_its_chat_opens_a_dialog_over_the_diagram_where_words_wait_then_are_its_turn(browser, session):  # noqa: F811
    """Rule 3 (one panel; about this part): Open its chat opens the agent page's `chat` as a large dialog centred over
    Blocks (the owner, 2026-12-05: "it should open as a dialog box and not part of the right side-bar"), modal; the
    diagram stays under it; the conversation oldest first in its box, the send box under it, focused; words sent show
    at once under *you*, waiting for its answer, then are its turn, and are answered."""
    p, url = session
    pg = opened(browser, url + "/diagrams?view=blocks")
    pg.locator('g[data-id="blk:integrator"]').first.click()
    pg.locator('#detail .block-line a[data-link="chat"]').wait_for(timeout=WAIT)
    line = pg.locator("#detail .block-line").inner_text()
    assert line.startswith("Open its chat · Now · Its turns") and "Its page" in line
    hrefs = links_land(browser, pg)                             # each of its links: where it says (#chat, #now, ...)
    assert hrefs[0].endswith(CHAT) and len(hrefs) == 4
    sheet = open_chat(pg)
    assert "/diagrams" in pg.url and "dialog=" in pg.url and "%2Fagents%2Fintegrator%23chat" in pg.url
    assert pg.locator("#detail").is_hidden()                    # one thing at the right edge
    assert sheet.get_attribute("role") == "dialog" and sheet.get_attribute("aria-modal") == "true"
    assert sheet.locator("[data-dialog-kind]").inner_text() == "integrator · agent"
    assert sheet.locator("[data-dialog-title]").inner_text() == "Its conversation"
    assert sheet.locator("[data-dialog-page]").get_attribute("href").endswith(CHAT)
    # centred over the page, large; the diagram stays under it
    box, vw = sheet.bounding_box(), pg.viewport_size["width"]
    assert abs(box["x"] + box["width"] / 2 - vw / 2) <= 2 and box["width"] >= 0.6 * vw
    assert pg.locator("#main svg.canvas").first.is_visible()
    # a chat: oldest first, in a scroll box, the send box under it, focused (a wide screen, Open its chat)
    scroll = sheet.locator("[data-chat-scroll]")
    turns = [int(t) for t in scroll.locator("[data-turn]").evaluate_all("els => els.map(e => e.dataset.turn)")]
    assert turns and turns == sorted(turns)
    area = sheet.locator("[data-send] textarea")
    assert area.bounding_box()["y"] >= scroll.bounding_box()["y"] + scroll.bounding_box()["height"] - 1
    pg.wait_for_function("document.activeElement?.closest('[data-send]') != null", timeout=WAIT)
    assert area.get_attribute("placeholder") == "Say something to integrator"
    busy(p, "change/20")                                        # its next turn under way: what is sent now waits
    area.fill(TEXT)
    sheet.locator("[data-send] button", has_text="Send").click()
    sheet.locator("[data-sent]").wait_for(timeout=WAIT)
    assert area.input_value() == ""
    (m,) = [x for x in p.events.query(n=None, type="ergostat.message.received") if x["data"]["text"] == TEXT]
    assert m["data"]["about"] == ["block.integrator"] and m["data"]["via"] == "page"
    waiting = scroll.locator("[data-waiting]", has_text=TEXT)   # at the bottom, in ink, until its turn takes it
    waiting.wait_for(timeout=WAIT)
    assert "waiting for its answer" in waiting.inner_text()
    scroll.locator(".transcript-batch", has_text=TEXT).wait_for(timeout=60_000)   # its next turn took it: under *you*
    waiting.wait_for(state="detached", timeout=WAIT)
    assert wait_for(lambda: (record.get(p, m["item"]) or {}).get("state") == "answered", 60)
    assert settled(pg) == []
    pg.close()


def test_escape_blurs_a_box_with_words_first_then_closes_and_focus_goes_back(browser, session):  # noqa: F811
    """The one Escape order: a send box with words in it first (blurred, the words kept), then the dialog; closing
    never leaves the page, and focus goes back to the part it was about (its opener is gone). The chat is modal (the
    owner, 2026-12-05): the page's menus are under it, out of reach while it is open, and a click outside closes it."""
    _, url = session
    pg = opened(browser, url + "/diagrams?view=blocks")
    sheet = open_chat(pg)
    area = sheet.locator("[data-send] textarea")
    area.fill("a draft")
    area.focus()
    pg.keyboard.press("Escape")                                 # the box: blurred, its words kept, the dialog open
    assert sheet.is_visible() and area.input_value() == "a draft"
    assert not pg.evaluate("document.activeElement?.tagName === 'TEXTAREA'")
    pg.keyboard.press("Escape")                                 # then the dialog
    sheet.wait_for(state="hidden", timeout=WAIT)
    assert "dialog=" not in pg.url and "/diagrams" in pg.url
    assert pg.evaluate("document.activeElement?.closest('svg.canvas') != null")   # back to the diagram
    sheet = open_chat(pg)                                       # a click outside it: closed, the page stays
    pg.mouse.click(8, pg.viewport_size["height"] - 8)
    sheet.wait_for(state="hidden", timeout=WAIT)
    assert "dialog=" not in pg.url and "/diagrams" in pg.url
    assert settled(pg) == []
    pg.close()


@pytest.mark.slow
def test_scrolled_up_new_turns_say_so_and_jump_to_the_newest(browser, session):  # noqa: F811
    """Following only at the bottom: scrolled up, a new turn is not scrolled to; "N new turns ↓" says it, and goes
    there."""
    p, url = session
    pg = opened(browser, url + "/diagrams?view=blocks&dialog=" + CHAT.replace("/", "%2F").replace("#", "%23"))
    scroll = pg.locator("#dialog [data-chat-scroll]")
    scroll.locator("[data-turn]").first.wait_for(timeout=WAIT)
    pg.add_style_tag(content="#dialog .dialog-body .transcript-scroll { flex: 0 0 60px; min-height: 0; }")   # (short: it scrolls)
    pg.wait_for_function("() => { const s = document.querySelector('#dialog [data-chat-scroll]');"
                         " return s && s.scrollHeight > s.clientHeight + 30; }", timeout=WAIT)
    scroll.evaluate("s => { s.scrollTop = 0; s.dispatchEvent(new Event('scroll')); }")
    n = int(scroll.locator("[data-turn]").last.get_attribute("data-turn"))
    ready(p, "change/30")                                       # a new turn
    jump = pg.locator("#dialog [data-new-turns]")
    jump.wait_for(timeout=60_000)
    assert jump.inner_text().endswith("new turn ↓") or jump.inner_text().endswith("new turns ↓")
    assert int(scroll.locator("[data-turn]").last.get_attribute("data-turn")) > n
    assert scroll.evaluate("s => s.scrollTop") < 10          # not followed: the reader is where they were
    assert "new turn" in pg.locator("#dialog [data-chat-live]").inner_text()   # said politely
    jump.click()
    pg.wait_for_function("() => { const s = document.querySelector('#dialog [data-chat-scroll]');"
                         " return s.scrollHeight - s.scrollTop - s.clientHeight < 50; }", timeout=WAIT)
    jump.wait_for(state="detached", timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_its_page_has_the_same_chat_in_place(browser, session):  # noqa: F811
    """Rule 3's never: on the agent page its own `chat` is a panel in place, the same chat (oldest first, the box under
    a box of a fixed height); Open its chat with Cmd goes there."""
    _, url = session
    pg = opened(browser, url + CHAT)
    chat = panel(pg, "chat")
    area = chat.locator("[data-send] textarea")
    area.wait_for(timeout=WAIT)
    assert area.get_attribute("placeholder") == "Say something to integrator"
    scroll = chat.locator("[data-chat-scroll]")
    assert 500 <= scroll.bounding_box()["height"] <= 600         # height: 560
    assert area.bounding_box()["y"] >= scroll.bounding_box()["y"] + scroll.bounding_box()["height"] - 1
    turns = [int(t) for t in scroll.locator("[data-turn]").evaluate_all("els => els.map(e => e.dataset.turn)")]
    assert turns and turns == sorted(turns)
    panel(pg, "now").wait_for(timeout=WAIT)
    assert pg.locator("#dialog").is_hidden()
    assert settled(pg) == []
    pg.close()


@pytest.mark.slow
def test_cmd_enter_sends_and_its_answer_is_its_words_under_its_name(browser, session):  # noqa: F811
    """The box sends on Enter (Cmd or Ctrl+Enter too) as on Send, Shift+Enter a new line; the turn's reply is drawn as what it says (the owner,
    2026-12-04: "I don't want to read JSON"): its words and its answer under its name, each status one line with its
    claim's verdict a word, the JSON lines a click away."""
    p, url = session
    pg = opened(browser, url + CHAT)
    chat = panel(pg, "chat")
    area = chat.locator("[data-send] textarea")
    area.wait_for(timeout=WAIT)
    assert chat.locator("[data-send] .transcript-send-hint").inner_text() == "↵ sends · ⇧↵ a new line"
    h = area.bounding_box()["height"]
    area.fill("are you there?\n" + "\n".join("line" for _ in range(2)))
    area.press("End")
    area.press("Shift+Enter")                                      # a new line, nothing sent
    area.type("line")
    assert area.input_value().count("\n") == 3
    assert area.bounding_box()["height"] > h                       # it grows with its words
    area.press("Meta+Enter")
    chat.locator("[data-sent]").wait_for(timeout=WAIT)
    assert area.input_value() == ""
    (m,) = [x for x in p.events.query(n=None, type="ergostat.message.received")
            if x["data"]["text"].startswith("are you there?")]
    answer = chat.locator(f"[data-answer='{m['item']}']")
    answer.wait_for(timeout=60_000)
    assert "heard: holding merges" in answer.inner_text()
    reply = chat.locator("[data-reply]", has=pg.locator(f"[data-answer='{m['item']}']"))
    assert reply.locator("[data-who]").inner_text().lower() == "integrator, ai agent"   # its rung (invariant 4)
    assert "I held what is ready." in reply.inner_text() and '"answer"' not in reply.inner_text()
    status = reply.locator("[data-status]").first
    assert "waiting on the owner's hold" in status.inner_text()
    status.locator("[data-verdict]").wait_for(timeout=60_000)      # (the claim checked after the run)
    reply.locator("[data-show-raw]").click()
    assert f'"message": "{m["item"]}"' in reply.locator("[data-reply-raw]").inner_text()
    assert settled(pg) == []
    pg.close()


@pytest.mark.slow
def test_what_is_sent_shows_at_once_and_its_answer_comes_without_a_reload(browser, session):  # noqa: F811
    """The owner, 2026-12-05: "when I send a message it doesn't show up in the chat until after the agent has
    responded". Sent with Enter while its turn is busy: the words are in the conversation at once, under *you*, with
    "waiting for its answer" in plain words, before anything answered them; the answer is then drawn in the same page,
    never reloaded; Escape closes the dialog."""
    p, url = session
    pg = opened(browser, url + "/diagrams?view=blocks")
    loads = []
    pg.on("framenavigated", lambda f: loads.append(f.url) if f == pg.main_frame else None)
    sheet = open_chat(pg)
    scroll = sheet.locator("[data-chat-scroll]")
    area = sheet.locator("[data-send] textarea")
    text = "which change are you on right now?"
    busy(p, "change/40")                                        # its turn under way: the answer is seconds off
    navs = len(loads)
    area.fill(text)
    area.press("Enter")
    mine = scroll.locator("[data-pending]", has_text=text)
    mine.wait_for(timeout=2_000)                                # at once: not after its answer
    assert area.input_value() == ""
    assert mine.locator(".transcript-you").inner_text().strip() == text
    mine.locator("[data-state=waiting]").wait_for(timeout=WAIT)
    (m,) = [x for x in p.events.query(n=None, type="ergostat.message.received") if x["data"]["text"] == text]
    assert (record.get(p, m["item"]) or {}).get("state") != "answered"      # drawn before anything answered it
    assert mine.locator("[data-state=waiting]").inner_text().startswith("waiting for its answer")
    assert scroll.locator("[data-turn]", has_text=text).count() == 0
    # its answer: drawn under it, or its turn (which took the words) with its reply, without a reload
    pg.wait_for_function("""(t) => { const d = document.querySelector('#dialog');
      if (d.querySelector('[data-pending=answered] [data-answer]')) return true;
      return [...d.querySelectorAll('[data-turn]')].some((x) => x.textContent.includes(t) && x.querySelector('[data-reply], .transcript-them')); }""",
                         arg=text, timeout=90_000)
    assert len(loads) == navs                                   # no reload
    assert sheet.is_visible()
    sheet.locator("[data-send] textarea").blur()
    pg.keyboard.press("Escape")
    sheet.wait_for(state="hidden", timeout=WAIT)
    assert settled(pg) == []
    pg.close()
