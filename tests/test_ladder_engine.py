"""The ladder in the running engine (ergostat/ladder/engine.py; docs/bible/proposals/ladder-moves.md): a candidate
runs only for its move; in shadow it decides on the role's input beside each run, compared and never acted on,
sampled at random and only while the day's budget keeps its reserve; in approval it acts, its action checked by a
machine incumbent and held for the owner on a mismatch; in the retired check nothing runs."""

import sys
import textwrap

from ergostat import model as mdl
from ergostat.inbox import answer, entries
from ergostat.ladder import core
from ergostat.ladder import engine as le
from ergostat.ladder import readings as rd
from ergostat.spec.engine import Engine
from ergostat.store import Project

PY = sys.executable


def project(tmp_path, mine: int, theirs: int, phase: str, sample: float = 1) -> Project:
    for name, n in (("role.py", mine), ("cand.py", theirs)):
        (tmp_path / name).write_text(f"import json, sys\nsys.stdin.read()\nprint(json.dumps({{'out': 'flow.done', "
                                     f"'moved': {n}}}))\n")
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(f"""
        name: t
        stocks:
          todo:
            sensor: {{manual: true}}
        flows:
          done:
            from: todo
        agents:
          helper-rule: {{kind: rule}}
        blocks:
          sorter:
            type: program
            run: {PY} role.py
            every: 1h
            out: flow.done
            moving: {{to: sorter-rule, phase: {phase}, sample: {sample}}}
          sorter-rule:
            type: program
            agent: helper-rule
            run: {PY} cand.py
            every: 1h
            out: flow.done
        """))
    return Project(mdl.load(tmp_path))


def run(p, name="sorter"):
    e = Engine(p, say=lambda s: None)
    return e, e.run_block(p.model.spec.blocks[name], "schedule")


def opened(p):
    return [(e["source"], e["data"]["amount"]) for e in p.events.query(n=None, type="valve.opened")]


def test_a_candidate_never_runs_on_its_own(tmp_path):
    p = project(tmp_path, 2, 2, "shadow")
    e, moved = run(p, "sorter-rule")
    assert moved == [] and not p.events.query(n=None, item="sorter-rule", type="agent.started")
    assert e.start(p.model.spec.blocks["sorter-rule"], "schedule") is False


def test_in_shadow_the_candidate_decides_beside_the_role_and_never_acts(tmp_path):
    p = project(tmp_path, 2, 2, "shadow")
    run(p)
    assert opened(p) == [("sorter", 2.0)]                       # the role acted; the candidate did not
    d = p.events.query(n=None, type="ladder.decided")[-1]["data"]
    assert d["by"] == "sorter-rule" and d["decision"] == {"outs": {"flow.done": 2.0}, "verdict": None}
    assert d["sampled"]["chosen"] and d["phase"] == "shadow"
    c = p.events.query(n=None, type="ladder.compared")[-1]["data"]
    assert c["agree"] is True and c["incumbent"]["by"] == "sorter"
    ran = p.events.query(n=None, item="sorter-rule", type="agent.ran")[-1]["data"]
    assert ran["why"] == "ladder" and ran["ladder"] == {"role": "sorter"}


def test_a_shadow_that_differs_is_compared_as_disagreeing(tmp_path):
    p = project(tmp_path, 2, 3, "shadow")
    run(p)
    assert p.events.query(n=None, type="ladder.compared")[-1]["data"]["agree"] is False
    assert opened(p) == [("sorter", 2.0)]
    assert rd.readings(p, p.model.spec, "sorter")["agreement"]["said"] == "matched 0 of the 1 sampled"


