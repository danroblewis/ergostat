"""Which items a session's words refer to (ergostat/chatlink): each method on small made-up texts, the contract the
transcript's margin reads (``refers``), and a resident's session with the scripted stand-in saying what it is about to
do in its own words. Always inferred: no link says it is exact (invariant 11)."""

from ergostat import chatlink
from ergostat.chatlink import Index, link_texts, words
from tests.test_resident import LAST, SAID, events, fake, state_of, wait_for  # noqa: F401  (its fixtures)
from tests.test_resident_agent import project

ITEMS = [
    {"id": "issue/1", "kind": "issue", "fields": {"title": "Saving a draft twice loses the first version", "by": "ana"}},
    {"id": "issue/2", "kind": "issue", "fields": {"title": "How do I export to PDF?", "by": "ben"}},
    {"id": "issue/3", "kind": "issue", "fields": {"title": "The date picker shows the wrong month in December", "by": "cleo"}},
    {"id": "issue/6", "kind": "issue", "fields": {"title": "Exported PDF cuts off the last column of tables", "by": "fay"}},
    {"id": "issue/7", "kind": "issue", "fields": {"title": "App crashes when pasting an image larger than 10 MB", "by": "gus"}},
    {"id": "issue/12", "kind": "issue", "fields": {"title": "Big pasted pictures freeze the editor", "by": "lee"}},
    {"id": "ergostat.claim/x1", "kind": "ergostat.claim", "fields": {"says": "the December date picker is low"}},
]


def session(*parts):
    """Events of a session: ("user"|"assistant"|"thinking", text) and ("call", tool, item)."""
    out = []
    for n, p in enumerate(parts, 1):
        e = {"id": f"e{n}", "seq": n, "time": 1000.0 + n, "item": "session/s"}
        if p[0] == "call":
            e.update(type="claude.tool-use", data={"tool_calls": [{"id": f"t{n}", "name": f"mcp__actions__{p[1]}",
                                                                   "input": {"issue": p[2], "why": "see issue/1"}}]})
        elif p[0] == "thinking":
            e.update(type="claude.thinking", data={"thinking": [{"text": p[1]}]})
        else:
            e.update(type="claude.message", data={"messages": [{"role": p[0], "text": p[1]}]})
        out.append(e)
    return out


def links(evs, **kw):
    return {t.event: {x["item"]: x for x in t.links if x["confidence"] >= chatlink.SHOWN}
            for t in link_texts(evs, Index(ITEMS), **kw)}


def test_an_id_a_short_id_and_a_title_said_again_are_each_found_with_where():
    text = "Issue/2 is a question. bug #3 is real, and so is the PDF clipping one: \"Exported PDF cuts off the last column\"."
    got = links(session(("assistant", text)))["e1"]
    assert {"issue/2", "issue/3", "issue/6"} <= set(got)
    assert got["issue/2"]["method"] == "id" and got["issue/3"]["method"] == "alias"
    a, b = got["issue/3"]["span"]
    assert text[a:b] == "bug #3"
    assert "issue/1" not in got                       # (no word of its own said)


def test_a_paraphrase_is_found_and_two_items_with_the_same_words_are_told_apart_by_the_rest():
    got = links(session(("user", "Turn 1 of fixer.\n- issue/7 [new]\n- issue/12 [new]"),
                        ("assistant", "Before you fix the paste crash, check whether the frozen editor report is the same problem.")))["e2"]
    assert set(got) == {"issue/7", "issue/12"}
    assert all(x["method"] == "name" for x in got.values())


def test_a_pronoun_means_the_item_the_text_was_last_about():
    got = links(session(("assistant", "The double-save problem in the draft version is real. It loses data.")))["e1"]
    assert "issue/1" in got and "coref" in got["issue/1"]["methods"]


def test_the_text_before_a_call_is_about_the_calls_item_and_hidden_it_is_not_known():
    evs = session(("user", "Turn 1 of triage.\n- issue/2 [new]\n- issue/3 [new]"), ("assistant", "Declining this one."),
                  ("call", "decline", "issue/2"))
    got = links(evs)["e2"]
    assert got["issue/2"]["method"] == "cue" and "issue/1" not in got   # (an id inside a reason is no call's item)
    hidden = links(evs, hide_calls=True)["e2"]
    assert "issue/2" in hidden and hidden["issue/2"]["method"] != "cue"  # (the item waiting first: a guess)


