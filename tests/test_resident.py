"""Resident AI agents (SPEC §9.3, *A resident*; docs/proposals/resident-agents.md): an ``ai`` block filled by one
long-lived Claude Code session, each wake a turn. Run with a scripted stand-in for Claude Code
(tests/resident_fake_claude.py, the same stream-json), never a real model."""

import json
import os
import shlex
import sys
import textwrap
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.resident import ANSWERED, ASKED, HANDOFF, RESIDENT, STARTED, TURN, TURNED, item_of, read_live
from ergostat.resident import batch as bt
from ergostat.resident.wrapper import translate
from ergostat.spec import items as its
from ergostat.spec import read
from ergostat.spec.engine import Engine
from ergostat.store import Project

FAKE = Path(__file__).with_name("resident_fake_claude.py")

MODEL = """
name: t
materializations:
  change:
    query: key.startswith('change/')
    fields:
      state:
        values: [requested, building, ready, merged, rejected, sent-back]
    events:
      requested:
        when: type == 'change.requested'
        '...': data
        state: set('requested')
      ready:
        when: type == 'change.ready'
        '...': data
        state: set('ready')
      merged:
        when: type == 'change.merged'
        state: set('merged')
      rejected:
        when: type == 'change.rejected'
        '...': data
        state: set('rejected')
stocks:
  ready-changes:
    sensor: {materialization: change, state: ready, every: 1m}
goals:
  ready-merged:
    stock: ready-changes
    hold: "<= 0"
    @STALL@
actions:
  merge:
    run: @PY@ -m ergostat -C @ROOT@ event --add change.merged --item {change}
    gate: auto
    args: {change: the change's id}
  reject:
    run: @PY@ -m ergostat -C @ROOT@ event --add change.rejected --item {change}
    gate: auto
    args: {change: the change's id}
blocks:
  integrator:
    type: ai
    prompt: You integrate changes.
    model: haiku
    resident: @RESIDENT@
    on: {event: [change.ready, change.requested], emits: []}
    actions: [merge, reject]
    tools: []
    affects: goal.ready-merged
    timeout: 2m
"""


def fill(py, root, resident, stall) -> str:
    return (textwrap.dedent(MODEL).replace("@PY@", py).replace("@ROOT@", root).replace("@RESIDENT@", resident)
            .replace("@STALL@", stall))


def project(tmp_path, resident="{items: {materialization: change, states: [requested, ready]}, gap: 1s}", stall="",
            budget="") -> Project:
    root = tmp_path / "m"
    root.mkdir(exist_ok=True)
    text = fill(shlex.quote(sys.executable), shlex.quote(str(root)), resident, stall) + budget
    (root / "ergostat.yaml").write_text(text)
    return Project(mdl.load(root))


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """The stand-in, its rules written by the test (``rules(**r)``), its log of what it was given (``given()``)."""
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
    return F


def wait_for(cond, seconds=30.0):
    end = time.time() + seconds
    while time.time() < end:
        got = cond()
        if got:
            return got
        time.sleep(0.1)
    return cond()


SAID: list[str] = []
LAST: list = []


@pytest.fixture(autouse=True)
def _said():
    """What the engine said, and the record's last events, printed after each test (shown when it fails)."""
    LAST.clear()
    SAID.clear()
    yield
    print("\n".join(f"engine: {x}" for x in SAID[-40:]))
    for p in LAST[-1:]:
        for x in p.events.query(n=60):
            print("event:", x["seq"], round(x["time"] % 1000, 2), x["type"], x["item"], json.dumps(x["data"])[:200])


def start(p) -> Engine:
    SAID.clear()
    LAST.append(p)
    e = Engine(p, say=SAID.append)
    e.start_all()
    # (an event trigger's first look goes on from the newest event then: what is recorded before it is no wake)
    assert wait_for(lambda: "integrator" in e.triggers.at, 20)
    return e


def events(p, type, item=None):
    return p.events.query(n=None, type=type, item=item)


def state_of(p, id):
    it = its.one(p.events, p.model.spec, id)
    return it.state if it else None


def ready(p, *ids, **data):
    for i in ids:
        p.events.add("change.ready", item=i, source="feed", data={"title": f"title of {i}", **data})


# ---- the model


