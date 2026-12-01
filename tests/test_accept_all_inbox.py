"""``accept: all`` answers the Inbox by policy (the owner, 2026-11-30: "I just pick the easiest option that would make it
change things. I don't want to approve anything, man."; ergostat/inbox/policy.py): each entry about modelling's own
model and pages answered with the option that makes the change, recorded as by policy and kept in the Inbox's
answered history, each tried at most three times and then said as a fault; what acts on the world never. And the
template's words: ``pages: true`` means ask, a wrong word is an error. No test spends AI: nothing here runs a block."""

from __future__ import annotations

import textwrap
import time

import pytest

from ergostat import model as mdl
from ergostat.actions import record
from ergostat.inbox import entries, history, policy
from ergostat.numbers import proposals as pr
from ergostat.numbers import requests as rq
from ergostat.spec import items as its
from ergostat.spec import read
from ergostat.spec.ir import INBOX
from ergostat.store import Project

from . import test_inbox as ti
from . import test_modelling_core as mc


def _inbox(p, eid: str):
    return its.one(p.events, p.model.spec, history.item_of(eid), INBOX)


# ---- the template's words

def _with(tmp_path, line: str):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "ergostat.yaml").write_text("name: t\nstocks:\n  a: {unit: x}\nuses:\n  modelling:\n    use: modelling\n"
                                            f"    with:\n      ai: false\n      {line}\n")
    spec, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    return spec, [str(x) for x in problems if x.level == "error"]


@pytest.mark.parametrize("word, on", [("true", True), ("on", True), ("ask", True), ("off", False), ("false", False)])
def test_pages_true_and_on_mean_ask(tmp_path, word, on):
    spec, errors = _with(tmp_path, f"pages: {word}")
    assert not errors, errors
    assert ("questions-open" in spec.stocks) is on


def test_a_wrong_word_is_an_error_that_says_the_words_it_takes(tmp_path):
    _, errors = _with(tmp_path / "a", "pages: yes")
    assert errors and "pages: one of off, ask, auto; true means ask; on means ask" in errors[0] and "all means auto" in errors[0]
    _, errors = _with(tmp_path / "b", "redesign: maybe")
    assert errors and "redesign: a map, or one of" in errors[0] and "false" in errors[0]


def test_redesign_and_review_false_mean_off(tmp_path):
    spec, errors = _with(tmp_path / "a", "redesign: false")
    assert not errors and "changes-made-by-redesigner" not in spec.flows
    spec, errors = _with(tmp_path / "b", "redesign: true")
    assert not errors


# ---- a request modelling holds: handed back by policy, at most three times

def held(tmp_path, monkeypatch, code: str = "collector-undescribed"):
    monkeypatch.setattr(mc, "MODELLING", mc.MODELLING + "      accept: all\n")
    return ti.held_request(tmp_path, code)


def test_a_held_request_is_handed_back_by_policy_and_kept_in_the_history(tmp_path, monkeypatch):
    p, r, eid = held(tmp_path, monkeypatch)
    assert policy.on(p.model.spec)
    got = policy.run(p)
    assert {"id": eid, "verb": "approve", "said": got["answered"][0]["said"]} in got["answered"]
    x = rq.stored(p)[r["id"]]
    assert x["state"] == "open" and x["approved_by"] == "judge"
    it = _inbox(p, eid)
    assert it.state == "approved" and it.fields["note"] == policy.POLICY and it.fields["by"] == "judge"


def test_a_request_held_again_is_tried_at_most_three_times_then_a_fault(tmp_path, monkeypatch):
    p, r, eid = held(tmp_path, monkeypatch)

    from ergostat.faults import FAULT, Faults
    f = Faults(p)
    for n in range(policy.TRIES):
        assert [x["id"] for x in policy.run(p, faults=f)["answered"]] == [eid]
        assert policy.tried(p, eid) == n + 1
        rq.mark(p, rq.stored(p)[r["id"]], "held", "the ai tier: nothing", tried={"ai": 2})   # held again
    got = policy.run(p, faults=f)
    assert got["answered"] == [] and eid in got["gave_up"]                 # not a loop: left for the owner
    assert rq.stored(p)[r["id"]]["state"] == "held" and f"accept-all/{eid}" in f.open
    assert eid in {e["id"] for e in entries.entries(p)}
    # (the owner, 2026-12-01: the fault names the request, links it, and says what it asked and why it waits)
    entry = next(e for e in entries.entries(p) if e["id"] == eid)
    x = f.open[f"accept-all/{eid}"]
    assert x["about"] == entry["link"].removeprefix("/item/") and x["entry"] == f"ergostat.inbox/{eid}"
    assert x["asked"] == entry["title"] and x["waits"] == entry["waits"] and x["asked"]
    from ergostat.spec import items as its
    it = next(i for i in its.project(p.events, p.model.spec, FAULT) if i.id == f"{FAULT}/accept-all/{eid}")
    assert it.state == "open" and it.fields["asked"] == entry["title"] and it.fields["about"] == x["about"]


