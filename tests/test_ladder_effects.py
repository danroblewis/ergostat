"""Agreement on what a run makes (ergostat/ladder/effects.py; docs/proposals/role-decomposition.md §2, *Agreement for
work that is not one decision*; the owner, 2026-12-01): a role whose work is events is compared on each item it
changes, field by field, folded onto the item as it stood before the run; a drafting role's drafts agree when they pass
the same checks as well; the actions a candidate would ask are recorded, never asked, and compared by name and
arguments."""

import sys
import textwrap

from ergostat import model as mdl
from ergostat.ladder import core, effects
from ergostat.ladder import readings as rd
from ergostat.spec.engine import Engine
from ergostat.store import Project

PY = sys.executable


def program(lines: list[str], act: str | None = None) -> str:
    body = "import json, os, subprocess, sys\nsys.stdin.read()\n"
    if act:
        body += (f"subprocess.run([{PY!r}, '-m', 'ergostat', 'act', {act!r}, '--arg', 'ticket=1'], "
                 f"capture_output=True)\n")
    return body + "".join(f"print(json.dumps({x}))\n" for x in lines)


def project(tmp_path, mine: list[str], theirs: list[str], act: tuple = (None, None)) -> Project:
    (tmp_path / "role.py").write_text(program(mine, act[0]))
    (tmp_path / "cand.py").write_text(program(theirs, act[1]))
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(f"""
        name: t
        materializations:
          ticket:
            query: type.startswith('ticket.')
            fields:
              category: {{}}
              priority: {{}}
              title: {{}}
        agents:
          sorter-program: {{kind: program}}
        blocks:
          sorter:
            type: ai
            prompt: sort the tickets
            run: {PY} role.py
            every: 1h
            moving: {{to: sorter-prog, phase: shadow}}
          sorter-prog:
            type: program
            agent: sorter-program
            run: {PY} cand.py
            every: 1h
        """))
    return Project(mdl.load(tmp_path))


def ev(item, **data):
    return repr({"event": "ticket.sorted", "item": item, "data": data})


def run(p):
    p.events.add("ticket.opened", item="ticket/1", source="desk", data={"title": "refund please", "category": None})
    Engine(p, say=lambda s: None).run_block(p.model.spec.blocks["sorter"], "schedule")
    return p.events.query(n=None, type="ladder.compared")[-1]["data"]


def test_an_event_making_role_agrees_when_each_item_ends_the_same(tmp_path):
    p = project(tmp_path, [ev("ticket/1", category="refund", priority=2)], [ev("ticket/1", category="refund ",
                                                                                priority=2)])
    c = run(p)
    assert c["agree"] is True
    assert c["effects"]["items"] == [1, 1]
    assert c["effects"]["fields"] == {"ticket.category": [1, 1], "ticket.priority": [1, 1]}   # title: neither wrote it
    d = p.events.query(n=None, type="ladder.decided")[-1]["data"]["decision"]
    assert d["events"] == [{"type": "ticket.sorted", "item": "ticket/1", "data": {"category": "refund ", "priority": 2}}]
    assert c["incumbent"]["decision"]["events"] == 1                  # (the incumbent's are in the record already)
    assert len(p.events.query(n=None, type="ticket.sorted")) == 1     # the candidate's events are never recorded


def test_an_event_making_role_disagrees_on_a_field_and_the_field_is_said(tmp_path):
    p = project(tmp_path, [ev("ticket/1", category="refund", priority=2)], [ev("ticket/1", category="bug", priority=2)])
    c = run(p)
    assert c["agree"] is False and c["effects"]["items"] == [0, 1]
    assert c["effects"]["fields"] == {"ticket.category": [0, 1], "ticket.priority": [1, 1]}
    assert c["effects"]["differ"] == [{"item": "ticket/1", "field": "category", "incumbent": "refund",
                                       "candidate": "bug"}]
    r = rd.readings(p, p.model.spec, "sorter")
    assert r["fields"]["said"] == "ticket.category 0 of 1; ticket.priority always agreed (1)"


def test_an_item_only_one_of_them_touched_disagrees(tmp_path):
    p = project(tmp_path, [ev("ticket/1", category="refund")], [ev("ticket/1", category="refund"),
                                                                 ev("ticket/2", category="bug")])
    c = run(p)
    assert c["agree"] is False and c["effects"]["items"] == [1, 2]


def test_writing_what_the_item_already_had_is_no_change_and_agrees(tmp_path):
    p = project(tmp_path, [ev("ticket/1", title="refund please", category="refund")], [ev("ticket/1",
                                                                                         category="refund")])
    c = run(p)                                                        # the title was already so: neither changed it
    assert c["agree"] is True and "ticket.title" not in c["effects"]["fields"]


def test_the_actions_a_candidate_would_ask_are_recorded_never_asked_and_compared(tmp_path):
    p = project(tmp_path, [ev("ticket/1", category="refund")], [ev("ticket/1", category="refund")],
                act=(None, "refund"))
    c = run(p)
    d = p.events.query(n=None, type="ladder.decided")[-1]["data"]["decision"]
    assert d["actions"] == [{"action": "refund", "args": {"ticket": "1"}}]
    assert c["agree"] is False and c["effects"]["actions"] is False   # the incumbent asked none
    assert not p.events.query(n=None, type="ergostat.action.*")       # nothing asked of the gate


def test_drafts_agree_when_the_candidates_pass_the_same_checks_as_well():
    ok = {"kind": "structure", "applies": True, "errors": 0, "findings": 1}
    checks = {"a": ok, "b": {**ok, "findings": 2}, "c": {**ok, "applies": False}, "d": {**ok, "kind": "parameter"}}
    check = lambda d: checks[d["n"]]                                  # noqa: E731
    dec = core.decision()
    for theirs, agrees in (("a", True), ("b", False), ("c", False), ("d", False)):
        got, how = effects.compare({**dec, "drafts": [{"n": "a"}]}, {**dec, "drafts": [{"n": theirs}]}, check=check)
        assert got is agrees and how["drafts"] == [int(agrees), 1], theirs
    got, how = effects.compare({**dec, "drafts": [{"n": "a"}]}, {**dec, "drafts": [{"n": "a"}, {"n": "a"}]},
                               check=check)
    assert got is False and how["drafts"] == [1, 2]                   # drafting more than the incumbent disagrees


def test_a_draft_is_checked_on_the_model_it_would_leave(tmp_path):
    (tmp_path / "ergostat.yaml").write_text("name: t\nstocks:\n  todo:\n    sensor: {manual: true}\n")
    p = Project(mdl.load(tmp_path))
    good = {"kind": "description", "edit": {"part": "stock.todo", "set": {"description": "work waiting"}}}
    bad = {"kind": "structure", "edit": {"file": "ergostat.yaml", "hunks": [{"line": 3, "old": ["  todo:"],
                                                                             "new": ["  todo"]}]}}
    g, b = effects.checks(p, p.model.spec, good), effects.checks(p, p.model.spec, bad)
    assert g["applies"] and g["errors"] == 0
    assert not b["applies"] or b["errors"] > 0
    assert effects.as_well(g, g) and not effects.as_well(g, b if not b["applies"] else {**b, "errors": 1})


def test_a_decision_of_outputs_alone_is_as_before():
    assert effects.made(core.decision({"flow.done": 2})) == {"outs": {"flow.done": 2.0}, "verdict": None}
    assert core.said(effects.made(core.decision(None, "refund"), [{"type": "x", "item": "t/1", "data": {}}])) == \
        "refund, 1 event"
