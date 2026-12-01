"""A candidate standing alone whose outcomes worsen is returned (docs/bible/proposals/ladder-moves.md §6): once it has
stood a day, its goals met less of the time than in the same span before it stood alone proposes a return to
approval of every action, an Inbox decision with its evidence; the incumbent it replaced is written back in the
role's place and the candidate as its own block again. Under ``accept: all`` it is made by policy, recorded, and its
edit undoes it. A retired check whose goal worsens returns to its rule. A fake clock in the record: nothing sleeps."""

from __future__ import annotations

import textwrap
import time

from ergostat import model as mdl
from ergostat.inbox import entries, history, policy
from ergostat.ladder import moves
from ergostat.ladder import readings as rd
from ergostat.numbers import proposals as pr
from ergostat.numbers import verify
from ergostat.numbers import yamledit as ye
from ergostat.spec import items as its
from ergostat.spec.ir import INBOX
from ergostat.store import Project

DAY = 86400.0
MODEL = """\
name: t
stocks:
  queue:
    sensor: {manual: true}
flows:
  handled:
    from: queue
goals:
  queue-short:
    stock: queue
    hold: "<= 10"
agents:
  helper-ai: {kind: ai, model: fake}
blocks:
  triage:
    type: person
    ask: say urgent or routine
    out: flow.handled
    every: 10m
    moving: {to: triage-ai, phase: approval, sample: 0.1}
  triage-ai:
    type: ai
    agent: helper-ai
    prompt: say urgent or routine
    out: flow.handled
"""


def project(tmp_path, judge: bool = False) -> Project:
    text = MODEL + (textwrap.indent("judge:\n  type: judge\n  accept: all\n", "  ") if judge else "")
    (tmp_path / "ergostat.yaml").write_text(text)
    rd.forget()
    return Project(mdl.load(tmp_path))


def stand_alone(p, at: float) -> None:
    """The owner let triage-ai stand alone in triage's place (the Inbox's move, made by hand here)."""
    asked = {"kind": "move", "from": {"rung": "person", "phase": "approval", "sample": 0.1},
             "to": {"rung": "ai", "phase": "alone"}, "evidence": "matched 50 of the 50 sampled", "summary": "alone?"}
    moves.accept(p, "triage", asked, now=at)
    p.model = mdl.load(p.model.path.parent)


def crossing(p, state: str, at: float) -> None:
    p.events.add(f"loop.{state}", item="queue-short", source="ergostat", at=at, data={"value": 0})


def test_standing_alone_writes_what_it_replaced_and_keeps_it(tmp_path):
    p = project(tmp_path)
    stand_alone(p, time.time() - DAY)
    b = p.model.spec.blocks["triage"]
    assert b.moving is None and "triage-ai" not in p.model.spec.blocks
    (e,) = p.events.query(n=None, type="ladder.moved")
    assert e["data"]["was"] == {"candidate": "triage-ai", "lines": ["    type: person", "    ask: say urgent or routine",
                                                                    "    out: flow.handled", "    every: 10m"]}


def test_alone_and_worse_proposes_a_return_to_approval_with_its_evidence(tmp_path):
    p = project(tmp_path)
    t0 = time.time() - 10 * DAY
    crossing(p, "holding", t0)
    alone_at = t0 + 3 * DAY
    stand_alone(p, alone_at)
    crossing(p, "off", alone_at + 3600)
    spec = p.model.spec
    assert moves.assess(p, spec, "triage", alone_at + 1800) is None       # not judged before it has stood a day
    got = moves.assess(p, spec, "triage", alone_at + 2 * DAY)
    assert got["kind"] == "return" and got["from"] == {"rung": "ai", "phase": "alone"}
    assert got["to"] == {"rung": "person", "phase": "approval", "sample": 1.0}
    assert "goals met 2% of the time since, 100% before" in got["evidence"]
    assert got["summary"].startswith("triage returns to approval: since triage-ai (ai) stood alone, goals met 2%")
    (e,) = [x for x in entries.entries(p) if x["kind"] == "ladder"]
    assert e["id"] == "ladder/triage" and e["title"] == "triage returns: alone → approval"
    assert e["buttons"][0]["label"] == "Return it" and "100% before" in e["waits"]


