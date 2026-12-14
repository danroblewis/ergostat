"""What the model query's editor offers after the text so far (modelquery/complete.py ``follows``; the owner's
2026-11-30: "it would be nice if the autocomplete knew this, and would not suggest things that are invalid"): each step
and data shape only where it takes the rows the text gives, ``as document`` only where there is one row (counted on the
model's graph, never a store or the record), and the error that says the fix."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery import QueryError
from ergostat.modelquery.answer import answer
from ergostat.modelquery.complete import follows
from ergostat.store import Project
from ergostat.web.server import Live, _answer

ROOT = Path(__file__).resolve().parent
NOW = time.time()


@pytest.fixture(scope="module")
def chirp(tmp_path_factory):
    d = tmp_path_factory.mktemp("mqf") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    p.events.add("task.arrived", item="task/1", data={"cost": 1}, at=NOW - 60)
    return p, Live(p)


def shapes(f: dict) -> dict:
    return {s["name"]: s for s in f["shapes"]}


def test_after_parts_the_selecting_steps_and_the_drawings_are_offered_never_a_log(chirp):
    f = follows(chirp[0].model, "chirp")
    assert f["rows"] is None and f["count"] > 1
    assert {"around", "keep", "items", "runs", "where", "as"} <= set(f["steps"])
    assert not {"follow", "stays", "refused"} & set(f["steps"])        # (these follow items)
    s = shapes(f)
    assert {"dynamics", "control", "process", "graph", "series", "table", "schema"} <= set(s)
    assert "log" not in s and "distribution" not in s


@pytest.mark.parametrize("text, rows, has, hasnt", [
    ("chirp | runs", "runs", {"events", "where", "as"}, {"keep", "around", "runs", "items"}),
    ("chirp | materialization task | items", "items", {"follow", "stays", "events", "fields"}, {"keep", "states"}),
    ("chirp | runs | events", "events", {"where", "show"}, {"events", "items", "keep"}),
    ("chirp | definition", "definition", {"where", "as"}, {"events", "keep"}),
])
def test_after_rows_only_the_steps_that_take_them(chirp, text, rows, has, hasnt):
    f = follows(chirp[0].model, text)
    assert f["rows"] == rows and has <= set(f["steps"]) and not hasnt & set(f["steps"])


@pytest.mark.parametrize("text, has, hasnt", [
    ("chirp | runs | events", {"log", "series", "table"}, {"dynamics", "control", "graph", "response"}),
    ("chirp | runs", {"table", "distribution"}, {"log", "series", "dynamics"}),
    ("chirp | materialization task | moves", {"graph", "table"}, {"dynamics", "log"}),
    ("chirp | materialization task | states", {"series", "table"}, {"log", "control"}),
])
def test_each_shape_is_offered_only_for_the_rows_it_draws(chirp, text, has, hasnt):
    s = shapes(follows(chirp[0].model, text))
    assert has <= set(s) and not hasnt & set(s)


def test_as_document_needs_one_row_counted_on_the_graph(chirp):
    m = chirp[0].model
    many = shapes(follows(m, "$system", {"system": ""}))["document"]          # the owner's: $system | as document
    assert many["ok"] is False and "narrow them first (| where name = '…')" in many["hint"]
    assert "these are" in many["hint"]
    assert shapes(follows(m, "chirp | keep stock.tasks-pending"))["document"]["ok"] is True
    assert shapes(follows(m, "chirp | where name = tasks-pending"))["document"]["ok"] is True
    assert shapes(follows(m, "chirp | sort name | first 1"))["document"]["ok"] is True
    assert shapes(follows(m, "chirp | definition"))["document"]["ok"] is True
    assert shapes(follows(m, "chirp | item task/1 | items"))["document"]["ok"] is True
    assert shapes(follows(m, "chirp | materialization task | items | where id = task/1"))["document"]["ok"] is True
    # rows only the answer can count: offered, with what it needs
    d = shapes(follows(m, "chirp | materialization task | items"))["document"]
    assert d["ok"] is None and "(| where id = '…')" in d["hint"]
    # a variable with no value here: not counted, never an error
    assert follows(m, "$system")["count"] is None


def test_the_count_never_reads_the_record_a_store_or_the_snapshot(chirp, monkeypatch):
    p, live = chirp
    for name in ("query", "add", "tail"):
        if hasattr(type(p.events), name):
            monkeypatch.setattr(type(p.events), name, lambda *a, **k: pytest.fail("the record was read"))
    monkeypatch.setattr(Live, "snapshot", lambda *a, **k: pytest.fail("the snapshot was made"))
    got = _answer(live, "query/follows", {"text": ["$system | where kind = stock"], "values": ['{"system": "chirp"}']}, p)
    assert got["follows"]["count"] >= 1 and got["follows"]["rows"] is None
    # a step that would need the snapshot (an item's parts, a goal's state) is not counted, never asked
    assert follows(p.model, "chirp | materialization task")["count"] is None
    assert follows(p.model, "chirp | where state = stuck")["count"] is None


def test_nothing_follows_text_that_cannot_be_read_or_ends_in_as(chirp):
    m = chirp[0].model
    assert follows(m, "chirp | arund") is None and follows(m, "chirp | as table") is None
    assert follows(m, "chirp | runs | keep stock.tasks-pending") is None


def test_the_error_says_the_fix(chirp):
    p, live = chirp
    with pytest.raises(QueryError) as e:
        answer(live, p, "chirp | as document", {}, NOW - 3600, NOW, 60, time.monotonic() + 10)
    assert "as document draws one row" in e.value.reason and "narrow them first (| where name = '…')" in e.value.reason
