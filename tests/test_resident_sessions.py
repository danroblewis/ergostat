"""A resident of many sessions (docs/proposals/re-entrant-residents.md 4): its wrapper driven directly, round by
round, with the scripted stand-in for Claude Code (tests/resident_fake_claude.py) and a clock the test moves, so
``warm``, ``idle`` and ``keep`` are tested without waiting. Never a real model."""

import json
import shlex
import sys
import textwrap
import time
import uuid
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.resident import TURN, TURNED, item_of
from ergostat.resident import wrapper as wr
from ergostat.spec import items as its
from ergostat.store import Project

FAKE = Path(__file__).with_name("resident_fake_claude.py")

MODEL = """
name: desk
materializations:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state: {values: [open, working, blocked, resolved, reopened]}
      topic: {values: [login, billing, docs]}
    events:
      opened:   {when: type == 'ticket.opened', '...': data, state: set('open')}
      resolved: {when: type == 'ticket.resolved', '...': data, state: set('resolved')}
      replied:  {when: type == 'ticket.replied', '...': data, state: set('working')}
      reopened: {when: type == 'ticket.reopened', '...': data, state: set('reopened')}
      moved:    {when: type == 'ticket.moved', '...': data}
actions:
  resolve:
    run: @PY@ -m ergostat -C @ROOT@ event --add ticket.resolved --item {ticket}
    gate: auto
    args: {ticket: the ticket's id}
blocks:
  desk:
    type: ai
    prompt: You answer tickets.
    model: haiku
    resident: {items: {materialization: ticket, states: [open, working, reopened]}, handoff: @HANDOFF@,
               sessions: {by: topic, most: @MOST@, items-each: 2, warm: 20s, idle: 90s, keep: 1d}}
    on: {event: [ticket.opened, ticket.reopened, ticket.replied], emits: []}
    actions: [resolve]
    tools: []
    timeout: 2m
"""


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t

    def go(self, s):
        self.t += s


@pytest.fixture
def fake(tmp_path, monkeypatch):
    log = tmp_path / "fake.log"
    rules_file = tmp_path / "rules.json"
    rules_file.write_text("{}")
    monkeypatch.setenv("ERGOSTAT_CLAUDE", f"{shlex.quote(sys.executable)} {shlex.quote(str(FAKE))}")
    monkeypatch.setenv("FAKE_RULES", str(rules_file))
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))

    class F:
        @staticmethod
        def rules(**r):
            rules_file.write_text(json.dumps(r))

        @staticmethod
        def given() -> list[dict]:
            return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []

        @staticmethod
        def turns() -> list[dict]:
            return [g for g in F.given() if "text" in g]
    return F


@pytest.fixture
def said(monkeypatch):
    got: list[dict] = []
    monkeypatch.setattr(wr, "say", lambda **line: got.append(line))
    return got


def project(tmp_path, most=3, handoff=100000, budget="") -> Project:
    root = tmp_path / "m"
    root.mkdir(exist_ok=True)
    text = (textwrap.dedent(MODEL).replace("@PY@", shlex.quote(sys.executable)).replace("@ROOT@", shlex.quote(str(root)))
            .replace("@MOST@", str(most)).replace("@HANDOFF@", str(handoff))) + budget
    (root / "ergostat.yaml").write_text(text)
    return Project(mdl.load(root))


class Desk:
    """The wrapper, its project and clock; ``round()`` one run of the block, as the engine hands it."""

    def __init__(self, p, clock):
        self.p, self.clock = p, clock
        self.w = wr.Wrapper("desk", p=p, now=clock)

    def round(self, trigger="event", messages=None, budget=None):
        from ergostat.actions.prepare import prepare
        run = uuid.uuid4().hex
        env: dict = {}
        prepare(self.p, self.p.model.spec, self.p.model.spec.blocks["desk"], {}, run, env, None)
        if budget is not None:
            env["ERGOSTAT_MAX_COST"] = str(budget)
        ctx = {"trigger": trigger, **({"messages": messages} if messages else {})}
        return self.w.round(run, ctx, env)          # (the gap between rounds is the engine's wall time: not here)

    def sessions(self, state="running"):
        _, _, got = its.in_states(self.p.events, self.p.model.spec, "session", [state] if state else None,
                                  where={"role": "desk"}, items=True)
        return {i.fields["slot"]: i for i in got if i.fields.get("slot")}

    def close(self):
        self.w.close("the test ended")