def test_a_text_about_no_item_gets_no_link_and_a_claims_words_are_never_its_own():
    got = links(session(("user", "Turn 1 of triage.\n- issue/3 [new]"), ("assistant", "Nothing else is waiting on me."),
                        ("assistant", "the December date picker is low")))
    assert got["e2"] == {}
    assert "ergostat.claim/x1" not in got["e3"] and "issue/3" in got["e3"]


def test_an_item_is_not_meant_before_it_exists():
    late = [dict(i, first=5000.0) if i["id"] == "issue/3" else i for i in ITEMS]
    got = {t.event: [x["item"] for x in t.links if x["confidence"] >= 0.5]
           for t in link_texts(session(("assistant", "The wrong month in December on the date picker.")), Index(late))}
    assert "issue/3" not in got["e1"]


def test_no_link_is_exact():
    evs = session(("assistant", "issue/1 and the PDF question."), ("thinking", "Next the paste crash."))
    for t in link_texts(evs, Index(ITEMS)):
        for x in t.links:
            assert x["method"] in ("id", "alias", "protocol", "name", "field", "coref", "cue", "prior")
            assert 0 < x["confidence"] < 1


def test_refers_gives_the_margin_its_links_by_event_and_message_and_a_prompt_only_its_owners_words():
    evs = session(("user", "Turn 2 of triage (woken by: message).\n\n## From the owner (first: answer each)\n"
                           "- ergostat.message/m1 from owner at 10:00: the paste crash first please\n\n"
                           "## Items you are responsible for: 2\n- issue/1 [new]\n- issue/7 [new]"),
                  ("assistant", "On it: the paste crash."), ("thinking", "The draft-saving one can wait."))
    got = chatlink.refers(None, evs, ITEMS + [{"id": "ergostat.message/m1", "kind": "ergostat.message",
                                                "fields": {"text": "the paste crash first please", "by": "owner"}}])
    assert [x["item"] for x in got["e1"]] == ["issue/7"]            # (not the ids its list gives)
    assert got["e2"][0]["item"] == "issue/7" and got["e2"][0]["message"] == 0
    assert got["e3"][0]["item"] == "issue/1" and got["e3"][0]["message"] == -1 and got["e3"][0]["thinking"] == 0
    assert all(set(x) >= {"item", "method", "confidence", "message", "span"} for v in got.values() for x in v)


def test_words_are_compared_by_stem_with_their_places_kept():
    assert words.stem("pasting") == words.stem("paste") == words.stem("pasted")
    assert words.stem("cancellation") == words.stem("cancelling")
    toks = words.tokens("I can't log in after a reset")
    assert [w for w, _, _ in toks] == ["login", "reset"] and toks[0][1:] == (8, 13)


def test_a_residents_words_before_its_call_are_linked_to_its_item(tmp_path, fake):
    """The stand-in says what it is about to do in its own words (``say``), as Claude Code writes them; the record's
    session, read back, links those words to the item, never by an id they do not say."""
    from ergostat.spec.engine import Engine
    fake.rules(rules={"new": {"act": "triage", "args": {"issue": "{item}"},
                              "say": "The crash report from {field.by} looks real, letting it through.",
                              "status": {"is": "done", "state": "triaged", "says": "triaged it"}},
                      "triaged": {"act": "fix", "args": {"issue": "{item}"}, "say": "Fixing that crash now.",
                                  "status": {"is": "done", "state": "fixed", "says": "fixed it"}}})
    p = project(tmp_path)
    SAID.clear()
    LAST.append(p)
    e = Engine(p, say=SAID.append)
    e.start_all()
    try:
        assert wait_for(lambda: "triage" in e.triggers.at and "fixer" in e.triggers.at, 20)
        p.events.add("issue.reported", item="issue/1", source="feed", data={"title": "it crashes", "by": "ana"})
        assert wait_for(lambda: state_of(p, "issue/1") == "fixed", 60)
        sess = []
        assert wait_for(lambda: sess.extend(x for x in p.events.query(n=None, type="claude.message")
                                            if "letting it through" in str(x.get("data"))) or sess, 20)
        evs = p.events.query(n=None, item=sess[0]["item"])
        got = chatlink.refers(p, evs)
        said = [x for x in got.get(sess[0]["id"]) or () if x["item"] == "issue/1"]
        assert said and said[0]["method"] != "id" and said[0]["confidence"] >= chatlink.SHOWN
    finally:
        e.close()


