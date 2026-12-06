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
    # the call toolu_01 asked for an action (its tool_use), whose command recorded one event on a thing (caused by it)
    asked = p.events.add("ergostat.action.requested", item="ergostat.action/a1", source="worker",
                         data={"action": "label", "args": {}, "session": ITEM, "tool_use": "toolu_01"})
    p.events.add("thing.labelled", item="thing/7", source="worker", data={"label": "old"})
    p.events.add("thing.labelled", item="thing/7", source="worker", causedby=asked["id"], data={"label": "new"})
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


def test_a_call_says_the_item_it_acted_on_and_the_fields_it_changed(browser, site):
    """The owner (2026-12-05): under a call that asked for an action, quietly, the item its action's events changed, a
    link to its page, and each field they changed, before and after; a call that acted on nothing says nothing."""
    pg = opened(browser, site + f"/item/{quote(ITEM, safe='')}")
    t = drawn(pg)
    notes = t.locator(".transcript-call[data-call='Bash'] [data-notes]")
    assert notes.locator("[data-note-item='thing/7'] a").get_attribute("href") == "/item/thing/7"
    assert " ".join(notes.inner_text().split()) == "thing/7 by id, its action label old → new"   # how it was linked
    assert t.locator("[data-notes]").count() == 1
    pg.close()


# ---- a resident's reply (ergostat/resident/protocol.py): its JSON lines drawn as what they say

RESIDENT = "session/integrator-tx2"
MESSAGE = "ergostat.message/m1"
STATUSES = [{"item": "change/1", "is": "done", "state": "merged", "says": "Merged into main."},
            {"item": "change/3", "is": "done", "state": "merged", "says": "Merged into main."},
            {"item": "change/8", "is": "waiting", "on": "builder", "says": "A builder took it."}]
REPLY = "\n".join(["Both are already merged. It duplicates nothing.",
                   *(json.dumps({"status": s}) for s in STATUSES),
                   json.dumps({"answer": {"message": MESSAGE, "says": "Hello. Nothing is **waiting** on me."}}),
                   '{"status": {"item": "change/9", "is": "maybe"}}'])           # (not a status read: shown as written)
TURN = (f"Turn 1 of integrator (woken by: chat).\n\n## From the owner (1)\n- {MESSAGE} from you at 10:00:00: hello\n\n"
        "## Items you are responsible for: 3\n")