def opened(p, id, topic, **more):
    p.events.add("ticket.opened", item=id, source="customer", data={"topic": topic, "title": f"title of {id}", **more})


def state_of(p, id):
    it = its.one(p.events, p.model.spec, id)
    return it.state if it else None


WAIT = {"open": {"status": {"is": "waiting", "on": "customer", "says": "asked for more"}},
        "working": {"status": {"is": "waiting", "on": "customer", "says": "still looking"}},
        "reopened": {"status": {"is": "waiting", "on": "customer", "says": "looking again"}}}


def test_two_topics_two_sessions_in_one_round_each_given_only_its_own(tmp_path, fake, said):
    fake.rules(rules=WAIT)
    p = project(tmp_path)
    d = Desk(p, Clock())
    try:
        opened(p, "ticket/1", "login")
        opened(p, "ticket/2", "billing")
        opened(p, "ticket/3", "login")
        d.round()
        turns = fake.turns()
        assert len(turns) == 2 and len({t["session"] for t in turns}) == 2         # one round, two sessions
        login = next(t["text"] for t in turns if "the login session" in t["text"])
        billing = next(t["text"] for t in turns if "the billing session" in t["text"])
        assert "ticket/1 [open]" in login and "ticket/3 [open]" in login and "ticket/2" not in login
        assert "ticket/2 [open] NEW to you" in billing and "ticket/1" not in billing
        s = d.sessions()
        assert s["login"].fields["holds"] == ["ticket/1", "ticket/3"] and s["billing"].fields["holds"] == ["ticket/2"]
        assert s["login"].id.startswith("session/desk-login-") and "#" not in s["login"].id
        assert [e["data"]["session"] for e in p.events.query(n=None, item=item_of("desk"), type=TURNED)] == \
            [x.id for x in (s["login"], s["billing"])]
        results = [x for x in said if x.get("type") == "result"]
        assert len(results) == 2 and len({x["session_id"] for x in results}) == 2
    finally:
        d.close()


def test_each_sessions_marks_counts_and_waits_stay_its_own_over_three_rounds(tmp_path, fake, said):
    fake.rules(rules=WAIT)
    p = project(tmp_path)
    clock = Clock()
    d = Desk(p, clock)
    try:
        opened(p, "ticket/1", "login")
        opened(p, "ticket/2", "billing")
        d.round()                                        # both take a turn
        clock.go(5)
        p.events.add("ticket.replied", item="ticket/1", source="customer", data={"text": "the code is 6 digits"})
        d.round()                                        # login alone has news
        assert len(fake.turns()) == 3 and "the login session" in fake.turns()[-1]["text"]
        assert "the code is 6 digits" in fake.turns()[-1]["text"]
        clock.go(5)
        p.events.add("ticket.replied", item="ticket/2", source="customer", data={"text": "invoice 77"})
        d.round()                                        # billing alone
        assert len(fake.turns()) == 4 and "the billing session" in fake.turns()[-1]["text"]
        last = fake.turns()[-1]["text"]
        assert "unhandled for 1 turn" in last and "you said last: waiting on customer" in last
        s = d.sessions()
        assert s["login"].fields["unhandled"] == {"ticket/1": 2} and s["billing"].fields["unhandled"] == {"ticket/2": 2}
        assert s["login"].fields["turns"] == 2 and s["billing"].fields["turns"] == 2
        assert s["login"].fields["seq"] < s["billing"].fields["seq"]               # each its own "since"
        assert set(s["login"].fields["waiting"]) == {"ticket/1"} and set(s["billing"].fields["waiting"]) == {"ticket/2"}
        assert s["login"].fields["marks"] == {} and s["billing"].fields["marks"] == {}
        d.round()                                        # nothing new: no turn
        assert len(fake.turns()) == 4 and any("no session has anything new" in str(x.get("decision")) for x in said)
    finally:
        d.close()


def test_warm_closes_a_process_and_the_next_turn_resumes_it(tmp_path, fake, said):
    fake.rules(rules=WAIT)
    p = project(tmp_path)
    clock = Clock()
    d = Desk(p, clock)
    try:
        opened(p, "ticket/1", "login")
        d.round()
        lane = next(iter(d.w.lanes.values()))
        assert lane.claude is not None and lane.claude.alive()
        clock.go(10)
        d.w.tick()
        assert lane.claude is not None                   # within warm: still open
        clock.go(15)
        d.w.tick()
        assert lane.claude is None                       # past warm: closed, the session stays
        assert d.sessions()["login"].state == "running"
        p.events.add("ticket.replied", item="ticket/1", source="customer", data={"text": "again"})
        d.round()
        first, second = fake.turns()
        assert second["resumed"] and second["session"] == first["session"]
    finally:
        d.close()


