"""What a materialization's list page drew, asked of the model query's items (the item-list kind it replaced: deleted): each
item's ``name`` (its materialization's ``name:`` over its fields, for the rows read), its ``latest`` event's type (as the item
index keeps it: the ``item_list`` view's column, never the record read), and ``its fields`` in a ``show`` (the fields its
materialization's ``show:`` lists, as the list drew them); a field of its own called ``latest`` or ``name`` is that field."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery import QueryError
from ergostat.modelquery.answer import answer
from ergostat.store import Project
from ergostat.web.server import Live

NOW = time.time()
MODEL = """\
name: listed
materializations:
  host:
    query: key.startswith('host/')
    name: tags.Name or key
    show: [arn, zone, size, tags]
    fields:
      state:
        values: [up, down]
      arn: {}
      zone: {}
      size: {type: number}
      tags: {type: map}
    events:
      host-up:
        when: type == 'host.up'
        '...': data
        state: set('up')
      host-down:
        when: type == 'host.down'
        state: set('down')
  note:
    query: key.startswith('note/')
    show: [latest, name]
    fields:
      state:
        values: [open]
      latest: {}
      name: {}
    events:
      note-said:
        when: type == 'note.said'
        '...': data
        state: set('open')
"""


@pytest.fixture(scope="module")
def listed(tmp_path_factory):
    d = tmp_path_factory.mktemp("mq") / "listed"
    d.mkdir()
    (d / "ergostat.yaml").write_text(MODEL)
    p = Project(mdl.load(d))
    p.events.add("host.up", item="host/1", data={"arn": "host/1", "zone": "a", "size": 2, "tags": {"Name": "web-1"}}, at=NOW - 300)
    p.events.add("host.up", item="host/2", data={"arn": "host/2", "zone": "b", "size": 4}, at=NOW - 200)
    p.events.add("host.down", item="host/2", at=NOW - 100)
    p.events.add("note.said", item="note/1", data={"latest": "its own", "name": "a note"}, at=NOW - 50)
    return p, Live(p)


def ask(pl, text, values=None):
    p, live = pl
    return answer(live, p, text, values or {}, NOW - 3600, NOW, 60, time.monotonic() + 10, False)


def rows(got) -> dict:
    names = [c["name"] for c in got["columns"]]
    return {r[0]: dict(zip(names, r, strict=True)) for r in got["rows"]}


def test_name_and_latest_of_each_item(listed):
    got = ask(listed, "all | materialization host | items | show id, name, state, latest | as table")
    by = rows(got)
    assert by["host/1"]["name"] == "web-1" and by["host/2"]["name"] == "host/2"    # (its name: else its key, as written)
    assert by["host/1"]["latest"] == "host.up" and by["host/2"]["latest"] == "host.down"
    cols = {c["name"]: c for c in got["columns"]}
    assert cols["name"]["class"] == "computed" and cols["latest"]["class"] == "compiled"
    assert any("latest" in x["text"] and "item_list" in x["text"] for x in got["compiled"])


def test_its_fields_are_what_its_materialization_shows(listed):
    got = ask(listed, "all | materialization host | items | show id, its fields, events | as table")
    assert [c["name"] for c in got["columns"]] == ["id", "zone", "size", "tags", "events"]
    assert rows(got)["host/1"]["tags"] == {"Name": "web-1"} and rows(got)["host/2"]["size"] == 4
    named = ask(listed, "all | materialization host | items | show id, size, its fields | as table")
    assert [c["name"] for c in named["columns"]] == ["id", "size", "zone", "tags"]       # (each once)
    # (arn, every row's its own id, is left out as the list left it out; named, it is drawn)
    assert "arn" in [c["name"] for c in ask(listed, "all | materialization host | items | show id, arn | as table")["columns"]]


def test_a_field_of_that_name_is_the_field(listed):
    by = rows(ask(listed, "all | materialization note | items | show id, latest, name | as table"))
    assert by["note/1"]["latest"] == "its own" and by["note/1"]["name"] == "a note"


def test_name_sorted_and_searched_with_a_page(listed):
    got = ask(listed, "all | materialization host | items | show id, name, its fields | as table",
              {"n": "1", "offset": "0", "sort": "-zone"})
    assert [r[0] for r in got["rows"]] == ["host/2"] and got["total"] == 2
    assert rows(got)["host/2"]["name"] == "host/2"


def test_its_fields_elsewhere_is_not_a_column(listed):
    with pytest.raises(QueryError):
        ask(listed, "all | where kind = materialization | show its fields | as table")


def test_finished_are_hidden_unless_a_state_is_chosen_or_searched(listed):
    q = "all | materialization host | items | show id, state | as table"
    got = ask(listed, q, {"finished": "hide"})
    assert [r[0] for r in got["rows"]] == ["host/1"] and got["hidden"] == {"n": 1, "states": ["down"]}
    chosen = ask(listed, "all | materialization host | items | where state = $state | show id, state | as table",
                 {"finished": "hide", "state": "down"})
    assert [r[0] for r in chosen["rows"]] == ["host/2"] and "hidden" not in chosen      # (as the list page: never hidden)
    searched = ask(listed, q, {"finished": "hide", "q": "host/2"})
    assert [r[0] for r in searched["rows"]] == ["host/2"] and "hidden" not in searched
    words = ask(listed, q, {"q": "HOST 4"})                     # (each word in its id or one of its fields)
    assert [r[0] for r in words["rows"]] == ["host/2"]


@pytest.fixture(scope="module")
def many(tmp_path_factory):
    d = tmp_path_factory.mktemp("mq") / "many"
    d.mkdir()
    (d / "ergostat.yaml").write_text(MODEL)
    p = Project(mdl.load(d))
    for i in range(620):
        p.events.add("host.up", item=f"host/{i}", data={"arn": f"host/{i}", "zone": "a", "size": i}, at=NOW - 3000 + i)
    return p, Live(p)


def test_every_item_is_read_and_counted_past_500(many, monkeypatch):
    got = ask(many, "all | materialization host | items | show id, size | as table")
    assert len(got["rows"]) == 620 and got["total"] == 620 and not got.get("notes")
    assert len(ask(many, "all | materialization host | items | show id | first 600 | as table")["rows"]) == 600
    first = ask(many, "all | materialization host | items | show id, size | sort -size | first 3 | as table")
    assert [r[1] for r in first["rows"]] == [619, 618, 617] and first["total"] == 620
    page = ask(many, "all | materialization host | items | show id | as table", {"n": "50", "offset": "600"})
    assert len(page["rows"]) == 20 and page["total"] == 620       # (paged to its end)
    assert ask(many, "all | materialization host | items | show size | as distribution")["n"] == 620
    pts = ask(many, "all | materialization host | items | show size, size | as points")
    assert pts["shape"] == "points"
    # (past the most one query reads: the true count, and the cut said)
    from ergostat.modelquery import rows as R
    monkeypatch.setattr(R, "ITEMS_MOST", 550)
    cut = ask(many, "all | materialization host | items | show id | as table")
    assert len(cut["rows"]) == 550 and cut["total"] == 620
    assert any("read 550 of 620" in n for n in cut["notes"])
    dist = ask(many, "all | materialization host | items | show size | as distribution")
    assert dist["n"] == 550 and any("read 550 of 620" in n for n in dist["notes"])