def test_alone_and_no_worse_is_not_returned(tmp_path):
    p = project(tmp_path)
    t0 = time.time() - 10 * DAY
    crossing(p, "holding", t0)
    stand_alone(p, t0 + 3 * DAY)
    assert moves.assess(p, p.model.spec, "triage") is None
    assert [x for x in entries.entries(p) if x["kind"] == "ladder"] == []


def test_a_return_kept_alone_by_the_owner_is_not_asked_again_for_a_day(tmp_path):
    p = project(tmp_path)
    t0 = time.time() - 10 * DAY
    crossing(p, "holding", t0)
    stand_alone(p, t0 + 3 * DAY)
    crossing(p, "off", t0 + 3 * DAY + 3600)
    now = t0 + 6 * DAY
    asked = moves.assess(p, p.model.spec, "triage", now)
    moves.dismiss(p, "triage", asked, now=now)
    assert moves.assess(p, p.model.spec, "triage", now + 3600) is None
    assert moves.assess(p, p.model.spec, "triage", now + DAY + 60)["kind"] == "return"


def test_under_accept_all_the_return_is_made_by_policy_recorded_and_undoable(tmp_path):
    p = project(tmp_path, judge=True)
    path = tmp_path / "ergostat.yaml"
    t0 = time.time() - 10 * DAY
    crossing(p, "holding", t0)
    stand_alone(p, t0 + 3 * DAY)
    crossing(p, "off", t0 + 3 * DAY + 3600)
    alone_text = path.read_text()
    got = policy.run(p)
    assert [x["id"] for x in got["answered"]] == ["ladder/triage"], got
    p.model = mdl.load(tmp_path)
    spec = p.model.spec
    b = spec.blocks["triage"]
    assert b.type == "person" and (b.moving.to, b.moving.phase, b.moving.sample) == ("triage-ai", "approval", 1.0)
    assert spec.blocks["triage-ai"].type == "ai"
    (r,) = p.events.query(n=None, type="ladder.returned")
    assert r["data"]["from"]["phase"] == "alone" and r["data"]["to"]["phase"] == "approval"
    assert rd.readings(p, spec, "triage")["phase"] == "approval"
    it = its.one(p.events, spec, history.item_of("ladder/triage"), INBOX)    # its answer in the Inbox's history
    assert it.state == "approved" and it.fields["note"] == policy.POLICY and it.fields["by"] == "judge"
    x = next(v for v in pr.stored(p).values() if v.get("scope") == "ladder" and "returns to approval" in v["title"])
    assert x["status"] == "accepted"
    back = ye.apply_together(verify.revert(x))                 # its edit undoes it: the model as it stood alone
    assert list(back.values())[0].rstrip("\n") == alone_text.rstrip("\n")


def test_a_retired_check_that_worsens_returns_to_its_rule(tmp_path):
    p = project(tmp_path)
    path = tmp_path / "ergostat.yaml"
    path.write_text(MODEL.split("  triage:\n")[0] + "  triage:\n    type: program\n    run: python3 rule.py\n"
                    "    out: flow.handled\n    every: 10m\n    moving: {to: retired, phase: check}\n")
    p.model = mdl.load(tmp_path)
    from ergostat.ladder import core
    t0 = time.time() - 10 * DAY
    crossing(p, "holding", t0)
    began = t0 + 3 * DAY
    for i in range(moves.MIN_N):
        core.retired_check(p, "triage", f"run/{i}", at=began + i * 600)
    crossing(p, "off", began + 3600)
    got = moves.assess(p, p.model.spec, "triage", began + 2 * DAY)
    assert got["kind"] == "return" and got["to"]["phase"] == "stays" and "Stop the retired check?" in got["summary"]
    moves.accept(p, "triage", got, now=began + 2 * DAY)
    p.model = mdl.load(tmp_path)
    assert p.model.spec.blocks["triage"].moving is None
