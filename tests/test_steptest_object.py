"""A step test is one object (``ergostat.steptest``, SPEC §12d): offered, approved or dismissed, started, stepped,
finished or abandoned, folded from its ``steptest.*`` events on its own id; what the owner decided is read from the
record (no ``control/decisions.json``), and what an Accept applies is what the offer recorded, so a restart keeps it."""

from __future__ import annotations

import pytest

from ergostat import model as mdl
from ergostat import runner
from ergostat.control import loop as lp
from ergostat.control import proposals as cp
from ergostat.control import steptest
from ergostat.inbox import entries
from ergostat.spec import items as its
from ergostat.spec.ir import STEPTEST
from ergostat.store import Project
from tests.test_control import PLAN, FakeEngine, flat_project, tune_project


def _offer(p):
    a = lp.analyse(p, "level-held")
    return a, next(x for x in cp.offered(p, a) if x["kind"] == "step-test")


def test_a_step_test_offered_is_an_object_offered_once(tmp_path):
    p = flat_project(tmp_path)
    a, x = _offer(p)
    t = cp.steptests(p)[x["id"]]
    assert t["state"] == "offered" and t["goal"] == "level-held" and t["amount"] == x["plan"]["amount"]
    assert t["hold"] == x["plan"]["hold"] and t["plan"] == x["plan"]
    it = its.one(p.events, p.model.spec, f"{STEPTEST}/{x['id']}")
    assert it is not None and it.kind == STEPTEST and it.state == "offered"
    cp.offered(p, a)                                                # looked at again: no second offer
    assert len(p.events.query(n=None, type="steptest.offered")) == 1
    e = next(e for e in entries.entries(p) if e["kind"] == "steptest")
    assert e["id"] == f"steptest/{x['id']}" and e["link"] == f"/item/{STEPTEST}/{x['id']}"


def test_a_step_test_dismissed_is_decided_in_the_record_and_not_offered_again(tmp_path):
    p = flat_project(tmp_path)
    a, x = _offer(p)
    cp.dismiss(p, x["id"], "not now")
    assert not (p.dir / "control" / "decisions.json").exists()
    t = cp.steptests(p)[x["id"]]
    assert t["state"] == "dismissed" and t["dismissed_because"] == "not now" and t["by"] == "owner"
    d = cp.decisions(p)[x["id"]]
    assert d["status"] == "dismissed" and d["kind"] == "step-test" and d["family"] == x["family"]
    assert not p.events.query(n=None, type="ergostat.model-change.made")       # a step test is no change to the model
    assert not [y for y in cp.offered(p, lp.analyse(p, "level-held")) if y["kind"] == "step-test"]
    assert not [e for e in entries.entries(p) if e["kind"] == "steptest"]
    with pytest.raises(cp.ProposalError):
        cp.dismiss(p, x["id"])


def test_a_step_test_approved_after_a_restart_runs_and_its_object_follows_it(tmp_path, monkeypatch):
    p = flat_project(tmp_path)
    _, x = _offer(p)
    q = Project(mdl.load(tmp_path))                              # a restart: nothing held in memory
    monkeypatch.setattr(runner, "running_pid", lambda p: 1)
    cp.accept(q, x["id"])
    assert cp.steptests(q)[x["id"]]["state"] == "approved" and cp.decisions(q)[x["id"]]["status"] == "approved"
    monkeypatch.setattr(steptest, "POLL", 0.01)
    steptest.run(FakeEngine(q, u=25.0), {**PLAN, "id": x["id"], "amount": 3.0, "hold": 0.05})
    t = cp.steptests(q)[x["id"]]
    assert t["state"] == "finished" and t["how"] == "done" and t["moved_up"] == pytest.approx(3.0)
    assert {e["item"] for e in q.events.query(n=None, type="steptest.*")} == {f"{STEPTEST}/{x['id']}"}
    got = lp.tests_in(q, "level-held", 0, 9e12)
    assert [g["id"] for g in got] == [x["id"]] and got[0]["back"] and got[0]["finished"]
    with pytest.raises(cp.ProposalError):
        cp.accept(q, x["id"])                                    # once only


def test_a_step_test_recorded_on_its_goal_is_still_read(tmp_path):
    p = flat_project(tmp_path)
    p.events.add("steptest.started", item="level-held", source="ergostat", data={"test": "old", "amount": 1.0, "hold": 1})
    p.events.add("steptest.stepped", item="level-held", source="ergostat", data={"test": "old", "phase": "up", "moved": 1.0})
    p.events.add("steptest.stepped", item="level-held", source="ergostat", data={"test": "old", "phase": "back"})
    p.events.add("steptest.finished", item="level-held", source="ergostat", data={"test": "old", "how": "done"})
    p.events.add("steptest.approved", item="level-held", source="owner", data={"id": "old", "goal": "level-held"})
    assert [t["id"] for t in lp.tests_in(p, "level-held", 0, 9e12)] == ["old"]
    assert cp.decisions(p)["old"]["status"] == "approved"


def test_an_offer_whose_loop_changed_is_abandoned(tmp_path):
    p = flat_project(tmp_path)
    a, x = _offer(p)
    cp.offered(p, {**a, "key": "another", "steady": "waiting for steady operation"})   # the loop moved: no test now
    t = cp.steptests(p)[x["id"]]
    assert t["state"] == "abandoned" and "loop changed" in t["why"]
    assert x["id"] not in cp.decisions(p)


def test_a_process_offered_is_accepted_after_a_restart_from_what_was_recorded(tmp_path):
    p = tune_project(tmp_path)
    x = next(x for x in cp.offered(p, lp.analyse(p, "level-held")) if x["kind"] == "process")
    q = Project(mdl.load(tmp_path))                              # a restart: the edit is in the record
    assert cp.recorded(q, x["id"])["edit"] == x["edit"] and cp.recorded(q, x["id"])["key"] == x["key"]
    from ergostat.numbers.review import control_pending
    assert [y["id"] for y in control_pending(q, q.model.spec)] == [x["id"]]
    cp.accept(q, x["id"])
    assert "process:" in (tmp_path / "ergostat.yaml").read_text()
    assert cp.decisions(q)[x["id"]]["status"] == "accepted" and not control_pending(q, q.model.spec)
