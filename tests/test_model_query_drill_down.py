"""The items drill-down (docs/proposals/items-drill-down.md, gaps G3 to G6): a related item's field as a column through a
to-one relation (``show parent.title``), and a path into a field no item holds an error, never nulls (G4); ``where``
naming its column from a variable (G3); every block's reason an item is not taken (``blocking``, G5); the runs that
touched the items (``items | runs``, G6)."""

from __future__ import annotations

import textwrap
import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.modelquery.parse import QueryError
from ergostat.store import Project
from ergostat.web.server import Live
from tests.test_graph_parts import MODEL

NOW = time.time()


def ask(p, text, values=None):
    return answer(Live(p), p, text, values or {}, NOW - 3600, NOW + 5, 60, time.monotonic() + 10, False)


def rows(got):
    assert not got.get("error"), got
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=False)) for r in got["rows"]]


MANY = (MODEL.replace("      about: ticket\n", "      about: ticket\n      tags: {materialization: ticket, cardinality: N:M}\n")
        .replace("        values: [planned, underway, shipped]\n",
                 "        values: [planned, underway, shipped]\n      title: text\n      size: number\n")
        .replace("        values: [todo, doing, done]\n",
                 "        values: [todo, doing, done]\n      title: text\n      ref: text\n      meta: map\n"))


@pytest.fixture
def work(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MANY))
    p = Project(mdl.load(tmp_path))
    ev = p.events
    ev.add("epic.planned", item="epic/a", data={"title": "The big one", "size": 8}, at=NOW - 500)
    ev.add("ticket.planned", item="ticket/1", data={"parent": "epic/a", "title": "first", "ref": "epic/a",
                                                    "meta": {"round": 2}}, at=NOW - 400)
    ev.add("ticket.planned", item="ticket/2", data={"blocked_by": "ticket/1", "title": "second"}, at=NOW - 300)
    ev.add("ticket.started", item="ticket/1", source="alice", at=NOW - 200)
    ev.add("note.opened", item="note/x", data={"about": "ticket/2", "tags": ["ticket/1", "ticket/2"]}, at=NOW - 100)
    return p


# ---- G4: a related item's field as a column
def test_a_to_one_relation_s_field_is_a_column(work):
    got = {r["id"]: r for r in rows(ask(work, "all | materialization ticket | items | show title, parent.title, "
                                              "parent.size, parent.state | as table"))}
    assert got["ticket/1"]["parent.title"] == "The big one" and got["ticket/1"]["parent.size"] == 8
    assert got["ticket/1"]["parent.state"] == "planned"
    assert got["ticket/2"]["parent.title"] is None          # (it names none: no value)


def test_a_related_field_filters_and_sorts(work):
    got = rows(ask(work, "all | materialization ticket | items | where parent.title = 'The big one' | show title | as table"))
    assert [r["id"] for r in got] == ["ticket/1"]
    got = rows(ask(work, "all | materialization note | items | show about.title | as table"))
    assert got[0]["about.title"] == "second"


def test_a_relation_to_many_is_an_error_pointing_to_with_and_follow(work):
    with pytest.raises(QueryError, match=r"tags names many items .*with tags.*follow tags"):
        ask(work, "all | materialization note | items | show tags.title | as table")


def test_a_relation_s_unknown_field_is_an_error(work):
    with pytest.raises(QueryError, match="colour is not a field of epic's items"):
        ask(work, "all | materialization ticket | items | show parent.colour | as table")


def test_a_path_no_item_holds_is_an_error_never_nulls(work):
    with pytest.raises(QueryError, match=r"ref.title: no item of ticket holds title in its ref .*relation"):
        ask(work, "all | materialization ticket | items | show ref.title | as table")
    with pytest.raises(QueryError, match="no item of ticket holds colour in its meta"):
        ask(work, "all | materialization ticket | items | show meta.colour | as table")
    got = {r["id"]: r for r in rows(ask(work, "all | materialization ticket | items | show meta.round | as table"))}
    assert got["ticket/1"]["meta.round"] == 2           # (a path some item holds: its value)