def test_a_reopened_ticket_goes_back_to_its_ended_session_resumed(tmp_path, fake, said):
    fake.rules(rules={"open": {"act": "resolve", "args": {"ticket": "{item}"},
                               "status": {"is": "done", "state": "resolved", "says": "clock skew on the phone"}},
                      "reopened": {"status": {"is": "waiting", "on": "customer", "says": "asked for the phone's time"}}})
    p = project(tmp_path)
    clock = Clock()
    d = Desk(p, clock)
    try:
        opened(p, "ticket/3", "login")
        d.round()
        assert state_of(p, "ticket/3") == "resolved"
        clock.go(1)
        d.round()                                        # it left: released
        login = d.sessions()["login"]
        assert login.fields["holds"] == [] and login.fields["held"] == ["ticket/3"]
        clock.go(91)
        d.w.tick()                                       # idle past 90s: ended
        assert "login" in d.sessions("ran") and "login" not in d.sessions()
        clock.go(3600)
        p.events.add("ticket.reopened", item="ticket/3", source="customer", data={"text": "still rejected"})
        d.round()
        again = fake.turns()[-1]
        assert again["resumed"] and again["session"] == fake.turns()[0]["session"]
        assert "ticket/3 [reopened] BACK to you (you worked this before; you last said: done, resolved " \
               "(clock skew on the phone))" in again["text"]
        s = d.sessions()["login"]
        assert s.id == login.id and s.state == "running" and s.fields["holds"] == ["ticket/3"]
        hows = [e["data"].get("how") for e in p.events.query(n=None, item=s.id, type="session.started")]
        assert hows == ["fresh", "again"]
    finally:
        d.close()


def test_a_session_acting_on_another_sessions_item_is_refused(tmp_path, fake, said):
    fake.rules(rules={"ticket/1": {"act": "resolve", "args": {"ticket": "ticket/2"},
                                   "status": {"is": "waiting", "on": "customer", "says": "tried"}},
                      "open": {"status": {"is": "waiting", "on": "customer", "says": "later"}}})
    p = project(tmp_path)
    d = Desk(p, Clock())
    try:
        opened(p, "ticket/1", "login")
        opened(p, "ticket/2", "billing")
        d.round()
        assert state_of(p, "ticket/2") == "open"
        login = d.sessions()["login"].id
        tr = (p.dir / "sessions" / f"{login.split('/', 1)[1]}.jsonl")
        d.w.close("copied")
        assert "refused: ticket/2 is held by another session of desk" in tr.read_text()
    finally:
        d.close()


def test_a_message_about_a_session_reaches_that_session_alone_and_one_about_the_block_each(tmp_path, fake, said):
    from ergostat.messages import deliver, record, route
    fake.rules(rules=WAIT, reply="heard")
    p = project(tmp_path)
    d = Desk(p, Clock())
    try:
        opened(p, "ticket/1", "login")
        opened(p, "ticket/2", "billing")
        d.round()
        s = d.sessions()
        m = route.send(p, p.model.spec, "use the new reset flow", about=s["login"].id, via="page")
        got = record.get(p, m["id"])
        assert got["routed_to"][0]["block"] == "desk" and got["routed_to"][0]["session"] == s["login"].id
        d.round(trigger="chat", messages=[deliver._brief(got)])
        texts = fake.turns()[2:]
        assert len(texts) == 1 and "the login session" in texts[0]["text"] and "use the new reset flow" in texts[0]["text"]
        # a message about the block: every session holding items, the first to answer answers it
        m2 = route.send(p, p.model.spec, "hold refunds today", about="block.desk", via="page")
        brief = deliver._brief(record.get(p, m2["id"]))
        n = len(fake.turns())

        def answer_first(m=m2):          # (the engine records an answer line as the run goes: here, by hand)
            if record.get(p, m["id"])["state"] != "answered":
                deliver.answered(p, m["id"], "holding", by="desk", session=d.sessions()["login"].id)
        orig = d.w.forward_lane

        def fwd(run, lane, res, result):
            out = orig(run, lane, res, result)
            if '"answer"' in result:
                answer_first()
            return out
        d.w.forward_lane = fwd
        d.round(trigger="chat", messages=[brief])
        texts = [t["text"] for t in fake.turns()[n:]]
        assert len(texts) == 2 and all("hold refunds today" in t for t in texts)
        assert "already answered by another session" in texts[1]
    finally:
        d.close()