def test_a_request_only_the_owner_answers_stays_and_says_so(tmp_path, monkeypatch):
    p, _, _ = held(tmp_path, monkeypatch)
    mine = [r for r in rq.current(p, ("held",)) if r["code"] in rq.OWNER]
    assert mine
    policy.run(p)
    for r in mine:
        assert rq.stored(p)[r["id"]]["state"] == "held"
        e = entries.find(p, p.model.spec, f"request/{r['id']}")
        assert e["waits"].startswith("accept: all leaves it to you: ")


def test_no_request_is_handed_to_the_ai_past_ai_daily(tmp_path, monkeypatch):
    p, r, eid = held(tmp_path, monkeypatch)
    from ergostat.numbers import modeller_spend as ms
    monkeypatch.setattr(ms, "total", lambda p, now=None, reviewer=True: 1e9)
    assert policy.run(p)["answered"] == [] and policy.tried(p, eid) == 0
    assert rq.stored(p)[r["id"]]["state"] == "held"


# ---- a model change the judge left, and what acts on the world

ALL = ti.EXTRA.replace("blocks:\n", "blocks:\n  judge:\n    type: judge\n    accept: all\n", 1)


def test_a_passed_change_left_waiting_is_accepted_by_policy(tmp_path):
    p, snap = ti.project(tmp_path, ti.QUEUE + ALL)
    c = pr.propose_values(p, {"k": "3"}, snap)
    pr.event(p, c["id"], "passed", {"verdict": {"verdict": "passed", "why": "better", "at": time.time(), "by": "judge"}})
    eid = f"change/{c['id']}"
    assert eid in {e["id"] for e in entries.entries(p)}
    assert policy.run(p)["answered"] == []                                 # the judge's to write, for now
    got = policy.run(p, now=time.time() + policy.AFTER + 1)
    assert [x["id"] for x in got["answered"]] == [eid]
    applied = pr.stored(p)[c["id"]]
    assert applied["state"] == "accepted"
    assert (applied.get("applied") or {}).get("policy") == "by policy (accept: all), written by judge"
    it = _inbox(p, eid)
    assert it.state == "approved" and it.fields["note"] == policy.POLICY


def test_held_world_actions_are_never_answered_and_say_what_does(tmp_path):
    p, snap = ti.project(tmp_path, ti.QUEUE + ALL)
    got = ti.seed(p, snap)
    policy.run(p, now=time.time() + policy.AFTER + 1)
    assert record.get(p, got["action"]["id"])["state"] == "requested"
    es = {e["kind"]: e for e in entries.entries(p)}
    assert {"action", "advise", "steptest", "person"} <= set(es)
    for k in ("action", "advise", "steptest"):
        assert es[k]["waits"].startswith(policy.WORLD)
    assert es["person"]["waits"].startswith("accept: all leaves it to you")
    assert not p.events.query(n=None, type=policy.TRIED)


def test_without_accept_all_nothing_is_answered(tmp_path):
    p, snap = ti.project(tmp_path)
    ti.seed(p, snap)
    assert policy.run(p) == {"answered": [], "gave_up": {}}
    assert all(not str(e.get("waits") or "").startswith("accept: all") for e in entries.entries(p))


# ---- the ladder: a move made by policy; an action held for its incumbent never

def ladder(tmp_path, phase: str, theirs: int):
    from .test_ladder_engine import project
    p = project(tmp_path, 2, theirs, phase)
    y = tmp_path / "ergostat.yaml"
    y.write_text(y.read_text() + textwrap.indent("judge:\n  type: judge\n  accept: all\n", "  "))
    return Project(mdl.load(tmp_path))


def test_a_ladder_move_is_made_by_policy(tmp_path, monkeypatch):
    from ergostat.ladder import moves as mv
    p = ladder(tmp_path, "shadow", 2)
    asked = {"kind": "move", "from": {"rung": "program", "phase": "shadow", "sample": 1},
             "to": {"rung": "rule", "phase": "approval"}, "evidence": "matched 50 of the 50 sampled", "summary": "move it"}
    monkeypatch.setattr(mv, "assess", lambda p, spec, role, now=None: asked if role == "sorter" else None)
    got = policy.run(p)
    assert [x["id"] for x in got["answered"]] == ["ladder/sorter"]
    assert p.events.query(n=None, type="ladder.moved")
    assert "phase: approval" in (tmp_path / "ergostat.yaml").read_text()


def test_an_action_held_for_the_incumbent_is_never_answered(tmp_path):
    from .test_ladder_engine import opened, run
    p = ladder(tmp_path, "approval", 3)
    run(p)
    assert policy.run(p)["answered"] == []
    assert opened(p) == []
    e = next(e for e in entries.entries(p) if e["kind"] == "ladder")
    assert e["waits"].startswith(policy.WORLD)