def test_the_owners_correction_wins_and_is_the_only_link_not_inferred():
    evs = session(("assistant", "The PDF clipping one and the paste crash are next."))

    class Events:
        @staticmethod
        def query(n=None, item=None, type=None):
            return [{"seq": 1, "item": "session/s", "type": type, "data": {"event": "e1", "message": 0, "item": "issue/6", "says": "wrong"}},
                    {"seq": 2, "item": "session/s", "type": type, "data": {"event": "e1", "message": 0, "item": "issue/12", "says": "right"}}]

    class P:
        events = Events()

    got = {x["item"]: x for x in chatlink.refers(P(), evs, ITEMS)["e1"]}
    assert "issue/6" not in got and got["issue/7"]["method"] != "owner"
    assert got["issue/12"]["method"] == "owner" and got["issue/12"]["confidence"] == 1.0


def test_a_thinkings_link_is_corrected_by_its_own_index():
    evs = session(("thinking", "The paste crash first, then the PDF clipping one."))

    class Events:
        @staticmethod
        def query(n=None, item=None, type=None):
            return [{"seq": 1, "item": "session/s", "type": type,
                     "data": {"event": "e1", "thinking": 0, "item": "issue/6", "says": "wrong"}}]

    class P:
        events = Events()

    got = {x["item"]: x for x in chatlink.refers(P(), evs, ITEMS)["e1"]}
    assert "issue/6" not in got and "issue/7" in got
    assert got["issue/7"]["thinking"] == 0 and got["issue/7"]["message"] == -1


def claude_code(*parts, cwd="/home/dev/shop"):
    """A Claude Code session as ergostat records it: ("say", text), ("user", text), ("Read"|"Edit", path),
    ("Bash", command, output), ("TodoWrite", [(content, status)])."""
    out = [{"id": "e0", "type": "session.started", "item": "session/cc-1", "data": {"workdir": cwd}}]
    for n, p in enumerate(parts, 1):
        e = {"id": f"e{n}", "seq": n, "time": 1000.0 + n, "item": "session/cc-1"}
        if p[0] in ("say", "user"):
            e.update(type="claude.message", data={"messages": [{"role": "assistant" if p[0] == "say" else "user",
                                                                "text": p[1]}]})
        else:
            inp = {"file_path": f"{cwd}/{p[1]}"} if p[0] in ("Read", "Edit") else {"command": p[1]} if p[0] == "Bash" \
                else {"todos": [{"content": c, "status": s} for c, s in p[1]]}
            e.update(type="claude.tool-use", data={"tool_calls": [{"id": f"t{n}", "name": p[0], "input": inp}]})
            out.append(e)
            e = {"id": f"r{n}", "seq": n, "time": 1000.5 + n, "item": "session/cc-1", "type": "claude.tool-result",
                 "data": {"tool_results": [{"tool_use_id": f"t{n}", "text": p[2] if len(p) > 2 else "ok"}]}}
        out.append(e)
    return out


CC_ITEMS = [{"id": "file/cc-1/src/cart/totals.py", "kind": "file", "fields": {"path": "src/cart/totals.py"}},
            {"id": "file/cc-1/src/orders/utils.py", "kind": "file", "fields": {"path": "src/orders/utils.py"}},
            {"id": "test/cc-1/6f2a5e5e", "kind": "test", "fields": {"suite": "pytest tests/test_totals.py"}},
            {"id": "todo/cc-1/1", "kind": "todo", "fields": {"subject": "Reproduce the one-cent drift"}}]


