"""An id that is a whole number (SPEC §5a, *Relations* and the key): a key or a relation's field whose value is an int is
taken as its decimal text (``42`` names ``"42"``), never refused; a float or a boolean is refused, saying what to write
(``str(data.id)``); and ``check`` says when the record's newest events give a key or a relation's field such a value."""

from __future__ import annotations

import textwrap
import time

from ergostat import model as mdl
from ergostat.cli.spec_cmds import ids_not_ids
from ergostat.spec import itemindex, trying
from ergostat.spec.changes import rule_ops
from ergostat.store import Project

TICKET = """\
query: type.startswith('ticket.')
key: id
fields:
  id: text
  state: {values: [open, done]}
events:
  opened:
    when: type == 'ticket.opened'
    id: data.id
    team: data.team
    state: set('open')
relations:
  team: {materialization: team, inverse: tickets}
"""
TEAM = """\
query: type.startswith('team.')
key: team
fields:
  team: text
  size: integer
events:
  seen:
    when: type == 'team.seen'
    team: data.team
    size: data.size
"""
COUNTER = """\
query: type.startswith('counter.')
key: n
fields:
  n: integer
events:
  ticked:
    when: type == 'counter.ticked'
    n: data.n
"""


def project(tmp_path) -> Project:
    text = "materializations:\n" + "".join(f"  {n}:\n" + textwrap.indent(b, "    ")
                                      for n, b in (("ticket", TICKET), ("team", TEAM), ("counter", COUNTER)))
    (tmp_path / "ergostat.yaml").write_text(text)
    return Project(mdl.load(tmp_path))


def index(p):
    ix = itemindex.index_for(p.events, p.model.spec, False)
    ix.catch_up(p.events)
    return ix


def test_a_whole_number_key_and_relation_are_their_decimal_text(tmp_path):
    p = project(tmp_path)
    t = time.time() - 100
    p.events.add("team.seen", data={"team": 7, "size": 4}, at=t)
    p.events.add("ticket.opened", data={"id": 42, "team": 7}, at=t + 1)
    p.events.add("ticket.opened", data={"id": "43", "team": [7, 8]}, at=t + 2)
    p.events.add("counter.ticked", data={"n": 5}, at=t + 3)
    ix = index(p)
    assert sorted(ix.links()) == [("42", "team", "7"), ("43", "team", "7"), ("43", "team", "8")]
    tickets = {i.id: i for i in ix.items("ticket", moves=False)}
    assert set(tickets) == {"42", "43"} and tickets["42"].fields["id"] == "42" and tickets["42"].state == "open"
    assert not tickets["42"].refused
    team = next(iter(ix.items("team", moves=False)))
    assert team.id == "7" and team.fields == {"team": "7", "size": 4}
    counter = next(iter(ix.items("counter", moves=False)))
    assert counter.id == "5" and counter.fields["n"] == 5          # a key declared integer keeps its number
    r = trying.run(p, "ticket", TICKET)
    assert r["refused"]["count"] == 0 and r["items"]["count"] == 2


def test_a_float_or_a_boolean_is_refused_saying_what_to_write(tmp_path):
    p = project(tmp_path)
    t = time.time() - 100
    p.events.add("ticket.opened", data={"id": 44.5, "team": 7}, at=t)
    p.events.add("ticket.opened", data={"id": "45", "team": True}, at=t + 1)
    p.events.add("ticket.opened", data={"id": "46", "team": [7, 8.5]}, at=t + 2)
    r = trying.run(p, "ticket", TICKET)
    whys = sorted(g["why"] for g in r["refused"]["groups"])
    assert r["refused"]["count"] == 3, whys
    assert whys[0].startswith("id: 44.5 is not text") and whys[0].endswith("write id: str(data.id)")
    assert all(w.endswith("write team: str(data.team)") for w in whys[1:]) and "true" in whys[1] + whys[2]


def test_a_relation_folded_from_plain_data_takes_a_whole_number():
    doc: dict = {}
    assert rule_ops(doc, "blocked_by", 12, "relation") == [{"op": "add", "path": "/blocked_by", "value": ["12"]}]
    assert rule_ops(doc, "blocked_by", {"set": [3, "4"]}, "relation")[0]["value"] == ["3", "4"]
    for bad in (True, 1.5):
        try:
            rule_ops(doc, "blocked_by", bad, "relation")
        except Exception as e:  # noqa: BLE001
            assert "str(" in str(e)
        else:
            raise AssertionError(bad)


def test_check_says_a_key_or_relation_the_record_gives_a_value_no_id_is(tmp_path):
    p = project(tmp_path)
    t = time.time() - 100
    p.events.add("ticket.opened", data={"id": 42, "team": 7}, at=t)
    p.events.add("team.seen", data={"team": 7}, at=t)
    assert ids_not_ids(p.model.path, p.model.spec) == []          # whole numbers are ids: nothing to say
    p.events.add("ticket.opened", data={"id": 44.5, "team": 7}, at=t + 1)
    p.events.add("ticket.opened", data={"id": "45", "team": False}, at=t + 2)
    p.events.add("ticket.opened", data={"id": "46", "team": 9.5}, at=t + 3)
    got = ids_not_ids(p.model.path, p.model.spec)
    said = {x.message.split(":")[1].strip(): x for x in got}
    assert set(said) == {"id (a key field)", "team (a relation's field)"}, [x.message for x in got]
    assert all(x.code == "ids-not-text" and x.level == "finding" for x in got)
    assert said["id (a key field)"].message.endswith("write id: str(data.id)")
    assert "2 of the newest" in said["team (a relation's field)"].message
