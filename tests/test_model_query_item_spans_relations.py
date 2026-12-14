"""One item's states over time and its relations as the model query's (``item I | items | spans``, ``item I | items |
relations``; the item-state-timeline and item-relations kinds they replaced: deleted): read from the item's fold, its
events alone, never the record's. Its spans from its moves, else its ``state`` field's changes (a materialization with no
states), each with what moved it (its kind of event, its source and why) in words; its relations both ways, each
related item's name, title and state, each relation's rule, and what it waits on that is not finished."""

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


@pytest.fixture
def work(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    p = Project(mdl.load(tmp_path))
    ev = p.events
    ev.add("epic.planned", item="epic/a", data={"title": "The big one"}, at=NOW - 500)
    ev.add("ticket.planned", item="ticket/1", data={"parent": "epic/a", "title": "first"}, at=NOW - 400)
    ev.add("ticket.planned", item="ticket/2", data={"blocked_by": "ticket/1"}, at=NOW - 300)
    ev.add("ticket.started", item="ticket/1", source="alice", data={"because": "it is next"}, at=NOW - 200)
    ev.add("note.opened", item="note/x", data={"about": "ticket/2"}, at=NOW - 100)
    return p


SPANS = "all | item $item | items | spans | as table"
RELATIONS = "all | item $item | items | relations | as table"


def test_an_items_spans_from_its_moves_with_what_moved_it(work):
    rs = rows(ask(work, SPANS, {"item": "ticket/1"}))
    assert [r["state"] for r in rs] == ["todo", "doing"]
    assert rs[0]["end"] == rs[1]["start"] == pytest.approx(NOW - 200) and rs[1]["end"] is None   # (open: to now)
    assert (rs[1]["by"], rs[1]["source"], rs[1]["why"]) == ("ticket-started", "alice", "it is next")
    assert rs[1]["moved"] == "by ticket-started (from alice): it is next"


def test_an_item_with_no_moves_has_its_state_fields_changes_as_spans(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent("""
        materializations:
          job:
            query: key.startswith('job/')
        """))
    p = Project(mdl.load(tmp_path))
    p.events.add("job.seen", item="job/1", data={"state": "queued"}, at=NOW - 300)
    p.events.add("job.seen", item="job/1", data={"state": "queued", "n": 1}, at=NOW - 250)
    p.events.add("job.seen", item="job/1", data={"state": "running"}, at=NOW - 200)
    rs = rows(ask(p, SPANS, {"item": "job/1"}))
    assert [r["state"] for r in rs] == ["queued", "running"]
    assert rs[0]["start"] == pytest.approx(NOW - 300) and rs[0]["end"] == pytest.approx(NOW - 200)
    assert rs[1]["by"] == "event"     # (its materialization's one kind of event)


def test_relations_both_ways_with_name_rule_state_and_what_it_waits_on(work):
    rs = {(r["way"], r["other"]): r for r in rows(ask(work, RELATIONS, {"item": "ticket/2"}))}
    blocked = rs[("it names", "ticket/1")]
    assert blocked["relation"] == "blocked by" and blocked["state"] == "doing" and blocked["title"] == "first"
    assert not blocked["done"]
    about = rs[("names it", "note/x")]
    assert about["rule"] == "derived" and about["state"] == "open"
    one = rows(ask(work, RELATIONS, {"item": "ticket/1"}))
    parent = next(r for r in one if r["other"] == "epic/a")
    assert parent["rule"] == "parent" and parent["title"] == "The big one"
    # what it waits on by precedence, in words every row says (a panel's says:)
    assert blocked["rule"] == "precedence" and blocked["waiting"]
    assert blocked["waiting on"] == blocked["waits on"] == "ticket/1"


def test_none_and_many_items(work):
    assert rows(ask(work, RELATIONS, {"item": "epic/none"})) == []
    assert rows(ask(work, SPANS, {"item": "x/9"})) == []
    with pytest.raises(QueryError, match="relations follows one item"):
        ask(work, "all | materialization ticket | items | relations | as table")
    # spans reads several (Story 5, G2): a lane an item, each row its item
    rs = rows(ask(work, "all | materialization ticket | items | spans | as table"))
    assert {r["item"] for r in rs} == {"ticket/1", "ticket/2"} and all(r["via"] == "itself" for r in rs)


def test_an_item_and_its_related_items_spans_a_lane_each(work):
    """Story 5, G2: ``with relations`` follows every relation of the item either way, one hop; ``spans`` then answers
    each item's states, ``item`` the lane, ``via`` how it was reached."""
    rs = rows(ask(work, "all | item $item | items | with relations | spans | as table", {"item": "ticket/2"}))
    by = {r["item"]: r["via"] for r in rs}
    assert by["ticket/2"] == "itself" and by["ticket/1"] == "blocked_by" and by["note/x"] != "itself"
    assert [r["state"] for r in rs if r["item"] == "ticket/1"] == ["todo", "doing"]
    assert not any(r["bad"] for r in rs)              # (no lost: state declared)
