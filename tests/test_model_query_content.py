"""An item's content and its process (docs/solver/proposals/content-emphasis.md): a field's ``about:`` (declared, else
inferred and said), ``show its content`` on an item, and after ``follow`` the linked items shown by the other items each
names, each a link, the ids that only repeat them left out."""

from __future__ import annotations

import textwrap
import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.modelquery.content import content_fields, roles
from ergostat.spec.fields import parse_field
from ergostat.store import Project
from ergostat.web.server import Live

NOW = time.time()

MODEL = """
materializations:
  question:
    query: type == 'question.asked' or type == 'question.ranked'
    key: question
    fields:
      question: text
      asks: {type: text, about: content}
      leader: text
      runs: {type: integer, fold: add}
      checked_at: {type: number, about: process}
    events:
      asked: {when: "type == 'question.asked'", question: data.question, asks: data.asks, runs: 1}
      ranked: {when: "type == 'question.ranked'", question: data.question, leader: data.leader, checked_at: data.at}
    show: [asks, leader]
  paper:
    query: type == 'paper.found'
    key: paper
    fields:
      paper: text
      title: text
      abstract: text
    events:
      found: {when: "type == 'paper.found'", paper: data.paper, title: data.title, abstract: data.abstract}
  cell:
    query: type == 'cell.rated'
    key: [question, paper]
    fields:
      question: text
      paper: text
      rating: text
      quote: text
      of_question: {type: text, from: "question"}
      of_paper: {type: text, from: "paper"}
    events:
      rated: {when: "type == 'cell.rated'", question: data.question, paper: data.paper, rating: data.rating, quote: data.quote}
    relations:
      of_question: {materialization: question, inverse: cells, cardinality: "N:1"}
      of_paper: {materialization: paper, inverse: cells, cardinality: "N:1"}
"""


def ask(p, text, values=None):
    return answer(Live(p), p, text, values or {}, NOW - 3600, NOW + 5, 60, time.monotonic() + 10, False)


def table(got):
    assert not got.get("error"), got
    names = [c["name"] for c in got["columns"]]
    return names, [dict(zip(names, r, strict=False)) for r in got["rows"]]


@pytest.fixture
def lab(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    p = Project(mdl.load(tmp_path))
    t = NOW - 2000
    p.events.add("question.asked", source="t", at=t, data={"question": "q1", "asks": "Does dropout help?"})
    p.events.add("question.ranked", source="t", at=t + 1, data={"question": "q1", "leader": "helps", "at": t})
    for i, (title, rating) in enumerate((("Drop dropout", "I"), ("Dropout works", "C"))):
        p.events.add("paper.found", source="t", at=t + 2 + i, data={"paper": f"p{i}", "title": title, "abstract": "..."})
        p.events.add("cell.rated", source="t", at=t + 4 + i,
                     data={"question": "q1", "paper": f"p{i}", "rating": rating, "quote": f"quote {i}"})
    return p


def test_about_is_declared_or_inferred_and_said_so(lab):
    rs = roles(lab.model.spec, "question")
    assert rs["asks"] == ("content", False) and rs["checked_at"] == ("process", False)
    assert rs["runs"] == ("process", True)          # (a count fold: process, inferred)
    assert rs["leader"] == ("content", True)
    got, inferred = content_fields(lab.model.spec, "question")
    assert got[:2] == ["asks", "leader"] and "runs" not in got and "checked_at" not in got and inferred


def test_about_takes_only_content_or_process():
    with pytest.raises(Exception, match="about"):
        parse_field("x", {"type": "text", "about": "bookkeeping"}, {})


def test_its_content_of_an_item(lab):
    names, rows = table(ask(lab, "all | item q1 | items | fields | show its content | as table"))
    assert names[:2] == ["asks", "leader"] and "runs" not in names
    assert rows[0]["asks"] == "Does dropout help?"


def test_follow_shows_the_other_end_by_its_words_as_a_link(lab):
    names, rows = table(ask(lab, "all | item q1 | items | follow cells | show id, its content | as table"))
    assert names == ["of_paper.title", "rating", "quote"]      # (its id, q1/p0, says no more than its links)
    first = rows[0]["of_paper.title"]
    assert first["text"] == "Drop dropout" and first["to"] == "/item/p0?materialization=paper"   # (at its materialization)
    assert [r["rating"] for r in rows] == ["I", "C"]


def test_a_model_answer_cut_short_by_time_is_busy_not_empty(monkeypatch):
    """A model query a part of which was not read for want of time (a SQL read past the request's deadline) answers
    busy, never its rows without that part: an item's head would read "nothing recorded" while it is only slow. And
    it is not kept: the page's next ask reads it again."""
    from ergostat.modelquery import answer as ans
    from ergostat.query import engine
    from ergostat.query.parse import SourceQuery
    monkeypatch.setattr(ans, "answer", lambda *a, **k: {"shape": "document", "rows": [], "columns": [],
                                                        "notes": ["sql: busy: this request ran out of time; try again"]})
    kept = engine.Kept()
    q = SourceQuery(id="q", source="model", text="$slice | items | as document")
    got = engine._model_asked(None, None, q, {}, 0, 1, 2, False, engine.Work(kept), kept, ("k",))
    assert got["error_kind"] == "busy" and engine.BUSY in got["error"]
    assert kept.get(("k",)) is None
