"""modelling2's control structure in the model (SPEC §12e2, *Its goals*): its knobs, its drift detection and its stuck
loops written as ergostat's own feedback primitives, not in its programs. The written materializations are healed through
a goal with a ``drift:`` section (a CUSUM stepped once per healing window, ``ergostat.heal.scored``) on the worst
materialization's shortfall, the healer acting while that goal is off; the validator's batch is a setting a goal's
``adapt:`` steps; the candidate finder stalls; every step waits for a fresh reading; the "a quarter more" rule is the
template's ``regrow``. Healing by the goal repairs what the materialization's own CUSUM repaired (tests/test_modelling2.py)."""

from __future__ import annotations

import io
import json
import sys
import time

from ergostat.library.run import modelling2 as m2
from ergostat.numbers import judge as jd
from ergostat.numbers import proposals as pr
from ergostat.numbers.projinfer import store as st
from ergostat.spec import blocks as bl
from ergostat.spec.ir import Ref

from .test_modelling2 import _drift_orders, again, orders, project


def test_the_template_says_its_control_in_the_model(tmp_path):
    spec = project(tmp_path).model.spec
    g = spec.goals
    d = spec.blocks["materializations-hold-drift"]
    assert d.type == "cusum" and d.goal == "materializations-hold" and d.params["threshold"] == 0.15
    assert d.params["each"] == Ref("each", "event", m2.SCORED)
    assert g["materializations-hold"].tolerance == 0.05                  # the CUSUM's slack: heal.SLACK
    a = spec.blocks["candidates-checked-adapt"]
    assert a.type == "integral" and a.params["limits"] == [6, 60] and "validate-batch" in spec.stocks
    assert "stock.validate-batch" in {str(r) for r in spec.blocks["validator"].inputs.values()}
    assert g["events-covered"].stall and g["no-drift"].stall
    for b in ("profiler", "key-finder", "validator", "candidate-writer"):
        assert spec.blocks[b].params.get("fresh"), b
    assert "--by-goal" in spec.blocks["drift-checker"].params["run"]
    assert "--regrow 1.25" in spec.blocks["key-finder"].params["run"]


def test_regrow_is_the_hysteresis_of_every_decision(tmp_path, monkeypatch):
    p = project(tmp_path, "{accept: all, regrow: 2}")
    assert "--regrow 2" in p.model.spec.blocks["profiler"].params["run"]
    monkeypatch.setattr(st, "GROW", st.GROW)
    monkeypatch.setattr(m2, "GROW", m2.GROW)
    monkeypatch.chdir(tmp_path)
    assert m2.main(["keys-due", "--regrow", "2"]) == 0
    assert st.GROW == 2.0 and m2.GROW == 2.0


def test_the_validator_takes_the_batch_its_setting_says(tmp_path, monkeypatch, capsys):
    p = project(tmp_path)
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    seen = []
    monkeypatch.setattr(m2, "validate_all", lambda p, fitness, most, path=None: seen.append(most) or
                        {"validated": 0, "rejected": 0})
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"inputs": {"stock.validate-batch": 17.4}})))
    assert m2.main(["validate"]) == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert m2.main(["validate"]) == 0
    assert seen == [17, 6]


class Goal:
    """Goal materializations-hold as the engine holds it, with the template's own cusum block: stepped once per
    ergostat.heal.scored, on the health sensor's reading after it; off once it fires, met again back within its
    tolerance."""

    def __init__(self, p):
        spec = p.model.spec
        self.p, self.g = p, spec.goals["materializations-hold"]
        self.blk = bl.make(spec.blocks["materializations-hold-drift"], spec)
        self.sig = {"goal.materializations-hold.off": 0.0, "goal.materializations-hold": 0.0}
        self.events = 0
        self.readings = 0
        self.fired = False
        self.blk.step(self.get, 0)                          # its first look: what was counted before is past

    def get(self, r):
        return self.sig.get(str(r))

    def read(self, value: float) -> str:
        self.events = len(self.p.events.query(n=None, type=m2.SCORED))
        self.readings += 1
        self.sig.update({f"each.event.{m2.SCORED}": float(self.events), "auxiliary.materialization-shortfall": value,
                         "auxiliary.materialization-shortfall.#readings": float(self.readings)})
        if self.blk.step(self.get, self.readings) == 1.0:
            self.fired = True
        elif self.fired and value <= self.g.tolerance:
            self.fired = False
        self.sig["goal.materializations-hold.off"] = 1.0 if self.fired else 0.0
        return "off" if self.fired else "holding"


