"""Where a goal off is stuck (SPEC §8, *Where a goal off is stuck*): its loop followed from the stock to the blocks that
act for it, the first place it stops said in one line on its attention entry: a block that never ran, one whose last
run failed, one whose runs produce nothing; and modelling's changes followed through their states, from the changes
store: sent back by the reviewer (with its latest finding), waiting for the owner."""

from __future__ import annotations

import textwrap
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat import state
from ergostat.store import Project

MODEL = """\
name: t
stocks:
  backlog:
    unit: items
    sensor: {run: "echo 5", every: 1m}
flows:
  cleared:
    from: backlog
goals:
  backlog-empty:
    stock: backlog
    hold: "<= 0"
blocks:
  clearer:
    type: program
    goal: backlog-empty
    run: "true"
    every: 1m
    out: flow.cleared
"""


def project(tmp_path: Path, text: str = MODEL) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def off(p: Project, stock: str = "backlog", value: float = 5) -> None:
    (s,) = p.model.spec.stocks[stock].sensors.values()
    t = time.time() - 120
    p.events.add("ergostat.started", source="ergostat", at=t)
    p.measurements.add(s.series, value, at=t + 10)
    p.measurements.add(s.series, value, at=time.time() - 5)


def entry(p: Project, goal: str) -> dict:
    snap = state.snapshot(p)
    (e,) = [a for a in state.attention(snap, True, p.model) if a.get("goal") == goal]
    return e


def test_a_goal_whose_block_never_ran_says_so(tmp_path):
    p = project(tmp_path)
    off(p)
    e = entry(p, "backlog-empty")
    assert e["state"] == "stuck" and e["status"] == "off" and e["level"] == "bad"
    assert e["stuck"] == "the clearer has never run (every 1m)" and e["stuck_link"] == "/agents/clearer"


def test_a_goal_whose_block_fails_says_why(tmp_path):
    p = project(tmp_path)
    off(p)
    p.events.add("agent.failed", item="clearer", source="ergostat", at=time.time() - 20,
                 data={"exit": 3, "note": "exited 3: no such table"})
    e = entry(p, "backlog-empty")
    assert e["stuck"].startswith("the clearer's last run failed (") and e["stuck"].endswith("): exited 3: no such table")


def test_a_goal_whose_block_runs_and_produces_nothing_says_what_it_said(tmp_path):
    p = project(tmp_path)
    off(p)
    for i in range(3):
        p.events.add("agent.ran", item="clearer", source="ergostat", at=time.time() - 50 + i * 10,
                     data={"exit": 0, "seconds": 1, "openings": 0, "events": 0,
                           **({"log": "logs/runs/clearer/1.log"} if i == 2 else {})})
    d = Path(p.dir) / "logs" / "runs" / "clearer"
    d.mkdir(parents=True, exist_ok=True)
    (d / "1.log").write_text('starting\n{"x": 1}\nnothing older than a day to clear\n')
    e = entry(p, "backlog-empty")
    assert e["stuck"] == "the clearer's last 3 runs produced nothing: nothing older than a day to clear"


ACTING = MODEL.replace("    out: flow.cleared\n", "    out: flow.cleared\n    actions: [clear]\n") + """\
actions:
  clear:
    run: "true"
    gate: auto
"""