def _hello(p, d, about):
    from ergostat.messages import deliver, record, route
    m = route.send(p, p.model.spec, "hello", about=about, via="page")
    d.round(trigger="chat", messages=[deliver._brief(record.get(p, m["id"]))])
    return m["id"]


def test_hello_to_a_resident_with_no_session_yet_opens_one_and_it_answers(tmp_path, fake, said):
    fake.rules(rules=WAIT, reply="hello, owner")
    p = project(tmp_path)
    d = Desk(p, Clock())
    try:
        assert d.sessions(None) == {}
        _hello(p, d, "block.desk")
        texts = fake.turns()
        assert len(texts) == 1 and "hello" in texts[0]["text"] and not texts[0]["resumed"]
        assert list(d.sessions()) == ["owner"]           # a session of its own for the owner's words
    finally:
        d.close()


def test_hello_after_every_session_ended_idle_takes_the_last_one_up_again(tmp_path, fake, said):
    fake.rules(rules={"open": {"act": "resolve", "args": {"ticket": "{item}"},
                               "status": {"is": "done", "state": "resolved", "says": "done"}}}, reply="hello, owner")
    p = project(tmp_path)
    clock = Clock()
    d = Desk(p, clock)
    try:
        opened(p, "ticket/1", "login")
        d.round()
        clock.go(1)
        d.round()                                        # resolved: let go, it holds nothing
        login = d.sessions()["login"]
        clock.go(91)
        d.w.tick()                                       # idle past 90s: ended
        assert d.sessions() == {} and "login" in d.sessions("ran")
        n = len(fake.turns())
        _hello(p, d, "block.desk")
        got = fake.turns()[n:]
        assert len(got) == 1 and got[0]["resumed"] and "hello" in got[0]["text"]
        assert d.sessions()["login"].id == login.id     # the same conversation, running again
    finally:
        d.close()


def test_hello_to_a_session_that_ended_reaches_it_resumed(tmp_path, fake, said):
    fake.rules(rules={"open": {"act": "resolve", "args": {"ticket": "{item}"},
                               "status": {"is": "done", "state": "resolved", "says": "done"}}}, reply="hello, owner")
    p = project(tmp_path)
    clock = Clock()
    d = Desk(p, clock)
    try:
        opened(p, "ticket/1", "login")
        opened(p, "ticket/2", "billing")
        d.round()
        clock.go(1)
        d.round()
        billing = d.sessions()["billing"].id
        clock.go(91)
        d.w.tick()
        assert d.sessions() == {}
        n = len(fake.turns())
        _hello(p, d, billing)
        got = fake.turns()[n:]
        assert len(got) == 1 and "the billing session" in got[0]["text"] and got[0]["resumed"]
        assert list(d.sessions()) == ["billing"]
    finally:
        d.close()


def test_hello_while_sessions_run_holding_nothing_goes_to_one_of_them(tmp_path, fake, said):
    fake.rules(rules={"open": {"act": "resolve", "args": {"ticket": "{item}"},
                               "status": {"is": "done", "state": "resolved", "says": "done"}}}, reply="hello, owner")
    p = project(tmp_path)
    clock = Clock()
    d = Desk(p, clock)
    try:
        opened(p, "ticket/1", "login")
        d.round()
        clock.go(1)
        d.round()
        assert d.sessions()["login"].fields["holds"] == []
        n = len(fake.turns())
        _hello(p, d, "block.desk")
        got = fake.turns()[n:]
        assert len(got) == 1 and "hello" in got[0]["text"] and list(d.sessions()) == ["login"]
    finally:
        d.close()