def _pass(goal: Goal, monkeypatch, capsys) -> str:
    """One minute of the template: the health sensor's reading, the goal on it, the drift checker on its gate."""
    capsys.readouterr()
    assert m2.main(["health"]) == 0
    status = goal.read(float(capsys.readouterr().out.strip()))
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"goals": {"materializations-hold": {"status": status}}})))
    assert m2.main(["drift", "--by-goal"]) == 0
    return status


def _healed_by_goal(tmp_path, monkeypatch, capsys, how: str, rounds: int = 4, with_: str = "{accept: all}"):
    p = project(tmp_path, with_)
    orders(p, 60, at=time.time() - 7200)
    monkeypatch.chdir(tmp_path)
    assert m2.main(["fold"]) == 0 and m2.main(["keys"]) == 0
    p = again(p)
    assert "order" in p.model.spec.items
    goal = Goal(p)
    said = [_pass(goal, monkeypatch, capsys)]               # the healer's reference: the sample it was written on
    t = time.time() - 3600
    for r in range(rounds):
        _drift_orders(p, 60 + r * 30, 30, t, how)
        assert m2.main(["fold"]) == 0
        said.append(_pass(goal, monkeypatch, capsys))
        jd.run(p, "judge")
        p = again(p)
        goal.p = p
    said.append(_pass(goal, monkeypatch, capsys))
    return again(p), said


def test_a_renamed_field_is_healed_once_the_goal_drifts(tmp_path, monkeypatch, capsys):
    p, said = _healed_by_goal(tmp_path, monkeypatch, capsys, "rename")
    assert "off" in said, said
    drifted = [e["data"] for e in p.events.query(n=None, type="ergostat.candidate.drifting")]
    assert drifted and "goal materializations-hold drifted" in drifted[0]["why"], drifted
    assert "data.customer or data.customer_ref" in (tmp_path / "ergostat.yaml").read_text()
    healed = [e["data"] for e in p.events.query(n=None, type="ergostat.candidate.healed")]
    assert healed and healed[0]["what"] == "renamed-field" and healed[0]["kind"] == "additive", healed
    assert p.events.query(n=None, type=m2.SCORED)


def test_a_new_kind_of_event_is_added_once_the_goal_drifts(tmp_path, monkeypatch, capsys):
    p, _ = _healed_by_goal(tmp_path, monkeypatch, capsys, "newkind")
    healed = [e["data"] for e in p.events.query(n=None, type="ergostat.candidate.healed")]
    assert healed and healed[0]["what"].startswith("new-kind"), healed


def test_a_key_format_change_is_a_new_version_once_the_goal_drifts(tmp_path, monkeypatch, capsys):
    p, _ = _healed_by_goal(tmp_path, monkeypatch, capsys, "keyformat",
                           with_="{accept: all, shadow-windows: 0}")      # (a re-key: no window in shadow)
    assert "order-v2" in p.model.spec.items and "order" in p.model.spec.items
    healed = [x["data"] for x in p.events.query(n=None, type="ergostat.candidate.healed")]
    assert healed and healed[0]["kind"] == "breaking" and healed[0]["version"] == "order-v2"


def test_without_change_the_goal_holds_and_nothing_is_healed(tmp_path, monkeypatch, capsys):
    p, said = _healed_by_goal(tmp_path, monkeypatch, capsys, "none")
    assert set(said) == {"holding"}, said
    assert not p.events.query(n=None, type="ergostat.candidate.drifting")
    assert not [x for x in pr.stored(p).values() if x.get("heals")]
    assert p.events.query(n=None, type=m2.SCORED)                  # windows were scored all the same


def test_the_violations_are_measured_by_the_health_sensor(tmp_path, monkeypatch, capsys):
    """Before, only the drift checker counted them, and it ran only while they were over 0: never."""
    p = project(tmp_path)
    orders(p, 60, at=time.time() - 7200)
    monkeypatch.chdir(tmp_path)
    assert m2.main(["fold"]) == 0 and m2.main(["keys"]) == 0
    got = m2.health_all(again(p))
    assert got["checked"] >= 1 and got["windows"] == 0 and got["shortfall"] == 0.0     # its reference, no window yet
    with st.opened(p) as c:
        assert st.meta(c, "violations", None) == got["violations"]