def acting_runs(p: Project, state: str | None) -> None:
    """Three runs of the clearer printing nothing but asking for its gated action (``$ERGOSTAT_CMD act clear``), the
    last one's action ending in ``state`` (None: none asked for; ``again``: one that ran an hour ago, asked for again
    with its key and its result given back to the run)."""
    from ergostat.actions import gate
    from ergostat.actions import record as rec
    if state == "again":
        old = rec.new_id("clear")
        rec.step(p, old, "requested", {"action": "clear", "block": "clearer", "run": "an-old-run"}, by="clearer")
        rec.step(p, old, "approved", {"approved_by": rec.GATE})
        rec.step(p, old, "ran", {"exit": 0, "output": ""})
    for i in range(3):
        at = time.time() - 50 + i * 10
        begun = p.events.add("agent.started", item="clearer", source="ergostat", at=at - 1)
        if i == 2 and state == "again":
            gate.delivered(p, old, "run", run=begun["id"], block="clearer")
        elif i == 2 and state is not None:
            aid = rec.new_id("clear")
            rec.step(p, aid, "requested", {"action": "clear", "class": "clear", "gate": "auto", "args": {},
                                           "block": "clearer", "run": begun["id"]}, by="clearer", causedby=begun["id"])
            if state != "requested":
                rec.step(p, aid, "approved", {"approved_by": rec.GATE, "note": "its gate is auto: run at once"})
            if state in ("ran", "failed"):
                rec.step(p, aid, state, {"exit": 0 if state == "ran" else 1, "output": ""})
            if state == "denied":
                rec.step(p, aid, "denied", {"denied_by": rec.GATE, "note": "its gate is deny"})
        p.events.add("agent.ran", item="clearer", source="ergostat", at=at, causedby=begun["id"],
                     data={"exit": 0, "seconds": 1, "openings": 0, "events": 0, "commands": 0})


def test_a_run_whose_only_output_is_a_gated_action_that_ran_or_is_held_produced_something(tmp_path):
    for st in ("ran", "requested", "again"):         # ran (gate: auto), held for the owner, or asked for again
        (tmp_path / st).mkdir()
        p = project(tmp_path / st, ACTING)
        off(p)
        acting_runs(p, st)
        e = entry(p, "backlog-empty")
        assert "produced nothing" not in str(e.get("stuck") or ""), (st, e)
    for st in (None, "denied", "failed"):            # none asked for, or none that came to anything: nothing
        (tmp_path / str(st)).mkdir()
        p = project(tmp_path / str(st), ACTING)
        off(p)
        acting_runs(p, st)
        assert entry(p, "backlog-empty")["stuck"] == "the clearer's last 3 runs produced nothing", st


def drafted(tmp_path, monkeypatch, review: bool = True):
    """Modelling's events-explained off, the stand-in drafter's materialization proposed and passed by the judge."""
    from ergostat.numbers import drafter as dr
    from ergostat.numbers import judge as jd
    from ergostat.numbers import unexplained as ux
    from tests import test_unexplained_events as tu
    text = tu.MODEL if review else tu.MODEL.replace("      ai: true\n", "      ai: true\n      review: {when: off}\n")
    p = tu.project(tmp_path, text)
    p.events.add("agent.ran", item="drafter", source="ergostat", at=time.time() - 100, data={"exit": 0, "seconds": 1})
    tu.emit(p)
    ux.sync(p)
    monkeypatch.setenv("ERGOSTAT_AI", tu.stand_in(tmp_path, tu.DEPLOY))
    (pid,) = dr.run(p, daily=1.0)["proposed"]
    jd.run(p, "judge")
    off(p, "unexplained-events", 3)
    return p, pid


def test_modellings_drafts_sent_back_by_the_reviewer_say_so_with_its_latest_finding(tmp_path, monkeypatch):
    import json

    from ergostat.numbers import reviewer as rv
    p, pid = drafted(tmp_path, monkeypatch)
    finding = "State modifying has no exit: nothing leaves it"

    def call(text, model, timeout=None):
        return {"result": json.dumps({"review": {"verdict": "revise", "findings": [{"check": "chain", "says": finding}]}}),
                "usd": 0.01, "tokens_in": 10, "tokens_out": 5, "seconds": 0.1}
    assert rv.run(p, call=call)["verdicts"] == [{"id": pid, "verdict": "revise"}]
    e = entry(p, "events-explained")
    assert e["stuck"] == (f"1 change the drafter made over the last day: 1 sent back by the reviewer "
                          f"(latest: “{finding}”)"), e
    assert e["stuck_link"] == "/ergostat.model-change?state=sent-back&finished=show&q=drafter"
    lp = state.snapshot(p)["loops"]["events-explained"]
    (ch,) = [s for s in lp["stuck"]["steps"] if s["step"] == "changes"]
    assert [(c["what"], c["n"]) for c in ch["counts"]] == [("sent-back", 1)]