def test_handoff_in_one_session_leaves_the_others_id(tmp_path, fake, said):
    fake.rules(rules=WAIT, context_start=8000, context_step=3000, note="login: 2FA is clock skew")
    p = project(tmp_path, handoff=10000)
    clock = Clock()
    d = Desk(p, clock)
    try:
        opened(p, "ticket/1", "login")
        d.round()                                       # login's first turn hands off (8000 + 3000)
        old = [x for x in d.sessions("ran").values()]
        assert old and old[0].fields["note"] == "login: 2FA is clock skew"
        new_login = d.sessions()["login"]
        assert new_login.id != old[0].id and new_login.fields["holds"] == ["ticket/1"]
        opened(p, "ticket/2", "billing")
        fake.rules(rules=WAIT)
        d.round()
        billing = d.sessions()["billing"]
        p.events.add("ticket.replied", item="ticket/1", source="customer", data={"text": "x"})
        d.round()
        assert d.sessions()["billing"].id == billing.id
        given = fake.turns()[-1]
        assert "the login session" in given["text"] and not given["resumed"]
    finally:
        d.close()


def test_a_turn_that_does_not_fit_the_runs_reserve_is_put_off_and_goes_first_next_round(tmp_path, fake, said):
    fake.rules(rules=WAIT, cost_step=0.3)
    p = project(tmp_path, budget="budget: {daily: 5, max-cost: 0.5}\n")
    clock = Clock()
    d = Desk(p, clock)
    try:
        opened(p, "ticket/1", "login")
        d.round(budget=0.5)                             # login: 0.3 spent; the block's median turn now 0.3
        opened(p, "ticket/2", "billing")
        p.events.add("ticket.replied", item="ticket/1", source="customer", data={"text": "x"})
        clock.go(5)
        n = len(fake.turns())
        d.round(budget=0.5)                             # one of the two fits (0.3 of 0.5), the other is put off
        assert len(fake.turns()) == n + 1
        put = [x for x in said if "put off" in str(x.get("decision"))]
        assert put and "reserve" in put[0]["decision"]
        shared = p.events.query(n=None, item=item_of("desk"), type="ergostat.resident.shared")
        off = [e for e in shared if e["data"].get("put_off")][-1]["data"]["put_off"]
        assert len(off) == 1
        first = off[0]["slot"]
        d.round(budget=0.5)                             # the one put off goes first
        assert f"the {first} session" in fake.turns()[n + 1]["text"]
    finally:
        d.close()


def test_three_failures_give_a_sessions_items_to_another_marked(tmp_path, fake, said):
    fake.rules(rules=WAIT)
    p = project(tmp_path)
    clock = Clock()
    d = Desk(p, clock)
    try:
        opened(p, "ticket/1", "login")
        d.round()
        old = d.sessions()["login"]
        p.events.add("session.turned", item=old.id, source="ergostat", data={"failures": 3, "error": "x"})
        p.events.add("ticket.replied", item="ticket/1", source="customer", data={"text": "x"})
        d.round()
        assert old.id in {s.id for s in d.sessions("failed").values()}
        new = d.sessions()["login"]
        assert new.id != old.id and new.fields["holds"] == ["ticket/1"]
        assert f"ticket/1 [working] FROM a failed session ({old.id}" in fake.turns()[-1]["text"]
    finally:
        d.close()


def test_past_most_an_item_waits_for_a_session_and_is_said(tmp_path, fake, said):
    fake.rules(rules=WAIT)
    p = project(tmp_path, most=1)
    d = Desk(p, Clock())
    try:
        opened(p, "ticket/1", "login")
        opened(p, "ticket/2", "billing")
        d.round()
        w = p.events.query(n=None, item=item_of("desk"), type="ergostat.resident.waiting")
        assert [e["data"]["waits"] for e in w] == ["ticket/2"] and "most: 1" in w[0]["data"]["why"]
        assert len(fake.turns()) == 1
        assert d.w.processes_seen == 1
    finally:
        d.close()


def test_a_resolved_ticket_is_let_go_by_its_round_and_one_waiting_is_given_its_seat_the_same_round(tmp_path, fake,
                                                                                                    said):
    """What a round's turns finish is let go before it ends (never held until the next wake), and the item that waited
    for a session is given out and takes its turn in the same round; a session's own act is not news to it."""
    fake.rules(rules={"ticket/1": {"act": "resolve", "args": {"ticket": "{item}"},
                                   "status": {"is": "done", "state": "resolved", "says": "fixed"}}, **WAIT})
    p = project(tmp_path, most=1)
    d = Desk(p, Clock())
    try:
        opened(p, "ticket/1", "login")
        opened(p, "ticket/2", "billing")
        d.round()
        assert state_of(p, "ticket/1") == "resolved"
        assert [e["source"] for e in p.events.query(n=None, type="ticket.resolved")] == ["desk"]   # said by its block
        login = d.sessions("ran").get("login") or d.sessions().get("login")
        assert login.fields["holds"] == [] and login.fields["held"] == ["ticket/1"]
        texts = [t["text"] for t in fake.turns()]
        assert len(texts) == 2 and "the billing session" in texts[1]       # ticket/2's turn, the same round
        n = len(fake.turns())
        d.round()                                       # its own resolve is no news to it: no turn
        assert len(fake.turns()) == n
        assert d.w.processes_seen == 1                  # most: 1, never two processes open
    finally:
        d.close()