def test_resident_compiles_with_its_daemon_and_object(tmp_path):
    p = project(tmp_path)
    spec = p.model.spec
    b = spec.blocks["integrator"]
    assert b.resident.materialization == "change" and b.resident.states == ("requested", "ready")
    assert b.params["daemon"] == "resident.integrator"
    assert "ergostat.resident.wrapper integrator" in spec.daemons["resident.integrator"].run
    assert spec.daemons["resident.integrator"].concurrency == 1
    assert RESIDENT in spec.items


@pytest.mark.parametrize("resident, says", [
    ("{items: {materialization: nope}}", "no materialization"),
    ("{items: {materialization: change, states: [lost]}}", "not among"),
    ("{handoff: 5}", "handoff"),
    ("{turns-an-hour: 0}", "turns-an-hour"),
    ("{bogus: 1}", "bogus"),
])
def test_resident_mistakes_are_said(tmp_path, resident, says):
    root = tmp_path / "m"
    root.mkdir(exist_ok=True)
    (root / "ergostat.yaml").write_text(fill("python3", str(root), resident, ""))
    _, probs = read(root / "ergostat.yaml")
    errors = [x.message for x in probs if x.level == "error"]
    assert any(says in m for m in errors), errors


def test_translate_reads_status_lines_into_claims_decisions_and_asks():
    text = "\n".join([
        "I merged one.",
        json.dumps({"status": {"item": "change/1", "is": "done", "state": "merged", "says": "suite green"}}),
        json.dumps({"status": {"item": "change/2", "is": "declined", "says": "not mine"}}),
        json.dumps({"ask": {"item": "change/3", "question": "Merge change/3 over change/4?"}}),
        json.dumps({"status": {"item": "change/5", "is": "waiting", "on": "owner", "says": "which first?"}}),
        json.dumps({"answer": {"message": "ergostat.message/abc", "says": "ok"}}),
    ])
    lines, statuses, asks = translate(text, {"change/1"}, "session/x-1", "haiku")
    objs = [json.loads(x) for x in lines if x.startswith("{")]
    claim = next(o["claim"] for o in objs if "claim" in o)
    assert claim["about"] == "change/1" and claim["check"] == {"state": "merged"} and claim["session"] == "session/x-1"
    assert any(o.get("decision", "").startswith("change/2: declined") for o in objs)
    assert any(o.get("answer", {}).get("session") == "session/x-1" for o in objs)
    assert [a["item"] for a in asks] == ["change/3", "change/5"]
    assert statuses["change/3"] == {"is": "waiting", "on": "owner", "says": "Merge change/3 over change/4?"}


def test_waiting_on_the_owner_with_a_reason_is_an_ask_in_the_inbox():
    """A session often writes its reason into ``on`` ("owner: Bash permission is denied, ..."): it waits on the owner
    as much as a bare "owner" does, so it is an implied ask (an Inbox entry), its reason the question when it said no
    "says". Someone else, or a word that only starts like it, is not the owner (pilot B: the Inbox said "nothing waits
    on you" while the change was stuck)."""
    def st(item, on, **more):
        return json.dumps({"status": {"item": item, "is": "waiting", "on": on, **more}})
    text = "\n".join([st("pr/1", "owner: Bash permission is denied, git push refused"),
                      st("pr/2", "The owner (merge needs a human)", says="May I merge pr/2?"),
                      st("pr/3", "owner's approval"), st("pr/4", "you"), st("pr/5", "CI"),
                      st("pr/6", "ownership team"), st("pr/7", "your reviewer")])
    _, statuses, asks = translate(text, set(), "session/x", None)
    assert [(a["item"], a["question"]) for a in asks] == [
        ("pr/1", "pr/1: Bash permission is denied, git push refused"), ("pr/2", "May I merge pr/2?"),
        ("pr/3", "pr/3: approval"), ("pr/4", "pr/4: what should I do?")]
    assert all(a.get("implied") for a in asks) and statuses["pr/5"]["on"] == "CI"