def test_modellings_drafts_waiting_for_the_owner_say_so(tmp_path, monkeypatch):
    p, pid = drafted(tmp_path, monkeypatch, review=False)
    e = entry(p, "events-explained")
    assert e["stuck"] == "1 change the drafter made over the last day: 1 waits for you", e
    assert e["stuck_link"] == "/inbox"


def test_a_reviewer_the_changes_say_reviewed_is_never_said_never_run(tmp_path, monkeypatch):
    """A change waits for the reviewer, and the changes say the reviewer sent another back: it has run, whatever the
    record's runs say (a usersim tester read "the model-reviewer has never run" beside the change it sent back)."""
    from ergostat.numbers import proposals as pr
    p, pid = drafted(tmp_path, monkeypatch)
    before = entry(p, "events-explained")["stuck"]
    assert before == "the model-reviewer has never run (every 2m)", before     # (no word of it anywhere: so it is)
    pr.event(p, "c0ffee", "made", {"title": "materialization x drafted", "kind": "structure", "made_by": "drafter"},
             source="drafter")
    pr.event(p, "c0ffee", "sent-back", {"review": {"verdict": "revise", "by": "model-reviewer", "summary": "one finding",
                                                   "findings": [{"check": "time", "says": "fold by the event's time"}]}},
             source="model-reviewer")
    lp = state.snapshot(p)["loops"]["events-explained"]
    says = [s["says"] for s in lp["stuck"]["steps"]]
    assert not any("never run" in s for s in says), says


PERSON = """\
name: t
agents:
  owner:
    kind: person
materializations:
  comment:
    query: key.startswith('comment/')
    fields:
      state:
        values: [received, agreed, applied]
    events:
      received: {when: type == 'comment.received', state: set('received')}
      agreed: {when: type == 'comment.agreed', state: set('agreed')}
      applied: {when: type == 'comment.applied', state: set('applied')}
stocks:
  undecided:
    unit: comments
    sensor: {materialization: comment, state: received}
flows:
  agreeing: {from: undecided, sensor: {materialization: comment, entering: agreed}}
goals:
  none-undecided:
    stock: undecided
    hold: "<= 0"
blocks:
  disposition:
    type: person
    agent: owner
    ask: "Decide the undecided comments in ledger/decisions.csv"
    goal: none-undecided
    out: flow.agreeing
"""


def read(p: Project, value: float) -> None:
    (s,) = p.model.spec.stocks["undecided"].sensors.values()
    p.measurements.add(s.series, value, at=time.time() - 200)
    p.measurements.add(s.series, value, at=time.time() - 5)


def test_a_person_acting_through_files_is_never_said_never_run(tmp_path):
    """Pilot A: the owner decided comments in a CSV a collector reads, with no ``--done``: the moves the person's
    flows counted are its work, so the goal does not say it has never run (something not broken is never failing)."""
    p = project(tmp_path, PERSON)
    t = time.time() - 300
    p.events.add("ergostat.started", source="ergostat", at=t)
    for i in range(6):
        p.events.add("comment.received", item=f"comment/C-{i}", source="collector", at=t + i)
    for i in range(4):
        p.events.add("comment.agreed", item=f"comment/C-{i}", source="collector", at=t + 60 + i)
    read(p, 2)
    e = entry(p, "none-undecided")
    got = state.snapshot(p)["loops"]["none-undecided"]["stuck"]
    (step,) = [s for s in got["steps"] if s["step"] == "block"]
    assert not step["stuck"] and "never run" not in step["says"], step
    assert step["says"].startswith("the disposition acted: 4 agreeing over the last day, the latest "), step
    assert "never run" not in str(e.get("stuck") or "")


def test_a_person_who_moved_nothing_has_not_acted(tmp_path):
    p = project(tmp_path, PERSON)
    t = time.time() - 300
    p.events.add("ergostat.started", source="ergostat", at=t)
    for i in range(3):
        p.events.add("comment.received", item=f"comment/C-{i}", source="collector", at=t + i)
    read(p, 3)
    e = entry(p, "none-undecided")
    assert e["stuck"] == "the disposition has not acted: nothing it moves (agreeing) moved over the last day", e
