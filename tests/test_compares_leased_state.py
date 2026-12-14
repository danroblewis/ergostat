"""``check``'s ``compares-leased-state`` (spec/findings.py): a handler that compares the item's state with a state a
block takes its items at is false exactly while a run holds the item (its state is then ``leased``, SPEC §9.5), so the
run's own event never moves it on and the item is given back and taken again: a loop a pilot ran 142 times before
noticing. ``check`` says so, and names ``moves-from:``, which reads a leased item as at the state it was taken from;
the same model written that way moves on and is not found."""

import textwrap

from ergostat import model as mdl
from ergostat.leases import TAKEN
from ergostat.spec import items as its
from ergostat.spec.findings import compared_states, find
from ergostat.store import Project

MODEL = """
name: triage
materializations:
  comment:
    query: type.startswith('comment.')
    fields:
      state:
        values: [received, triaged, agreed]
    events:
      received: {when: "type == 'comment.received'", state: "set('received')"}
      triaged: {when: "type == 'comment.triaged'", state: TRIAGED}
      agreed: {when: "type == 'comment.agreed'", state: "set('agreed')"}
    MOVES
blocks:
  linker:
    type: program
    takes: {materialization: comment, at: received, to: [triaged]}
    run: "true"
"""

LOOPS = "\"'triaged' if item.state == 'received' else item.state\""


def project(tmp_path, triaged=LOOPS, moves=""):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL).replace("TRIAGED", triaged).replace("MOVES", moves))
    m = mdl.load(tmp_path)
    assert m.spec is not None, [str(x) for x in getattr(m, "problems", [])]
    return Project(m)


def found(p):
    return [f for f in find(p.model.spec, extremes=False) if f.code == "compares-leased-state"]


def triage_while_leased(p):
    p.events.add("comment.received", item="comment/c1", source="collector")
    p.events.add(TAKEN, item="comment/c1", source="ergostat",
                 data={"materialization": "comment", "run": "r1", "block": "linker", "fence": 1, "ttl": 600, "max": 3,
                       "back": "received"})
    p.events.add("comment.triaged", item="comment/c1", source="run:r1", causedby="r1")
    return its.one(p.events, p.model.spec, "comment/c1", "comment").state


def test_a_fold_comparing_a_taken_state_loops_and_check_says_so(tmp_path):
    p = project(tmp_path)
    assert triage_while_leased(p) == "leased", "the run's own event leaves it leased: the run ends, it is given back"
    [f] = found(p)
    assert "events.triaged.state" in f.message and "'received'" in f.message and "block linker" in f.message
    assert "moves-from: {triaged: [received]}" in f.message and "set('triaged')" in f.message
    assert f.about == "materialization.comment" and f.level == "finding"


def test_moves_from_moves_on_and_is_not_found(tmp_path):
    p = project(tmp_path, "\"set('triaged')\"", "moves-from: {triaged: [received]}")
    assert triage_while_leased(p) == "triaged"
    assert found(p) == []


def test_current_and_when_and_lists_are_read_too(tmp_path):
    p = project(tmp_path, "\"'triaged' if current in ['received', 'agreed'] else current\"")
    assert len(found(p)) == 1
    (tmp_path / "w").mkdir()
    p = project(tmp_path / "w", "\"set('triaged')\"")
    assert found(p) == []
    (tmp_path / "w2").mkdir()
    q = project(tmp_path / "w2", "\"set('triaged') if item['state'] != 'received' else set('triaged')\"")
    assert len(found(q)) == 1


def test_a_state_no_block_takes_at_is_not_found(tmp_path):
    p = project(tmp_path, "\"'agreed' if item.state == 'triaged' else item.state\"")
    assert found(p) == [], "while it is triaged, nothing holds it: the comparison means what it says"


def test_compared_states():
    import ast
    t = ast.parse("'x' if item.state == 'a' or ('b', 'c').__len__() and current in ('d',) else 'e'", mode="eval").body
    assert compared_states(t, "state") == ["a", "d"]
    assert compared_states(t, "other") == ["a"]
