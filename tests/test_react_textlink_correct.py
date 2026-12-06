"""The owner corrects a text link in the transcript's margin (the Bible proposal textlink-correct.md, `notes: {shown:
true, correct: true}` on a session's page): an inferred *refers to* note gains `right · not this` on hover; `right`
redraws it upright as `refers to, you said`, `not this` takes the line away with `undo` in its place, and each is one
`ergostat.textlink.corrected` event about the session, the owner's."""

from __future__ import annotations

import time
from urllib.parse import quote

import pytest

from ergostat.chatlink import CORRECTED, SAYS, folded
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401
from tests.test_react_transcript import NOTED, notes_site as _notes_site  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")


@pytest.fixture(scope="module")
def site(_notes_site):
    """The notes site, its stand-in linker given the owner's corrections as the real one applies them (chatlink.refers:
    a link said wrong is not given, one said right is the owner's)."""
    import ergostat
    linker = ergostat.chatlink                                             # (the stand-in: what the route reads of it)
    linker.CORRECTED, linker.SAYS = CORRECTED, SAYS
    given = linker.refers

    def refers(p, evs):
        sessions = {str(e.get("item")) for e in evs if str(e.get("item") or "").startswith("session/")}
        fixed = {}
        for s in sessions:
            fixed.update(folded(sorted(p.events.query(n=None, item=s, type=CORRECTED), key=lambda c: c.get("seq") or 0)))
        out = {}
        for eid, links in given(p, evs).items():
            mine = []
            for x in links:
                k = (eid, "thinking", x["thinking"], x["item"]) if x.get("thinking") is not None else \
                    (eid, "messages", x["message"], x["item"])
                if fixed.get(k) != "wrong":
                    mine.append({**x, "method": "owner", "confidence": 1.0} if fixed.get(k) == "right" else x)
            out[eid] = mine
        return out
    linker.refers = refers
    yield _notes_site
    linker.refers = given


def recorded(p_url, says, n=1):
    """The corrections recorded so far (the page's writes are read back through the record's own events API)."""
    import json
    import urllib.request
    end = time.time() + 10
    while True:
        with urllib.request.urlopen(f"{p_url}/api/events?type={CORRECTED}&n=50", timeout=10) as r:
            got = json.loads(r.read())
        evs = [e for e in (got.get("events") if isinstance(got, dict) else got) or [] if e.get("type") == CORRECTED]
        if len([e for e in evs if e["data"]["says"] == says]) >= n or time.time() > end:
            return evs
        time.sleep(0.2)


def text(loc) -> str:
    return " ".join(loc.inner_text().split())


def until(loc, want: str) -> str:
    """Its words once they are ``want`` (the transcript is asked again after a write), or as they are at the end."""
    end = time.time() + WAIT / 1000
    while (got := text(loc)) != want and time.time() < end:
        time.sleep(0.1)
    return got


def test_the_owner_says_a_link_is_right_or_not_this_and_can_undo_it(browser, site):
    pg = opened(browser, site + f"/item/{quote(NOTED, safe='')}")
    t = pg.locator(".panel-kind-transcript .transcript")
    note = t.locator(".transcript-them [data-notes] [data-note-item='ticket/2']")
    note.wait_for(timeout=WAIT)
    assert text(note) == "ticket/2 refers to, words"                       # the words wait for a hover
    note.hover()
    assert text(note) == "ticket/2 refers to, words right · not this"
    assert note.locator("[data-say='right']").evaluate("e => getComputedStyle(e).fontStyle") == "normal"
    note.locator("[data-say='right']").click()                             # right: upright, the owner's
    pg.wait_for_function("() => document.querySelector(\".transcript-them [data-note-item='ticket/2']\")?.dataset.said === 'right'",
                         timeout=WAIT)
    pg.mouse.move(0, 0)
    assert text(note) == "ticket/2 refers to, you said"
    assert note.evaluate("e => getComputedStyle(e).fontStyle") == "normal"
    evs = recorded(site, "right")
    assert [(e["item"], e["data"]["item"], e["data"]["message"], e["data"]["by"]) for e in evs] == \
        [(NOTED, "ticket/2", 0, "owner")]
    note.hover()                                                           # and undone: inferred again
    note.locator("[data-say='undo']").click()
    pg.wait_for_function("() => !document.querySelector(\".transcript-them [data-note-item='ticket/2']\")?.dataset.said",
                         timeout=WAIT)
    pg.mouse.move(0, 0)
    assert until(note, "ticket/2 refers to, words") == "ticket/2 refers to, words"
    assert note.evaluate("e => getComputedStyle(e).fontStyle") == "italic"
    assert recorded(site, "undo")[-1]["data"]["says"] == "undo"

    mused = t.locator(".transcript-call-noted:has(.transcript-fold) [data-note-item='ticket/1']")   # beside its thinking
    mused.hover()
    mused.locator("[data-say='not this']").click()                         # not this: the line goes, undo in its place
    gone = t.locator(".transcript-call-noted:has(.transcript-fold) [data-said='wrong'][data-note-item='ticket/1']")
    gone.wait_for(timeout=WAIT)
    assert text(gone) == "undo"
    wrong = [e for e in recorded(site, "wrong") if e["data"]["says"] == "wrong"]
    assert wrong and wrong[-1]["data"]["thinking"] == 0 and wrong[-1]["data"]["item"] == "ticket/1"
    pg.wait_for_timeout(2500)                                              # (asked again: still its undo, never the link)
    assert gone.count() == 1 and t.locator("[data-how='refers'][data-note-item='ticket/1']").count() == 0
    gone.locator("[data-say='undo']").click()
    back = t.locator(".transcript-call-noted:has(.transcript-fold) [data-how='refers'][data-note-item='ticket/1']")
    back.wait_for(timeout=WAIT)
    pg.mouse.move(0, 0)
    assert text(back) == "ticket/1 refers to, words"
    assert settled(pg) == []
    pg.close()
