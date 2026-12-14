"""Sharing a resident's items out between sessions (ergostat/resident/assign.py; docs/proposals/re-entrant-residents.md
3): a pure function, tested without Claude or a record."""

import textwrap

import pytest

from ergostat.resident.assign import FAILS, Holder, Rules, key_of, share, slug

TOPIC = Rules(by="topic", most=3, items_each=2, idle=90.0, keep=86400.0)


def by_holder(hs):
    return {h.slot: list(h.holds) for h in hs if h.state == "running"}


def do(moves, kind):
    return [m for m in moves if m["do"] == kind]


def test_slugs_and_keys():
    assert slug("Acme Inc/EU") == "acme-inc-eu"
    assert slug("login") == "login" and slug("") == "none" and slug(None) == "none"
    assert len(slug("x" * 80)) == 24 and "#" not in slug("a#b c")
    assert key_of("topic", "ticket/1", {"topic": "login"}) == "login"
    assert key_of("topic", "ticket/1", {}) == "none"
    assert key_of("item", "ticket/1", {}) == "ticket/1" and key_of("one", "ticket/1", {"topic": "x"}) == ""


def test_by_one_gives_everything_to_one_session():
    moves, hs = share([("c/1", ""), ("c/2", "")], [], Rules(), 0.0)
    assert [m["do"] for m in moves] == ["start", "assign", "assign"]
    assert by_holder(hs) == {"": ["c/1", "c/2"]}


def test_by_item_one_each_and_past_most_waits():
    r = Rules(by="item", most=2, items_each=1)
    moves, hs = share([("t/1", "t/1"), ("t/2", "t/2"), ("t/3", "t/3")], [], r, 0.0)
    assert by_holder(hs) == {"t-1": ["t/1"], "t-2": ["t/2"]}
    assert [m["item"] for m in do(moves, "wait")] == ["t/3"] and "most: 2" in do(moves, "wait")[0]["why"]


def test_affinity_a_full_key_opens_a_second_session_and_past_most_items_wait():
    items = [("t/1", "login"), ("t/2", "billing"), ("t/3", "login")]
    moves, hs = share(items, [], TOPIC, 0.0)
    assert by_holder(hs) == {"login": ["t/1", "t/3"], "billing": ["t/2"]}
    assert all(m["mark"] == "new" for m in do(moves, "assign"))
    # sticky: given again, nothing moves
    moves2, hs2 = share(items, hs, TOPIC, 3.0)
    assert moves2 == [] and by_holder(hs2) == by_holder(hs)
    # a third login ticket: login is full (items-each 2), so login-2; a docs ticket then waits (most 3)
    items += [("t/4", "login"), ("t/5", "docs")]
    moves3, hs3 = share(items, hs2, TOPIC, 20.0)
    assert by_holder(hs3) == {"login": ["t/1", "t/3"], "billing": ["t/2"], "login-2": ["t/4"]}
    assert [(m["item"], m["key"]) for m in do(moves3, "wait")] == [("t/5", "docs")]
    # billing's ticket resolved: it leaves; billing holds nothing, so docs gets a session
    items = [x for x in items if x[0] != "t/2"]
    moves4, hs4 = share(items, hs3, TOPIC, 40.0)
    assert {"do": "release", "item": "t/2", "holder": "new:billing", "why": "left"} in moves4
    assert by_holder(hs4)["docs"] == ["t/5"] and by_holder(hs4)["billing"] == []


def test_a_changed_key_is_released_and_given_out_again():
    moves, hs = share([("t/1", "login")], [], TOPIC, 0.0)
    moves, hs = share([("t/1", "billing")], hs, TOPIC, 5.0)
    assert do(moves, "release")[0]["why"] == "rekeyed"
    assert by_holder(hs) == {"login": [], "billing": ["t/1"]}


def test_three_failures_release_a_sessions_items_given_out_again_marked():
    moves, hs = share([("t/1", "login"), ("t/2", "login")], [], TOPIC, 0.0)
    hs = [Holder("session/d-login-1", h.key, h.slot, "running", h.holds, h.held, h.since, FAILS) for h in hs]
    moves, hs = share([("t/1", "login"), ("t/2", "login")], hs, TOPIC, 9.0)
    assert [m["why"] for m in do(moves, "release")] == ["failed", "failed"] and do(moves, "fail")
    got = do(moves, "assign")
    assert {m["mark"] for m in got} == {"failed"} and {m["from"] for m in got} == {"session/d-login-1"}
    assert [h.state for h in hs if h.id == "session/d-login-1"] == ["failed"]
    assert by_holder(hs) == {"login": ["t/1", "t/2"]}           # a new login session (the slot is free again)