@pytest.fixture(scope="module")
def resident_site(tmp_path_factory):
    from ergostat.resident import protocol
    p = project_with_items(tmp_path_factory.mktemp("resident-transcript") / EXAMPLE)
    p.events.add("session.started", item=RESIDENT, source="integrator", data={"role": "integrator", "model": "sonnet",
                                                                              "block": "integrator"})
    seen: set = set()
    p.events.add_many([{**tr.line_event(RESIDENT, json.dumps(x), n, "g.jsonl", seen, time.time()), "source": "integrator"}
                       for n, x in enumerate([line("user", TURN, "u1"),
                                              line("assistant", [{"type": "text", "text": REPLY}], "a1", "u1",
                                                   {"input_tokens": 10, "output_tokens": 60}, "m1")], 1)])
    for i, (s, verdict) in enumerate(zip(STATUSES[:2], ("verified", "contradicted"), strict=True)):
        rec = {k: v for k, v in s.items() if k != "item"}
        cid = f"ergostat.claim/c{i}"
        made = p.events.add("ergostat.claim.made", item=cid, source="integrator",
                            data={"says": protocol.words(s["item"], rec), "about": {"item": s["item"]},
                                  "check": {"state": "merged"}, "block": "integrator", "session": RESIDENT})
        p.events.add(f"ergostat.claim.{verdict}", item=cid, source="ergostat", causedby=made["id"],
                     data={"verdict": verdict, "why": "", "evidence": {}})
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_a_residents_reply_is_drawn_as_what_it_says_not_as_json(browser, resident_site):
    """The owner (2026-12-04): "I don't want to read JSON". The answer is the agent's words under its name; each
    status one line, the item a link, its verdict a word (contradicted in red, with the word); a line that does not
    read stays as written; the lines themselves a click away (show raw)."""
    pg = opened(browser, resident_site + f"/item/{quote(RESIDENT, safe='')}")
    t = drawn_one(pg)
    reply = t.locator("[data-reply]")
    assert reply.locator("[data-who]").inner_text() == "integrator, AI agent"           # the name and its rung, once
    text = reply.inner_text()
    assert "Both are already merged" in text and '{"status": {"item": "change/1"' not in text and '"answer"' not in text
    answer = reply.locator(f"[data-answer='{MESSAGE}']")
    assert answer.locator("strong", has_text="waiting").count() == 1                     # its words, as Markdown
    assert "Hello. Nothing is" in answer.inner_text() and "answering" not in answer.inner_text()   # (asked this turn)
    one = reply.locator("[data-status='change/1']")
    assert one.locator("a", has_text="change/1").count() == 1
    assert "done, now merged" in one.inner_text() and "Merged into main." in one.inner_text()
    assert one.locator("[data-verdict='verified']").inner_text() == "verified"
    bad = reply.locator("[data-status='change/3'] [data-verdict='contradicted']")
    assert bad.inner_text() == "contradicted"
    red = pg.evaluate("(() => { const s = document.createElement('span'); s.style.color = 'var(--bad)';"
                      " document.body.appendChild(s); const c = getComputedStyle(s).color; s.remove(); return c; })()")
    assert bad.evaluate("e => getComputedStyle(e).color") == red
    assert one.locator("[data-verdict]").evaluate("e => getComputedStyle(e).color") != red
    waiting = reply.locator("[data-status='change/8']")
    assert "waiting on builder" in waiting.inner_text() and waiting.locator("[data-verdict]").count() == 0
    assert '"is": "maybe"' in reply.locator(".transcript-md").first.inner_text()           # not read: shown raw
    assert reply.locator("[data-reply-raw]").count() == 0
    reply.locator("[data-show-raw]").click()
    raw = reply.locator("[data-reply-raw]").inner_text()
    assert '{"status": {"item": "change/1"' in raw and '"answer"' in raw and len(raw.splitlines()) == 4
    assert settled(pg) == []
    pg.close()


def drawn_one(pg):
    t = pg.locator(".panel-kind-transcript .transcript")
    t.locator("[data-reply]").wait_for(timeout=WAIT)
    return t


# ---- the margin's notes (ergostat/chatnotes.py): how each was linked, said; the inferred ones in italic

NOTED = "session/desk-tx3"