def test_what_the_second_pass_finished_is_let_go_by_the_same_round(tmp_path, fake, said):
    """The item that waited for a session and took its seat in the round's second pass: resolved by that turn, it is
    let go before the round ends, not held until the next round (resident-desk's ticket/5)."""
    done = {"act": "resolve", "args": {"ticket": "{item}"}, "status": {"is": "done", "state": "resolved", "says": "ok"}}
    fake.rules(rules={"ticket/1": done, "ticket/2": done, **WAIT})
    p = project(tmp_path, most=1)
    d = Desk(p, Clock())
    try:
        opened(p, "ticket/1", "login")
        opened(p, "ticket/2", "billing")
        d.round()
        assert state_of(p, "ticket/2") == "resolved"
        assert len(fake.turns()) == 2                   # ticket/2's turn, the same round
        billing = d.sessions("ran").get("billing") or d.sessions().get("billing")
        assert billing.fields["holds"] == [] and billing.fields["held"] == ["ticket/2"]
    finally:
        d.close()


def test_stopping_ends_each_live_session_and_a_start_takes_it_up_again_with_its_items(tmp_path, fake, said):
    """Ergostat stopping: no session reads "running" while nothing runs it; started again, each is taken up again with
    what it held, its conversation resumed, not marked back."""
    fake.rules(rules=WAIT)
    p = project(tmp_path)
    clock = Clock()
    d = Desk(p, clock)
    opened(p, "ticket/1", "login")
    d.round()
    login = d.sessions()["login"]
    d.close()
    assert d.sessions() == {} and d.sessions("ran")["login"].fields["holds"] == ["ticket/1"]
    assert d.sessions("ran")["login"].fields["why"] == "ergostat stopped"
    clock.go(60)
    d2 = Desk(p, clock)
    try:
        p.events.add("ticket.replied", item="ticket/1", source="customer", data={"text": "it still fails"})
        d2.round()
        s = d2.sessions()["login"]
        assert s.id == login.id and s.fields["holds"] == ["ticket/1"]
        last = fake.turns()[-1]
        assert last["resumed"] and last["session"] == fake.turns()[0]["session"]
        assert "BACK to you" not in last["text"] and "it still fails" in last["text"]
    finally:
        d2.close()


def test_a_cancelled_round_puts_off_the_sessions_it_did_not_reach(tmp_path, fake, said):
    fake.rules(rules=WAIT)
    p = project(tmp_path)
    d = Desk(p, Clock())
    try:
        opened(p, "ticket/1", "login")
        opened(p, "ticket/2", "billing")
        d.w.cancel.set()
        d.round()
        assert fake.turns() == []
        shared = p.events.query(n=None, item=item_of("desk"), type="ergostat.resident.shared")
        off = [e for e in shared if e["data"].get("put_off")][-1]["data"]["put_off"]
        assert {x["slot"] for x in off} == {"login", "billing"} and {x["why"] for x in off} == {"the run was cancelled"}
        d.w.cancel.clear()
        d.round()                                       # each put off goes now
        assert len(fake.turns()) == 2
    finally:
        d.close()


# ---- round 2 (docs/proposals/re-entrant-residents.md 15, Not built): the cases left untested, and an ask's link


