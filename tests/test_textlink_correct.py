"""The owner's word on a text link from the transcript's margin (the Bible proposal textlink-correct.md): ``POST
/api/textlink/correct`` records one ``ergostat.textlink.corrected`` event about the session, made by whoever the page
says is acting; a public reader is refused; the linker applies it (right, wrong, undo) and the bench scores by it."""

import json

from ergostat import chatlink
from ergostat.chatlink import CORRECTED, Index
from tests.test_chatlink import ITEMS, session
from tests.test_web_access import NAME, _certs, _page, ask, certs, jwt, open_page, page, page_token  # noqa: F401  (fixtures)


def said(p, text="The PDF clipping one and the paste crash are next.", s="session/c1"):
    return p.events.add("claude.message", item=s, data={"messages": [{"role": "assistant", "text": text}]})


def correct(url, t, body, host=None, token=None, **hdr):
    code, got = ask(url, "/api/textlink/correct", host, token, json.dumps(body).encode(), **{"X-Ergostat-Token": t, **hdr})
    return code, json.loads(got or b"{}")


def test_a_correction_is_recorded_about_the_session_as_the_viewers(page):
    p, url = page
    e = said(p)
    t = page_token(ask(url, "/")[1])
    code, got = correct(url, t, {"session": "session/c1", "event": e["id"], "message": 0, "item": "issue/6", "says": "wrong"})
    assert code == 200 and got["recorded"], got
    ev = [x for x in p.events.query(n=None, item="session/c1", type=CORRECTED)]
    assert len(ev) == 1 and ev[0]["data"] == {"event": e["id"], "message": 0, "item": "issue/6", "says": "wrong", "by": "owner"}
    hdr = {"Origin": f"https://{NAME}", "Sec-Fetch-Site": "same-origin"}                     # through the login: its email
    t2 = page_token(ask(url, "/", NAME, jwt())[1])
    code, _ = correct(url, t2, {"session": "session/c1", "event": e["id"], "thinking": 0, "item": "issue/7", "says": "right"},
                      NAME, jwt(), **hdr)
    assert code == 200
    last = p.events.query(n=None, item="session/c1", type=CORRECTED)
    assert any(x["data"].get("by") == "owner@example.org" and x["data"]["thinking"] == 0 for x in last)


def test_a_correction_that_names_no_text_of_the_session_is_refused(page):
    p, url = page
    e = said(p, s="session/c2")
    t = page_token(ask(url, "/")[1])
    base = {"session": "session/c2", "event": e["id"], "message": 0, "item": "issue/6", "says": "right"}
    for bad, code in (({"says": "maybe"}, 400), ({"session": "issue/6"}, 400), ({"message": -1}, 400),
                      ({"thinking": 0}, 400), ({"event": "nope"}, 404), ({"session": "session/c1"}, 404),
                      ({"item": ""}, 400)):
        assert correct(url, t, {**base, **bad})[0] == code, bad
    assert correct(url, "", base)[0] == 403                                                   # only the page may ask
    assert not p.events.query(n=None, item="session/c2", type=CORRECTED)


def test_a_public_reader_cannot_correct(open_page):
    p, url = open_page
    e = said(p)
    t = page_token(ask(url, "/")[1])
    body = {"session": "session/c1", "event": e["id"], "message": 0, "item": "issue/6", "says": "wrong"}
    code, got = correct(url, t, body, NAME, None, **{"Origin": f"https://{NAME}", "Sec-Fetch-Site": "same-origin"})
    assert code == 403 and "read only" in got["error"]
    assert not p.events.query(n=None, item="session/c1", type=CORRECTED)


def cev(seq, says, item="issue/6", **at):
    return {"seq": seq, "data": {"event": "e1", **(at or {"message": 0}), "item": item, "says": says}}


def test_undo_takes_back_the_latest_word_and_an_earlier_one_stands_again():
    k = ("e1", "messages", 0, "issue/6")
    assert chatlink.folded([cev(1, "wrong")]) == {k: "wrong"}
    assert chatlink.folded([cev(1, "wrong"), cev(2, "undo")]) == {}
    assert chatlink.folded([cev(1, "right"), cev(2, "wrong"), cev(3, "undo")]) == {k: "right"}
    assert chatlink.folded([cev(1, "undo"), cev(2, "right")]) == {k: "right"}                 # nothing to take back
    assert chatlink.folded([cev(1, "wrong", thinking=2)]) == {("e1", "thinking", 2, "issue/6"): "wrong"}


def test_undone_the_link_is_inferred_again():
    evs = session(("assistant", "The PDF clipping one and the paste crash are next."))

    class Events:
        @staticmethod
        def query(n=None, item=None, type=None):
            return [{**cev(1, "wrong", "issue/7"), "item": "session/s"}, {**cev(2, "undo", "issue/7"), "item": "session/s"}]

    class P:
        events = Events()

    got = {x["item"]: x for x in chatlink.refers(P(), evs, ITEMS)["e1"]}
    assert "issue/7" in got and got["issue/7"]["method"] != "owner"


def test_the_bench_sets_each_correction_beside_the_method_that_made_the_link():
    evs = session(("assistant", "The PDF clipping one and the paste crash are next."))
    fixed = {("e1", "messages", 0, "issue/7"): "wrong", ("e1", "messages", 0, "issue/12"): "right"}
    got = {j["item"]: j for j in chatlink.judged(evs, Index(ITEMS), fixed)}
    assert got["issue/7"]["says"] == "wrong" and got["issue/7"]["confidence"] >= chatlink.SHOWN
    assert got["issue/7"]["method"] in got["issue/7"]["methods"]
    assert got["issue/12"]["method"] is None and got["issue/12"]["confidence"] is None       # one the owner added: a miss