# ---- G3: where names its column from a variable
def test_where_names_its_column_from_a_variable(work):
    q = "all | materialization ticket | items | where $field = $value | show title | as table"
    got = rows(ask(work, q, {"field": "title", "value": "second"}))
    assert [r["id"] for r in got] == ["ticket/2"]
    got = rows(ask(work, q, {"field": "parent.title", "value": "The big one"}))
    assert [r["id"] for r in got] == ["ticket/1"]
    assert {r["id"] for r in rows(ask(work, q, {"field": "", "value": "x"}))} == {"ticket/1", "ticket/2"}   # none chosen
    assert {r["id"] for r in rows(ask(work, q, {}))} == {"ticket/1", "ticket/2"}
    with pytest.raises(QueryError, match="colour is not a column of these rows"):
        ask(work, q, {"field": "colour", "value": "x"})


# ---- relations: a link from an id keyed by its data, and a relation folded by replace (found by G1)
KEYED = """
materializations:
  paper:
    query: type == 'paper.seen'
    key: [arxiv]
    fields: {arxiv: text, title: text}
    events:
      seen: {when: "type == 'paper.seen'", "...": data}
  cell:
    query: type == 'cell.rated'
    key: [question, arxiv]
    fields:
      question: text
      arxiv: text
      paper: {type: text, fold: replace}
      verdict: text
    events:
      rated: {when: "type == 'cell.rated'", "...": data}
    relations:
      paper: {materialization: paper, precedence: false}
"""


@pytest.fixture
def keyed(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(KEYED))
    m = mdl.load(tmp_path)
    assert m.spec is not None, [str(x) for x in getattr(m, "problems", [])]
    p = Project(m)
    p.events.add("paper.seen", data={"arxiv": "2505.1", "title": "On dropout"}, at=NOW - 300)
    p.events.add("cell.rated", data={"question": "q1", "arxiv": "2505.1", "paper": "2505.1", "verdict": "helps"},
                 at=NOW - 200)
    p.events.add("cell.rated", data={"question": "q1", "arxiv": "2505.1", "paper": "2505.1", "verdict": "hurts"},
                 at=NOW - 100)
    return p


def test_a_relation_folded_by_replace_is_one_value(keyed):
    k = keyed.model.spec.items["cell"]
    assert (k.fold or {}).get("paper") == "replace"
    got = rows(ask(keyed, "all | materialization cell | items | show paper | as table"))
    assert [r["paper"] for r in got] == ["2505.1"]
    from ergostat.spec import items as its
    _evs, it = its._folded(keyed.events, keyed.model.spec, k, got[0]["id"], None)
    assert it.fields["paper"] == "2505.1"          # (one value, never ["2505.1"])


def test_links_from_an_id_keyed_by_its_data_reach_the_related_item(keyed):
    from ergostat.spec import items as its
    cell = rows(ask(keyed, "all | materialization cell | items | as table"))[0]["id"]
    rel = its.relations(keyed.events, keyed.model.spec, "2505.1")
    assert rel is not None and rel["in"] == {"cells": [cell]} or list(rel["in"].values()) == [[cell]], rel
    got = rows(ask(keyed, "all | materialization cell | items | show paper.title | as table"))
    assert [r["paper.title"] for r in got] == ["On dropout"]


# ---- G2: its numbers, a points panel's axes chosen by no field's name
def test_its_numbers_are_its_declared_numeric_fields(work):
    got = ask(work, "all | materialization epic | items | show its numbers | as table")
    assert [c["name"] for c in got["columns"]] == ["id", "size"]


def test_its_numbers_inferred_from_values_when_none_is_declared(tmp_path):
    (tmp_path / "ergostat.yaml").write_text("materializations:\n  job:\n    query: key.startswith('job/')\n")
    p = Project(mdl.load(tmp_path))
    p.events.add("job.seen", item="job/1", data={"n": 3, "took": 1.5, "who": "a"}, at=NOW - 100)
    p.events.add("job.seen", item="job/2", data={"n": 4, "who": "b"}, at=NOW - 50)
    got = ask(p, "all | materialization job | items | show its numbers | as points")
    assert not got.get("error"), got
    assert any("inferred" in n for n in got.get("notes") or [])
    names = [c["name"] for c in ask(p, "all | materialization job | items | show its numbers | as table")["columns"]]
    assert names == ["id", "n", "took"]


def test_its_numbers_as_points_with_fewer_than_two_says_so(work):
    got = ask(work, "all | materialization epic | items | show its numbers | as points")
    assert not got.get("error") and got["series"] == [] and "fewer than two" in got["empty"], got


def test_a_related_item_s_relation_is_its_one_id(work):
    got = rows(ask(work, "all | materialization note | items | show about.blocked_by | as table"))
    assert got[0]["about.blocked_by"] == "ticket/1"