def test_reentry_to_a_live_session_to_an_ended_one_within_keep_and_fresh_past_it():
    live = Holder("session/d-login-1", "login", "login", "running", [], ["t/3"], 100.0)
    moves, hs = share([("t/3", "login")], [live], TOPIC, 150.0)
    assert do(moves, "assign") == [{"do": "assign", "item": "t/3", "holder": "session/d-login-1", "key": "login",
                                    "mark": "back"}]
    ended = Holder("session/d-login-1", "login", "login", "ran", [], ["t/3"], 100.0)
    moves, hs = share([("t/3", "login")], [ended], TOPIC, 100.0 + 3600)
    assert [m["do"] for m in moves] == ["again", "assign"] and moves[1]["mark"] == "back"
    assert hs[0].state == "running"
    moves, hs = share([("t/3", "login")], [ended], TOPIC, 100.0 + 2 * 86400)        # past keep: a fresh one
    assert [m["do"] for m in moves] == ["start", "assign"]
    assert moves[1]["mark"] == "ended" and moves[1]["from"] == "session/d-login-1"
    moves, hs = share([("t/3", "login")], [ended], TOPIC, 100.0 + 60, fresh={"session/d-login-1"})   # cannot resume
    assert [m["do"] for m in moves] == ["start", "assign"] and moves[1]["mark"] == "ended"


def test_a_session_holding_nothing_ends_after_idle():
    h = Holder("session/d-billing-1", "billing", "billing", "running", ["t/2"], ["t/2"], 0.0)
    moves, hs = share([], [h], TOPIC, 10.0)
    assert [m["do"] for m in moves] == ["release"]                     # just released: not idle yet
    moves, hs = share([], hs, TOPIC, 10.0 + 89)
    assert moves == []
    moves, hs = share([], hs, TOPIC, 10.0 + 90)
    assert moves == [{"do": "end", "holder": "session/d-billing-1", "why": "idle"}] and hs[0].state == "ran"


@pytest.mark.parametrize("sessions, says", [
    ("{by: colour}", "not a field"),
    ("{by: title}", "not a field"),                  # (reached only through '...': data: not declared)
    ("{by: item, items-each: 3}", "holds its one item"),
    ("{by: topic, bogus: 1}", "bogus"),
    ("{by: topic, most: 0}", "most"),
])
def test_sessions_mistakes_are_said(tmp_path, sessions, says):
    from ergostat.spec import read
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(f"""
        name: t
        materializations:
          ticket:
            query: key.startswith('ticket/')
            fields:
              state: {{values: [open, resolved]}}
              topic: {{values: [login, billing]}}
            events:
              opened: {{when: type == 'ticket.opened', '...': data, state: set('open')}}
        blocks:
          desk:
            type: ai
            prompt: p
            resident: {{items: {{materialization: ticket, states: [open]}}, sessions: {sessions}}}
            on: {{event: [ticket.opened], emits: []}}
            tools: []
    """))
    _, probs = read(tmp_path / "ergostat.yaml")
    errors = [x.message for x in probs if x.level == "error"]
    assert any(says in m for m in errors), errors


def test_sessions_and_with_compile_and_the_session_kind_gains_holds(tmp_path):
    from ergostat import model as mdl
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent("""
        name: t
        materializations:
          ticket:
            query: key.startswith('ticket/')
            fields:
              state: {values: [open, resolved]}
              topic: {values: [login, billing]}
              milestone: {fold: replace}
            relations:
              milestone: {materialization: milestone, group: true, inverse: tickets}
            events:
              opened: {when: type == 'ticket.opened', '...': data, state: set('open')}
          milestone:
            query: key.startswith('milestone/')
            fields:
              state: {values: [planned, closed]}
            events:
              planned: {when: type == 'milestone.planned', '...': data, state: set('planned')}
        blocks:
          desk:
            type: ai
            prompt: p
            resident: {items: {materialization: ticket, states: [open], with: [milestone]},
                       sessions: {by: topic, most: 3, items-each: 2, warm: 20s, idle: 90s, keep: 1d}}
            on: {event: [ticket.opened], emits: []}
            tools: []
          lead:
            type: ai
            prompt: p
            resident: {items: {materialization: milestone, states: [planned], with: [tickets]}, sessions: {by: item}}
            on: {event: [milestone.planned], emits: []}
            tools: []
    """))
    spec = mdl.load(tmp_path).spec
    r = spec.blocks["desk"].resident
    assert (r.by, r.most, r.items_each, r.warm, r.idle, r.keep, r.with_) == ("topic", 3, 2, 20.0, 90.0, 86400.0,
                                                                             ("milestone",))
    assert r.many and r.caption() == "a session per topic, at most 3"
    lead = spec.blocks["lead"].resident
    assert (lead.by, lead.items_each, lead.most, lead.with_) == ("item", 1, 4, ("tickets",))
    rel = spec.items["session"].relations["holds"]
    assert rel.kinds == ["milestone", "ticket"] and rel.inverse == "held_by"


def test_a_session_ended_by_a_stop_still_holding_items_is_taken_up_again_with_them():
    stopped = Holder("session/d-login-1", "login", "login", "ran", ["t/1"], ["t/1"], 100.0)
    moves, hs = share([("t/1", "login")], [stopped], TOPIC, 200.0)
    assert moves == [{"do": "again", "holder": "session/d-login-1", "key": "login", "slot": "login"}]
    assert hs[0].state == "running" and hs[0].holds == ["t/1"]
    moves, hs = share([("t/1", "login")], [stopped], TOPIC, 100.0 + 2 * 86400)     # past keep: given out, marked
    assert [m["do"] for m in moves] == ["release", "start", "assign"] and moves[0]["why"] == "ended"
    assert moves[2]["mark"] == "ended" and moves[2]["from"] == "session/d-login-1"