def test_check_says_what_auto_and_all_leave_for_the_owner(tmp_path):
    from ergostat.cli.spec_cmds import accept_line
    spec, _ = _with(tmp_path, "accept: all")
    line = accept_line(spec)
    assert line.startswith("yours is accept: all, pages: off. ") and (
        "accept: auto leaves removals, rewires, renames, redesigns and goals for you; accept: all leaves only actions "
        "on the world.") in line and line.endswith("written by policy under accept: all, else proposed to you.")
    spec, _ = _with(tmp_path / "auto", "pages: all")
    assert accept_line(spec).startswith("yours is accept: owner, pages: auto. ")


# ---- a tripped breaker: reset by policy after a cool-down that doubles, at most RESETS times in 24 hours

POKED = ALL.replace("blocks:\n", "blocks:\n  poked:\n    type: program\n    on: {event: queue.poked}\n    run: \"true\"\n"
                    "  pushy:\n    type: program\n    on: {event: queue.pushy}\n    run: \"true\"\n    actions: [push]\n", 1)


def trip(p, block: str = "poked", at: float | None = None) -> dict:
    return p.events.add("trigger.tripped", item=block, source="ergostat", data={"runs": 61, "most": 60, "window": 60.0},
                        at=at)


def breaker(p, block: str = "poked"):
    return next((e for e in entries.entries(p) if e["kind"] == "breaker" and e["block"] == block), None)


def test_a_tripped_breaker_is_reset_by_policy_after_a_cool_down_that_doubles(tmp_path):
    p, _ = ti.project(tmp_path, ti.QUEUE + POKED)
    t0 = time.time()
    x = trip(p, at=t0)
    e = breaker(p)
    assert e["waits"].startswith("accept: all resets it at ") and "cool-down of 1 min (reset 1 of at most 6" in e["waits"]
    assert policy.run(p, now=t0 + 30)["answered"] == []                     # cooling still
    got = policy.run(p, now=t0 + 61)
    assert [a["id"] for a in got["answered"]] == [e["id"]]
    assert "reset after 1 min (reset 1 of at most 6" in got["answered"][0]["said"]
    r = p.events.query(n=1, type="trigger.reset", item="poked")[0]
    assert r["data"]["policy"] == policy.POLICY and r["data"]["reset"] == 1 and r["data"]["tripped"] == x["seq"]
    assert breaker(p) is None
    assert _inbox(p, e["id"]).fields["note"] == policy.POLICY             # in the Inbox's answered history
    t1 = time.time()
    trip(p, at=t1)                                                          # tripped again: two minutes now
    assert "cool-down of 2 min (reset 2 of" in breaker(p)["waits"]
    assert policy.run(p, now=t1 + 61)["answered"] == []
    assert len(policy.run(p, now=t1 + 121)["answered"]) == 1
    assert p.events.query(n=1, type="trigger.reset", item="poked")[0]["data"]["cooldown"] == 120.0


def test_past_six_resets_in_a_day_it_is_held_for_the_owner_whose_reset_starts_afresh(tmp_path):
    from ergostat.inbox import answer
    p, _ = ti.project(tmp_path, ti.QUEUE + POKED)
    for k in range(policy.RESETS):
        p.events.add("trigger.reset", item="poked", source="judge", data={"policy": policy.POLICY, "reset": k + 1})
    trip(p)
    e = breaker(p)
    assert e["waits"].startswith(f"accept: all reset it {policy.RESETS} times in 24 hours")
    assert policy.run(p, now=time.time() + 600)["answered"] == []
    answer.answer(p, None, e["id"], "approve")                             # the owner's own reset
    trip(p)
    assert "cool-down of 1 min (reset 1 of" in breaker(p)["waits"]


def test_a_breaker_on_a_block_that_asks_for_actions_on_the_world_stays_the_owners(tmp_path):
    p, _ = ti.project(tmp_path, ti.QUEUE + POKED)
    trip(p, "pushy")
    e = breaker(p, "pushy")
    assert e["waits"].startswith("accept: all leaves it to you: pushy's runs ask for actions on the world (push)")
    assert policy.run(p, now=time.time() + 3600)["answered"] == []
    assert not p.events.query(n=None, type="trigger.reset")


def test_without_accept_all_a_breaker_is_never_reset(tmp_path):
    p, _ = ti.project(tmp_path, ti.QUEUE + ti.EXTRA.replace(
        "blocks:\n", "blocks:\n  poked:\n    type: program\n    on: {event: queue.poked}\n    run: \"true\"\n", 1))
    trip(p)
    assert policy.run(p, now=time.time() + 3600)["answered"] == []
    assert not str(breaker(p).get("waits") or "").startswith("accept: all")