def test_a_reply_is_read_for_the_page_by_the_wrappers_own_reader():
    """The page draws a reply as the wrapper reads it (resident/protocol.py): its words kept, each protocol line what it
    says; a line that does not read as one stays in the words, as written."""
    from ergostat.resident import protocol
    bad = '{"status": {"item": "change/9", "is": "maybe"}}'
    text = "\n".join(["Merged one.", json.dumps({"status": {"item": "change/1", "is": "done", "state": "merged"}}), bad,
                      json.dumps({"answer": {"message": "ergostat.message/abc", "says": "ok"}})])
    r = protocol.reply(text)
    assert r["prose"] == "Merged one.\n" + bad
    assert [(x["kind"], x.get("item") or x.get("message")) for x in r["lines"]] == \
        [("status", "change/1"), ("answer", "ergostat.message/abc")]
    assert r["lines"][0]["raw"].startswith('{"status"') and protocol.reply("just words") is None
    lines, _, _ = translate(text, set(), "session/x", None)        # (the same reading: a claim of the same words)
    claim = next(json.loads(x)["claim"] for x in lines if x.startswith('{"claim"'))
    assert claim["says"] == protocol.words("change/1", r["lines"][0])


# ---- live, with the stand-in


def test_turns_batch_what_waits_while_busy_and_claims_are_checked(tmp_path, fake):
    """One turn at a time: what comes while a turn is under way is one batch in the next; each item's done is a claim
    checked against the record (merged by the valve: verified)."""
    fake.rules(sleep=2.0, rules={"ready": {"act": "merge", "args": {"change": "{item}"},
                                           "status": {"is": "done", "state": "merged", "says": "merged it"}}})
    p = project(tmp_path)
    e = start(p)
    try:
        ready(p, "change/1")
        assert wait_for(lambda: events(p, TURN, item_of("integrator")))
        ready(p, "change/2", "change/3", "change/4")          # while the first turn is busy
        assert wait_for(lambda: all(state_of(p, f"change/{i}") == "merged" for i in range(1, 5)), 60)
        given = fake.given()
        assert len(given) == 2, [g["text"][:80] for g in given]       # two turns, not four
        assert "change/1 [ready]" in given[0]["text"]
        assert all(f"change/{i} [ready]" in given[1]["text"] for i in (2, 3, 4))
        assert len({g["session"] for g in given}) == 1                # one session
        claims = wait_for(lambda: [c for c in events(p, "ergostat.claim.verified")] if len(
            events(p, "ergostat.claim.verified")) >= 4 else None, 30)
        assert claims, events(p, "ergostat.claim.*")
        runs = events(p, "agent.ran", "integrator")
        assert runs and all((r["data"].get("ai") or {}).get("cost_usd") == pytest.approx(0.01) for r in runs[:2])
        turned = events(p, TURNED, item_of("integrator"))
        assert [t["data"]["turn"] for t in turned] == [1, 2]
        live = read_live(p.dir, "integrator")
        assert live["state"] == "ready" and live["session_id"] == given[0]["session"]
        # its session is an item, its transcript folded as its lines
        sess = events(p, "session.started")
        assert sess and sess[0]["item"].startswith("session/integrator-")
    finally:
        e.close()


def ask_model(p, text):
    from tests.test_model_query_refused_prompt_log import ask, rows
    got = ask(p, text)
    assert not got.get("error"), got
    return rows(got)


def test_readings_queue_and_the_api_say_what_waits_owner_first(tmp_path):
    """Before any turn: the items waiting, and the owner's message ahead of them; the block's readings say so."""
    from ergostat.messages import route
    from ergostat.resident.api import get
    p = project(tmp_path)
    ready(p, "change/1", "change/2")
    route.send(p, p.model.spec, "hold merges until the flaky test is fixed", about="block.integrator", via="page")
    q = bt.queue(p, p.model.spec.blocks["integrator"])
    assert [r["kind"] for r in q] == ["message", "item", "item"]
    assert q[0]["priority"] == "owner" and "flaky" in q[0]["text"]
    got = ask_model(p, "all | where kind = block and name = integrator and resident | show resident, turn state, "
                       "queued, state item | as table")
    assert got and got[0]["queued"] == 3 and got[0]["state item"] == "ergostat.resident/integrator"
    assert got[0]["turn state"] == "stopped"
    qrows = ask_model(p, "all | where kind = block and name = integrator | queue | as table")
    assert [r["kind"] for r in qrows] == ["message", "item", "item"]
    code, data = get(p, "integrator")
    assert code == 200 and len(data["queue"]) == 3 and data["config"]["materialization"] == "change"
    assert get(p, "nope")[0] == 404