@pytest.fixture(scope="module")
def notes_site(tmp_path_factory):
    import sys
    import types
    p = project_with_items(tmp_path_factory.mktemp("notes-transcript") / EXAMPLE)
    now = time.time()
    p.events.add("session.started", item=NOTED, source="desk", data={"role": "desk", "model": "sonnet", "block": "desk"},
                 at=now - 100)
    run = "run-n1"
    p.events.add("ergostat.resident.turn", item="ergostat.resident/desk", source="ergostat", at=now - 95,
                 data={"turn": 1, "run": run, "session": NOTED, "blocks": {"desk": {"run": run, "items": ["ticket/2"]}}})
    seen: set = set()
    lines = [line("user", "Turn 1 of desk.", "u1"),
             line("assistant", [{"type": "thinking", "thinking": "The second ticket waits."}], "a0", "u1"),
             line("assistant", [{"type": "text", "text": "I will look at the second ticket."}], "a1", "a0",
                  {"input_tokens": 10, "output_tokens": 6}, "m1"),
             line("assistant", [{"type": "tool_use", "id": "toolu_n1", "name": "Bash",
                                 "input": {"command": "ergostat item ticket/2"}}], "a2", "a1"),
             line("user", [{"type": "tool_result", "tool_use_id": "toolu_n1", "content": "ticket/2 opened"}], "r1", "a2")]
    from datetime import UTC, datetime
    for n, x in enumerate(lines, 1):                                # (said now, not on the fixed day line() says)
        x["timestamp"] = datetime.fromtimestamp(now - 90 + n, UTC).isoformat().replace("+00:00", "Z")
    evs = [{**tr.line_event(NOTED, json.dumps(x), n, "n.jsonl", seen, now - 90 + n), "source": "desk"}
           for n, x in enumerate(lines, 1)]
    p.events.add_many(evs)
    p.events.add("ergostat.resident.turned", item="ergostat.resident/desk", source="ergostat", at=now - 80,
                 data={"turn": 1, "run": run, "session": NOTED})
    p.events.add("ticket.working", item="ticket/2", source="board", data={"state": "working"}, at=now - 70)   # a sensor's
    said = next(e["id"] for e in evs if e["type"] == "claude.message" and e["data"]["messages"][0]["role"] == "assistant")
    linker = types.ModuleType("ergostat.chatlink")                 # (another's text linker, stood in for: its contract)
    thought = next(e["id"] for e in evs if e["type"] == "claude.thinking")
    linker.refers = lambda p, evs: {said: [{"item": "ticket/2", "method": "words", "confidence": 0.6, "message": 0,
                                            "span": None}],
                                    thought: [{"item": "ticket/1", "method": "words", "confidence": 0.5, "message": -1,
                                               "thinking": 0, "span": [4, 10]}]}
    import ergostat
    was = sys.modules.get("ergostat.chatlink")
    had = ergostat.__dict__.get("chatlink")             # (`from . import chatlink` reads the package's name first:
    sys.modules["ergostat.chatlink"] = linker           #  the real linker, once imported by an earlier test here)
    ergostat.chatlink = linker
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()
        if was is None:
            sys.modules.pop("ergostat.chatlink", None)
        else:
            sys.modules["ergostat.chatlink"] = was
        if had is None:
            ergostat.__dict__.pop("chatlink", None)
        else:
            ergostat.chatlink = had


def test_the_margin_says_how_each_note_was_linked_and_marks_the_inferred(browser, notes_site):
    """The owner (2026-12-05): a call's items by id, a stretch held as a frame, a change seen afterwards and what the
    words refer to (both inferred, in italic, invariant 11), each saying how it was linked."""
    pg = opened(browser, notes_site + f"/item/{quote(NOTED, safe='')}")
    t = pg.locator(".panel-kind-transcript .transcript")
    t.locator("[data-notes]").first.wait_for(timeout=WAIT)
    call = t.locator(".transcript-call[data-call='Bash'] [data-notes]")
    exact = call.locator("[data-how='id']")
    assert " ".join(exact.inner_text().split()) == "ticket/2 by id, named in it"
    after = call.locator("[data-how='seen']")
    assert " ".join(after.inner_text().split()) == "ticket/2 seen afterwards state opened → working"
    assert after.evaluate("e => getComputedStyle(e).fontStyle") == "italic"
    assert exact.evaluate("e => getComputedStyle(e).fontStyle") == "normal"
    frame = t.locator("[data-turn='1'] [data-frames]")
    assert " ".join(frame.locator("[data-frame-label='ticket/2']").inner_text().split()) == "ticket/2 held, by desk"
    assert frame.locator("[data-frame='ticket/2']").count() == 1
    refers = t.locator(".transcript-them [data-notes] [data-how='refers']")
    assert " ".join(refers.inner_text().split()) == "ticket/2 refers to, words"
    assert refers.evaluate("e => getComputedStyle(e).fontStyle") == "italic"
    mused = t.locator(".transcript-call-noted:has(.transcript-fold) [data-how='refers']")   # beside its thinking
    assert " ".join(mused.inner_text().split()) == "ticket/1 refers to, words"
    assert settled(pg) == []
    pg.close()