def test_a_claude_code_calls_object_is_what_the_text_before_it_is_about():
    """A Read or Edit call's file, a Bash call's test command, the todos a TodoWrite moved: the call's items, as
    claude_objects names them (the session's own key in their ids), so the text before the call is about them."""
    from ergostat.chatlink.objects import calls_on
    evs = claude_code(("say", "Let me look at how the totals are computed."), ("Read", "src/cart/totals.py"),
                      ("say", "Now the tests."), ("Bash", "pytest tests/test_totals.py -q", "1 failed, 3 passed"),
                      ("TodoWrite", [("Reproduce the one-cent drift", "completed")]))
    on = calls_on(evs)
    assert on["t2"] == ["file/cc-1/src/cart/totals.py"]
    import hashlib
    assert on["t4"] == [f"test/cc-1/{hashlib.sha1(b'pytest tests/test_totals.py').hexdigest()[:8]}"]
    assert on["t5"] == ["todo/cc-1/1"]
    items = [dict(i, id=on["t4"][0]) if i["kind"] == "test" else i for i in CC_ITEMS]
    got = {t.event: {x["item"] for x in t.links if x["confidence"] >= chatlink.SHOWN}
           for t in link_texts(evs, Index(items))}
    assert got["e1"] == {"file/cc-1/src/cart/totals.py"} and on["t4"][0] in got["e3"]   # (and the todo it moved)


def test_a_test_command_said_and_a_result_said_first_are_the_test_run():
    """`pytest tests/test_totals.py` written out is that test command's item; "All 4 pass." straight after a run is
    about what ran, even when the text goes on to the next call ("Committing."), never about a todo just written."""
    import hashlib
    tid = f"test/cc-1/{hashlib.sha1(b'pytest tests/test_totals.py').hexdigest()[:8]}"
    items = [dict(i, id=tid) if i["kind"] == "test" else i for i in CC_ITEMS]
    evs = claude_code(("user", "Fix the rounding, run `pytest tests/test_totals.py`, commit."),
                      ("Bash", "pytest tests/test_totals.py -q", "4 passed"),
                      ("say", "All 4 pass. Committing."), ("Bash", "git commit -qam 'fix'", ""),
                      ("TodoWrite", [("Reproduce the one-cent drift", "completed")]),
                      ("say", "The full test file is clean; that settles the drift."))
    got = {t.event: {x["item"]: x for x in t.links if x["confidence"] >= chatlink.SHOWN}
           for t in link_texts(evs, Index(items))}
    assert tid in got["e1"] and got["e1"][tid]["method"] == "alias"
    assert tid in got["e3"]
    assert "todo/cc-1/1" not in got["e6"]


def test_a_thing_said_by_its_kind_alone_is_the_latest_of_that_kind():
    evs = claude_code(("Edit", "src/orders/utils.py"), ("say", "Running the tests again after that."),
                      ("Bash", "pytest tests/test_totals.py -q", "4 passed"), ("Read", "src/cart/totals.py"),
                      ("say", "This file rounds twice; the tests never caught it."))
    import hashlib
    tid = f"test/cc-1/{hashlib.sha1(b'pytest tests/test_totals.py').hexdigest()[:8]}"
    items = [dict(i, id=tid) if i["kind"] == "test" else i for i in CC_ITEMS]
    got = {t.event: {x["item"] for x in t.links if x["confidence"] >= chatlink.SHOWN}
           for t in link_texts(evs, Index(items), hide_calls=True)}
    assert got["e5"] >= {"file/cc-1/src/cart/totals.py", tid}


def test_a_commits_short_sha_said_is_that_commit():
    items = CC_ITEMS + [{"id": "commit/53c768a91f02", "kind": "commit", "fields": {"subject": "Count words"}}]
    evs = claude_code(("say", "The fix is committed as `53c768a`; nothing pushed."))
    got = {t.event: {x["item"] for x in t.links if x["confidence"] >= chatlink.SHOWN}
           for t in link_texts(evs, Index(items))}
    assert got["e1"] == {"commit/53c768a91f02"}


def test_a_file_a_bash_command_read_is_the_calls_object():
    from ergostat.chatlink.objects import calls_on
    evs = claude_code(("say", "Let me read the orders helper."), ("Bash", "cat src/orders/utils.py", "def total(): ..."))
    assert "file/cc-1/src/orders/utils.py" in calls_on(evs)["t2"]
    got = {t.event: {x["item"] for x in t.links if x["confidence"] >= chatlink.SHOWN}
           for t in link_texts(evs, Index(CC_ITEMS))}
    assert "file/cc-1/src/orders/utils.py" in got["e1"]