def test_chat_wakes_it_and_comes_first_and_is_answered(tmp_path, fake):
    from ergostat.messages import record, route
    fake.rules(sleep=0.5, heard="holding merges", rules={"ready": {"status": {"is": "waiting", "on": "owner's hold",
                                                                                "says": "held"}}})
    p = project(tmp_path)
    e = start(p)
    try:
        ready(p, "change/1")
        assert wait_for(lambda: len(fake.given()) == 1)
        m = route.send(p, p.model.spec, "hold merges until the flaky test is fixed", about="integrator", via="page")
        assert wait_for(lambda: len(fake.given()) == 2)
        text = fake.given()[1]["text"]
        assert text.index("From the owner") < text.index("Items you are responsible for")
        assert "hold merges" in text and "change/1 [ready]" in text          # still unhandled: given again
        assert wait_for(lambda: (record.get(p, m["id"]) or {}).get("state") == "answered")
        turned = wait_for(lambda: (lambda t: t if len(t) >= 2 else None)(events(p, TURNED, item_of("integrator"))))
        assert turned[-1]["data"]["unhandled"] == {"change/1": 2}
        starts = events(p, "agent.started", "integrator")
        assert starts[-1]["data"]["trigger"] == "chat" and starts[-1]["data"]["turn"] == 2
        assert starts[-1]["data"]["session"].startswith("session/integrator-")
    finally:
        e.close()


def test_a_restart_mid_session_keeps_its_chat_growing(tmp_path, fake):
    """The engine restarted mid-session: the resumed session's new turns reach its transcript's events, so the chat
    shows them, each line once (the reader reads on from where it was left)."""
    from ergostat.messages import record, route
    from ergostat.resident import api
    fake.rules(sleep=0.2, heard="before the restart")
    p = project(tmp_path)

    def chat():
        return json.dumps(api.get(p, "integrator")[1]["conversation"])
    e = start(p)
    try:
        m = route.send(p, p.model.spec, "first message", about="integrator", via="page")
        assert wait_for(lambda: (record.get(p, m["id"]) or {}).get("state") == "answered")
        assert wait_for(lambda: "heard: before the restart" in chat())
    finally:
        e.close()
    fake.rules(sleep=0.2, heard="after the restart")
    e = start(p)
    try:
        m = route.send(p, p.model.spec, "second message", about="integrator", via="page")
        assert wait_for(lambda: (record.get(p, m["id"]) or {}).get("state") == "answered")
        assert fake.given()[-1]["resumed"] and fake.given()[-1]["session"] == fake.given()[0]["session"]
        assert wait_for(lambda: "heard: after the restart" in chat()), "the resumed session's turn, in the chat"
        assert "second message" in chat()
        session = api.get(p, "integrator")[1]["session"]
        evs = p.events.query(n=None, item=session, type="claude.*")
        assert len(evs) == len({e["id"] for e in evs})
        assert len(evs) == len((p.dir / "sessions" / f"{session.split('/', 1)[1]}.jsonl").read_text().splitlines())
    finally:
        e.close()


def test_a_question_goes_to_the_inbox_and_the_item_comes_back_until_answered(tmp_path, fake):
    """Level-triggered: an item it asked about instead of working stays its own, and is given again (its turns
    unhandled counted); the answer wakes it and is in its next turn."""
    from ergostat.inbox import answer, entries
    fake.rules(sleep=0.2, rules={"change/1": {"ask": "Merge {item} although its suite is flaky?"},
                                 "ready": {"act": "merge", "args": {"change": "{item}"},
                                           "status": {"is": "done", "state": "merged"}}})
    p = project(tmp_path, resident="{items: {materialization: change, states: [requested, ready]}, gap: 1s}")
    e = start(p)
    try:
        ready(p, "change/1")
        asked = wait_for(lambda: [x for x in entries.entries(p, p.model.spec) if x["kind"] == "resident"])
        assert asked and "flaky" in asked[0]["summary"] and asked[0]["type"] == "question"
        assert asked[0]["verbs"] == ["approve", "deny"] and [b["label"] for b in asked[0]["buttons"]] == ["Yes", "No"]
        ready(p, "change/2")                                   # another wake: change/1 is given again
        assert wait_for(lambda: state_of(p, "change/2") == "merged")
        assert "change/1 [ready] unhandled for 1 turn" in fake.given()[1]["text"]
        answer.answer(p, p.model.spec, asked[0]["id"], "approve", note="yes, merge it")
        assert wait_for(lambda: len(fake.given()) == 3)
        third = fake.given()[2]["text"]
        assert "Answers to your questions" in third and "yes, merge it" in third
        starts = events(p, "agent.started", "integrator")
        assert starts[-1]["data"]["trigger"] == "answer"
    finally:
        e.close()