def test_shadows_are_sampled_at_random_and_the_draw_is_recorded(tmp_path):
    p = project(tmp_path, 2, 2, "shadow", sample=0.5)
    core.seed(3)
    e = Engine(p, say=lambda s: None)
    for _ in range(8):
        e.run_block(p.model.spec.blocks["sorter"], "schedule")
    skipped = p.events.query(n=None, type="ladder.skipped")
    decided = p.events.query(n=None, type="ladder.decided")
    assert skipped and decided and len(skipped) + len(decided) == 8
    assert all(not x["data"]["sampled"]["chosen"] and x["data"]["sampled"]["draw"] >= 0.5 for x in skipped)
    assert all(x["data"]["sampled"]["draw"] < 0.5 for x in decided)


def test_a_shadow_yields_to_the_agents_that_act_when_the_budget_is_tight(tmp_path, monkeypatch):
    p = project(tmp_path, 2, 2, "shadow")
    monkeypatch.setattr(le, "room", lambda eng, spec, b: "0.10 left of 1 today; a shadow keeps 0.20")
    run(p)
    s = p.events.query(n=None, type="ladder.skipped")[-1]["data"]
    assert s["why"].startswith("budget: 0.10 left") and not p.events.query(n=None, type="ladder.decided")
    assert opened(p) == [("sorter", 2.0)]                       # the role's own work goes on


def test_in_approval_the_candidate_acts_when_the_incumbent_agrees(tmp_path):
    p = project(tmp_path, 2, 2, "approval")
    run(p)
    assert opened(p) == [("sorter", 2.0)]                       # one action: the candidate's, through the role's valve
    a = p.events.query(n=None, type="ladder.approved")[-1]
    assert a["source"] == "sorter" and a["data"]["action"]["outs"] == {"flow.done": 2.0}


def test_in_approval_a_mismatch_is_held_for_the_owner_and_answered_in_the_inbox(tmp_path):
    p = project(tmp_path, 2, 3, "approval")
    run(p)
    assert opened(p) == []                                      # nothing done while it is held
    es = [x for x in entries.entries(p) if x["kind"] == "ladder"]
    assert len(es) == 1 and "sorter-rule would do flow.done 3" in es[0]["summary"]
    assert "sorter would do flow.done 2" in es[0]["summary"]
    got = answer.answer(p, p.model.spec, es[0]["id"], "deny")    # the incumbent's way
    assert "did flow.done 2" in got["said"]
    assert opened(p) == [("sorter", 2.0)]
    assert p.events.query(n=None, type="ladder.corrected")[-1]["data"]["action"]["outs"] == {"flow.done": 2.0}
    assert not [x for x in entries.entries(p) if x["kind"] == "ladder"]


def test_in_the_retired_check_nothing_runs(tmp_path):
    p = project(tmp_path, 2, 2, "shadow")
    text = (tmp_path / "ergostat.yaml").read_text().replace("{to: sorter-rule, phase: shadow, sample: 1}",
                                                              "{to: retired}")
    text = text.split("  sorter-rule:")[0]
    (tmp_path / "ergostat.yaml").write_text(text)
    p = Project(mdl.load(tmp_path))
    run(p)
    assert opened(p) == [] and not p.events.query(n=None, type="agent.started")
    d = p.events.query(n=None, type="ladder.decided")[-1]["data"]
    assert d["by"] == "retired" and d["phase"] == "check" and d["decision"] == {"outs": {}, "verdict": None}


def test_the_roles_readings_are_model_query_readings(tmp_path):
    import time

    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    p = project(tmp_path, 2, 3, "shadow")
    run(p)
    now = time.time()
    got = answer(Live(p), p, "all | where kind = block and name = sorter | show ladder, ladder phase, moving to, "
                 "moving to rung, agreement share, agreement said, sampled | as table", {}, now - 3600, now + 5, 60,
                 time.monotonic() + 10, False)
    (r,) = [dict(zip([c["name"] for c in got["columns"]], x)) for x in got["rows"]]
    assert r["ladder"] == "moving to rule (sorter-rule): shadow, matched 0 of the 1 sampled"
    assert (r["ladder phase"], r["moving to"], r["moving to rung"], r["agreement share"], r["sampled"]) == \
        ("shadow", "sorter-rule", "rule", 0.0, 1)