def test_a_sessions_question_links_to_that_session_in_the_inbox(tmp_path, fake, said):
    from ergostat.resident import inbox as rinbox
    fake.rules(rules={"open": {"ask": "Which browser does {item}'s customer use?",
                               "status": {"is": "waiting", "on": "owner", "says": "asked the owner"}}})
    p = project(tmp_path)
    d = Desk(p, Clock())
    try:
        opened(p, "ticket/1", "login")
        d.round()
        login = d.sessions()["login"].id
        got = rinbox.entries(p, p.model.spec, d.clock())
        assert len(got) == 1
        e = got[0]
        assert e["link"] == f"/{login}" and e["session"] == login and e["about"] == "ticket/1"
        assert e["summary"].startswith(f"desk's session {login.removeprefix('session/')} asks about ticket/1: ")
        # ... and back: the session's page lists its questions (the Inbox's history items carry the session)
        from ergostat.inbox import entries as inbox_entries
        from ergostat.modelquery.answer import answer
        from ergostat.web.server import Live
        inbox_entries.entries(p, p.model.spec)              # (the live Inbox: its history written)
        design = json.loads((Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui" / "src" / "lib"
                             / "designs" / "current.json").read_text())
        panel = next(x for x in design["pages"]["session"]["panels"] if x.get("id") == "asks")
        t = time.time()
        got = answer(Live(p), p, panel["query"]["model"], {"item": login}, t - 3600, t + 5, 60,
                     time.monotonic() + 20, False)
        names = [c["name"] for c in got["columns"]]
        rows = [dict(zip(names, r)) for r in got["rows"]]
        assert [r["id"] for r in rows] == [f"ergostat.inbox/{e['id']}"] and rows[0]["state"] == "waiting", rows
        assert rows[0]["summary"] == e["summary"]
        other = answer(Live(p), p, panel["query"]["model"], {"item": "session/desk-none-00000000"}, t - 3600, t + 5,
                       60, time.monotonic() + 20, False)
        assert other["rows"] == []                       # (another session's page: none of them)
    finally:
        d.close()


def test_an_item_whose_key_changes_is_let_go_and_taken_by_its_new_keys_session(tmp_path, fake, said):
    fake.rules(rules=WAIT)
    p = project(tmp_path)
    clock = Clock()
    d = Desk(p, clock)
    try:
        opened(p, "ticket/1", "login")
        d.round()
        login = d.sessions()["login"]
        assert login.fields["holds"] == ["ticket/1"]
        p.events.add("ticket.moved", item="ticket/1", source="owner", data={"topic": "billing"})
        clock.go(1)
        d.round()
        s = d.sessions()
        assert s["login"].fields["holds"] == [] and s["billing"].fields["holds"] == ["ticket/1"]
        let_go = [e["data"]["last_move"] for e in p.events.query(n=None, item=login.id, type="hold.released")]
        assert let_go and "its key changed" in let_go[-1]
        assert "ticket/1 [open]" in fake.turns()[-1]["text"] and "the billing session" in fake.turns()[-1]["text"]
    finally:
        d.close()


def test_a_key_past_its_share_of_turns_an_hour_goes_last_in_a_round(tmp_path, fake, said):
    fake.rules(rules=WAIT)
    p = project(tmp_path)
    clock = Clock()
    d = Desk(p, clock)
    try:
        opened(p, "ticket/1", "login")                  # login's news is the oldest: it would go first
        clock.go(1)
        opened(p, "ticket/2", "billing")
        r = p.model.spec.blocks["desk"].resident
        share = max(2, r.turns_an_hour // max(1, r.most))
        d.w.recent_slot["login"] = [clock() - 60] * (share + 1)   # login has had more than its share this hour
        d.round()
        turns = fake.turns()
        assert len(turns) == 2
        assert "the billing session" in turns[0]["text"] and "the login session" in turns[1]["text"]
    finally:
        d.close()


def test_a_session_whose_item_left_its_states_while_it_waited_takes_no_turn(tmp_path, said):
    """After another session's turn a session's items are shared out again before its own: one that left the block's
    states while it waited (a ticket another turn resolved) is let go, and a session left holding nothing takes no
    turn (rounds.left_before_turn)."""
    import threading

    from ergostat.resident import assign as asg
    from ergostat.resident.rounds import Rounds
    p = project(tmp_path)
    r = Rounds.__new__(Rounds)
    r.p, r.spec = p, p.model.spec
    b = p.model.spec.blocks["desk"]
    shared = []
    r.lock = threading.Lock()
    r.share_out = lambda b, run, env: shared.append(run) or []
    h = asg.Holder("session/desk-login-1", "login", "login", holds=["ticket/1"])
    r.holders = lambda: [asg.Holder(h.id, h.key, h.slot, holds=[])]          # the share-out let it go
    assert r.left_before_turn(b, "run1", {}, h) and shared == ["run1"]
    assert any("left its states before its turn" in (x.get("decision") or "") for x in said)
    r.holders = lambda: [h]                                                  # still held: its turn as before
    assert not r.left_before_turn(b, "run1", {}, h)
