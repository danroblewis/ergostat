"""A materialization's head as the model query's readings (the materialization-summary kind it replaced: deleted): its ``title``
(a built-in's plain title, Goals), its ``description``, and ``not finished``, said only of a materialization with
finished states (one that lives on has none), beside its ``objects``, ``id pattern`` and ``system``; a dashboard still
naming the kind is a model error saying the document to write."""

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
name: headed
materializations:
  ticket:
    query: key.startswith('ticket/')
    description: a ticket someone opened, until it is done
    finished: [done]
    fields:
      state:
        values: [opened, done]
    events:
      ticket-opened:
        when: type == 'ticket.opened'
        state: set('opened')
      ticket-done:
        when: type == 'ticket.done'
        state: set('done')
  note:
    query: key.startswith('note/')
    events:
      note-said:
        when: type == 'note.said'
        '...': data
"""


@pytest.fixture(scope="module")
def headed(tmp_path_factory):
    d = tmp_path_factory.mktemp("mq") / "headed"
    d.mkdir()
    (d / "ergostat.yaml").write_text(MODEL)
    p = Project(mdl.load(d))
    for i in (1, 2, 3):
        p.events.add("ticket.opened", item=f"ticket/{i}", at=NOW - 300 + i)
    p.events.add("ticket.done", item="ticket/3", at=NOW - 100)
    p.events.add("note.said", item="note/1", data={"text": "hi"}, at=NOW - 50)
    return p, Live(p)


def head(pl, name: str) -> dict:
    p, live = pl
    got = answer(live, p, f"(all; ergostat) | where kind = materialization and name = {name} | show name, title, objects, not finished, "
                          "description | as table", {}, NOW - 3600, NOW, 60, time.monotonic() + 10, False)
    names = [c["name"] for c in got["columns"]]
    (row,) = got["rows"]
    return dict(zip(names, row, strict=True))


def test_a_materialization_s_head_its_count_not_finished_and_its_description(headed):
    t = head(headed, "ticket")
    assert (t["objects"], t["not finished"]) == (3, 2)
    assert t["description"] == "a ticket someone opened, until it is done" and t["title"] is None


def test_one_that_lives_on_has_no_not_finished_and_a_built_in_its_plain_title(headed):
    n = head(headed, "note")
    assert n["objects"] == 1 and n["not finished"] is None and n["description"] is None
    assert head(headed, "ergostat.goal")["title"] == "Goals"


def test_the_deleted_kind_says_the_document_to_write():
    word, panel = DELETED["materialization-summary"]
    assert word == "materialization" and "panel: datasheet" in panel and "heading: 2" in panel and "not finished" in panel