def test_the_same_question_is_one_about_the_same_item_or_the_same_words():
    from ergostat.resident.inbox import same
    assert same({"item": "change/1", "question": "Merge it?"}, {"item": "change/1", "question": "Shall I merge?"})
    assert not same({"item": "change/1", "question": "Merge it?"}, {"item": "change/2", "question": "Merge it?"})
    assert not same({"item": None, "question": "Merge it?"}, {"item": "change/1", "question": "Merge it?"})
    assert same({"item": None, "question": "Hold  merges, today?"}, {"item": None, "question": "hold merges today"})
    assert not same({"item": None, "question": "Hold merges?"}, {"item": None, "question": "Hold releases?"})


def test_a_question_still_waiting_is_not_asked_again_on_its_scheduled_turns(tmp_path, fake):
    """A question waiting in the Inbox is one entry however many of its turns ask it again: each repeat is linked to
    the waiting one (the turn's ``asked_again``), and each turn is told which of its questions still wait."""
    from ergostat.inbox import entries
    fake.rules(sleep=0.1, rules={"change/1": {"ask": "Merge {item} although its suite is flaky?"}})
    p = project(tmp_path)
    y = tmp_path / "m" / "ergostat.yaml"
    y.write_text(y.read_text().replace("    timeout: 2m\n", "    timeout: 2m\n    every: 1s\n"))
    p = Project(mdl.load(tmp_path / "m"))
    e = start(p)
    try:
        ready(p, "change/1")
        turned = wait_for(lambda: (lambda t: t if len(t) >= 3 else None)(events(p, TURNED, item_of("integrator"))))
        assert turned and len(turned) >= 3, "a first turn and two scheduled ones"
        asked = [x for x in entries.entries(p, p.model.spec) if x["kind"] == "resident"]
        assert len(asked) == 1 and "flaky" in asked[0]["summary"]
        assert len(events(p, ASKED, item_of("integrator"))) == 1
        assert all(t["data"].get("asked_again") == [asked[0]["ask"]] for t in turned[1:3])
        for g in fake.given()[1:3]:
            assert "Your questions still waiting for the owner" in g["text"] and asked[0]["ask"] in g["text"]
    finally:
        e.close()


def test_handoff_writes_its_state_and_a_fresh_session_starts_from_it_and_a_restart_resumes(tmp_path, fake):
    fake.rules(sleep=0.1, context_start=8000, context_step=3000, note="I keep change/1 canonical over change/9.",
               rules={"ready": {"act": "merge", "args": {"change": "{item}"},
                                "status": {"is": "done", "state": "merged"}}})
    p = project(tmp_path, resident="{items: {materialization: change, states: [requested, ready]}, gap: 1s, "
                                   "handoff: 10000}")   # (8000 + 3000 a turn: the first turn's end hands off; its successor's do not)
    e = start(p)
    try:
        ready(p, "change/1")
        assert wait_for(lambda: events(p, HANDOFF, item_of("integrator")))
        h = events(p, HANDOFF, item_of("integrator"))[0]["data"]
        assert "canonical" in h["note"] and h["context"] >= 10000
        # the agent page's What it knows and Its sessions, as model queries (owner, 2026-12-05)
        assert wait_for(lambda: "canonical" in str((ask_model(p, "all | where kind = block and name = integrator and "
                                                              "resident | show knows, handoffs | as table") or [{}])[0].get("knows")))
        ss = ask_model(p, "all | where kind = block and name = integrator | sessions | sort -started | as table")
        assert ss and "model" in ss[0] and ss[0]["state"]
        ready(p, "change/2")
        assert wait_for(lambda: state_of(p, "change/2") == "merged")
        given = fake.given()
        assert given[1]["text"].startswith("Your context has grown")
        assert given[2]["session"] != given[0]["session"]               # a fresh session ...
        sess = [x["data"] for x in events(p, STARTED, item_of("integrator"))]
        assert [s["how"] for s in sess] == ["fresh", "handoff"]
        ends = events(p, "session.ran")
        assert ends and "canonical" in ends[0]["data"]["said"]
    finally:
        e.close()
    e = start(p)                                                         # ... and a restart resumes it
    try:
        ready(p, "change/3")
        assert wait_for(lambda: state_of(p, "change/3") == "merged")
        third = next(g for g in fake.given() if "change/3 [ready]" in g["text"])
        assert third["resumed"] and third["session"] == given[2]["session"]
        assert [x["data"]["how"] for x in events(p, STARTED, item_of("integrator"))][-1] == "resume"
    finally:
        e.close()


