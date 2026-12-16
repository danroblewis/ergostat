"""What an item's page says of it as the model query's readings (the item-fields, item-why and item-summary kinds they
replaced: deleted): ``item I | items | fields``, its own fields as one row (its materialization's shown first, a nested map
kept whole, an id of another item a link pair to it, how each folds, a built-in's bookkeeping apart); ``why`` and
``evidence`` (each piece a link pair to what it is about); and the readings said beside it, ``materialization``, ``notes``
(not in the model, seen by several materializations, a draft, a group of unexplained events, a finding), ``belongs to`` and
``on the diagrams``, each from its row, its fields and the model, never the record."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.spec.dashboards import DELETED
from ergostat.store import Project
from ergostat.web.server import Live

NOW = time.time()
MODEL = """\
name: noted
materializations:
  ticket:
    query: key.startswith('ticket/')
    finished: [done]
    show: [owner]
    fields:
      state:
        values: [opened, done]
      owner: text
      blocks: text
      meta: {type: map, fold: merge}
    events:
      ticket-opened:
        when: type == 'ticket.opened'
        state: set('opened')
        owner: data.owner
        blocks: data.blocks
        meta: data.meta
      ticket-done:
        when: type == 'ticket.done'
        state: set('done')
  anything:
    query: key.startswith('ticket/1')
    events:
      seen:
        when: type == 'ticket.opened'
        '...': data
"""


@pytest.fixture(scope="module")
def noted(tmp_path_factory):
    d = tmp_path_factory.mktemp("mq") / "noted"
    d.mkdir()
    (d / "ergostat.yaml").write_text(MODEL)
    p = Project(mdl.load(d))
    p.events.add("ticket.opened", item="ticket/1", data={"owner": "ann", "blocks": "ticket/2",
                                                         "meta": {"team": "core", "depends": ["ticket/2", "x"]}},
                 at=NOW - 300)
    p.events.add("ticket.opened", item="ticket/2", data={"owner": "bob"}, at=NOW - 200)
    p.events.add("ticket.done", item="ticket/2", at=NOW - 100)
    p.events.add("mission.started", item="missioner/7", data={"name": "m"}, at=NOW - 50)
    return p, Live(p)


def ask(pl, q: str, item: str) -> dict:
    p, live = pl
    return answer(live, p, q, {"item": item}, NOW - 3600, NOW, 60, time.monotonic() + 10, False)


def row(got: dict) -> dict:
    (r,) = got["rows"]
    return dict(zip([c["name"] for c in got["columns"]], r, strict=True))


def test_an_items_own_fields_shown_first_maps_whole_ids_linked(noted):
    got = ask(noted, "all | item $item | items | fields | as document", "ticket/1")
    names = [c["name"] for c in got["columns"]]
    assert names[0] == "owner" and set(names) == {"owner", "blocks", "meta"}       # (its show: first; never its state)
    f = row(got)
    assert f["blocks"] == {"text": "ticket/2", "to": "/item/ticket/2?materialization=ticket"}   # another item: a link pair, at its own address
    assert f["meta"] == {"team": "core", "depends": [{"text": "ticket/2", "to": "/item/ticket/2?materialization=ticket"}, "x"]}
    by = {c["name"]: c for c in got["columns"]}
    assert by["meta"]["note"] == "merge" and "note" not in by["owner"] and "apart" not in by["owner"]   # (how it folds)
    assert ask(noted, "all | item $item | items | fields | as document", "missioner/7")["rows"] == []


def test_a_built_ins_unshown_fields_are_its_bookkeeping(noted):
    p, live = noted
    from ergostat.modelquery import rows as R
    from ergostat.modelquery.ask import Asker
    a = Asker(live, p, NOW - 3600, NOW, 60, time.monotonic() + 10, False)
    a.sql = lambda sql, params: (["field", "value"], [("title", "t"), ("group", '{"source": "deployer"}'),
                                                      ("lease", "x")]) if "median" not in sql else ([], [])
    got = R.own_fields(a, "ergostat.modelling-request", ["ergostat.modelling-request/1"])
    by = {c["name"]: c for c in got.columns}
    assert "lease" not in by and by["group"]["apart"] == "ergostat's bookkeeping" and "note" not in by["group"]
    assert got.rows[0]["group"] == {"source": "deployer"}


def test_seen_by_several_materializations_and_its_path_on_the_diagrams(noted):
    r = row(ask(noted, "all | item $item | items | show materialization, notes, belongs to, on the diagrams | as document",
                "ticket/1"))
    assert r["materialization"] == "ticket" and r["belongs to"] is None and r["on the diagrams"] is None   # (nothing counts it)
    (seen,) = r["notes"]
    assert seen[0]["text"].startswith("2 materializations see ticket/1")
    assert {"text": "ticket (shown here)", "to": "/item/ticket/1?materialization=ticket"} in seen
    assert ask(noted, "all | item $item | items | show notes | as table", "ticket/2")["rows"] == [["ticket/2", None]]


def test_an_id_no_materialization_reads_has_its_row_saying_so(noted):
    r = row(ask(noted, "all | item $item | items | show materialization, notes, events | as document", "missioner/7"))
    assert r["materialization"] is None and r["events"] is None
    (note,) = r["notes"]
    words = note[0]["text"]
    assert words.startswith("Not in the model: no materialization matches missioner/7")
    assert "missioner: {query: \"key.startswith('missioner/')\"}" in words
    for step in ("spans", "relations", "compare", "numbers"):                       # (nothing folds it: none, no error)
        assert ask(noted, f"all | item $item | items | {step} | as table", "missioner/7")["rows"] == []


def test_why_says_why_nothing_holds_it_and_its_evidence_links(noted):
    assert row(ask(noted, "all | item $item | items | show why | as table", "ticket/2"))["why"] == "It is done."
    from ergostat.modelquery.rows import _evidence
    assert _evidence({"says": "its fields", "link": "/item/ticket/1"}, "ticket/1") == {"text": "its fields", "to": None}
    assert _evidence({"says": "a waits", "link": "/item/a/1"}, "ticket/1") == {"text": "a waits", "to": "/item/a/1"}


def test_belongs_to_a_group_or_a_finding():
    from ergostat.modelquery.rows import belongs_to
    got = belongs_to({}, "ergostat.modelling-request", {"source": "events", "about": "events:g1",
                                                         "group": {"type": "deploy.finished", "source": "deployer"}})
    assert got == [{"text": "This is the group deploy.finished from deployer:"},
                   {"text": "ergostat.unexplained/g1", "to": "/item/ergostat.unexplained/g1?materialization=ergostat.unexplained"}]
    got = belongs_to({}, "ergostat.modelling-request", {"source": "check", "code": "no-unit", "about": "goal.x"})
    assert got[1]["text"] == "ergostat.finding/no-unit@goal.x" and "finding no-unit about goal.x" in got[0]["text"]


@pytest.mark.parametrize("kind", ["item-fields", "item-why", "item-summary"])
def test_the_deleted_kinds_say_the_document_to_write(kind):
    word, panel = DELETED[kind]
    assert word == "item" and ("panel: document" in panel or "panel: datasheet" in panel) and "item {P} | items" in panel