def test_a_resident_that_never_acts_is_caught_by_its_goals_stall(tmp_path, fake):
    """It answers every turn and does nothing: its items stay (their turns unhandled grow, given again at each wake)
    and stall: on the goal it serves reads stuck, saying why."""
    fake.rules(sleep=0.1, rules={"ready": {"status": {"is": "waiting", "on": "nothing", "says": "later"}}})
    p = project(tmp_path, resident="{items: {materialization: change, states: [requested, ready]}, gap: 1s}",
                stall="stall: {by: 1, within: 6s}")
    e = start(p)
    try:
        for i in range(1, 4):
            ready(p, f"change/{i}")
            wait_for(lambda i=i: len(events(p, TURNED, item_of("integrator"))) >= i, 20)
        stuck = wait_for(lambda: events(p, "goal.stuck", "ready-merged"), 30)
        assert stuck and "has not improved" in stuck[0]["data"]["why"]
        turned = events(p, TURNED, item_of("integrator"))
        un = turned[-1]["data"]["unhandled"]           # (wakes that came while it was busy share a turn)
        assert un["change/1"] == len(turned) and set(un) == {"change/1", "change/2", "change/3"}
    finally:
        e.close()


def test_the_days_budget_refuses_a_turn(tmp_path, fake):
    fake.rules(sleep=0.1, cost_step=0.6, rules={"ready": {"act": "merge", "args": {"change": "{item}"},
                                                          "status": {"is": "done", "state": "merged"}}})
    p = project(tmp_path, budget="budget: {daily: 1, max-cost: 0.5}\n")
    e = start(p)
    try:
        ready(p, "change/1")
        said = lambda: [(x["type"], x["item"], json.dumps(x["data"])[:160]) for x in p.events.query(n=40)] + SAID[-20:]  # noqa: E731
        assert wait_for(lambda: state_of(p, "change/1") == "merged", 60), said()
        assert wait_for(lambda: events(p, "agent.ran", "integrator") or events(p, "agent.failed", "integrator")), said()
        ready(p, "change/2")
        assert wait_for(lambda: events(p, "budget.refused", "integrator"), 30), said()
        assert state_of(p, "change/2") == "ready" and len(fake.given()) == 1
    finally:
        e.close()


def test_the_ai_hold_refuses_a_turn(tmp_path, fake):
    from ergostat import aihold
    from tests.test_ai_defaults import reset_text
    fake.rules(sleep=0.1, rules={"ready": {"act": "merge", "args": {"change": "{item}"},
                                           "status": {"is": "done", "state": "merged"}}})
    p = project(tmp_path)
    e = start(p)
    try:
        aihold.record(p.dir, reset_text(time.time() + 3600), p.events, block="integrator")
        ready(p, "change/1")
        assert wait_for(lambda: any(x.startswith("integrator: not run: ") for x in SAID), 30), SAID[-20:]
        assert state_of(p, "change/1") == "ready" and fake.given() == [] and not events(p, "agent.started", "integrator")
    finally:
        e.close()


def test_turns_an_hour_bounds_a_resident_that_spins(tmp_path, fake):
    fake.rules(sleep=0.05, rules={"ready": {"status": {"is": "declined", "says": "no"}}})
    p = project(tmp_path, resident="{items: {materialization: change, states: [ready]}, gap: 1s, turns-an-hour: 2}")
    e = start(p)
    try:
        for i in range(1, 5):
            ready(p, f"change/{i}")
            time.sleep(1.5)
        assert wait_for(lambda: any("turns-an-hour" in str(x["data"].get("decision"))
                                    for x in events(p, "controller.decided,block.decided,agent.decided")) or
                        any("turns-an-hour" in json.dumps(x["data"]) for x in events(p, "*", "integrator")), 20)
        assert len(fake.given()) == 2
    finally:
        e.close()
